"""Pruebas del consumidor de artifacts de GitHub Actions."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from tools.build.consume_ci_artifact import consume_ci_artifact
from tools.build.portable_common import (
    deterministic_zip,
    load_portable_config,
    sha256_file,
    write_checksums,
    write_json,
)

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def _wrapper_fixture(tmp_path: Path) -> Path:
    config = load_portable_config(ROOT / "config/distribution/windows_portable.toml")
    product_root = tmp_path / "product" / "MA-DVC-0.4.10-windows-x64"
    product_root.mkdir(parents=True)
    (product_root / "MA-DVC.exe").write_bytes(b"MZ")
    (product_root / "data").mkdir()
    (product_root / "data/runtime.bin").write_bytes(b"runtime")
    (product_root / "src").mkdir()
    (product_root / "pyproject.toml").write_text(
        '[project]\nname="licitacion-2025-02-ma-dvc"\nversion="0.4.10"\n',
        encoding="utf-8",
    )
    for relative in config.runtime.required_files:
        path = product_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    for name in ("README_OPERACION.txt", "NOTICE.md", "AUTHORS.md"):
        (product_root / name).write_text(name, encoding="utf-8")
    write_json(product_root / config.portable_marker, {"distribution_id": config.distribution_id})
    write_json(product_root / "VERSION.json", {"version": "0.4.10", "flet_version": "0.86.5"})
    write_json(product_root / "PROVENANCE.json", {"dirty": False})
    write_json(product_root / "SIGNING.json", {"status": "NOT_CONFIGURED"})
    write_json(product_root / "ANTIVIRUS.json", {"status": "NOT_AVAILABLE"})
    write_json(product_root / "SBOM.spdx.json", {"spdxVersion": "SPDX-2.3"})
    write_checksums(product_root, product_root / "CHECKSUMS.sha256")

    action = tmp_path / "action"
    product_dir = action / "_dist/windows-portable"
    product_dir.mkdir(parents=True)
    product_zip = product_dir / f"{product_root.name}.zip"
    deterministic_zip(product_root, product_zip, product_root.name)
    Path(str(product_zip) + ".sha256.txt").write_text(
        f"{sha256_file(product_zip)}  {product_zip.name}\n", encoding="utf-8"
    )
    (product_dir / "evidence").mkdir()
    (product_dir / "evidence/build.json").write_text("{}\n", encoding="utf-8")

    wrapper = tmp_path / "github-artifact.zip"
    with zipfile.ZipFile(wrapper, "w") as archive:
        for path in sorted(action.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(action).as_posix())
    return wrapper


def test_consume_ci_artifact_verifies_and_copies_delivery(tmp_path: Path) -> None:
    wrapper = _wrapper_fixture(tmp_path)
    output = tmp_path / "consumed"

    report = consume_ci_artifact(
        repo_root=ROOT,
        artifact_path=wrapper,
        output_dir=output,
    )

    assert report["status"] == "PASS"
    assert Path(report["portable_zip"]).is_file()
    assert Path(report["sidecar"]).is_file()
    assert (output / "delivery/evidence/build.json").is_file()
    assert (output / "consume-report.json").is_file()
