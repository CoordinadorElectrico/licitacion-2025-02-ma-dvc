"""Redondeo contractual explícito; nunca modifica el contexto decimal global."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

LEGACY_POLICY: Final = "legacy_full_precision_v1"
CNE_3DP_POLICY: Final = "cne_parameters_3dp_v1"
PARAMETER_QUANTUM = Decimal("0.001")
PARAMETER_NUMBER_FORMAT = "#,##0.000"
ROUNDING_NOTE = (
    "Desde v0.5.1, Index_2(0), Index_2(m), el precio de energía indexado y los "
    "productos 0,3; 0,5; 1; 1,5 y 1,7 por PMMe se redondean a 3 decimales "
    "(ROUND_HALF_UP) antes de aplicarse. No se redondean adicionalmente CMg, MAi, "
    "energía ni DVC."
)


class ParameterRoundingPolicy(BaseModel):
    """Sin campo en un snapshot antiguo, se conserva la política histórica."""

    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True)
    policy_id: Literal["legacy_full_precision_v1", "cne_parameters_3dp_v1"] = LEGACY_POLICY
    decimal_places: Literal[3] = 3
    rounding_mode: Literal["ROUND_HALF_UP"] = "ROUND_HALF_UP"

    @property
    def enabled(self) -> bool:
        return self.policy_id == CNE_3DP_POLICY

    def apply(self, value: Decimal) -> Decimal:
        """Redondea solo los parámetros llamados explícitamente por el dominio."""
        if not value.is_finite():
            raise ValueError("El parámetro de redondeo debe ser finito.")
        if not self.enabled:
            return value
        return value.quantize(PARAMETER_QUANTUM, rounding=ROUND_HALF_UP)
