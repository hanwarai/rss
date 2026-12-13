from pathlib import Path

import pytest
import requests_mock as rm_module

from sites.to_corona_ex import scraper

from .api import comic, serve_comic, serve_episodes

COMIC_A = "20000000051070"
COMIC_B = "211071952863415"


@pytest.fixture
def feeds_dir(tmp_path: Path) -> Path:
    return tmp_path / "feeds"


def write_feed_csv(tmp_path: Path, *comic_ids: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text("".join(f"{comic_id}\n" for comic_id in comic_ids), encoding="utf-8")
    return path


def seed(feeds_dir: Path, comic_id: str, title: str) -> None:
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / f"{comic_id}.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>',
        encoding="utf-8",
    )


def read_index(feeds_dir: Path) -> str:
    return (feeds_dir / "index.html").read_text(encoding="utf-8")


def test_one_failing_comic_does_not_stop_the_others(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    # 旧版は 1 作品の失敗で run ごと落ち、残りの作品も更新されなかった
    serve_comic(requests_mock, COMIC_A, status_code=503)
    serve_comic(requests_mock, COMIC_B, json=comic(COMIC_B, "作品B"))
    serve_episodes(requests_mock, json={"resources": []})
    seed(feeds_dir, COMIC_A, "作品A")

    scraper.main(feed_list=write_feed_csv(tmp_path, COMIC_A, COMIC_B), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert f'<a href="{COMIC_A}.xml">作品A</a>' in index
    assert f'<a href="{COMIC_B}.xml">作品B</a>' in index
    assert index.index("作品A") < index.index("作品B")


def test_fails_without_writing_index_when_nothing_survives(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    serve_comic(requests_mock, COMIC_A, status_code=403)

    with pytest.raises(ValueError, match="空"):
        scraper.main(feed_list=write_feed_csv(tmp_path, COMIC_A), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_bundled_feed_csv_has_only_valid_ids() -> None:
    comic_ids = [
        line.strip()
        for line in scraper.FEED_LIST_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert comic_ids
    assert all(scraper.FEED_ID_RE.fullmatch(comic_id) for comic_id in comic_ids)
