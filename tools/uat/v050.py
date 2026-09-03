"""Evidencia reproducible para la UAT y release de v0.5.0."""

from __future__ import annotations

import argparse
import json
import struct
import subprocess
import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from licitacion_2025_02._version import __version__
from licitacion_2025_02.application.app_facade import (
    AppFacade,
    InputInventoryRequest,
    RunListRequest,
    RunSelectionRequest,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file


def _png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    signature = b"\x89PNG\r\n\x1a\n"
    if len(data) < 24 or data[:8] != signature or data[12:16] != b"IHDR":
        raise ValueError(f"Captura PNG inválida: {path}")
    return struct.unpack(">II", data[16:24])


def _write(path: Path | None, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path is None:
        print(text, end="")
        return
    destination = path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8", newline="\n")
    print(destination)


def _git(root: Path, *args: str) -> str:
    completed = subprocess.run(  # noqa: S603 - argv Git controlado; sin shell
        ["git", *args],  # noqa: S607 - Git se resuelve intencionalmente desde PATH
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} falló")
    return completed.stdout.strip()


def input_report(root: Path, period: str) -> dict[str, Any]:
    view = AppFacade(root).input_inventory(InputInventoryRequest(period=period))
    return {"schema_version": "1.0.0", "kind": "input_inventory", **view.to_dict()}


def catalog_report(
    root: Path,
    *,
    start_period: str,
    end_period: str,
    runs_root: Path | None = None,
) -> dict[str, Any]:
    facade = AppFacade(root, runs_root=runs_root)
    entries = facade.list_runs(RunListRequest(start_period=start_period, end_period=end_period))
    periods = {entry.period for entry in entries}
    expected: list[str] = []
    from licitacion_2025_02.domain.period import parse_period

    current = parse_period(start_period)
    end = parse_period(end_period)
    while current <= end:
        expected.append(current.yyyymm)
        current = current.shift(1)
    missing = [period for period in expected if period not in periods]
    baseline_checks: list[dict[str, Any]] = []
    baseline_path = root / "tests" / "golden" / "2026S1" / "expected_totals.json"
    if baseline_path.is_file():
        baseline = _read_json_object(baseline_path)
        baseline_periods = baseline.get("periods")
        tolerance_data = baseline.get("tolerances")
        tolerance = Decimal(
            str(tolerance_data.get("dvc_usd_abs", "0.01"))
            if isinstance(tolerance_data, dict)
            else "0.01"
        )
        if isinstance(baseline_periods, dict):
            for period in expected:
                reference = baseline_periods.get(period)
                if not isinstance(reference, dict):
                    continue
                candidates = [entry for entry in entries if entry.period == period]
                selected = next(
                    (entry for entry in candidates if "current" in entry.aliases),
                    candidates[0] if candidates else None,
                )
                expected_dvc = reference.get("dvc_usd")
                expected_total = (
                    expected_dvc.get("total") if isinstance(expected_dvc, dict) else None
                )
                observed_total = selected.dvc_total_usd if selected is not None else None
                delta: Decimal | None = None
                passed = False
                if expected_total is not None and observed_total is not None:
                    delta = Decimal(str(observed_total)) - Decimal(str(expected_total))
                    passed = abs(delta) <= tolerance
                baseline_checks.append(
                    {
                        "period": period,
                        "run_id": selected.run_id if selected is not None else None,
                        "expected_dvc_total_usd": expected_total,
                        "observed_dvc_total_usd": observed_total,
                        "delta_usd": None if delta is None else str(delta),
                        "tolerance_usd": str(tolerance),
                        "status": "PASS" if passed else "FAIL",
                    }
                )
    baseline_passed = all(item["status"] == "PASS" for item in baseline_checks)
    return {
        "schema_version": "1.0.0",
        "kind": "run_catalog",
        "status": "PASS" if not missing and baseline_passed else "FAIL",
        "contract_id": facade.contract_id,
        "start_period": expected[0],
        "end_period": expected[-1],
        "entries": [entry.to_dict() for entry in entries],
        "missing_periods": missing,
        "baseline_checks": baseline_checks,
    }


def compare_runs(
    root: Path,
    *,
    period: str,
    first: str,
    second: str,
    runs_root: Path | None = None,
    tolerance: Decimal = Decimal("0.01"),
) -> dict[str, Any]:
    facade = AppFacade(root, runs_root=runs_root)
    left = facade.show_run(RunSelectionRequest(period=period, selector=first))
    right = facade.show_run(RunSelectionRequest(period=period, selector=second))
    left_dvc = Decimal(left.dvc_total_usd or "0")
    right_dvc = Decimal(right.dvc_total_usd or "0")
    delta = right_dvc - left_dvc
    distinct = left.run_id != right.run_id
    immutable = left.artifacts.manifest != right.artifacts.manifest
    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "kind": "run_comparison",
        "status": "PASS" if distinct and immutable and abs(delta) <= tolerance else "FAIL",
        "period": left.period,
        "first": left.to_dict(),
        "second": right.to_dict(),
        "dvc_delta_usd": str(delta),
        "tolerance_usd": str(tolerance),
        "distinct_run_ids": distinct,
        "distinct_manifests": immutable,
    }
    for key, entry in (("first_manifest_sha256", left), ("second_manifest_sha256", right)):
        manifest = Path(entry.artifacts.manifest)
        payload[key] = sha256_file(manifest) if manifest.is_file() else None
    return payload


MANUAL_ACCEPTANCE_CHECKS = (
    "inputs_july_verified",
    "gui_navigation",
    "gui_preflight",
    "gui_july_run",
    "gui_history",
    "gui_ma_dvc_results",
    "gui_cne_breakdown",
    "gui_official_excel",
    "gui_finalize_publish_package",
    "cli_july_force_recalculation",
    "cli_shared_history",
    "range_resume_automated",
    "encoding_spaces_accents",
    "portable_no_external_tools",
    "observations_closed",
)


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Evidencia JSON inválida: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"La evidencia debe ser un objeto JSON: {path}")
    return payload


def manual_acceptance_template() -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "status": "PENDING",
        "checks": {key: False for key in MANUAL_ACCEPTANCE_CHECKS},
        "observations": [],
    }


def _sanitize_inventory(payload: dict[str, Any]) -> dict[str, Any]:
    raw_items = payload.get("items")
    items = []
    if isinstance(raw_items, list):
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            items.append(
                {
                    "key": item.get("key"),
                    "destination": item.get("destination"),
                    "exists": item.get("exists"),
                    "size_bytes": item.get("size_bytes"),
                    "sha256": item.get("sha256"),
                }
            )
    return {
        "status": payload.get("status"),
        "period": payload.get("period"),
        "ready": payload.get("ready"),
        "missing": payload.get("missing"),
        "items": items,
    }


def _sanitize_catalog(payload: dict[str, Any]) -> dict[str, Any]:
    raw_entries = payload.get("entries")
    entries = []
    if isinstance(raw_entries, list):
        for entry in raw_entries:
            if not isinstance(entry, dict):
                continue
            entries.append(
                {
                    "period": entry.get("period"),
                    "run_id": entry.get("run_id"),
                    "calculation_status": entry.get("calculation_status") or entry.get("status"),
                    "dvc_total_usd": entry.get("dvc_total_usd"),
                    "aliases": entry.get("aliases"),
                    "published": entry.get("published"),
                    "package_status": entry.get("package_status"),
                }
            )
    return {
        "status": payload.get("status"),
        "start_period": payload.get("start_period"),
        "end_period": payload.get("end_period"),
        "missing_periods": payload.get("missing_periods"),
        "baseline_checks": payload.get("baseline_checks", []),
        "entries": entries,
    }


def _sanitize_comparison(payload: dict[str, Any]) -> dict[str, Any]:
    first = payload.get("first") if isinstance(payload.get("first"), dict) else {}
    second = payload.get("second") if isinstance(payload.get("second"), dict) else {}
    return {
        "status": payload.get("status"),
        "period": payload.get("period"),
        "first_run_id": first.get("run_id") if isinstance(first, dict) else None,
        "second_run_id": second.get("run_id") if isinstance(second, dict) else None,
        "dvc_delta_usd": payload.get("dvc_delta_usd"),
        "tolerance_usd": payload.get("tolerance_usd"),
        "distinct_run_ids": payload.get("distinct_run_ids"),
        "distinct_manifests": payload.get("distinct_manifests"),
        "first_manifest_sha256": payload.get("first_manifest_sha256"),
        "second_manifest_sha256": payload.get("second_manifest_sha256"),
    }


def _sanitize_portable_verify(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: payload.get(key)
        for key in (
            "status",
            "version",
            "archive_sha256",
            "external_checksum_verified",
            "signed",
            "antivirus",
            "files",
            "checksums_verified",
        )
    }


def _sanitize_portable_smoke(payload: dict[str, Any]) -> dict[str, Any]:
    health = payload.get("health_check")
    health_status = health.get("status") if isinstance(health, dict) else None
    return {
        key: payload.get(key)
        for key in (
            "status",
            "archive_sha256",
            "path_with_spaces_and_accents",
            "external_python_required",
            "external_uv_required",
            "external_git_required",
            "powershell_required",
            "administrator_required",
        )
    } | {"health_check_status": health_status}


def build_uat_bundle(
    root: Path,
    config_path: Path,
    evidence_dir: Path,
) -> dict[str, Any]:
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    evidence = config.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("La configuración UAT no declara [evidence].")
    directory = evidence_dir.expanduser().resolve()

    def evidence_path(key: str) -> Path:
        raw = evidence.get(key)
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"Evidencia no configurada: {key}")
        return directory / raw

    inventory_payload = _read_json_object(evidence_path("inventory"))
    catalog_payload = _read_json_object(evidence_path("catalog"))
    comparison_payload = _read_json_object(evidence_path("comparison"))
    portable_verify_payload = _read_json_object(evidence_path("portable_verify"))
    portable_smoke_payload = _read_json_object(evidence_path("portable_smoke"))
    manual_payload = _read_json_object(evidence_path("manual_acceptance"))
    screenshot = evidence_path("screenshot")
    width, height = _png_dimensions(screenshot)

    manual_checks = manual_payload.get("checks")
    if not isinstance(manual_checks, dict):
        raise ValueError("manual-acceptance.json no contiene checks.")
    missing_manual = [key for key in MANUAL_ACCEPTANCE_CHECKS if key not in manual_checks]
    if missing_manual:
        raise ValueError(f"Checks manuales faltantes: {missing_manual}")

    release_policy = config.get("release")
    if not isinstance(release_policy, dict):
        release_policy = {}
    require_signed_windows = bool(release_policy.get("require_signed_windows", False))
    require_antivirus = bool(release_policy.get("require_antivirus", True))

    portable_verify_ok = (
        portable_verify_payload.get("status") == "PASS"
        and portable_verify_payload.get("external_checksum_verified") is True
        and (not require_signed_windows or portable_verify_payload.get("signed") is True)
        and (not require_antivirus or portable_verify_payload.get("antivirus") == "PASS")
    )

    checks = {
        "inventory": inventory_payload.get("status") == "PASS"
        and inventory_payload.get("ready") is True,
        "catalog": catalog_payload.get("status") == "PASS"
        and not catalog_payload.get("missing_periods"),
        "comparison": comparison_payload.get("status") == "PASS",
        "portable_verify": portable_verify_ok,
        "portable_smoke": portable_smoke_payload.get("status") == "PASS",
        "manual_acceptance": all(
            manual_checks.get(key) is True for key in MANUAL_ACCEPTANCE_CHECKS
        ),
        "screenshot": width >= 1200 and height >= 700,
        "version": __version__
        in {
            str(config.get("candidate_version") or ""),
            str(config.get("release_version") or ""),
        },
    }
    head = _git(root, "rev-parse", "HEAD") if (root / ".git").exists() else None
    return {
        "schema_version": "1.0.0",
        "kind": "uat_v0.5.0",
        "status": "PASS" if all(checks.values()) else "FAIL",
        "release_version": config.get("release_version"),
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "commit": head,
        "checks": checks,
        "evidence": {
            "inventory": _sanitize_inventory(inventory_payload),
            "catalog": _sanitize_catalog(catalog_payload),
            "comparison": _sanitize_comparison(comparison_payload),
            "portable_verify": _sanitize_portable_verify(portable_verify_payload),
            "portable_smoke": _sanitize_portable_smoke(portable_smoke_payload),
            "manual_acceptance": {
                "status": "PASS" if checks["manual_acceptance"] else "FAIL",
                "checks": {key: manual_checks.get(key) for key in MANUAL_ACCEPTANCE_CHECKS},
                "observations": manual_payload.get("observations", []),
            },
            "screenshot": {
                "name": screenshot.name,
                "width": width,
                "height": height,
                "size_bytes": screenshot.stat().st_size,
                "sha256": sha256_file(screenshot),
            },
        },
    }


def release_readiness(root: Path, config_path: Path) -> dict[str, Any]:
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    release_version = str(config["release_version"])
    branch = _git(root, "branch", "--show-current")
    status = _git(root, "status", "--porcelain=v1", "--untracked-files=all")
    head = _git(root, "rev-parse", "HEAD")
    screenshot = root / "docs/assets/gui-dashboard-v0.5.0.png"
    uat_path = root / "docs/assets/UAT-v0.5.0-sanitizado.json"
    try:
        screenshot_width, screenshot_height = _png_dimensions(screenshot)
    except (OSError, ValueError):
        screenshot_width, screenshot_height = 0, 0
    try:
        uat_payload = _read_json_object(uat_path)
    except ValueError:
        uat_payload = {}
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    local_package = next(
        (
            package
            for package in lock.get("package", [])
            if isinstance(package, dict) and package.get("name") == "licitacion-2025-02-ma-dvc"
        ),
        {},
    )
    methodology = _read_json_object(root / "config/calculation_methodology.json")
    checks = {
        "version": __version__ == release_version,
        "pyproject_version": project["project"]["version"] == release_version,
        "lock_version": local_package.get("version") == release_version,
        "methodology_target": methodology.get("methodology", {}).get("version_target")
        == f"v{release_version}",
        "clean_git": not status,
        "release_branch": branch == "release/v0.5.0" or branch == "main",
        "screenshot": screenshot_width >= 1200 and screenshot_height >= 700,
        "uat": uat_payload.get("status") == "PASS"
        and uat_payload.get("release_version") == release_version,
        "readme_mentions_release": "v0.5.0" in (root / "README.md").read_text(encoding="utf-8")
        and "v0.4.10` es una release" not in (root / "README.md").read_text(encoding="utf-8"),
        "changelog_mentions_release": "[0.5.0]"
        in (root / "CHANGELOG.md").read_text(encoding="utf-8"),
        "release_notes": (root / ".github/RELEASE_NOTES_v0.5.0.md").is_file(),
    }
    return {
        "schema_version": "1.0.0",
        "kind": "release_readiness",
        "status": "PASS" if all(checks.values()) else "FAIL",
        "release_version": release_version,
        "branch": branch,
        "head": head,
        "checks": checks,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="UAT integral de MA/DVC v0.5.0")
    sub = parser.add_subparsers(dest="command", required=True)

    inventory = sub.add_parser("inventory")
    inventory.add_argument("--root", type=Path, default=Path.cwd())
    inventory.add_argument("--period", required=True)
    inventory.add_argument("--output", type=Path)

    catalog = sub.add_parser("catalog")
    catalog.add_argument("--root", type=Path, default=Path.cwd())
    catalog.add_argument("--runs-root", type=Path)
    catalog.add_argument("--from", dest="start_period", required=True)
    catalog.add_argument("--to", dest="end_period", required=True)
    catalog.add_argument("--output", type=Path)

    compare = sub.add_parser("compare")
    compare.add_argument("--root", type=Path, default=Path.cwd())
    compare.add_argument("--runs-root", type=Path)
    compare.add_argument("--period", required=True)
    compare.add_argument("--first", required=True)
    compare.add_argument("--second", required=True)
    compare.add_argument("--tolerance", type=Decimal, default=Decimal("0.01"))
    compare.add_argument("--output", type=Path)

    manual = sub.add_parser("manual-template")
    manual.add_argument("--output", type=Path, required=True)

    bundle = sub.add_parser("bundle")
    bundle.add_argument("--root", type=Path, default=Path.cwd())
    bundle.add_argument("--config", type=Path, default=Path("config/uat/v0.5.0.toml"))
    bundle.add_argument("--evidence-dir", type=Path, required=True)
    bundle.add_argument("--output", type=Path, required=True)

    release = sub.add_parser("release-check")
    release.add_argument("--root", type=Path, default=Path.cwd())
    release.add_argument("--config", type=Path, default=Path("config/uat/v0.5.0.toml"))
    release.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "inventory":
        report = input_report(args.root.resolve(), args.period)
    elif args.command == "catalog":
        report = catalog_report(
            args.root.resolve(),
            start_period=args.start_period,
            end_period=args.end_period,
            runs_root=args.runs_root,
        )
    elif args.command == "compare":
        report = compare_runs(
            args.root.resolve(),
            period=args.period,
            first=args.first,
            second=args.second,
            runs_root=args.runs_root,
            tolerance=args.tolerance,
        )
    elif args.command == "manual-template":
        report = manual_acceptance_template()
    elif args.command == "bundle":
        report = build_uat_bundle(
            args.root.resolve(),
            args.config.resolve(),
            args.evidence_dir.resolve(),
        )
    else:
        report = release_readiness(args.root.resolve(), args.config.resolve())
    _write(args.output, report)
    return 0 if report["status"] in {"PASS", "PENDING"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
