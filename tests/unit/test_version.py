"""Pruebas unitarias de la resolución y presentación de versiones."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError

import pytest

import licitacion_2025_02._version as version_module
from licitacion_2025_02._version import display_version


@pytest.mark.unit
@pytest.mark.parametrize(
    ("package_version", "expected"),
    [
        ("0.4.0.dev0", "0.4.0-dev"),
        ("0.4.0.dev3", "0.4.0-dev.3"),
        ("0.4.0", "0.4.0"),
        ("0.4.9", "0.4.9"),
        ("0.4.10", "0.4.10"),
        ("0.5.0", "0.5.0"),
    ],
)
def test_display_version(package_version: str, expected: str) -> None:
    assert display_version(package_version) == expected


@pytest.mark.unit
def test_installed_version_uses_fallback_when_metadata_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_package_not_found(_distribution_name: str) -> str:
        raise PackageNotFoundError

    monkeypatch.setattr(version_module, "version", raise_package_not_found)

    assert version_module.installed_version() == "0.5.0rc1"
