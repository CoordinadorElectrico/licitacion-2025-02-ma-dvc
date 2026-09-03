"""Compatibilidad de import para la integración opcional Excel COM."""

from .windows_excel import recalculate_workbook_with_excel

__all__ = ["recalculate_workbook_with_excel"]
