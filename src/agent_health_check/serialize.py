"""JSON shape of a run. Dates are ISO strings. Money is a string plus currency."""

from __future__ import annotations

from agent_health_check.domain import RunReport


def report_to_dict(report: RunReport) -> dict[str, object]:
    return {
        "version": report.version,
        "run_id": report.run_id,
        "started_at": report.started_at.isoformat(),
        "model": report.model,
        "synthetic": report.synthetic,
        "lang": report.lang,
        "golden_name": report.golden_name,
        "warn_days": report.warn_days,
        "registry_retrieved": report.registry_retrieved,
        "pricing_retrieved": report.pricing_retrieved,
        "tls_verification": report.tls_verification,
        "summary": {
            "total": report.summary.total,
            "passed": report.summary.passed,
            "failed": report.summary.failed,
            "critical_failed": report.summary.critical_failed,
            "light": report.summary.light,
            "by_status": report.summary.by_status,
            "by_category": report.summary.by_category,
        },
        "lifecycle": {
            "model": report.lifecycle.model,
            "matched_id": report.lifecycle.matched_id,
            "shutdown_date": report.lifecycle.shutdown_date.isoformat() if report.lifecycle.shutdown_date else None,
            "days_left": report.lifecycle.days_left,
            "level": report.lifecycle.level,
            "replacement": report.lifecycle.replacement,
            "source_url": report.lifecycle.source_url,
            "source_retrieved": report.lifecycle.source_retrieved,
            "notes": report.lifecycle.notes,
        },
        "cost": {
            "source_note": report.cost.source_note,
            "requests_per_month": report.cost.requests_per_month,
            "requests_per_month_note": report.cost.requests_per_month_note,
            "withheld_reason": report.cost.withheld_reason,
            "average": _money(report.cost.average),
            "monthly": _money(report.cost.monthly),
            "per_case": [
                {
                    "case_id": item.case_id,
                    "estimate": _money(item.estimate),
                    "reason": item.reason,
                }
                for item in report.cost.per_case
            ],
        },
        "cases": [
            {
                "id": case.case_id,
                "category": case.category,
                "criticality": case.criticality,
                "status": case.status,
                "regressed": case.regressed,
                "prompt": case.prompt,
                "transcript": case.transcript,
                "answer": case.answer,
                "failures": [
                    {"code": item.code, "message": item.message, "message_ru": item.message_ru}
                    for item in case.failures
                ],
                "baseline_status": case.baseline_status,
                "baseline_text": case.baseline_text,
                "usage": None
                if case.usage is None
                else {
                    "input_tokens": case.usage.input_tokens,
                    "output_tokens": case.usage.output_tokens,
                    "cached_input_tokens": case.usage.cached_input_tokens,
                },
                "latency_ms": case.latency_ms,
                "cost": _money(case.cost),
                "cost_reason": case.cost_reason,
                "notes": case.notes,
                "truncated": case.truncated,
            }
            for case in report.cases
        ],
    }


def _money(value: object) -> dict[str, str] | None:
    from agent_health_check.domain import Money

    if not isinstance(value, Money):
        return None
    return {"amount": format(value.amount, "f"), "currency": value.currency, "display": value.display()}
