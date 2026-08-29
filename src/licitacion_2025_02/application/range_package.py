"""Índice y package verificable para un rango de publicaciones mensuales."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import tempfile
import zipfile
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from .._version import __version_label__
from ..domain.batches import RangePackageManifest, RangePeriodIndex
from ..domain.errors import DataContractError, ExecutionError
from ..domain.period import Period, parse_period
from ..domain.runs import VerificationReport
from ..infrastructure.config import write_json_atomic
from ..infrastructure.hashing import sha256_file
from ..infrastructure.package_io import (
    assert_external_safe,
    combined_content_hash,
    deterministic_zip,
    write_checksums,
)
from ..infrastructure.run_repository import RunRepository
from ..infrastructure.system_info import collect_git_metadata
from .project_configuration import ProjectConfiguration


class FinalizedMonthlyResult(Protocol):
    """Contrato mínimo consumido desde ``FinalizeRunResult``."""

    @property
    def status(self) -> str: ...

    @property
    def period(self) -> str: ...

    @property
    def run_id(self) -> str: ...

    @property
    def publication_path(self) -> str | None: ...

    @property
    def package_path(self) -> str | None: ...

    @property
    def package_sha256(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class RangePackageResult:
    """Resultado de crear o reutilizar el package consolidado."""

    archive: Path
    archive_sha256: str
    sidecar: Path
    manifest: RangePackageManifest
    reused: bool


def _decimal(value: object) -> Decimal:
    if value is None or isinstance(value, bool):
        return Decimal("0")
    return Decimal(str(value).replace(",", "."))


def _text(value: Decimal) -> str:
    normalized = value.normalize()
    if normalized == normalized.to_integral():
        return format(normalized.quantize(Decimal("1")), "f")
    return format(normalized, "f")


def _single(root: Path, pattern: str) -> Path:
    matches = sorted(path for path in root.rglob(pattern) if path.is_file())
    if len(matches) != 1:
        raise DataContractError(
            f"Se esperaba un archivo {pattern!r} bajo {root}; encontrados={len(matches)}."
        )
    return matches[0]


def _load_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise DataContractError(f"JSON de resumen inválido: {path}.")
    return payload


def _write_csv(path: Path, rows: Sequence[dict[str, str]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, delimiter=";", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _read_cne_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        return [{str(key): str(value or "") for key, value in row.items()} for row in reader]


_RANGE_MEMBERS = frozenset(
    {
        "README.txt",
        "manifest/CHECKSUMS.sha256",
        "manifest/packages_mensuales.csv",
        "manifest/range_manifest.json",
        "resumen/dvc_cne_consolidado.csv",
        "resumen/resumen_mensual.csv",
    }
)


def _safe_member(name: str) -> bool:
    member = PurePosixPath(name)
    return (
        not member.is_absolute()
        and bool(member.parts)
        and ".." not in member.parts
        and "\\" not in name
    )


def _load_checksums(payload: str) -> dict[str, str]:
    checksums: dict[str, str] = {}
    for line in payload.splitlines():
        if not line.strip():
            continue
        digest, separator, relative = line.partition("  ")
        if (
            not separator
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
            or not _safe_member(relative)
            or relative in checksums
        ):
            raise ValueError(f"Línea CHECKSUMS inválida: {line!r}.")
        checksums[relative] = digest
    return checksums


def _csv_rows(payload: bytes) -> list[dict[str, str]]:
    text = payload.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    if reader.fieldnames is None:
        raise ValueError("CSV consolidado sin cabecera.")
    return [{str(key): str(value or "") for key, value in row.items()} for row in reader]


def verify_range_package(target: Path) -> VerificationReport:
    """Verifica sidecar, miembros, hashes e índice económico de un package de rango."""

    archive = target.expanduser().resolve()
    sidecar = archive.with_name(f"{archive.name}.sha256")
    missing: list[str] = []
    mismatched: list[str] = []
    unsafe: list[str] = []
    unexpected: list[str] = []
    errors: list[str] = []
    checked = 0
    checked_bytes = 0
    manifest_sha: str | None = None
    total_uncompressed = 0
    try:
        if not archive.is_file():
            raise FileNotFoundError(f"No existe el package de rango: {archive}.")
        if not sidecar.is_file():
            missing.append(sidecar.name)
            raise ValueError("Falta el sidecar SHA-256 del package de rango.")
        archive_sha = sha256_file(archive)
        tokens = sidecar.read_text(encoding="utf-8").split()
        if not tokens or tokens[0] != archive_sha:
            mismatched.append(sidecar.name)

        with zipfile.ZipFile(archive) as package:
            bad = package.testzip()
            if bad is not None:
                raise ValueError(f"Miembro corrupto en package de rango: {bad}.")
            infos = package.infolist()
            names = [info.filename for info in infos if not info.is_dir()]
            if len(names) != len(set(names)):
                raise ValueError("El package de rango contiene miembros duplicados.")
            unsafe.extend(name for name in names if not _safe_member(name))
            actual = set(names)
            missing.extend(sorted(_RANGE_MEMBERS - actual))
            unexpected.extend(sorted(actual - _RANGE_MEMBERS))
            if missing or unsafe:
                raise ValueError("El package de rango no tiene una estructura segura y completa.")
            total_uncompressed = sum(info.file_size for info in infos if not info.is_dir())

            manifest_bytes = package.read("manifest/range_manifest.json")
            manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
            manifest = RangePackageManifest.model_validate_json(manifest_bytes)
            checksums = _load_checksums(package.read("manifest/CHECKSUMS.sha256").decode("utf-8"))
            checksum_targets = {
                "manifest/packages_mensuales.csv",
                "manifest/range_manifest.json",
                "resumen/dvc_cne_consolidado.csv",
                "resumen/resumen_mensual.csv",
            }
            if set(checksums) != checksum_targets:
                mismatched.append("manifest/CHECKSUMS.sha256")
            observed: dict[str, tuple[str, int]] = {}
            for relative in sorted(checksum_targets):
                payload = package.read(relative)
                digest = hashlib.sha256(payload).hexdigest()
                observed[relative] = (digest, len(payload))
                checked += 1
                checked_bytes += len(payload)
                if checksums.get(relative) != digest:
                    mismatched.append(relative)

            if observed["resumen/resumen_mensual.csv"][0] != manifest.summary_sha256:
                mismatched.append("summary_sha256")
            if observed["resumen/dvc_cne_consolidado.csv"][0] != manifest.cne_summary_sha256:
                mismatched.append("cne_summary_sha256")

            package_rows = _csv_rows(package.read("manifest/packages_mensuales.csv"))
            period_rows = _csv_rows(package.read("resumen/resumen_mensual.csv"))
            monthly_rows = [row for row in period_rows if row.get("periodo") != "TOTAL"]
            if [row.get("periodo") for row in monthly_rows] != [
                item.period for item in manifest.periods
            ]:
                mismatched.append("period_index")
            if [row.get("periodo") for row in package_rows] != [
                item.period for item in manifest.periods
            ]:
                mismatched.append("monthly_package_index")
            for item, row in zip(manifest.periods, package_rows, strict=False):
                if (
                    row.get("run_id") != item.run_id
                    or row.get("package") != item.package_name
                    or row.get("sha256") != item.package_sha256
                ):
                    mismatched.append(f"monthly_package:{item.period}")

            package_refs_hash = combined_content_hash(
                (
                    f"{row['periodo']}/{row['package']}",
                    row["sha256"],
                    int(row["size_bytes"]),
                )
                for row in package_rows
            )
            content_set = combined_content_hash(
                (
                    (
                        "resumen/resumen_mensual.csv",
                        observed["resumen/resumen_mensual.csv"][0],
                        observed["resumen/resumen_mensual.csv"][1],
                    ),
                    (
                        "resumen/dvc_cne_consolidado.csv",
                        observed["resumen/dvc_cne_consolidado.csv"][0],
                        observed["resumen/dvc_cne_consolidado.csv"][1],
                    ),
                    (
                        "manifest/packages_mensuales.csv",
                        observed["manifest/packages_mensuales.csv"][0],
                        observed["manifest/packages_mensuales.csv"][1],
                    ),
                    ("monthly-package-references", package_refs_hash, 0),
                )
            )
            if content_set != manifest.content_set_sha256:
                mismatched.append("content_set_sha256")
    except (
        OSError,
        ValueError,
        KeyError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        zipfile.BadZipFile,
    ) as exc:
        errors.append(str(exc))

    passed = not (missing or mismatched or unsafe or unexpected or errors)
    return VerificationReport(
        target=archive.as_posix(),
        status="PASS" if passed else "FAIL",
        manifest_sha256=manifest_sha,
        checked_files=checked,
        checked_bytes=checked_bytes,
        package_uncompressed_bytes=total_uncompressed or None,
        missing_files=tuple(sorted(set(missing))),
        mismatched_files=tuple(sorted(set(mismatched))),
        unsafe_paths=tuple(sorted(set(unsafe))),
        unexpected_files=tuple(sorted(set(unexpected))),
        errors=tuple(errors),
    )


def _verify_existing(archive: Path, sidecar: Path) -> tuple[str, RangePackageManifest]:
    del sidecar
    report = verify_range_package(archive)
    if not report.passed:
        raise DataContractError(
            f"El package de rango no supera verificación: {report.model_dump(mode='json')}."
        )
    with zipfile.ZipFile(archive) as package:
        manifest = RangePackageManifest.model_validate_json(
            package.read("manifest/range_manifest.json")
        )
    return sha256_file(archive), manifest


class RangePackageService:
    """Consolida resultados mensuales sin duplicar sus packages oficiales."""

    def __init__(
        self,
        project: ProjectConfiguration,
        *,
        runs_root: Path | None = None,
        package_root: Path,
    ) -> None:
        self.project = project
        self.repository = RunRepository(project.repo_root, runs_root)
        self.package_root = package_root.expanduser().resolve()

    def build(
        self,
        start: str | Period,
        end: str | Period,
        results: Sequence[FinalizedMonthlyResult],
        *,
        batch_id: str | None = None,
    ) -> RangePackageResult:
        first = parse_period(start)
        last = parse_period(end)
        if first > last:
            raise ValueError("El período inicial no puede ser posterior al final.")
        if not results or any(item.status != "PASS" for item in results):
            raise ExecutionError("El package de rango exige todos los meses finalizados en PASS.")

        ordered = tuple(sorted(results, key=lambda item: item.period))
        expected: list[str] = []
        current = first
        while current <= last:
            expected.append(current.yyyymm)
            current = current.shift(1)
        if [item.period for item in ordered] != expected:
            raise DataContractError("Los resultados no cubren exactamente el rango solicitado.")
        if any(item.package_path is None or item.package_sha256 is None for item in ordered):
            raise DataContractError("Cada período debe registrar package y SHA-256.")

        monthly_packages: dict[str, tuple[Path, str, int]] = {}
        for item in ordered:
            package_path = Path(str(item.package_path)).expanduser().resolve()
            if not package_path.is_file():
                raise FileNotFoundError(f"No existe el package mensual: {package_path}.")
            observed_sha = sha256_file(package_path)
            if observed_sha != item.package_sha256:
                raise DataContractError(
                    f"El package mensual {item.period} no coincide con su SHA-256 registrado."
                )
            monthly_packages[item.period] = (
                package_path,
                observed_sha,
                package_path.stat().st_size,
            )

        git = collect_git_metadata(self.project.repo_root)
        fingerprint = hashlib.sha256()
        fingerprint.update(__version_label__.encode("utf-8"))
        fingerprint.update(b"\0")
        fingerprint.update((git.commit or "git-unavailable").encode("ascii"))
        fingerprint.update(b"\n")
        for item in ordered:
            fingerprint.update(item.period.encode("ascii"))
            fingerprint.update(b"\0")
            fingerprint.update(item.run_id.encode("utf-8"))
            fingerprint.update(b"\0")
            fingerprint.update(str(item.package_sha256).encode("ascii"))
            fingerprint.update(b"\n")
        if batch_id:
            fingerprint.update(batch_id.encode("utf-8"))
        digest = fingerprint.hexdigest()
        range_id = f"range-{first.yyyymm}-{last.yyyymm}-{digest[:16]}"
        output_dir = (
            self.package_root
            / "_ranges"
            / self.project.contract.contract_id
            / (f"{first.yyyymm}-{last.yyyymm}")
        )
        archive = output_dir / f"MA-DVC__{first.yyyymm}-{last.yyyymm}__{range_id}.zip"
        sidecar = archive.with_name(f"{archive.name}.sha256")
        if archive.exists() or sidecar.exists():
            if not archive.is_file() or not sidecar.is_file():
                raise DataContractError("El package de rango existente está incompleto.")
            archive_sha, manifest = _verify_existing(archive, sidecar)
            return RangePackageResult(archive, archive_sha, sidecar, manifest, True)

        output_dir.mkdir(parents=True, exist_ok=True)
        temporary_parent = Path(tempfile.mkdtemp(prefix=".range-", dir=output_dir))
        staging = temporary_parent / "root"
        staging.mkdir()
        try:
            period_rows, cne_rows, period_indexes = self._consolidate(ordered)
            summary_path = staging / "resumen" / "resumen_mensual.csv"
            cne_path = staging / "resumen" / "dvc_cne_consolidado.csv"
            packages_path = staging / "manifest" / "packages_mensuales.csv"
            _write_csv(
                summary_path,
                period_rows,
                (
                    "periodo",
                    "run_id",
                    "dvc_z2_usd",
                    "dvc_z3_usd",
                    "dvc_total_usd",
                    "energia_equivalente_z2_mwh",
                    "energia_equivalente_z3_mwh",
                    "energia_equivalente_total_mwh",
                ),
            )
            _write_csv(
                cne_path,
                cne_rows,
                (
                    "concesionaria_id",
                    "codigo_contrato_cne",
                    "suministrador",
                    "energia_equivalente_z2_mwh",
                    "energia_equivalente_z3_mwh",
                    "energia_equivalente_total_mwh",
                    "dvc_z2_usd",
                    "dvc_z3_usd",
                    "dvc_total_usd",
                    "bloques_incluidos",
                    "nombres_cortos",
                ),
            )
            package_rows = [
                {
                    "periodo": item.period,
                    "run_id": item.run_id,
                    "package": monthly_packages[item.period][0].name,
                    "sha256": monthly_packages[item.period][1],
                    "size_bytes": str(monthly_packages[item.period][2]),
                }
                for item in ordered
            ]
            _write_csv(
                packages_path,
                package_rows,
                ("periodo", "run_id", "package", "sha256", "size_bytes"),
            )
            summary_sha = sha256_file(summary_path)
            cne_sha = sha256_file(cne_path)
            package_refs_hash = combined_content_hash(
                (
                    f"{item.period}/{monthly_packages[item.period][0].name}",
                    monthly_packages[item.period][1],
                    monthly_packages[item.period][2],
                )
                for item in ordered
            )
            content_set = combined_content_hash(
                (
                    ("resumen/resumen_mensual.csv", summary_sha, summary_path.stat().st_size),
                    ("resumen/dvc_cne_consolidado.csv", cne_sha, cne_path.stat().st_size),
                    (
                        "manifest/packages_mensuales.csv",
                        sha256_file(packages_path),
                        packages_path.stat().st_size,
                    ),
                    ("monthly-package-references", package_refs_hash, 0),
                )
            )
            generated_at = max(
                self.repository.load_manifest(
                    self.repository.resolve_run(
                        self.project.contract.contract_id,
                        item.period,
                        item.run_id,
                    )
                ).lifecycle.finished_at_utc
                for item in ordered
            )
            manifest = RangePackageManifest(
                range_id=range_id,
                contract_id=self.project.contract.contract_id,
                start_period=first.yyyymm,
                end_period=last.yyyymm,
                batch_id=batch_id,
                generated_at_utc=generated_at,
                application_version=__version_label__,
                git_commit=git.commit,
                status="PASS",
                periods=tuple(period_indexes),
                summary_sha256=summary_sha,
                cne_summary_sha256=cne_sha,
                content_set_sha256=content_set,
            )
            manifest_path = staging / "manifest" / "range_manifest.json"
            write_json_atomic(manifest_path, manifest.model_dump(mode="json"))
            checksum_paths = (
                "manifest/packages_mensuales.csv",
                "manifest/range_manifest.json",
                "resumen/dvc_cne_consolidado.csv",
                "resumen/resumen_mensual.csv",
            )
            write_checksums(staging, checksum_paths, staging / "manifest" / "CHECKSUMS.sha256")
            (staging / "README.txt").write_text(
                "Package consolidado MA/DVC. Los packages mensuales canónicos no se duplican; "
                "sus nombres y hashes se registran en manifest/packages_mensuales.csv.\n",
                encoding="utf-8",
                newline="\n",
            )
            assert_external_safe(staging)
            deterministic_zip(staging, archive)
            archive_sha = sha256_file(archive)
            sidecar.write_text(f"{archive_sha}  {archive.name}\n", encoding="utf-8", newline="\n")
            verified_sha, verified_manifest = _verify_existing(archive, sidecar)
            return RangePackageResult(
                archive,
                verified_sha,
                sidecar,
                verified_manifest,
                False,
            )
        finally:
            shutil.rmtree(temporary_parent, ignore_errors=True)

    def _consolidate(
        self,
        results: Sequence[FinalizedMonthlyResult],
    ) -> tuple[list[dict[str, str]], list[dict[str, str]], list[RangePeriodIndex]]:
        period_rows: list[dict[str, str]] = []
        indexes: list[RangePeriodIndex] = []
        cne: defaultdict[tuple[str, str, str], dict[str, Any]] = defaultdict(
            lambda: {
                "energy_z2": Decimal("0"),
                "energy_z3": Decimal("0"),
                "dvc_z2": Decimal("0"),
                "dvc_z3": Decimal("0"),
                "blocks": set(),
                "owners": set(),
            }
        )
        total = {
            "dvc_z2": Decimal("0"),
            "dvc_z3": Decimal("0"),
            "energy_z2": Decimal("0"),
            "energy_z3": Decimal("0"),
        }
        for item in results:
            run_dir = self.repository.resolve_run(
                self.project.contract.contract_id, item.period, item.run_id
            )
            summary_path = _single(run_dir / "outputs", f"dvc_resumen__{item.period}.json")
            summary = _load_json_object(summary_path)
            metrics = summary.get("metrics")
            if not isinstance(metrics, dict):
                raise DataContractError(f"Resumen DVC sin métricas: {summary_path}.")
            dvc_z2 = _decimal(metrics.get("DVC_zona2_usd"))
            dvc_z3 = _decimal(metrics.get("DVC_zona3_usd"))
            energy_z2 = _decimal(metrics.get("energia_eq_z2_mwh"))
            energy_z3 = _decimal(metrics.get("energia_eq_z3_mwh"))
            total["dvc_z2"] += dvc_z2
            total["dvc_z3"] += dvc_z3
            total["energy_z2"] += energy_z2
            total["energy_z3"] += energy_z3
            row = {
                "periodo": item.period,
                "run_id": item.run_id,
                "dvc_z2_usd": _text(dvc_z2),
                "dvc_z3_usd": _text(dvc_z3),
                "dvc_total_usd": _text(dvc_z2 + dvc_z3),
                "energia_equivalente_z2_mwh": _text(energy_z2),
                "energia_equivalente_z3_mwh": _text(energy_z3),
                "energia_equivalente_total_mwh": _text(energy_z2 + energy_z3),
            }
            period_rows.append(row)
            indexes.append(
                RangePeriodIndex(
                    period=item.period,
                    run_id=item.run_id,
                    status="PASS",
                    publication_path=(
                        None if item.publication_path is None else Path(item.publication_path).name
                    ),
                    package_name=(
                        None if item.package_path is None else Path(item.package_path).name
                    ),
                    package_sha256=item.package_sha256,
                    dvc_z2_usd=row["dvc_z2_usd"],
                    dvc_z3_usd=row["dvc_z3_usd"],
                    dvc_total_usd=row["dvc_total_usd"],
                    energia_equivalente_z2_mwh=row["energia_equivalente_z2_mwh"],
                    energia_equivalente_z3_mwh=row["energia_equivalente_z3_mwh"],
                    energia_equivalente_total_mwh=row["energia_equivalente_total_mwh"],
                )
            )
            cne_path = _single(run_dir / "outputs", f"dvc_cne_resumen__{item.period}.csv")
            for source in _read_cne_rows(cne_path):
                key = (
                    source["concesionaria_id"],
                    source["codigo_contrato_cne"],
                    source["suministrador"],
                )
                aggregate = cne[key]
                aggregate["energy_z2"] += _decimal(source["energia_equivalente_z2_mwh"])
                aggregate["energy_z3"] += _decimal(source["energia_equivalente_z3_mwh"])
                aggregate["dvc_z2"] += _decimal(source["dvc_z2_usd"])
                aggregate["dvc_z3"] += _decimal(source["dvc_z3_usd"])
                aggregate["blocks"].update(
                    value for value in source.get("bloques_incluidos", "").split(",") if value
                )
                aggregate["owners"].update(
                    value for value in source.get("nombres_cortos", "").split(",") if value
                )

        period_rows.append(
            {
                "periodo": "TOTAL",
                "run_id": "",
                "dvc_z2_usd": _text(total["dvc_z2"]),
                "dvc_z3_usd": _text(total["dvc_z3"]),
                "dvc_total_usd": _text(total["dvc_z2"] + total["dvc_z3"]),
                "energia_equivalente_z2_mwh": _text(total["energy_z2"]),
                "energia_equivalente_z3_mwh": _text(total["energy_z3"]),
                "energia_equivalente_total_mwh": _text(total["energy_z2"] + total["energy_z3"]),
            }
        )
        cne_rows: list[dict[str, str]] = []
        for (concession, code, supplier), values in sorted(cne.items()):
            cne_energy_z2: Decimal = values["energy_z2"]
            cne_energy_z3: Decimal = values["energy_z3"]
            cne_dvc_z2: Decimal = values["dvc_z2"]
            cne_dvc_z3: Decimal = values["dvc_z3"]
            cne_rows.append(
                {
                    "concesionaria_id": concession,
                    "codigo_contrato_cne": code,
                    "suministrador": supplier,
                    "energia_equivalente_z2_mwh": _text(cne_energy_z2),
                    "energia_equivalente_z3_mwh": _text(cne_energy_z3),
                    "energia_equivalente_total_mwh": _text(cne_energy_z2 + cne_energy_z3),
                    "dvc_z2_usd": _text(cne_dvc_z2),
                    "dvc_z3_usd": _text(cne_dvc_z3),
                    "dvc_total_usd": _text(cne_dvc_z2 + cne_dvc_z3),
                    "bloques_incluidos": ",".join(sorted(values["blocks"])),
                    "nombres_cortos": ",".join(sorted(values["owners"])),
                }
            )
        return period_rows, cne_rows, indexes


__all__ = ["RangePackageResult", "RangePackageService", "verify_range_package"]
