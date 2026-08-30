"""Rutas y navegación neutral de la aplicación de escritorio."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class GuiRoute(StrEnum):
    HOME = "/"
    INPUTS = "/inputs"
    EXECUTE = "/execute"
    PROGRESS = "/progress"
    RUNS = "/runs"
    RESULTS = "/results"
    PUBLICATIONS = "/publications"
    DIAGNOSTICS = "/diagnostics"
    ABOUT = "/about"


@dataclass(frozen=True, slots=True)
class NavigationItem:
    route: GuiRoute
    label: str
    icon: str
    selected_icon: str
    description: str


NAVIGATION: tuple[NavigationItem, ...] = (
    NavigationItem(GuiRoute.HOME, "Inicio", "HOME_OUTLINED", "HOME", "Resumen operacional"),
    NavigationItem(
        GuiRoute.INPUTS,
        "Insumos",
        "DRIVE_FOLDER_UPLOAD_OUTLINED",
        "DRIVE_FOLDER_UPLOAD",
        "Archivos mensuales y semestrales",
    ),
    NavigationItem(
        GuiRoute.EXECUTE,
        "Ejecutar",
        "PLAY_CIRCLE_OUTLINE",
        "PLAY_CIRCLE",
        "Preflight y nueva ejecución",
    ),
    NavigationItem(
        GuiRoute.RUNS, "Corridas", "HISTORY", "HISTORY_TOGGLE_OFF", "Historial auditable"
    ),
    NavigationItem(
        GuiRoute.RESULTS,
        "Resultados",
        "ANALYTICS_OUTLINED",
        "ANALYTICS",
        "MA, DVC y desglose CNE",
    ),
    NavigationItem(
        GuiRoute.PUBLICATIONS,
        "Publicar",
        "PUBLISHED_WITH_CHANGES",
        "VERIFIED",
        "Finalización, publicación y package",
    ),
    NavigationItem(
        GuiRoute.DIAGNOSTICS,
        "Diagnóstico",
        "HEALTH_AND_SAFETY_OUTLINED",
        "HEALTH_AND_SAFETY",
        "Configuración y entorno",
    ),
    NavigationItem(GuiRoute.ABOUT, "Acerca de", "INFO_OUTLINE", "INFO", "Versión y provenance"),
)


def normalize_route(value: str | GuiRoute | None) -> GuiRoute:
    if isinstance(value, GuiRoute):
        return value
    candidate = (value or "/").split("?", maxsplit=1)[0].rstrip("/") or "/"
    try:
        return GuiRoute(candidate)
    except ValueError:
        return GuiRoute.HOME


def navigation_index(route: GuiRoute) -> int:
    for index, item in enumerate(NAVIGATION):
        if item.route == route:
            return index
    return 0
