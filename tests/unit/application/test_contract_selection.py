"""Pruebas del selector de perfiles contractuales."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.application.contract_selection import ContractCatalog
from licitacion_2025_02.domain.errors import UserInputError

ROOT = Path(__file__).resolve().parents[3]


def test_catalog_discovers_default_contract() -> None:
    catalog = ContractCatalog.discover(ROOT)

    assert [item.contract_id for item in catalog.profiles] == ["licitacion_2025_02"]
    assert catalog.resolve().name == "licitacion_2025_02.toml"
    assert catalog.resolve("licitacion_2025_02") == catalog.resolve()
    assert catalog.resolve("licitacion_2025_02.toml") == catalog.resolve()


def test_catalog_rejects_unknown_selector() -> None:
    catalog = ContractCatalog.discover(ROOT)

    with pytest.raises(UserInputError, match="Contrato no encontrado"):
        catalog.resolve("licitacion_inexistente")


def test_catalog_supports_multiple_contract_profiles(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        "[project]\nname = 'catalog-test'\nversion = '0.0.0'\n",
        encoding="utf-8",
    )
    contracts_dir = tmp_path / "config" / "contracts"
    contracts_dir.mkdir(parents=True)
    source = (ROOT / "config" / "contracts" / "licitacion_2025_02.toml").read_text(encoding="utf-8")
    future = source.replace(
        'contract_id = "licitacion_2025_02"',
        'contract_id = "licitacion_2027_demo"',
    ).replace(
        'name = "Licitación de Suministro 2025/02 — MA y DVC"',
        'name = "Licitación demostrativa 2027"',
    )
    (contracts_dir / "licitacion_2025_02.toml").write_text(source, encoding="utf-8")
    (contracts_dir / "licitacion_2027_demo.toml").write_text(future, encoding="utf-8")

    catalog = ContractCatalog.discover(tmp_path)

    assert {profile.contract_id for profile in catalog.profiles} == {
        "licitacion_2025_02",
        "licitacion_2027_demo",
    }
    assert catalog.resolve("licitacion_2027_demo").name == "licitacion_2027_demo.toml"
