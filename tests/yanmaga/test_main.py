from pathlib import Path

import pytest
import requests_mock as rm_module

from sites.yanmaga.scraper import FEED_ID_RE, FEED_LIST_PATH, comic_url, main

from .pages import comic_page, episode

SLUG_A = "%E3%83%91%E3%83%AA%E3%83%94"
SLUG_B = "%E3%81%AD%E3%81%9A%E3%81%BF"


@pytest.fixture
def feeds_dir(tmp_path: Path) -> Path:
    return tmp_path / "feeds"


def write_feed_csv(tmp_path: Path, *rows: tuple[str, str]) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text("".join(f"{feed_id},{slug}\n" for feed_id, slug in rows), encoding="utf-8")
    return path


def seed(feeds_dir: Path, feed_id: str, title: str) -> None:
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / f"{feed_id}.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>',
        encoding="utf-8",
    )


def read_index(feeds_dir: Path) -> str:
    return (feeds_dir / "index.html").read_text(encoding="utf-8")


def test_lists_works_by_their_page_title(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    # seed から読み戻した作品と表示を揃えるため、index もフィードの作品名を使う
    requests_mock.get(comic_url(SLUG_A), text=comic_page("パリピ孔明", [episode("e1")]))

    main(feed_list=write_feed_csv(tmp_path, ("paripi", SLUG_A)), feeds_dir=feeds_dir)

    assert '<a href="paripi.xml">パリピ孔明</a>' in read_index(feeds_dir)


def test_keeps_seeded_work_and_continues_past_http_error(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(comic_url(SLUG_A), status_code=500)
    requests_mock.get(comic_url(SLUG_B), text=comic_page("ねずみロワイアル", [episode("e1")]))
    seed(feeds_dir, "paripi", "パリピ孔明")

    main(
        feed_list=write_feed_csv(tmp_path, ("paripi", SLUG_A), ("nezumi", SLUG_B)),
        feeds_dir=feeds_dir,
    )

    index = read_index(feeds_dir)
    assert '<a href="paripi.xml">パリピ孔明</a>' in index
    assert '<a href="nezumi.xml">ねずみロワイアル</a>' in index


def test_drops_work_with_neither_fetch_nor_seed(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(comic_url(SLUG_A), text="<html>maintenance</html>")
    requests_mock.get(comic_url(SLUG_B), text=comic_page("ねずみロワイアル", [episode("e1")]))

    main(
        feed_list=write_feed_csv(tmp_path, ("paripi", SLUG_A), ("nezumi", SLUG_B)),
        feeds_dir=feeds_dir,
    )

    index = read_index(feeds_dir)
    assert "paripi.xml" not in index
    assert "nezumi.xml" in index


def test_keeps_feed_csv_order(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(comic_url(SLUG_A), text=comic_page("あとに書いた方"))
    requests_mock.get(comic_url(SLUG_B), text=comic_page("さきに書いた方"))

    main(
        feed_list=write_feed_csv(tmp_path, ("b", SLUG_B), ("a", SLUG_A)),
        feeds_dir=feeds_dir,
    )

    index = read_index(feeds_dir)
    assert index.index("さきに書いた方") < index.index("あとに書いた方")


def test_fails_without_writing_index_when_nothing_survives(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(comic_url(SLUG_A), status_code=403)

    with pytest.raises(ValueError, match="空"):
        main(feed_list=write_feed_csv(tmp_path, ("paripi", SLUG_A)), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_bundled_feed_csv_rows_are_valid() -> None:
    rows = [line.split(",") for line in FEED_LIST_PATH.read_text(encoding="utf-8").splitlines()]
    assert rows
    assert all(len(row) == 2 and FEED_ID_RE.fullmatch(row[0]) for row in rows)
