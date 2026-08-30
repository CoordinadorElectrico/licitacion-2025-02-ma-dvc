"""Extrae y verifica el artifact ``Windows portable`` descargado desde GitHub Actions."""

from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .portable_common import load_portable_config, remove_tree, sha256_file, write_json
from .verify_portable import verify_external_checksum, verify_portable_archive


def _safe_members(archive: zipfile.ZipFile) -> tuple[str, ...]:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError("Artifact de GitHub contiene miembros duplicados.")
    for raw in names:
        path = PurePosixPath(raw)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError(f"Miembro inseguro en artifact de GitHub: {raw!r}.")
        mode = archive.getinfo(raw).external_attr >> 16
        if mode & 0o170000 == 0o120000:
            raise ValueError(f"Artifact de GitHub contiene symlink: {raw!r}.")
    return tuple(names)


def consume_ci_artifact(
    *,
    repo_root: Path,
    artifact_path: Path,
    output_dir: Path,
    replace: bool = False,
) -> dict[str, Any]:
    """Extrae el wrapper de Actions, valida el ZIP portable y conserva evidencia."""

    artifact = artifact_path.resolve()
    if not artifact.is_file():
        raise FileNotFoundError(artifact)
    target = output_dir.resolve()
    if target.exists():
        if not replace:
            raise FileExistsError(f"El destino ya existe: {target}. Use --replace.")
        remove_tree(target)
    extracted = target / "artifact"
    extracted.mkdir(parents=True)
    with zipfile.ZipFile(artifact) as archive:
        _safe_members(archive)
        archive.extractall(extracted)

    product_archives = tuple(extracted.rglob("MA-DVC-*-windows-x64.zip"))
    if len(product_archives) != 1:
        raise FileNotFoundError(
            "Se esperaba un único ZIP portable dentro del artifact; "
            f"encontrados={[str(path) for path in product_archives]}."
        )
    product = product_archives[0]
    sidecar = Path(str(product) + ".sha256.txt")
    verify_external_checksum(product, sidecar)
    config = load_portable_config(repo_root / "config/distribution/windows_portable.toml")
    verification = verify_portable_archive(product, config, sidecar_path=sidecar)

    delivery = target / "delivery"
    delivery.mkdir()
    product_copy = delivery / product.name
    sidecar_copy = delivery / sidecar.name
    shutil.copy2(product, product_copy)
    shutil.copy2(sidecar, sidecar_copy)
    evidence_source = extracted / "_dist" / "windows-portable" / "evidence"
    if evidence_source.is_dir():
        shutil.copytree(evidence_source, delivery / "evidence", dirs_exist_ok=True)

    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "status": "PASS",
        "github_artifact": str(artifact),
        "github_artifact_sha256": sha256_file(artifact),
        "portable_zip": str(product_copy),
        "portable_zip_sha256": sha256_file(product_copy),
        "sidecar": str(sidecar_copy),
        "verification": verification,
    }
    write_json(target / "consume-report.json", report)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--replace", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    report = consume_ci_artifact(
        repo_root=args.repo_root.resolve(),
        artifact_path=args.artifact.resolve(),
        output_dir=args.output_dir.resolve(),
        replace=args.replace,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
