"""Pruebas de captura y manifest de release."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

from tools.release.build_manifest import write_release_manifest
from tools.release.prepare_screenshot import prepare


def _png(width: int, height: int) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data
    ihdr += struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    return signature + ihdr + iend


@pytest.mark.unit
def test_prepare_screenshot_validates_dimensions(tmp_path: Path) -> None:
    source = tmp_path / "capture.png"
    source.write_bytes(_png(1600, 900))
    destination = tmp_path / "docs/assets/gui.png"
    report = prepare(source, destination)
    assert report["status"] == "PASS"
    assert destination.is_file()


@pytest.mark.unit
def test_release_manifest_writes_checksums(tmp_path: Path) -> None:
    (tmp_path / "asset.zip").write_bytes(b"zip")
    report = write_release_manifest(tmp_path, "0.5.0")
    repeated = write_release_manifest(tmp_path, "0.5.0")
    assert report == repeated
    assert report["status"] == "PASS"
    assets = report["assets"]
    assert isinstance(assets, list)
    assert len(assets) == 1
    asset = assets[0]
    assert isinstance(asset, dict)
    assert asset["name"] == "asset.zip"
    assert (tmp_path / "RELEASE-MANIFEST.json").is_file()
    assert "asset.zip" in (tmp_path / "CHECKSUMS.sha256").read_text(encoding="utf-8")
