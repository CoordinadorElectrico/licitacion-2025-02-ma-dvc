"""Pruebas de ejecución controlada de procesos hijos."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import WorkflowStageError
from licitacion_2025_02.domain.workflow import CommandSpec
from licitacion_2025_02.infrastructure.process_runner import ProcessRunner


def test_process_runner_captures_success_output(tmp_path: Path) -> None:
    runner = ProcessRunner(tmp_path, capture_output=True)
    command = CommandSpec(
        command_id="ok",
        argv=(sys.executable, "-c", "print('resultado-ok')"),
        description="Comando exitoso.",
    )

    result = runner.run(command)

    assert result.return_code == 0
    assert result.stdout_tail == ("resultado-ok",)
    assert result.stderr_tail == ()
    assert result.duration_seconds >= 0


def test_process_runner_raises_actionable_error(tmp_path: Path) -> None:
    runner = ProcessRunner(tmp_path, capture_output=True)
    command = CommandSpec(
        command_id="fallo",
        argv=(
            sys.executable,
            "-c",
            "import sys; print('detalle-error', file=sys.stderr); sys.exit(7)",
        ),
        description="Comando fallido.",
    )

    with pytest.raises(WorkflowStageError, match="detalle-error"):
        runner.run(command)
