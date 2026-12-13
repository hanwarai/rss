from datetime import UTC, datetime, timedelta, timezone

import pytest

from sites.manga_one import scraper
from sites.manga_one.proto import Node

JST = timezone(timedelta(hours=9))


def chapter_entry(
    *,
    chapter_id: int = 344436,
    label: str = "第49話",
    subtitle: str = "平家追討㉘百万一心",
    date: str | None = "2026/04/15",
    lock: object = "",
) -> Node:
    fields: Node = [(1, "varint", chapter_id), (2, "str", label)]
    if subtitle:
        fields.append((3, "str", subtitle))
    if date is not None:
        fields.append((5, "str", date))
    if lock is not None:
        fields.append((16, "msg" if isinstance(lock, list) else "str", lock))
    return fields


LOCKED: Node = [(1, "varint", 1), (2, "varint", 1)]


def test_parses_free_chapter() -> None:
    assert scraper.parse_chapter(chapter_entry()) == scraper.Chapter(
        chapter_id=344436,
        title="第49話 平家追討㉘百万一心",
        pubdate=datetime(2026, 4, 15, tzinfo=JST),
    )


def test_uses_label_alone_without_subtitle() -> None:
    chapter = scraper.parse_chapter(chapter_entry(label="人物紹介⑦", subtitle=""))
    assert chapter is not None
    assert chapter.title == "人物紹介⑦"


def test_missing_lock_field_is_free() -> None:
    # 古い章では field 16 そのものが省略されている
    chapter = scraper.parse_chapter(chapter_entry(lock=None))
    assert chapter is not None


@pytest.mark.parametrize(
    "entry",
    [
        chapter_entry(lock=LOCKED),
        chapter_entry(label=""),
        chapter_entry(date=None),
        chapter_entry(date="not a date"),
        chapter_entry(date="2026/02/30"),
        [(2, "str", "第1話"), (5, "str", "2026/04/15")],
    ],
    ids=["locked", "no label", "no date", "malformed date", "impossible date", "no id"],
)
def test_rejects_paid_or_broken_chapter(entry: Node) -> None:
    assert scraper.parse_chapter(entry) is None


def work_tree(*, title: str = "日本三國", chapters: list[Node] | None = None) -> Node:
    work: Node = [
        (2, "str", title),
        (4, "str", "あらすじ"),
        (5, "str", "松木いっか"),
        (6, "str", "https://example.com/thumb.jpg"),
        (7, "varint", 1),
    ]
    tree: Node = [(5, "msg", [(1, "msg", work)])]
    if chapters is not None:
        tree.append((11, "msg", [(1, "msg", c) for c in chapters] + [(2, "varint", 9)]))
    return tree


def test_extract_work_meta() -> None:
    assert scraper.extract_work_meta(work_tree()) == scraper.WorkMeta(
        title="日本三國",
        description="あらすじ",
        author="松木いっか",
        thumbnail="https://example.com/thumb.jpg",
    )


@pytest.mark.parametrize(
    "tree",
    [[], [(5, "str", "x")], [(5, "msg", [(2, "str", "x")])], work_tree(title="")],
    ids=["no work info", "work info not a message", "no inner work", "no title"],
)
def test_extract_work_meta_rejects_unknown_shape(tree: Node) -> None:
    assert scraper.extract_work_meta(tree) is None


def test_extract_free_chapters_sorts_by_date_and_drops_paid_and_duplicates() -> None:
    tree = work_tree(
        chapters=[
            chapter_entry(chapter_id=1, date="2021/11/24"),
            chapter_entry(chapter_id=353341, date="2026/04/01"),
            chapter_entry(chapter_id=344436, date="2026/04/15"),
            chapter_entry(chapter_id=344436, date="2026/04/15"),
            chapter_entry(chapter_id=342813, date="2026/04/08", lock=LOCKED),
        ]
    )

    # chapter_id 順だと 353341 が先頭に来てしまう。日付で並べる
    assert [c.chapter_id for c in scraper.extract_free_chapters(tree)] == [344436, 353341, 1]


def test_extract_free_chapters_without_list() -> None:
    assert scraper.extract_free_chapters(work_tree()) == []
    assert scraper.extract_free_chapters([(11, "str", "")]) == []


def test_chapter_dates_are_jst_midnight() -> None:
    chapter = scraper.parse_chapter(chapter_entry(date="2026/4/5"))
    assert chapter is not None
    assert chapter.pubdate.astimezone(UTC) == datetime(2026, 4, 4, 15, tzinfo=UTC)
