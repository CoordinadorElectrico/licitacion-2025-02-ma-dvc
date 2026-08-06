"""Integración opcional con Microsoft Excel para controles independientes."""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
from pathlib import Path

from ..domain.errors import ExecutionError


def _find_powershell_executable() -> str:
    """Localiza un ejecutable PowerShell mediante una ruta absoluta."""

    for executable_name in ("powershell.exe", "pwsh.exe"):
        executable_path = shutil.which(executable_name)

        if executable_path is not None:
            return executable_path

    raise ExecutionError("No se encontró powershell.exe ni pwsh.exe en el PATH del sistema.")


def recalculate_workbook_with_excel(
    workbook_path: Path,
    *,
    timeout_seconds: int = 300,
) -> None:
    """Recalcula y guarda un workbook mediante Excel COM en Windows.

    Esta función no pertenece al motor productivo. Se utiliza únicamente para
    controles opcionales de paridad contra las fórmulas históricas de Excel.
    """

    if os.name != "nt":
        raise ExecutionError("La validación Excel MA solo está disponible en Windows.")

    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds debe ser mayor que cero.")

    resolved_workbook = workbook_path.expanduser().resolve()

    if not resolved_workbook.is_file():
        raise FileNotFoundError(
            f"No existe el workbook que se desea recalcular: {resolved_workbook}"
        )

    powershell_executable = _find_powershell_executable()
    escaped_path = str(resolved_workbook).replace("'", "''")

    powershell_script = f"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$WorkbookPath = '{escaped_path}'

$excel = $null
$workbook = $null

try {{
    $excel = New-Object -ComObject Excel.Application
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $excel.EnableEvents = $false
    $excel.AskToUpdateLinks = $false

    $workbook = $excel.Workbooks.Open(
        $WorkbookPath,
        0,
        $false
    )

    $workbook.ForceFullCalculation = $true
    $workbook.RefreshAll()
    $excel.CalculateFullRebuild()

    try {{
        $excel.CalculateUntilAsyncQueriesDone()
    }}
    catch {{
        # Algunos Excel no exponen este método o no tienen consultas asíncronas.
    }}

    Start-Sleep -Milliseconds 500

    $workbook.Save()
    $workbook.Close($true)
    $workbook = $null
}}
finally {{
    if ($workbook -ne $null) {{
        try {{
            $workbook.Close($false)
        }}
        catch {{
        }}
    }}

    if ($excel -ne $null) {{
        try {{
            $excel.Quit()
        }}
        catch {{
        }}
    }}

    [System.GC]::Collect()
    [System.GC]::WaitForPendingFinalizers()
    [System.GC]::Collect()
    [System.GC]::WaitForPendingFinalizers()
}}
"""

    encoded_command = base64.b64encode(powershell_script.encode("utf-16le")).decode("ascii")

    command = [
        powershell_executable,
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        encoded_command,
    ]

    try:
        result = subprocess.run(  # noqa: S603
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExecutionError(
            "El recálculo con Microsoft Excel excedió el tiempo máximo "
            f"permitido de {timeout_seconds} segundos para el archivo "
            f"{resolved_workbook}."
        ) from exc
    except OSError as exc:
        raise ExecutionError(
            "No fue posible iniciar PowerShell para ejecutar el control "
            "opcional de Microsoft Excel."
        ) from exc

    if result.returncode != 0:
        raise ExecutionError(
            "Falló el recálculo opcional con Microsoft Excel.\n"
            f"Workbook: {resolved_workbook}\n"
            f"PowerShell: {powershell_executable}\n"
            f"Código de salida: {result.returncode}\n"
            f"STDOUT:\n{result.stdout.strip() or '<vacío>'}\n"
            f"STDERR:\n{result.stderr.strip() or '<vacío>'}"
        )


__all__ = ["recalculate_workbook_with_excel"]
