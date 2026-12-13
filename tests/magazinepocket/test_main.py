import json
from pathlib import Path

import pytest
import requests_mock as rm_module

from sites.magazinepocket import scraper

TITLE_A = "01153"
TITLE_B = "01524"


@pytest.fixture
def feeds_dir(tmp_path: Path) -> Path:
    return tmp_path / "feeds"


def write_feed_csv(tmp_path: Path, *feed_ids: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text("".join(f"{feed_id}\n" for feed_id in feed_ids), encoding="utf-8")
    return path


def serve_title(m: rm_module.Mocker, feed_id: str, title: str) -> None:
    nuxt = json.dumps([{"episode_id_list": 1}, [2], int(feed_id)])
    page = f'<h1>{title}</h1><script id="__NUXT_DATA__">{nuxt}</script>'
    m.get(scraper.title_url(feed_id), text=f"<html><body>{page}</body></html>")


def seed(feeds_dir: Path, feed_id: str, title: str) -> None:
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / f"{feed_id}.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>',
        encoding="utf-8",
    )


def read_index(feeds_dir: Path) -> str:
    return (feeds_dir / "index.html").read_text(encoding="utf-8")


def test_keeps_seeded_title_when_episode_api_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    serve_title(requests_mock, TITLE_A, "作品A")
    serve_title(requests_mock, TITLE_B, "作品B")
    requests_mock.post(scraper.API_URL, status_code=503)
    seed(feeds_dir, TITLE_A, "作品A")

    scraper.main(feed_list=write_feed_csv(tmp_path, TITLE_A, TITLE_B), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert f'<a href="{TITLE_A}.xml">作品A</a>' in index
    assert f"{TITLE_B}.xml" not in index


def test_keeps_feed_csv_order(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    serve_title(requests_mock, TITLE_A, "あとに書いた方")
    serve_title(requests_mock, TITLE_B, "さきに書いた方")
    requests_mock.post(scraper.API_URL, json={"episode_list": []})

    scraper.main(feed_list=write_feed_csv(tmp_path, TITLE_B, TITLE_A), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert index.index("さきに書いた方") < index.index("あとに書いた方")


def test_fails_without_writing_index_when_nothing_survives(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(scraper.title_url(TITLE_A), status_code=403)

    with pytest.raises(ValueError, match="空"):
        scraper.main(feed_list=write_feed_csv(tmp_path, TITLE_A), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_bundled_feed_csv_has_only_valid_ids() -> None:
    feed_ids = [
        line.strip()
        for line in scraper.FEED_LIST_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert feed_ids
    assert all(scraper.FEED_ID_RE.fullmatch(feed_id) for feed_id in feed_ids)
