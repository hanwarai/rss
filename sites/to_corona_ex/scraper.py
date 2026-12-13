from __future__ import annotations

import logging
import re
from datetime import datetime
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
    import requests

logger = logging.getLogger(__name__)

SITE_URL = "https://to-corona-ex.com"
API_URL = "https://api.to-corona-ex.com"
EPISODES_API_URL = f"{API_URL}/episodes"
# サイトの JS が全訪問者のブラウザから同じ値で送る公開キーで、秘密ではない
# (2026-12-13 に実ブラウザの要求で一致を確認)。無いと API は 403 を返す
API_KEY = "K4FWy7Iqott9mrw37hDKfZ2gcLOwO-kiLHTwXT8ad1E="
# 配信ワークフローの seed は同じ規則で feed.csv の ID を拾う。片方だけ広げないこと
FEED_ID_RE = re.compile(r"[0-9]+")

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"


def comic_api_url(comic_id: str) -> str:
    return f"{API_URL}/comics/{comic_id}"


def new_session() -> requests.Session:
    return create_session(headers={"x-api-environment-key": API_KEY})


def fetch_json(
    session: requests.Session, url: str, params: dict[str, str] | None = None
) -> dict[str, Any]:
    response = session.get(url, params=params, timeout=DEFAULT_TIMEOUT)
    response.raise_for_status()
    data: dict[str, Any] = response.json()
    return data


def build_feed(session: requests.Session, comic_id: str, feeds_dir: Path) -> str | None:
    comic = fetch_json(session, comic_api_url(comic_id))
    title = comic.get("title")
    if not isinstance(title, str) or not title:
        logger.warning("%s: comic title not found", comic_id)
        return None

    feed = feedgenerator.Atom1Feed(
        title=title,
        link=f"{SITE_URL}/comics/{comic_id}",
        description=comic.get("description") or "",
        language="ja",
        image=comic.get("cover_image_url"),
    )
    episodes = fetch_json(
        session,
        EPISODES_API_URL,
        {
            "comic_id": comic_id,
            "episode_status": "free_viewing",
            "limit": "5",
            "order": "desc",
            "sort": "episode_order",
        },
    )
    for episode in episodes.get("resources", []):
        feed.add_item(
            unique_id=episode["id"],
            title=episode["title"],
            link=f"{SITE_URL}/episodes/{episode['id']}",
            description="",
            pubdate=datetime.fromisoformat(episode["published_at"]),
            content="",
        )
    logger.info("%s %s (%d free episodes)", comic_id, title, len(feed.items))

    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{comic_id}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    return title


def main(*, feed_list: Path = FEED_LIST_PATH, feeds_dir: Path = FEEDS_DIR) -> None:
    session = new_session()
    comic_ids = read_feed_ids(feed_list, FEED_ID_RE)
    fetched: dict[str, str] = {}
    for comic_id in comic_ids:
        try:
            title = build_feed(session, comic_id, feeds_dir)
        except Exception:
            # 1 作品の通信断や API の変化で、残りの作品の更新まで止めない
            logger.exception("failed to build feed for %s", comic_id)
            continue
        if title is not None:
            fetched[comic_id] = title

    entries = resolve_index_entries(comic_ids, fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
