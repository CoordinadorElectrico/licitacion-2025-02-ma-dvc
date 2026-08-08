"""Orquesta benchmarks sintéticos pequeños usados como alarma de CI."""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tomllib
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    """Resultado normalizado de un benchmark sintético."""

    benchmark_id: str
    status: str
    metric: str
    observed: float
    minimum: float
    rows: int
    result_path: str


def _load_config(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        payload = tomllib.load(file)
    if payload.get("authoritative") is not False:
        raise ValueError("El presupuesto CI debe declarar authoritative = false.")
    benchmarks = payload.get("benchmarks")
    if not isinstance(benchmarks, list) or not benchmarks:
        raise ValueError("El presupuesto CI no contiene benchmarks.")
    return payload


def _run_benchmark(
    repo_root: Path,
    benchmark: dict[str, Any],
    output_dir: Path,
) -> BenchmarkResult:
    benchmark_id = str(benchmark["benchmark_id"])
    script = (repo_root / str(benchmark["script"])).resolve()
    if not script.is_file() or repo_root not in script.parents:
        raise ValueError(f"Script de benchmark inválido: {script}")

    rows = int(benchmark["rows"])
    minimum = float(benchmark["minimum"])
    metric = str(benchmark["metric"])
    extra = [str(value) for value in benchmark.get("extra_arguments", [])]
    command = [
        sys.executable,
        str(script),
        "--rows",
        str(rows),
        "--minimum-rows-per-second",
        str(minimum),
        *extra,
    ]
    environment = os.environ.copy()
    source_path = str(repo_root / "src")
    existing_pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        source_path
        if not existing_pythonpath
        else source_path + os.pathsep + existing_pythonpath
    )
    completed = subprocess.run(  # noqa: S603
        command,
        cwd=repo_root,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Benchmark {benchmark_id!r} falló con código {completed.returncode}.\n"
            f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
        )

    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Benchmark {benchmark_id!r} no entregó JSON válido: {completed.stdout!r}"
        ) from exc

    observed = float(payload[metric])
    status = "PASS" if observed >= minimum else "FAIL"
    result_path = output_dir / f"{benchmark_id}.json"
    result_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    try:
        recorded_result_path = result_path.relative_to(repo_root).as_posix()
    except ValueError:
        recorded_result_path = result_path.as_posix()
    return BenchmarkResult(
        benchmark_id=benchmark_id,
        status=status,
        metric=metric,
        observed=observed,
        minimum=minimum,
        rows=rows,
        result_path=recorded_result_path,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/performance/ci_smoke.toml"),
    )
    parser.add_argument("--output-dir", type=Path, default=Path("_ci/benchmarks"))
    return parser


def main() -> None:
    args = build_parser().parse_args()
    repo_root = Path.cwd().resolve()
    config_path = args.config.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    config = _load_config(config_path)

    results = [
        _run_benchmark(repo_root, benchmark, output_dir)
        for benchmark in config["benchmarks"]
    ]
    status = "PASS" if all(result.status == "PASS" for result in results) else "FAIL"
    report = {
        "schema_version": "1.0.0",
        "status": status,
        "budget_id": config["budget_id"],
        "authoritative": False,
        "purpose": config["purpose"],
        "formal_comparison_phase": config["formal_comparison_phase"],
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "python": {
            "version": sys.version,
            "executable": sys.executable,
        },
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "detail": platform.platform(),
            "cpu_count": os.cpu_count(),
        },
        "runner": {
            "github_sha": os.environ.get("GITHUB_SHA"),
            "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            "runner_name": os.environ.get("RUNNER_NAME"),
            "runner_os": os.environ.get("RUNNER_OS"),
            "runner_arch": os.environ.get("RUNNER_ARCH"),
        },
        "benchmarks": [asdict(result) for result in results],
    }
    report_path = output_dir / "benchmark_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if status != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
