"""Pruebas de ruteos FR precompilados."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.application.purchase_point_routing import (
    compile_purchase_route,
)

ROOT = Path(__file__).resolve().parents[3]


def test_compiled_route_preserves_linear_distribution() -> None:
    project = load_project_configuration(ROOT)
    route = compile_purchase_route(
        reference_factors=(("A", "0.4"), ("B", "0.35"), ("C", "0.25")),
        loss_factor="1.02",
        allowed_purchase_points=None,
        dvc_config=project.contract.dvc,
    )
    assert route.restriction_applied is False
    assert route.adjusted_sum == Decimal("1.00")
    multipliers = {point.purchase_point: point.total_multiplier for point in route.points}
    assert multipliers == {
        "A": Decimal("0.408"),
        "B": Decimal("0.3570"),
        "C": Decimal("0.2550"),
    }
    source = Decimal("-100")
    assert sum(source * point.total_multiplier for point in route.points) == Decimal("-102.0000")


def test_compiled_route_applies_restriction_once() -> None:
    project = load_project_configuration(ROOT)
    route = compile_purchase_route(
        reference_factors=(("A", "0.4"), ("B", "0.35"), ("C", "0.25")),
        loss_factor="1",
        allowed_purchase_points=("A", "C"),
        dvc_config=project.contract.dvc,
    )
    assert route.restriction_applied is True
    assert {point.purchase_point for point in route.points} == {"A", "C"}
    assert route.adjusted_sum == Decimal("1")
    assert sum(point.total_multiplier for point in route.points) == Decimal("1")
