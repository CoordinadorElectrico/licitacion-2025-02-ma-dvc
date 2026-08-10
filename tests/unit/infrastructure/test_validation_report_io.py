"""Persistencia portable de informes formales."""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook

from licitacion_2025_02.domain.validation import (
    ValidationCategory,
    ValidationCheck,
    ValidationDecision,
    ValidationReport,
    ValidationStatus,
    summarize_checks,
)
from licitacion_2025_02.infrastructure.validation_report_io import write_validation_report

_DIGEST = "a" * 64


def test_report_writes_json_csv_xlsx_with_relative_paths(tmp_path: Path) -> None:
    check = ValidationCheck(
        check_id="inputs.example",
        category=ValidationCategory.INPUTS,
        status=ValidationStatus.PASS,
        title="Ejemplo",
        message="OK",
        source_files=("inputs/example.csv",),
    )
    report = ValidationReport(
        report_id="validation-202606-run1",
        contract_id="licitacion_2025_02",
        tender_id="licitacion_2025_02",
        period="202606",
        run_id="run1",
        generated_at_utc="2026-08-08T00:00:00+00:00",
        status=ValidationStatus.PASS,
        policy_id="test",
        policy_sha256=_DIGEST,
        artifact_set_sha256=_DIGEST,
        duration_seconds=1.0,
        rows_scanned=10,
        rows_per_second=10.0,
        checks=(check,),
        summary=summarize_checks([check]),
        decision=ValidationDecision(
            preseal_eligible=True,
            formal_status_accepted=True,
            performance_gate_passed=True,
            clean_run=True,
            postseal_verification_status="PASS",
            publishable=True,
        ),
    )
    output_dir = tmp_path / "run" / "validation"
    final = write_validation_report(report, output_dir, portable_root=tmp_path / "run")
    assert final.output_files == {
        "json": "validation/validation_report.json",
        "csv": "validation/validation_report.csv",
        "xlsx": "validation/validation_report.xlsx",
    }
    payload = json.loads((output_dir / "validation_report.json").read_text(encoding="utf-8"))
    assert payload["report_id"] == report.report_id
    assert not any(":" in value for value in payload["output_files"].values())
    workbook = load_workbook(output_dir / "validation_report.xlsx", read_only=True)
    assert workbook.sheetnames == ["Resumen", "Controles"]
