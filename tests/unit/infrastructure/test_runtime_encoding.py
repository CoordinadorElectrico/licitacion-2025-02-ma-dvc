"""Pruebas del bootstrap UTF-8 y de la integridad textual."""

from __future__ import annotations

import os

import pytest

from licitacion_2025_02.domain.errors import RuntimeEncodingError
from licitacion_2025_02.infrastructure.runtime_encoding import (
    decode_utf8_strict,
    ensure_text_integrity,
    utf8_child_environment,
)


def test_child_environment_forces_utf8_without_losing_system_variables() -> None:
    environment = utf8_child_environment({"SystemRoot": "C:\\Windows", "CUSTOM": "á"})

    assert environment["PYTHONUTF8"] == "1"
    assert environment["PYTHONIOENCODING"] == "utf-8:strict"
    assert environment["SystemRoot"] == "C:\\Windows"
    assert environment["CUSTOM"] == "á"


def test_strict_decoder_preserves_accents_and_rejects_invalid_bytes() -> None:
    assert decode_utf8_strict("Charrúa · energía".encode(), source="fixture") == (
        "Charrúa · energía"
    )
    with pytest.raises(RuntimeEncodingError, match="RUNTIME_ENCODING_INVALID"):
        decode_utf8_strict(b"\xff", source="fixture")


def test_replacement_character_is_a_hard_failure() -> None:
    with pytest.raises(RuntimeEncodingError, match=r"U\+FFFD"):
        ensure_text_integrity("texto � inválido", source="fixture")


def test_runtime_policy_does_not_require_operator_environment() -> None:
    clean = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "PYTHONUTF8",
            "PYTHONIOENCODING",
        }
    }
    child = utf8_child_environment(clean)
    assert child["PYTHONUTF8"] == "1"
    assert child["PYTHONIOENCODING"] == "utf-8:strict"
