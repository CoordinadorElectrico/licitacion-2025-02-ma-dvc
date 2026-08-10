"""Exportación streaming de artefactos canónicos al layout histórico v0.3."""

from __future__ import annotations

import csv
import os
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from pydantic import ValidationError

from ..domain.artifacts import (
    ArtifactModel,
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from ..domain.period import Period, parse_period
from ..infrastructure.csv_io import csv_encoding
from ..infrastructure.hashing import sha256_file

LEGACY_SCHEMA_ID = "v0.3"
Mapper = Callable[[Mapping[str, str]], tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class LegacyExportSources:
    """Ocho artefactos canónicos requeridos por la compatibilidad v0.3."""

    ma_z2: Path
    ma_z3: Path
    assigned_z2: Path
    assigned_z3: Path
    purchase_z2: Path
    purchase_z3: Path
    dvc_interval: Path
    dvc_hour: Path


@dataclass(frozen=True, slots=True)
class ExportedArtifact:
    artifact: str
    source: str
    output: str
    rows: int
    source_sha256: str
    output_sha256: str
    source_schema: str
    target_schema: str = LEGACY_SCHEMA_ID


@dataclass(frozen=True, slots=True)
class LegacyExportReport:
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


def _yes_no(value: str) -> str:
    return "SI" if value.strip().casefold() in {"1", "true", "si", "sí", "yes"} else "NO"


def _fecha(value: str) -> str:
    return value.replace("-", "")


def _operational(row: Mapping[str, str]) -> dict[str, str]:
    timestamp = row.get("timestamp_referencia", "") or ""
    return {
        "fecha": _fecha(row["fecha_operacional"]),
        "hora": row["hora_operacional"],
        "cuarto_hora": row["cuarto_hora"],
        "timestamp_intervalo": timestamp,
        "fecha_operacional": row["fecha_operacional"],
        "hora_operacional": row["hora_operacional"],
        "hora_mes_operacional": row["hora_mes_operacional"],
        "intervalo_operacional": row["intervalo_operacional"],
        "timestamp_referencia": timestamp,
        "timestamp_referencia_ambigua": _yes_no(row["timestamp_referencia_ambigua"]),
    }


def _tuple(fields: tuple[str, ...], payload: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(str(payload.get(field, "")) for field in fields)


LEGACY_MA_FIELDS = (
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
)
LEGACY_ASSIGNED_WITHDRAWAL_FIELDS = (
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
)
LEGACY_PURCHASE_POINT_FIELDS = (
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
)
LEGACY_DVC_INTERVAL_FIELDS = (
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
)
LEGACY_DVC_HOUR_FIELDS = (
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
)


def _ma(row: Mapping[str, str]) -> tuple[str, ...]:
    payload = {
        "periodo": row["periodo"],
        "yymm": row["periodo"][2:],
        **_operational(row),
        "zona": row["zona"].lower(),
        "barra_oferta": row["barra_oferta"],
        "tension": row["tension_oferta_kv"],
        "cmg_usd_mwh": row["cmg_usd_mwh"],
        # Alias histórico: PCi, no PrecioEnergía indexado.
        "precio_contrato_usd_mwh": row["pci_usd_mwh"],
        "pmme_usd_mwh": row["pmme_usd_mwh"],
        "limite_inferior_usd_mwh": row["limite_inferior_usd_mwh"],
        "limite_activacion_inferior_usd_mwh": row["limite_activacion_inferior_usd_mwh"],
        "limite_activacion_superior_usd_mwh": row["limite_activacion_superior_usd_mwh"],
        "limite_superior_usd_mwh": row["limite_superior_usd_mwh"],
        "banda_ma": row["banda_ma"],
        "mai_usd_mwh": row["mai_usd_mwh"],
        "fuente_cmg": row["fuente_cmg"],
        "metodologia": row["metodologia_calculo"],
        "motor_calculo": row["motor_calculo"],
    }
    return _tuple(LEGACY_MA_FIELDS, payload)


def _assigned(row: Mapping[str, str]) -> tuple[str, ...]:
    payload = {
        "nombre_barra": row["nombre_barra_retiro"],
        "tension": row["tension_retiro_kv"],
        "clave": row["clave"],
        "Cuarto de Hora": row.get("cuarto_hora_mes_origen", "") or "",
        "Fecha_Medicion": row.get("fecha_medicion_origen", "") or "",
        **_operational(row),
        "descripcion": row.get("descripcion", "") or "",
        "medida_3": row["energia_asignada_kwh"],
        "medida_3_original": row["energia_retiro_original_kwh"],
        "factor_licitacion_2025_02": row["factor_asignacion"],
        "zona_licitacion": row["zona"],
        "metodo_asignacion": row["metodo_asignacion"],
        "Zona": row.get("zona_balance_origen", "") or "",
        "Nombre_Corto": row["nombre_corto"],
    }
    return _tuple(LEGACY_ASSIGNED_WITHDRAWAL_FIELDS, payload)


def _purchase(row: Mapping[str, str]) -> tuple[str, ...]:
    energy = row["energia_punto_compra_kwh"]
    payload = {
        **_operational(row),
        "zona": row["zona"],
        "barra_pto_compra": row["barra_punto_compra"],
        "Barra_Pto_Compra": row["barra_punto_compra"],
        "energia_pto_compra_kwh": energy,
        "medida_3": energy,
        "source_rows_count": row["source_rows_count"],
        "sign_convention": "mantiene_signo_balance_kwh",
    }
    return _tuple(LEGACY_PURCHASE_POINT_FIELDS, payload)


def _dvc_interval(row: Mapping[str, str]) -> tuple[str, ...]:
    payload = {
        **_operational(row),
        "zona": row["zona"],
        "barra_pto_compra": row["barra_punto_compra"],
        "Barra_Pto_Compra": row["barra_punto_compra"],
        "energia_pto_compra_kwh": row["energia_punto_compra_kwh"],
        "fm": row["fm_punto_compra"],
        "fm_po": row["fm_punto_oferta"],
        "factor_modulacion": row["factor_modulacion"],
        "energia_eq_mwh": row["energia_equivalente_mwh"],
        "mai_usd_mwh": row["mai_usd_mwh"],
        "dvc_usd": row["dvc_usd"],
        "source_rows_count": row["source_rows_count"],
        "metodologia_calculo": row["metodologia_calculo"],
        "sign_convention": "retiro_kwh_a_mwh_mediante_division_por_-1000",
    }
    return _tuple(LEGACY_DVC_INTERVAL_FIELDS, payload)


def _dvc_hour(row: Mapping[str, str]) -> tuple[str, ...]:
    payload = {
        "fecha_hora": f"{row['fecha_operacional']} {int(row['hora_operacional']):02d}:00",
        "fecha_operacional": row["fecha_operacional"],
        "hora_operacional": row["hora_operacional"],
        "hora_mes_operacional": row["hora_mes_operacional"],
        "hora": row["hora_mes_operacional"],
        "timestamp_referencia_hora": row.get("timestamp_referencia_hora", "") or "",
        "timestamp_referencia_ambigua": _yes_no(row["timestamp_referencia_ambigua"]),
        "energia_eq_z2_mwh": row["energia_equivalente_z2_mwh"],
        "energia_eq_z3_mwh": row["energia_equivalente_z3_mwh"],
        "energia_eq_total_mwh": row["energia_equivalente_total_mwh"],
        "dvc_z2_usd": row["dvc_z2_usd"],
        "dvc_z3_usd": row["dvc_z3_usd"],
        "dvc_total_usd": row["dvc_total_usd"],
        "mai_eq_z2_usd_mwh": row.get("mai_equivalente_z2_usd_mwh", "") or "",
        "mai_eq_z3_usd_mwh": row.get("mai_equivalente_z3_usd_mwh", "") or "",
        "metodologia_calculo": row["metodologia_calculo"],
    }
    return _tuple(LEGACY_DVC_HOUR_FIELDS, payload)


class _RowView(Mapping[str, str]):
    def __init__(self, header: tuple[str, ...], index: dict[str, int], row: list[str]) -> None:
        self.header = header
        self.index = index
        self.row = row

    def __getitem__(self, key: str) -> str:
        return self.row[self.index[key]]

    def __iter__(self) -> Iterator[str]:
        return iter(self.header)

    def __len__(self) -> int:
        return len(self.header)


def _export_one[ArtifactT: ArtifactModel](
    source: Path,
    destination: Path,
    model_type: type[ArtifactT],
    fields: tuple[str, ...],
    mapper: Mapper,
    artifact: str,
    *,
    delimiter: str,
    sample_first: int = 32,
    sample_every: int = 250_000,
) -> ExportedArtifact:
    source_hash = sha256_file(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    rows = 0
    temporary: Path | None = None
    try:
        with source.open(
            "r",
            encoding=csv_encoding("utf-8-sig"),
            newline="",
            buffering=8 * 1024**2,
        ) as src:
            reader = csv.reader(src, delimiter=delimiter)
            header = tuple(next(reader))
            expected = tuple(model_type.csv_fields())
            if header != expected:
                raise ValueError(f"Encabezado incompatible en {source}: {header} != {expected}")
            index = {name: position for position, name in enumerate(header)}
            with NamedTemporaryFile(
                "w",
                encoding="utf-8-sig",
                newline="",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".tmp",
                delete=False,
            ) as out:
                temporary = Path(out.name)
                writer = csv.writer(out, delimiter=delimiter)
                writer.writerow(fields)
                for row in reader:
                    rows += 1
                    if len(row) != len(header):
                        raise ValueError(f"Fila {rows + 1} con ancho inválido en {source}.")
                    view = _RowView(header, index, row)
                    if rows <= sample_first or rows % sample_every == 0:
                        try:
                            model_type.model_validate(dict(view))
                        except ValidationError as exc:
                            raise ValueError(f"Fila canónica inválida en {source}: {exc}") from exc
                    writer.writerow(mapper(view))
                out.flush()
                os.fsync(out.fileno())
        if temporary is None:
            raise RuntimeError("No se creó el archivo temporal de exportación.")
        os.replace(temporary, destination)
    except BaseException:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise
    return ExportedArtifact(
        artifact=artifact,
        source=source.as_posix(),
        output=destination.as_posix(),
        rows=rows,
        source_sha256=source_hash,
        output_sha256=sha256_file(destination),
        source_schema=model_type.schema_id,
    )


def export_v03_from_sources(
    sources: LegacyExportSources,
    period: str | Period,
    destination_root: Path,
    *,
    delimiter: str = ";",
) -> LegacyExportReport:
    parsed = parse_period(period)
    if destination_root.exists():
        raise FileExistsError(f"La exportación inmutable ya existe: {destination_root}")
    destination_root.mkdir(parents=True)
    specs = (
        (sources.ma_z2, MAIntervalV2, LEGACY_MA_FIELDS, _ma, "ma_interval_z2"),
        (sources.ma_z3, MAIntervalV2, LEGACY_MA_FIELDS, _ma, "ma_interval_z3"),
        (
            sources.assigned_z2,
            RetiroAsignadoIntervalV2,
            LEGACY_ASSIGNED_WITHDRAWAL_FIELDS,
            _assigned,
            "assigned_withdrawal_interval_z2",
        ),
        (
            sources.assigned_z3,
            RetiroAsignadoIntervalV2,
            LEGACY_ASSIGNED_WITHDRAWAL_FIELDS,
            _assigned,
            "assigned_withdrawal_interval_z3",
        ),
        (
            sources.purchase_z2,
            EnergiaPuntoCompraIntervalV2,
            LEGACY_PURCHASE_POINT_FIELDS,
            _purchase,
            "purchase_point_energy_interval_z2",
        ),
        (
            sources.purchase_z3,
            EnergiaPuntoCompraIntervalV2,
            LEGACY_PURCHASE_POINT_FIELDS,
            _purchase,
            "purchase_point_energy_interval_z3",
        ),
        (
            sources.dvc_interval,
            DVCIntervalV2,
            LEGACY_DVC_INTERVAL_FIELDS,
            _dvc_interval,
            "dvc_interval",
        ),
        (sources.dvc_hour, DVCHourV2, LEGACY_DVC_HOUR_FIELDS, _dvc_hour, "dvc_hour"),
    )
    artifacts = []
    for source, model, fields, mapper, name in specs:
        artifacts.append(
            _export_one(
                source,
                destination_root / source.name,
                model,
                fields,
                mapper,
                name,
                delimiter=delimiter,
            )
        )
    return LegacyExportReport(
        parsed.iso, LEGACY_SCHEMA_ID, destination_root.as_posix(), tuple(artifacts)
    )


def sources_from_in_place(repo_root: Path, period: str | Period) -> LegacyExportSources:
    parsed = parse_period(period)
    processed = repo_root / "data" / "processed" / parsed.yyyymm
    reports = repo_root / "reports" / "dvc" / parsed.yyyymm
    return LegacyExportSources(
        ma_z2=processed / "ma" / "mai_15min" / f"mai_15min__z2__{parsed.yyyymm}.csv",
        ma_z3=processed / "ma" / "mai_15min" / f"mai_15min__z3__{parsed.yyyymm}.csv",
        assigned_z2=processed
        / "dvc"
        / "retiros_asignados_15min"
        / f"retiros_asignados_15min__z2__{parsed.yyyymm}.csv",
        assigned_z3=processed
        / "dvc"
        / "retiros_asignados_15min"
        / f"retiros_asignados_15min__z3__{parsed.yyyymm}.csv",
        purchase_z2=processed
        / "dvc"
        / "pto_compra_15min"
        / f"energia_pto_compra_15min__z2__{parsed.yyyymm}.csv",
        purchase_z3=processed
        / "dvc"
        / "pto_compra_15min"
        / f"energia_pto_compra_15min__z3__{parsed.yyyymm}.csv",
        dvc_interval=reports / f"dvc_15min__{parsed.yyyymm}.csv",
        dvc_hour=reports / f"dvc_horario__{parsed.yyyymm}.csv",
    )


def export_v03(
    repo_root: Path,
    period: str | Period,
    *,
    output_dir: Path | None = None,
    delimiter: str = ";",
) -> LegacyExportReport:
    parsed = parse_period(period)
    destination = output_dir or repo_root / "exports" / "v0.3" / parsed.yyyymm
    return export_v03_from_sources(
        sources_from_in_place(repo_root, parsed),
        parsed,
        destination.resolve(),
        delimiter=delimiter,
    )


__all__ = [
    "ExportedArtifact",
    "LegacyExportReport",
    "LegacyExportSources",
    "export_v03",
    "export_v03_from_sources",
    "sources_from_in_place",
]
