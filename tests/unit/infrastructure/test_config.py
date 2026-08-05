"""Pruebas de configuración JSON/TOML y escritura atómica."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import (
    ConfigurationFileNotFoundError,
    ConfigurationFormatError,
)
from licitacion_2025_02.infrastructure.config import (
    get_mapping,
    load_calendar_config,
    load_json_object,
    load_toml_object,
    write_json_atomic,
)


def test_json_and_toml_loading(tmp_path: Path) -> None:
    json_path = tmp_path / "config.json"
    json_path.write_text('{"section": {"value": 1}}', encoding="utf-8")
    assert load_json_object(json_path)["section"] == {"value": 1}
    assert get_mapping(load_json_object(json_path), "section", required=True)["value"] == 1

    toml_path = tmp_path / "config.toml"
    toml_path.write_text("[section]\nvalue = 2\n", encoding="utf-8")
    assert load_toml_object(toml_path)["section"]["value"] == 2


def test_json_errors_are_contextual(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationFileNotFoundError):
        load_json_object(tmp_path / "missing.json")

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigurationFormatError, match="línea"):
        load_json_object(invalid)

    wrong_root = tmp_path / "list.json"
    wrong_root.write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigurationFormatError, match="objeto"):
        load_json_object(wrong_root)


def test_write_json_atomic_and_calendar_loader(tmp_path: Path) -> None:
    output = tmp_path / "nested" / "result.json"
    write_json_atomic(output, {"área": "mercados", "value": 1})
    assert json.loads(output.read_text(encoding="utf-8"))["área"] == "mercados"

    root = tmp_path / "project"
    assert load_calendar_config(root) == (None, {})
    config_path = root / "config" / "calendario_operacional.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text('{"expected_month_profiles": {}}', encoding="utf-8")
    loaded_path, data = load_calendar_config(root)
    assert loaded_path == config_path.resolve()
    assert data == {"expected_month_profiles": {}}


def test_get_mapping_rejects_scalar_section() -> None:
    with pytest.raises(ConfigurationFormatError):
        get_mapping({"section": 1}, "section")
