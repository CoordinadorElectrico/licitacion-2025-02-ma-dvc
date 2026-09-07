"""Gobierna cambios de presentación y limpiezas no funcionales del template MA."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string, range_boundaries

TEMPLATE = Path("templates/ma/MA_Licitacion2025_02_template.xlsx")
REFERENCE = Path("tests/golden/v0.5.0/template_semantics.json")
APPROVAL = Path("tests/golden/v0.5.1/template_approval.json")

PRESENTATION_ONLY = "presentation_only"
PRESENTATION_PLUS_UNUSED_CLEANUP = "presentation_plus_unused_content_cleanup"

# Celdas de la primera hoja que v0.5.1 escribe o utiliza explícitamente
# al sincronizar la copia operacional del template.
_PROTECTED_MECHANISM_CELLS = {
    "M2",
    "E27",
    "AD6",
    "AD7",
    "AD8",
    "AD9",
    "AD10",
    "AG6",
    "AG7",
    "AG8",
    "AG9",
    "AG10",
    "I29",
    "Q29",
    "W29",
    "I31",
    "C31",
    "I33",
    "C33",
    "I35",
    "C35",
    "I37",
    "Q37",
    "W37",
}

_CELL_OR_RANGE_RE = re.compile(
    r"(?:(?:'(?P<quoted_sheet>[^']+)'|(?P<plain_sheet>[A-Za-z0-9_ .]+))!)?"
    r"(?P<start>\$?[A-Z]{1,3}\$?\d+)"
    r"(?::(?P<end>\$?[A-Z]{1,3}\$?\d+))?",
    re.IGNORECASE,
)


def _value(value: Any) -> Any:
    if isinstance(value, date | datetime | time):
        return {"type": type(value).__name__, "value": value.isoformat()}
    return value


def semantic_content(path: Path) -> dict[str, Any]:
    """Ignora estilos/cachés; conserva hojas, celdas, fórmulas, tablas y nombres."""
    workbook = load_workbook(path, data_only=False, read_only=False)
    try:
        return {
            "sheets": [
                {
                    "name": sheet.title,
                    "cells": {
                        cell.coordinate: {
                            "type": cell.data_type,
                            "value": _value(cell.value),
                        }
                        for row in sheet.iter_rows()
                        for cell in row
                        if cell.value is not None
                    },
                    "tables": {name: sheet.tables[name].ref for name in sorted(sheet.tables)},
                }
                for sheet in workbook.worksheets
            ],
            "defined_names": {
                name: workbook.defined_names[name].attr_text
                for name in sorted(workbook.defined_names)
            },
        }
    finally:
        workbook.close()


def _semantic_json(content: dict[str, Any]) -> str:
    return json.dumps(
        content,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )


def semantic_sha256(path: Path) -> str:
    return hashlib.sha256(_semantic_json(semantic_content(path)).encode("utf-8")).hexdigest()


def _semantic_content_sha256(content: dict[str, Any]) -> str:
    return hashlib.sha256(_semantic_json(content).encode("utf-8")).hexdigest()


def _sheet_map(content: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {sheet["name"]: sheet for sheet in content["sheets"]}


def _normalize_coordinate(value: str) -> str:
    return value.replace("$", "").upper()


def _coordinate_in_range(coordinate: str, start: str, end: str | None) -> bool:
    target = _normalize_coordinate(coordinate)
    start_clean = _normalize_coordinate(start)
    end_clean = _normalize_coordinate(end or start)
    min_col, min_row, max_col, max_row = range_boundaries(f"{start_clean}:{end_clean}")
    if min_col is None or min_row is None or max_col is None or max_row is None:
        return False

    col_letters = re.match(r"[A-Z]+", target)
    row_digits = re.search(r"\d+$", target)
    if col_letters is None or row_digits is None:
        return False

    target_col = column_index_from_string(col_letters.group(0))
    target_row = int(row_digits.group(0))
    return min_col <= target_col <= max_col and min_row <= target_row <= max_row


def _formula_dependencies(
    baseline: dict[str, Any],
    removed: list[dict[str, Any]],
) -> list[dict[str, str]]:
    dependencies: list[dict[str, str]] = []
    removed_by_sheet: dict[str, list[str]] = {}
    for item in removed:
        removed_by_sheet.setdefault(item["sheet"], []).append(item["cell"])

    for formula_sheet in baseline["sheets"]:
        source_sheet = formula_sheet["name"]
        for source_cell, payload in formula_sheet["cells"].items():
            value = payload["value"]
            if payload["type"] != "f":
                continue
            formula = str(value)
            for match in _CELL_OR_RANGE_RE.finditer(formula):
                explicit_sheet = match.group("quoted_sheet") or match.group("plain_sheet")
                target_sheet = explicit_sheet or source_sheet
                if target_sheet not in removed_by_sheet:
                    continue
                for target_cell in removed_by_sheet[target_sheet]:
                    if _coordinate_in_range(
                        target_cell,
                        match.group("start"),
                        match.group("end"),
                    ):
                        dependencies.append(
                            {
                                "formula_sheet": source_sheet,
                                "formula_cell": source_cell,
                                "formula": formula,
                                "target_sheet": target_sheet,
                                "target_cell": target_cell,
                            }
                        )
    return dependencies


def _defined_name_dependencies(
    baseline: dict[str, Any],
    removed: list[dict[str, Any]],
) -> list[dict[str, str]]:
    dependencies: list[dict[str, str]] = []
    removed_by_sheet: dict[str, list[str]] = {}
    for item in removed:
        removed_by_sheet.setdefault(item["sheet"], []).append(item["cell"])

    for name, definition in baseline["defined_names"].items():
        if not definition:
            continue
        for match in _CELL_OR_RANGE_RE.finditer(definition):
            target_sheet = match.group("quoted_sheet") or match.group("plain_sheet")
            if not target_sheet or target_sheet not in removed_by_sheet:
                continue
            for target_cell in removed_by_sheet[target_sheet]:
                if _coordinate_in_range(
                    target_cell,
                    match.group("start"),
                    match.group("end"),
                ):
                    dependencies.append(
                        {
                            "name": name,
                            "definition": definition,
                            "target_sheet": target_sheet,
                            "target_cell": target_cell,
                        }
                    )
    return dependencies


def _diff_semantics(
    baseline: dict[str, Any],
    current: dict[str, Any],
) -> dict[str, Any]:
    baseline_sheets = _sheet_map(baseline)
    current_sheets = _sheet_map(current)
    removed: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    table_changes: list[dict[str, Any]] = []

    for sheet_name in sorted(set(baseline_sheets) | set(current_sheets)):
        before_sheet = baseline_sheets.get(sheet_name)
        after_sheet = current_sheets.get(sheet_name)
        if before_sheet is None or after_sheet is None:
            continue
        before_cells = before_sheet["cells"]
        after_cells = after_sheet["cells"]
        for coordinate in sorted(set(before_cells) - set(after_cells)):
            removed.append(
                {
                    "sheet": sheet_name,
                    "cell": coordinate,
                    "before": before_cells[coordinate],
                }
            )
        for coordinate in sorted(set(after_cells) - set(before_cells)):
            added.append(
                {
                    "sheet": sheet_name,
                    "cell": coordinate,
                    "after": after_cells[coordinate],
                }
            )
        for coordinate in sorted(set(before_cells) & set(after_cells)):
            if before_cells[coordinate] != after_cells[coordinate]:
                changed.append(
                    {
                        "sheet": sheet_name,
                        "cell": coordinate,
                        "before": before_cells[coordinate],
                        "after": after_cells[coordinate],
                    }
                )
        if before_sheet["tables"] != after_sheet["tables"]:
            table_changes.append(
                {
                    "sheet": sheet_name,
                    "before": before_sheet["tables"],
                    "after": after_sheet["tables"],
                }
            )

    removed_formulas = [item for item in removed if item["before"]["type"] == "f"]
    protected_removed = [
        item
        for item in removed
        if item["sheet"] == "Mecanismo_Ajuste_Precios"
        and item["cell"] in _PROTECTED_MECHANISM_CELLS
    ]
    formula_dependencies = _formula_dependencies(baseline, removed)
    name_dependencies = _defined_name_dependencies(baseline, removed)

    return {
        "sheet_order_changed": [sheet["name"] for sheet in baseline["sheets"]]
        != [sheet["name"] for sheet in current["sheets"]],
        "sheet_set_changed": set(baseline_sheets) != set(current_sheets),
        "defined_names_changed": baseline["defined_names"] != current["defined_names"],
        "table_changes": table_changes,
        "removed_cells": removed,
        "added_cells": added,
        "changed_cells": changed,
        "removed_formula_cells": removed_formulas,
        "protected_runtime_cells_removed": protected_removed,
        "formula_dependencies": formula_dependencies,
        "defined_name_dependencies": name_dependencies,
    }


def _load_frozen_baseline(repo: Path, reference: dict[str, Any]) -> dict[str, Any]:
    commit = str(reference["release_commit"])
    spec = f"{commit}:{TEMPLATE.as_posix()}"
    git_executable = shutil.which("git")
    if git_executable is None:
        raise ValueError("Git no está disponible para recuperar el template congelado.")
    try:
        baseline_bytes = subprocess.check_output(  # noqa: S603
            [git_executable, "show", spec],
            cwd=repo,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"No se pudo leer el template congelado {spec}.") from exc

    observed_binary = hashlib.sha256(baseline_bytes).hexdigest()
    if observed_binary != reference["binary_sha256"]:
        raise ValueError(
            "El template histórico recuperado no coincide con el SHA-256 congelado de v0.5.0."
        )

    with tempfile.TemporaryDirectory(prefix="ma-dvc-v051-template-baseline-") as td:
        baseline_path = Path(td) / TEMPLATE.name
        baseline_path.write_bytes(baseline_bytes)
        baseline = semantic_content(baseline_path)

    observed_semantic = _semantic_content_sha256(baseline)
    if observed_semantic != reference["semantic_sha256"]:
        raise ValueError("La semántica histórica recuperada no coincide con el golden v0.5.0.")
    return baseline


def _cleanup_safety(
    baseline: dict[str, Any],
    current: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, bool]]:
    diff = _diff_semantics(baseline, current)
    checks = {
        "at_least_one_cell_removed": bool(diff["removed_cells"]),
        "no_cells_added": not diff["added_cells"],
        "no_existing_cells_changed": not diff["changed_cells"],
        "no_formula_cells_removed": not diff["removed_formula_cells"],
        "no_formula_dependencies": not diff["formula_dependencies"],
        "no_defined_name_dependencies": not diff["defined_name_dependencies"],
        "no_runtime_cells_removed": not diff["protected_runtime_cells_removed"],
        "same_sheet_order": not diff["sheet_order_changed"],
        "same_sheet_set": not diff["sheet_set_changed"],
        "same_defined_names": not diff["defined_names_changed"],
        "same_tables": not diff["table_changes"],
    }
    return diff, checks


def _raise_cleanup_failure(diff: dict[str, Any], checks: dict[str, bool]) -> None:
    failing = [name for name, value in checks.items() if not value]
    if not failing:
        return
    details: list[str] = [f"checks={failing}"]
    if diff["added_cells"]:
        details.append(f"added={len(diff['added_cells'])}")
    if diff["changed_cells"]:
        details.append(f"changed={len(diff['changed_cells'])}")
    if diff["removed_formula_cells"]:
        details.append(
            "removed_formulas="
            + ",".join(f"{x['sheet']}!{x['cell']}" for x in diff["removed_formula_cells"])
        )
    if diff["formula_dependencies"]:
        details.append(
            "formula_dependencies="
            + ",".join(
                f"{x['formula_sheet']}!{x['formula_cell']}->{x['target_sheet']}!{x['target_cell']}"
                for x in diff["formula_dependencies"]
            )
        )
    if diff["defined_name_dependencies"]:
        details.append(
            "defined_name_dependencies="
            + ",".join(
                f"{x['name']}->{x['target_sheet']}!{x['target_cell']}"
                for x in diff["defined_name_dependencies"]
            )
        )
    if diff["protected_runtime_cells_removed"]:
        details.append(
            "protected_runtime_cells="
            + ",".join(f"{x['sheet']}!{x['cell']}" for x in diff["protected_runtime_cells_removed"])
        )
    raise ValueError(
        "La limpieza del template no es demostrablemente no funcional: " + "; ".join(details)
    )


def _register_presentation_only(
    repo: Path,
    reference: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    observed = semantic_sha256(repo / TEMPLATE)
    if observed != reference["semantic_sha256"]:
        raise ValueError("Cambió contenido, fórmulas o estructura: no es un cambio solo estético.")
    return {
        "schema_version": "1.1.0",
        "path": TEMPLATE.as_posix(),
        "baseline_sha256": reference["binary_sha256"],
        "current_sha256": hashlib.sha256((repo / TEMPLATE).read_bytes()).hexdigest(),
        "semantic_sha256": observed,
        "scope": PRESENTATION_ONLY,
        "reason": reason,
    }


def _register_cleanup(
    repo: Path,
    reference: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    baseline = _load_frozen_baseline(repo, reference)
    current = semantic_content(repo / TEMPLATE)
    diff, checks = _cleanup_safety(baseline, current)
    _raise_cleanup_failure(diff, checks)

    removed_cells = [
        {
            "sheet": item["sheet"],
            "cell": item["cell"],
            "type": item["before"]["type"],
            "value": item["before"]["value"],
        }
        for item in diff["removed_cells"]
    ]
    return {
        "schema_version": "1.1.0",
        "path": TEMPLATE.as_posix(),
        "baseline_sha256": reference["binary_sha256"],
        "current_sha256": hashlib.sha256((repo / TEMPLATE).read_bytes()).hexdigest(),
        "baseline_semantic_sha256": reference["semantic_sha256"],
        "semantic_sha256": _semantic_content_sha256(current),
        "scope": PRESENTATION_PLUS_UNUSED_CLEANUP,
        "reason": reason,
        "removed_cells_count": len(removed_cells),
        "removed_cells": removed_cells,
        "safety_checks": checks,
        "baseline_semantic_content": baseline,
    }


def register(
    repo: Path,
    reason: str,
    *,
    scope: str = PRESENTATION_ONLY,
) -> dict[str, Any]:
    reference = json.loads((repo / REFERENCE).read_text(encoding="utf-8"))
    if not reason.strip():
        raise ValueError("La justificación no puede estar vacía.")
    if scope == PRESENTATION_ONLY:
        result = _register_presentation_only(repo, reference, reason)
    elif scope == PRESENTATION_PLUS_UNUSED_CLEANUP:
        result = _register_cleanup(repo, reference, reason)
    else:
        raise ValueError(f"Scope no soportado: {scope}")
    (repo / APPROVAL).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return result


def validate_cleanup_approval(
    repo: Path,
    approved: dict[str, Any],
    frozen: dict[str, Any],
) -> dict[str, Any]:
    baseline = approved.get("baseline_semantic_content")
    if not isinstance(baseline, dict):
        raise ValueError("Falta baseline_semantic_content en la aprobación.")
    if _semantic_content_sha256(baseline) != frozen["semantic_sha256"]:
        raise ValueError("El baseline semántico embebido no coincide con v0.5.0.")
    current = semantic_content(repo / TEMPLATE)
    diff, checks = _cleanup_safety(baseline, current)
    _raise_cleanup_failure(diff, checks)
    removed_cells = [
        {
            "sheet": item["sheet"],
            "cell": item["cell"],
            "type": item["before"]["type"],
            "value": item["before"]["value"],
        }
        for item in diff["removed_cells"]
    ]
    if removed_cells != approved.get("removed_cells"):
        raise ValueError("Las celdas eliminadas ya no coinciden con la aprobación registrada.")
    if approved.get("removed_cells_count") != len(removed_cells):
        raise ValueError("removed_cells_count no coincide con la aprobación.")
    if approved.get("safety_checks") != checks:
        raise ValueError("Los safety_checks ya no coinciden.")
    observed_semantic = _semantic_content_sha256(current)
    if observed_semantic != approved.get("semantic_sha256"):
        raise ValueError("La semántica actual no coincide con la aprobación.")
    return {
        "status": "PASS",
        "removed_cells_count": len(removed_cells),
        "semantic_sha256": observed_semantic,
        "safety_checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--reason", required=True)
    parser.add_argument(
        "--scope",
        choices=(PRESENTATION_ONLY, PRESENTATION_PLUS_UNUSED_CLEANUP),
        default=PRESENTATION_ONLY,
    )
    args = parser.parse_args()
    try:
        result = register(
            args.repo.resolve(),
            args.reason,
            scope=args.scope,
        )
    except (
        ValueError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        parser.exit(1, f"ERROR: {exc}\n")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
