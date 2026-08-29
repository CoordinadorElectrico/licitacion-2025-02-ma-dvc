from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "licitacion_2025_02"


def test_flet_is_confined_to_presentation_gui() -> None:
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        relative = path.relative_to(SRC).as_posix()
        if relative.startswith("presentation/gui/"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and any(
                alias.name == "flet" or alias.name.startswith("flet.") for alias in node.names
            ):
                offenders.append(relative)
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and (node.module == "flet" or node.module.startswith("flet."))
            ):
                offenders.append(relative)
    assert offenders == []


def test_gui_does_not_spawn_cli_or_reimplement_formulas() -> None:
    text = "\n".join(
        path.read_text(encoding="utf-8") for path in (SRC / "presentation" / "gui").rglob("*.py")
    )
    assert "import subprocess" not in text
    assert "from subprocess" not in text
    assert "create_subprocess" not in text
    assert "ma-dvc " not in text
    assert "0.3 *" not in text
    assert "1.7 *" not in text
    assert "AppFacade" in text
