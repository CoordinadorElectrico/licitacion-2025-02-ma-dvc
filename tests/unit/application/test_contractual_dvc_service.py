from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from licitacion_2025_02.application.contractual_dvc_service import build_contract_portions
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import ContractPortionV1
from licitacion_2025_02.domain.contractual_dimensions import (
    AssignmentMethod,
    ContractBlock,
    ContractualDimensionCatalog,
    ContractualDimensionEntry,
)


def _catalog() -> ContractualDimensionCatalog:
    entries = []
    for method, group, concession, supplier_id, supplier_name in (
        (AssignmentMethod.ASIGNACION_DX, "SUM_EMELCA", "EMELCA", None, None),
        (
            AssignmentMethod.DIRECTO,
            "SUM_CGED_Z2",
            "CGE",
            "ENEL_GENERACION",
            "Enel Generación Chile S.A.",
        ),
    ):
        for block in ContractBlock:
            entries.append(
                ContractualDimensionEntry(
                    nombre_corto=f"{group}_{block.value}",
                    concesionaria_id=concession,
                    concesionaria_nombre=concession,
                    distribuidora_id=f"{concession}_Z2",
                    grupo_balance_id=group,
                    grupo_balance_esperado=f"{group}_{block.value}",
                    zona=ZoneId.Z2,
                    bloque_id=block,
                    metodo_asignacion=method,
                    codigo_contrato_directo="2025/02"
                    if method == AssignmentMethod.DIRECTO
                    else None,
                    suministrador_directo_id=supplier_id,
                    suministrador_directo_nombre=supplier_name,
                    vigencia_desde=date(2026, 1, 1),
                    vigencia_hasta=date(2026, 12, 31),
                )
            )
    return ContractualDimensionCatalog(
        schema_version="1.0.0", contract_id="licitacion_2025_02", entries=tuple(entries)
    )


def test_contract_portions_preserve_exact_codes_and_sum_one(tmp_path: Path) -> None:
    assignment = tmp_path / "assignment.csv"
    factors = tmp_path / "factors.csv"
    with assignment.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["grupbalance", "suministrador", "codigo_cne", "energia_kwh"],
            delimiter=";",
        )
        writer.writeheader()
        for block in ContractBlock:
            writer.writerow(
                {
                    "grupbalance": f"SUM_EMELCA_{block.value}",
                    "suministrador": "Enel Generación Chile",
                    "codigo_cne": "2025/02_BS1Z2_BB_EMELCA_Enel Generación Chile",
                    "energia_kwh": "30",
                }
            )
            writer.writerow(
                {
                    "grupbalance": f"SUM_EMELCA_{block.value}",
                    "suministrador": "Enel Generación Chile",
                    "codigo_cne": "2025-02_BS2Z2C_VARIABLE_EMELCA_ENEL",
                    "energia_kwh": "20",
                }
            )
            writer.writerow(
                {
                    "grupbalance": f"SUM_EMELCA_{block.value}",
                    "suministrador": "OTRO",
                    "codigo_cne": "OTRO",
                    "energia_kwh": "50",
                }
            )
            writer.writerow(
                {
                    "grupbalance": f"SUM_CGED_Z2_{block.value}",
                    "suministrador": "Enel Generación Chile",
                    "codigo_cne": "2025/02_Z2_BS3_BB_CGE DISTRIBUCION",
                    "energia_kwh": "100",
                }
            )
    with factors.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=["nombre_corto", "factor_licitacion_2025_02"], delimiter=";"
        )
        writer.writeheader()
        for block in ContractBlock:
            writer.writerow(
                {"nombre_corto": f"SUM_EMELCA_{block.value}", "factor_licitacion_2025_02": "0.5"}
            )
            writer.writerow(
                {"nombre_corto": f"SUM_CGED_Z2_{block.value}", "factor_licitacion_2025_02": "1"}
            )

    portions = build_contract_portions(
        period="202601",
        catalog=_catalog(),
        assignment_dx_path=assignment,
        factors_path=factors,
    )
    by_owner: dict[str, list[ContractPortionV1]] = {}
    for portion in portions:
        by_owner.setdefault(portion.nombre_corto, []).append(portion)
    assert len(by_owner) == 6
    assert sum(item.participacion_dentro_licitacion for item in by_owner["SUM_EMELCA_A"]) == 1
    assert {item.codigo_contrato_cne for item in by_owner["SUM_EMELCA_A"]} == {
        "2025/02_BS1Z2_BB_EMELCA_Enel Generacion Chile S.A.",
        "2025/02_BS1Z2_BV_EMELCA_Enel Generacion Chile S.A.",
    }
    assert (
        by_owner["SUM_CGED_Z2_A"][0].codigo_contrato_cne
        == "2025/02_BS1Z2_BB_CGE DISTRIBUCION_Enel Generacion Chile S.A."
    )


def test_contract_portions_accept_real_assignment_dx_headers(tmp_path: Path) -> None:
    assignment = tmp_path / "Asignacion DX 2601Def.csv"
    factors = tmp_path / "factors.csv"

    with assignment.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "grupbalance",
                "Suministrador",
                "RUT Suministrador",
                "CODIGO_CNE",
                "id Contrato",
                "Energía_kwh",
            ],
            delimiter=";",
        )
        writer.writeheader()
        for block in ContractBlock:
            writer.writerow(
                {
                    "grupbalance": f"SUM_EMELCA_{block.value}",
                    "Suministrador": "ENEL_GENERACION",
                    "RUT Suministrador": "",
                    "CODIGO_CNE": "2025/02_BS1Z2_BB_EMELCA_Enel Generación Chile",
                    "id Contrato": "",
                    "Energía_kwh": "50",
                }
            )
            writer.writerow(
                {
                    "grupbalance": f"SUM_EMELCA_{block.value}",
                    "Suministrador": "OTRO",
                    "RUT Suministrador": "",
                    "CODIGO_CNE": "OTRO",
                    "id Contrato": "",
                    "Energía_kwh": "50",
                }
            )
            writer.writerow(
                {
                    "grupbalance": f"SUM_CGED_Z2_{block.value}",
                    "Suministrador": "ENEL_GENERACION",
                    "RUT Suministrador": "",
                    "CODIGO_CNE": "2025/02_Z2_BS3_BB_CGE DISTRIBUCION",
                    "id Contrato": "",
                    "Energía_kwh": "100",
                }
            )

    with factors.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["nombre_corto", "factor_licitacion_2025_02"],
            delimiter=";",
        )
        writer.writeheader()
        for block in ContractBlock:
            writer.writerow(
                {
                    "nombre_corto": f"SUM_EMELCA_{block.value}",
                    "factor_licitacion_2025_02": "0.5",
                }
            )
            writer.writerow(
                {
                    "nombre_corto": f"SUM_CGED_Z2_{block.value}",
                    "factor_licitacion_2025_02": "1",
                }
            )

    portions = build_contract_portions(
        period="202601",
        catalog=_catalog(),
        assignment_dx_path=assignment,
        factors_path=factors,
    )

    assert {item.codigo_contrato_cne for item in portions} >= {
        "2025/02_BS1Z2_BB_EMELCA_Enel Generacion Chile S.A.",
        "2025/02_BS1Z2_BB_CGE DISTRIBUCION_Enel Generacion Chile S.A.",
    }
