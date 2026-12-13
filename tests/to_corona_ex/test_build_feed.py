from pathlib import Path

import pytest
import requests
import requests_mock as rm_module

from sites.to_corona_ex import scraper

from .api import comic, episode, serve_comic, serve_episodes

COMIC_ID = "20000000051070"


def build(tmp_path: Path) -> str | None:
    return scraper.build_feed(scraper.new_session(), COMIC_ID, tmp_path)


def read_feed(tmp_path: Path) -> str:
    return (tmp_path / f"{COMIC_ID}.xml").read_text(encoding="utf-8")


def test_writes_free_episodes(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    serve_comic(requests_mock, COMIC_ID, json=comic(COMIC_ID, "作品名"))
    serve_episodes(
        requests_mock,
        json={"resources": [episode("278490596037239", "第57話", "2026-10-22T11:00:00.000+09:00")]},
    )

    assert build(tmp_path) == "作品名"

    xml = read_feed(tmp_path)
    assert "<title>作品名</title>" in xml
    assert "<title>第57話</title>" in xml
    assert 'href="https://to-corona-ex.com/episodes/278490596037239"' in xml
    assert "<id>278490596037239</id>" in xml
    assert "<updated>2026-10-22T11:00:00+09:00</updated>" in xml
    assert "あらすじ" in xml


def test_asks_for_latest_free_episodes(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    serve_comic(requests_mock, COMIC_ID, json=comic(COMIC_ID))
    episodes = serve_episodes(requests_mock, json={"resources": []})

    build(tmp_path)

    assert episodes.last_request is not None
    assert episodes.last_request.qs == {
        "comic_id": [COMIC_ID],
        "episode_status": ["free_viewing"],
        "limit": ["5"],
        "order": ["desc"],
        "sort": ["episode_order"],
    }


@pytest.mark.parametrize("failing", ["comic", "episodes"])
def test_keeps_seeded_feed_when_api_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path, failing: str
) -> None:
    # 旧版は応答を確かめずに書いていた。失敗を素通しすると title=None の空フィードで seed を潰す
    seeded = tmp_path / f"{COMIC_ID}.xml"
    seeded.write_text("seeded", encoding="utf-8")
    if failing == "comic":
        serve_comic(requests_mock, COMIC_ID, status_code=500, json={"error": "boom"})
    else:
        serve_comic(requests_mock, COMIC_ID, json=comic(COMIC_ID))
        serve_episodes(requests_mock, status_code=403, json={"error": "forbidden"})

    with pytest.raises(requests.HTTPError):
        build(tmp_path)
    assert seeded.read_text(encoding="utf-8") == "seeded"


def test_returns_none_when_comic_has_no_title(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    serve_comic(requests_mock, COMIC_ID, json=comic(COMIC_ID, title=None))
    serve_episodes(requests_mock, json={"resources": []})

    assert build(tmp_path) is None
    assert not (tmp_path / f"{COMIC_ID}.xml").exists()
