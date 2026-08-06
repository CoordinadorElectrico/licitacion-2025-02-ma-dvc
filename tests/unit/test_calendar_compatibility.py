"""Prueba de compatibilidad temporal del módulo histórico de calendario."""

from licitacion_2025_02.domain.calendar import build_intervalo_operacional as canonical
from licitacion_2025_02.utils.calendario_operacional import (
    build_intervalo_operacional as compatibility,
)


def test_compatibility_module_reexports_canonical_behavior() -> None:
    assert compatibility("2026-04-04", 25, 1) == canonical("2026-04-04", 25, 1)
