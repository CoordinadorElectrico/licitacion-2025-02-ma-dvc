"""Exportación verificable v0.3 desde una corrida sellada."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from licitacion_2025_02.application import run_legacy_export as export_module
from licitacion_2025_02.application.legacy_export import (
    ExportedArtifact,
    LegacyExportReport,
    LegacyExportSources,
)
from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.application.run_legacy_export import (
    export_run_v03,
    verify_legacy_export,
)
from licitacion_2025_02.domain.runs import RunManifest
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.run_repository import RunRepository

pytestmark = [pytest.mark.artifact, pytest.mark.run]


def _project(root: Path) -> ProjectConfiguration:
    return cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=root,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )


def _dummy_sources(root: Path) -> LegacyExportSources:
    return LegacyExportSources(
        ma_z2=root / "source_0.csv",
        ma_z3=root / "source_1.csv",
        assigned_z2=root / "source_2.csv",
        assigned_z3=root / "source_3.csv",
        purchase_z2=root / "source_4.csv",
        purchase_z3=root / "source_5.csv",
        dvc_interval=root / "source_6.csv",
        dvc_hour=root / "source_7.csv",
    )


def test_export_run_v03_is_immutable_and_verifiable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _project(tmp_path)
    repository = RunRepository(tmp_path, tmp_path / "runs")
    run_id = "202606-20260808T120000Z-abcdef123456"
    run_paths = repository.create("licitacion_2025_02", "202606", run_id)
    run_paths.manifest.write_text("{}\n", encoding="utf-8", newline="\n")
    validation_report = run_paths.validation / "validation_report.json"
    validation_report.parent.mkdir(parents=True, exist_ok=True)
    validation_report.write_text('{"status":"PASS"}\n', encoding="utf-8", newline="\n")

    manifest = cast(
        RunManifest,
        SimpleNamespace(
            contract_id="licitacion_2025_02",
            period="202606",
            run_id=run_id,
        ),
    )

    def fake_load_manifest(self: RunRepository, run_dir: Path) -> RunManifest:
        del self, run_dir
        return manifest

    def fake_export(
        sources: LegacyExportSources,
        period: object,
        destination_root: Path,
        *,
        delimiter: str = ";",
    ) -> LegacyExportReport:
        del period, delimiter
        destination_root.mkdir(parents=True)
        artifacts: list[ExportedArtifact] = []
        for index, source in enumerate(
            (
                sources.ma_z2,
                sources.ma_z3,
                sources.assigned_z2,
                sources.assigned_z3,
                sources.purchase_z2,
                sources.purchase_z3,
                sources.dvc_interval,
                sources.dvc_hour,
            )
        ):
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text("schema_version;artifact_type\n", encoding="utf-8", newline="\n")
            output = destination_root / f"artifact_{index}.csv"
            output.write_text("field\nvalue\n", encoding="utf-8-sig", newline="\n")
            artifacts.append(
                ExportedArtifact(
                    artifact=f"artifact_{index}",
                    source=source.as_posix(),
                    output=output.as_posix(),
                    rows=1,
                    source_sha256=sha256_file(source),
                    output_sha256=sha256_file(output),
                    source_schema="source@2.0.0",
                )
            )
        return LegacyExportReport(
            period="2026-06",
            schema="v0.3",
            output_dir=destination_root.as_posix(),
            artifacts=tuple(artifacts),
        )

    monkeypatch.setattr(RunRepository, "load_manifest", fake_load_manifest)
    monkeypatch.setattr(
        export_module,
        "validate_sealed_run",
        lambda *args, **kwargs: SimpleNamespace(passed=True, errors=()),
    )
    monkeypatch.setattr(
        export_module,
        "sources_from_run",
        lambda *args, **kwargs: _dummy_sources(run_paths.outputs),
    )
    monkeypatch.setattr(export_module, "export_v03_from_sources", fake_export)

    result = export_run_v03(
        project,
        "2026-06",
        run_id,
        runs_root=repository.runs_root,
    )

    destination = Path(result.destination)
    assert result.passed
    assert result.manifest.recalculates_economic_results is False
    assert result.manifest.validation_status == "PASS"
    assert len(result.manifest.artifacts) == 8
    assert len(result.manifest.output_set_sha256) == 64
    assert result.verification.passed
    assert (destination / "export_manifest.json").is_file()
    assert (destination / "export_manifest.sha256").is_file()

    with pytest.raises(FileExistsError, match="inmutable"):
        export_run_v03(
            project,
            "202606",
            run_id,
            runs_root=repository.runs_root,
        )

    first = destination / result.manifest.artifacts[0].output_path
    first.write_text("tampered\n", encoding="utf-8", newline="\n")
    assert not verify_legacy_export(destination).passed
