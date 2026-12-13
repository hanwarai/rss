from pathlib import Path

import pytest
import requests
import requests_mock as rm_module

from rsskit import create_session
from sites.comic_walker.scraper import FEED_LIST_PATH, WORK_CODE_RE, build_feed_for_work, main
from sites.comic_walker.scraper import detail_url as url

from .pages import detail_html

WORK_A = "KC_003921_S"
WORK_B = "KC_000455_S"


@pytest.fixture
def feeds_dir(tmp_path: Path) -> Path:
    return tmp_path / "feeds"


def write_feed_csv(tmp_path: Path, *work_codes: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text("".join(f"{code}\n" for code in work_codes), encoding="utf-8")
    return path


def seed(requests_mock: rm_module.Mocker, feeds_dir: Path, work_code: str, title: str) -> str:
    # 公開中のフィードを curl で取ってきた状態を、自前の生成物で再現する
    requests_mock.get(url(work_code), text=detail_html(title=title))
    build_feed_for_work(create_session(), work_code, feeds_dir)
    requests_mock.reset()
    return (feeds_dir / f"{work_code}.xml").read_text(encoding="utf-8")


def read_index(feeds_dir: Path) -> str:
    return (feeds_dir / "index.html").read_text(encoding="utf-8")


def test_keeps_seeded_work_in_index_when_fetch_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    seeded = seed(requests_mock, feeds_dir, WORK_B, "転生したらスライムだった件")
    requests_mock.get(url(WORK_A), text=detail_html(title="魔術師クノンは見えている"))
    requests_mock.get(url(WORK_B), status_code=500)

    main(feed_list=write_feed_csv(tmp_path, WORK_A, WORK_B), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert f'<a href="{WORK_A}.xml">魔術師クノンは見えている</a>' in index
    assert f'<a href="{WORK_B}.xml">転生したらスライムだった件</a>' in index
    # seed した XML は上書きされず、購読者の feed URL は 404 にならない
    assert (feeds_dir / f"{WORK_B}.xml").read_text(encoding="utf-8") == seeded


def test_drops_work_with_neither_fetch_nor_seed(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(url(WORK_A), text=detail_html(title="魔術師クノンは見えている"))
    requests_mock.get(url(WORK_B), status_code=500)

    main(feed_list=write_feed_csv(tmp_path, WORK_A, WORK_B), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert f'<a href="{WORK_A}.xml">' in index
    assert f'<a href="{WORK_B}.xml">' not in index


def test_keeps_feed_csv_order(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(url(WORK_A), text=detail_html(title="あとに書いた方"))
    requests_mock.get(url(WORK_B), text=detail_html(title="さきに書いた方"))

    main(feed_list=write_feed_csv(tmp_path, WORK_B, WORK_A), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert index.index("さきに書いた方") < index.index("あとに書いた方")


def test_continues_past_unexpected_page_structure(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    # queries の要素が dict でない。1 作品の想定外で残りの作品まで止めない
    broken = (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props": {"pageProps": {"dehydratedState": {"queries": ["x"]}}}}</script>'
    )
    requests_mock.get(url(WORK_A), text=broken)
    requests_mock.get(url(WORK_B), text=detail_html(title="正常な作品"))

    main(feed_list=write_feed_csv(tmp_path, WORK_A, WORK_B), feeds_dir=feeds_dir)

    assert "正常な作品" in read_index(feeds_dir)


def test_continues_past_connection_error(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(url(WORK_A), exc=requests.exceptions.ConnectionError)
    requests_mock.get(url(WORK_B), text=detail_html(title="正常な作品"))

    main(feed_list=write_feed_csv(tmp_path, WORK_A, WORK_B), feeds_dir=feeds_dir)

    assert "正常な作品" in read_index(feeds_dir)


def test_fails_without_writing_index_when_nothing_survives(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    # 上流も seed も全滅。exit 0 で空の index を deploy させない
    requests_mock.get(url(WORK_A), status_code=500)
    requests_mock.get(url(WORK_B), status_code=403)

    with pytest.raises(ValueError, match="空"):
        main(feed_list=write_feed_csv(tmp_path, WORK_A, WORK_B), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_bundled_feed_csv_has_only_valid_work_codes() -> None:
    rows = [line.strip() for line in FEED_LIST_PATH.read_text(encoding="utf-8").splitlines()]
    work_codes = [row for row in rows if row]
    assert work_codes
    assert all(WORK_CODE_RE.fullmatch(code) for code in work_codes)
