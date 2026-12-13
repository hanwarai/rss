from pathlib import Path

import requests_mock as rm_module

from rsskit import create_session
from sites.yanmaga.scraper import build_feed, comic_url

from .pages import SLUG, comic_page, episode

FEED_ID = "fable"


def build(requests_mock: rm_module.Mocker, tmp_path: Path, html: str) -> str | None:
    requests_mock.get(comic_url(SLUG), text=html)
    return build_feed(create_session(), FEED_ID, SLUG, tmp_path)


def read_feed(tmp_path: Path) -> str:
    return (tmp_path / f"{FEED_ID}.xml").read_text(encoding="utf-8")


def test_comic_url_keeps_slug_encoding() -> None:
    assert comic_url(SLUG) == f"https://yanmaga.jp/comics/{SLUG}"


def test_writes_only_free_episodes(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    html = comic_page(
        "ザ・ファブル",
        [episode("ep1", title="第1話"), episode("ep2", title="第2話", free=False)],
    )

    assert build(requests_mock, tmp_path, html) == "ザ・ファブル"

    xml = read_feed(tmp_path)
    assert "<title>第1話</title>" in xml
    assert "第2話" not in xml
    assert f'href="https://yanmaga.jp/comics/{SLUG}/episodes/ep1"' in xml
    assert "<id>ep1</id>" in xml


def test_dates_are_japan_midnight(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    build(requests_mock, tmp_path, comic_page(episodes=[episode("ep1", date="2026/12/01")]))

    assert "2026-12-01T00:00:00+09:00" in read_feed(tmp_path)


def test_skips_episode_missing_elements(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    # DOM が変わっても、壊れた 1 話だけ飛ばして残りを配信する
    broken = '<div class="mod-episode-public"><span class="mod-episode-point--free"></span></div>'
    html = comic_page(episodes=[broken, episode("ep2")])

    build(requests_mock, tmp_path, html)

    assert "<id>ep2</id>" in read_feed(tmp_path)


def test_returns_none_without_thumbnail(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    assert build(requests_mock, tmp_path, "<html><body>maintenance</body></html>") is None
    assert not (tmp_path / f"{FEED_ID}.xml").exists()


def test_returns_none_without_work_title(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    assert build(requests_mock, tmp_path, comic_page(title="")) is None
    assert not (tmp_path / f"{FEED_ID}.xml").exists()
