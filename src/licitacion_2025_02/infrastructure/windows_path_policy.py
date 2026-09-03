"""Presupuesto preventivo de rutas Windows para corrida, publicación y package."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

WINDOWS_CLASSIC_PATH_LIMIT = 259
MINIMUM_PATH_MARGIN = 12
_STAGING_SAMPLE = ".p.12345678"

_LONGEST_RUN_RELATIVE_TEMPLATE = (
    "intermediate/data/processed/{period}/dvc/"
    "retiros_asignados_15min/"
    "retiros_asignados_15min__{period}__grupos_incompletos.csv"
)


@dataclass(frozen=True, slots=True)
class WindowsPathCandidate:
    """Ruta proyectada para una operación sensible a MAX_PATH."""

    kind: str
    path: Path

    @property
    def characters(self) -> int:
        return len(str(self.path))


@dataclass(frozen=True, slots=True)
class WindowsPathBudget:
    """Resultado consolidado del presupuesto de longitud de rutas."""

    limit: int
    minimum_margin: int
    candidates: tuple[WindowsPathCandidate, ...]
    limiting: WindowsPathCandidate

    @property
    def longest_path(self) -> int:
        return self.limiting.characters

    @property
    def margin(self) -> int:
        return self.limit - self.longest_path

    @property
    def safe(self) -> bool:
        return self.margin >= self.minimum_margin

    @property
    def detail(self) -> str:
        status = "segura" if self.safe else "demasiado larga"
        return (
            f"Proyección máxima {self.longest_path} caracteres "
            f"({self.limiting.kind}); margen {self.margin} respecto de "
            f"{self.limit}. Ruta {status}: {self.limiting.path}"
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "limit": self.limit,
            "minimum_margin": self.minimum_margin,
            "longest_path": self.longest_path,
            "margin": self.margin,
            "safe": self.safe,
            "limiting_kind": self.limiting.kind,
            "limiting_path": self.limiting.path.as_posix(),
            "candidates": [
                {
                    "kind": candidate.kind,
                    "path": candidate.path.as_posix(),
                    "characters": candidate.characters,
                }
                for candidate in self.candidates
            ],
        }


def sample_run_id(period: str) -> str:
    """Genera un run_id conservador con la longitud de producción."""

    return f"{period}-YYYYMMDDTHHMMSSZ-abcdef123456"


def assess_windows_path_budget(
    *,
    runs_root: Path,
    package_root: Path,
    contract_id: str,
    period: str,
    run_id: str | None = None,
) -> WindowsPathBudget:
    """Proyecta rutas reales de run, publicación, staging y package."""

    normalized_period = period.strip()
    normalized_contract = contract_id.strip()
    normalized_run = (run_id or sample_run_id(normalized_period)).strip()
    relative = Path(_LONGEST_RUN_RELATIVE_TEMPLATE.format(period=normalized_period))
    runs = runs_root.expanduser().resolve()
    packages = package_root.expanduser().resolve()

    package_name = f"MA_DVC__{normalized_contract}__{normalized_period}__{normalized_run}.zip"
    opened_dir = f"MA_DVC__{normalized_contract}__{normalized_period}__{normalized_run}"
    official_name = f"Informe_Oficial_MA_DVC__{normalized_contract}__{normalized_period}.xlsx"

    candidates = (
        WindowsPathCandidate(
            "run",
            runs / normalized_contract / normalized_period / normalized_run / relative,
        ),
        WindowsPathCandidate(
            "publication",
            runs
            / "_published"
            / normalized_contract
            / normalized_period
            / normalized_run
            / relative,
        ),
        WindowsPathCandidate(
            "publication_staging",
            runs / "_published" / "_staging" / _STAGING_SAMPLE / relative,
        ),
        WindowsPathCandidate(
            "package",
            packages / normalized_contract / normalized_period / package_name,
        ),
        WindowsPathCandidate(
            "opened_official_report",
            packages
            / normalized_contract
            / normalized_period
            / "_opened"
            / opened_dir
            / official_name,
        ),
    )
    limiting = max(candidates, key=lambda candidate: candidate.characters)
    return WindowsPathBudget(
        limit=WINDOWS_CLASSIC_PATH_LIMIT,
        minimum_margin=MINIMUM_PATH_MARGIN,
        candidates=candidates,
        limiting=limiting,
    )


__all__ = [
    "MINIMUM_PATH_MARGIN",
    "WINDOWS_CLASSIC_PATH_LIMIT",
    "WindowsPathBudget",
    "WindowsPathCandidate",
    "assess_windows_path_budget",
    "sample_run_id",
]
