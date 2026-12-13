import re

import requests_mock as rm_module

from sites.to_corona_ex import scraper

KEY_HEADER = {"x-api-environment-key": scraper.API_KEY}


def comic(comic_id: str, title: str | None = "作品") -> dict[str, object]:
    return {
        "id": comic_id,
        "title": title,
        "description": "あらすじ",
        "cover_image_url": "https://cdn.example/cover.jpg",
    }


def episode(episode_id: str, title: str, published_at: str) -> dict[str, object]:
    return {"id": episode_id, "title": title, "published_at": published_at}


def serve_comic(
    m: rm_module.Mocker, comic_id: str, *, json: object = None, status_code: int = 200
) -> None:
    m.get(
        scraper.comic_api_url(comic_id),
        request_headers=KEY_HEADER,
        json=json,
        status_code=status_code,
    )


def serve_episodes(
    m: rm_module.Mocker, *, json: object = None, status_code: int = 200
) -> rm_module.adapter._Matcher:
    return m.get(
        re.compile(re.escape(scraper.EPISODES_API_URL)),
        request_headers=KEY_HEADER,
        json=json,
        status_code=status_code,
    )
