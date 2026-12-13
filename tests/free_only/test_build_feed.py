"""Atom フィードと index.html 用データの組み立て、書き出し。"""

from io import StringIO
from pathlib import Path

import feedgenerator
from defusedxml import ElementTree

from sites.free_only import scraper

ATOM = "{http://www.w3.org/2005/Atom}"

DAYS = scraper.Publisher(
    label="COMIC DAYS",
    list_url="https://comic-days.com/series",
    feed_host="https://comic-days.com",
    parse=lambda _: [],
)
JUMP = scraper.Publisher(
    label="ジャンプ",
    list_url="https://shonenjumpplus.com/series",
    feed_host="https://shonenjumpplus.com",
    parse=lambda _: [],
)


def _entries(rss: feedgenerator.Atom1Feed) -> list[tuple[str | None, str | None]]:
    buffer = StringIO()
    rss.write(buffer, "utf-8")
    root = ElementTree.fromstring(buffer.getvalue())
    return [
        (entry.find(f"{ATOM}link").get("href"), entry.findtext(f"{ATOM}updated"))
        for entry in root.findall(f"{ATOM}entry")
    ]


def test_feed_url_carries_the_free_only_query() -> None:
    assert DAYS.feed_url("42") == "https://comic-days.com/rss/series/42?free_only=1"


def test_builds_one_entry_per_series() -> None:
    results: scraper.ScrapeResult = [(DAYS, [scraper.Series("1", "あ"), scraper.Series("2", "い")])]
    rss, sites = scraper.build_feed(results)
    assert [link for link, _ in _entries(rss)] == [
        "https://comic-days.com/rss/series/1?free_only=1",
        "https://comic-days.com/rss/series/2?free_only=1",
    ]
    assert sites == [
        {
            "title": "COMIC DAYS",
            "feeds": [
                {"title": "あ", "url": "https://comic-days.com/rss/series/1?free_only=1"},
                {"title": "い", "url": "https://comic-days.com/rss/series/2?free_only=1"},
            ],
        }
    ]


def test_skips_publishers_that_failed_to_load() -> None:
    # 取得失敗した出版社は index.html にも空セクションを作らない
    rss, sites = scraper.build_feed([(DAYS, None), (JUMP, [scraper.Series("9", "う")])])
    assert [link for link, _ in _entries(rss)] == [
        "https://shonenjumpplus.com/rss/series/9?free_only=1"
    ]
    assert [site["title"] for site in sites] == ["ジャンプ"]


def test_keeps_a_publisher_that_returned_nothing() -> None:
    # 0 件は「取得はできた」なので、見出しだけのセクションとして残す
    _, sites = scraper.build_feed([(DAYS, [])])
    assert sites == [{"title": "COMIC DAYS", "feeds": []}]


def test_all_entries_share_the_fixed_updated_date() -> None:
    # 新着通知が目的ではないので、日付が動いてリーダーに再取得させない
    rss, _ = scraper.build_feed([(DAYS, [scraper.Series("1", "あ"), scraper.Series("2", "い")])])
    assert {updated for _, updated in _entries(rss)} == {"2025-01-01T00:00:00Z"}


def test_writes_feed_and_index_creating_the_directory(tmp_path: Path) -> None:
    rss, sites = scraper.build_feed([(DAYS, [scraper.Series("1", "テスト作品")])])
    output = tmp_path / "feeds"
    scraper.write_outputs(rss, sites, output)

    feed = (output / "rss.xml").read_text(encoding="utf-8")
    index = (output / "index.html").read_text(encoding="utf-8")
    assert "https://comic-days.com/rss/series/1?free_only=1" in feed
    assert "テスト作品" in index
    assert "/feed subscribe https://comic-days.com/rss/series/1?free_only=1" in index


def test_index_escapes_series_titles(tmp_path: Path) -> None:
    rss, sites = scraper.build_feed([(DAYS, [scraper.Series("1", "<script>x</script>")])])
    scraper.write_outputs(rss, sites, tmp_path)
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "<script>x</script>" not in index
    assert "&lt;script&gt;" in index
