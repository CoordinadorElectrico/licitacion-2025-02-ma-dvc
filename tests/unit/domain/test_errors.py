"""Pruebas de la jerarquía de errores controlados."""

from licitacion_2025_02.domain.errors import (
    CalendarValidationError,
    ConfigurationFileNotFoundError,
    DataContractError,
    MaDvcError,
)


def test_error_hierarchy_preserves_builtin_semantics() -> None:
    assert issubclass(CalendarValidationError, DataContractError)
    assert issubclass(CalendarValidationError, MaDvcError)
    assert issubclass(ConfigurationFileNotFoundError, FileNotFoundError)
