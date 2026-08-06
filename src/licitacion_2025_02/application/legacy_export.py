"""Exportación explícita de artefactos canónicos al esquema histórico v0.3."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..domain.artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from ..domain.period import Period, parse_period
from ..infrastructure.artifact_io import read_artifact_csv
from ..infrastructure.csv_io import write_csv

LEGACY_SCHEMA_ID = "v0.3"


@dataclass(frozen=True, slots=True)
class ExportedArtifact:
    """Resultado de exportar un artefacto al esquema histórico."""

    artifact: str
    source: str
    output: str
    rows: int


@dataclass(frozen=True, slots=True)
class LegacyExportReport:
    """Informe completo de una exportación de compatibilidad."""

    period: str
    schema: str
    output_dir: str
    artifacts: tuple[ExportedArtifact, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "period": self.period,
            "schema": self.schema,
            "output_dir": self.output_dir,
            "artifacts": [asdict(item) for item in self.artifacts],
            "status": "PASS",
        }


def _legacy_operational_fields(record: Any) -> dict[str, Any]:
    timestamp = record.timestamp_referencia or ""
    return {
        "fecha": record.fecha_operacional.strftime("%Y%m%d"),
        "hora": record.hora_operacional,
        "cuarto_hora": record.cuarto_hora,
        "timestamp_intervalo": timestamp,
        "fecha_operacional": record.fecha_operacional.isoformat(),
        "hora_operacional": record.hora_operacional,
        "hora_mes_operacional": record.hora_mes_operacional,
        "intervalo_operacional": record.intervalo_operacional,
        "timestamp_referencia": timestamp,
        "timestamp_referencia_ambigua": ("SI" if record.timestamp_referencia_ambigua else "NO"),
    }


def _export_ma_record(record: MAIntervalV2) -> dict[str, Any]:
    return {
        "periodo": record.periodo,
        "yymm": record.periodo[2:],
        **_legacy_operational_fields(record),
        "zona": record.zona.value.lower(),
        "barra_oferta": record.barra_oferta,
        "tension": record.tension_oferta_kv,
        "cmg_usd_mwh": str(record.cmg_usd_mwh),
        "precio_contrato_usd_mwh": str(record.pci_usd_mwh),
        "pmme_usd_mwh": str(record.pmme_usd_mwh),
        "limite_inferior_usd_mwh": str(record.limite_inferior_usd_mwh),
        "limite_activacion_inferior_usd_mwh": str(record.limite_activacion_inferior_usd_mwh),
        "limite_activacion_superior_usd_mwh": str(record.limite_activacion_superior_usd_mwh),
        "limite_superior_usd_mwh": str(record.limite_superior_usd_mwh),
        "banda_ma": record.banda_ma.value,
        "mai_usd_mwh": str(record.mai_usd_mwh),
        "fuente_cmg": record.fuente_cmg,
        "metodologia": record.metodologia_calculo,
        "motor_calculo": record.motor_calculo,
    }


def _export_assigned_withdrawal_record(
    record: RetiroAsignadoIntervalV2,
) -> dict[str, Any]:
    return {
        "nombre_barra": record.nombre_barra_retiro,
        "tension": record.tension_retiro_kv,
        "clave": record.clave,
        "Cuarto de Hora": record.cuarto_hora_mes_origen or "",
        "Fecha_Medicion": record.fecha_medicion_origen or "",
        **_legacy_operational_fields(record),
        "descripcion": record.descripcion or "",
        "medida_3": str(record.energia_asignada_kwh),
        "medida_3_original": str(record.energia_retiro_original_kwh),
        "factor_licitacion_2025_02": str(record.factor_asignacion),
        "zona_licitacion": record.zona.value,
        "metodo_asignacion": record.metodo_asignacion,
        "Zona": record.zona_balance_origen or "",
        "Nombre_Corto": record.nombre_corto,
    }


def _export_purchase_point_record(
    record: EnergiaPuntoCompraIntervalV2,
) -> dict[str, Any]:
    energy = str(record.energia_punto_compra_kwh)
    return {
        **_legacy_operational_fields(record),
        "zona": record.zona.value,
        "barra_pto_compra": record.barra_punto_compra,
        "Barra_Pto_Compra": record.barra_punto_compra,
        "energia_pto_compra_kwh": energy,
        "medida_3": energy,
        "source_rows_count": record.source_rows_count,
        "sign_convention": "mantiene_signo_balance_kwh",
    }


def _export_dvc_interval_record(record: DVCIntervalV2) -> dict[str, Any]:
    return {
        **_legacy_operational_fields(record),
        "zona": record.zona.value,
        "barra_pto_compra": record.barra_punto_compra,
        "Barra_Pto_Compra": record.barra_punto_compra,
        "energia_pto_compra_kwh": str(record.energia_punto_compra_kwh),
        "fm": str(record.fm_punto_compra),
        "fm_po": str(record.fm_punto_oferta),
        "factor_modulacion": str(record.factor_modulacion),
        "energia_eq_mwh": str(record.energia_equivalente_mwh),
        "mai_usd_mwh": str(record.mai_usd_mwh),
        "dvc_usd": str(record.dvc_usd),
        "source_rows_count": record.source_rows_count,
        "metodologia_calculo": record.metodologia_calculo,
        "sign_convention": "retiro_kwh_a_mwh_mediante_division_por_-1000",
    }


def _export_dvc_hour_record(record: DVCHourV2) -> dict[str, Any]:
    timestamp = record.timestamp_referencia_hora or ""
    return {
        "fecha_hora": f"{record.fecha_operacional.isoformat()} {record.hora_operacional:02d}:00",
        "fecha_operacional": record.fecha_operacional.isoformat(),
        "hora_operacional": record.hora_operacional,
        "hora_mes_operacional": record.hora_mes_operacional,
        "hora": record.hora_mes_operacional,
        "timestamp_referencia_hora": timestamp,
        "timestamp_referencia_ambigua": ("SI" if record.timestamp_referencia_ambigua else "NO"),
        "energia_eq_z2_mwh": str(record.energia_equivalente_z2_mwh),
        "energia_eq_z3_mwh": str(record.energia_equivalente_z3_mwh),
        "energia_eq_total_mwh": str(record.energia_equivalente_total_mwh),
        "dvc_z2_usd": str(record.dvc_z2_usd),
        "dvc_z3_usd": str(record.dvc_z3_usd),
        "dvc_total_usd": str(record.dvc_total_usd),
        "mai_eq_z2_usd_mwh": (
            ""
            if record.mai_equivalente_z2_usd_mwh is None
            else str(record.mai_equivalente_z2_usd_mwh)
        ),
        "mai_eq_z3_usd_mwh": (
            ""
            if record.mai_equivalente_z3_usd_mwh is None
            else str(record.mai_equivalente_z3_usd_mwh)
        ),
        "metodologia_calculo": record.metodologia_calculo,
    }


LEGACY_MA_FIELDS = [
    "periodo",
    "yymm",
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
    "zona",
    "barra_oferta",
    "tension",
    "cmg_usd_mwh",
    "precio_contrato_usd_mwh",
    "pmme_usd_mwh",
    "limite_inferior_usd_mwh",
    "limite_activacion_inferior_usd_mwh",
    "limite_activacion_superior_usd_mwh",
    "limite_superior_usd_mwh",
    "banda_ma",
    "mai_usd_mwh",
    "fuente_cmg",
    "metodologia",
    "motor_calculo",
]

LEGACY_ASSIGNED_WITHDRAWAL_FIELDS = [
    "nombre_barra",
    "tension",
    "clave",
    "Cuarto de Hora",
    "Fecha_Medicion",
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
    "descripcion",
    "medida_3",
    "medida_3_original",
    "factor_licitacion_2025_02",
    "zona_licitacion",
    "metodo_asignacion",
    "Zona",
    "Nombre_Corto",
]

LEGACY_PURCHASE_POINT_FIELDS = [
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
    "zona",
    "barra_pto_compra",
    "Barra_Pto_Compra",
    "energia_pto_compra_kwh",
    "medida_3",
    "source_rows_count",
    "sign_convention",
]

LEGACY_DVC_INTERVAL_FIELDS = [
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
    "zona",
    "barra_pto_compra",
    "Barra_Pto_Compra",
    "energia_pto_compra_kwh",
    "fm",
    "fm_po",
    "factor_modulacion",
    "energia_eq_mwh",
    "mai_usd_mwh",
    "dvc_usd",
    "source_rows_count",
    "metodologia_calculo",
    "sign_convention",
]

LEGACY_DVC_HOUR_FIELDS = [
    "fecha_hora",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "hora",
    "timestamp_referencia_hora",
    "timestamp_referencia_ambigua",
    "energia_eq_z2_mwh",
    "energia_eq_z3_mwh",
    "energia_eq_total_mwh",
    "dvc_z2_usd",
    "dvc_z3_usd",
    "dvc_total_usd",
    "mai_eq_z2_usd_mwh",
    "mai_eq_z3_usd_mwh",
    "metodologia_calculo",
]


def _export_one(
    *,
    source: Path,
    destination: Path,
    model_type: type[Any],
    fieldnames: list[str],
    mapper: Any,
    artifact_name: str,
    delimiter: str,
) -> ExportedArtifact:
    records = read_artifact_csv(source, model_type, delimiter=delimiter)
    write_csv(
        destination,
        fieldnames,
        (mapper(record) for record in records),
        delimiter,
        encoding="utf-8",
        extrasaction="raise",
        atomic=True,
    )
    return ExportedArtifact(
        artifact=artifact_name,
        source=source.as_posix(),
        output=destination.as_posix(),
        rows=len(records),
    )


def export_v03(
    repo_root: Path,
    period: str | Period,
    *,
    output_dir: Path | None = None,
    delimiter: str = ";",
) -> LegacyExportReport:
    """Exporta los cinco artefactos canónicos al layout histórico v0.3."""

    parsed = parse_period(period)
    destination_root = (
        output_dir.resolve()
        if output_dir is not None
        else (repo_root / "exports" / "v0.3" / parsed.yyyymm).resolve()
    )
    destination_root.mkdir(parents=True, exist_ok=True)

    artifacts: list[ExportedArtifact] = []

    for zone in ("z2", "z3"):
        artifacts.append(
            _export_one(
                source=(
                    repo_root
                    / "data"
                    / "processed"
                    / parsed.yyyymm
                    / "ma"
                    / "mai_15min"
                    / f"mai_15min__{zone}__{parsed.yyyymm}.csv"
                ),
                destination=destination_root / f"mai_15min__{zone}__{parsed.yyyymm}.csv",
                model_type=MAIntervalV2,
                fieldnames=LEGACY_MA_FIELDS,
                mapper=_export_ma_record,
                artifact_name=f"ma_interval_{zone}",
                delimiter=delimiter,
            )
        )
        artifacts.append(
            _export_one(
                source=(
                    repo_root
                    / "data"
                    / "processed"
                    / parsed.yyyymm
                    / "dvc"
                    / "retiros_asignados_15min"
                    / f"retiros_asignados_15min__{zone}__{parsed.yyyymm}.csv"
                ),
                destination=destination_root
                / f"retiros_asignados_15min__{zone}__{parsed.yyyymm}.csv",
                model_type=RetiroAsignadoIntervalV2,
                fieldnames=LEGACY_ASSIGNED_WITHDRAWAL_FIELDS,
                mapper=_export_assigned_withdrawal_record,
                artifact_name=f"assigned_withdrawal_interval_{zone}",
                delimiter=delimiter,
            )
        )
        artifacts.append(
            _export_one(
                source=(
                    repo_root
                    / "data"
                    / "processed"
                    / parsed.yyyymm
                    / "dvc"
                    / "pto_compra_15min"
                    / f"energia_pto_compra_15min__{zone}__{parsed.yyyymm}.csv"
                ),
                destination=destination_root
                / f"energia_pto_compra_15min__{zone}__{parsed.yyyymm}.csv",
                model_type=EnergiaPuntoCompraIntervalV2,
                fieldnames=LEGACY_PURCHASE_POINT_FIELDS,
                mapper=_export_purchase_point_record,
                artifact_name=f"purchase_point_energy_interval_{zone}",
                delimiter=delimiter,
            )
        )

    artifacts.append(
        _export_one(
            source=(
                repo_root / "reports" / "dvc" / parsed.yyyymm / f"dvc_15min__{parsed.yyyymm}.csv"
            ),
            destination=destination_root / f"dvc_15min__{parsed.yyyymm}.csv",
            model_type=DVCIntervalV2,
            fieldnames=LEGACY_DVC_INTERVAL_FIELDS,
            mapper=_export_dvc_interval_record,
            artifact_name="dvc_interval",
            delimiter=delimiter,
        )
    )
    artifacts.append(
        _export_one(
            source=(
                repo_root / "reports" / "dvc" / parsed.yyyymm / f"dvc_horario__{parsed.yyyymm}.csv"
            ),
            destination=destination_root / f"dvc_horario__{parsed.yyyymm}.csv",
            model_type=DVCHourV2,
            fieldnames=LEGACY_DVC_HOUR_FIELDS,
            mapper=_export_dvc_hour_record,
            artifact_name="dvc_hour",
            delimiter=delimiter,
        )
    )

    return LegacyExportReport(
        period=parsed.iso,
        schema=LEGACY_SCHEMA_ID,
        output_dir=destination_root.as_posix(),
        artifacts=tuple(artifacts),
    )


__all__ = [
    "ExportedArtifact",
    "LegacyExportReport",
    "export_v03",
]
