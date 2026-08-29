"""Pruebas de los contratos de batches y aliases."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from licitacion_2025_02.domain.batches import (
    BatchManifest,
    BatchPeriodRecord,
    BatchPeriodStatus,
    BatchStatus,
    RunAliasIndex,
)


def _manifest() -> BatchManifest:
    return BatchManifest(
        batch_id="batch-202601-202603-abc",
        contract_id="licitacion_2025_02",
        start_period="202601",
        end_period="202603",
        created_at_utc="2026-08-29T12:00:00+00:00",
        updated_at_utc="2026-08-29T12:00:00+00:00",
        status=BatchStatus.PLANNED,
        revision=0,
        application_version="0.4.10",
        git_commit="a" * 40,
        periods=tuple(BatchPeriodRecord(period=value) for value in ("202601", "202602", "202603")),
    )


def test_batch_requires_consecutive_ordered_periods() -> None:
    payload = _manifest().model_dump(mode="python")
    payload["periods"] = (
        BatchPeriodRecord(period="202601"),
        BatchPeriodRecord(period="202603"),
    )

    with pytest.raises(ValidationError, match="rango completo"):
        BatchManifest.model_validate(payload)


def test_completed_batch_requires_completed_checkpoints_and_seal() -> None:
    completed = tuple(
        BatchPeriodRecord(
            period=value,
            status=BatchPeriodStatus.COMPLETED,
            attempts=1,
            run_id=f"run-{value}",
            started_at_utc="2026-08-29T12:00:00+00:00",
            finished_at_utc="2026-08-29T12:01:00+00:00",
            next_action="finalize",
        )
        for value in ("202601", "202602", "202603")
    )
    manifest = _manifest().model_copy(
        update={
            "status": BatchStatus.COMPLETED,
            "sealed": True,
            "periods": completed,
        }
    )

    assert manifest.record_for("2026-02").run_id == "run-202602"


def test_alias_index_is_explicit_and_portable() -> None:
    index = RunAliasIndex(
        contract_id="licitacion_2025_02",
        period="202606",
        updated_at_utc="2026-08-29T12:00:00+00:00",
        latest="run-3",
        current="run-2",
        published="run-1",
    )

    assert index.model_dump(mode="json") == {
        "schema_version": "1.0.0",
        "contract_id": "licitacion_2025_02",
        "period": "202606",
        "updated_at_utc": "2026-08-29T12:00:00+00:00",
        "latest": "run-3",
        "current": "run-2",
        "published": "run-1",
    }
