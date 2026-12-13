from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import feedgenerator

from rsskit import (
    DEFAULT_TIMEOUT,
    create_session,
    read_feed_ids,
    render_index,
    resolve_index_entries,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    import requests

logger = logging.getLogger(__name__)

PLATFORM_USER_URL = "https://platform-api.tver.jp/v2/api/platform_users/browser/create"
SERIES_URL = "https://statics.tver.jp/content/series/{}.json"
SERIES_SEASONS_URL = "https://service-api.tver.jp/api/v1/callSeriesSeasons/{}"
SEASON_EPISODES_URL = "https://platform-api.tver.jp/service/api/v1/callSeasonEpisodes/{}"
EPISODE_URL = "https://statics.tver.jp/content/episode/{}.json"
THUMBNAIL_URL = "https://statics.tver.jp/images/content/thumbnail/series/xlarge/{}.jpg"
# service-api と callSeasonEpisodes はこのヘッダーが無いと応答しない
WEB_PLATFORM = {"x-tver-platform-type": "web"}
# 配信ワークフローの seed は同じ規則で feed.csv の ID を拾う。片方だけ広げないこと
SERIES_ID_RE = re.compile(r"sr[0-9a-z]+")

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"


@dataclass(frozen=True)
class Platform:
    uid: str
    token: str


def fetch_json(  # noqa: PLR0913
    session: requests.Session,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    params: Mapping[str, str] | None = None,
    data: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    response = session.request(
        method, url, headers=headers, params=params, data=data, timeout=DEFAULT_TIMEOUT
    )
    response.raise_for_status()
    body: dict[str, Any] = response.json()
    return body


def create_platform(session: requests.Session) -> Platform:
    result = fetch_json(session, "POST", PLATFORM_USER_URL, data={"device_type": "pc"})["result"]
    return Platform(uid=result["platform_uid"], token=result["platform_token"])


def build_series_feed(
    session: requests.Session, series_id: str, platform: Platform, feeds_dir: Path
) -> str:
    series = fetch_json(session, "GET", SERIES_URL.format(series_id))
    seasons = fetch_json(session, "GET", SERIES_SEASONS_URL.format(series_id), headers=WEB_PLATFORM)
    title = str(series["title"])
    feed = feedgenerator.Atom1Feed(
        title=title,
        link=series["share"]["url"],
        description=series.get("description"),
        language="ja",
        image=THUMBNAIL_URL.format(series_id),
    )

    for season in seasons["result"]["contents"]:
        contents = fetch_json(
            session,
            "GET",
            SEASON_EPISODES_URL.format(season["content"]["id"]),
            headers=WEB_PLATFORM,
            params={"platform_uid": platform.uid, "platform_token": platform.token},
        )
        for content in contents["result"]["contents"]:
            # 特番やライブ配信の枠も並ぶ。statics に詳細があるのは episode だけ
            if content.get("type") != "episode":
                continue
            episode_id = content["content"]["id"]
            episode = fetch_json(session, "GET", EPISODE_URL.format(episode_id))
            feed.add_item(
                unique_id=episode_id,
                title=f"{episode['title']}: {episode['broadcastDateLabel']}",
                link=episode["share"]["url"],
                description=episode.get("description"),
                pubdate=datetime.fromtimestamp(episode["viewStatus"]["startAt"], tz=UTC),
                content="",
            )

    # 全話そろってから書く。途中で落ちたときに seed 済みのフィードを書きかけで潰さない
    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{series_id}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    logger.info("%s %s (%d episodes)", series_id, title, len(feed.items))
    return title


def main(*, feed_list: Path = FEED_LIST_PATH, feeds_dir: Path = FEEDS_DIR) -> None:
    session = create_session()
    # 認証が取れなければどの番組も取れない。ここは握り潰さず run ごと落とす
    platform = create_platform(session)
    series_ids = read_feed_ids(feed_list, SERIES_ID_RE)
    fetched: dict[str, str] = {}
    for series_id in series_ids:
        try:
            fetched[series_id] = build_series_feed(session, series_id, platform, feeds_dir)
        except Exception:
            # 1 番組の失敗で残りの番組の更新まで止めない
            logger.exception("failed to build feed for %s", series_id)

    entries = resolve_index_entries(series_ids, fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
