"""Terminal report for the same person who will open the HTML page."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from agent_health_check.domain import RunReport
from agent_health_check.i18n import criticality_label, light_word, status_label, t

_COLOR = {"red": "red", "amber": "yellow", "green": "green"}


def render_terminal(report: RunReport, console: Console | None = None) -> Console:
    out = console or Console(record=False)
    lang = report.lang
    if report.synthetic:
        out.print(Panel(t(lang, "synthetic_banner"), border_style="yellow"))
    light = report.summary.light
    headline = Text(light_word(lang, light), style=f"bold {_COLOR[light]}")
    headline.append("\n" + t(lang, f"light_{light}_text"))
    out.print(Panel(headline, title=t(lang, "product"), subtitle=report.golden_name))

    table = Table(title=t(lang, "summary_title"), show_header=False)
    table.add_column("k")
    table.add_column("v")
    summary = report.summary
    for key, value in (
        ("total", summary.total),
        ("passed", summary.passed),
        ("failed", summary.failed),
        ("critical_failed", summary.critical_failed),
        ("model", report.model),
        ("run", report.run_id),
    ):
        table.add_row(t(lang, key), str(value))
    out.print(table)

    life = report.lifecycle
    if life.level == "unknown":
        life_text = t(lang, "lifecycle_unknown")
    elif life.level == "undated":
        life_text = t(lang, "lifecycle_undated")
    elif life.level == "ok":
        life_text = t(lang, "lifecycle_ok", days=life.days_left, warn=report.warn_days)
    elif life.level == "warning":
        life_text = t(lang, "lifecycle_warning", days=life.days_left, warn=report.warn_days)
    else:
        life_text = t(
            lang,
            "lifecycle_past",
            date=life.shutdown_date.isoformat() if life.shutdown_date else "",
            days=abs(life.days_left or 0),
        )
    lines = [life_text]
    if life.shutdown_date and life.level != "past":
        lines.append(life.shutdown_date.isoformat())
    if life.replacement:
        lines.append(f"{t(lang, 'replacement')}: {life.replacement}")
    if life.source_url:
        lines.append(f"{t(lang, 'source')}: {life.source_url}")
    if life.notes:
        lines.append(life.notes)
    out.print(Panel("\n".join(lines), title=t(lang, "lifecycle_title")))

    cost_lines = [t(lang, "cost_disclaimer"), report.cost.source_note]
    if report.cost.average:
        cost_lines.append(f"{t(lang, 'cost_average')}: {report.cost.average.display()}")
    if report.cost.monthly:
        cost_lines.append(f"{t(lang, 'cost_month')}: {report.cost.monthly.display()}")
        cost_lines.append(t(lang, "cost_month_formula", count=report.cost.requests_per_month or 0))
        if report.cost.requests_per_month_note:
            cost_lines.append(f"{t(lang, 'volume_note')}: {report.cost.requests_per_month_note}")
    elif report.cost.withheld_reason:
        cost_lines.append(report.cost.withheld_reason)
    else:
        cost_lines.append(t(lang, "cost_no_volume"))
    out.print(Panel("\n".join(cost_lines), title=t(lang, "cost_title")))

    failed = [case for case in report.cases if case.status != "pass"]
    if not failed:
        out.print(Panel(t(lang, "contractor_empty"), title=t(lang, "contractor_title")))
    else:
        out.print(f"[bold]{t(lang, 'contractor_title')}[/bold]")
        out.print(t(lang, "contractor_intro"))
        for case in failed:
            body = [
                f"{t(lang, 'category')}: {case.category}",
                f"{t(lang, 'criticality')}: {criticality_label(lang, case.criticality)}",
                f"{t(lang, 'status')}: {status_label(lang, case.status)}",
            ]
            if case.regressed:
                body.append(t(lang, "regressed"))
            body.append(f"{t(lang, 'request')}: {case.prompt}")
            body.append(f"{t(lang, 'answer')}: {case.answer or '-'}")
            for failure in case.failures:
                body.append(f"- {failure.text(lang)}")
            if case.baseline_status:
                body.append(f"{t(lang, 'baseline_was')}: {status_label(lang, case.baseline_status)}")
            out.print(Panel("\n".join(body), title=case.case_id))
    if report.tls_verification is False:
        out.print(t(lang, "tls_off"))
    return out
