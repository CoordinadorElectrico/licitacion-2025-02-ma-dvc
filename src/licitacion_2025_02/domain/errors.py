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


class PricingError(MaDvcError, ValueError):
    """Error al construir índices o el precio mensual indexado."""


class IncompleteIndexWindowError(PricingError):
    """La ventana de indexación no contiene todas las observaciones requeridas."""


class UnsupportedIndexationError(PricingError):
    """La configuración requiere un índice cuya fuente aún no está implementada."""


class MaCalculationError(MaDvcError, ValueError):
    """Error al aplicar las bandas del Mecanismo de Ajuste de Precios."""


class ExecutionError(MaDvcError):
    """Falla controlada durante la ejecución de una etapa o comando."""


def _actionable_message(
    code: str,
    message: str,
    *,
    observed: str | None = None,
    expected: str | None = None,
    action: str | None = None,
) -> str:
    parts = [f"[{code}] {message}"]
    if observed:
        parts.append(f"Observado: {observed}")
    if expected:
        parts.append(f"Esperado: {expected}")
    if action:
        parts.append(f"Acción: {action}")
    return "\n".join(parts)


class RuntimeEncodingError(ExecutionError, UnicodeError):
    """El runtime o un dato incumple la política UTF-8 estricta."""

    def __init__(
        self,
        message: str,
        *,
        observed: str | None = None,
        expected: str | None = None,
        action: str | None = None,
    ) -> None:
        super().__init__(
            _actionable_message(
                "RUNTIME_ENCODING_INVALID",
                message,
                observed=observed,
                expected=expected,
                action=action,
            )
        )


class WorkspaceError(ExecutionError):
    """La carpeta operacional no es válida o no admite escritura segura."""

    def __init__(
        self,
        message: str,
        *,
        observed: str | None = None,
        expected: str | None = None,
        action: str | None = None,
    ) -> None:
        super().__init__(
            _actionable_message(
                "WORKSPACE_INVALID",
                message,
                observed=observed,
                expected=expected,
                action=action,
            )
        )


class WorkflowError(MaDvcError):
    """Error controlado del grafo mensual de ejecución."""


class PreflightError(WorkflowError):
    """La corrida no puede comenzar por insumos o dependencias faltantes."""


class OutputConflictError(WorkflowError):
    """Existen salidas previas y la política elegida no permite sobrescribirlas."""


class WorkflowStageError(WorkflowError):
    """Una etapa del flujo mensual terminó con error."""


class ProcessOutputEncodingError(WorkflowStageError, UnicodeError):
    """Un proceso hijo emitió salida que no cumple UTF-8 estricto."""

    def __init__(
        self,
        message: str,
        *,
        observed: str | None = None,
        expected: str | None = None,
        action: str | None = None,
    ) -> None:
        super().__init__(
            _actionable_message(
                "PROCESS_OUTPUT_ENCODING_INVALID",
                message,
                observed=observed,
                expected=expected,
                action=action,
            )
        )


class MonthlyControlError(WorkflowError):
    """Los controles mínimos posteriores a la valorización no fueron aprobados."""


__all__ = [
    "CalendarError",
    "CalendarValidationError",
    "ConfigurationError",
    "ConfigurationFileNotFoundError",
    "ConfigurationFormatError",
    "DataContractError",
    "DuplicateRecordError",
    "ExecutionError",
    "IncompleteIndexWindowError",
    "MaCalculationError",
    "MaDvcError",
    "MissingColumnsError",
    "MonthlyControlError",
    "NumericParseError",
    "OutputConflictError",
    "PeriodError",
    "PreflightError",
    "PricingError",
    "ProcessOutputEncodingError",
    "ReferenceDataError",
    "ReferenceIntegrityError",
    "RuntimeEncodingError",
    "UnsupportedIndexationError",
    "UserInputError",
    "ValiditySelectionError",
    "WorkflowError",
    "WorkflowStageError",
    "WorkspaceError",
]
