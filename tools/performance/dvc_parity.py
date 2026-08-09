"""Comparación económica exacta de DVC entre una referencia y un candidato."""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from tools.performance.common import JSONValue, atomic_write_json, utc_now_iso

_DVC_TOKENS = (
    "dvc",
    "diferenciadevalorizaciondelcontrato",
    "diferenciavalorizacioncontrato",
)

_PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")


def _period_tokens(period: str | None) -> tuple[str, ...]:
    if period is None:
        return ()
    match = _PERIOD_RE.fullmatch(period.strip())
    if match is None:
        raise ValueError("El período debe usar YYYY-MM o YYYYMM.")
    year = match.group("y")
    month = match.group("m")
    if not 1 <= int(month) <= 12:
        raise ValueError(f"Mes inválido en período: {period}.")
    return (f"{year}{month}", f"{year[2:]}{month}")


def _matches_period(path: Path, tokens: tuple[str, ...]) -> bool:
    if not tokens:
        return True
    normalized = _normalize(path.as_posix())
    return any(token in normalized for token in tokens)


@dataclass(frozen=True)
class DVCCandidate:
    file: str
    column: str
    normalized_column: str
    row_count: int
    numeric_count: int
    total: Decimal

    def to_json(self) -> dict[str, JSONValue]:
        return {
            "file": self.file,
            "column": self.column,
            "normalized_column": self.normalized_column,
            "row_count": self.row_count,
            "numeric_count": self.numeric_count,
            "total": format(self.total, "f"),
        }


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_value = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]+", "", ascii_value.casefold())


def _is_dvc_column(column: str) -> bool:
    normalized = _normalize(column)
    return any(token in normalized for token in _DVC_TOKENS)


def _decode_csv(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("utf-8", data, 0, 1, f"No se pudo decodificar {path}")


def _delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample[:8192], delimiters=";,\t|").delimiter
    except csv.Error:
        counts = {item: sample.count(item) for item in (";", ",", "\t", "|")}
        return max(counts, key=counts.__getitem__)


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None

    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace("\u00a0", "").replace(" ", "")
    text = re.sub(r"(?i)(usd|us\$|\$)", "", text)

    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(".", "").replace(",", ".")

    try:
        parsed = Decimal(text)
    except InvalidOperation:
        return None
    return -parsed if negative else parsed


def _scan_csv(root: Path, path: Path) -> list[DVCCandidate]:
    text = _decode_csv(path)
    reader = csv.DictReader(text.splitlines(), delimiter=_delimiter(text))
    if reader.fieldnames is None:
        return []
    columns = [column for column in reader.fieldnames if _is_dvc_column(column)]
    if not columns:
        return []

    totals = {column: Decimal("0") for column in columns}
    numeric_counts = {column: 0 for column in columns}
    row_count = 0
    for row in reader:
        row_count += 1
        for column in columns:
            parsed = _decimal(row.get(column))
            if parsed is not None:
                totals[column] += parsed
                numeric_counts[column] += 1

    relative = path.relative_to(root).as_posix()
    return [
        DVCCandidate(
            file=relative,
            column=column,
            normalized_column=_normalize(column),
            row_count=row_count,
            numeric_count=numeric_counts[column],
            total=totals[column],
        )
        for column in columns
        if numeric_counts[column] > 0
    ]


def _walk_json(node: object, *, path: str = "$") -> list[tuple[str, Decimal]]:
    found: list[tuple[str, Decimal]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            current = f"{path}.{key}"
            if _is_dvc_column(str(key)):
                parsed = _decimal(value)
                if parsed is not None:
                    found.append((current, parsed))
            found.extend(_walk_json(value, path=current))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(_walk_json(value, path=f"{path}[{index}]"))
    return found


def _scan_json(root: Path, path: Path) -> list[DVCCandidate]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    relative = path.relative_to(root).as_posix()
    return [
        DVCCandidate(
            file=relative,
            column=json_path,
            normalized_column=_normalize(json_path),
            row_count=1,
            numeric_count=1,
            total=total,
        )
        for json_path, total in _walk_json(payload)
    ]


def discover_dvc(root: Path, *, period: str | None = None) -> list[DVCCandidate]:
    """Descubre posibles totales DVC, opcionalmente acotados a un período."""

    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        raise NotADirectoryError(f"No existe el directorio DVC: {resolved}")

    period_tokens = _period_tokens(period)
    candidates: list[DVCCandidate] = []
    for path in sorted(item for item in resolved.rglob("*") if item.is_file()):
        relative = path.relative_to(resolved)
        if not _matches_period(relative, period_tokens):
            continue
        suffix = path.suffix.casefold()
        if suffix == ".csv":
            candidates.extend(_scan_csv(resolved, path))
        elif suffix == ".json":
            candidates.extend(_scan_json(resolved, path))
    return candidates


def _selector(candidate: DVCCandidate) -> str:
    return f"{candidate.file}::{candidate.column}"


def _candidate_rank(candidate: DVCCandidate) -> tuple[int, int, str]:
    normalized_path = _normalize(candidate.file)
    normalized_column = candidate.normalized_column
    score = 0
    if any(token in normalized_path for token in ("resumen", "summary", "total", "mensual")):
        score += 100
    if any(token in normalized_path for token in ("detalle", "detail", "horario", "hourly")):
        score -= 100
    if normalized_column in {"dvc", "dvcusd", "dvctotal", "dvctotalusd", "montodvcusd"}:
        score += 80
    if "dvc" in normalized_path:
        score += 30
    if candidate.numeric_count <= 10:
        score += 20
    return (score, -candidate.numeric_count, candidate.file)


def _select(
    candidates: list[DVCCandidate],
    *,
    selector: str | None,
    side: str,
) -> DVCCandidate:
    if selector is not None:
        selected = [candidate for candidate in candidates if _selector(candidate) == selector]
        if len(selected) != 1:
            raise ValueError(f"Selector {side} no encontrado de forma única: {selector!r}.")
        return selected[0]

    nonzero = [candidate for candidate in candidates if candidate.total != 0]
    if not nonzero:
        raise ValueError(f"No se encontró ningún candidato DVC no nulo para {side}.")
    ranked = sorted(nonzero, key=_candidate_rank, reverse=True)
    if len(ranked) == 1:
        return ranked[0]
    if _candidate_rank(ranked[0])[:2] == _candidate_rank(ranked[1])[:2]:
        raise ValueError(
            f"Selección DVC ambigua para {side}. Use RUTA::COLUMNA informado "
            "por el comando discover."
        )
    return ranked[0]


def discovery_payload(root: Path, *, period: str | None = None) -> dict[str, JSONValue]:
    candidates = discover_dvc(root, period=period)
    return {
        "schema_version": 1,
        "created_at_utc": utc_now_iso(),
        "root": str(root.expanduser().resolve()),
        "period": period,
        "candidate_count": len(candidates),
        "candidates": [
            candidate.to_json() | {"selector": _selector(candidate)} for candidate in candidates
        ],
    }


def compare_dvc(
    *,
    baseline_root: Path,
    candidate_root: Path,
    baseline_selector: str | None,
    candidate_selector: str | None,
    absolute_tolerance: Decimal,
    relative_tolerance: Decimal,
    period: str | None = None,
) -> dict[str, JSONValue]:
    baseline = _select(
        discover_dvc(baseline_root, period=period),
        selector=baseline_selector,
        side="baseline",
    )
    candidate = _select(
        discover_dvc(candidate_root, period=period),
        selector=candidate_selector,
        side="candidate",
    )
    difference = candidate.total - baseline.total
    absolute_difference = abs(difference)
    denominator = abs(baseline.total)
    relative_difference = (
        absolute_difference / denominator
        if denominator != 0
        else (Decimal("0") if absolute_difference == 0 else Decimal("Infinity"))
    )
    passed = absolute_difference <= absolute_tolerance and relative_difference <= relative_tolerance

    return {
        "schema_version": 1,
        "created_at_utc": utc_now_iso(),
        "period": period,
        "status": "PASS" if passed else "FAIL",
        "baseline": baseline.to_json() | {"selector": _selector(baseline)},
        "candidate": candidate.to_json() | {"selector": _selector(candidate)},
        "difference_usd": format(difference, "f"),
        "absolute_difference_usd": format(absolute_difference, "f"),
        "relative_difference": format(relative_difference, "f"),
        "thresholds": {
            "absolute_tolerance_usd": format(absolute_tolerance, "f"),
            "relative_tolerance": format(relative_tolerance, "f"),
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Descubre y compara totales DVC.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover = subparsers.add_parser("discover")
    discover.add_argument("root", type=Path)
    discover.add_argument("--period")
    discover.add_argument("--output", type=Path, required=True)

    compare = subparsers.add_parser("compare")
    compare.add_argument("--baseline-root", type=Path, required=True)
    compare.add_argument("--candidate-root", type=Path, required=True)
    compare.add_argument("--baseline-selector")
    compare.add_argument("--candidate-selector")
    compare.add_argument("--absolute-tolerance-usd", default="0")
    compare.add_argument("--relative-tolerance", default="0")
    compare.add_argument("--period")
    compare.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    arguments = build_parser().parse_args()
    output = arguments.output.expanduser().resolve()
    if arguments.command == "discover":
        payload = discovery_payload(arguments.root, period=arguments.period)
        atomic_write_json(output, payload)
        print(f"Candidatos DVC: {payload['candidate_count']} · {output}")
        return 0

    payload = compare_dvc(
        baseline_root=arguments.baseline_root,
        candidate_root=arguments.candidate_root,
        baseline_selector=arguments.baseline_selector,
        candidate_selector=arguments.candidate_selector,
        absolute_tolerance=Decimal(str(arguments.absolute_tolerance_usd)),
        relative_tolerance=Decimal(str(arguments.relative_tolerance)),
        period=arguments.period,
    )
    atomic_write_json(output, payload)
    print(
        f"{payload['status']}: paridad DVC · diferencia={payload['difference_usd']} USD · {output}"
    )
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
