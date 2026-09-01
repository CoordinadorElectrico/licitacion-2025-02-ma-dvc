"""Shell responsive de navegación lateral y barra inferior compacta."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .design_system import (
    BREAKPOINT_COMPACT,
    PALETTE,
    SPACE,
    brand_lockup,
    icon,
    status_badge,
)
from .routes import NAVIGATION, GuiRoute, navigation_index
from .state import GuiState
from .theme_runtime import apply_visual_mode


@dataclass(frozen=True, slots=True)
class ShellCallbacks:
    navigate: Callable[[GuiRoute], None]
    toggle_theme: Callable[[], None]
    refresh: Callable[[], None]


def build_shell(ft: Any, state: GuiState, content: Any, callbacks: ShellCallbacks) -> Any:
    compact = state.page_width < BREAKPOINT_COMPACT
    top = ft.Container(
        content=ft.Row(
            [
                brand_lockup(ft, compact=compact),
                ft.Container(expand=True),
                status_badge(
                    ft,
                    state.operation_phase.value,
                    state.operation_phase.value,
                ),
                ft.IconButton(
                    icon=icon(ft, "REFRESH"),
                    tooltip="Actualizar vista",
                    on_click=lambda _: callbacks.refresh(),
                ),
                ft.IconButton(
                    icon=icon(ft, "LIGHT_MODE" if state.dark_mode else "DARK_MODE"),
                    tooltip=("Usar tema claro" if state.dark_mode else "Usar tema oscuro"),
                    on_click=lambda _: callbacks.toggle_theme(),
                ),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.Padding.symmetric(horizontal=SPACE.xl, vertical=SPACE.md),
        bgcolor=PALETTE.white,
        border=ft.Border.only(bottom=ft.BorderSide(1, PALETTE.outline)),
    )
    body = ft.Container(
        content=content,
        expand=True,
        padding=SPACE.xl,
        bgcolor=PALETTE.surface,
    )
    if compact:
        compact_navigation = (
            NAVIGATION[0],
            NAVIGATION[1],
            NAVIGATION[2],
            NAVIGATION[4],
            NAVIGATION[5],
        )
        compact_routes = [item.route for item in compact_navigation]
        selected_index = compact_routes.index(state.route) if state.route in compact_routes else 0
        navigation = ft.NavigationBar(
            selected_index=selected_index,
            destinations=[
                ft.NavigationBarDestination(
                    icon=icon(ft, item.icon),
                    selected_icon=icon(ft, item.selected_icon),
                    label=item.label,
                    tooltip=item.description,
                )
                for item in compact_navigation
            ],
            on_change=lambda event: callbacks.navigate(
                compact_navigation[event.control.selected_index].route
            ),
        )
        shell = ft.Column([top, body, navigation], spacing=0, expand=True)
        return apply_visual_mode(shell, dark=state.dark_mode)

    rail = ft.NavigationRail(
        selected_index=navigation_index(state.route),
        min_width=76,
        min_extended_width=224,
        extended=state.page_width >= 1320,
        label_type=None,
        group_alignment=-0.82,
        destinations=[
            ft.NavigationRailDestination(
                icon=icon(ft, item.icon),
                selected_icon=icon(ft, item.selected_icon),
                label=item.label,
            )
            for item in NAVIGATION
        ],
        on_change=lambda event: callbacks.navigate(NAVIGATION[event.control.selected_index].route),
    )
    rail_container = ft.Container(
        content=rail,
        bgcolor=PALETTE.white,
        border=ft.Border.only(right=ft.BorderSide(1, PALETTE.outline)),
        padding=ft.Padding.symmetric(vertical=SPACE.sm),
    )
    shell = ft.Column(
        [top, ft.Row([rail_container, body], spacing=0, expand=True)],
        spacing=0,
        expand=True,
    )
    return apply_visual_mode(shell, dark=state.dark_mode)
