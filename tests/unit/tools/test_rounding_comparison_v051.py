"""El delta económico puede ser no nulo; debe explicarse por MA manteniendo energía."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tools.uat import rounding_v051 as audit

pytestmark = pytest.mark.unit


def _csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def _fixture(root: Path, *, new: bool) -> Any:
    root.mkdir()
    (root / "run_manifest.json").write_text("{}", encoding="utf-8")
    config = root / "inputs/effective/config/contracts"
    config.mkdir(parents=True)
    config.joinpath("contract.toml").write_text(
        '[indexation]\ncoefficient_a1="0"\ncoefficient_a2="1"\n[ma]\npmme_usd_mwh="86.072"\n',
        encoding="utf-8",
    )
    pc: dict[str, Any] = {
        "price_base_usd_mwh": "98.699",
        "index_2_base": "322.774",
        "index_2_current": "327.241",
        "price_energy_usd_mwh": "100.065",
        "index_2_base_window": {
            "values": ["320.795", "321.465", "322.561", "323.048", "323.976", "324.800"]
        },
        "index_2_current_window": {
            "values": ["324.122", "324.054", "325.252", "326.785", "330.213", "333.020"]
        },
    }
    if new:
        pc["rounding"] = {"policy_id": "cne_parameters_3dp_v1"}
    root.joinpath("mai_15min__202607__resumen.json").write_text(
        json.dumps({"price_calculation": pc}), encoding="utf-8"
    )
    all_dvc = []
    for zone in ("Z2", "Z3"):
        ma = (
            Decimal("25.822") - Decimal("100.065")
            if new
            else Decimal("25.8216") - Decimal("100.0648837314014700680816567")
        )
        row = {
            "zona": zone,
            "intervalo_operacional": "20260701_01_1",
            "cmg_usd_mwh": "20",
            "pci_usd_mwh": "25.822" if new else "25.8216",
            "mai_usd_mwh": str(ma),
            "banda_ma": "lower_capped",
        }
        _csv(root / f"mai_15min__{zone.lower()}__202607.csv", [row])
        all_dvc.append(
            {
                "zona": zone,
                "intervalo_operacional": row["intervalo_operacional"],
                "barra_punto_compra": "BAR",
                "energia_punto_compra_kwh": "-1000",
                "factor_modulacion": "1",
                "energia_equivalente_mwh": "1",
                "dvc_usd": str(ma),
            }
        )
    _csv(root / "dvc_15min__202607.csv", all_dvc)
    return SimpleNamespace(
        period="202607",
        contract_id="licitacion_2025_02",
        run_id="new" if new else "old",
        git=SimpleNamespace(commit="b" * 40 if new else "a" * 40),
        files=[SimpleNamespace(logical_path="data/raw/source.csv", role="input", sha256="a" * 64)],
    )


def test_independent_comparison_explains_nonzero_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_root, new_root = tmp_path / "old", tmp_path / "new"
    old, new = _fixture(old_root, new=False), _fixture(new_root, new=True)
    monkeypatch.setattr(audit, "_manifest", lambda root: old if root == old_root else new)
    monkeypatch.setattr(audit, "_file", lambda root, _manifest, name: root / name)
    result = audit.compare(old_root, new_root)
    assert result["status"] == "PASS"
    assert Decimal(result["delta_total_usd"]) != 0
    assert result["indexed_price"] == "100.065"
    assert result["dvc_rows"] == 2
    assert tmp_path.as_posix() not in json.dumps(result).replace("\\", "/")
    new.files[0].sha256 = "b" * 64
    with pytest.raises(ValueError, match="insumos"):
        audit.compare(old_root, new_root)


def test_comparison_blocks_unexplained_energy_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_root, new_root = tmp_path / "old", tmp_path / "new"
    old, new = _fixture(old_root, new=False), _fixture(new_root, new=True)
    monkeypatch.setattr(audit, "_manifest", lambda root: old if root == old_root else new)
    monkeypatch.setattr(audit, "_file", lambda root, _manifest, name: root / name)
    path = new_root / "dvc_15min__202607.csv"
    path.write_text(path.read_text(encoding="utf-8").replace(";1;1;", ";1;2;"), encoding="utf-8")
    with pytest.raises(ValueError, match="energía"):
        audit.compare(old_root, new_root)
