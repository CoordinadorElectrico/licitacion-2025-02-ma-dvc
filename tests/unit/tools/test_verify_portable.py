"""Pruebas de verificación estructural del ZIP portable."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.build.portable_common import (
    PortableConfig,
    deterministic_zip,
    load_portable_config,
    sha256_file,
    write_checksums,
    write_json,
)
from tools.build.verify_portable import (
    verify_external_checksum,
    verify_portable_archive,
    verify_portable_root,
)

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def _portable_fixture(tmp_path: Path) -> tuple[Path, PortableConfig]:
    config = load_portable_config(ROOT / "config/distribution/windows_portable.toml")
    root = tmp_path / "MA-DVC-0.4.10-windows-x64"
    root.mkdir()
    (root / "MA-DVC.exe").write_bytes(b"MZ-fixture")
    (root / "data").mkdir()
    (root / "data/runtime.bin").write_bytes(b"runtime")
    (root / "src").mkdir()
    (root / "pyproject.toml").write_text(
        '[project]\nname = "licitacion-2025-02-ma-dvc"\nversion = "0.4.10"\n',
        encoding="utf-8",
    )
    for relative in config.runtime.required_files:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    for name in ("README_OPERACION.txt", "NOTICE.md", "AUTHORS.md"):
        (root / name).write_text(f"{name}\n", encoding="utf-8")
    write_json(
        root / config.portable_marker,
        {"distribution_id": config.distribution_id},
    )
    write_json(
        root / "VERSION.json",
        {"version": "0.4.10", "flet_version": config.flet_version},
    )
    write_json(root / "PROVENANCE.json", {"dirty": False})
    write_json(root / "SIGNING.json", {"status": "NOT_CONFIGURED"})
    write_json(root / "ANTIVIRUS.json", {"status": "NOT_AVAILABLE"})
    write_json(root / "SBOM.spdx.json", {"spdxVersion": "SPDX-2.3"})
    write_checksums(root, root / "CHECKSUMS.sha256")
    return root, config


def test_verify_portable_root_and_archive(tmp_path: Path) -> None:
    root, config = _portable_fixture(tmp_path)

    root_report = verify_portable_root(root, config)
    archive = tmp_path / "portable.zip"
    deterministic_zip(root, archive, root.name)
    sidecar = Path(str(archive) + ".sha256.txt")
    sidecar.write_text(f"{sha256_file(archive)}  {archive.name}\n", encoding="utf-8")
    archive_report = verify_portable_archive(archive, config)

    assert root_report["status"] == "PASS"
    assert root_report["checksums_verified"] > 10
    assert archive_report["status"] == "PASS"
    assert archive_report["archive_members"] == root_report["files"]
    assert archive_report["external_checksum_verified"] is True
    assert verify_external_checksum(archive) == sha256_file(archive)


def test_verify_portable_rejects_modified_file(tmp_path: Path) -> None:
    root, config = _portable_fixture(tmp_path)
    (root / "NOTICE.md").write_text("alterado\n", encoding="utf-8")

    with pytest.raises(ValueError, match="SHA-256 no coincide"):
        verify_portable_root(root, config)


def test_external_checksum_rejects_wrong_digest_and_name(tmp_path: Path) -> None:
    archive = tmp_path / "portable.zip"
    archive.write_bytes(b"zip-fixture")
    sidecar = Path(str(archive) + ".sha256.txt")
    sidecar.write_text(f"{'0' * 64}  {archive.name}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="no coincide"):
        verify_external_checksum(archive)

    sidecar.write_text(f"{sha256_file(archive)}  other.zip\n", encoding="utf-8")
    with pytest.raises(ValueError, match="sidecar declara"):
        verify_external_checksum(archive)
