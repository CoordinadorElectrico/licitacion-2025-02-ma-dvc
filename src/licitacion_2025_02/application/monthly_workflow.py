"""Construcción del grafo mensual ejecutable para un perfil contractual."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..domain.contract import WorkflowConfig, ZoneId
from ..domain.period import Period, parse_period
from ..domain.workflow import (
    CommandSpec,
    InternalAction,
    StageDefinition,
    WorkflowStage,
)
from ..infrastructure.config import load_json_object
from ..infrastructure.paths import resolve_path
from .project_configuration import ProjectConfiguration


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _safe_filename(value: str) -> str:
    return "".join(
        character if character.isalnum() or character in "._-" else "_"
        for character in value.strip()
    )


@dataclass(frozen=True, slots=True)
class WorkflowConfigBundle:
    """Configuraciones JSON asociadas al perfil contractual seleccionado."""

    calculation_methodology_path: Path
    cmg_extract_path: Path
    dvc_extract_withdrawals_path: Path
    dvc_transform_withdrawals_path: Path
    dvc_purchase_point_path: Path
    dvc_report_path: Path
    calculation_methodology: dict[str, Any]
    cmg_extract: dict[str, Any]
    dvc_extract_withdrawals: dict[str, Any]
    dvc_transform_withdrawals: dict[str, Any]
    dvc_purchase_point: dict[str, Any]
    dvc_report: dict[str, Any]

    @classmethod
    def load(
        cls,
        repo_root: Path,
        workflow: WorkflowConfig,
    ) -> WorkflowConfigBundle:
        paths = {
            key: resolve_path(repo_root, value) for key, value in workflow.as_mapping().items()
        }
        return cls(
            calculation_methodology_path=paths["calculation_methodology"],
            cmg_extract_path=paths["cmg_extract"],
            dvc_extract_withdrawals_path=paths["dvc_extract_withdrawals"],
            dvc_transform_withdrawals_path=paths["dvc_transform_withdrawals"],
            dvc_purchase_point_path=paths["dvc_purchase_point"],
            dvc_report_path=paths["dvc_report"],
            calculation_methodology=load_json_object(paths["calculation_methodology"]),
            cmg_extract=load_json_object(paths["cmg_extract"]),
            dvc_extract_withdrawals=load_json_object(paths["dvc_extract_withdrawals"]),
            dvc_transform_withdrawals=load_json_object(paths["dvc_transform_withdrawals"]),
            dvc_purchase_point=load_json_object(paths["dvc_purchase_point"]),
            dvc_report=load_json_object(paths["dvc_report"]),
        )

    @property
    def paths(self) -> tuple[Path, ...]:
        return (
            self.calculation_methodology_path,
            self.cmg_extract_path,
            self.dvc_extract_withdrawals_path,
            self.dvc_transform_withdrawals_path,
            self.dvc_purchase_point_path,
            self.dvc_report_path,
        )


@dataclass(frozen=True, slots=True)
class MonthlyPaths:
    """Rutas externas, intermedias y finales del período seleccionado."""

    raw_cmg: Path
    balance_files: tuple[Path, ...]
    owners_master: Path
    contractual_dimensions: Path
    assignment_dx: Path
    fr_workbook: Path
    withdrawal_bar_dictionary: Path
    purchase_points: Path
    cge_restrictions: Path
    losses_workbook: Path
    cpi_dataset: Path
    modulation_dataset: Path
    ma_template: Path
    cmg_by_zone: dict[ZoneId, Path]
    ma_by_zone: dict[ZoneId, Path]
    ma_summary: Path
    ma_manifest: Path
    withdrawals: Path
    withdrawals_manifest: Path
    allocation_factors: Path
    allocation_manifest: Path
    contract_portions: Path
    contract_portions_manifest: Path
    assigned_withdrawals_by_zone: dict[ZoneId, Path]
    assigned_withdrawals_manifest: Path
    assigned_withdrawals_contract_by_zone: dict[ZoneId, Path]
    assigned_withdrawals_contract_manifest: Path
    reference_factors: Path
    reference_factors_manifest: Path
    losses: Path
    losses_manifest: Path
    purchase_energy_by_zone: dict[ZoneId, Path]
    purchase_energy_manifest: Path
    purchase_energy_contract_by_zone: dict[ZoneId, Path]
    purchase_energy_contract_manifest: Path
    dvc_interval: Path
    dvc_hour: Path
    dvc_summary: Path
    dvc_manifest: Path
    dvc_workbook: Path
    dvc_contract_interval: Path
    dvc_contract_summary_csv: Path
    dvc_contract_summary_json: Path
    dvc_contract_reconciliation: Path
    dvc_contract_manifest: Path
    ma_workbook: Path
    ma_workbook_manifest: Path
    controls_report: Path
    controls_report_csv: Path
    controls_report_xlsx: Path

    @property
    def external_inputs(self) -> tuple[Path, ...]:
        return (
            self.raw_cmg,
            *self.balance_files,
            self.owners_master,
            self.contractual_dimensions,
            self.assignment_dx,
            self.fr_workbook,
            self.withdrawal_bar_dictionary,
            self.purchase_points,
            self.cge_restrictions,
            self.losses_workbook,
            self.cpi_dataset,
            self.modulation_dataset,
            self.ma_template,
        )


class MonthlyWorkflowBuilder:
    """Construye etapas y comandos desde contrato, período y configuraciones."""

    def __init__(
        self,
        project: ProjectConfiguration,
        period: str | Period,
        *,
        python_executable: str | None = None,
        log_level: str = "INFO",
    ) -> None:
        self.project = project
        self.period = parse_period(period)
        self.repo_root = project.repo_root
        self.python_executable = python_executable or sys.executable
        self.log_level = log_level.upper()
        self.config = WorkflowConfigBundle.load(
            self.repo_root,
            project.contract.workflow,
        )
        self.paths = self._build_paths()

    def _build_paths(self) -> MonthlyPaths:
        period = self.period
        yyyymm = period.yyyymm
        yymm = period.yymm
        semester_id = period.semester_id
        year = str(period.year)

        cmg_paths = _mapping(self.config.cmg_extract.get("paths"))
        cmg_input = _mapping(self.config.cmg_extract.get("input"))
        cmg_output = _mapping(self.config.cmg_extract.get("output"))
        raw_dir = resolve_path(self.repo_root, str(cmg_paths.get("raw_dir", "data/raw")))
        processed_dir = resolve_path(
            self.repo_root,
            str(cmg_paths.get("processed_dir", "data/processed")),
        )
        reports_dir = resolve_path(
            self.repo_root,
            str(cmg_paths.get("reports_dir", "reports")),
        )
        raw_cmg = (
            raw_dir
            / yyyymm
            / str(cmg_input.get("raw_subdir_cmg", "cmg"))
            / str(cmg_input.get("pattern", "cmg{yymm}_15min_formateado.csv")).format(
                yyyymm=yyyymm,
                yymm=yymm,
            )
        ).resolve()
        cmg_dir = (
            processed_dir
            / yyyymm
            / str(cmg_output.get("domain_subdir", "ma"))
            / str(cmg_output.get("stage_subdir_15min", "15min"))
        ).resolve()
        ma_dir = (
            processed_dir
            / yyyymm
            / str(cmg_output.get("domain_subdir", "ma"))
            / str(cmg_output.get("stage_subdir_mai_15min", "mai_15min"))
        ).resolve()
        cmg_by_zone: dict[ZoneId, Path] = {}
        ma_by_zone: dict[ZoneId, Path] = {}
        for point in self.project.contract.offer_points:
            cmg_name = str(
                cmg_output.get(
                    "template_15min",
                    "{base}__{barra}__{tension}.csv",
                )
            ).format(
                base=f"cmg{yymm}_15min",
                barra=_safe_filename(point.source_bar_name),
                tension=point.tension_kv,
                yyyymm=yyyymm,
                yymm=yymm,
            )
            cmg_by_zone[point.zone] = cmg_dir / cmg_name
            ma_name = str(
                cmg_output.get(
                    f"template_mai_15min_{point.zone.value.lower()}",
                    f"mai_15min__{point.zone.value.lower()}__{{yyyymm}}.csv",
                )
            ).format(yyyymm=yyyymm, yymm=yymm)
            ma_by_zone[point.zone] = ma_dir / ma_name
        ma_summary = ma_dir / str(
            cmg_output.get(
                "template_mai_15min_summary",
                "mai_15min__{yyyymm}__resumen.json",
            )
        ).format(yyyymm=yyyymm, yymm=yymm)
        ma_manifest = ma_dir / str(
            cmg_output.get(
                "template_mai_15min_manifest",
                "mai_15min__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm, yymm=yymm)
        ma_template = resolve_path(
            self.repo_root,
            str(
                cmg_paths.get(
                    "template_ma_path",
                    "templates/ma/MA_Licitacion2025_02_template.xlsx",
                )
            ),
        )
        ma_report_dir = reports_dir / "ma" / yyyymm
        ma_workbook = ma_report_dir / f"MA_Licitacion2025_02__{yymm}.xlsx"
        ma_workbook_manifest = ma_report_dir / f"MA_Licitacion2025_02__{yymm}__manifest.json"

        extract_paths = _mapping(self.config.dvc_extract_withdrawals.get("paths"))
        extract_input = _mapping(self.config.dvc_extract_withdrawals.get("input"))
        extract_output = _mapping(self.config.dvc_extract_withdrawals.get("output"))
        raw_dvc_dir = resolve_path(
            self.repo_root,
            str(extract_paths.get("raw_dir", "data/raw")),
        )
        inputs_master_dir = resolve_path(
            self.repo_root,
            str(extract_paths.get("inputs_master_dir", "inputs/master")),
        )
        source_files = extract_input.get("source_files")
        balance_names = source_files if isinstance(source_files, list) else []
        balance_files = tuple(
            (
                raw_dvc_dir
                / yyyymm
                / str(extract_input.get("balance_subdir", "balance"))
                / str(name)
            ).resolve()
            for name in balance_names
        )
        owners_master = (
            inputs_master_dir
            / str(extract_input.get("owners_master_subdir", "dvc"))
            / str(
                extract_input.get(
                    "owners_filename",
                    "propietarios_objetivo_licitacion_2025_02.csv",
                )
            )
        ).resolve()
        withdrawals_dir = (
            processed_dir
            / yyyymm
            / str(extract_output.get("domain_subdir", "dvc"))
            / str(extract_output.get("stage_subdir_retiros", "retiros"))
        )
        withdrawals = withdrawals_dir / str(
            extract_output.get(
                "dataset_name_template",
                "retiros_licitacion_15min__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm)
        withdrawals_manifest = withdrawals_dir / str(
            extract_output.get(
                "manifest_name_template",
                "retiros_licitacion_15min__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)

        transform_paths = _mapping(self.config.dvc_transform_withdrawals.get("paths"))
        transform_input = _mapping(self.config.dvc_transform_withdrawals.get("input"))
        transform_output = _mapping(self.config.dvc_transform_withdrawals.get("output"))
        contractual_dimensions = (
            inputs_master_dir
            / str(transform_input.get("owners_master_subdir", "dvc"))
            / str(
                transform_input.get(
                    "contractual_dimensions_filename",
                    "dimensiones_contractuales_licitacion_2025_02.csv",
                )
            )
        ).resolve()
        inputs_monthly_dir = resolve_path(
            self.repo_root,
            str(transform_paths.get("inputs_monthly_dir", "inputs/monthly")),
        )
        assignment_dx = (
            inputs_monthly_dir
            / yyyymm
            / Path(
                str(
                    transform_input.get(
                        "asignacion_dx_monthly_subdir",
                        "dvc/asignacion_dx",
                    )
                )
            )
            / str(
                transform_input.get(
                    "asignacion_dx_filename_template",
                    "Asignacion DX {yymm}Def.csv",
                )
            ).format(yymm=yymm, yyyymm=yyyymm)
        ).resolve()
        dvc_domain = str(transform_output.get("domain_subdir", "dvc"))
        allocation_dir = (
            processed_dir
            / yyyymm
            / dvc_domain
            / str(transform_output.get("stage_subdir_asignacion", "asignacion"))
        )
        allocation_factors = allocation_dir / str(
            transform_output.get(
                "factors_filename_template",
                "factores_asignacion_dx__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm)
        allocation_manifest = allocation_dir / str(
            transform_output.get(
                "factors_manifest_filename_template",
                "factores_asignacion_dx__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)
        contract_portions = allocation_dir / str(
            transform_output.get(
                "contract_portions_filename_template",
                "porciones_contractuales_cne__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm)
        contract_portions_manifest = allocation_dir / str(
            transform_output.get(
                "contract_portions_manifest_filename_template",
                "porciones_contractuales_cne__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)
        assigned_dir = (
            processed_dir
            / yyyymm
            / dvc_domain
            / str(
                transform_output.get(
                    "stage_subdir_retiros_asignados_15min",
                    "retiros_asignados_15min",
                )
            )
        )
        assigned_by_zone = {
            zone: assigned_dir
            / str(
                transform_output.get(
                    f"{zone.value.lower()}_15min_filename_template",
                    f"retiros_asignados_15min__{zone.value.lower()}__{{yyyymm}}.csv",
                )
            ).format(yyyymm=yyyymm)
            for zone in (ZoneId.Z2, ZoneId.Z3)
        }
        assigned_manifest = assigned_dir / str(
            transform_output.get(
                "assigned_15min_manifest_filename_template",
                "retiros_asignados_15min__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)
        assigned_contract_by_zone = {
            zone: assigned_dir
            / str(
                transform_output.get(
                    f"{zone.value.lower()}_contract_15min_filename_template",
                    f"retiros_asignados_cne_15min__{zone.value.lower()}__{{yyyymm}}.csv",
                )
            ).format(yyyymm=yyyymm)
            for zone in (ZoneId.Z2, ZoneId.Z3)
        }
        assigned_contract_manifest = assigned_dir / str(
            transform_output.get(
                "assigned_contract_manifest_filename_template",
                "retiros_asignados_cne_15min__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)

        purchase_paths = _mapping(self.config.dvc_purchase_point.get("paths"))
        purchase_input = _mapping(self.config.dvc_purchase_point.get("input"))
        purchase_output = _mapping(self.config.dvc_purchase_point.get("output"))
        staging_dir = resolve_path(
            self.repo_root,
            str(purchase_paths.get("staging_dir", "data/staging")),
        )
        inputs_semester_dir = resolve_path(
            self.repo_root,
            str(purchase_paths.get("inputs_semester_dir", "inputs/semester")),
        )
        inputs_annual_dir = resolve_path(
            self.repo_root,
            str(purchase_paths.get("inputs_annual_dir", "inputs/annual")),
        )
        semester_dvc_subdir = str(purchase_input.get("semester_dvc_subdir", "dvc"))
        fr_filename = (
            purchase_input.get("fr_workbook_s1_filename")
            if period.semester == 1
            else purchase_input.get("fr_workbook_s2_filename")
        )
        fr_workbook = (
            inputs_semester_dir
            / semester_id
            / semester_dvc_subdir
            / "factores_referenciacion"
            / str(fr_filename)
        ).resolve()
        withdrawal_bar_dictionary = (
            inputs_semester_dir
            / semester_id
            / semester_dvc_subdir
            / "diccionario_barras_retiro"
            / str(
                purchase_input.get(
                    "barra_dict_filename_template",
                    "diccionario_barras_retiro_fr__{semester_id}.csv",
                )
            ).format(semester_id=semester_id)
        ).resolve()
        purchase_points = (
            inputs_semester_dir
            / semester_id
            / semester_dvc_subdir
            / "puntos_compra"
            / str(
                purchase_input.get(
                    "puntos_compra_filename_template",
                    "puntos_compra_licitacion_2025_02__{semester_id}.csv",
                )
            ).format(semester_id=semester_id)
        ).resolve()
        annual_dvc_subdir = str(purchase_input.get("annual_dvc_subdir", "dvc"))
        cge_restrictions = (
            inputs_annual_dir
            / year
            / annual_dvc_subdir
            / "restricciones_cge"
            / str(
                purchase_input.get(
                    "restricciones_cge_filename_template",
                    "restricciones_puntos_compra_cge__{year}.csv",
                )
            ).format(year=year)
        ).resolve()
        losses_workbook = (
            inputs_annual_dir
            / year
            / annual_dvc_subdir
            / "perdidas_zonales"
            / str(
                purchase_input.get(
                    "perdidas_workbook_filename_template",
                    "{year}-ART-Perdidas Zonales.xlsx",
                )
            ).format(year=year)
        ).resolve()
        reference_dir = (
            staging_dir
            / yyyymm
            / "dvc"
            / str(purchase_output.get("reference_stage_subdir", "reference"))
        )
        reference_factors = reference_dir / str(
            purchase_output.get(
                "fr_normalized_filename_template",
                "fr_normalizados__{semester_id}.csv",
            )
        ).format(semester_id=semester_id)
        reference_factors_manifest = reference_dir / str(
            purchase_output.get(
                "fr_normalized_manifest_filename_template",
                "fr_normalizados__{semester_id}__manifest.json",
            )
        ).format(semester_id=semester_id)
        losses = reference_dir / str(
            purchase_output.get(
                "perdidas_filename_template",
                "factores_perdidas__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm)
        losses_manifest = reference_dir / str(
            purchase_output.get(
                "perdidas_manifest_filename_template",
                "factores_perdidas__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)
        purchase_dir = (
            processed_dir
            / yyyymm
            / dvc_domain
            / str(
                purchase_output.get(
                    "pto_compra_15min_stage_subdir",
                    "pto_compra_15min",
                )
            )
        )
        purchase_energy_by_zone = {
            zone: purchase_dir
            / str(
                purchase_output.get(
                    f"{zone.value.lower()}_15min_filename_template",
                    f"energia_pto_compra_15min__{zone.value.lower()}__{{yyyymm}}.csv",
                )
            ).format(yyyymm=yyyymm)
            for zone in (ZoneId.Z2, ZoneId.Z3)
        }
        purchase_energy_manifest = purchase_dir / str(
            purchase_output.get(
                "manifest_15min_filename_template",
                "energia_pto_compra_15min__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)
        purchase_contract_by_zone = {
            zone: purchase_dir
            / str(
                purchase_output.get(
                    f"{zone.value.lower()}_contract_15min_filename_template",
                    f"energia_pto_compra_cne_15min__{zone.value.lower()}__{{yyyymm}}.csv",
                )
            ).format(yyyymm=yyyymm)
            for zone in (ZoneId.Z2, ZoneId.Z3)
        }
        purchase_contract_manifest = purchase_dir / str(
            purchase_output.get(
                "contract_energy_manifest_filename_template",
                "energia_pto_compra_cne_15min__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)

        report_paths = _mapping(self.config.dvc_report.get("paths"))
        report_output = _mapping(self.config.dvc_report.get("output"))
        dvc_reports_dir = (
            resolve_path(
                self.repo_root,
                str(report_paths.get("reports_dir", "reports")),
            )
            / str(report_output.get("reports_domain_subdir", "dvc"))
            / yyyymm
        )
        dvc_workbook = dvc_reports_dir / str(
            report_output.get(
                "workbook_filename_template",
                "DVC_Licitacion2025_02__{yyyymm}.xlsx",
            )
        ).format(yyyymm=yyyymm, yymm=yymm)
        dvc_interval = dvc_reports_dir / str(
            report_output.get(
                "dvc_15min_filename_template",
                "dvc_15min__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm, yymm=yymm)
        dvc_hour = dvc_reports_dir / str(
            report_output.get(
                "dvc_hourly_filename_template",
                "dvc_horario__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm, yymm=yymm)
        dvc_summary = dvc_reports_dir / str(
            report_output.get(
                "summary_filename_template",
                "dvc_resumen__{yyyymm}.json",
            )
        ).format(yyyymm=yyyymm, yymm=yymm)
        dvc_manifest = dvc_reports_dir / str(
            report_output.get(
                "manifest_filename_template",
                "DVC_Licitacion2025_02__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm, yymm=yymm)
        dvc_contract_interval = dvc_reports_dir / str(
            report_output.get(
                "dvc_contract_15min_filename_template",
                "dvc_cne_15min__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm)
        dvc_contract_summary_csv = dvc_reports_dir / str(
            report_output.get(
                "dvc_contract_summary_csv_template",
                "dvc_cne_resumen__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm)
        dvc_contract_summary_json = dvc_reports_dir / str(
            report_output.get(
                "dvc_contract_summary_json_template",
                "dvc_cne_resumen__{yyyymm}.json",
            )
        ).format(yyyymm=yyyymm)
        dvc_contract_reconciliation = dvc_reports_dir / str(
            report_output.get(
                "dvc_contract_reconciliation_template",
                "dvc_cne_conciliacion__{yyyymm}.json",
            )
        ).format(yyyymm=yyyymm)
        dvc_contract_manifest = dvc_reports_dir / str(
            report_output.get(
                "dvc_contract_manifest_template",
                "dvc_cne__{yyyymm}__manifest.json",
            )
        ).format(yyyymm=yyyymm)
        validation_dir = reports_dir / "validation" / yyyymm
        controls_report = validation_dir / "validation_report.json"
        controls_report_csv = validation_dir / "validation_report.csv"
        controls_report_xlsx = validation_dir / "validation_report.xlsx"

        cpi_dataset = resolve_path(self.repo_root, self.project.cpi_dataset.path)
        modulation_dataset = resolve_path(
            self.repo_root,
            self.project.modulation_dataset(period).path,
        )
        return MonthlyPaths(
            raw_cmg=raw_cmg,
            balance_files=balance_files,
            owners_master=owners_master,
            contractual_dimensions=contractual_dimensions,
            assignment_dx=assignment_dx,
            fr_workbook=fr_workbook,
            withdrawal_bar_dictionary=withdrawal_bar_dictionary,
            purchase_points=purchase_points,
            cge_restrictions=cge_restrictions,
            losses_workbook=losses_workbook,
            cpi_dataset=cpi_dataset,
            modulation_dataset=modulation_dataset,
            ma_template=ma_template,
            cmg_by_zone=cmg_by_zone,
            ma_by_zone=ma_by_zone,
            ma_summary=ma_summary,
            ma_manifest=ma_manifest,
            withdrawals=withdrawals,
            withdrawals_manifest=withdrawals_manifest,
            allocation_factors=allocation_factors,
            allocation_manifest=allocation_manifest,
            contract_portions=contract_portions,
            contract_portions_manifest=contract_portions_manifest,
            assigned_withdrawals_by_zone=assigned_by_zone,
            assigned_withdrawals_manifest=assigned_manifest,
            assigned_withdrawals_contract_by_zone=assigned_contract_by_zone,
            assigned_withdrawals_contract_manifest=assigned_contract_manifest,
            reference_factors=reference_factors,
            reference_factors_manifest=reference_factors_manifest,
            losses=losses,
            losses_manifest=losses_manifest,
            purchase_energy_by_zone=purchase_energy_by_zone,
            purchase_energy_manifest=purchase_energy_manifest,
            purchase_energy_contract_by_zone=purchase_contract_by_zone,
            purchase_energy_contract_manifest=purchase_contract_manifest,
            dvc_interval=dvc_interval,
            dvc_hour=dvc_hour,
            dvc_summary=dvc_summary,
            dvc_manifest=dvc_manifest,
            dvc_workbook=dvc_workbook,
            dvc_contract_interval=dvc_contract_interval,
            dvc_contract_summary_csv=dvc_contract_summary_csv,
            dvc_contract_summary_json=dvc_contract_summary_json,
            dvc_contract_reconciliation=dvc_contract_reconciliation,
            dvc_contract_manifest=dvc_contract_manifest,
            ma_workbook=ma_workbook,
            ma_workbook_manifest=ma_workbook_manifest,
            controls_report=controls_report,
            controls_report_csv=controls_report_csv,
            controls_report_xlsx=controls_report_xlsx,
        )

    def _command(
        self,
        command_id: str,
        script_name: str,
        description: str,
        *arguments: str,
    ) -> CommandSpec:
        script = self.repo_root / "src" / "licitacion_2025_02" / "steps" / script_name
        return CommandSpec(
            command_id=command_id,
            argv=(self.python_executable, str(script), *arguments),
            description=description,
        )

    def definitions(self) -> tuple[StageDefinition, ...]:
        period_arg = ("--periodo", self.period.iso)
        log_arg = ("--log-level", self.log_level)
        contract_arg = ("--contract-config", str(self.project.contract_path))
        scripts_dir = self.repo_root / "src" / "licitacion_2025_02" / "steps"
        common_signature = (
            self.project.contract_path,
            self.project.calendar_path,
            self.project.cpi_registry_path,
            self.project.modulation_registry_path,
            self.project.tender_path,
            self.project.validation_path,
            self.paths.contractual_dimensions,
            self.paths.cpi_dataset,
            self.paths.modulation_dataset,
            *self.config.paths,
        )

        ma_commands = (
            self._command(
                "extraer_cmg_barras",
                "extraer_cmg_barras.py",
                "Extrae CMg 15min de los puntos de oferta.",
                *period_arg,
                "--config",
                str(self.config.cmg_extract_path),
                *contract_arg,
                *log_arg,
            ),
            self._command(
                "calcular_mai_15min",
                "calcular_mai_15min.py",
                "Calcula PrecioEnergía, PCi y MAi en Python.",
                *period_arg,
                "--config",
                str(self.config.cmg_extract_path),
                "--methodology-config",
                str(self.config.calculation_methodology_path),
                *contract_arg,
                *log_arg,
            ),
        )
        return (
            StageDefinition(
                stage=WorkflowStage.PREFLIGHT,
                title="Preflight",
                description="Valida contrato, período, insumos y dependencias.",
                commands=(),
                inputs=self.paths.external_inputs,
                outputs=(),
                signature_inputs=common_signature,
                internal_action=InternalAction.PREFLIGHT,
                cacheable=False,
            ),
            StageDefinition(
                stage=WorkflowStage.MA,
                title="MA quinceminutal",
                description="Extrae CMg y calcula MAi para Z2 y Z3.",
                commands=ma_commands,
                inputs=(self.paths.raw_cmg, self.paths.cpi_dataset),
                outputs=(
                    *self.paths.cmg_by_zone.values(),
                    *self.paths.ma_by_zone.values(),
                    self.paths.ma_summary,
                    self.paths.ma_manifest,
                ),
                signature_inputs=(
                    *common_signature,
                    self.paths.raw_cmg,
                    scripts_dir / "extraer_cmg_barras.py",
                    scripts_dir / "calcular_mai_15min.py",
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.WITHDRAWALS,
                title="Retiros regulados",
                description="Extrae retiros 15min asociados al contrato.",
                commands=(
                    self._command(
                        "extraer_retiros_licitacion_15min",
                        "extraer_retiros_licitacion_15min.py",
                        "Extrae retiros desde balances valorizados.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_extract_withdrawals_path),
                        *log_arg,
                    ),
                ),
                inputs=(*self.paths.balance_files, self.paths.owners_master),
                outputs=(self.paths.withdrawals, self.paths.withdrawals_manifest),
                signature_inputs=(
                    *common_signature,
                    *self.paths.balance_files,
                    self.paths.owners_master,
                    scripts_dir / "extraer_retiros_licitacion_15min.py",
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.DX_ALLOCATION,
                title="Asignación DX",
                description="Calcula factores mensuales de asignación contractual.",
                commands=(
                    self._command(
                        "calcular_factores_asignacion_dx",
                        "calcular_factores_asignacion_dx.py",
                        "Calcula factores de asignación DX.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_transform_withdrawals_path),
                        *log_arg,
                    ),
                    self._command(
                        "generar_porciones_contractuales_cne",
                        "generar_porciones_contractuales_cne.py",
                        "Desagrega el factor mensual por código CNE y suministrador.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_transform_withdrawals_path),
                        *log_arg,
                    ),
                ),
                inputs=(
                    self.paths.owners_master,
                    self.paths.contractual_dimensions,
                    self.paths.assignment_dx,
                ),
                outputs=(
                    self.paths.allocation_factors,
                    self.paths.allocation_manifest,
                    self.paths.contract_portions,
                    self.paths.contract_portions_manifest,
                ),
                signature_inputs=(
                    *common_signature,
                    self.paths.owners_master,
                    self.paths.contractual_dimensions,
                    self.paths.assignment_dx,
                    scripts_dir / "calcular_factores_asignacion_dx.py",
                    scripts_dir / "generar_porciones_contractuales_cne.py",
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.ASSIGNED_WITHDRAWALS,
                title="Retiros asignados",
                description="Aplica asignación contractual conservando 15min.",
                commands=(
                    self._command(
                        "construir_retiros_asignados_15min",
                        "construir_retiros_asignados_15min.py",
                        "Construye retiros asignados Z2 y Z3.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_transform_withdrawals_path),
                        *contract_arg,
                        *log_arg,
                    ),
                    self._command(
                        "construir_retiros_asignados_cne_15min",
                        "construir_retiros_asignados_cne_15min.py",
                        "Conserva código CNE y suministrador antes del routing FR.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_transform_withdrawals_path),
                        *log_arg,
                    ),
                ),
                inputs=(
                    self.paths.withdrawals,
                    self.paths.allocation_factors,
                    self.paths.owners_master,
                    self.paths.contract_portions,
                ),
                outputs=(
                    *self.paths.assigned_withdrawals_by_zone.values(),
                    self.paths.assigned_withdrawals_manifest,
                    *self.paths.assigned_withdrawals_contract_by_zone.values(),
                    self.paths.assigned_withdrawals_contract_manifest,
                ),
                signature_inputs=(
                    *common_signature,
                    self.paths.withdrawals,
                    self.paths.allocation_factors,
                    self.paths.owners_master,
                    scripts_dir / "construir_retiros_asignados_15min.py",
                    scripts_dir / "construir_retiros_asignados_cne_15min.py",
                    self.paths.contract_portions,
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.REFERENCE_FACTORS,
                title="Factores de referenciación",
                description="Normaliza FR del semestre aplicable.",
                commands=(
                    self._command(
                        "normalizar_tablas_fr_semestrales",
                        "normalizar_tablas_fr_semestrales.py",
                        "Normaliza las tablas FR semestrales.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_purchase_point_path),
                        *log_arg,
                    ),
                ),
                inputs=(self.paths.fr_workbook,),
                outputs=(self.paths.reference_factors, self.paths.reference_factors_manifest),
                signature_inputs=(
                    *common_signature,
                    self.paths.fr_workbook,
                    scripts_dir / "normalizar_tablas_fr_semestrales.py",
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.LOSSES,
                title="Pérdidas mensuales",
                description="Extrae los factores de pérdidas del período.",
                commands=(
                    self._command(
                        "extraer_factor_perdidas_mensual",
                        "extraer_factor_perdidas_mensual.py",
                        "Extrae factores de pérdidas mensuales.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_purchase_point_path),
                        *log_arg,
                    ),
                ),
                inputs=(self.paths.losses_workbook,),
                outputs=(self.paths.losses, self.paths.losses_manifest),
                signature_inputs=(
                    *common_signature,
                    self.paths.losses_workbook,
                    scripts_dir / "extraer_factor_perdidas_mensual.py",
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.PURCHASE_POINT_ENERGY,
                title="Energía en punto de compra",
                description="Aplica FR, restricciones y pérdidas por intervalo.",
                commands=(
                    self._command(
                        "construir_energia_punto_compra_cne_15min",
                        "construir_energia_punto_compra_cne_15min.py",
                        "Rutea FR y pérdidas conservando la identidad contractual CNE.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_purchase_point_path),
                        "--transform-config",
                        str(self.config.dvc_transform_withdrawals_path),
                        *contract_arg,
                        *log_arg,
                    ),
                ),
                inputs=(
                    *self.paths.assigned_withdrawals_contract_by_zone.values(),
                    self.paths.contract_portions,
                    self.paths.owners_master,
                    self.paths.withdrawal_bar_dictionary,
                    self.paths.purchase_points,
                    self.paths.cge_restrictions,
                    self.paths.reference_factors,
                    self.paths.losses,
                ),
                outputs=(
                    *self.paths.purchase_energy_by_zone.values(),
                    self.paths.purchase_energy_manifest,
                    *self.paths.purchase_energy_contract_by_zone.values(),
                    self.paths.purchase_energy_contract_manifest,
                ),
                signature_inputs=(
                    *common_signature,
                    *self.paths.assigned_withdrawals_contract_by_zone.values(),
                    self.paths.contract_portions,
                    self.paths.withdrawal_bar_dictionary,
                    self.paths.purchase_points,
                    self.paths.cge_restrictions,
                    self.paths.reference_factors,
                    self.paths.losses,
                    scripts_dir / "construir_energia_punto_compra_cne_15min.py",
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.DVC,
                title="DVC quinceminutal y horaria",
                description="Valoriza DVC 15min y consolida por hora operacional.",
                commands=(
                    self._command(
                        "generar_dvc_cne",
                        "generar_dvc_cne.py",
                        "Valoriza cada identidad CNE y deriva las salidas DVC agregadas.",
                        *period_arg,
                        "--config",
                        str(self.config.dvc_report_path),
                        "--purchase-config",
                        str(self.config.dvc_purchase_point_path),
                        *contract_arg,
                        *log_arg,
                    ),
                ),
                inputs=(
                    *self.paths.ma_by_zone.values(),
                    *self.paths.purchase_energy_by_zone.values(),
                    *self.paths.purchase_energy_contract_by_zone.values(),
                    self.paths.modulation_dataset,
                ),
                outputs=(
                    self.paths.dvc_interval,
                    self.paths.dvc_hour,
                    self.paths.dvc_summary,
                    self.paths.dvc_manifest,
                    self.paths.dvc_workbook,
                    self.paths.dvc_contract_interval,
                    self.paths.dvc_contract_summary_csv,
                    self.paths.dvc_contract_summary_json,
                    self.paths.dvc_contract_reconciliation,
                    self.paths.dvc_contract_manifest,
                ),
                signature_inputs=(
                    *common_signature,
                    *self.paths.ma_by_zone.values(),
                    *self.paths.purchase_energy_by_zone.values(),
                    *self.paths.purchase_energy_contract_by_zone.values(),
                    self.paths.modulation_dataset,
                    scripts_dir / "generar_dvc_cne.py",
                ),
            ),
            StageDefinition(
                stage=WorkflowStage.CONTROLS,
                title="Controles formales",
                description=(
                    "Valida insumos, contrato, precio/MA, energía, calendario, "
                    "DVC, rendimiento e integridad."
                ),
                commands=(),
                inputs=(
                    *self.paths.ma_by_zone.values(),
                    *self.paths.assigned_withdrawals_by_zone.values(),
                    *self.paths.purchase_energy_by_zone.values(),
                    *self.paths.purchase_energy_contract_by_zone.values(),
                    self.paths.dvc_interval,
                    self.paths.dvc_hour,
                    self.paths.dvc_contract_interval,
                    self.paths.dvc_contract_reconciliation,
                ),
                outputs=(),
                signature_inputs=(
                    *common_signature,
                    *self.paths.ma_by_zone.values(),
                    *self.paths.assigned_withdrawals_by_zone.values(),
                    *self.paths.purchase_energy_by_zone.values(),
                    *self.paths.purchase_energy_contract_by_zone.values(),
                    self.paths.dvc_interval,
                    self.paths.dvc_hour,
                    self.paths.dvc_contract_interval,
                    self.paths.dvc_contract_reconciliation,
                ),
                internal_action=InternalAction.CONTROLS,
            ),
            StageDefinition(
                stage=WorkflowStage.REPORTS,
                title="Reportes finales",
                description="Genera MA Excel y confirma el inventario oficial del período.",
                commands=(
                    self._command(
                        "generar_reporte_ma_excel",
                        "generar_reporte_ma_excel.py",
                        "Genera el reporte MA desde resultados Python.",
                        *period_arg,
                        "--config",
                        str(self.config.cmg_extract_path),
                        "--methodology-config",
                        str(self.config.calculation_methodology_path),
                        *contract_arg,
                        *log_arg,
                    ),
                ),
                inputs=(
                    *self.paths.cmg_by_zone.values(),
                    *self.paths.ma_by_zone.values(),
                    self.paths.ma_template,
                    self.paths.dvc_workbook,
                    self.paths.dvc_manifest,
                ),
                outputs=(self.paths.ma_workbook, self.paths.ma_workbook_manifest),
                signature_inputs=(
                    *common_signature,
                    *self.paths.cmg_by_zone.values(),
                    *self.paths.ma_by_zone.values(),
                    self.paths.ma_template,
                    self.paths.dvc_workbook,
                    self.paths.dvc_manifest,
                    self.paths.controls_report,
                    self.paths.controls_report_csv,
                    self.paths.controls_report_xlsx,
                    scripts_dir / "generar_reporte_ma_excel.py",
                ),
                internal_action=InternalAction.REPORT_INVENTORY,
            ),
        )


__all__ = [
    "MonthlyPaths",
    "MonthlyWorkflowBuilder",
    "WorkflowConfigBundle",
]
