"""Regresiones del reporte DVC canónico y su identidad horaria."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook, load_workbook

from licitacion_2025_02.domain.artifacts import DVCIntervalV2
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.infrastructure.csv_io import write_csv
from licitacion_2025_02.infrastructure.workbook_io import save_workbook_atomic
from licitacion_2025_02.steps.generar_reporte_dvc_excel import (
    DVC_15MIN_FIELDS,
    assign_hora_mes_to_rows,
    configure_workbook_recalc_on_open,
    write_key_value_sheet,
    write_table,
)


def _dvc_row(*, operational_hour: int, quarter: int) -> dict[str, object]:
    return DVCIntervalV2(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=operational_hour,
        cuarto_hora=quarter,
        hora_mes_operacional=operational_hour,
        intervalo_operacional=f"20260601_{operational_hour:02d}_{quarter}",
        timestamp_referencia=f"2026-06-01T{operational_hour - 1:02d}:00",
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        barra_punto_compra="A.JAHUEL 220",
        energia_punto_compra_kwh=Decimal("-1000"),
        fm_punto_compra=Decimal("1"),
        fm_punto_oferta=Decimal("1"),
        factor_modulacion=Decimal("1"),
        energia_equivalente_mwh=Decimal("1"),
        mai_usd_mwh=Decimal("-10"),
        dvc_usd=Decimal("-10"),
        source_rows_count=1,
        metodologia_calculo="15min_valoriza_luego_agrega",
    ).to_csv_row()


def test_assign_hora_mes_preserves_dvc_interval_schema(tmp_path: Path) -> None:
    """Asignar el correlativo horario no debe inyectar columnas legacy al v2."""

    rows = [
        _dvc_row(operational_hour=1, quarter=1),
        _dvc_row(operational_hour=2, quarter=1),
    ]

    mapping = assign_hora_mes_to_rows(rows)

    assert mapping == {("2026-06-01", 1): 1, ("2026-06-01", 2): 2}
    assert rows[0]["hora_mes_operacional"] == 1
    assert rows[1]["hora_mes_operacional"] == 2
    assert "hora" not in rows[0]
    assert "hora" not in rows[1]
    assert set(rows[0]) == set(DVC_15MIN_FIELDS)
    assert set(rows[1]) == set(DVC_15MIN_FIELDS)

    output = tmp_path / "dvc_15min.csv"
    write_csv(
        output,
        DVC_15MIN_FIELDS,
        rows,
        extrasaction="raise",
        atomic=True,
    )

    assert output.is_file()


def test_dvc_workbook_streaming_preserves_visible_contract(tmp_path: Path) -> None:
    """El modo write-only conserva contenido, formato base y navegación."""

    output = tmp_path / "dvc.xlsx"
    wb = Workbook(write_only=True)
    configure_workbook_recalc_on_open(wb)

    summary = wb.create_sheet("Resumen_DVC")
    write_key_value_sheet(
        summary,
        "Resumen DVC",
        [("Periodo", "202606"), ("DVC total [US$]", Decimal("10.25"))],
    )

    detail = wb.create_sheet("DVC_Horario")
    write_table(
        detail,
        ["periodo", "dvc_total_usd"],
        [
            {"periodo": "202606", "dvc_total_usd": Decimal("10.25")},
            {"periodo": "202606", "dvc_total_usd": Decimal("-2.50")},
        ],
    )
    save_workbook_atomic(wb, output)

    loaded = load_workbook(output, read_only=False, data_only=False)
    assert loaded.sheetnames == ["Resumen_DVC", "DVC_Horario"]
    assert loaded["Resumen_DVC"]["A1"].value == "Resumen DVC"
    assert loaded["Resumen_DVC"]["A3"].value == "Campo"
    assert loaded["Resumen_DVC"]["B3"].value == "Valor"
    assert loaded["Resumen_DVC"]["A4"].value == "Periodo"
    assert loaded["Resumen_DVC"]["B4"].value == "202606"
    assert loaded["DVC_Horario"].freeze_panes == "A2"
    assert loaded["DVC_Horario"]["A1"].value == "periodo"
    assert loaded["DVC_Horario"]["B1"].value == "dvc_total_usd"
    assert loaded["DVC_Horario"]["A2"].value == "202606"
    assert loaded["DVC_Horario"]["B2"].value == 10.25
    assert loaded["DVC_Horario"]["A1"].font.bold is True
    assert loaded["DVC_Horario"].column_dimensions["A"].width >= 10
