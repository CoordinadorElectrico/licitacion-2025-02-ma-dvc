"""Contexto mínimo y reproducible de una ejecución."""

from __future__ import annotations

import os
import platform
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..domain.period import Period, parse_period


def utc_now() -> datetime:
    """Devuelve la hora actual consciente de zona en UTC."""

    return datetime.now(UTC)


def utc_now_iso() -> str:
    """Timestamp UTC ISO 8601 con precisión de segundos."""

    return utc_now().isoformat(timespec="seconds")


def build_run_id(
    period: str | Period,
    *,
    instant: datetime | None = None,
    revision: str | None = None,
) -> str:
    """Construye un identificador legible y ordenable de ejecución."""

    parsed = parse_period(period)
    moment = (instant or utc_now()).astimezone(UTC)
    timestamp = moment.strftime("%Y%m%dT%H%M%SZ")
    suffix = f"-{revision.strip()}" if revision and revision.strip() else ""
    return f"{parsed.yyyymm}-{timestamp}{suffix}"


@dataclass(frozen=True, slots=True)
class RunContext:
    """Metadatos mínimos de una corrida antes de introducir runs inmutables."""

    run_id: str
    period: str
    started_at_utc: str
    project_root: str
    application_version: str
    git_revision: str | None
    operator: str
    hostname: str
    platform: str

    @classmethod
    def create(
        cls,
        period: str | Period,
        *,
        project_root: Path,
        application_version: str,
        git_revision: str | None = None,
        instant: datetime | None = None,
    ) -> RunContext:
        parsed = parse_period(period)
        moment = (instant or utc_now()).astimezone(UTC)
        return cls(
            run_id=build_run_id(parsed, instant=moment, revision=git_revision),
            period=parsed.yyyymm,
            started_at_utc=moment.isoformat(timespec="seconds"),
            project_root=project_root.resolve().as_posix(),
            application_version=application_version,
            git_revision=git_revision,
            operator=os.environ.get("USERNAME") or os.environ.get("USER") or "unknown",
            hostname=socket.gethostname(),
            platform=platform.platform(),
        )

    def to_dict(self) -> dict[str, str | None]:
        return {
            "run_id": self.run_id,
            "period": self.period,
            "started_at_utc": self.started_at_utc,
            "project_root": self.project_root,
            "application_version": self.application_version,
            "git_revision": self.git_revision,
            "operator": self.operator,
            "hostname": self.hostname,
            "platform": self.platform,
        }


__all__ = ["RunContext", "build_run_id", "utc_now", "utc_now_iso"]
