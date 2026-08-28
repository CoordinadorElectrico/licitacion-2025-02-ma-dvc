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


def test_process_runner_persists_captured_stdout_and_stderr(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    runner = ProcessRunner(tmp_path, capture_output=True, log_dir=log_dir)
    command = CommandSpec(
        command_id="captured",
        argv=(
            sys.executable,
            "-c",
            "import sys; print('out'); print('err', file=sys.stderr)",
        ),
        description="Comando capturado con log.",
    )

    result = runner.run(command)

    assert result.log_path == (log_dir / "captured.log").resolve().as_posix()
    assert result.stdout_tail == ("out",)
    assert result.stderr_tail == ("err",)
    log = (log_dir / "captured.log").read_text(encoding="utf-8")
    assert "command_id=captured" in log
    assert "--- output ---" in log
    assert "out" in log
    assert "--- stderr ---" in log
    assert "err" in log


def test_process_runner_streams_output_to_live_log(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    log_dir = tmp_path / "logs"
    runner = ProcessRunner(tmp_path, log_dir=log_dir)
    command = CommandSpec(
        command_id="live",
        argv=(sys.executable, "-c", "print('linea-live')"),
        description="Comando con log en vivo.",
    )

    result = runner.run(command)

    assert result.return_code == 0
    assert result.stdout_tail == ("linea-live",)
    assert result.stderr_tail == ()
    assert "linea-live" in capsys.readouterr().out
    assert "linea-live" in (log_dir / "live.log").read_text(encoding="utf-8")


def test_process_runner_supports_plain_child_process(tmp_path: Path) -> None:
    runner = ProcessRunner(tmp_path)
    command = CommandSpec(
        command_id="plain",
        argv=(sys.executable, "-c", "raise SystemExit(0)"),
        description="Comando sin captura ni log.",
    )

    result = runner.run(command)

    assert result.return_code == 0
    assert result.stdout_tail == ()
    assert result.stderr_tail == ()
    assert result.log_path is None


def test_process_runner_forces_utf8_environment_and_structured_events(tmp_path: Path) -> None:
    runner = ProcessRunner(tmp_path, capture_output=True)
    command = CommandSpec(
        command_id="utf8",
        argv=(
            sys.executable,
            "-c",
            "import os; print(os.environ['PYTHONIOENCODING']); print('Charrúa')",
        ),
        description="Comprueba entorno UTF-8.",
    )

    result = runner.run(command)

    assert result.stdout_tail == ("utf-8:strict", "Charrúa")
    assert [event.stream for event in result.events] == ["stdout", "stdout"]
    assert [event.text for event in result.events] == ["utf-8:strict", "Charrúa"]


def test_process_runner_rejects_invalid_utf8_and_preserves_raw_log(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    runner = ProcessRunner(tmp_path, capture_output=True, log_dir=log_dir)
    command = CommandSpec(
        command_id="invalid-utf8",
        argv=(sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'\\xff')"),
        description="Emite bytes inválidos.",
    )

    from licitacion_2025_02.domain.errors import ProcessOutputEncodingError

    with pytest.raises(ProcessOutputEncodingError, match="PROCESS_OUTPUT_ENCODING_INVALID"):
        runner.run(command)

    assert (log_dir / "invalid-utf8.stdout.raw").read_bytes() == b"\xff"
