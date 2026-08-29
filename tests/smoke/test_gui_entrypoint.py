from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.presentation.gui.app import health_check, main


def test_gui_health_check_and_cli_check_mode() -> None:
    report = health_check(Path.cwd())
    assert report["status"] == "PASS"
    assert report["cli_preserved"] is True
    assert report["subprocess_to_cli"] is False
    assert main(["--check", "--root", str(Path.cwd())]) == 0
