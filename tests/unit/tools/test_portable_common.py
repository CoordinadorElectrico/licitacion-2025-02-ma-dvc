"""Pruebas de las primitivas reproducibles de distribución portable."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from tools.build.portable_common import (
    deterministic_zip,
    load_portable_config,
    safe_relative,
    sha256_file,
    validate_forbidden_paths,
    write_checksums,
)

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def test_portable_config_is_complete_and_pinned() -> None:
    config = load_portable_config(ROOT / "config/distribution/windows_portable.toml")

    assert config.artifact_name == "MA-DVC"
    assert config.architecture == "x64"
    assert config.python_version == "3.12"
    assert config.flet_version == "0.86.5"
    assert config.flutter_version == "3.44.8"
    assert "templates/ma/MA_Licitacion2025_02_template.xlsx" in config.runtime.required_files
    assert "inputs/monthly" not in config.runtime.resource_directories


def test_safe_relative_rejects_escape_and_absolute_paths() -> None:
    assert safe_relative("config/contracts/example.toml").as_posix() == (
        "config/contracts/example.toml"
    )
    with pytest.raises(ValueError, match="insegura"):
        safe_relative("../escape")
    with pytest.raises(ValueError, match="insegura"):
        safe_relative("/absolute")


def test_checksums_and_zip_are_complete_and_deterministic(tmp_path: Path) -> None:
    source = tmp_path / "portable"
    source.mkdir()
    (source / "a.txt").write_text("áéíóú\n", encoding="utf-8")
    (source / "nested").mkdir()
    (source / "nested/b.bin").write_bytes(b"\x00\x01")
    checksums = source / "CHECKSUMS.sha256"

    records = write_checksums(source, checksums)
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    deterministic_zip(source, first, "product")
    deterministic_zip(source, second, "product")

    assert len(records) == 2
    assert sha256_file(first) == sha256_file(second)
    with zipfile.ZipFile(first) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {
            "product/CHECKSUMS.sha256",
            "product/a.txt",
            "product/nested/b.bin",
        }


def test_forbidden_paths_are_rejected(tmp_path: Path) -> None:
    config = load_portable_config(ROOT / "config/distribution/windows_portable.toml")
    root = tmp_path / "portable"
    (root / "inputs/monthly").mkdir(parents=True)
    (root / "inputs/monthly/raw.csv").write_text("x\n", encoding="utf-8")

    with pytest.raises(ValueError, match="rutas prohibidas"):
        validate_forbidden_paths(root, config)
