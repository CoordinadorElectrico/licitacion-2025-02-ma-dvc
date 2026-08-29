from __future__ import annotations

from dataclasses import replace

import flet as ft

from licitacion_2025_02.presentation.gui.routes import GuiRoute
from licitacion_2025_02.presentation.gui.shell import ShellCallbacks, build_shell
from licitacion_2025_02.presentation.gui.state import GuiState


def _callbacks() -> ShellCallbacks:
    return ShellCallbacks(
        navigate=lambda route: None, toggle_theme=lambda: None, refresh=lambda: None
    )


def test_shell_builds_wide_and_compact_navigation() -> None:
    content = ft.Text("contenido")
    wide = build_shell(ft, GuiState(page_width=1440), content, _callbacks())
    compact = build_shell(
        ft,
        replace(GuiState(), page_width=600, route=GuiRoute.RESULTS),
        content,
        _callbacks(),
    )
    assert wide is not None
    assert compact is not None
