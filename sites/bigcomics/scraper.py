from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import feedgenerator
from bs4 import BeautifulSoup, Tag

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

BASE_URL = "https://bigcomics.jp"
# 配信ワークフローの seed は同じ規則で feed.csv の ID を拾う。片方だけ広げないこと
SERIES_HASH_RE = re.compile(r"[0-9a-f]{13}")
EPISODE_HREF_RE = re.compile(r"^/episodes/([0-9a-f]+)$")
JST = timezone(timedelta(hours=9))

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"


@dataclass(frozen=True)
class Episode:
    episode_hash: str
    title: str
    link: str
    pubdate: datetime


def series_url(series_hash: str) -> str:
    return f"{BASE_URL}/series/{series_hash}"


def new_session() -> requests.Session:
    return create_session()


def extract_series_title(soup: BeautifulSoup) -> str | None:
    h1 = soup.find("h1", class_="series-h-title")
    if not isinstance(h1, Tag):
        return None
    # g-hidden は SEO / スクリーンリーダー向けの「ビッコミの」接頭辞
    for hidden in h1.find_all(class_="g-hidden"):
        hidden.extract()
    return h1.get_text(strip=True) or None


def extract_cover_image(soup: BeautifulSoup) -> str | None:
    img = soup.find("img", class_="series-cover-image")
    src = img.get("src") if isinstance(img, Tag) else None
    return src if isinstance(src, str) and src else None


def is_free_now(anchor: Tag) -> bool:
    # 有料 (コインアイコン) と「待つと無料」(eliWfIcon) を除く。今すぐ無料の話だけを配信する
    if anchor.find("div", class_="series-eplist-item-access-paid") is not None:
        return False
    return anchor.find(None, attrs={"data-e2e": "eliWfIcon"}) is None


def parse_episode(anchor: Tag) -> Episode | None:
    if not is_free_now(anchor):
        return None
    href = anchor.get("href")
    matched = EPISODE_HREF_RE.match(href) if isinstance(href, str) else None
    title_el = anchor.find("span", class_="series-eplist-item-h-text")
    date_el = anchor.find("div", class_="series-eplist-item-meta-date")
    if matched is None or not isinstance(title_el, Tag) or not isinstance(date_el, Tag):
        return None
    title = title_el.get_text(strip=True)
    try:
        published = datetime.strptime(date_el.get_text(strip=True), "%Y/%m/%d")  # noqa: DTZ007
    except ValueError:
        return None
    if not title:
        return None
    episode_hash = matched.group(1)
    return Episode(
        episode_hash=episode_hash,
        title=title,
        link=f"{BASE_URL}/episodes/{episode_hash}",
        # 日付だけが載っている。公開は日本時間の 0 時とみなす
        pubdate=published.replace(tzinfo=JST),
    )


def build_feed_for_series(
    session: requests.Session, series_hash: str, feeds_dir: Path
) -> str | None:
    url = series_url(series_hash)
    response = session.get(url, timeout=DEFAULT_TIMEOUT)
    if not response.ok:
        logger.warning("%s: failed to retrieve (status=%s)", series_hash, response.status_code)
        return None

    soup = BeautifulSoup(response.text, "html.parser")
    title = extract_series_title(soup)
    if not title:
        logger.warning("%s: series title not found", series_hash)
        return None

    feed = feedgenerator.Atom1Feed(
        title=title, link=url, description="", language="ja", image=extract_cover_image(soup)
    )
    for anchor in soup.find_all("a", class_="series-eplist-item-link"):
        episode = parse_episode(anchor) if isinstance(anchor, Tag) else None
        if episode is None:
            continue
        feed.add_item(
            unique_id=episode.episode_hash,
            title=episode.title,
            link=episode.link,
            description="",
            pubdate=episode.pubdate,
            content="",
        )
    logger.info("%s %s (%d free episodes)", series_hash, title, len(feed.items))

    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{series_hash}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    return title


def main(*, feed_list: Path = FEED_LIST_PATH, feeds_dir: Path = FEEDS_DIR) -> dict[str, str]:
    session = new_session()
    series_hashes = read_feed_ids(feed_list, SERIES_HASH_RE)
    fetched: dict[str, str] = {}
    for series_hash in series_hashes:
        try:
            title = build_feed_for_series(session, series_hash, feeds_dir)
        except Exception:
            # 1 作品の通信断やページ構造の変化で、残りの作品の更新まで止めない
            logger.exception("failed to build feed for %s", series_hash)
            continue
        if title is not None:
            fetched[series_hash] = title

    # 全作品が取れなくても、seed があれば index はそこから埋まって止まらない。
    # 今回取れた作品は戻り値で返し、全滅の判定は呼び出し側 (tools/publish_bigcomics.py) がする
    entries = resolve_index_entries(series_hashes, fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
    return fetched
