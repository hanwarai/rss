import pytest

from sites.manga_one import proto


def enc_varint(v: int) -> bytes:
    out = bytearray()
    while v > 0x7F:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v & 0x7F)
    return bytes(out)


def enc_len(field: int, body: bytes) -> bytes:
    return enc_varint((field << 3) | 2) + enc_varint(len(body)) + body


def enc_varint_field(field: int, v: int) -> bytes:
    return enc_varint(field << 3) + enc_varint(v)


def test_decodes_varint_fields() -> None:
    buf = enc_varint_field(1, 12345) + enc_varint_field(7, 0)
    assert proto.decode(buf) == [(1, "varint", 12345), (7, "varint", 0)]


def test_decodes_fixed_width_fields() -> None:
    buf = (
        enc_varint((1 << 3) | 1)
        + (2**40).to_bytes(8, "little")
        + enc_varint((2 << 3) | 5)
        + (7).to_bytes(4, "little")
    )
    assert proto.decode(buf) == [(1, "fixed64", 2**40), (2, "fixed32", 7)]


def test_decodes_string_field() -> None:
    assert proto.decode(enc_len(2, "日本三國".encode())) == [(2, "str", "日本三國")]


def test_empty_length_delimited_decodes_as_empty_string() -> None:
    # 章の field 16 が空 = 無料の印。msg ではなく空文字列として見えること
    assert proto.decode(enc_len(16, b"")) == [(16, "str", "")]


def test_decodes_nested_message() -> None:
    inner = enc_varint_field(1, 1) + enc_varint_field(2, 1)
    assert proto.decode(enc_len(16, inner)) == [(16, "msg", [(1, "varint", 1), (2, "varint", 1)])]


def test_keeps_undecodable_bytes() -> None:
    # 入れ子としても UTF-8 としても読めない
    assert proto.decode(enc_len(6, b"\xff\xfe")) == [(6, "bytes", b"\xff\xfe")]


@pytest.mark.parametrize(
    "buf",
    [
        enc_varint((1 << 3) | 2) + enc_varint(100) + b"short",
        enc_varint((1 << 3) | 1) + b"\x00" * 7,
        enc_varint((1 << 3) | 5) + b"\x00" * 3,
        enc_varint((1 << 3) | 3),
        b"\x80",
        enc_varint(1 << 3) + b"\x80",
        enc_varint((1 << 3) | 2) + b"\x80",
        enc_varint(1 << 3) + b"\xff" * 10 + b"\x01",
    ],
    ids=[
        "length overrun",
        "fixed64 overrun",
        "fixed32 overrun",
        "group wire type",
        "truncated tag",
        "truncated varint",
        "truncated length",
        "varint too long",
    ],
)
def test_returns_none_on_broken_buffer(buf: bytes) -> None:
    assert proto.decode(buf) is None


def test_find_field_returns_first_match() -> None:
    node: proto.Node = [(1, "varint", 1), (2, "str", "a"), (2, "str", "b")]

    assert proto.find_field(node, 2) == ("str", "a")
    assert proto.find_field(node, 3) is None
