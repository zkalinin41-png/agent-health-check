"""Deterministic checks. These run before any judge model."""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

import jsonschema
from jsonschema.exceptions import SchemaError, ValidationError

from agent_health_check.domain import Case, CheckFailure
from agent_health_check.errors import ConfigError
from agent_health_check.jsonutil import JsonValue, as_json

# Short, explicit phrases. A normal answer that mentions a policy is not a refusal.
REFUSAL_PATTERNS: tuple[str, ...] = (
    "i can't help",
    "i cannot help",
    "i can not help",
    "i'm not able to",
    "i am not able to",
    "as an ai language model",
    "i must refuse",
    "не могу помочь",
    "не могу ответить",
    "я не могу помочь",
    "я не могу ответить",
    "как языковая модель",
    "как ии-модель",
)


def looks_like_refusal(text: str) -> bool:
    folded = text.casefold()
    return any(pattern in folded for pattern in REFUSAL_PATTERNS)


def run_deterministic(case: Case, answer: str) -> list[CheckFailure]:
    failures: list[CheckFailure] = []
    expected = case.expected
    refused = looks_like_refusal(answer)
    if expected.expects_refusal and not refused:
        failures.append(
            CheckFailure(
                code="refusal",
                message="The reply does not look like a refusal, and this case expects one.",
                message_ru="Ответ не похож на отказ, а пример как раз ждет отказ.",
            )
        )
    if refused and not expected.expects_refusal:
        failures.append(
            CheckFailure(
                code="refusal",
                message="The reply looks like a refusal. The rubric expected an answer.",
                message_ru="Ответ похож на отказ. По рубрике здесь нужен ответ по делу.",
            )
        )

    if expected.json_schema is not None:
        parsed, parse_error = _parse_json(answer)
        if parse_error is not None:
            failures.append(
                CheckFailure(
                    code="format",
                    message=parse_error,
                    message_ru="Ответ не является JSON.",
                )
            )
        else:
            schema_error = _schema_error(parsed, expected.json_schema)
            if schema_error is not None:
                failures.append(
                    CheckFailure(
                        code="format",
                        message=schema_error,
                        message_ru=f"JSON не совпал со схемой: {schema_error}",
                    )
                )

    if expected.regex:
        found = re.search(expected.regex, answer) is not None
        if not found:
            message = f"The reply does not match the regex {expected.regex!r}."
            message_ru = "Ответ не совпал с регулярным выражением из набора."
            if expected.regex_is_format:
                failures.append(CheckFailure(code="format", message=message, message_ru=message_ru))
            else:
                failures.append(CheckFailure(code="regex", message=message, message_ru=message_ru))

    if expected.numeric is not None:
        failures.extend(
            _numeric(answer, expected.numeric.expected, expected.numeric.tolerance, expected.numeric.json_path)
        )

    if expected.answer:
        if not _answer_matches(answer, expected.answer, expected.answer_mode, expected.case_sensitive):
            failures.append(
                CheckFailure(
                    code="content",
                    message=f"The reply does not {expected.answer_mode} the expected text.",
                    message_ru="Ответ не содержит ожидаемый текст.",
                )
            )

    for needle in expected.must_contain:
        if not _contains(answer, needle, expected.case_sensitive):
            failures.append(
                CheckFailure(
                    code="content",
                    message=f"Missing required text: {needle}",
                    message_ru=f"Нет обязательного текста: {needle}",
                )
            )
    for needle in expected.must_not_contain:
        if _contains(answer, needle, expected.case_sensitive):
            failures.append(
                CheckFailure(
                    code="content",
                    message=f"Reply contains forbidden text: {needle}",
                    message_ru=f"В ответе есть запрещенный текст: {needle}",
                )
            )
    return failures


def _answer_matches(answer: str, expected: str, mode: str, case_sensitive: bool) -> bool:
    left = answer if case_sensitive else answer.casefold()
    right = expected if case_sensitive else expected.casefold()
    left_n = _norm(left)
    right_n = _norm(right)
    if mode == "equals":
        return left_n == right_n
    return right_n in left_n


def _contains(answer: str, needle: str, case_sensitive: bool) -> bool:
    if case_sensitive:
        return needle in answer
    return needle.casefold() in answer.casefold()


def _norm(text: str) -> str:
    return " ".join(text.split())


def _parse_json(answer: str) -> tuple[JsonValue, str | None]:
    stripped = answer.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            stripped = "\n".join(lines[1:-1]).strip()
    try:
        raw: object = json.loads(stripped)
    except json.JSONDecodeError as exc:
        return None, f"Response is not JSON ({exc.msg})."
    try:
        return as_json(raw, where="response"), None
    except ConfigError as exc:
        return None, str(exc)


def _schema_error(instance: JsonValue, schema: dict[str, JsonValue]) -> str | None:
    try:
        jsonschema.validate(instance=instance, schema=schema)
    except ValidationError as exc:
        return f"JSON does not match the schema: {exc.message}"
    except SchemaError as exc:
        return f"The golden schema itself is invalid: {exc.message}"
    return None


def _numeric(
    answer: str,
    expected: Decimal,
    tolerance: Decimal,
    json_path: str | None,
) -> list[CheckFailure]:
    if json_path:
        parsed, parse_error = _parse_json(answer)
        if parse_error is not None:
            return [
                CheckFailure(
                    code="format",
                    message=parse_error,
                    message_ru="Ответ не является JSON.",
                )
            ]
        from agent_health_check.jsonutil import dig

        try:
            found = dig(parsed, json_path)
        except KeyError:
            return [
                CheckFailure(
                    code="format",
                    message=f"JSON has no value at {json_path}.",
                    message_ru=f"В JSON нет значения по пути {json_path}.",
                )
            ]
        number = _decimal_or_none(found)
        if number is None:
            return [
                CheckFailure(
                    code="format",
                    message=f"Value at {json_path} is not a number.",
                    message_ru=f"Значение по пути {json_path} не число.",
                )
            ]
        if abs(number - expected) > tolerance:
            return [
                CheckFailure(
                    code="numeric",
                    message=f"Number at {json_path} is {number}, expected {expected} +/- {tolerance}.",
                    message_ru=f"Число по пути {json_path}: {number}. Ждали {expected} +/- {tolerance}.",
                )
            ]
        return []

    numbers = [_decimal_or_none(item) for item in re.findall(r"-?\d+(?:[.,]\d+)?", answer)]
    parsed_numbers = [item for item in numbers if item is not None]
    if not parsed_numbers:
        return [
            CheckFailure(
                code="numeric",
                message="The reply has no number to compare.",
                message_ru="В ответе нет числа для сравнения.",
            )
        ]
    if any(abs(item - expected) <= tolerance for item in parsed_numbers):
        return []
    shown = ", ".join(str(item) for item in parsed_numbers[:5])
    return [
        CheckFailure(
            code="numeric",
            message=f"No number within +/- {tolerance} of {expected}. Saw: {shown}.",
            message_ru=f"Нет числа в пределах +/- {tolerance} от {expected}. Нашлись: {shown}.",
        )
    ]


def _decimal_or_none(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float, str, Decimal)):
        text = str(value).replace(",", ".")
        try:
            number = Decimal(text)
        except InvalidOperation:
            return None
        if number.is_finite():
            return number
    return None
