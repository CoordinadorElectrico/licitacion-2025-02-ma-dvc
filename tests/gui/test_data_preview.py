from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.presentation.gui.data_preview import (
    numeric_series,
    paginate,
    read_csv_preview,
)


def test_pagination_filters_and_bounds_pages() -> None:
    rows = tuple({"id": index, "name": f"Empresa {index}"} for index in range(60))
    page = paginate(rows, page=99, page_size=25)
    assert page.page == 2
    assert len(page.rows) == 10
    filtered = paginate(rows, page=0, page_size=10, filter_text="Empresa 5")
    assert filtered.total_rows == 11


def test_csv_preview_is_bounded_and_numeric_series_tolerates_invalid_values(tmp_path: Path) -> None:
    path = tmp_path / "datos.csv"
    path.write_text("a;b\n1;2\n3;x\n5;6\n", encoding="utf-8")
    rows = read_csv_preview(path, limit=2)
    assert len(rows) == 2
    assert numeric_series(rows, "b") == (2.0,)
