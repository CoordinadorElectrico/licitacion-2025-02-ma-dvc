"""Seguimiento incremental de una corrida mediante artefactos inmutables en disco."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

EventSink = Callable[[Mapping[str, Any]], None]

_STAGE_DEFINITIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("preflight", "Preflight", ("inputs/effective/run_inputs.json",)),
    (
        "ma",
        "MA quinceminutal",
        ("intermediate/data/processed/*/ma/mai_15min/*__manifest.json",),
    ),
    (
        "retiros",
        "Retiros regulados",
        ("intermediate/data/processed/*/dvc/retiros/*__manifest.json",),
    ),
    (
        "asignacion_dx",
        "Asignación DX",
        ("intermediate/data/processed/*/dvc/asignacion/*__manifest.json",),
    ),
    (
        "retiros_asignados",
        "Retiros asignados",
        (
            "intermediate/data/processed/*/dvc/retiros_asignados_15min/"
            "retiros_asignados_15min__*__manifest.json",
        ),
    ),
    (
        "fr",
        "Factores de referenciación",
        ("intermediate/data/staging/*/dvc/reference/fr_normalizados__*__manifest.json",),
    ),
    (
        "perdidas",
        "Pérdidas mensuales",
        ("intermediate/data/staging/*/dvc/reference/factores_perdidas__*__manifest.json",),
    ),
    (
        "energia_punto_compra",
        "Energía en punto de compra",
        (
            "intermediate/data/processed/*/dvc/**/*punto_compra*__manifest.json",
            "intermediate/data/processed/*/dvc/**/*energia*compra*__manifest.json",
        ),
    ),
    (
        "modulacion",
        "Modulación contractual integrada en DVC",
        ("outputs/reports/dvc/*/dvc_resumen__*.json",),
    ),
    (
        "dvc",
        "Valorización DVC",
        ("outputs/reports/dvc/*/dvc_resumen__*.json",),
    ),
    (
        "controles",
        "Validación y elegibilidad posteriores al sellado",
        (),
    ),
    (
        "reportes",
        "Reportes técnicos",
        ("outputs/reports/dvc/*/*.xlsx",),
    ),
)


class RunProgressMonitor:
    """Observa un run nuevo y emite cambios cuando aparecen sus entregables."""

    def __init__(
        self,
        *,
        workspace_root: Path,
        contract_id: str,
        period: str,
        existing_run_ids: set[str] | None = None,
        interval_seconds: float = 0.35,
    ) -> None:
        self.workspace_root = workspace_root
        self.contract_id = contract_id
        self.period = period.replace("-", "")
        self.existing_run_ids = existing_run_ids or set()
        self.interval_seconds = interval_seconds
        self._reported_pass: set[str] = set()
        self._reported_running = ""
        self._log_offsets: dict[Path, int] = {}
        self.run_dir: Path | None = None

    @property
    def catalog_root(self) -> Path:
        return self.workspace_root / "runs" / self.contract_id / self.period

    def planned_events(self) -> tuple[dict[str, Any], ...]:
        total = len(_STAGE_DEFINITIONS)
        return tuple(
            {
                "kind": "stage_pending",
                "stage": key,
                "message": detail,
                "current": index,
                "total": total,
                "progress": 0.0,
                "details": {
                    "title": label,
                    "status": "DEFERRED" if key == "controles" else "PENDING",
                },
            }
            for index, (key, label, _patterns) in enumerate(
                _STAGE_DEFINITIONS,
                start=1,
            )
            for detail in (
                (
                    "Se ejecuta durante la finalización de la corrida sellada."
                    if key == "controles"
                    else "Pendiente de ejecución."
                ),
            )
        )

    async def watch(
        self,
        emit: EventSink,
        stop: asyncio.Event,
    ) -> None:
        while not stop.is_set():
            self._discover_run()
            if self.run_dir is not None:
                self._poll_stages(emit)
                self._poll_logs(emit)
            try:
                await asyncio.wait_for(
                    stop.wait(),
                    timeout=self.interval_seconds,
                )
            except TimeoutError:
                continue
        self._discover_run()
        if self.run_dir is not None:
            self._poll_stages(emit)
            self._poll_logs(emit)

    def _discover_run(self) -> None:
        if self.run_dir is not None or not self.catalog_root.is_dir():
            return
        candidates = [
            path
            for path in self.catalog_root.iterdir()
            if path.is_dir()
            and not path.name.startswith(".")
            and path.name not in self.existing_run_ids
        ]
        if candidates:
            self.run_dir = max(candidates, key=lambda path: path.stat().st_mtime)

    def _poll_stages(self, emit: EventSink) -> None:
        run_dir = self.run_dir
        if run_dir is None:
            return
        completed: list[str] = []
        for key, _label, patterns in _STAGE_DEFINITIONS:
            if key == "controles":
                continue
            if any(next(run_dir.glob(pattern), None) is not None for pattern in patterns):
                completed.append(key)

        for key in completed:
            if key in self._reported_pass:
                continue
            index = _stage_index(key)
            label = _stage_label(key)
            emit(
                {
                    "kind": "stage_finished",
                    "stage": key,
                    "message": f"{label}: completada.",
                    "current": index,
                    "total": len(_STAGE_DEFINITIONS),
                    "progress": index / len(_STAGE_DEFINITIONS),
                    "details": {"title": label, "status": "PASS"},
                }
            )
            self._reported_pass.add(key)

        next_key = next(
            (
                key
                for key, _label, _patterns in _STAGE_DEFINITIONS
                if key not in self._reported_pass and key != "controles"
            ),
            "",
        )
        if next_key and next_key != self._reported_running:
            index = _stage_index(next_key)
            label = _stage_label(next_key)
            emit(
                {
                    "kind": "stage_started",
                    "stage": next_key,
                    "message": f"{_clock()} · {label}: en ejecución.",
                    "current": index,
                    "total": len(_STAGE_DEFINITIONS),
                    "progress": max(0.02, (index - 1) / len(_STAGE_DEFINITIONS)),
                    "details": {"title": label},
                }
            )
            self._reported_running = next_key

    def _poll_logs(self, emit: EventSink) -> None:
        run_dir = self.run_dir
        if run_dir is None:
            return
        logs_root = run_dir / "logs"
        if not logs_root.is_dir():
            return
        for path in sorted(logs_root.rglob("*.log")):
            try:
                size = path.stat().st_size
                offset = self._log_offsets.get(path, 0)
                if size < offset:
                    offset = 0
                if size == offset:
                    continue
                with path.open(
                    "r",
                    encoding="utf-8",
                ) as stream:
                    stream.seek(offset)
                    lines = stream.readlines()
                    self._log_offsets[path] = stream.tell()
            except UnicodeDecodeError as exc:
                # Política productiva: jamás sustituir bytes inválidos por "�".
                # El bloque ilegible se descarta de forma explícita y queda una
                # incidencia accionable para corregir el productor del log.
                self._log_offsets[path] = size
                emit(
                    {
                        "kind": "incident",
                        "severity": "WARNING",
                        "code": "GUI_LOG_INVALID_UTF8",
                        "message": (f"{path.name}: el log contiene bytes no válidos en UTF-8."),
                        "action": (
                            "Corrija la codificación del proceso productor; "
                            "los logs deben emitirse en UTF-8."
                        ),
                        "details": {
                            "source": path.name,
                            "start": exc.start,
                            "end": exc.end,
                            "reason": exc.reason,
                        },
                    }
                )
                continue
            except OSError:
                continue
            for raw_line in lines[-80:]:
                line = raw_line.strip()
                if line:
                    emit(
                        {
                            "kind": "log",
                            "message": line,
                            "details": {
                                "source": path.name,
                            },
                        }
                    )


def existing_run_ids(
    workspace_root: Path,
    contract_id: str,
    period: str,
) -> set[str]:
    root = workspace_root / "runs" / contract_id / period.replace("-", "")
    if not root.is_dir():
        return set()
    return {path.name for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")}


def _stage_index(key: str) -> int:
    for index, (candidate, _label, _patterns) in enumerate(
        _STAGE_DEFINITIONS,
        start=1,
    ):
        if candidate == key:
            return index
    return 1


def _stage_label(key: str) -> str:
    for candidate, label, _patterns in _STAGE_DEFINITIONS:
        if candidate == key:
            return label
    return key.replace("_", " ").title()


def _clock() -> str:
    return datetime.now().strftime("%H:%M:%S")


__all__ = ["RunProgressMonitor", "existing_run_ids"]
