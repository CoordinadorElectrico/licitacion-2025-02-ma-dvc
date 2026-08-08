"""Pruebas del control opcional de paridad Excel/Python."""

from __future__ import annotations

import json
import math
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from licitacion_2025_02.application import excel_ma_validation as excel_validation
from licitacion_2025_02.application.excel_ma_validation import (
    ExcelMaValidationReport,
    ExcelMaZoneValidation,
)
from licitacion_2025_02.application.project_configuration import (
    ProjectConfiguration,
    load_project_configuration,
)
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.period import Period

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def _zone_result(zone: str, *, mismatches: int = 0) -> ExcelMaZoneValidation:
    return ExcelMaZoneValidation(
        zone=zone,
        rows_compared=1,
        pci_mismatch_count=mismatches,
        mai_mismatch_count=0,
        price_mismatch_count=0,
        max_abs_pci_delta=float(mismatches),
        max_abs_mai_delta=0.0,
        max_abs_price_delta=0.0,
    )


def _formula_sheet() -> Any:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for column, header in enumerate(excel_validation.TEMPLATE_INPUT_HEADERS, start=1):
        sheet.cell(row=1, column=column, value=header)
    sheet["J2"] = "=G2+1"
    sheet["K2"] = "=J2-1"
    return sheet


def _cmg_row() -> dict[str, str]:
    return {
        "FECHA": "2026-06-01",
        "HORA": "1",
        "CMg[CLP/KWh]": "50.5",
        "CMg[USD/MWh]": "60,25",
        "nombre_barra_cmg": "BARRA",
        "USD": "900.0",
    }


def test_excel_validation_report_serializes_zone_statuses() -> None:
    passing = _zone_result("z2")
    failing = _zone_result("z3", mismatches=1)

    passing_report = ExcelMaValidationReport(
        period="2026-06",
        tolerance=1e-9,
        workbook_path="control.xlsx",
        zones=(passing,),
    )
    failing_report = ExcelMaValidationReport(
        period="2026-06",
        tolerance=1e-9,
        workbook_path="control.xlsx",
        zones=(passing, failing),
    )

    assert passing_report.passed
    assert passing_report.as_dict()["status"] == "PASS"
    assert not failing_report.passed
    payload = failing_report.as_dict()
    assert payload["status"] == "FAIL"
    assert payload["zones"][1]["status"] == "FAIL"  # type: ignore[index]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (3, 3.0),
        (3.5, 3.5),
        (Decimal("4.25"), 4.25),
        (" 5,75 ", 5.75),
    ],
)
def test_excel_cell_to_float_accepts_finite_numeric_values(
    value: object,
    expected: float,
) -> None:
    assert excel_validation._excel_cell_to_float(
        value,
        coordinate="J2",
        field_name="PCi",
    ) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (None, "está vacía"),
        (True, "booleano"),
        (" ", "texto vacío"),
        ("abc", "número válido"),
        (object(), "tipo no numérico"),
        (math.inf, "no finito"),
    ],
)
def test_excel_cell_to_float_rejects_invalid_values(value: object, message: str) -> None:
    with pytest.raises(DataContractError, match=message):
        excel_validation._excel_cell_to_float(
            value,
            coordinate="J2",
            field_name="PCi",
        )


def test_paths_and_template_values_are_deterministic(tmp_path: Path) -> None:
    project = load_project_configuration(ROOT)
    config = {
        "paths": {"processed_dir": str(tmp_path / "processed")},
        "output": {
            "domain_subdir": "ma",
            "stage_subdir_15min": "15min",
            "stage_subdir_mai_15min": "mai",
            "template_15min": "{base}__{barra}__{tension}.csv",
            "template_mai_15min_z2": "mai_z2_{yyyymm}.csv",
        },
    }
    period = Period(2026, 6)

    cmg = excel_validation._cmg_path(
        project,
        config,
        period,
        bar_name="ALTO JAHUEL/220",
        tension_kv=220,
    )
    mai_default = excel_validation._mai_path(project, config, period, zone="z2")
    mai_override = excel_validation._mai_path(
        project,
        config,
        period,
        zone="z2",
        mai_dir=tmp_path / "override",
    )
    values = excel_validation._template_input_values(
        _cmg_row(),
        index=1,
        bar_name="ALTO JAHUEL",
        tension_kv=220,
    )

    assert cmg.name == "cmg2606_15min__ALTO_JAHUEL_220__220.csv"
    assert mai_default.name == "mai_z2_202606.csv"
    assert mai_override == (tmp_path / "override" / "mai_z2_202606.csv").resolve()
    assert values == (
        1,
        "ALTO JAHUEL",
        220,
        "2026-06-01",
        1,
        50.5,
        60.25,
        "BARRA",
        900.0,
    )


def test_populate_formula_sheet_types_inputs_and_translates_formulas() -> None:
    sheet = _formula_sheet()

    excel_validation._populate_formula_sheet(
        sheet,
        rows=[_cmg_row(), {**_cmg_row(), "HORA": "2"}],
        bar_name="ALTO JAHUEL",
        tension_kv=220,
    )

    assert sheet["G2"].value == 60.25
    assert sheet["G2"].data_type == "n"
    assert sheet["J2"].value == "=G2+1"
    assert sheet["J3"].value == "=G3+1"
    assert sheet["K3"].value == "=J3-1"


@pytest.mark.parametrize("formula_cell", ["J2", "K2"])
def test_populate_formula_sheet_requires_base_formulas(formula_cell: str) -> None:
    sheet = _formula_sheet()
    sheet[formula_cell] = "not-a-formula"

    with pytest.raises(DataContractError, match="fórmula válida"):
        excel_validation._populate_formula_sheet(
            sheet,
            rows=[_cmg_row()],
            bar_name="BARRA",
            tension_kv=220,
        )


def test_template_header_and_numeric_guards_are_strict() -> None:
    sheet = _formula_sheet()
    sheet["A1"] = "otro"
    with pytest.raises(DataContractError, match="esquema A:I"):
        excel_validation._validate_template_input_headers(sheet)

    sheet = _formula_sheet()
    sheet["G2"] = "60.0"
    with pytest.raises(DataContractError, match="número Excel"):
        excel_validation._validate_numeric_excel_input(
            sheet,
            row_number=2,
            column_number=7,
            field_name="CMg",
        )


def test_compare_zone_counts_deltas_and_price_fallback(tmp_path: Path) -> None:
    workbook_path = tmp_path / "comparison.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "excel_z2"
    sheet["J2"] = 100.0
    sheet["K2"] = 1.0
    sheet["J3"] = 100.2
    sheet["K3"] = 1.4
    workbook.save(workbook_path)
    workbook.close()

    result = excel_validation._compare_zone(
        workbook_path=workbook_path,
        sheet_name="excel_z2",
        python_rows=[
            {
                "pci_usd_mwh": "100",
                "mai_usd_mwh": "1",
                "precio_energia_indexado_usd_mwh": "99",
            },
            {
                "precio_contrato_usd_mwh": "100",
                "mai_usd_mwh": "1",
                "precio_energia_indexado_usd_mwh": "",
            },
        ],
        zone="z2",
        tolerance=0.1,
    )

    assert result.rows_compared == 2
    assert result.pci_mismatch_count == 1
    assert result.mai_mismatch_count == 1
    assert result.price_mismatch_count == 1
    assert result.max_abs_pci_delta == pytest.approx(0.2)
    assert result.max_abs_mai_delta == pytest.approx(0.4)
    assert result.max_abs_price_delta == pytest.approx(0.2)


def test_compare_zone_requires_existing_sheet(tmp_path: Path) -> None:
    workbook_path = tmp_path / "comparison.xlsx"
    workbook = Workbook()
    workbook.save(workbook_path)
    workbook.close()

    with pytest.raises(DataContractError, match="No existe la hoja"):
        excel_validation._compare_zone(
            workbook_path=workbook_path,
            sheet_name="missing",
            python_rows=[],
            zone="z2",
            tolerance=0.0,
        )


def _write_validation_inputs(tmp_path: Path) -> tuple[Path, dict[str, Path]]:
    cmg_path = tmp_path / "cmg.csv"
    cmg_path.write_text(
        "FECHA;HORA;CMg[CLP/KWh];CMg[USD/MWh];nombre_barra_cmg;USD\n2026-06-01;1;50;60;BARRA;900\n",
        encoding="utf-8",
        newline="\n",
    )
    mai_files: dict[str, Path] = {}
    for zone in ("z2", "z3"):
        path = tmp_path / f"mai_{zone}.csv"
        path.write_text(
            "pci_usd_mwh;mai_usd_mwh;precio_energia_indexado_usd_mwh\n100;1;99\n",
            encoding="utf-8",
            newline="\n",
        )
        mai_files[zone] = path
    return cmg_path, mai_files


def test_validate_excel_ma_builds_independent_workbook_and_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = load_project_configuration(ROOT)
    cmg_path, mai_files = _write_validation_inputs(tmp_path)
    keep_workbook = tmp_path / "evidence" / "control.xlsx"
    output_json = tmp_path / "evidence" / "report.json"
    compared: list[str] = []

    def fake_cmg_path(
        _project: ProjectConfiguration,
        _config: Any,
        _period: Period,
        *,
        bar_name: str,
        tension_kv: int,
    ) -> Path:
        del bar_name, tension_kv
        return cmg_path

    def fake_mai_path(
        _project: ProjectConfiguration,
        _config: Any,
        _period: Period,
        *,
        zone: str,
        mai_dir: Path | None = None,
    ) -> Path:
        del mai_dir
        return mai_files[zone]

    def fake_compare(**kwargs: Any) -> ExcelMaZoneValidation:
        workbook_path = Path(kwargs["workbook_path"])
        sheet_name = str(kwargs["sheet_name"])
        assert workbook_path.is_file()
        workbook = load_workbook(workbook_path, data_only=False, read_only=True)
        try:
            assert sheet_name in workbook.sheetnames
        finally:
            workbook.close()
        zone = str(kwargs["zone"])
        compared.append(zone)
        return _zone_result(zone)

    monkeypatch.setattr(excel_validation, "_cmg_path", fake_cmg_path)
    monkeypatch.setattr(excel_validation, "_mai_path", fake_mai_path)
    monkeypatch.setattr(excel_validation, "recalculate_workbook_with_excel", lambda _path: None)
    monkeypatch.setattr(excel_validation, "_compare_zone", fake_compare)

    report = excel_validation.validate_excel_ma(
        project,
        "2026-06",
        tolerance=1e-9,
        output_json=output_json,
        keep_workbook=keep_workbook,
        mai_dir=tmp_path,
    )

    assert report.passed
    assert report.period == "2026-06"
    assert report.workbook_path == keep_workbook.resolve().as_posix()
    assert compared == ["z2", "z3"]
    assert keep_workbook.is_file()
    assert json.loads(output_json.read_text(encoding="utf-8"))["status"] == "PASS"


@pytest.mark.parametrize("tolerance", [-1.0, math.inf, math.nan])
def test_validate_excel_ma_rejects_invalid_tolerance(tolerance: float) -> None:
    project = load_project_configuration(ROOT)

    with pytest.raises(ValueError, match="tolerancia"):
        excel_validation.validate_excel_ma(project, "2026-06", tolerance=tolerance)


def test_validate_excel_ma_requires_template(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = load_project_configuration(ROOT)
    missing = tmp_path / "missing.xlsx"
    monkeypatch.setattr(excel_validation, "resolve_path", lambda _root, _value: missing)

    with pytest.raises(FileNotFoundError, match="plantilla MA"):
        excel_validation.validate_excel_ma(project, "2026-06")


def test_validate_excel_ma_requires_template_sheets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = load_project_configuration(ROOT)
    template = tmp_path / "template.xlsx"
    workbook = Workbook()
    workbook.save(template)
    workbook.close()
    monkeypatch.setattr(excel_validation, "resolve_path", lambda _root, _value: template)

    with pytest.raises(DataContractError, match="hojas obligatorias"):
        excel_validation.validate_excel_ma(project, "2026-06")


def test_validate_excel_ma_rejects_missing_and_incompatible_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = load_project_configuration(ROOT)
    cmg_path, mai_files = _write_validation_inputs(tmp_path)
    missing = tmp_path / "missing.csv"
    monkeypatch.setattr(excel_validation, "_cmg_path", lambda *_args, **_kwargs: missing)
    monkeypatch.setattr(
        excel_validation,
        "_mai_path",
        lambda *_args, **kwargs: mai_files[str(kwargs["zone"])],
    )
    with pytest.raises(FileNotFoundError, match="archivo CMg"):
        excel_validation.validate_excel_ma(project, "2026-06")

    monkeypatch.setattr(excel_validation, "_cmg_path", lambda *_args, **_kwargs: cmg_path)
    monkeypatch.setattr(excel_validation, "_mai_path", lambda *_args, **_kwargs: missing)
    with pytest.raises(FileNotFoundError, match="archivo MAi"):
        excel_validation.validate_excel_ma(project, "2026-06")

    mismatched = tmp_path / "mismatched.csv"
    mismatched.write_text(
        "pci_usd_mwh;mai_usd_mwh\n100;1\n101;2\n",
        encoding="utf-8",
        newline="\n",
    )
    monkeypatch.setattr(excel_validation, "_mai_path", lambda *_args, **_kwargs: mismatched)
    with pytest.raises(DataContractError, match="Filas incompatibles"):
        excel_validation.validate_excel_ma(project, "2026-06")
