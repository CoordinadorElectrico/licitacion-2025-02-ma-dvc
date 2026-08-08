"""Sincronización de schemas de política e informe formal."""

from __future__ import annotations

import runpy
from pathlib import Path
from typing import Protocol, cast

ROOT = Path(__file__).resolve().parents[2]


class GenerateFunction(Protocol):
    def __call__(self, output_dir: Path, *, check: bool) -> list[str]: ...


def _loader() -> GenerateFunction:
    namespace = runpy.run_path(str(ROOT / "tools" / "schemas" / "generate_validation_schemas.py"))
    generate = namespace.get("generate")
    if not callable(generate):
        raise RuntimeError("El generador no expone generate().")
    return cast(GenerateFunction, generate)


def test_validation_report_schema_is_synchronized() -> None:
    assert _loader()(ROOT / "config" / "schemas" / "validation", check=True) == []
