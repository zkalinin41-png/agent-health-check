from __future__ import annotations

import json

import httpx

from agent_health_check.config import GigaChatTarget, HttpTarget, OpenAITarget, YandexTarget
from agent_health_check.domain import Message
from agent_health_check.targets import (
    GigaChatTargetAdapter,
    HttpAgentTarget,
    OpenAICompatibleTarget,
    YandexTargetAdapter,
    yandex_model_uri,
)


def test_yandex_completion_shape(monkeypatch: object) -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content.decode())
        return httpx.Response(
            200,
            json={
                "result": {
                    "alternatives": [
                        {
                            "message": {"role": "assistant", "text": "14 дней"},
                            "status": "ALTERNATIVE_STATUS_FINAL",
                        }
                    ],
                    "usage": {"inputTextTokens": "10", "completionTokens": "4"},
                }
            },
        )

    monkeypatch.setattr("os.environ", {"YANDEX_API_KEY": "test-key", "YANDEX_FOLDER_ID": "b1folder"})  # type: ignore[attr-defined]
    import os

    os.environ["YANDEX_API_KEY"] = "test-key"
    os.environ["YANDEX_FOLDER_ID"] = "b1folder"
    os.environ.pop("YANDEX_IAM_TOKEN", None)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = YandexTargetAdapter(
        client,
        YandexTarget(
            protocol="completion",
            endpoint=None,
            auth="api_key",
            api_key_env="YANDEX_API_KEY",
            iam_token_env="YANDEX_IAM_TOKEN",
            folder_id_env="YANDEX_FOLDER_ID",
            temperature=0,
            max_tokens=100,
        ),
        model="yandexgpt-5.1",
    )
    result = target.complete(
        (Message(role="user", content="срок возврата"),),
        model="yandexgpt-5.1",
        case_id="return",
    )
    assert result.text == "14 дней"
    assert result.usage is not None
    assert result.usage.input_tokens == 10
    assert seen["auth"] == "Api-Key test-key"
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["modelUri"] == "gpt://b1folder/yandexgpt-5.1"
    assert body["completionOptions"]["stream"] is False
    assert body["completionOptions"]["maxTokens"] == "100"
    assert body["messages"][0]["text"] == "срок возврата"
    assert "llm.api.cloud.yandex.net/foundationModels/v1/completion" in str(seen["url"])


def test_yandex_iam_bearer(monkeypatch: object) -> None:
    del monkeypatch
    import os

    os.environ["YANDEX_IAM_TOKEN"] = "iam-token"
    os.environ.pop("YANDEX_API_KEY", None)
    os.environ["YANDEX_FOLDER_ID"] = "b1folder"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer iam-token"
        return httpx.Response(
            200,
            json={
                "result": {
                    "alternatives": [{"message": {"text": "ok"}, "status": "ALTERNATIVE_STATUS_FINAL"}],
                    "usage": {"inputTextTokens": 1, "completionTokens": 1},
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = YandexTargetAdapter(
        client,
        YandexTarget(
            protocol="completion",
            endpoint=None,
            auth="iam",
            api_key_env="YANDEX_API_KEY",
            iam_token_env="YANDEX_IAM_TOKEN",
            folder_id_env="YANDEX_FOLDER_ID",
            temperature=0,
            max_tokens=10,
        ),
        model="yandexgpt-5.1",
    )
    assert target.complete((Message("user", "hi"),), model="yandexgpt-5.1", case_id="a").text == "ok"


def test_yandex_openai_protocol_uses_bearer_and_studio_host() -> None:
    import os

    os.environ["YANDEX_API_KEY"] = "studio-key"
    os.environ["YANDEX_FOLDER_ID"] = "b1folder"
    os.environ.pop("YANDEX_IAM_TOKEN", None)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer studio-key"
        assert request.url.host == "ai.api.cloud.yandex.net"
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content.decode())
        assert body["model"] == "gpt://b1folder/yandexgpt-5.1"
        assert body["messages"][0]["content"] == "hi"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "pong"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = YandexTargetAdapter(
        client,
        YandexTarget(
            protocol="openai",
            endpoint=None,
            auth="api_key",
            api_key_env="YANDEX_API_KEY",
            iam_token_env="YANDEX_IAM_TOKEN",
            folder_id_env="YANDEX_FOLDER_ID",
            temperature=0,
            max_tokens=10,
        ),
        model="yandexgpt-5.1",
    )
    assert target.complete((Message("user", "hi"),), model="yandexgpt-5.1", case_id="a").text == "pong"


def test_gigachat_oauth_then_chat() -> None:
    import os

    os.environ["GIGACHAT_CREDENTIALS"] = "base64key"
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path.endswith("/oauth"):
            assert request.headers["Authorization"] == "Basic base64key"
            assert request.headers["RqUID"]
            assert b"scope=GIGACHAT_API_PERS" in request.content
            return httpx.Response(200, json={"access_token": "access", "expires_at": 1_700_000_000_000})
        assert request.headers["Authorization"] == "Bearer access"
        body = json.loads(request.content.decode())
        assert body["model"] == "GigaChat-2"
        assert body["messages"][0]["content"] == "привет"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "14 дней"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 2},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = GigaChatTargetAdapter(
        client,
        GigaChatTarget(
            oauth_url="https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
            completions_url="https://api.giga.chat/v1/chat/completions",
            credentials_env="GIGACHAT_CREDENTIALS",
            scope="GIGACHAT_API_PERS",
            verify_ssl=True,
            ca_bundle=None,
            temperature=0,
            max_tokens=50,
        ),
    )
    result = target.complete((Message("user", "привет"),), model="GigaChat-2", case_id="a")
    assert result.text == "14 дней"
    assert calls[0].endswith("/api/v2/oauth")
    assert calls[1].endswith("/v1/chat/completions")


def test_openai_compatible_bearer() -> None:
    import os

    os.environ["OPENAI_API_KEY"] = "sk-test"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk-test"
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 1}},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = OpenAICompatibleTarget(
        client,
        OpenAITarget(
            base_url="https://api.openai.com/v1",
            api_key_env="OPENAI_API_KEY",
            temperature=0,
            max_tokens=20,
            extra_headers=(),
        ),
    )
    result = target.complete((Message("user", "hi"),), model="gpt-5", case_id="a")
    assert result.text == "ok"
    assert result.usage is not None
    assert result.usage.cached_input_tokens == 1


def test_http_agent_paths_and_placeholders() -> None:
    import os

    os.environ["AGENT_HTTP_TOKEN"] = "secret-token"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer secret-token"
        body = json.loads(request.content.decode())
        assert body["message"] == "где заказ"
        assert body["case_id"] == "order-1"
        return httpx.Response(200, json={"answer": "в пути", "usage": {"in": 5, "out": 2}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = HttpAgentTarget(
        client,
        HttpTarget(
            url="https://agent.example.com/chat",
            method="POST",
            timeout_seconds=5,
            headers=(("Authorization", "Bearer ${AGENT_HTTP_TOKEN}"),),
            body={"message": "{{prompt}}", "case_id": "{{case_id}}"},
            response_text_path="answer",
            response_input_tokens_path="usage.in",
            response_output_tokens_path="usage.out",
            verify_ssl=True,
        ),
    )
    result = target.complete((Message("user", "где заказ"),), model="gpt-5", case_id="order-1")
    assert result.text == "в пути"
    assert result.usage is not None
    assert result.usage.input_tokens == 5
    assert result.usage.output_tokens == 2


def test_timeout_is_an_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("slow", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = OpenAICompatibleTarget(
        client,
        OpenAITarget(
            base_url="https://api.openai.com/v1",
            api_key_env="OPENAI_API_KEY",
            temperature=0,
            max_tokens=10,
            extra_headers=(),
        ),
    )
    import os

    os.environ["OPENAI_API_KEY"] = "sk-test"
    result = target.complete((Message("user", "hi"),), model="gpt-5", case_id="a")
    assert result.error_kind == "timeout"
    assert result.text is None


def test_uri_builder() -> None:
    assert yandex_model_uri("gpt://b1/yandexgpt-5.1", folder_id="") == "gpt://b1/yandexgpt-5.1"
    assert yandex_model_uri("yandexgpt-5.1", folder_id="b1") == "gpt://b1/yandexgpt-5.1"
