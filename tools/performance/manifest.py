"""Inventario SHA-256 de entradas y evidencias de un benchmark."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
from pathlib import Path

from tools.performance.common import (
    JSONValue,
    atomic_write_json,
    load_json_object,
    sha256_file,
    utc_now_iso,
)


def _is_excluded(relative_path: str, patterns: tuple[str, ...]) -> bool:
    normalized = relative_path.replace("\\", "/")
    return any(fnmatch.fnmatch(normalized, pattern) for pattern in patterns)


def _content_digest(entries: list[JSONValue]) -> str:
    digest = hashlib.sha256()
    for entry in entries:
        if not isinstance(entry, dict):
            raise TypeError("Entrada de manifiesto inválida.")
        path = entry.get("path")
        size = entry.get("size_bytes")
        sha256 = entry.get("sha256")
        if (
            not isinstance(path, str)
            or not isinstance(size, int)
            or not isinstance(
                sha256,
                str,
            )
        ):
            raise TypeError("Entrada de manifiesto incompleta.")
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(size).encode("ascii"))
        digest.update(b"\0")
        digest.update(sha256.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def build_manifest(
    root: Path,
    *,
    excluded_patterns: tuple[str, ...] = (),
) -> dict[str, JSONValue]:
    """Construye un inventario estable, ordenado por ruta relativa."""

    resolved_root = root.expanduser().resolve()
    if not resolved_root.is_dir():
        raise NotADirectoryError(f"No existe el directorio a inventariar: {resolved_root}")

    files: list[JSONValue] = []
    total_bytes = 0
    for path in sorted(item for item in resolved_root.rglob("*") if item.is_file()):
        relative = path.relative_to(resolved_root).as_posix()
        if _is_excluded(relative, excluded_patterns):
            continue
        size = path.stat().st_size
        total_bytes += size
        files.append(
            {
                "path": relative,
                "size_bytes": size,
                "sha256": sha256_file(path),
            }
        )

    return {
        "schema_version": 1,
        "created_at_utc": utc_now_iso(),
        "root": str(resolved_root),
        "excluded_patterns": list(excluded_patterns),
        "file_count": len(files),
        "total_bytes": total_bytes,
        "content_digest_sha256": _content_digest(files),
        "files": files,
    }


def compare_manifests(
    left_path: Path,
    right_path: Path,
) -> dict[str, JSONValue]:
    """Compara dos inventarios ignorando ruta raíz y fecha de creación."""

    left = load_json_object(left_path)
    right = load_json_object(right_path)
    left_digest = left.get("content_digest_sha256")
    right_digest = right.get("content_digest_sha256")
    if not isinstance(left_digest, str) or not isinstance(right_digest, str):
        raise ValueError("Los manifiestos no contienen content_digest_sha256.")

    left_files = left.get("files")
    right_files = right.get("files")
    if not isinstance(left_files, list) or not isinstance(right_files, list):
        raise ValueError("Los manifiestos no contienen files.")

    status = "PASS" if left_digest == right_digest else "FAIL"
    return {
        "schema_version": 1,
        "created_at_utc": utc_now_iso(),
        "status": status,
        "left": {
            "path": str(left_path.resolve()),
            "root": left.get("root"),
            "file_count": left.get("file_count"),
            "total_bytes": left.get("total_bytes"),
            "content_digest_sha256": left_digest,
        },
        "right": {
            "path": str(right_path.resolve()),
            "root": right.get("root"),
            "file_count": right.get("file_count"),
            "total_bytes": right.get("total_bytes"),
            "content_digest_sha256": right_digest,
        },
        "same_files": left_files == right_files,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Crea o compara manifiestos SHA-256.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("create")
    create.add_argument("root", type=Path)
    create.add_argument("--output", type=Path, required=True)
    create.add_argument("--exclude", action="append", default=[])

    compare = subparsers.add_parser("compare")
    compare.add_argument("--left", type=Path, required=True)
    compare.add_argument("--right", type=Path, required=True)
    compare.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    arguments = build_parser().parse_args()
    output = arguments.output.expanduser().resolve()
    if arguments.command == "create":
        payload = build_manifest(
            arguments.root,
            excluded_patterns=tuple(str(item) for item in arguments.exclude),
        )
        atomic_write_json(output, payload)
        print(
            "Manifiesto creado: "
            f"{output} · archivos={payload['file_count']} · "
            f"digest={payload['content_digest_sha256']}"
        )
        return 0

    payload = compare_manifests(arguments.left, arguments.right)
    atomic_write_json(output, payload)
    print(f"{payload['status']}: comparación de insumos · {output}")
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
