"""main() の通し。8 社ぶんのフィクスチャを requests_mock で返して結線を確かめる。"""

import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from requests_mock import Mocker

from sites.free_only import scraper


def _fixture_name(publisher: scraper.Publisher) -> str:
    return publisher.parse.__name__.removeprefix("parse_")


@pytest.fixture
def all_publishers_served(requests_mock: Mocker, fixture_html: Callable[[str], str]) -> Mocker:
    for publisher in scraper.PUBLISHERS:
        requests_mock.get(publisher.list_url, text=fixture_html(_fixture_name(publisher)))
    return requests_mock


def read(output: Path, name: str) -> str:
    return (output / name).read_text(encoding="utf-8")


@pytest.mark.usefixtures("all_publishers_served")
def test_writes_both_outputs_for_every_publisher(
    tmp_path: Path, expected_series: dict[str, list[list[str]]]
) -> None:
    scraper.main(output_dir=tmp_path)

    feed = read(tmp_path, "rss.xml")
    index = read(tmp_path, "index.html")
    total = sum(len(v) for v in expected_series.values())
    assert feed.count("<entry>") == total
    assert feed.count("?free_only=1") == total
    for publisher in scraper.PUBLISHERS:
        assert f"<h2>{publisher.label}</h2>" in index


def test_ssl_verify_env_var_reaches_the_request(
    tmp_path: Path, all_publishers_served: Mocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SSL_VERIFY", "False")
    scraper.main(output_dir=tmp_path)
    assert all_publishers_served.last_request is not None
    assert all_publishers_served.last_request.verify is False


def test_one_broken_publisher_does_not_stop_the_others(
    tmp_path: Path, all_publishers_served: Mocker, caplog: pytest.LogCaptureFixture
) -> None:
    # 1 社壊れても残りの配信は続ける
    broken = scraper.PUBLISHERS[0]
    all_publishers_served.get(broken.list_url, status_code=500, text="boom")

    scraper.main(output_dir=tmp_path)

    assert f"{broken.label}: 取得失敗" in caplog.text
    index = read(tmp_path, "index.html")
    assert f"<h2>{broken.label}</h2>" not in index
    assert f"<h2>{scraper.PUBLISHERS[1].label}</h2>" in index


def test_zero_hits_are_annotated_for_actions(
    tmp_path: Path,
    all_publishers_served: Mocker,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 1 社の 0 件は run を落とさないので、Actions のアノテーションが唯一の可視化経路
    silent = scraper.PUBLISHERS[5]
    all_publishers_served.get(silent.list_url, text="<html><body></body></html>")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    scraper.main(output_dir=tmp_path)

    assert f"::warning title={silent.label}::0 件" in capsys.readouterr().out
    assert f"<h2>{silent.label}</h2>" in read(tmp_path, "index.html")


@pytest.mark.usefixtures("all_publishers_served")
def test_healthy_run_emits_no_warnings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    scraper.main(output_dir=tmp_path)
    assert "::warning" not in capsys.readouterr().out
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_fails_without_writing_when_no_publisher_yields_series(
    tmp_path: Path, all_publishers_served: Mocker
) -> None:
    # 単一フィード型は seed を持たない。空の rss.xml を書くと deploy で既存の
    # 購読カタログが空に上書きされるので、run ごと落として前回の deploy を残す
    for publisher in scraper.PUBLISHERS:
        all_publishers_served.get(publisher.list_url, status_code=403)

    with pytest.raises(RuntimeError, match="0 件"):
        scraper.main(output_dir=tmp_path)
    assert not (tmp_path / "rss.xml").exists()
    assert not (tmp_path / "index.html").exists()
