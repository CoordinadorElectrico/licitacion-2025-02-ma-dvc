"""Pruebas del gate de documentación y gobernanza."""

from __future__ import annotations

from pathlib import Path

from tools.docs.check_documentation import check_documentation


def _minimal_repository(tmp_path: Path) -> Path:
    required = (
        "README.md",
        "CHANGELOG.md",
        "SECURITY.md",
        "CONTRIBUTING.md",
        "NOTICE.md",
        "AUTHORS.md",
        ".github/CODEOWNERS",
        ".github/PULL_REQUEST_TEMPLATE.md",
        "docs/GUIA_OPERADOR.md",
        "docs/INICIO_RAPIDO.md",
        "docs/ESPECIFICACION_METODOLOGICA.md",
        "docs/CONTRATO_DATOS.md",
        "docs/ARQUITECTURA.md",
        "docs/VALIDACIONES_Y_CONTROLES.md",
        "docs/REPLICABILIDAD_EXTERNA.md",
        "docs/PUBLICACION_RESULTADOS.md",
        "docs/GOBERNANZA.md",
        "docs/UAT_Y_RELEASE.md",
        "docs/ROADMAP_V0.4.0.md",
        "docs/adr/README.md",
    )
    for name in required:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {path.stem}\n", encoding="utf-8")
    return tmp_path


def test_current_repository_documentation_is_consistent() -> None:
    root = Path(__file__).resolve().parents[3]
    assert check_documentation(root) == []


def test_checker_reports_broken_relative_link(tmp_path: Path) -> None:
    root = _minimal_repository(tmp_path)
    (root / "README.md").write_text("# Inicio\n\n[roto](docs/no-existe.md)\n", encoding="utf-8")

    findings = check_documentation(root)

    assert any("enlace relativo inexistente" in finding.message for finding in findings)


def test_checker_rejects_removed_documents_and_phase_debris(tmp_path: Path) -> None:
    root = _minimal_repository(tmp_path)
    obsolete = root / "docs" / "OPERACION_MENSUAL.md"
    obsolete.write_text("# obsoleto\n", encoding="utf-8")
    (root / "README.md").write_text("# Inicio\n\nFase 8 pendiente.\n", encoding="utf-8")

    findings = check_documentation(root)

    assert any("documento consolidado" in finding.message for finding in findings)
    assert any("fase intermedia" in finding.message for finding in findings)
