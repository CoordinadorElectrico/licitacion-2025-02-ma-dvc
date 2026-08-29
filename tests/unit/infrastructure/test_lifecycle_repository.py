"""Persistencia append-only de registros de lifecycle."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import ExecutionError
from licitacion_2025_02.domain.lifecycle import (
    EconomicValidationRecord,
    EconomicValidationStatus,
)
from licitacion_2025_02.infrastructure.lifecycle_repository import LifecycleRepository

_DIGEST = "a" * 64


def _record(record_id: str, fingerprint: str = _DIGEST) -> EconomicValidationRecord:
    return EconomicValidationRecord(
        record_id=record_id,
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        generated_at_utc="2026-08-28T12:00:00+00:00",
        operator="alvaro",
        run_manifest_sha256=_DIGEST,
        output_set_sha256=_DIGEST,
        verification_status="PASS",
        formal_report_id="formal-1",
        formal_report_sha256=_DIGEST,
        formal_status="PASS",
        status=EconomicValidationStatus.PASS,
        input_fingerprint_sha256=fingerprint,
    )


def test_repository_appends_and_never_overwrites(tmp_path: Path) -> None:
    repository = LifecycleRepository(tmp_path / "runs")
    record = _record("economic-1")

    path, digest = repository.append(
        contract_id=record.contract_id,
        period=record.period,
        run_id=record.run_id,
        kind="economic_validations",
        record_id=record.record_id,
        record=record,
    )

    assert path.is_file()
    assert len(digest) == 64
    assert repository.load(path, EconomicValidationRecord) == record
    with pytest.raises(ExecutionError, match="ya existe"):
        repository.append(
            contract_id=record.contract_id,
            period=record.period,
            run_id=record.run_id,
            kind="economic_validations",
            record_id=record.record_id,
            record=record,
        )


def test_repository_finds_latest_equivalent_fingerprint(tmp_path: Path) -> None:
    repository = LifecycleRepository(tmp_path / "runs")
    for record_id in ("economic-1", "economic-2"):
        record = _record(record_id)
        repository.append(
            contract_id=record.contract_id,
            period=record.period,
            run_id=record.run_id,
            kind="economic_validations",
            record_id=record.record_id,
            record=record,
        )

    match = repository.find_by_fingerprint(
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        kind="economic_validations",
        model_type=EconomicValidationRecord,
        fingerprint=_DIGEST,
    )

    assert match is not None
    assert match[1].record_id == "economic-2"
    assert (
        repository.verify_all(
            contract_id="licitacion_2025_02",
            period="202606",
            run_id="run-1",
        )
        == ()
    )
