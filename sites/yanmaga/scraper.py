from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import feedgenerator
from bs4 import BeautifulSoup, Tag

from rsskit import (
    DEFAULT_TIMEOUT,
    create_session,
    read_feed_rows,
    render_index,
    resolve_index_entries,
)

if TYPE_CHECKING:
    import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://yanmaga.jp"
# 配信ワークフローの seed は同じ規則で feed.csv の ID を拾う。片方だけ広げないこと
FEED_ID_RE = re.compile(r"[A-Za-z0-9_-]+")

PACKAGE_DIR = Path(__file__).resolve().parent
# 1 列目がフィード ID、2 列目が作品ページの URL に使うスラッグ (パーセントエンコード済み)
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"


def comic_url(slug: str) -> str:
    return f"{BASE_URL}/comics/{slug}"


def parse_episode_date(text: str) -> datetime:
    # 日付だけが載っている。公開は日本時間の 0 時とみなす
    return datetime.strptime(f"{text} 00:00:00+0900", "%Y/%m/%d %H:%M:%S%z")


def add_free_episodes(feed: feedgenerator.Atom1Feed, soup: BeautifulSoup) -> None:
    for episode in soup.find_all("div", class_="mod-episode-public"):
        if not isinstance(episode, Tag):
            continue
        if episode.find("span", class_="mod-episode-point--free") is None:
            continue
        link = episode.a
        title = episode.find("p", class_="mod-episode-title")
        date = episode.find("time", class_="mod-episode-date")
        href = link.get("href") if link is not None else None
        # DOM が変わったときは、壊れた 1 話だけ飛ばして残りを配信する
        if not isinstance(href, str) or not isinstance(title, Tag) or not isinstance(date, Tag):
            logger.warning("skipping episode: expected elements not found")
            continue
        feed.add_item(
            unique_id=href.rsplit("/", 1)[1],
            title=title.text,
            link=BASE_URL + href,
            description="",
            pubdate=parse_episode_date(date.text),
            content="",
        )


def build_feed(session: requests.Session, feed_id: str, slug: str, feeds_dir: Path) -> str | None:
    url = comic_url(slug)
    response = session.get(url, timeout=DEFAULT_TIMEOUT)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    thumbnail = soup.find("div", class_="detailv2-thumbnail-image")
    image = thumbnail.img if isinstance(thumbnail, Tag) else None
    title = image.get("alt") if image is not None else None
    if image is None or not isinstance(title, str) or not title:
        logger.warning("%s: work title not found", feed_id)
        return None

    feed = feedgenerator.Atom1Feed(
        title=title,
        link=url,
        description="",
        language="ja",
        image=image.get("src"),
    )
    add_free_episodes(feed, soup)
    logger.info("%s %s (%d free episodes)", feed_id, title, len(feed.items))

    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{feed_id}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    return title


def main(*, feed_list: Path = FEED_LIST_PATH, feeds_dir: Path = FEEDS_DIR) -> None:
    session = create_session()
    rows = read_feed_rows(feed_list, 2, FEED_ID_RE)
    fetched: dict[str, str] = {}
    for feed_id, slug in rows:
        try:
            title = build_feed(session, feed_id, slug, feeds_dir)
        except Exception:
            # 1 作品の通信断やページ構造の変化で、残りの作品の更新まで止めない
            logger.exception("failed to build feed for %s", feed_id)
            continue
        if title is not None:
            fetched[feed_id] = title

    entries = resolve_index_entries([feed_id for feed_id, _ in rows], fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
