#!/usr/bin/env python3
"""Verifica conciliación económica y presupuesto CNE para enero-junio 2026."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tomllib
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

from licitacion_2025_02.domain.canonical_contract_codes import CANONICAL_CONTRACT_CODES
from licitacion_2025_02.infrastructure.paths import find_project_root

PERIODS = ("202601", "202602", "202603", "202604", "202605", "202606")
CONTRACT_ID = "licitacion_2025_02"


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Se esperaba objeto JSON: {path}")
    return payload


def _decimal(value: object) -> Decimal:
    return Decimal(str(value).strip().replace(",", "."))


def _git_head(root: Path) -> str:
    executable = shutil.which("git")
    if executable is None:
        raise RuntimeError("No se encontró git en PATH.")
    result = subprocess.run(  # noqa: S603
        [executable, "-C", str(root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
    )
    return result.stdout.strip()


def _run_for_commit(root: Path, period: str, commit: str) -> tuple[Path, dict[str, Any]]:
    period_dir = root / "runs" / CONTRACT_ID / period
    matches: list[tuple[str, Path, dict[str, Any]]] = []
    if not period_dir.is_dir():
        raise FileNotFoundError(f"No existe directorio de corridas {period}: {period_dir}")
    for run_dir in period_dir.iterdir():
        manifest_path = run_dir / "run_manifest.json"
        if not manifest_path.is_file():
            continue
        manifest = _read_json(manifest_path)
        git_payload = manifest.get("git")
        git_map = git_payload if isinstance(git_payload, Mapping) else {}
        if str(git_map.get("commit", "")) != commit:
            continue
        if not bool(manifest.get("complete", False)):
            continue
        matches.append((str(manifest.get("run_id", run_dir.name)), run_dir, manifest))
    if not matches:
        raise ValueError(f"No existe corrida completa de {period} para commit {commit}.")
    _run_id, run_dir, manifest = sorted(matches, key=lambda item: item[0])[-1]
    return run_dir, manifest


def _summary_totals(rows: object) -> tuple[Decimal, Decimal, set[str]]:
    if not isinstance(rows, list):
        raise ValueError("rows del resumen CNE no es una lista.")
    energy = Decimal("0")
    dvc = Decimal("0")
    codes: set[str] = set()
    for item in rows:
        if not isinstance(item, Mapping):
            raise ValueError("Fila del resumen CNE no es objeto.")
        energy += _decimal(item["energia_equivalente_total_mwh"])
        dvc += _decimal(item["dvc_total_usd"])
        codes.add(str(item["codigo_contrato_cne"]))
    return energy, dvc, codes


def _codes_outside_canonical_whitelist(codes: set[str]) -> list[str]:
    # Los códigos de salida se validan contra la whitelist productiva, no contra aliases raw.
    return sorted(codes - CANONICAL_CONTRACT_CODES)


def _require_close(
    observed: Decimal,
    expected: Decimal,
    tolerance: Decimal,
    label: str,
    errors: list[str],
) -> None:
    delta = observed - expected
    if abs(delta) > tolerance:
        errors.append(f"{label}: observed={observed}; expected={expected}; delta={delta}")


def _memory_metric_bytes(
    metrics: Mapping[str, Any],
    *keys: str,
) -> float:
    # Compatibilidad entre motores legacy (tracemalloc) y ultra (RSS).
    for key in keys:
        if key not in metrics:
            continue
        value = float(metrics[key])
        if value < 0:
            raise ValueError(f"Métrica de memoria negativa {key}={value}.")
        return value
    raise ValueError(
        "No existe métrica de memoria compatible; "
        f"esperadas={list(keys)}; disponibles={sorted(str(key) for key in metrics)}"
    )


def _check_performance(
    *,
    root: Path,
    run_dir: Path,
    run_manifest: Mapping[str, Any],
    errors: list[str],
) -> dict[str, Any]:
    budget = tomllib.loads(
        (root / "config/performance/contractual_cne_v1.toml").read_text(encoding="utf-8")
    )
    baseline = budget["baseline"]
    limits = budget["limits"]
    period = "202606"
    base = run_dir / "intermediate/data/processed" / period / "dvc"
    assigned = _read_json(
        base / "retiros_asignados_15min" / f"retiros_asignados_cne_15min__{period}__manifest.json"
    )
    purchase = _read_json(
        base / "pto_compra_15min" / f"energia_pto_compra_cne_15min__{period}__manifest.json"
    )
    dvc = _read_json(run_dir / "outputs/reports/dvc" / period / f"dvc_cne__{period}__manifest.json")

    assigned_metrics = assigned.get("metrics", {})
    purchase_metrics = purchase.get("metrics", {})
    dvc_metrics = dvc.get("metrics", {})
    if not isinstance(assigned_metrics, Mapping):
        raise ValueError("metrics de retiros CNE inválido.")
    if not isinstance(purchase_metrics, Mapping):
        raise ValueError("metrics de punto compra CNE inválido.")
    if not isinstance(dvc_metrics, Mapping):
        raise ValueError("metrics de DVC CNE inválido.")

    assigned_expansion = max(
        float(assigned_metrics["Z2"]["expansion_factor"]),
        float(assigned_metrics["Z3"]["expansion_factor"]),
    )
    if assigned_expansion > float(limits["max_assigned_contract_expansion_factor"]):
        errors.append(f"performance assigned expansion={assigned_expansion}")

    raw_routes = sum(
        int(purchase_metrics[zone]["raw_route_contributions"])
        for zone in ("detail_z2", "detail_z3")
    )
    route_expansion = raw_routes / int(baseline["purchase_logical_route_rows"])
    if route_expansion > float(
        limits["max_purchase_contract_expansion_factor_vs_legacy_logical_routes"]
    ):
        errors.append(f"performance route expansion={route_expansion}")

    purchase_seconds = sum(
        float(purchase_metrics[zone]["segundos_procesamiento"])
        for zone in ("detail_z2", "detail_z3")
    )
    if purchase_seconds > float(limits["max_purchase_contract_total_seconds"]):
        errors.append(f"performance purchase seconds={purchase_seconds}")

    min_rate = min(
        float(purchase_metrics[zone]["filas_por_segundo"]) for zone in ("detail_z2", "detail_z3")
    )
    if min_rate < float(limits["min_purchase_contract_input_rows_per_second"]):
        errors.append(f"performance purchase rate={min_rate}")

    dvc_seconds = float(dvc_metrics["elapsed_seconds_contractual_dvc"])
    if dvc_seconds > float(limits["max_dvc_contract_total_seconds"]):
        errors.append(f"performance dvc seconds={dvc_seconds}")

    purchase_peak_bytes = _memory_metric_bytes(
        purchase_metrics,
        "peak_memory_bytes_rss_max_worker",
        "peak_memory_bytes_tracemalloc",
    )
    dvc_peak_bytes = _memory_metric_bytes(
        dvc_metrics,
        "peak_memory_bytes_rss",
        "peak_memory_bytes_tracemalloc",
    )
    peak_mib = max(purchase_peak_bytes, dvc_peak_bytes) / 1024 / 1024
    if peak_mib > float(limits["max_peak_memory_mib"]):
        errors.append(f"performance peak MiB={peak_mib}")

    assigned_mib = (
        sum(float(assigned_metrics[zone]["size_bytes"]) for zone in ("Z2", "Z3")) / 1024 / 1024
    )
    purchase_mib = (
        sum(
            float(purchase_metrics[zone]["detail_size_bytes"])
            for zone in ("detail_z2", "detail_z3")
        )
        / 1024
        / 1024
    )
    dvc_mib = float(dvc_metrics["contract_detail_size_bytes"]) / 1024 / 1024
    if assigned_mib > float(limits["max_assigned_contract_output_mib"]):
        errors.append(f"performance assigned MiB={assigned_mib}")
    if purchase_mib > float(limits["max_purchase_contract_output_mib"]):
        errors.append(f"performance purchase MiB={purchase_mib}")
    if dvc_mib > float(limits["max_dvc_contract_output_mib"]):
        errors.append(f"performance dvc MiB={dvc_mib}")

    lifecycle = run_manifest.get("lifecycle")
    lifecycle_map = lifecycle if isinstance(lifecycle, Mapping) else {}
    workflow_seconds = float(lifecycle_map.get("workflow_seconds", 0.0))
    if workflow_seconds > float(limits["max_workflow_seconds"]):
        errors.append(f"performance workflow seconds={workflow_seconds}")

    return {
        "assigned_expansion_factor": assigned_expansion,
        "purchase_route_expansion_factor": route_expansion,
        "purchase_seconds": purchase_seconds,
        "purchase_min_input_rows_per_second": min_rate,
        "dvc_seconds": dvc_seconds,
        "peak_memory_mib": peak_mib,
        "assigned_output_mib": assigned_mib,
        "purchase_output_mib": purchase_mib,
        "dvc_output_mib": dvc_mib,
        "workflow_seconds": workflow_seconds,
    }


def verify(
    root: Path,
    output: Path,
    *,
    calculation_commit: str | None = None,
) -> dict[str, Any]:
    baseline = _read_json(root / "tests/golden/2026S1/released_v0.4.0.json")
    tolerances = baseline["tolerances"]
    energy_tolerance = _decimal(tolerances["energy_mwh_abs"])
    dvc_tolerance = _decimal(tolerances["dvc_usd_abs"])
    verification_commit = _git_head(root)
    commit = calculation_commit or verification_commit
    errors: list[str] = []
    periods_payload: dict[str, Any] = {}
    semester_energy = Decimal("0")
    semester_dvc = Decimal("0")
    run_202606: tuple[Path, dict[str, Any]] | None = None

    for period in PERIODS:
        run_dir, manifest = _run_for_commit(root, period, commit)
        if period == "202606":
            run_202606 = (run_dir, manifest)
        report_dir = run_dir / "outputs/reports/dvc" / period
        summary = _read_json(report_dir / f"dvc_resumen__{period}.json")
        cne_summary = _read_json(report_dir / f"dvc_cne_resumen__{period}.json")
        reconciliation = _read_json(report_dir / f"dvc_cne_conciliacion__{period}.json")
        if str(reconciliation.get("status", "FAIL")) != "PASS":
            errors.append(f"{period}: reconciliation status != PASS")
        if reconciliation.get("issues"):
            errors.append(f"{period}: reconciliation issues={reconciliation['issues']}")

        expected = baseline["periods"][period]["economics"]
        metrics = summary["metrics"]
        comparisons = (
            (
                "energy_z2",
                _decimal(metrics["energia_eq_z2_mwh"]),
                _decimal(expected["equivalent_energy_mwh"]["z2"]),
                energy_tolerance,
            ),
            (
                "energy_z3",
                _decimal(metrics["energia_eq_z3_mwh"]),
                _decimal(expected["equivalent_energy_mwh"]["z3"]),
                energy_tolerance,
            ),
            (
                "dvc_z2",
                _decimal(metrics["DVC_zona2_usd"]),
                _decimal(expected["dvc_usd"]["z2"]),
                dvc_tolerance,
            ),
            (
                "dvc_z3",
                _decimal(metrics["DVC_zona3_usd"]),
                _decimal(expected["dvc_usd"]["z3"]),
                dvc_tolerance,
            ),
        )
        for label, observed, expected_value, tolerance in comparisons:
            _require_close(observed, expected_value, tolerance, f"{period}:{label}", errors)
        if int(metrics["hours"]) != int(expected["operational_hours"]):
            errors.append(
                f"{period}:hours={metrics['hours']} expected={expected['operational_hours']}"
            )

        cne_energy, cne_dvc, observed_codes = _summary_totals(cne_summary.get("rows"))
        aggregate_energy = _decimal(metrics["energia_eq_total_mwh"])
        aggregate_dvc = _decimal(metrics["DVC_total_usd"])
        _require_close(
            cne_energy, aggregate_energy, energy_tolerance, f"{period}:CNE energy total", errors
        )
        _require_close(cne_dvc, aggregate_dvc, dvc_tolerance, f"{period}:CNE DVC total", errors)
        unknown_codes = _codes_outside_canonical_whitelist(observed_codes)
        if unknown_codes:
            errors.append(f"{period}:codes outside canonical whitelist={unknown_codes}")
        semester_energy += aggregate_energy
        semester_dvc += aggregate_dvc
        periods_payload[period] = {
            "run_id": manifest["run_id"],
            "status": manifest["status"],
            "aggregate_energy_mwh": str(aggregate_energy),
            "aggregate_dvc_usd": str(aggregate_dvc),
            "cne_summary_rows": len(cne_summary.get("rows", [])),
            "cne_codes": sorted(observed_codes),
            "reconciliation_status": reconciliation.get("status"),
        }

    expected_semester = baseline["semester_totals"]
    _require_close(
        semester_energy,
        _decimal(expected_semester["equivalent_energy_mwh"]["total"]),
        energy_tolerance,
        "2026S1:energy_total",
        errors,
    )
    _require_close(
        semester_dvc,
        _decimal(expected_semester["dvc_usd"]["total"]),
        dvc_tolerance,
        "2026S1:dvc_total",
        errors,
    )
    if run_202606 is None:
        raise AssertionError("202606 no fue procesado.")
    performance = _check_performance(
        root=root,
        run_dir=run_202606[0],
        run_manifest=run_202606[1],
        errors=errors,
    )
    payload = {
        "schema_version": "1.0.0",
        "status": "PASS" if not errors else "FAIL",
        "contract_id": CONTRACT_ID,
        "git_commit": commit,
        "verification_git_commit": verification_commit,
        "canonical_contract_code_count": len(CANONICAL_CONTRACT_CODES),
        "periods": periods_payload,
        "semester": {
            "energy_mwh": str(semester_energy),
            "dvc_usd": str(semester_dvc),
        },
        "performance_202606": performance,
        "errors": errors,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=None)
    parser.add_argument(
        "--run-commit",
        default=None,
        help="Commit exacto de las corridas a conciliar; por defecto HEAD.",
    )
    args = parser.parse_args()
    root = find_project_root(Path(__file__).resolve().parent)
    output = (
        Path(args.output).resolve()
        if args.output
        else (root / "_ci/phase03-reconciliation/2026S1.json").resolve()
    )
    payload = verify(root, output, calculation_commit=args.run_commit)
    print(f"DVC CNE 2026S1 {payload['status']}")
    print(f"Energía 2026S1 [MWh]: {payload['semester']['energy_mwh']}")
    print(f"DVC 2026S1 [US$]: {payload['semester']['dvc_usd']}")
    print(f"Evidencia: {output}")
    if payload["errors"]:
        print("Bloqueos:")
        for item in payload["errors"]:
            print(f"- {item}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
