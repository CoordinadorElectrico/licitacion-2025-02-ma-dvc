from __future__ import annotations

from decimal import Decimal

from tools.validation.verify_dvc_cne_2026s1 import (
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
