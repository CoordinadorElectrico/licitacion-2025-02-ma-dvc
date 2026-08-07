"""Controles mínimos obligatorios de una corrida mensual completa."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from ..domain.artifacts import (
    ArtifactModel,
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from ..domain.contract import ZoneId
from ..domain.errors import DataContractError
from ..domain.period import Period, parse_period
from ..infrastructure.artifact_io import iter_artifact_csv
from ..infrastructure.config import write_json_atomic
from .monthly_workflow import MonthlyPaths
from .project_configuration import ProjectConfiguration

ControlStatus = Literal["PASS", "WARNING", "FAIL"]


@dataclass(frozen=True, slots=True)
class MonthlyCheck:
    """Resultado de un control mensual básico."""

    check_id: str
    status: ControlStatus
    message: str
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class MonthlyControlReport:
    """Informe mínimo previo a considerar completa una corrida."""

    contract_id: str
    period: str
    status: ControlStatus
    checks: tuple[MonthlyCheck, ...]
    output_path: str

    @property
    def passed(self) -> bool:
        return self.status != "FAIL"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0",
            "contract_id": self.contract_id,
            "period": self.period,
            "status": self.status,
            "checks": [check.to_dict() for check in self.checks],
            "output_path": self.output_path,
        }


def _count_artifact[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
) -> int:
    return sum(1 for _ in iter_artifact_csv(path, model_type))


def _required_profile_int(
    profile: Mapping[str, object],
    key: str,
) -> int:
    """Obtiene un entero obligatorio desde el perfil operacional."""

    value = profile.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise DataContractError(
            f"El perfil operacional contiene un valor inválido para {key!r}: {value!r}."
        )
    return value


def run_monthly_controls(
    project: ProjectConfiguration,
    period: str | Period,
    paths: MonthlyPaths,
) -> MonthlyControlReport:
    """Valida schemas, cobertura e invariantes económicas fundamentales."""

    parsed = parse_period(period)
    expected_profile = project.expected_calendar_profile(parsed)
    expected_intervals = _required_profile_int(
        expected_profile,
        "expected_15min_intervals_per_zone",
    )
    expected_hours = _required_profile_int(
        expected_profile,
        "expected_operational_hours",
    )
    checks: list[MonthlyCheck] = []

    ma_counts: dict[str, int] = {}
    for zone in (ZoneId.Z2, ZoneId.Z3):
        count = _count_artifact(paths.ma_by_zone[zone], MAIntervalV2)
        ma_counts[zone.value] = count
        checks.append(
            MonthlyCheck(
                check_id=f"ma.{zone.value.lower()}.interval_count",
                status="PASS" if count == expected_intervals else "FAIL",
                message=(
                    f"MA {zone.value}: {count:,} intervalos validados."
                    if count == expected_intervals
                    else (
                        f"MA {zone.value}: se observaron {count:,} intervalos; "
                        f"se esperaban {expected_intervals:,}."
                    )
                ),
                details={"observed": count, "expected": expected_intervals},
            )
        )

    for zone in (ZoneId.Z2, ZoneId.Z3):
        assigned_count = _count_artifact(
            paths.assigned_withdrawals_by_zone[zone],
            RetiroAsignadoIntervalV2,
        )
        checks.append(
            MonthlyCheck(
                check_id=f"assigned_withdrawals.{zone.value.lower()}.schema",
                status="PASS" if assigned_count > 0 else "FAIL",
                message=(
                    f"Retiros asignados {zone.value}: {assigned_count:,} filas válidas."
                    if assigned_count > 0
                    else f"Retiros asignados {zone.value}: artefacto vacío."
                ),
                details={"rows": assigned_count},
            )
        )

        purchase_count = _count_artifact(
            paths.purchase_energy_by_zone[zone],
            EnergiaPuntoCompraIntervalV2,
        )
        checks.append(
            MonthlyCheck(
                check_id=f"purchase_energy.{zone.value.lower()}.schema",
                status="PASS" if purchase_count > 0 else "FAIL",
                message=(
                    f"Energía punto compra {zone.value}: {purchase_count:,} filas válidas."
                    if purchase_count > 0
                    else f"Energía punto compra {zone.value}: artefacto vacío."
                ),
                details={"rows": purchase_count},
            )
        )

    dvc_interval_count = _count_artifact(paths.dvc_interval, DVCIntervalV2)
    checks.append(
        MonthlyCheck(
            check_id="dvc.interval.schema_and_identity",
            status="PASS" if dvc_interval_count > 0 else "FAIL",
            message=(
                f"DVC 15min: {dvc_interval_count:,} filas con identidades válidas."
                if dvc_interval_count > 0
                else "DVC 15min: artefacto vacío."
            ),
            details={"rows": dvc_interval_count},
        )
    )

    dvc_hour_count = _count_artifact(paths.dvc_hour, DVCHourV2)
    checks.append(
        MonthlyCheck(
            check_id="dvc.hour.operational_coverage",
            status="PASS" if dvc_hour_count == expected_hours else "FAIL",
            message=(
                f"DVC horario: {dvc_hour_count:,} horas operacionales validadas."
                if dvc_hour_count == expected_hours
                else (
                    f"DVC horario: se observaron {dvc_hour_count:,} horas; "
                    f"se esperaban {expected_hours:,}."
                )
            ),
            details={"observed": dvc_hour_count, "expected": expected_hours},
        )
    )

    status: ControlStatus = "FAIL" if any(check.status == "FAIL" for check in checks) else "PASS"
    resolved_output = paths.controls_report.resolve()
    output_path = (
        resolved_output.relative_to(project.repo_root).as_posix()
        if resolved_output.is_relative_to(project.repo_root)
        else resolved_output.as_posix()
    )
    report = MonthlyControlReport(
        contract_id=project.contract.contract_id,
        period=parsed.yyyymm,
        status=status,
        checks=tuple(checks),
        output_path=output_path,
    )
    write_json_atomic(paths.controls_report, report.to_dict())
    return report


__all__ = [
    "ControlStatus",
    "MonthlyCheck",
    "MonthlyControlReport",
    "run_monthly_controls",
]
