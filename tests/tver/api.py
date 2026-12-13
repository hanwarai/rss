from collections.abc import Mapping, Sequence

import requests_mock as rm_module

PLATFORM_UID = "uid-123"
PLATFORM_TOKEN = "token-456"
PLATFORM_URL = "https://platform-api.tver.jp/v2/api/platform_users/browser/create"
WEB = {"x-tver-platform-type": "web"}


def episode(
    ep_id: str,
    *,
    title: str = "第1話",
    label: str = "12月1日(月)放送分",
    start_at: int = 1764547200,
) -> dict[str, object]:
    return {
        "title": title,
        "broadcastDateLabel": label,
        "share": {"url": f"https://tver.jp/episodes/{ep_id}"},
        "description": f"{ep_id} の説明",
        "viewStatus": {"startAt": start_at},
    }


def register_platform(m: rm_module.Mocker) -> None:
    m.post(
        PLATFORM_URL,
        json={"result": {"platform_uid": PLATFORM_UID, "platform_token": PLATFORM_TOKEN}},
    )


def register_series(
    m: rm_module.Mocker,
    series_id: str,
    title: str,
    seasons: Mapping[str, Sequence[tuple[str, dict[str, object] | None]]],
) -> None:
    """seasons は season ID -> [(コンテンツ ID, episode 詳細 or None)]。None は episode 以外の枠。

    TVer は platform 認証とヘッダーが揃わないと応答しない。モックも揃ったときだけ応答させる。
    """
    m.get(
        f"https://statics.tver.jp/content/series/{series_id}.json",
        json={
            "title": title,
            "share": {"url": f"https://tver.jp/series/{series_id}"},
            "description": f"{title} の説明",
        },
    )
    m.get(
        f"https://service-api.tver.jp/api/v1/callSeriesSeasons/{series_id}",
        request_headers=WEB,
        json={"result": {"contents": [{"content": {"id": sid}} for sid in seasons]}},
    )
    for season_id, contents in seasons.items():
        m.get(
            f"https://platform-api.tver.jp/service/api/v1/callSeasonEpisodes/{season_id}"
            f"?platform_uid={PLATFORM_UID}&platform_token={PLATFORM_TOKEN}",
            request_headers=WEB,
            json={
                "result": {
                    "contents": [
                        {"type": "episode" if detail else "live", "content": {"id": cid}}
                        for cid, detail in contents
                    ]
                }
            },
        )
        for cid, detail in contents:
            if detail is not None:
                m.get(f"https://statics.tver.jp/content/episode/{cid}.json", json=detail)
