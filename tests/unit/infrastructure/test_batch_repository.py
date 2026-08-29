"""Pruebas de persistencia de batches y aliases JSON."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.domain.batches import (
    BatchManifest,
    BatchPeriodRecord,
    BatchPeriodStatus,
    BatchStatus,
    RunAliasIndex,
)
from licitacion_2025_02.domain.errors import DataContractError, ExecutionError
from licitacion_2025_02.infrastructure.batch_repository import (
    BatchRepository,
    RunAliasRepository,
)


def _manifest() -> BatchManifest:
    return BatchManifest(
        batch_id="batch-202601-202602-abc",
        contract_id="licitacion_2025_02",
        start_period="202601",
        end_period="202602",
        created_at_utc="2026-08-29T12:00:00+00:00",
        updated_at_utc="2026-08-29T12:00:00+00:00",
        status=BatchStatus.PLANNED,
        revision=0,
        application_version="0.4.10",
        periods=(BatchPeriodRecord(period="202601"), BatchPeriodRecord(period="202602")),
    )


def test_batch_repository_applies_optimistic_revision_control(tmp_path: Path) -> None:
    repository = BatchRepository(tmp_path / "runs")
    original = _manifest()
    path = repository.create(original)
    updated = original.model_copy(
        update={
            "status": BatchStatus.RUNNING,
            "revision": 1,
            "updated_at_utc": "2026-08-29T12:00:01+00:00",
        }
    )

    repository.save(updated, expected_revision=0)

    assert repository.load(original.contract_id, original.batch_id) == updated
    assert path.is_file()
    with pytest.raises(ExecutionError, match="cambió durante"):
        repository.save(updated.model_copy(update={"revision": 2}), expected_revision=0)


def test_alias_repository_uses_json_not_symlinks(tmp_path: Path) -> None:
    repository = RunAliasRepository(tmp_path / "runs")
    index = RunAliasIndex(
        contract_id="licitacion_2025_02",
        period="202606",
        updated_at_utc="2026-08-29T12:00:00+00:00",
        latest="run-2",
        current="run-1",
        published="run-1",
    )

    path = repository.write(index)

    assert path.name == "aliases.json"
    assert path.is_file()
    assert not path.is_symlink()
    assert repository.load(index.contract_id, index.period) == index


def test_batch_repository_rejects_duplicates_missing_corruption_and_invalid_revision(
    tmp_path: Path,
) -> None:
    repository = BatchRepository(tmp_path / "runs")
    original = _manifest()
    path = repository.create(original)

    with pytest.raises(ExecutionError, match="ya existe"):
        repository.create(original)
    with pytest.raises(FileNotFoundError, match="No existe el batch"):
        repository.load(original.contract_id, "batch-missing")

    path.write_text("{", encoding="utf-8")
    with pytest.raises(DataContractError, match="Manifest de batch inválido"):
        repository.load(original.contract_id, original.batch_id)

    path.write_text(original.model_dump_json() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="incrementar exactamente en uno"):
        repository.save(
            original.model_copy(update={"revision": 2}),
            expected_revision=0,
        )


def test_batch_repository_sealed_idempotency_and_alias_validation(tmp_path: Path) -> None:
    repository = BatchRepository(tmp_path / "runs")
    completed_periods = tuple(
        item.model_copy(
            update={
                "status": BatchPeriodStatus.COMPLETED,
                "attempts": 1,
                "run_id": f"run-{item.period}",
                "started_at_utc": "2026-08-29T12:00:00+00:00",
                "finished_at_utc": "2026-08-29T12:00:01+00:00",
                "next_action": "completed",
            }
        )
        for item in _manifest().periods
    )
    sealed = _manifest().model_copy(
        update={
            "status": BatchStatus.COMPLETED,
            "sealed": True,
            "periods": completed_periods,
        }
    )
    destination = repository.create(sealed)

    assert repository.save(sealed, expected_revision=0) == destination
    with pytest.raises(ExecutionError, match="sellado no admite cambios"):
        repository.save(
            sealed.model_copy(update={"updated_at_utc": "changed"}),
            expected_revision=0,
        )

    empty_repository = BatchRepository(tmp_path / "other-runs")
    assert empty_repository.list(sealed.contract_id) == ()

    aliases = RunAliasRepository(tmp_path / "runs")
    assert aliases.load(sealed.contract_id, "202606") is None
    alias_path = aliases.path(sealed.contract_id, "202606")
    alias_path.parent.mkdir(parents=True, exist_ok=True)
    alias_path.write_text("{", encoding="utf-8")
    with pytest.raises(DataContractError, match="Índice de aliases inválido"):
        aliases.load(sealed.contract_id, "202606")

    with pytest.raises(ValueError, match="inseguro"):
        aliases.path("../escape", "202606")
