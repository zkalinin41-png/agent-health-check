from __future__ import annotations

from datetime import date
from decimal import Decimal

from agent_health_check.cost import bundled_prices, estimate_usage, find_price
from agent_health_check.domain import Usage
from agent_health_check.lifecycle import bundled_registry, lookup, model_keys


def test_model_keys_do_not_substring() -> None:
    assert "gpt-5" not in model_keys("gpt-5-mini")
    assert "yandexgpt-5.1" in model_keys("gpt://b1folder/yandexgpt-5.1")
    assert "yandexgpt/latest" in model_keys("gpt://b1folder/yandexgpt/latest")


def test_openai_dates_match_deprecations_page() -> None:
    registry = bundled_registry()
    by_id = {entry.id: entry for entry in registry.entries}
    assert by_id["gpt-5"].shutdown_date == date(2026, 12, 11)
    assert by_id["gpt-4o"].shutdown_date == date(2027, 1, 14)
    assert by_id["gpt-4.1"].shutdown_date == date(2027, 1, 14)
    assert by_id["gpt-5.1"].shutdown_date == date(2027, 4, 1)
    assert by_id["gpt-4"].shutdown_date == date(2026, 10, 23)
    assert by_id["gpt-3.5-turbo"].shutdown_date == date(2026, 10, 23)
    assert "developers.openai.com/api/docs/deprecations" in by_id["gpt-5"].source_url
    warning = lookup("gpt-5", registry, today=date(2026, 12, 4), warn_days=30)
    assert warning.level == "warning"
    assert warning.days_left == 7
    past = lookup("gpt-4", registry, today=date(2026, 12, 4), warn_days=30)
    assert past.level == "past"


def test_yandex_rows_have_no_invented_date() -> None:
    registry = bundled_registry()
    yandex = [entry for entry in registry.entries if entry.vendor == "yandex"]
    assert yandex
    assert all(entry.shutdown_date is None for entry in yandex)
    assert all(entry.source_url for entry in yandex)
    undated = lookup("yandexgpt-5-lite", registry, today=date(2026, 12, 4), warn_days=30)
    assert undated.level == "undated"
    assert undated.shutdown_date is None


def test_gigachat_service_date_is_the_tariff_page() -> None:
    registry = bundled_registry()
    row = next(entry for entry in registry.entries if entry.id == "gigachat-2")
    assert row.shutdown_date == date(2026, 11, 30)
    assert "legal-tariffs" in row.source_url
    ultra = next(entry for entry in registry.entries if entry.id == "gigachat-3-ultra")
    assert ultra.shutdown_date is None


def test_gpt5_price_is_standard_tier() -> None:
    table = bundled_prices()
    row = find_price("gpt-5", table)
    assert row is not None
    assert row.currency == "USD"
    assert row.input_per_million == Decimal("1.25")
    assert row.output_per_million == Decimal("10")
    money, reason = estimate_usage(
        "gpt-5",
        Usage(input_tokens=1_000_000, output_tokens=1_000_000, cached_input_tokens=None),
        table,
    )
    assert reason is None
    assert money is not None
    assert money.amount == Decimal("11.25")
    assert money.currency == "USD"


def test_gigachat_price_stays_in_rub() -> None:
    table = bundled_prices()
    money, reason = estimate_usage(
        "GigaChat-2",
        Usage(input_tokens=1000, output_tokens=1000),
        table,
    )
    assert reason is None
    assert money is not None
    assert money.currency == "RUB"
    assert money.amount == Decimal("0.13")


def test_unknown_model_is_not_priced() -> None:
    money, reason = estimate_usage("not-a-model", Usage(1, 1), bundled_prices())
    assert money is None
    assert reason is not None


def test_cached_tokens_use_cached_rate() -> None:
    money, reason = estimate_usage(
        "gpt-5",
        Usage(input_tokens=1_000_000, output_tokens=0, cached_input_tokens=1_000_000),
        bundled_prices(),
    )
    assert reason is None
    assert money is not None
    assert money.amount == Decimal("0.125")


def test_every_row_has_a_source() -> None:
    for entry in bundled_registry().entries:
        assert entry.source_url.startswith("https://")
        assert entry.source_retrieved == "2026-12-04"
    for row in bundled_prices().rows:
        assert row.source_url.startswith("https://")
        assert row.currency in {"USD", "RUB"}
