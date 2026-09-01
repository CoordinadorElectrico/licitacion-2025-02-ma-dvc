"""Adaptador dinámico y testeable entre Flet y ``AppFacade``."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable, Mapping, MutableMapping
from contextvars import ContextVar
from dataclasses import asdict, is_dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast, get_type_hints


class GuiOperation(StrEnum):
    ABOUT = "about"
    CONTRACTS_LIST = "contracts.list"
    CONTRACTS_SHOW = "contracts.show"
    INPUTS_LIST = "inputs.list"
    INPUTS_IMPORT = "inputs.import"
    PLAN = "plan"
    RUN = "run"
    RUN_RANGE = "run_range"
    RUNS_LIST = "runs.list"
    RUNS_SHOW = "runs.show"
    RUNS_USE = "runs.use"
    RUNS_OPEN = "runs.open"
    PERFORMANCE_ASSESS = "performance.assess"
    FINALIZE_RUN = "finalize.run"
    FINALIZE_RANGE = "finalize.range"
    DOCTOR = "doctor"
    WORKSPACE_SHOW = "workspace.show"
    CONFIG_CHECK = "config.check"


_CANDIDATES: Mapping[GuiOperation, tuple[str, ...]] = {
    GuiOperation.ABOUT: ("about", "shell"),
    GuiOperation.CONTRACTS_LIST: ("contracts_list", "list_contracts"),
    GuiOperation.CONTRACTS_SHOW: ("contracts_show", "show_contract"),
    GuiOperation.INPUTS_LIST: ("input_inventory", "inputs_list"),
    GuiOperation.INPUTS_IMPORT: ("import_input", "inputs_import"),
    GuiOperation.PLAN: ("plan", "plan_run", "preflight"),
    GuiOperation.RUN: ("run", "run_month", "execute_run"),
    GuiOperation.RUN_RANGE: ("run_range", "execute_range"),
    GuiOperation.RUNS_LIST: ("runs_list", "list_runs"),
    GuiOperation.RUNS_SHOW: ("runs_show", "show_run"),
    GuiOperation.RUNS_USE: ("runs_use", "use_run", "select_current"),
    GuiOperation.RUNS_OPEN: ("runs_open", "open_run", "locate_artifact"),
    GuiOperation.PERFORMANCE_ASSESS: (
        "performance_assess",
        "assess_performance",
    ),
    GuiOperation.FINALIZE_RUN: ("finalize_run",),
    GuiOperation.FINALIZE_RANGE: ("finalize_range",),
    GuiOperation.DOCTOR: ("doctor",),
    GuiOperation.WORKSPACE_SHOW: (
        "workspace",
        "workspace_show",
        "show_workspace",
    ),
    GuiOperation.CONFIG_CHECK: (
        "config_check",
        "check_config",
        "configuration",
    ),
}


_REQUEST_ALIASES: Mapping[str, tuple[str, ...]] = {
    "selector": ("run_id", "run", "alias"),
}


class FacadeOperationUnavailable(RuntimeError):
    pass


class FacadeBridge:
    def __init__(self, facade: Any) -> None:
        self.facade = facade
        self._emit_context: ContextVar[Callable[[Mapping[str, Any]], None] | None] = ContextVar(
            f"ma_dvc_gui_emit_{id(self)}", default=None
        )
        setter = getattr(self.facade, "replace_event_sink", None)
        if callable(setter):
            setter(self._dispatch_event)

    def _dispatch_event(self, event: Any) -> None:
        emit = self._emit_context.get()
        if emit is not None:
            emit(normalize_result(event))

    async def invoke(
        self,
        operation: GuiOperation,
        payload: Mapping[str, Any] | None = None,
        *,
        emit: Callable[[Mapping[str, Any]], None] | None = None,
    ) -> Mapping[str, Any]:
        loop = asyncio.get_running_loop()

        def thread_safe_emit(event: Mapping[str, Any]) -> None:
            if emit is not None:
                loop.call_soon_threadsafe(emit, dict(event))

        token = self._emit_context.set(thread_safe_emit if emit is not None else None)
        try:
            method = self._resolve(operation)
            call_args, call_kwargs = self._bind(
                method,
                dict(payload or {}),
                thread_safe_emit if emit is not None else None,
            )
            if inspect.iscoroutinefunction(method):
                result = await method(*call_args, **call_kwargs)
            else:
                result = await asyncio.to_thread(
                    method,
                    *call_args,
                    **call_kwargs,
                )
                if inspect.isawaitable(result):
                    result = await result
            # Permite procesar los callbacks programados desde el worker antes
            # de emitir el resultado terminal de la operación.
            await asyncio.sleep(0)
            return normalize_result(result)
        finally:
            self._emit_context.reset(token)

    def supports(self, operation: GuiOperation) -> bool:
        return any(callable(getattr(self.facade, name, None)) for name in _CANDIDATES[operation])

    def _resolve(self, operation: GuiOperation) -> Callable[..., Any]:
        for name in _CANDIDATES[operation]:
            method = getattr(self.facade, name, None)
            if callable(method):
                return cast(Callable[..., Any], method)
        raise FacadeOperationUnavailable(
            f"La fachada no expone {operation.value}. "
            "Actualice el producto o revise la configuración."
        )

    def _bind(
        self,
        method: Callable[..., Any],
        payload: MutableMapping[str, Any],
        emit: Callable[[Mapping[str, Any]], None] | None,
    ) -> tuple[tuple[Any, ...], dict[str, Any]]:
        signature = inspect.signature(method)
        parameters = tuple(signature.parameters.values())
        if emit is not None:
            for name in ("event_sink", "emit", "on_event", "progress_sink"):
                if name in signature.parameters:
                    payload[name] = lambda event, sink=emit: sink(normalize_result(event))
                    break

        accepted = {
            name: value
            for name, value in payload.items()
            if name in signature.parameters
            or any(item.kind is inspect.Parameter.VAR_KEYWORD for item in parameters)
        }
        required = [
            item
            for item in parameters
            if item.kind
            in {
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            }
            and item.default is inspect.Parameter.empty
        ]
        if len(required) == 1 and required[0].name not in accepted:
            annotation = _resolved_annotation(method, required[0].name)
            request = _construct_request(annotation, payload)
            if request is not None:
                return (request,), {}
        return (), accepted


def create_facade(root: Path) -> Any:
    from ...application.app_facade import AppFacade

    for factory_name in ("from_root", "create", "build"):
        factory = getattr(AppFacade, factory_name, None)
        if callable(factory):
            for kwargs in (
                {"root": root},
                {"project_root": root},
                {"workspace_root": root},
            ):
                try:
                    return factory(**_supported_kwargs(factory, kwargs))
                except TypeError:
                    continue
    for kwargs in (
        {"root": root},
        {"project_root": root},
        {"workspace_root": root},
        {},
    ):
        try:
            return AppFacade(**_supported_kwargs(AppFacade, kwargs))
        except TypeError:
            continue
    raise RuntimeError("No fue posible construir AppFacade desde la raíz seleccionada.")


def normalize_result(value: Any) -> Mapping[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        return dict(value)
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        result = to_dict()
        return dict(result) if isinstance(result, Mapping) else {"value": result}
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        result = model_dump(mode="json")
        return dict(result) if isinstance(result, Mapping) else {"value": result}
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, (list, tuple)):
        return {
            "items": [
                normalize_result(item) if not isinstance(item, Mapping) else dict(item)
                for item in value
            ]
        }
    return {"value": value}


def _construct_request(
    annotation: Any,
    payload: Mapping[str, Any],
) -> Any | None:
    if not inspect.isclass(annotation):
        return None
    try:
        signature = inspect.signature(annotation)
    except (TypeError, ValueError):
        return None
    request_payload = _request_payload(signature, payload)
    kwargs = _supported_kwargs(annotation, request_payload)
    required = [
        item
        for item in signature.parameters.values()
        if item.default is inspect.Parameter.empty
        and item.kind
        in {
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        }
    ]
    if any(item.name not in kwargs for item in required):
        return None
    try:
        return annotation(**kwargs)
    except (TypeError, ValueError):
        return None


def _request_payload(
    signature: inspect.Signature,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    expanded = dict(payload)
    for target, aliases in _REQUEST_ALIASES.items():
        if target not in signature.parameters or target in expanded:
            continue
        for alias in aliases:
            value = expanded.get(alias)
            if value not in (None, ""):
                expanded[target] = value
                break
    return expanded


def _resolved_annotation(
    method: Callable[..., Any],
    parameter: str,
) -> Any:
    try:
        return get_type_hints(method).get(
            parameter,
            inspect.Parameter.empty,
        )
    except (NameError, TypeError):
        return inspect.signature(method).parameters[parameter].annotation


def _supported_kwargs(
    callable_object: Callable[..., Any],
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    try:
        signature = inspect.signature(callable_object)
    except (TypeError, ValueError):
        return dict(payload)
    if any(item.kind is inspect.Parameter.VAR_KEYWORD for item in signature.parameters.values()):
        return dict(payload)
    return {name: value for name, value in payload.items() if name in signature.parameters}
