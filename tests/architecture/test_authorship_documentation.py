"""Invariantes documentales de autoría y contribuciones asistidas."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture
ROOT = Path(__file__).resolve().parents[2]
GOVERNANCE = ROOT / "docs" / "GOBERNANZA.md"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
UAT = ROOT / "docs" / "UAT_Y_RELEASE.md"


def test_permanent_documentation_defines_human_authorship_policy() -> None:
    governance = GOVERNANCE.read_text(encoding="utf-8")
    contributing = CONTRIBUTING.read_text(encoding="utf-8")
    uat = UAT.read_text(encoding="utf-8")

    for fragment in (
        "arteaga.alvaro@outlook.com",
        "Co-authored-by",
        "contribución asistida por IA",
        "noreply@github.com",
    ):
        assert fragment in governance
    assert "check-local" in contributing
    assert "audit-outgoing" in contributing
    assert "audit-range" in uat
    assert "_ci/authorship-release.json" in uat
