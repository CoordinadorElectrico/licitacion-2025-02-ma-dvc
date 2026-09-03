"""Controlador asíncrono de presentación con exclusión de operaciones productivas."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from .data_preview import extract_rows
from .desktop_actions import extract_target_path, open_desktop_path
from .facade_bridge import FacadeBridge, GuiOperation
from .progress_monitor import RunProgressMonitor, existing_run_ids
from .routes import GuiRoute
from .state import (
    GuiState,
    IncidentSeverity,
    IncidentState,
    OperationPhase,
    apply_event,
)

Subscriber = Callable[[GuiState], None]


class OperationAlreadyRunning(RuntimeError):
    pass


class GuiController:
    def __init__(
        self,
        bridge: FacadeBridge,
        *,
        initial_state: GuiState | None = None,
    ) -> None:
        self.bridge = bridge
        self.state = initial_state or GuiState()
        self._subscribers: list[Subscriber] = []
        self._operation_lock = asyncio.Lock()
        self._cancel_requested = False
        self._monitor_active = False
        self._background_tasks: set[asyncio.Future[None]] = set()

    def subscribe(self, subscriber: Subscriber) -> Callable[[], None]:
        self._subscribers.append(subscriber)
        subscriber(self.state)

        def unsubscribe() -> None:
            if subscriber in self._subscribers:
                self._subscribers.remove(subscriber)

        return unsubscribe

    def navigate(self, route: GuiRoute) -> None:
        self._set(replace(self.state, route=route))
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if route in {
            GuiRoute.RUNS,
            GuiRoute.RESULTS,
            GuiRoute.DIAGNOSTICS,
            GuiRoute.ABOUT,
        }:
            task = loop.create_task(self._refresh_route_data(route))
            self._background_tasks.add(task)

            def finish(completed: asyncio.Future[None]) -> None:
                self._finish_background_task(completed, route)

            task.add_done_callback(finish)

    def _finish_background_task(
        self,
        task: asyncio.Future[None],
        route: GuiRoute,
    ) -> None:
        self._background_tasks.discard(task)
        if task.cancelled():
            return
        try:
            error = task.exception()
        except asyncio.CancelledError:
            return
        if error is None:
            return
        incident = IncidentState(
            code="GUI-REFRESH-001",
            severity=IncidentSeverity.ERROR,
            message=f"No fue posible actualizar {route.value}: {error}",
            stage="navigation.refresh",
            action="Revise Diagnóstico y vuelva a abrir la sección.",
        )
        updates: dict[str, Any] = {
            "incidents": (*self.state.incidents, incident)[-50:],
        }
        if not self.state.busy:
            updates.update(
                operation_phase=OperationPhase.WARNING,
                operation_message=incident.message,
            )
        self._set(replace(self.state, **updates))

    def set_page_width(self, width: int) -> None:
        self._set(replace(self.state, page_width=max(320, width)))

    def toggle_theme(self) -> None:
        self._set(replace(self.state, dark_mode=not self.state.dark_mode))

    def set_execution_fields(
        self,
        *,
        contract_id: str | None = None,
        period: str | None = None,
        end_period: str | None = None,
        force_recalculation: bool | None = None,
        resume_range: bool | None = None,
    ) -> None:
        next_contract = contract_id if contract_id is not None else self.state.contract_id
        next_period = period if period is not None else self.state.period
        next_end_period = end_period if end_period is not None else self.state.end_period
        context_changed = (
            next_contract != self.state.contract_id
            or next_period != self.state.period
            or next_end_period != self.state.end_period
        )
        self._set(
            replace(
                self.state,
                contract_id=next_contract,
                period=next_period,
                end_period=next_end_period,
                force_recalculation=(
                    force_recalculation
                    if force_recalculation is not None
                    else self.state.force_recalculation
                ),
                resume_range=(
                    resume_range if resume_range is not None else self.state.resume_range
                ),
                preflight={} if context_changed else self.state.preflight,
                next_action=("Ejecutar preflight" if context_changed else self.state.next_action),
            )
        )

    def select_run(self, run_id: str) -> None:
        self._set(replace(self.state, selected_run_id=run_id))

    def set_table_page(self, page: int) -> None:
        self._set(replace(self.state, table_page=max(0, page)))

    def set_filter(self, value: str) -> None:
        self._set(replace(self.state, filter_text=value, table_page=0))

    def request_cancel(self) -> None:
        if not self.state.busy:
            return
        self._cancel_requested = True
        self._set(
            replace(
                self.state,
                operation_phase=OperationPhase.CANCELLING,
                operation_message=(
                    "Cancelación solicitada; se detendrá en el siguiente punto seguro."
                ),
            )
        )

    async def initialize(self) -> None:
        if self.state.initialized:
            return
        await self.refresh_dashboard()
        self._set(replace(self.state, initialized=True))

    async def refresh_dashboard(self) -> None:
        about = await self._safe_invoke(GuiOperation.ABOUT, {})
        contracts = await self._safe_invoke(GuiOperation.CONTRACTS_LIST, {})
        runs = await self._safe_invoke(
            GuiOperation.RUNS_LIST,
            {"contract_id": self.state.contract_id},
        )
        run_items = _items(runs)
        preferred = _preferred_run(run_items)
        effective_period = _run_period(preferred) or self.state.period

        doctor = await self._safe_invoke(
            GuiOperation.DOCTOR,
            {
                "period": effective_period,
                "contract_id": self.state.contract_id,
            },
        )
        workspace = await self._safe_invoke(GuiOperation.WORKSPACE_SHOW, {"prepare": True})
        inputs = await self._safe_invoke(
            GuiOperation.INPUTS_LIST,
            {"period": effective_period},
        )
        selected_run_id = (
            str(preferred.get("run_id") or "") if preferred else self.state.selected_run_id
        )
        self._set(
            replace(
                self.state,
                period=effective_period,
                end_period=effective_period,
                application_info=about,
                contracts=_items(contracts),
                runs=run_items,
                selected_run_id=selected_run_id,
                selected_run=preferred or self.state.selected_run,
                results=preferred or self.state.results,
                diagnostics={
                    "doctor": doctor,
                    "workspace": workspace,
                },
                input_inventory=inputs,
                input_items=_items(inputs),
                next_action=_next_action(runs, doctor, inputs),
            )
        )

    async def refresh_inputs(self) -> Mapping[str, Any]:
        result = await self.perform(
            GuiOperation.INPUTS_LIST,
            {"period": self.state.period},
        )
        self.navigate(GuiRoute.INPUTS)
        return result

    async def perform(
        self,
        operation: GuiOperation,
        payload: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]:
        if self._operation_lock.locked():
            raise OperationAlreadyRunning("Ya existe una operación productiva en curso.")
        async with self._operation_lock:
            self._cancel_requested = False
            route = (
                GuiRoute.PROGRESS
                if operation
                in {
                    GuiOperation.RUN,
                    GuiOperation.RUN_RANGE,
                    GuiOperation.FINALIZE_RUN,
                    GuiOperation.FINALIZE_RANGE,
                    GuiOperation.PERFORMANCE_ASSESS,
                }
                else self.state.route
            )
            self._set(
                replace(
                    self.state,
                    route=route,
                    operation=operation.value,
                    operation_phase=OperationPhase.RUNNING,
                    operation_message=f"Ejecutando {operation.value}",
                    progress=0.02,
                    stages=(),
                    logs=(),
                    incidents=(),
                )
            )

            monitor: RunProgressMonitor | None = None
            monitor_stop = asyncio.Event()
            monitor_task: asyncio.Task[None] | None = None
            if operation is GuiOperation.RUN:
                workspace = _workspace_root(self.state)
                contract_id = str((payload or {}).get("contract_id") or self.state.contract_id)
                period = str((payload or {}).get("period") or self.state.period)
                monitor = RunProgressMonitor(
                    workspace_root=workspace,
                    contract_id=contract_id,
                    period=period,
                    existing_run_ids=existing_run_ids(
                        workspace,
                        contract_id,
                        period,
                    ),
                )
                for event in monitor.planned_events():
                    self._on_event(event)
                self._monitor_active = True
                monitor_task = asyncio.create_task(monitor.watch(self._on_event, monitor_stop))

            try:
                result = await self.bridge.invoke(
                    operation,
                    payload or {},
                    emit=self._on_facade_event,
                )
                if operation is GuiOperation.PLAN:
                    configuration = await self._safe_invoke(
                        GuiOperation.CONFIG_CHECK,
                        {"contract_id": self.state.contract_id},
                        emit_events=False,
                    )
                    if str(configuration.get("status") or "").upper() != "UNAVAILABLE":
                        result = {**result, "configuration": configuration}
                if self._cancel_requested:
                    self._set(
                        replace(
                            self.state,
                            operation_phase=OperationPhase.COMPLETED,
                            operation_message=(
                                "La operación terminó después de solicitar cancelación."
                            ),
                        )
                    )
                else:
                    self._set_result(operation, result)
                    await self._post_operation_refresh(operation, result)
                if operation is GuiOperation.RUNS_OPEN:
                    target = extract_target_path(result)
                    if target is not None:
                        open_desktop_path(target)
                        self._set(
                            replace(
                                self.state,
                                operation_message="Artefacto abierto en Windows.",
                            )
                        )
                return result
            except Exception as exc:
                incident = IncidentState(
                    code="GUI-OP-001",
                    severity=IncidentSeverity.ERROR,
                    message=str(exc) or type(exc).__name__,
                    stage=operation.value,
                    action=("Revise Diagnóstico y el log técnico antes de reintentar."),
                )
                self._set(
                    replace(
                        self.state,
                        operation_phase=OperationPhase.FAILED,
                        operation_message=incident.message,
                        incidents=(
                            *self.state.incidents,
                            incident,
                        )[-50:],
                    )
                )
                raise
            finally:
                self._monitor_active = False
                monitor_stop.set()
                if monitor_task is not None:
                    await monitor_task

    async def load_runs(self) -> Mapping[str, Any]:
        result = await self.perform(
            GuiOperation.RUNS_LIST,
            {
                "period": self.state.period,
                "contract_id": self.state.contract_id,
            },
        )
        self.navigate(GuiRoute.RUNS)
        return result

    async def _resolve_run_selection(
        self,
        selector: str | None = None,
    ) -> tuple[Mapping[str, Any], tuple[Mapping[str, Any], ...], str]:
        runs = await self._safe_invoke(
            GuiOperation.RUNS_LIST,
            {"contract_id": self.state.contract_id},
        )
        items = _items(runs)
        requested = selector or self.state.selected_run_id or "current"
        candidate = _find_run(items, requested)
        if not candidate and requested in {"current", "published", "latest"}:
            candidate = _preferred_run(items, preferred_alias=requested)
        if not candidate:
            candidate = _preferred_run(items)

        period = _run_period(candidate) or self.state.period
        resolved_selector = str(candidate.get("run_id") or requested) if candidate else requested
        result = await self._safe_invoke(
            GuiOperation.RUNS_SHOW,
            {
                "period": period,
                "contract_id": self.state.contract_id,
                "selector": resolved_selector,
            },
        )
        return result, items, period

    async def load_selected_run(self) -> Mapping[str, Any]:
        result, items, period = await self._resolve_run_selection()
        if result.get("run_id"):
            self._set(
                replace(
                    self.state,
                    period=period,
                    end_period=period,
                    runs=items,
                    selected_run=result,
                    results=result,
                    selected_run_id=str(result.get("run_id") or ""),
                    cne_rows=extract_rows(
                        result,
                        "cne_rows",
                        "dvc_cne",
                        "contractual_rows",
                        "rows",
                    ),
                )
            )
        self.navigate(GuiRoute.RESULTS)
        return result

    async def load_diagnostics(self) -> None:
        doctor, config, workspace = await asyncio.gather(
            self._safe_invoke(
                GuiOperation.DOCTOR,
                {
                    "period": self.state.period,
                    "contract_id": self.state.contract_id,
                },
            ),
            self._safe_invoke(
                GuiOperation.CONFIG_CHECK,
                {"contract_id": self.state.contract_id},
            ),
            self._safe_invoke(GuiOperation.WORKSPACE_SHOW, {"prepare": True}),
        )
        self._set(
            replace(
                self.state,
                diagnostics={
                    "doctor": doctor,
                    "config": config,
                    "workspace": workspace,
                },
            )
        )
        self.navigate(GuiRoute.DIAGNOSTICS)

    async def _refresh_route_data(self, route: GuiRoute) -> None:
        if route is GuiRoute.RUNS:
            result = await self._safe_invoke(
                GuiOperation.RUNS_LIST,
                {
                    "period": self.state.period,
                    "contract_id": self.state.contract_id,
                },
            )
            self._set(replace(self.state, runs=_items(result)))
            return
        if route is GuiRoute.RESULTS:
            result = await self._safe_invoke(
                GuiOperation.RUNS_SHOW,
                {
                    "period": self.state.period,
                    "contract_id": self.state.contract_id,
                    "selector": self.state.selected_run_id or "current",
                },
            )
            if result.get("run_id"):
                self._set(
                    replace(
                        self.state,
                        selected_run=result,
                        results=result,
                        selected_run_id=str(result.get("run_id") or self.state.selected_run_id),
                        cne_rows=extract_rows(
                            result,
                            "cne_rows",
                            "dvc_cne",
                            "contractual_rows",
                            "rows",
                        ),
                    )
                )
            return
        if route is GuiRoute.DIAGNOSTICS:
            doctor, config, workspace = await asyncio.gather(
                self._safe_invoke(
                    GuiOperation.DOCTOR,
                    {
                        "period": self.state.period,
                        "contract_id": self.state.contract_id,
                    },
                ),
                self._safe_invoke(
                    GuiOperation.CONFIG_CHECK,
                    {"contract_id": self.state.contract_id},
                ),
                self._safe_invoke(GuiOperation.WORKSPACE_SHOW, {"prepare": True}),
            )
            self._set(
                replace(
                    self.state,
                    diagnostics={
                        "doctor": doctor,
                        "config": config,
                        "workspace": workspace,
                    },
                )
            )
            return
        if route is GuiRoute.ABOUT:
            about = await self._safe_invoke(GuiOperation.ABOUT, {})
            self._set(replace(self.state, application_info=about))

    async def _post_operation_refresh(
        self,
        operation: GuiOperation,
        result: Mapping[str, Any],
    ) -> None:
        if operation not in {
            GuiOperation.RUN,
            GuiOperation.RUN_RANGE,
            GuiOperation.FINALIZE_RUN,
            GuiOperation.FINALIZE_RANGE,
        }:
            return
        runs = await self._safe_invoke(
            GuiOperation.RUNS_LIST,
            {
                "period": self.state.period,
                "contract_id": self.state.contract_id,
            },
        )
        run_id = str(
            result.get("run_id")
            or result.get("child_run_id")
            or self.state.selected_run_id
            or "current"
        )
        selected = await self._safe_invoke(
            GuiOperation.RUNS_SHOW,
            {
                "period": self.state.period,
                "contract_id": self.state.contract_id,
                "selector": run_id,
            },
        )
        self._set(
            replace(
                self.state,
                runs=_items(runs),
                selected_run_id=(str(selected.get("run_id") or run_id) if selected else run_id),
                selected_run=selected,
                results=selected,
                cne_rows=extract_rows(
                    selected,
                    "cne_rows",
                    "dvc_cne",
                    "contractual_rows",
                    "rows",
                ),
            )
        )

    async def _safe_invoke(
        self,
        operation: GuiOperation,
        payload: Mapping[str, Any],
        *,
        emit_events: bool = True,
    ) -> Mapping[str, Any]:
        if not self.bridge.supports(operation):
            return {
                "status": "UNAVAILABLE",
                "operation": operation.value,
            }
        try:
            return await self.bridge.invoke(
                operation,
                payload,
                emit=self._on_facade_event if emit_events else None,
            )
        except (OSError, TypeError, ValueError, RuntimeError) as exc:
            return {
                "status": "WARNING",
                "operation": operation.value,
                "message": str(exc),
            }

    def _on_facade_event(self, event: Mapping[str, Any]) -> None:
        # AppFacade emite el inicio real de cada etapa justo antes de ejecutarla.
        # El monitor de artefactos complementa esos eventos marcando PASS en vivo.
        self._on_event(event)

    def _on_event(self, event: Mapping[str, Any]) -> None:
        self._set(apply_event(self.state, event))

    def _set_result(
        self,
        operation: GuiOperation,
        result: Mapping[str, Any],
    ) -> None:
        failure_sensitive = operation in {
            GuiOperation.PLAN,
            GuiOperation.RUN,
            GuiOperation.RUN_RANGE,
            GuiOperation.PERFORMANCE_ASSESS,
            GuiOperation.FINALIZE_RUN,
            GuiOperation.FINALIZE_RANGE,
            GuiOperation.DOCTOR,
            GuiOperation.CONFIG_CHECK,
        }
        failed = failure_sensitive and _result_failed(result)
        warning = not failed and _result_warning(result)
        message = _result_message(
            operation,
            result,
            failed=failed,
            warning=warning,
        )
        progress = max(self.state.progress, 0.02) if failed else 1.0
        phase = (
            OperationPhase.FAILED
            if failed
            else OperationPhase.WARNING
            if warning
            else OperationPhase.COMPLETED
        )
        updates: dict[str, Any] = {
            "last_result": result,
            "operation_phase": phase,
            "operation_message": message,
            "progress": progress,
        }

        if operation is GuiOperation.ABOUT:
            updates["application_info"] = result
        elif operation is GuiOperation.PLAN:
            preflight = dict(result)
            preflight["_gui_executed"] = True
            preflight["_gui_period"] = str(result.get("period") or self.state.period)
            preflight["_gui_end_period"] = self.state.end_period
            preflight["_gui_contract_id"] = str(result.get("contract_id") or self.state.contract_id)
            updates["preflight"] = preflight
            updates["next_action"] = (
                str(result.get("next_action") or "Resolver preflight")
                if failed
                else "Ejecutar período"
            )
        elif operation is GuiOperation.CONTRACTS_LIST:
            updates["contracts"] = _items(result)
        elif operation in {
            GuiOperation.INPUTS_LIST,
            GuiOperation.INPUTS_IMPORT,
        }:
            inventory = (
                result.get("inventory") if operation is GuiOperation.INPUTS_IMPORT else result
            )
            if isinstance(inventory, Mapping):
                updates["input_inventory"] = inventory
                updates["input_items"] = _items(inventory)
                updates["next_action"] = str(inventory.get("next_action") or "Ejecutar preflight")
        elif operation is GuiOperation.RUNS_LIST:
            updates["runs"] = _items(result)
        elif operation is GuiOperation.RUNS_SHOW:
            updates["selected_run"] = result
            updates["results"] = result
            updates["selected_run_id"] = str(result.get("run_id") or self.state.selected_run_id)
            updates["cne_rows"] = extract_rows(
                result,
                "cne_rows",
                "dvc_cne",
                "contractual_rows",
                "rows",
            )
        elif operation in {
            GuiOperation.RUN,
            GuiOperation.RUN_RANGE,
        }:
            updates["next_action"] = str(
                result.get("next_action") or ("Revisar falla" if failed else "Revisar corrida")
            )
        elif operation in {
            GuiOperation.FINALIZE_RUN,
            GuiOperation.FINALIZE_RANGE,
        }:
            updates["publications"] = result
            updates["next_action"] = str(
                result.get("next_action")
                or ("Resolver bloqueos" if failed else "Abrir package oficial")
            )
        elif operation in {
            GuiOperation.DOCTOR,
            GuiOperation.CONFIG_CHECK,
            GuiOperation.WORKSPACE_SHOW,
        }:
            updates["diagnostics"] = result

        if failed or warning:
            incident = IncidentState(
                code=_result_code(result),
                severity=(IncidentSeverity.ERROR if failed else IncidentSeverity.WARNING),
                message=message,
                stage=operation.value,
                action=str(
                    result.get("next_action")
                    or (
                        "Corrija el bloqueo antes de continuar."
                        if failed
                        else "Advertencia no bloqueante; revise su alcance."
                    )
                ),
                evidence_path=_result_evidence_path(result),
            )
            updates["incidents"] = (
                *self.state.incidents,
                incident,
            )[-50:]

        self._set(replace(self.state, **updates))

    def _set(self, state: GuiState) -> None:
        self.state = state
        for subscriber in tuple(self._subscribers):
            subscriber(state)


def _items(
    payload: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ...]:
    for key in ("items", "runs", "contracts", "entries"):
        value = payload.get(key)
        if isinstance(value, (list, tuple)):
            return tuple(item for item in value if isinstance(item, Mapping))
    if payload and not {
        "status",
        "message",
        "operation",
    }.issuperset(payload):
        return (payload,)
    return ()


def _result_mappings(
    result: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ...]:
    values: list[Mapping[str, Any]] = [result]
    for key in (
        "workflow",
        "manifest",
        "verification",
        "record",
        "configuration",
        "doctor",
        "preflight",
    ):
        value = result.get(key)
        if isinstance(value, Mapping):
            values.append(value)
    return tuple(values)


def _result_failed(result: Mapping[str, Any]) -> bool:
    if result.get("passed") is False:
        return True
    for payload in _result_mappings(result):
        exit_code = payload.get("exit_code")
        if isinstance(exit_code, int) and exit_code != 0:
            return True
        for key in (
            "status",
            "calculation_status",
            "verification_status",
            "economic_status",
            "eligibility_status",
        ):
            if str(payload.get(key) or "").upper() in {
                "FAIL",
                "FAILED",
                "ERROR",
                "BLOCKED",
                "INVALID",
                "NOT_PUBLICABLE",
            }:
                return True
    return False


def _result_warning(result: Mapping[str, Any]) -> bool:
    for payload in _result_mappings(result):
        if str(payload.get("status") or "").upper() in {
            "WARNING",
            "WARN",
        }:
            return True
        for key in ("controls", "checks", "preflight_checks"):
            checks = payload.get(key)
            if isinstance(checks, (list, tuple)) and any(
                isinstance(item, Mapping)
                and str(item.get("status") or "").upper() in {"WARNING", "WARN"}
                for item in checks
            ):
                return True
    return False


def _result_message(
    operation: GuiOperation,
    result: Mapping[str, Any],
    *,
    failed: bool,
    warning: bool,
) -> str:
    if failed:
        for payload in _result_mappings(result):
            value = payload.get("error") or payload.get("message")
            if isinstance(value, str) and value.strip():
                lines = [line.strip() for line in value.splitlines() if line.strip()]
                if lines:
                    return lines[-1]
        status = _first_status(result)
        return f"{operation.value} terminó con estado {status or 'FAILED'}."
    if operation is GuiOperation.PLAN:
        return "Preflight aprobado con advertencias." if warning else "Preflight aprobado."
    if warning:
        return "Operación completada con advertencias."
    return "Operación completada"


def _first_status(result: Mapping[str, Any]) -> str:
    for payload in _result_mappings(result):
        for key in (
            "calculation_status",
            "verification_status",
            "status",
        ):
            value = payload.get(key)
            if value:
                return str(value)
    return ""


def _result_code(result: Mapping[str, Any]) -> str:
    for payload in _result_mappings(result):
        value = payload.get("code")
        if value:
            return str(value)
        error = payload.get("error")
        if isinstance(error, str) and error.startswith("[") and "]" in error:
            return error[1 : error.index("]")]
    return "GUI-RESULT-WARNING"


def _result_evidence_path(result: Mapping[str, Any]) -> str:
    for payload in _result_mappings(result):
        for key in (
            "run_dir",
            "manifest_path",
            "record_path",
            "path",
        ):
            value = payload.get(key)
            if value:
                return str(value)
    return ""


def _next_action(
    runs: Mapping[str, Any],
    diagnostics: Mapping[str, Any],
    inputs: Mapping[str, Any] | None = None,
) -> str:
    items = _items(runs)
    preferred = _preferred_run(items)
    if preferred:
        raw_action = str(preferred.get("next_action") or "").strip()
        if raw_action:
            return _human_next_action(raw_action)
        status = str(preferred.get("calculation_status") or preferred.get("status") or "").upper()
        if status in {"COMPLETED", "PASS", "VERIFIED"}:
            return "Revisar resultados"

    if inputs is not None and not bool(inputs.get("ready", False)):
        return "Importar insumos faltantes"
    if str(diagnostics.get("status", "PASS")).upper() in {
        "FAIL",
        "ERROR",
        "INVALID",
    }:
        return "Resolver diagnóstico"
    if not items:
        return "Ejecutar preflight"
    return "Revisar última corrida"


def _run_aliases(item: Mapping[str, Any]) -> set[str]:
    raw = item.get("aliases")
    if isinstance(raw, (list, tuple, set)):
        return {str(value).strip().lower() for value in raw if str(value).strip()}
    return {
        value.strip().lower() for value in str(item.get("alias") or "").split(",") if value.strip()
    }


def _preferred_run(
    items: tuple[Mapping[str, Any], ...],
    *,
    preferred_alias: str | None = None,
) -> Mapping[str, Any]:
    priorities = (preferred_alias,) if preferred_alias else ("current", "published", "latest")
    for alias in priorities:
        if not alias:
            continue
        for item in items:
            if alias in _run_aliases(item):
                return item
    return items[0] if items else {}


def _find_run(
    items: tuple[Mapping[str, Any], ...],
    selector: str,
) -> Mapping[str, Any]:
    normalized = selector.strip().lower()
    for item in items:
        if str(item.get("run_id") or "").strip().lower() == normalized:
            return item
        if normalized in _run_aliases(item):
            return item
    return {}


def _run_period(item: Mapping[str, Any]) -> str:
    value = str(item.get("period") or item.get("periodo") or "").strip()
    compact = value.replace("-", "")
    if len(compact) == 6 and compact.isdigit():
        return f"{compact[:4]}-{compact[4:]}"
    return value


def _human_next_action(action: str) -> str:
    labels = {
        "completed": "Proceso completado",
        "validate_economic": "Validar economía",
        "performance_assessment": "Evaluar performance",
        "publication_eligibility": "Evaluar elegibilidad",
        "publish": "Publicar corrida",
        "package": "Generar package oficial",
        "inspect_failure": "Revisar falla",
    }
    return labels.get(action.strip().lower(), action.replace("_", " ").strip().capitalize())


def _workspace_root(state: GuiState) -> Path:
    candidates: list[object] = [
        state.application_info.get("workspace_root"),
        os.environ.get("MA_DVC_WORKSPACE"),
    ]
    workspace = state.diagnostics.get("workspace")
    if isinstance(workspace, Mapping):
        candidates.extend(
            [
                workspace.get("root"),
                workspace.get("workspace_root"),
            ]
        )
    for value in candidates:
        if isinstance(value, str) and value.strip():
            return Path(value).expanduser().resolve()
    local = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    return (local / "MA-DVC").resolve()
