import json
from pathlib import Path

import pytest
import requests
import requests_mock as rm_module

from sites.magazinepocket import scraper

FEED_ID = "01153"
TITLE_URL = scraper.title_url(FEED_ID)
NUXT_WITH_EPISODES: list[object] = [{"episode_id_list": 1}, [2], 42]


def title_page(
    title: str = "テスト作品",
    *,
    nuxt: list[object] | None = None,
    description: str = "あらすじ本文",
    image: str = "https://example.com/cover.jpg",
) -> str:
    payload = json.dumps(NUXT_WITH_EPISODES if nuxt is None else nuxt)
    return (
        f"<html><body><h1>{title}</h1>"
        f'<div class="p-episode__comic-description">{description}</div>'
        f'<div class="p-episode__comic-img"><img src="{image}"></div>'
        f'<script id="__NUXT_DATA__">{payload}</script></body></html>'
    )


def api_episode(episode_id: int, name: str, point: int = 0) -> dict[str, object]:
    return {
        "episode_id": episode_id,
        "point": point,
        "episode_name": name,
        "start_time": "2026-04-01 10:00:00",
    }


def build(tmp_path: Path) -> str | None:
    return scraper.build_feed_for_title(scraper.new_session(), FEED_ID, tmp_path)


def read_feed(tmp_path: Path) -> str:
    return (tmp_path / f"{FEED_ID}.xml").read_text(encoding="utf-8")


def test_writes_only_free_episodes(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    requests_mock.get(TITLE_URL, text=title_page("連載中"))
    requests_mock.post(
        scraper.API_URL,
        json={"episode_list": [api_episode(42, "第1話"), api_episode(43, "第2話", point=50)]},
    )

    assert build(tmp_path) == "連載中"

    xml = read_feed(tmp_path)
    assert "<title>第1話</title>" in xml
    assert "第2話" not in xml
    assert f'href="{TITLE_URL}/episode/42"' in xml
    # 公開中の購読者の既読と突き合わせるため、entry の id は素の話 ID のまま変えない
    assert "<id>42</id>" in xml
    assert "あらすじ本文" in xml


def test_start_time_is_japan_time(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    requests_mock.get(TITLE_URL, text=title_page())
    requests_mock.post(scraper.API_URL, json={"episode_list": [api_episode(42, "第1話")]})

    build(tmp_path)

    assert "<updated>2026-04-01T10:00:00+09:00</updated>" in read_feed(tmp_path)


def test_keeps_seeded_feed_when_episode_api_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    # API が落ちたときに空のフィードを書くと、seed 済みの話を購読者から消してしまう
    seeded = tmp_path / f"{FEED_ID}.xml"
    seeded.write_text("seeded", encoding="utf-8")
    requests_mock.get(TITLE_URL, text=title_page())
    requests_mock.post(scraper.API_URL, status_code=500)

    with pytest.raises(requests.HTTPError):
        build(tmp_path)
    assert seeded.read_text(encoding="utf-8") == "seeded"


@pytest.mark.parametrize(
    "nuxt",
    [[{"other": 1}], [{"episode_id_list": 1}, []]],
    ids=["key missing", "empty list"],
)
def test_returns_none_without_episode_ids(
    requests_mock: rm_module.Mocker, tmp_path: Path, nuxt: list[object]
) -> None:
    # NUXT_DATA の構造が変わったときに、空のフィードで seed を潰さない
    requests_mock.get(TITLE_URL, text=title_page(nuxt=nuxt))
    api = requests_mock.post(scraper.API_URL, json={"episode_list": []})

    assert build(tmp_path) is None
    assert not api.called
    assert not (tmp_path / f"{FEED_ID}.xml").exists()


@pytest.mark.parametrize(
    "html",
    [
        "<html><body><h1>タイトル</h1></body></html>",
        '<html><body><script id="__NUXT_DATA__">[]</script></body></html>',
        '<html><body><h1>タイトル</h1><script id="__NUXT_DATA__"></script></body></html>',
    ],
    ids=["no nuxt", "no h1", "empty nuxt"],
)
def test_returns_none_on_unexpected_page(
    requests_mock: rm_module.Mocker, tmp_path: Path, html: str
) -> None:
    requests_mock.get(TITLE_URL, text=html)

    assert build(tmp_path) is None
    assert not (tmp_path / f"{FEED_ID}.xml").exists()


def test_returns_none_on_http_error(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    # Nuxt のエラーページも NUXT_DATA と h1 を持つ。本文が読めても作品ページとして扱わない
    requests_mock.get(TITLE_URL, status_code=404, text=title_page("ページが見つかりません"))
    requests_mock.post(scraper.API_URL, json={"episode_list": []})

    assert build(tmp_path) is None
    assert not (tmp_path / f"{FEED_ID}.xml").exists()


def test_tolerates_missing_description_and_image(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    html = (
        "<html><body><h1>最小構成</h1>"
        f'<script id="__NUXT_DATA__">{json.dumps(NUXT_WITH_EPISODES)}</script></body></html>'
    )
    requests_mock.get(TITLE_URL, text=html)
    requests_mock.post(scraper.API_URL, json={"episode_list": []})

    assert build(tmp_path) == "最小構成"
