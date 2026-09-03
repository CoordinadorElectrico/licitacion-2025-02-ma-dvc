"""Interfaz de consola principal del proyecto MA/DVC."""

from __future__ import annotations

import json
import platform
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from ._version import __version__, __version_label__
from .application.app_facade import (
    AppFacade,
    ArtifactRequest,
    DoctorRequest,
    FinalizeRangeRequest,
    FinalizeRunRequest,
    InputImportRequest,
    InputInventoryRequest,
    InputSyncRequest,
    PerformanceRequest,
    PlanRequest,
    RunListRequest,
    RunRangeRequest,
    RunRequest,
    RunSelectionRequest,
)
from .application.contract_selection import ContractCatalog
from .application.excel_ma_validation import validate_excel_ma
from .application.legacy_export import export_v03
from .application.lifecycle_service import LifecycleService
from .application.official_package import build_official_package
from .application.project_configuration import (
    ProjectConfiguration,
    load_project_configuration,
)
from .application.publication import publish_run, verify_target
from .application.run_legacy_export import export_run_v03
from .domain.errors import MaDvcError
from .domain.period import parse_period
from .domain.runs import SnapshotMode
from .domain.workflow import WorkflowStage
from .infrastructure.os_integration import open_path
from .infrastructure.runtime_encoding import bootstrap_runtime_encoding
from .infrastructure.workspace import (
    WORKSPACE_ENV,
    default_package_root,
    default_runs_root,
    resolve_workspace,
)
from .presentation.cli import (
    RichEventSink,
    render_alias_index,
    render_configuration,
    render_contract_detail,
    render_contracts,
    render_doctor,
    render_finalize_range,
    render_finalize_run,
    render_performance,
    render_plan,
    render_range,
    render_run,
    render_run_detail,
    render_runs,
    render_workspace,
)

APPLICATION_NAME = "ma-dvc"
APPLICATION_TITLE = "MA/DVC · Licitaciones de Suministro"

_RUNTIME_ENCODING = bootstrap_runtime_encoding()
console = Console(highlight=False)

app = typer.Typer(
    name=APPLICATION_NAME,
    help=(
        "Motor auditable para el cálculo del Mecanismo Especial de Ajuste de "
        "Precios (MA) y de la Diferencia de Valorización del Contrato (DVC)."
    ),
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)

config_app = typer.Typer(
    name="config",
    help="Valida y examina la configuración contractual y sus referencias oficiales.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(config_app, name="config")

validate_app = typer.Typer(
    name="validate",
    help="Ejecuta controles independientes y conciliaciones técnicas.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(validate_app, name="validate")

contracts_app = typer.Typer(
    name="contracts",
    help="Descubre y examina perfiles contractuales instalados.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(contracts_app, name="contracts")

inputs_app = typer.Typer(
    name="inputs",
    help="Inventaría e importa insumos operacionales al layout canónico.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(inputs_app, name="inputs")

runs_app = typer.Typer(
    name="runs",
    help="Lista e inspecciona corridas inmutables selladas.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(runs_app, name="runs")

workspace_app = typer.Typer(
    name="workspace",
    help="Muestra y prepara el workspace operacional externo al repositorio.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(workspace_app, name="workspace")

performance_app = typer.Typer(
    name="performance",
    help="Evalúa o reevalúa performance sin recalcular MA ni DVC.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(performance_app, name="performance")

finalize_app = typer.Typer(
    name="finalize",
    help="Finaliza corridas mediante validación, elegibilidad, publicación y package.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
)
app.add_typer(finalize_app, name="finalize")


def _root_version_callback(value: bool) -> None:
    """Implementa ``ma-dvc --version`` como opción eager."""

    if value:
        console.print(f"{APPLICATION_NAME} {__version_label__}")
        raise typer.Exit()


@app.callback()
def main(
    version_option: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_root_version_callback,
            is_eager=True,
            help="Muestra la versión y finaliza.",
        ),
    ] = False,
) -> None:
    """Punto de entrada del CLI instalable, versionado y verificable."""

    del version_option


@app.command("version")
def version_command(
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Entrega la información de versión como JSON.",
        ),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose",
            "-v",
            help="Incluye información del intérprete y de la plataforma.",
        ),
    ] = False,
) -> None:
    """Muestra la versión instalada de la aplicación."""

    if json_output and verbose:
        raise typer.BadParameter("--json y --verbose no pueden utilizarse simultáneamente.")

    payload = {
        "application": APPLICATION_NAME,
        "title": APPLICATION_TITLE,
        "version": __version_label__,
        "package_version": __version__,
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "executable": sys.executable,
    }

    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if not verbose:
        console.print(f"{APPLICATION_NAME} {__version_label__}")
        return

    table = Table(title=APPLICATION_TITLE, show_header=False, box=None, pad_edge=False)
    table.add_column("Campo", style="bold")
    table.add_column("Valor")
    table.add_row("Aplicación", APPLICATION_NAME)
    table.add_row("Versión", __version_label__)
    table.add_row("Versión de paquete", __version__)
    table.add_row("Python", f"{payload['implementation']} {payload['python']}")
    table.add_row("Plataforma", str(payload["platform"]))
    table.add_row("Ejecutable", str(payload["executable"]))
    console.print(table)


def _parse_stage(value: str | None, *, option_name: str) -> WorkflowStage | None:
    if value is None:
        return None
    try:
        return WorkflowStage(value.strip().lower())
    except ValueError as exc:
        allowed = ", ".join(stage.value for stage in WorkflowStage)
        raise typer.BadParameter(
            f"Etapa inválida para {option_name}: {value!r}. Disponibles: {allowed}."
        ) from exc


def _load_selected_project(
    root: Path | None,
    contract: str | None,
) -> ProjectConfiguration:
    catalog = ContractCatalog.discover(root or Path.cwd())
    contract_path = catalog.resolve(contract)
    return load_project_configuration(catalog.repo_root, contract_path=contract_path)


def _resolved_runs_root(project: ProjectConfiguration, runs_dir: Path | None) -> Path:
    return default_runs_root(project.repo_root, runs_dir)


def _resolved_package_root(project: ProjectConfiguration, output_dir: Path | None) -> Path:
    return default_package_root(project.repo_root, output_dir)


def _resolved_export_root(
    project: ProjectConfiguration,
    period: str,
    run_id: str | None,
    output_dir: Path | None,
) -> Path | None:
    if output_dir is not None:
        return output_dir
    layout = resolve_workspace().prepare()
    parsed = parse_period(period)
    if run_id is None:
        return layout.exports / "v0.3" / parsed.yyyymm
    return layout.exports / "v0.3" / project.contract.contract_id / parsed.yyyymm / run_id


@inputs_app.command("list")
def inputs_list_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz operacional que contiene config, inputs y data.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    contract: Annotated[str | None, typer.Option("--contract")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Muestra rutas esperadas, hashes y faltantes del período."""

    try:
        report = AppFacade(root, contract=contract).input_inventory(
            InputInventoryRequest(period=period)
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Inventario de inputs fallido:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    if json_output:
        typer.echo(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        table = Table(title=f"Inputs operacionales · {report.period}")
        table.add_column("Estado")
        table.add_column("Insumo")
        table.add_column("Destino")
        table.add_column("SHA-256", overflow="fold")
        for item in report.items:
            table.add_row(
                "PASS" if item.exists else "FALTA",
                item.label,
                item.destination,
                item.sha256 or "—",
            )
        console.print(table)
        console.print(f"Raíz: {report.root}")
        console.print(f"Siguiente acción: {report.next_action}")
    raise typer.Exit(code=0 if report.ready else 2)


@inputs_app.command("import")
def inputs_import_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    key: Annotated[str, typer.Option("--key", help="Clave informada por inputs list.")],
    source: Annotated[
        Path,
        typer.Option(
            "--source",
            help="Archivo oficial a incorporar.",
            exists=True,
            file_okay=True,
            dir_okay=False,
            resolve_path=True,
        ),
    ],
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz operacional que contiene config, inputs y data.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    contract: Annotated[str | None, typer.Option("--contract")] = None,
    replace: Annotated[
        bool, typer.Option("--replace", help="Reemplaza solo con confirmación explícita.")
    ] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Incorpora un input por hardlink o copia atómica y conserva su SHA-256."""

    try:
        result = AppFacade(root, contract=contract).import_input(
            InputImportRequest(
                period=period,
                key=key,
                source=str(source),
                replace=replace,
            )
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Importación de input fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    payload = result.to_dict()
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        console.print(f"[bold green]Input incorporado:[/bold green] {result.key}")
        console.print(f"Destino: {result.destination}")
        console.print(f"Modo: {result.mode}")
        console.print(f"SHA-256: {result.sha256}")
        console.print(f"Siguiente acción: {result.inventory.next_action}")


@inputs_app.command("sync")
def inputs_sync_command(
    source_root: Annotated[
        Path,
        typer.Argument(
            help="Raíz fuente que ya contiene data/raw e inputs por período.",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ],
    start_period: Annotated[str, typer.Argument(help="Primer período del rango.")],
    end_period: Annotated[str, typer.Argument(help="Último período del rango.")],
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz operacional destino preparada para CLI/GUI.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    contract: Annotated[str | None, typer.Option("--contract")] = None,
    replace: Annotated[
        bool, typer.Option("--replace", help="Reemplaza destinos distintos de forma explícita.")
    ] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Sincroniza un rango completo preservando layout, hashes e idempotencia."""

    try:
        facade = AppFacade(root, contract=contract)
        payload = facade.sync_inputs(
            InputSyncRequest(
                source_root=source_root,
                start_period=start_period,
                end_period=end_period,
                replace=replace,
            )
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Sincronización de inputs fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        console.print(f"Estado: {payload['status']}")
        imported = payload.get("imported")
        reused = payload.get("reused")
        missing = payload.get("missing")
        if not isinstance(imported, list):
            raise RuntimeError("Respuesta inválida de inputs sync: imported no es una lista.")
        if not isinstance(reused, list):
            raise RuntimeError("Respuesta inválida de inputs sync: reused no es una lista.")
        if not isinstance(missing, list):
            raise RuntimeError("Respuesta inválida de inputs sync: missing no es una lista.")
        console.print(f"Importados: {len(imported)}")
        console.print(f"Reutilizados: {len(reused)}")
        if missing:
            console.print("[bold red]Faltantes:[/bold red]")
            for item in missing:
                console.print(f"- {item}")
    raise typer.Exit(code=0 if payload["status"] == "PASS" else 2)


@contracts_app.command("list")
def contracts_list_command(
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto. Por defecto se detecta automáticamente.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el catálogo en JSON."),
    ] = False,
) -> None:
    """Lista perfiles contractuales mediante la fachada compartida."""

    try:
        rows = AppFacade(root).list_contracts()
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Catálogo contractual fallido:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps([row.to_dict() for row in rows], ensure_ascii=False, indent=2))
    else:
        render_contracts(console, rows)


@contracts_app.command("show")
def contracts_show_command(
    selector: Annotated[
        str,
        typer.Argument(help="contract_id, nombre de TOML o ruta del perfil."),
    ],
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el perfil en JSON."),
    ] = False,
) -> None:
    """Muestra un perfil contractual mediante la fachada compartida."""

    try:
        detail = AppFacade(root, contract=selector).contract_detail(selector)
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Perfil contractual fallido:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(detail.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_contract_detail(console, detail)


@app.command("plan")
def plan_command(
    period: Annotated[
        str,
        typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM."),
    ],
    contract: Annotated[
        str | None,
        typer.Option(
            "--contract",
            help="contract_id o ruta TOML. Default: contrato productivo.",
        ),
    ] = None,
    from_stage: Annotated[
        str | None,
        typer.Option("--from", help="Primera etapa incluida."),
    ] = None,
    to_stage: Annotated[
        str | None,
        typer.Option("--to", help="Última etapa incluida."),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el plan en JSON."),
    ] = False,
) -> None:
    """Construye el plan mensual sin ejecutar etapas."""

    try:
        facade = AppFacade(root, contract=contract)
        plan = facade.plan(
            PlanRequest(
                period=period,
                from_stage=_parse_stage(from_stage, option_name="--from"),
                to_stage=_parse_stage(to_stage, option_name="--to"),
                capture_output=json_output,
            )
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Plan fallido:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(plan.cli_payload(), ensure_ascii=False, indent=2))
    else:
        render_plan(console, plan)
    raise typer.Exit(code=0 if plan.passed else 2)


@app.command("run")
def run_command(
    period: Annotated[
        str,
        typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM."),
    ],
    contract: Annotated[
        str | None,
        typer.Option(
            "--contract",
            help="contract_id o ruta TOML. Default: contrato productivo.",
        ),
    ] = None,
    from_stage: Annotated[
        str | None,
        typer.Option("--from", help="Primera etapa incluida."),
    ] = None,
    to_stage: Annotated[
        str | None,
        typer.Option("--to", help="Última etapa incluida."),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Muestra y valida sin ejecutar."),
    ] = False,
    resume: Annotated[
        bool,
        typer.Option(
            "--resume",
            help="Crea una nueva corrida y continúa desde la etapa fallida de la última corrida.",
        ),
    ] = False,
    force: Annotated[
        bool,
        typer.Option("--force", help="Recalcula el rango dentro de la corrida nueva."),
    ] = False,
    parent_run: Annotated[
        str | None,
        typer.Option(
            "--parent-run",
            help="Corrida padre verificada para una ejecución parcial o reanudación.",
        ),
    ] = None,
    snapshot_mode: Annotated[
        SnapshotMode,
        typer.Option(
            "--snapshot-mode",
            help="content_store inmoviliza insumos; reference crea una corrida no publicable.",
        ),
    ] = SnapshotMode.CONTENT_STORE,
    allow_dirty: Annotated[
        bool,
        typer.Option(
            "--allow-dirty",
            help="Permite código pendiente, pero la corrida quedará no publicable.",
        ),
    ] = False,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    in_place: Annotated[
        bool,
        typer.Option(
            "--in-place",
            help="Modo transitorio que escribe en data/ y reports/. No es publicable.",
        ),
    ] = False,
    log_level: Annotated[
        str,
        typer.Option("--log-level", help="DEBUG, INFO, WARNING o ERROR."),
    ] = "INFO",
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el resultado en JSON."),
    ] = False,
) -> None:
    """Ejecuta un período usando la fachada común de aplicación."""

    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            event_sink=None if json_output else RichEventSink(console),
        )
        result = facade.run(
            RunRequest(
                period=period,
                from_stage=_parse_stage(from_stage, option_name="--from"),
                to_stage=_parse_stage(to_stage, option_name="--to"),
                dry_run=dry_run,
                resume=resume,
                force=force,
                parent_run_id=parent_run,
                snapshot_mode=snapshot_mode,
                allow_dirty=allow_dirty,
                in_place=in_place,
                log_level=log_level,
                capture_output=json_output,
            )
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Ejecución fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(result.cli_payload(), ensure_ascii=False, indent=2))
    else:
        render_run(console, result)
    raise typer.Exit(code=result.exit_code)


@app.command("run-range")
def run_range_command(
    start_period: Annotated[str, typer.Argument(help="Primer período del rango.")],
    end_period: Annotated[str, typer.Argument(help="Último período del rango.")],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    resume: Annotated[
        bool,
        typer.Option("--resume", help="Reanuda un batch sin repetir meses completos."),
    ] = False,
    batch_id: Annotated[
        str | None,
        typer.Option("--batch", help="batch_id explícito a reanudar."),
    ] = None,
    continue_on_error: Annotated[
        bool,
        typer.Option("--continue-on-error", help="Continúa con meses posteriores al fallar."),
    ] = False,
    snapshot_mode: Annotated[
        SnapshotMode,
        typer.Option(
            "--snapshot-mode",
            help="content_store inmoviliza insumos; reference no es publicable.",
        ),
    ] = SnapshotMode.CONTENT_STORE,
    allow_dirty: Annotated[
        bool,
        typer.Option("--allow-dirty", help="Permite código pendiente; no será publicable."),
    ] = False,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    log_level: Annotated[
        str,
        typer.Option("--log-level", help="DEBUG, INFO, WARNING o ERROR."),
    ] = "INFO",
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Ejecuta períodos consecutivos y reanuda batches sin repetir meses completos."""

    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            event_sink=None if json_output else RichEventSink(console),
        )
        result = facade.run_range(
            RunRangeRequest(
                start_period=start_period,
                end_period=end_period,
                resume=resume,
                batch_id=batch_id,
                continue_on_error=continue_on_error,
                snapshot_mode=snapshot_mode,
                allow_dirty=allow_dirty,
                log_level=log_level,
                capture_output=json_output,
            )
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Ejecución de rango fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_range(console, result)
    raise typer.Exit(code=0 if result.passed else 2)


@validate_app.command("run")
def validate_run_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    run_id: Annotated[str, typer.Option("--run", help="run_id sellado a validar.")],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el registro económico en JSON."),
    ] = False,
) -> None:
    """Registra la validación económica sin mezclar performance ni publicación."""

    try:
        project = _load_selected_project(root, contract)
        lifecycle = LifecycleService(
            project,
            runs_root=_resolved_runs_root(project, runs_dir),
        )
        stored = lifecycle.economic_validation(
            parse_period(period).yyyymm,
            run_id,
            reuse_equivalent=True,
        )
        lifecycle.snapshot(parse_period(period).yyyymm, run_id, reuse_equivalent=True)
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Validación económica fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    payload = {
        "status": stored.record.status.value,
        "record": stored.record.model_dump(mode="json"),
        "path": stored.path.as_posix(),
        "sha256": stored.sha256,
        "reused": stored.reused,
    }
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        style = "bold green" if stored.record.status.value == "PASS" else "bold red"
        console.print(
            f"[{style}]Validación económica {stored.record.status.value}[/{style}] · "
            f"{stored.record.run_id}"
        )
        console.print("Performance: SEPARADA · use ma-dvc performance assess")
        console.print(f"Registro: {stored.path}")
        if stored.record.reasons:
            console.print(f"Bloqueos: {list(stored.record.reasons)}")
    raise typer.Exit(code=0 if stored.record.status.value == "PASS" else 2)


@validate_app.command("excel-ma")
def validate_excel_ma_command(
    period: Annotated[
        str,
        typer.Argument(
            help="Período a validar en formato YYYY-MM, YYYYMM o YYMM.",
        ),
    ],
    contract: Annotated[
        str | None,
        typer.Option(
            "--contract",
            help="contract_id o ruta TOML. Default: contrato productivo.",
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto. Por defecto se detecta automáticamente.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    tolerance: Annotated[
        float,
        typer.Option(
            "--tolerance",
            min=0.0,
            help="Tolerancia absoluta para PCi, MAi y PrecioEnergía.",
        ),
    ] = 1e-9,
    mai_dir: Annotated[
        Path | None,
        typer.Option(
            "--mai-dir",
            help=(
                "Directorio alternativo con CSV MAi Python para controles "
                "sin reemplazar salidas productivas."
            ),
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    keep_workbook: Annotated[
        Path | None,
        typer.Option(
            "--keep-workbook",
            help="Conserva el workbook temporal de control en la ruta indicada.",
            file_okay=True,
            dir_okay=False,
            resolve_path=True,
        ),
    ] = None,
    output_json: Annotated[
        Path | None,
        typer.Option(
            "--output-json",
            help="Guarda el informe de validación en JSON.",
            file_okay=True,
            dir_okay=False,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Imprime el informe en JSON.",
        ),
    ] = False,
) -> None:
    """Compara el motor Python con las fórmulas históricas de Excel."""

    try:
        project = _load_selected_project(root, contract)
        report = validate_excel_ma(
            project,
            period,
            tolerance=tolerance,
            output_json=output_json,
            keep_workbook=keep_workbook,
            mai_dir=mai_dir,
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps(
                    {"status": "FAIL", "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            console.print(f"[bold red]Validación Excel MA fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    payload = report.as_dict()

    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        raise typer.Exit(code=0 if report.passed else 2)

    style = "bold green" if report.passed else "bold red"
    console.print(
        f"[{style}]Excel MA {'PASS' if report.passed else 'FAIL'}[/{style}] · {report.period}"
    )
    table = Table(title="Paridad Python / Excel")
    table.add_column("Zona")
    table.add_column("Filas", justify="right")
    table.add_column("Δ PCi máx.", justify="right")
    table.add_column("Δ MAi máx.", justify="right")
    table.add_column("Δ Precio máx.", justify="right")
    table.add_column("Estado", justify="center")

    for zone in report.zones:
        zone_style = "green" if zone.passed else "red"
        table.add_row(
            zone.zone.upper(),
            f"{zone.rows_compared:,}",
            f"{zone.max_abs_pci_delta:.3e}",
            f"{zone.max_abs_mai_delta:.3e}",
            f"{zone.max_abs_price_delta:.3e}",
            f"[{zone_style}]{'PASS' if zone.passed else 'FAIL'}[/{zone_style}]",
        )

    console.print(table)
    raise typer.Exit(code=0 if report.passed else 2)


@app.command("export")
def export_command(
    period: Annotated[
        str,
        typer.Argument(help="Período a exportar en formato YYYY-MM, YYYYMM o YYMM."),
    ],
    contract: Annotated[
        str | None,
        typer.Option(
            "--contract",
            help="contract_id o ruta TOML. Default: contrato productivo.",
        ),
    ] = None,
    schema: Annotated[
        str,
        typer.Option(
            "--schema",
            help="Esquema de compatibilidad; actualmente se admite únicamente v0.3.",
        ),
    ] = "v0.3",
    run_id: Annotated[
        str | None,
        typer.Option(
            "--run",
            help="run_id VALIDATED y verificado que origina la exportación oficial.",
        ),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    in_place: Annotated[
        bool,
        typer.Option(
            "--in-place",
            help=(
                "Modo transitorio: exporta desde data/processed y reports. "
                "No es apto para publicación oficial."
            ),
        ),
    ] = False,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto. Por defecto se detecta automáticamente.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            help=(
                "Directorio alternativo. Por defecto: exports/v0.3/<contract>/<period>/<run_id>."
            ),
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el informe de exportación en JSON."),
    ] = False,
) -> None:
    """Exporta artefactos v2 sin recálculo a un layout histórico verificable."""

    if schema.lower() != "v0.3":
        raise typer.BadParameter(
            "Solo se admite --schema v0.3. La salida productiva principal es v2."
        )
    if run_id is not None and in_place:
        raise typer.BadParameter("--run y --in-place son excluyentes.")
    if run_id is None and not in_place:
        raise typer.BadParameter(
            "La exportación oficial exige --run <run_id>. Use --in-place solo para "
            "compatibilidad transitoria no publicable."
        )

    try:
        project = _load_selected_project(root, contract)
        if run_id is not None:
            result = export_run_v03(
                project,
                period,
                run_id,
                runs_root=_resolved_runs_root(project, runs_dir),
                output_dir=_resolved_export_root(project, period, run_id, output_dir),
            )
            payload = result.model_dump(mode="json")
            if json_output:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
                return
            console.print(
                f"[bold green]Exportación PASS[/bold green] · "
                f"{result.manifest.period} · {result.manifest.target_schema}"
            )
            console.print(f"Corrida: {result.manifest.run_id}")
            console.print(f"Destino: {result.destination}")
            table = Table(title="Artefactos exportados")
            table.add_column("Artefacto")
            table.add_column("Filas", justify="right")
            table.add_column("SHA-256")
            for manifest_artifact in result.manifest.artifacts:
                table.add_row(
                    manifest_artifact.artifact,
                    f"{manifest_artifact.rows:,}",
                    manifest_artifact.output_sha256[:16],
                )
            console.print(table)
            return

        report = export_v03(
            project.repo_root,
            period,
            output_dir=_resolved_export_root(project, period, None, output_dir),
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps(
                    {"status": "FAIL", "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            console.print(f"[bold red]Exportación fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    payload = report.as_dict()
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    console.print(
        f"[bold yellow]Exportación transitoria PASS[/bold yellow] · "
        f"{report.period} · {report.schema}"
    )
    table = Table(title="Artefactos exportados")
    table.add_column("Artefacto")
    table.add_column("Filas", justify="right")
    table.add_column("Salida")
    for exported_artifact in report.artifacts:
        table.add_row(
            exported_artifact.artifact, f"{exported_artifact.rows:,}", exported_artifact.output
        )
    console.print(table)


@app.command("publish")
def publish_command(
    period: Annotated[
        str,
        typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM."),
    ],
    run_id: Annotated[
        str,
        typer.Option("--run", help="run_id con elegibilidad vigente que se publicará."),
    ],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el registro de publicación en JSON."),
    ] = False,
) -> None:
    """Publica una corrida elegible sin modificar la corrida original."""

    try:
        project = _load_selected_project(root, contract)
        record, destination = publish_run(
            project,
            period,
            run_id,
            runs_root=_resolved_runs_root(project, runs_dir),
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps(
                    {"status": "FAIL", "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            console.print(f"[bold red]Publicación fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    payload = {
        "status": "PASS",
        "destination": destination.as_posix(),
        "publication": record.model_dump(mode="json"),
    }
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        console.print(
            f"[bold green]Publicación PASS[/bold green] · {record.period} · {record.run_id}"
        )
        console.print(f"Destino: {destination}")


@app.command("package")
def package_command(
    period: Annotated[
        str,
        typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM."),
    ],
    run_id: Annotated[
        str,
        typer.Option("--run", help="run_id ya publicado bajo runs/_published."),
    ],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas/publicaciones. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            help="Destino del único paquete oficial. Default: <workspace>/packages/official.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega resultado y manifest en JSON."),
    ] = False,
) -> None:
    """Genera el único paquete oficial desde una publicación inmutable."""

    try:
        project = _load_selected_project(root, contract)
        result = build_official_package(
            project,
            period,
            run_id,
            runs_root=_resolved_runs_root(project, runs_dir),
            output_dir=_resolved_package_root(project, output_dir),
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps(
                    {"status": "FAIL", "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            console.print(f"[bold red]Paquete oficial fallido:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    payload = {
        "status": "PASS",
        "archive": result.archive.as_posix(),
        "archive_sha256": result.archive_sha256,
        "sidecar": result.sidecar.as_posix(),
        "verification": result.verification.model_dump(mode="json"),
        "package": result.package_manifest.model_dump(mode="json"),
    }
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    console.print(
        f"[bold green]Paquete oficial PASS[/bold green] · "
        f"{result.package_manifest.period} · {result.package_manifest.run_id}"
    )
    console.print(f"ZIP: {result.archive}")
    console.print(f"SHA-256: {result.archive_sha256}")
    console.print(f"Sidecar: {result.sidecar}")


@performance_app.command("assess")
def performance_assess_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    run_id: Annotated[str, typer.Option("--run", help="run_id sellado a evaluar.")],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    reason: Annotated[
        str,
        typer.Option("--reason", help="Motivo auditable de la reevaluación."),
    ] = "manual_reevaluation",
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Reevalúa métricas selladas sin ejecutar etapas económicas."""

    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            event_sink=None if json_output else RichEventSink(console),
        )
        result = facade.assess_performance(
            PerformanceRequest(period=period, run_id=run_id, reason=reason)
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Evaluación de performance fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(result.cli_payload(), ensure_ascii=False, indent=2))
    else:
        render_performance(console, result)
    raise typer.Exit(code=0 if result.passed else 2)


@finalize_app.command("run")
def finalize_run_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    run_id: Annotated[str, typer.Option("--run", help="run_id completo y sellado.")],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            help="Raíz de packages. Default: <workspace>/packages.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Ejecuta verify → validate → eligibility → publish → package → verify."""

    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            package_root=output_dir,
            event_sink=None if json_output else RichEventSink(console),
        )
        result = facade.finalize_run(FinalizeRunRequest(period=period, run_id=run_id))
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Finalización fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_finalize_run(console, result)
    raise typer.Exit(code=0 if result.passed else 2)


@finalize_app.command("range")
def finalize_range_command(
    start_period: Annotated[str, typer.Argument(help="Primer período del rango.")],
    end_period: Annotated[str, typer.Argument(help="Último período del rango.")],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    continue_on_error: Annotated[
        bool,
        typer.Option("--continue-on-error", help="Continúa después de un mes bloqueado."),
    ] = False,
    batch_id: Annotated[
        str | None,
        typer.Option("--batch", help="Usa exactamente las corridas de un batch completo."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            help="Raíz de packages. Default: <workspace>/packages.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Finaliza las corridas seleccionadas de un rango."""

    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            package_root=output_dir,
            event_sink=None if json_output else RichEventSink(console),
        )
        result = facade.finalize_range(
            FinalizeRangeRequest(
                start_period=start_period,
                end_period=end_period,
                continue_on_error=continue_on_error,
                batch_id=batch_id,
            )
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Finalización de rango fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_finalize_range(console, result)
    raise typer.Exit(code=0 if result.passed else 2)


@app.command("verify")
def verify_command(
    target: Annotated[
        Path,
        typer.Argument(
            help="Carpeta de corrida, publicación, exportación v0.3 o paquete ZIP.",
            exists=True,
            resolve_path=True,
        ),
    ],
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto para contexto local.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el informe en JSON."),
    ] = False,
) -> None:
    """Verifica corridas, publicaciones, exportaciones y paquetes ZIP."""

    try:
        report = verify_target(target, repo_root=root)
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps(
                    {"status": "FAIL", "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            console.print(f"[bold red]Verificación fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2))
    else:
        style = "bold green" if report.passed else "bold red"
        console.print(f"[{style}]Verificación {report.status}[/{style}] · {report.target}")
        console.print(
            f"Archivos comprobados: {report.checked_files} · bytes: {report.checked_bytes:,}"
        )
        if report.missing_files:
            console.print(f"Faltantes: {list(report.missing_files)}")
        if report.mismatched_files:
            console.print(f"Hashes distintos: {list(report.mismatched_files)}")
        if report.unsafe_paths:
            console.print(f"Rutas inseguras: {list(report.unsafe_paths)}")
        if report.unexpected_files:
            console.print(f"Archivos inesperados: {list(report.unexpected_files)}")
        if report.warnings:
            console.print(f"Advertencias: {list(report.warnings)}")
        if report.errors:
            console.print(f"Errores: {list(report.errors)}")
    raise typer.Exit(code=0 if report.passed else 2)


@app.command("doctor")
def doctor_command(
    period: Annotated[
        str,
        typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM."),
    ],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option(
            "--runs-dir",
            help="Raíz de corridas. Default: <workspace>/runs.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    minimum_free_gib: Annotated[
        float,
        typer.Option(
            "--minimum-free-gib",
            min=0.0,
            help="Umbral mínimo adicional de espacio libre.",
        ),
    ] = 10.0,
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el diagnóstico en JSON."),
    ] = False,
) -> None:
    """Diagnostica Git, insumos, filesystem y espacio para snapshots."""

    try:
        facade = AppFacade(root, contract=contract, runs_root=runs_dir)
        report = facade.doctor(DoctorRequest(period=period, minimum_free_gib=minimum_free_gib))
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Doctor falló:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_doctor(console, report)
    raise typer.Exit(code=0 if report.passed else 2)


@runs_app.command("list")
def runs_list_command(
    period: Annotated[
        str | None,
        typer.Argument(help="Período opcional YYYY-MM, YYYYMM o YYMM."),
    ] = None,
    start_period: Annotated[
        str | None,
        typer.Option("--from", help="Primer período de un rango de consulta."),
    ] = None,
    end_period: Annotated[
        str | None,
        typer.Option("--to", help="Último período de un rango de consulta."),
    ] = None,
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option("--runs-dir", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            help="Raíz de packages. Default: <workspace>/packages.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option("--root", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Lista corridas con estado humano, aliases y artefactos principales."""

    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            package_root=output_dir,
        )
        rows = facade.list_runs(
            RunListRequest(period=period, start_period=start_period, end_period=end_period)
        )
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Catálogo fallido:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps([row.to_dict() for row in rows], ensure_ascii=False, indent=2))
    else:
        render_runs(console, facade.contract_id, rows)


@runs_app.command("show")
def runs_show_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    run_id: Annotated[
        str,
        typer.Option("--run", help="run_id o alias latest/current/published."),
    ],
    contract: Annotated[
        str | None,
        typer.Option("--contract", help="contract_id o ruta TOML."),
    ] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option("--runs-dir", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option("--root", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Muestra una corrida y sus rutas principales resolviendo aliases."""

    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            package_root=output_dir,
        )
        entry = facade.show_run(RunSelectionRequest(period=period, selector=run_id))
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Consulta fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(entry.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_run_detail(console, entry)


@runs_app.command("use")
def runs_use_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    run_id: Annotated[
        str,
        typer.Option("--run", help="run_id o alias a seleccionar como current."),
    ],
    contract: Annotated[str | None, typer.Option("--contract")] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option("--runs-dir", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option("--root", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Selecciona explícitamente la corrida current sin crear symlinks."""

    try:
        facade = AppFacade(root, contract=contract, runs_root=runs_dir)
        index = facade.select_current(RunSelectionRequest(period=period, selector=run_id))
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Selección fallida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(index.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_alias_index(console, index)


@runs_app.command("open")
def runs_open_command(
    period: Annotated[str, typer.Argument(help="Período YYYY-MM, YYYYMM o YYMM.")],
    run_id: Annotated[
        str,
        typer.Option("--run", help="run_id o alias latest/current/published."),
    ] = "current",
    artifact: Annotated[
        str,
        typer.Option(
            "--artifact",
            help="run, folder, manifest, technical, official, publication, package, dvc o cne.",
        ),
    ] = "folder",
    contract: Annotated[str | None, typer.Option("--contract")] = None,
    runs_dir: Annotated[
        Path | None,
        typer.Option("--runs-dir", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option("--root", file_okay=False, dir_okay=True, resolve_path=True),
    ] = None,
    reveal_only: Annotated[
        bool,
        typer.Option("--reveal-only", help="Solo imprime la ruta; no abre el sistema."),
    ] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Localiza y abre un artefacto sin navegar manualmente por directorios."""

    allowed = {
        "run",
        "folder",
        "manifest",
        "technical",
        "official",
        "publication",
        "package",
        "dvc",
        "cne",
    }
    if artifact not in allowed:
        raise typer.BadParameter(
            f"Artefacto inválido: {artifact!r}. Disponibles: {sorted(allowed)}"
        )
    try:
        facade = AppFacade(
            root,
            contract=contract,
            runs_root=runs_dir,
            package_root=output_dir,
        )
        located = facade.locate_artifact(
            ArtifactRequest(period=period, selector=run_id, artifact=artifact)
        )
        if not reveal_only and not json_output:
            open_path(Path(located.path))
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]No fue posible abrir el artefacto:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    payload = {"status": "PASS", **located.to_dict()}
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        console.print(located.path)


@workspace_app.command("show")
def workspace_show_command(
    workspace_root: Annotated[
        Path | None,
        typer.Option(
            "--path",
            help=f"Raíz explícita; por defecto usa {WORKSPACE_ENV} o la convención del sistema.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    prepare: Annotated[
        bool,
        typer.Option("--prepare", help="Crea las carpetas y valida escritura atómica."),
    ] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Muestra el workspace que utilizarán las operaciones por defecto."""

    try:
        workspace = AppFacade.workspace_view(workspace_root, prepare=prepare)
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Workspace fallido:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    payload = {"status": "PASS", **workspace.to_dict()}
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        render_workspace(console, workspace)


@config_app.command("check")
def config_check_command(
    root: Annotated[
        Path | None,
        typer.Option(
            "--root",
            help="Raíz del proyecto. Por defecto se detecta desde el directorio actual.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    contract: Annotated[
        str | None,
        typer.Option(
            "--contract",
            help="contract_id o ruta TOML. Default: contrato productivo.",
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el informe completo en JSON."),
    ] = False,
) -> None:
    """Valida el contrato, las referencias y la compatibilidad de ejecución."""

    try:
        report = AppFacade(root, contract=contract).configuration()
    except (MaDvcError, OSError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2)
            )
        else:
            console.print(f"[bold red]Configuración inválida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    if json_output:
        typer.echo(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        render_configuration(console, report)
    raise typer.Exit(code=0 if report.passed else 2)
