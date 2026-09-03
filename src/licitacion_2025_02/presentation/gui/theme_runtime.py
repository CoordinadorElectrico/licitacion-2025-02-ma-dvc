"""Aplicación coherente del tema visual sobre controles Flet con colores explícitos."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from contextlib import suppress
from typing import Any

# El diseño original utiliza tokens claros explícitos. Flet no los sustituye al cambiar
# ThemeMode, por lo que se proyectan sobre equivalentes oscuros en el árbol recién creado.
_DARK_COLORS: Mapping[str, str] = {
    # Tokens canónicos del sistema visual (design_system.PALETTE).
    "#0B1F33": "#F8FAFC",
    "#173A5E": "#1E3A5F",
    "#006D77": "#5EEAD4",
    "#C5F2F2": "#134E4A",
    "#FFF1C2": "#713F12",
    "#BA1A1A": "#FCA5A5",
    "#FFDAD6": "#7F1D1D",
    "#146C43": "#86EFAC",
    "#C8F4D8": "#14532D",
    "#EFF3F8": "#111827",
    "#15202B": "#F8FAFC",
    "#52606D": "#CBD5E1",
    "#C2CBD6": "#475569",
    "#FFFFFF": "#111827",
    "#F7F9FC": "#0B1220",
    "#F4F7FB": "#0B1220",
    "#F8FAFC": "#0F172A",
    "#F3F6FA": "#111827",
    "#EEF4FF": "#172554",
    "#EAF7F7": "#082F36",
    "#DCE8FF": "#1E3A5F",
    "#DDF5F3": "#134E4A",
    "#E8EEF6": "#1E293B",
    "#EAF0F8": "#1E293B",
    "#ECFDF3": "#14532D",
    "#DCFCE7": "#14532D",
    "#FEF3C7": "#713F12",
    "#FFF4CE": "#713F12",
    "#FEE2E2": "#7F1D1D",
    "#FFE3E3": "#7F1D1D",
    "#E2E8F0": "#334155",
    "#D7DFEA": "#334155",
    "#CBD5E1": "#475569",
    "#0F1F33": "#F8FAFC",
    "#172033": "#F8FAFC",
    "#1F2937": "#F8FAFC",
    "#334155": "#CBD5E1",
    "#475569": "#CBD5E1",
    "#5B687A": "#CBD5E1",
    "#64748B": "#CBD5E1",
    "#2457C5": "#93C5FD",
    "#007C83": "#5EEAD4",
    "#007A78": "#5EEAD4",
    "#0F766E": "#5EEAD4",
    "#15803D": "#86EFAC",
    "#166534": "#86EFAC",
    "#9A6700": "#FDE68A",
    "#A15C00": "#FDE68A",
    "#B42318": "#FCA5A5",
    "#991B1B": "#FCA5A5",
    "#140B1F33": "#00000066",
}

_COLOR_ATTRIBUTES = {
    "bgcolor",
    "color",
    "icon_color",
    "hover_color",
    "focus_color",
    "fill_color",
    "overlay_color",
    "divider_color",
    "indicator_color",
    "shadow_color",
    "surface_tint_color",
    "disabled_color",
    "selected_color",
}


def apply_visual_mode(control: Any, *, dark: bool) -> Any:
    """Transforma tokens claros explícitos sin alterar el modelo ni la navegación."""

    if not dark:
        return control
    _visit(control, set())
    return control


def _visit(value: Any, seen: set[int]) -> None:
    if value is None or isinstance(value, (str, bytes, int, float, bool)):
        return
    identity = id(value)
    if identity in seen:
        return
    seen.add(identity)

    if isinstance(value, Mapping):
        for item in value.values():
            _visit(item, seen)
        return
    if isinstance(value, Iterable) and not isinstance(value, (str, bytes, Mapping)):
        for item in value:
            _visit(item, seen)
        return

    # Los controles Flet exponen colores mediante propiedades públicas,
    # aunque internamente no necesariamente se almacenen con esos nombres en __dict__.
    # Leer/escribir la API pública garantiza que Container.bgcolor, Text.color,
    # BorderSide.color y controles equivalentes respondan al modo oscuro.
    for name in _COLOR_ATTRIBUTES:
        try:
            item = getattr(value, name)
        except (AttributeError, TypeError):
            continue
        if not isinstance(item, str):
            continue
        mapped = _DARK_COLORS.get(item.upper())
        if mapped is None:
            continue
        with suppress(AttributeError, TypeError):
            setattr(value, name, mapped)

    data = getattr(value, "__dict__", None)
    if not isinstance(data, dict):
        return
    for name, item in tuple(data.items()):
        # Los atributos de color ya se transformaron una sola vez mediante
        # la API pública. No volver a mapearlos desde __dict__: algunos tokens
        # oscuros también existen como tokens claros y producirían un segundo
        # mapeo incorrecto (por ejemplo #0F1F33 -> #F8FAFC -> #0F172A).
        if name in _COLOR_ATTRIBUTES:
            continue
        if isinstance(item, str):
            continue
        _visit(item, seen)


__all__ = ["apply_visual_mode"]
