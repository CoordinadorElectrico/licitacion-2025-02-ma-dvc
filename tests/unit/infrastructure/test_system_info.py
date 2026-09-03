"""Pruebas de identidad Git y huella del runtime."""

from __future__ import annotations

import importlib.metadata as importlib_metadata
import json
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest

from licitacion_2025_02.infrastructure import system_info
from licitacion_2025_02.infrastructure.hashing import sha256_text

pytestmark = pytest.mark.unit


def test_git_returns_none_without_executable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    assert system_info._git(tmp_path, "status") is None


def test_git_handles_success_failure_and_os_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: "git")
    success = subprocess.CompletedProcess(["git"], 0, stdout=" value \n", stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: success)
    assert system_info._git(tmp_path, "status") == "value"

    failure = subprocess.CompletedProcess(["git"], 1, stdout="ignored", stderr="error")
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: failure)
    assert system_info._git(tmp_path, "status") is None

    def raise_os_error(*_args: object, **_kwargs: object) -> NoReturn:
        raise OSError("git unavailable")

    monkeypatch.setattr(subprocess, "run", raise_os_error)
    assert system_info._git(tmp_path, "status") is None


def test_collect_git_metadata_supports_unavailable_repository(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(system_info, "_git", lambda _root, *_args: None)

    metadata = system_info.collect_git_metadata(tmp_path)

    assert not metadata.available
    assert not metadata.dirty


def test_collect_git_metadata_uses_portable_provenance_without_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(system_info, "_git", lambda _root, *_args: None)
    (tmp_path / "PROVENANCE.json").write_text(
        json.dumps({"commit": "b" * 40, "dirty": False}), encoding="utf-8"
    )

    metadata = system_info.collect_git_metadata(tmp_path)

    assert metadata.available
    assert metadata.commit == "b" * 40
    assert metadata.short_commit == "b" * 12
    assert metadata.branch == "portable"
    assert not metadata.dirty


def test_collect_git_metadata_hashes_status_and_diff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values = {
        ("rev-parse", "HEAD"): "a" * 40,
        ("status", "--porcelain=v1", "--untracked-files=all"): " M file.py",
        ("diff", "--binary", "--no-ext-diff", "HEAD"): "diff payload",
        ("rev-parse", "--short=12", "HEAD"): "a" * 12,
        ("branch", "--show-current"): "dev",
    }
    monkeypatch.setattr(system_info, "_git", lambda _root, *args: values.get(args))

    metadata = system_info.collect_git_metadata(tmp_path)

    assert metadata.available
    assert metadata.dirty
    assert metadata.commit == "a" * 40
    assert metadata.short_commit == "a" * 12
    assert metadata.branch == "dev"
    assert metadata.status_sha256 == sha256_text(" M file.py")
    assert metadata.diff_sha256 == sha256_text("diff payload")


def test_installed_dependencies_are_normalized_and_sorted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    distributions = [
        SimpleNamespace(metadata={"Name": "Zeta"}, version="2.0"),
        SimpleNamespace(metadata={"Name": "Alpha"}, version="1.0"),
        SimpleNamespace(metadata={}, version="ignored"),
    ]
    monkeypatch.setattr(importlib_metadata, "distributions", lambda: distributions)

    assert system_info.installed_dependencies() == ("alpha==1.0", "zeta==2.0")


def test_collect_runtime_metadata_is_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(system_info, "installed_dependencies", lambda: ("a==1", "b==2"))
    monkeypatch.setenv("USERNAME", "alvaro")
    monkeypatch.setattr(socket, "gethostname", lambda: "host")
    monkeypatch.setattr(platform, "platform", lambda: "Windows-test")
    monkeypatch.setattr(platform, "python_version", lambda: "3.12.0")
    monkeypatch.setattr(platform, "python_implementation", lambda: "CPython")
    monkeypatch.setattr(sys, "executable", "python.exe")

    metadata, dependencies = system_info.collect_runtime_metadata()

    assert metadata.operator == "alvaro"
    assert metadata.hostname == "host"
    assert metadata.platform == "Windows-test"
    assert metadata.dependency_count == 2
    assert metadata.dependency_fingerprint == sha256_text("a==1\nb==2\n")
    assert dependencies == ("a==1", "b==2")
