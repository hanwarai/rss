from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import feedgenerator
from bs4 import BeautifulSoup

from rsskit import (
    DEFAULT_TIMEOUT,
    create_session,
    read_feed_ids,
    render_index,
    resolve_index_entries,
)

if TYPE_CHECKING:
    import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://comic-walker.com"
WORK_QUERY_KEY = "/api/contents/details/work"
# 配信ワークフローの seed は case 文 KC_*_S で同じ ID を拾う。片方だけ広げないこと
WORK_CODE_RE = re.compile(r"KC_\d+_S")

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"


@dataclass(frozen=True)
class Episode:
    unique_id: str
    title: str
    link: str
    pubdate: datetime


def detail_url(work_code: str) -> str:
    return f"{BASE_URL}/detail/{work_code}/"


def episode_url(work_code: str, episode_code: str) -> str:
    return f"{BASE_URL}/detail/{work_code}/episodes/{episode_code}?episodeType=first"


def extract_next_data(html: str) -> dict[str, Any] | None:
    tag = BeautifulSoup(html, "html.parser").find("script", id="__NEXT_DATA__")
    if tag is None or not tag.string:
        return None
    try:
        data = json.loads(tag.string)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def find_work_data(next_data: dict[str, Any]) -> dict[str, Any] | None:
    queries = (
        next_data.get("props", {})
        .get("pageProps", {})
        .get("dehydratedState", {})
        .get("queries", [])
    )
    # queries の並びは Next.js 側の都合で変わる。先頭決め打ちにせず queryKey で探す
    for query in queries:
        key = query.get("queryKey")
        if isinstance(key, list) and key and key[0] == WORK_QUERY_KEY:
            data = query.get("state", {}).get("data")
            if isinstance(data, dict):
                return data
    return None


def parse_episode(work_code: str, episode: dict[str, Any]) -> Episode | None:
    # isActive が False のものは無料公開期間外。type == "pr" は販促枠
    if not episode.get("isActive") or episode.get("type") == "pr":
        return None
    code = episode.get("code")
    title = episode.get("title")
    update_date = episode.get("updateDate")
    if not code or not title or not isinstance(update_date, str):
        return None
    try:
        pubdate = datetime.fromisoformat(update_date)
    except ValueError:
        return None
    sub_title = episode.get("subTitle")
    return Episode(
        unique_id=str(code),
        title=f"{title} {sub_title}".strip() if sub_title else str(title),
        link=episode_url(work_code, str(code)),
        pubdate=pubdate,
    )


def fetch_work_data(session: requests.Session, work_code: str) -> dict[str, Any] | None:
    url = detail_url(work_code)
    logger.info("%s %s", work_code, url)
    response = session.get(url, timeout=DEFAULT_TIMEOUT)
    if not response.ok:
        logger.warning("failed to retrieve %s (status=%s)", work_code, response.status_code)
        return None
    next_data = extract_next_data(response.text)
    if next_data is None:
        logger.warning("no __NEXT_DATA__ for %s", work_code)
        return None
    work_data = find_work_data(next_data)
    if work_data is None:
        logger.warning("no work data for %s", work_code)
    return work_data


def write_feed(work_code: str, work_data: dict[str, Any], feeds_dir: Path) -> str | None:
    work = work_data.get("work")
    title = work.get("title") if isinstance(work, dict) else None
    if not isinstance(work, dict) or not title:
        logger.warning("no work title for %s", work_code)
        return None

    feed = feedgenerator.Atom1Feed(
        title=title,
        link=detail_url(work_code),
        description=work.get("summary") or "",
        language="ja",
        image=work.get("thumbnail") or work.get("bookCover"),
    )
    # firstEpisodes と latestEpisodes は同じ集合で並びだけが違う。firstEpisodes は
    # 第1話からの昇順なので、新しい話を先頭にするため逆順で積む
    first_episodes = work_data.get("firstEpisodes")
    episodes = first_episodes.get("result", []) if isinstance(first_episodes, dict) else []
    free_count = 0
    for raw in reversed(episodes):
        parsed = parse_episode(work_code, raw) if isinstance(raw, dict) else None
        if parsed is None:
            continue
        feed.add_item(
            unique_id=parsed.unique_id,
            title=parsed.title,
            link=parsed.link,
            description="",
            pubdate=parsed.pubdate,
            content="",
        )
        free_count += 1
    logger.info("%s %s (%d free episodes)", work_code, title, free_count)

    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{work_code}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    return str(title)


def build_feed_for_work(session: requests.Session, work_code: str, feeds_dir: Path) -> str | None:
    work_data = fetch_work_data(session, work_code)
    if work_data is None:
        return None
    return write_feed(work_code, work_data, feeds_dir)


def main(*, feed_list: Path = FEED_LIST_PATH, feeds_dir: Path = FEEDS_DIR) -> None:
    session = create_session()
    work_codes = read_feed_ids(feed_list, WORK_CODE_RE)
    fetched: dict[str, str] = {}
    for work_code in work_codes:
        try:
            title = build_feed_for_work(session, work_code, feeds_dir)
        except Exception:
            # 1 作品の通信断や想定外のページ構造で、残りの作品の更新まで止めない
            logger.exception("failed to build feed for %s", work_code)
            continue
        if title is not None:
            fetched[work_code] = title

    entries = resolve_index_entries(work_codes, fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
