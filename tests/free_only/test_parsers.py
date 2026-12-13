"""出版社ごとの parse_* が実サイトの HTML をどう読むかを固定する。

fixtures/*.html は各シリーズ一覧ページから一致要素を 3 件だけ切り出した実物で、
fixtures/expected.json がそこから読めるべき (series_id, title)。手書き HTML ではなく
実物を使うのは、上流が CSS Modules 化してセレクタが黙って外れる ―― 実際に
コミックガルドで起きた ―― のがこのサイト唯一の障害モードだから。
フィクスチャを貼り替えたら expected.json も貼り替える。

出版社を足すときは、一覧ページから一致要素を 3 件 (セレクタが要るなら外側の要素ごと)
切り出して fixtures/{name}.html に置き、expected.json と下の PARSERS に足す。
"""

from collections.abc import Callable

import pytest

from sites.free_only import scraper

Parser = Callable[[str], list[scraper.Series]]

PARSERS: list[tuple[str, Parser]] = [
    ("comic_days", scraper.parse_comic_days),
    ("shonenjumpplus", scraper.parse_shonenjumpplus),
    ("sunday_webry", scraper.parse_sunday_webry),
    ("tonarinoyj", scraper.parse_tonarinoyj),
    ("kuragebunch", scraper.parse_kuragebunch),
    ("comic_gardo", scraper.parse_comic_gardo),
    ("comic_action", scraper.parse_comic_action),
    ("comic_earthstar", scraper.parse_comic_earthstar),
]


def test_every_publisher_has_a_parser_test() -> None:
    # PUBLISHERS に足したのにテストを足し忘れる事故を防ぐ
    assert {parser for _, parser in PARSERS} == {p.parse for p in scraper.PUBLISHERS}


@pytest.mark.parametrize(("name", "parser"), PARSERS)
def test_parses_series_from_real_html(
    name: str,
    parser: Parser,
    fixture_html: Callable[[str], str],
    expected_series: dict[str, list[list[str]]],
) -> None:
    parsed = parser(fixture_html(name))
    assert [[s.series_id, s.title] for s in parsed] == expected_series[name]


@pytest.mark.parametrize("parser", [p for _, p in PARSERS], ids=[n for n, _ in PARSERS])
def test_returns_empty_when_selector_matches_nothing(parser: Parser) -> None:
    # セレクタが外れたら例外ではなく 0 件。report() がこれを警告に変える
    assert parser("<!doctype html><html><body><ul></ul></body></html>") == []


def test_comic_gardo_finds_the_id_class_among_hashed_ones() -> None:
    # 現行の li は s{id} 1 つだけだが、ハッシュ付きクラスが後ろに増えても id を取り違えない
    html = '<ul><li class="s123 SeriesListItem_item__x9"><h5>作品</h5></li></ul>'
    assert scraper.parse_comic_gardo(html) == [scraper.Series("123", "作品")]


@pytest.mark.parametrize(("name", "parser"), PARSERS)
def test_deduplicates_series_listed_twice(
    name: str,
    parser: Parser,
    fixture_html: Callable[[str], str],
    expected_series: dict[str, list[list[str]]],
) -> None:
    # おすすめ枠と五十音順枠のように同じシリーズが 2 度出ても 1 件にする
    html = fixture_html(name)
    parsed = parser(html + html)
    assert [[s.series_id, s.title] for s in parsed] == expected_series[name]


@pytest.mark.parametrize(("name", "parser"), PARSERS)
def test_series_ids_are_usable_in_a_feed_url(
    name: str,
    parser: Parser,
    fixture_html: Callable[[str], str],
) -> None:
    for series in parser(fixture_html(name)):
        assert series.series_id
        assert "/" not in series.series_id
        assert "%" not in series.series_id
        assert series.title == series.title.strip()
        assert series.title
