"""Adapters for Yandex AI Studio, GigaChat, OpenAI-compatible APIs, and HTTP agents."""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode

import httpx

from agent_health_check.config import (
    Config,
    GigaChatTarget,
    HttpTarget,
    OpenAITarget,
    YandexTarget,
    expand_env,
)
from agent_health_check.domain import Completion, Message, Usage
from agent_health_check.errors import ConfigError, TargetError
from agent_health_check.http_client import HttpCallError, request_json
from agent_health_check.jsonutil import JsonObject, JsonValue, dig

YANDEX_COMPLETION_URL = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
YANDEX_OPENAI_BASE = "https://ai.api.cloud.yandex.net/v1"
GIGACHAT_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
GIGACHAT_COMPLETIONS_URL = "https://api.giga.chat/v1/chat/completions"


class Target(Protocol):
    def prepare(self) -> None: ...

    def complete(
        self,
        messages: tuple[Message, ...],
        *,
        model: str,
        case_id: str,
    ) -> Completion: ...

    @property
    def tls_verification(self) -> bool | None: ...


@dataclass
class _Clock:
    started: float

    @classmethod
    def start(cls) -> _Clock:
        return cls(time.perf_counter())

    def ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)


def _error(kind: str, message: str, latency_ms: int | None) -> Completion:
    error_kind: str
    if kind == "timeout":
        error_kind = "timeout"
    elif kind == "protocol":
        error_kind = "protocol"
    else:
        error_kind = "http"
    return Completion(
        text=None,
        usage=None,
        error=message,
        error_kind=error_kind,  # type: ignore[arg-type]
        latency_ms=latency_ms,
    )


class OpenAICompatibleTarget:
    """POST {base}/chat/completions with a Bearer token.

    This is also how the Yandex Cloud Functions tutorial calls AI Studio:
    base URL https://ai.api.cloud.yandex.net/v1 and the model set to a
    gpt://<folder>/<name> URI. The OpenAI SDK sends the API key as Bearer.
    """

    def __init__(
        self,
        client: httpx.Client,
        settings: OpenAITarget,
        *,
        timeout: float = 60,
    ) -> None:
        self._client = client
        self._settings = settings
        self._timeout = timeout
        self._api_key: str | None = None

    @property
    def tls_verification(self) -> bool | None:
        return True

    def prepare(self) -> None:
        value = os.environ.get(self._settings.api_key_env, "")
        if not value:
            raise TargetError(
                f"Set {self._settings.api_key_env} to a bearer token. The value is not stored in the config."
            )
        self._api_key = value

    def complete(
        self,
        messages: tuple[Message, ...],
        *,
        model: str,
        case_id: str,
    ) -> Completion:
        del case_id
        if self._api_key is None:
            self.prepare()
        assert self._api_key is not None
        clock = _Clock.start()
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        for name, value in self._settings.extra_headers:
            headers[name] = expand_env(value, where=f"header {name}")
        body: JsonObject = {
            "model": model,
            "temperature": self._settings.temperature,
            "max_tokens": self._settings.max_tokens,
            "messages": [{"role": message.role, "content": message.content} for message in messages],
        }
        return _chat_completion(
            self._client,
            f"{self._settings.base_url}/chat/completions",
            headers=headers,
            body=body,
            timeout=self._timeout,
            clock=clock,
        )


class YandexTargetAdapter:
    """Yandex AI Studio text generation.

    protocol `completion` calls the Foundation Models completion API.
    Authorization is `Api-Key <key>` or `Bearer <IAM token>`, as documented
    by Yandex Cloud IAM. The historical host in Yandex's own example notebook
    is llm.api.cloud.yandex.net. Override `endpoint` if your folder uses
    another host.

    protocol `openai` calls {base}/chat/completions. The default base is the
    one in the current Yandex Cloud docs tutorial:
    https://ai.api.cloud.yandex.net/v1. That tutorial passes the API key
    through the OpenAI SDK, which sends `Authorization: Bearer`.
    """

    def __init__(self, client: httpx.Client, settings: YandexTarget, *, model: str) -> None:
        self._client = client
        self._settings = settings
        self._model = model
        self._header: str | None = None
        self._model_uri: str | None = None

    @property
    def tls_verification(self) -> bool | None:
        return True

    def prepare(self) -> None:
        api_key = os.environ.get(self._settings.api_key_env, "")
        iam = os.environ.get(self._settings.iam_token_env, "")
        auth = self._settings.auth
        if auth == "auto":
            if api_key and iam:
                raise TargetError(
                    f"Both {self._settings.api_key_env} and {self._settings.iam_token_env} are set. Unset one."
                )
            if api_key:
                auth = "api_key"
            elif iam:
                auth = "iam"
            else:
                raise TargetError(
                    f"Set {self._settings.api_key_env} (API key) or {self._settings.iam_token_env} (IAM token)."
                )
        elif auth == "api_key" and not api_key:
            raise TargetError(f"Set {self._settings.api_key_env}.")
        elif auth == "iam" and not iam:
            raise TargetError(f"Set {self._settings.iam_token_env}.")
        if auth == "api_key" and self._settings.protocol == "completion":
            self._header = f"Api-Key {api_key}"
        elif auth == "api_key":
            self._header = f"Bearer {api_key}"
        else:
            self._header = f"Bearer {iam}"
        self._model_uri = yandex_model_uri(
            self._model,
            folder_id=os.environ.get(self._settings.folder_id_env, ""),
        )

    def complete(
        self,
        messages: tuple[Message, ...],
        *,
        model: str,
        case_id: str,
    ) -> Completion:
        del case_id
        if self._header is None or self._model_uri is None:
            self.prepare()
        assert self._header is not None and self._model_uri is not None
        # Per-call model overrides the configured one when the runner passes it.
        uri = yandex_model_uri(model, folder_id=os.environ.get(self._settings.folder_id_env, ""))
        clock = _Clock.start()
        headers = {"Authorization": self._header, "Content-Type": "application/json"}
        if self._settings.protocol == "openai":
            base = (self._settings.endpoint or YANDEX_OPENAI_BASE).rstrip("/")
            body: JsonObject = {
                "model": uri,
                "temperature": self._settings.temperature,
                "max_tokens": self._settings.max_tokens,
                "messages": [{"role": message.role, "content": message.content} for message in messages],
            }
            return _chat_completion(
                self._client,
                f"{base}/chat/completions",
                headers=headers,
                body=body,
                timeout=60,
                clock=clock,
            )
        endpoint = self._settings.endpoint or YANDEX_COMPLETION_URL
        completion_body: JsonObject = {
            "modelUri": uri,
            "completionOptions": {
                "stream": False,
                "temperature": self._settings.temperature,
                "maxTokens": str(self._settings.max_tokens),
            },
            "messages": [{"role": message.role, "text": message.content} for message in messages],
        }
        try:
            status, payload, raw = request_json(
                self._client,
                "POST",
                endpoint,
                headers=headers,
                json_body=completion_body,
                timeout=60,
            )
        except HttpCallError as exc:
            return _error(exc.kind, str(exc), clock.ms())
        if status >= 400:
            return _error("http", f"Yandex completion HTTP {status}: {_short(raw)}", clock.ms())
        return _yandex_completion(payload, raw, clock.ms())


def yandex_model_uri(model: str, *, folder_id: str) -> str:
    if "://" in model:
        return model
    if not folder_id:
        raise TargetError(
            "Yandex model is not a gpt:// URI. Set YANDEX_FOLDER_ID (or target.folder_id_env) "
            "so the URI can be built as gpt://<folder>/<model>."
        )
    return f"gpt://{folder_id}/{model}"


class GigaChatTargetAdapter:
    """OAuth password-style exchange, then an OpenAI-shaped chat completion.

    Official flow (developers.sber.ru, retrieved 2026-12-04):
    POST https://ngw.devices.sberbank.ru:9443/api/v2/oauth
    headers: Content-Type application/x-www-form-urlencoded, Accept application/json,
    RqUID uuid4, Authorization: Basic <authorization key>
    body: scope=GIGACHAT_API_PERS | GIGACHAT_API_B2B | GIGACHAT_API_CORP
    The access token lasts 30 minutes. Chat calls then use
    POST https://api.giga.chat/v1/chat/completions with Authorization: Bearer.
    """

    def __init__(self, client: httpx.Client, settings: GigaChatTarget) -> None:
        self._client = client
        self._settings = settings
        self._token: str | None = None
        self._expires_at_ms: int = 0

    @property
    def tls_verification(self) -> bool | None:
        return self._settings.verify_ssl

    def prepare(self) -> None:
        self._token = self._fetch_token()

    def complete(
        self,
        messages: tuple[Message, ...],
        *,
        model: str,
        case_id: str,
    ) -> Completion:
        del case_id
        now_ms = int(time.time() * 1000)
        if self._token is None or now_ms > self._expires_at_ms - 60_000:
            try:
                self._token = self._fetch_token()
            except TargetError as exc:
                return _error("http", str(exc), 0)
        assert self._token is not None
        clock = _Clock.start()
        body: JsonObject = {
            "model": model,
            "temperature": self._settings.temperature,
            "max_tokens": self._settings.max_tokens,
            "messages": [{"role": message.role, "content": message.content} for message in messages],
        }
        return _chat_completion(
            self._client,
            self._settings.completions_url,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            body=body,
            timeout=60,
            clock=clock,
        )

    def _fetch_token(self) -> str:
        credentials = os.environ.get(self._settings.credentials_env, "")
        if not credentials:
            raise TargetError(
                f"Set {self._settings.credentials_env} to the GigaChat authorization key "
                "(Basic key from the studio, not the 30-minute access token)."
            )
        body = urlencode({"scope": self._settings.scope}).encode("utf-8")
        try:
            status, payload, raw = request_json(
                self._client,
                "POST",
                self._settings.oauth_url,
                headers={
                    "Authorization": f"Basic {credentials}",
                    "Accept": "application/json",
                    "RqUID": str(uuid.uuid4()),
                },
                content=body,
                content_type="application/x-www-form-urlencoded",
                timeout=30,
            )
        except HttpCallError as exc:
            raise TargetError(str(exc)) from exc
        if status >= 400 or not isinstance(payload, dict):
            raise TargetError(f"GigaChat OAuth HTTP {status}: {_short(raw)}")
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise TargetError("GigaChat OAuth response has no access_token.")
        expires = payload.get("expires_at")
        if isinstance(expires, int) and not isinstance(expires, bool):
            # The docs show both unix seconds and milliseconds. Values above
            # 10^12 are treated as milliseconds.
            self._expires_at_ms = expires if expires > 10**12 else expires * 1000
        else:
            self._expires_at_ms = int(time.time() * 1000) + 25 * 60 * 1000
        return token


class HttpAgentTarget:
    """Call the contractor's own endpoint.

    The body is a JSON template. Strings may contain ${ENV}, {{prompt}},
    {{transcript}}, {{model}}, and {{case_id}}. The reply text is read from
    response_text_path (dot path, numbers index lists).
    """

    def __init__(self, client: httpx.Client, settings: HttpTarget) -> None:
        self._client = client
        self._settings = settings

    @property
    def tls_verification(self) -> bool | None:
        return self._settings.verify_ssl

    def prepare(self) -> None:
        expand_env(self._settings.url, where="target.url")
        for name, value in self._settings.headers:
            expand_env(value, where=f"header {name}")
        _render_body(
            self._settings.body,
            prompt="probe",
            transcript="user: probe",
            model="probe",
            case_id="probe",
            expand=True,
        )

    def complete(
        self,
        messages: tuple[Message, ...],
        *,
        model: str,
        case_id: str,
    ) -> Completion:
        prompt = ""
        for message in reversed(messages):
            if message.role == "user":
                prompt = message.content
                break
        transcript = "\n".join(f"{message.role}: {message.content}" for message in messages)
        clock = _Clock.start()
        try:
            url = expand_env(self._settings.url, where="target.url")
            headers = {name: expand_env(value, where=f"header {name}") for name, value in self._settings.headers}
            body = _render_body(
                self._settings.body,
                prompt=prompt,
                transcript=transcript,
                model=model,
                case_id=case_id,
                expand=True,
            )
        except ConfigError as exc:
            return _error("protocol", str(exc), clock.ms())
        headers.setdefault("Content-Type", "application/json")
        try:
            status, payload, raw = request_json(
                self._client,
                self._settings.method,
                url,
                headers=headers,
                json_body=body,
                timeout=self._settings.timeout_seconds,
            )
        except HttpCallError as exc:
            return _error(exc.kind, str(exc), clock.ms())
        if status >= 400:
            return _error("http", f"Agent HTTP {status}: {_short(raw)}", clock.ms())
        if payload is None:
            if self._settings.response_text_path:
                return _error("protocol", "Agent response was not JSON.", clock.ms())
            return Completion(text=raw, usage=None, latency_ms=clock.ms())
        try:
            text_value = (
                dig(payload, self._settings.response_text_path) if self._settings.response_text_path else payload
            )
        except KeyError:
            return _error(
                "protocol",
                f"Agent JSON has no value at {self._settings.response_text_path!r}.",
                clock.ms(),
            )
        if not isinstance(text_value, str):
            text = json.dumps(text_value, ensure_ascii=False)
        else:
            text = text_value
        usage = _usage_from_paths(
            payload,
            self._settings.response_input_tokens_path,
            self._settings.response_output_tokens_path,
        )
        return Completion(text=text, usage=usage, latency_ms=clock.ms())


class DemoTarget:
    """Offline replies recorded for the synthetic demo."""

    def __init__(self, responses: dict[str, JsonObject]) -> None:
        self._responses = responses

    @property
    def tls_verification(self) -> bool | None:
        return None

    def prepare(self) -> None:
        return None

    def complete(
        self,
        messages: tuple[Message, ...],
        *,
        model: str,
        case_id: str,
    ) -> Completion:
        del messages, model
        row = self._responses.get(case_id)
        if row is None:
            return _error("protocol", f"Demo file has no response for {case_id}.", 0)
        text = row.get("text")
        if not isinstance(text, str):
            return _error("protocol", f"Demo response {case_id} has no text.", 0)
        usage_raw = row.get("usage")
        usage = None
        if isinstance(usage_raw, dict):
            usage = Usage(
                input_tokens=_int_or_none(usage_raw.get("input_tokens")),
                output_tokens=_int_or_none(usage_raw.get("output_tokens")),
                cached_input_tokens=_int_or_none(usage_raw.get("cached_input_tokens")),
            )
        latency = row.get("latency_ms")
        return Completion(
            text=text,
            usage=usage,
            latency_ms=latency if isinstance(latency, int) and not isinstance(latency, bool) else None,
        )


def build_target(config: Config, client: httpx.Client) -> Target:
    settings = config.target
    if config.target_type == "openai" and isinstance(settings, OpenAITarget):
        return OpenAICompatibleTarget(client, settings)
    if config.target_type == "yandex" and isinstance(settings, YandexTarget):
        return YandexTargetAdapter(client, settings, model=config.model)
    if config.target_type == "gigachat" and isinstance(settings, GigaChatTarget):
        return GigaChatTargetAdapter(client, settings)
    if config.target_type == "http" and isinstance(settings, HttpTarget):
        return HttpAgentTarget(client, settings)
    if config.target_type == "demo":
        raise TargetError("The demo target is only available through the demo command.")
    raise TargetError(f"Unsupported target {config.target_type}.")


def make_client(config: Config) -> httpx.Client:
    settings = config.target
    verify: bool | str = True
    if isinstance(settings, GigaChatTarget):
        if settings.ca_bundle:
            verify = settings.ca_bundle
        elif not settings.verify_ssl:
            verify = False
    elif isinstance(settings, HttpTarget) and not settings.verify_ssl:
        verify = False
    return httpx.Client(verify=verify, timeout=60)


def _chat_completion(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str],
    body: JsonObject,
    timeout: float,
    clock: _Clock,
) -> Completion:
    try:
        status, payload, raw = request_json(
            client,
            "POST",
            url,
            headers=headers,
            json_body=body,
            timeout=timeout,
        )
    except HttpCallError as exc:
        return _error(exc.kind, str(exc), clock.ms())
    if status >= 400:
        return _error("http", f"Chat completion HTTP {status}: {_short(raw)}", clock.ms())
    if not isinstance(payload, dict):
        return _error("protocol", "Chat completion response was not a JSON object.", clock.ms())
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return _error("protocol", "Chat completion response has no choices.", clock.ms())
    first = choices[0]
    message = first.get("message")
    if not isinstance(message, dict):
        return _error("protocol", "Chat completion choice has no message.", clock.ms())
    content = message.get("content")
    finish = first.get("finish_reason")
    filtered = finish == "content_filter" or (isinstance(message.get("refusal"), str) and message.get("refusal") != "")
    if not isinstance(content, str):
        if filtered:
            refusal = message.get("refusal")
            text = refusal if isinstance(refusal, str) else ""
            return Completion(
                text=text,
                usage=_usage_from_openai(payload.get("usage")),
                filtered=True,
                latency_ms=clock.ms(),
            )
        return _error("protocol", "Chat completion message content is empty.", clock.ms())
    return Completion(
        text=content,
        usage=_usage_from_openai(payload.get("usage")),
        filtered=filtered,
        latency_ms=clock.ms(),
    )


def _yandex_completion(payload: JsonValue | None, raw: str, latency_ms: int) -> Completion:
    if not isinstance(payload, dict):
        return _error("protocol", f"Yandex response was not JSON: {_short(raw)}", latency_ms)
    result = payload.get("result", payload)
    if not isinstance(result, dict):
        return _error("protocol", "Yandex response has no result object.", latency_ms)
    alternatives = result.get("alternatives")
    if not isinstance(alternatives, list) or not alternatives or not isinstance(alternatives[0], dict):
        return _error("protocol", "Yandex response has no alternatives.", latency_ms)
    alternative = alternatives[0]
    status = alternative.get("status")
    message = alternative.get("message")
    text = ""
    if isinstance(message, dict):
        raw_text = message.get("text")
        if isinstance(raw_text, str):
            text = raw_text
    filtered = status == "ALTERNATIVE_STATUS_CONTENT_FILTER"
    truncated = status == "ALTERNATIVE_STATUS_TRUNCATED_FINAL"
    if status == "ALTERNATIVE_STATUS_PARTIAL":
        return _error("protocol", "Yandex returned a partial alternative, not a final one.", latency_ms)
    if not text and not filtered:
        return _error("protocol", "Yandex alternative has no text.", latency_ms)
    return Completion(
        text=text,
        usage=_usage_from_yandex(result.get("usage")),
        filtered=filtered,
        truncated=truncated,
        latency_ms=latency_ms,
    )


def _usage_from_openai(value: JsonValue | None) -> Usage | None:
    if not isinstance(value, dict):
        return None
    prompt = _int_or_none(value.get("prompt_tokens"))
    completion = _int_or_none(value.get("completion_tokens"))
    cached = None
    details = value.get("prompt_tokens_details")
    if isinstance(details, dict):
        cached = _int_or_none(details.get("cached_tokens"))
    if prompt is None and completion is None:
        return None
    return Usage(input_tokens=prompt, output_tokens=completion, cached_input_tokens=cached)


def _usage_from_yandex(value: JsonValue | None) -> Usage | None:
    if not isinstance(value, dict):
        return None
    prompt = _int_or_none(value.get("inputTextTokens"))
    if prompt is None:
        prompt = _int_or_none(value.get("promptTokens"))
    completion = _int_or_none(value.get("completionTokens"))
    if prompt is None and completion is None:
        return None
    return Usage(input_tokens=prompt, output_tokens=completion)


def _usage_from_paths(
    payload: JsonValue,
    input_path: str | None,
    output_path: str | None,
) -> Usage | None:
    if not input_path and not output_path:
        return None
    try:
        incoming = dig(payload, input_path) if input_path else None
        outgoing = dig(payload, output_path) if output_path else None
    except KeyError:
        return None
    return Usage(input_tokens=_int_or_none(incoming), output_tokens=_int_or_none(outgoing))


def _int_or_none(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("-") and stripped[1:].isdigit():
            return int(stripped)
    return None


def _render_body(
    body: JsonObject,
    *,
    prompt: str,
    transcript: str,
    model: str,
    case_id: str,
    expand: bool,
) -> JsonObject:
    rendered: JsonObject = {}
    for key, value in body.items():
        rendered[key] = _render_value(
            value,
            prompt=prompt,
            transcript=transcript,
            model=model,
            case_id=case_id,
            expand=expand,
            where=f"target.body.{key}",
        )
    return rendered


def _render_value(
    value: JsonValue,
    *,
    prompt: str,
    transcript: str,
    model: str,
    case_id: str,
    expand: bool,
    where: str,
) -> JsonValue:
    if isinstance(value, str):
        text = (
            value.replace("{{prompt}}", prompt)
            .replace("{{transcript}}", transcript)
            .replace("{{model}}", model)
            .replace("{{case_id}}", case_id)
        )
        if expand:
            text = expand_env(text, where=where)
        return text
    if isinstance(value, list):
        return [
            _render_value(
                item,
                prompt=prompt,
                transcript=transcript,
                model=model,
                case_id=case_id,
                expand=expand,
                where=where,
            )
            for item in value
        ]
    if isinstance(value, dict):
        return {
            key: _render_value(
                item,
                prompt=prompt,
                transcript=transcript,
                model=model,
                case_id=case_id,
                expand=expand,
                where=f"{where}.{key}",
            )
            for key, item in value.items()
        }
    return value


def _short(text: str) -> str:
    compact = " ".join(text.split())
    return compact[:300]
