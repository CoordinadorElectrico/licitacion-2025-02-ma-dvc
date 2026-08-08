"""Controles de coherencia entre licitación, contrato y runtime."""

from __future__ import annotations

from ..domain.contract import ContractConfig
from ..domain.tender import TenderSpecification, TenderStatus
from ..domain.validation import (
    RuntimeCompatibilityConfig,
    ValidationCategory,
    ValidationCheck,
    ValidationStatus,
)


def _check(
    check_id: str,
    status: ValidationStatus,
    title: str,
    message: str,
    *,
    observed: dict[str, object],
    expected: dict[str, object],
) -> ValidationCheck:
    return ValidationCheck(
        check_id=check_id,
        category=ValidationCategory.COMPATIBILITY,
        status=status,
        title=title,
        message=message,
        observed=observed,
        expected=expected,
    )


def tender_contract_checks(
    tender: TenderSpecification,
    contract: ContractConfig,
) -> tuple[ValidationCheck, ...]:
    """Valida que la adjudicación declarativa reproduzca el contrato ejecutable."""

    award = tender.award
    tender_points = {item.point_id: item for item in tender.electrical_points}
    contract_zones = {point.zone.value: point for point in contract.offer_points}
    tender_zones = {zone.zone_id: zone for zone in tender.zones}

    identity_ok = tender.tender_id == contract.contract_id
    period_ok = (
        tender.supply_start == contract.supply_start and tender.supply_end == contract.supply_end
    )
    award_ok = award is not None and (
        award.supplier_id == contract.supplier_id
        and award.supplier_name == contract.supplier_name
        and award.currency == contract.currency
        and award.price_usd_mwh == contract.price_base_usd_mwh
    )

    point_errors: list[str] = []
    for zone_id, contract_point in contract_zones.items():
        zone = tender_zones.get(zone_id)
        if zone is None or len(zone.offer_point_ids) != 1:
            point_errors.append(zone_id)
            continue
        point = tender_points[zone.offer_point_ids[0]]
        aliases = {value.casefold() for value in (point.official_name, *point.aliases)}
        expected_names = {
            contract_point.source_bar_name.casefold(),
            contract_point.official_bar_name.casefold(),
            contract_point.modulation_bar_name.casefold(),
        }
        if point.tension_kv != contract_point.tension_kv or not aliases.intersection(
            expected_names
        ):
            point_errors.append(zone_id)

    checks = (
        _check(
            "compatibility.tender_contract_identity",
            ValidationStatus.PASS if identity_ok else ValidationStatus.FAIL,
            "Vínculo licitación-contrato",
            "La identidad de licitación coincide con el contrato."
            if identity_ok
            else "La licitación seleccionada no corresponde al contrato.",
            observed={"tender_id": tender.tender_id, "contract_id": contract.contract_id},
            expected={"equal": True},
        ),
        _check(
            "compatibility.tender_productive",
            ValidationStatus.PASS
            if tender.status == TenderStatus.PRODUCTIVE
            else ValidationStatus.FAIL,
            "Estado productivo de la licitación",
            "La especificación está habilitada para operación productiva."
            if tender.status == TenderStatus.PRODUCTIVE
            else "Una especificación draft/retired no puede operar productivamente.",
            observed={"status": tender.status.value},
            expected={"status": TenderStatus.PRODUCTIVE.value},
        ),
        _check(
            "compatibility.supply_period",
            ValidationStatus.PASS if period_ok else ValidationStatus.FAIL,
            "Período de suministro",
            "Contrato y licitación declaran la misma vigencia."
            if period_ok
            else "Contrato y licitación declaran vigencias diferentes.",
            observed={
                "tender": [tender.supply_start.isoformat(), tender.supply_end.isoformat()],
                "contract": [contract.supply_start.isoformat(), contract.supply_end.isoformat()],
            },
            expected={"equal": True},
        ),
        _check(
            "compatibility.award",
            ValidationStatus.PASS if award_ok else ValidationStatus.FAIL,
            "Adjudicación",
            "Proveedor, moneda y precio coinciden."
            if award_ok
            else "La adjudicación no reproduce el contrato ejecutable.",
            observed={
                "supplier_id": None if award is None else award.supplier_id,
                "supplier_name": None if award is None else award.supplier_name,
                "currency": None if award is None else award.currency,
                "price_usd_mwh": None if award is None else str(award.price_usd_mwh),
            },
            expected={
                "supplier_id": contract.supplier_id,
                "supplier_name": contract.supplier_name,
                "currency": contract.currency,
                "price_usd_mwh": str(contract.price_base_usd_mwh),
            },
        ),
        _check(
            "compatibility.offer_points",
            ValidationStatus.PASS if not point_errors else ValidationStatus.FAIL,
            "Puntos de oferta",
            "Zonas, barras y tensiones son coherentes."
            if not point_errors
            else "Existen puntos de oferta incompatibles.",
            observed={"invalid_zones": point_errors},
            expected={"invalid_zones": []},
        ),
    )
    return checks


def runtime_compatibility_check(
    tender: TenderSpecification,
    runtime: RuntimeCompatibilityConfig,
) -> ValidationCheck:
    """Impide ejecutar perfiles que exceden las capacidades del runtime actual."""

    tender_zones = set(tender.zone_ids)
    supported = set(runtime.supported_zone_ids)
    zones_ok = (
        tender_zones == supported if runtime.require_exact_zone_set else tender_zones <= supported
    )
    capabilities_ok = (
        (not tender.capabilities.ma_enabled or runtime.supports_ma)
        and (not tender.capabilities.dvc_enabled or runtime.supports_dvc)
        and (not tender.capabilities.power_enabled or runtime.supports_power)
    )
    status = ValidationStatus.PASS if zones_ok and capabilities_ok else ValidationStatus.FAIL
    return ValidationCheck(
        check_id="compatibility.runtime_capabilities",
        category=ValidationCategory.COMPATIBILITY,
        status=status,
        title="Compatibilidad con el runtime productivo",
        message=(
            "La topología y capacidades son ejecutables por el runtime actual."
            if status == ValidationStatus.PASS
            else "La especificación es válida como configuración, pero no es ejecutable por este runtime."
        ),
        observed={
            "zones": sorted(tender_zones),
            "ma": tender.capabilities.ma_enabled,
            "dvc": tender.capabilities.dvc_enabled,
            "power": tender.capabilities.power_enabled,
        },
        expected={
            "supported_zones": sorted(supported),
            "require_exact_zone_set": runtime.require_exact_zone_set,
            "supports_ma": runtime.supports_ma,
            "supports_dvc": runtime.supports_dvc,
            "supports_power": runtime.supports_power,
        },
    )


__all__ = ["runtime_compatibility_check", "tender_contract_checks"]
