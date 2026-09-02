"""Bootstrap de la aplicación Flet de escritorio."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Mapping
from importlib import metadata, resources
from pathlib import Path
from typing import Any

from ...infrastructure.runtime_encoding import bootstrap_runtime_encoding
from .controller import GuiController, OperationAlreadyRunning
from .design_system import PALETTE, build_theme
from .facade_bridge import FacadeBridge, GuiOperation, create_facade
from .routes import GuiRoute, normalize_route
from .shell import ShellCallbacks, build_shell
from .state import GuiState
from .views import ViewCallbacks, build_content

_GUI_RUNTIME_ENCODING = bootstrap_runtime_encoding()


def health_check(root: Path | None = None) -> Mapping[str, Any]:
    project_root = (root or Path.cwd()).resolve()
    try:
        flet_version = metadata.version("flet")
        import flet  # noqa: F401

        flet_status = "PASS"
    except (metadata.PackageNotFoundError, ImportError) as exc:
        flet_version = "not-installed"
        flet_status = f"FAIL: {exc}"
    try:
        from ...application.app_facade import AppFacade  # noqa: F401

        facade_status = "PASS"
    except ImportError as exc:
        facade_status = f"FAIL: {exc}"
    asset = resources.files(__package__).joinpath("assets/brand_mark.svg")
    return {
        "status": "PASS" if flet_status == facade_status == "PASS" and asset.is_file() else "FAIL",
        "flet": {"status": flet_status, "version": flet_version},
        "app_facade": {"status": facade_status},
        "project_root": str(project_root),
        "asset": str(asset),
        "routes": [route.value for route in GuiRoute],
        "cli_preserved": True,
        "subprocess_to_cli": False,
    }


def build_desktop_app(
    page: Any, *, root: Path | None = None, facade: Any | None = None
) -> GuiController:
    import flet as ft

    project_root = (root or Path.cwd()).resolve()
    page.title = "MA/DVC · Licitaciones de suministro"
    page.padding = 0
    page.spacing = 0
    page.bgcolor = PALETTE.surface
    page.theme = build_theme(ft, dark=False)
    page.dark_theme = build_theme(ft, dark=True)
    page.theme_mode = ft.ThemeMode.LIGHT
    try:
        page.window.width = 1440
        page.window.height = 920
        page.window.min_width = 980
        page.window.min_height = 700
    except AttributeError:
        pass

    bridge = FacadeBridge(facade if facade is not None else create_facade(project_root))
    controller = GuiController(
        bridge, initial_state=GuiState(route=normalize_route(getattr(page, "route", "/")))
    )

    background_tasks: set[asyncio.Task[Any]] = set()

    def spawn(factory: Callable[[], Any]) -> None:
        async def runner() -> None:
            try:
                result = factory()
                if asyncio.iscoroutine(result):
                    await result
            except OperationAlreadyRunning as exc:
                page.open(ft.SnackBar(ft.Text(str(exc)))) if hasattr(page, "open") else None
            except Exception as exc:  # la incidencia ya queda registrada por el controlador
                message = f"Operación detenida: {exc}"
                if hasattr(page, "open"):
                    page.open(ft.SnackBar(ft.Text(message)))

        run_task = getattr(page, "run_task", None)
        if callable(run_task):
            run_task(runner)
        else:
            task = asyncio.create_task(runner())
            background_tasks.add(task)
            task.add_done_callback(background_tasks.discard)

    def navigate(route: GuiRoute) -> None:
        go = getattr(page, "go", None)
        if callable(go):
            go(route.value)
        else:
            controller.navigate(route)

    def execute(operation: GuiOperation, payload: Mapping[str, Any]) -> None:
        spawn(lambda: controller.perform(operation, payload))

    async def pick_input_file(requirement: Mapping[str, Any]) -> None:
        raw_extensions = requirement.get("extensions")
        extensions = (
            [str(value).lstrip(".") for value in raw_extensions]
            if isinstance(raw_extensions, (list, tuple))
            else None
        )
        files = await ft.FilePicker().pick_files(
            dialog_title=f"Seleccionar {requirement.get('label') or requirement.get('key')}",
            file_type=ft.FilePickerFileType.CUSTOM if extensions else ft.FilePickerFileType.ANY,
            allowed_extensions=extensions,
            allow_multiple=False,
        )
        if not files:
            return
        source = getattr(files[0], "path", None)
        if not source:
            raise RuntimeError("La selección de archivos local no está disponible en modo web.")
        payload = {
            "period": controller.state.period,
            "key": str(requirement.get("key") or ""),
            "source": str(source),
            "replace": bool(requirement.get("exists", False)),
        }

        if not payload["replace"]:
            await controller.perform(GuiOperation.INPUTS_IMPORT, payload)
            return

        dialog: Any | None = None

        def close_dialog() -> None:
            if dialog is None:
                return
            if hasattr(page, "close"):
                page.close(dialog)
            else:
                dialog.open = False
                page.update()

        def confirm(_: Any) -> None:
            close_dialog()
            spawn(lambda: controller.perform(GuiOperation.INPUTS_IMPORT, payload))

        def cancel(_: Any) -> None:
            close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Confirmar reemplazo"),
            content=ft.Text(
                "Ya existe un archivo distinto en la ruta canónica. "
                "El reemplazo quedará registrado con un nuevo SHA-256."
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=cancel),
                ft.FilledButton("Reemplazar", on_click=confirm),
            ],
        )
        if hasattr(page, "open"):
            page.open(dialog)
        else:
            page.dialog = dialog
            dialog.open = True
            page.update()

    callbacks = ViewCallbacks(
        navigate=navigate,
        execute=execute,
        cancel=controller.request_cancel,
        set_contract=lambda value: controller.set_execution_fields(contract_id=value),
        set_period=lambda value: controller.set_execution_fields(period=value),
        set_end_period=lambda value: controller.set_execution_fields(end_period=value),
        set_force_recalculation=lambda value: controller.set_execution_fields(
            force_recalculation=value
        ),
        set_resume_range=lambda value: controller.set_execution_fields(resume_range=value),
        select_run=controller.select_run,
        set_filter=controller.set_filter,
        set_table_page=controller.set_table_page,
        pick_input=lambda requirement: spawn(lambda: pick_input_file(requirement)),
        refresh_inputs=lambda: spawn(controller.refresh_inputs),
    )

    def render(state: GuiState) -> None:
        page.theme_mode = ft.ThemeMode.DARK if state.dark_mode else ft.ThemeMode.LIGHT
        content = build_content(ft, state, callbacks)
        shell = build_shell(
            ft,
            state,
            content,
            ShellCallbacks(
                navigate=navigate,
                toggle_theme=controller.toggle_theme,
                refresh=lambda: spawn(controller.refresh_dashboard),
            ),
        )
        page.controls.clear()
        page.controls.append(shell)
        page.update()

    def on_route_change(event: Any) -> None:
        controller.navigate(normalize_route(getattr(event, "route", getattr(page, "route", "/"))))

    def on_resize(event: Any) -> None:
        width = int(getattr(event, "width", 0) or getattr(page, "width", 1366) or 1366)
        controller.set_page_width(width)

    page.on_route_change = on_route_change
    if hasattr(page, "on_resized"):
        page.on_resized = on_resize
    elif hasattr(page, "on_resize"):
        page.on_resize = on_resize
    controller.subscribe(render)
    spawn(controller.initialize)
    return controller


def _run_flet(root: Path, *, web: bool = False) -> None:
    import flet as ft

    def target(page: Any) -> None:
        build_desktop_app(page, root=root)

    runner = getattr(ft, "run", None)
    kwargs: dict[str, Any] = {}
    if web:
        app_view = getattr(ft, "AppView", None)
        if app_view is not None:
            kwargs["view"] = app_view.WEB_BROWSER
    if callable(runner):
        runner(target, **kwargs)
    else:  # pragma: no cover - compatibilidad con Flet anterior
        legacy_app: Callable[..., Any] = ft.app
        legacy_app(target=target, **kwargs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aplicación de escritorio MA/DVC")
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="Raíz del proyecto o workspace"
    )
    parser.add_argument(
        "--check", action="store_true", help="Valida dependencias y contratos sin abrir ventana"
    )
    parser.add_argument(
        "--web", action="store_true", help="Abre la misma aplicación en navegador para desarrollo"
    )
    args = parser.parse_args(argv)
    if args.check:
        report = health_check(args.root)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "PASS" else 1
    _run_flet(args.root.resolve(), web=args.web)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
