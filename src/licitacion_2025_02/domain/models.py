"""Modelos inmutables del motor contractual de precio y MA."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from .period import Period
from .rounding import ParameterRoundingPolicy
from .units import decimal_to_text


class MaBand(StrEnum):
    """Cinco casos regulatorios del Mecanismo de Ajuste de Precios."""

    LOWER_CAPPED = "inferior_limitado"
    LOWER_ACTIVE = "inferior_activo"
    CENTRAL_NO_ADJUSTMENT = "central_sin_ajuste"
    UPPER_ACTIVE = "superior_activo"
    UPPER_CAPPED = "superior_limitado"


@dataclass(frozen=True, slots=True)
class IndexWindowResult:
    """Ventana mensual completa utilizada para construir un índice promedio."""

    start_period: Period
    end_period: Period
    periods: tuple[Period, ...]
    values: tuple[Decimal, ...]
    average: Decimal

    @property
    def observation_count(self) -> int:
        """Cantidad de observaciones incluidas en la ventana."""

        return len(self.values)

    def as_dict(self) -> dict[str, object]:
        """Representación serializable y estable del resultado."""

        return {
            "start_period": self.start_period.iso,
            "end_period": self.end_period.iso,
            "periods": [period.iso for period in self.periods],
            "values": [decimal_to_text(value) for value in self.values],
            "observation_count": self.observation_count,
            "average": decimal_to_text(self.average),
        }


@dataclass(frozen=True, slots=True)
class IndexedEnergyPriceResult:
    """Resultado completo de la indexación mensual del precio de energía."""

    period: Period
    price_base_usd_mwh: Decimal
    coefficient_a1: Decimal
    coefficient_a2: Decimal
    index_1_base: Decimal | None
    index_1_current: Decimal | None
    index_2_base: Decimal
    index_2_current: Decimal
    index_2_base_window: IndexWindowResult
    index_2_current_window: IndexWindowResult
    price_energy_usd_mwh: Decimal
    rounding_policy: ParameterRoundingPolicy = field(default_factory=ParameterRoundingPolicy)
    unrounded_price_energy_usd_mwh: Decimal | None = None

    @property
    def index_2_ratio(self) -> Decimal:
        """Razón mensual del CPI respecto de su valor base."""

        return self.index_2_current / self.index_2_base

    def as_dict(self) -> dict[str, object]:
        """Representación serializable y auditable."""

        result: dict[str, object] = {
            "period": self.period.iso,
            "price_base_usd_mwh": decimal_to_text(self.price_base_usd_mwh),
            "coefficient_a1": decimal_to_text(self.coefficient_a1),
            "coefficient_a2": decimal_to_text(self.coefficient_a2),
            "index_1_base": (
                None if self.index_1_base is None else decimal_to_text(self.index_1_base)
            ),
            "index_1_current": (
                None if self.index_1_current is None else decimal_to_text(self.index_1_current)
            ),
            "index_2_base": decimal_to_text(self.index_2_base),
            "index_2_current": decimal_to_text(self.index_2_current),
            "index_2_ratio": decimal_to_text(self.index_2_ratio),
            "index_2_base_window": self.index_2_base_window.as_dict(),
            "index_2_current_window": self.index_2_current_window.as_dict(),
            "price_energy_usd_mwh": decimal_to_text(self.price_energy_usd_mwh),
        }
        if self.rounding_policy.enabled:
            result["rounding"] = {
                **self.rounding_policy.model_dump(mode="json"),
                "base_index_raw": decimal_to_text(self.index_2_base_window.average),
                "current_index_raw": decimal_to_text(self.index_2_current_window.average),
                "price_after_rounded_indices_before_final_rounding": (
                    None
                    if self.unrounded_price_energy_usd_mwh is None
                    else decimal_to_text(self.unrounded_price_energy_usd_mwh)
                ),
                "operation_order": [
                    "average",
                    "round_indices",
                    "multiply",
                    "divide",
                    "round_price",
                ],
            }
        return result


@dataclass(frozen=True, slots=True)
class MaCalculationResult:
    """Resultado de aplicar las bandas del MA a un CMg."""

    cmg_usd_mwh: Decimal
    price_energy_usd_mwh: Decimal
    pci_usd_mwh: Decimal
    mai_usd_mwh: Decimal
    band: MaBand

    def as_dict(self) -> dict[str, str]:
        """Representación serializable del cálculo intervalar."""

        return {
            "cmg_usd_mwh": decimal_to_text(self.cmg_usd_mwh),
            "precio_energia_indexado_usd_mwh": decimal_to_text(self.price_energy_usd_mwh),
            "pci_usd_mwh": decimal_to_text(self.pci_usd_mwh),
            "mai_usd_mwh": decimal_to_text(self.mai_usd_mwh),
            "banda_ma": self.band.value,
        }


__all__ = [
    "IndexWindowResult",
    "IndexedEnergyPriceResult",
    "MaBand",
    "MaCalculationResult",
]
