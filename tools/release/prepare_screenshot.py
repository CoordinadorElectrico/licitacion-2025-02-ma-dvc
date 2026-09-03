"""Valida y copia la captura real de la GUI usada por el README."""

from __future__ import annotations

import argparse
import shutil
import struct
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_dimensions(path: Path) -> tuple[int, int]:
    payload = path.read_bytes()
    if len(payload) < 24 or payload[:8] != PNG_SIGNATURE or payload[12:16] != b"IHDR":
        raise ValueError(f"La captura no es un PNG válido: {path}")
    return struct.unpack(">II", payload[16:24])


def prepare(source: Path, destination: Path) -> dict[str, object]:
    origin = source.expanduser().resolve()
    target = destination.expanduser().resolve()
    if not origin.is_file():
        raise FileNotFoundError(origin)
    width, height = png_dimensions(origin)
    if width < 1200 or height < 700:
        raise ValueError(
            f"La captura es demasiado pequeña: {width}x{height}; se requiere al menos 1200x700."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(origin, target)
    return {
        "status": "PASS",
        "source": origin.as_posix(),
        "destination": target.as_posix(),
        "width": width,
        "height": height,
        "size_bytes": target.stat().st_size,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepara la captura real de la GUI v0.5.0")
    parser.add_argument("source", type=Path)
    parser.add_argument(
        "--destination",
        type=Path,
        default=Path("docs/assets/gui-dashboard-v0.5.0.png"),
    )
    args = parser.parse_args(argv)
    report = prepare(args.source, args.destination)
    for key, value in report.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
