"""Integración del único paquete oficial construido desde runs/_published."""

from __future__ import annotations

import atexit
import csv
import json
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from openpyxl import load_workbook

from licitacion_2025_02.application import official_package as official_package_module
from licitacion_2025_02.application import official_report as official_report_module
from licitacion_2025_02.application.official_package import build_official_package
from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.application.reporting.official_workbook import (
    CNE_BLOCK_SHEET,
    CNE_DISTRIBUTOR_SHEET,
    CNE_SUMMARY_SHEET,
    MA_SHEET_BY_ZONE,
)
from licitacion_2025_02.application.run_workspace import combined_file_set_hash
from licitacion_2025_02.domain.canonical_contract_codes import (
    CANONICAL_CONTRACT_CODES,
    CANONICAL_SUPPLIER,
    POLICY_ID,
)
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.runs import (
    FileRole,
    GitMetadata,
    PublicationRecord,
    RunLifecycle,
    RunManifest,
    RunOptions,
    RunStatus,
    RuntimeMetadata,
    SnapshotMode,
)
from licitacion_2025_02.domain.validation import (
    ValidationCategory,
    ValidationCheck,
    ValidationDecision,
    ValidationReport,
    ValidationStatus,
    summarize_checks,
)
from licitacion_2025_02.infrastructure.config import write_json_atomic
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.package_io import verify_official_package
from licitacion_2025_02.infrastructure.run_repository import RunRepository

pytestmark = pytest.mark.integration
_DIGEST = "a" * 64
_COMMIT = "b" * 40


def _write_csv(
    path: Path,
    headers: Sequence[str],
    rows: Sequence[Sequence[object]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(headers)
        writer.writerows(rows)


def _short_test_root(tmp_path: Path) -> Path:
    """Evita que MAX_PATH de Windows contamine pruebas ajenas a rutas largas."""

    del tmp_path
    base = Path(__file__).resolve().parents[2] / "_ci" / "f"
    base.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="f", dir=base))
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    return root


def _project(root: Path) -> ProjectConfiguration:
    return cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=root,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
            tender=SimpleNamespace(tender_id="licitacion_2025_02"),
        ),
    )


def _initialize_git(root: Path) -> None:
    (root / ".gitignore").write_text("runs/\npackages/\n", encoding="utf-8")
    git = shutil.which("git")
    if git is None:
        raise RuntimeError("Git no está disponible para el fixture de integración.")
    for arguments in (
        ("init",),
        ("config", "user.name", "Test"),
        ("config", "user.email", "test@example.invalid"),
        ("add", "."),
        ("commit", "-m", "test fixture"),
    ):
        subprocess.run(  # noqa: S603
            (git, *arguments),
            cwd=root,
            check=True,
            capture_output=True,
        )


def _write_project_files(root: Path) -> Path:
    (root / "config" / "schemas" / "runs").mkdir(parents=True)
    (root / "config" / "schemas" / "runs" / "dummy.schema.json").write_text(
        '{"$schema":"https://json-schema.org/draft/2020-12/schema"}\n',
        encoding="utf-8",
    )
    (root / "config" / "external_package.toml").write_text(
        """schema_version = "1.0.0"
package_type = "official_monthly_ma_dvc"
output_root = "packages/official"
archive_name_template = "MA_DVC__{contract_id}__{yyyymm}__{run_id}.zip"
report_name_template = "Informe_Oficial_MA_DVC__{contract_id}__{yyyymm}.xlsx"

[policy]
source = "published_immutable_run"
require_current_publication = true
require_validated = true
require_clean_packager_git = true
single_package_only = true
include_raw_inputs = false
include_personal_paths = false
include_legacy = false
include_git_directory = false
include_virtual_environment = false

[contents]
include_official_report = true
include_canonical_ma_15min = true
include_canonical_dvc_15min = true
include_canonical_dvc_hourly = true
include_reporting_aggregates = true
include_validation_summary = true
include_input_hash_manifest = true
include_source_configuration = true
include_json_schemas = true
include_wheel = true
include_source_archive = true
include_lockfile = true
include_requirements = true
include_spdx_sbom = true

[security]
max_files = 50000
max_uncompressed_gib = 50
max_member_gib = 20
max_compression_ratio = 2000.0
scan_text_for_personal_paths = true
""",
        encoding="utf-8",
    )
    wheel = root / "fake-0.4.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("fake/__init__.py", "__version__ = '0.4.0'\n")
    _initialize_git(root)
    return wheel


def _published_fixture(root: Path, *, rounding_profile: bool = False) -> tuple[Path, Path, str]:
    repository = RunRepository(root, root / "runs")
    run_id = "202606-20260810T120000Z-abcdef123456"
    paths = repository.create("licitacion_2025_02", "202606", run_id)

    effective = paths.inputs / "effective" / "config"
    source_config = paths.inputs / "source" / "repository" / "config"
    contract_text = """contract_id = "licitacion_2025_02"
supplier_name = "Enel Generación Chile S.A."
supply_start = 2026-01-01
supply_end = 2026-12-31
price_base_usd_mwh = "98.699"

[ma]
pmme_usd_mwh = "86.072"

[[offer_points]]
zone = "Z2"
official_bar_name = "ALTO JAHUEL"
tension_kv = 220

[[offer_points]]
zone = "Z3"
official_bar_name = "CHARRÚA"
tension_kv = 220
"""
    tender_text = """tender_id = "licitacion_2025_02"
[award]
awarded_offer_ids = ["A_B", "C_B"]
"""
    methodology = {
        "methodology": {
            "methodology_id": "ma_dvc_15min_valoriza_luego_agrega",
            "calculation_granularity": "15min",
        },
        "ma": {"calculation_rule": "aplicar_funcion_ma_por_intervalo_operacional"},
        "dvc": {
            "valuation_rule": "DVC_15min = MAi_15min * energia_equivalente_15min",
            "hourly_consolidation_rule": "suma posterior por hora operacional",
        },
    }
    if rounding_profile:
        contract_text += '\n[rounding]\npolicy_id = "cne_parameters_3dp_v1"\ndecimal_places = 3\nrounding_mode = "ROUND_HALF_UP"\n'
    for base in (effective, source_config):
        (base / "contracts").mkdir(parents=True, exist_ok=True)
        (base / "tenders").mkdir(parents=True, exist_ok=True)
        (base / "workflow").mkdir(parents=True, exist_ok=True)
        contract_name = "contract.toml" if base == effective else "licitacion_2025_02.toml"
        tender_name = "tender.toml" if base == effective else "licitacion_2025_02.toml"
        (base / "contracts" / contract_name).write_text(contract_text, encoding="utf-8")
        (base / "tenders" / tender_name).write_text(tender_text, encoding="utf-8")
        write_json_atomic(base / "workflow" / "calculation_methodology.json", methodology)
    source_repo = paths.inputs / "source" / "repository"
    source_package = source_repo / "src" / "licitacion_2025_02"
    source_package.mkdir(parents=True, exist_ok=True)
    (source_package / "__init__.py").write_text('__version__ = "0.4.0.dev0"\n', encoding="utf-8")
    legacy = source_package / "legacy"
    legacy.mkdir()
    (legacy / "old.py").write_text("raise RuntimeError('legacy')\n", encoding="utf-8")
    (source_repo / "pyproject.toml").write_text(
        """[build-system]
requires = ["setuptools>=80,<83"]
build-backend = "setuptools.build_meta"

[project]
name = "licitacion-2025-02-ma-dvc"
version = "0.4.0.dev0"
description = "fixture"
readme = "README.md"
requires-python = ">=3.12"

[tool.setuptools.packages.find]
where = ["src"]
include = ["licitacion_2025_02*"]
exclude = ["licitacion_2025_02.legacy*"]
""",
        encoding="utf-8",
    )
    (source_repo / "README.md").write_text("# Fuente de cálculo\n", encoding="utf-8")
    (source_repo / "AUTHORS.md").write_text("# Autoría\n", encoding="utf-8")
    source_docs = source_repo / "docs"
    source_docs.mkdir()
    (source_docs / "GUIA_OPERADOR.md").write_text("# Guía\n", encoding="utf-8")
    (source_repo / "MANIFEST.in").write_text("include README.md\n", encoding="utf-8")
    (source_repo / "uv.lock").write_text(
        (
            'version = 1\n[[package]]\nname = "openpyxl"\nversion = "3.1.5"\n'
            'source = { registry = "https://pypi.org/simple" }\n'
        ),
        encoding="utf-8",
    )
    (source_repo / "requirements.txt").write_text("openpyxl==3.1.5\n", encoding="utf-8")
    (source_repo / ".python-version").write_text("3.12\n", encoding="utf-8")
    source_package_config = source_repo / "config" / "external_package.toml"
    source_package_config.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / "config" / "external_package.toml", source_package_config)
    shutil.copytree(
        root / "config" / "schemas",
        source_repo / "config" / "schemas",
        dirs_exist_ok=True,
    )

    intermediate = paths.intermediate
    ma_headers = [
        "periodo",
        "fecha_operacional",
        "hora_operacional",
        "cuarto_hora",
        "hora_mes_operacional",
        "zona",
        "barra_oferta",
        "tension_oferta_kv",
        "cmg_usd_mwh",
        "precio_energia_indexado_usd_mwh",
        "pci_usd_mwh",
        "mai_usd_mwh",
        "banda_ma",
        "pmme_usd_mwh",
        "limite_inferior_usd_mwh",
        "limite_activacion_inferior_usd_mwh",
        "limite_activacion_superior_usd_mwh",
        "limite_superior_usd_mwh",
    ]
    for zone, bar, cmg, mai in (
        ("Z2", "A.JAHUEL", "100", "0.354"),
        ("Z3", "CHARRUA", "105", "5.354"),
    ):
        rows = [
            [
                "202606",
                "2026-06-01",
                "1",
                quarter,
                "1",
                zone,
                bar,
                "220",
                cmg,
                "99.646",
                cmg,
                mai,
                "central",
                "86.072",
                "25.8216",
                "43.0360",
                "129.1080",
                "146.3224",
            ]
            for quarter in range(1, 5)
        ]
        _write_csv(
            intermediate
            / "data"
            / "processed"
            / "202606"
            / "ma"
            / "mai_15min"
            / f"mai_15min__{zone.lower()}__202606.csv",
            ma_headers,
            rows,
        )
    ma_summary = {
        "methodology_id": "ma_dvc_15min_valoriza_luego_agrega",
        "calculation_engine": "python_decimal",
        "source_granularity": "15min",
        "output_granularity": "15min",
        "price_calculation": {
            "price_base_usd_mwh": "98.699",
            "coefficient_a1": "0",
            "coefficient_a2": "1",
            "index_2_base": "322.774",
            "index_2_current": "325.870",
            "index_2_ratio": "1.009591",
            "price_energy_usd_mwh": "99.646",
            "index_2_base_window": {
                "periods": ["2025-04", "2025-05"],
                "values": ["320", "321"],
                "average": "320.5",
            },
            "index_2_current_window": {
                "periods": ["2025-10", "2025-11"],
                "values": ["324", "325"],
                "average": "324.5",
            },
        },
        "contract_parameters": {
            "thresholds_usd_mwh": {"lower_cap": "25.8216", "upper_cap": "146.3224"}
        },
        "operational_calendar": {
            "expected_month_profile": {
                "expected_operational_hours": 1,
                "expected_15min_intervals_per_zone": 4,
            }
        },
    }
    if rounding_profile:
        pricing = cast(dict[str, object], ma_summary["price_calculation"])
        pricing["rounding"] = {"policy_id": "cne_parameters_3dp_v1"}
        pricing["index_2_current"] = "325.871"
    write_json_atomic(
        intermediate
        / "data"
        / "processed"
        / "202606"
        / "ma"
        / "mai_15min"
        / "mai_15min__202606__resumen.json",
        ma_summary,
    )

    assigned_headers = [
        "zona",
        "nombre_corto",
        "metodo_asignacion",
        "energia_retiro_original_kwh",
        "energia_asignada_kwh",
    ]
    for zone, owner, method, original, assigned in (
        ("Z2", "EMELCA", "ASIGNACION_DX", "-1000", "-500"),
        ("Z3", "CGE", "DIRECTO", "-2000", "-2000"),
    ):
        _write_csv(
            intermediate
            / "data"
            / "processed"
            / "202606"
            / "dvc"
            / "retiros_asignados_15min"
            / f"retiros_asignados_15min__{zone.lower()}__202606.csv",
            assigned_headers,
            [[zone, owner, method, original, assigned]],
        )
    _write_csv(
        intermediate
        / "data"
        / "processed"
        / "202606"
        / "dvc"
        / "asignacion"
        / "factores_asignacion_dx__202606.csv",
        ["nombre_corto", "factor_licitacion_2025_02"],
        [["EMELCA", "0.5"], ["CGE", "1"]],
    )
    _write_csv(
        intermediate
        / "data"
        / "staging"
        / "202606"
        / "dvc"
        / "reference"
        / "fr_normalizados__2026S1.csv",
        ["punto_retiro", "punto_compra", "factor"],
        [["R1", "P1", "1"]],
    )
    _write_csv(
        intermediate
        / "data"
        / "staging"
        / "202606"
        / "dvc"
        / "reference"
        / "factores_perdidas__202606.csv",
        ["sistema", "factor_perdida"],
        [["A", "1.02"]],
    )
    modulation = (
        paths.inputs / "snapshots" / "inputs" / "reference" / "modulation" / "modulacion.csv"
    )
    _write_csv(
        modulation,
        ["barra", "factor"],
        [["ALTO JAHUEL 220", "1"], ["CHARRÚA 220", "1"]],
    )

    outputs = paths.outputs / "reports" / "dvc" / "202606"
    dvc_hour_headers = [
        "periodo",
        "fecha_operacional",
        "hora_operacional",
        "hora_mes_operacional",
        "energia_equivalente_z2_mwh",
        "energia_equivalente_z3_mwh",
        "energia_equivalente_total_mwh",
        "dvc_z2_usd",
        "dvc_z3_usd",
        "dvc_total_usd",
    ]
    _write_csv(
        outputs / "dvc_horario__202606.csv",
        dvc_hour_headers,
        [["202606", "2026-06-01", "1", "1", "1.0", "2.0", "3.0", "0.354", "10.708", "11.062"]],
    )
    _write_csv(
        outputs / "dvc_15min__202606.csv",
        [
            "periodo",
            "fecha_operacional",
            "hora_operacional",
            "cuarto_hora",
            "zona",
            "energia_equivalente_mwh",
            "mai_usd_mwh",
            "dvc_usd",
        ],
        [["202606", "2026-06-01", "1", "1", "Z2", "0.25", "0.354", "0.0885"]],
    )
    dvc_summary = {
        "methodology": {"valuation_rule": "DVC15 = Eeq15 * MAi15"},
        "operational_calendar": {
            "calendar_config": (
                "C:/Trabajo/licitacion-2025-02-ma-dvc/config/operational_calendar.toml"
            )
        },
        "metrics": {
            "DVC_zona2_usd": "0.354",
            "DVC_zona3_usd": "10.708",
            "DVC_total_usd": "11.062",
            "energia_eq_z2_mwh": "1",
            "energia_eq_z3_mwh": "2",
            "energia_eq_total_mwh": "3",
            "operational_hours_observed": 1,
            "operational_intervals_z2": 4,
            "operational_intervals_z3": 4,
            "fmPO_Z2": "1",
            "fmPO_Z3": "1",
        },
        "references": {
            "contract_config": (
                "C:/Trabajo/licitacion-2025-02-ma-dvc/config/contracts/licitacion_2025_02.toml"
            ),
            "modulation": {
                "dataset_id": "mod",
                "path": "inputs/reference/modulation/modulacion.csv",
                "sha256": sha256_file(modulation),
            },
        },
    }
    write_json_atomic(outputs / "dvc_resumen__202606.json", dvc_summary)

    cne_headers = [
        "concesionaria_id",
        "distribuidora_id",
        "grupo_balance_id",
        "grupo_balance_fuente",
        "nombre_corto",
        "bloque_id",
        "zona",
        "metodo_asignacion",
        "codigo_contrato_cne",
        "suministrador_id",
        "suministrador_nombre_fuente",
        "energia_equivalente_mwh",
        "dvc_usd",
    ]
    _write_csv(
        outputs / "dvc_cne_15min__202606.csv",
        cne_headers,
        [
            [
                "EMELCA",
                "EMELCA",
                "SUM_EMELCA",
                "SUM_EMELCA_A",
                "SUM_EMELCA_A",
                "A",
                "Z2",
                "ASIGNACION_DX",
                "2025/02_BS1Z2_BB_EMELCA_Enel Generacion Chile S.A.",
                "ENEL_GENERACION",
                CANONICAL_SUPPLIER,
                "1",
                "0.354",
            ],
            [
                "COPELEC",
                "COPELEC",
                "SUM_COPELEC",
                "SUM_COPELEC_B",
                "SUM_COPELEC_B",
                "B",
                "Z3",
                "ASIGNACION_DX",
                "2025/02_BS1Z3_BB_COPELEC_Enel Generacion Chile S.A.",
                "ENEL_GENERACION",
                CANONICAL_SUPPLIER,
                "1",
                "5.354",
            ],
            [
                "COPELEC",
                "COPELEC",
                "SUM_COPELEC",
                "SUM_COPELEC_C",
                "SUM_COPELEC_C",
                "C",
                "Z3",
                "ASIGNACION_DX",
                "2025/02_BS1Z3_BB_COPELEC_Enel Generacion Chile S.A.",
                "ENEL_GENERACION",
                CANONICAL_SUPPLIER,
                "1",
                "5.354",
            ],
        ],
    )
    cne_summary_headers = [
        "concesionaria_id",
        "codigo_contrato_cne",
        "suministrador",
        "energia_equivalente_z2_mwh",
        "energia_equivalente_z3_mwh",
        "energia_equivalente_total_mwh",
        "dvc_z2_usd",
        "dvc_z3_usd",
        "dvc_total_usd",
        "bloques_incluidos",
        "nombres_cortos",
    ]
    cne_summary_rows = [
        [
            "EMELCA",
            "2025/02_BS1Z2_BB_EMELCA_Enel Generacion Chile S.A.",
            CANONICAL_SUPPLIER,
            "1",
            "0",
            "1",
            "0.354",
            "0",
            "0.354",
            "A",
            "SUM_EMELCA_A",
        ],
        [
            "COPELEC",
            "2025/02_BS1Z3_BB_COPELEC_Enel Generacion Chile S.A.",
            CANONICAL_SUPPLIER,
            "0",
            "2",
            "2",
            "0",
            "10.708",
            "10.708",
            "B,C",
            "SUM_COPELEC_B,SUM_COPELEC_C",
        ],
    ]
    _write_csv(
        outputs / "dvc_cne_resumen__202606.csv",
        cne_summary_headers,
        cne_summary_rows,
    )
    cne_summary_dicts = [
        dict(zip(cne_summary_headers, row, strict=True)) for row in cne_summary_rows
    ]
    write_json_atomic(
        outputs / "dvc_cne_resumen__202606.json",
        {
            "schema_version": "1.0.0",
            "periodo": "202606",
            "group_by": ["concesionaria", "codigo_contrato_cne", "suministrador"],
            "blocks_aggregated_only_in_final_summary": True,
            "rows": cne_summary_dicts,
        },
    )
    write_json_atomic(
        outputs / "dvc_cne_conciliacion__202606.json",
        {
            "schema_version": "1.0.0",
            "status": "PASS",
            "detail_energy_mwh": "3",
            "aggregate_energy_mwh": "3",
            "delta_energy_mwh": "0",
            "detail_dvc_usd": "11.062",
            "aggregate_dvc_usd": "11.062",
            "delta_dvc_usd": "0",
            "issues": [],
        },
    )

    portions_manifest = (
        intermediate
        / "data"
        / "processed"
        / "202606"
        / "dvc"
        / "asignacion"
        / "porciones_contractuales_cne__202606__manifest.json"
    )
    normalization_mappings = [
        {
            "codigo_origen": "2025/02_BS1Z2A_BB_EMELCA_Enel Generación Chile",
            "suministrador_origen": "Enel Generación Chile",
            "codigo_normalizado": ("2025/02_BS1Z2_BB_EMELCA_Enel Generacion Chile S.A."),
            "suministrador_normalizado": CANONICAL_SUPPLIER,
            "suministrador_id": "ENEL_GENERACION",
            "zona": "Z2",
            "componente": "BB",
            "distribuidora": "EMELCA",
            "estado": "NORMALIZED",
            "motivos": [
                "codigo_reconstruido_desde_componentes_canonicos",
                "suministrador_homologado",
                "segmento_horario_eliminado_del_codigo",
            ],
            "filas_fuente": 1,
            "energia_fuente_kwh": "100",
            "grupos_balance": ["SUM_EMELCA"],
            "nombres_cortos": ["SUM_EMELCA_A"],
        },
        {
            "codigo_origen": "2025/02_BS1Z3B_BB_COPELEC_Enel Generación Chile",
            "suministrador_origen": "Enel Generación Chile",
            "codigo_normalizado": ("2025/02_BS1Z3_BB_COPELEC_Enel Generacion Chile S.A."),
            "suministrador_normalizado": CANONICAL_SUPPLIER,
            "suministrador_id": "ENEL_GENERACION",
            "zona": "Z3",
            "componente": "BB",
            "distribuidora": "COPELEC",
            "estado": "NORMALIZED",
            "motivos": [
                "codigo_reconstruido_desde_componentes_canonicos",
                "suministrador_homologado",
                "segmento_horario_eliminado_del_codigo",
            ],
            "filas_fuente": 2,
            "energia_fuente_kwh": "200",
            "grupos_balance": ["SUM_COPELEC"],
            "nombres_cortos": ["SUM_COPELEC_B", "SUM_COPELEC_C"],
        },
    ]
    write_json_atomic(
        portions_manifest,
        {
            "schema_version": "1.1.0",
            "status": "PASS",
            "periodo": "202606",
            "normalization": {
                "schema_version": "1.0.0",
                "policy_id": POLICY_ID,
                "periodo": "202606",
                "status": "PASS",
                "whitelist_count": len(CANONICAL_CONTRACT_CODES),
                "whitelist": sorted(CANONICAL_CONTRACT_CODES),
                "source_rows": 3,
                "source_energy_kwh": "300",
                "unchanged_rows": 0,
                "normalized_rows": 3,
                "requires_review_rows": 0,
                "source_variants": 2,
                "canonical_codes_observed": [
                    "2025/02_BS1Z2_BB_EMELCA_Enel Generacion Chile S.A.",
                    "2025/02_BS1Z3_BB_COPELEC_Enel Generacion Chile S.A.",
                ],
                "mappings": normalization_mappings,
            },
        },
    )

    check = ValidationCheck(
        check_id="integration.package",
        category=ValidationCategory.RUN_INTEGRITY,
        status=ValidationStatus.PASS,
        title="Integridad",
        message="PASS",
        source_files=("outputs/reports/dvc/202606/dvc_resumen__202606.json",),
    )
    validation = ValidationReport(
        report_id="validation-202606-package",
        contract_id="licitacion_2025_02",
        tender_id="licitacion_2025_02",
        period="202606",
        run_id=run_id,
        generated_at_utc="2026-08-10T12:10:00+00:00",
        status=ValidationStatus.PASS,
        policy_id="default",
        policy_sha256=_DIGEST,
        artifact_set_sha256=_DIGEST,
        duration_seconds=1,
        rows_scanned=1,
        rows_per_second=1,
        checks=(check,),
        summary=summarize_checks([check]),
        decision=ValidationDecision(
            preseal_eligible=True,
            formal_status_accepted=True,
            performance_gate_passed=True,
            clean_run=True,
            postseal_verification_status="PENDING",
            publishable=False,
        ),
        performance_gate={"status": "PASS"},
    )
    write_json_atomic(
        paths.validation / "validation_report.json",
        validation.model_dump(mode="json"),
    )

    records = (
        *repository.records_for_tree(paths.run_dir, paths.inputs, FileRole.INPUT),
        *repository.records_for_tree(paths.run_dir, paths.intermediate, FileRole.INTERMEDIATE),
        *repository.records_for_tree(paths.run_dir, paths.outputs, FileRole.OUTPUT),
        *repository.records_for_tree(paths.run_dir, paths.validation, FileRole.VALIDATION),
    )
    manifest = RunManifest(
        run_id=run_id,
        contract_id="licitacion_2025_02",
        period="202606",
        status=RunStatus.VALIDATED,
        sealed=True,
        complete=True,
        publishable=True,
        application_version="0.4.0.dev0",
        git=GitMetadata(
            available=True,
            commit=_COMMIT,
            short_commit=_COMMIT[:12],
            branch="dev",
            dirty=False,
            status_sha256=_DIGEST,
            diff_sha256=_DIGEST,
        ),
        runtime=RuntimeMetadata(
            operator="operator",
            hostname="host",
            platform="Windows",
            python_version="3.12.3",
            python_implementation="CPython",
            python_executable="python.exe",
            dependency_fingerprint=_DIGEST,
            dependency_count=2,
        ),
        options=RunOptions(
            from_stage="ma",
            to_stage="reportes",
            full_run=True,
            dry_run=False,
            force=False,
            resume=False,
            allow_dirty=False,
            snapshot_mode=SnapshotMode.CONTENT_STORE,
        ),
        lifecycle=RunLifecycle(
            started_at_utc="2026-08-10T12:00:00+00:00",
            finished_at_utc="2026-08-10T12:10:00+00:00",
            duration_seconds=600,
        ),
        configuration_set_sha256=_DIGEST,
        effective_configuration_set_sha256=_DIGEST,
        source_set_sha256=_DIGEST,
        template_sha256=_DIGEST,
        input_set_sha256=_DIGEST,
        output_set_sha256=combined_file_set_hash(
            tuple(
                record
                for record in records
                if record.role in {FileRole.OUTPUT, FileRole.VALIDATION}
            )
        ),
        schema_versions={"dvc_interval": "2.0.0"},
        files=records,
    )
    repository.seal(paths, manifest)
    publication = PublicationRecord(
        publication_id="202606-20260810T121000Z",
        contract_id=manifest.contract_id,
        period=manifest.period,
        run_id=manifest.run_id,
        published_at_utc="2026-08-10T12:10:00+00:00",
        operator="operator",
        run_manifest_sha256=sha256_file(paths.manifest),
        output_set_sha256=manifest.output_set_sha256,
        files=tuple(
            record for record in records if record.role in {FileRole.OUTPUT, FileRole.VALIDATION}
        ),
    )
    destination = repository.publish(paths.run_dir, publication)
    assert repository.verify_run(destination).passed
    return destination, repository.runs_root, run_id


def _tamper_zip(source: Path, destination: Path) -> None:
    with zipfile.ZipFile(source) as input_archive, zipfile.ZipFile(destination, "w") as output:
        for info in input_archive.infolist():
            payload = input_archive.read(info.filename)
            if info.filename == "datos/dvc_horario__202606.csv":
                payload += b"tampered\n"
            output.writestr(info, payload)


def test_build_wheel_isolates_uv_output_side_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _short_test_root(tmp_path)
    source_repository = root / "source-repository"
    output_dir = root / "software"
    source_repository.mkdir()

    monkeypatch.setattr(shutil, "which", lambda _name: "uv")

    def fake_prepare(
        _source_repository: Path,
        destination: Path,
        _run: RunManifest,
    ) -> Path:
        return destination

    def fake_run(
        command: list[str],
        **_kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        build_dist = Path(command[command.index("--out-dir") + 1])
        build_dist.mkdir(parents=True, exist_ok=True)
        (build_dist / ".gitignore").write_text("*\n", encoding="utf-8")
        wheel = build_dist / "fake-0.4.0-py3-none-any.whl"
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr("fake.txt", "fixture")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(
        official_package_module,
        "_prepare_calculation_source",
        fake_prepare,
    )
    monkeypatch.setattr(subprocess, "run", fake_run)

    run = cast(RunManifest, SimpleNamespace(run_id="fixture"))
    wheel = official_package_module._build_wheel(source_repository, output_dir, run)

    assert wheel == output_dir / "fake-0.4.0-py3-none-any.whl"
    assert wheel.is_file()
    assert not (output_dir / ".gitignore").exists()
    assert sorted(path.name for path in output_dir.iterdir()) == [wheel.name]


def test_official_package_is_single_verifiable_and_deterministic(tmp_path: Path) -> None:
    tmp_path = _short_test_root(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    wheel = _write_project_files(root)
    _, runs_root, run_id = _published_fixture(root)

    first = build_official_package(
        _project(root),
        "2026-06",
        run_id,
        runs_root=runs_root,
        output_dir=tmp_path / "out-a",
        wheel_path=wheel,
    )
    second = build_official_package(
        _project(root),
        "202606",
        run_id,
        runs_root=runs_root,
        output_dir=tmp_path / "out-b",
        wheel_path=wheel,
    )

    assert first.verification.passed
    assert verify_official_package(first.archive).passed
    assert first.archive_sha256 == second.archive_sha256
    tampered = tmp_path / "tampered.zip"
    _tamper_zip(first.archive, tampered)
    tampered_report = verify_official_package(tampered)
    assert not tampered_report.passed
    assert "datos/dvc_horario__202606.csv" in tampered_report.mismatched_files
    with zipfile.ZipFile(first.archive) as archive:
        names = set(archive.namelist())
        assert "manifest/package_manifest.json" in names
        assert "reporte/Informe_Oficial_MA_DVC__licitacion_2025_02__202606.xlsx" in names
        assert "metadata/input_manifest.json" in names
        external_dvc_summary = json.loads(
            archive.read("datos/dvc_resumen__202606.json").decode("utf-8")
        )
        assert external_dvc_summary["references"]["contract_config"] == "licitacion_2025_02.toml"
        assert (
            external_dvc_summary["operational_calendar"]["calendar_config"]
            == "operational_calendar.toml"
        )
        assert "C:/Trabajo/" not in json.dumps(external_dvc_summary)
        assert "software/sbom.spdx.json" in names
        assert "metadata/expected_result.json" in names
        assert "metadata/presentacion_excel__202606.json" in names
        assert "datos/dvc_cne_15min__202606.csv" in names
        assert "datos/dvc_cne_resumen__202606.csv" in names
        assert "datos/dvc_cne_resumen__202606.json" in names
        assert "datos/dvc_cne_conciliacion__202606.json" in names
        assert "datos/dvc_cne_distribuidora__202606.csv" in names
        assert "datos/porciones_contractuales_cne__202606__manifest.json" in names
        assert "metadata/normalizacion_codigos__202606.json" in names
        assert "config/external_package.toml" in names
        presentation = json.loads(
            archive.read("metadata/presentacion_excel__202606.json").decode("utf-8")
        )
        assert presentation["status"] == "PASS"
        assert presentation["manual_edit_required"] is False
        package_manifest = json.loads(
            archive.read("manifest/package_manifest.json").decode("utf-8")
        )
        assert package_manifest["tender_id"] == "licitacion_2025_02"
        assert package_manifest["validation_summary"]["workbook_presentation"] == "PASS"
        assert package_manifest["validation_summary"]["manual_edit_required"] is False
        sbom = json.loads(archive.read("software/sbom.spdx.json").decode("utf-8"))
        assert len(sbom["documentDescribes"]) == 1
        root_spdx = sbom["documentDescribes"][0]
        assert any(package["SPDXID"] == root_spdx for package in sbom["packages"])
        source_identity = json.loads(archive.read("metadata/source_identity.json").decode("utf-8"))
        assert source_identity["schema_origin"] == "published_run_snapshot"
        assert source_identity["package_policy_origin"] == "published_run_snapshot"
        source_archives = [name for name in names if name.startswith("software/source__")]
        assert len(source_archives) == 1
        with zipfile.ZipFile(archive.open(source_archives[0])) as source_archive:
            assert not any("legacy" in name.casefold() for name in source_archive.namelist())
            assert "src/licitacion_2025_02/__init__.py" in source_archive.namelist()
            assert "README.md" in source_archive.namelist()
            assert "AUTHORS.md" in source_archive.namelist()
            assert "docs/GUIA_OPERADOR.md" in source_archive.namelist()
        assert not any("legacy" in name.casefold() for name in names)
        assert not any(name.startswith("runs/") for name in names)
        workbook_bytes = archive.read(
            "reporte/Informe_Oficial_MA_DVC__licitacion_2025_02__202606.xlsx"
        )
    workbook_path = tmp_path / "report.xlsx"
    workbook_path.write_bytes(workbook_bytes)
    workbook = load_workbook(workbook_path, read_only=False, data_only=False)
    assert workbook.sheetnames[:6] == [
        "Portada",
        "Resumen",
        "Metodologia",
        CNE_SUMMARY_SHEET,
        MA_SHEET_BY_ZONE["Z2"],
        MA_SHEET_BY_ZONE["Z3"],
    ]
    assert "DVC_15min" in workbook.sheetnames
    assert "Asignacion_Energia" in workbook.sheetnames
    assert "Energia_Equivalente" in workbook.sheetnames
    assert "Fuentes" in workbook.sheetnames
    assert "Controles" in workbook.sheetnames
    assert CNE_SUMMARY_SHEET in workbook.sheetnames
    assert CNE_BLOCK_SHEET in workbook.sheetnames
    assert CNE_DISTRIBUTOR_SHEET in workbook.sheetnames
    for zone, sheet_name in MA_SHEET_BY_ZONE.items():
        ma_sheet = workbook[sheet_name]
        assert ma_sheet.max_row == 5, zone
        assert len(getattr(ma_sheet, "_charts", [])) == 2, zone
    for worksheet in workbook.worksheets:
        assert worksheet.sheet_view.zoomScale == 80, worksheet.title
        assert worksheet.sheet_view.showGridLines is False, worksheet.title
    summary_sheet = workbook["Resumen"]
    dvc_label = next(
        cell
        for row in summary_sheet.iter_rows(min_row=1, max_row=12)
        for cell in row
        if cell.value == "DVC total"
    )
    dvc_value = summary_sheet.cell(row=dvc_label.row + 1, column=dvc_label.column)
    assert dvc_value.number_format == "#,##0;[Red]-#,##0"
    assert dvc_value.font.color is not None
    assert str(dvc_value.font.color.rgb).upper().endswith("C00000")
    assert workbook[CNE_SUMMARY_SHEET].max_row == 3
    assert workbook[CNE_BLOCK_SHEET].max_row == 4
    assert workbook[CNE_DISTRIBUTOR_SHEET].max_row == 3
    assert "Normalizacion_Codigos" in workbook.sheetnames
    assert workbook["Normalizacion_Codigos"].max_row == 3
    workbook.close()


@pytest.mark.parametrize(
    ("relative_path", "missing_path"),
    (
        (
            Path("config/external_package.toml"),
            "inputs/source/repository/config/external_package.toml",
        ),
        (
            Path("config/schemas/runs/dummy.schema.json"),
            "inputs/source/repository/config/schemas/runs/dummy.schema.json",
        ),
    ),
)
def test_official_package_rejects_publication_missing_policy_or_schemas(
    tmp_path: Path,
    relative_path: Path,
    missing_path: str,
) -> None:
    tmp_path = _short_test_root(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    wheel = _write_project_files(root)
    publication, runs_root, run_id = _published_fixture(root)
    target = publication / "inputs" / "source" / "repository" / relative_path
    target.chmod(0o666)
    target.unlink()

    with pytest.raises(DataContractError, match="no supera verificación") as captured:
        build_official_package(
            _project(root),
            "2026-06",
            run_id,
            runs_root=runs_root,
            output_dir=tmp_path / "out",
            wheel_path=wheel,
        )
    assert missing_path in str(captured.value)


def test_official_package_requires_published_source(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    wheel = _write_project_files(root)
    with pytest.raises(FileNotFoundError, match="ma-dvc publish"):
        build_official_package(
            _project(root),
            "2026-06",
            "202606-unknown",
            runs_root=root / "runs",
            output_dir=tmp_path / "out",
            wheel_path=wheel,
        )


def test_official_package_rejects_non_current_publication(tmp_path: Path) -> None:
    tmp_path = _short_test_root(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    wheel = _write_project_files(root)
    publication, runs_root, run_id = _published_fixture(root)
    current = publication.parent / "current.json"
    payload = json.loads(current.read_text(encoding="utf-8"))
    payload["run_id"] = "202606-superseding-run"
    write_json_atomic(current, payload)

    with pytest.raises(DataContractError, match="publicación vigente"):
        build_official_package(
            _project(root),
            "2026-06",
            run_id,
            runs_root=runs_root,
            output_dir=tmp_path / "out",
            wheel_path=wheel,
        )


def test_official_package_blocks_workbook_requiring_manual_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tmp_path = _short_test_root(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    wheel = _write_project_files(root)
    _, runs_root, run_id = _published_fixture(root)

    def reject_workbook(*_args: object, **_kwargs: object) -> object:
        raise DataContractError(
            "El workbook oficial requiere edición manual o incumple la política visual."
        )

    monkeypatch.setattr(
        official_report_module,
        "require_official_workbook",
        reject_workbook,
    )

    with pytest.raises(DataContractError, match="requiere edición manual"):
        build_official_package(
            _project(root),
            "2026-06",
            run_id,
            runs_root=runs_root,
            output_dir=tmp_path / "out",
            wheel_path=wheel,
        )


def test_official_package_can_reuse_existing_verified_archive(tmp_path: Path) -> None:
    tmp_path = _short_test_root(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    wheel = _write_project_files(root)
    _, runs_root, run_id = _published_fixture(root)
    output = tmp_path / "out"

    first = build_official_package(
        _project(root),
        "202606",
        run_id,
        runs_root=runs_root,
        output_dir=output,
        wheel_path=wheel,
    )
    second = build_official_package(
        _project(root),
        "202606",
        run_id,
        runs_root=runs_root,
        output_dir=output,
        wheel_path=wheel,
        reuse_existing=True,
    )

    assert not first.reused
    assert second.reused
    assert second.archive == first.archive
    assert second.archive_sha256 == first.archive_sha256
    assert second.verification.passed


def test_official_package_renders_new_policy_parameters_to_three_decimals(tmp_path: Path) -> None:
    tmp_path = _short_test_root(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    wheel = _write_project_files(root)
    _, runs_root, run_id = _published_fixture(root, rounding_profile=True)
    result = build_official_package(
        _project(root),
        "2026-06",
        run_id,
        runs_root=runs_root,
        output_dir=tmp_path / "out",
        wheel_path=wheel,
    )
    assert result.verification.passed
    with zipfile.ZipFile(result.archive) as archive:
        path = tmp_path / "official.xlsx"
        path.write_bytes(
            archive.read("reporte/Informe_Oficial_MA_DVC__licitacion_2025_02__202606.xlsx")
        )
    book = load_workbook(path, read_only=False, data_only=False)
    try:
        sheet = book["Parametros"]
        parameters = {(row[0].value, row[1].value): row[2] for row in sheet.iter_rows(min_row=2)}
        assert parameters[("Indexación CPI", "index_2_base")].value == 322.774
        assert parameters[("Indexación CPI", "index_2_current")].value == 325.871
        assert parameters[("Indexación CPI", "price_energy_usd_mwh")].number_format == "#,##0.000"
        assert parameters[("Ventana CPI base", "promedio")].value == 322.774
        assert parameters[("Ventana CPI mensual", "promedio")].value == 325.871
        assert "3 decimales" in str(parameters[("Metodología", "nota_redondeo")].value)
        assert book["MA_15min_Z2"]["J2"].number_format == "#,##0.000"
    finally:
        book.close()
