from rsskit import AtomFeedWithMedia


def build(**item: str) -> str:
    feed = AtomFeedWithMedia(title="t", link="https://example.com/", description="")
    feed.add_item(title="i", link="https://example.com/1", description="", **item)
    return str(feed.writeString("utf-8"))


def test_writes_media_thumbnail_with_namespace() -> None:
    xml = build(media_thumbnail="https://example.com/1.jpg")

    assert 'xmlns:media="http://search.yahoo.com/mrss/"' in xml
    assert '<media:thumbnail url="https://example.com/1.jpg"' in xml


def test_omits_thumbnail_when_item_has_none() -> None:
    assert "<media:thumbnail" not in build()
