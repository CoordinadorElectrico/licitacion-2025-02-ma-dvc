from __future__ import annotations

from decimal import Decimal

from licitacion_2025_02.application.purchase_point_routing import compile_purchase_route
from licitacion_2025_02.domain.contract import DvcConfig


def test_contractual_route_is_linear_for_split_energy() -> None:
    config = DvcConfig(
        kwh_per_mwh=Decimal("1000"),
        withdrawal_sign_multiplier=Decimal("-1"),
        reference_sum_tolerance=Decimal("1e-9"),
        factor_tolerance=Decimal("1e-9"),
        zero_energy_tolerance_mwh=Decimal("1e-12"),
    )
    route = compile_purchase_route(
        reference_factors=(("P1", Decimal("0.4")), ("P2", Decimal("0.6"))),
        loss_factor=Decimal("1.02"),
        allowed_purchase_points=None,
        dvc_config=config,
    )
    total = Decimal("100")
    pieces = (Decimal("25"), Decimal("75"))
    for point in route.points:
        aggregate = total * point.total_multiplier
        detailed = sum((piece * point.total_multiplier for piece in pieces), Decimal("0"))
        assert detailed == aggregate
