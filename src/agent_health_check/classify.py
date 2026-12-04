"""Turn check failures and the last accepted run into one status per case."""

from __future__ import annotations

from agent_health_check.domain import BaselineCase, CheckFailure, Status

_PASSING: set[Status] = {"pass"}


def classify(failures: list[CheckFailure], baseline: BaselineCase | None) -> tuple[Status, bool]:
    """Return the status and whether this case got worse than the baseline.

    Transport errors are classified by the runner before this function.
    Format problems stay `format_break`. Refusals stay `refusal`.
    A content miss that used to pass is `worse`. Any other content miss is `wrong`.
    `regressed` is true whenever the baseline passed and this run did not.
    """
    if not failures:
        return "pass", False

    codes = {failure.code for failure in failures}
    if "format" in codes:
        status: Status = "format_break"
    elif "refusal" in codes:
        status = "refusal"
    else:
        status = "wrong"

    baseline_passed = baseline is not None and baseline.status in _PASSING
    regressed = baseline_passed
    if status == "wrong" and baseline_passed:
        status = "worse"
    return status, regressed
