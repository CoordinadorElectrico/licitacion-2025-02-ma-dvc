"""Construye manifest y checksums de los assets finales de GitHub Release."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from licitacion_2025_02.infrastructure.hashing import sha256_file


def build_manifest(directory: Path, version: str) -> dict[str, object]:
    root = directory.expanduser().resolve()
    generated = {"CHECKSUMS.sha256", "RELEASE-MANIFEST.json"}
    files = sorted(path for path in root.iterdir() if path.is_file() and path.name not in generated)
    records = [
        {
            "name": path.name,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in files
    ]
    return {
        "schema_version": "1.0.0",
        "status": "PASS" if records else "FAIL",
        "version": version,
        "assets": records,
    }


def write_release_manifest(directory: Path, version: str) -> dict[str, object]:
    root = directory.expanduser().resolve()
    report = build_manifest(root, version)
    manifest = root / "RELEASE-MANIFEST.json"
    manifest.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    checksums = root / "CHECKSUMS.sha256"
    assets = report.get("assets")
    if not isinstance(assets, list):
        raise RuntimeError("Manifest de release inválido: assets no es una lista.")
    records = [record for record in assets if isinstance(record, dict)]
    if len(records) != len(assets):
        raise RuntimeError("Manifest de release inválido: existe un asset no estructurado.")
    lines = [f"{record['sha256']}  {record['name']}" for record in records]
    lines.append(f"{sha256_file(manifest)}  {manifest.name}")
    checksums.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manifest de assets v0.5.0")
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--version", default="0.5.0")
    args = parser.parse_args(argv)
    report = write_release_manifest(args.directory, args.version)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
