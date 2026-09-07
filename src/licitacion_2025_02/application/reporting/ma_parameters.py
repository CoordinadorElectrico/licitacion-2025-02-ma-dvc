"""Sincroniza la copia del template con el perfil numérico de la corrida.

El reporte usa valores Python. El control Excel opcional conserva fórmulas
independientes ROUND/AVERAGEIFS; nunca se sobrescribe el template de entrada.
"""

from __future__ import annotations

from copy import copy
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from ...domain.errors import DataContractError, IncompleteIndexWindowError
from ...domain.models import IndexedEnergyPriceResult
from ...domain.period import Period
from ...domain.pricing import calculate_indexed_energy_price
from ...domain.rounding import PARAMETER_NUMBER_FORMAT, ROUNDING_NOTE
from ..project_configuration import ProjectConfiguration


def synchronize_ma_template_copy(
    workbook: Any,
    project: ProjectConfiguration,
    period: Period,
    *,
    formula_control: bool = False,
) -> None:
    """Aplica el perfil nuevo solo a la copia del libro utilizada en la ejecución."""
    if not project.contract.rounding.enabled:
        return
    required = {"Precio", "Indices_CNE", "Mecanismo_Ajuste_Precios"}
    if not required.issubset(workbook.sheetnames):
        raise DataContractError("Faltan hojas obligatorias contractuales en el template MA.")
    if project.contract.indexation.coefficient_a1 != 0:
        raise DataContractError(
            "El control de este template solo implementa indexación CPI (a1=0)."
        )

    contract = project.contract
    observations = project.cpi_observations()
    price = workbook["Precio"]
    mechanism = workbook["Mecanismo_Ajuste_Precios"]
    cpi = workbook["Indices_CNE"]
    for row in cpi.iter_rows(min_row=2):
        for cell in row:
            cell.value = None
    for index, observation in enumerate(observations, start=2):
        cpi.cell(index, 1, observation.month)
        cpi.cell(index, 1).number_format = "mmm yyyy"
        cpi.cell(index, 2, float(observation.value))
        cpi.cell(index, 2).number_format = PARAMETER_NUMBER_FORMAT
    end = len(observations) + 1
    dates = f"Indices_CNE!$A$2:$A${end}"
    values = f"Indices_CNE!$B$2:$B${end}"

    mechanism["M2"] = period.first_day
    mechanism["E27"] = float(contract.ma.pmme_usd_mwh)
    mechanism["E27"].number_format = PARAMETER_NUMBER_FORMAT
    for row in range(6, 10):
        price.cell(row, 7, float(contract.price_base_usd_mwh))
        price.cell(row, 7).number_format = PARAMETER_NUMBER_FORMAT
    price["C19"] = float(contract.indexation.coefficient_a1)
    price["C20"] = float(contract.indexation.coefficient_a2)
    price["C24"] = float(contract.price_base_usd_mwh)
    price["C24"].number_format = PARAMETER_NUMBER_FORMAT
    price["C25"] = float(contract.indexation.coefficient_a1)
    price["C26"] = float(contract.indexation.coefficient_a2)
    price["C27"] = contract.proposal_date
    price["F24"] = period.first_day
    price["F24"].number_format = "mmmm yyyy"

    multipliers = contract.ma.multipliers
    threshold_entries: tuple[tuple[str, Decimal, tuple[str, ...]], ...] = (
        ("1.7x", multipliers.upper_cap, ("AG6", "I29", "Q29", "W29", "I31")),
        ("1.5x", multipliers.upper_trigger, ("AG7", "C31", "I33")),
        ("1.0x", Decimal("1"), ("AG8",)),
        ("0.5x", multipliers.lower_trigger, ("AG9", "C33", "I35")),
        ("0.3x", multipliers.lower_cap, ("AG10", "C35", "I37", "Q37", "W37")),
    )
    mapping = contract.thresholds.as_labelled_mapping()
    for row, (label, multiplier, cells) in enumerate(threshold_entries, start=6):
        mechanism[f"AD{row}"] = float(multiplier)
        for coordinate in cells:
            mechanism[coordinate] = (
                f"=ROUND({multiplier}*PMMe,3)" if formula_control else float(mapping[label])
            )
            mechanism[coordinate].number_format = PARAMETER_NUMBER_FORMAT

    current_result: IndexedEnergyPriceResult | None = None
    for row in range(41, 53):
        month = price.cell(row, 1).value
        if not isinstance(month, date | datetime):
            raise DataContractError(f"Precio!A{row} debe contener una fecha mensual.")
        target = Period(month.year, month.month)
        anchor = target.shift(-contract.indexation.lag_months)
        start = anchor.shift(-(contract.indexation.window_months - 1))
        for column, value in (
            (2, anchor.first_day),
            (3, start.first_day),
            (4, anchor.first_day),
            (6, contract.indexation.base_window_end),
            (7, contract.indexation.base_window_start),
            (8, contract.indexation.base_window_end),
        ):
            price.cell(row, column, value)
        if formula_control:
            for column, start_col, end_col in ((5, "C", "D"), (9, "G", "H")):
                conditions = f'{dates},">="&{start_col}{row},{dates},"<="&{end_col}{row}'
                formula = (
                    f"=IF(COUNTIFS({conditions})={contract.indexation.window_months},"
                    f'ROUND(AVERAGEIFS({values},{conditions}),3),"")'
                )
                price.cell(row, column, formula)
            price.cell(row, 10, f'=IFERROR(E{row}/I{row},"")')
            price.cell(row, 11, f'=IF(ISNUMBER(J{row}),ROUND($C$24*$C$26*J{row},3),"")')
        else:
            try:
                result = calculate_indexed_energy_price(contract, observations, target)
            except IncompleteIndexWindowError:
                for column in (5, 9, 10, 11):
                    price.cell(row, column).value = None
                price.cell(row, 12, "No disponible: ventana CPI incompleta")
            else:
                price.cell(row, 5, float(result.index_2_current))
                price.cell(row, 9, float(result.index_2_base))
                price.cell(row, 10, float(result.index_2_ratio))
                price.cell(row, 11, float(result.price_energy_usd_mwh))
                price.cell(row, 12).value = None
                if target == period:
                    current_result = result
        for column in (5, 9, 11):
            price.cell(row, column).number_format = PARAMETER_NUMBER_FORMAT
        price.cell(row, 10).number_format = "0.000000000"

    if formula_control:
        for coordinate, source_column in (("F25", "K"), ("F26", "E"), ("F27", "I")):
            price[coordinate] = (
                f"=IFERROR(INDEX(${source_column}$41:${source_column}$52,"
                'MATCH($F$24,$A$41:$A$52,0)),"")'
            )
        price["F28"] = '=IFERROR(F26/F27,"")'
        base = workbook["cmgYYMM_1h__BARRA"]
        upper_cap = f"ROUND({multipliers.upper_cap}*PMMe,3)"
        upper_trigger = f"ROUND({multipliers.upper_trigger}*PMMe,3)"
        lower_trigger = f"ROUND({multipliers.lower_trigger}*PMMe,3)"
        lower_cap = f"ROUND({multipliers.lower_cap}*PMMe,3)"
        base["J2"] = (
            f"=IF(G2>{upper_cap},{upper_cap},IF(G2>={upper_trigger},G2,"
            f"IF(G2>{lower_trigger},Precio!$F$25,IF(G2>={lower_cap},G2,{lower_cap}))))"
        )
        base["K2"] = "=J2-Precio!$F$25"
    else:
        if current_result is None:
            current_result = calculate_indexed_energy_price(contract, observations, period)
        price["F25"] = float(current_result.price_energy_usd_mwh)
        price["F26"] = float(current_result.index_2_current)
        price["F27"] = float(current_result.index_2_base)
        price["F28"] = float(current_result.index_2_ratio)
    for coordinate in ("F25", "F26", "F27"):
        price[coordinate].number_format = PARAMETER_NUMBER_FORMAT
    price["F28"].number_format = "0.000000000"
    price["B31"] = "PrecioEnergia(m) = ROUND(P0 * ROUND(Index_2(m),3) / ROUND(Index_2(0),3),3)"
    price["B33"] = ROUNDING_NOTE
    alignment = copy(price["B33"].alignment)
    alignment.wrap_text = True
    price["B33"].alignment = alignment
    price.row_dimensions[33].height = 45
