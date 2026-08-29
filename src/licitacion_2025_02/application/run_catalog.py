"""Catálogo humano de corridas, aliases y artefactos operacionales."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, TypedDict

from ..domain.batches import RunAliasIndex
from ..domain.errors import DataContractError
from ..domain.packages import OfficialPackageManifest, PackageFileRole
from ..domain.period import Period, parse_period
from ..infrastructure.batch_repository import RunAliasRepository
from ..infrastructure.run_repository import RunRepository
from .lifecycle_service import LifecycleService, LifecycleState
from .project_configuration import ProjectConfiguration

_ALIAS_NAMES = frozenset({"latest", "current", "published"})
_PERIOD_DIRECTORY = re.compile(r"^\d{6}$")


class _LifecycleView(TypedDict):
    economic_status: str | None
    performance_status: str | None
    eligibility_status: str | None
    published: bool
    package_status: str | None
    next_action: str


@dataclass(frozen=True, slots=True)
class RunArtifacts:
    """Rutas operacionales conocidas de una corrida."""

    run_dir: str
    manifest: str
    technical_report: str | None
    dvc_summary: str | None
    cne_summary: str | None
    publication_dir: str | None
    package: str | None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RunCatalogEntry:
    """Vista legible y serializable de una corrida."""

    period: str
    finished_at_local: str
    run_id: str
    short_run_id: str
    application_version: str
    git_commit: str | None
    calculation_status: str
    economic_status: str | None
    performance_status: str | None
    eligibility_status: str | None
    publicable: bool
    published: bool
    package_status: str | None
    dvc_total_usd: str | None
    duration_seconds: float
    next_action: str
    aliases: tuple[str, ...]
    artifacts: RunArtifacts

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["aliases"] = list(self.aliases)
        return payload


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _local_timestamp(value: str) -> str:
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone().isoformat(timespec="seconds")


def _first_matching(root: Path, pattern: str) -> Path | None:
    matches = sorted(path for path in root.rglob(pattern) if path.is_file())
    return matches[0] if matches else None


def _load_dvc_total(run_dir: Path, period: str) -> str | None:
    summary = _first_matching(run_dir / "outputs", f"dvc_resumen__{period}.json")
    if summary is None:
        return None
    try:
        payload = json.loads(summary.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    metrics = payload.get("metrics")
    if not isinstance(metrics, dict):
        return None
    value = metrics.get("DVC_total_usd")
    return None if value is None else str(value)


def _lifecycle_values(state: LifecycleState) -> _LifecycleView:
    economic = state.economic
    performance = state.performance
    eligibility = state.eligibility
    publication = state.publication
    package = state.package
    if package is not None:
        next_action = "completed"
    elif publication is not None:
        next_action = "package"
    elif eligibility is not None and eligibility.record.accepted:
        next_action = "publish"
    elif economic is None:
        next_action = "validate_economic"
    elif economic.record.status.value != "PASS":
        next_action = "resolve_economic_validation"
    elif performance is None:
        next_action = "assess_performance"
    elif performance.record.status.value != "PASS":
        next_action = "reevaluate_performance"
    else:
        next_action = "decide_publication_eligibility"
    return {
        "economic_status": None if economic is None else economic.record.status.value,
        "performance_status": None if performance is None else performance.record.status.value,
        "eligibility_status": None if eligibility is None else eligibility.record.status.value,
        "published": publication is not None,
        "package_status": None if package is None else package.record.status.value,
        "next_action": next_action,
    }


class RunCatalogService:
    """Resuelve aliases y presenta corridas sin alterar sus árboles sellados."""

    def __init__(
        self,
        project: ProjectConfiguration,
        *,
        runs_root: Path | None = None,
        package_root: Path | None = None,
    ) -> None:
        self.project = project
        self.repository = RunRepository(project.repo_root, runs_root)
        self.lifecycle = LifecycleService(project, runs_root=runs_root)
        self.aliases = RunAliasRepository(self.repository.runs_root)
        self.package_root = None if package_root is None else package_root.expanduser().resolve()

    @property
    def contract_id(self) -> str:
        return self.project.contract.contract_id

    def discover_periods(self) -> tuple[str, ...]:
        root = self.repository.runs_root / self.contract_id
        values: set[str] = set()
        if root.is_dir():
            values.update(path.name for path in root.iterdir() if path.is_dir())
        publication_root = self.repository.publication_root / self.contract_id
        if publication_root.is_dir():
            values.update(path.name for path in publication_root.iterdir() if path.is_dir())
        return tuple(sorted(value for value in values if _PERIOD_DIRECTORY.fullmatch(value)))

    def refresh_aliases(self, period: str | Period) -> RunAliasIndex:
        selected = parse_period(period).yyyymm
        valid_runs: list[str] = []
        for run_dir in self.repository.list_runs(self.contract_id, selected):
            try:
                manifest = self.repository.load_manifest(run_dir)
            except (OSError, ValueError):
                continue
            if manifest.sealed:
                valid_runs.append(manifest.run_id)
        latest = valid_runs[0] if valid_runs else None

        existing = self.aliases.load(self.contract_id, selected)
        current = None if existing is None else existing.current
        if current not in valid_runs:
            current = latest

        published: str | None = None
        current_publication = (
            self.repository.publication_root / self.contract_id / selected / "current.json"
        )
        if current_publication.is_file():
            try:
                payload = json.loads(current_publication.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                payload = None
            if isinstance(payload, dict):
                candidate = payload.get("run_id")
                if isinstance(candidate, str) and candidate in valid_runs:
                    published = candidate

        index = RunAliasIndex(
            contract_id=self.contract_id,
            period=selected,
            updated_at_utc=_utc_now_iso(),
            latest=latest,
            current=current,
            published=published,
        )
        self.aliases.write(index)
        return index

    def resolve(self, period: str | Period, selector: str) -> str:
        selected = parse_period(period).yyyymm
        normalized = selector.strip()
        if normalized in _ALIAS_NAMES:
            index = self.refresh_aliases(selected)
            resolved = {
                "latest": index.latest,
                "current": index.current,
                "published": index.published,
            }[normalized]
            if resolved is None:
                raise FileNotFoundError(
                    f"El alias {normalized!r} no está definido para {self.contract_id}/{selected}."
                )
            return resolved
        run_dir = self.repository.resolve_run(self.contract_id, selected, normalized)
        manifest = self.repository.load_manifest(run_dir)
        if not manifest.sealed:
            raise DataContractError(
                f"La corrida {normalized!r} no está sellada y no puede usarse como alias."
            )
        return normalized

    def use(self, period: str | Period, selector: str) -> RunAliasIndex:
        selected = parse_period(period).yyyymm
        run_id = self.resolve(selected, selector)
        refreshed = self.refresh_aliases(selected)
        index = refreshed.model_copy(update={"current": run_id, "updated_at_utc": _utc_now_iso()})
        self.aliases.write(index)
        return index

    def list_entries(
        self,
        period: str | Period | None = None,
        *,
        start: str | Period | None = None,
        end: str | Period | None = None,
    ) -> tuple[RunCatalogEntry, ...]:
        if period is not None and (start is not None or end is not None):
            raise ValueError("Use un período o un rango, no ambos.")
        periods: tuple[str, ...]
        if period is not None:
            periods = (parse_period(period).yyyymm,)
        elif start is not None or end is not None:
            if start is None or end is None:
                raise ValueError("Un rango requiere período inicial y final.")
            first = parse_period(start)
            last = parse_period(end)
            if first > last:
                raise ValueError("El período inicial no puede ser posterior al final.")
            values: list[str] = []
            current = first
            while current <= last:
                values.append(current.yyyymm)
                current = current.shift(1)
            periods = tuple(values)
        else:
            periods = self.discover_periods()

        entries: list[RunCatalogEntry] = []
        for selected in periods:
            aliases = self.refresh_aliases(selected)
            for run_dir in self.repository.list_runs(self.contract_id, selected):
                try:
                    entries.append(self._entry(run_dir, aliases))
                except (OSError, ValueError, DataContractError):
                    continue
        return tuple(entries)

    def show(self, period: str | Period, selector: str) -> RunCatalogEntry:
        selected = parse_period(period).yyyymm
        run_id = self.resolve(selected, selector)
        aliases = self.refresh_aliases(selected)
        run_dir = self.repository.resolve_run(self.contract_id, selected, run_id)
        return self._entry(run_dir, aliases)

    def artifact_path(
        self,
        period: str | Period,
        selector: str,
        artifact: str,
    ) -> Path:
        entry = self.show(period, selector)
        if artifact == "official":
            if entry.artifacts.package is None:
                raise FileNotFoundError(
                    f"La corrida {entry.run_id} no registra un package oficial."
                )
            return self._extract_official_report(Path(entry.artifacts.package))

        mapping = {
            "run": entry.artifacts.run_dir,
            "folder": entry.artifacts.run_dir,
            "manifest": entry.artifacts.manifest,
            "technical": entry.artifacts.technical_report,
            "publication": entry.artifacts.publication_dir,
            "package": entry.artifacts.package,
            "dvc": entry.artifacts.dvc_summary,
            "cne": entry.artifacts.cne_summary,
        }
        if artifact not in mapping:
            raise ValueError(f"Artefacto no soportado: {artifact!r}.")
        value = mapping[artifact]
        if value is None:
            raise FileNotFoundError(
                f"La corrida {entry.run_id} no registra el artefacto {artifact!r}."
            )
        return Path(value)

    def _entry(self, run_dir: Path, aliases: RunAliasIndex) -> RunCatalogEntry:
        manifest = self.repository.load_manifest(run_dir)
        state = self.lifecycle.state(manifest.period, manifest.run_id)
        lifecycle = _lifecycle_values(state)
        alias_names = tuple(
            name
            for name in ("latest", "current", "published")
            if getattr(aliases, name) == manifest.run_id
        )
        publication_candidate = (
            self.repository.publication_root
            / manifest.contract_id
            / manifest.period
            / manifest.run_id
        )
        publication_dir: Path | None = (
            publication_candidate if publication_candidate.is_dir() else None
        )
        package_path = self._package_path(state)
        technical = _first_matching(run_dir / "outputs", "DVC_*.xlsx")
        dvc_summary = _first_matching(run_dir / "outputs", f"dvc_resumen__{manifest.period}.json")
        cne_summary = _first_matching(
            run_dir / "outputs", f"dvc_cne_resumen__{manifest.period}.csv"
        )
        artifacts = RunArtifacts(
            run_dir=run_dir.as_posix(),
            manifest=(run_dir / "run_manifest.json").as_posix(),
            technical_report=None if technical is None else technical.as_posix(),
            dvc_summary=None if dvc_summary is None else dvc_summary.as_posix(),
            cne_summary=None if cne_summary is None else cne_summary.as_posix(),
            publication_dir=(None if publication_dir is None else publication_dir.as_posix()),
            package=None if package_path is None else package_path.as_posix(),
        )
        publicable = (
            bool(state.eligibility is not None and state.eligibility.record.accepted)
            or manifest.publishable
        )
        return RunCatalogEntry(
            period=manifest.period,
            finished_at_local=_local_timestamp(manifest.lifecycle.finished_at_utc),
            run_id=manifest.run_id,
            short_run_id=self._short_run_id(manifest.run_id),
            application_version=manifest.application_version,
            git_commit=manifest.git.commit,
            calculation_status=manifest.status.value,
            economic_status=lifecycle["economic_status"],
            performance_status=lifecycle["performance_status"],
            eligibility_status=lifecycle["eligibility_status"],
            publicable=publicable,
            published=bool(lifecycle["published"]),
            package_status=lifecycle["package_status"],
            dvc_total_usd=_load_dvc_total(run_dir, manifest.period),
            duration_seconds=manifest.lifecycle.duration_seconds,
            next_action=str(lifecycle["next_action"]),
            aliases=alias_names,
            artifacts=artifacts,
        )

    @staticmethod
    def _extract_official_report(package_path: Path) -> Path:
        archive_path = package_path.expanduser().resolve()
        if not archive_path.is_file():
            raise FileNotFoundError(f"No existe el package oficial: {archive_path}.")
        try:
            with zipfile.ZipFile(archive_path) as archive:
                manifest = OfficialPackageManifest.model_validate_json(
                    archive.read("manifest/package_manifest.json")
                )
                reports = tuple(
                    record for record in manifest.files if record.role is PackageFileRole.REPORT
                )
                if len(reports) != 1:
                    raise DataContractError(
                        "El package oficial debe contener exactamente un informe REPORT."
                    )
                report = reports[0]
                member = PurePosixPath(report.path)
                if member.is_absolute() or ".." in member.parts or "\\" in report.path:
                    raise DataContractError(
                        f"Ruta insegura para el informe oficial: {report.path!r}."
                    )
                payload = archive.read(report.path)
        except (KeyError, ValueError, zipfile.BadZipFile) as exc:
            raise DataContractError(
                f"Package oficial inválido para abrir informe: {archive_path}: {exc}"
            ) from exc

        digest = hashlib.sha256(payload).hexdigest()
        if digest != report.sha256 or len(payload) != report.size_bytes:
            raise DataContractError("El informe oficial no coincide con el manifest del package.")
        destination = archive_path.parent / "_opened" / archive_path.stem / member.name
        if destination.is_file() and hashlib.sha256(destination.read_bytes()).hexdigest() == digest:
            return destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        return destination

    def _package_path(self, state: LifecycleState) -> Path | None:
        if state.package is None or self.package_root is None:
            return None
        name = state.package.record.archive_name
        direct = (
            self.package_root
            / state.package.record.contract_id
            / state.package.record.period
            / name
        )
        if direct.is_file():
            return direct
        matches = sorted(path for path in self.package_root.rglob(name) if path.is_file())
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _short_run_id(run_id: str) -> str:
        parts = run_id.split("-")
        return "-".join(parts[-2:]) if len(parts) >= 2 else run_id


__all__ = ["RunArtifacts", "RunCatalogEntry", "RunCatalogService"]
