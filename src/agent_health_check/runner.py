"""Run a golden set and build a language-neutral report."""

from __future__ import annotations

from datetime import UTC, date, datetime

from agent_health_check.checks import run_deterministic
from agent_health_check.classify import classify
from agent_health_check.config import Config, JudgeConfig
from agent_health_check.cost import PriceTable, build_cost_report, bundled_prices
from agent_health_check.domain import (
    Baseline,
    Case,
    CaseResult,
    CheckFailure,
    Completion,
    GoldenSet,
    RunReport,
    Summary,
    Usage,
)
from agent_health_check.errors import TargetError
from agent_health_check.judge import judge_case
from agent_health_check.lifecycle import Registry, bundled_registry, lookup
from agent_health_check.targets import Target


def execute(
    config: Config,
    golden: GoldenSet,
    target: Target,
    *,
    baseline: Baseline | None,
    today: date | None = None,
    started_at: datetime | None = None,
    run_id: str | None = None,
    registry: Registry | None = None,
    prices: PriceTable | None = None,
    judge: Target | None = None,
) -> RunReport:
    current_day = today or date.today()
    started = started_at or datetime.now(UTC)
    identifier = run_id or started.strftime("%Y%m%dT%H%M%SZ")
    registry_obj = registry or bundled_registry()
    price_table = prices or bundled_prices()
    try:
        target.prepare()
        if judge is not None and config.judge.enabled:
            judge.prepare()
    except TargetError as exc:
        return _failed_prepare(
            config,
            golden,
            str(exc),
            today=current_day,
            started=started,
            run_id=identifier,
            registry=registry_obj,
            prices=price_table,
            target=target,
        )

    lifecycle = lookup(
        config.model,
        registry_obj,
        today=current_day,
        warn_days=config.warn_days,
    )
    results: list[CaseResult] = []
    usage_pairs: list[tuple[str, Usage | None]] = []
    for case in golden.cases:
        completion = target.complete(case.messages, model=config.model, case_id=case.id)
        result = _score_case(
            case,
            completion,
            baseline=baseline,
            config_judge=config.judge,
            judge=judge,
        )
        results.append(result)
        usage_pairs.append((case.id, result.usage))

    cost = build_cost_report(
        config.model,
        usage_pairs,
        price_table,
        requests_per_month=config.requests_per_month,
        requests_per_month_note=config.requests_per_month_note,
    )
    golden_name = _display_name(config, golden)
    # Rebuild per-case money from the same table so the case line matches the rollup.
    by_id = {item.case_id: item for item in cost.per_case}
    aligned: list[CaseResult] = []
    for result in results:
        item = by_id[result.case_id]
        aligned.append(
            CaseResult(
                case_id=result.case_id,
                category=result.category,
                criticality=result.criticality,
                status=result.status,
                regressed=result.regressed,
                prompt=result.prompt,
                transcript=result.transcript,
                answer=result.answer,
                failures=result.failures,
                baseline_status=result.baseline_status,
                baseline_text=result.baseline_text,
                usage=result.usage,
                latency_ms=result.latency_ms,
                cost=item.estimate,
                cost_reason=item.reason,
                notes=result.notes,
                truncated=result.truncated,
            )
        )
    summary = summarize(aligned, lifecycle_level=lifecycle.level)
    return RunReport(
        version=1,
        run_id=identifier,
        started_at=started,
        model=config.model,
        synthetic=config.synthetic or golden.synthetic,
        lang=config.lang,
        golden_name=golden_name,
        summary=summary,
        lifecycle=lifecycle,
        cost=cost,
        cases=aligned,
        tls_verification=target.tls_verification,
        warn_days=config.warn_days,
        registry_retrieved=registry_obj.retrieved,
        pricing_retrieved=price_table.retrieved,
    )


def _score_case(
    case: Case,
    completion: Completion,
    *,
    baseline: Baseline | None,
    config_judge: JudgeConfig,
    judge: Target | None,
) -> CaseResult:
    base_case = baseline.cases.get(case.id) if baseline else None
    if completion.error:
        return _result(
            case,
            status="error",
            regressed=base_case is not None and base_case.status == "pass",
            answer=None,
            failures=(
                CheckFailure(
                    code="content",
                    message=completion.error,
                    message_ru=f"Сбой вызова: {completion.error}",
                ),
            ),
            baseline_status=base_case.status if base_case else None,
            baseline_text=base_case.text if base_case else None,
            completion=completion,
        )
    answer = completion.text or ""
    failures = run_deterministic(case, answer)
    if completion.filtered and not case.expected.expects_refusal:
        if not any(item.code == "refusal" for item in failures):
            failures.append(
                CheckFailure(
                    code="refusal",
                    message="The vendor stopped the reply with a content filter.",
                    message_ru="Поставщик остановил ответ фильтром содержимого.",
                )
            )
    if completion.truncated:
        failures.append(
            CheckFailure(
                code="format",
                message="The vendor marked the reply as truncated (token limit).",
                message_ru="Поставщик обрезал ответ: кончился лимит токенов.",
            )
        )
    deterministic_failed = bool(failures)
    judge_note: CheckFailure | None = None
    if config_judge.enabled and judge is not None and case.expected.judge_rubric and not deterministic_failed:
        judge_note = judge_case(case, answer, judge=judge, model=config_judge.model or "")
        if judge_note is not None and judge_note.message.startswith("Judge:"):
            failures.append(judge_note)
        elif judge_note is not None:
            # Judge transport or parse problem: keep the deterministic pass and
            # attach the note without changing the status.
            pass
    status, regressed = classify(failures, base_case)
    visible = tuple(failures)
    if judge_note is not None and judge_note not in visible and not judge_note.message.startswith("Judge:"):
        visible = (*visible, judge_note)
    return _result(
        case,
        status=status,
        regressed=regressed,
        answer=answer,
        failures=visible,
        baseline_status=base_case.status if base_case else None,
        baseline_text=base_case.text if base_case else None,
        completion=completion,
    )


def _result(
    case: Case,
    *,
    status: str,
    regressed: bool,
    answer: str | None,
    failures: tuple[CheckFailure, ...],
    baseline_status: str | None,
    baseline_text: str | None,
    completion: Completion,
) -> CaseResult:
    from agent_health_check.domain import Status

    status_typed: Status = status  # type: ignore[assignment]
    baseline_typed: Status | None = baseline_status  # type: ignore[assignment]
    return CaseResult(
        case_id=case.id,
        category=case.category,
        criticality=case.criticality,
        status=status_typed,
        regressed=regressed,
        prompt=case.prompt,
        transcript=case.transcript,
        answer=answer,
        failures=failures,
        baseline_status=baseline_typed,
        baseline_text=baseline_text,
        usage=completion.usage,
        latency_ms=completion.latency_ms,
        cost=None,
        cost_reason=None,
        notes=case.notes,
        truncated=completion.truncated,
    )


def summarize(cases: list[CaseResult], *, lifecycle_level: str) -> Summary:
    by_status: dict[str, int] = {}
    by_category: dict[str, dict[str, int]] = {}
    critical_failed = 0
    for case in cases:
        by_status[case.status] = by_status.get(case.status, 0) + 1
        bucket = by_category.setdefault(case.category, {})
        bucket[case.status] = bucket.get(case.status, 0) + 1
        if case.criticality == "critical" and case.status != "pass":
            critical_failed += 1
    passed = by_status.get("pass", 0)
    failed = len(cases) - passed
    if critical_failed:
        light = "red"
    elif failed or lifecycle_level in {"warning", "past"}:
        light = "amber"
    else:
        light = "green"
    return Summary(
        total=len(cases),
        passed=passed,
        failed=failed,
        critical_failed=critical_failed,
        by_status=by_status,
        by_category=by_category,
        light=light,  # type: ignore[arg-type]
    )


def _display_name(config: Config, golden: GoldenSet) -> str:
    if config.lang == "en" and golden.name_en:
        return golden.name_en
    return golden.name


def exit_code(report: RunReport, fail_on: str) -> int:
    if fail_on == "none":
        return 0
    if fail_on == "any":
        return 2 if report.summary.failed else 0
    return 2 if report.summary.critical_failed else 0


def _failed_prepare(
    config: Config,
    golden: GoldenSet,
    message: str,
    *,
    today: date,
    started: datetime,
    run_id: str,
    registry: Registry,
    prices: PriceTable,
    target: Target,
) -> RunReport:
    lifecycle = lookup(config.model, registry, today=today, warn_days=config.warn_days)
    cases = [
        CaseResult(
            case_id=case.id,
            category=case.category,
            criticality=case.criticality,
            status="error",
            regressed=False,
            prompt=case.prompt,
            transcript=case.transcript,
            answer=None,
            failures=(
                CheckFailure(
                    code="content",
                    message=message,
                    message_ru=f"Сбой подготовки: {message}",
                ),
            ),
            baseline_status=None,
            baseline_text=None,
            usage=None,
            latency_ms=None,
            cost=None,
            cost_reason=None,
            notes=case.notes,
        )
        for case in golden.cases
    ]
    cost = build_cost_report(
        config.model,
        [(case.case_id, None) for case in cases],
        prices,
        requests_per_month=config.requests_per_month,
        requests_per_month_note=config.requests_per_month_note,
    )
    summary = summarize(cases, lifecycle_level=lifecycle.level)
    return RunReport(
        version=1,
        run_id=run_id,
        started_at=started,
        model=config.model,
        synthetic=config.synthetic or golden.synthetic,
        lang=config.lang,
        golden_name=_display_name(config, golden),
        summary=summary,
        lifecycle=lifecycle,
        cost=cost,
        cases=cases,
        tls_verification=target.tls_verification,
        warn_days=config.warn_days,
        registry_retrieved=registry.retrieved,
        pricing_retrieved=prices.retrieved,
    )
