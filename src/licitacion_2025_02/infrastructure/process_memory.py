"""Métricas RSS de bajo overhead para procesos intensivos."""

from __future__ import annotations

import ctypes
import importlib
import os
import platform
from ctypes import wintypes
from typing import Any


def _windows_peak_working_set_bytes() -> int:
    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    windll: Any | None = vars(ctypes).get("windll")
    if windll is None:
        return 0
    process = windll.kernel32.GetCurrentProcess()
    success = windll.psapi.GetProcessMemoryInfo(
        process,
        ctypes.byref(counters),
        counters.cb,
    )
    if not success:
        return 0
    return int(counters.PeakWorkingSetSize)


def peak_rss_bytes() -> int:
    """Devuelve el peak RSS sin activar ``tracemalloc`` en el hot path."""

    system = platform.system()
    if system == "Windows":
        return _windows_peak_working_set_bytes()

    try:
        resource_module: Any = importlib.import_module("resource")
    except ModuleNotFoundError:  # pragma: no cover - plataforma sin resource
        return 0

    value = int(resource_module.getrusage(resource_module.RUSAGE_SELF).ru_maxrss)
    # Linux reporta KiB; macOS y algunos BSD reportan bytes.
    if system == "Linux":
        return value * 1024
    return value


def effective_worker_count(requested: int, *, upper_bound: int = 2) -> int:
    """Acota workers para notebooks Windows y ejecución reproducible."""

    if requested < 1:
        raise ValueError("requested debe ser al menos 1.")
    available = os.cpu_count() or 1
    return max(1, min(requested, upper_bound, available))


__all__ = ["effective_worker_count", "peak_rss_bytes"]
