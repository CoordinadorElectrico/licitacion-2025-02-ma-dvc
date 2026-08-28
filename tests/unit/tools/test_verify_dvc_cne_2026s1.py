from __future__ import annotations

from decimal import Decimal

from licitacion_2025_02.domain.canonical_contract_codes import (
    CANONICAL_CONTRACT_CODES,
)
from tools.validation.verify_dvc_cne_2026s1 import (
    _codes_outside_canonical_whitelist,
    _memory_metric_bytes,
    _require_close,
    _summary_totals,
)


def test_summary_totals_preserve_exact_codes_and_sum_final_rows() -> None:
    energy, dvc, codes = _summary_totals(
        [
            {
                "codigo_contrato_cne": "2025/02-A",
                "energia_equivalente_total_mwh": "1.25",
                "dvc_total_usd": "2.5",
            },
            {
                "codigo_contrato_cne": "2025/02-B",
                "energia_equivalente_total_mwh": "3.75",
                "dvc_total_usd": "7.5",
            },
        ]
    )
    assert energy == Decimal("5.00")
    assert dvc == Decimal("10.0")
    assert codes == {"2025/02-A", "2025/02-B"}


def test_require_close_uses_governed_absolute_tolerance() -> None:
    errors: list[str] = []
    _require_close(Decimal("1.000001"), Decimal("1"), Decimal("0.000001"), "ok", errors)
    assert errors == []

    _require_close(Decimal("1.000002"), Decimal("1"), Decimal("0.000001"), "fail", errors)
    assert len(errors) == 1
    assert errors[0].startswith("fail:")


def test_memory_metric_supports_ultra_rss_and_legacy_tracemalloc() -> None:
    assert (
        _memory_metric_bytes(
            {
                "peak_memory_bytes_rss": 123,
                "peak_memory_bytes_tracemalloc": 999,
            },
            "peak_memory_bytes_rss",
            "peak_memory_bytes_tracemalloc",
        )
        == 123.0
    )
    assert (
        _memory_metric_bytes(
            {"peak_memory_bytes_tracemalloc": 456},
            "peak_memory_bytes_rss",
            "peak_memory_bytes_tracemalloc",
        )
        == 456.0
    )


def test_memory_metric_supports_purchase_worker_rss() -> None:
    assert (
        _memory_metric_bytes(
            {
                "peak_memory_bytes_rss_max_worker": 789,
                "peak_memory_bytes_tracemalloc": 999,
            },
            "peak_memory_bytes_rss_max_worker",
            "peak_memory_bytes_tracemalloc",
        )
        == 789.0
    )


def test_output_codes_are_validated_against_canonical_whitelist() -> None:
    assert len(CANONICAL_CONTRACT_CODES) == 24
    assert _codes_outside_canonical_whitelist(set(CANONICAL_CONTRACT_CODES)) == []

    raw_source_alias = "2025/02_BS1Z3A_BB_COELCHA_Enel Generación Chile"
    assert _codes_outside_canonical_whitelist({raw_source_alias}) == [raw_source_alias]

    canonical = "2025/02_BS1Z3_BB_COELCHA_Enel Generacion Chile S.A."
    assert canonical in CANONICAL_CONTRACT_CODES
    assert _codes_outside_canonical_whitelist({canonical}) == []
