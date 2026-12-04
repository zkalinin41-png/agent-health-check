"""One self-contained HTML page for a process owner."""

from __future__ import annotations

from html import escape

from agent_health_check.domain import CaseResult, Lang, RunReport
from agent_health_check.i18n import criticality_label, light_word, status_label, t


def render_html(report: RunReport) -> str:
    lang = report.lang
    parts = [
        "<!DOCTYPE html>",
        '<html lang="ru">' if lang == "ru" else '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(t(lang, 'product'))} - {escape(report.golden_name)}</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        '<main class="page">',
        f"<p class='kicker'>{escape(t(lang, 'product'))}</p>",
        f"<h1>{escape(report.golden_name)}</h1>",
        _meta(report),
        _banner(report),
        _light(report),
        _lifecycle(report),
        _cost(report),
        _contractor(report),
        _categories(report),
        _cases(report),
        "</main>",
        "</body></html>",
    ]
    return "\n".join(parts)


def _meta(report: RunReport) -> str:
    lang = report.lang
    bits = [
        f"<span>{escape(t(lang, 'run'))}: {escape(report.run_id)}</span>",
        f"<span>{escape(t(lang, 'model'))}: {escape(report.model)}</span>",
        f"<span>{escape(t(lang, 'registry_retrieved'))}: {escape(report.registry_retrieved or '-')}</span>",
    ]
    return "<p class='meta'>" + " · ".join(bits) + "</p>"


def _banner(report: RunReport) -> str:
    chunks: list[str] = []
    if report.synthetic:
        chunks.append(f"<p class='banner'>{escape(t(report.lang, 'synthetic_banner'))}</p>")
    if report.tls_verification is False:
        chunks.append(f"<p class='banner warn'>{escape(t(report.lang, 'tls_off'))}</p>")
    return "\n".join(chunks)


def _light(report: RunReport) -> str:
    lang = report.lang
    light = report.summary.light
    text = t(lang, f"light_{light}_text")
    summary = report.summary
    cells = [
        (t(lang, "total"), str(summary.total)),
        (t(lang, "passed"), str(summary.passed)),
        (t(lang, "failed"), str(summary.failed)),
        (t(lang, "critical_failed"), str(summary.critical_failed)),
    ]
    boxes = "".join(
        f"<div class='stat'><div class='num'>{escape(value)}</div><div class='lbl'>{escape(label)}</div></div>"
        for label, value in cells
    )
    return (
        f"<section class='hero {light}'>"
        f"<div class='lamp'>{escape(light_word(lang, light))}</div>"
        f"<p class='lead'>{escape(text)}</p>"
        f"<div class='stats'>{boxes}</div>"
        "</section>"
    )


def _lifecycle(report: RunReport) -> str:
    lang = report.lang
    item = report.lifecycle
    if item.level == "unknown":
        body = t(lang, "lifecycle_unknown")
    elif item.level == "undated":
        body = t(lang, "lifecycle_undated")
    elif item.level == "ok":
        body = t(lang, "lifecycle_ok", days=item.days_left, warn=report.warn_days)
    elif item.level == "warning":
        body = t(lang, "lifecycle_warning", days=item.days_left, warn=report.warn_days)
    else:
        gone = abs(item.days_left or 0)
        body = t(
            lang,
            "lifecycle_past",
            date=item.shutdown_date.isoformat() if item.shutdown_date else "",
            days=gone,
        )
    extra: list[str] = [f"<p>{escape(body)}</p>"]
    if item.shutdown_date and item.level != "past":
        extra.append(f"<p>{escape(item.shutdown_date.isoformat())}</p>")
    if item.replacement:
        extra.append(f"<p><strong>{escape(t(lang, 'replacement'))}.</strong> {escape(item.replacement)}</p>")
    if item.notes:
        extra.append(f"<p class='note'>{escape(item.notes)}</p>")
    if item.source_url:
        extra.append(
            "<p class='source'>"
            f'{escape(t(lang, "source"))}: <a href="{escape(item.source_url)}">'
            f"{escape(item.source_url)}</a>"
            f" ({escape(t(lang, 'retrieved'))}: {escape(item.source_retrieved or '-')})"
            "</p>"
        )
    level = item.level if item.level in {"warning", "past"} else "calm"
    return (
        f"<section><h2>{escape(t(lang, 'lifecycle_title'))}</h2>"
        f"<div class='card {level}'>{''.join(extra)}</div></section>"
    )


def _cost(report: RunReport) -> str:
    lang = report.lang
    cost = report.cost
    rows = []
    for item in cost.per_case:
        shown = item.estimate.display() if item.estimate else t(lang, "cost_unknown")
        reason = f" <span class='muted'>({escape(item.reason)})</span>" if item.reason else ""
        rows.append(f"<tr><td>{escape(item.case_id)}</td><td>{escape(shown)}{reason}</td></tr>")
    average = cost.average.display() if cost.average else t(lang, "cost_unknown")
    if cost.monthly:
        month = (
            f"<p><strong>{escape(t(lang, 'cost_month'))}:</strong> {escape(cost.monthly.display())}</p>"
            f"<p>{escape(t(lang, 'cost_month_formula', count=cost.requests_per_month or 0))}</p>"
        )
        if cost.requests_per_month_note:
            month += f"<p class='note'>{escape(t(lang, 'volume_note'))}: {escape(cost.requests_per_month_note)}</p>"
    elif cost.withheld_reason:
        month = f"<p>{escape(cost.withheld_reason)}</p>"
    else:
        month = f"<p>{escape(t(lang, 'cost_no_volume'))}</p>"
    return (
        f"<section><h2>{escape(t(lang, 'cost_title'))}</h2>"
        f"<p>{escape(t(lang, 'cost_disclaimer'))}</p>"
        f"<p class='note'>{escape(cost.source_note)}</p>"
        f"<p class='muted'>{escape(t(lang, 'price_table'))}: {escape(report.pricing_retrieved or '-')}</p>"
        f"<p><strong>{escape(t(lang, 'cost_average'))}:</strong> {escape(average)}</p>"
        f"{month}"
        "<table><thead><tr>"
        f"<th>{escape(t(lang, 'cost_case'))}</th><th>{escape(t(lang, 'cost_title'))}</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></section>"
    )


def _contractor(report: RunReport) -> str:
    lang = report.lang
    failed = [case for case in report.cases if case.status != "pass"]
    if not failed:
        body = f"<p>{escape(t(lang, 'contractor_empty'))}</p>"
    else:
        blocks = [f"<p>{escape(t(lang, 'contractor_intro'))}</p>"]
        for case in failed:
            blocks.append(_case_block(lang, case, contractor=True))
        body = "".join(blocks)
    return f"<section class='contractor'><h2>{escape(t(lang, 'contractor_title'))}</h2>{body}</section>"


def _categories(report: RunReport) -> str:
    lang = report.lang
    rows = []
    for category, counts in sorted(report.summary.by_category.items()):
        shown = ", ".join(f"{escape(status_label(lang, name))}: {count}" for name, count in sorted(counts.items()))
        rows.append(f"<tr><td>{escape(category)}</td><td>{shown}</td></tr>")
    return (
        f"<section><h2>{escape(t(lang, 'by_category'))}</h2>"
        "<table><tbody>" + "".join(rows) + "</tbody></table></section>"
    )


def _cases(report: RunReport) -> str:
    lang = report.lang
    blocks = [_case_block(lang, case, contractor=False) for case in report.cases]
    return f"<section><h2>{escape(t(lang, 'cases_title'))}</h2>{''.join(blocks)}</section>"


def _case_block(lang: Lang, case: CaseResult, *, contractor: bool) -> str:
    reasons = "".join(f"<li>{escape(item.text(lang))}</li>" for item in case.failures)
    regress = f"<p class='flag'>{escape(t(lang, 'regressed'))}</p>" if case.regressed else ""
    baseline = ""
    if case.baseline_status:
        baseline = (
            f"<p><strong>{escape(t(lang, 'baseline_was'))}:</strong> "
            f"{escape(status_label(lang, case.baseline_status))}</p>"
        )
        if case.baseline_text:
            baseline += (
                f"<p><strong>{escape(t(lang, 'baseline_answer'))}</strong></p><pre>{escape(case.baseline_text)}</pre>"
            )
    elif contractor:
        baseline = f"<p class='muted'>{escape(t(lang, 'no_baseline'))}</p>"
    cost = ""
    if case.cost:
        cost = f"<p>{escape(case.cost.display())}</p>"
    elif case.cost_reason:
        cost = f"<p class='muted'>{escape(case.cost_reason)}</p>"
    latency = ""
    if case.latency_ms is not None:
        latency = f"<p>{escape(t(lang, 'latency'))}: {case.latency_ms} {escape(t(lang, 'ms'))}</p>"
    notes = ""
    if case.notes:
        notes = f"<p class='note'><strong>{escape(t(lang, 'notes'))}.</strong> {escape(case.notes)}</p>"
    css = "case fail" if case.status != "pass" else "case"
    return (
        f"<article class='{css}'>"
        f"<h3>{escape(case.case_id)}</h3>"
        "<p class='tags'>"
        f"<span>{escape(t(lang, 'category'))}: {escape(case.category)}</span>"
        f"<span>{escape(t(lang, 'criticality'))}: {escape(criticality_label(lang, case.criticality))}</span>"
        f"<span class='pill {case.status}'>{escape(status_label(lang, case.status))}</span>"
        "</p>"
        f"{regress}"
        f"<p><strong>{escape(t(lang, 'request'))}</strong></p><pre>{escape(case.prompt)}</pre>"
        f"<p><strong>{escape(t(lang, 'answer'))}</strong></p><pre>{escape(case.answer or '-')}</pre>"
        f"<p><strong>{escape(t(lang, 'expected_fail'))}</strong></p><ul>{reasons or '<li>-</li>'}</ul>"
        f"{baseline}{cost}{latency}{notes}"
        "</article>"
    )


_CSS = """
:root { color-scheme: light; --ink: #1c1915; --paper: #f6f3ec; --card: #fffdf8;
  --line: #e4dccf; --red: #9d2c2c; --amber: #8a5a12; --green: #1f6b45; --muted: #5e584f; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink);
  font: 17px/1.45 "Iowan Old Style", Palatino, "Palatino Linotype", Georgia, serif; }
.page { max-width: 880px; margin: 0 auto; padding: 32px 20px 64px; }
h1 { font-size: 34px; line-height: 1.15; margin: 0 0 8px; }
h2 { font-size: 22px; margin: 28px 0 10px; }
h3 { margin: 0 0 6px; font-size: 18px; }
.kicker { letter-spacing: 0.08em; text-transform: uppercase; font: 12px/1 ui-sans-serif, sans-serif;
  color: var(--muted); margin: 0; }
.meta, .muted, .source, .note { color: var(--muted); font-size: 14px; }
.banner { background: #fff4cc; border: 1px solid #e2c56a; padding: 10px 12px; }
.banner.warn { background: #fde8e4; border-color: #e3b1a8; }
.hero { display: grid; grid-template-columns: 140px 1fr; gap: 16px; align-items: center;
  background: var(--card); border: 1px solid var(--line); padding: 16px; margin-top: 16px; }
.stats { grid-column: 1 / -1; }
.lamp { width: 120px; height: 120px; border-radius: 50%; display: grid; place-items: center;
  color: white; font: 700 18px/1 ui-sans-serif, sans-serif; text-align: center; }
.hero.red .lamp { background: var(--red); }
.hero.amber .lamp { background: var(--amber); }
.hero.green .lamp { background: var(--green); }
.lead { margin: 0 0 10px; font-size: 20px; }
.stats { display: flex; gap: 16px; flex-wrap: wrap; }
.stat .num { font: 700 28px/1 ui-sans-serif, sans-serif; }
.stat .lbl { font: 12px/1.2 ui-sans-serif, sans-serif; color: var(--muted); }
.card { background: var(--card); border: 1px solid var(--line); padding: 12px 14px; }
.card.warning { border-color: #e2c56a; background: #fff8e8; }
.card.past { border-color: #e3b1a8; background: #fde8e4; }
table { width: 100%; border-collapse: collapse; background: var(--card); }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
.case { background: var(--card); border: 1px solid var(--line); padding: 12px 14px; margin: 12px 0; }
.case.fail { border-color: #e3b1a8; }
pre { white-space: pre-wrap; background: #f3efe6; padding: 8px 10px; margin: 6px 0 10px;
  font: 14px/1.4 ui-monospace, "Cascadia Mono", "DejaVu Sans Mono", monospace; }
.tags { display: flex; gap: 10px; flex-wrap: wrap; font: 13px/1.2 ui-sans-serif, sans-serif; }
.pill { padding: 2px 8px; border-radius: 999px; background: #efeae1; }
.pill.pass { background: #d9f0e4; }
.pill.worse, .pill.wrong, .pill.format_break, .pill.refusal, .pill.error { background: #f8d6d2; }
.flag { color: var(--red); font-weight: 700; }
a { color: #1d4e89; }
.contractor { background: #fff; border: 2px solid var(--ink); padding: 8px 16px 16px; }
@media (max-width: 640px) {
  .hero { grid-template-columns: 1fr; }
  .lamp { width: 88px; height: 88px; }
}
"""
