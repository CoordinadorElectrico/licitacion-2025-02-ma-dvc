"""Ejecución controlada de comandos con UTF-8 estricto y eventos estructurados."""

from __future__ import annotations

import subprocess
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Literal, TextIO

from ..domain.errors import (
    ProcessOutputEncodingError,
    RuntimeEncodingError,
    WorkflowStageError,
)
from ..domain.workflow import CommandSpec
from .runtime_encoding import decode_utf8_strict, utf8_child_environment


@dataclass(frozen=True, slots=True)
class ProcessEvent:
    """Línea observable emitida por un proceso hijo."""

    sequence: int
    stream: Literal["stdout", "stderr", "combined"]
    text: str


@dataclass(frozen=True, slots=True)
class ProcessResult:
    """Resultado mínimo y serializable de un comando hijo."""

    command_id: str
    return_code: int
    duration_seconds: float
    stdout_tail: tuple[str, ...]
    stderr_tail: tuple[str, ...]
    log_path: str | None = None
    events: tuple[ProcessEvent, ...] = ()


class ProcessRunner:
    """Ejecuta comandos con entorno UTF-8, logs persistentes y diagnóstico."""

    def __init__(
        self,
        repo_root: Path,
        *,
        capture_output: bool = False,
        log_dir: Path | None = None,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.capture_output = capture_output
        self.log_dir = log_dir.resolve() if log_dir is not None else None

    def run(self, command: CommandSpec) -> ProcessResult:
        started = perf_counter()
        log_path = self._log_path(command)
        if self.capture_output:
            return_code, stdout_lines, stderr_lines, events = self._run_captured(
                command,
                log_path,
            )
        elif log_path is not None:
            return_code, stdout_lines, events = self._run_with_live_log(command, log_path)
            stderr_lines = ()
        else:
            completed = subprocess.run(  # noqa: S603
                list(command.argv),
                cwd=self.repo_root,
                env=utf8_child_environment(),
                check=False,
            )
            stdout_lines = ()
            stderr_lines = ()
            events = ()
            return_code = completed.returncode

        result = ProcessResult(
            command_id=command.command_id,
            return_code=return_code,
            duration_seconds=perf_counter() - started,
            stdout_tail=stdout_lines,
            stderr_tail=stderr_lines,
            log_path=log_path.as_posix() if log_path is not None else None,
            events=events,
        )
        if return_code != 0:
            detail = "\n".join((*stdout_lines, *stderr_lines)).strip()
            suffix = f"\n{detail}" if detail else ""
            raise WorkflowStageError(
                f"Falló el comando {command.command_id!r} con código {return_code}.{suffix}"
            )
        return result

    def _run_captured(
        self,
        command: CommandSpec,
        log_path: Path | None,
    ) -> tuple[int, tuple[str, ...], tuple[str, ...], tuple[ProcessEvent, ...]]:
        completed = subprocess.run(  # noqa: S603
            list(command.argv),
            cwd=self.repo_root,
            env=utf8_child_environment(),
            capture_output=True,
            check=False,
        )
        try:
            stdout = decode_utf8_strict(
                completed.stdout,
                source=f"{command.command_id}:stdout",
            )
            stderr = decode_utf8_strict(
                completed.stderr,
                source=f"{command.command_id}:stderr",
            )
        except RuntimeEncodingError as exc:
            raw_paths = self._persist_captured_raw(
                log_path,
                command,
                completed.stdout,
                completed.stderr,
            )
            raise ProcessOutputEncodingError(
                "La salida del proceso hijo no puede decodificarse sin pérdida.",
                observed=str(exc),
                expected="stdout/stderr UTF-8 estrictos",
                action=(
                    "Revise el emisor. Los bytes originales se preservaron en: "
                    + ", ".join(path.as_posix() for path in raw_paths)
                    if raw_paths
                    else "Revise el emisor y ejecute con --log-level DEBUG."
                ),
            ) from exc
        if log_path is not None:
            self._write_captured_log(log_path, command, stdout, stderr)
        stdout_lines = tuple(stdout.splitlines()[-80:])
        stderr_lines = tuple(stderr.splitlines()[-80:])
        events = self._events(stdout, stderr)
        return completed.returncode, stdout_lines, stderr_lines, events

    def _log_path(self, command: CommandSpec) -> Path | None:
        if self.log_dir is None:
            return None
        self.log_dir.mkdir(parents=True, exist_ok=True)
        return self.log_dir / f"{command.command_id}.log"

    def _run_with_live_log(
        self,
        command: CommandSpec,
        log_path: Path,
    ) -> tuple[int, tuple[str, ...], tuple[ProcessEvent, ...]]:
        tail: deque[str] = deque(maxlen=80)
        events: list[ProcessEvent] = []
        raw_path = log_path.with_suffix(log_path.suffix + ".raw")
        first_error: RuntimeEncodingError | None = None
        with (
            log_path.open("w", encoding="utf-8", errors="strict", newline="\n") as log_file,
            raw_path.open("wb") as raw_file,
        ):
            self._write_log_header(log_file, command)
            process = subprocess.Popen(  # noqa: S603
                list(command.argv),
                cwd=self.repo_root,
                env=utf8_child_environment(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=False,
                bufsize=0,
            )
            if process.stdout is None:
                raise WorkflowStageError(
                    f"No fue posible capturar la salida de {command.command_id!r}."
                )
            for raw_line in iter(process.stdout.readline, b""):
                raw_file.write(raw_line)
                raw_file.flush()
                try:
                    normalized = decode_utf8_strict(
                        raw_line,
                        source=f"{command.command_id}:combined",
                    ).rstrip("\r\n")
                except RuntimeEncodingError as exc:
                    if first_error is None:
                        first_error = exc
                    normalized = "[salida no UTF-8 preservada en log raw]"
                tail.append(normalized)
                events.append(ProcessEvent(len(events) + 1, "combined", normalized))
                log_file.write(normalized + "\n")
                log_file.flush()
                sys.stdout.write(normalized + "\n")
                sys.stdout.flush()
            return_code = process.wait()
        if first_error is None:
            raw_path.unlink(missing_ok=True)
        else:
            raise ProcessOutputEncodingError(
                "La salida en vivo del proceso hijo contiene bytes no UTF-8.",
                observed=str(first_error),
                expected="salida UTF-8 estricta",
                action=f"Revise el log raw preservado: {raw_path.as_posix()}",
            ) from first_error
        return return_code, tuple(tail), tuple(events)

    @staticmethod
    def _events(stdout: str, stderr: str) -> tuple[ProcessEvent, ...]:
        events: list[ProcessEvent] = []
        for line in stdout.splitlines():
            events.append(ProcessEvent(len(events) + 1, "stdout", line))
        for line in stderr.splitlines():
            events.append(ProcessEvent(len(events) + 1, "stderr", line))
        return tuple(events)

    @staticmethod
    def _write_log_header(log_file: TextIO, command: CommandSpec) -> None:
        log_file.write(f"command_id={command.command_id}\n")
        log_file.write(f"argv={list(command.argv)!r}\n")
        log_file.write("encoding=utf-8\n")
        log_file.write("errors=strict\n")
        log_file.write("--- output ---\n")
        log_file.flush()

    def _write_captured_log(
        self,
        log_path: Path,
        command: CommandSpec,
        stdout: str,
        stderr: str,
    ) -> None:
        with log_path.open("w", encoding="utf-8", errors="strict", newline="\n") as log_file:
            self._write_log_header(log_file, command)
            if stdout:
                log_file.write(stdout.rstrip("\r\n") + "\n")
            if stderr:
                log_file.write("--- stderr ---\n")
                log_file.write(stderr.rstrip("\r\n") + "\n")

    def _persist_captured_raw(
        self,
        log_path: Path | None,
        command: CommandSpec,
        stdout: bytes,
        stderr: bytes,
    ) -> tuple[Path, ...]:
        if log_path is None:
            return ()
        paths: list[Path] = []
        for stream, payload in (("stdout", stdout), ("stderr", stderr)):
            if not payload:
                continue
            path = log_path.with_name(f"{command.command_id}.{stream}.raw")
            path.write_bytes(payload)
            paths.append(path)
        return tuple(paths)


__all__ = ["ProcessEvent", "ProcessResult", "ProcessRunner"]
