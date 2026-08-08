"""Ejecución controlada de comandos del flujo mensual."""

from __future__ import annotations

import subprocess
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import TextIO

from ..domain.errors import WorkflowStageError
from ..domain.workflow import CommandSpec


@dataclass(frozen=True, slots=True)
class ProcessResult:
    """Resultado mínimo y serializable de un comando hijo."""

    command_id: str
    return_code: int
    duration_seconds: float
    stdout_tail: tuple[str, ...]
    stderr_tail: tuple[str, ...]
    log_path: str | None = None


class ProcessRunner:
    """Ejecuta comandos con salida interactiva, capturada y log persistente."""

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
            completed = subprocess.run(  # noqa: S603
                list(command.argv),
                cwd=self.repo_root,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            stdout_lines = tuple(completed.stdout.splitlines()[-80:])
            stderr_lines = tuple(completed.stderr.splitlines()[-80:])
            if log_path is not None:
                self._write_captured_log(
                    log_path,
                    command,
                    completed.stdout,
                    completed.stderr,
                )
            return_code = completed.returncode
        elif log_path is not None:
            return_code, stdout_lines = self._run_with_live_log(command, log_path)
            stderr_lines = ()
        else:
            completed = subprocess.run(  # noqa: S603
                list(command.argv),
                cwd=self.repo_root,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            stdout_lines = ()
            stderr_lines = ()
            return_code = completed.returncode

        result = ProcessResult(
            command_id=command.command_id,
            return_code=return_code,
            duration_seconds=perf_counter() - started,
            stdout_tail=stdout_lines,
            stderr_tail=stderr_lines,
            log_path=log_path.as_posix() if log_path is not None else None,
        )
        if return_code != 0:
            detail = "\n".join((*stdout_lines, *stderr_lines)).strip()
            suffix = f"\n{detail}" if detail else ""
            raise WorkflowStageError(
                f"Falló el comando {command.command_id!r} con código {return_code}.{suffix}"
            )
        return result

    def _log_path(self, command: CommandSpec) -> Path | None:
        if self.log_dir is None:
            return None
        self.log_dir.mkdir(parents=True, exist_ok=True)
        return self.log_dir / f"{command.command_id}.log"

    def _run_with_live_log(
        self,
        command: CommandSpec,
        log_path: Path,
    ) -> tuple[int, tuple[str, ...]]:
        tail: deque[str] = deque(maxlen=80)
        with log_path.open("w", encoding="utf-8", newline="\n") as log_file:
            self._write_log_header(log_file, command)
            process = subprocess.Popen(  # noqa: S603
                list(command.argv),
                cwd=self.repo_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            if process.stdout is None:
                raise WorkflowStageError(
                    f"No fue posible capturar la salida de {command.command_id!r}."
                )
            for line in process.stdout:
                normalized = line.rstrip("\r\n")
                tail.append(normalized)
                log_file.write(normalized + "\n")
                log_file.flush()
                sys.stdout.write(normalized + "\n")
                sys.stdout.flush()
            return process.wait(), tuple(tail)

    @staticmethod
    def _write_log_header(log_file: TextIO, command: CommandSpec) -> None:
        log_file.write(f"command_id={command.command_id}\n")
        log_file.write(f"argv={list(command.argv)!r}\n")
        log_file.write("--- output ---\n")
        log_file.flush()

    def _write_captured_log(
        self,
        log_path: Path,
        command: CommandSpec,
        stdout: str,
        stderr: str,
    ) -> None:
        with log_path.open("w", encoding="utf-8", newline="\n") as log_file:
            self._write_log_header(log_file, command)
            if stdout:
                log_file.write(stdout.rstrip("\r\n") + "\n")
            if stderr:
                log_file.write("--- stderr ---\n")
                log_file.write(stderr.rstrip("\r\n") + "\n")


__all__ = ["ProcessResult", "ProcessRunner"]
