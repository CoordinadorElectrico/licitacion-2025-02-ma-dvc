"""Pruebas del content store SHA-256."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.infrastructure.content_store import ContentAddressedStore


def test_content_store_deduplicates_and_materializes(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    source.write_text("a;b\n1;2\n", encoding="utf-8", newline="\n")
    store = ContentAddressedStore(tmp_path / "objects")

    first = store.ingest(source)
    second = store.ingest(source)

    assert first.created is True
    assert second.created is False
    assert first.path == second.path
    assert first.sha256 == second.sha256

    destination = tmp_path / "run" / "inputs" / "input.csv"
    method = store.materialize(first, destination)

    assert method in {"hardlink", "copy"}
    assert destination.read_bytes() == source.read_bytes()


def test_content_store_detects_tampered_object(tmp_path: Path) -> None:
    source = tmp_path / "input.txt"
    source.write_text("original\n", encoding="utf-8", newline="\n")
    store = ContentAddressedStore(tmp_path / "objects")
    stored = store.ingest(source)

    # El content store protege deliberadamente sus objetos como solo lectura.
    # Para probar la detección de corrupción debemos simular un actor externo
    # que primero elude esa protección y luego altera los bytes del objeto.
    stored.path.chmod(stat.S_IREAD | stat.S_IWRITE)
    stored.path.write_text("tampered\n", encoding="utf-8", newline="\n")

    with pytest.raises(DataContractError, match="inconsistente"):
        store.ingest(source)
