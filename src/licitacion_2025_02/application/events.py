"""Eventos estructurados compartidos por adaptadores CLI y GUI."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from threading import Lock
from typing import Any
from uuid import uuid4


class EventKind(StrEnum):
    """Tipos estables de eventos emitidos por la fachada."""

    OPERATION_STARTED = "operation_started"
    STAGE_STARTED = "stage_started"
    STAGE_FINISHED = "stage_finished"
    PROGRESS = "progress"
    WARNING = "warning"
    INCIDENT = "incident"
    OPERATION_FINISHED = "operation_finished"


class EventSeverity(StrEnum):
    """Severidad semántica, independiente del color de cada presentación."""

    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class OperationEvent:
    """Evento inmutable y serializable de una operación de aplicación."""

    operation_id: str
    sequence: int
    occurred_at_utc: str
    operation: str
    kind: EventKind
    severity: EventSeverity
    message: str
    period: str | None = None
    run_id: str | None = None
    batch_id: str | None = None
    stage: str | None = None
    current: int | None = None
    total: int | None = None
    details: Mapping[str, Any] | None = None

    @property
    def progress(self) -> float | None:
        if self.current is None or self.total is None or self.total <= 0:
            return None
        return min(1.0, max(0.0, self.current / self.total))

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["kind"] = self.kind.value
        payload["severity"] = self.severity.value
        payload["progress"] = self.progress
        return payload


EventSink = Callable[[OperationEvent], None]


class EventPublisher:
    """Publica una secuencia ordenada y tolera operaciones sin consumidor."""

    def __init__(
        self,
        operation: str,
        sink: EventSink | None = None,
        *,
        operation_id: str | None = None,
    ) -> None:
        self.operation = operation
        self.operation_id = operation_id or f"operation-{uuid4().hex}"
        self.sink = sink
        self._sequence = 0
        self._lock = Lock()

    def emit(
        self,
        kind: EventKind,
        message: str,
        *,
        severity: EventSeverity = EventSeverity.INFO,
        period: str | None = None,
        run_id: str | None = None,
        batch_id: str | None = None,
        stage: str | None = None,
        current: int | None = None,
        total: int | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> OperationEvent:
        if current is not None and current < 0:
            raise ValueError("current no puede ser negativo.")
        if total is not None and total <= 0:
            raise ValueError("total debe ser positivo.")
        if current is not None and total is not None and current > total:
            raise ValueError("current no puede superar total.")
        with self._lock:
            self._sequence += 1
            sequence = self._sequence
        event = OperationEvent(
            operation_id=self.operation_id,
            sequence=sequence,
            occurred_at_utc=datetime.now(UTC).isoformat(timespec="microseconds"),
            operation=self.operation,
            kind=kind,
            severity=severity,
            message=message,
            period=period,
            run_id=run_id,
            batch_id=batch_id,
            stage=stage,
            current=current,
            total=total,
            details=details,
        )
        if self.sink is not None:
            self.sink(event)
        return event

    def started(
        self,
        message: str,
        *,
        period: str | None = None,
        run_id: str | None = None,
        batch_id: str | None = None,
    ) -> OperationEvent:
        return self.emit(
            EventKind.OPERATION_STARTED,
            message,
            period=period,
            run_id=run_id,
            batch_id=batch_id,
        )

    def finished(
        self,
        message: str,
        *,
        severity: EventSeverity = EventSeverity.SUCCESS,
        period: str | None = None,
        run_id: str | None = None,
        batch_id: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> OperationEvent:
        return self.emit(
            EventKind.OPERATION_FINISHED,
            message,
            severity=severity,
            period=period,
            run_id=run_id,
            batch_id=batch_id,
            details=details,
        )

    def failed(
        self,
        message: str,
        *,
        period: str | None = None,
        run_id: str | None = None,
        batch_id: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> OperationEvent:
        return self.emit(
            EventKind.INCIDENT,
            message,
            severity=EventSeverity.ERROR,
            period=period,
            run_id=run_id,
            batch_id=batch_id,
            details=details,
        )


class EventCollector:
    """Sink de referencia para tests, automatización y la futura GUI."""

    def __init__(self) -> None:
        self.events: list[OperationEvent] = []

    def __call__(self, event: OperationEvent) -> None:
        self.events.append(event)


__all__ = [
    "EventCollector",
    "EventKind",
    "EventPublisher",
    "EventSeverity",
    "EventSink",
    "OperationEvent",
]
