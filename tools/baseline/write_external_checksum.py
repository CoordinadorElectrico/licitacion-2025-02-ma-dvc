"""Escribe o verifica un sidecar SHA-256 externo para un artefacto de handoff."""

from __future__ import annotations

import argparse
import os
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from licitacion_2025_02.infrastructure.hashing import sha256_file


def default_sidecar_path(artifact: Path) -> Path:
    """Devuelve un sidecar hermano, creado después del artefacto."""

    return artifact.with_name(f"{artifact.name}.sha256.txt")


def assert_no_internal_handoff_sidecar(artifact: Path) -> None:
    """Impide empaquetar dentro del ZIP el checksum del propio handoff."""

    if artifact.suffix.casefold() != ".zip":
        return
    expected_name = default_sidecar_path(artifact).name.casefold()
    with zipfile.ZipFile(artifact) as archive:
        offenders = [
            name
            for name in archive.namelist()
            if not name.endswith("/")
            and (
                PurePosixPath(name).name.casefold() == expected_name
                or "context-zip.sha256" in PurePosixPath(name).name.casefold()
            )
        ]
    if offenders:
        raise ValueError(
            "El ZIP contiene sidecars de handoff internos y su checksum sería "
            f"autorreferencial: {sorted(offenders)}. Regénere el ZIP sin esos miembros."
        )


def _expected_text(artifact: Path) -> str:
    return f"{sha256_file(artifact)}  {artifact.name}\n"


def write_external_checksum(artifact: Path, sidecar: Path | None = None) -> Path:
    """Escribe atómicamente el checksum junto al artefacto, nunca dentro de él."""

    source = artifact.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"No existe el artefacto: {source}.")
    assert_no_internal_handoff_sidecar(source)
    destination = (sidecar or default_sidecar_path(source)).resolve()
    if destination == source:
        raise ValueError("El sidecar no puede sobrescribir el artefacto.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(_expected_text(source))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def check_external_checksum(artifact: Path, sidecar: Path | None = None) -> Path:
    """Verifica que el sidecar externo corresponde exactamente al artefacto."""

    source = artifact.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"No existe el artefacto: {source}.")
    assert_no_internal_handoff_sidecar(source)
    target = (sidecar or default_sidecar_path(source)).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"No existe el sidecar externo: {target}.")
    if target.read_text(encoding="utf-8") != _expected_text(source):
        raise ValueError(f"Checksum externo inválido: {target}.")
    return target


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Escribe o verifica un checksum SHA-256 externo para un handoff."
    )
    parser.add_argument("mode", choices=("write", "check"))
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--output", type=Path)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.mode == "write":
        result = write_external_checksum(args.artifact, args.output)
        print(f"Sidecar externo generado: {result}")
    else:
        result = check_external_checksum(args.artifact, args.output)
        print(f"PASS checksum externo: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
