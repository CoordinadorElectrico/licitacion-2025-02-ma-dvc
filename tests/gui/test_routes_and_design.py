from __future__ import annotations

import flet as ft

from licitacion_2025_02.presentation.gui.design_system import build_theme, status_tone
from licitacion_2025_02.presentation.gui.routes import (
    NAVIGATION,
    GuiRoute,
    navigation_index,
    normalize_route,
)


def test_routes_are_stable_and_unknown_routes_return_home() -> None:
    assert normalize_route("/results?run=current") is GuiRoute.RESULTS
    assert normalize_route("/unknown") is GuiRoute.HOME
    assert navigation_index(GuiRoute.DIAGNOSTICS) > 0
    assert len({item.route for item in NAVIGATION}) == len(NAVIGATION)


def test_material_theme_and_status_tones_are_constructible() -> None:
    assert build_theme(ft, dark=False) is not None
    assert build_theme(ft, dark=True) is not None
    assert status_tone("PASS") != status_tone("FAIL")
    assert status_tone("RUNNING") != status_tone("PASS")
