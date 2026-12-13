from pathlib import Path

import requests_mock as rm_module

from sites.bigcomics import scraper

from .pages import Ep, series_html

SERIES_HASH = "5611422227f8d"
SERIES_URL = scraper.series_url(SERIES_HASH)
FIXTURES = Path(__file__).parent / "fixtures"


def build(tmp_path: Path) -> str | None:
    return scraper.build_feed_for_series(scraper.new_session(), SERIES_HASH, tmp_path)


def read_feed(tmp_path: Path) -> str:
    return (tmp_path / f"{SERIES_HASH}.xml").read_text(encoding="utf-8")


def test_writes_only_free_episodes(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    requests_mock.get(
        SERIES_URL,
        text=series_html(
            "らーめん再遊記",
            Ep("aaa111", "第1杯", "2024/01/01"),
            Ep("bbb222", "第2杯", "2024/01/15", paid=True),
            Ep("ddd444", "第4杯", "2024/02/15", waitfree=True),
            Ep("ccc333", "第3杯", "2024/02/01"),
        ),
    )

    assert build(tmp_path) == "らーめん再遊記"

    xml = read_feed(tmp_path)
    assert "<id>aaa111</id>" in xml
    assert "<id>ccc333</id>" in xml
    assert 'href="https://bigcomics.jp/episodes/aaa111"' in xml
    assert "第2杯" not in xml
    assert "第4杯" not in xml


def test_strips_hidden_prefix_from_title(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    # 「ビッコミの」はスクリーンリーダー向けの接頭辞で、作品名ではない
    requests_mock.get(SERIES_URL, text=series_html("ゴルゴ13"))
    assert build(tmp_path) == "ゴルゴ13"
    assert "<title>ゴルゴ13</title>" in read_feed(tmp_path)


def test_returns_none_on_http_error(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    # 上流の WAF は Actions の IP を 403 で弾く。エラーページを作品ページとして読まない
    requests_mock.get(SERIES_URL, status_code=403, text=series_html("Forbidden"))
    assert build(tmp_path) is None
    assert not (tmp_path / f"{SERIES_HASH}.xml").exists()


def test_returns_none_without_title(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    requests_mock.get(SERIES_URL, text="<html><body>no h1</body></html>")
    assert build(tmp_path) is None
    assert not (tmp_path / f"{SERIES_HASH}.xml").exists()


def test_real_page_yields_only_free_episodes(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    fixture = (FIXTURES / f"{SERIES_HASH}.html").read_text(encoding="utf-8")
    requests_mock.get(SERIES_URL, text=fixture)

    title = build(tmp_path)

    assert title is not None
    assert "らーめん再遊記" in title
    xml = read_feed(tmp_path)
    assert "751ae35fb0c01" in xml  # 第1杯 (無料)
    assert "652d6adda76f0" in xml  # 第136杯 (無料)
    assert "f04c6bf4a5181" not in xml  # 第5杯 (待つと無料)
    assert "5a989dbb3b12d" not in xml  # 第4杯 (待つと無料)
    assert "b23af2d27a7f6" not in xml  # 第138杯 (有料)
