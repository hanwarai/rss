from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from playwright.sync_api import Error as PlaywrightError

from sites.alphapolis import scraper

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext

URL = "https://www.alphapolis.co.jp/manga/official/1"


@dataclass
class FakeResponse:
    status: int
    body: str = "<html></html>"

    @property
    def ok(self) -> bool:
        return self.status < 400

    def text(self) -> str:
        return self.body


@dataclass
class FakePage:
    fail: bool
    selectors: list[str] = field(default_factory=list)
    closed: bool = False

    def goto(self, url: str, **_: object) -> None:
        assert url == URL

    def wait_for_selector(self, selector: str, **_: object) -> None:
        self.selectors.append(selector)
        if self.fail:
            msg = "Timeout 30000ms exceeded"
            raise PlaywrightError(msg)

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeContext:
    """attempt ごとに「操作が失敗するか」と「request の応答」を決めておく。"""

    navigation_fails: list[bool]
    responses: list[FakeResponse]
    pages: list[FakePage] = field(default_factory=list)

    def new_page(self) -> FakePage:
        page = FakePage(fail=self.navigation_fails[len(self.pages)])
        self.pages.append(page)
        return page

    @property
    def request(self) -> FakeContext:
        return self

    def get(self, url: str) -> FakeResponse:
        assert url == URL
        return self.responses.pop(0)


def fetch(context: FakeContext) -> str | None:
    return scraper.fetch_page(cast("BrowserContext", context), URL)


def test_returns_raw_html_after_the_toc_appears() -> None:
    context = FakeContext(navigation_fails=[False], responses=[FakeResponse(200, "<h1>x</h1>")])

    assert fetch(context) == "<h1>x</h1>"
    assert context.pages[0].selectors == ["#app-official-manga-toc"]
    assert context.pages[0].closed


def test_retries_once_after_a_browser_error() -> None:
    context = FakeContext(navigation_fails=[True, False], responses=[FakeResponse(200, "ok")])

    assert fetch(context) == "ok"
    assert all(page.closed for page in context.pages)


def test_gives_up_after_two_browser_errors() -> None:
    context = FakeContext(navigation_fails=[True, True], responses=[])

    assert fetch(context) is None
    assert len(context.pages) == 2


def test_retries_server_error() -> None:
    context = FakeContext(
        navigation_fails=[False, False], responses=[FakeResponse(503), FakeResponse(200, "ok")]
    )

    assert fetch(context) == "ok"


def test_does_not_retry_client_error() -> None:
    context = FakeContext(navigation_fails=[False, False], responses=[FakeResponse(404)])

    assert fetch(context) is None
    assert len(context.pages) == 1


def test_gives_up_after_two_server_errors() -> None:
    context = FakeContext(
        navigation_fails=[False, False], responses=[FakeResponse(500), FakeResponse(502)]
    )

    assert fetch(context) is None
