"""Verifica estructura, integridad y políticas de una distribución Windows portable."""

from __future__ import annotations

import argparse
import json
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .portable_common import (
    PortableConfig,
    iter_files,
    load_portable_config,
    project_metadata,
    sha256_file,
    validate_forbidden_paths,
    write_json,
)

_REQUIRED_METADATA = (
    "CHECKSUMS.sha256",
    "PROVENANCE.json",
    "SBOM.spdx.json",
    "VERSION.json",
    "SIGNING.json",
    "ANTIVIRUS.json",
    "README_OPERACION.txt",
    "NOTICE.md",
    "AUTHORS.md",
)


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} no contiene un objeto JSON.")
    return payload


def _verify_checksums(root: Path) -> int:
    checksum_file = root / "CHECKSUMS.sha256"
    lines = checksum_file.read_text(encoding="utf-8").splitlines()
    verified = 0
    for line in lines:
        if not line.strip():
            continue
        digest, separator, relative = line.partition("  ")
        if not separator or len(digest) != 64:
            raise ValueError(f"Línea CHECKSUMS inválida: {line!r}.")
        path = root / PurePosixPath(relative)
        if not path.is_file():
            raise FileNotFoundError(f"Archivo declarado en CHECKSUMS no existe: {relative}.")
        observed = sha256_file(path)
        if observed != digest:
            raise ValueError(f"SHA-256 no coincide para {relative}: {observed} != {digest}.")
        verified += 1
    expected = {path.relative_to(root).as_posix() for path in iter_files(root)} - {
        "CHECKSUMS.sha256"
    }
    declared = {
        line.partition("  ")[2] for line in lines if line.strip() and line.partition("  ")[1]
    }
    if declared != expected:
        raise ValueError(
            "CHECKSUMS no cubre exactamente la distribución: "
            f"faltan={sorted(expected - declared)}, sobran={sorted(declared - expected)}"
        )
    return verified


def verify_portable_root(
    root: Path,
    config: PortableConfig,
    *,
    require_signed: bool = False,
    require_antivirus: bool = False,
) -> dict[str, Any]:
    portable_root = root.resolve()
    if not portable_root.is_dir():
        raise NotADirectoryError(portable_root)
    validate_forbidden_paths(portable_root, config)

    executable = portable_root / f"{config.artifact_name}.exe"
    missing = [name for name in _REQUIRED_METADATA if not (portable_root / name).is_file()]
    missing.extend(
        relative
        for relative in config.runtime.required_files
        if not (portable_root / relative).is_file()
    )
    if not executable.is_file():
        missing.append(executable.name)
    if not (portable_root / "data").is_dir():
        missing.append("data/")
    if missing:
        raise FileNotFoundError(f"Distribución portable incompleta: {sorted(missing)}")

    marker = _load_json(portable_root / config.portable_marker)
    version = _load_json(portable_root / "VERSION.json")
    provenance = _load_json(portable_root / "PROVENANCE.json")
    signing = _load_json(portable_root / "SIGNING.json")
    antivirus = _load_json(portable_root / "ANTIVIRUS.json")
    sbom = _load_json(portable_root / "SBOM.spdx.json")

    if marker.get("distribution_id") != config.distribution_id:
        raise ValueError("El marcador portable no corresponde a la política configurada.")
    if version.get("flet_version") != config.flet_version:
        raise ValueError("VERSION.json no conserva la versión Flet fijada.")
    if provenance.get("dirty") is not False:
        raise ValueError("La distribución no puede declararse desde un working tree sucio.")
    if sbom.get("spdxVersion") != "SPDX-2.3":
        raise ValueError("SBOM.spdx.json no cumple SPDX 2.3.")
    if require_signed and signing.get("status") != "SIGNED":
        raise ValueError("La política solicitó una distribución firmada.")
    if require_antivirus and antivirus.get("status") != "PASS":
        raise ValueError("La política solicitó evidencia antivirus PASS.")

    _, expected_version = project_metadata(portable_root)
    if version.get("version") != expected_version:
        raise ValueError(
            f"Versión portable inconsistente: {version.get('version')} != {expected_version}."
        )
    verified = _verify_checksums(portable_root)
    return {
        "schema_version": "1.0.0",
        "status": "PASS",
        "portable_root": str(portable_root),
        "artifact": executable.name,
        "version": expected_version,
        "files": len(iter_files(portable_root)),
        "checksums_verified": verified,
        "signed": signing.get("status") == "SIGNED",
        "antivirus": antivirus.get("status"),
    }


def _safe_members(archive: zipfile.ZipFile) -> tuple[str, ...]:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError("ZIP contiene miembros duplicados.")
    roots: set[str] = set()
    for raw in names:
        path = PurePosixPath(raw)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError(f"Miembro ZIP inseguro: {raw!r}.")
        roots.add(path.parts[0])
        info = archive.getinfo(raw)
        mode = info.external_attr >> 16
        if mode & 0o170000 == 0o120000:
            raise ValueError(f"ZIP contiene symlink: {raw!r}.")
    if len(roots) != 1:
        raise ValueError(f"ZIP debe contener una única raíz; observadas={sorted(roots)}.")
    return tuple(names)


def verify_external_checksum(archive_path: Path, sidecar_path: Path | None = None) -> str:
    """Verifica el sidecar SHA-256 externo asociado al ZIP portable."""

    archive_file = archive_path.resolve()
    sidecar = (sidecar_path or Path(str(archive_file) + ".sha256.txt")).resolve()
    if not sidecar.is_file():
        raise FileNotFoundError(f"Sidecar SHA-256 externo no encontrado: {sidecar}.")
    fields = sidecar.read_text(encoding="utf-8").strip().split(maxsplit=1)
    if len(fields) != 2 or len(fields[0]) != 64:
        raise ValueError(f"Sidecar SHA-256 inválido: {sidecar}.")
    expected, declared_name = fields
    if Path(declared_name.strip()).name != archive_file.name:
        raise ValueError(f"El sidecar declara {declared_name!r}, no {archive_file.name!r}.")
    observed = sha256_file(archive_file)
    if observed != expected:
        raise ValueError(f"SHA-256 externo no coincide: {observed} != {expected}.")
    return observed


def verify_portable_archive(
    archive_path: Path,
    config: PortableConfig,
    *,
    require_signed: bool = False,
    require_antivirus: bool = False,
    sidecar_path: Path | None = None,
) -> dict[str, Any]:
    archive_file = archive_path.resolve()
    sidecar = sidecar_path or Path(str(archive_file) + ".sha256.txt")
    external_sha = verify_external_checksum(archive_file, sidecar) if sidecar.is_file() else None
    with zipfile.ZipFile(archive_file) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"ZIP corrupto en miembro {bad}.")
        names = _safe_members(archive)
        root_name = PurePosixPath(names[0]).parts[0]
        with tempfile.TemporaryDirectory(prefix="ma-dvc-verify-") as temporary:
            destination = Path(temporary)
            archive.extractall(destination)
            report = verify_portable_root(
                destination / root_name,
                config,
                require_signed=require_signed,
                require_antivirus=require_antivirus,
            )
    return {
        **report,
        "archive": str(archive_file),
        "archive_sha256": sha256_file(archive_file),
        "external_checksum_verified": external_sha is not None,
        "archive_members": len(names),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path)
    source.add_argument("--portable-root", type=Path)
    parser.add_argument("--require-signed", action="store_true")
    parser.add_argument("--require-antivirus", action="store_true")
    parser.add_argument("--sidecar", type=Path)
    parser.add_argument("--report", type=Path)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    repo_root = args.repo_root.resolve()
    config = load_portable_config(repo_root / "config/distribution/windows_portable.toml")
    if args.archive is not None:
        report = verify_portable_archive(
            args.archive,
            config,
            require_signed=args.require_signed,
            require_antivirus=args.require_antivirus,
            sidecar_path=args.sidecar,
        )
    else:
        portable_root = args.portable_root
        if portable_root is None:
            raise RuntimeError("Argparse no entrego --portable-root.")
        report = verify_portable_root(
            portable_root,
            config,
            require_signed=args.require_signed,
            require_antivirus=args.require_antivirus,
        )
    if args.report is not None:
        write_json(args.report.resolve(), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
