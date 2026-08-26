"""Pruebas del perfil estructural de Asignación DX."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from licitacion_2025_02.application.contract_allocation_service import (
    build_contractual_profile,
    normalize_contract_identifier,
    write_profile_evidence,
)
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_dimensions import (
    AssignmentMethod,
    ContractBlock,
    ContractualDimensionCatalog,
    ContractualDimensionEntry,
)


def _catalog() -> ContractualDimensionCatalog:
    entries = tuple(
        ContractualDimensionEntry(
            nombre_corto=f"SUM_EMELCA_{block}",
            concesionaria_id="EMELCA",
            concesionaria_nombre="Empresa Eléctrica de Melipilla S.A.",
            distribuidora_id="EMELCA",
            grupo_balance_id="SUM_EMELCA",
            grupo_balance_esperado=f"SUM_EMELCA_{block}",
            zona=ZoneId.Z2,
            bloque_id=ContractBlock(block),
            metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
            vigencia_desde=date(2026, 1, 1),
            vigencia_hasta=date(2026, 12, 31),
        )
        for block in ("A", "B", "C")
    )
    direct_entries = tuple(
        ContractualDimensionEntry(
            nombre_corto=f"SUM_CGED_Z2_{block}",
            concesionaria_id="CGE",
            concesionaria_nombre="CGE Distribución S.A.",
            distribuidora_id="CGE_Z2",
            grupo_balance_id="SUM_CGED_Z2",
            grupo_balance_esperado=f"SUM_CGED_Z2_{block}",
            zona=ZoneId.Z2,
            bloque_id=ContractBlock(block),
            metodo_asignacion=AssignmentMethod.DIRECTO,
            codigo_contrato_directo="2025/02",
            suministrador_directo_id="ENEL_GENERACION",
            suministrador_directo_nombre="Enel Generación Chile S.A.",
            vigencia_desde=date(2026, 1, 1),
            vigencia_hasta=date(2026, 12, 31),
        )
        for block in ("A", "B", "C")
    )
    return ContractualDimensionCatalog(
        schema_version="1.0.0",
        contract_id="licitacion_2025_02",
        entries=entries + direct_entries,
    )


def _write_assignment(path: Path, *, unmatched: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "grupbalance": "SUM_EMELCA_A",
            "suministrador": "Enel Generación",
            "codigo_cne": "2025/02-A",
            "energia_kwh": "100",
        },
        {
            "grupbalance": "SUM_EMELCA_A",
            "suministrador": "ENEL GENERACION",
            "codigo_cne": "2025/02-B",
            "energia_kwh": "50",
        },
        {
            "grupbalance": "SUM_EMELCA_B",
            "suministrador": "Enel Generación",
            "codigo_cne": "2025/02-A",
            "energia_kwh": "80",
        },
        {
            "grupbalance": "SUM_CGED_Z2_A",
            "suministrador": "Enel Generación Chile S.A.",
            "codigo_cne": "2025/02-DIRECTO",
            "energia_kwh": "40",
        },
        {
            "grupbalance": "SUM_EMELCA_C",
            "suministrador": "Enel Generación",
            "codigo_cne": "2025/02-A",
            "energia_kwh": "70",
        },
        {
            "grupbalance": "SUM_OTRO_A" if unmatched else "SUM_EMELCA_A",
            "suministrador": "OTRO",
            "codigo_cne": "2020/01",
            "energia_kwh": "500",
        },
    ]
    if unmatched:
        rows.append(
            {
                "grupbalance": "SUM_DESCONOCIDO_A",
                "suministrador": "Enel Generación",
                "codigo_cne": "2025/02-A",
                "energia_kwh": "1",
            }
        )
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=("grupbalance", "suministrador", "codigo_cne", "energia_kwh"),
            delimiter=";",
        )
        writer.writeheader()
        writer.writerows(rows)


def _write_reference(path: Path) -> None:
    path.write_text("fixture\n", encoding="utf-8", newline="\n")


def test_profile_preserves_codes_aliases_and_explicit_blocks(tmp_path: Path) -> None:
    assignment = tmp_path / "Asignacion DX 2601Def.csv"
    catalog_path = tmp_path / "dimensions.csv"
    owners_path = tmp_path / "owners.csv"
    _write_assignment(assignment)
    _write_reference(catalog_path)
    _write_reference(owners_path)

    result = build_contractual_profile(
        repo_root=tmp_path,
        catalog=_catalog(),
        periods=("202601",),
        assignment_paths={"202601": assignment},
        target_supplier_id="ENEL_GENERACION",
        contract_code_prefix="2025/02",
        catalog_path=catalog_path,
        legacy_owners_path=owners_path,
    )

    assert result.status == "PASS"
    assert result.payload["cross_period"]["contract_codes_exact"] == [
        "2025/02-A",
        "2025/02-B",
        "2025/02-DIRECTO",
    ]
    assert result.payload["cross_period"]["groups_with_multiple_contract_codes"] == {
        "SUM_EMELCA_A": ["2025/02-A", "2025/02-B"]
    }
    assert {item.bloque_id for item in result.combinations} == {"A", "B", "C"}
    period_profile = result.payload["periods"]["202601"]
    assert period_profile["direct_target_groups_observed"] == ["SUM_CGED_Z2_A"]
    assert period_profile["unmatched_target_groups"] == []

    direct = [item for item in result.combinations if item.metodo_asignacion == "DIRECTO"]
    assert len(direct) == 1
    assert direct[0].codigo_contrato_cne == "2025/02-DIRECTO"
    assert direct[0].suministrador_id == "ENEL_GENERACION"
    assert direct[0].suministrador_nombre_fuente == "Enel Generación Chile S.A."

    dx = [item for item in result.combinations if item.metodo_asignacion == "ASIGNACION_DX"]
    assert dx
    assert all(item.codigo_contrato_cne.startswith("2025/02") for item in dx)
    assert normalize_contract_identifier("Enel Generación") == "ENEL_GENERACION"

    evidence = tmp_path / "evidence"
    paths = write_profile_evidence(result, destination=evidence)
    assert all(path.is_file() for path in paths)
    assert "energia_kwh" not in paths[0].read_text(encoding="utf-8")


def test_profile_fails_for_unclassified_target_row(tmp_path: Path) -> None:
    assignment = tmp_path / "Asignacion DX 2601Def.csv"
    catalog_path = tmp_path / "dimensions.csv"
    owners_path = tmp_path / "owners.csv"
    _write_assignment(assignment, unmatched=True)
    _write_reference(catalog_path)
    _write_reference(owners_path)

    result = build_contractual_profile(
        repo_root=tmp_path,
        catalog=_catalog(),
        periods=("202601",),
        assignment_paths={"202601": assignment},
        target_supplier_id="ENEL_GENERACION",
        contract_code_prefix="2025/02",
        catalog_path=catalog_path,
        legacy_owners_path=owners_path,
    )

    assert result.status == "FAIL"
    assert any("UNMATCHED_TARGET_GROUPS" in issue for issue in result.payload["blocking_issues"])
