"""Gobernanza del template MA para cambios visuales y limpieza no funcional."""

import hashlib
import json
from pathlib import Path

from tools.release.template_presentation import (
    APPROVAL,
    PRESENTATION_ONLY,
    PRESENTATION_PLUS_UNUSED_CLEANUP,
    REFERENCE,
    TEMPLATE,
    semantic_sha256,
    validate_cleanup_approval,
)

ROOT = Path(__file__).resolve().parents[2]


def test_template_semantics_and_approved_bytes() -> None:
    frozen = json.loads((ROOT / REFERENCE).read_text(encoding="utf-8"))
    approved = json.loads((ROOT / APPROVAL).read_text(encoding="utf-8"))

    assert approved["reason"].strip()
    assert approved["baseline_sha256"] == frozen["binary_sha256"]
    assert approved["current_sha256"] == hashlib.sha256((ROOT / TEMPLATE).read_bytes()).hexdigest()

    if approved["scope"] == PRESENTATION_ONLY:
        assert (
            semantic_sha256(ROOT / TEMPLATE)
            == frozen["semantic_sha256"]
            == approved["semantic_sha256"]
        )
        return

    assert approved["scope"] == PRESENTATION_PLUS_UNUSED_CLEANUP
    report = validate_cleanup_approval(ROOT, approved, frozen)
    assert report["status"] == "PASS"
    assert report["removed_cells_count"] > 0
    assert all(report["safety_checks"].values())
