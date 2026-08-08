"""Ejecuta la suite y genera evidencias antes de aplicar las puertas de cobertura."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from tools.ci.check_coverage import evaluate_coverage


def _run(command: list[str], *, cwd: Path) -> None:
    completed = subprocess.run(command, cwd=cwd, check=False)  # noqa: S603
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("_ci/coverage"))
    parser.add_argument("--global-min", type=float, default=80.0)
    parser.add_argument("--domain-min", type=float, default=90.0)
    parser.add_argument(
        "--pytest-marker",
        default="not performance and not excel_com",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    repo_root = Path.cwd().resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    coverage_json = output_dir / "coverage.json"

    prefix = [sys.executable, "-m", "coverage"]
    _run([*prefix, "erase"], cwd=repo_root)
    _run(
        [
            *prefix,
            "run",
            "-m",
            "pytest",
            "-q",
            "-m",
            args.pytest_marker,
        ],
        cwd=repo_root,
    )
    _run(
        [*prefix, "json", "-o", str(coverage_json), "--fail-under=0"],
        cwd=repo_root,
    )
    _run(
        [
            *prefix,
            "xml",
            "-o",
            str(output_dir / "coverage.xml"),
            "--fail-under=0",
        ],
        cwd=repo_root,
    )
    _run(
        [
            *prefix,
            "html",
            "-d",
            str(output_dir / "html"),
            "--fail-under=0",
        ],
        cwd=repo_root,
    )

    payload = json.loads(coverage_json.read_text(encoding="utf-8"))
    result = evaluate_coverage(
        payload,
        global_minimum=args.global_min,
        domain_minimum=args.domain_min,
    )
    result_payload = result.as_dict()
    output = json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n"
    (output_dir / "gate.json").write_text(
        output,
        encoding="utf-8",
        newline="\n",
    )
    print(output, end="")
    if result.status != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
