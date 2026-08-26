"""Pruebas de las claves contractuales preparadas para la Fase 3."""

from __future__ import annotations

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contract_allocation import (
    ContractAllocationKey,
    ContractIdentity,
)
from licitacion_2025_02.domain.contractual_dimensions import ContractBlock


def test_contract_allocation_key_preserves_exact_cne_identity() -> None:
    identity = ContractIdentity(
        codigo_contrato_cne="2025/02-A",
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación",
    )
    key = ContractAllocationKey(
        nombre_corto="SUM_EMELCA_A",
        concesionaria_id="EMELCA",
        distribuidora_id="EMELCA",
        grupo_balance_id="SUM_EMELCA",
        grupo_balance_fuente="SUM_EMELCA_A",
        zona=ZoneId.Z2,
        bloque_id=ContractBlock.A,
        contrato=identity,
    )

    assert key.zona.value == "Z2"
    assert key.bloque_id.value == "A"
    assert key.contrato.codigo_contrato_cne == "2025/02-A"
    assert key.contrato.suministrador_nombre_fuente == "Enel Generación"
