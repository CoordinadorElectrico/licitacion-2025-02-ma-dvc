from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from licitacion_2025_02.domain.canonical_contract_codes import (
    CANONICAL_CONTRACT_CODES,
    CANONICAL_SUPPLIER,
    CanonicalCodeStatus,
    normalize_contract_code,
)
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_dimensions import (
    AssignmentMethod,
    ContractBlock,
    ContractualDimensionEntry,
)

ROOT = Path(__file__).resolve().parents[2]
MAPPINGS = ROOT / "fixtures/contract_codes/observed_codigo_contrato_mappings_2026s1.csv"


def _entry(zone: str, distributor: str) -> ContractualDimensionEntry:
    marker = {
        "CGE DISTRIBUCION": "CGED",
        "CONAFE": "CONAFE",
        "EMELCA": "EMELCA",
        "LITORAL": "LITORAL",
        "LUZPARRAL": "LUZPARRAL",
        "LUZLINARES": "LUZLINARES",
        "COPELEC": "COPELEC",
        "FRONTEL": "FRONTEL",
        "COELCHA": "COELCHA",
        "COOPELAN": "COOPELAN",
        "SOCOEPA": "SOCOEPA",
    }[distributor]
    return ContractualDimensionEntry(
        nombre_corto=f"SUM_{marker}_{zone}_A",
        concesionaria_id=marker,
        concesionaria_nombre=distributor,
        distribuidora_id=f"{marker}_{zone}",
        grupo_balance_id=f"SUM_{marker}_{zone}",
        grupo_balance_esperado=f"SUM_{marker}_{zone}_A",
        zona=ZoneId(zone),
        bloque_id=ContractBlock.A,
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        vigencia_desde=date(2026, 1, 1),
        vigencia_hasta=date(2026, 12, 31),
    )


def _context_from_expected(expected: str) -> tuple[str, str]:
    parts = expected.split("_")
    zone = parts[1][-2:]
    distributor = parts[3]
    return zone, distributor


def test_whitelist_is_closed_and_has_exactly_24_codes() -> None:
    assert len(CANONICAL_CONTRACT_CODES) == 24
    assert all(code.startswith("2025/02_BS1Z") for code in CANONICAL_CONTRACT_CODES)
    assert all(code.endswith(f"_{CANONICAL_SUPPLIER}") for code in CANONICAL_CONTRACT_CODES)
    assert all(
        "Generación" not in code and "Distribución" not in code for code in CANONICAL_CONTRACT_CODES
    )


def test_all_observed_2026s1_aliases_map_to_the_declared_canonical_code() -> None:
    with MAPPINGS.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter=";"))
    assert len(rows) == 45

    for row in rows:
        zone, distributor = _context_from_expected(row["codigo_normalizado"])
        result = normalize_contract_code(
            source_code=row["codigo_origen"],
            source_supplier="Enel Generación Chile S.A.",
            entry=_entry(zone, distributor),
        )
        assert result.status == CanonicalCodeStatus.NORMALIZED, row
        assert result.canonical_code == row["codigo_normalizado"], row
        assert result.canonical_supplier == CANONICAL_SUPPLIER
        assert result.canonical_code in CANONICAL_CONTRACT_CODES


def test_missing_component_requires_review_instead_of_guessing() -> None:
    result = normalize_contract_code(
        source_code="2025/02_BS1Z2_EMELCA_ENEL",
        source_supplier="ENEL",
        entry=_entry("Z2", "EMELCA"),
    )
    assert result.status == CanonicalCodeStatus.REQUIRES_REVIEW
    assert "tipo_bloque_no_determinado" in result.reasons


def test_explicit_other_supplier_requires_review() -> None:
    result = normalize_contract_code(
        source_code="2025/02_BS1Z2_BB_EMELCA_OTRO",
        source_supplier="OTRO SUMINISTRADOR",
        entry=_entry("Z2", "EMELCA"),
    )
    assert result.status == CanonicalCodeStatus.REQUIRES_REVIEW
    assert "suministrador_explicito_distinto_de_enel" in result.reasons


def test_conflicting_valid_distributor_requires_review() -> None:
    result = normalize_contract_code(
        source_code="2025/02_BS1Z2_BB_LITORAL_ENEL",
        source_supplier="ENEL",
        entry=_entry("Z2", "EMELCA"),
    )
    assert result.status == CanonicalCodeStatus.REQUIRES_REVIEW
    assert "distribuidora_fuente_incompatible_con_contexto_contractual" in result.reasons
