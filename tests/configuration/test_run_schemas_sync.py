"""Sincronización de JSON Schema para corridas inmutables."""

from __future__ import annotations

import runpy
from pathlib import Path
from typing import Protocol, cast

import pytest

pytestmark = pytest.mark.configuration

ROOT = Path(__file__).resolve().parents[2]
GENERATOR_PATH = ROOT / "tools" / "schemas" / "generate_run_schemas.py"


class GenerateFunction(Protocol):
    """Firma pública mínima del generador de schemas de corridas."""

    def __call__(self, output_dir: Path, *, check: bool) -> list[str]: ...


def _load_generate_function() -> GenerateFunction:
    """Carga el script de tooling sin convertir ``tools`` en paquete runtime."""

    namespace = runpy.run_path(str(GENERATOR_PATH))
    generate = namespace.get("generate")

    if not callable(generate):
        raise RuntimeError(
            f"El generador no expone una función callable 'generate': {GENERATOR_PATH}"
        )

    return cast(GenerateFunction, generate)


def test_run_schemas_are_synchronized() -> None:
    generate = _load_generate_function()
    differences = generate(ROOT / "config" / "schemas" / "runs", check=True)

    assert differences == []
