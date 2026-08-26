"""Pruebas del catálogo explícito de dimensiones contractuales CNE."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_dimensions import (
    AssignmentMethod,
    ContractBlock,
    ContractualDimensionCatalog,
    ContractualDimensionEntry,
)


def _entry(
    block: str,
    *,
    method: str = "ASIGNACION_DX",
    start: date = date(2026, 1, 1),
    end: date = date(2026, 12, 31),
) -> ContractualDimensionEntry:
    direct = method == "DIRECTO"
    return ContractualDimensionEntry(
        nombre_corto=f"SUM_EMELCA_{block}",
        concesionaria_id="EMELCA",
        concesionaria_nombre="Empresa Eléctrica de Melipilla S.A.",
        distribuidora_id="EMELCA",
        grupo_balance_id="SUM_EMELCA",
        grupo_balance_esperado=f"SUM_EMELCA_{block}",
        zona=ZoneId.Z2,
        bloque_id=ContractBlock(block),
        metodo_asignacion=AssignmentMethod(method),
        codigo_contrato_directo="2025/02" if direct else None,
        suministrador_directo_id="ENEL_GENERACION" if direct else None,
        suministrador_directo_nombre="Enel Generación Chile S.A." if direct else None,
        vigencia_desde=start,
        vigencia_hasta=end,
    )


def test_catalog_requires_explicit_abc_blocks() -> None:
    catalog = ContractualDimensionCatalog(
        schema_version="1.0.0",
        contract_id="licitacion_2025_02",
        entries=(_entry("A"), _entry("B"), _entry("C")),
    )

    assert set(catalog.by_owner("2026-06")) == {
        "SUM_EMELCA_A",
        "SUM_EMELCA_B",
        "SUM_EMELCA_C",
    }


def test_catalog_rejects_missing_block() -> None:
    with pytest.raises(ValidationError, match="exactamente los bloques A, B y C"):
        ContractualDimensionCatalog(
            schema_version="1.0.0",
            contract_id="licitacion_2025_02",
            entries=(_entry("A"), _entry("B")),
        )


def test_direct_dimension_requires_explicit_contract_identity() -> None:
    payload = _entry("A", method="DIRECTO").model_dump()
    payload["codigo_contrato_directo"] = None

    with pytest.raises(ValidationError, match="requiere código y suministrador"):
        ContractualDimensionEntry.model_validate(payload)


def test_dx_dimension_rejects_direct_identity() -> None:
    payload = _entry("A").model_dump()
    payload["codigo_contrato_directo"] = "2025/02"

    with pytest.raises(ValidationError, match="obtiene código y suministrador"):
        ContractualDimensionEntry.model_validate(payload)


def test_catalog_rejects_overlapping_owner_validities() -> None:
    first = _entry("A", start=date(2026, 1, 1), end=date(2026, 6, 30))
    second_payload = first.model_dump()
    second_payload["vigencia_desde"] = date(2026, 6, 1)
    second_payload["vigencia_hasta"] = date(2026, 12, 31)
    second = ContractualDimensionEntry.model_validate(second_payload)

    with pytest.raises(ValidationError, match="Vigencias superpuestas"):
        ContractualDimensionCatalog(
            schema_version="1.0.0",
            contract_id="licitacion_2025_02",
            entries=(first, second, _entry("B"), _entry("C")),
        )


def test_catalog_rejects_mixed_group_dimensions() -> None:
    altered = _entry("B").model_copy(update={"zona": "Z3"})

    with pytest.raises(ValidationError, match="mezcla dimensiones incompatibles"):
        ContractualDimensionCatalog(
            schema_version="1.0.0",
            contract_id="licitacion_2025_02",
            entries=(_entry("A"), altered, _entry("C")),
        )


def test_csv_fields_are_explicit_and_stable() -> None:
    fields = ContractualDimensionEntry.csv_fields()

    assert fields[0] == "nombre_corto"
    assert "bloque_id" in fields
    assert "codigo_contrato_directo" in fields
    assert len(fields) == len(set(fields))
    assert AssignmentMethod.DIRECTO.value == "DIRECTO"
