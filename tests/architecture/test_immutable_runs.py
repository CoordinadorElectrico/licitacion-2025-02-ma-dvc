"""Invariantes arquitectónicos de corridas inmutables y publicación."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from licitacion_2025_02.domain.runs import PublicationRecord, RunManifest, VerificationReport

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]


def test_run_schemas_are_versioned_and_synchronized() -> None:
    schema_dir = ROOT / "config" / "schemas" / "runs"
    paths = sorted(schema_dir.glob("*.schema.json"))

    assert [path.name for path in paths] == [
        "official_package_manifest_v1.schema.json",
        "publication_manifest_v1.schema.json",
        "run_manifest_v1.schema.json",
        "verification_report_v1.schema.json",
    ]
    titles = {json.loads(path.read_text(encoding="utf-8"))["title"] for path in paths}
    assert titles == {
        "official_package_manifest@1.0.0",
        "publication_manifest@1.0.0",
        "run_manifest@1.0.0",
        "verification_report@1.0.0",
    }


def test_runtime_models_reject_unknown_fields() -> None:
    assert RunManifest.model_config["extra"] == "forbid"
    assert PublicationRecord.model_config["extra"] == "forbid"
    assert VerificationReport.model_config["extra"] == "forbid"


def test_runs_are_ignored_and_in_place_mode_is_explicitly_transitional() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    cli = (ROOT / "src" / "licitacion_2025_02" / "cli.py").read_text(encoding="utf-8")

    assert "runs/" in gitignore
    assert '"--in-place"' in cli
    assert "ImmutableRunService" in cli
    assert "Modo transitorio que escribe en data/ y reports/" in cli


def test_publication_does_not_mutate_sealed_run_manifest() -> None:
    publication = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "publication.py"
    ).read_text(encoding="utf-8")

    assert "repository.publish(run_dir, record)" in publication
    assert "write_json_atomic(run_dir" not in publication
