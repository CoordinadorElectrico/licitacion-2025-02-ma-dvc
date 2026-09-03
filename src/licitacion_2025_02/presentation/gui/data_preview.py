"""Previsualización acotada de resultados y CSV sin cargas masivas."""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class DataPage:
    rows: tuple[Mapping[str, Any], ...]
    page: int
    page_size: int
    total_rows: int

    @property
    def page_count(self) -> int:
        return max(1, (self.total_rows + self.page_size - 1) // self.page_size)

    @property
    def has_previous(self) -> bool:
        return self.page > 0

    @property
    def has_next(self) -> bool:
        return self.page + 1 < self.page_count


def paginate(
    rows: Sequence[Mapping[str, Any]],
    *,
    page: int,
    page_size: int,
    filter_text: str = "",
) -> DataPage:
    normalized_size = max(1, min(200, page_size))
    needle = filter_text.strip().casefold()
    filtered = tuple(
        row for row in rows if not needle or needle in " ".join(map(str, row.values())).casefold()
    )
    page_count = max(1, (len(filtered) + normalized_size - 1) // normalized_size)
    normalized_page = min(max(0, page), page_count - 1)
    start = normalized_page * normalized_size
    return DataPage(
        rows=filtered[start : start + normalized_size],
        page=normalized_page,
        page_size=normalized_size,
        total_rows=len(filtered),
    )


def extract_rows(payload: Mapping[str, Any], *keys: str) -> tuple[Mapping[str, Any], ...]:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return tuple(item for item in value if isinstance(item, Mapping))
        if isinstance(value, tuple):
            return tuple(item for item in value if isinstance(item, Mapping))
    return ()


def read_csv_preview(
    path: Path, *, limit: int = 200, encoding: str = "utf-8-sig"
) -> tuple[Mapping[str, str], ...]:
    if limit < 1:
        return ()
    rows: list[Mapping[str, str]] = []
    with path.open("r", encoding=encoding, newline="") as handle:
        sample = handle.read(8192)
        handle.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,	,")
        except csv.Error:
            dialect = csv.excel
            dialect.delimiter = ";"
        reader = csv.DictReader(handle, dialect=dialect)
        for index, row in enumerate(reader):
            if index >= limit:
                break
            rows.append(dict(row))
    return tuple(rows)


def numeric_series(
    rows: Iterable[Mapping[str, Any]], key: str, *, limit: int = 48
) -> tuple[float, ...]:
    values: list[float] = []
    for row in rows:
        try:
            values.append(float(row[key]))
        except (KeyError, TypeError, ValueError):
            continue
        if len(values) >= limit:
            break
    return tuple(values)
