import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Ch:
    id: int
    name: str
    sub: str = ""
    publishing: int | None = 3
    status: int = 0


def chapter_json(ch: Ch) -> dict[str, object]:
    data: dict[str, object] = {
        "id": ch.id,
        "name": ch.name,
        "subName": ch.sub,
        "status": ch.status,
        "daysToChangeStatus": "",
    }
    if ch.publishing is not None:
        data["publishingStatus"] = ch.publishing
    return data


def push(text: str) -> str:
    return f"<script>self.__next_f.push([1,{json.dumps(text, ensure_ascii=False)}])</script>"


def title_html(title_name: str | None, *chapters: Ch) -> str:
    """作品ページの RSC ペイロードを、chapters の途中で 2 つの script に割って埋める。"""
    props: dict[str, object] = {"titleId": 1069}
    if title_name is not None:
        props["titleName"] = title_name
    props["chapters"] = [chapter_json(c) for c in chapters]
    payload = "5b:" + json.dumps(["$", "$L60", None, props], ensure_ascii=False) + "\n"
    cut = payload.index('"chapters"') + 15
    return f"<html><body>{push(payload[:cut])}{push(payload[cut:])}</body></html>"
