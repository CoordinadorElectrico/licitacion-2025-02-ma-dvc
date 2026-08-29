"""Construcción del único paquete oficial mensual desde ``runs/_published``."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import tomllib
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .._version import __version__
from ..domain.errors import DataContractError, ExecutionError
from ..domain.lifecycle import PublicationEligibilityDecision
from ..domain.packages import (
    ExternalPackageConfig,
    OfficialPackageFile,
    OfficialPackageManifest,
    PackageFileRole,
)
from ..domain.period import Period, parse_period
from ..domain.runs import FileRole, PublicationRecord, RunManifest, VerificationReport
from ..infrastructure.config import write_json_atomic
from ..infrastructure.hashing import sha256_file
from ..infrastructure.package_io import (
    assert_external_safe,
    canonicalize_zip_container,
    combined_content_hash,
    deterministic_zip,
    verify_official_package,
    write_checksums,
)
from ..infrastructure.run_repository import RunRepository, ZipVerificationLimits
from ..infrastructure.runtime_encoding import utf8_child_environment
from ..infrastructure.system_info import collect_git_metadata
from .official_report import build_official_report, discover_official_report_sources
from .project_configuration import ProjectConfiguration

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_LOCAL_ABSOLUTE_PATH = re.compile(r"(?i)^(?:[a-z]:[\\/]|/)")


@dataclass(frozen=True, slots=True)
class OfficialPackageResult:
    """Resultado verificable de crear el paquete oficial."""

    archive: Path
    archive_sha256: str
    sidecar: Path
    package_manifest: OfficialPackageManifest
    verification: VerificationReport
    reused: bool = False


def _safe_id(value: str, name: str) -> str:
    if not _SAFE_ID.fullmatch(value) or value in {".", ".."}:
        raise ValueError(f"{name} inseguro: {value!r}.")
    return value


def _sanitize_summary_value(value: object) -> object:
    """Externaliza metadata de resumen sin exponer rutas locales del host."""

    if isinstance(value, dict):
        return {str(key): _sanitize_summary_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize_summary_value(item) for item in value]
    if isinstance(value, str) and _LOCAL_ABSOLUTE_PATH.match(value.strip()):
        normalized = value.strip().replace("\\", "/").rstrip("/")
        return normalized.rsplit("/", 1)[-1] or "<ruta-local-omitida>"
    return value


def _copy_external_summary(source: Path, destination: Path) -> Path:
    """Copia un resumen canónico preservando contenido salvo rutas locales."""

    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise DataContractError(f"Resumen JSON externo debe ser un objeto: {source}.")
    sanitized = _sanitize_summary_value(payload)
    if not isinstance(sanitized, dict):
        raise AssertionError("La sanitización del resumen alteró su tipo raíz.")
    write_json_atomic(destination, sanitized)
    return destination


def _media_type(path: Path) -> str:
    return {
        ".csv": "text/csv",
        ".json": "application/json",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".toml": "application/toml",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".whl": "application/zip",
        ".zip": "application/zip",
    }.get(path.suffix.casefold(), "application/octet-stream")


def _file_record(
    root: Path,
    path: Path,
    *,
    role: PackageFileRole,
    description: str,
    schema_id: str | None = None,
    rows: int | None = None,
) -> OfficialPackageFile:
    relative = path.resolve().relative_to(root.resolve()).as_posix()
    return OfficialPackageFile(
        path=relative,
        role=role,
        media_type=_media_type(path),
        size_bytes=path.stat().st_size,
        sha256=sha256_file(path),
        description=description,
        schema_id=schema_id,
        rows=rows,
    )


def _copy_file(source: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return destination


def _copy_tree(
    source: Path,
    destination: Path,
    *,
    exclude_top_level: frozenset[str] = frozenset(),
) -> list[Path]:
    copied: list[Path] = []
    for path in sorted(item for item in source.rglob("*") if item.is_file()):
        relative = path.relative_to(source)
        if relative.parts and relative.parts[0].casefold() in exclude_top_level:
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        copied.append(target)
    return copied


def _prepare_calculation_source(
    source_repository: Path,
    destination: Path,
    run: RunManifest,
) -> Path:
    """Reconstruye el árbol de fuentes capturado por la corrida para construir su wheel."""

    required = (
        source_repository / "pyproject.toml",
        source_repository / "uv.lock",
        source_repository / "requirements.txt",
        source_repository / "src" / "licitacion_2025_02",
    )
    missing = [path for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "La publicación no contiene el árbol mínimo para reconstruir el wheel: "
            + ", ".join(path.as_posix() for path in missing)
        )
    allowed_root_files = {
        "pyproject.toml",
        "uv.lock",
        "requirements.txt",
        "MANIFEST.in",
        ".python-version",
        "README.md",
        "AUTHORS.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "NOTICE.md",
        ".github/CODEOWNERS",
        ".github/PULL_REQUEST_TEMPLATE.md",
    }
    for source in sorted(path for path in source_repository.rglob("*") if path.is_file()):
        relative = source.relative_to(source_repository)
        if relative.parts[0] == "src":
            if "legacy" in {part.casefold() for part in relative.parts}:
                continue
            if relative.suffix != ".py":
                continue
        elif relative.parts[0] == "docs":
            if relative.suffix != ".md":
                continue
        elif relative.as_posix() not in allowed_root_files:
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    readme = destination / "README.md"
    if not readme.is_file():
        readme.write_text(
            "# licitacion-2025-02-ma-dvc\n\n"
            f"Fuente de cálculo capturada por la corrida `{run.run_id}`.\n\n"
            f"Commit de cálculo: `{run.git.commit}`.\n",
            encoding="utf-8",
            newline="\n",
        )
    authors = destination / "AUTHORS.md"
    if not authors.is_file():
        authors.write_text(
            "# Autoría\n\nConsulte la metadata declarada en `pyproject.toml`.\n",
            encoding="utf-8",
            newline="\n",
        )
    return destination


def _build_wheel(
    source_repository: Path,
    output_dir: Path,
    run: RunManifest,
) -> Path:
    """Construye el wheel desde el snapshot de código que produjo la corrida."""

    uv = shutil.which("uv")
    if uv is None:
        raise ExecutionError("No se encontró uv para construir el wheel oficial.")
    output_dir.mkdir(parents=True, exist_ok=True)
    build_parent = Path(tempfile.mkdtemp(prefix=".src-", dir=output_dir.parent))
    build_root = build_parent / "source"
    build_dist = build_parent / "dist"
    build_root.mkdir()
    build_dist.mkdir()
    try:
        _prepare_calculation_source(source_repository, build_root, run)
        completed = subprocess.run(  # noqa: S603
            [
                uv,
                "build",
                "--wheel",
                "--out-dir",
                str(build_dist),
                str(build_root),
            ],
            cwd=build_root,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            env=utf8_child_environment(),
        )
        if completed.returncode != 0:
            raise ExecutionError(
                "No se pudo reconstruir el wheel del código ejecutado: "
                f"stdout={completed.stdout[-4000:]}; stderr={completed.stderr[-4000:]}"
            )
        wheels = sorted(build_dist.glob("*.whl"))
        if len(wheels) != 1:
            raise ExecutionError(f"Se esperaba un wheel; encontrados={len(wheels)}.")
        built_wheel = wheels[0]
        canonicalize_zip_container(built_wheel)
        destination = output_dir / built_wheel.name
        shutil.copyfile(built_wheel, destination)
        return destination
    finally:
        shutil.rmtree(build_parent, ignore_errors=True)


def _build_source_archive(
    source_repository: Path,
    destination: Path,
    run: RunManifest,
) -> Path:
    """Empaqueta el código productivo capturado por la corrida, sin ``legacy``."""

    temporary_parent = Path(tempfile.mkdtemp(prefix=".srczip-", dir=destination.parent))
    source_root = temporary_parent / "source"
    source_root.mkdir()
    try:
        _prepare_calculation_source(source_repository, source_root, run)
        source_records = [
            {
                "path": path.relative_to(source_root).as_posix(),
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
            for path in sorted(item for item in source_root.rglob("*") if item.is_file())
        ]
        write_json_atomic(
            source_root / "SOURCE_MANIFEST.json",
            {
                "schema_version": "1.0.0",
                "run_id": run.run_id,
                "git_commit": run.git.commit,
                "files": source_records,
            },
        )
        deterministic_zip(source_root, destination)
        return destination
    finally:
        shutil.rmtree(temporary_parent, ignore_errors=True)


def _load_package_config(source_repository: Path) -> tuple[ExternalPackageConfig, Path]:
    """Carga la política capturada por la corrida publicada que se empaqueta."""

    path = (source_repository / "config" / "external_package.toml").resolve()
    if not path.is_file():
        raise FileNotFoundError(f"La publicación no contiene config/external_package.toml: {path}.")
    return (
        ExternalPackageConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8"))),
        path,
    )


def _write_input_manifest(root: Path, run: RunManifest, destination: Path) -> Path:
    records = [
        {
            "role": record.role.value,
            "logical_path": record.logical_path,
            "size_bytes": record.size_bytes,
            "sha256": record.sha256,
            "snapshot_mode": (None if record.snapshot_mode is None else record.snapshot_mode.value),
        }
        for record in run.files
        if record.role in {FileRole.INPUT, FileRole.CONFIGURATION, FileRole.TEMPLATE}
    ]
    write_json_atomic(
        destination,
        {
            "schema_version": "1.0.0",
            "contract_id": run.contract_id,
            "period": run.period,
            "run_id": run.run_id,
            "input_set_sha256": run.input_set_sha256,
            "configuration_set_sha256": run.configuration_set_sha256,
            "effective_configuration_set_sha256": run.effective_configuration_set_sha256,
            "records": records,
            "note": (
                "El paquete no incorpora insumos brutos. Esta lista permite verificar "
                "los archivos entregados separadamente bajo la política institucional."
            ),
        },
    )
    return destination


def _spdx_id(name: str, version: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9.-]+", "-", f"{name}-{version}").strip("-")
    return f"SPDXRef-Package-{normalized}"


def _write_sbom(
    lock_path: Path,
    destination: Path,
    *,
    package_id: str,
    created_at: str,
    application_version: str,
) -> Path:
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    packages = lock.get("package", [])
    if not isinstance(packages, list):
        raise DataContractError("uv.lock no contiene una lista package válida.")
    spdx_packages: list[dict[str, Any]] = []
    relationships: list[dict[str, str]] = []
    root_spdx = _spdx_id("licitacion-2025-02-ma-dvc", application_version)
    for item in packages:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        version = str(item.get("version", "")).strip()
        if not name or not version:
            continue
        spdx = _spdx_id(name, version)
        source = item.get("source")
        source_text = json.dumps(source, ensure_ascii=False, sort_keys=True)
        spdx_packages.append(
            {
                "name": name,
                "SPDXID": spdx,
                "versionInfo": version,
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": "NOASSERTION",
                "copyrightText": "NOASSERTION",
                "externalRefs": [
                    {
                        "referenceCategory": "PACKAGE-MANAGER",
                        "referenceType": "purl",
                        "referenceLocator": f"pkg:pypi/{name}@{version}",
                    }
                ],
                "comment": f"Fuente uv.lock: {source_text}",
            }
        )
        if spdx != root_spdx:
            relationships.append(
                {
                    "spdxElementId": root_spdx,
                    "relationshipType": "DEPENDS_ON",
                    "relatedSpdxElement": spdx,
                }
            )
    if not any(package["SPDXID"] == root_spdx for package in spdx_packages):
        spdx_packages.insert(
            0,
            {
                "name": "licitacion-2025-02-ma-dvc",
                "SPDXID": root_spdx,
                "versionInfo": application_version,
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": "NOASSERTION",
                "copyrightText": "NOASSERTION",
                "externalRefs": [
                    {
                        "referenceCategory": "PACKAGE-MANAGER",
                        "referenceType": "purl",
                        "referenceLocator": (
                            f"pkg:pypi/licitacion-2025-02-ma-dvc@{application_version}"
                        ),
                    }
                ],
                "comment": "Aplicación raíz descrita por la corrida publicada.",
            },
        )
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, package_id)
    write_json_atomic(
        destination,
        {
            "spdxVersion": "SPDX-2.3",
            "dataLicense": "CC0-1.0",
            "SPDXID": "SPDXRef-DOCUMENT",
            "name": f"SBOM {package_id}",
            "documentNamespace": f"urn:uuid:{namespace}",
            "creationInfo": {
                "created": created_at,
                "creators": ["Tool: ma-dvc package"],
            },
            "documentDescribes": [root_spdx],
            "packages": spdx_packages,
            "relationships": relationships,
        },
    )
    return destination


def _readme_text(
    run: RunManifest,
    publication: PublicationRecord,
    archive_name: str,
) -> str:
    return f"""# Paquete oficial MA/DVC — `{run.contract_id}`

- Período: `{run.period}`
- Run ID: `{run.run_id}`
- Publication ID: `{publication.publication_id}`
- Versión: `{run.application_version}`
- Commit: `{run.git.commit}`

Este es el único paquete oficial mensual. Fue construido exclusivamente desde una publicación
inmutable y verificada bajo `runs/_published`; no utiliza la carpeta mutable `reports/`.

## Contenido

- `reporte/`: informe Excel consolidado para revisión y auditoría.
- `datos/`: artefactos canónicos MA/DVC y agregados de reporte.
- `validacion/`: controles formales exportables.
- `metadata/`: parámetros, identidad, inventario de insumos y trazabilidad.
- `config/`: configuración fuente relativa correspondiente al commit ejecutado.
- `schemas/`: contratos JSON Schema.
- `software/`: wheel, código productivo, lockfile, requirements y SBOM SPDX.
- `manifest/`: manifest del paquete y checksums SHA-256.

Los insumos brutos no se incluyen. Sus rutas lógicas, tamaños y hashes están en
`metadata/input_manifest.json` y deben suministrarse por canales autorizados.

## Verificación

```text
ma-dvc verify "{archive_name}"
```

El SHA-256 del ZIP se distribuye en el sidecar `{archive_name}.sha256`. Ese valor no se incrusta
dentro del propio ZIP para evitar una dependencia circular.

## Interpretación

El cálculo productivo de MA y DVC se realiza a 15 minutos. Las tablas horarias del informe son
consolidaciones de presentación construidas desde resultados ya calculados. El Excel no es motor
de cálculo y no reemplaza los CSV canónicos.
"""


def _publication_directory(
    repository: RunRepository,
    contract_id: str,
    period: Period,
    run_id: str,
) -> Path:
    return (
        repository.publication_root
        / _safe_id(contract_id, "contract_id")
        / _safe_id(period.yyyymm, "period")
        / _safe_id(run_id, "run_id")
    ).resolve()


def build_official_package(
    project: ProjectConfiguration,
    period: str | Period,
    run_id: str,
    *,
    runs_root: Path | None = None,
    output_dir: Path | None = None,
    wheel_path: Path | None = None,
    reuse_existing: bool = False,
) -> OfficialPackageResult:
    """Genera un único ZIP oficial desde una publicación inmutable verificada."""

    parsed = parse_period(period)
    packager_git = collect_git_metadata(project.repo_root)
    if not packager_git.available or packager_git.dirty or packager_git.commit is None:
        raise ExecutionError(
            "El paquete oficial exige un árbol Git limpio para identificar el generador."
        )
    repository = RunRepository(project.repo_root, runs_root)
    publication_dir = _publication_directory(
        repository, project.contract.contract_id, parsed, run_id
    )
    if not publication_dir.is_dir():
        raise FileNotFoundError(
            f"No existe la publicación fuente. Ejecute primero ma-dvc publish: {publication_dir}."
        )
    current_path = publication_dir.parent / "current.json"
    if not current_path.is_file():
        raise DataContractError(f"Falta current.json para la publicación: {current_path}.")
    current = json.loads(current_path.read_text(encoding="utf-8"))
    if not isinstance(current, dict) or current.get("run_id") != run_id:
        observed = current.get("run_id") if isinstance(current, dict) else None
        raise DataContractError(
            "El paquete oficial solo se genera desde la publicación vigente: "
            f"solicitada={run_id}, vigente={observed}."
        )
    verification = repository.verify_run(publication_dir)
    if not verification.passed:
        raise DataContractError(
            f"La publicación fuente no supera verificación: {verification.model_dump(mode='json')}."
        )
    run_manifest_path = publication_dir / "run_manifest.json"
    publication_manifest_path = publication_dir / "publication_manifest.json"
    run = RunManifest.model_validate_json(run_manifest_path.read_bytes())
    publication = PublicationRecord.model_validate_json(publication_manifest_path.read_bytes())
    calculation_git_commit = run.git.commit
    if calculation_git_commit is None:
        raise DataContractError("La corrida publicada no registra el commit Git del cálculo.")
    legacy_source = run.publishable and run.status.value == "VALIDATED"
    if not legacy_source:
        eligibility_path = publication_dir / "publication_eligibility.json"
        if not eligibility_path.is_file():
            raise DataContractError(
                "La publicación no contiene la decisión de elegibilidad requerida."
            )
        eligibility = PublicationEligibilityDecision.model_validate_json(
            eligibility_path.read_bytes()
        )
        if not eligibility.accepted:
            raise DataContractError(
                "La publicación proviene de una decisión de elegibilidad bloqueada."
            )
        if (
            eligibility.run_id != run.run_id
            or eligibility.period != run.period
            or eligibility.contract_id != run.contract_id
            or eligibility.run_manifest_sha256 != sha256_file(run_manifest_path)
        ):
            raise DataContractError(
                "La decisión de elegibilidad no corresponde a la corrida publicada."
            )
    if publication.run_id != run.run_id or publication.period != run.period:
        raise DataContractError("El manifest de publicación no coincide con la corrida fuente.")
    if run.period != parsed.yyyymm or run.contract_id != project.contract.contract_id:
        raise DataContractError("El período/contrato solicitado no coincide con la publicación.")

    source_repository = publication_dir / "inputs" / "source" / "repository"
    if not source_repository.is_dir():
        raise FileNotFoundError(
            f"La publicación no contiene snapshot de código fuente: {source_repository}."
        )
    config, package_config_path = _load_package_config(source_repository)
    package_id = f"official-{run.contract_id}-{run.period}-{run.run_id}"
    output_root = (
        output_dir.resolve()
        if output_dir is not None
        else (project.repo_root / config.output_root).resolve()
    )
    archive_name = config.archive_name_template.format(
        contract_id=run.contract_id,
        yyyymm=run.period,
        run_id=run.run_id,
    )
    report_name = config.report_name_template.format(
        contract_id=run.contract_id,
        yyyymm=run.period,
    )
    verification_limits = ZipVerificationLimits(
        max_files=config.security.max_files,
        max_uncompressed_bytes=config.security.max_uncompressed_gib * 1024**3,
        max_member_bytes=config.security.max_member_gib * 1024**3,
        max_manifest_bytes=16 * 1024**2,
        max_compression_ratio=config.security.max_compression_ratio,
    )
    archive = output_root / run.contract_id / run.period / archive_name
    sidecar = archive.with_name(f"{archive.name}.sha256")
    if archive.exists() or sidecar.exists():
        if not reuse_existing:
            raise ExecutionError(f"El paquete oficial ya existe y no se sobrescribe: {archive}.")
        if not archive.is_file() or not sidecar.is_file():
            raise DataContractError(
                "El package existente está incompleto: se requieren ZIP y sidecar SHA-256."
            )
        existing_verification = verify_official_package(archive, limits=verification_limits)
        if not existing_verification.passed:
            raise DataContractError(
                "El package existente no supera verificación: "
                f"{existing_verification.model_dump(mode='json')}."
            )
        observed_hash = sha256_file(archive)
        sidecar_tokens = sidecar.read_text(encoding="utf-8").split()
        if not sidecar_tokens or sidecar_tokens[0] != observed_hash:
            raise DataContractError("El sidecar del package existente no coincide con el ZIP.")
        with zipfile.ZipFile(archive) as existing_zip:
            existing_manifest = OfficialPackageManifest.model_validate_json(
                existing_zip.read("manifest/package_manifest.json")
            )
        if (
            existing_manifest.run_id != run.run_id
            or existing_manifest.period != run.period
            or existing_manifest.contract_id != run.contract_id
        ):
            raise DataContractError("El package existente no corresponde a la corrida solicitada.")
        return OfficialPackageResult(
            archive=archive,
            archive_sha256=observed_hash,
            sidecar=sidecar,
            package_manifest=existing_manifest,
            verification=existing_verification,
            reused=True,
        )
    archive.parent.mkdir(parents=True, exist_ok=True)
    staging_parent = Path(tempfile.mkdtemp(prefix=".pkg-", dir=archive.parent))
    staging = staging_parent / "root"
    staging.mkdir()
    try:
        sources = discover_official_report_sources(publication_dir, run.period)
        tender_payload = tomllib.loads(sources.tender.read_text(encoding="utf-8"))
        source_tender_id = str(tender_payload.get("tender_id", "")).strip()
        if not source_tender_id:
            raise DataContractError("La configuración publicada no declara tender_id.")
        if source_tender_id != project.tender.tender_id:
            raise DataContractError(
                "La licitación de la publicación no coincide con el empaquetador limpio: "
                f"publicada={source_tender_id}, actual={project.tender.tender_id}."
            )
        report = build_official_report(
            sources,
            staging,
            package_id=package_id,
            report_name=report_name,
        )
        records: list[OfficialPackageFile] = []
        publication_eligibility_path = publication_dir / "publication_eligibility.json"
        if publication_eligibility_path.is_file():
            eligibility_target = _copy_file(
                publication_eligibility_path,
                staging / "validacion" / "publication_eligibility.json",
            )
            records.append(
                _file_record(
                    staging,
                    eligibility_target,
                    role=PackageFileRole.VALIDATION,
                    description="Decisión inmutable de elegibilidad para publicación.",
                    schema_id="publication_eligibility_decision@1.0.0",
                )
            )
        records.append(
            _file_record(
                staging,
                report.workbook,
                role=PackageFileRole.REPORT,
                description="Informe oficial consolidado MA/DVC.",
            )
        )
        for path, description, schema_id, rows in (
            (sources.ma_z2, "MA canónico 15min Zona 2.", "ma_interval@2.0.0", None),
            (sources.ma_z3, "MA canónico 15min Zona 3.", "ma_interval@2.0.0", None),
            (sources.dvc_interval, "DVC canónico 15min.", "dvc_interval@2.0.0", None),
            (sources.dvc_hour, "DVC canónico horario.", "dvc_hour@2.0.0", None),
            (
                sources.dvc_contract_interval,
                "DVC contractual canónico 15min por identidad de contrato.",
                "dvc_contract_interval@1.0.0",
                None,
            ),
            (
                sources.dvc_contract_summary_csv,
                "Resumen DVC por concesionaria, código de contrato y suministrador.",
                "dvc_contract_summary@1.0.0",
                None,
            ),
        ):
            destination = staging / "datos" / path.name
            _copy_file(path, destination)
            records.append(
                _file_record(
                    staging,
                    destination,
                    role=PackageFileRole.DATA,
                    description=description,
                    schema_id=schema_id,
                    rows=rows,
                )
            )
        for source, description in (
            (
                sources.ma_summary,
                "Proyección externa del resumen MA; rutas locales sanitizadas.",
            ),
            (
                sources.dvc_summary,
                "Proyección externa del resumen DVC; rutas locales sanitizadas.",
            ),
            (
                sources.dvc_contract_summary_json,
                "Resumen contractual por concesionaria, código y suministrador.",
            ),
            (
                sources.dvc_contract_reconciliation,
                "Conciliación entre el detalle DVC contractual y los artefactos agregados.",
            ),
            (
                sources.contract_portions_manifest,
                "Evidencia de normalización y whitelist de códigos contractuales.",
            ),
        ):
            destination = staging / "datos" / source.name
            _copy_external_summary(source, destination)
            records.append(
                _file_record(
                    staging,
                    destination,
                    role=PackageFileRole.DATA,
                    description=description,
                )
            )

        for path, description, schema_id, rows in (
            (
                report.ma_hourly_csv,
                "Agregado horario informativo de MA 15min.",
                "ma_hourly_report@1.0.0",
                report.row_counts.get("ma_horario_csv"),
            ),
            (
                report.regulated_energy_csv,
                "Resumen de energía regulada y asignada al contrato por distribuidora.",
                "regulated_energy_summary@1.0.0",
                report.row_counts.get("energia_regulada_csv"),
            ),
            (
                report.equivalent_energy_csv,
                "Energía equivalente horaria por zona.",
                "equivalent_energy_hourly@1.0.0",
                report.row_counts.get("energia_equivalente_csv"),
            ),
            (
                report.cne_distributor_csv,
                "DVC final agregado por concesionaria/distribuidora después de valorizar.",
                "dvc_cne_distributor_summary@1.0.0",
                report.row_counts.get("dvc_cne_distribuidora_csv"),
            ),
        ):
            records.append(
                _file_record(
                    staging,
                    path,
                    role=PackageFileRole.DATA,
                    description=description,
                    schema_id=schema_id,
                    rows=rows,
                )
            )
        for source, name, description in (
            (
                sources.allocation_factors,
                f"asignacion_dx__{run.period}.csv",
                "Factores mensuales de asignación contractual.",
            ),
            (
                sources.reference_factors,
                f"factores_referenciacion__{run.period}.csv",
                "Factores de referenciación aplicables.",
            ),
            (
                sources.losses,
                f"factores_perdidas__{run.period}.csv",
                "Factores de pérdidas mensuales aplicables.",
            ),
            (
                sources.modulation,
                f"factores_modulacion__{run.period}.csv",
                "Factores de modulación vigentes.",
            ),
        ):
            destination = staging / "datos" / "parametros" / name
            _copy_file(source, destination)
            records.append(
                _file_record(
                    staging,
                    destination,
                    role=PackageFileRole.DATA,
                    description=description,
                )
            )
        records.extend(
            (
                _file_record(
                    staging,
                    report.parameters_json,
                    role=PackageFileRole.METADATA,
                    description="Parámetros y fuentes usados en el cálculo mensual.",
                    schema_id="calculation_parameters@1.0.0",
                ),
                _file_record(
                    staging,
                    report.controls_json,
                    role=PackageFileRole.VALIDATION,
                    description="Controles formales sanitizados para publicación externa.",
                    schema_id="validation_external@1.0.0",
                ),
                _file_record(
                    staging,
                    report.code_normalization_json,
                    role=PackageFileRole.VALIDATION,
                    description=(
                        "Auditoría de códigos informados, códigos normalizados y "
                        "pendientes de revisión."
                    ),
                    schema_id="contract_code_normalization@1.0.0",
                ),
                _file_record(
                    staging,
                    report.presentation_validation_json,
                    role=PackageFileRole.VALIDATION,
                    description=(
                        "Gate de presentación Excel: hojas, gráficos, formatos y vistas "
                        "listos para publicación sin edición manual."
                    ),
                    schema_id="official_workbook_validation@1.0.0",
                ),
            )
        )

        input_manifest = _write_input_manifest(
            staging,
            run,
            staging / "metadata" / "input_manifest.json",
        )
        records.append(
            _file_record(
                staging,
                input_manifest,
                role=PackageFileRole.METADATA,
                description="Inventario lógico y hashes de insumos, sin datos brutos.",
                schema_id="input_manifest_external@1.0.0",
            )
        )
        expected_result = staging / "metadata" / "expected_result.json"
        write_json_atomic(
            expected_result,
            {
                "schema_version": "1.0.0",
                "contract_id": run.contract_id,
                "period": run.period,
                "run_id": run.run_id,
                "validation_status": "PASS",
                "economic_summary": report.economic_summary,
                "source_output_set_sha256": publication.output_set_sha256,
            },
        )
        records.append(
            _file_record(
                staging,
                expected_result,
                role=PackageFileRole.METADATA,
                description="Resultado económico esperado para replicación y regresión.",
                schema_id="expected_result@1.0.0",
            )
        )

        source_schema_root = source_repository / "config" / "schemas"
        source_schema_files = (
            tuple(sorted(source_schema_root.rglob("*.json"))) if source_schema_root.is_dir() else ()
        )
        if not source_schema_files:
            raise FileNotFoundError(
                "La publicación no contiene JSON Schema capturados por la corrida: "
                f"{source_schema_root}."
            )

        source_identity = staging / "metadata" / "source_identity.json"
        write_json_atomic(
            source_identity,
            {
                "schema_version": "1.0.0",
                "contract_id": run.contract_id,
                "period": run.period,
                "run_id": run.run_id,
                "publication_id": publication.publication_id,
                "published_at_utc": publication.published_at_utc,
                "application_version": run.application_version,
                "git_commit": calculation_git_commit,
                "run_manifest_sha256": publication.run_manifest_sha256,
                "publication_manifest_sha256": sha256_file(publication_manifest_path),
                "output_set_sha256": publication.output_set_sha256,
                "packager_application_version": __version__,
                "packager_git_commit": packager_git.commit,
                "schema_origin": "published_run_snapshot",
                "package_policy_origin": "published_run_snapshot",
                "package_policy_sha256": sha256_file(package_config_path),
            },
        )
        records.append(
            _file_record(
                staging,
                source_identity,
                role=PackageFileRole.METADATA,
                description="Identidad sanitizada de la corrida y publicación fuente.",
                schema_id="source_identity@1.0.0",
            )
        )

        source_config = publication_dir / "inputs" / "source" / "repository" / "config"
        if not source_config.is_dir():
            raise FileNotFoundError(f"La publicación no contiene config fuente: {source_config}.")
        for path in _copy_tree(
            source_config,
            staging / "config",
            exclude_top_level=frozenset({"schemas", "external_package.toml"}),
        ):
            records.append(
                _file_record(
                    staging,
                    path,
                    role=PackageFileRole.CONFIGURATION,
                    description="Configuración fuente capturada por la corrida.",
                )
            )
        package_config_target = _copy_file(
            package_config_path, staging / "config" / "external_package.toml"
        )
        records.append(
            _file_record(
                staging,
                package_config_target,
                role=PackageFileRole.CONFIGURATION,
                description=(
                    "Política capturada por la corrida publicada y aplicada al ZIP oficial."
                ),
            )
        )
        _copy_tree(source_schema_root, staging / "schemas")
        for path in sorted((staging / "schemas").rglob("*.json")):
            records.append(
                _file_record(
                    staging,
                    path,
                    role=PackageFileRole.SCHEMA,
                    description="JSON Schema versionado del sistema.",
                )
            )

        lock_source = source_repository / "uv.lock"
        requirements_source = source_repository / "requirements.txt"
        if not lock_source.is_file() or not requirements_source.is_file():
            raise FileNotFoundError("La publicación no contiene uv.lock/requirements.txt fuente.")
        lock_target = _copy_file(lock_source, staging / "software" / "uv.lock")
        requirements_target = _copy_file(
            requirements_source, staging / "software" / "requirements.txt"
        )
        wheel_target_dir = staging / "software"
        if wheel_path is None:
            wheel = _build_wheel(source_repository, wheel_target_dir, run)
        else:
            wheel = _copy_file(wheel_path.resolve(), wheel_target_dir / wheel_path.name)
            canonicalize_zip_container(wheel)
        source_archive = _build_source_archive(
            source_repository,
            wheel_target_dir / f"source__{run.contract_id}__{run.period}.zip",
            run,
        )
        sbom = _write_sbom(
            lock_target,
            staging / "software" / "sbom.spdx.json",
            package_id=package_id,
            created_at=publication.published_at_utc,
            application_version=run.application_version,
        )
        for path, description in (
            (wheel, "Wheel reconstruido desde el código capturado por la corrida."),
            (source_archive, "Código productivo capturado por la corrida, sin legacy."),
            (lock_target, "Lockfile completo de dependencias."),
            (requirements_target, "Export runtime exacto desde uv.lock."),
            (sbom, "SBOM SPDX 2.3 derivado de uv.lock."),
        ):
            records.append(
                _file_record(
                    staging,
                    path,
                    role=PackageFileRole.SOFTWARE,
                    description=description,
                    schema_id=("SPDX-2.3" if path == sbom else None),
                )
            )

        readme = staging / "LEEME.md"
        readme.write_text(
            _readme_text(run, publication, archive.name),
            encoding="utf-8",
            newline="\n",
        )
        records.append(
            _file_record(
                staging,
                readme,
                role=PackageFileRole.DOCUMENTATION,
                description="Guía breve de estructura, interpretación y verificación.",
            )
        )

        content_hash = combined_content_hash(
            (record.path, record.sha256, record.size_bytes) for record in records
        )
        manifest = OfficialPackageManifest(
            package_id=package_id,
            contract_id=run.contract_id,
            tender_id=source_tender_id,
            period=run.period,
            run_id=run.run_id,
            publication_id=publication.publication_id,
            published_at_utc=publication.published_at_utc,
            application_version=run.application_version,
            git_commit=calculation_git_commit,
            run_manifest_sha256=publication.run_manifest_sha256,
            publication_manifest_sha256=sha256_file(publication_manifest_path),
            source_output_set_sha256=publication.output_set_sha256,
            package_content_set_sha256=content_hash,
            methodology=report.methodology_summary,
            units=report.units,
            sign_convention=report.sign_convention,
            economic_summary=report.economic_summary,
            validation_summary={
                "status": "PASS",
                "publishable": True,
                "source": "validacion/controles",
                "publication_eligibility": (
                    "included" if publication_eligibility_path.is_file() else "legacy"
                ),
                "workbook_presentation": "PASS",
                "manual_edit_required": False,
            },
            software={
                "wheel": wheel.name,
                "wheel_sha256": sha256_file(wheel),
                "source_archive": source_archive.name,
                "source_archive_sha256": sha256_file(source_archive),
                "uv_lock_sha256": sha256_file(lock_target),
                "requirements_sha256": sha256_file(requirements_target),
                "sbom": "software/sbom.spdx.json",
                "calculation_source": "published_run_snapshot",
                "calculation_git_commit": calculation_git_commit,
                "packager_application_version": __version__,
                "packager_git_commit": packager_git.commit,
            },
            source_inputs_manifest="metadata/input_manifest.json",
            archive_sha256_sidecar=f"{archive.name}.sha256",
            files=tuple(sorted(records, key=lambda item: item.path)),
        )
        manifest_dir = staging / "manifest"
        manifest_path = manifest_dir / "package_manifest.json"
        write_json_atomic(manifest_path, manifest.model_dump(mode="json"))
        manifest_hash = sha256_file(manifest_path)
        (manifest_dir / "package_manifest.sha256").write_text(
            f"{manifest_hash}  package_manifest.json\n",
            encoding="utf-8",
            newline="\n",
        )
        checksum_paths = [record.path for record in manifest.files]
        checksum_paths.append("manifest/package_manifest.json")
        write_checksums(
            staging,
            checksum_paths,
            manifest_dir / "CHECKSUMS.sha256",
        )
        assert_external_safe(staging)
        directory_verification = verify_official_package(staging, limits=verification_limits)
        if not directory_verification.passed:
            raise DataContractError(
                "El directorio del paquete no supera verificación previa: "
                f"{directory_verification.model_dump(mode='json')}."
            )
        deterministic_zip(staging, archive)
        archive_hash = sha256_file(archive)
        sidecar.write_text(
            f"{archive_hash}  {archive.name}\n",
            encoding="utf-8",
            newline="\n",
        )
        zip_verification = verify_official_package(archive, limits=verification_limits)
        if not zip_verification.passed:
            archive.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            raise DataContractError(
                "El ZIP oficial no supera verificación: "
                f"{zip_verification.model_dump(mode='json')}."
            )
        return OfficialPackageResult(
            archive=archive,
            archive_sha256=archive_hash,
            sidecar=sidecar,
            package_manifest=manifest,
            verification=zip_verification,
        )
    finally:
        shutil.rmtree(staging_parent, ignore_errors=True)


__all__ = ["OfficialPackageResult", "build_official_package"]
