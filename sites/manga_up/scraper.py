from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import feedgenerator
from defusedxml import ElementTree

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

BASE_URL = "https://www.manga-up.com"
# 配信ワークフローの seed は同じ規則で feed.csv の ID を拾う。片方だけ広げないこと
TITLE_ID_RE = re.compile(r"[0-9]+")
JST = timezone(timedelta(hours=9))
ATOM = "{http://www.w3.org/2005/Atom}"

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"
# Next.js の RSC ペイロード。1 つの JSON 文字列を複数の script に分けて push している
FLIGHT_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')

# サイトの JS (publishingStatus の列挙) に合わせた値
PUBLISHING_FREE_CHAPTER = 3
STATUS_FREE = 0


@dataclass(frozen=True)
class Chapter:
    id: int
    name: str
    sub_name: str
    publishing_status: int | None
    status: int


@dataclass(frozen=True)
class TitlePage:
    title_name: str
    chapters: list[Chapter]


def flight_payload(html: str) -> str:
    return "".join(json.loads(chunk) for chunk in FLIGHT_CHUNK_RE.findall(html))


def decode_after(payload: str, key: str) -> object:
    matched = re.search(rf'"{re.escape(key)}"\s*:\s*', payload)
    if matched is None:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(payload, matched.end())
    except ValueError:
        return None
    return value


def to_chapter(data: object) -> Chapter | None:
    if not isinstance(data, dict):
        return None
    chapter_id, name = data.get("id"), data.get("name")
    if not isinstance(chapter_id, int) or not isinstance(name, str):
        return None
    publishing = data.get("publishingStatus")
    status = data.get("status")
    return Chapter(
        id=chapter_id,
        name=name,
        sub_name=str(data.get("subName") or ""),
        publishing_status=publishing if isinstance(publishing, int) else None,
        status=status if isinstance(status, int) else -1,
    )


def parse_title_page(html: str) -> TitlePage | None:
    payload = flight_payload(html)
    title_name = decode_after(payload, "titleName")
    raw_chapters = decode_after(payload, "chapters")
    if not isinstance(title_name, str) or not title_name or not isinstance(raw_chapters, list):
        return None
    chapters = [c for c in map(to_chapter, raw_chapters) if c is not None]
    return TitlePage(title_name=title_name, chapters=chapters)


def is_free_on_web(chapter: Chapter) -> bool:
    # サイトの JS は publishingStatus が 1-3 なら 3 (無料) かで、それ以外は status で判定する。
    # 0 (近日公開) と 4 (公開終了) まで status に任せると読めない話が載るので、3 だけを採る
    if chapter.publishing_status is not None:
        return chapter.publishing_status == PUBLISHING_FREE_CHAPTER
    return chapter.status == STATUS_FREE


def chapter_title(chapter: Chapter) -> str:
    return f"{chapter.sub_name} {chapter.name}".strip()


def title_url(title_id: str) -> str:
    return f"{BASE_URL}/titles/{title_id}"


def new_session() -> requests.Session:
    return create_session()


def read_first_seen(feed_path: Path) -> dict[str, datetime]:
    if not feed_path.exists():
        return {}
    try:
        root = ElementTree.parse(feed_path).getroot()
    except ElementTree.ParseError:
        logger.warning("%s: previous feed is unreadable, dates start over", feed_path.name)
        return {}
    seen: dict[str, datetime] = {}
    for entry in root.findall(f"{ATOM}entry"):
        entry_id, published = entry.findtext(f"{ATOM}id"), entry.findtext(f"{ATOM}published")
        if entry_id and published:
            seen[entry_id] = datetime.fromisoformat(published)
    return seen


def build_feed_for_title(
    session: requests.Session, title_id: str, feeds_dir: Path, *, now: datetime
) -> str | None:
    url = title_url(title_id)
    response = session.get(url, timeout=DEFAULT_TIMEOUT)
    if not response.ok:
        logger.warning("%s: failed to retrieve (status=%s)", title_id, response.status_code)
        return None
    page = parse_title_page(response.text)
    if page is None:
        logger.warning("%s: title name or chapters not found in the page", title_id)
        return None

    feed_path = feeds_dir / f"{title_id}.xml"
    # 話の一覧に公開日が無い。前回のフィードに載った日 (無料で読めると分かった日) を引き継ぐ
    first_seen = read_first_seen(feed_path)
    feed = feedgenerator.Atom1Feed(title=page.title_name, link=url, description="", language="ja")
    for chapter in filter(is_free_on_web, page.chapters):
        entry_id = str(chapter.id)
        feed.add_item(
            unique_id=entry_id,
            title=chapter_title(chapter),
            link=f"{url}/chapters/{entry_id}",
            description="",
            pubdate=first_seen.get(entry_id, now),
            content="",
        )
    logger.info("%s %s (%d free chapters)", title_id, page.title_name, len(feed.items))

    feeds_dir.mkdir(parents=True, exist_ok=True)
    with feed_path.open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    return page.title_name


def main(
    *,
    feed_list: Path = FEED_LIST_PATH,
    feeds_dir: Path = FEEDS_DIR,
    now: datetime | None = None,
) -> dict[str, str]:
    session = new_session()
    run_at = now or datetime.now(JST).replace(microsecond=0)
    title_ids = read_feed_ids(feed_list, TITLE_ID_RE)
    fetched: dict[str, str] = {}
    for title_id in title_ids:
        try:
            title = build_feed_for_title(session, title_id, feeds_dir, now=run_at)
        except Exception:
            # 1 作品の通信断やページ構造の変化で、残りの作品の更新まで止めない
            logger.exception("failed to build feed for %s", title_id)
            continue
        if title is not None:
            fetched[title_id] = title

    entries = resolve_index_entries(title_ids, fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
    return fetched
