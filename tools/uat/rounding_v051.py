"""Compara corridas antiguas/nuevas sin exigir igualdad económica entre metodologías."""

from __future__ import annotations

import argparse
import csv
import json
import tomllib
from decimal import ROUND_HALF_UP, Decimal
from itertools import zip_longest
from pathlib import Path
from typing import Any

from licitacion_2025_02.domain.runs import RunManifest
from licitacion_2025_02.infrastructure.hashing import sha256_file

Q = Decimal("0.001")
ZERO = Decimal("0")
TOLERANCE = Decimal("0.000000001")


def _round(value: Decimal) -> Decimal:
    return value.quantize(Q, rounding=ROUND_HALF_UP)


def _json(path: Path) -> dict[str, Any]:
    result = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(result, dict):
        raise ValueError(f"Se esperaba un objeto JSON: {path.name}")
    return result


def _manifest(root: Path) -> RunManifest:
    payload = root / "run_manifest.json"
    expected = (root / "run_manifest.sha256").read_text(encoding="utf-8").split()[0]
    if sha256_file(payload) != expected:
        raise ValueError("Manifest no coincide con su sidecar.")
    result = RunManifest.model_validate(_json(payload))
    if not result.sealed or not result.complete:
        raise ValueError("La corrida debe estar completa y sellada.")
    return result


def _file(root: Path, manifest: RunManifest, name: str) -> Path:
    candidates = [
        record
        for record in manifest.files
        if record.stored_path and Path(record.stored_path).name == name
    ]
    if len(candidates) != 1:
        raise ValueError(f"Artefacto ambiguo o ausente: {name}; coincidencias={len(candidates)}")
    record = candidates[0]
    path = root / str(record.stored_path)
    if not path.resolve().is_relative_to(root.resolve()) or sha256_file(path) != record.sha256:
        raise ValueError(f"Artefacto no íntegro: {name}")
    return path


def _ma(root: Path, manifest: RunManifest) -> dict[tuple[str, str], dict[str, str]]:
    result = {}
    for zone in ("z2", "z3"):
        path = _file(root, manifest, f"mai_15min__{zone}__{manifest.period}.csv")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream, delimiter=";"):
                key = (row["zona"], row["intervalo_operacional"])
                if key in result:
                    raise ValueError(f"MA duplicado: {key}")
                result[key] = row
    return result


def compare(old_root: Path, new_root: Path) -> dict[str, Any]:
    old, new = _manifest(old_root), _manifest(new_root)
    if old.period != new.period or old.contract_id != new.contract_id or old.run_id == new.run_id:
        raise ValueError("Se requieren dos corridas distintas del mismo contrato y período.")
    new_summary = _json(_file(new_root, new, f"mai_15min__{new.period}__resumen.json"))
    pc = new_summary["price_calculation"]
    if pc.get("rounding", {}).get("policy_id") != "cne_parameters_3dp_v1":
        raise ValueError("La corrida nueva no usó el perfil de redondeo v0.5.1.")
    old_summary = _json(_file(old_root, old, f"mai_15min__{old.period}__resumen.json"))
    if (
        old_summary["price_calculation"].get("rounding", {}).get("policy_id")
        == "cne_parameters_3dp_v1"
    ):
        raise ValueError("La referencia debe ser anterior al nuevo redondeo.")

    def data_hashes(manifest: RunManifest) -> dict[str, str]:
        return {
            record.logical_path: record.sha256
            for record in manifest.files
            if str(record.role) == "input"
            and Path(record.logical_path).suffix.lower() in {".csv", ".xlsx", ".xlsm"}
            and "templates/" not in record.logical_path
        }

    if not data_hashes(old) or data_hashes(old) != data_hashes(new):
        raise ValueError(
            "Los hashes de insumos de ambas corridas no coinciden. No atribuir el delta solo al redondeo."
        )

    def mean(window: dict[str, Any]) -> Decimal:
        values = [Decimal(str(value)) for value in window["values"]]
        if len(values) != 6:
            raise ValueError("La ventana CPI no tiene las seis observaciones requeridas.")
        return sum(values, ZERO) / Decimal(len(values))

    base, monthly = (
        _round(mean(pc["index_2_base_window"])),
        _round(mean(pc["index_2_current_window"])),
    )
    expected_price = _round(Decimal(str(pc["price_base_usd_mwh"])) * monthly / base)
    if (
        Decimal(str(pc["index_2_base"])),
        Decimal(str(pc["index_2_current"])),
        Decimal(str(pc["price_energy_usd_mwh"])),
    ) != (base, monthly, expected_price):
        raise ValueError("La indexación no coincide con el cálculo independiente a tres decimales.")
    contract_paths = list((new_root / "inputs/effective/config/contracts").glob("*.toml"))
    if len(contract_paths) != 1:
        raise ValueError("No se identifica un único contrato efectivo de la corrida.")
    contract = tomllib.loads(contract_paths[0].read_text(encoding="utf-8"))
    if (
        Decimal(str(contract["indexation"]["coefficient_a1"])) != 0
        or Decimal(str(contract["indexation"]["coefficient_a2"])) != 1
    ):
        raise ValueError("El comparador independiente está acotado a a1=0 y a2=1.")
    pmme = Decimal(str(contract["ma"]["pmme_usd_mwh"]))
    low_cap, low, high, high_cap = [_round(pmme * Decimal(x)) for x in ("0.3", "0.5", "1.5", "1.7")]
    left, right = _ma(old_root, old), _ma(new_root, new)
    if not left or set(left) != set(right):
        raise ValueError("Las llaves MA difieren entre ambas corridas.")
    changed_bands = 0
    for key, row in right.items():
        before = left[key]
        cmg = Decimal(row["cmg_usd_mwh"])
        if cmg != Decimal(before["cmg_usd_mwh"]):
            raise ValueError(f"CMg distinto: {key}")
        pci = (
            high_cap
            if cmg > high_cap
            else cmg
            if cmg >= high
            else expected_price
            if cmg > low
            else cmg
            if cmg >= low_cap
            else low_cap
        )
        if (
            Decimal(row["pci_usd_mwh"]) != pci
            or Decimal(row["mai_usd_mwh"]) != pci - expected_price
        ):
            raise ValueError(f"MA distinto del oráculo independiente: {key}")
        changed_bands += row["banda_ma"] != before["banda_ma"]
    old_path = _file(old_root, old, f"dvc_15min__{old.period}.csv")
    new_path = _file(new_root, new, f"dvc_15min__{new.period}.csv")
    totals = {zone: {"old": ZERO, "new": ZERO, "explained": ZERO} for zone in ("Z2", "Z3")}
    rows_count = 0
    with (
        old_path.open(encoding="utf-8-sig", newline="") as a,
        new_path.open(encoding="utf-8-sig", newline="") as b,
    ):
        for before, after in zip_longest(
            csv.DictReader(a, delimiter=";"), csv.DictReader(b, delimiter=";")
        ):
            if before is None or after is None:
                raise ValueError("Los DVC tienen distinto número de filas.")
            keys = ("zona", "intervalo_operacional", "barra_punto_compra")
            if any(before[k] != after[k] for k in keys):
                raise ValueError(
                    "Llaves u orden DVC diferentes; comparación detenida, no se mezclan filas."
                )
            energy_fields = (
                "energia_punto_compra_kwh",
                "factor_modulacion",
                "energia_equivalente_mwh",
            )
            if any(Decimal(before[k]) != Decimal(after[k]) for k in energy_fields):
                raise ValueError("Cambió energía o modulación, fuera del alcance de redondeo.")
            key = (after["zona"], after["intervalo_operacional"])
            e = Decimal(after["energia_equivalente_mwh"])
            old_ma, new_ma = Decimal(left[key]["mai_usd_mwh"]), Decimal(right[key]["mai_usd_mwh"])
            old_dvc, new_dvc = Decimal(before["dvc_usd"]), Decimal(after["dvc_usd"])
            if abs(old_dvc - e * old_ma) > TOLERANCE or abs(new_dvc - e * new_ma) > TOLERANCE:
                raise ValueError("DVC distinto de energía por MA en una fila.")
            total = totals[after["zona"]]
            total["old"] += old_dvc
            total["new"] += new_dvc
            total["explained"] += e * (new_ma - old_ma)
            rows_count += 1
    if rows_count == 0:
        raise ValueError("DVC vacío.")
    for zone, total in totals.items():
        residual = total["new"] - total["old"] - total["explained"]
        if abs(residual) > Decimal("0.01"):
            raise ValueError(f"Delta DVC no explicado: {zone}, {residual}")
    return {
        "schema_version": "1.0.0",
        "status": "PASS",
        "kind": "rounding_v051_comparison",
        "meaning": "Parámetros y delta DVC verificados; no exige delta cero ni autoriza republicación.",
        "period": new.period,
        "reference_run_id": old.run_id,
        "new_run_id": new.run_id,
        "new_source_commit": new.git.commit,
        "old_manifest_sha256": sha256_file(old_root / "run_manifest.json"),
        "new_manifest_sha256": sha256_file(new_root / "run_manifest.json"),
        "identical_input_fingerprints": True,
        "index_2_base": str(base),
        "index_2_current": str(monthly),
        "indexed_price": str(expected_price),
        "ma_intervals": len(right),
        "band_changes": changed_bands,
        "dvc_rows": rows_count,
        "totals": {
            zone: {
                **{k: str(v) for k, v in values.items()},
                "delta": str(values["new"] - values["old"]),
            }
            for zone, values in totals.items()
        },
        "delta_total_usd": str(sum((v["new"] - v["old"] for v in totals.values()), ZERO)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-run", type=Path, required=True)
    parser.add_argument("--new-run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = compare(args.old_run.resolve(), args.new_run.resolve())
    except (ValueError, OSError, KeyError) as exc:
        result = {"status": "FAIL", "error": str(exc)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
