from __future__ import annotations

import csv
from pathlib import Path

from licitacion_2025_02.application.withdrawal_extract_fast_path import (
    extract_withdrawals_fast,
)

FIELDS = (
    "nombre_barra",
    "tension",
    "clave",
    "Cuarto de Hora",
    "Fecha Medicion",
    "descripcion",
    "medida_3",
    "zona",
    "Nombre_Corto",
    "tipo",
)


def _write_source(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def _row(*, owner: str, kind: str, quarter: str, energy: str) -> dict[str, str]:
    return {
        "nombre_barra": "BARRA 1",
        "tension": "23.0",
        "clave": f"K-{owner}",
        "Cuarto de Hora": quarter,
        "Fecha Medicion": "2026-01-01 00:00:00",
        "descripcion": "Retiro",
        "medida_3": energy,
        "zona": "NORTE",
        "Nombre_Corto": owner,
        "tipo": kind,
    }


def test_parallel_sources_match_sequential_and_preserve_order(tmp_path: Path) -> None:
    north = tmp_path / "north.csv"
    south = tmp_path / "south.csv"
    _write_source(
        north,
        [
            _row(owner="SUM_A", kind="R", quarter="1.0", energy="1.25"),
            _row(owner="SUM_X", kind="R", quarter="1", energy="9"),
            _row(owner="SUM_A", kind="I", quarter="2", energy="8"),
        ],
    )
    _write_source(
        south,
        [
            _row(owner="SUM_B", kind="R", quarter="2", energy="-3.5"),
            _row(owner="SUM_A", kind="R", quarter="3", energy="4"),
        ],
    )

    sequential = tmp_path / "sequential.csv"
    parallel = tmp_path / "parallel.csv"
    seq_metrics = extract_withdrawals_fast(
        input_paths=[north, south],
        output_path=sequential,
        source_fields=FIELDS,
        output_fields=FIELDS,
        target_owners={"SUM_A", "SUM_B"},
        delimiter=";",
        encoding="utf-8-sig",
        progress_every_rows=0,
        workers=1,
        io_buffer_bytes=64 * 1024,
        batch_rows=2,
    )
    par_metrics = extract_withdrawals_fast(
        input_paths=[north, south],
        output_path=parallel,
        source_fields=FIELDS,
        output_fields=FIELDS,
        target_owners={"SUM_A", "SUM_B"},
        delimiter=";",
        encoding="utf-8-sig",
        progress_every_rows=0,
        workers=2,
        io_buffer_bytes=64 * 1024,
        batch_rows=2,
    )

    assert sequential.read_bytes() == parallel.read_bytes()
    output_bytes = sequential.read_bytes()
    assert b"\r\n" in output_bytes
    assert b"\n" not in output_bytes.replace(b"\r\n", b"")
    with sequential.open("r", encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter=";"))
    assert [row["Nombre_Corto"] for row in rows] == ["SUM_A", "SUM_B", "SUM_A"]
    assert [row["tension"] for row in rows] == ["23.0", "23.0", "23.0"]
    assert [row["Cuarto de Hora"] for row in rows] == ["1.0", "2", "3"]
    assert seq_metrics["rows_read"] == par_metrics["rows_read"] == 5
    assert seq_metrics["rows_extracted"] == par_metrics["rows_extracted"] == 3
    assert par_metrics["workers"] == 2
    assert seq_metrics["quarter_counts"] == {1: 1, 2: 1, 3: 1}
    assert par_metrics["quarter_counts"] == seq_metrics["quarter_counts"]
