"""Regresión del tema claro/oscuro sobre colores explícitos de Flet."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from licitacion_2025_02.presentation.gui.theme_runtime import apply_visual_mode

pytestmark = pytest.mark.gui


@dataclass
class FakeControl:
    bgcolor: str | None = None
    color: str | None = None
    controls: list[FakeControl] = field(default_factory=list)


def test_dark_mode_transforms_nested_light_tokens() -> None:
    child = FakeControl(bgcolor="#FFFFFF", color="#0F1F33")
    root = FakeControl(bgcolor="#F7F9FC", controls=[child])

    returned = apply_visual_mode(root, dark=True)

    assert returned is root
    assert root.bgcolor == "#0B1220"
    assert child.bgcolor == "#111827"
    assert child.color == "#F8FAFC"


def test_light_mode_preserves_original_tokens() -> None:
    root = FakeControl(bgcolor="#FFFFFF", color="#0F1F33")
    apply_visual_mode(root, dark=False)
    assert root.bgcolor == "#FFFFFF"
    assert root.color == "#0F1F33"
