"""Pruebas de las utilidades que implementan puertas de CI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools.ci.check_coverage import evaluate_coverage
from tools.ci.run_smoke_benchmarks import _load_config, _run_benchmark

pytestmark = pytest.mark.unit


def _coverage_file(
    *,
    covered_lines: int,
    statements: int,
    covered_branches: int,
    branches: int,
) -> dict[str, object]:
    return {
        "summary": {
            "covered_lines": covered_lines,
            "num_statements": statements,
            "covered_branches": covered_branches,
            "num_branches": branches,
        }
    }


def test_coverage_gate_is_branch_aware_and_path_portable() -> None:
    payload = {
        "files": {
            "C:\\repo\\src\\licitacion_2025_02\\domain\\ma.py": _coverage_file(
                covered_lines=9,
                statements=10,
                covered_branches=9,
                branches=10,
            ),
            "src/licitacion_2025_02/application/service.py": _coverage_file(
                covered_lines=7,
                statements=10,
                covered_branches=7,
                branches=10,
            ),
        }
    }

    result = evaluate_coverage(payload, global_minimum=80, domain_minimum=90)

    assert result.status == "PASS"
    assert result.global_coverage.percent == 80
    assert result.domain_coverage.percent == 90
    assert result.as_dict()["domain"]["minimum"] == 90  # type: ignore[index]


def test_coverage_gate_rejects_missing_or_insufficient_domain() -> None:
    with pytest.raises(ValueError, match="mapping 'files'"):
        evaluate_coverage({}, global_minimum=80, domain_minimum=90)

    payload = {
        "files": {
            "src/licitacion_2025_02/application/service.py": _coverage_file(
                covered_lines=10,
                statements=10,
                covered_branches=0,
                branches=0,
            )
        }
    }
    with pytest.raises(ValueError, match="paquete contractual 'domain'"):
        evaluate_coverage(payload, global_minimum=80, domain_minimum=90)

    payload["files"]["src/licitacion_2025_02/domain/ma.py"] = _coverage_file(
        covered_lines=8,
        statements=10,
        covered_branches=0,
        branches=0,
    )
    result = evaluate_coverage(payload, global_minimum=80, domain_minimum=90)
    assert result.status == "FAIL"


def test_smoke_budget_must_be_non_authoritative(tmp_path: Path) -> None:
    config = tmp_path / "budget.toml"
    config.write_text(
        'authoritative = true\nbenchmarks = [{ benchmark_id = "x" }]\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="authoritative = false"):
        _load_config(config)

    config.write_text("authoritative = false\nbenchmarks = []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no contiene benchmarks"):
        _load_config(config)


def test_smoke_benchmark_runner_normalizes_result(tmp_path: Path) -> None:
    repo_root = tmp_path.resolve()
    script = repo_root / "benchmark.py"
    script.write_text(
        "import argparse, json\n"
        "p=argparse.ArgumentParser()\n"
        "p.add_argument('--rows', type=int)\n"
        "p.add_argument('--minimum-rows-per-second', type=float)\n"
        "a=p.parse_args()\n"
        "print(json.dumps({'rows_per_second': a.minimum_rows_per_second + 1}))\n",
        encoding="utf-8",
        newline="\n",
    )
    output_dir = repo_root / "out"
    output_dir.mkdir()
    benchmark: dict[str, Any] = {
        "benchmark_id": "tiny",
        "script": "benchmark.py",
        "rows": 10,
        "metric": "rows_per_second",
        "minimum": 5.0,
        "extra_arguments": [],
    }

    result = _run_benchmark(repo_root, benchmark, output_dir)

    assert result.status == "PASS"
    assert result.observed == 6.0
    payload = json.loads((output_dir / "tiny.json").read_text(encoding="utf-8"))
    assert payload["rows_per_second"] == 6.0


def test_smoke_install_selects_exactly_one_wheel(tmp_path: Path) -> None:
    from tools.ci.smoke_install import select_single_wheel

    dist = tmp_path / "dist"
    dist.mkdir()
    with pytest.raises(ValueError, match="exactamente un wheel"):
        select_single_wheel(dist)

    wheel = dist / "package-1-py3-none-any.whl"
    wheel.write_bytes(b"wheel")
    assert select_single_wheel(dist) == wheel.resolve()

    (dist / "package-2-py3-none-any.whl").write_bytes(b"wheel")
    with pytest.raises(ValueError, match="encontrados=2"):
        select_single_wheel(dist)


def test_smoke_install_resolves_platform_executables(tmp_path: Path) -> None:
    from tools.ci.smoke_install import venv_executables

    windows_python, windows_cli, windows_gui = venv_executables(tmp_path, windows=True)
    posix_python, posix_cli, posix_gui = venv_executables(tmp_path, windows=False)

    assert windows_python == tmp_path / "Scripts" / "python.exe"
    assert windows_cli == tmp_path / "Scripts" / "ma-dvc.exe"
    assert windows_gui == tmp_path / "Scripts" / "ma-dvc-gui.exe"
    assert posix_python == tmp_path / "bin" / "python"
    assert posix_cli == tmp_path / "bin" / "ma-dvc"
    assert posix_gui == tmp_path / "bin" / "ma-dvc-gui"
