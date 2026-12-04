"""Local baseline: the last run a person accepted."""

from __future__ import annotations

import json
from pathlib import Path

from agent_health_check.domain import Baseline, BaselineCase, RunReport, Status

_STATUSES = {"pass", "wrong", "worse", "format_break", "refusal", "error"}


def load_baseline(path: Path) -> Baseline | None:
    if not path.exists():
        return None
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    return baseline_from_object(raw, where=str(path))


def baseline_from_object(raw: object, *, where: str) -> Baseline:
    if not isinstance(raw, dict):
        raise ValueError(f"{where} is not a baseline object")
    cases_raw = raw.get("cases")
    if not isinstance(cases_raw, dict):
        raise ValueError(f"{where} has no cases object")
    cases: dict[str, BaselineCase] = {}
    for key, value in cases_raw.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            raise ValueError(f"{where} case {key!r} is invalid")
        status = value.get("status")
        if not isinstance(status, str) or status not in _STATUSES:
            raise ValueError(f"{where} case {key!r} has no status")
        text = value.get("text")
        cases[key] = BaselineCase(status=_as_status(status), text=text if isinstance(text, str) else None)
    accepted = raw.get("accepted_at")
    if not isinstance(accepted, str):
        raise ValueError(f"{where} has no accepted_at")
    note = raw.get("note")
    run_id = raw.get("run_id")
    synthetic = raw.get("synthetic") is True
    return Baseline(
        accepted_at=accepted,
        cases=cases,
        note=note if isinstance(note, str) else None,
        synthetic=synthetic,
        run_id=run_id if isinstance(run_id, str) else None,
    )


def write_baseline(path: Path, report: RunReport, *, note: str | None = None) -> Baseline:
    cases = {case.case_id: BaselineCase(status=case.status, text=case.answer) for case in report.cases}
    baseline = Baseline(
        accepted_at=report.started_at.isoformat(),
        cases=cases,
        note=note,
        synthetic=report.synthetic,
        run_id=report.run_id,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "accepted_at": baseline.accepted_at,
        "run_id": baseline.run_id,
        "synthetic": baseline.synthetic,
        "note": baseline.note,
        "cases": {case_id: {"status": item.status, "text": item.text} for case_id, item in baseline.cases.items()},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return baseline


def _as_status(value: str) -> Status:
    if value == "pass":
        return "pass"
    if value == "wrong":
        return "wrong"
    if value == "worse":
        return "worse"
    if value == "format_break":
        return "format_break"
    if value == "refusal":
        return "refusal"
    return "error"
