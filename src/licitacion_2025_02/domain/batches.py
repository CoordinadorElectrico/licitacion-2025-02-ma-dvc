"""Contratos tipados para ejecución y finalización de rangos mensuales."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .period import Period, parse_period
from .runs import SnapshotMode


class StrictBatchModel(BaseModel):
    """Base estricta e inmutable para manifests operacionales de rango."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class BatchStatus(StrEnum):
    PLANNED = "PLANNED"
    RUNNING = "RUNNING"
    PARTIAL = "PARTIAL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class BatchPeriodStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class BatchPeriodRecord(StrictBatchModel):
    """Checkpoint de un período perteneciente a un batch."""

    period: str = Field(pattern=r"^\d{6}$")
    status: BatchPeriodStatus = BatchPeriodStatus.PENDING
    attempts: int = Field(default=0, ge=0)
    run_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    started_at_utc: str | None = None
    finished_at_utc: str | None = None
    reused: bool = False
    error: str | None = None
    next_action: str = Field(default="run", min_length=1)

    @model_validator(mode="after")
    def validate_state(self) -> Self:
        if self.status == BatchPeriodStatus.PENDING:
            if self.run_id is not None or self.error is not None:
                raise ValueError("Un período PENDING no puede registrar corrida ni error.")
        elif self.status == BatchPeriodStatus.RUNNING:
            if self.started_at_utc is None or self.attempts < 1:
                raise ValueError("Un período RUNNING requiere inicio y al menos un intento.")
        elif self.status == BatchPeriodStatus.COMPLETED:
            if self.run_id is None or self.finished_at_utc is None or self.error is not None:
                raise ValueError(
                    "Un período COMPLETED requiere corrida, término y ausencia de error."
                )
        elif self.status == BatchPeriodStatus.FAILED and (
            self.finished_at_utc is None or not self.error
        ):
            raise ValueError("Un período FAILED requiere término y error.")
        return self


class BatchManifest(StrictBatchModel):
    """Manifest mutable por reemplazo atómico hasta completar el rango."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    batch_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    start_period: str = Field(pattern=r"^\d{6}$")
    end_period: str = Field(pattern=r"^\d{6}$")
    created_at_utc: str = Field(min_length=1)
    updated_at_utc: str = Field(min_length=1)
    status: BatchStatus
    revision: int = Field(ge=0)
    sealed: bool = False
    continue_on_error: bool = False
    snapshot_mode: SnapshotMode = SnapshotMode.CONTENT_STORE
    allow_dirty: bool = False
    application_version: str = Field(min_length=1)
    git_commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,64}$")
    periods: tuple[BatchPeriodRecord, ...]

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        first = parse_period(self.start_period)
        last = parse_period(self.end_period)
        if first > last:
            raise ValueError("El período inicial no puede ser posterior al final.")
        expected: list[str] = []
        current = first
        while current <= last:
            expected.append(current.yyyymm)
            current = current.shift(1)
        observed = [item.period for item in self.periods]
        if observed != expected:
            raise ValueError(
                "Los checkpoints del batch deben cubrir el rango completo y en orden cronológico."
            )
        statuses = {item.status for item in self.periods}
        if self.sealed and statuses != {BatchPeriodStatus.COMPLETED}:
            raise ValueError("Un batch sellado debe tener todos sus períodos COMPLETED.")
        if self.status == BatchStatus.COMPLETED and not self.sealed:
            raise ValueError("Un batch COMPLETED debe estar sellado.")
        if self.status == BatchStatus.COMPLETED and statuses != {BatchPeriodStatus.COMPLETED}:
            raise ValueError("Un batch COMPLETED debe tener todos sus períodos completos.")
        return self

    def record_for(self, period: str | Period) -> BatchPeriodRecord:
        selected = parse_period(period).yyyymm
        for item in self.periods:
            if item.period == selected:
                return item
        raise KeyError(f"El período {selected} no pertenece al batch {self.batch_id}.")


class RunAliasIndex(StrictBatchModel):
    """Índice JSON portable de aliases operacionales de un período."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    updated_at_utc: str = Field(min_length=1)
    latest: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    current: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    published: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class RangePeriodIndex(StrictBatchModel):
    """Entrada mensual de un índice consolidado de finalización."""

    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    status: Literal["PASS", "FAIL", "BLOCKED"]
    publication_path: str | None = None
    package_name: str | None = None
    package_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    dvc_z2_usd: str | None = None
    dvc_z3_usd: str | None = None
    dvc_total_usd: str | None = None
    energia_equivalente_z2_mwh: str | None = None
    energia_equivalente_z3_mwh: str | None = None
    energia_equivalente_total_mwh: str | None = None


class RangePackageManifest(StrictBatchModel):
    """Manifest autocontenido del índice/package de un rango finalizado."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    range_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    start_period: str = Field(pattern=r"^\d{6}$")
    end_period: str = Field(pattern=r"^\d{6}$")
    batch_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    generated_at_utc: str = Field(min_length=1)
    application_version: str = Field(min_length=1)
    git_commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,64}$")
    status: Literal["PASS", "FAIL"]
    periods: tuple[RangePeriodIndex, ...]
    summary_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    cne_summary_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


__all__ = [
    "BatchManifest",
    "BatchPeriodRecord",
    "BatchPeriodStatus",
    "BatchStatus",
    "RangePackageManifest",
    "RangePeriodIndex",
    "RunAliasIndex",
]
