"""Renderizadores Rich para modelos de vista compartidos."""

from __future__ import annotations

from collections.abc import Sequence

from rich.console import Console
from rich.table import Table

from ...application.view_models import (
    AliasIndexViewModel,
    ArtifactLocationViewModel,
    ConfigurationViewModel,
    ContractDetailViewModel,
    ContractSummaryViewModel,
    DoctorViewModel,
    FinalizeRangeViewModel,
    FinalizeRunViewModel,
    PerformanceAssessmentViewModel,
    RangeExecutionViewModel,
    RunCatalogEntryViewModel,
    RunExecutionViewModel,
    WorkflowPlanViewModel,
    WorkspaceViewModel,
)

_STATUS_STYLE = {
    "PASS": "green",
    "SUCCESS": "green",
    "COMPLETED": "green",
    "VERIFIED": "green",
    "ELIGIBLE": "green",
    "READY": "cyan",
    "CACHED": "green",
    "SKIPPED": "cyan",
    "DRY_RUN": "yellow",
    "WARNING": "yellow",
    "STALE": "yellow",
    "RUNNING": "yellow",
    "PENDING": "yellow",
    "FAIL": "red",
    "FAILED": "red",
    "BLOCKED": "red",
    "INVALID": "red",
}


def _style(status: str) -> str:
    return _STATUS_STYLE.get(status.upper(), "white")


def _yes_no(value: bool) -> str:
    return "SÍ" if value else "NO"


def render_contracts(console: Console, rows: Sequence[ContractSummaryViewModel]) -> None:
    table = Table(title="Perfiles contractuales")
    table.add_column("contract_id")
    table.add_column("Estado")
    table.add_column("Vigencia")
    table.add_column("Nombre")
    for row in rows:
        table.add_row(
            row.contract_id,
            row.status,
            f"{row.supply_start} a {row.supply_end}",
            row.name,
        )
    console.print(table)


def render_contract_detail(console: Console, detail: ContractDetailViewModel) -> None:
    table = Table(title=detail.name, show_header=False, box=None)
    table.add_column("Campo", style="bold")
    table.add_column("Valor")
    for label, value in (
        ("contract_id", detail.contract_id),
        ("Estado", detail.status),
        ("Vigencia", f"{detail.supply_start} a {detail.supply_end}"),
        ("Precio base", f"{detail.price_base_usd_mwh} US$/MWh"),
        ("PMMe", f"{detail.pmme_usd_mwh} US$/MWh"),
        ("Archivo", detail.path),
    ):
        table.add_row(label, value)
    console.print(table)


def render_contract(console: Console, detail: ContractDetailViewModel) -> None:
    render_contract_detail(console, detail)


def render_plan(console: Console, plan: WorkflowPlanViewModel) -> None:
    style = "bold green" if plan.passed else "bold red"
    console.print(f"[{style}]Plan {plan.status}[/{style}] · {plan.contract_id} · {plan.period}")
    table = Table(title="Grafo mensual")
    table.add_column("#", justify="right")
    table.add_column("Etapa")
    table.add_column("Estado", justify="center")
    table.add_column("Motivo")
    for index, stage in enumerate(plan.stages, start=1):
        tone = _style(stage.status)
        table.add_row(
            str(index),
            stage.stage,
            f"[{tone}]{stage.status}[/{tone}]",
            stage.reason,
        )
    console.print(table)
    failed = [check for check in plan.preflight_checks if check.status == "FAIL"]
    if failed:
        checks = Table(title="Preflight · controles FAIL")
        checks.add_column("Control")
        checks.add_column("Resultado")
        for check in failed:
            checks.add_row(check.check_id, check.message)
        console.print(checks)


def render_run(console: Console, result: RunExecutionViewModel) -> None:
    report = result.workflow
    style = "bold green" if result.passed else "bold red"
    console.print(
        f"[{style}]Corrida {report.status}[/{style}] · "
        f"{report.contract_id} · {report.period} · {report.run_id}"
    )
    table = Table(title="Resultado por etapa")
    table.add_column("Etapa")
    table.add_column("Estado", justify="center")
    table.add_column("Duración", justify="right")
    table.add_column("Resultado")
    for stage in report.stages:
        tone = _style(stage.status)
        table.add_row(
            stage.stage,
            f"[{tone}]{stage.status}[/{tone}]",
            f"{stage.duration_seconds:.2f} s",
            stage.message,
        )
    console.print(table)
    console.print(f"Duración total: {report.duration_seconds:.2f} s")
    if result.run_dir:
        console.print(f"Corrida inmutable: {result.run_dir}")
    if result.verification_status:
        console.print(f"Verificación: {result.verification_status}")
    if report.error:
        console.print(f"[bold red]Error:[/bold red] {report.error}")
    console.print(f"Siguiente acción: {result.next_action}")


def render_range(console: Console, result: RangeExecutionViewModel) -> None:
    style = "bold green" if result.passed else "bold red"
    console.print(
        f"[{style}]Batch {result.status}[/{style}] · "
        f"{result.start_period}-{result.end_period} · {result.batch_id}"
    )
    table = Table(title="Checkpoints")
    table.add_column("Resultado")
    table.add_column("Períodos")
    table.add_row("Completados", ", ".join(result.completed_periods) or "-")
    table.add_row("Fallidos", ", ".join(result.failed_periods) or "-")
    table.add_row("Pendientes", ", ".join(result.pending_periods) or "-")
    console.print(table)
    console.print(f"Manifest: {result.manifest_path}")
    console.print(f"Siguiente acción: {result.next_action}")


def render_performance(console: Console, result: PerformanceAssessmentViewModel) -> None:
    tone = "bold green" if result.passed else "bold red"
    console.print(f"[{tone}]Performance {result.status}[/{tone}] · {result.run_id}")
    table = Table(title=result.budget_id)
    table.add_column("Regla")
    table.add_column("Estado")
    table.add_column("Observado", justify="right")
    table.add_column("Umbral", justify="right")
    for check in result.checks:
        table.add_row(
            check.rule_id,
            check.status,
            "" if check.observed is None else str(check.observed),
            f"{check.operator} {check.threshold}",
        )
    console.print(table)
    console.print("MA/DVC recalculado: NO")
    console.print(f"Registro: {result.record_path}")


def render_finalize_run(console: Console, result: FinalizeRunViewModel) -> None:
    tone = "bold green" if result.passed else "bold red"
    console.print(f"[{tone}]Finalización {result.status}[/{tone}] · {result.run_id}")
    table = Table(title="Lifecycle")
    table.add_column("Etapa")
    table.add_column("Estado")
    table.add_column("Detalle")
    for step in result.steps:
        table.add_row(step.step, step.status, step.detail)
    console.print(table)
    if result.package_path:
        console.print(f"Package: {result.package_path}")
    if result.blockers:
        console.print(f"Bloqueos: {list(result.blockers)}")
    console.print(f"Siguiente acción: {result.next_action}")


def render_finalize_range(console: Console, result: FinalizeRangeViewModel) -> None:
    tone = "bold green" if result.passed else "bold red"
    console.print(
        f"[{tone}]Finalización rango {result.status}[/{tone}] · "
        f"{result.start_period}-{result.end_period}"
    )
    table = Table(title="Resultado mensual")
    table.add_column("Período")
    table.add_column("run_id")
    table.add_column("Estado")
    table.add_column("Siguiente acción")
    for item in result.results:
        table.add_row(item.period, item.run_id, item.status, item.next_action)
    console.print(table)
    if result.range_package_path:
        reused = "REUTILIZADO" if result.range_package_reused else "CREADO"
        console.print(f"Package de rango ({reused}): {result.range_package_path}")
        console.print(f"SHA-256: {result.range_package_sha256}")


def render_doctor(console: Console, report: DoctorViewModel) -> None:
    tone = _style(report.status)
    console.print(f"[bold {tone}]Doctor {report.status}[/bold {tone}]")
    table = Table(title=f"Entorno · {report.contract_id} · {report.period}")
    table.add_column("Estado")
    table.add_column("Control")
    table.add_column("Detalle")
    for check in report.checks:
        check_tone = _style(check.status)
        table.add_row(
            f"[{check_tone}]{check.status}[/{check_tone}]",
            check.check_id,
            check.message,
        )
    console.print(table)


def render_runs(
    console: Console, contract_id: str, rows: Sequence[RunCatalogEntryViewModel]
) -> None:
    table = Table(title=f"Corridas · {contract_id}")
    for column in (
        "Período",
        "Fecha local",
        "run_id",
        "Alias",
        "Cálculo",
        "Economía",
        "Performance",
        "Publicable",
        "Publicado",
        "Package",
    ):
        table.add_column(column)
    table.add_column("DVC [US$]", justify="right")
    table.add_column("Siguiente")
    for row in rows:
        table.add_row(
            row.period,
            row.finished_at_local,
            row.short_run_id,
            ",".join(row.aliases) or "-",
            row.calculation_status,
            row.economic_status or "-",
            row.performance_status or "-",
            _yes_no(row.publicable),
            _yes_no(row.published),
            row.package_status or "-",
            row.dvc_total_usd or "-",
            row.next_action,
        )
    console.print(table)


def render_run_detail(console: Console, entry: RunCatalogEntryViewModel) -> None:
    table = Table(title=entry.run_id, show_header=False, box=None)
    table.add_column("Campo", style="bold")
    table.add_column("Valor")
    for label, value in (
        ("Período", entry.period),
        ("Fecha local", entry.finished_at_local),
        ("Alias", ", ".join(entry.aliases) or "-"),
        ("Versión", entry.application_version),
        ("Commit", entry.git_commit or "-"),
        ("Cálculo", entry.calculation_status),
        ("Economía", entry.economic_status or "-"),
        ("Performance", entry.performance_status or "-"),
        ("Elegibilidad", entry.eligibility_status or "-"),
        ("Publicable", _yes_no(entry.publicable)),
        ("Publicado", _yes_no(entry.published)),
        ("Package", entry.package_status or "-"),
        ("DVC [US$]", entry.dvc_total_usd or "-"),
        ("Siguiente", entry.next_action),
        ("Ruta", entry.artifacts.run_dir),
    ):
        table.add_row(label, str(value))
    console.print(table)


def render_alias_index(console: Console, index: AliasIndexViewModel) -> None:
    console.print(
        f"[bold green]current actualizado[/bold green] · {index.period} · {index.current}"
    )


def render_alias(console: Console, index: AliasIndexViewModel) -> None:
    render_alias_index(console, index)


def render_artifact(console: Console, location: ArtifactLocationViewModel) -> None:
    console.print(location.path)


def render_workspace(console: Console, workspace: WorkspaceViewModel) -> None:
    table = Table(title="Workspace operacional", show_header=False, box=None)
    table.add_column("Campo", style="bold")
    table.add_column("Ruta")
    for key, value in (
        ("root", workspace.root),
        ("runs", workspace.runs),
        ("packages", workspace.packages),
        ("logs", workspace.logs),
        ("exports", workspace.exports),
        ("Variable", workspace.environment_variable),
    ):
        table.add_row(key, value)
    console.print(table)


def render_configuration(console: Console, report: ConfigurationViewModel) -> None:
    tone = _style(report.status)
    console.print(
        f"[bold {tone}]Configuración {report.status}[/bold {tone}] · {report.contract_id}"
    )
    summary = Table(title="Parámetros contractuales", show_header=False, box=None)
    summary.add_column("Campo", style="bold")
    summary.add_column("Valor")
    summary.add_row("Precio base", f"{report.summary['price_base_usd_mwh']} US$/MWh")
    summary.add_row("PMMe", f"{report.summary['pmme_usd_mwh']} US$/MWh")
    summary.add_row("Último CPI", str(report.summary["latest_cpi_month"]))
    summary.add_row(
        "Último precio calculable",
        str(report.summary["latest_calculable_price_period"]),
    )
    console.print(summary)
    checks = Table(title="Controles", show_lines=False)
    checks.add_column("Estado", justify="center")
    checks.add_column("Control")
    checks.add_column("Resultado")
    for check in report.checks:
        check_tone = _style(check.status)
        checks.add_row(
            f"[{check_tone}]{check.status}[/{check_tone}]",
            check.check_id,
            check.message,
        )
    console.print(checks)


__all__ = [
    "render_alias",
    "render_alias_index",
    "render_artifact",
    "render_configuration",
    "render_contract",
    "render_contract_detail",
    "render_contracts",
    "render_doctor",
    "render_finalize_range",
    "render_finalize_run",
    "render_performance",
    "render_plan",
    "render_range",
    "render_run",
    "render_run_detail",
    "render_runs",
    "render_workspace",
]
