"""Invariantes estructurales de documentación y replicabilidad."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture
ROOT = Path(__file__).resolve().parents[2]


def test_obsolete_documents_and_legacy_tree_are_absent() -> None:
    obsolete = (
        "CONFIGURACION_CONTRACTUAL.md",
        "ESQUEMAS_ARTEFACTOS.md",
        "MOTOR_PRECIO_MA.md",
        "OPERACION_MENSUAL.md",
        "POLITICA_DATOS.md",
        "PRUEBAS_CI.md",
        "RENDIMIENTO.md",
    )

    for name in obsolete:
        assert not (ROOT / "docs" / name).exists()
    assert not (ROOT / "src" / "licitacion_2025_02" / "legacy").exists()


def test_run_snapshot_captures_release_documentation() -> None:
    source = (ROOT / "src" / "licitacion_2025_02" / "application" / "run_workspace.py").read_text(
        encoding="utf-8"
    )

    for fragment in (
        'self.project.repo_root / "README.md"',
        'self.project.repo_root / "CHANGELOG.md"',
        'self.project.repo_root / "NOTICE.md"',
        '(self.project.repo_root / "docs").rglob("*.md")',
    ):
        assert fragment in source


def test_source_archive_allows_governance_documentation() -> None:
    source = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "official_package.py"
    ).read_text(encoding="utf-8")

    for fragment in (
        '"README.md"',
        '"CHANGELOG.md"',
        '"CONTRIBUTING.md"',
        '"SECURITY.md"',
        '"NOTICE.md"',
        'relative.parts[0] == "docs"',
    ):
        assert fragment in source
