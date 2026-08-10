"""Regresión de dependencias runtime del reporte MA."""

from __future__ import annotations

from licitacion_2025_02.domain.artifacts import MAIntervalV2
from licitacion_2025_02.steps import generar_reporte_ma_excel as ma_report


def test_ma_report_has_runtime_access_to_canonical_schema() -> None:
    """El manifest MA debe poder consultar el contrato canónico en runtime."""

    runtime_schema = getattr(ma_report, "MAIntervalV2", None)

    assert runtime_schema is MAIntervalV2
    assert runtime_schema.schema_id == "ma_interval@2.0.0"
    assert runtime_schema.artifact_type_value.value == "ma_interval"
    assert runtime_schema.csv_fields()[0:2] == (
        "schema_version",
        "artifact_type",
    )
