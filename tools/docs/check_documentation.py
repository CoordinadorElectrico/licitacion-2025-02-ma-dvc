"""Valida estructura, enlaces y límites de la documentación permanente."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

REQUIRED_FILES = (
    Path("README.md"),
    Path("AUTHORS.md"),
    Path("CHANGELOG.md"),
    Path("SECURITY.md"),
    Path("CONTRIBUTING.md"),
    Path("NOTICE.md"),
    Path(".github/CODEOWNERS"),
    Path(".github/PULL_REQUEST_TEMPLATE.md"),
    Path("docs/GUIA_OPERADOR.md"),
    Path("docs/INICIO_RAPIDO.md"),
    Path("docs/GUI_UX.md"),
    Path("docs/ESPECIFICACION_METODOLOGICA.md"),
    Path("docs/CONTRATO_DATOS.md"),
    Path("docs/ARQUITECTURA.md"),
    Path("docs/VALIDACIONES_Y_CONTROLES.md"),
    Path("docs/REPLICABILIDAD_EXTERNA.md"),
    Path("docs/PUBLICACION_RESULTADOS.md"),
    Path("docs/GOBERNANZA.md"),
    Path("docs/UAT_Y_RELEASE.md"),
    Path("docs/ROADMAP_V0.4.0.md"),
    Path("docs/adr/README.md"),
)
OBSOLETE_FILES = (
    Path("docs/CONFIGURACION_CONTRACTUAL.md"),
    Path("docs/ESQUEMAS_ARTEFACTOS.md"),
    Path("docs/MOTOR_PRECIO_MA.md"),
    Path("docs/OPERACION_MENSUAL.md"),
    Path("docs/POLITICA_DATOS.md"),
    Path("docs/PRUEBAS_CI.md"),
    Path("docs/RENDIMIENTO.md"),
)
ROOT_GOVERNANCE_FILES = (
    "CHANGELOG.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "NOTICE.md",
)
LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
HTML_H1_RE = re.compile(r"^\s*<h1(?:\s+[^>]*)?>.*</h1>\s*$", re.IGNORECASE)
NUMBERED_PHASE_RE = re.compile(r"\b[Ff]ase\s+\d+\b")
FORBIDDEN_PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME)\b")
PERSONAL_PATH_RE = re.compile(r"(?i)(?:[A-Z]:\\Users\\|/home/[^/]+/)")
MAX_README_LINES = 220
MAX_DOCUMENTATION_LINES = 4500


@dataclass(frozen=True, slots=True)
class DocumentationFinding:
    path: str
    message: str


def markdown_files(repo: Path) -> tuple[Path, ...]:
    """Devuelve documentos permanentes sujetos a gobernanza."""

    root_files = tuple(repo / name for name in (*ROOT_GOVERNANCE_FILES, "README.md", "AUTHORS.md"))
    docs_files = tuple(sorted((repo / "docs").rglob("*.md")))
    reference_readme = repo / "inputs" / "reference" / "README.md"
    optional_files = (reference_readme,) if reference_readme.is_file() else ()
    return (*root_files, *docs_files, *optional_files)


def local_link_target(source: Path, raw_target: str) -> Path | None:
    """Resuelve un enlace Markdown local; ignora URL y anchors puros."""

    target = raw_target.strip().split(maxsplit=1)[0].strip("<>")
    if not target or target.startswith(("#", "http://", "https://", "mailto:")):
        return None
    without_fragment = unquote(target.split("#", 1)[0].split("?", 1)[0])
    if not without_fragment:
        return None
    return (source.parent / without_fragment).resolve()


def _add(findings: list[DocumentationFinding], path: Path | str, message: str) -> None:
    findings.append(DocumentationFinding(Path(path).as_posix(), message))


def _check_document(repo: Path, path: Path, findings: list[DocumentationFinding]) -> int:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    relative = path.relative_to(repo)
    h1_count = sum(1 for line in lines if line.startswith("# ") or HTML_H1_RE.match(line))
    if h1_count != 1:
        _add(findings, relative, f"se esperaba exactamente un H1; observado={h1_count}")
    if FORBIDDEN_PLACEHOLDER_RE.search(text):
        _add(findings, relative, "contiene TODO/TBD/FIXME")
    if relative not in {
        Path("CHANGELOG.md"),
        Path("docs/ROADMAP_V0.4.0.md"),
    } and NUMBERED_PHASE_RE.search(text):
        _add(findings, relative, "contiene referencia a fase intermedia")
    if PERSONAL_PATH_RE.search(text):
        _add(findings, relative, "contiene ruta personal")
    for match in LINK_RE.finditer(text):
        target = local_link_target(path, match.group(1))
        if target is not None and not target.exists():
            _add(findings, relative, f"enlace relativo inexistente: {match.group(1)}")
    return len(lines)


def check_documentation(repo: Path) -> list[DocumentationFinding]:
    """Retorna todos los hallazgos del contrato documental."""

    root = repo.resolve()
    findings: list[DocumentationFinding] = []
    for relative in REQUIRED_FILES:
        if not (root / relative).is_file():
            _add(findings, relative, "documento requerido faltante")
    for relative in OBSOLETE_FILES:
        if (root / relative).exists():
            _add(findings, relative, "documento consolidado aún presente")

    files = markdown_files(root)
    total_lines = sum(_check_document(root, path, findings) for path in files)
    readme_lines = len((root / "README.md").read_text(encoding="utf-8").splitlines())
    if readme_lines > MAX_README_LINES:
        _add(findings, "README.md", f"excede {MAX_README_LINES} líneas: {readme_lines}")
    if total_lines > MAX_DOCUMENTATION_LINES:
        _add(findings, "docs/", f"excede presupuesto {MAX_DOCUMENTATION_LINES}: {total_lines}")

    adr_dir = root / "docs" / "adr"
    adr_index = (adr_dir / "README.md").read_text(encoding="utf-8")
    for adr in sorted(adr_dir.glob("[0-9][0-9][0-9][0-9]-*.md")):
        if f"({adr.name})" not in adr_index:
            _add(findings, "docs/adr/README.md", f"falta enlace a {adr.name}")

    manifest_path = root / "MANIFEST.in"
    if not manifest_path.is_file():
        _add(findings, "MANIFEST.in", "archivo de distribución faltante")
    else:
        manifest = manifest_path.read_text(encoding="utf-8")
        for name in ROOT_GOVERNANCE_FILES:
            if f"include {name}" not in manifest:
                _add(findings, "MANIFEST.in", f"falta include {name}")

    codeowners_path = root / ".github" / "CODEOWNERS"
    if codeowners_path.is_file():
        codeowners = codeowners_path.read_text(encoding="utf-8")
        for pattern in ("/docs/", "/README.md", "/SECURITY.md", "/NOTICE.md"):
            if pattern not in codeowners:
                _add(findings, ".github/CODEOWNERS", f"falta patrón {pattern}")
    return findings


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    findings = check_documentation(repo)
    if findings:
        for finding in findings:
            print(f"[FAIL] {finding.path}: {finding.message}")
        print(f"Documentación FAIL · hallazgos={len(findings)}")
        return 1
    files = markdown_files(repo)
    total_lines = sum(len(path.read_text(encoding="utf-8").splitlines()) for path in files)
    readme_lines = len((repo / "README.md").read_text(encoding="utf-8").splitlines())
    print(
        "[PASS] documentación gobernada: "
        f"archivos={len(files)}, líneas={total_lines}, README={readme_lines}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
