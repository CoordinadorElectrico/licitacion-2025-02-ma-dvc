"""Pruebas de ejecución secuencial y reanudación de batches."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.application.range_service import RangeExecutionService
from licitacion_2025_02.domain.batches import BatchStatus
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.runs import SnapshotMode


def _project(tmp_path: Path) -> ProjectConfiguration:
    return cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=tmp_path,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )


def _success(period: str) -> Any:
    return SimpleNamespace(
        manifest=SimpleNamespace(run_id=f"run-{period}", complete=True),
        verification=SimpleNamespace(passed=True, status="PASS"),
    )


def test_range_stops_on_failure_and_resume_skips_completed_months(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = RangeExecutionService(_project(tmp_path), runs_root=tmp_path / "runs")
    first_calls: list[str] = []

    def first_execute(period: Any, **kwargs: Any) -> Any:
        del kwargs
        first_calls.append(period.yyyymm)
        if period.yyyymm == "202603":
            raise RuntimeError("fallo inyectado")
        return _success(period.yyyymm)

    monkeypatch.setattr(service, "_execute_period", first_execute)
    monkeypatch.setattr(service.catalog, "refresh_aliases", lambda period: None)

    first = service.execute("202601", "202604")

    assert first.status == BatchStatus.PARTIAL.value
    assert first.completed_periods == ("202601", "202602")
    assert first.failed_periods == ("202603",)
    assert first.pending_periods == ("202604",)
    assert first_calls == ["202601", "202602", "202603"]

    second_calls: list[str] = []
    reused: list[str] = []

    def second_execute(period: Any, **kwargs: Any) -> Any:
        del kwargs
        second_calls.append(period.yyyymm)
        return _success(period.yyyymm)

    monkeypatch.setattr(service, "_execute_period", second_execute)
    monkeypatch.setattr(
        service,
        "_assert_completed_checkpoint",
        lambda manifest, checkpoint: reused.append(checkpoint.period),
    )

    second = service.execute(
        "202601",
        "202604",
        resume=True,
        batch_id=first.batch_id,
        snapshot_mode=SnapshotMode.CONTENT_STORE,
    )

    assert second.passed
    assert second.completed_periods == ("202601", "202602", "202603", "202604")
    assert reused == ["202601", "202602"]
    assert second_calls == ["202603", "202604"]


def test_range_rejects_batch_without_resume(tmp_path: Path) -> None:
    service = RangeExecutionService(_project(tmp_path), runs_root=tmp_path / "runs")

    with pytest.raises(ValueError, match="--batch"):
        service.execute("202601", "202601", batch_id="batch-explicit")


def test_alias_refresh_failure_does_not_invalidate_completed_month(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = RangeExecutionService(_project(tmp_path), runs_root=tmp_path / "runs")
    events: list[tuple[str, str, str]] = []

    monkeypatch.setattr(
        service, "_execute_period", lambda period, **kwargs: _success(period.yyyymm)
    )

    def fail_alias(period: Any) -> None:
        del period
        raise OSError("índice temporalmente no escribible")

    monkeypatch.setattr(service.catalog, "refresh_aliases", fail_alias)

    result = service.execute(
        "202601",
        "202601",
        progress_callback=lambda period, status, detail: events.append((period, status, detail)),
    )

    assert result.passed
    assert result.completed_periods == ("202601",)
    assert any(status == "WARNING" for _, status, _ in events)


def test_explicit_resume_batch_must_match_requested_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = RangeExecutionService(_project(tmp_path), runs_root=tmp_path / "runs")
    monkeypatch.setattr(
        service, "_execute_period", lambda period, **kwargs: _success(period.yyyymm)
    )
    monkeypatch.setattr(service.catalog, "refresh_aliases", lambda period: None)
    created = service.execute("202601", "202602")

    with pytest.raises(DataContractError, match="no corresponde al rango"):
        service.execute(
            "202601",
            "202603",
            resume=True,
            batch_id=created.batch_id,
        )
