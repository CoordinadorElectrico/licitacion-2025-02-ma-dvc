"""Pruebas del motor puro de indexación contractual."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.domain.errors import (
    DataContractError,
    IncompleteIndexWindowError,
    UnsupportedIndexationError,
)
from licitacion_2025_02.domain.pricing import (
    calculate_cpi_base_index,
    calculate_cpi_period_index,
    calculate_index_window,
    calculate_indexed_energy_price,
    cpi_observation_map,
    period_sequence,
)
from licitacion_2025_02.domain.reference_data import CpiObservation


@pytest.mark.unit
def test_base_index_uses_exactly_six_cpi_observations() -> None:
    project = load_project_configuration()
    result = calculate_cpi_base_index(
        project.contract,
        project.cpi_observations(),
    )

    assert result.observation_count == 6
    assert result.start_period.iso == "2025-04"
    assert result.end_period.iso == "2025-09"
    assert result.average == Decimal("322.7741666666666666666666667")


@pytest.mark.unit
def test_june_2026_uses_october_2025_to_march_2026() -> None:
    project = load_project_configuration()
    result = calculate_cpi_period_index(
        project.contract,
        project.cpi_observations(),
        "2026-06",
    )

    assert [period.iso for period in result.periods] == [
        "2025-10",
        "2025-11",
        "2025-12",
        "2026-01",
        "2026-02",
        "2026-03",
    ]
    assert result.average == Decimal("325.871")


@pytest.mark.unit
def test_incomplete_window_is_rejected() -> None:
    project = load_project_configuration()
    observations = tuple(
        observation
        for observation in project.cpi_observations()
        if observation.month != date(2026, 3, 1)
    )

    with pytest.raises(IncompleteIndexWindowError):
        calculate_indexed_energy_price(
            project.contract,
            observations,
            "2026-06",
        )


@pytest.mark.unit
def test_duplicate_cpi_month_is_rejected() -> None:
    observation = CpiObservation(
        month=date(2025, 4, 1),
        value=Decimal("320.795"),
        source="CNE/BLS",
        source_document="control",
        downloaded_on=date(2026, 1, 1),
    )

    with pytest.raises(DataContractError):
        cpi_observation_map((observation, observation))


@pytest.mark.unit
def test_period_sequence_requires_positive_count() -> None:
    from licitacion_2025_02.domain.period import Period

    with pytest.raises(ValueError, match="mayor que cero"):
        period_sequence(Period(2026, 1), 0)


@pytest.mark.unit
def test_index_window_requires_at_least_one_available_observation() -> None:
    from licitacion_2025_02.domain.period import Period

    with pytest.raises(IncompleteIndexWindowError, match="no contiene observaciones disponibles"):
        calculate_index_window(
            {},
            start_period=Period(2026, 1),
            window_months=2,
            require_complete=False,
        )


@pytest.mark.unit
def test_index_1_requires_base_and_current_values_when_coefficient_is_nonzero() -> None:
    project = load_project_configuration()
    indexation = project.contract.indexation.model_copy(
        update={"coefficient_a1": Decimal("0.25"), "coefficient_a2": Decimal("0.75")}
    )
    contract = project.contract.model_copy(update={"indexation": indexation})

    with pytest.raises(UnsupportedIndexationError, match="no se entregaron"):
        calculate_indexed_energy_price(
            contract,
            project.cpi_observations(),
            "2026-06",
        )


@pytest.mark.unit
def test_index_1_rejects_zero_base_value() -> None:
    project = load_project_configuration()
    indexation = project.contract.indexation.model_copy(
        update={"coefficient_a1": Decimal("0.25"), "coefficient_a2": Decimal("0.75")}
    )
    contract = project.contract.model_copy(update={"indexation": indexation})

    with pytest.raises(DataContractError, match=r"Index_1\(0\) no puede ser cero"):
        calculate_indexed_energy_price(
            contract,
            project.cpi_observations(),
            "2026-06",
            index_1_base=Decimal("0"),
            index_1_current=Decimal("100"),
        )


@pytest.mark.unit
def test_index_1_contribution_is_included_in_indexed_price() -> None:
    project = load_project_configuration()
    indexation = project.contract.indexation.model_copy(
        update={"coefficient_a1": Decimal("0.25"), "coefficient_a2": Decimal("0.75")}
    )
    contract = project.contract.model_copy(update={"indexation": indexation})

    result = calculate_indexed_energy_price(
        contract,
        project.cpi_observations(),
        "2026-06",
        index_1_base=Decimal("100"),
        index_1_current=Decimal("110"),
    )

    contribution_1 = Decimal("0.25") * Decimal("110") / Decimal("100")
    contribution_2 = Decimal("0.75") * result.index_2_current / result.index_2_base
    expected_factor = contribution_1 + contribution_2
    assert result.price_energy_usd_mwh == contract.rounding.apply(
        contract.price_base_usd_mwh * expected_factor
    )


@pytest.mark.unit
def test_indexed_price_rejects_zero_cpi_base_average_even_for_constructed_fixture() -> None:
    project = load_project_configuration()
    observations = tuple(
        CpiObservation.model_construct(
            month=observation.month,
            value=(
                Decimal("0")
                if date(2025, 4, 1) <= observation.month <= date(2025, 9, 1)
                else observation.value
            ),
            source=observation.source,
            source_document=observation.source_document,
            downloaded_on=observation.downloaded_on,
            is_substitution=observation.is_substitution,
            notes=observation.notes,
        )
        for observation in project.cpi_observations()
    )

    with pytest.raises(DataContractError, match=r"Index_2\(0\) no puede ser cero"):
        calculate_indexed_energy_price(
            project.contract,
            observations,
            "2026-06",
        )
