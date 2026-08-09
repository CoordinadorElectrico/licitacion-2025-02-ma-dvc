"""Medición de un proceso real con evidencia JSON auditable."""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from tools.performance.common import (
    JSONValue,
    atomic_write_json,
    command_display,
    load_json_object,
    utc_now_iso,
)

_POLL_SECONDS: Final = 0.05
_PROCESS_QUERY_INFORMATION: Final = 0x0400
_PROCESS_VM_READ: Final = 0x0010
_TH32CS_SNAPPROCESS: Final = 0x00000002
_MAX_PATH: Final = 260
_INVALID_HANDLE_VALUE: Final = ctypes.c_void_p(-1).value

# WinDLL existe solo en Windows según ctypes/typeshed. El alias conserva el mismo
# objeto en runtime y evita que mypy POSIX descarte el atributo al analizar CI.
_CTYPES_WINDOWS: Any = ctypes
_RUNTIME_PLATFORM = sys.platform


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("page_fault_count", ctypes.c_ulong),
        ("peak_working_set_size", ctypes.c_size_t),
        ("working_set_size", ctypes.c_size_t),
        ("quota_peak_paged_pool_usage", ctypes.c_size_t),
        ("quota_paged_pool_usage", ctypes.c_size_t),
        ("quota_peak_non_paged_pool_usage", ctypes.c_size_t),
        ("quota_non_paged_pool_usage", ctypes.c_size_t),
        ("pagefile_usage", ctypes.c_size_t),
        ("peak_pagefile_usage", ctypes.c_size_t),
    ]


class _ProcessEntry32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("cntUsage", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.c_ulong),
        ("cntThreads", ctypes.c_ulong),
        ("th32ParentProcessID", ctypes.c_ulong),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_ulong),
        ("szExeFile", ctypes.c_wchar * _MAX_PATH),
    ]


def _windows_rss_bytes(pid: int) -> int | None:
    kernel32 = _CTYPES_WINDOWS.WinDLL("kernel32", use_last_error=True)
    psapi = _CTYPES_WINDOWS.WinDLL("psapi", use_last_error=True)
    open_process = kernel32.OpenProcess
    open_process.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    open_process.restype = ctypes.c_void_p
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [ctypes.c_void_p]
    close_handle.restype = ctypes.c_int
    get_process_memory_info = psapi.GetProcessMemoryInfo
    get_process_memory_info.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_ProcessMemoryCounters),
        ctypes.c_ulong,
    ]
    get_process_memory_info.restype = ctypes.c_int

    handle = open_process(
        _PROCESS_QUERY_INFORMATION | _PROCESS_VM_READ,
        0,
        pid,
    )
    if not handle:
        return None
    try:
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        if not get_process_memory_info(
            handle,
            ctypes.byref(counters),
            counters.cb,
        ):
            return None
        return int(counters.working_set_size)
    finally:
        close_handle(handle)


def _windows_process_tree_pids(root_pid: int) -> set[int]:
    """Obtiene el PID raíz y sus descendientes mediante Toolhelp32."""

    kernel32 = _CTYPES_WINDOWS.WinDLL("kernel32", use_last_error=True)
    create_snapshot = kernel32.CreateToolhelp32Snapshot
    create_snapshot.argtypes = [ctypes.c_ulong, ctypes.c_ulong]
    create_snapshot.restype = ctypes.c_void_p
    process_first = kernel32.Process32FirstW
    process_first.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ProcessEntry32W)]
    process_first.restype = ctypes.c_int
    process_next = kernel32.Process32NextW
    process_next.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ProcessEntry32W)]
    process_next.restype = ctypes.c_int
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [ctypes.c_void_p]
    close_handle.restype = ctypes.c_int

    snapshot = create_snapshot(_TH32CS_SNAPPROCESS, 0)
    if snapshot == _INVALID_HANDLE_VALUE or snapshot is None:
        return {root_pid}

    parent_by_pid: dict[int, int] = {}
    try:
        entry = _ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(_ProcessEntry32W)
        if process_first(snapshot, ctypes.byref(entry)):
            while True:
                parent_by_pid[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
                entry.dwSize = ctypes.sizeof(_ProcessEntry32W)
                if not process_next(snapshot, ctypes.byref(entry)):
                    break
    finally:
        close_handle(snapshot)

    descendants = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, parent_pid in parent_by_pid.items():
            if parent_pid in descendants and pid not in descendants:
                descendants.add(pid)
                changed = True
    return descendants


def _windows_process_tree_rss_bytes(root_pid: int) -> int | None:
    values = [
        value
        for pid in _windows_process_tree_pids(root_pid)
        if (value := _windows_rss_bytes(pid)) is not None
    ]
    return sum(values) if values else None


def _linux_rss_bytes(pid: int) -> int | None:
    status_path = Path("/proc") / str(pid) / "status"
    try:
        lines = status_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith("VmRSS:"):
            fields = line.split()
            if len(fields) >= 2:
                return int(fields[1]) * 1024
    return None


def _process_tree_rss_bytes(pid: int) -> int | None:
    if os.name == "nt":
        return _windows_process_tree_rss_bytes(pid)
    if _RUNTIME_PLATFORM.startswith("linux"):
        return _linux_rss_bytes(pid)
    return None


def _parse_environment(items: Sequence[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in items:
        key, separator, value = item.partition("=")
        if not separator or not key:
            raise ValueError(f"Variable inválida {item!r}; use el formato NOMBRE=VALOR.")
        parsed[key] = value
    return parsed


def _git_commit(cwd: Path) -> str | None:
    git_executable = shutil.which("git")
    if git_executable is None:
        return None
    try:
        # Git se resuelve por ruta absoluta y se ejecuta sin shell.
        completed = subprocess.run(  # noqa: S603
            [git_executable, "-C", str(cwd), "rev-parse", "HEAD"],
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


def _input_manifest_fingerprint(path: Path | None) -> str | None:
    if path is None:
        return None
    payload = load_json_object(path)
    value = payload.get("content_digest_sha256")
    if not isinstance(value, str) or not value:
        raise ValueError(f"{path}: falta content_digest_sha256.")
    return value


def _environment_fingerprint(path: Path | None) -> str | None:
    if path is None:
        return None
    payload = load_json_object(path)
    machine = payload.get("machine")
    if not isinstance(machine, dict):
        raise ValueError(f"{path}: falta el objeto machine.")
    value = machine.get("fingerprint_sha256")
    if not isinstance(value, str) or not value:
        raise ValueError(f"{path}: falta machine.fingerprint_sha256.")
    return value


def measure_process(
    *,
    version: str,
    scenario: str,
    cache_state: str,
    iteration: int,
    cwd: Path,
    output: Path,
    command: Sequence[str],
    environment_overrides: dict[str, str] | None = None,
    row_count: int | None = None,
    environment_file: Path | None = None,
    input_manifest: Path | None = None,
) -> dict[str, JSONValue]:
    """Ejecuta una carga y registra tiempo wall, throughput y RSS máximo."""

    if cache_state not in {"cold", "warm"}:
        raise ValueError("cache_state debe ser 'cold' o 'warm'.")
    if iteration < 1:
        raise ValueError("iteration debe ser mayor o igual que 1.")
    if not command:
        raise ValueError("Se requiere un comando después de '--'.")
    if row_count is not None and row_count < 0:
        raise ValueError("row_count no puede ser negativo.")

    resolved_cwd = cwd.expanduser().resolve()
    if not resolved_cwd.is_dir():
        raise NotADirectoryError(f"No existe el cwd del benchmark: {resolved_cwd}")

    output = output.expanduser().resolve()
    stdout_path = output.with_suffix(".stdout.log")
    stderr_path = output.with_suffix(".stderr.log")
    stdout_path.parent.mkdir(parents=True, exist_ok=True)

    environment = os.environ.copy()
    if environment_overrides:
        environment.update(environment_overrides)

    started_at = utc_now_iso()
    started_ns = time.perf_counter_ns()
    peak_rss_bytes: int | None = None

    with (
        stdout_path.open("wb") as stdout_stream,
        stderr_path.open("wb") as stderr_stream,
    ):
        # Ejecutar el comando recibido es la función explícita de esta herramienta; shell=False.
        process = subprocess.Popen(  # noqa: S603
            list(command),
            cwd=resolved_cwd,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=stdout_stream,
            stderr=stderr_stream,
        )
        while process.poll() is None:
            current_rss = _process_tree_rss_bytes(process.pid)
            if current_rss is not None:
                peak_rss_bytes = max(peak_rss_bytes or 0, current_rss)
            time.sleep(_POLL_SECONDS)
        return_code = int(process.returncode)

    ended_ns = time.perf_counter_ns()
    ended_at = utc_now_iso()
    wall_seconds = (ended_ns - started_ns) / 1_000_000_000
    rows_per_second = (
        row_count / wall_seconds if row_count is not None and wall_seconds > 0 else None
    )

    payload: dict[str, JSONValue] = {
        "schema_version": 1,
        "version": version,
        "scenario": scenario,
        "cache_state": cache_state,
        "iteration": iteration,
        "started_at_utc": started_at,
        "ended_at_utc": ended_at,
        "cwd": str(resolved_cwd),
        "git_commit": _git_commit(resolved_cwd),
        "environment_fingerprint_sha256": _environment_fingerprint(
            environment_file.expanduser().resolve() if environment_file is not None else None
        ),
        "input_manifest_sha256": _input_manifest_fingerprint(
            input_manifest.expanduser().resolve() if input_manifest is not None else None
        ),
        "command": list(command),
        "command_display": command_display(command),
        "return_code": return_code,
        "wall_seconds": wall_seconds,
        "peak_rss_bytes": peak_rss_bytes,
        "row_count": row_count,
        "rows_per_second": rows_per_second,
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
    }
    atomic_write_json(output, payload)

    if return_code != 0:
        raise RuntimeError(
            f"El benchmark {scenario} terminó con código {return_code}. Revise {stderr_path}."
        )
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Mide un proceso para un benchmark formal baseline/candidato."
    )
    parser.add_argument("--version", required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--cache-state", choices=("cold", "warm"), required=True)
    parser.add_argument("--iteration", type=int, required=True)
    parser.add_argument("--cwd", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rows", type=int)
    parser.add_argument("--environment-file", type=Path)
    parser.add_argument("--input-manifest", type=Path)
    parser.add_argument("--env", action="append", default=[])
    parser.add_argument("command", nargs=argparse.REMAINDER)
    return parser


def main() -> int:
    arguments = build_parser().parse_args()
    command = [str(item) for item in arguments.command]
    if command and command[0] == "--":
        command = command[1:]
    environment = _parse_environment([str(item) for item in arguments.env])
    payload = measure_process(
        version=str(arguments.version),
        scenario=str(arguments.scenario),
        cache_state=str(arguments.cache_state),
        iteration=int(arguments.iteration),
        cwd=arguments.cwd,
        output=arguments.output,
        command=command,
        environment_overrides=environment,
        row_count=arguments.rows,
        environment_file=arguments.environment_file,
        input_manifest=arguments.input_manifest,
    )
    wall_seconds = payload["wall_seconds"]
    if not isinstance(wall_seconds, int | float) or isinstance(wall_seconds, bool):
        raise TypeError("wall_seconds no es numérico.")
    print(
        f"PASS {payload['version']} · {payload['scenario']} · "
        f"{payload['cache_state']} #{payload['iteration']} · "
        f"{float(wall_seconds):.6f} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
