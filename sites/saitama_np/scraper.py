from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import feedgenerator
from bs4 import BeautifulSoup, Tag

from rsskit import DEFAULT_TIMEOUT, create_session

if TYPE_CHECKING:
    import requests

logger = logging.getLogger(__name__)

SOURCE_URL = "https://www.saitama-np.co.jp/categorys/news-original/topic/saitama"
FEED_TITLE = "埼玉新聞 まちの話題 さいたま"
FEED_DESCRIPTION = "埼玉新聞 県内NEWS / まちの話題 / さいたま カテゴリの最新記事"

# サイトはレスポンシブ HTML を pc-only / sp-only の二重実装で配信しており、
# 両方拾うと記事が倍になる。pc 側を正規データセットとして 1 回だけ拾う
LIST_SELECTOR = "div.pc-only ul.newslist-1-grid > li"

# 公式 RSS が無いサイトを読むので、ブラウザを装わず出どころを名乗る
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
    "(KHTML, like Gecko) saitama-np-rss/0.1 (+https://github.com/hanwarai/saitama-np-rss)"
)

JST = timezone(timedelta(hours=9))
ARTICLE_ID_RE = re.compile(r"/articles/(\d+)")
DATE_RE = re.compile(r"^\s*(\d{4})/(\d{2})/(\d{2})\s*$")

# feed.csv も index も無い単一フィード型。公開 URL は <Pages>/feed.xml
OUTPUT_PATH = Path(__file__).resolve().parent / "feeds" / "feed.xml"


def new_session() -> requests.Session:
    return create_session(user_agent=USER_AGENT)


def fetch_html(session: requests.Session) -> str:
    response = session.get(SOURCE_URL, timeout=DEFAULT_TIMEOUT)
    response.raise_for_status()
    # Content-Type に charset が無いと requests は ISO-8859-1 で読み、日本語が化ける
    response.encoding = response.apparent_encoding or "utf-8"
    return response.text


def parse_date(raw: str) -> datetime:
    match = DATE_RE.match(raw)
    if not match:
        msg = f"invalid date format: {raw!r}"
        raise ValueError(msg)
    year, month, day = (int(part) for part in match.groups())
    # 日付だけが載っている。公開は日本時間の 0 時とみなす
    return datetime(year, month, day, tzinfo=JST).astimezone(UTC)


def extract_article_id(href: str) -> str:
    match = ARTICLE_ID_RE.search(href)
    if not match:
        msg = f"no article id in href: {href!r}"
        raise ValueError(msg)
    return match.group(1)


def parse_item(li: Tag) -> dict[str, Any]:
    anchor = li.select_one("h2.newslist-1-tt a")
    if anchor is None:
        msg = "missing title anchor"
        raise ValueError(msg)
    href = anchor.get("href")
    if not isinstance(href, str) or not href:
        msg = "missing href"
        raise ValueError(msg)
    title = anchor.get_text(strip=True)
    if not title:
        msg = "empty title"
        raise ValueError(msg)
    date = li.select_one("div.newslist-1-date")
    if date is None:
        msg = "missing date div"
        raise ValueError(msg)
    extract_article_id(href)

    item: dict[str, Any] = {
        # Atom の <id> には絶対 URL を入れる。多くのリーダーが <id> をパーマリンクとして
        # 扱い、bare な記事 ID だとフィード URL に相対解決して 404 リンクになる
        "unique_id": href,
        "title": title,
        "link": href,
        "description": "",
        "pubdate": parse_date(date.get_text()),
    }
    img = li.select_one("div.newslist-1-picbox img")
    src = img.get("src") if isinstance(img, Tag) else None
    if isinstance(src, str) and src:
        item["media_thumbnail"] = src
    return item


def parse_items(html: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for li in BeautifulSoup(html, "lxml").select(LIST_SELECTOR):
        # 記事リストに広告枠の <li> が混ざる (Geniee 等)。h2.newslist-1-tt を持たない
        # ものは記事ではないので黙って飛ばし、本物のパース失敗だけを警告に残す
        if not li.select_one("h2.newslist-1-tt"):
            continue
        try:
            items.append(parse_item(li))
        except ValueError as exc:
            logger.warning("skipping list item: %s", exc)
    return items


class AtomFeedWithMedia(feedgenerator.Atom1Feed):  # type: ignore[misc]
    def root_attributes(self) -> dict[str, str]:
        attrs: dict[str, str] = super().root_attributes()
        attrs["xmlns:media"] = "http://search.yahoo.com/mrss/"
        return attrs

    def add_item_elements(self, handler: Any, item: dict[str, Any]) -> None:  # noqa: ANN401
        super().add_item_elements(handler, item)
        thumbnail = item.get("media_thumbnail")
        if thumbnail:
            handler.addQuickElement("media:thumbnail", "", {"url": thumbnail})


def build_feed(items: list[dict[str, Any]]) -> AtomFeedWithMedia:
    feed = AtomFeedWithMedia(
        title=FEED_TITLE, link=SOURCE_URL, description=FEED_DESCRIPTION, language="ja"
    )
    for item in items:
        feed.add_item(content="", **item)
    return feed


def main(*, output: Path = OUTPUT_PATH) -> None:
    items = parse_items(fetch_html(new_session()))
    # 公式 RSS が無く、HTML 構造が変わると黙って 0 件になる。空フィードを書くと
    # deploy で既存の feed.xml が空に上書きされ、購読側の記事が消える
    if not items:
        msg = f"記事が 0 件 — LIST_SELECTOR ({LIST_SELECTOR!r}) が上流の HTML 変更で外れた可能性"
        raise RuntimeError(msg)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as fp:
        build_feed(items).write(fp, "utf-8")
    logger.info("wrote %s (%d items)", output, len(items))
