"""Pruebas del SBOM SPDX generado desde el lock reproducible."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.build.sbom import generate_sbom, spdx_id

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def test_spdx_id_is_stable_and_safe() -> None:
    assert spdx_id("licitacion-2025-02-ma-dvc") == ("SPDXRef-Package-licitacion-2025-02-ma-dvc")
    assert spdx_id("flet[desktop]") == "SPDXRef-Package-flet-desktop"


def test_generate_sbom_covers_locked_flet_and_project(tmp_path: Path) -> None:
    destination = tmp_path / "SBOM.spdx.json"

    payload = generate_sbom(ROOT, destination)
    persisted = json.loads(destination.read_text(encoding="utf-8"))
    packages = {item["name"]: item for item in persisted["packages"]}

    assert payload == persisted
    assert persisted["spdxVersion"] == "SPDX-2.3"
    assert "flet" in packages
    assert packages["flet"]["versionInfo"] == "0.86.5"
    assert persisted["documentDescribes"] == ["SPDXRef-Package-licitacion-2025-02-ma-dvc"]
