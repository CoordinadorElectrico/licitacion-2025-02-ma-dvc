"""Presentación del perfil de redondeo efectivamente utilizado por la corrida."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...domain.rounding import CNE_3DP_POLICY, PARAMETER_NUMBER_FORMAT
from .workbook_style import PRICE_NUMBER_FORMAT


def has_parameter_rounding(ma_summary: Mapping[str, Any]) -> bool:
    price = ma_summary.get("price_calculation", {})
    policy = price.get("rounding", {}) if isinstance(price, Mapping) else {}
    return isinstance(policy, Mapping) and policy.get("policy_id") == CNE_3DP_POLICY


def parameter_number_format(ma_summary: Mapping[str, Any]) -> str:
    return PARAMETER_NUMBER_FORMAT if has_parameter_rounding(ma_summary) else PRICE_NUMBER_FORMAT


def parameter_cell_format(row: Mapping[str, object]) -> str | None:
    section, name = str(row.get("seccion", "")), str(row.get("parametro", ""))
    if section == "MA" and not name.startswith("multiplicador_"):
        return PARAMETER_NUMBER_FORMAT
    if section == "Indexación CPI" and name in {
        "price_base_usd_mwh",
        "index_2_base",
        "index_2_current",
        "price_energy_usd_mwh",
    }:
        return PARAMETER_NUMBER_FORMAT
    if section in {"Ventana CPI base", "Ventana CPI mensual"}:
        return PARAMETER_NUMBER_FORMAT
    if name in {"precio_adjudicado", "precio_base_usd_mwh"}:
        return PARAMETER_NUMBER_FORMAT
    return None
