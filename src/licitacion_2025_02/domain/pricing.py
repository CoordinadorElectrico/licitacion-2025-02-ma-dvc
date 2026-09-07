"""Motor puro de indexación mensual del precio de energía."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal

from .contract import ContractConfig
from .errors import (
    DataContractError,
    IncompleteIndexWindowError,
    UnsupportedIndexationError,
)
from .models import IndexedEnergyPriceResult, IndexWindowResult
from .period import Period, parse_period
from .reference_data import CpiObservation


def cpi_observation_map(
    observations: Iterable[CpiObservation],
) -> dict[Period, CpiObservation]:
    """Indexa observaciones CPI y rechaza meses duplicados."""

    indexed: dict[Period, CpiObservation] = {}

    for observation in observations:
        period = Period(
            observation.month.year,
            observation.month.month,
        )

        if period in indexed:
            raise DataContractError(f"Existen dos observaciones CPI para {period.iso}.")

        indexed[period] = observation

    return indexed


def period_sequence(
    start: Period,
    count: int,
) -> tuple[Period, ...]:
    """Construye una secuencia mensual consecutiva."""

    if count <= 0:
        raise ValueError("count debe ser mayor que cero.")

    return tuple(start.shift(offset) for offset in range(count))


def calculate_index_window(
    observations: Mapping[Period, CpiObservation],
    *,
    start_period: Period,
    window_months: int,
    require_complete: bool = True,
) -> IndexWindowResult:
    """Calcula un promedio mensual y documenta íntegramente su ventana."""

    periods = period_sequence(start_period, window_months)
    missing = tuple(period for period in periods if period not in observations)

    if missing and require_complete:
        missing_text = ", ".join(period.iso for period in missing)
        raise IncompleteIndexWindowError(
            "La ventana CPI no contiene todas las observaciones requeridas. "
            f"Faltan: {missing_text}."
        )

    available_periods = tuple(period for period in periods if period in observations)

    if not available_periods:
        raise IncompleteIndexWindowError("La ventana CPI no contiene observaciones disponibles.")

    values = tuple(observations[period].value for period in available_periods)

    average = sum(values, start=Decimal("0")) / Decimal(len(values))

    return IndexWindowResult(
        start_period=periods[0],
        end_period=periods[-1],
        periods=available_periods,
        values=values,
        average=average,
    )


def calculate_cpi_base_index(
    contract: ContractConfig,
    observations: Iterable[CpiObservation],
) -> IndexWindowResult:
    """Calcula ``Index_2(0)`` desde la ventana base contractual."""

    indexation = contract.indexation
    indexed = cpi_observation_map(observations)
    start_period = Period(
        indexation.base_window_start.year,
        indexation.base_window_start.month,
    )

    result = calculate_index_window(
        indexed,
        start_period=start_period,
        window_months=indexation.window_months,
        require_complete=indexation.require_complete_window,
    )

    expected_end = Period(
        indexation.base_window_end.year,
        indexation.base_window_end.month,
    )

    if result.end_period != expected_end:
        raise DataContractError(
            "La ventana base CPI calculada no coincide con la fecha final "
            f"contractual: calculada={result.end_period.iso}, "
            f"esperada={expected_end.iso}."
        )

    return result


def calculate_cpi_period_index(
    contract: ContractConfig,
    observations: Iterable[CpiObservation],
    period: str | Period,
) -> IndexWindowResult:
    """Calcula ``Index_2(m)`` con rezago y ventana definidos en el contrato."""

    parsed = parse_period(period)
    indexation = contract.indexation
    anchor = parsed.shift(-indexation.lag_months)
    start_period = anchor.shift(-(indexation.window_months - 1))
    indexed = cpi_observation_map(observations)

    return calculate_index_window(
        indexed,
        start_period=start_period,
        window_months=indexation.window_months,
        require_complete=indexation.require_complete_window,
    )


def calculate_indexed_energy_price(
    contract: ContractConfig,
    observations: Iterable[CpiObservation],
    period: str | Period,
    *,
    index_1_base: Decimal | None = None,
    index_1_current: Decimal | None = None,
) -> IndexedEnergyPriceResult:
    """Calcula el precio mensual indexado sin depender de Excel."""

    parsed = parse_period(period)
    observations_tuple = tuple(observations)
    indexation = contract.indexation

    base_window = calculate_cpi_base_index(
        contract,
        observations_tuple,
    )
    current_window = calculate_cpi_period_index(
        contract,
        observations_tuple,
        parsed,
    )

    contribution_1 = Decimal("0")

    if indexation.coefficient_a1 != 0:
        if index_1_base is None or index_1_current is None:
            raise UnsupportedIndexationError(
                "La configuración contractual asigna un coeficiente distinto "
                "de cero a Index_1, pero no se entregaron sus valores base y "
                "mensual."
            )
        if index_1_base == 0:
            raise DataContractError("Index_1(0) no puede ser cero.")
        contribution_1 = indexation.coefficient_a1 * index_1_current / index_1_base

    base_index = contract.rounding.apply(base_window.average)
    current_index = contract.rounding.apply(current_window.average)
    if base_index == 0:
        raise DataContractError("Index_2(0) no puede ser cero.")

    contribution_2 = indexation.coefficient_a2 * current_index / base_index
    if contract.rounding.enabled and indexation.coefficient_a1 == 0:
        # P0 * indice_m / indice_0: multiply the finite numerator before division.
        unrounded_price = (
            contract.price_base_usd_mwh * indexation.coefficient_a2 * current_index / base_index
        )
    else:
        unrounded_price = contract.price_base_usd_mwh * (contribution_1 + contribution_2)
    price = contract.rounding.apply(unrounded_price)

    return IndexedEnergyPriceResult(
        period=parsed,
        price_base_usd_mwh=contract.price_base_usd_mwh,
        coefficient_a1=indexation.coefficient_a1,
        coefficient_a2=indexation.coefficient_a2,
        index_1_base=index_1_base,
        index_1_current=index_1_current,
        index_2_base=base_index,
        index_2_current=current_index,
        index_2_base_window=base_window,
        index_2_current_window=current_window,
        price_energy_usd_mwh=price,
        rounding_policy=contract.rounding,
        unrounded_price_energy_usd_mwh=unrounded_price,
    )


__all__ = [
    "calculate_cpi_base_index",
    "calculate_cpi_period_index",
    "calculate_index_window",
    "calculate_indexed_energy_price",
    "cpi_observation_map",
    "period_sequence",
]
