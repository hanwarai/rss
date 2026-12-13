from pathlib import Path

import pytest
import requests_mock as rm_module

from rsskit import read_feed_rows
from sites.manga_one import scraper

from .test_build_feed import mock_work


def write_feed_list(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text(body, encoding="utf-8")
    return path


def test_writes_feeds_and_index(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    mock_work(requests_mock, "1924", "344436")
    mock_work(requests_mock, "659", "353965")
    feeds = tmp_path / "feeds"

    scraper.main(feed_list=write_feed_list(tmp_path, "1924,344436\n659,353965\n"), feeds_dir=feeds)

    html = (feeds / "index.html").read_text(encoding="utf-8")
    assert '<a href="1924.xml">日本三國</a>' in html
    assert '<a href="659.xml">ケンガンオメガ</a>' in html
    assert "https://hanwarai.github.io/manga-one-rss/1924.xml" in html
    assert html.index("1924.xml") < html.index("659.xml")


def test_skips_row_with_invalid_chapter_id(
    requests_mock: rm_module.Mocker, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mock_work(requests_mock, "1924", "344436")
    feeds = tmp_path / "feeds"

    scraper.main(feed_list=write_feed_list(tmp_path, "1924,344436\n659,abc\n"), feeds_dir=feeds)

    assert [r.url for r in requests_mock.request_history] == [
        scraper.viewer_api_url("1924", "344436")
    ]
    assert "invalid chapter id" in caplog.text
    assert '<a href="659.xml">' not in (feeds / "index.html").read_text(encoding="utf-8")


def test_one_failing_work_does_not_stop_the_rest(
    requests_mock: rm_module.Mocker, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mock_work(requests_mock, "659", "353965", exc=RuntimeError("boom"))
    mock_work(requests_mock, "1924", "344436")
    feeds = tmp_path / "feeds"

    scraper.main(feed_list=write_feed_list(tmp_path, "659,353965\n1924,344436\n"), feeds_dir=feeds)

    html = (feeds / "index.html").read_text(encoding="utf-8")
    assert '<a href="1924.xml">' in html
    assert '<a href="659.xml">' not in html
    assert "failed to build feed for 659" in caplog.text


def test_seeded_feed_survives_a_failed_fetch(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    feeds = tmp_path / "feeds"
    mock_work(requests_mock, "659", "353965")
    scraper.build_feed_for_work(scraper.new_session(), "659", "353965", feeds)
    seeded = (feeds / "659.xml").read_text(encoding="utf-8")
    requests_mock.reset()
    mock_work(requests_mock, "1924", "344436")
    mock_work(requests_mock, "659", "353965", status_code=500)

    scraper.main(feed_list=write_feed_list(tmp_path, "1924,344436\n659,353965\n"), feeds_dir=feeds)

    assert '<a href="659.xml">ケンガンオメガ</a>' in (feeds / "index.html").read_text(
        encoding="utf-8"
    )
    assert (feeds / "659.xml").read_text(encoding="utf-8") == seeded


def test_nothing_fetched_and_nothing_seeded_stops_before_index(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    mock_work(requests_mock, "1924", "344436", status_code=500)
    feeds = tmp_path / "feeds"

    with pytest.raises(ValueError, match="空"):
        scraper.main(feed_list=write_feed_list(tmp_path, "1924,344436\n"), feeds_dir=feeds)
    assert not (feeds / "index.html").exists()


def test_bundled_feed_list_is_valid() -> None:
    rows = read_feed_rows(scraper.FEED_LIST_PATH, 2, scraper.FEED_ID_RE)
    assert rows
    assert all(scraper.CHAPTER_ID_RE.fullmatch(chapter_id) for _, chapter_id in rows)
