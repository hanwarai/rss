from pathlib import Path
from typing import Any

import requests_mock as rm_module

from sites.manga_one import scraper

FIXTURES = Path(__file__).parent / "fixtures"


def mock_work(
    requests_mock: rm_module.Mocker,
    title_id: str,
    chapter_id: str,
    **kwargs: Any,  # noqa: ANN401
) -> None:
    if not kwargs:
        kwargs = {"content": (FIXTURES / f"{title_id}_{chapter_id}.bin").read_bytes()}
    requests_mock.post(scraper.viewer_api_url(title_id, chapter_id), **kwargs)


def test_real_response_keeps_only_free_chapters(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    # 1924『日本三國』の実応答。70 章中 23 章が無料
    mock_work(requests_mock, "1924", "344436")

    title = scraper.build_feed_for_work(scraper.new_session(), "1924", "344436", tmp_path)

    assert title == "日本三國"
    xml = (tmp_path / "1924.xml").read_text(encoding="utf-8")
    assert xml.count("<entry>") == 23
    assert '<link href="https://manga-one.com/manga/1924/chapter/344436"' in xml
    assert '<link href="https://manga-one.com/manga/1924/chapter/174463"' in xml  # 第1話
    assert "第1話" in xml
    assert "342813" not in xml  # 第48話は有料
    # 日付順。chapter_id 順だと 353341 (7巻PR、4/1) が 344436 (第49話、4/15) より先に来る
    assert xml.index("344436") < xml.index("353341") < xml.index("174463")


def test_sends_empty_json_post(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    mock_work(requests_mock, "659", "353965")

    assert scraper.build_feed_for_work(scraper.new_session(), "659", "353965", tmp_path) == (
        "ケンガンオメガ"
    )

    request = requests_mock.last_request
    assert request is not None
    assert request.method == "POST"
    assert request.body == b"{}"
    assert request.headers["Content-Type"] == "application/json"
    xml = (tmp_path / "659.xml").read_text(encoding="utf-8")
    assert "353965" in xml
    assert "354409" not in xml  # 第353話は有料


def test_failed_response_writes_nothing_even_with_readable_body(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    body = (FIXTURES / "1924_344436.bin").read_bytes()
    mock_work(requests_mock, "1924", "344436", status_code=503, content=body)

    assert scraper.build_feed_for_work(scraper.new_session(), "1924", "344436", tmp_path) is None
    assert not (tmp_path / "1924.xml").exists()


def test_unreadable_body_writes_nothing(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    mock_work(requests_mock, "1924", "344436", content=b"\xff\xff garbage")

    assert scraper.build_feed_for_work(scraper.new_session(), "1924", "344436", tmp_path) is None
    assert not (tmp_path / "1924.xml").exists()


def test_body_without_work_writes_nothing(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    # protobuf としては読めるが、作品情報 (field 5) が無い
    mock_work(requests_mock, "1924", "344436", content=b"\x08\x01")

    assert scraper.build_feed_for_work(scraper.new_session(), "1924", "344436", tmp_path) is None
    assert not (tmp_path / "1924.xml").exists()
