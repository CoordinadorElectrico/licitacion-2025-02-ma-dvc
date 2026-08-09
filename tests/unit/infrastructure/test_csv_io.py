"""Pruebas del contrato tabular compartido."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import MissingColumnsError, NumericParseError
from licitacion_2025_02.infrastructure.csv_io import (
    get_first,
    get_first_normalized,
    normalize_header,
    normalize_text,
    parse_float,
    parse_int_like,
    parse_optional_float,
    read_csv_dicts,
    require_columns,
    write_csv,
)


def test_normalization_and_numeric_formats() -> None:
    assert normalize_header("\ufeffCuarto de Hora") == "cuarto_de_hora"
    assert normalize_text("  Charrúa   220 ") == "CHARRUA 220"
    assert parse_float("1.234,56") == 1234.56
    assert parse_float("1,234.56") == 1234.56
    assert parse_float("") == 0.0
    assert parse_optional_float("abc") is None
    assert parse_int_like("4.0") == 4
    with pytest.raises(NumericParseError):
        parse_float("abc")
    with pytest.raises(NumericParseError):
        parse_int_like("1.5")


def test_columns_and_first_candidate() -> None:
    lookup = require_columns(["Nombre Corto", "Zona"], ["nombre_corto", "zona"])
    assert lookup["nombre_corto"] == "Nombre Corto"
    assert get_first({"Nombre Corto": "ENEL"}, ["nombre_corto"]) == "ENEL"
    with pytest.raises(MissingColumnsError):
        require_columns(["Zona"], ["nombre_corto"], source="fixture.csv")


def test_get_first_normalized_uses_pre_normalized_keys_only() -> None:
    row = {
        "cuarto_de_hora": "3",
        "nombre_corto": "ENEL",
        "vacio": "",
    }
    assert get_first_normalized(row, ["cuarto_de_hora", "qh"]) == "3"
    assert get_first_normalized(row, ["vacio", "nombre_corto"]) == "ENEL"
    assert get_first_normalized(row, ["missing"], default="fallback") == "fallback"
    assert get_first_normalized({"Nombre Corto": "ENEL"}, ["nombre_corto"]) == ""


def test_csv_read_write_and_atomic_mode(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "output.csv"
    rows = [{"área": "mercados", "valor": 1, "extra": "ignored"}]
    write_csv(path, ["área", "valor"], rows, atomic=True)
    loaded = read_csv_dicts(path)
    assert loaded == [{"área": "mercados", "valor": "1"}]
    assert read_csv_dicts(path, normalize_keys=True) == [{"area": "mercados", "valor": "1"}]
