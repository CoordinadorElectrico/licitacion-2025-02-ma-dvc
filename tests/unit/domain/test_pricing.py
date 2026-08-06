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
)
from licitacion_2025_02.domain.pricing import (
    calculate_cpi_base_index,
    calculate_cpi_period_index,
    calculate_indexed_energy_price,
    cpi_observation_map,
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
