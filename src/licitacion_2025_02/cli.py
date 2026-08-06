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
from .application.configuration_validation import validate_project_configuration
from .application.excel_ma_validation import validate_excel_ma
from .application.legacy_export import export_v03
from .application.project_configuration import load_project_configuration
from .domain.errors import MaDvcError

APPLICATION_NAME = "ma-dvc"
APPLICATION_TITLE = "MA/DVC · Licitación de Suministro 2025/02"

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
    """Punto de entrada del CLI.

    Los comandos operativos se incorporarán progresivamente en las fases
    posteriores de ``plan0.4``. Esta fase establece una interfaz instalable,
    versionada y verificable.
    """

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


@validate_app.command("excel-ma")
def validate_excel_ma_command(
    period: Annotated[
        str,
        typer.Argument(
            help="Período a validar en formato YYYY-MM, YYYYMM o YYMM.",
        ),
    ],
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
        project = load_project_configuration(root or Path.cwd())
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
    schema: Annotated[
        str,
        typer.Option(
            "--schema",
            help="Esquema de compatibilidad. En v0.4.0 se admite únicamente v0.3.",
        ),
    ] = "v0.3",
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
            help="Directorio de salida. Default: exports/v0.3/YYYYMM.",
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
    """Exporta artefactos canónicos a un esquema histórico explícito."""

    if schema.lower() != "v0.3":
        raise typer.BadParameter(
            "Solo se admite --schema v0.3. La salida productiva principal es v2."
        )

    try:
        project = load_project_configuration(root or Path.cwd())
        report = export_v03(
            project.repo_root,
            period,
            output_dir=output_dir,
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

    console.print(f"[bold green]Exportación PASS[/bold green] · {report.period} · {report.schema}")
    table = Table(title="Artefactos exportados")
    table.add_column("Artefacto")
    table.add_column("Filas", justify="right")
    table.add_column("Salida")
    for artifact in report.artifacts:
        table.add_row(artifact.artifact, f"{artifact.rows:,}", artifact.output)
    console.print(table)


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
        Path | None,
        typer.Option(
            "--contract",
            help="Override de la configuración contractual TOML.",
            file_okay=True,
            dir_okay=False,
            resolve_path=True,
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Entrega el informe completo en JSON."),
    ] = False,
) -> None:
    """Valida configuración, hashes, vigencias y cobertura del contrato."""

    try:
        report = validate_project_configuration(root, contract_path=contract)
    except (MaDvcError, ValueError) as exc:
        if json_output:
            typer.echo(
                json.dumps(
                    {"status": "FAIL", "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            console.print(f"[bold red]Configuración inválida:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    if json_output:
        typer.echo(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        raise typer.Exit(code=0 if report.passed else 2)

    status_style = {"PASS": "bold green", "WARNING": "bold yellow", "FAIL": "bold red"}
    console.print(
        f"[{status_style[report.status]}]Configuración {report.status}[/{status_style[report.status]}] "
        f"· {report.contract_id}"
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

    checks_table = Table(title="Controles", show_lines=False)
    checks_table.add_column("Estado", justify="center")
    checks_table.add_column("Control")
    checks_table.add_column("Resultado")
    for check in report.checks:
        checks_table.add_row(
            f"[{status_style[check.status]}]{check.status}[/{status_style[check.status]}]",
            check.check_id,
            check.message,
        )
    console.print(checks_table)
    raise typer.Exit(code=0 if report.passed else 2)
