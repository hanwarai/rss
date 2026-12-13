from dataclasses import dataclass


@dataclass(frozen=True)
class Ep:
    hash: str
    title: str
    date: str
    paid: bool = False
    waitfree: bool = False


def episode_anchor(ep: Ep) -> str:
    coin = '<img src="/images/icons/coin.svg" alt="コイン" />'
    paid = f'<div class="series-eplist-item-access-paid">{coin}</div>' if ep.paid else ""
    waitfree = (
        '<svg class="series-eplist-item-access-icon" data-e2e="eliWfIcon"></svg>'
        if ep.waitfree
        else ""
    )
    return (
        f'<a class="series-eplist-item-link" href="/episodes/{ep.hash}">'
        f'<span class="series-eplist-item-h-text">{ep.title}</span>'
        f'<div class="series-eplist-item-meta-date">{ep.date}</div>{paid}{waitfree}</a>'
    )


def series_html(title: str = "テスト作品", *episodes: Ep) -> str:
    return (
        "<!doctype html><html><body>"
        f'<h1 class="series-h-title"><span class="g-hidden">ビッコミの</span>{title}</h1>'
        '<img class="series-cover-image" src="https://example.com/cover.jpg" />'
        f"{''.join(episode_anchor(ep) for ep in episodes)}"
        "</body></html>"
    )
