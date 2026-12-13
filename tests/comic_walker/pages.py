import json
from collections.abc import Sequence

WORK_QUERY_KEY = "/api/contents/details/work"


def episode(code: object = "KC_0039210000100011_E", **overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "code": code,
        "title": "第1話",
        "subTitle": "",
        "updateDate": "2022-04-27T02:00:00Z",
        "isActive": True,
    }
    base.update(overrides)
    return base


def next_data_html(queries: Sequence[object]) -> str:
    payload = json.dumps(
        {"props": {"pageProps": {"dehydratedState": {"queries": list(queries)}}}},
        ensure_ascii=False,
    )
    return (
        "<!doctype html><html><body>"
        f'<script id="__NEXT_DATA__" type="application/json">{payload}</script>'
        "</body></html>"
    )


def work_query(
    *,
    title: str = "テスト作品",
    summary: str = "あらすじ本文",
    thumbnail: str = "https://example.com/cover.jpg",
    episodes: Sequence[dict[str, object]] = (),
) -> dict[str, object]:
    return {
        "queryKey": [WORK_QUERY_KEY, {}],
        "state": {
            "data": {
                "work": {"title": title, "summary": summary, "thumbnail": thumbnail},
                "firstEpisodes": {"total": len(episodes), "result": list(episodes)},
            }
        },
    }


def detail_html(
    *,
    title: str = "テスト作品",
    episodes: Sequence[dict[str, object]] = (episode(),),
) -> str:
    return next_data_html([work_query(title=title, episodes=episodes)])
