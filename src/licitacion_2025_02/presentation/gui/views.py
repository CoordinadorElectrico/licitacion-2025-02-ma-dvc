"""Vistas Flet construidas exclusivamente desde ``GuiState``."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from .design_system import (
    PALETTE,
    SPACE,
    icon,
    metric_card,
    section_card,
    status_badge,
    status_tone,
)
from .facade_bridge import GuiOperation
from .routes import GuiRoute
from .state import GuiState


@dataclass(frozen=True, slots=True)
class ViewCallbacks:
    navigate: Callable[[GuiRoute], None]
    execute: Callable[[GuiOperation, Mapping[str, Any]], None]
    cancel: Callable[[], None]
    set_contract: Callable[[str], None]
    set_period: Callable[[str], None]
    set_end_period: Callable[[str], None]
    set_force_recalculation: Callable[[bool], None]
    set_resume_range: Callable[[bool], None]
    select_run: Callable[[str], None]
    set_filter: Callable[[str], None]
    set_table_page: Callable[[int], None]
    pick_input: Callable[[Mapping[str, Any]], None]
    refresh_inputs: Callable[[], None]


def build_content(ft: Any, state: GuiState, callbacks: ViewCallbacks) -> Any:
    builders = {
        GuiRoute.HOME: _dashboard,
        GuiRoute.INPUTS: _inputs,
        GuiRoute.EXECUTE: _execute,
        GuiRoute.PROGRESS: _progress,
        GuiRoute.RUNS: _runs,
        GuiRoute.RESULTS: _results,
        GuiRoute.PUBLICATIONS: _publications,
        GuiRoute.DIAGNOSTICS: _diagnostics,
        GuiRoute.ABOUT: _about,
    }
    return builders[state.route](ft, state, callbacks)


def _page(ft: Any, title: str, subtitle: str, controls: list[Any]) -> Any:
    return ft.ListView(
        [
            ft.Text(title, size=30, weight=ft.FontWeight.W_700, color=PALETTE.navy),
            ft.Text(subtitle, size=14, color=PALETTE.ink_muted),
            ft.Container(height=SPACE.sm),
            *controls,
        ],
        spacing=SPACE.lg,
        expand=True,
        auto_scroll=False,
    )


def _dashboard(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    latest = _preferred_dashboard_run(state.runs)
    dvc = _display(latest, "dvc_total_usd", "dvc", default="—")
    latest_status = str(
        latest.get("calculation_status")
        or latest.get("status")
        or latest.get("run_status")
        or "Sin corrida"
    )
    hero = ft.Container(
        content=ft.Row(
            [
                ft.Column(
                    [
                        ft.Text(
                            "Operación mensual auditable",
                            size=12,
                            color=PALETTE.electric,
                            weight=ft.FontWeight.W_700,
                        ),
                        ft.Text(
                            "MA y DVC · Licitación 2025/02",
                            size=30,
                            weight=ft.FontWeight.W_700,
                            color=PALETTE.navy,
                        ),
                        ft.Text(
                            "Ejecute, valide, publique y trace cada resultado desde una sola experiencia.",
                            size=14,
                            color=PALETTE.ink_muted,
                        ),
                        ft.Row(
                            [
                                ft.FilledButton(
                                    "Nueva ejecución",
                                    icon=icon(ft, "PLAY_ARROW"),
                                    on_click=lambda _: cb.navigate(GuiRoute.EXECUTE),
                                ),
                                ft.OutlinedButton(
                                    "Ver corridas",
                                    icon=icon(ft, "HISTORY"),
                                    on_click=lambda _: cb.navigate(GuiRoute.RUNS),
                                ),
                            ],
                            wrap=True,
                        ),
                    ],
                    spacing=SPACE.md,
                    expand=True,
                ),
                ft.Container(
                    content=ft.Icon(icon(ft, "ELECTRIC_BOLT"), size=76, color=PALETTE.electric),
                    width=160,
                    height=160,
                    border_radius=80,
                    bgcolor=PALETTE.electric_container,
                    alignment=ft.Alignment.CENTER,
                    visible=state.page_width >= 900,
                ),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=SPACE.hero,
        border_radius=24,
        bgcolor="#EAF7F7",
        border=ft.Border.all(1, PALETTE.outline),
    )
    metrics = ft.ResponsiveRow(
        [
            ft.Container(
                metric_card(
                    ft,
                    label="Período",
                    value=_display_period(latest, state.period),
                    icon_name="CALENDAR_MONTH",
                    helper=state.contract_id,
                ),
                col={"sm": 12, "md": 6, "lg": 3},
            ),
            ft.Container(
                metric_card(
                    ft,
                    label="Última corrida",
                    value=latest_status,
                    icon_name="FACT_CHECK",
                    helper=str(latest.get("run_id") or "Sin datos"),
                    status=latest_status,
                ),
                col={"sm": 12, "md": 6, "lg": 3},
            ),
            ft.Container(
                metric_card(
                    ft,
                    label="DVC mensual",
                    value=_money(dvc),
                    icon_name="MONETIZATION_ON",
                    helper="US$ · resultado seleccionado",
                    status="INFO",
                ),
                col={"sm": 12, "md": 6, "lg": 3},
            ),
            ft.Container(
                metric_card(
                    ft,
                    label="Siguiente acción",
                    value=state.next_action,
                    icon_name="NEXT_PLAN",
                    helper="Recomendación operacional",
                    status="PENDING",
                ),
                col={"sm": 12, "md": 6, "lg": 3},
            ),
        ],
        spacing=SPACE.lg,
        run_spacing=SPACE.lg,
    )
    recent = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft, "Corridas recientes", "Trazabilidad técnica y oficial", "HISTORY"
                ),
                *[_run_row(ft, row, cb) for row in state.runs[:5]],
                ft.Text(
                    "No hay corridas disponibles para el filtro actual.",
                    color=PALETTE.ink_muted,
                    visible=not state.runs,
                ),
            ],
            spacing=SPACE.sm,
        ),
    )
    return _page(
        ft,
        "Inicio",
        "Estado operacional, provenance y accesos principales.",
        [hero, metrics, recent],
    )


def _inputs(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    inventory = state.input_inventory
    ready = bool(inventory.get("ready", False))
    status = str(inventory.get("status") or "BLOCKED")
    root = str(inventory.get("root") or "—")
    controls: list[Any] = [
        section_card(
            ft,
            ft.Column(
                [
                    _section_header(
                        ft,
                        "Período e inventario",
                        "Los archivos se incorporan a la raíz operacional; las corridas se guardan en el workspace externo.",
                        "DRIVE_FOLDER_UPLOAD",
                    ),
                    ft.Row(
                        [
                            ft.TextField(
                                label="Período",
                                value=state.period,
                                width=180,
                                on_change=lambda event: cb.set_period(str(event.control.value)),
                            ),
                            ft.FilledButton(
                                "Actualizar inventario",
                                icon=icon(ft, "REFRESH"),
                                on_click=lambda _: cb.refresh_inputs(),
                            ),
                            status_badge(ft, "LISTO" if ready else status, status),
                        ],
                        wrap=True,
                    ),
                    ft.Text(f"Raíz operacional: {root}", size=12, selectable=True),
                    ft.Text(
                        "Seleccione cada archivo oficial. La importación conserva SHA-256 y nunca reemplaza silenciosamente un archivo distinto.",
                        size=12,
                        color=PALETTE.ink_muted,
                    ),
                ],
                spacing=SPACE.md,
            ),
        )
    ]

    if not state.input_items:
        controls.append(
            section_card(
                ft,
                ft.Text(
                    "Actualice el inventario para ver los insumos requeridos.",
                    color=PALETTE.ink_muted,
                ),
            )
        )
    for item in state.input_items:
        exists = bool(item.get("exists", False))
        extensions = item.get("extensions")
        extension_text = (
            ", ".join(map(str, extensions)) if isinstance(extensions, (list, tuple)) else ""
        )
        detail = str(item.get("destination") or item.get("path") or "")
        sha = str(item.get("sha256") or "—")
        controls.append(
            section_card(
                ft,
                ft.Row(
                    [
                        ft.Container(
                            ft.Icon(
                                icon(ft, "CHECK_CIRCLE" if exists else "UPLOAD_FILE"),
                                color=PALETTE.green if exists else PALETTE.electric,
                            ),
                            width=44,
                            height=44,
                            border_radius=12,
                            bgcolor=PALETTE.green_container
                            if exists
                            else PALETTE.electric_container,
                            alignment=ft.Alignment.CENTER,
                        ),
                        ft.Column(
                            [
                                ft.Text(
                                    str(item.get("label") or item.get("key")),
                                    weight=ft.FontWeight.W_600,
                                ),
                                ft.Text(detail, size=11, selectable=True, color=PALETTE.ink_muted),
                                ft.Text(
                                    f"Extensión: {extension_text or '—'} · SHA-256: {sha}",
                                    size=10,
                                    selectable=True,
                                ),
                            ],
                            spacing=2,
                            expand=True,
                        ),
                        status_badge(
                            ft, "DISPONIBLE" if exists else "FALTA", "PASS" if exists else "WARNING"
                        ),
                        ft.OutlinedButton(
                            "Reemplazar" if exists else "Seleccionar archivo",
                            icon=icon(ft, "FOLDER_OPEN"),
                            on_click=lambda _, selected=item: cb.pick_input(selected),
                        ),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )
        )

    if ready:
        controls.append(
            ft.FilledButton(
                "Continuar a preflight",
                icon=icon(ft, "ARROW_FORWARD"),
                on_click=lambda _: cb.navigate(GuiRoute.EXECUTE),
            )
        )
    return _page(
        ft,
        "Insumos",
        "Ingreso auditable de archivos mensuales y semestrales sin editar rutas manualmente.",
        controls,
    )


_FAILURE_STATUSES = frozenset({"FAIL", "FAILED", "ERROR", "BLOCKED", "INVALID"})
_WARNING_STATUSES = frozenset({"WARNING", "WARN"})


def _normalized_period(value: object) -> str:
    raw = str(value or "").strip()
    digits = raw.replace("-", "")
    if len(digits) == 6 and digits.isdigit():
        return f"{digits[:4]}-{digits[4:]}"
    return raw


def _preflight_checks(
    result: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ...]:
    output: list[Mapping[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    def append_item(item: Mapping[str, Any], *, attention_only: bool = False) -> None:
        status = str(item.get("status") or "PENDING").upper()
        if attention_only and status not in _FAILURE_STATUSES | _WARNING_STATUSES:
            return
        check_id = str(item.get("check_id") or item.get("code") or "Control")
        message = str(item.get("message") or item.get("detail") or "")
        identity = (check_id, status, message)
        if identity not in seen:
            seen.add(identity)
            output.append(dict(item))

    def append_collection(value: object, *, attention_only: bool = False) -> None:
        if not isinstance(value, (list, tuple)):
            return
        for item in value:
            if isinstance(item, Mapping):
                append_item(item, attention_only=attention_only)

    for key in ("preflight_checks", "controls", "checks"):
        append_collection(result.get(key))

    preflight = result.get("preflight")
    if isinstance(preflight, Mapping):
        for key in ("checks", "controls", "items"):
            append_collection(preflight.get(key))

    configuration = result.get("configuration")
    if isinstance(configuration, Mapping):
        for key in ("checks", "controls", "items"):
            append_collection(configuration.get(key), attention_only=True)

    # Algunos controles resumen un reporte completo dentro de ``details``.
    # Extraemos advertencias y fallos anidados para no ocultar su causa real.
    for item in tuple(output):
        details = item.get("details")
        if not isinstance(details, Mapping):
            continue
        for key in ("checks", "controls", "items"):
            append_collection(details.get(key), attention_only=True)
        warnings = details.get("warnings")
        if isinstance(warnings, (list, tuple)):
            parent = str(item.get("check_id") or "control")
            for index, warning in enumerate(warnings, start=1):
                if isinstance(warning, str) and warning.strip():
                    append_item(
                        {
                            "check_id": f"{parent}.warning.{index}",
                            "status": "WARNING",
                            "message": warning.strip(),
                        }
                    )
    return tuple(output)


def _preflight_decision(state: GuiState) -> tuple[bool, bool, bool, str]:
    result = state.preflight
    checked_period = _normalized_period(
        result.get("_gui_period") or result.get("period") or state.period
    )
    if not result or not bool(result.get("_gui_executed", True)):
        return False, False, False, _normalized_period(state.period)

    checked_contract = str(
        result.get("_gui_contract_id") or result.get("contract_id") or state.contract_id
    )
    checked_end = _normalized_period(result.get("_gui_end_period") or state.end_period)
    context_matches = (
        checked_contract == state.contract_id
        and checked_period == _normalized_period(state.period)
        and checked_end == _normalized_period(state.end_period)
    )
    if not context_matches:
        return False, False, False, _normalized_period(state.period)

    statuses = {str(item.get("status") or "PENDING").upper() for item in _preflight_checks(result)}
    top_statuses = {
        str(result.get("status") or "").upper(),
        str(result.get("preflight_status") or "").upper(),
    }
    configuration = result.get("configuration")
    if isinstance(configuration, Mapping):
        top_statuses.add(str(configuration.get("status") or "").upper())
    blocked = bool((statuses | top_statuses) & _FAILURE_STATUSES)
    warning = bool((statuses | top_statuses) & _WARNING_STATUSES)
    return True, blocked, warning, checked_period


def _friendly_check_label(item: Mapping[str, Any]) -> str:
    check_id = str(item.get("check_id") or item.get("code") or "Control")
    labels = {
        "configuration": "Configuración contractual",
        "contract.period": "Vigencia contractual",
        "workflow.inputs": "Inputs y referencias",
        "filesystem.write": "Workspace escribible",
        "cpi.supply_coverage": "Cobertura futura del IPC",
        "modulation.validity_coverage": "Vigencia de la modulación",
    }
    return labels.get(check_id, check_id)


def _preflight_detail(item: Mapping[str, Any]) -> str:
    status = str(item.get("status") or "PENDING").upper()
    message = str(item.get("message") or item.get("detail") or "Sin detalle informado.")
    parts = [message]
    details = item.get("details")
    if isinstance(details, Mapping):
        labels = {
            "observed": "Observado",
            "expected": "Esperado",
            "reason": "Motivo",
            "latest_period": "Último período disponible",
            "available_periods": "Períodos disponibles",
            "path": "Ruta",
        }
        for key, label in labels.items():
            value = details.get(key)
            if value in (None, "", [], ()):
                continue
            if isinstance(value, (list, tuple)):
                rendered = ", ".join(str(item_value) for item_value in value)
            elif isinstance(value, Mapping):
                continue
            else:
                rendered = str(value)
            parts.append(f"{label}: {rendered}.")
    action = str(item.get("recommended_action") or item.get("action") or "").strip()
    if status in _WARNING_STATUSES:
        parts.append("Decisión: advertencia no bloqueante; puede ejecutar este período.")
    elif status in _FAILURE_STATUSES:
        parts.append("Decisión: bloquea el cálculo hasta corregirla.")
    if action:
        parts.append(f"Acción: {action}")
    return " ".join(parts)


def _preflight_rows(ft: Any, state: GuiState) -> list[Any]:
    executed, blocked, warning, checked_period = _preflight_decision(state)
    if not executed:
        return [
            _check_row(
                ft,
                f"Preflight no ejecutado · {_normalized_period(state.period)}",
                (
                    "Aún no existe una decisión para este período. Pulse "
                    "Ejecutar preflight; el cálculo permanecerá deshabilitado."
                ),
                "PENDING",
                badge_label="NO EJECUTADO",
            ),
            ft.Container(
                content=ft.Text(
                    (
                        "Se comprobarán contrato, configuración, inputs, FR, "
                        "pérdidas, modulación, workspace y dependencias."
                    ),
                    size=12,
                    color=PALETTE.ink_muted,
                ),
                padding=SPACE.sm,
            ),
        ]

    checks = _preflight_checks(state.preflight)
    if blocked:
        summary_status = "FAIL"
        summary_badge = "BLOQUEADO"
        summary_detail = (
            "Preflight ejecutado. Existe al menos un FAIL; no se puede iniciar "
            "el cálculo hasta corregirlo."
        )
    elif warning:
        summary_status = "WARNING"
        summary_badge = "APROBADO · PUEDE EJECUTAR"
        summary_detail = (
            "Preflight ejecutado y aprobado con advertencias. Los WARNING "
            "requieren lectura, pero no bloquean este período."
        )
    else:
        summary_status = "PASS"
        summary_badge = "APROBADO · PUEDE EJECUTAR"
        summary_detail = "Preflight ejecutado y aprobado. El período está habilitado para calcular."

    rows = [
        _check_row(
            ft,
            f"Preflight ejecutado · {checked_period}",
            summary_detail,
            summary_status,
            badge_label=summary_badge,
        )
    ]
    for item in checks:
        status = str(item.get("status") or "PENDING").upper()
        badge_label = None
        if status in _WARNING_STATUSES:
            badge_label = "WARNING · NO BLOQUEA"
        elif status in _FAILURE_STATUSES:
            badge_label = "FAIL · BLOQUEA"
        rows.append(
            _check_row(
                ft,
                _friendly_check_label(item),
                _preflight_detail(item),
                status,
                badge_label=badge_label,
            )
        )
    return rows


def _execution_payload_values(
    state: GuiState,
    *,
    contract_id: str,
    period: str,
    end_period: str,
) -> Mapping[str, Any]:
    return {
        "contract_id": contract_id,
        "contract": contract_id,
        "period": period,
        "start_period": period,
        "end_period": end_period,
        "force": state.force_recalculation,
        "resume": state.resume_range if period != end_period else False,
    }


def _execute(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    executed, blocked, warning, checked_period = _preflight_decision(state)
    can_execute = executed and not blocked
    draft = {
        "contract_id": state.contract_id,
        "period": state.period,
        "end_period": state.end_period,
    }
    run_button: Any | None = None

    def remember(field: str, event: Any) -> None:
        nonlocal run_button
        draft[field] = str(event.control.value or "").strip()
        if run_button is None:
            return
        run_button.disabled = True
        run_button.tooltip = "El período o contrato cambió. Ejecute nuevamente el preflight."
        update = getattr(run_button, "update", None)
        if callable(update):
            with suppress(RuntimeError):
                update()

    def commit_draft() -> None:
        if draft["contract_id"] != state.contract_id:
            cb.set_contract(draft["contract_id"])
        if draft["period"] != state.period:
            cb.set_period(draft["period"])
        if draft["end_period"] != state.end_period:
            cb.set_end_period(draft["end_period"])

    def payload() -> Mapping[str, Any]:
        return _execution_payload_values(
            state,
            contract_id=draft["contract_id"],
            period=draft["period"],
            end_period=draft["end_period"],
        )

    def execute_preflight(_: Any) -> None:
        commit_draft()
        cb.execute(GuiOperation.PLAN, payload())

    def execute_run(_: Any) -> None:
        if not can_execute:
            return
        commit_draft()
        operation = (
            GuiOperation.RUN if draft["period"] == draft["end_period"] else GuiOperation.RUN_RANGE
        )
        cb.execute(operation, payload())

    contract_field = ft.TextField(
        label="Contrato",
        value=state.contract_id,
        prefix_icon=icon(ft, "DESCRIPTION"),
        on_change=lambda event: remember("contract_id", event),
        col={"sm": 12, "md": 6},
    )
    period_field = ft.TextField(
        label="Período inicial",
        value=state.period,
        hint_text="YYYY-MM",
        prefix_icon=icon(ft, "CALENDAR_MONTH"),
        on_change=lambda event: remember("period", event),
        col={"sm": 12, "md": 3},
    )
    end_period_field = ft.TextField(
        label="Período final",
        value=state.end_period,
        hint_text="Igual al inicial para un mes",
        prefix_icon=icon(ft, "DATE_RANGE"),
        on_change=lambda event: remember("end_period", event),
        col={"sm": 12, "md": 3},
    )
    run_button = ft.FilledButton(
        "Ejecutar período" if state.period == state.end_period else "Ejecutar rango",
        icon=icon(ft, "PLAY_ARROW"),
        disabled=state.busy or not can_execute,
        tooltip=(
            "Preflight aprobado; puede iniciar el cálculo."
            if can_execute
            else "Ejecute y apruebe el preflight para habilitar el cálculo."
        ),
        on_click=execute_run,
    )

    decision_status = "FAIL" if blocked else "WARNING" if warning else "PASS"
    if not executed:
        decision_status = "PENDING"
        decision_text = "Paso pendiente: ejecute el preflight para habilitar el cálculo."
    elif blocked:
        decision_text = f"Preflight {checked_period}: BLOQUEADO. Corrija los controles FAIL."
    elif warning:
        decision_text = (
            f"Preflight {checked_period}: APROBADO CON ADVERTENCIAS. Puede ejecutar el período."
        )
    else:
        decision_text = f"Preflight {checked_period}: APROBADO. Puede ejecutar."
    foreground, background = status_tone(decision_status)

    form = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Nueva ejecución",
                    "El cálculo se habilita solo después de un preflight explícito.",
                    "PLAY_CIRCLE",
                ),
                ft.ResponsiveRow(
                    [contract_field, period_field, end_period_field],
                    spacing=SPACE.md,
                    run_spacing=SPACE.md,
                ),
                ft.Row(
                    [
                        ft.Checkbox(
                            label="Recalcular desde cero (ignorar caché)",
                            value=state.force_recalculation,
                            disabled=state.busy,
                            on_change=lambda event: cb.set_force_recalculation(
                                bool(event.control.value)
                            ),
                        ),
                        ft.Checkbox(
                            label="Reanudar rango sin repetir meses completos",
                            value=state.resume_range,
                            disabled=state.busy or state.period == state.end_period,
                            on_change=lambda event: cb.set_resume_range(bool(event.control.value)),
                        ),
                    ],
                    wrap=True,
                ),
                ft.Text(
                    (
                        "Recalcular crea una corrida nueva e inmutable. Reanudar "
                        "aplica solo a rangos y conserva los meses ya completados."
                    ),
                    size=12,
                    color=PALETTE.ink_muted,
                ),
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Icon(
                                icon(
                                    ft,
                                    "CHECK_CIRCLE"
                                    if can_execute
                                    else "ERROR_OUTLINE"
                                    if blocked
                                    else "INFO",
                                ),
                                color=foreground,
                            ),
                            ft.Text(
                                decision_text,
                                color=foreground,
                                weight=ft.FontWeight.W_600,
                                expand=True,
                            ),
                        ]
                    ),
                    bgcolor=background,
                    border_radius=10,
                    padding=SPACE.md,
                ),
                ft.Row(
                    [
                        ft.OutlinedButton(
                            "Reejecutar preflight" if executed else "Ejecutar preflight",
                            icon=icon(ft, "CHECKLIST"),
                            disabled=state.busy,
                            on_click=execute_preflight,
                        ),
                        run_button,
                    ],
                    wrap=True,
                ),
            ],
            spacing=SPACE.lg,
        ),
    )
    safeguards = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    (
                        f"Resultado vigente · {checked_period}"
                        if executed
                        else f"Preflight pendiente · {_normalized_period(state.period)}"
                    ),
                    (
                        "PASS y WARNING permiten continuar; únicamente FAIL bloquea."
                        if executed
                        else "Todavía no se ha ejecutado una validación para este período."
                    ),
                    "SECURITY",
                ),
                *_preflight_rows(ft, state),
            ],
            spacing=SPACE.md,
        ),
    )
    return _page(
        ft,
        "Ejecutar",
        "Selección guiada de contrato y período, con preflight explícito.",
        [form, safeguards],
    )


def _stage_display_status(status: str) -> tuple[str, str]:
    normalized = str(status or "PENDING").upper()
    if normalized in {"SKIPPED", "DEFERRED", "DIFERIDO"}:
        return (
            "DIFERIDO",
            "Se ejecuta durante la finalización de la corrida sellada.",
        )
    if normalized == "REUSED":
        return ("REUTILIZADO", "Se reutilizó evidencia equivalente vigente.")
    return (normalized, "")


def _nested_value(
    payload: Mapping[str, Any],
    *keys: str,
    default: object = None,
) -> object:
    mappings: list[Mapping[str, Any]] = [payload]
    for name in ("workflow", "record", "manifest", "artifacts"):
        value = payload.get(name)
        if isinstance(value, Mapping):
            mappings.append(value)
    for mapping in mappings:
        for key in keys:
            value = mapping.get(key)
            if value not in (None, ""):
                return value
    return default


def _format_dvc(value: object) -> str:
    try:
        number = float(str(value))
    except (TypeError, ValueError):
        return "—"
    return f"US$ {number:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _completion_card(
    ft: Any,
    state: GuiState,
    cb: ViewCallbacks,
) -> Any | None:
    if state.operation_phase.value not in {
        "COMPLETED",
        "WARNING",
        "FAILED",
    }:
        return None

    result = state.last_result
    selected = state.selected_run
    run_id = str(
        _nested_value(
            result,
            "run_id",
            "child_run_id",
            default=selected.get("run_id") or state.selected_run_id,
        )
        or ""
    )
    dvc = _nested_value(
        result,
        "dvc_total_usd",
        "dvc",
        default=selected.get("dvc_total_usd"),
    )
    published = bool(
        _nested_value(
            result,
            "published",
            default=selected.get("published", False),
        )
    ) or str(selected.get("publication_status") or "").upper() in {
        "PUBLISHED",
        "PASS",
        "VERIFIED",
    }
    package_ready = str(
        selected.get("package_status") or _nested_value(result, "package_status", default="")
    ).upper() in {"PASS", "VERIFIED", "COMPLETED"}

    status = state.operation_phase.value
    details: list[Any] = [
        _check_row(
            ft,
            "Estado",
            state.operation_message,
            status,
        )
    ]
    if run_id:
        details.append(
            _check_row(
                ft,
                "Corrida",
                run_id,
                "PASS" if status != "FAILED" else "FAIL",
            )
        )
    if dvc not in (None, ""):
        details.append(
            _check_row(
                ft,
                "DVC total mensual",
                _format_dvc(dvc),
                "PASS",
            )
        )

    buttons: list[Any] = []

    def show_results(_: Any) -> None:
        cb.select_run(run_id)
        cb.navigate(GuiRoute.RESULTS)

    if run_id:
        buttons.extend(
            [
                ft.FilledButton(
                    "Ver resultados",
                    icon=icon(ft, "BAR_CHART"),
                    on_click=show_results,
                ),
                ft.OutlinedButton(
                    "Abrir reporte técnico",
                    icon=icon(ft, "DESCRIPTION"),
                    tooltip=("Reporte técnico de cálculo. No es el entregable oficial publicable."),
                    on_click=lambda _: cb.execute(
                        GuiOperation.RUNS_OPEN,
                        {
                            "period": state.period,
                            "selector": run_id,
                            "artifact": "technical",
                        },
                    ),
                ),
            ]
        )
        if not published:
            buttons.append(
                ft.OutlinedButton(
                    "Finalizar corrida",
                    icon=icon(ft, "FACT_CHECK"),
                    tooltip=(
                        "Valida economía y performance, determina elegibilidad, "
                        "publica y genera el package oficial."
                    ),
                    on_click=lambda _: cb.execute(
                        GuiOperation.FINALIZE_RUN,
                        {
                            "period": state.period,
                            "run_id": run_id,
                        },
                    ),
                )
            )
        buttons.append(
            ft.OutlinedButton(
                "Abrir informe oficial",
                icon=icon(ft, "TABLE_VIEW"),
                disabled=not published,
                tooltip=(
                    "Disponible después de finalizar y publicar la corrida."
                    if not published
                    else "Informe oficial publicable."
                ),
                on_click=(
                    None
                    if not published
                    else lambda _: cb.execute(
                        GuiOperation.RUNS_OPEN,
                        {
                            "period": state.period,
                            "selector": "published",
                            "artifact": "official",
                        },
                    )
                ),
            )
        )
        buttons.append(
            ft.OutlinedButton(
                "Abrir package oficial",
                icon=icon(ft, "ARCHIVE"),
                disabled=not package_ready,
                tooltip=(
                    "Disponible después de verificar el package oficial."
                    if not package_ready
                    else "Package oficial verificado."
                ),
                on_click=(
                    None
                    if not package_ready
                    else lambda _: cb.execute(
                        GuiOperation.RUNS_OPEN,
                        {
                            "period": state.period,
                            "selector": "published",
                            "artifact": "package",
                        },
                    )
                ),
            )
        )

    return section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    ("Ejecución finalizada" if status != "FAILED" else "Ejecución con error"),
                    (
                        "El reporte técnico no reemplaza el informe oficial. "
                        "La publicación se habilita después de la finalización."
                    ),
                    "TASK_ALT" if status != "FAILED" else "ERROR_OUTLINE",
                ),
                *details,
                ft.Row(buttons, wrap=True, spacing=SPACE.sm),
            ],
            spacing=SPACE.md,
        ),
    )


def _progress(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    progress = section_card(
        ft,
        ft.Column(
            [
                ft.Row(
                    [
                        ft.ProgressRing(
                            width=28,
                            height=28,
                            stroke_width=3,
                            visible=state.busy,
                        ),
                        ft.Column(
                            [
                                ft.Text(
                                    (
                                        "Operación completada"
                                        if state.operation_phase.value in {"COMPLETED", "WARNING"}
                                        else "Operación con error"
                                        if state.operation_phase.value == "FAILED"
                                        else f"Ejecutando {state.operation or 'operación'}"
                                    ),
                                    size=18,
                                    weight=ft.FontWeight.W_600,
                                ),
                                ft.Text(
                                    state.operation_message,
                                    size=12,
                                    color=PALETTE.ink_muted,
                                ),
                            ],
                            spacing=2,
                            expand=True,
                        ),
                        status_badge(
                            ft,
                            state.operation_phase.value,
                            state.operation_phase.value,
                        ),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.ProgressBar(
                    value=state.progress,
                    height=8,
                    border_radius=8,
                ),
                ft.Row(
                    [
                        ft.Text(
                            f"{state.progress:.0%}",
                            size=12,
                            color=PALETTE.ink_muted,
                        ),
                        ft.Container(expand=True),
                        ft.OutlinedButton(
                            "Solicitar cancelación",
                            icon=icon(ft, "STOP_CIRCLE"),
                            disabled=not state.busy,
                            on_click=lambda _: cb.cancel(),
                        ),
                    ]
                ),
            ],
            spacing=SPACE.md,
        ),
    )

    stage_rows: list[Any] = []
    for stage in state.stages:
        displayed, deferred_detail = _stage_display_status(stage.status)
        detail = deferred_detail or stage.detail or "Sin detalle adicional."
        stage_rows.append(
            _check_row(
                ft,
                stage.label,
                detail,
                displayed,
            )
        )
    if not stage_rows:
        stage_rows.append(
            ft.Text(
                "Las etapas aparecerán cuando el núcleo emita eventos.",
                color=PALETTE.ink_muted,
            )
        )
    timeline = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Etapas",
                    ("Cada etapa cambia de estado cuando aparece su artefacto verificable."),
                    "TIMELINE",
                ),
                *stage_rows,
            ],
            spacing=SPACE.md,
        ),
    )

    log_lines = list(state.logs[-250:])
    log_content: list[Any] = (
        [
            ft.Text(
                line,
                size=12,
                selectable=True,
                font_family="Consolas",
                color="#E6EDF3",
            )
            for line in log_lines
        ]
        if log_lines
        else [
            ft.Text(
                "Esperando eventos del núcleo...",
                size=12,
                font_family="Consolas",
                color="#94A3B8",
            )
        ]
    )
    logs = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Log operacional",
                    (
                        "Eventos incrementales resumidos. El log técnico "
                        "completo permanece en disco."
                    ),
                    "TERMINAL",
                ),
                ft.Container(
                    content=ft.Column(
                        log_content,
                        spacing=4,
                        scroll=ft.ScrollMode.AUTO,
                    ),
                    bgcolor="#0D1722",
                    border_radius=12,
                    padding=SPACE.md,
                    height=260,
                ),
            ],
            spacing=SPACE.sm,
        ),
    )

    controls: list[Any] = [progress, timeline]
    if state.incidents:
        controls.append(
            section_card(
                ft,
                ft.Column(
                    [
                        _section_header(
                            ft,
                            "Advertencias e incidencias",
                            ("WARNING no bloquea por sí solo; FAIL impide continuar."),
                            "ERROR_OUTLINE",
                        ),
                        *[
                            _check_row(
                                ft,
                                incident.code,
                                (f"{incident.message} Acción: {incident.action}"),
                                incident.severity.value,
                            )
                            for incident in state.incidents
                        ],
                    ],
                    spacing=SPACE.md,
                ),
            )
        )
    completion = _completion_card(ft, state, cb)
    if completion is not None:
        controls.append(completion)
    controls.append(logs)
    return _page(
        ft,
        "Progreso",
        (
            "Seguimiento incremental, resultado y acciones sobre la corrida "
            "sin bloquear la interfaz."
        ),
        controls,
    )


def _runs(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    draft_period = state.period

    def remember_period(event: Any) -> None:
        nonlocal draft_period
        draft_period = str(event.control.value or "").strip()

    def refresh_runs(_: Any) -> None:
        selected_period = _normalized_period(draft_period)
        if selected_period != state.period:
            cb.set_period(selected_period)
        cb.execute(
            GuiOperation.RUNS_LIST,
            {
                "period": selected_period,
                "contract_id": state.contract_id,
            },
        )

    toolbar = section_card(
        ft,
        ft.Row(
            [
                ft.TextField(
                    label="Período",
                    value=state.period,
                    hint_text="YYYY-MM",
                    width=180,
                    on_change=remember_period,
                ),
                ft.FilledButton(
                    "Actualizar",
                    icon=icon(ft, "REFRESH"),
                    on_click=refresh_runs,
                ),
                status_badge(
                    ft,
                    f"{len(state.runs)} corridas",
                    "PASS" if state.runs else "PENDING",
                ),
            ],
            spacing=SPACE.md,
            wrap=True,
        ),
    )
    listing = section_card(
        ft,
        ft.Column(
            [
                _section_header(ft, "Catálogo", "latest · current · published", "HISTORY"),
                *[_run_row(ft, row, cb) for row in state.runs],
                ft.Text(
                    "No existen corridas para este período.",
                    visible=not state.runs,
                    color=PALETTE.ink_muted,
                ),
            ],
            spacing=SPACE.sm,
        ),
    )
    return _page(
        ft,
        "Corridas",
        "Catálogo humano con vínculo al run técnico, publicación y package.",
        [toolbar, listing],
    )


def _results(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    result = state.selected_run or state.results
    if not result:
        empty = section_card(
            ft,
            ft.Column(
                [
                    _section_header(
                        ft,
                        "Sin corrida seleccionada",
                        (
                            "Seleccione una corrida o cargue el alias current "
                            "para revisar resultados."
                        ),
                        "INFO",
                    ),
                    ft.FilledButton(
                        "Cargar corrida actual",
                        icon=icon(ft, "REFRESH"),
                        on_click=lambda _: cb.execute(
                            GuiOperation.RUNS_SHOW,
                            _preferred_result_payload(state),
                        ),
                    ),
                ],
                spacing=SPACE.md,
            ),
        )
        return _page(
            ft,
            "Resultados",
            "MA, DVC, desglose CNE y artefactos de la corrida.",
            [empty],
        )

    run_id = str(result.get("run_id") or state.selected_run_id or "current")
    aliases_value = result.get("aliases")
    aliases = (
        {str(item).lower() for item in aliases_value}
        if isinstance(aliases_value, (list, tuple, set))
        else {
            item.strip().lower()
            for item in str(result.get("alias") or "").split(",")
            if item.strip()
        }
    )
    published = bool(result.get("published")) or "published" in aliases
    package_status = str(result.get("package_status") or result.get("package") or "").upper()
    package_ready = package_status in {
        "PASS",
        "VERIFIED",
        "COMPLETED",
    }
    publicable = bool(result.get("publicable"))

    summary = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Resumen de la corrida",
                    run_id,
                    "ASSESSMENT",
                ),
                _check_row(
                    ft,
                    "Cálculo",
                    str(result.get("calculation_status") or result.get("status") or "—"),
                    str(result.get("calculation_status") or result.get("status") or "PENDING"),
                ),
                _check_row(
                    ft,
                    "DVC total mensual",
                    _format_dvc(result.get("dvc_total_usd")),
                    ("PASS" if result.get("dvc_total_usd") is not None else "PENDING"),
                ),
                _check_row(
                    ft,
                    "Validación económica",
                    str(result.get("economic_status") or "Pendiente"),
                    str(result.get("economic_status") or "PENDING"),
                ),
                _check_row(
                    ft,
                    "Elegibilidad y publicación",
                    (
                        "Publicado y package verificado"
                        if published and package_ready
                        else "Publicable; falta finalizar/publicar"
                        if publicable
                        else "Aún no publicable"
                    ),
                    (
                        "PASS"
                        if published and package_ready
                        else "WARNING"
                        if publicable
                        else "PENDING"
                    ),
                ),
            ],
            spacing=SPACE.md,
        ),
    )

    actions = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Artefactos y siguiente acción",
                    (
                        "El reporte técnico permite revisar el cálculo; "
                        "no es el entregable oficial publicable."
                    ),
                    "FOLDER_OPEN",
                ),
                ft.Row(
                    [
                        ft.OutlinedButton(
                            "Abrir reporte técnico",
                            icon=icon(ft, "DESCRIPTION"),
                            tooltip=(
                                "Reporte técnico de cálculo. No es el informe oficial publicable."
                            ),
                            on_click=lambda _: cb.execute(
                                GuiOperation.RUNS_OPEN,
                                {
                                    "period": state.period,
                                    "selector": run_id,
                                    "artifact": "technical",
                                },
                            ),
                        ),
                        ft.FilledButton(
                            "Finalizar corrida",
                            icon=icon(ft, "FACT_CHECK"),
                            disabled=published,
                            tooltip=(
                                "Ya existe una publicación oficial."
                                if published
                                else (
                                    "Ejecuta validación económica, performance, "
                                    "elegibilidad, publicación y package."
                                )
                            ),
                            on_click=(
                                None
                                if published
                                else lambda _: cb.execute(
                                    GuiOperation.FINALIZE_RUN,
                                    {
                                        "period": state.period,
                                        "run_id": run_id,
                                    },
                                )
                            ),
                        ),
                        ft.OutlinedButton(
                            "Abrir informe oficial",
                            icon=icon(ft, "TABLE_VIEW"),
                            disabled=not published,
                            tooltip=(
                                "Disponible después de finalizar y publicar."
                                if not published
                                else "Informe oficial publicable."
                            ),
                            on_click=(
                                None
                                if not published
                                else lambda _: cb.execute(
                                    GuiOperation.RUNS_OPEN,
                                    {
                                        "period": state.period,
                                        "selector": "published",
                                        "artifact": "official",
                                    },
                                )
                            ),
                        ),
                        ft.OutlinedButton(
                            "Abrir package oficial",
                            icon=icon(ft, "ARCHIVE"),
                            disabled=not package_ready,
                            tooltip=(
                                "Disponible cuando el package esté verificado."
                                if not package_ready
                                else "Package oficial verificado."
                            ),
                            on_click=(
                                None
                                if not package_ready
                                else lambda _: cb.execute(
                                    GuiOperation.RUNS_OPEN,
                                    {
                                        "period": state.period,
                                        "selector": "published",
                                        "artifact": "package",
                                    },
                                )
                            ),
                        ),
                    ],
                    wrap=True,
                    spacing=SPACE.sm,
                ),
            ],
            spacing=SPACE.md,
        ),
    )

    controls: list[Any] = [summary, actions]
    if state.cne_rows:
        controls.append(
            section_card(
                ft,
                ft.Column(
                    [
                        _section_header(
                            ft,
                            "Desglose CNE",
                            (f"{len(state.cne_rows)} registros contractuales disponibles."),
                            "TABLE_ROWS",
                        ),
                        *[_mapping_view(ft, dict(row)) for row in state.cne_rows[:25]],
                    ],
                    spacing=SPACE.sm,
                ),
            )
        )
    controls.append(
        section_card(
            ft,
            ft.Column(
                [
                    _section_header(
                        ft,
                        "Provenance y rutas",
                        "Detalle auditable de la corrida seleccionada.",
                        "FINGERPRINT",
                    ),
                    _mapping_view(ft, dict(result)),
                ],
                spacing=SPACE.sm,
            ),
        )
    )
    return _page(
        ft,
        "Resultados",
        ("DVC mensual, lifecycle y diferencia entre reporte técnico, informe oficial y package."),
        controls,
    )


def _publications(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    run_id = state.selected_run_id or "current"
    lifecycle = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Finalización guiada",
                    "verify → validate → eligibility → publish → package → verify",
                    "VERIFIED",
                ),
                ft.Text(f"Corrida: {run_id}", selectable=True, color=PALETTE.ink_muted),
                ft.Row(
                    [
                        ft.FilledButton(
                            "Finalizar corrida",
                            icon=icon(ft, "TASK_ALT"),
                            disabled=state.busy,
                            on_click=lambda _: cb.execute(
                                GuiOperation.FINALIZE_RUN,
                                {
                                    "period": state.period,
                                    "run_id": run_id,
                                    "contract_id": state.contract_id,
                                },
                            ),
                        ),
                        ft.OutlinedButton(
                            "Finalizar rango",
                            icon=icon(ft, "DATE_RANGE"),
                            disabled=state.busy,
                            on_click=lambda _: cb.execute(
                                GuiOperation.FINALIZE_RANGE,
                                {
                                    "start_period": state.period,
                                    "end_period": state.end_period,
                                    "contract_id": state.contract_id,
                                },
                            ),
                        ),
                    ],
                    wrap=True,
                ),
            ],
            spacing=SPACE.lg,
        ),
    )
    status = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Estado oficial",
                    "Publicación y package permanecen separados del run técnico",
                    "PUBLISH",
                ),
                _mapping_view(ft, state.publications or state.selected_run),
            ],
            spacing=SPACE.md,
        ),
    )
    return _page(
        ft,
        "Publicaciones",
        "Camino único e idempotente desde la corrida validada al package.",
        [lifecycle, status],
    )


def _preferred_dashboard_run(
    runs: tuple[Mapping[str, Any], ...],
) -> Mapping[str, Any]:
    for alias in ("current", "published", "latest"):
        for item in runs:
            raw = item.get("aliases")
            aliases = (
                {str(value).strip().lower() for value in raw}
                if isinstance(raw, (list, tuple, set))
                else {
                    value.strip().lower()
                    for value in str(item.get("alias") or "").split(",")
                    if value.strip()
                }
            )
            if alias in aliases:
                return item
    return runs[0] if runs else {}


def _display_period(run: Mapping[str, Any], fallback: str) -> str:
    raw = str(run.get("period") or run.get("periodo") or fallback)
    compact = raw.replace("-", "")
    if len(compact) == 6 and compact.isdigit():
        return f"{compact[:4]}-{compact[4:]}"
    return raw


def _preferred_result_payload(state: GuiState) -> dict[str, str]:
    run = _preferred_dashboard_run(state.runs)
    period = _display_period(run, state.period)
    selector = str(run.get("run_id") or "current")
    return {"period": period, "selector": selector}


def _format_period(value: object) -> str:
    raw = str(value or "").strip()
    compact = raw.replace("-", "")
    if len(compact) == 6 and compact.isdigit():
        return f"{compact[:4]}-{compact[4:]}"
    return raw


def _shift_period(value: str, months: int) -> str:
    compact = value.replace("-", "")
    if len(compact) != 6 or not compact.isdigit():
        return ""
    year = int(compact[:4])
    month = int(compact[4:])
    index = year * 12 + (month - 1) + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _diagnostic_detail(item: Mapping[str, Any], current_period: str) -> str:
    detail = str(item.get("detail") or item.get("message") or item.get("result") or "Sin detalle.")
    check_id = str(item.get("check_id") or item.get("control") or item.get("code") or "")
    status = str(item.get("status") or "").upper()
    if check_id != "cpi.supply_coverage" or status not in {"WARNING", "WARN"}:
        return detail

    details = item.get("details")
    mapping = details if isinstance(details, Mapping) else {}
    latest = _format_period(mapping.get("latest_calculable_period"))
    first_unavailable = _format_period(mapping.get("first_unavailable_period"))
    selected = _format_period(current_period)

    parts = [detail, "Esta advertencia describe cobertura futura; no es un FAIL del mes actual."]
    if latest:
        if not first_unavailable:
            first_unavailable = _shift_period(latest, 1)
        parts.append(f"Puede ejecutar hasta {latest} inclusive con la serie CPI disponible.")
        if first_unavailable:
            parts.append(
                f"Desde {first_unavailable}, el preflight bloqueará el cálculo hasta incorporar nuevos CPI."
            )
        if selected:
            selected_compact = selected.replace("-", "")
            latest_compact = latest.replace("-", "")
            if selected_compact <= latest_compact:
                parts.append(f"Período seleccionado {selected}: habilitado por cobertura CPI.")
            else:
                parts.append(f"Período seleccionado {selected}: requiere nuevos CPI.")
    else:
        parts.append(
            f"Para {selected or 'el período seleccionado'}, la decisión ejecutable la entrega el preflight; "
            "si el preflight no contiene FAIL, puede continuar."
        )
    return " ".join(parts)


def _status_controls(
    payload: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ...]:
    for key in ("controls", "checks", "items"):
        value = payload.get(key)
        if isinstance(value, (list, tuple)):
            return tuple(item for item in value if isinstance(item, Mapping))
    return ()


def _diagnostics(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    del cb
    doctor = state.diagnostics.get("doctor")
    config = state.diagnostics.get("config")
    workspace = state.diagnostics.get("workspace")
    doctor_map = doctor if isinstance(doctor, Mapping) else {}
    config_map = config if isinstance(config, Mapping) else {}
    workspace_map = workspace if isinstance(workspace, Mapping) else {}

    controls: list[Any] = []
    for title, payload, icon_name in (
        ("Entorno y filesystem", doctor_map, "HEALTH_AND_SAFETY"),
        ("Configuración contractual", config_map, "SETTINGS"),
    ):
        rows = _status_controls(payload)
        content: list[Any] = [
            _section_header(
                ft,
                title,
                ("PASS permite continuar; WARNING requiere revisión; FAIL bloquea."),
                icon_name,
            )
        ]
        if rows:
            for item in rows:
                status = str(item.get("status") or "PENDING")
                detail = _diagnostic_detail(item, state.period)
                action = str(item.get("recommended_action") or item.get("action") or "")
                if action:
                    detail = f"{detail} Acción: {action}"
                content.append(
                    _check_row(
                        ft,
                        str(
                            item.get("check_id")
                            or item.get("control")
                            or item.get("code")
                            or "Control"
                        ),
                        detail,
                        status,
                    )
                )
        else:
            content.append(_mapping_view(ft, dict(payload)))
        controls.append(
            section_card(
                ft,
                ft.Column(content, spacing=SPACE.md),
            )
        )

    prepared = workspace_map.get("prepared")
    workspace_status = str(
        workspace_map.get("status")
        or ("WARNING" if prepared is False else "PASS" if workspace_map.get("root") else "WARNING")
    )
    controls.append(
        section_card(
            ft,
            ft.Column(
                [
                    _section_header(
                        ft,
                        "Workspace operacional",
                        ("Runs, logs, publicaciones y packages se guardan fuera del repositorio."),
                        "FOLDER_OPEN",
                    ),
                    _check_row(
                        ft,
                        "Estado",
                        (
                            "Carpetas preparadas y escritura validada"
                            if workspace_status.upper() == "PASS"
                            else (
                                "Ruta configurada; falta preparar sus carpetas."
                                if prepared is False
                                else "Revise o prepare el workspace"
                            )
                        ),
                        workspace_status,
                    ),
                    _mapping_view(ft, dict(workspace_map)),
                ],
                spacing=SPACE.md,
            ),
        )
    )
    return _page(
        ft,
        "Diagnóstico",
        "Controles accionables del entorno, configuración y workspace.",
        controls,
    )


def _about(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    del cb
    data = state.application_info
    version = str(data.get("version") or "—")
    package_version = str(data.get("package_version") or "—")
    commit = str(data.get("git_short_commit") or data.get("git_commit") or "—")
    branch = str(data.get("git_branch") or "—")
    dirty = bool(data.get("git_dirty", False))
    card = section_card(
        ft,
        ft.Column(
            [
                ft.Icon(icon(ft, "ELECTRIC_BOLT"), size=54, color=PALETTE.electric),
                ft.Text(
                    "MA/DVC · Licitaciones de suministro",
                    size=24,
                    weight=ft.FontWeight.W_700,
                ),
                ft.Text(
                    f"Versión {version} · paquete {package_version}",
                    color=PALETTE.ink_muted,
                    selectable=True,
                ),
                ft.Divider(),
                _check_row(
                    ft,
                    "Núcleo compartido",
                    "CLI Typer/Rich y GUI Flet consumen AppFacade",
                    "PASS",
                ),
                _check_row(
                    ft,
                    "Provenance Git",
                    f"Commit {commit} · rama {branch}",
                    "WARNING" if dirty else "PASS",
                ),
                _check_row(
                    ft,
                    "Workspace operacional",
                    str(data.get("workspace_root") or "No disponible"),
                    "PASS" if data.get("workspace_root") else "WARNING",
                ),
                _mapping_view(
                    ft,
                    {
                        "project_root": data.get("project_root") or "—",
                        "contract_id": data.get("contract_id") or "—",
                        "git_commit": data.get("git_commit") or "—",
                        "git_dirty": dirty,
                    },
                ),
            ],
            spacing=SPACE.md,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )
    return _page(
        ft,
        "Acerca de",
        "Versión, commit, workspace y responsabilidad humana.",
        [card],
    )


def _section_header(ft: Any, title: str, subtitle: str, icon_name: str) -> Any:
    return ft.Row(
        [
            ft.Icon(icon(ft, icon_name), color=PALETTE.electric),
            ft.Column(
                [
                    ft.Text(title, size=18, weight=ft.FontWeight.W_600),
                    ft.Text(subtitle, size=12, color=PALETTE.ink_muted),
                ],
                spacing=1,
                expand=True,
            ),
        ],
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def _check_row(
    ft: Any,
    label: str,
    detail: str,
    status: str,
    *,
    badge_label: str | None = None,
) -> Any:
    foreground, background = status_tone(status)
    return ft.Container(
        content=ft.Row(
            [
                ft.Container(
                    ft.Icon(
                        icon(
                            ft,
                            "CHECK_CIRCLE"
                            if status.upper() in {"PASS", "COMPLETED", "VALID"}
                            else "RADIO_BUTTON_UNCHECKED",
                        ),
                        color=foreground,
                        size=20,
                    ),
                    width=36,
                    height=36,
                    bgcolor=background,
                    border_radius=10,
                    alignment=ft.Alignment.CENTER,
                ),
                ft.Column(
                    [
                        ft.Text(label, weight=ft.FontWeight.W_600),
                        ft.Text(detail, size=12, color=PALETTE.ink_muted),
                    ],
                    spacing=1,
                    expand=True,
                ),
                status_badge(ft, badge_label or status, status),
            ]
        ),
        padding=SPACE.sm,
        border_radius=10,
    )


def _run_row(ft: Any, row: Mapping[str, Any], cb: ViewCallbacks) -> Any:
    run_id = str(row.get("run_id") or row.get("id") or "")
    period = str(row.get("period") or row.get("periodo") or "—")
    status = str(
        row.get("calculation_status") or row.get("status") or row.get("run_status") or "PENDING"
    )
    aliases = row.get("aliases") or []
    alias_text = (
        ", ".join(map(str, aliases)) if isinstance(aliases, (list, tuple)) else str(aliases)
    )
    dvc_total = row.get("dvc_total_usd")
    detail_parts = []
    if dvc_total not in {None, ""}:
        detail_parts.append(f"DVC {_money(dvc_total)}")
    if alias_text:
        detail_parts.append(alias_text)
    detail_parts.append(str(row.get("next_action") or "Revisar corrida"))
    detail_text = " · ".join(detail_parts)

    def open_detail(_: Any) -> None:
        cb.select_run(run_id)
        cb.navigate(GuiRoute.RESULTS)

    return ft.Container(
        content=ft.Row(
            [
                ft.Container(
                    ft.Icon(icon(ft, "DATA_OBJECT"), color=PALETTE.electric),
                    width=40,
                    height=40,
                    bgcolor=PALETTE.electric_container,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                ),
                ft.Column(
                    [
                        ft.Text(
                            f"{period} · {run_id or 'sin run_id'}",
                            weight=ft.FontWeight.W_600,
                            selectable=True,
                        ),
                        ft.Text(
                            detail_text,
                            size=12,
                            color=PALETTE.ink_muted,
                        ),
                    ],
                    spacing=1,
                    expand=True,
                ),
                status_badge(ft, status, status),
                ft.IconButton(
                    icon=icon(ft, "CHEVRON_RIGHT"),
                    tooltip="Abrir detalle",
                    on_click=open_detail,
                ),
            ]
        ),
        padding=SPACE.sm,
        border=ft.Border.all(1, PALETTE.outline),
        border_radius=12,
    )


def _data_row(ft: Any, row: Mapping[str, Any]) -> Any:
    preferred = (
        "concesionaria",
        "concesionaria_id",
        "codigo_contrato_cne",
        "suministrador",
        "dvc_total_usd",
        "energia_equivalente_total_mwh",
    )
    keys = [key for key in preferred if key in row] or list(row)[:6]
    return ft.Container(
        content=ft.ResponsiveRow(
            [
                ft.Container(
                    ft.Column(
                        [
                            ft.Text(
                                key.replace("_", " ").title(), size=10, color=PALETTE.ink_muted
                            ),
                            ft.Text(str(row.get(key, "—")), size=12, selectable=True),
                        ],
                        spacing=1,
                    ),
                    col={"sm": 12, "md": 6, "lg": 2},
                )
                for key in keys
            ],
            spacing=SPACE.sm,
            run_spacing=SPACE.sm,
        ),
        padding=SPACE.md,
        border=ft.Border.only(bottom=ft.BorderSide(1, PALETTE.outline)),
    )


def _mapping_view(ft: Any, data: Mapping[str, Any]) -> Any:
    rows = []
    for key, value in list(data.items())[:20]:
        if isinstance(value, (dict, list, tuple)):
            value = f"{len(value)} elementos" if hasattr(value, "__len__") else type(value).__name__
        rows.append(
            ft.Row(
                [
                    ft.Text(key.replace("_", " ").title(), width=220, color=PALETTE.ink_muted),
                    ft.Text(str(value), selectable=True, expand=True),
                ]
            )
        )
    return ft.Column(
        rows or [ft.Text("Sin información disponible", color=PALETTE.ink_muted)], spacing=SPACE.sm
    )


def _execution_payload(state: GuiState) -> Mapping[str, Any]:
    return _execution_payload_values(
        state,
        contract_id=state.contract_id,
        period=state.period,
        end_period=state.end_period,
    )


def _artifact_payload(state: GuiState, artifact: str) -> Mapping[str, Any]:
    return {
        "contract_id": state.contract_id,
        "period": state.period,
        "selector": state.selected_run_id or "current",
        "artifact": artifact,
    }


def _display(data: Mapping[str, Any], *keys: str, default: Any = "—") -> Any:
    for key in keys:
        if key in data and data[key] is not None and data[key] != "":
            return data[key]
    metrics = data.get("metrics")
    if isinstance(metrics, Mapping):
        for key in keys:
            if key in metrics and metrics[key] is not None and metrics[key] != "":
                return metrics[key]
    return default


def _money(value: Any) -> str:
    try:
        return f"{float(value):,.0f} US$".replace(",", ".")
    except (TypeError, ValueError):
        return str(value)


def _number(value: Any, decimals: int) -> str:
    try:
        return f"{float(value):,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return str(value)
