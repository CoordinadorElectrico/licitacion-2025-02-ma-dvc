"""Sistema visual Material 3, sobrio y consistente para escritorio."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Palette:
    navy: str = "#0B1F33"
    navy_container: str = "#173A5E"
    electric: str = "#006D77"
    electric_container: str = "#C5F2F2"
    cobalt: str = "#2457C5"
    sky: str = "#DCE8FF"
    amber: str = "#9A6700"
    amber_container: str = "#FFF1C2"
    red: str = "#BA1A1A"
    red_container: str = "#FFDAD6"
    green: str = "#146C43"
    green_container: str = "#C8F4D8"
    surface: str = "#F7F9FC"
    surface_low: str = "#EFF3F8"
    surface_high: str = "#E2E8F0"
    ink: str = "#15202B"
    ink_muted: str = "#52606D"
    outline: str = "#C2CBD6"
    white: str = "#FFFFFF"


@dataclass(frozen=True, slots=True)
class Spacing:
    xs: int = 4
    sm: int = 8
    md: int = 12
    lg: int = 16
    xl: int = 24
    xxl: int = 32
    hero: int = 40


PALETTE = Palette()
SPACE = Spacing()
RADIUS_SM = 10
RADIUS_MD = 16
RADIUS_LG = 24
BREAKPOINT_COMPACT = 760
BREAKPOINT_WIDE = 1180


def icon(ft: Any, name: str) -> Any:
    namespace = getattr(ft, "Icons", None) or getattr(ft, "icons", None)
    return getattr(namespace, name, name.lower()) if namespace is not None else name.lower()


def color(ft: Any, value: str) -> str:
    return value


def build_theme(ft: Any, *, dark: bool = False) -> Any:
    scheme = ft.ColorScheme(
        primary=PALETTE.electric_container if dark else PALETTE.electric,
        on_primary=PALETTE.navy if dark else PALETTE.white,
        primary_container=PALETTE.navy_container if dark else PALETTE.electric_container,
        on_primary_container=PALETTE.white if dark else PALETTE.navy,
        secondary=PALETTE.sky if dark else PALETTE.cobalt,
        on_secondary=PALETTE.navy if dark else PALETTE.white,
        error=PALETTE.red_container if dark else PALETTE.red,
        surface="#101820" if dark else PALETTE.surface,
        on_surface=PALETTE.white if dark else PALETTE.ink,
        outline="#73808C" if dark else PALETTE.outline,
    )
    try:
        return ft.Theme(color_scheme=scheme, use_material3=True)
    except TypeError:  # compatibilidad defensiva con builds Flet equivalentes
        return ft.Theme(color_scheme=scheme)


def status_tone(status: str) -> tuple[str, str]:
    normalized = str(status or "").upper()
    if normalized in {"PASS", "SUCCESS", "COMPLETED", "VERIFIED", "ELIGIBLE"}:
        return "#166534", "#DCFCE7"
    if normalized in {"FAIL", "FAILED", "ERROR", "BLOCKED", "INVALID"}:
        return "#991B1B", "#FEE2E2"
    if normalized in {"WARNING", "WARN"}:
        return "#9A6700", "#FEF3C7"
    if normalized in {"DEFERRED", "DIFERIDO", "SKIPPED", "REUSED"}:
        return "#2457C5", "#DCE8FF"
    if normalized in {"RUNNING", "PENDING", "CANCELLING"}:
        return "#9A6700", "#FEF3C7"
    return "#475569", "#E2E8F0"


def status_badge(ft: Any, label: str, status: str | None = None) -> Any:
    foreground, background = status_tone(status or label)
    return ft.Container(
        content=ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=foreground),
        bgcolor=background,
        border_radius=999,
        padding=ft.Padding.symmetric(horizontal=10, vertical=5),
        tooltip=f"Estado: {label}",
    )


def section_card(ft: Any, content: Any, *, padding: int = SPACE.xl, expand: bool = False) -> Any:
    return ft.Container(
        content=content,
        bgcolor=PALETTE.white,
        border=ft.Border.all(1, PALETTE.outline),
        border_radius=RADIUS_MD,
        padding=padding,
        expand=expand,
        shadow=ft.BoxShadow(blur_radius=18, color="#140B1F33", offset=ft.Offset(0, 5)),
    )


def metric_card(
    ft: Any, *, label: str, value: str, icon_name: str, helper: str = "", status: str = "INFO"
) -> Any:
    foreground, background = status_tone(status)
    return section_card(
        ft,
        ft.Column(
            [
                ft.Row(
                    [
                        ft.Container(
                            ft.Icon(icon(ft, icon_name), color=foreground, size=22),
                            width=42,
                            height=42,
                            border_radius=12,
                            bgcolor=background,
                            alignment=ft.Alignment.CENTER,
                        ),
                        ft.Text(label, size=13, color=PALETTE.ink_muted, expand=True),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Text(value, size=24, weight=ft.FontWeight.W_700, color=PALETTE.ink),
                ft.Text(helper or " ", size=12, color=PALETTE.ink_muted, max_lines=2),
            ],
            spacing=SPACE.md,
        ),
        padding=SPACE.lg,
    )


def brand_lockup(ft: Any, *, compact: bool = False) -> Any:
    mark = ft.Container(
        content=ft.Icon(icon(ft, "BOLT"), color=PALETTE.white, size=22),
        bgcolor=PALETTE.electric,
        width=42,
        height=42,
        border_radius=13,
        alignment=ft.Alignment.CENTER,
    )
    if compact:
        return mark
    return ft.Row(
        [
            mark,
            ft.Column(
                [
                    ft.Text("MA/DVC", size=18, weight=ft.FontWeight.W_700, color=PALETTE.navy),
                    ft.Text("Licitaciones de suministro", size=11, color=PALETTE.ink_muted),
                ],
                spacing=0,
            ),
        ],
        spacing=SPACE.md,
        tight=True,
    )
