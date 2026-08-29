"""Representación Rich de eventos estructurados de aplicación."""

from __future__ import annotations

from rich.console import Console

from ...application.events import EventKind, EventSeverity, OperationEvent


class RichEventSink:
    """Traduce eventos neutrales a progreso legible sin conocer casos de uso."""

    def __init__(self, console: Console) -> None:
        self.console = console

    def __call__(self, event: OperationEvent) -> None:
        if event.kind in {EventKind.STAGE_STARTED, EventKind.PROGRESS}:
            prefix = ""
            if event.current is not None and event.total is not None:
                prefix = f"[bold cyan][{event.current:02d}/{event.total:02d}][/bold cyan] "
            stage = f"[bold]{event.stage}[/bold] · " if event.stage else ""
            progress_state = ""
            if event.kind is EventKind.PROGRESS and event.period is not None:
                status = "" if event.details is None else str(event.details.get("status", ""))
                progress_state = f"{event.period} {status}".strip() + " · "
            self.console.print(f"{prefix}{stage}{progress_state}{event.message}")
            return
        if event.severity is EventSeverity.WARNING:
            self.console.print(f"[bold yellow]Advertencia:[/bold yellow] {event.message}")
        elif event.severity is EventSeverity.ERROR:
            self.console.print(f"[bold red]Error:[/bold red] {event.message}")
