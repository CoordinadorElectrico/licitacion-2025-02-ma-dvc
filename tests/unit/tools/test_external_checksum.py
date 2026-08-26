"""Pruebas del sidecar externo para handoffs."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from tools.baseline.write_external_checksum import (
    check_external_checksum,
    write_external_checksum,
)

pytestmark = pytest.mark.unit


def test_external_checksum_is_written_beside_artifact(tmp_path: Path) -> None:
    artifact = tmp_path / "handoff.zip"
    with zipfile.ZipFile(artifact, "w") as archive:
        archive.writestr("README.txt", "ok\n")

    sidecar = write_external_checksum(artifact)

    assert sidecar == tmp_path / "handoff.zip.sha256.txt"
    assert check_external_checksum(artifact) == sidecar
    assert artifact.name in sidecar.read_text(encoding="utf-8")


def test_external_checksum_rejects_self_referential_zip(tmp_path: Path) -> None:
    artifact = tmp_path / "handoff.zip"
    with zipfile.ZipFile(artifact, "w") as archive:
        archive.writestr("_repo_context/context-zip.sha256.txt", "0" * 64)

    with pytest.raises(ValueError, match="autorreferencial"):
        write_external_checksum(artifact)
