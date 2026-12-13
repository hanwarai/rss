"""スキーマ無しで protobuf の wire format を展開する。

manga-one の viewer_v2 API は protobuf を返すが .proto は公開されていない。
field 番号だけを頼りに読むので、ここでは型を当てずに (field, wire, value) の木にする。
"""

from __future__ import annotations

import struct
from typing import Any

Node = list[tuple[int, str, Any]]

WIRE_VARINT = 0
WIRE_FIXED64 = 1
WIRE_LEN = 2
WIRE_FIXED32 = 5

VARINT_MAX_SHIFT = 64


class DecodeError(ValueError):
    pass


def read_varint(buf: bytes, i: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if i >= len(buf):
            msg = "varint truncated"
            raise DecodeError(msg)
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, i
        shift += 7
        if shift > VARINT_MAX_SHIFT:
            msg = "varint too long"
            raise DecodeError(msg)


def read_fixed(buf: bytes, i: int, fmt: str, size: int) -> tuple[int, int]:
    if i + size > len(buf):
        msg = "fixed-width field overruns buffer"
        raise DecodeError(msg)
    (value,) = struct.unpack_from(fmt, buf, i)
    return int(value), i + size


def read_length_delimited(buf: bytes, i: int, field: int) -> tuple[tuple[int, str, Any], int]:
    length, i = read_varint(buf, i)
    if i + length > len(buf):
        msg = "length-delimited field overruns buffer"
        raise DecodeError(msg)
    sub = buf[i : i + length]
    i += length
    # 入れ子 → 文字列 → バイト列の順に試す。入れ子の失敗は例外にせず decode の None で
    # 受ける。例外にすると、たまたま入れ子に見えない文字列まで巻き込んで全体が落ちる
    inner = decode(sub)
    if inner:
        return (field, "msg", inner), i
    try:
        return (field, "str", sub.decode("utf-8")), i
    except UnicodeDecodeError:
        return (field, "bytes", sub), i


def decode_fields(buf: bytes) -> Node:
    out: Node = []
    i = 0
    while i < len(buf):
        tag, i = read_varint(buf, i)
        wire = tag & 7
        field = tag >> 3
        if wire == WIRE_VARINT:
            value, i = read_varint(buf, i)
            out.append((field, "varint", value))
        elif wire == WIRE_FIXED64:
            value, i = read_fixed(buf, i, "<Q", 8)
            out.append((field, "fixed64", value))
        elif wire == WIRE_LEN:
            entry, i = read_length_delimited(buf, i, field)
            out.append(entry)
        elif wire == WIRE_FIXED32:
            value, i = read_fixed(buf, i, "<I", 4)
            out.append((field, "fixed32", value))
        else:
            # group (3/4) は manga-one の応答に現れない
            msg = f"unsupported wire type {wire}"
            raise DecodeError(msg)
    return out


def decode(buf: bytes) -> Node | None:
    """壊れている、または読み切れないバッファは None。"""
    try:
        return decode_fields(buf)
    except DecodeError:
        return None


def find_field(node: Node, field: int) -> tuple[str, Any] | None:
    for f, wire, value in node:
        if f == field:
            return wire, value
    return None
