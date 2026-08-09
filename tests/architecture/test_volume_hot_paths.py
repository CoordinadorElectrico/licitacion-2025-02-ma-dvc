"""Protege las decisiones de rendimiento de las fronteras voluminosas."""

from __future__ import annotations

import inspect

from licitacion_2025_02.steps.construir_energia_punto_compra_15min import (
    process_zone_streaming,
    write_final_zone_output,
)
from licitacion_2025_02.steps.generar_reporte_dvc_excel import (
    build_dvc_15min_rows,
    build_hourly_rows,
    infer_interval_from_operational_row,
    load_energy_15min,
    load_mai_15min,
)
from licitacion_2025_02.steps.generar_reporte_dvc_excel import (
    main as generate_dvc_report,
)


def test_purchase_point_routes_are_compiled_once_and_reused() -> None:
    source = inspect.getsource(process_zone_streaming)

    assert "route_cache" in source
    assert "compile_purchase_route(" in source
    assert "total_multiplier_float" in source


def test_purchase_point_output_uses_fast_atomic_writer() -> None:
    source = inspect.getsource(write_final_zone_output)

    assert "write_artifact_rows_atomic(" in source
    assert "EnergiaPuntoCompraIntervalV2(" not in source


def test_dvc_interval_and_hour_boundaries_use_fast_paths() -> None:
    interval_source = inspect.getsource(build_dvc_15min_rows)
    hourly_source = inspect.getsource(build_hourly_rows)

    assert "build_dvc_interval_rows_fast(" in interval_source
    assert "calculate_dvc_interval_record(" not in interval_source
    assert "aggregate_dvc_hour_rows_fast(" in hourly_source
    assert "DVCIntervalV2.model_validate" not in hourly_source


def test_dvc_report_reuses_pre_normalized_csv_keys() -> None:
    sources = (
        inspect.getsource(infer_interval_from_operational_row),
        inspect.getsource(load_energy_15min),
        inspect.getsource(load_mai_15min),
    )

    for source in sources:
        assert "get_first_normalized(" in source
        assert "get_first(" not in source


def test_dvc_report_streams_excel_serialization() -> None:
    source = inspect.getsource(generate_dvc_report)

    assert "Workbook(write_only=True)" in source
    assert "Workbook()" not in source
