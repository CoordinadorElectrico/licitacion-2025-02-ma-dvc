"""Pruebas de entrada/salida de artefactos versionados."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from licitacion_2025_02.domain.artifacts import MAIntervalV2
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.models import MaBand
from licitacion_2025_02.infrastructure.artifact_io import (
    read_artifact_csv,
    write_artifact_csv,
)

pytestmark = pytest.mark.artifact


def ma_record() -> MAIntervalV2:
    return MAIntervalV2(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        cuarto_hora=1,
        hora_mes_operacional=1,
        intervalo_operacional="20260601_01_1",
        timestamp_referencia="2026-06-01T00:00",
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        barra_oferta="A.JAHUEL",
        tension_oferta_kv=220,
        cmg_usd_mwh=Decimal("50"),
        precio_energia_indexado_usd_mwh=Decimal("100"),
        pci_usd_mwh=Decimal("100"),
        pmme_usd_mwh=Decimal("86.072"),
        limite_inferior_usd_mwh=Decimal("25.8216"),
        limite_activacion_inferior_usd_mwh=Decimal("43.0360"),
        limite_activacion_superior_usd_mwh=Decimal("129.1080"),
        limite_superior_usd_mwh=Decimal("146.3224"),
        banda_ma=MaBand.CENTRAL_NO_ADJUSTMENT,
        mai_usd_mwh=Decimal("0"),
        fuente_cmg="cmg.csv",
        metodologia_calculo="metodo",
        motor_calculo="python_decimal",
    )


def test_artifact_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "ma.csv"
    write_artifact_csv(path, MAIntervalV2, [ma_record()])
    loaded = read_artifact_csv(path, MAIntervalV2)

    assert loaded == [ma_record()]
    assert loaded[0].cmg_usd_mwh == Decimal("50")


def test_artifact_rejects_header_reordering(tmp_path: Path) -> None:
    path = tmp_path / "ma.csv"
    path.write_text(
        "artifact_type;schema_version\nma_interval;2.0.0\n",
        encoding="utf-8",
    )

    with pytest.raises(DataContractError, match="Encabezado incompatible"):
        read_artifact_csv(path, MAIntervalV2)
