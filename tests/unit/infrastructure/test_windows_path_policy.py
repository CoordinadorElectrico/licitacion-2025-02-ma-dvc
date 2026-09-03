"""Regresiones del presupuesto de rutas Windows productivas."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.infrastructure.windows_path_policy import (
    MINIMUM_PATH_MARGIN,
    assess_windows_path_budget,
)

pytestmark = pytest.mark.unit


def _short_absolute_workspace_root() -> Path:
    # Raíz corta absoluta, independiente del checkout del runner.
    anchor = Path.cwd().anchor or "/"
    root = Path(anchor) / "W"
    assert root.is_absolute()
    return root


def test_short_workspace_has_safe_margin() -> None:
    root = _short_absolute_workspace_root()
    budget = assess_windows_path_budget(
        runs_root=root / "runs",
        package_root=root / "packages" / "official",
        contract_id="licitacion_2025_02",
        period="202607",
        run_id="202607-20260831T164549Z-16164870565e",
    )

    assert budget.safe
    assert budget.margin >= MINIMUM_PATH_MARGIN
    assert budget.limiting.kind == "publication"


def test_long_workspace_is_rejected() -> None:
    root = _short_absolute_workspace_root() / ("workspace-largo-" * 6)
    budget = assess_windows_path_budget(
        runs_root=root / "runs",
        package_root=root / "packages" / "official",
        contract_id="licitacion_2025_02",
        period="202607",
        run_id="202607-20260831T164549Z-16164870565e",
    )

    assert not budget.safe
    assert budget.margin < MINIMUM_PATH_MARGIN
    assert budget.limiting.kind == "publication"
    assert "demasiado larga" in budget.detail


def test_staging_projection_is_shorter_than_final_publication() -> None:
    root = _short_absolute_workspace_root()
    budget = assess_windows_path_budget(
        runs_root=root / "runs",
        package_root=root / "packages" / "official",
        contract_id="licitacion_2025_02",
        period="202607",
    )
    by_kind = {candidate.kind: candidate.characters for candidate in budget.candidates}

    assert by_kind["publication_staging"] < by_kind["publication"]
