"""Seguimiento incremental de etapas por artefactos de la corrida."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.presentation.gui.progress_monitor import (
    RunProgressMonitor,
)

pytestmark = pytest.mark.gui


def test_monitor_emits_pending_running_and_pass_as_artifacts_appear(
    tmp_path: Path,
) -> None:
    monitor = RunProgressMonitor(
        workspace_root=tmp_path,
        contract_id="licitacion_2025_02",
        period="2026-07",
    )
    planned = monitor.planned_events()
    assert planned
    deferred = next(item for item in planned if item["stage"] == "controles")
    assert deferred["details"]["status"] == "DEFERRED"

    run_dir = tmp_path / "runs" / "licitacion_2025_02" / "202607" / "run-1"
    manifest = (
        run_dir
        / "intermediate"
        / "data"
        / "processed"
        / "202607"
        / "ma"
        / "mai_15min"
        / "mai_15min__202607__manifest.json"
    )
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}", encoding="utf-8")
    monitor.run_dir = run_dir

    events: list[dict[str, object]] = []
    monitor._poll_stages(events.append)

    assert any(event["kind"] == "stage_finished" and event["stage"] == "ma" for event in events)
    assert any(event["kind"] == "stage_started" for event in events)


def test_monitor_discovers_new_run_and_streams_log_once(
    tmp_path: Path,
) -> None:
    old = tmp_path / "runs" / "licitacion_2025_02" / "202607" / "old-run"
    old.mkdir(parents=True)
    monitor = RunProgressMonitor(
        workspace_root=tmp_path,
        contract_id="licitacion_2025_02",
        period="202607",
        existing_run_ids={"old-run"},
    )
    new = old.parent / "new-run"
    log = new / "logs" / "workflow.log"
    log.parent.mkdir(parents=True)
    log.write_text("primera línea\nsegunda línea\n", encoding="utf-8")

    events: list[dict[str, object]] = []
    monitor._discover_run()
    assert monitor.run_dir == new
    monitor._poll_logs(events.append)
    assert [event["message"] for event in events] == [
        "primera línea",
        "segunda línea",
    ]

    monitor._poll_logs(events.append)
    assert len(events) == 2

    with log.open("a", encoding="utf-8") as stream:
        stream.write("tercera línea\n")
    monitor._poll_logs(events.append)
    assert events[-1]["message"] == "tercera línea"


def test_monitor_reports_invalid_utf8_without_replacement(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "licitacion_2025_02" / "202607" / "run-invalid"
    log = run_dir / "logs" / "workflow.log"
    log.parent.mkdir(parents=True)
    log.write_bytes(b"linea valida\n\xfflinea invalida\n")

    monitor = RunProgressMonitor(
        workspace_root=tmp_path,
        contract_id="licitacion_2025_02",
        period="202607",
    )
    monitor.run_dir = run_dir

    events: list[dict[str, object]] = []
    monitor._poll_logs(events.append)

    incident = next(event for event in events if event["kind"] == "incident")
    assert incident["severity"] == "WARNING"
    assert incident["code"] == "GUI_LOG_INVALID_UTF8"
    assert "\ufffd" not in str(events)

    event_count = len(events)
    monitor._poll_logs(events.append)
    assert len(events) == event_count


def test_existing_run_is_not_selected_as_new(tmp_path: Path) -> None:
    existing = tmp_path / "runs" / "licitacion_2025_02" / "202607" / "existing-run"
    existing.mkdir(parents=True)
    monitor = RunProgressMonitor(
        workspace_root=tmp_path,
        contract_id="licitacion_2025_02",
        period="202607",
        existing_run_ids={"existing-run"},
    )
    monitor._discover_run()
    assert monitor.run_dir is None
