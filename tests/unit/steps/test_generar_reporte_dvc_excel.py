"""Regresiones del reporte DVC canónico y su identidad horaria."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.domain.artifacts import DVCIntervalV2
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.infrastructure.csv_io import write_csv
from licitacion_2025_02.steps.generar_reporte_dvc_excel import (
    DVC_15MIN_FIELDS,
    assign_hora_mes_to_rows,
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
