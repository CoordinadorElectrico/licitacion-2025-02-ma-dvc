"""Preparación reproducible de un workspace aislado para una corrida."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..domain.errors import DataContractError
from ..domain.period import Period, parse_period
from ..domain.runs import FileRole, RunFileRecord, SnapshotMode
from ..infrastructure.config import write_json_atomic
from ..infrastructure.content_store import ContentAddressedStore
from ..infrastructure.hashing import sha256_file, sha256_text
from ..infrastructure.run_repository import RunPaths, RunRepository
from .monthly_workflow import MonthlyWorkflowBuilder, WorkflowConfigBundle
from .project_configuration import ProjectConfiguration, load_project_configuration

_TOML_STRING = re.compile(r'^(?P<prefix>\s*[A-Za-z0-9_]+\s*=\s*)"(?P<value>.*)"\s*$')


@dataclass(frozen=True, slots=True)
class PreparedRunWorkspace:
    """Configuración efectiva y rutas de una corrida preparada."""

    run_paths: RunPaths
    source_project: ProjectConfiguration
    effective_project: ProjectConfiguration
    source_builder: MonthlyWorkflowBuilder
    effective_builder: MonthlyWorkflowBuilder
    file_records: tuple[RunFileRecord, ...]
    configuration_set_sha256: str
    effective_configuration_set_sha256: str
    template_sha256: str


def _portable(path: Path) -> str:
    return path.resolve().as_posix()


def _logical_source_path(path: Path, repo_root: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return f"external/{sha256_text(resolved.as_posix())[:12]}-{resolved.name}"


def _replace_toml_values(text: str, replacements: dict[str, str]) -> str:
    remaining = dict(replacements)
    output: list[str] = []
    for line in text.splitlines():
        match = _TOML_STRING.match(line)
        if match is None:
            output.append(line)
            continue
        value = match.group("value")
        replacement = remaining.pop(value, None)
        if replacement is None:
            output.append(line)
            continue
        escaped = replacement.replace("\\", "\\\\").replace('"', '\\"')
        output.append(f'{match.group("prefix")}"{escaped}"')
    if remaining:
        raise DataContractError(f"No se reescribieron rutas TOML: {sorted(remaining)}.")
    return "\n".join(output) + "\n"


def combined_file_set_hash(records: tuple[RunFileRecord, ...]) -> str:
    """Calcula una huella estable de un conjunto ordenado de archivos."""

    rows = [
        f"{record.role.value}\0{record.logical_path}\0{record.size_bytes}\0{record.sha256}"
        for record in sorted(
            records,
            key=lambda item: (item.role.value, item.logical_path),
        )
    ]
    return sha256_text("\n".join(rows) + "\n")


class RunWorkspaceBuilder:
    """Inmoviliza insumos y genera configuración efectiva aislada."""

    def __init__(
        self,
        project: ProjectConfiguration,
        period: str | Period,
        repository: RunRepository,
        *,
        snapshot_mode: SnapshotMode = SnapshotMode.CONTENT_STORE,
        log_level: str = "INFO",
    ) -> None:
        self.project = project
        self.period = parse_period(period)
        self.repository = repository
        self.snapshot_mode = snapshot_mode
        self.log_level = log_level
        self.store = ContentAddressedStore(repository.object_store_root)

    def prepare(self, run_id: str) -> PreparedRunWorkspace:
        run_paths = self.repository.create(
            self.project.contract.contract_id,
            self.period.yyyymm,
            run_id,
        )
        source_builder = MonthlyWorkflowBuilder(
            self.project,
            self.period,
            log_level=self.log_level,
        )
        source_bundle = WorkflowConfigBundle.load(
            self.project.repo_root,
            self.project.contract.workflow,
        )
        records: list[RunFileRecord] = []
        path_mapping: dict[Path, Path] = {}

        external_inputs = {path.resolve() for path in source_builder.paths.external_inputs}
        external_inputs.update(
            self.project.repo_root.joinpath(dataset.path).resolve()
            for dataset in self.project.modulation_registry.datasets
        )
        for source in sorted(external_inputs, key=lambda item: item.as_posix()):
            role = (
                FileRole.TEMPLATE
                if source == source_builder.paths.ma_template.resolve()
                else FileRole.INPUT
            )
            destination, record = self._snapshot(
                source,
                run_paths,
                role=role,
                logical_path=_logical_source_path(source, self.project.repo_root),
            )
            path_mapping[source] = destination
            records.append(record)

        performance_budget = (
            self.project.repo_root / "config" / "performance" / "budgets.toml"
        ).resolve()
        contractual_cne_budget = (
            self.project.repo_root / "config" / "performance" / "contractual_cne_v1.toml"
        ).resolve()
        external_package_config = (
            self.project.repo_root / "config" / "external_package.toml"
        ).resolve()
        schema_paths = tuple(
            sorted(
                (self.project.repo_root / "config" / "schemas").rglob("*.json"),
                key=lambda item: item.as_posix(),
            )
        )
        source_config_paths = tuple(
            dict.fromkeys(
                (
                    self.project.contract_path.resolve(),
                    self.project.calendar_path.resolve(),
                    self.project.cpi_registry_path.resolve(),
                    self.project.modulation_registry_path.resolve(),
                    self.project.tender_path.resolve(),
                    self.project.validation_path.resolve(),
                    *(path.resolve() for path in source_bundle.paths),
                    *((performance_budget,) if performance_budget.is_file() else ()),
                    *((contractual_cne_budget,) if contractual_cne_budget.is_file() else ()),
                    *((external_package_config,) if external_package_config.is_file() else ()),
                    *(path.resolve() for path in schema_paths),
                )
            )
        )
        for source in source_config_paths:
            destination, record = self._snapshot(
                source,
                run_paths,
                role=FileRole.CONFIGURATION,
                logical_path=f"repository/{_logical_source_path(source, self.project.repo_root)}",
                destination_root=run_paths.source,
            )
            path_mapping[source] = destination
            records.append(record)

        source_files = tuple(
            sorted(
                (
                    path
                    for path in (self.project.repo_root / "src" / "licitacion_2025_02").rglob(
                        "*.py"
                    )
                    if "__pycache__" not in path.parts
                ),
                key=lambda item: item.as_posix(),
            )
        )
        documentation_files = tuple(
            sorted(
                (self.project.repo_root / "docs").rglob("*.md"),
                key=lambda item: item.as_posix(),
            )
        )
        supporting_files = tuple(
            path
            for path in (
                self.project.repo_root / "pyproject.toml",
                self.project.repo_root / "uv.lock",
                self.project.repo_root / "requirements.txt",
                self.project.repo_root / "MANIFEST.in",
                self.project.repo_root / ".python-version",
                self.project.repo_root / "README.md",
                self.project.repo_root / "AUTHORS.md",
                self.project.repo_root / "CHANGELOG.md",
                self.project.repo_root / "CONTRIBUTING.md",
                self.project.repo_root / "SECURITY.md",
                self.project.repo_root / "NOTICE.md",
                self.project.repo_root / ".github" / "CODEOWNERS",
                self.project.repo_root / ".github" / "PULL_REQUEST_TEMPLATE.md",
                *documentation_files,
            )
            if path.is_file()
        )
        for source in (*supporting_files, *source_files):
            _, record = self._snapshot(
                source,
                run_paths,
                role=FileRole.SOURCE,
                logical_path=f"repository/{_logical_source_path(source, self.project.repo_root)}",
                destination_root=run_paths.source,
            )
            records.append(record)

        effective_paths = self._write_effective_configuration(
            run_paths,
            source_bundle,
            path_mapping,
            performance_budget=performance_budget if performance_budget.is_file() else None,
        )
        records.extend(
            self._record_local(path, run_paths, FileRole.CONFIGURATION) for path in effective_paths
        )
        effective_contract = run_paths.effective / "config" / "contracts" / "contract.toml"
        effective_project = load_project_configuration(
            self.project.repo_root,
            contract_path=effective_contract,
        )
        effective_builder = MonthlyWorkflowBuilder(
            effective_project,
            self.period,
            log_level=self.log_level,
        )
        configuration_records = tuple(
            record
            for record in records
            if record.role == FileRole.CONFIGURATION
            and record.logical_path.startswith("repository/")
        )
        effective_records = tuple(
            record
            for record in records
            if record.role == FileRole.CONFIGURATION
            and record.logical_path.startswith("inputs/effective/")
        )
        return PreparedRunWorkspace(
            run_paths=run_paths,
            source_project=self.project,
            effective_project=effective_project,
            source_builder=source_builder,
            effective_builder=effective_builder,
            file_records=tuple(records),
            configuration_set_sha256=combined_file_set_hash(configuration_records),
            effective_configuration_set_sha256=combined_file_set_hash(effective_records),
            template_sha256=sha256_file(path_mapping[source_builder.paths.ma_template.resolve()]),
        )

    def _snapshot(
        self,
        source: Path,
        run_paths: RunPaths,
        *,
        role: FileRole,
        logical_path: str,
        destination_root: Path | None = None,
    ) -> tuple[Path, RunFileRecord]:
        resolved = source.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"No existe insumo requerido: {resolved}")
        destination = (destination_root or run_paths.snapshots).joinpath(*Path(logical_path).parts)
        digest = sha256_file(resolved)
        stored_path: str | None
        if self.snapshot_mode == SnapshotMode.CONTENT_STORE:
            stored = self.store.ingest(resolved)
            self.store.materialize(stored, destination)
            stored_path = destination.relative_to(run_paths.run_dir).as_posix()
            effective_destination = destination
        else:
            stored_path = None
            effective_destination = resolved
        return effective_destination, RunFileRecord(
            role=role,
            logical_path=logical_path,
            stored_path=stored_path,
            source_path=resolved.as_posix(),
            size_bytes=resolved.stat().st_size,
            sha256=digest,
            snapshot_mode=self.snapshot_mode,
        )

    @staticmethod
    def _record_local(path: Path, run_paths: RunPaths, role: FileRole) -> RunFileRecord:
        relative = path.resolve().relative_to(run_paths.run_dir.resolve()).as_posix()
        return RunFileRecord(
            role=role,
            logical_path=relative,
            stored_path=relative,
            size_bytes=path.stat().st_size,
            sha256=sha256_file(path),
            snapshot_mode=SnapshotMode.CONTENT_STORE,
        )

    def _write_effective_configuration(
        self,
        run_paths: RunPaths,
        source_bundle: WorkflowConfigBundle,
        mapping: dict[Path, Path],
        *,
        performance_budget: Path | None,
    ) -> tuple[Path, ...]:
        config_root = run_paths.effective / "config"
        contracts = config_root / "contracts"
        calendar = config_root / "calendar"
        references = config_root / "references"
        tenders = config_root / "tenders"
        workflow = config_root / "workflow"
        performance = config_root / "performance"
        validation = config_root / "validation"
        for directory in (
            contracts,
            calendar,
            references,
            tenders,
            workflow,
            performance,
            validation,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        processed = run_paths.intermediate / "data" / "processed"
        staging = run_paths.intermediate / "data" / "staging"
        reports = run_paths.outputs / "reports"
        snapshots = run_paths.snapshots
        bundle_data: dict[str, dict[str, Any]] = {
            "calculation_methodology": source_bundle.calculation_methodology,
            "cmg_extract": source_bundle.cmg_extract,
            "dvc_extract_withdrawals": source_bundle.dvc_extract_withdrawals,
            "dvc_transform_withdrawals": source_bundle.dvc_transform_withdrawals,
            "dvc_purchase_point": source_bundle.dvc_purchase_point,
            "dvc_report": source_bundle.dvc_report,
        }
        workflow_paths: dict[str, Path] = {}
        written: list[Path] = []
        for key, source_data in bundle_data.items():
            payload = copy.deepcopy(source_data)
            paths = payload.get("paths")
            if isinstance(paths, dict):
                roots = {
                    "raw_dir": snapshots / "data" / "raw",
                    "processed_dir": processed,
                    "staging_dir": staging,
                    "reports_dir": reports,
                    "inputs_master_dir": snapshots / "inputs" / "master",
                    "inputs_monthly_dir": snapshots / "inputs" / "monthly",
                    "inputs_semester_dir": snapshots / "inputs" / "semester",
                    "inputs_annual_dir": snapshots / "inputs" / "annual",
                }
                for path_key, replacement in roots.items():
                    if path_key in paths:
                        paths[path_key] = _portable(replacement)
                if "template_ma_path" in paths:
                    source_template = self.project.repo_root.joinpath(
                        str(paths["template_ma_path"])
                    ).resolve()
                    paths["template_ma_path"] = _portable(mapping[source_template])
            destination = workflow / f"{key}.json"
            write_json_atomic(destination, payload)
            workflow_paths[key] = destination
            written.append(destination)

        calendar_path = calendar / "exceptions.toml"
        calendar_path.write_text(
            mapping[self.project.calendar_path.resolve()].read_text(encoding="utf-8"),
            encoding="utf-8",
            newline="\n",
        )
        written.append(calendar_path)

        cpi_path = references / "cpi.toml"
        cpi_source = self.project.repo_root.joinpath(self.project.cpi_dataset.path).resolve()
        cpi_text = _replace_toml_values(
            mapping[self.project.cpi_registry_path.resolve()].read_text(encoding="utf-8"),
            {self.project.cpi_dataset.path: _portable(mapping[cpi_source])},
        )
        cpi_path.write_text(cpi_text, encoding="utf-8", newline="\n")
        written.append(cpi_path)

        modulation_path = references / "modulation.toml"
        replacements = {
            dataset.path: _portable(
                mapping[self.project.repo_root.joinpath(dataset.path).resolve()]
            )
            for dataset in self.project.modulation_registry.datasets
        }
        modulation_path.write_text(
            _replace_toml_values(
                mapping[self.project.modulation_registry_path.resolve()].read_text(
                    encoding="utf-8"
                ),
                replacements,
            ),
            encoding="utf-8",
            newline="\n",
        )
        written.append(modulation_path)

        tender_path = tenders / "tender.toml"
        tender_path.write_text(
            mapping[self.project.tender_path.resolve()].read_text(encoding="utf-8"),
            encoding="utf-8",
            newline="\n",
        )
        written.append(tender_path)

        validation_path = validation / "default.toml"
        validation_path.write_text(
            mapping[self.project.validation_path.resolve()].read_text(encoding="utf-8"),
            encoding="utf-8",
            newline="\n",
        )
        written.append(validation_path)

        if performance_budget is not None:
            performance_path = performance / "budgets.toml"
            performance_path.write_text(
                mapping[performance_budget.resolve()].read_text(encoding="utf-8"),
                encoding="utf-8",
                newline="\n",
            )
            written.append(performance_path)

        contract_path = contracts / "contract.toml"
        contract_replacements = {
            self.project.contract.references.calendar_exceptions: _portable(calendar_path),
            self.project.contract.references.cpi_registry: _portable(cpi_path),
            self.project.contract.references.modulation_registry: _portable(modulation_path),
            self.project.contract.references.tender_specification: _portable(tender_path),
            self.project.contract.references.validation_policy: _portable(validation_path),
            **{
                source_value: _portable(workflow_paths[key])
                for key, source_value in self.project.contract.workflow.as_mapping().items()
            },
        }
        contract_path.write_text(
            _replace_toml_values(
                mapping[self.project.contract_path.resolve()].read_text(encoding="utf-8"),
                contract_replacements,
            ),
            encoding="utf-8",
            newline="\n",
        )
        written.append(contract_path)
        return tuple(written)


__all__ = [
    "PreparedRunWorkspace",
    "RunWorkspaceBuilder",
    "combined_file_set_hash",
]
