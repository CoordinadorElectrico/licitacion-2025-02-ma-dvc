"""Puerta formal de aceptación entre una release baseline y un candidato."""

from __future__ import annotations

import argparse
import statistics
import tomllib
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from tools.performance.common import (
    JSONValue,
    atomic_write_json,
    load_json_object,
    utc_now_iso,
)


@dataclass(frozen=True)
class Scenario:
    name: str
    version: str
    role: str
    required_states: tuple[str, ...]
    runs_per_state: int


@dataclass(frozen=True)
class Specification:
    experiment_id: str
    cold_runs: int
    warm_runs: int
    core_ratio_max: float
    immutable_ratio_max: float
    critical_stage_ratio_max: float
    dvc_parity_policy: str
    scenarios: tuple[Scenario, ...]
    critical_pairs: tuple[tuple[str, str, str], ...]


def _required_str(table: dict[str, object], key: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"Falta el texto obligatorio {key!r}.")
    return value


def _required_int(table: dict[str, object], key: str) -> int:
    value = table.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"Falta el entero obligatorio {key!r}.")
    return value


def _required_float(table: dict[str, object], key: str) -> float:
    value = table.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ValueError(f"Falta el número obligatorio {key!r}.")
    return float(value)


def load_specification(path: Path) -> Specification:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    if raw.get("schema_version") != 1:
        raise ValueError("schema_version debe ser 1.")

    experiment = raw.get("experiment")
    acceptance = raw.get("acceptance")
    scenarios_raw = raw.get("scenarios")
    critical_raw = raw.get("critical_stage_comparisons", [])
    if not isinstance(experiment, dict):
        raise ValueError("Falta [experiment].")
    if not isinstance(acceptance, dict):
        raise ValueError("Falta [acceptance].")
    if not isinstance(scenarios_raw, dict):
        raise ValueError("Falta [scenarios].")
    if not isinstance(critical_raw, list):
        raise ValueError("critical_stage_comparisons debe ser una lista.")

    cold_runs = _required_int(experiment, "cold_runs")
    warm_runs = _required_int(experiment, "warm_runs")
    if cold_runs != 3 or warm_runs != 3:
        raise ValueError("El protocolo formal exige exactamente 3 cold y 3 warm.")

    scenarios: list[Scenario] = []
    for name, value in scenarios_raw.items():
        if not isinstance(value, dict):
            raise ValueError(f"El escenario {name} debe ser una tabla.")
        states_raw = value.get("required_states")
        if not isinstance(states_raw, list) or not all(
            isinstance(item, str) for item in states_raw
        ):
            raise ValueError(f"required_states inválido en {name}.")
        role = _required_str(value, "role")
        runs_per_state = _required_int(value, "runs_per_state")
        scenarios.append(
            Scenario(
                name=str(name),
                version=_required_str(value, "version"),
                role=role,
                required_states=tuple(str(item) for item in states_raw),
                runs_per_state=runs_per_state,
            )
        )

    roles = {scenario.role for scenario in scenarios}
    required_roles = {"baseline_total", "candidate_core", "candidate_immutable_total"}
    if not required_roles.issubset(roles):
        raise ValueError(f"Faltan roles obligatorios: {sorted(required_roles - roles)}")

    critical_pairs: list[tuple[str, str, str]] = []
    for entry in critical_raw:
        if not isinstance(entry, dict):
            raise ValueError("Cada comparación crítica debe ser una tabla.")
        critical_pairs.append(
            (
                _required_str(entry, "id"),
                _required_str(entry, "baseline_scenario"),
                _required_str(entry, "candidate_scenario"),
            )
        )

    return Specification(
        experiment_id=_required_str(experiment, "id"),
        cold_runs=cold_runs,
        warm_runs=warm_runs,
        core_ratio_max=_required_float(acceptance, "core_workflow_ratio_max"),
        immutable_ratio_max=_required_float(
            acceptance,
            "immutable_total_ratio_max",
        ),
        critical_stage_ratio_max=_required_float(
            acceptance,
            "critical_stage_ratio_max",
        ),
        dvc_parity_policy=_required_str(acceptance, "dvc_parity_policy"),
        scenarios=tuple(scenarios),
        critical_pairs=tuple(critical_pairs),
    )


def _number(payload: dict[str, JSONValue], key: str, path: Path) -> float:
    value = payload.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ValueError(f"{path}: {key} no es numérico.")
    return float(value)


def _optional_number(payload: dict[str, JSONValue], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ValueError(f"{key} no es numérico.")
    return float(value)


def _measurement_records(directory: Path) -> list[dict[str, JSONValue]]:
    records: list[dict[str, JSONValue]] = []
    for path in sorted(directory.glob("*.json")):
        payload = load_json_object(path)
        required = ("version", "scenario", "cache_state", "iteration", "wall_seconds")
        if not all(key in payload for key in required):
            continue
        if payload.get("return_code") != 0:
            raise ValueError(f"Medición fallida incluida en el set: {path}.")
        payload["_path"] = str(path)
        records.append(payload)
    return records


def _distribution(values: list[float]) -> dict[str, JSONValue]:
    median = statistics.median(values)
    deviations = [abs(value - median) for value in values]
    mean = statistics.fmean(values)
    standard_deviation = statistics.pstdev(values)
    return {
        "count": len(values),
        "median": median,
        "minimum": min(values),
        "maximum": max(values),
        "mad": statistics.median(deviations),
        "mean": mean,
        "pstdev": standard_deviation,
        "coefficient_of_variation": (standard_deviation / mean if mean != 0 else 0.0),
    }


def _summary(records: list[dict[str, JSONValue]]) -> dict[str, JSONValue]:
    wall = [_number(record, "wall_seconds", Path(str(record["_path"]))) for record in records]
    peak_rss = [
        value
        for record in records
        if (value := _optional_number(record, "peak_rss_bytes")) is not None
    ]
    throughput = [
        value
        for record in records
        if (value := _optional_number(record, "rows_per_second")) is not None
    ]
    payload: dict[str, JSONValue] = {
        "wall_seconds": _distribution(wall),
        "peak_rss_bytes": _distribution(peak_rss) if peak_rss else None,
        "rows_per_second": _distribution(throughput) if throughput else None,
    }
    return payload


def _median_seconds(
    summaries: dict[tuple[str, str], dict[str, JSONValue]],
    scenario: str,
    state: str,
) -> float:
    wall = summaries[(scenario, state)].get("wall_seconds")
    if not isinstance(wall, dict):
        raise ValueError("Resumen wall_seconds ausente.")
    value = wall.get("median")
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ValueError("Mediana ausente.")
    return float(value)


def _json_string_list(values: set[str]) -> list[JSONValue]:
    return [value for value in sorted(values)]


def _comparability_checks(
    records: list[dict[str, JSONValue]],
) -> list[dict[str, JSONValue]]:
    fingerprints = {
        str(value) for record in records if (value := record.get("environment_fingerprint_sha256"))
    }
    manifests = {str(value) for record in records if (value := record.get("input_manifest_sha256"))}
    return [
        {
            "id": "comparability:same_machine",
            "status": "PASS" if len(fingerprints) == 1 else "FAIL",
            "observed": _json_string_list(fingerprints),
        },
        {
            "id": "comparability:same_inputs",
            "status": "PASS" if len(manifests) == 1 else "FAIL",
            "observed": _json_string_list(manifests),
        },
    ]


def evaluate(
    *,
    spec: Specification,
    measurements_dir: Path,
    dvc_parity_paths: tuple[Path, ...],
) -> dict[str, JSONValue]:
    records = _measurement_records(measurements_dir)
    grouped: defaultdict[tuple[str, str], list[dict[str, JSONValue]]] = defaultdict(list)
    versions: defaultdict[str, set[str]] = defaultdict(set)

    for record in records:
        scenario_name = str(record["scenario"])
        state = str(record["cache_state"])
        grouped[(scenario_name, state)].append(record)
        versions[scenario_name].add(str(record["version"]))

    checks: list[dict[str, JSONValue]] = _comparability_checks(records)
    summaries: dict[tuple[str, str], dict[str, JSONValue]] = {}
    for scenario in spec.scenarios:
        observed_versions = versions.get(scenario.name, set())
        version_ok = observed_versions == {scenario.version}
        checks.append(
            {
                "id": f"version:{scenario.name}",
                "status": "PASS" if version_ok else "FAIL",
                "expected": scenario.version,
                "observed": _json_string_list(observed_versions),
            }
        )
        for state in scenario.required_states:
            scenario_records = grouped.get((scenario.name, state), [])
            count_ok = len(scenario_records) == scenario.runs_per_state
            checks.append(
                {
                    "id": f"runs:{scenario.name}:{state}",
                    "status": "PASS" if count_ok else "FAIL",
                    "expected": scenario.runs_per_state,
                    "observed": len(scenario_records),
                }
            )
            if scenario_records:
                summaries[(scenario.name, state)] = _summary(scenario_records)

    roles = {scenario.role: scenario.name for scenario in spec.scenarios}
    ratio_checks: list[dict[str, JSONValue]] = []
    for state in ("cold", "warm"):
        required_keys = [
            (roles["baseline_total"], state),
            (roles["candidate_core"], state),
            (roles["candidate_immutable_total"], state),
        ]
        if all(key in summaries for key in required_keys):
            baseline = _median_seconds(summaries, roles["baseline_total"], state)
            core = _median_seconds(summaries, roles["candidate_core"], state)
            immutable = _median_seconds(
                summaries,
                roles["candidate_immutable_total"],
                state,
            )
            core_ratio = core / baseline
            immutable_ratio = immutable / baseline
            ratio_checks.extend(
                [
                    {
                        "id": f"core_workflow_ratio:{state}",
                        "status": ("PASS" if core_ratio <= spec.core_ratio_max else "FAIL"),
                        "ratio": core_ratio,
                        "maximum": spec.core_ratio_max,
                    },
                    {
                        "id": f"immutable_total_ratio:{state}",
                        "status": (
                            "PASS" if immutable_ratio <= spec.immutable_ratio_max else "FAIL"
                        ),
                        "ratio": immutable_ratio,
                        "maximum": spec.immutable_ratio_max,
                    },
                ]
            )

    for stage_id, baseline_scenario, candidate_scenario in spec.critical_pairs:
        for state in ("cold", "warm"):
            key_baseline = (baseline_scenario, state)
            key_candidate = (candidate_scenario, state)
            if key_baseline not in summaries or key_candidate not in summaries:
                ratio_checks.append(
                    {
                        "id": f"critical_stage_ratio:{stage_id}:{state}",
                        "status": "FAIL",
                        "reason": f"Faltan mediciones {state} comparables.",
                    }
                )
                continue
            ratio = _median_seconds(
                summaries,
                candidate_scenario,
                state,
            ) / _median_seconds(
                summaries,
                baseline_scenario,
                state,
            )
            ratio_checks.append(
                {
                    "id": f"critical_stage_ratio:{stage_id}:{state}",
                    "status": ("PASS" if ratio <= spec.critical_stage_ratio_max else "FAIL"),
                    "ratio": ratio,
                    "maximum": spec.critical_stage_ratio_max,
                }
            )

    dvc_reports: list[JSONValue] = []
    for index, parity_path in enumerate(dvc_parity_paths, start=1):
        dvc = load_json_object(parity_path)
        dvc_ok = dvc.get("status") == "PASS"
        checks.append(
            {
                "id": f"economic_parity:dvc:{index}",
                "status": "PASS" if dvc_ok else "FAIL",
                "source": str(parity_path.resolve()),
            }
        )
        dvc_reports.append(dvc)

    all_checks = [*checks, *ratio_checks]
    status = "PASS" if all(item.get("status") == "PASS" for item in all_checks) else "FAIL"
    summary_json: dict[str, JSONValue] = {
        f"{scenario}:{state}": value for (scenario, state), value in sorted(summaries.items())
    }
    checks_json: list[JSONValue] = [check for check in all_checks]
    return {
        "schema_version": 1,
        "created_at_utc": utc_now_iso(),
        "experiment_id": spec.experiment_id,
        "status": status,
        "checks": checks_json,
        "summaries": summary_json,
        "dvc_parity": dvc_reports,
        "dvc_parity_policy": spec.dvc_parity_policy,
    }


def _format_metric(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def render_markdown(report: dict[str, JSONValue]) -> str:
    lines = [
        "# Comparación formal de rendimiento baseline/candidato",
        "",
        f"Estado: **{report['status']}**",
        "",
        "## Puertas de aceptación",
        "",
        "| Control | Estado | Razón/observado | Máximo/esperado |",
        "|---|---:|---:|---:|",
    ]
    checks = report.get("checks")
    if isinstance(checks, list):
        for check in checks:
            if not isinstance(check, dict):
                continue
            detail = check.get(
                "ratio",
                check.get("reason", check.get("observed", "")),
            )
            maximum = check.get("maximum", check.get("expected", ""))
            lines.append(
                f"| `{check.get('id', '')}` | {check.get('status', '')} | "
                f"{_format_metric(detail)} | {_format_metric(maximum)} |"
            )

    lines.extend(
        [
            "",
            "## Interpretación",
            "",
            "La aceptación exige paridad económica dentro de la tolerancia gobernada "
            "por el baseline aprobado, mismo equipo, mismos insumos compartidos y que "
            "las medianas del candidato no superen las de la baseline.",
            "",
        ]
    )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Valida o evalúa la comparación formal baseline/candidato."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate")
    validate.add_argument("--spec", type=Path, required=True)

    evaluate_parser = subparsers.add_parser("evaluate")
    evaluate_parser.add_argument("--spec", type=Path, required=True)
    evaluate_parser.add_argument("--measurements-dir", type=Path, required=True)
    evaluate_parser.add_argument("--dvc-parity", type=Path, action="append", required=True)
    evaluate_parser.add_argument("--output-json", type=Path, required=True)
    evaluate_parser.add_argument("--output-markdown", type=Path, required=True)
    return parser


def main() -> int:
    arguments = _build_parser().parse_args()
    specification = load_specification(arguments.spec)
    if arguments.command == "validate":
        print(
            f"PASS: especificación {specification.experiment_id} · "
            f"cold={specification.cold_runs} · warm={specification.warm_runs}"
        )
        return 0

    report = evaluate(
        spec=specification,
        measurements_dir=arguments.measurements_dir,
        dvc_parity_paths=tuple(arguments.dvc_parity),
    )
    atomic_write_json(arguments.output_json.expanduser().resolve(), report)
    markdown = render_markdown(report)
    markdown_output = arguments.output_markdown.expanduser().resolve()
    markdown_output.parent.mkdir(parents=True, exist_ok=True)
    markdown_output.write_text(markdown, encoding="utf-8", newline="\n")
    print(f"{report['status']}: comparación formal · {markdown_output}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
