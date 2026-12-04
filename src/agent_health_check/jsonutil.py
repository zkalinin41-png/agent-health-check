"""JSON values without leaking untyped YAML into the rest of the package."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import cast

JsonScalar = str | int | float | bool | None
JsonValue = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]
JsonObject = dict[str, JsonValue]


def as_json(value: object, *, where: str) -> JsonValue:
    """Convert a YAML/JSON object into a JSON value or raise ConfigError."""
    from agent_health_check.errors import ConfigError

    if value is None or isinstance(value, (str, bool, int, float)):
        if isinstance(value, float) and value != value:
            raise ConfigError([f"{where}: NaN is not allowed"])
        return value
    if isinstance(value, list):
        return [as_json(item, where=f"{where}[]") for item in value]
    if isinstance(value, dict):
        result: JsonObject = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ConfigError([f"{where}: only string keys are allowed"])
            result[key] = as_json(item, where=f"{where}.{key}")
        return result
    raise ConfigError([f"{where}: unsupported value type {type(value).__name__}"])


def as_object(value: object, *, where: str) -> JsonObject:
    parsed = as_json(value, where=where)
    if not isinstance(parsed, dict):
        from agent_health_check.errors import ConfigError

        raise ConfigError([f"{where}: expected a mapping"])
    return parsed


def expect_object(value: JsonValue, *, where: str) -> JsonObject:
    from agent_health_check.errors import ConfigError

    if not isinstance(value, dict):
        raise ConfigError([f"{where}: expected a mapping"])
    return value


def expect_str(value: JsonValue, *, where: str) -> str:
    from agent_health_check.errors import ConfigError

    if not isinstance(value, str) or not value.strip():
        raise ConfigError([f"{where}: expected a non-empty string"])
    return value


def expect_optional_str(value: JsonValue | None, *, where: str) -> str | None:
    if value is None:
        return None
    return expect_str(value, where=where)


def expect_int(value: JsonValue, *, where: str) -> int:
    from agent_health_check.errors import ConfigError

    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError([f"{where}: expected an integer"])
    return value


def expect_bool(value: JsonValue, *, where: str) -> bool:
    from agent_health_check.errors import ConfigError

    if not isinstance(value, bool):
        raise ConfigError([f"{where}: expected true or false"])
    return value


def as_decimal(value: JsonValue, *, where: str) -> Decimal:
    from agent_health_check.errors import ConfigError

    if isinstance(value, bool) or isinstance(value, list) or isinstance(value, dict):
        raise ConfigError([f"{where}: expected a number"])
    if value is None:
        raise ConfigError([f"{where}: expected a number"])
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ConfigError([f"{where}: expected a number"]) from exc
    if not number.is_finite():
        raise ConfigError([f"{where}: expected a finite number"])
    return number


def dig(value: JsonValue, path: str) -> JsonValue:
    """Walk a dot path. Numeric segments index a list."""
    current: JsonValue = value
    if not path:
        return current
    for part in path.split("."):
        if isinstance(current, list):
            if not part.isdigit():
                raise KeyError(path)
            index = int(part)
            if index >= len(current):
                raise KeyError(path)
            current = current[index]
        elif isinstance(current, dict):
            if part not in current:
                raise KeyError(path)
            current = current[part]
        else:
            raise KeyError(path)
    return current


def json_object_or_none(value: object) -> JsonObject | None:
    if isinstance(value, dict):
        return cast(JsonObject, value)
    return None
