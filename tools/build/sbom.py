"""Genera un SBOM SPDX JSON reproducible desde ``uv.lock``."""

from __future__ import annotations

import argparse
import re
import tomllib
from pathlib import Path
from typing import Any

from .portable_common import project_metadata, sha256_file, utc_now, write_json

_NON_ID = re.compile(r"[^A-Za-z0-9.-]+")


def spdx_id(name: str) -> str:
    normalized = _NON_ID.sub("-", name).strip("-") or "package"
    return f"SPDXRef-Package-{normalized}"


def _checksums(package: dict[str, Any]) -> list[dict[str, str]]:
    values: set[str] = set()
    sdist = package.get("sdist")
    if isinstance(sdist, dict) and isinstance(sdist.get("hash"), str):
        values.add(str(sdist["hash"]))
    wheels = package.get("wheels")
    if isinstance(wheels, list):
        for wheel in wheels:
            if isinstance(wheel, dict) and isinstance(wheel.get("hash"), str):
                values.add(str(wheel["hash"]))
    return [
        {"algorithm": "SHA256", "checksumValue": value.removeprefix("sha256:")}
        for value in sorted(values)
        if value.startswith("sha256:")
    ]


def generate_sbom(repo_root: Path, destination: Path) -> dict[str, Any]:
    project_name, project_version = project_metadata(repo_root)
    lock_path = repo_root / "uv.lock"
    with lock_path.open("rb") as file:
        lock = tomllib.load(file)
    package_items = lock.get("package", [])
    if not isinstance(package_items, list):
        raise ValueError("uv.lock no contiene paquetes.")

    packages: list[dict[str, Any]] = []
    relationships: list[dict[str, str]] = []
    root_id = spdx_id(project_name)
    for item in package_items:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = str(item["name"])
        version = str(item.get("version", "NOASSERTION"))
        identifier = spdx_id(name)
        source = item.get("source")
        source_data = source if isinstance(source, dict) else {}
        package: dict[str, Any] = {
            "SPDXID": identifier,
            "name": name,
            "versionInfo": version,
            "downloadLocation": str(source_data.get("registry", "NOASSERTION")),
            "filesAnalyzed": False,
            "licenseConcluded": "NOASSERTION",
            "licenseDeclared": "NOASSERTION",
            "copyrightText": "NOASSERTION",
        }
        checksums = _checksums(item)
        if checksums:
            package["checksums"] = checksums
        packages.append(package)
        if identifier != root_id:
            relationships.append(
                {
                    "spdxElementId": root_id,
                    "relationshipType": "DEPENDS_ON",
                    "relatedSpdxElement": identifier,
                }
            )

    payload: dict[str, Any] = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"{project_name}-{project_version}",
        "documentNamespace": (
            f"https://github.com/CoordinadorElectrico/{project_name}/sbom/"
            f"{project_version}/{sha256_file(lock_path)}"
        ),
        "creationInfo": {
            "created": utc_now(),
            "creators": ["Tool: tools.build.sbom", "Organization: Coordinador Electrico Nacional"],
        },
        "documentDescribes": [root_id],
        "packages": sorted(packages, key=lambda item: str(item["name"])),
        "relationships": sorted(
            relationships,
            key=lambda item: (item["spdxElementId"], item["relatedSpdxElement"]),
        ),
    }
    write_json(destination, payload)
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    payload = generate_sbom(args.repo_root.resolve(), args.output.resolve())
    print(f"PASS SBOM SPDX · paquetes={len(payload['packages'])} · {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
