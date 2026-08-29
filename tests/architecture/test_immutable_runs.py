"""Invariantes arquitectónicos de corridas inmutables y publicación."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from licitacion_2025_02.domain.batches import BatchManifest, RangePackageManifest, RunAliasIndex
from licitacion_2025_02.domain.lifecycle import (
    EconomicValidationRecord,
    PackageRecord,
    PerformanceAssessmentRecord,
    PublicationEligibilityDecision,
    RunManifestV2,
)
from licitacion_2025_02.domain.runs import PublicationRecord, RunManifest, VerificationReport

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]


def test_run_schemas_are_versioned_and_synchronized() -> None:
    schema_dir = ROOT / "config" / "schemas" / "runs"
    paths = sorted(schema_dir.glob("*.schema.json"))

    assert [path.name for path in paths] == [
        "batch_manifest_v1.schema.json",
        "economic_validation_record_v1.schema.json",
        "official_package_manifest_v1.schema.json",
        "package_record_v1.schema.json",
        "performance_assessment_record_v1.schema.json",
        "publication_eligibility_decision_v1.schema.json",
        "publication_manifest_v1.schema.json",
        "range_package_manifest_v1.schema.json",
        "run_alias_index_v1.schema.json",
        "run_manifest_v1.schema.json",
        "run_manifest_v2.schema.json",
        "verification_report_v1.schema.json",
    ]
    titles = {json.loads(path.read_text(encoding="utf-8"))["title"] for path in paths}
    assert titles == {
        "batch_manifest@1.0.0",
        "economic_validation_record@1.0.0",
        "official_package_manifest@1.0.0",
        "package_record@1.0.0",
        "performance_assessment_record@1.0.0",
        "publication_eligibility_decision@1.0.0",
        "publication_manifest@1.0.0",
        "range_package_manifest@1.0.0",
        "run_alias_index@1.0.0",
        "run_manifest@1.0.0",
        "run_manifest@2.0.0",
        "verification_report@1.0.0",
    }


def test_runtime_models_reject_unknown_fields() -> None:
    for model in (
        RunManifest,
        RunManifestV2,
        BatchManifest,
        RunAliasIndex,
        RangePackageManifest,
        EconomicValidationRecord,
        PerformanceAssessmentRecord,
        PublicationEligibilityDecision,
        PublicationRecord,
        PackageRecord,
        VerificationReport,
    ):
        assert model.model_config["extra"] == "forbid"
        assert model.model_config["frozen"] is True


def test_runs_are_ignored_and_in_place_mode_is_explicitly_transitional() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    cli = (ROOT / "src" / "licitacion_2025_02" / "cli.py").read_text(encoding="utf-8")
    facade = (ROOT / "src" / "licitacion_2025_02" / "application" / "app_facade.py").read_text(
        encoding="utf-8"
    )

    assert "runs/" in gitignore
    assert '"--in-place"' in cli
    assert "AppFacade" in cli
    assert "ImmutableRunService" in facade
    assert "Modo transitorio que escribe en data/ y reports/" in cli


def test_publication_does_not_mutate_sealed_run_manifest() -> None:
    publication = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "publication.py"
    ).read_text(encoding="utf-8")

    assert "repository.publish(run_dir, record" in publication
    assert "write_json_atomic(run_dir" not in publication


def test_lifecycle_records_live_outside_sealed_run_tree() -> None:
    repository = (
        ROOT / "src" / "licitacion_2025_02" / "infrastructure" / "lifecycle_repository.py"
    ).read_text(encoding="utf-8")

    assert 'self.root = self.runs_root / "_lifecycle"' in repository
    assert "write_json_atomic(destination" in repository
    assert "El registro lifecycle ya existe" in repository
