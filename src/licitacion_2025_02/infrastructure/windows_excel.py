"""Integración opcional con Microsoft Excel COM mediante pywin32."""

from __future__ import annotations

import gc
import importlib.util
import multiprocessing
import os
import queue
import traceback
from contextlib import suppress
from pathlib import Path
from typing import Any

from ..domain.errors import ExecutionError


def _pywin32_available() -> bool:
    try:
        return (
            importlib.util.find_spec("win32com") is not None
            and importlib.util.find_spec("pythoncom") is not None
        )
    except (ImportError, AttributeError, ValueError):
        return False


def _excel_worker(workbook_path: str, result_queue: Any) -> None:
    excel: Any | None = None
    workbook: Any | None = None
    pythoncom: Any | None = None
    try:
        pythoncom_module = importlib.import_module("pythoncom")
        win32_client = importlib.import_module("win32com.client")

        pythoncom = pythoncom_module
        pythoncom.CoInitialize()
        excel = win32_client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        excel.EnableEvents = False
        excel.AskToUpdateLinks = False
        workbook = excel.Workbooks.Open(workbook_path, UpdateLinks=0, ReadOnly=False)
        workbook.ForceFullCalculation = True
        workbook.RefreshAll()
        excel.CalculateFullRebuild()
        calculate_async = getattr(excel, "CalculateUntilAsyncQueriesDone", None)
        if callable(calculate_async):
            calculate_async()
        workbook.Save()
        workbook.Close(SaveChanges=True)
        workbook = None
        excel.Quit()
        excel = None
        result_queue.put({"status": "PASS"})
    except Exception as exc:
        result_queue.put(
            {
                "status": "FAIL",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "traceback": traceback.format_exc(),
            }
        )
    finally:
        if workbook is not None:
            with suppress(Exception):
                workbook.Close(SaveChanges=False)
        if excel is not None:
            with suppress(Exception):
                excel.Quit()
        workbook = None
        excel = None
        gc.collect()
        if pythoncom is not None:
            with suppress(Exception):
                pythoncom.CoUninitialize()


def recalculate_workbook_with_excel(
    workbook_path: Path,
    *,
    timeout_seconds: int = 300,
) -> None:
    """Recalcula un workbook mediante Excel COM sin shell intermedio."""

    if os.name != "nt":
        raise ExecutionError("La validación Excel MA solo está disponible en Windows.")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds debe ser mayor que cero.")

    resolved = workbook_path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"No existe el workbook que se desea recalcular: {resolved}")
    if not _pywin32_available():
        raise ExecutionError(
            "La validación Excel COM requiere el extra opcional excel-com. "
            "Instálelo con: uv sync --locked --extra dev --extra excel-com"
        )

    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue(maxsize=1)
    process = context.Process(
        target=_excel_worker,
        args=(str(resolved), result_queue),
        name="ma-dvc-excel-com",
    )
    process.start()
    process.join(timeout_seconds)
    if process.is_alive():
        process.terminate()
        process.join(10)
        raise ExecutionError(
            "El recálculo con Microsoft Excel excedió el tiempo máximo "
            f"de {timeout_seconds} segundos para {resolved}."
        )

    try:
        payload = result_queue.get_nowait()
    except queue.Empty as exc:
        raise ExecutionError(
            "El proceso Excel COM terminó sin entregar un resultado verificable. "
            f"exit_code={process.exitcode}; workbook={resolved}."
        ) from exc
    finally:
        result_queue.close()
        result_queue.join_thread()

    if not isinstance(payload, dict) or payload.get("status") != "PASS":
        error = payload.get("error") if isinstance(payload, dict) else payload
        error_type = payload.get("error_type") if isinstance(payload, dict) else None
        detail = payload.get("traceback") if isinstance(payload, dict) else None
        raise ExecutionError(
            "Falló el recálculo opcional con Microsoft Excel COM.\n"
            f"Workbook: {resolved}\n"
            f"Error: {error_type or '<desconocido>'}: {error or '<sin detalle>'}\n"
            f"Traceback del worker:\n{detail or '<vacío>'}"
        )


__all__ = ["recalculate_workbook_with_excel"]
