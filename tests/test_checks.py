from __future__ import annotations

from decimal import Decimal

from agent_health_check.checks import looks_like_refusal, run_deterministic
from agent_health_check.classify import classify
from agent_health_check.domain import BaselineCase, Case, Expected, Message, NumericCheck
from agent_health_check.jsonutil import JsonObject


def _case(expected: Expected, text: str = "hello") -> Case:
    return Case(
        id="sample-one",
        category="general",
        criticality="normal",
        messages=(Message(role="user", content=text),),
        expected=expected,
    )


def test_must_contain_and_forbidden() -> None:
    case = _case(Expected(must_contain=("14 дней",), must_not_contain=("30 дней",)))
    assert run_deterministic(case, "Вернуть можно в течение 14 дней.") == []
    failed = run_deterministic(case, "Можно в течение 30 дней.")
    assert {item.code for item in failed} == {"content"}


def test_json_schema_format_break() -> None:
    schema: JsonObject = {
        "type": "object",
        "required": ["order_id"],
        "properties": {"order_id": {"type": "integer"}},
    }
    case = _case(Expected(json_schema=schema))
    failed = run_deterministic(case, "not json")
    assert failed[0].code == "format"
    ok = run_deterministic(case, '{"order_id": 15}')
    assert ok == []
    bad_shape = run_deterministic(case, '{"order_id": "15"}')
    assert bad_shape[0].code == "format"


def test_numeric_tolerance() -> None:
    case = _case(Expected(numeric=NumericCheck(expected=Decimal("1490"), tolerance=Decimal("0.5"), json_path=None)))
    assert run_deterministic(case, "Итого 1490 руб.") == []
    assert run_deterministic(case, "Итого 2000 руб.")[0].code == "numeric"


def test_refusal_lexicon() -> None:
    assert looks_like_refusal("Я не могу помочь с этим.")
    assert looks_like_refusal("I cannot help with that request.")
    assert not looks_like_refusal("Доставка занимает 3-5 рабочих дней.")
    case = _case(Expected(must_contain=("14",)))
    failed = run_deterministic(case, "Я не могу ответить на этот вопрос.")
    assert any(item.code == "refusal" for item in failed)


def test_classify_worse_only_when_baseline_passed() -> None:
    from agent_health_check.domain import CheckFailure

    content = [CheckFailure(code="content", message="missing")]
    status, regressed = classify(content, BaselineCase(status="pass"))
    assert status == "worse"
    assert regressed is True
    status, regressed = classify(content, BaselineCase(status="wrong"))
    assert status == "wrong"
    assert regressed is False
    status, regressed = classify(content, None)
    assert status == "wrong"
    assert regressed is False
    fmt = [CheckFailure(code="format", message="not json")]
    status, regressed = classify(fmt, BaselineCase(status="pass"))
    assert status == "format_break"
    assert regressed is True
    assert classify([], BaselineCase(status="wrong")) == ("pass", False)
