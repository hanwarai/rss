from __future__ import annotations

from typing import Any

import feedgenerator


class AtomFeedWithMedia(feedgenerator.Atom1Feed):  # type: ignore[misc]
    """item の media_thumbnail を Media RSS の <media:thumbnail> として書く Atom フィード。"""

    def root_attributes(self) -> dict[str, str]:
        attrs: dict[str, str] = super().root_attributes()
        attrs["xmlns:media"] = "http://search.yahoo.com/mrss/"
        return attrs

    def add_item_elements(self, handler: Any, item: dict[str, Any]) -> None:  # noqa: ANN401
        super().add_item_elements(handler, item)
        thumbnail = item.get("media_thumbnail")
        if thumbnail:
            handler.addQuickElement("media:thumbnail", "", {"url": thumbnail})
