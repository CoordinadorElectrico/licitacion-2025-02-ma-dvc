"""Regresión de adaptadores Excel FR y pérdidas usados por el workflow."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from licitacion_2025_02.steps.extraer_factor_perdidas_mensual import (
    extract_perdidas_monthly,
)
from licitacion_2025_02.steps.normalizar_tablas_fr_semestrales import (
    normalize_fr_workbook,
)

pytestmark = pytest.mark.integration


def test_fr_normalizer_reads_title_row_and_indented_header(tmp_path: Path) -> None:
    workbook_path = tmp_path / "fr.xlsx"
    output = tmp_path / "fr.csv"
    workbook = Workbook()
    worksheet = cast(Worksheet, workbook.active)
    worksheet.title = "FR_SistemaE"
    worksheet.cell(1, 2, "Tabla 3-5")
    worksheet.cell(2, 2, "Punto de Retiro/Nudo Nacional")
    worksheet.cell(2, 3, "ALTO JAHUEL 220")
    worksheet.cell(3, 2, "Barra E 13.2")
    worksheet.cell(3, 3, 1.0)
    workbook.save(workbook_path)

    result = normalize_fr_workbook(
        workbook_path,
        output,
        semester_id="2026S2",
    )

    summary = result["summary"]
    assert isinstance(summary, dict)
    assert summary["barras_retiro_normalizadas"] == 1
    assert summary["filas_fr_emitidas"] == 1
    assert (
        output.read_text(encoding="utf-8")
        .splitlines()[1]
        .startswith("Barra E 13.2;E;ALTO JAHUEL 220;")
    )


def test_losses_extractor_rejects_month_without_rows(tmp_path: Path) -> None:
    workbook_path = tmp_path / "losses.xlsx"
    output = tmp_path / "losses.csv"
    workbook = Workbook()
    worksheet = cast(Worksheet, workbook.active)
    worksheet.append(["Fecha envío", "Fecha", "Sistema", "Factor"])
    worksheet.append([None, "2026-06-01", "A", 1.01])
    workbook.save(workbook_path)

    with pytest.raises(ValueError, match="LOSSES_MONTH_MISSING"):
        extract_perdidas_monthly(
            workbook_path,
            2026,
            7,
            output,
            yyyymm="202607",
            yymm="2607",
        )
    assert not output.exists()
