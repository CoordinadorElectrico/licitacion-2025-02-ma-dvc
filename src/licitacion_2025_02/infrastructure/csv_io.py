"""Entrada/salida CSV con decodificación estricta y normalización compartida."""

from __future__ import annotations

import csv
import os
import re
import tempfile
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, TextIO

from ..domain.errors import MissingColumnsError, NumericParseError
from .runtime_encoding import ensure_text_integrity


class ValidatedDictReader(Iterator[dict[str, str | None]]):
    """``DictReader`` que rechaza caracteres de reemplazo en encabezados y filas."""

    def __init__(self, reader: csv.DictReader[str], source: Path) -> None:
        self._reader = reader
        self._source = source
        self.fieldnames = reader.fieldnames
        if self.fieldnames is not None:
            for index, field in enumerate(self.fieldnames, start=1):
                ensure_text_integrity(field, source=f"{source}:header:{index}")

    def __iter__(self) -> ValidatedDictReader:
        return self

    def __next__(self) -> dict[str, str | None]:
        row = next(self._reader)
        validated: dict[str, str | None] = {}
        for key, value in row.items():
            safe_key = ensure_text_integrity(key, source=f"{self._source}:header")
            safe_value = (
                None
                if value is None
                else ensure_text_integrity(value, source=f"{self._source}:{safe_key}")
            )
            validated[safe_key] = safe_value
        return validated


def normalize_header(value: Any) -> str:
    """Normaliza encabezados eliminando BOM, acentos y separadores variables."""

    text = ensure_text_integrity(value, source="header").replace("\ufeff", "").strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return re.sub(r"_+", "_", text).strip("_")


def normalize_text(value: Any) -> str:
    """Normaliza texto para comparación, preservando el contenido semántico."""

    text = ensure_text_integrity(value, source="text")
    text = unicodedata.normalize("NFKD", text.strip())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", text).strip().upper()


def csv_encoding(encoding: str) -> str:
    """Usa ``utf-8-sig`` al leer UTF-8 para absorber BOM de forma transparente."""

    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


def _normalized_number_text(value: Any) -> str:
    text = ensure_text_integrity(value, source="numeric-value").strip().replace(" ", "")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            return text.replace(".", "").replace(",", ".")
        return text.replace(",", "")
    if "," in text:
        return text.replace(",", ".")
    return text


def parse_float(value: Any, *, default: float = 0.0, field_name: str = "valor") -> float:
    """Convierte un valor de CSV a ``float`` con default explícito para vacíos."""

    if value is None or str(value).strip() == "":
        return default
    if isinstance(value, bool):
        raise NumericParseError(f"{field_name} no puede ser booleano: {value!r}.")
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(_normalized_number_text(value))
    except ValueError as exc:
        raise NumericParseError(f"{field_name} no es numérico: {value!r}.") from exc


def parse_optional_float(value: Any, *, field_name: str = "valor") -> float | None:
    """Convierte un valor a ``float`` y devuelve ``None`` para vacío o inválido."""

    if value is None or str(value).strip() == "":
        return None
    try:
        return parse_float(value, field_name=field_name)
    except NumericParseError:
        return None


def parse_int_like(value: Any, *, field_name: str = "valor") -> int:
    """Interpreta enteros representados como ``1``, ``1.0`` o texto equivalente."""

    number = parse_float(value, field_name=field_name)
    if not number.is_integer():
        raise NumericParseError(f"{field_name} debe ser entero: {value!r}.")
    return int(number)


def column_lookup(fieldnames: Sequence[str]) -> dict[str, str]:
    """Construye un índice ``encabezado_normalizado → encabezado_original``."""

    return {normalize_header(name): name for name in fieldnames}


def require_columns(
    fieldnames: Sequence[str],
    required: Iterable[str],
    *,
    source: str | Path = "dataset",
) -> dict[str, str]:
    """Valida columnas obligatorias y devuelve el índice normalizado."""

    lookup = column_lookup(fieldnames)
    normalized_required = {normalize_header(name) for name in required}
    missing = sorted(normalized_required - set(lookup))
    if missing:
        raise MissingColumnsError(
            f"Faltan columnas requeridas en {source}: {missing}. "
            f"Columnas detectadas: {list(fieldnames)}"
        )
    return lookup


def normalized_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """Devuelve una fila con llaves normalizadas y valores sin modificar."""

    return {normalize_header(key): value for key, value in row.items()}


def get_first(
    row: Mapping[str, Any],
    candidates: Sequence[str],
    default: Any = "",
) -> Any:
    """Obtiene el primer valor no vacío entre encabezados candidatos."""

    normalized = normalized_row(row)
    for candidate in candidates:
        value = normalized.get(normalize_header(candidate))
        if value is not None and str(value).strip() != "":
            return value
    return default


def get_first_normalized(
    row: Mapping[str, Any],
    candidates: Sequence[str],
    default: Any = "",
) -> Any:
    """Obtiene el primer valor no vacío desde una fila ya normalizada."""

    for candidate in candidates:
        value = row.get(candidate)
        if value is not None and str(value).strip() != "":
            return value
    return default


@contextmanager
def open_csv_reader(
    path: Path,
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Iterator[ValidatedDictReader]:
    """Abre un CSV en modo estricto y entrega un lector con cierre garantizado."""

    with path.open(
        "r",
        encoding=csv_encoding(encoding),
        errors="strict",
        newline="",
    ) as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        if reader.fieldnames is None:
            raise MissingColumnsError(f"No se pudo leer el encabezado CSV: {path}")
        yield ValidatedDictReader(reader, path.resolve())


def read_csv_dicts(
    path: Path,
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    normalize_keys: bool = False,
) -> list[dict[str, str]]:
    """Lee un CSV completo cuando su tamaño permite una carga en memoria."""

    with open_csv_reader(path, delimiter=delimiter, encoding=encoding) as reader:
        rows = [
            {key: "" if value is None else value for key, value in row.items()} for row in reader
        ]
    if normalize_keys:
        return [
            {normalize_header(key): value.strip() for key, value in row.items()} for row in rows
        ]
    return rows


def _validated_output_rows(
    rows: Iterable[Mapping[str, Any]],
    fieldnames: Sequence[str],
    *,
    destination: Path,
) -> Iterator[dict[str, Any]]:
    for row_number, row in enumerate(rows, start=2):
        validated: dict[str, Any] = {}
        for field in fieldnames:
            value = row.get(field, "")
            if isinstance(value, str):
                value = ensure_text_integrity(
                    value,
                    source=f"{destination}:row={row_number}:field={field}",
                )
            validated[field] = value
        yield validated


def write_csv(
    path: Path,
    fieldnames: Sequence[str],
    rows: Iterable[Mapping[str, Any]],
    delimiter: str = ";",
    *,
    encoding: str = "utf-8",
    extrasaction: Literal["raise", "ignore"] = "ignore",
    atomic: bool = False,
) -> None:
    """Escribe un CSV con política explícita y sin caracteres reemplazados."""

    destination = path.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    safe_fields = [
        ensure_text_integrity(field, source=f"{destination}:header") for field in fieldnames
    ]

    def _write(file: TextIO) -> None:
        writer = csv.DictWriter(
            file,
            fieldnames=safe_fields,
            delimiter=delimiter,
            extrasaction=extrasaction,
        )
        writer.writeheader()
        writer.writerows(_validated_output_rows(rows, safe_fields, destination=destination))

    if not atomic:
        with destination.open(
            "w",
            encoding=encoding,
            errors="strict",
            newline="",
        ) as file:
            _write(file)
        return

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(
            fd,
            "w",
            encoding=encoding,
            errors="strict",
            newline="",
        ) as file:
            _write(file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


__all__ = [
    "ValidatedDictReader",
    "column_lookup",
    "csv_encoding",
    "get_first",
    "get_first_normalized",
    "normalize_header",
    "normalize_text",
    "normalized_row",
    "open_csv_reader",
    "parse_float",
    "parse_int_like",
    "parse_optional_float",
    "read_csv_dicts",
    "require_columns",
    "write_csv",
]
