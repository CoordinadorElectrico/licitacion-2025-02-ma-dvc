"""Pruebas de los eventos estructurados compartidos por CLI y GUI."""

from __future__ import annotations

import pytest

from licitacion_2025_02.application.events import (
    EventCollector,
    EventKind,
    EventPublisher,
    EventSeverity,
)


def test_event_publisher_orders_serializes_and_collects_events() -> None:
    collector = EventCollector()
    publisher = EventPublisher("workflow.run", collector, operation_id="operation-test")

    started = publisher.started("Inicio", period="202606")
    progress = publisher.emit(
        EventKind.PROGRESS,
        "Procesando",
        current=1,
        total=4,
        details={"rows": 10},
    )
    finished = publisher.finished("Terminado")

    assert [event.sequence for event in collector.events] == [1, 2, 3]
    assert started.operation_id == "operation-test"
    assert progress.progress == 0.25
    assert progress.to_dict()["kind"] == "progress"
    assert progress.to_dict()["severity"] == "info"
    assert progress.to_dict()["details"] == {"rows": 10}
    assert finished.kind is EventKind.OPERATION_FINISHED
    assert finished.severity is EventSeverity.SUCCESS


def test_event_publisher_validates_progress_and_emits_incident() -> None:
    publisher = EventPublisher("workflow.run")

    for current, total in ((-1, 1), (1, 0), (2, 1)):
        with pytest.raises(ValueError):
            publisher.emit(EventKind.PROGRESS, "inválido", current=current, total=total)

    incident = publisher.failed("No se pudo ejecutar", details={"code": "RUN-001"})
    assert incident.kind is EventKind.INCIDENT
    assert incident.severity is EventSeverity.ERROR
    assert incident.details == {"code": "RUN-001"}
