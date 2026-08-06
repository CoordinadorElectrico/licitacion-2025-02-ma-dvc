"""Conversión explícita de unidades y utilidades numéricas del dominio."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

from .errors import NumericParseError

type DecimalLike = Decimal | int | float | str
KWH_PER_MWH = Decimal("1000")


def as_decimal(value: DecimalLike, *, field_name: str = "valor") -> Decimal:
    """Convierte un valor numérico a :class:`~decimal.Decimal` sin silencios.

    Los ``float`` se convierten mediante su representación decimal de texto,
    evitando incorporar directamente su expansión binaria interna.
    """

    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise NumericParseError(f"{field_name} no puede ser booleano: {value!r}.")

    text = str(value).strip()
    if not text:
        raise NumericParseError(f"{field_name} está vacío.")

    try:
        return Decimal(text.replace(",", "."))
    except InvalidOperation as exc:
        raise NumericParseError(f"{field_name} no es numérico: {value!r}.") from exc


def decimal_to_text(value: DecimalLike) -> str:
    """Convierte un decimal a texto plano sin notación exponencial para cero."""

    decimal_value = as_decimal(value)
    if decimal_value == 0:
        return "0"
    return format(decimal_value, "f")


def kwh_to_mwh(value: DecimalLike) -> Decimal:
    """Convierte kWh a MWh preservando precisión decimal."""

    return as_decimal(value, field_name="energía_kwh") / KWH_PER_MWH


def mwh_to_kwh(value: DecimalLike) -> Decimal:
    """Convierte MWh a kWh preservando precisión decimal."""

    return as_decimal(value, field_name="energía_mwh") * KWH_PER_MWH


def quantize_decimal(value: DecimalLike, decimals: int) -> Decimal:
    """Redondea con ``ROUND_HALF_EVEN`` solo cuando una salida lo requiere."""

    if decimals < 0:
        raise ValueError("decimals debe ser mayor o igual que cero.")
    quantum = Decimal(1).scaleb(-decimals)
    return as_decimal(value).quantize(quantum, rounding=ROUND_HALF_EVEN)


def is_close(
    left: DecimalLike,
    right: DecimalLike,
    *,
    absolute_tolerance: DecimalLike = Decimal("1e-9"),
) -> bool:
    """Compara dos magnitudes con una tolerancia absoluta explícita."""

    tolerance = as_decimal(absolute_tolerance, field_name="tolerancia")
    if tolerance < 0:
        raise ValueError("La tolerancia no puede ser negativa.")
    return abs(as_decimal(left) - as_decimal(right)) <= tolerance


__all__ = [
    "KWH_PER_MWH",
    "DecimalLike",
    "as_decimal",
    "decimal_to_text",
    "is_close",
    "kwh_to_mwh",
    "mwh_to_kwh",
    "quantize_decimal",
]
