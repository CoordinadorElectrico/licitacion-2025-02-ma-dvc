"""Escritura atómica de workbooks generados por la aplicación."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class SavableWorkbook(Protocol):
    """Contrato mínimo requerido para persistir un workbook."""

    def save(self, filename: str) -> None:
        """Guarda el workbook en la ruta indicada."""


def save_workbook_atomic(workbook: SavableWorkbook, path: Path) -> None:
    """Guarda un workbook mediante reemplazo atómico en el mismo directorio."""

    destination = path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.stem}.tmp{destination.suffix}")

    try:
        workbook.save(str(temporary))
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()


__all__ = ["SavableWorkbook", "save_workbook_atomic"]
