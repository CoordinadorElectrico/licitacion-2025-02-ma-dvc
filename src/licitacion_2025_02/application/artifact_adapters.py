"""Adaptadores entre estructuras internas y contratos canónicos de artefactos."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..domain.artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from ..infrastructure.csv_io import get_first, parse_int_like


def _periodo(row: Mapping[str, Any], *, default: str | None = None) -> str:
    value = get_first(row, ("periodo", "yyyymm"), default=default or "")
    text = str(value).strip().replace("-", "")
    if len(text) != 6 or not text.isdigit():
        raise ValueError(f"periodo inválido para artefacto: {value!r}.")
    return text


def _operational_payload(row: Mapping[str, Any], *, period: str | None = None) -> dict[str, Any]:
    return {
        "periodo": _periodo(row, default=period),
        "fecha_operacional": get_first(row, ("fecha_operacional", "fecha")),
        "hora_operacional": get_first(row, ("hora_operacional", "hora")),
        "cuarto_hora": get_first(row, ("cuarto_hora", "Cuarto de Hora")),
        "hora_mes_operacional": get_first(
            row,
            ("hora_mes_operacional", "hora_correlativo"),
        ),
        "intervalo_operacional": get_first(row, ("intervalo_operacional",)),
        "timestamp_referencia": get_first(
            row,
            ("timestamp_referencia", "timestamp_intervalo"),
            default="",
        ),
        "timestamp_referencia_ambigua": get_first(
            row,
            ("timestamp_referencia_ambigua",),
            default=False,
        ),
    }


def ma_interval_from_mapping(row: Mapping[str, Any]) -> MAIntervalV2:
    """Construye MAIntervalV2 desde una fila interna o histórica."""

    return MAIntervalV2.model_validate(
        {
            **_operational_payload(row),
            "zona": get_first(row, ("zona",)),
            "barra_oferta": get_first(row, ("barra_oferta", "nombre_barra")),
            "tension_oferta_kv": get_first(
                row,
                ("tension_oferta_kv", "tension", "kv"),
            ),
            "cmg_usd_mwh": get_first(row, ("cmg_usd_mwh", "CMg[USD/MWh]")),
            "precio_energia_indexado_usd_mwh": get_first(
                row,
                ("precio_energia_indexado_usd_mwh",),
            ),
            "pci_usd_mwh": get_first(
                row,
                ("pci_usd_mwh", "precio_contrato_usd_mwh"),
            ),
            "pmme_usd_mwh": get_first(row, ("pmme_usd_mwh",)),
            "limite_inferior_usd_mwh": get_first(
                row,
                ("limite_inferior_usd_mwh",),
            ),
            "limite_activacion_inferior_usd_mwh": get_first(
                row,
                ("limite_activacion_inferior_usd_mwh",),
            ),
            "limite_activacion_superior_usd_mwh": get_first(
                row,
                ("limite_activacion_superior_usd_mwh",),
            ),
            "limite_superior_usd_mwh": get_first(
                row,
                ("limite_superior_usd_mwh",),
            ),
            "banda_ma": get_first(row, ("banda_ma",)),
            "mai_usd_mwh": get_first(row, ("mai_usd_mwh", "MAi")),
            "fuente_cmg": get_first(row, ("fuente_cmg",), default="desconocida"),
            "metodologia_calculo": get_first(
                row,
                ("metodologia_calculo", "metodologia"),
                default="ma_dvc_15min_valoriza_luego_agrega",
            ),
            "motor_calculo": get_first(
                row,
                ("motor_calculo",),
                default="python_decimal",
            ),
        }
    )


def assigned_withdrawal_from_mapping(
    row: Mapping[str, Any],
    *,
    period: str,
) -> RetiroAsignadoIntervalV2:
    """Construye RetiroAsignadoIntervalV2 desde la estructura interna del step."""

    quarter_month = get_first(row, ("Cuarto de Hora",), default="")
    return RetiroAsignadoIntervalV2.model_validate(
        {
            **_operational_payload(row, period=period),
            "zona": get_first(row, ("zona", "zona_licitacion")),
            "nombre_barra_retiro": get_first(
                row,
                ("nombre_barra_retiro", "nombre_barra"),
            ),
            "tension_retiro_kv": get_first(
                row,
                ("tension_retiro_kv", "tension"),
            ),
            "clave": get_first(row, ("clave",)),
            "nombre_corto": get_first(row, ("nombre_corto", "Nombre_Corto")),
            "descripcion": get_first(row, ("descripcion",), default=""),
            "metodo_asignacion": get_first(row, ("metodo_asignacion",)),
            "factor_asignacion": get_first(
                row,
                ("factor_asignacion", "factor_licitacion_2025_02"),
            ),
            "energia_retiro_original_kwh": get_first(
                row,
                ("energia_retiro_original_kwh", "medida_3_original"),
            ),
            "energia_asignada_kwh": get_first(
                row,
                ("energia_asignada_kwh", "medida_3"),
            ),
            "fecha_medicion_origen": get_first(
                row,
                ("fecha_medicion_origen", "Fecha_Medicion"),
                default="",
            ),
            "cuarto_hora_mes_origen": (
                ""
                if str(quarter_month).strip() == ""
                else parse_int_like(quarter_month, field_name="Cuarto de Hora")
            ),
            "zona_balance_origen": get_first(
                row,
                ("zona_balance_origen", "Zona"),
                default="",
            ),
        }
    )


def purchase_point_energy_from_mapping(
    row: Mapping[str, Any],
    *,
    period: str,
) -> EnergiaPuntoCompraIntervalV2:
    """Construye EnergiaPuntoCompraIntervalV2 desde una fila agregada."""

    return EnergiaPuntoCompraIntervalV2.model_validate(
        {
            **_operational_payload(row, period=period),
            "zona": get_first(row, ("zona",)),
            "barra_punto_compra": get_first(
                row,
                ("barra_punto_compra", "barra_pto_compra", "Barra_Pto_Compra"),
            ),
            "energia_punto_compra_kwh": get_first(
                row,
                ("energia_punto_compra_kwh", "energia_pto_compra_kwh", "medida_3"),
            ),
            "source_rows_count": get_first(row, ("source_rows_count",), default=0),
        }
    )


def dvc_interval_from_mapping(
    row: Mapping[str, Any],
    *,
    period: str,
) -> DVCIntervalV2:
    """Construye DVCIntervalV2 desde la fila de valorización interna."""

    return DVCIntervalV2.model_validate(
        {
            **_operational_payload(row, period=period),
            "zona": get_first(row, ("zona",)),
            "barra_punto_compra": get_first(
                row,
                ("barra_punto_compra", "barra_pto_compra", "Barra_Pto_Compra"),
            ),
            "energia_punto_compra_kwh": get_first(
                row,
                ("energia_punto_compra_kwh", "energia_pto_compra_kwh"),
            ),
            "fm_punto_compra": get_first(row, ("fm_punto_compra", "fm")),
            "fm_punto_oferta": get_first(row, ("fm_punto_oferta", "fm_po")),
            "factor_modulacion": get_first(row, ("factor_modulacion",)),
            "energia_equivalente_mwh": get_first(
                row,
                ("energia_equivalente_mwh", "energia_eq_mwh"),
            ),
            "mai_usd_mwh": get_first(row, ("mai_usd_mwh",)),
            "dvc_usd": get_first(row, ("dvc_usd",)),
            "source_rows_count": get_first(row, ("source_rows_count",), default=0),
            "metodologia_calculo": get_first(
                row,
                ("metodologia_calculo",),
                default="15min_valoriza_luego_agrega",
            ),
        }
    )


def dvc_hour_from_mapping(
    row: Mapping[str, Any],
    *,
    period: str,
) -> DVCHourV2:
    """Construye DVCHourV2 desde una fila horaria consolidada."""

    return DVCHourV2.model_validate(
        {
            "periodo": period,
            "fecha_operacional": get_first(row, ("fecha_operacional",)),
            "hora_operacional": get_first(row, ("hora_operacional",)),
            "hora_mes_operacional": get_first(row, ("hora_mes_operacional", "hora")),
            "timestamp_referencia_hora": get_first(
                row,
                ("timestamp_referencia_hora", "fecha_hora"),
                default="",
            ),
            "timestamp_referencia_ambigua": get_first(
                row,
                ("timestamp_referencia_ambigua",),
                default=False,
            ),
            "intervalos_z2": get_first(row, ("intervalos_z2",), default=4),
            "intervalos_z3": get_first(row, ("intervalos_z3",), default=4),
            "energia_equivalente_z2_mwh": get_first(
                row,
                ("energia_equivalente_z2_mwh", "energia_eq_z2_mwh"),
            ),
            "energia_equivalente_z3_mwh": get_first(
                row,
                ("energia_equivalente_z3_mwh", "energia_eq_z3_mwh"),
            ),
            "energia_equivalente_total_mwh": get_first(
                row,
                ("energia_equivalente_total_mwh", "energia_eq_total_mwh"),
            ),
            "dvc_z2_usd": get_first(row, ("dvc_z2_usd",)),
            "dvc_z3_usd": get_first(row, ("dvc_z3_usd",)),
            "dvc_total_usd": get_first(row, ("dvc_total_usd",)),
            "mai_equivalente_z2_usd_mwh": get_first(
                row,
                ("mai_equivalente_z2_usd_mwh", "mai_eq_z2_usd_mwh"),
                default="",
            ),
            "mai_equivalente_z3_usd_mwh": get_first(
                row,
                ("mai_equivalente_z3_usd_mwh", "mai_eq_z3_usd_mwh"),
                default="",
            ),
            "metodologia_calculo": get_first(
                row,
                ("metodologia_calculo",),
                default="15min_valoriza_luego_agrega",
            ),
        }
    )


__all__ = [
    "assigned_withdrawal_from_mapping",
    "dvc_hour_from_mapping",
    "dvc_interval_from_mapping",
    "ma_interval_from_mapping",
    "purchase_point_energy_from_mapping",
]
