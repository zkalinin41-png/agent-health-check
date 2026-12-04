"""Cost estimates from token usage and the vendored price table.

Amounts stay in the currency the vendor printed. Nothing is converted.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from importlib.resources import files

import yaml

from agent_health_check.domain import CaseCost, CostReport, Money, Usage
from agent_health_check.errors import ConfigError
from agent_health_check.jsonutil import as_decimal, as_object, expect_str
from agent_health_check.lifecycle import model_keys

_ZERO = Decimal("0")


@dataclass(frozen=True)
class PriceRow:
    id: str
    match: tuple[str, ...]
    currency: str
    input_per_million: Decimal
    output_per_million: Decimal
    cached_input_per_million: Decimal | None
    source_url: str
    source_retrieved: str
    notes: str | None


@dataclass(frozen=True)
class PriceTable:
    retrieved: str
    note: str
    rows: tuple[PriceRow, ...]


def load_price_text(text: str, *, where: str = "pricing.yaml") -> PriceTable:
    data = as_object(yaml.safe_load(text), where=where)
    raw_rows = data.get("models")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ConfigError([f"{where}: models must be a non-empty list"])
    rows: list[PriceRow] = []
    for index, item in enumerate(raw_rows):
        obj = as_object(item, where=f"{where}.models[{index}]")
        match_raw = obj.get("match")
        if not isinstance(match_raw, list) or not match_raw:
            raise ConfigError([f"{where}.models[{index}].match: expected a list"])
        cached = obj.get("cached_input_per_million")
        rows.append(
            PriceRow(
                id=expect_str(obj.get("id", ""), where=f"{where}.models[{index}].id"),
                match=tuple(expect_str(piece, where=f"{where}.models[{index}].match") for piece in match_raw),
                currency=expect_str(obj.get("currency", ""), where=f"{where}.models[{index}].currency"),
                input_per_million=as_decimal(
                    obj["input_per_million"], where=f"{where}.models[{index}].input_per_million"
                )
                if "input_per_million" in obj
                else _missing(where, index, "input_per_million"),
                output_per_million=as_decimal(
                    obj["output_per_million"], where=f"{where}.models[{index}].output_per_million"
                )
                if "output_per_million" in obj
                else _missing(where, index, "output_per_million"),
                cached_input_per_million=as_decimal(cached, where=f"{where}.models[{index}].cached_input_per_million")
                if cached is not None
                else None,
                source_url=expect_str(obj.get("source_url", ""), where=f"{where}.models[{index}].source_url"),
                source_retrieved=expect_str(
                    obj.get("source_retrieved", ""),
                    where=f"{where}.models[{index}].source_retrieved",
                ),
                notes=_note(obj.get("notes")),
            )
        )
    note = data.get("note")
    return PriceTable(
        retrieved=expect_str(data.get("retrieved", ""), where=f"{where}.retrieved"),
        note=note if isinstance(note, str) else "",
        rows=tuple(rows),
    )


def _note(value: object) -> str | None:
    if isinstance(value, str):
        return value
    return None


def _missing(where: str, index: int, field: str) -> Decimal:
    raise ConfigError([f"{where}.models[{index}].{field}: required"])


@lru_cache(maxsize=1)
def bundled_prices() -> PriceTable:
    text = files("agent_health_check").joinpath("data", "pricing.yaml").read_text(encoding="utf-8")
    return load_price_text(text)


def find_price(model: str, table: PriceTable) -> PriceRow | None:
    keys = model_keys(model)
    matches = [row for row in table.rows if keys.intersection(row.match)]
    if not matches:
        return None

    def rank(row: PriceRow) -> int:
        hit = keys.intersection(row.match)
        return max(len(item) for item in hit)

    ordered = sorted(matches, key=rank, reverse=True)
    best = rank(ordered[0])
    top = [row for row in ordered if rank(row) == best]
    if len({row.id for row in top}) > 1:
        return None
    return top[0]


def estimate_usage(model: str, usage: Usage | None, table: PriceTable) -> tuple[Money | None, str | None]:
    if usage is None or usage.input_tokens is None or usage.output_tokens is None:
        return None, "The response did not include input and output token counts."
    if usage.input_tokens < 0 or usage.output_tokens < 0:
        return None, "Token counts are negative."
    row = find_price(model, table)
    if row is None:
        return None, f"No official price row matches model {model!r}."
    cached = usage.cached_input_tokens or 0
    if cached < 0 or cached > usage.input_tokens:
        return None, "Cached token count is outside the input token count."
    billable_input = usage.input_tokens - cached
    million = Decimal(1_000_000)
    amount = (Decimal(billable_input) / million) * row.input_per_million
    amount += (Decimal(usage.output_tokens) / million) * row.output_per_million
    if cached and row.cached_input_per_million is not None:
        amount += (Decimal(cached) / million) * row.cached_input_per_million
    elif cached and row.cached_input_per_million is None:
        amount += (Decimal(cached) / million) * row.input_per_million
    return Money(currency=row.currency, amount=amount), None


def build_cost_report(
    model: str,
    pairs: list[tuple[str, Usage | None]],
    table: PriceTable,
    *,
    requests_per_month: int | None,
    requests_per_month_note: str | None,
) -> CostReport:
    per_case: list[CaseCost] = []
    amounts: list[Money] = []
    missing: list[str] = []
    for case_id, usage in pairs:
        money, reason = estimate_usage(model, usage, table)
        per_case.append(CaseCost(case_id=case_id, estimate=money, reason=reason))
        if money is None:
            missing.append(case_id)
        else:
            amounts.append(money)
    average: Money | None = None
    monthly: Money | None = None
    withheld: str | None = None
    if amounts and len({item.currency for item in amounts}) == 1 and not missing:
        total = sum((item.amount for item in amounts), _ZERO)
        average_amount = total / Decimal(len(amounts))
        average = Money(currency=amounts[0].currency, amount=average_amount)
        if requests_per_month is not None:
            monthly = Money(
                currency=average.currency,
                amount=average.amount * Decimal(requests_per_month),
            )
    elif missing:
        withheld = "Monthly estimate withheld because some cases have no token usage or no price row: " + ", ".join(
            missing
        )
    elif amounts:
        withheld = "Monthly estimate withheld because the priced cases use more than one currency."
    source = table.note or "Prices are copied from the vendored table."
    return CostReport(
        per_case=tuple(per_case),
        average=average,
        monthly=monthly,
        requests_per_month=requests_per_month,
        requests_per_month_note=requests_per_month_note,
        withheld_reason=withheld,
        source_note=source,
    )
