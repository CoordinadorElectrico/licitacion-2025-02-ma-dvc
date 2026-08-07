"""Protege las decisiones de rendimiento del hot path de retiros asignados."""

from __future__ import annotations

import inspect

from licitacion_2025_02.application.assigned_withdrawal_stream import (
    stream_assigned_withdrawals,
)
from licitacion_2025_02.steps.construir_retiros_asignados_15min import (
    construir_retiros_asignados_15min,
)


def test_hot_path_uses_positional_csv_and_batched_writes() -> None:
    source = inspect.getsource(stream_assigned_withdrawals)

    assert "csv.reader(" in source
    assert "csv.DictReader(" not in source
    assert ".writerows(" in source
    assert "model_validate(payload)" not in source


def test_productive_boundary_does_not_run_a_full_detection_pass() -> None:
    source = inspect.getsource(construir_retiros_asignados_15min)

    assert "stream_assigned_withdrawals(" in source
    assert "detect_quarter_hour_mode_from_file(" not in source
