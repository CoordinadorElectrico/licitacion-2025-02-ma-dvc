from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import ContractPortionV1
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock
from licitacion_2025_02.infrastructure.contractual_fast_io import (
    open_contractual_rows,
    write_contractual_rows_atomic,
)


def _row(code: str) -> tuple[object, ...]:
    return (
        "1.0.0",
        "contract_portion",
        "202601",
        "SUM_TEST_A",
        "CGE",
        "CGE Distribución S.A.",
        "CGE_Z2",
        "SUM_TEST",
        "SUM_TEST_A",
        ZoneId.Z2.value,
        ContractBlock.A.value,
        AssignmentMethod.DIRECTO.value,
        code,
        "ENEL_GENERACION",
        "Enel Generación Chile S.A.",
        "100",
        "100",
        "100",
        "1",
        "1",
        "1",
        1,
    )


def test_positional_contractual_io_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "portions.csv"
    metrics = write_contractual_rows_atomic(
        path,
        ContractPortionV1,
        [_row("2025/02-A"), _row("2025/02-B")],
    )
    assert metrics.rows == 2
    assert metrics.validated_rows == 2

    with open_contractual_rows(path, ContractPortionV1) as (layout, rows):
        observed = list(rows)
    assert layout.index("codigo_contrato_cne") >= 0
    assert [row[layout.index("codigo_contrato_cne")] for row in observed] == [
        "2025/02-A",
        "2025/02-B",
    ]
    assert Decimal(observed[0][layout.index("participacion_dentro_licitacion")]) == Decimal("1")
