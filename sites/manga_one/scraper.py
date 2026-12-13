"""マンガワン (manga-one.com) の無料章を作品ごとの Atom フィードにする。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import feedgenerator

from rsskit import (
    DEFAULT_TIMEOUT,
    create_session,
    read_feed_rows,
    render_index,
    resolve_index_entries,
)
from sites.manga_one import proto

if TYPE_CHECKING:
    import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://manga-one.com"
# 1 列目が作品 ID、2 列目がその作品の章 ID。viewer_v2 は章を起点に作品全体の章一覧を返す
# 配信ワークフローの seed は 1 列目を同じ規則で拾う。片方だけ広げないこと
FEED_ID_RE = re.compile(r"[0-9]+")
CHAPTER_ID_RE = re.compile(r"[0-9]+")

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"

JST = timezone(timedelta(hours=9))
DATE_RE = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")

# viewer_v2 の protobuf の field 番号。.proto は非公開で、実応答から読み取った
WORK_INFO_FIELD = 5
WORK_INNER_FIELD = 1
WORK_TITLE_FIELD = 2
WORK_DESC_FIELD = 4
WORK_AUTHOR_FIELD = 5
WORK_THUMB_FIELD = 6
CHAPTER_LIST_FIELD = 11
CHAPTER_ENTRY_FIELD = 1
CHAPTER_ID_FIELD = 1
CHAPTER_LABEL_FIELD = 2
CHAPTER_SUBTITLE_FIELD = 3
CHAPTER_DATE_FIELD = 5
# 有料章ではサブメッセージ ({1:1, 2:1} など)。無料章では空文字列か、field ごと無い
CHAPTER_LOCK_FIELD = 16


@dataclass(frozen=True)
class Chapter:
    chapter_id: int
    title: str
    pubdate: datetime


@dataclass(frozen=True)
class WorkMeta:
    title: str
    description: str
    author: str
    thumbnail: str


def viewer_api_url(title_id: str, chapter_id: str) -> str:
    return (
        f"{BASE_URL}/api/client?rq=viewer_v2&title_id={title_id}&chapter_id={chapter_id}"
        "&page=1&limit=500&sort_type=desc&list_type=chapter"
        "&free_point=0&event_point=0&paid_point=0"
    )


def chapter_url(title_id: str, chapter_id: int | str) -> str:
    return f"{BASE_URL}/manga/{title_id}/chapter/{chapter_id}"


def new_session() -> requests.Session:
    return create_session(
        headers={"Content-Type": "application/json"}, allowed_methods=("GET", "POST")
    )


def parse_chapter(entry: proto.Node) -> Chapter | None:
    chapter_id: int | None = None
    label = subtitle = date = ""
    for field, wire, value in entry:
        if field == CHAPTER_LOCK_FIELD and wire == "msg":
            return None
        if field == CHAPTER_ID_FIELD and wire == "varint":
            chapter_id = int(value)
        elif wire == "str":
            if field == CHAPTER_LABEL_FIELD:
                label = value
            elif field == CHAPTER_SUBTITLE_FIELD:
                subtitle = value
            elif field == CHAPTER_DATE_FIELD:
                date = value

    match = DATE_RE.fullmatch(date)
    if chapter_id is None or not label or not match:
        return None
    try:
        year, month, day = (int(part) for part in match.groups())
        pubdate = datetime(year, month, day, tzinfo=JST)
    except ValueError:
        return None
    title = f"{label} {subtitle}" if subtitle else label
    return Chapter(chapter_id=chapter_id, title=title, pubdate=pubdate)


def extract_work_meta(tree: proto.Node) -> WorkMeta | None:
    work_info = proto.find_field(tree, WORK_INFO_FIELD)
    if work_info is None or work_info[0] != "msg":
        return None
    inner = proto.find_field(work_info[1], WORK_INNER_FIELD)
    if inner is None or inner[0] != "msg":
        return None

    strings = {field: value for field, wire, value in inner[1] if wire == "str"}
    title = strings.get(WORK_TITLE_FIELD, "")
    if not title:
        return None
    return WorkMeta(
        title=title,
        description=strings.get(WORK_DESC_FIELD, ""),
        author=strings.get(WORK_AUTHOR_FIELD, ""),
        thumbnail=strings.get(WORK_THUMB_FIELD, ""),
    )


def extract_free_chapters(tree: proto.Node) -> list[Chapter]:
    chapter_list = proto.find_field(tree, CHAPTER_LIST_FIELD)
    if chapter_list is None or chapter_list[0] != "msg":
        return []

    chapters: dict[int, Chapter] = {}
    for field, wire, value in chapter_list[1]:
        if field != CHAPTER_ENTRY_FIELD or wire != "msg":
            continue
        chapter = parse_chapter(value)
        if chapter is not None:
            chapters.setdefault(chapter.chapter_id, chapter)
    # 章 ID は公開順ではない (コミックス PR の章が後から採番される)。日付で並べる
    return sorted(chapters.values(), key=lambda c: (c.pubdate, c.chapter_id), reverse=True)


def build_feed_for_work(
    session: requests.Session, title_id: str, chapter_id: str, feeds_dir: Path
) -> str | None:
    response = session.post(
        viewer_api_url(title_id, chapter_id), data=b"{}", timeout=DEFAULT_TIMEOUT
    )
    if not response.ok:
        logger.warning("failed to retrieve %s (status=%s)", title_id, response.status_code)
        return None
    tree = proto.decode(response.content)
    if tree is None:
        logger.warning("protobuf decode failed for %s", title_id)
        return None
    work = extract_work_meta(tree)
    if work is None:
        logger.warning("no work meta for %s", title_id)
        return None

    chapters = extract_free_chapters(tree)
    logger.info("%s %s (%d free chapters)", title_id, work.title, len(chapters))
    feed = feedgenerator.Atom1Feed(
        title=work.title,
        link=chapter_url(title_id, chapter_id),
        description=work.description,
        language="ja",
        author_name=work.author or None,
        image=work.thumbnail or None,
    )
    for chapter in chapters:
        feed.add_item(
            # 公開中のフィードと同じ bare な章 ID。変えるとリーダーが全話を新着として出し直す
            unique_id=str(chapter.chapter_id),
            title=chapter.title,
            link=chapter_url(title_id, chapter.chapter_id),
            description="",
            pubdate=chapter.pubdate,
            content="",
        )
    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{title_id}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    return work.title


def main(*, feed_list: Path = FEED_LIST_PATH, feeds_dir: Path = FEEDS_DIR) -> None:
    session = new_session()
    rows = read_feed_rows(feed_list, 2, FEED_ID_RE)
    fetched: dict[str, str] = {}
    for title_id, chapter_id in rows:
        if not CHAPTER_ID_RE.fullmatch(chapter_id):
            logger.warning("invalid chapter id %r for %s, skipping", chapter_id, title_id)
            continue
        try:
            title = build_feed_for_work(session, title_id, chapter_id, feeds_dir)
        except Exception:
            # 1 作品の通信断や応答の形の変化で、残りの作品の更新まで止めない
            logger.exception("failed to build feed for %s", title_id)
            continue
        if title is not None:
            fetched[title_id] = title

    entries = resolve_index_entries([title_id for title_id, _ in rows], fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
