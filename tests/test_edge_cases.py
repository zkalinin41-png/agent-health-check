"""Clean failures: bad HTTP, a clock that has moved on, empty input, unicode."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from agent_health_check.cli import main

_GOLDEN = """
name: Shop
cases:
  - id: ping
    category: general
    criticality: critical
    request:
      user: ping
    expected:
      must_contain: ["pong"]
"""

_CONFIG = """
lang: en
model: gpt-4o
golden: golden.yaml
fail_on: critical
target:
  type: http
  url: https://agent.example.com/chat
  body:
    message: "{{prompt}}"
  response_text_path: answer
  timeout_seconds: 3
"""


def _project(tmp_path: Path) -> Path:
    (tmp_path / "golden.yaml").write_text(_GOLDEN, encoding="utf-8")
    config = tmp_path / "healthcheck.yaml"
    config.write_text(_CONFIG, encoding="utf-8")
    return config


def _patch(monkeypatch: pytest.MonkeyPatch, handler: object) -> None:
    def fake_client(*args: object, **kwargs: object) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]

    monkeypatch.setattr("agent_health_check.cli.make_client", fake_client)


def _assert_no_traceback(capsys: pytest.CaptureFixture[str]) -> str:
    captured = capsys.readouterr()
    blob = captured.out + captured.err
    assert "Traceback" not in blob
    return blob


def test_http_500_is_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _project(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream exploded")

    _patch(monkeypatch, handler)
    code = main(["run", "--config", str(config), "--out", str(tmp_path / "out")])
    blob = _assert_no_traceback(capsys)
    assert code == 2
    report = (tmp_path / "out" / "report.json").read_text(encoding="utf-8")
    assert "HTTP 500" in report
    assert "upstream exploded" in report
    assert "Traceback" not in blob


def test_non_json_and_junk_json_are_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _project(tmp_path)

    def junk(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<<<not-json>>>")

    _patch(monkeypatch, junk)
    code = main(["run", "--config", str(config), "--out", str(tmp_path / "junk")])
    _assert_no_traceback(capsys)
    assert code == 2
    text = (tmp_path / "junk" / "report.json").read_text(encoding="utf-8")
    assert "not JSON" in text

    def wrong_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["nope"])

    _patch(monkeypatch, wrong_shape)
    code = main(["run", "--config", str(config), "--out", str(tmp_path / "shape")])
    _assert_no_traceback(capsys)
    assert code == 2
    shape = (tmp_path / "shape" / "report.json").read_text(encoding="utf-8")
    assert "no value" in shape
    assert "Traceback" not in shape


def test_timeout_is_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _project(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("slow", request=request)

    _patch(monkeypatch, handler)
    code = main(["run", "--config", str(config), "--out", str(tmp_path / "out")])
    _assert_no_traceback(capsys)
    assert code == 2
    report = (tmp_path / "out" / "report.json").read_text(encoding="utf-8")
    assert "Timed out" in report
    assert '"status": "error"' in report


def test_unwritable_output_dir_is_a_clean_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    code = main(["demo", "--lang", "en", "--out", str(blocker / "child")])
    blob = _assert_no_traceback(capsys)
    assert code == 1
    assert blob.strip() != ""


def test_empty_golden_set_is_a_clean_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "golden.yaml").write_text("name: Empty\ncases: []\n", encoding="utf-8")
    config = tmp_path / "healthcheck.yaml"
    config.write_text(
        """
lang: en
model: gpt-4o
golden: golden.yaml
target:
  type: http
  url: https://agent.example.com/chat
  body:
    message: "{{prompt}}"
  response_text_path: answer
""",
        encoding="utf-8",
    )
    code = main(["run", "--config", str(config), "--out", str(tmp_path / "out")])
    blob = _assert_no_traceback(capsys)
    assert code == 1
    assert "non-empty" in blob


def test_unicode_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "golden.yaml").write_text(
        """
name: Shop
name_en: "Unicode shop"
cases:
  - id: tokyo
    category: delivery
    criticality: normal
    request:
      user: "Доставка в Токио 東京?"
    expected:
      must_contain:
        - "東京"
        - "500 ₽"
""",
        encoding="utf-8",
    )
    config = tmp_path / "healthcheck.yaml"
    config.write_text(
        """
lang: en
model: gpt-4o
golden: golden.yaml
fail_on: critical
target:
  type: http
  url: https://agent.example.com/chat
  body:
    message: "{{prompt}}"
  response_text_path: answer
""",
        encoding="utf-8",
    )
    reply = "Доставка 500 ₽, адрес Токио 東京."

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read().decode("utf-8")
        assert "東京" in body
        return httpx.Response(200, json={"answer": reply})

    _patch(monkeypatch, handler)
    code = main(["run", "--config", str(config), "--out", str(tmp_path / "out")])
    _assert_no_traceback(capsys)
    assert code == 0
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert "Unicode shop" in html
    assert "東京" in html
    assert "500 ₽" in html
    saved = (tmp_path / "out" / "report.json").read_text(encoding="utf-8")
    assert reply in saved
