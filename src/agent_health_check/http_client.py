"""Small HTTP wrapper so tests can pass an httpx.MockTransport."""

from __future__ import annotations

import httpx

from agent_health_check.jsonutil import JsonValue, as_json


class HttpCallError(Exception):
    def __init__(self, message: str, *, kind: str) -> None:
        super().__init__(message)
        self.kind = kind


def request_json(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: JsonValue | None = None,
    content: bytes | None = None,
    content_type: str | None = None,
    timeout: float,
    verify: bool | str = True,
) -> tuple[int, JsonValue | None, str]:
    """Return status, parsed JSON (or None), and the raw text.

    `verify` is accepted for callers that build their own client. The client
    passed in already carries its verify setting. This argument is kept so
    call sites stay explicit.
    """
    del verify  # verification is a property of the client
    request_headers = dict(headers)
    if content_type:
        request_headers["Content-Type"] = content_type
    try:
        if json_body is not None:
            response = client.request(
                method,
                url,
                headers=request_headers,
                json=json_body,
                timeout=timeout,
            )
        else:
            response = client.request(
                method,
                url,
                headers=request_headers,
                content=content,
                timeout=timeout,
            )
    except httpx.TimeoutException as exc:
        raise HttpCallError(f"Timed out after {timeout} seconds calling {url}", kind="timeout") from exc
    except httpx.HTTPError as exc:
        raise HttpCallError(f"Could not call {url}: {exc.__class__.__name__}", kind="http") from exc
    text = response.text
    parsed: JsonValue | None
    if not text.strip():
        parsed = None
    else:
        try:
            raw: object = response.json()
        except ValueError:
            parsed = None
        else:
            try:
                parsed = as_json(raw, where="response")
            except Exception:
                parsed = None
    return response.status_code, parsed, text[:4000]
