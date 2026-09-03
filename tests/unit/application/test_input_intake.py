"""Pruebas del ingreso auditable de insumos operacionales."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.application.input_intake import (
    import_input,
    inventory,
    requirements_for_period,
    sync_inputs,
)


@pytest.mark.unit
def test_requirements_cover_monthly_and_second_semester_inputs() -> None:
    june = requirements_for_period("2026-06")
    july = requirements_for_period("2026-07")

    assert {item.key for item in june} == {
        "cmg_15min",
        "balance_norte",
        "balance_sur",
        "asignacion_dx",
        "losses_annual",
    }
    assert {item.key for item in july} == {
        "cmg_15min",
        "balance_norte",
        "balance_sur",
        "asignacion_dx",
        "losses_annual",
        "fr_semester",
        "withdrawal_dictionary",
        "purchase_points",
    }
    assert any("2026S2" in item.destination for item in july)


@pytest.mark.unit
def test_inventory_blocks_until_all_required_files_exist(tmp_path: Path) -> None:
    first = inventory(tmp_path, "2026-07")
    assert first["status"] == "BLOCKED"
    assert first["ready"] is False
    missing = first["missing"]
    assert isinstance(missing, list)
    assert len(missing) == 8

    for requirement in requirements_for_period("2026-07"):
        destination = requirement.destination_path(tmp_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"data")

    second = inventory(tmp_path, "2026-07")
    assert second["status"] == "PASS"
    assert second["ready"] is True
    assert second["missing"] == []


@pytest.mark.unit
def test_import_is_idempotent_and_rejects_silent_replacement(tmp_path: Path) -> None:
    source = tmp_path / "source.csv"
    source.write_text("a;b\n1;2\n", encoding="utf-8")
    root = tmp_path / "operational"

    first = import_input(root, "2026-07", "cmg_15min", source)
    assert first.mode in {"HARDLINK", "COPY"}
    assert Path(first.destination).is_file()

    reused = import_input(root, "2026-07", "cmg_15min", source)
    assert reused.mode == "REUSED"
    assert reused.sha256 == first.sha256

    changed = tmp_path / "changed.csv"
    changed.write_text("a;b\n3;4\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="Confirme reemplazo"):
        import_input(root, "2026-07", "cmg_15min", changed)

    replaced = import_input(root, "2026-07", "cmg_15min", changed, replace=True)
    assert replaced.sha256 != first.sha256


@pytest.mark.unit
def test_import_validates_extension_and_non_empty_file(tmp_path: Path) -> None:
    invalid = tmp_path / "input.xlsx"
    invalid.write_bytes(b"xlsx")
    with pytest.raises(ValueError, match="Extensión incompatible"):
        import_input(tmp_path / "root", "2026-07", "cmg_15min", invalid)

    empty = tmp_path / "empty.csv"
    empty.touch()
    with pytest.raises(ValueError, match="vacío"):
        import_input(tmp_path / "root", "2026-07", "cmg_15min", empty)


@pytest.mark.unit
def test_sync_inputs_imports_range_and_reuses_semester_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    expected_destinations: set[str] = set()
    for period in ("2026-06", "2026-07"):
        for requirement in requirements_for_period(period):
            path = requirement.destination_path(source)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"{requirement.key}:{period}".encode())
            expected_destinations.add(requirement.destination)

    first = sync_inputs(destination, source, "2026-06", "2026-07")
    assert first.passed
    assert first.missing == ()
    assert {
        Path(item.destination).relative_to(destination).as_posix() for item in first.imported
    } == (expected_destinations)

    second = sync_inputs(destination, source, "2026-06", "2026-07")
    assert second.passed
    assert second.imported == ()
    assert len(second.reused) == len(expected_destinations)


@pytest.mark.unit
def test_sync_inputs_reports_missing_without_partial_success_claim(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    report = sync_inputs(tmp_path / "destination", source, "2026-07", "2026-07")

    assert not report.passed
    assert report.status == "FAIL"
    assert len(report.missing) == 8
