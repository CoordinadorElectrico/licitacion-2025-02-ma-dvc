"""Captura y verifica el baseline auténtico de las corridas liberadas v0.4.0.

La herramienta no recalcula MA/DVC ni selecciona la corrida más reciente. Consume
una selección humana explícita de seis ``run_id`` y exige que cada corrida, su
publicación y su paquete oficial sean íntegros y correspondan al commit liberado.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import tomllib
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.run_validation import validate_sealed_run
from licitacion_2025_02.domain.artifacts import (
    ArtifactModel,
    DVCHourV2,
    DVCIntervalV2,
    MAIntervalV2,
)
from licitacion_2025_02.domain.packages import (
    ExternalPackageConfig,
    OfficialPackageManifest,
)
from licitacion_2025_02.domain.runs import PublicationRecord, RunManifest, RunStatus
from licitacion_2025_02.domain.units import decimal_to_text
from licitacion_2025_02.domain.validation import ValidationReport, ValidationStatus
from licitacion_2025_02.infrastructure.hashing import sha256_bytes, sha256_file
from licitacion_2025_02.infrastructure.package_io import verify_official_package
from licitacion_2025_02.infrastructure.run_repository import (
    RunRepository,
    ZipVerificationLimits,
)

PERIODS = ("202601", "202602", "202603", "202604", "202605", "202606")


class StrictSelectionModel(BaseModel):
    """Base estricta para la selección humana del baseline."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class ReleaseIdentity(StrictSelectionModel):
    tag: str = Field(pattern=r"^v\d+\.\d+\.\d+$")
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    application_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")


class SelectedRun(StrictSelectionModel):
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class ReleasedBaselineSelection(StrictSelectionModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    baseline_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    release: ReleaseIdentity
    periods: dict[str, SelectedRun]
    require_package: Literal[True] = True

    @model_validator(mode="after")
    def validate_periods(self) -> ReleasedBaselineSelection:
        if tuple(self.periods) != PERIODS:
            raise ValueError(f"La selección debe declarar exactamente {PERIODS} y en ese orden.")
        if len({item.run_id for item in self.periods.values()}) != len(PERIODS):
            raise ValueError("Los seis run_id seleccionados deben ser distintos.")
        for period, selected in self.periods.items():
            if not selected.run_id.startswith(f"{period}-"):
                raise ValueError(f"El run_id {selected.run_id!r} no corresponde a {period}.")
        return self


@dataclass(frozen=True, slots=True)
class ArtifactCapture:
    payload: dict[str, Any]
    prices: frozenset[Decimal]
    interval_counts: dict[str, int]
    energy_by_zone: dict[str, Decimal]
    dvc_by_zone: dict[str, Decimal]


def _json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"El JSON raíz debe ser un objeto: {path}.")
    return cast(dict[str, Any], payload)


def _selection(path: Path) -> ReleasedBaselineSelection:
    return ReleasedBaselineSelection.model_validate_json(path.read_bytes())


def _canonical_scalar(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return "0" if value == 0 else format(value.normalize(), "f")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Enum):
        return str(value.value)
    return str(value)


def _canonical_row(model: ArtifactModel) -> bytes:
    values = model.model_dump(mode="python")
    row = [_canonical_scalar(values[field]) for field in model.csv_fields()]
    return (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _capture_artifact[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
) -> ArtifactCapture:
    digest = hashlib.sha256()
    digest.update(f"{model_type.schema_id}\n".encode())
    expected_fields = model_type.csv_fields()
    digest.update((";".join(expected_fields) + "\n").encode())

    row_count = 0
    identities: set[tuple[str, ...]] = set()
    intervals: dict[str, set[str]] = {}
    zone_rows: dict[str, int] = {}
    prices: set[Decimal] = set()
    energy: dict[str, Decimal] = {}
    dvc: dict[str, Decimal] = {}

    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        if reader.fieldnames is None:
            raise ValueError(f"CSV sin encabezado: {path}.")
        observed_fields = tuple(reader.fieldnames)
        if observed_fields != expected_fields:
            raise ValueError(
                f"Contrato de columnas inesperado en {path}: "
                f"observado={observed_fields}, esperado={expected_fields}."
            )
        for source_row in reader:
            row = {key: value or "" for key, value in source_row.items()}
            model = model_type.from_csv_row(row)
            digest.update(_canonical_row(model))
            row_count += 1

            identity: tuple[str, ...]
            if isinstance(model, MAIntervalV2):
                identity = (model.intervalo_operacional, model.zona.value)
                zone = model.zona.value
                prices.add(model.precio_energia_indexado_usd_mwh)
            elif isinstance(model, DVCIntervalV2):
                identity = (
                    model.intervalo_operacional,
                    model.zona.value,
                    model.barra_punto_compra,
                )
                zone = model.zona.value
                energy[zone] = energy.get(zone, Decimal("0")) + model.energia_equivalente_mwh
                dvc[zone] = dvc.get(zone, Decimal("0")) + model.dvc_usd
            elif isinstance(model, DVCHourV2):
                identity = (
                    model.fecha_operacional.isoformat(),
                    str(model.hora_operacional),
                )
                zone = "TOTAL"
                energy["Z2"] = energy.get("Z2", Decimal("0")) + model.energia_equivalente_z2_mwh
                energy["Z3"] = energy.get("Z3", Decimal("0")) + model.energia_equivalente_z3_mwh
                dvc["Z2"] = dvc.get("Z2", Decimal("0")) + model.dvc_z2_usd
                dvc["Z3"] = dvc.get("Z3", Decimal("0")) + model.dvc_z3_usd
            else:  # pragma: no cover - los modelos aceptados se enumeran arriba.
                raise TypeError(f"Modelo no soportado: {type(model).__name__}.")

            if identity in identities:
                raise ValueError(f"Identidad duplicada en {path}: {identity}.")
            identities.add(identity)
            zone_rows[zone] = zone_rows.get(zone, 0) + 1
            interval_value = getattr(model, "intervalo_operacional", None)
            if interval_value is not None:
                intervals.setdefault(zone, set()).add(str(interval_value))

    if row_count == 0:
        raise ValueError(f"Artefacto sin filas: {path}.")

    payload: dict[str, Any] = {
        "path": path.name,
        "schema_id": model_type.schema_id,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "canonical_sha256": digest.hexdigest(),
        "row_count": row_count,
        "rows_by_zone": dict(sorted(zone_rows.items())),
        "unique_intervals_by_zone": {
            zone: len(values) for zone, values in sorted(intervals.items())
        },
        "fields": list(expected_fields),
    }
    return ArtifactCapture(
        payload=payload,
        prices=frozenset(prices),
        interval_counts={zone: len(values) for zone, values in intervals.items()},
        energy_by_zone=energy,
        dvc_by_zone=dvc,
    )


def _find_single(root: Path, name: str) -> Path:
    matches = sorted(path for path in root.rglob(name) if path.is_file())
    if len(matches) != 1:
        raise ValueError(f"Se esperaba un único {name!r} en {root}; encontrados={len(matches)}.")
    return matches[0]


def _assert_close(
    observed: Decimal,
    expected: Decimal,
    tolerance: Decimal,
    label: str,
) -> None:
    delta = abs(observed - expected)
    if delta > tolerance:
        raise ValueError(
            f"Regresión económica en {label}: observado={observed}, esperado={expected}, "
            f"delta={delta}, tolerancia={tolerance}."
        )


def _git_tag_commit(repo_root: Path, tag: str) -> str:
    git_executable = shutil.which("git")
    if git_executable is None:
        raise RuntimeError("No se encontró git en PATH.")
    completed = subprocess.run(  # noqa: S603
        [git_executable, "rev-parse", f"{tag}^{{commit}}"],
        cwd=repo_root,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"No se pudo resolver el tag {tag}: {completed.stderr.strip() or completed.stdout.strip()}."
        )
    return completed.stdout.strip()


def _package_config(repo_root: Path) -> ExternalPackageConfig:
    path = repo_root / "config" / "external_package.toml"
    return ExternalPackageConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


def _package_limits(config: ExternalPackageConfig) -> ZipVerificationLimits:
    return ZipVerificationLimits(
        max_files=config.security.max_files,
        max_uncompressed_bytes=config.security.max_uncompressed_gib * 1024**3,
        max_member_bytes=config.security.max_member_gib * 1024**3,
        max_manifest_bytes=16 * 1024**2,
        max_compression_ratio=config.security.max_compression_ratio,
    )


def _read_package_manifest(archive_path: Path) -> tuple[OfficialPackageManifest, str]:
    with zipfile.ZipFile(archive_path) as archive:
        payload = archive.read("manifest/package_manifest.json")
    return OfficialPackageManifest.model_validate_json(payload), sha256_bytes(payload)


def _verify_sidecar(archive_path: Path) -> Path:
    sidecar = archive_path.with_name(f"{archive_path.name}.sha256")
    if not sidecar.is_file():
        raise FileNotFoundError(f"Falta sidecar del package: {sidecar}.")
    tokens = sidecar.read_text(encoding="utf-8").split()
    expected = sha256_file(archive_path)
    if len(tokens) != 2 or tokens[0] != expected or tokens[1] != archive_path.name:
        raise ValueError(f"Sidecar inválido para {archive_path}.")
    return sidecar


def _manifest_reference_hash(manifest: RunManifest, logical_path: str) -> str:
    matching = [record for record in manifest.files if record.logical_path == logical_path]
    if len(matching) != 1:
        raise ValueError(
            f"La corrida {manifest.run_id} debe registrar una vez {logical_path}; "
            f"encontrados={len(matching)}."
        )
    return matching[0].sha256


def _period_capture(
    *,
    repo_root: Path,
    repository: RunRepository,
    package_config: ExternalPackageConfig,
    selection: ReleasedBaselineSelection,
    period: str,
    old_expected: Mapping[str, Any],
    reference_paths: Sequence[str],
) -> tuple[dict[str, Any], dict[str, str]]:
    selected = selection.periods[period]
    run_dir = repository.resolve_run(selection.contract_id, period, selected.run_id)
    run_verification = repository.verify_run(run_dir)
    if not run_verification.passed:
        raise ValueError(
            f"Verificación FAIL de la corrida {selected.run_id}: "
            f"{run_verification.model_dump(mode='json')}."
        )
    run_manifest_path = run_dir / "run_manifest.json"
    run = repository.load_manifest(run_dir)
    if (
        run.status != RunStatus.VALIDATED
        or not run.sealed
        or not run.complete
        or not run.publishable
    ):
        raise ValueError(f"La corrida seleccionada no está VALIDATED/publicable: {run.run_id}.")
    if run.contract_id != selection.contract_id or run.period != period:
        raise ValueError(f"Contrato/período inconsistente en {run.run_id}.")
    if run.application_version != selection.release.application_version:
        raise ValueError(f"Versión incorrecta en {run.run_id}: {run.application_version}.")
    if run.git.commit != selection.release.commit or run.git.dirty:
        raise ValueError(f"Identidad Git incorrecta en {run.run_id}: {run.git.model_dump()}.")

    validation_path = run_dir / "validation" / "validation_report.json"
    validation = ValidationReport.model_validate_json(validation_path.read_bytes())
    if (
        validation.status != ValidationStatus.PASS
        or validation.run_id != run.run_id
        or validation.period != run.period
    ):
        raise ValueError(f"Informe formal inconsistente para {run.run_id}.")
    if validation.publishable or validation.decision.postseal_verification_status != "PENDING":
        raise ValueError(
            "El validation_report liberado no conserva la semántica pre-sellado "
            f"esperada para v0.4.0: {run.run_id}."
        )

    project = load_project_configuration(repo_root)
    if project.contract.contract_id != selection.contract_id:
        raise ValueError(
            "El contrato productivo cargado no coincide con la selección del baseline: "
            f"config={project.contract.contract_id}, selección={selection.contract_id}."
        )
    sealed_validation = validate_sealed_run(
        project,
        period,
        run.run_id,
        runs_root=repository.runs_root,
    )
    if (
        not sealed_validation.passed
        or not sealed_validation.publishable
        or sealed_validation.decision.postseal_verification_status != "PASS"
        or sealed_validation.errors
    ):
        raise ValueError(
            f"Validación sellada no publicable para {run.run_id}: {sealed_validation.to_dict()}."
        )
    if (
        sealed_validation.formal_report is None
        or sealed_validation.formal_report.report_id != validation.report_id
        or sealed_validation.formal_report.artifact_set_sha256 != validation.artifact_set_sha256
    ):
        raise ValueError(
            f"La validación sellada no referencia el informe formal esperado: {run.run_id}."
        )

    publication_dir = repository.publication_root / selection.contract_id / period / selected.run_id
    if not publication_dir.is_dir():
        raise FileNotFoundError(f"Falta publicación inmutable: {publication_dir}.")
    publication_verification = repository.verify_run(publication_dir)
    if not publication_verification.passed:
        raise ValueError(
            f"Verificación FAIL de publicación {selected.run_id}: "
            f"{publication_verification.model_dump(mode='json')}."
        )
    publication_path = publication_dir / "publication_manifest.json"
    publication = PublicationRecord.model_validate_json(publication_path.read_bytes())
    if (
        publication.run_id != run.run_id
        or publication.contract_id != run.contract_id
        or publication.period != run.period
        or publication.run_manifest_sha256 != sha256_file(run_manifest_path)
        or publication.output_set_sha256 != run.output_set_sha256
    ):
        raise ValueError(f"Publicación inconsistente con la corrida {run.run_id}.")
    archive_name = package_config.archive_name_template.format(
        contract_id=run.contract_id,
        yyyymm=run.period,
        run_id=run.run_id,
    )
    archive = repo_root / package_config.output_root / run.contract_id / run.period / archive_name
    if selection.require_package and not archive.is_file():
        raise FileNotFoundError(f"Falta package oficial: {archive}.")
    sidecar = _verify_sidecar(archive)
    package_verification = verify_official_package(
        archive,
        limits=_package_limits(package_config),
    )
    if not package_verification.passed:
        raise ValueError(
            f"Verificación FAIL del package {archive.name}: "
            f"{package_verification.model_dump(mode='json')}."
        )
    package_manifest, package_manifest_sha256 = _read_package_manifest(archive)
    if (
        package_manifest.run_id != run.run_id
        or package_manifest.contract_id != run.contract_id
        or package_manifest.period != run.period
        or package_manifest.application_version != run.application_version
        or package_manifest.git_commit != selection.release.commit
        or package_manifest.publication_id != publication.publication_id
        or package_manifest.run_manifest_sha256 != publication.run_manifest_sha256
        or package_manifest.publication_manifest_sha256 != sha256_file(publication_path)
        or package_manifest.source_output_set_sha256 != run.output_set_sha256
    ):
        raise ValueError(f"Manifest del package inconsistente para {run.run_id}.")

    ma_z2_path = _find_single(run_dir, f"mai_15min__z2__{period}.csv")
    ma_z3_path = _find_single(run_dir, f"mai_15min__z3__{period}.csv")
    dvc_interval_path = _find_single(run_dir, f"dvc_15min__{period}.csv")
    dvc_hour_path = _find_single(run_dir, f"dvc_horario__{period}.csv")
    dvc_summary_path = _find_single(run_dir, f"dvc_resumen__{period}.json")

    ma_z2 = _capture_artifact(ma_z2_path, MAIntervalV2)
    ma_z3 = _capture_artifact(ma_z3_path, MAIntervalV2)
    dvc_interval = _capture_artifact(dvc_interval_path, DVCIntervalV2)
    dvc_hour = _capture_artifact(dvc_hour_path, DVCHourV2)
    dvc_summary = _json_object(dvc_summary_path)
    metrics = dvc_summary.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError(f"Resumen DVC sin metrics: {dvc_summary_path}.")

    prices = ma_z2.prices | ma_z3.prices
    if len(prices) != 1:
        raise ValueError(f"Precio indexado no único en {period}: {sorted(prices)}.")
    indexed_price = next(iter(prices))
    hourly_energy = dvc_hour.energy_by_zone
    hourly_dvc = dvc_hour.dvc_by_zone
    interval_energy = dvc_interval.energy_by_zone
    interval_dvc = dvc_interval.dvc_by_zone

    tolerances = cast(Mapping[str, Any], old_expected["tolerances"])
    energy_tolerance = Decimal(str(tolerances["energy_mwh_abs"]))
    dvc_tolerance = Decimal(str(tolerances["dvc_usd_abs"]))
    price_tolerance = Decimal(str(tolerances["indexed_price_usd_mwh_abs"]))
    expected_period = cast(
        Mapping[str, Any], cast(Mapping[str, Any], old_expected["periods"])[period]
    )

    expected_intervals = cast(Mapping[str, Any], expected_period["operational_intervals"])
    if ma_z2.interval_counts.get("Z2") != int(expected_intervals["z2"]):
        raise ValueError(f"Conteo MA Z2 distinto del golden para {period}.")
    if ma_z3.interval_counts.get("Z3") != int(expected_intervals["z3"]):
        raise ValueError(f"Conteo MA Z3 distinto del golden para {period}.")
    if dvc_interval.interval_counts.get("Z2") != int(expected_intervals["z2"]):
        raise ValueError(f"Cobertura DVC Z2 distinta del golden para {period}.")
    if dvc_interval.interval_counts.get("Z3") != int(expected_intervals["z3"]):
        raise ValueError(f"Cobertura DVC Z3 distinta del golden para {period}.")
    if int(dvc_hour.payload["row_count"]) != int(expected_period["operational_hours"]):
        raise ValueError(f"Horas DVC distintas del golden para {period}.")

    expected_energy = cast(Mapping[str, Any], expected_period["equivalent_energy_mwh"])
    expected_dvc = cast(Mapping[str, Any], expected_period["dvc_usd"])
    observed_energy = {
        "z2": hourly_energy["Z2"],
        "z3": hourly_energy["Z3"],
        "total": hourly_energy["Z2"] + hourly_energy["Z3"],
    }
    observed_dvc = {
        "z2": hourly_dvc["Z2"],
        "z3": hourly_dvc["Z3"],
        "total": hourly_dvc["Z2"] + hourly_dvc["Z3"],
    }
    _assert_close(
        indexed_price,
        Decimal(str(expected_period["indexed_energy_price_usd_mwh"])),
        price_tolerance,
        f"{period}.precio_indexado",
    )
    for zone in ("z2", "z3", "total"):
        _assert_close(
            observed_energy[zone],
            Decimal(str(expected_energy[zone])),
            energy_tolerance,
            f"{period}.energia.{zone}",
        )
        _assert_close(
            observed_dvc[zone],
            Decimal(str(expected_dvc[zone])),
            dvc_tolerance,
            f"{period}.dvc.{zone}",
        )
    for zone_key, zone_name in (("Z2", "z2"), ("Z3", "z3")):
        _assert_close(
            interval_energy[zone_key],
            observed_energy[zone_name],
            energy_tolerance,
            f"{period}.intervalo_vs_hora.energia.{zone_name}",
        )
        _assert_close(
            interval_dvc[zone_key],
            observed_dvc[zone_name],
            dvc_tolerance,
            f"{period}.intervalo_vs_hora.dvc.{zone_name}",
        )

    summary_energy = {
        "z2": Decimal(str(metrics["energia_eq_z2_mwh"])),
        "z3": Decimal(str(metrics["energia_eq_z3_mwh"])),
        "total": Decimal(str(metrics["energia_eq_total_mwh"])),
    }
    summary_dvc = {
        "z2": Decimal(str(metrics["DVC_zona2_usd"])),
        "z3": Decimal(str(metrics["DVC_zona3_usd"])),
        "total": Decimal(str(metrics["DVC_total_usd"])),
    }
    for zone in ("z2", "z3", "total"):
        _assert_close(
            summary_energy[zone],
            observed_energy[zone],
            energy_tolerance,
            f"{period}.resumen_vs_hora.energia.{zone}",
        )
        _assert_close(
            summary_dvc[zone],
            observed_dvc[zone],
            dvc_tolerance,
            f"{period}.resumen_vs_hora.dvc.{zone}",
        )

    reference_hashes = {
        logical_path: _manifest_reference_hash(run, logical_path)
        for logical_path in reference_paths
    }

    payload: dict[str, Any] = {
        "run_id": run.run_id,
        "run": {
            "status": run.status.value,
            "sealed": run.sealed,
            "complete": run.complete,
            "publishable": run.publishable,
            "application_version": run.application_version,
            "git_commit": run.git.commit,
            "run_manifest_sha256": sha256_file(run_manifest_path),
            "configuration_set_sha256": run.configuration_set_sha256,
            "effective_configuration_set_sha256": run.effective_configuration_set_sha256,
            "source_set_sha256": run.source_set_sha256,
            "template_sha256": run.template_sha256,
            "input_set_sha256": run.input_set_sha256,
            "output_set_sha256": run.output_set_sha256,
            "verified_files": run_verification.checked_files,
            "verified_bytes": run_verification.checked_bytes,
        },
        "validation": {
            "status": validation.status.value,
            "publishable": sealed_validation.publishable,
            "postseal_verification_status": (
                sealed_validation.decision.postseal_verification_status
            ),
            "sealed_validation_errors": list(sealed_validation.errors),
            "formal_report_publishable": validation.publishable,
            "formal_report_postseal_verification_status": (
                validation.decision.postseal_verification_status
            ),
            "performance_gate_status": (
                validation.performance_gate.get("status")
                if isinstance(validation.performance_gate, dict)
                else None
            ),
            "policy_id": validation.policy_id,
            "policy_sha256": validation.policy_sha256,
            "artifact_set_sha256": validation.artifact_set_sha256,
            "validation_report_sha256": sha256_file(validation_path),
        },
        "publication": {
            "status": publication.status,
            "publication_id": publication.publication_id,
            "publication_manifest_sha256": sha256_file(publication_path),
            "output_set_sha256": publication.output_set_sha256,
            "verified_files": publication_verification.checked_files,
            "verified_bytes": publication_verification.checked_bytes,
        },
        "package": {
            "path": archive.relative_to(repo_root).as_posix(),
            "archive_sha256": sha256_file(archive),
            "sidecar_path": sidecar.relative_to(repo_root).as_posix(),
            "sidecar_sha256": sha256_file(sidecar),
            "package_id": package_manifest.package_id,
            "package_manifest_sha256": package_manifest_sha256,
            "package_content_set_sha256": package_manifest.package_content_set_sha256,
            "verified_files": package_verification.checked_files,
            "verified_bytes": package_verification.checked_bytes,
            "uncompressed_bytes": package_verification.package_uncompressed_bytes,
        },
        "economics": {
            "operational_hours": int(dvc_hour.payload["row_count"]),
            "operational_intervals": {
                "z2": ma_z2.interval_counts["Z2"],
                "z3": ma_z3.interval_counts["Z3"],
            },
            "indexed_energy_price_usd_mwh": decimal_to_text(indexed_price),
            "equivalent_energy_mwh": {
                key: decimal_to_text(value) for key, value in observed_energy.items()
            },
            "dvc_usd": {key: decimal_to_text(value) for key, value in observed_dvc.items()},
        },
        "artifacts": {
            "ma_z2": ma_z2.payload,
            "ma_z3": ma_z3.payload,
            "dvc_15min": dvc_interval.payload,
            "dvc_hourly": dvc_hour.payload,
            "dvc_summary": {
                "path": dvc_summary_path.name,
                "size_bytes": dvc_summary_path.stat().st_size,
                "sha256": sha256_file(dvc_summary_path),
            },
        },
    }
    return payload, reference_hashes


def build_baseline(
    repo_root: Path,
    selection_path: Path,
    old_golden_path: Path,
    drift_path: Path,
    resolution_path: Path,
) -> dict[str, Any]:
    root = repo_root.resolve()
    selected = _selection(selection_path)
    if _git_tag_commit(root, selected.release.tag) != selected.release.commit:
        raise ValueError(
            f"El tag {selected.release.tag} no resuelve al commit declarado "
            f"{selected.release.commit}."
        )
    old_golden = _json_object(old_golden_path)
    drift = _json_object(drift_path)
    resolution = _json_object(resolution_path)
    if resolution.get("status") != "CLOSED_FOR_V0.4.0_SOFTWARE_REGRESSION":
        raise ValueError("La resolución de drift no está cerrada para regresión de software.")
    if resolution.get("baseline_id") != selected.baseline_id:
        raise ValueError("La resolución de drift no corresponde al baseline seleccionado.")
    if resolution.get("release_commit") != selected.release.commit:
        raise ValueError("La resolución de drift no corresponde al commit liberado.")
    resolution_files = resolution.get("files")
    drift_files = drift.get("files")
    if not isinstance(resolution_files, list) or not resolution_files:
        raise ValueError("La resolución de drift debe declarar archivos.")
    if not isinstance(drift_files, list) or not drift_files:
        raise ValueError("El registro histórico de drift debe declarar archivos.")
    historical_by_path = {
        str(cast(Mapping[str, Any], item)["path"]): cast(Mapping[str, Any], item)
        for item in drift_files
    }
    resolution_by_path = {
        str(cast(Mapping[str, Any], item)["path"]): cast(Mapping[str, Any], item)
        for item in resolution_files
    }
    if set(resolution_by_path) != set(historical_by_path):
        raise ValueError("La resolución no cubre exactamente el drift histórico registrado.")
    for logical_path, entry in resolution_by_path.items():
        historical = historical_by_path[logical_path]
        if entry.get("historical_classification") != historical.get("classification"):
            raise ValueError(f"Clasificación histórica inconsistente para {logical_path}.")
        if entry.get("historical_sha256") != historical.get("baseline_sha256"):
            raise ValueError(f"Huella histórica inconsistente para {logical_path}.")
        if entry.get("released_v0.4.0_sha256") != historical.get("current_sha256"):
            raise ValueError(f"Huella liberada inconsistente para {logical_path}.")
    reference_paths = list(resolution_by_path)

    repository = RunRepository(root)
    package_config = _package_config(root)
    periods_payload: dict[str, Any] = {}
    run_reference_hashes: dict[str, dict[str, str]] = {}
    for period in PERIODS:
        period_payload, reference_hashes = _period_capture(
            repo_root=root,
            repository=repository,
            package_config=package_config,
            selection=selected,
            period=period,
            old_expected=old_golden,
            reference_paths=reference_paths,
        )
        periods_payload[period] = period_payload
        run_reference_hashes[period] = reference_hashes

    reference_inputs: dict[str, Any] = {}
    for logical_path in reference_paths:
        repository_path = root / Path(*logical_path.split("/"))
        if not repository_path.is_file():
            raise FileNotFoundError(f"Falta referencia versionada: {repository_path}.")
        repository_hash = sha256_file(repository_path)
        expected_released_hash = str(resolution_by_path[logical_path]["released_v0.4.0_sha256"])
        if repository_hash != expected_released_hash:
            raise ValueError(
                f"La referencia versionada {logical_path} no coincide con la resolución: "
                f"observado={repository_hash}, esperado={expected_released_hash}."
            )
        period_hashes = {period: run_reference_hashes[period][logical_path] for period in PERIODS}
        if set(period_hashes.values()) != {repository_hash}:
            raise ValueError(
                f"La referencia {logical_path} no coincide entre repositorio y seis corridas: "
                f"repo={repository_hash}, runs={period_hashes}."
            )
        reference_inputs[logical_path] = {
            "repository_sha256": repository_hash,
            "released_run_sha256": period_hashes,
            "all_released_runs_match_repository": True,
        }

    semester_energy = {key: Decimal("0") for key in ("z2", "z3", "total")}
    semester_dvc = {key: Decimal("0") for key in ("z2", "z3", "total")}
    semester_hours = 0
    for item in periods_payload.values():
        economics = cast(Mapping[str, Any], item["economics"])
        semester_hours += int(economics["operational_hours"])
        energy = cast(Mapping[str, Any], economics["equivalent_energy_mwh"])
        dvc = cast(Mapping[str, Any], economics["dvc_usd"])
        for key in semester_energy:
            semester_energy[key] += Decimal(str(energy[key]))
            semester_dvc[key] += Decimal(str(dvc[key]))

    expected_semester = cast(Mapping[str, Any], old_golden["semester_totals"])
    tolerances = cast(Mapping[str, Any], old_golden["tolerances"])
    if semester_hours != int(expected_semester["operational_hours"]):
        raise ValueError("Las horas semestrales liberadas no coinciden con el golden histórico.")
    expected_semester_energy = cast(Mapping[str, Any], expected_semester["equivalent_energy_mwh"])
    expected_semester_dvc = cast(Mapping[str, Any], expected_semester["dvc_usd"])
    for key in semester_energy:
        _assert_close(
            semester_energy[key],
            Decimal(str(expected_semester_energy[key])),
            Decimal(str(tolerances["energy_mwh_abs"])),
            f"semestre.energia.{key}",
        )
        _assert_close(
            semester_dvc[key],
            Decimal(str(expected_semester_dvc[key])),
            Decimal(str(tolerances["dvc_usd_abs"])),
            f"semestre.dvc.{key}",
        )

    return {
        "schema_version": "1.0.0",
        "baseline_id": selected.baseline_id,
        "description": (
            "Baseline auténtico y compacto de las seis corridas inmutables publicadas y "
            "empaquetadas por la release v0.4.0."
        ),
        "source": {
            "contract_id": selected.contract_id,
            "release_tag": selected.release.tag,
            "release_commit": selected.release.commit,
            "application_version": selected.release.application_version,
            "selection_path": selection_path.relative_to(root).as_posix(),
            "selection_sha256": sha256_file(selection_path),
            "historical_golden_path": old_golden_path.relative_to(root).as_posix(),
            "historical_golden_sha256": sha256_file(old_golden_path),
            "historical_drift_path": drift_path.relative_to(root).as_posix(),
            "historical_drift_sha256": sha256_file(drift_path),
            "reference_resolution_path": resolution_path.relative_to(root).as_posix(),
            "reference_resolution_sha256": sha256_file(resolution_path),
        },
        "tolerances": old_golden["tolerances"],
        "periods": periods_payload,
        "semester_totals": {
            "operational_hours": semester_hours,
            "equivalent_energy_mwh": {
                key: decimal_to_text(value) for key, value in semester_energy.items()
            },
            "dvc_usd": {key: decimal_to_text(value) for key, value in semester_dvc.items()},
        },
        "reference_inputs": reference_inputs,
        "limitations": [
            "No contiene raw, runs, packages ni outputs voluminosos; conserva sus huellas.",
            "La aceptación es técnica para regresión de software y no constituye pronunciamiento regulatorio.",
            "Los hashes binarios capturan los artefactos liberados; los canonical_sha256 protegen su contenido tipado.",
        ],
    }


def _serialize(payload: Mapping[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _write_or_check(output: Path, payload: Mapping[str, Any], *, check: bool) -> None:
    expected = _serialize(payload)
    if check:
        if not output.is_file():
            raise FileNotFoundError(f"No existe baseline para comprobar: {output}.")
        observed = output.read_bytes()
        if observed != expected:
            raise ValueError(
                f"El baseline versionado difiere de las corridas liberadas: {output}. "
                "Ejecute capture, revise el diff y no sobrescriba sin aprobación."
            )
        print(f"PASS baseline sin deriva: {output}")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(expected)
    print(f"Baseline generado: {output}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Captura o comprueba el baseline auténtico de la release v0.4.0."
    )
    parser.add_argument("mode", choices=("capture", "check"))
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--selection",
        type=Path,
        default=Path("tests/golden/2026S1/released_v0.4.0.selection.json"),
    )
    parser.add_argument(
        "--old-golden",
        type=Path,
        default=Path("tests/golden/2026S1/expected_totals.json"),
    )
    parser.add_argument(
        "--drift",
        type=Path,
        default=Path("tests/golden/2026S1/reference_state_drift.json"),
    )
    parser.add_argument(
        "--resolution",
        type=Path,
        default=Path("tests/golden/2026S1/reference_state_resolution_v0.4.0.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("tests/golden/2026S1/released_v0.4.0.json"),
    )
    return parser


def _under_root(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def main() -> int:
    args = build_parser().parse_args()
    root = args.repo_root.resolve()
    selection_path = _under_root(root, args.selection)
    old_golden_path = _under_root(root, args.old_golden)
    drift_path = _under_root(root, args.drift)
    resolution_path = _under_root(root, args.resolution)
    output_path = _under_root(root, args.output)
    payload = build_baseline(
        root,
        selection_path,
        old_golden_path,
        drift_path,
        resolution_path,
    )
    _write_or_check(output_path, payload, check=args.mode == "check")
    semester = cast(Mapping[str, Any], payload["semester_totals"])
    print(f"Horas 2026S1: {semester['operational_hours']}")
    print(
        f"Energía 2026S1 [MWh]: {cast(Mapping[str, Any], semester['equivalent_energy_mwh'])['total']}"
    )
    print(f"DVC 2026S1 [US$]: {cast(Mapping[str, Any], semester['dvc_usd'])['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
