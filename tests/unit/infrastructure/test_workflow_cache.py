"""Pruebas de firmas y caché de etapas mensuales."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.domain.workflow import CommandSpec, StageDefinition, WorkflowStage
from licitacion_2025_02.infrastructure.workflow_cache import WorkflowCache


def _definition(root: Path, source: Path, output: Path) -> StageDefinition:
    script = root / "step.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    return StageDefinition(
        stage=WorkflowStage.MA,
        title="MA",
        description="test",
        commands=(
            CommandSpec(
                command_id="ma",
                argv=("python", str(script)),
                description="test",
            ),
        ),
        inputs=(source,),
        outputs=(output,),
        signature_inputs=(source, script),
    )


def test_workflow_cache_validates_input_and_output_hashes(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    output = tmp_path / "output.csv"
    source.write_text("a\n1\n", encoding="utf-8")
    output.write_text("b\n2\n", encoding="utf-8")
    definition = _definition(tmp_path, source, output)
    cache = WorkflowCache(tmp_path, "contract", "202606")

    signature = cache.compute_signature(definition)
    assert signature is not None
    assert not cache.validate(definition, signature)

    cache.write(definition, signature, completed_at_utc="2026-08-06T00:00:00+00:00")
    assert cache.validate(definition, signature)

    output.write_text("b\n3\n", encoding="utf-8")
    assert not cache.validate(definition, signature)


def test_workflow_cache_invalidates_changed_input(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    output = tmp_path / "output.csv"
    source.write_text("a\n1\n", encoding="utf-8")
    output.write_text("b\n2\n", encoding="utf-8")
    definition = _definition(tmp_path, source, output)
    cache = WorkflowCache(tmp_path, "contract", "202606")
    signature = cache.compute_signature(definition)
    assert signature is not None
    cache.write(definition, signature, completed_at_utc="2026-08-06T00:00:00+00:00")

    source.write_text("a\n9\n", encoding="utf-8")
    changed_signature = cache.compute_signature(definition)

    assert changed_signature is not None
    assert changed_signature != signature
    assert not cache.validate(definition, changed_signature)
