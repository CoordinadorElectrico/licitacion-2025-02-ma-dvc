"""Jerarquía de errores del dominio y de la aplicación MA/DVC."""

from __future__ import annotations


class MaDvcError(Exception):
    """Excepción base controlada por la aplicación MA/DVC."""


class UserInputError(MaDvcError, ValueError):
    """Error atribuible a un argumento o valor suministrado por el operador."""


class PeriodError(UserInputError):
    """Período inválido o no soportado."""


class ConfigurationError(MaDvcError):
    """Configuración inexistente, vacía o inválida."""


class ConfigurationFileNotFoundError(ConfigurationError, FileNotFoundError):
    """Archivo de configuración requerido no encontrado."""


class ConfigurationFormatError(ConfigurationError, ValueError):
    """Contenido de configuración con formato o estructura inválida."""


class DataContractError(MaDvcError, ValueError):
    """Incumplimiento de un contrato de datos de entrada o salida."""


class MissingColumnsError(DataContractError):
    """Faltan columnas obligatorias en un dataset."""


class NumericParseError(DataContractError):
    """Un valor numérico no puede interpretarse de manera segura."""


class CalendarError(DataContractError):
    """Error de identidad o consistencia del calendario operacional."""


class CalendarValidationError(CalendarError):
    """Las métricas observadas no cumplen el perfil operacional esperado."""


class DuplicateRecordError(DataContractError):
    """Se detectaron registros duplicados para una clave que debe ser única."""


class ReferenceDataError(DataContractError):
    """Dataset oficial de referencia inexistente, inconsistente o alterado."""


class ReferenceIntegrityError(ReferenceDataError):
    """El hash de un dataset de referencia no coincide con el registrado."""


class ValiditySelectionError(ConfigurationError):
    """No existe una única referencia aplicable para el período solicitado."""


class ExecutionError(MaDvcError):
    """Falla controlada durante la ejecución de una etapa o comando."""


__all__ = [
    "CalendarError",
    "CalendarValidationError",
    "ConfigurationError",
    "ConfigurationFileNotFoundError",
    "ConfigurationFormatError",
    "DataContractError",
    "DuplicateRecordError",
    "ExecutionError",
    "MaDvcError",
    "MissingColumnsError",
    "NumericParseError",
    "PeriodError",
    "ReferenceDataError",
    "ReferenceIntegrityError",
    "UserInputError",
    "ValiditySelectionError",
]
