"""Pruebas de seguridad y determinismo del paquete oficial."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.infrastructure.package_io import (
    assert_external_safe,
    combined_content_hash,
)


def test_external_safety_rejects_personal_paths_and_legacy(tmp_path: Path) -> None:
    metadata = tmp_path / "metadata"
    metadata.mkdir()
    (metadata / "identity.json").write_text(
        '{"path":"C:/Users/operator/report.csv"}\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="ruta local"):
        assert_external_safe(tmp_path)

    (metadata / "identity.json").unlink()
    legacy = tmp_path / "software" / "legacy"
    legacy.mkdir(parents=True)
    (legacy / "old.py").write_text("pass\n", encoding="utf-8")
    with pytest.raises(ValueError, match="segmento prohibido"):
        assert_external_safe(tmp_path)


def test_content_set_hash_is_order_independent() -> None:
    records = (
        ("b.csv", "b" * 64, 2),
        ("a.csv", "a" * 64, 1),
    )
    assert combined_content_hash(records) == combined_content_hash(reversed(records))
