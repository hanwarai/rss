from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests_mock as rm_module
from defusedxml import ElementTree

from sites.manga_up import scraper

from .pages import Ch, title_html

ATOM = "{http://www.w3.org/2005/Atom}"
JST = timezone(timedelta(hours=9))
EARLIER = datetime(2026, 1, 2, 3, 4, 5, tzinfo=JST)
NOW = datetime(2026, 12, 13, 19, 0, tzinfo=JST)
TITLE_ID = "1069"


def entries(path: Path) -> list[dict[str, str]]:
    root = ElementTree.parse(path).getroot()
    return [
        {
            "id": e.findtext(f"{ATOM}id"),
            "title": e.findtext(f"{ATOM}title"),
            "link": e.find(f"{ATOM}link").get("href"),
            "published": e.findtext(f"{ATOM}published"),
        }
        for e in root.findall(f"{ATOM}entry")
    ]


def build(requests_mock: rm_module.Mocker, feeds_dir: Path, html: str, now: datetime) -> str | None:
    requests_mock.get(scraper.title_url(TITLE_ID), text=html)
    return scraper.build_feed_for_title(scraper.new_session(), TITLE_ID, feeds_dir, now=now)


def test_writes_only_free_chapters_in_order(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    html = title_html(
        "作品",
        Ch(10, "第1話"),
        Ch(11, "第2話", publishing=2),
        Ch(12, "おまけ", sub="特別編"),
        Ch(13, "第3話", publishing=1),
    )

    assert build(requests_mock, tmp_path, html, NOW) == "作品"

    root = ElementTree.parse(tmp_path / f"{TITLE_ID}.xml").getroot()
    assert root.findtext(f"{ATOM}title") == "作品"
    assert entries(tmp_path / f"{TITLE_ID}.xml") == [
        {
            "id": "10",
            "title": "第1話",
            "link": "https://www.manga-up.com/titles/1069/chapters/10",
            "published": NOW.isoformat(),
        },
        {
            "id": "12",
            "title": "特別編 おまけ",
            "link": "https://www.manga-up.com/titles/1069/chapters/12",
            "published": NOW.isoformat(),
        },
    ]


def test_keeps_first_seen_date_from_previous_feed(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    # 話に日付が無い。前回のフィードに載っていた話はその日付を引き継ぎ、新しく無料になった話だけ今
    build(requests_mock, tmp_path, title_html("作品", Ch(10, "第1話")), EARLIER)

    build(requests_mock, tmp_path, title_html("作品", Ch(10, "第1話"), Ch(12, "第2話")), NOW)

    published = {e["id"]: e["published"] for e in entries(tmp_path / f"{TITLE_ID}.xml")}
    assert published == {"10": EARLIER.isoformat(), "12": NOW.isoformat()}


def test_ignores_unreadable_previous_feed(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    (tmp_path / f"{TITLE_ID}.xml").write_text("<not xml", encoding="utf-8")

    build(requests_mock, tmp_path, title_html("作品", Ch(10, "第1話")), NOW)

    assert [e["published"] for e in entries(tmp_path / f"{TITLE_ID}.xml")] == [NOW.isoformat()]


def test_error_response_keeps_previous_feed(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    (tmp_path / f"{TITLE_ID}.xml").write_text("previous", encoding="utf-8")
    # 本文が作品ページの形でも、エラー応答なら信用しない (話の一覧が欠けた古い版かもしれない)
    requests_mock.get(
        scraper.title_url(TITLE_ID), status_code=503, text=title_html("作品", Ch(1, "第1話"))
    )

    title = scraper.build_feed_for_title(scraper.new_session(), TITLE_ID, tmp_path, now=NOW)

    assert title is None
    assert (tmp_path / f"{TITLE_ID}.xml").read_text(encoding="utf-8") == "previous"


def test_unknown_page_structure_keeps_previous_feed(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    (tmp_path / f"{TITLE_ID}.xml").write_text("previous", encoding="utf-8")

    assert build(requests_mock, tmp_path, "<html>maintenance</html>", NOW) is None
    assert (tmp_path / f"{TITLE_ID}.xml").read_text(encoding="utf-8") == "previous"
