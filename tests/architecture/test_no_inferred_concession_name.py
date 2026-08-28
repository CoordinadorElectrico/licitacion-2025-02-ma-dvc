from pathlib import Path

from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    ContractPortionV1,
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.domain.contractual_dimensions import ContractualDimensionEntry


def test_inferred_concession_name_is_not_part_of_contractual_models() -> None:
    removed = "concesionaria" + "_nombre"
    models = (
        ContractualDimensionEntry,
        ContractPortionV1,
        AssignedWithdrawalContractV1,
        PurchasePointContractEnergyV1,
        DVCContractIntervalV1,
    )
    assert all(removed not in model.model_fields for model in models)


def test_master_contractual_dimensions_does_not_publish_inferred_name() -> None:
    removed = "concesionaria" + "_nombre"
    root = Path(__file__).resolve().parents[2]
    header = (
        (root / "inputs" / "master" / "dvc" / "dimensiones_contractuales_licitacion_2025_02.csv")
        .read_text(encoding="utf-8")
        .splitlines()[0]
        .split(";")
    )
    assert removed not in header
