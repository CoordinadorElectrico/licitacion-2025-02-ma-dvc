"""Ejecución controlada de comandos del flujo mensual."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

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


class ProcessRunner:
    """Ejecuta comandos con salida interactiva o capturada para JSON."""

    def __init__(self, repo_root: Path, *, capture_output: bool = False) -> None:
        self.repo_root = repo_root.resolve()
        self.capture_output = capture_output

    def run(self, command: CommandSpec) -> ProcessResult:
        started = perf_counter()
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

        duration = perf_counter() - started
        result = ProcessResult(
            command_id=command.command_id,
            return_code=completed.returncode,
            duration_seconds=duration,
            stdout_tail=stdout_lines,
            stderr_tail=stderr_lines,
        )
        if completed.returncode != 0:
            detail = "\n".join((*stdout_lines, *stderr_lines)).strip()
            suffix = f"\n{detail}" if detail else ""
            raise WorkflowStageError(
                f"Falló el comando {command.command_id!r} con código "
                f"{completed.returncode}.{suffix}"
            )
        return result


__all__ = ["ProcessResult", "ProcessRunner"]
