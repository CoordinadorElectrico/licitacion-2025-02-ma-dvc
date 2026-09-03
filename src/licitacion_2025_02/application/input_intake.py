"""Ingreso auditable de insumos mensuales, semestrales y anuales."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..domain.period import Period, parse_period
from ..infrastructure.hashing import sha256_file

ImportMode = Literal["HARDLINK", "COPY", "REUSED"]


@dataclass(frozen=True, slots=True)
class InputRequirement:
    """Archivo requerido por un período y su destino canónico."""

    key: str
    label: str
    destination: str
    extensions: tuple[str, ...]
    category: str
    required: bool = True

    def destination_path(self, root: Path) -> Path:
        return (root / self.destination).resolve()

    def to_dict(self, root: Path) -> dict[str, object]:
        path = self.destination_path(root)
        return {
            "key": self.key,
            "label": self.label,
            "destination": self.destination,
            "path": path.as_posix(),
            "extensions": list(self.extensions),
            "category": self.category,
            "required": self.required,
            "exists": path.is_file(),
            "size_bytes": path.stat().st_size if path.is_file() else None,
            "sha256": sha256_file(path) if path.is_file() else None,
        }


@dataclass(frozen=True, slots=True)
class InputImportResult:
    """Resultado de importar un archivo al layout operacional."""

    key: str
    source: str
    destination: str
    mode: ImportMode
    size_bytes: int
    sha256: str

    def to_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "source": self.source,
            "destination": self.destination,
            "mode": self.mode,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
        }


@dataclass(frozen=True, slots=True)
class InputSyncReport:
    """Resultado de sincronizar un rango desde una raíz canónica externa."""

    status: str
    source_root: str
    destination_root: str
    start_period: str
    end_period: str
    imported: tuple[InputImportResult, ...]
    reused: tuple[InputImportResult, ...]
    missing: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return self.status == "PASS"

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "source_root": self.source_root,
            "destination_root": self.destination_root,
            "start_period": self.start_period,
            "end_period": self.end_period,
            "imported": [item.to_dict() for item in self.imported],
            "reused": [item.to_dict() for item in self.reused],
            "missing": list(self.missing),
        }


def requirements_for_period(period: str | Period) -> tuple[InputRequirement, ...]:
    """Devuelve el inventario canónico para un período productivo."""

    parsed = period if isinstance(period, Period) else parse_period(period)
    yyyymm = parsed.yyyymm
    yymm = parsed.yymm
    semester = f"{parsed.year}S{1 if parsed.month <= 6 else 2}"

    requirements = [
        InputRequirement(
            key="cmg_15min",
            label="Costo marginal quinceminutal",
            destination=f"data/raw/{yyyymm}/cmg/cmg{yymm}_15min_formateado.csv",
            extensions=("csv",),
            category="Mensual",
        ),
        InputRequirement(
            key="balance_norte",
            label="Balance valorizado Norte",
            destination=(
                f"data/raw/{yyyymm}/balance/Medidas_Valorizadas_15min_Norte Distribución.csv"
            ),
            extensions=("csv",),
            category="Mensual",
        ),
        InputRequirement(
            key="balance_sur",
            label="Balance valorizado Sur",
            destination=(
                f"data/raw/{yyyymm}/balance/Medidas_Valorizadas_15min_Sur Distribución.csv"
            ),
            extensions=("csv",),
            category="Mensual",
        ),
        InputRequirement(
            key="asignacion_dx",
            label="Asignación DX / MCYF",
            destination=(f"inputs/monthly/{yyyymm}/dvc/asignacion_dx/Asignacion DX {yymm}Def.csv"),
            extensions=("csv",),
            category="Mensual",
        ),
        InputRequirement(
            key="losses_annual",
            label=f"Factores de pérdidas zonales {parsed.year}",
            destination=(
                f"inputs/annual/{parsed.year}/dvc/perdidas_zonales/"
                f"{parsed.year}-ART-Perdidas Zonales.xlsx"
            ),
            extensions=("xlsx",),
            category="Anual",
        ),
    ]

    if parsed.month > 6:
        requirements.extend(
            [
                InputRequirement(
                    key="fr_semester",
                    label="Factores de referenciación del segundo semestre",
                    destination=(
                        f"inputs/semester/{semester}/dvc/factores_referenciacion/"
                        f"FR_Tablas_2doSem{parsed.year}.xlsx"
                    ),
                    extensions=("xlsx",),
                    category="Semestral",
                ),
                InputRequirement(
                    key="withdrawal_dictionary",
                    label="Diccionario de barras de retiro",
                    destination=(
                        f"inputs/semester/{semester}/dvc/diccionario_barras_retiro/"
                        f"diccionario_barras_retiro_fr__{semester}.csv"
                    ),
                    extensions=("csv",),
                    category="Semestral",
                ),
                InputRequirement(
                    key="purchase_points",
                    label="Puntos de compra de la licitación",
                    destination=(
                        f"inputs/semester/{semester}/dvc/puntos_compra/"
                        f"puntos_compra_licitacion_2025_02__{semester}.csv"
                    ),
                    extensions=("csv",),
                    category="Semestral",
                ),
            ]
        )

    return tuple(requirements)


def inventory(root: Path, period: str | Period) -> dict[str, object]:
    """Inspecciona el layout y devuelve un reporte listo para CLI/GUI."""

    resolved_root = root.expanduser().resolve()
    parsed = period if isinstance(period, Period) else parse_period(period)
    items = tuple(item.to_dict(resolved_root) for item in requirements_for_period(parsed))
    missing = tuple(str(item["key"]) for item in items if item["required"] and not item["exists"])
    return {
        "schema_version": "1.0.0",
        "status": "PASS" if not missing else "BLOCKED",
        "period": parsed.yyyymm,
        "root": resolved_root.as_posix(),
        "items": list(items),
        "missing": list(missing),
        "ready": not missing,
        "next_action": "Ejecutar preflight" if not missing else "Importar insumos faltantes",
    }


def import_input(
    root: Path,
    period: str | Period,
    key: str,
    source: Path,
    *,
    replace: bool = False,
) -> InputImportResult:
    """Importa por hardlink cuando es posible y copia de forma atómica como fallback."""

    resolved_root = root.expanduser().resolve()
    source_path = source.expanduser().resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"No existe el archivo seleccionado: {source_path}")
    if source_path.stat().st_size <= 0:
        raise ValueError(f"El archivo seleccionado está vacío: {source_path}")

    requirements = {item.key: item for item in requirements_for_period(period)}
    try:
        requirement = requirements[key]
    except KeyError as exc:
        raise ValueError(f"Tipo de insumo no reconocido para el período: {key!r}.") from exc

    suffix = source_path.suffix.casefold().lstrip(".")
    if suffix not in {item.casefold().lstrip(".") for item in requirement.extensions}:
        expected = ", ".join(requirement.extensions)
        raise ValueError(
            f"Extensión incompatible para {requirement.label}: {source_path.suffix}; "
            f"se esperaba {expected}."
        )

    destination = requirement.destination_path(resolved_root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_sha = sha256_file(source_path)
    if destination.is_file():
        destination_sha = sha256_file(destination)
        if destination_sha == source_sha:
            return InputImportResult(
                key=key,
                source=source_path.as_posix(),
                destination=destination.as_posix(),
                mode="REUSED",
                size_bytes=destination.stat().st_size,
                sha256=destination_sha,
            )
        if not replace:
            raise FileExistsError(
                f"Ya existe un archivo distinto para {requirement.label}: {destination}. "
                "Confirme reemplazo antes de continuar."
            )
        destination.unlink()

    mode: ImportMode = "HARDLINK"
    try:
        os.link(source_path, destination)
    except OSError:
        mode = "COPY"
        temporary = destination.with_name(f".{destination.name}.copying")
        temporary.unlink(missing_ok=True)
        try:
            shutil.copy2(source_path, temporary)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    destination_sha = sha256_file(destination)
    if destination_sha != source_sha:
        destination.unlink(missing_ok=True)
        raise OSError(
            f"La copia de {requirement.label} no conserva SHA-256: "
            f"{source_sha} != {destination_sha}."
        )
    return InputImportResult(
        key=key,
        source=source_path.as_posix(),
        destination=destination.as_posix(),
        mode=mode,
        size_bytes=destination.stat().st_size,
        sha256=destination_sha,
    )


def _periods_between(start: str | Period, end: str | Period) -> tuple[Period, ...]:
    first = start if isinstance(start, Period) else parse_period(start)
    last = end if isinstance(end, Period) else parse_period(end)
    if last < first:
        raise ValueError("El período final no puede ser anterior al inicial.")
    values: list[Period] = []
    current = first
    while current <= last:
        values.append(current)
        current = current.shift(1)
    return tuple(values)


def sync_inputs(
    destination_root: Path,
    source_root: Path,
    start_period: str | Period,
    end_period: str | Period,
    *,
    replace: bool = False,
) -> InputSyncReport:
    """Importa todos los insumos canónicos de un rango desde una carpeta externa."""

    source_base = source_root.expanduser().resolve()
    destination_base = destination_root.expanduser().resolve()
    if not source_base.is_dir():
        raise FileNotFoundError(f"No existe la raíz fuente de insumos: {source_base}")
    periods = _periods_between(start_period, end_period)
    imported: list[InputImportResult] = []
    reused: list[InputImportResult] = []
    missing: list[str] = []
    seen: set[tuple[str, str]] = set()
    for period in periods:
        for requirement in requirements_for_period(period):
            identity = (requirement.key, requirement.destination)
            if identity in seen:
                continue
            seen.add(identity)
            source = source_base / requirement.destination
            if not source.is_file():
                missing.append(requirement.destination)
                continue
            result = import_input(
                destination_base,
                period,
                requirement.key,
                source,
                replace=replace,
            )
            (reused if result.mode == "REUSED" else imported).append(result)
    return InputSyncReport(
        status="PASS" if not missing else "FAIL",
        source_root=source_base.as_posix(),
        destination_root=destination_base.as_posix(),
        start_period=periods[0].yyyymm,
        end_period=periods[-1].yyyymm,
        imported=tuple(imported),
        reused=tuple(reused),
        missing=tuple(sorted(set(missing))),
    )


__all__ = [
    "ImportMode",
    "InputImportResult",
    "InputRequirement",
    "InputSyncReport",
    "import_input",
    "inventory",
    "requirements_for_period",
    "sync_inputs",
]
