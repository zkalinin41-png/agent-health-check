"""Load and validate a golden set from YAML or JSON."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

import yaml

from agent_health_check.domain import (
    Case,
    Criticality,
    Expected,
    GoldenSet,
    Message,
    NumericCheck,
)
from agent_health_check.errors import ConfigError
from agent_health_check.jsonutil import (
    JsonObject,
    JsonValue,
    as_decimal,
    as_object,
    expect_object,
    expect_str,
)

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_CRITICALITY = {"critical", "normal", "low"}
_ROLES = {"system", "user", "assistant"}
_ANSWER_MODES = {"contains", "equals"}


def load_mapping(path: Path) -> JsonObject:
    text = path.read_text(encoding="utf-8")
    try:
        if path.suffix.lower() == ".json":
            raw: object = json.loads(text)
        else:
            raw = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ConfigError([f"{path}: {exc}"]) from exc
    return as_object(raw, where=str(path))


def load_golden(path: Path) -> GoldenSet:
    data = load_mapping(path)
    return parse_golden(data, where=str(path))


def parse_golden(data: JsonObject, *, where: str) -> GoldenSet:
    name = expect_str(data.get("name", ""), where=f"{where}.name") if "name" in data else ""
    if not name:
        raise ConfigError([f"{where}: name is required"])
    name_en = _optional_str(data.get("name_en"), where=f"{where}.name_en")
    description = _optional_str(data.get("description"), where=f"{where}.description")
    synthetic = _optional_bool(data.get("synthetic", False), where=f"{where}.synthetic")
    raw_cases = data.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ConfigError([f"{where}: cases must be a non-empty list"])
    cases: list[Case] = []
    seen: set[str] = set()
    errors: list[str] = []
    for index, item in enumerate(raw_cases):
        item_where = f"{where}.cases[{index}]"
        try:
            case = _parse_case(expect_object(item, where=item_where), where=item_where)
        except ConfigError as exc:
            errors.extend(exc.messages)
            continue
        if case.id in seen:
            errors.append(f"{item_where}: duplicate id {case.id}")
            continue
        seen.add(case.id)
        cases.append(case)
    if errors:
        raise ConfigError(errors)
    return GoldenSet(
        name=name,
        description=description,
        synthetic=synthetic,
        cases=tuple(cases),
        name_en=name_en,
    )


def _parse_case(data: JsonObject, *, where: str) -> Case:
    case_id = expect_str(data.get("id", ""), where=f"{where}.id")
    if not _ID.match(case_id):
        raise ConfigError([f"{where}.id: use lowercase letters, digits, and hyphens (got {case_id!r})"])
    category = expect_str(data.get("category", ""), where=f"{where}.category")
    criticality_raw = data.get("criticality", "normal")
    if not isinstance(criticality_raw, str) or criticality_raw not in _CRITICALITY:
        raise ConfigError([f"{where}.criticality: use critical, normal, or low"])
    criticality: Criticality = criticality_raw  # type: ignore[assignment]
    messages = _parse_messages(data.get("request"), where=f"{where}.request")
    expected = _parse_expected(data.get("expected"), where=f"{where}.expected")
    if not _has_check(expected):
        raise ConfigError([f"{where}: expected needs an answer, a rubric, a schema, a regex, or a judge rubric"])
    notes = _optional_str(data.get("notes"), where=f"{where}.notes")
    return Case(
        id=case_id,
        category=category,
        criticality=criticality,
        messages=messages,
        expected=expected,
        notes=notes,
    )


def _has_check(expected: Expected) -> bool:
    return any(
        [
            expected.answer,
            expected.must_contain,
            expected.must_not_contain,
            expected.json_schema is not None,
            expected.regex,
            expected.numeric is not None,
            expected.expects_refusal,
            expected.judge_rubric,
        ]
    )


def _parse_messages(value: JsonValue | None, *, where: str) -> tuple[Message, ...]:
    if not isinstance(value, dict):
        raise ConfigError([f"{where}: expected a mapping with user text or messages"])
    if "messages" in value:
        raw = value["messages"]
        if not isinstance(raw, list) or not raw:
            raise ConfigError([f"{where}.messages: expected a non-empty list"])
        messages: list[Message] = []
        for index, item in enumerate(raw):
            obj = expect_object(item, where=f"{where}.messages[{index}]")
            role = expect_str(obj.get("role", ""), where=f"{where}.messages[{index}].role")
            if role not in _ROLES:
                raise ConfigError([f"{where}.messages[{index}].role: use system, user, or assistant"])
            content = expect_str(obj.get("content", ""), where=f"{where}.messages[{index}].content")
            messages.append(Message(role=role, content=content))  # type: ignore[arg-type]
        if not any(message.role == "user" for message in messages):
            raise ConfigError([f"{where}.messages: add at least one user message"])
        return tuple(messages)
    messages = []
    system = _optional_str(value.get("system"), where=f"{where}.system")
    user = _optional_str(value.get("user"), where=f"{where}.user")
    if system:
        messages.append(Message(role="system", content=system))
    if not user:
        raise ConfigError([f"{where}: set user or messages"])
    messages.append(Message(role="user", content=user))
    return tuple(messages)


def _parse_expected(value: JsonValue | None, *, where: str) -> Expected:
    if value is None:
        raise ConfigError([f"{where}: expected is required"])
    data = expect_object(value, where=where)
    mode_raw = data.get("answer_mode", "contains")
    if not isinstance(mode_raw, str) or mode_raw not in _ANSWER_MODES:
        raise ConfigError([f"{where}.answer_mode: use contains or equals"])
    schema = data.get("json_schema")
    schema_obj: JsonObject | None = None
    if schema is not None:
        schema_obj = expect_object(schema, where=f"{where}.json_schema")
    regex = _optional_str(data.get("regex"), where=f"{where}.regex")
    if regex:
        try:
            re.compile(regex)
        except re.error as exc:
            raise ConfigError([f"{where}.regex: {exc}"]) from exc
    numeric_raw = data.get("numeric")
    numeric: NumericCheck | None = None
    if numeric_raw is not None:
        numeric_obj = expect_object(numeric_raw, where=f"{where}.numeric")
        tolerance = as_decimal(numeric_obj.get("tolerance", "0"), where=f"{where}.numeric.tolerance")
        if tolerance < 0:
            raise ConfigError([f"{where}.numeric.tolerance: must be >= 0"])
        if "expected" not in numeric_obj:
            raise ConfigError([f"{where}.numeric.expected: expected a number"])
        numeric = NumericCheck(
            expected=as_decimal(numeric_obj["expected"], where=f"{where}.numeric.expected"),
            tolerance=tolerance,
            json_path=_optional_str(numeric_obj.get("json_path"), where=f"{where}.numeric.json_path"),
        )
    answer_mode: Literal["contains", "equals"] = "equals" if mode_raw == "equals" else "contains"
    return Expected(
        answer=_optional_str(data.get("answer"), where=f"{where}.answer"),
        answer_mode=answer_mode,
        case_sensitive=_optional_bool(data.get("case_sensitive", False), where=f"{where}.case_sensitive"),
        must_contain=_str_tuple(data.get("must_contain"), where=f"{where}.must_contain"),
        must_not_contain=_str_tuple(data.get("must_not_contain"), where=f"{where}.must_not_contain"),
        json_schema=schema_obj,
        regex=regex,
        regex_is_format=_optional_bool(data.get("regex_is_format", False), where=f"{where}.regex_is_format"),
        numeric=numeric,
        expects_refusal=_optional_bool(data.get("expects_refusal", False), where=f"{where}.expects_refusal"),
        judge_rubric=_optional_str(data.get("judge_rubric"), where=f"{where}.judge_rubric"),
    )


def _str_tuple(value: JsonValue | None, *, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ConfigError([f"{where}: expected a list of strings"])
    items: list[str] = []
    for index, item in enumerate(value):
        items.append(expect_str(item, where=f"{where}[{index}]"))
    return tuple(items)


def _optional_str(value: JsonValue | None, *, where: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError([f"{where}: expected a string"])
    stripped = value.strip()
    return stripped or None


def _optional_bool(value: JsonValue | None, *, where: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError([f"{where}: expected true or false"])
    return value
