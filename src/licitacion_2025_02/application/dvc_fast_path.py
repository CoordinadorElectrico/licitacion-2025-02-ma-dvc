"""Ruta intensiva determinística para DVC intervalar y horario.

El módulo conserva los contratos canónicos, pero evita crear modelos Pydantic
por cada punto de compra e intervalo. Las reglas estáticas se compilan una sola
vez y una muestra sistemática se valida contra los schemas v2.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from ..domain.artifacts import DVCHourV2, DVCIntervalV2
from ..domain.contract import DvcConfig, ZoneId
from ..domain.dvc import calculate_equivalent_ma
from ..domain.units import as_decimal, decimal_to_text
from ..infrastructure.csv_io import normalize_text


@dataclass(frozen=True, slots=True)
class CompiledModulation:
    """Factores estáticos de modulación para una barra de compra."""

    display_name: str
    purchase_factor: Decimal
    offer_factor: Decimal
    modulation_factor: Decimal
    equivalent_energy_multiplier: Decimal


def compile_modulations(
    *,
    modulation_by_normalized_bar: Mapping[str, float],
    display_by_normalized_bar: Mapping[str, str],
    offer_factor: float,
    dvc_config: DvcConfig,
) -> dict[str, CompiledModulation]:
    """Compila fm/fmPO y el multiplicador kWh→MWh una sola vez."""

    parsed_offer = as_decimal(offer_factor, field_name="fm_punto_oferta")
    if parsed_offer <= 0:
        raise ValueError("fm_punto_oferta debe ser mayor que cero.")
    output: dict[str, CompiledModulation] = {}
    for normalized_bar, raw_factor in modulation_by_normalized_bar.items():
        purchase_factor = as_decimal(raw_factor, field_name="fm_punto_compra")
        if purchase_factor <= 0:
            raise ValueError(f"fm_punto_compra debe ser mayor que cero: {normalized_bar}.")
        modulation_factor = purchase_factor / parsed_offer
        output[normalized_bar] = CompiledModulation(
            display_name=display_by_normalized_bar[normalized_bar],
            purchase_factor=purchase_factor,
            offer_factor=parsed_offer,
            modulation_factor=modulation_factor,
            equivalent_energy_multiplier=(
                modulation_factor * dvc_config.withdrawal_sign_multiplier / dvc_config.kwh_per_mwh
            ),
        )
    return output


def build_dvc_interval_rows_fast(
    *,
    period: str,
    zone: str,
    energy_rows: Sequence[Mapping[str, Any]],
    mai_by_interval: Mapping[str, float],
    compiled_modulations: Mapping[str, CompiledModulation],
    methodology: str,
    validate_first_rows: int = 32,
    validate_every_rows: int = 10_000,
) -> list[dict[str, Any]]:
    """Valoriza DVC con Decimal y validación sistemática del schema."""

    parsed_zone = ZoneId(str(zone).upper())
    output: list[dict[str, Any]] = []
    for row_number, energy_row in enumerate(energy_rows, start=1):
        interval_id = str(energy_row["intervalo_operacional"])
        try:
            mai = as_decimal(
                mai_by_interval[interval_id],
                field_name="mai_usd_mwh",
            )
        except KeyError as exc:
            raise ValueError(
                f"No existe MAi 15min para zona {parsed_zone.value} "
                f"intervalo_operacional {interval_id}."
            ) from exc
        purchase_point_raw = energy_row.get(
            "barra_punto_compra",
            energy_row.get("barra_pto_compra", ""),
        )
        purchase_point = str(purchase_point_raw).strip()
        if not purchase_point:
            raise ValueError("Fila DVC sin barra de punto de compra.")
        normalized_bar = normalize_text(purchase_point)
        try:
            modulation = compiled_modulations[normalized_bar]
        except KeyError as exc:
            raise ValueError(f"No existe fm de modulación para barra {purchase_point}.") from exc

        purchase_energy_raw = energy_row.get(
            "energia_punto_compra_kwh",
            energy_row.get("energia_pto_compra_kwh", ""),
        )
        purchase_energy = as_decimal(
            purchase_energy_raw,
            field_name="energia_punto_compra_kwh",
        )
        equivalent_energy = purchase_energy * modulation.equivalent_energy_multiplier
        dvc = equivalent_energy * mai
        ambiguous = str(energy_row.get("timestamp_referencia_ambigua", False)).strip().lower() in {
            "1",
            "true",
            "si",
            "sí",
            "yes",
        }
        row = {
            "schema_version": "2.0.0",
            "artifact_type": "dvc_interval",
            "periodo": period,
            "fecha_operacional": str(energy_row["fecha_operacional"]),
            "hora_operacional": int(energy_row["hora_operacional"]),
            "cuarto_hora": int(energy_row["cuarto_hora"]),
            "hora_mes_operacional": int(energy_row["hora_mes_operacional"]),
            "intervalo_operacional": interval_id,
            "timestamp_referencia": str(energy_row.get("timestamp_referencia", "") or ""),
            "timestamp_referencia_ambigua": "true" if ambiguous else "false",
            "zona": parsed_zone.value,
            "barra_punto_compra": modulation.display_name,
            "energia_punto_compra_kwh": decimal_to_text(purchase_energy),
            "fm_punto_compra": decimal_to_text(modulation.purchase_factor),
            "fm_punto_oferta": decimal_to_text(modulation.offer_factor),
            "factor_modulacion": decimal_to_text(modulation.modulation_factor),
            "energia_equivalente_mwh": decimal_to_text(equivalent_energy),
            "mai_usd_mwh": decimal_to_text(mai),
            "dvc_usd": decimal_to_text(dvc),
            "source_rows_count": int(energy_row.get("source_rows_count") or 0),
            "metodologia_calculo": methodology,
        }
        should_validate = row_number <= validate_first_rows or (
            validate_every_rows > 0 and row_number % validate_every_rows == 0
        )
        if should_validate:
            DVCIntervalV2.model_validate(row)
        output.append(row)

    output.sort(
        key=lambda row: (
            str(row["fecha_operacional"]),
            int(row["hora_operacional"]),
            int(row["cuarto_hora"]),
            str(row["zona"]),
            str(row["barra_punto_compra"]),
        )
    )
    return output


@dataclass(slots=True)
class _HourZoneAccumulator:
    interval_ids: set[str]
    energy_mwh: Decimal = Decimal("0")
    dvc_usd: Decimal = Decimal("0")


def aggregate_dvc_hour_rows_fast(
    *,
    period: str,
    dvc_rows: Sequence[Mapping[str, Any]],
    dvc_config: DvcConfig,
    methodology: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Consolida DVC horario sin revalidar todos los intervalos con Pydantic."""

    grouped: defaultdict[
        tuple[date, int],
        dict[ZoneId, _HourZoneAccumulator],
    ] = defaultdict(
        lambda: {
            ZoneId.Z2: _HourZoneAccumulator(set()),
            ZoneId.Z3: _HourZoneAccumulator(set()),
        }
    )
    for row in dvc_rows:
        key = (
            date.fromisoformat(str(row["fecha_operacional"])),
            int(row["hora_operacional"]),
        )
        zone = ZoneId(str(row["zona"]).upper())
        accumulator = grouped[key][zone]
        accumulator.interval_ids.add(str(row["intervalo_operacional"]))
        accumulator.energy_mwh += as_decimal(
            row["energia_equivalente_mwh"],
            field_name="energia_equivalente_mwh",
        )
        accumulator.dvc_usd += as_decimal(
            row["dvc_usd"],
            field_name="dvc_usd",
        )

    hourly_rows: list[dict[str, Any]] = []
    maeq_rows: list[dict[str, Any]] = []
    zero_energy_z2 = 0
    zero_energy_z3 = 0
    total_energy_z2 = Decimal("0")
    total_energy_z3 = Decimal("0")
    total_dvc_z2 = Decimal("0")
    total_dvc_z3 = Decimal("0")

    for hour_month, key in enumerate(sorted(grouped), start=1):
        operational_date, operational_hour = key
        z2 = grouped[key][ZoneId.Z2]
        z3 = grouped[key][ZoneId.Z3]
        total_energy = z2.energy_mwh + z3.energy_mwh
        total_dvc = z2.dvc_usd + z3.dvc_usd
        maeq_z2 = calculate_equivalent_ma(
            z2.dvc_usd,
            z2.energy_mwh,
            zero_tolerance_mwh=dvc_config.zero_energy_tolerance_mwh,
        )
        maeq_z3 = calculate_equivalent_ma(
            z3.dvc_usd,
            z3.energy_mwh,
            zero_tolerance_mwh=dvc_config.zero_energy_tolerance_mwh,
        )
        zero_energy_z2 += int(maeq_z2 is None)
        zero_energy_z3 += int(maeq_z3 is None)
        timestamp = (
            ""
            if operational_hour > 24
            else f"{operational_date.isoformat()}T{operational_hour - 1:02d}:00"
        )
        record = DVCHourV2(
            periodo=period,
            fecha_operacional=operational_date,
            hora_operacional=operational_hour,
            hora_mes_operacional=hour_month,
            timestamp_referencia_hora=timestamp or None,
            timestamp_referencia_ambigua=operational_hour > 24,
            intervalos_z2=len(z2.interval_ids),
            intervalos_z3=len(z3.interval_ids),
            energia_equivalente_z2_mwh=z2.energy_mwh,
            energia_equivalente_z3_mwh=z3.energy_mwh,
            energia_equivalente_total_mwh=total_energy,
            dvc_z2_usd=z2.dvc_usd,
            dvc_z3_usd=z3.dvc_usd,
            dvc_total_usd=total_dvc,
            mai_equivalente_z2_usd_mwh=maeq_z2,
            mai_equivalente_z3_usd_mwh=maeq_z3,
            metodologia_calculo=methodology,
        )
        hourly_rows.append(record.to_csv_row())
        maeq_rows.append(
            {
                "fecha_hora": timestamp,
                "fecha_operacional": operational_date.isoformat(),
                "hora_operacional": operational_hour,
                "hora_mes_operacional": hour_month,
                "hora": hour_month,
                "energia_eq_z2_mwh": f"{z2.energy_mwh:.12f}",
                "energia_eq_z3_mwh": f"{z3.energy_mwh:.12f}",
                "dvc_z2_usd": f"{z2.dvc_usd:.12f}",
                "dvc_z3_usd": f"{z3.dvc_usd:.12f}",
                "mai_eq_z2_usd_mwh": (f"{maeq_z2:.12f}" if maeq_z2 is not None else ""),
                "mai_eq_z3_usd_mwh": (f"{maeq_z3:.12f}" if maeq_z3 is not None else ""),
                "zero_energy_z2": "SI" if maeq_z2 is None else "NO",
                "zero_energy_z3": "SI" if maeq_z3 is None else "NO",
            }
        )
        total_energy_z2 += z2.energy_mwh
        total_energy_z3 += z3.energy_mwh
        total_dvc_z2 += z2.dvc_usd
        total_dvc_z3 += z3.dvc_usd

    metrics = {
        "zero_energy_hours_z2": zero_energy_z2,
        "zero_energy_hours_z3": zero_energy_z3,
        "hours": len(hourly_rows),
        "dvc_z2_usd": float(total_dvc_z2),
        "dvc_z3_usd": float(total_dvc_z3),
        "dvc_total_usd": float(total_dvc_z2 + total_dvc_z3),
        "energia_eq_z2_mwh": float(total_energy_z2),
        "energia_eq_z3_mwh": float(total_energy_z3),
        "energia_eq_total_mwh": float(total_energy_z2 + total_energy_z3),
    }
    return hourly_rows, maeq_rows, metrics


__all__ = [
    "CompiledModulation",
    "aggregate_dvc_hour_rows_fast",
    "build_dvc_interval_rows_fast",
    "compile_modulations",
]
