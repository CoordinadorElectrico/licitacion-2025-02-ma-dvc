"""Interfaz de consola principal del proyecto MA/DVC."""

from __future__ import annotations

import json
import platform
import sys
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from ._version import __version__, __version_label__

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
