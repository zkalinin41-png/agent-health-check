"""Side-by-side comparison of two saved runs.

`diff` reads two report.json files. `compare` runs two configs first and
then uses the same page. A case counts as changed when the status differs
or the case is missing on one side. Wording that still passes is shown,
and it does not by itself change the exit code.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

from agent_health_check.domain import Lang
from agent_health_check.errors import ConfigError
from agent_health_check.i18n import TEXT, t


@dataclass(frozen=True)
class RunSnapshot:
    run_id: str
    golden_name: str
    model: str
    cases: tuple[tuple[str, str, str | None], ...]


@dataclass(frozen=True)
class CaseDiff:
    case_id: str
    left_status: str | None
    right_status: str | None
    left_answer: str | None
    right_answer: str | None

    @property
    def changed(self) -> bool:
        return self.left_status != self.right_status


@dataclass(frozen=True)
class RunDiff:
    left_run_id: str
    right_run_id: str
    left_name: str
    right_name: str
    left_model: str
    right_model: str
    cases: tuple[CaseDiff, ...]

    @property
    def changed_count(self) -> int:
        return sum(1 for case in self.cases if case.changed)

    @property
    def only_left(self) -> int:
        return sum(1 for case in self.cases if case.right_status is None)

    @property
    def only_right(self) -> int:
        return sum(1 for case in self.cases if case.left_status is None)

    @property
    def matched(self) -> int:
        return sum(1 for case in self.cases if not case.changed)


def load_run_snapshot(path: Path) -> RunSnapshot:
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError([f"{path}: {exc}"]) from exc
    if not isinstance(raw, dict):
        raise ConfigError([f"{path}: expected a run report object"])
    cases_raw = raw.get("cases")
    if not isinstance(cases_raw, list):
        raise ConfigError([f"{path}: cases must be a list"])
    cases: list[tuple[str, str, str | None]] = []
    seen: set[str] = set()
    for index, item in enumerate(cases_raw):
        if not isinstance(item, dict):
            raise ConfigError([f"{path}: cases[{index}] is not an object"])
        case_id = item.get("id")
        status = item.get("status")
        if not isinstance(case_id, str) or not case_id:
            raise ConfigError([f"{path}: cases[{index}] has no id"])
        if not isinstance(status, str) or not status:
            raise ConfigError([f"{path}: cases[{index}] has no status"])
        if case_id in seen:
            continue
        seen.add(case_id)
        answer = item.get("answer")
        cases.append((case_id, status, answer if isinstance(answer, str) else None))
    run_id = raw.get("run_id")
    return RunSnapshot(
        run_id=run_id if isinstance(run_id, str) else path.stem,
        golden_name=_str_field(raw.get("golden_name"), fallback=""),
        model=_str_field(raw.get("model"), fallback=""),
        cases=tuple(cases),
    )


def diff_runs(left: RunSnapshot, right: RunSnapshot) -> RunDiff:
    right_by_id = {case_id: (status, answer) for case_id, status, answer in right.cases}
    order: list[str] = []
    seen: set[str] = set()
    left_by_id: dict[str, tuple[str, str | None]] = {}
    for case_id, status, answer in left.cases:
        left_by_id[case_id] = (status, answer)
        order.append(case_id)
        seen.add(case_id)
    for case_id, _status, _answer in right.cases:
        if case_id not in seen:
            order.append(case_id)
            seen.add(case_id)
    rows: list[CaseDiff] = []
    for case_id in order:
        left_pair = left_by_id.get(case_id)
        right_pair = right_by_id.get(case_id)
        rows.append(
            CaseDiff(
                case_id=case_id,
                left_status=left_pair[0] if left_pair else None,
                right_status=right_pair[0] if right_pair else None,
                left_answer=left_pair[1] if left_pair else None,
                right_answer=right_pair[1] if right_pair else None,
            )
        )
    return RunDiff(
        left_run_id=left.run_id,
        right_run_id=right.run_id,
        left_name=left.golden_name,
        right_name=right.golden_name,
        left_model=left.model,
        right_model=right.model,
        cases=tuple(rows),
    )


def diff_to_dict(diff: RunDiff) -> dict[str, object]:
    return {
        "left_run_id": diff.left_run_id,
        "right_run_id": diff.right_run_id,
        "left_name": diff.left_name,
        "right_name": diff.right_name,
        "left_model": diff.left_model,
        "right_model": diff.right_model,
        "matched": diff.matched,
        "changed": diff.changed_count,
        "only_left": diff.only_left,
        "only_right": diff.only_right,
        "cases": [
            {
                "id": case.case_id,
                "left_status": case.left_status,
                "right_status": case.right_status,
                "left_answer": case.left_answer,
                "right_answer": case.right_answer,
                "changed": case.changed,
            }
            for case in diff.cases
        ],
    }


def render_diff_html(diff: RunDiff, lang: Lang) -> str:
    rows: list[str] = []
    for case in diff.cases:
        mark = "diff" if case.changed else "same"
        rows.append(
            "<tr class='" + mark + "'>"
            f"<td>{escape(case.case_id)}</td>"
            f"<td><p>{escape(_status_text(lang, case.left_status))}</p>"
            f"<pre>{escape(case.left_answer or '-')}</pre></td>"
            f"<td><p>{escape(_status_text(lang, case.right_status))}</p>"
            f"<pre>{escape(case.right_answer or '-')}</pre></td>"
            "</tr>"
        )
    summary = t(
        lang,
        "diff_summary",
        same=diff.matched,
        changed=diff.changed_count,
        left=diff.only_left,
        right=diff.only_right,
    )
    body = "\n".join(rows)
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">' if lang == "en" else '<html lang="ru">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{escape(t(lang, 'diff_title'))}</title>",
            f"<style>{_CSS}</style>",
            "</head>",
            "<body>",
            '<main class="page">',
            f"<h1>{escape(t(lang, 'diff_title'))}</h1>",
            f"<p>{escape(summary)}</p>",
            "<p class='meta'>"
            + _side_label(lang, "diff_left", diff.left_name, diff.left_model, diff.left_run_id)
            + " "
            + _side_label(lang, "diff_right", diff.right_name, diff.right_model, diff.right_run_id)
            + "</p>",
            "<table>",
            "<thead><tr>"
            f"<th>{escape(t(lang, 'diff_case'))}</th>"
            f"<th>{escape(t(lang, 'diff_left'))}</th>"
            f"<th>{escape(t(lang, 'diff_right'))}</th>"
            "</tr></thead>",
            f"<tbody>{body}</tbody>",
            "</table>",
            "</main>",
            "</body></html>",
        ]
    )


def render_diff_text(diff: RunDiff, lang: Lang) -> str:
    lines = [
        t(lang, "diff_title"),
        t(
            lang,
            "diff_summary",
            same=diff.matched,
            changed=diff.changed_count,
            left=diff.only_left,
            right=diff.only_right,
        ),
        f"{t(lang, 'diff_left')}: {diff.left_run_id} ({diff.left_model})",
        f"{t(lang, 'diff_right')}: {diff.right_run_id} ({diff.right_model})",
    ]
    for case in diff.cases:
        flag = " *" if case.changed else ""
        lines.append(
            f"{case.case_id}: {_status_text(lang, case.left_status)} | {_status_text(lang, case.right_status)}{flag}"
        )
    return "\n".join(lines) + "\n"


def _side_label(lang: Lang, key: str, name: str, model: str, run_id: str) -> str:
    return f"{escape(t(lang, key))}: {escape(name)} ({escape(model)}, {escape(run_id)})."


def _status_text(lang: Lang, status: str | None) -> str:
    if status is None:
        return t(lang, "diff_missing")
    key = f"status_{status}"
    if key not in TEXT or lang not in TEXT[key]:
        return status
    return t(lang, key)


def _str_field(value: object, *, fallback: str) -> str:
    if isinstance(value, str):
        return value
    return fallback


_CSS = """
:root { color-scheme: light; --ink: #1c1915; --paper: #f6f3ec; --line: #e4dccf; --muted: #5e584f; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink);
  font: 17px/1.45 "Iowan Old Style", Palatino, Georgia, serif; }
.page { max-width: 1100px; margin: 0 auto; padding: 32px 20px 64px; }
h1 { font-size: 28px; margin: 0 0 8px; }
.meta { color: var(--muted); font-size: 14px; }
table { width: 100%; border-collapse: collapse; background: #fffdf8; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
tr.diff { background: #fde8e4; }
pre { white-space: pre-wrap; margin: 0; font: 14px/1.4 ui-monospace, "DejaVu Sans Mono", monospace; }
"""
