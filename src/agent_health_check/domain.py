"""Shared data the runner, reports, and targets pass around."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from agent_health_check.jsonutil import JsonObject

Status = Literal["pass", "wrong", "worse", "format_break", "refusal", "error"]
Criticality = Literal["critical", "normal", "low"]
Lang = Literal["ru", "en"]
FailOn = Literal["critical", "any", "none"]
Light = Literal["red", "amber", "green"]


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class NumericCheck:
    expected: Decimal
    tolerance: Decimal
    json_path: str | None


@dataclass(frozen=True)
class Expected:
    answer: str | None = None
    answer_mode: Literal["contains", "equals"] = "contains"
    case_sensitive: bool = False
    must_contain: tuple[str, ...] = ()
    must_not_contain: tuple[str, ...] = ()
    json_schema: JsonObject | None = None
    regex: str | None = None
    regex_is_format: bool = False
    numeric: NumericCheck | None = None
    expects_refusal: bool = False
    judge_rubric: str | None = None


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    criticality: Criticality
    messages: tuple[Message, ...]
    expected: Expected
    notes: str | None = None

    @property
    def prompt(self) -> str:
        for message in reversed(self.messages):
            if message.role == "user":
                return message.content
        return self.messages[-1].content

    @property
    def transcript(self) -> str:
        return "\n".join(f"{message.role}: {message.content}" for message in self.messages)


@dataclass(frozen=True)
class GoldenSet:
    name: str
    cases: tuple[Case, ...]
    description: str | None = None
    synthetic: bool = False
    name_en: str | None = None


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None = None


@dataclass(frozen=True)
class Completion:
    text: str | None
    usage: Usage | None
    error: str | None = None
    error_kind: Literal["timeout", "http", "protocol"] | None = None
    truncated: bool = False
    filtered: bool = False
    latency_ms: int | None = None


@dataclass(frozen=True)
class CheckFailure:
    code: Literal["content", "format", "refusal", "numeric", "schema", "regex", "judge"]
    message: str
    message_ru: str = ""

    def text(self, lang: str) -> str:
        if lang == "ru" and self.message_ru:
            return self.message_ru
        return self.message


@dataclass(frozen=True)
class BaselineCase:
    status: Status
    text: str | None = None


@dataclass(frozen=True)
class Baseline:
    accepted_at: str
    cases: dict[str, BaselineCase]
    note: str | None = None
    synthetic: bool = False
    run_id: str | None = None


@dataclass(frozen=True)
class Money:
    currency: str
    amount: Decimal

    def display(self) -> str:
        quantized = self.amount.quantize(Decimal("0.0001"))
        return f"{quantized} {self.currency}"


@dataclass(frozen=True)
class CaseCost:
    case_id: str
    estimate: Money | None
    reason: str | None


@dataclass(frozen=True)
class CostReport:
    per_case: tuple[CaseCost, ...]
    average: Money | None
    monthly: Money | None
    requests_per_month: int | None
    requests_per_month_note: str | None
    withheld_reason: str | None
    source_note: str


@dataclass(frozen=True)
class LifecycleWarning:
    model: str
    matched_id: str | None
    shutdown_date: date | None
    days_left: int | None
    level: Literal["ok", "warning", "past", "undated", "unknown"]
    replacement: str | None
    source_url: str | None
    source_retrieved: str | None
    notes: str | None


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    category: str
    criticality: Criticality
    status: Status
    regressed: bool
    prompt: str
    transcript: str
    answer: str | None
    failures: tuple[CheckFailure, ...]
    baseline_status: Status | None
    baseline_text: str | None
    usage: Usage | None
    latency_ms: int | None
    cost: Money | None
    cost_reason: str | None
    notes: str | None
    truncated: bool = False


@dataclass(frozen=True)
class Summary:
    total: int
    passed: int
    failed: int
    critical_failed: int
    by_status: dict[str, int]
    by_category: dict[str, dict[str, int]]
    light: Light


@dataclass
class RunReport:
    version: int
    run_id: str
    started_at: datetime
    model: str
    synthetic: bool
    lang: Lang
    golden_name: str
    summary: Summary
    lifecycle: LifecycleWarning
    cost: CostReport
    cases: list[CaseResult] = field(default_factory=list)
    tls_verification: bool | None = None
    warn_days: int = 30
    registry_retrieved: str | None = None
    pricing_retrieved: str | None = None
