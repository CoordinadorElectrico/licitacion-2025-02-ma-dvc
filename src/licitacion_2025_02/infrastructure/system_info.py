"""Identidad Git y entorno reproducible de una corrida."""

from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from ..domain.runs import GitMetadata, RuntimeMetadata
from .hashing import sha256_text
from .runtime_encoding import utf8_child_environment


def _git(repo_root: Path, *arguments: str) -> str | None:
    executable = shutil.which("git")
    if executable is None:
        return None
    try:
        result = subprocess.run(  # noqa: S603
            [executable, "-C", str(repo_root), *arguments],
            capture_output=True,
            check=False,
            text=True,
            encoding="utf-8",
            errors="strict",
            env=utf8_child_environment(),
        )
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


_COMMIT = re.compile(r"^[0-9a-f]{40}$")


def _portable_git_metadata(repo_root: Path) -> GitMetadata | None:
    provenance = repo_root / "PROVENANCE.json"
    if not provenance.is_file():
        return None
    try:
        payload = json.loads(provenance.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    commit = payload.get("commit")
    dirty = payload.get("dirty")
    if not isinstance(commit, str) or _COMMIT.fullmatch(commit) is None or dirty is not False:
        return None
    return GitMetadata(
        available=True,
        commit=commit,
        short_commit=commit[:12],
        branch="portable",
        dirty=False,
        status_sha256=sha256_text(""),
        diff_sha256=sha256_text(""),
    )


def collect_git_metadata(repo_root: Path) -> GitMetadata:
    """Obtiene identidad Git o provenance verificable del portable."""

    commit = _git(repo_root, "rev-parse", "HEAD")
    if commit is None:
        portable = _portable_git_metadata(repo_root)
        return portable if portable is not None else GitMetadata(available=False, dirty=False)
    status = _git(repo_root, "status", "--porcelain=v1", "--untracked-files=all") or ""
    diff = _git(repo_root, "diff", "--binary", "--no-ext-diff", "HEAD") or ""
    return GitMetadata(
        available=True,
        commit=commit,
        short_commit=_git(repo_root, "rev-parse", "--short=12", "HEAD"),
        branch=_git(repo_root, "branch", "--show-current") or None,
        dirty=bool(status.strip()),
        status_sha256=sha256_text(status),
        diff_sha256=sha256_text(diff),
    )


def installed_dependencies() -> tuple[str, ...]:
    """Lista determinística de distribuciones instaladas."""

    values = {
        f"{name.lower()}=={distribution.version}"
        for distribution in importlib.metadata.distributions()
        if (name := distribution.metadata.get("Name"))
    }
    return tuple(sorted(values))


def collect_runtime_metadata() -> tuple[RuntimeMetadata, tuple[str, ...]]:
    """Obtiene identidad del operador, host, Python y dependencias."""

    dependencies = installed_dependencies()
    metadata = RuntimeMetadata(
        operator=os.environ.get("USERNAME") or os.environ.get("USER") or "unknown",
        hostname=socket.gethostname(),
        platform=platform.platform(),
        python_version=platform.python_version(),
        python_implementation=platform.python_implementation(),
        python_executable=sys.executable,
        dependency_fingerprint=sha256_text("\n".join(dependencies) + "\n"),
        dependency_count=len(dependencies),
    )
    return metadata, dependencies


__all__ = ["collect_git_metadata", "collect_runtime_metadata", "installed_dependencies"]
