"""Pruebas de huellas SHA-256."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.infrastructure.hashing import (
    fingerprint_file,
    sha256_bytes,
    sha256_file,
    sha256_text,
)


def test_hashes_are_deterministic(tmp_path: Path) -> None:
    assert sha256_bytes(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert sha256_text("abc") == sha256_bytes(b"abc")
    path = tmp_path / "file.txt"
    path.write_text("abc", encoding="utf-8")
    assert sha256_file(path) == sha256_bytes(b"abc")
    fingerprint = fingerprint_file(path, relative_to=tmp_path)
    assert fingerprint.path == "file.txt"
    assert fingerprint.size_bytes == 3
    assert fingerprint.to_dict()["sha256"] == sha256_bytes(b"abc")
