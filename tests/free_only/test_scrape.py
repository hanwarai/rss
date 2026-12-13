"""取得と失敗の分類。

scrape() の戻り値は 3 状態ある: 件数のあるリスト / 空リスト (selector 脱落) /
None (取得失敗)。report() がこの 3 つを別のメッセージに振り分けるので、
ここが崩れると障害の切り分けができなくなる。
"""

from collections.abc import Callable

import pytest
import requests
from requests_mock import Mocker

from sites.free_only import scraper

URL = "https://example.test/series"


def _echo(html: str) -> list[scraper.Series]:
    return [scraper.Series("1", html.strip())]


def _publisher(parse: Callable[[str], list[scraper.Series]] = _echo) -> scraper.Publisher:
    return scraper.Publisher(
        label="テスト出版社", list_url=URL, feed_host="https://example.test", parse=parse
    )


def test_fetch_returns_the_body(requests_mock: Mocker) -> None:
    requests_mock.get(URL, text="<html>ok</html>")
    assert scraper.fetch(scraper.new_session(), URL) == "<html>ok</html>"


def test_fetch_sends_an_empty_user_agent(requests_mock: Mocker) -> None:
    # 上流が既定の python-requests UA を弾くため空文字を送っている
    requests_mock.get(URL, request_headers={"User-Agent": ""}, text="ok")
    assert scraper.fetch(scraper.new_session(), URL) == "ok"


def test_fetch_raises_on_http_error(requests_mock: Mocker) -> None:
    # エラーページを HTML として食うと 0 件になり「selector が外れた」と誤診する
    requests_mock.get(URL, status_code=503, text="<html>maintenance</html>")
    with pytest.raises(requests.HTTPError):
        scraper.fetch(scraper.new_session(), URL)


def test_scrape_returns_parsed_series(requests_mock: Mocker) -> None:
    requests_mock.get(URL, text="body")
    assert scraper.scrape(scraper.new_session(), _publisher()) == [scraper.Series("1", "body")]


def test_scrape_returns_empty_list_when_selector_matches_nothing(requests_mock: Mocker) -> None:
    requests_mock.get(URL, text="body")
    assert scraper.scrape(scraper.new_session(), _publisher(parse=lambda _: [])) == []


def test_scrape_returns_none_on_http_error(
    requests_mock: Mocker, caplog: pytest.LogCaptureFixture
) -> None:
    requests_mock.get(URL, status_code=500, text="boom")
    assert scraper.scrape(scraper.new_session(), _publisher()) is None
    assert "テスト出版社: HTTPError" in caplog.text


def test_scrape_returns_none_on_connection_error(
    requests_mock: Mocker, caplog: pytest.LogCaptureFixture
) -> None:
    requests_mock.get(URL, exc=requests.ConnectionError("unreachable"))
    assert scraper.scrape(scraper.new_session(), _publisher()) is None
    assert "テスト出版社: ConnectionError" in caplog.text
    assert "unreachable" in caplog.text


def test_scrape_returns_none_when_a_required_element_is_missing(
    requests_mock: Mocker, caplog: pytest.LogCaptureFixture
) -> None:
    # 途中で 1 件でも壊れていたら、その出版社は部分結果ではなく取得失敗にする
    def parse(_: str) -> list[scraper.Series]:
        msg = "<h4> が見つからない"
        raise LookupError(msg)

    requests_mock.get(URL, text="body")
    assert scraper.scrape(scraper.new_session(), _publisher(parse=parse)) is None
    assert "テスト出版社: LookupError" in caplog.text


def test_collect_keeps_publisher_order(requests_mock: Mocker) -> None:
    first = _publisher()
    second = scraper.Publisher(
        label="2 社目",
        list_url="https://other.test/series",
        feed_host="https://other.test",
        parse=lambda _: [],
    )
    requests_mock.get(URL, text="a")
    requests_mock.get("https://other.test/series", text="b")
    assert scraper.collect(scraper.new_session(), [first, second]) == [
        (first, [scraper.Series("1", "a")]),
        (second, []),
    ]
