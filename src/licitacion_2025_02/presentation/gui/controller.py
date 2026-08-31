"""Controlador asíncrono de presentación con exclusión de operaciones productivas."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from .data_preview import extract_rows
from .facade_bridge import FacadeBridge, GuiOperation
from .routes import GuiRoute
from .state import GuiState, IncidentSeverity, IncidentState, OperationPhase, apply_event

Subscriber = Callable[[GuiState], None]


class OperationAlreadyRunning(RuntimeError):
    pass


class GuiController:
    def __init__(self, bridge: FacadeBridge, *, initial_state: GuiState | None = None) -> None:
        self.bridge = bridge
        self.state = initial_state or GuiState()
        self._subscribers: list[Subscriber] = []
        self._operation_lock = asyncio.Lock()
        self._cancel_requested = False

    def subscribe(self, subscriber: Subscriber) -> Callable[[], None]:
        self._subscribers.append(subscriber)
        subscriber(self.state)

        def unsubscribe() -> None:
            if subscriber in self._subscribers:
                self._subscribers.remove(subscriber)

        return unsubscribe

    def navigate(self, route: GuiRoute) -> None:
        self._set(replace(self.state, route=route))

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
        self._set(
            replace(
                self.state,
                contract_id=contract_id if contract_id is not None else self.state.contract_id,
                period=period if period is not None else self.state.period,
                end_period=end_period if end_period is not None else self.state.end_period,
                force_recalculation=(
                    force_recalculation
                    if force_recalculation is not None
                    else self.state.force_recalculation
                ),
                resume_range=(
                    resume_range if resume_range is not None else self.state.resume_range
                ),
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
                operation_message="Cancelación solicitada; se detendrá en el siguiente punto seguro.",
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
            {"period": self.state.period, "contract_id": self.state.contract_id},
        )
        doctor = await self._safe_invoke(
            GuiOperation.DOCTOR,
            {"period": self.state.period, "contract_id": self.state.contract_id},
        )
        workspace = await self._safe_invoke(GuiOperation.WORKSPACE_SHOW, {})
        inputs = await self._safe_invoke(
            GuiOperation.INPUTS_LIST,
            {"period": self.state.period},
        )
        self._set(
            replace(
                self.state,
                application_info=about,
                contracts=_items(contracts),
                runs=_items(runs),
                diagnostics={"doctor": doctor, "workspace": workspace},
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
        self, operation: GuiOperation, payload: Mapping[str, Any] | None = None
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
            try:
                result = await self.bridge.invoke(operation, payload or {}, emit=self._on_event)
                if self._cancel_requested:
                    self._set(
                        replace(
                            self.state,
                            operation_phase=OperationPhase.COMPLETED,
                            operation_message="La operación terminó después de solicitar cancelación.",
                        )
                    )
                else:
                    self._set_result(operation, result)
                return result
            except Exception as exc:
                incident = IncidentState(
                    code="GUI-OP-001",
                    severity=IncidentSeverity.ERROR,
                    message=str(exc) or type(exc).__name__,
                    stage=operation.value,
                    action="Revise Diagnóstico y el log técnico antes de reintentar.",
                )
                self._set(
                    replace(
                        self.state,
                        operation_phase=OperationPhase.FAILED,
                        operation_message=incident.message,
                        incidents=(*self.state.incidents, incident)[-50:],
                    )
                )
                raise

    async def load_runs(self) -> Mapping[str, Any]:
        result = await self.perform(
            GuiOperation.RUNS_LIST,
            {"period": self.state.period, "contract_id": self.state.contract_id},
        )
        self.navigate(GuiRoute.RUNS)
        return result

    async def load_selected_run(self) -> Mapping[str, Any]:
        result = await self.perform(
            GuiOperation.RUNS_SHOW,
            {
                "period": self.state.period,
                "contract_id": self.state.contract_id,
                "run_id": self.state.selected_run_id or "current",
            },
        )
        self.navigate(GuiRoute.RESULTS)
        return result

    async def load_diagnostics(self) -> None:
        doctor, config, workspace = await asyncio.gather(
            self._safe_invoke(
                GuiOperation.DOCTOR,
                {"period": self.state.period, "contract_id": self.state.contract_id},
            ),
            self._safe_invoke(
                GuiOperation.CONFIG_CHECK,
                {"contract_id": self.state.contract_id},
            ),
            self._safe_invoke(GuiOperation.WORKSPACE_SHOW, {}),
        )
        self._set(
            replace(
                self.state,
                diagnostics={"doctor": doctor, "config": config, "workspace": workspace},
            )
        )
        self.navigate(GuiRoute.DIAGNOSTICS)

    async def _safe_invoke(
        self, operation: GuiOperation, payload: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        if not self.bridge.supports(operation):
            return {"status": "UNAVAILABLE", "operation": operation.value}
        try:
            return await self.bridge.invoke(operation, payload, emit=self._on_event)
        except (OSError, ValueError, RuntimeError) as exc:
            return {"status": "WARNING", "operation": operation.value, "message": str(exc)}

    def _on_event(self, event: Mapping[str, Any]) -> None:
        self._set(apply_event(self.state, event))

    def _set_result(self, operation: GuiOperation, result: Mapping[str, Any]) -> None:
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
        message = _result_message(operation, result, failed=failed)
        progress = max(self.state.progress, 0.02) if failed else 1.0
        updates: dict[str, Any] = {
            "last_result": result,
            "operation_phase": OperationPhase.FAILED if failed else OperationPhase.COMPLETED,
            "operation_message": message,
            "progress": progress,
        }

        if operation is GuiOperation.ABOUT:
            updates["application_info"] = result
        elif operation is GuiOperation.PLAN:
            updates["preflight"] = result
            updates["next_action"] = (
                str(result.get("next_action") or "Resolver preflight")
                if failed
                else "Ejecutar período"
            )
        elif operation is GuiOperation.CONTRACTS_LIST:
            updates["contracts"] = _items(result)
        elif operation in {GuiOperation.INPUTS_LIST, GuiOperation.INPUTS_IMPORT}:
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
            updates["cne_rows"] = extract_rows(
                result, "cne_rows", "dvc_cne", "contractual_rows", "rows"
            )
        elif operation in {GuiOperation.RUN, GuiOperation.RUN_RANGE}:
            updates["next_action"] = str(
                result.get("next_action") or ("Revisar falla" if failed else "Revisar corrida")
            )
        elif operation in {GuiOperation.FINALIZE_RUN, GuiOperation.FINALIZE_RANGE}:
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

        if failed:
            incident = IncidentState(
                code=_result_code(result),
                severity=IncidentSeverity.ERROR,
                message=message,
                stage=operation.value,
                action=str(
                    result.get("next_action")
                    or "Revise Diagnóstico y el log técnico antes de reintentar."
                ),
                evidence_path=_result_evidence_path(result),
            )
            updates["incidents"] = (*self.state.incidents, incident)[-50:]

        self._set(replace(self.state, **updates))

    def _set(self, state: GuiState) -> None:
        self.state = state
        for subscriber in tuple(self._subscribers):
            subscriber(state)


def _items(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    for key in ("items", "runs", "contracts", "entries"):
        value = payload.get(key)
        if isinstance(value, (list, tuple)):
            return tuple(item for item in value if isinstance(item, Mapping))
    if payload and not {"status", "message", "operation"}.issuperset(payload):
        return (payload,)
    return ()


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


def _result_message(
    operation: GuiOperation,
    result: Mapping[str, Any],
    *,
    failed: bool,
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
        return f"Preflight {str(result.get('status') or 'PASS').upper()}."
    return "Operación completada"


def _result_mappings(result: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    values: list[Mapping[str, Any]] = [result]
    for key in ("workflow", "manifest", "verification", "record"):
        value = result.get(key)
        if isinstance(value, Mapping):
            values.append(value)
    return tuple(values)


def _first_status(result: Mapping[str, Any]) -> str:
    for payload in _result_mappings(result):
        for key in ("calculation_status", "verification_status", "status"):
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
    return "GUI-RESULT-FAILED"


def _result_evidence_path(result: Mapping[str, Any]) -> str:
    for payload in _result_mappings(result):
        for key in ("run_dir", "manifest_path", "record_path", "path"):
            value = payload.get(key)
            if value:
                return str(value)
    return ""


def _next_action(
    runs: Mapping[str, Any],
    diagnostics: Mapping[str, Any],
    inputs: Mapping[str, Any] | None = None,
) -> str:
    if inputs is not None and not bool(inputs.get("ready", False)):
        return "Importar insumos faltantes"
    if str(diagnostics.get("status", "PASS")).upper() in {"FAIL", "ERROR", "INVALID"}:
        return "Resolver diagnóstico"
    items = _items(runs)
    if not items:
        return "Ejecutar preflight"
    return str(items[0].get("next_action") or "Revisar última corrida")
