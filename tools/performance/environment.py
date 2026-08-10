"""Captura reproducible del entorno utilizado por un benchmark formal."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Final

from tools.performance.common import JSONValue, atomic_write_json, utc_now_iso

_GIB: Final = 1024**3


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong),
        ("memory_load", ctypes.c_ulong),
        ("total_physical", ctypes.c_ulonglong),
        ("available_physical", ctypes.c_ulonglong),
        ("total_page_file", ctypes.c_ulonglong),
        ("available_page_file", ctypes.c_ulonglong),
        ("total_virtual", ctypes.c_ulonglong),
        ("available_virtual", ctypes.c_ulonglong),
        ("available_extended_virtual", ctypes.c_ulonglong),
    ]


def _total_memory_bytes() -> int | None:
    if os.name == "nt":
        status = _MemoryStatusEx()
        status.length = ctypes.sizeof(_MemoryStatusEx)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        global_memory_status = kernel32.GlobalMemoryStatusEx
        global_memory_status.argtypes = [ctypes.POINTER(_MemoryStatusEx)]
        global_memory_status.restype = ctypes.c_int
        if global_memory_status(ctypes.byref(status)):
            return int(status.total_physical)
        return None

    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                fields = line.split()
                if len(fields) >= 2:
                    return int(fields[1]) * 1024
    return None


def _git_value(repo: Path, *arguments: str) -> str | None:
    git_executable = shutil.which("git")
    if git_executable is None:
        return None
    try:
        # Git se resuelve por ruta absoluta y se ejecuta sin shell.
        completed = subprocess.run(  # noqa: S603
            [git_executable, "-C", str(repo), *arguments],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    value = completed.stdout.strip()
    return value or None


def capture_environment(*, repo: Path) -> dict[str, JSONValue]:
    """Captura solo hechos necesarios para demostrar comparabilidad."""

    hostname = socket.gethostname()
    total_memory = _total_memory_bytes()
    identity_material = "|".join(
        [
            hostname,
            platform.platform(),
            platform.machine(),
            platform.processor(),
            str(os.cpu_count()),
            str(total_memory),
        ]
    )
    machine_fingerprint = hashlib.sha256(identity_material.encode("utf-8")).hexdigest()

    return {
        "schema_version": 1,
        "captured_at_utc": utc_now_iso(),
        "machine": {
            "fingerprint_sha256": machine_fingerprint,
            "hostname": hostname,
            "platform": platform.platform(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "logical_cpu_count": os.cpu_count(),
            "total_memory_bytes": total_memory,
            "total_memory_gib": (
                round(total_memory / _GIB, 3) if total_memory is not None else None
            ),
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
        },
        "repository": {
            "path": str(repo.resolve()),
            "commit": _git_value(repo, "rev-parse", "HEAD"),
            "tree": _git_value(repo, "rev-parse", "HEAD^{tree}"),
            "branch": _git_value(repo, "branch", "--show-current"),
            "status_porcelain": _git_value(repo, "status", "--porcelain=v1") or "",
        },
        "process": {
            "pid": os.getpid(),
            "cwd": str(Path.cwd().resolve()),
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Captura el entorno de una comparación formal de rendimiento."
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    arguments = build_parser().parse_args()
    repo = arguments.repo.expanduser().resolve()
    output = arguments.output.expanduser().resolve()
    payload = capture_environment(repo=repo)
    atomic_write_json(output, payload)
    print(f"Entorno registrado: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
