"""Diagnóstico previo para corridas inmutables."""

from __future__ import annotations

import os
import platform
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..domain.period import Period, parse_period
from ..infrastructure.run_repository import RunRepository
from ..infrastructure.runtime_encoding import runtime_encoding_report
from ..infrastructure.system_info import collect_git_metadata
from .monthly_workflow import MonthlyWorkflowBuilder
from .performance_gate import load_performance_budget
from .project_configuration import ProjectConfiguration

CheckStatus = Literal["PASS", "WARNING", "FAIL"]


@dataclass(frozen=True, slots=True)
class DoctorCheck:
    check_id: str
    status: CheckStatus
    message: str
    details: dict[str, object] | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "check_id": self.check_id,
            "status": self.status,
            "message": self.message,
            "details": self.details,
        }


@dataclass(frozen=True, slots=True)
class DoctorReport:
    status: CheckStatus
    contract_id: str
    period: str
    checks: tuple[DoctorCheck, ...]

    @property
    def passed(self) -> bool:
        return self.status != "FAIL"

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": "1.0.0",
            "status": self.status,
            "contract_id": self.contract_id,
            "period": self.period,
            "checks": [check.to_dict() for check in self.checks],
        }


def _hardlink_check(root: Path) -> DoctorCheck:
    root.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=".doctor-", dir=root))
    source = temporary_dir / "source.txt"
    target = temporary_dir / "target.txt"
    try:
        source.write_text("hardlink-check\n", encoding="utf-8", newline="\n")
        try:
            os.link(source, target)
        except OSError as exc:
            return DoctorCheck(
                check_id="filesystem.hardlink",
                status="WARNING",
                message=(
                    "El filesystem no permitió hardlinks; las corridas usarán copias "
                    "verificadas y ocuparán más espacio."
                ),
                details={"error": str(exc)},
            )
        return DoctorCheck(
            check_id="filesystem.hardlink",
            status="PASS",
            message="El filesystem admite hardlinks para materialización deduplicada.",
        )
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)


def run_doctor(
    project: ProjectConfiguration,
    period: str | Period,
    *,
    runs_root: Path | None = None,
    minimum_free_gib: float = 10.0,
) -> DoctorReport:
    """Comprueba entorno, insumos y capacidad de snapshot antes de ejecutar."""

    parsed = parse_period(period)
    repository = RunRepository(project.repo_root, runs_root)
    builder = MonthlyWorkflowBuilder(project, parsed)
    checks: list[DoctorCheck] = []

    python_version = platform.python_version()
    checks.append(
        DoctorCheck(
            check_id="runtime.python",
            status="PASS" if platform.python_version_tuple()[:2] == ("3", "12") else "FAIL",
            message=(
                f"Python {python_version} compatible."
                if platform.python_version_tuple()[:2] == ("3", "12")
                else f"Se requiere Python 3.12; se detectó {python_version}."
            ),
        )
    )

    encoding = runtime_encoding_report()
    checks.append(
        DoctorCheck(
            check_id="runtime.encoding",
            status="PASS" if encoding.passed else "FAIL",
            message=(
                "Runtime UTF-8 estricto disponible para consola y procesos hijos."
                if encoding.passed
                else "El runtime no cumple la política UTF-8 estricta."
            ),
            details=encoding.to_dict(),
        )
    )

    workspace_external = not repository.runs_root.is_relative_to(project.repo_root.resolve())
    checks.append(
        DoctorCheck(
            check_id="workspace.location",
            status="PASS" if workspace_external else "WARNING",
            message=(
                "El workspace operacional está separado del repositorio."
                if workspace_external
                else (
                    "La raíz de corridas está dentro del repositorio; se admite solo por "
                    "compatibilidad explícita y no es el default productivo."
                )
            ),
            details={"runs_root": repository.runs_root.as_posix()},
        )
    )

    git = collect_git_metadata(project.repo_root)
    if not git.available:
        git_status: CheckStatus = "WARNING"
        git_message = "Git no está disponible; la corrida no podrá ser publicable."
    elif git.dirty:
        git_status = "WARNING"
        git_message = "El working tree contiene cambios; use una base limpia para publicar."
    else:
        git_status = "PASS"
        git_message = f"Git limpio en commit {git.short_commit}."
    checks.append(
        DoctorCheck(
            check_id="source.git",
            status=git_status,
            message=git_message,
            details=git.model_dump(mode="json"),
        )
    )

    missing = tuple(path.as_posix() for path in builder.paths.external_inputs if not path.is_file())
    checks.append(
        DoctorCheck(
            check_id="inputs.required",
            status="FAIL" if missing else "PASS",
            message=(
                f"Faltan {len(missing)} insumos requeridos."
                if missing
                else "Todos los insumos externos requeridos están disponibles."
            ),
            details={"missing": list(missing)},
        )
    )

    existing_inputs = tuple(path for path in builder.paths.external_inputs if path.is_file())
    input_bytes = sum(path.stat().st_size for path in existing_inputs)
    repository.runs_root.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(repository.runs_root).free
    gib = 1024**3
    conservative_required = max(
        int(minimum_free_gib * gib),
        int(input_bytes * 1.75) + 2 * gib,
    )
    free_status: CheckStatus = "PASS" if free_bytes >= conservative_required else "FAIL"
    checks.append(
        DoctorCheck(
            check_id="filesystem.free_space",
            status=free_status,
            message=(
                "Espacio libre suficiente para el snapshot conservador."
                if free_status == "PASS"
                else "Espacio libre insuficiente para inmovilizar los insumos."
            ),
            details={
                "runs_root": repository.runs_root.as_posix(),
                "input_bytes": input_bytes,
                "free_bytes": free_bytes,
                "conservative_required_bytes": conservative_required,
            },
        )
    )
    checks.append(_hardlink_check(repository.runs_root))

    performance_path = project.repo_root / "config" / "performance" / "budgets.toml"
    try:
        budget = load_performance_budget(performance_path)
        performance_status: CheckStatus = "PASS"
        performance_message = f"Presupuesto de rendimiento {budget.budget_id} disponible."
    except (OSError, ValueError) as exc:
        performance_status = "FAIL"
        performance_message = f"Presupuesto de rendimiento inválido o ausente: {exc}"
    checks.append(
        DoctorCheck(
            check_id="performance.budget",
            status=performance_status,
            message=performance_message,
            details={"path": performance_path.as_posix()},
        )
    )

    sample_run_path = repository.paths(
        project.contract.contract_id,
        parsed.yyyymm,
        f"{parsed.yyyymm}-YYYYMMDDTHHMMSSZ-abcdef123456",
    ).run_dir
    if os.name == "nt" and len(str(sample_run_path)) >= 220:
        path_status: CheckStatus = "WARNING"
        path_message = (
            "La ruta estimada de corrida se aproxima al límite histórico de Windows; "
            "considere un --runs-dir más corto."
        )
    else:
        path_status = "PASS"
        path_message = "La longitud estimada de rutas es segura."
    checks.append(
        DoctorCheck(
            check_id="filesystem.path_length",
            status=path_status,
            message=path_message,
            details={
                "sample_path": sample_run_path.as_posix(),
                "characters": len(str(sample_run_path)),
            },
        )
    )

    try:
        probe = repository.runs_root / ".doctor-write-probe"
        probe.write_text("ok\n", encoding="utf-8", newline="\n")
        probe.unlink()
        write_status: CheckStatus = "PASS"
        write_message = "La raíz de corridas permite escritura atómica."
    except OSError as exc:
        write_status = "FAIL"
        write_message = f"No se puede escribir en la raíz de corridas: {exc}"
    checks.append(
        DoctorCheck(
            check_id="filesystem.write",
            status=write_status,
            message=write_message,
        )
    )

    if any(check.status == "FAIL" for check in checks):
        status: CheckStatus = "FAIL"
    elif any(check.status == "WARNING" for check in checks):
        status = "WARNING"
    else:
        status = "PASS"
    return DoctorReport(
        status=status,
        contract_id=project.contract.contract_id,
        period=parsed.yyyymm,
        checks=tuple(checks),
    )


__all__ = ["DoctorCheck", "DoctorReport", "run_doctor"]
