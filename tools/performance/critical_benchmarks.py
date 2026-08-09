"""Ejecuta benchmarks críticos contra una versión de código objetivo."""

from __future__ import annotations

import argparse
import os
import shutil
import tempfile
from pathlib import Path
from typing import cast

from tools.ci.run_smoke_benchmarks import _load_config, _run_benchmark
from tools.performance.common import (
    JSONValue,
    atomic_write_json,
    load_json_object,
    utc_now_iso,
)


def _find_number(node: JSONValue, aliases: set[str]) -> float | None:
    if isinstance(node, dict):
        for key, value in node.items():
            normalized = key.casefold().replace("-", "_")
            if (
                normalized in aliases
                and isinstance(value, int | float)
                and not isinstance(
                    value,
                    bool,
                )
            ):
                return float(value)
        for value in node.values():
            found = _find_number(value, aliases)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_number(value, aliases)
            if found is not None:
                return found
    return None


def _benchmark_id(entry: dict[str, object]) -> str:
    for key in ("id", "name", "benchmark"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            return value
    script = entry.get("script")
    if isinstance(script, str) and script:
        return Path(script).stem.removeprefix("benchmark_")
    raise ValueError("Benchmark sin id, name ni script.")


def _hardlink_or_copy(source: str, destination: str) -> str:
    try:
        os.link(source, destination)
        return destination
    except OSError:
        return shutil.copy2(source, destination)


def _copy_adapter_root(
    *,
    current_repo: Path,
    source_root: Path,
    destination: Path,
) -> None:
    shutil.copytree(source_root, destination / "src", copy_function=_hardlink_or_copy)
    shutil.copytree(
        current_repo / "tools" / "benchmarks",
        destination / "tools" / "benchmarks",
        copy_function=_hardlink_or_copy,
    )
    performance_config = current_repo / "config" / "performance"
    if performance_config.is_dir():
        shutil.copytree(
            performance_config,
            destination / "config" / "performance",
            copy_function=_hardlink_or_copy,
        )


def run_critical_benchmarks(
    *,
    current_repo: Path,
    source_root: Path,
    config_path: Path,
    output_dir: Path,
    version: str,
    scenario_prefix: str,
    iterations: int,
    environment_file: Path,
    input_manifest: Path,
) -> list[dict[str, JSONValue]]:
    """Ejecuta el mismo driver sintético contra otra versión del paquete."""

    if iterations != 3:
        raise ValueError("El protocolo formal exige 3 iteraciones warm.")
    config = _load_config(config_path)
    raw_entries = config.get("benchmarks")
    if not isinstance(raw_entries, list):
        raise ValueError("La configuración no contiene una lista benchmarks.")

    environment = load_json_object(environment_file)
    machine = environment.get("machine")
    if not isinstance(machine, dict):
        raise ValueError("El archivo de entorno no contiene machine.")
    fingerprint = machine.get("fingerprint_sha256")
    if not isinstance(fingerprint, str) or not fingerprint:
        raise ValueError("El archivo de entorno no contiene fingerprint_sha256.")

    output_dir.mkdir(parents=True, exist_ok=True)
    input_payload = load_json_object(input_manifest)
    input_hash = input_payload.get("content_digest_sha256")
    if not isinstance(input_hash, str) or not input_hash:
        raise ValueError("El manifiesto no contiene content_digest_sha256.")
    measurements: list[dict[str, JSONValue]] = []

    with tempfile.TemporaryDirectory(prefix="ma-dvc-critical-") as temporary:
        adapter_root = Path(temporary)
        _copy_adapter_root(
            current_repo=current_repo,
            source_root=source_root,
            destination=adapter_root,
        )

        for iteration in range(1, iterations + 1):
            prefix_label = scenario_prefix.rstrip("_")
            iteration_dir = output_dir / f"raw-{prefix_label}-{iteration}"
            iteration_dir.mkdir(parents=True, exist_ok=True)
            for raw_entry in raw_entries:
                if not isinstance(raw_entry, dict):
                    raise ValueError("Cada benchmark debe ser una tabla.")
                entry = cast(dict[str, object], raw_entry)
                benchmark_id = _benchmark_id(entry)
                raw_result = _run_benchmark(
                    adapter_root,
                    entry,
                    iteration_dir,
                )
                result = cast(JSONValue, raw_result)
                seconds = _find_number(
                    result,
                    {
                        "elapsed_seconds",
                        "wall_seconds",
                        "duration_seconds",
                        "seconds",
                    },
                )
                if seconds is None or seconds <= 0:
                    raise ValueError(f"No se encontró duración válida para {benchmark_id}.")
                rows_per_second = _find_number(
                    result,
                    {
                        "rows_per_second",
                        "throughput_rows_per_second",
                        "rows_second",
                    },
                )
                scenario = f"{scenario_prefix}{benchmark_id}"
                payload: dict[str, JSONValue] = {
                    "schema_version": 1,
                    "version": version,
                    "scenario": scenario,
                    "cache_state": "warm",
                    "iteration": iteration,
                    "started_at_utc": utc_now_iso(),
                    "ended_at_utc": utc_now_iso(),
                    "cwd": str(adapter_root),
                    "command": ["synthetic-critical-benchmark", benchmark_id],
                    "command_display": f"synthetic-critical-benchmark {benchmark_id}",
                    "return_code": 0,
                    "wall_seconds": seconds,
                    "peak_rss_bytes": None,
                    "row_count": None,
                    "rows_per_second": rows_per_second,
                    "environment_fingerprint_sha256": fingerprint,
                    "input_manifest_sha256": input_hash,
                    "raw_result": result,
                }
                destination = output_dir / f"{scenario}-warm-{iteration}.json"
                atomic_write_json(destination, payload)
                measurements.append(payload)

    return measurements


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ejecuta las etapas sintéticas críticas contra un source root."
    )
    parser.add_argument("--current-repo", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--scenario-prefix", required=True)
    parser.add_argument("--iterations", type=int, default=3)
    parser.add_argument("--environment-file", type=Path, required=True)
    parser.add_argument("--input-manifest", type=Path, required=True)
    return parser


def main() -> int:
    arguments = build_parser().parse_args()
    measurements = run_critical_benchmarks(
        current_repo=arguments.current_repo.expanduser().resolve(),
        source_root=arguments.source_root.expanduser().resolve(),
        config_path=arguments.config.expanduser().resolve(),
        output_dir=arguments.output_dir.expanduser().resolve(),
        version=str(arguments.version),
        scenario_prefix=str(arguments.scenario_prefix),
        iterations=int(arguments.iterations),
        environment_file=arguments.environment_file.expanduser().resolve(),
        input_manifest=arguments.input_manifest.expanduser().resolve(),
    )
    print(f"PASS: {len(measurements)} mediciones críticas registradas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
