"""Run configuration. Secrets are environment variable names, never values."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from agent_health_check.domain import FailOn, Lang
from agent_health_check.errors import ConfigError
from agent_health_check.jsonutil import JsonObject, JsonValue, expect_bool, expect_int, expect_str

_ENV = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_LANGS = {"ru", "en"}
_FAIL = {"critical", "any", "none"}
_TARGET_TYPES = {"yandex", "gigachat", "openai", "http", "demo"}
_YANDEX_PROTOCOLS = {"completion", "openai"}
_GIGACHAT_SCOPES = {"GIGACHAT_API_PERS", "GIGACHAT_API_B2B", "GIGACHAT_API_CORP"}


@dataclass(frozen=True)
class YandexTarget:
    protocol: str
    endpoint: str | None
    auth: str
    api_key_env: str
    iam_token_env: str
    folder_id_env: str
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class GigaChatTarget:
    oauth_url: str
    completions_url: str
    credentials_env: str
    scope: str
    verify_ssl: bool
    ca_bundle: str | None
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class OpenAITarget:
    base_url: str
    api_key_env: str
    temperature: float
    max_tokens: int
    extra_headers: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class HttpTarget:
    url: str
    method: str
    timeout_seconds: float
    headers: tuple[tuple[str, str], ...]
    body: JsonObject
    response_text_path: str
    response_input_tokens_path: str | None
    response_output_tokens_path: str | None
    verify_ssl: bool


@dataclass(frozen=True)
class DemoTargetConfig:
    responses_file: str | None


TargetConfig = YandexTarget | GigaChatTarget | OpenAITarget | HttpTarget | DemoTargetConfig


@dataclass(frozen=True)
class JudgeConfig:
    enabled: bool
    model: str | None
    target: OpenAITarget | None


@dataclass(frozen=True)
class Config:
    lang: Lang
    warn_days: int
    requests_per_month: int | None
    requests_per_month_note: str | None
    golden_path: Path
    baseline_path: Path
    out_dir: Path
    model: str
    fail_on: FailOn
    target_type: str
    target: TargetConfig
    judge: JudgeConfig
    temperature: float
    max_tokens: int
    synthetic: bool = False


def load_config(path: Path) -> Config:
    from agent_health_check.golden import load_mapping

    data = load_mapping(path)
    return parse_config(data, base_dir=path.parent)


def parse_config(data: JsonObject, *, base_dir: Path) -> Config:
    lang_raw = data.get("lang", "ru")
    if not isinstance(lang_raw, str) or lang_raw not in _LANGS:
        raise ConfigError(["lang: use ru or en"])
    lang: Lang = "ru" if lang_raw == "ru" else "en"
    warn_days = expect_int(data.get("warn_days", 30), where="warn_days")
    if warn_days < 0:
        raise ConfigError(["warn_days: must be >= 0"])
    monthly = data.get("requests_per_month")
    requests_per_month = None if monthly is None else expect_int(monthly, where="requests_per_month")
    if requests_per_month is not None and requests_per_month < 0:
        raise ConfigError(["requests_per_month: must be >= 0"])
    note = data.get("requests_per_month_note")
    if note is not None and not isinstance(note, str):
        raise ConfigError(["requests_per_month_note: expected a string"])
    golden = _path(data.get("golden", "golden.yaml"), base_dir=base_dir, where="golden")
    baseline = _path(
        data.get("baseline", ".agent-health-check/baseline.json"),
        base_dir=base_dir,
        where="baseline",
    )
    out_dir = _path(data.get("out_dir", "reports"), base_dir=base_dir, where="out_dir")
    model = expect_str(data.get("model", ""), where="model")
    fail_raw = data.get("fail_on", "critical")
    if not isinstance(fail_raw, str) or fail_raw not in _FAIL:
        raise ConfigError(["fail_on: use critical, any, or none"])
    fail_on: FailOn = fail_raw  # type: ignore[assignment]
    temperature = _float(data.get("temperature", 0), where="temperature")
    max_tokens = expect_int(data.get("max_tokens", 800), where="max_tokens")
    target_raw = data.get("target")
    if not isinstance(target_raw, dict):
        raise ConfigError(["target: expected a mapping"])
    target_type = expect_str(target_raw.get("type", ""), where="target.type")
    if target_type not in _TARGET_TYPES:
        raise ConfigError(["target.type: use yandex, gigachat, openai, http, or demo"])
    target = _parse_target(target_type, target_raw, temperature=temperature, max_tokens=max_tokens)
    judge = _parse_judge(data.get("judge"), temperature=temperature, max_tokens=max_tokens)
    return Config(
        lang=lang,
        warn_days=warn_days,
        requests_per_month=requests_per_month,
        requests_per_month_note=note if isinstance(note, str) else None,
        golden_path=golden,
        baseline_path=baseline,
        out_dir=out_dir,
        model=model,
        fail_on=fail_on,
        target_type=target_type,
        target=target,
        judge=judge,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def expand_env(value: str, *, where: str) -> str:
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        found = os.environ.get(name)
        if found is None or found == "":
            missing.append(name)
            return ""
        return found

    expanded = _ENV.sub(replace, value)
    if missing:
        names = ", ".join(sorted(set(missing)))
        raise ConfigError([f"{where}: environment variable is not set: {names}"])
    return expanded


def _parse_target(
    target_type: str,
    data: JsonObject,
    *,
    temperature: float,
    max_tokens: int,
) -> TargetConfig:
    if target_type == "demo":
        responses = data.get("responses_file")
        if responses is not None and not isinstance(responses, str):
            raise ConfigError(["target.responses_file: expected a string"])
        return DemoTargetConfig(responses_file=responses if isinstance(responses, str) else None)
    if target_type == "yandex":
        protocol = data.get("protocol", "completion")
        if not isinstance(protocol, str) or protocol not in _YANDEX_PROTOCOLS:
            raise ConfigError(["target.protocol: use completion or openai"])
        endpoint = data.get("endpoint")
        if endpoint is not None and not isinstance(endpoint, str):
            raise ConfigError(["target.endpoint: expected a string"])
        auth = data.get("auth", "auto")
        if not isinstance(auth, str) or auth not in {"auto", "api_key", "iam"}:
            raise ConfigError(["target.auth: use auto, api_key, or iam"])
        return YandexTarget(
            protocol=protocol,
            endpoint=endpoint if isinstance(endpoint, str) else None,
            auth=auth,
            api_key_env=_env_name(data.get("api_key_env", "YANDEX_API_KEY"), where="target.api_key_env"),
            iam_token_env=_env_name(data.get("iam_token_env", "YANDEX_IAM_TOKEN"), where="target.iam_token_env"),
            folder_id_env=_env_name(data.get("folder_id_env", "YANDEX_FOLDER_ID"), where="target.folder_id_env"),
            temperature=_float(data.get("temperature", temperature), where="target.temperature"),
            max_tokens=expect_int(data.get("max_tokens", max_tokens), where="target.max_tokens"),
        )
    if target_type == "gigachat":
        scope = data.get("scope", "GIGACHAT_API_PERS")
        if not isinstance(scope, str) or scope not in _GIGACHAT_SCOPES:
            raise ConfigError(["target.scope: use GIGACHAT_API_PERS, GIGACHAT_API_B2B, or GIGACHAT_API_CORP"])
        ca_bundle = data.get("ca_bundle")
        if ca_bundle is not None and not isinstance(ca_bundle, str):
            raise ConfigError(["target.ca_bundle: expected a string"])
        return GigaChatTarget(
            oauth_url=_str_or(
                data.get("oauth_url"),
                "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
                where="target.oauth_url",
            ),
            completions_url=_str_or(
                data.get("completions_url"),
                "https://api.giga.chat/v1/chat/completions",
                where="target.completions_url",
            ),
            credentials_env=_env_name(
                data.get("credentials_env", "GIGACHAT_CREDENTIALS"),
                where="target.credentials_env",
            ),
            scope=scope,
            verify_ssl=expect_bool(data.get("verify_ssl", True), where="target.verify_ssl"),
            ca_bundle=ca_bundle if isinstance(ca_bundle, str) else None,
            temperature=_float(data.get("temperature", temperature), where="target.temperature"),
            max_tokens=expect_int(data.get("max_tokens", max_tokens), where="target.max_tokens"),
        )
    if target_type == "openai":
        return _openai_target(data, temperature=temperature, max_tokens=max_tokens, where="target")
    return _http_target(data)


def _openai_target(data: JsonObject, *, temperature: float, max_tokens: int, where: str) -> OpenAITarget:
    headers = _headers(data.get("headers"), where=f"{where}.headers")
    return OpenAITarget(
        base_url=_str_or(
            data.get("base_url"),
            "https://api.openai.com/v1",
            where=f"{where}.base_url",
        ).rstrip("/"),
        api_key_env=_env_name(data.get("api_key_env", "OPENAI_API_KEY"), where=f"{where}.api_key_env"),
        temperature=_float(data.get("temperature", temperature), where=f"{where}.temperature"),
        max_tokens=expect_int(data.get("max_tokens", max_tokens), where=f"{where}.max_tokens"),
        extra_headers=headers,
    )


def _http_target(data: JsonObject) -> HttpTarget:
    body = data.get("body")
    if not isinstance(body, dict) or not body:
        raise ConfigError(["target.body: expected a JSON object template"])
    return HttpTarget(
        url=expect_str(data.get("url", ""), where="target.url"),
        method=_str_or(data.get("method"), "POST", where="target.method").upper(),
        timeout_seconds=_float(data.get("timeout_seconds", 60), where="target.timeout_seconds"),
        headers=_headers(data.get("headers"), where="target.headers"),
        body=body,
        response_text_path=_str_or(data.get("response_text_path"), "", where="target.response_text_path"),
        response_input_tokens_path=_optional_path(data.get("response_input_tokens_path")),
        response_output_tokens_path=_optional_path(data.get("response_output_tokens_path")),
        verify_ssl=expect_bool(data.get("verify_ssl", True), where="target.verify_ssl"),
    )


def _parse_judge(value: JsonValue | None, *, temperature: float, max_tokens: int) -> JudgeConfig:
    if value is None:
        return JudgeConfig(enabled=False, model=None, target=None)
    if not isinstance(value, dict):
        raise ConfigError(["judge: expected a mapping"])
    enabled = expect_bool(value.get("enabled", False), where="judge.enabled")
    model_raw = value.get("model")
    model = model_raw if isinstance(model_raw, str) and model_raw.strip() else None
    raw_target = value.get("target")
    target: OpenAITarget | None = None
    if raw_target is not None:
        if not isinstance(raw_target, dict):
            raise ConfigError(["judge.target: expected a mapping"])
        kind = raw_target.get("type", "openai")
        if kind != "openai":
            raise ConfigError(["judge.target.type: the judge target must be type openai"])
        target = _openai_target(raw_target, temperature=temperature, max_tokens=max_tokens, where="judge.target")
    if enabled and (model is None or target is None):
        raise ConfigError(["judge: when enabled, set model and an openai target"])
    return JudgeConfig(enabled=enabled, model=model, target=target)


def _headers(value: JsonValue | None, *, where: str) -> tuple[tuple[str, str], ...]:
    if value is None:
        return ()
    if not isinstance(value, dict):
        raise ConfigError([f"{where}: expected a mapping of header names"])
    items: list[tuple[str, str]] = []
    for key, item in value.items():
        if not isinstance(item, str):
            raise ConfigError([f"{where}.{key}: expected a string"])
        items.append((str(key), item))
    return tuple(items)


def _path(value: JsonValue | None, *, base_dir: Path, where: str) -> Path:
    text = expect_str(value if isinstance(value, str) else "", where=where)
    path = Path(text)
    if not path.is_absolute():
        path = base_dir / path
    return path


def _env_name(value: JsonValue | None, *, where: str) -> str:
    text = expect_str(value if isinstance(value, str) else "", where=where)
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", text):
        raise ConfigError([f"{where}: expected an environment variable name"])
    return text


def _str_or(value: JsonValue | None, default: str, *, where: str) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or not value.strip():
        raise ConfigError([f"{where}: expected a string"])
    return value


def _optional_path(value: JsonValue | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(["token path: expected a string"])
    return value


def _float(value: JsonValue | None, *, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError([f"{where}: expected a number"])
    return float(value)
