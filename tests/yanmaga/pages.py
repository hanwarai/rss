from collections.abc import Sequence

SLUG = "%E3%82%B6_%E3%83%95%E3%82%A1%E3%83%96%E3%83%AB"


def episode(
    episode_id: str,
    *,
    title: str = "第1話",
    date: str = "2026/12/01",
    free: bool = True,
) -> str:
    point = (
        '<span class="mod-episode-point--free">無料</span>'
        if free
        else '<span class="mod-episode-point">30pt</span>'
    )
    return (
        '<div class="mod-episode-public">'
        f'<a href="/comics/{SLUG}/episodes/{episode_id}">'
        f'<p class="mod-episode-title">{title}</p>'
        f'<time class="mod-episode-date">{date}</time>{point}</a></div>'
    )


def comic_page(title: str = "ザ・ファブル", episodes: Sequence[str] = ()) -> str:
    return (
        "<html><body>"
        '<div class="detailv2-thumbnail-image">'
        f'<img src="https://cdn.yanmaga.jp/cover.jpg" alt="{title}"></div>'
        f"{''.join(episodes)}</body></html>"
    )
