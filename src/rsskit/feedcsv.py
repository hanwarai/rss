from __future__ import annotations

import csv
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import re
    from pathlib import Path

logger = logging.getLogger(__name__)


def read_feed_ids(path: Path, pattern: re.Pattern[str]) -> list[str]:
    seen: set[str] = set()
    ids: list[str] = []
    with path.open(encoding="utf-8") as fp:
        for row in csv.reader(fp):
            if not row:
                continue
            feed_id = row[0].strip()
            if not feed_id:
                continue
            # fullmatch であること。search だと "KC_1_S/../x" が通り feeds/ の外に書ける
            if not pattern.fullmatch(feed_id):
                logger.warning("invalid feed id %r, skipping", feed_id)
                continue
            if feed_id in seen:
                logger.warning("duplicate feed id %r, skipping", feed_id)
                continue
            seen.add(feed_id)
            ids.append(feed_id)
    return ids


def read_feed_rows(
    path: Path,
    columns: int,
    pattern: re.Pattern[str],
) -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as fp:
        for row in csv.reader(fp):
            if len(row) < columns:
                if row:
                    logger.warning("row has fewer than %d columns: %r", columns, row)
                continue
            values = tuple(value.strip() for value in row[:columns])
            if not pattern.fullmatch(values[0]):
                logger.warning("invalid feed id %r, skipping", values[0])
                continue
            if values[0] in seen:
                logger.warning("duplicate feed id %r, skipping", values[0])
                continue
            seen.add(values[0])
            rows.append(values)
    return rows
