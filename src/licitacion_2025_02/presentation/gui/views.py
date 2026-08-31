"""Vistas Flet construidas exclusivamente desde ``GuiState``."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .data_preview import paginate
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
    latest = state.runs[0] if state.runs else {}
    dvc = _display(latest, "dvc_total_usd", "dvc", default="—")
    latest_status = str(latest.get("status") or latest.get("run_status") or "Sin corrida")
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
                    value=state.period,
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


def _preflight_rows(ft: Any, state: GuiState) -> list[Any]:
    if state.operation == GuiOperation.PLAN.value and state.operation_phase.value == "FAILED":
        return [
            _check_row(
                ft,
                "Preflight bloqueado",
                state.operation_message,
                "FAIL",
            )
        ]

    result = state.preflight
    if not result:
        return [
            _check_row(
                ft,
                "Configuración contractual",
                "Se validará al ejecutar preflight",
                "PENDING",
            ),
            _check_row(
                ft,
                "Inputs y referencias",
                "Incluye cobertura semántica de FR y pérdidas",
                "PENDING",
            ),
            _check_row(
                ft,
                "Workspace escribible",
                "Outputs fuera del código fuente",
                "PENDING",
            ),
            _check_row(
                ft,
                "Operación única",
                "No se permiten dos ejecuciones productivas simultáneas",
                "PASS",
            ),
        ]

    status = str(
        result.get("preflight_status")
        or result.get("status")
        or ("PASS" if result.get("passed") is True else "PENDING")
    ).upper()
    rows = [
        _check_row(
            ft,
            "Resultado del preflight",
            "Listo para ejecutar" if status == "PASS" else "Revise los controles bloqueados",
            status,
        )
    ]
    raw_checks = result.get("preflight_checks")
    if isinstance(raw_checks, (list, tuple)):
        for raw in raw_checks:
            if not isinstance(raw, Mapping):
                continue
            rows.append(
                _check_row(
                    ft,
                    str(raw.get("check_id") or "Control"),
                    str(raw.get("message") or "Sin detalle"),
                    str(raw.get("status") or "PENDING"),
                )
            )
    return rows


def _execute(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    form = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft, "Nueva ejecución", "Preflight antes de cualquier cálculo", "PLAY_CIRCLE"
                ),
                ft.ResponsiveRow(
                    [
                        ft.TextField(
                            label="Contrato",
                            value=state.contract_id,
                            prefix_icon=icon(ft, "DESCRIPTION"),
                            on_change=lambda event: cb.set_contract(event.control.value),
                            col={"sm": 12, "md": 6},
                        ),
                        ft.TextField(
                            label="Período inicial",
                            value=state.period,
                            hint_text="YYYY-MM",
                            prefix_icon=icon(ft, "CALENDAR_MONTH"),
                            on_change=lambda event: cb.set_period(event.control.value),
                            col={"sm": 12, "md": 3},
                        ),
                        ft.TextField(
                            label="Período final",
                            value=state.end_period,
                            hint_text="Igual al inicial para un mes",
                            prefix_icon=icon(ft, "DATE_RANGE"),
                            on_change=lambda event: cb.set_end_period(event.control.value),
                            col={"sm": 12, "md": 3},
                        ),
                    ],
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
                    "Recalcular crea una corrida nueva e inmutable. Reanudar aplica solo a rangos y conserva los meses ya completados.",
                    size=12,
                    color=PALETTE.ink_muted,
                ),
                ft.Row(
                    [
                        ft.OutlinedButton(
                            "Ejecutar preflight",
                            icon=icon(ft, "CHECKLIST"),
                            disabled=state.busy,
                            on_click=lambda _: cb.execute(
                                GuiOperation.PLAN, _execution_payload(state)
                            ),
                        ),
                        ft.FilledButton(
                            "Ejecutar período"
                            if state.period == state.end_period
                            else "Ejecutar rango",
                            icon=icon(ft, "PLAY_ARROW"),
                            disabled=state.busy,
                            on_click=lambda _: cb.execute(
                                GuiOperation.RUN
                                if state.period == state.end_period
                                else GuiOperation.RUN_RANGE,
                                _execution_payload(state),
                            ),
                        ),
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
                    "Controles previos",
                    "El resultado real del preflight queda visible y bloquea el cálculo",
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


def _progress(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    progress = section_card(
        ft,
        ft.Column(
            [
                ft.Row(
                    [
                        ft.ProgressRing(width=32, height=32, stroke_width=3, visible=state.busy),
                        ft.Column(
                            [
                                ft.Text(
                                    state.operation_message, size=19, weight=ft.FontWeight.W_600
                                ),
                                ft.Text(
                                    state.operation or "Sin operación activa",
                                    size=12,
                                    color=PALETTE.ink_muted,
                                ),
                            ],
                            spacing=2,
                            expand=True,
                        ),
                        status_badge(ft, state.operation_phase.value, state.operation_phase.value),
                    ]
                ),
                ft.ProgressBar(value=state.progress, height=8, border_radius=8),
                ft.Row(
                    [
                        ft.Text(f"{state.progress:.0%}", size=12, color=PALETTE.ink_muted),
                        ft.Container(expand=True),
                        ft.OutlinedButton(
                            "Solicitar cancelación",
                            icon=icon(ft, "STOP_CIRCLE_OUTLINED"),
                            disabled=not state.busy,
                            on_click=lambda _: cb.cancel(),
                        ),
                    ]
                ),
            ],
            spacing=SPACE.lg,
        ),
    )
    timeline = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft, "Etapas", "Progreso estructurado del núcleo compartido", "TIMELINE"
                ),
                *[
                    _check_row(ft, stage.label, stage.detail or stage.key, stage.status)
                    for stage in state.stages
                ],
                ft.Text(
                    "Las etapas aparecerán cuando el núcleo emita eventos.",
                    visible=not state.stages,
                    color=PALETTE.ink_muted,
                ),
            ],
            spacing=SPACE.md,
        ),
    )
    logs = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft,
                    "Log operacional",
                    "Vista incremental; el log técnico completo permanece en disco",
                    "TERMINAL",
                ),
                ft.Container(
                    content=ft.ListView(
                        [
                            ft.Text(
                                line,
                                size=12,
                                selectable=True,
                                font_family="Consolas",
                                color="#E6EDF3",
                            )
                            for line in state.logs[-80:]
                        ],
                        spacing=4,
                        height=260,
                        auto_scroll=True,
                    ),
                    bgcolor="#101820",
                    padding=SPACE.md,
                    border_radius=12,
                ),
            ],
            spacing=SPACE.md,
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
                            "Incidencias",
                            "Errores reales y siguiente acción",
                            "ERROR_OUTLINE",
                        ),
                        *[
                            _check_row(
                                ft,
                                incident.code,
                                f"{incident.message} Acción: {incident.action}",
                                incident.severity.value,
                            )
                            for incident in state.incidents
                        ],
                    ],
                    spacing=SPACE.md,
                ),
            )
        )
    controls.append(logs)
    return _page(
        ft,
        "Progreso",
        "Una operación productiva a la vez, sin bloquear la interfaz.",
        controls,
    )


def _runs(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    toolbar = section_card(
        ft,
        ft.Row(
            [
                ft.TextField(
                    label="Período",
                    value=state.period,
                    width=180,
                    on_change=lambda event: cb.set_period(event.control.value),
                ),
                ft.FilledButton(
                    "Actualizar",
                    icon=icon(ft, "REFRESH"),
                    on_click=lambda _: cb.execute(
                        GuiOperation.RUNS_LIST,
                        {"period": state.period, "contract_id": state.contract_id},
                    ),
                ),
                ft.Container(expand=True),
                ft.Text(f"{len(state.runs)} corridas", color=PALETTE.ink_muted),
            ],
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
    data = state.results or state.selected_run or state.last_result
    dvc = _display(data, "dvc_total_usd", "dvc", "dvc_total", default="—")
    energy = _display(data, "energia_equivalente_mwh", "energy_mwh", "energy", default="—")
    price = _display(data, "precio_indexado_usd_mwh", "indexed_price", "price", default="—")
    summary = ft.ResponsiveRow(
        [
            ft.Container(
                metric_card(
                    ft,
                    label="Precio indexado",
                    value=_number(price, 6),
                    icon_name="PRICE_CHANGE",
                    helper="US$/MWh",
                ),
                col={"sm": 12, "md": 4},
            ),
            ft.Container(
                metric_card(
                    ft,
                    label="Energía equivalente",
                    value=_number(energy, 0),
                    icon_name="ELECTRIC_METER",
                    helper="MWh",
                ),
                col={"sm": 12, "md": 4},
            ),
            ft.Container(
                metric_card(
                    ft,
                    label="DVC mensual",
                    value=_money(dvc),
                    icon_name="MONETIZATION_ON",
                    helper="US$",
                    status="INFO",
                ),
                col={"sm": 12, "md": 4},
            ),
        ],
        spacing=SPACE.lg,
        run_spacing=SPACE.lg,
    )
    table = paginate(
        state.cne_rows,
        page=state.table_page,
        page_size=state.table_page_size,
        filter_text=state.filter_text,
    )
    cne = section_card(
        ft,
        ft.Column(
            [
                _section_header(
                    ft, "Desglose CNE", "Concesionaria · contrato · suministrador", "TABLE_CHART"
                ),
                ft.TextField(
                    label="Filtrar",
                    value=state.filter_text,
                    prefix_icon=icon(ft, "SEARCH"),
                    on_change=lambda event: cb.set_filter(event.control.value),
                ),
                *[_data_row(ft, row) for row in table.rows],
                ft.Row(
                    [
                        ft.IconButton(
                            icon=icon(ft, "CHEVRON_LEFT"),
                            disabled=not table.has_previous,
                            on_click=lambda _: cb.set_table_page(table.page - 1),
                        ),
                        ft.Text(
                            f"Página {table.page + 1} de {table.page_count} · {table.total_rows} filas"
                        ),
                        ft.IconButton(
                            icon=icon(ft, "CHEVRON_RIGHT"),
                            disabled=not table.has_next,
                            on_click=lambda _: cb.set_table_page(table.page + 1),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.END,
                ),
            ],
            spacing=SPACE.md,
        ),
    )
    actions = section_card(
        ft,
        ft.Row(
            [
                ft.FilledButton(
                    "Abrir informe oficial",
                    icon=icon(ft, "OPEN_IN_NEW"),
                    on_click=lambda _: cb.execute(
                        GuiOperation.RUNS_OPEN, _artifact_payload(state, "official")
                    ),
                ),
                ft.OutlinedButton(
                    "Abrir carpeta técnica",
                    icon=icon(ft, "FOLDER_OPEN"),
                    on_click=lambda _: cb.execute(
                        GuiOperation.RUNS_OPEN, _artifact_payload(state, "run")
                    ),
                ),
            ],
            wrap=True,
        ),
    )
    return _page(
        ft,
        "Resultados",
        "Resumen MA/DVC, trazabilidad y artefactos de la corrida seleccionada.",
        [summary, actions, cne],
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


def _diagnostics(ft: Any, state: GuiState, cb: ViewCallbacks) -> Any:
    cards = []
    data = state.diagnostics
    if not data:
        cards.append(
            section_card(
                ft,
                ft.Text("Ejecute el diagnóstico para revisar entorno, configuración y workspace."),
            )
        )
    else:
        for key, value in data.items():
            payload = value if isinstance(value, Mapping) else {"value": value}
            cards.append(
                section_card(
                    ft,
                    ft.Column(
                        [
                            _section_header(
                                ft,
                                key.replace("_", " ").title(),
                                "Evidencia accionable",
                                "FACT_CHECK",
                            ),
                            _mapping_view(ft, payload),
                        ],
                        spacing=SPACE.md,
                    ),
                )
            )
    toolbar = ft.Row(
        [
            ft.FilledButton(
                "Ejecutar diagnóstico",
                icon=icon(ft, "HEALTH_AND_SAFETY"),
                on_click=lambda _: cb.execute(
                    GuiOperation.DOCTOR, {"contract_id": state.contract_id}
                ),
            ),
            ft.OutlinedButton(
                "Validar configuración",
                icon=icon(ft, "SETTINGS_SUGGEST"),
                on_click=lambda _: cb.execute(
                    GuiOperation.CONFIG_CHECK, {"contract_id": state.contract_id}
                ),
            ),
        ],
        wrap=True,
    )
    return _page(
        ft,
        "Diagnóstico",
        "Runtime, configuración, inputs y workspace con errores accionables.",
        [toolbar, *cards],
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


def _check_row(ft: Any, label: str, detail: str, status: str) -> Any:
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
                status_badge(ft, status, status),
            ]
        ),
        padding=SPACE.sm,
        border_radius=10,
    )


def _run_row(ft: Any, row: Mapping[str, Any], cb: ViewCallbacks) -> Any:
    run_id = str(row.get("run_id") or row.get("id") or "")
    period = str(row.get("period") or row.get("periodo") or "—")
    status = str(row.get("status") or row.get("run_status") or "PENDING")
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
        cb.execute(
            GuiOperation.RUNS_SHOW,
            {"period": period, "run_id": run_id or "current"},
        )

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
    return {
        "contract_id": state.contract_id,
        "contract": state.contract_id,
        "period": state.period,
        "start_period": state.period,
        "end_period": state.end_period,
        "force": state.force_recalculation,
        "resume": state.resume_range if state.period != state.end_period else False,
    }


def _artifact_payload(state: GuiState, artifact: str) -> Mapping[str, Any]:
    return {
        "contract_id": state.contract_id,
        "period": state.period,
        "run_id": state.selected_run_id or "current",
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
