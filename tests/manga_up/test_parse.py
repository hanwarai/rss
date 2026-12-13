from pathlib import Path

import pytest

from sites.manga_up import scraper

from .pages import Ch, title_html

FIXTURE = Path(__file__).parent / "fixtures" / "1069.html"


def test_reads_real_title_page() -> None:
    page = scraper.parse_title_page(FIXTURE.read_text(encoding="utf-8"))

    assert page is not None
    assert page.title_name.startswith("凶乱令嬢ニア・リストン")
    assert len(page.chapters) == 169
    free = [c for c in page.chapters if scraper.is_free_on_web(c)]
    assert len(free) == 33
    assert free[0] == scraper.Chapter(
        id=210092, name="第1話 - ①", sub_name="", publishing_status=3, status=0
    )


def test_joins_payload_split_across_scripts() -> None:
    html = title_html("作品", Ch(1, "第1話"), Ch(2, "第2話 [前編]"))

    page = scraper.parse_title_page(html)

    assert page is not None
    assert page.title_name == "作品"
    assert [c.id for c in page.chapters] == [1, 2]
    assert page.chapters[1].name == "第2話 [前編]"


@pytest.mark.parametrize(
    "html",
    [
        title_html(None, Ch(1, "第1話")),
        "<html><body>no payload</body></html>",
        title_html("作品").replace('\\"chapters\\"', '\\"other\\"'),
    ],
    ids=["no title name", "no payload", "no chapters"],
)
def test_returns_none_when_page_structure_is_unknown(html: str) -> None:
    assert scraper.parse_title_page(html) is None


@pytest.mark.parametrize(
    ("publishing", "status", "free"),
    [
        (3, 0, True),
        (2, 0, False),
        (1, 0, False),
        # サイトの表示は 0 (近日公開) と 4 (公開終了) を status で判定するが、読めない話は載せない
        (0, 0, False),
        (4, 0, False),
        (None, 0, True),
        (None, 1, False),
    ],
    ids=["free", "ticket", "coin", "coming soon", "ended", "legacy free", "legacy consume"],
)
def test_is_free_on_web(publishing: int | None, status: int, *, free: bool) -> None:
    chapter = scraper.Chapter(
        id=1, name="n", sub_name="", publishing_status=publishing, status=status
    )
    assert scraper.is_free_on_web(chapter) is free


@pytest.mark.parametrize(
    ("sub_name", "name", "expected"),
    [
        ("第1話", "運命の出会い", "第1話 運命の出会い"),
        ("", "第1話 - ①", "第1話 - ①"),
    ],
)
def test_chapter_title(sub_name: str, name: str, expected: str) -> None:
    chapter = scraper.Chapter(id=1, name=name, sub_name=sub_name, publishing_status=3, status=0)
    assert scraper.chapter_title(chapter) == expected
