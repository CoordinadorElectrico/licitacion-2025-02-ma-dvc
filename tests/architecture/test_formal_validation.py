"""Guardas arquitectónicas del framework formal de controles."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_productive_validation_does_not_depend_on_legacy_comparison() -> None:
    source = (
        (ROOT / "src" / "licitacion_2025_02" / "application" / "formal_validation.py")
        .read_text(encoding="utf-8")
        .lower()
    )

    assert "comparar_metodologias" not in source
    assert "legacy/" not in source
    assert "v0.3" not in source
