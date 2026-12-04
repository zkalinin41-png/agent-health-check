from __future__ import annotations

import json
import socket
from datetime import date
from pathlib import Path

import httpx

from agent_health_check.cli import main
from agent_health_check.demo import load_demo_parts
from agent_health_check.i18n import TEXT


def test_translation_keys_match() -> None:
    for key, value in TEXT.items():
        assert set(value) == {"ru", "en"}, key
        assert "\u2014" not in value["ru"]
        assert "\u2014" not in value["en"]


def test_demo_is_offline_and_shows_the_mix(tmp_path: Path, monkeypatch: object) -> None:
    def boom(*args: object, **kwargs: object) -> object:
        raise AssertionError("demo tried to open a socket")

    monkeypatch.setattr(socket, "socket", boom)  # type: ignore[attr-defined]
    code = main(["demo", "--lang", "ru", "--out", str(tmp_path / "ru")])
    assert code == 0
    code_en = main(["--demo", "--lang", "en", "--out", str(tmp_path / "en")])
    assert code_en == 0
    report = json.loads((tmp_path / "ru" / "report.json").read_text(encoding="utf-8"))
    assert report["synthetic"] is True
    by_id = {case["id"]: case for case in report["cases"]}
    assert by_id["delivery-days"]["status"] == "pass"
    assert by_id["return-window"]["status"] == "worse"
    assert by_id["return-window"]["regressed"] is True
    assert by_id["order-json"]["status"] == "format_break"
    assert by_id["order-json"]["regressed"] is True
    assert by_id["payment-methods"]["status"] == "pass"
    assert report["summary"]["light"] == "red"
    assert report["summary"]["critical_failed"] == 1
    assert report["lifecycle"]["matched_id"] == "gpt-5"
    assert report["lifecycle"]["shutdown_date"] == "2026-12-11"
    days_left = (date(2026, 12, 11) - date.today()).days
    if days_left < 0:
        assert report["lifecycle"]["level"] == "past"
    elif days_left <= 30:
        assert report["lifecycle"]["level"] == "warning"
    else:
        assert report["lifecycle"]["level"] == "ok"
    assert report["cost"]["monthly"]["currency"] == "USD"
    html = (tmp_path / "ru" / "report.html").read_text(encoding="utf-8")
    assert "Что сказать подрядчику" in html
    assert "Нет обязательного текста" in html
    assert "СИНТЕТИЧЕСКИЕ ДАННЫЕ" in html
    assert "return-window" in html
    assert "\u2014" not in html
    en_html = (tmp_path / "en" / "report.html").read_text(encoding="utf-8")
    assert "What to tell the contractor" in en_html
    assert "SYNTHETIC DATA" in en_html


def test_init_validate_and_accept(tmp_path: Path) -> None:
    assert main(["init", "--dir", str(tmp_path)]) == 0
    assert main(["init", "--dir", str(tmp_path)]) == 1
    assert main(["validate", "--config", str(tmp_path / "healthcheck.yaml")]) == 0
    demo_dir = tmp_path / "demo"
    assert main(["demo", "--lang", "en", "--out", str(demo_dir)]) == 0
    baseline = tmp_path / "baseline.json"
    assert main(["accept", "--run", str(demo_dir / "report.json"), "--baseline", str(baseline)]) == 0
    saved = json.loads(baseline.read_text(encoding="utf-8"))
    statuses = {key: value["status"] for key, value in saved["cases"].items()}
    assert statuses["return-window"] == "worse"


def test_run_http_target_with_mock(tmp_path: Path, monkeypatch: object) -> None:
    golden = tmp_path / "golden.yaml"
    golden.write_text(
        """
name: Shop
cases:
  - id: ping
    category: general
    criticality: critical
    request:
      user: ping
    expected:
      must_contain: ["pong"]
""",
        encoding="utf-8",
    )
    config = tmp_path / "healthcheck.yaml"
    config.write_text(
        """
lang: en
model: gpt-5
golden: golden.yaml
baseline: baseline.json
out_dir: out
fail_on: critical
requests_per_month: 10
target:
  type: http
  url: https://agent.example.com/chat
  headers:
    Authorization: "Bearer ${AGENT_HTTP_TOKEN}"
  body:
    message: "{{prompt}}"
  response_text_path: answer
  response_input_tokens_path: usage.in
  response_output_tokens_path: usage.out
""",
        encoding="utf-8",
    )
    import os

    os.environ["AGENT_HTTP_TOKEN"] = "tok"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"answer": "pong", "usage": {"in": 1000, "out": 1000}})

    real_client = httpx.Client

    def fake_client(*args: object, **kwargs: object) -> httpx.Client:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("agent_health_check.cli.make_client", fake_client)  # type: ignore[attr-defined]
    code = main(["run", "--config", str(config), "--out", str(tmp_path / "out")])
    assert code == 0
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert report["cases"][0]["status"] == "pass"
    assert report["cost"]["per_case"][0]["estimate"]["currency"] == "USD"


def test_critical_failure_exits_2(tmp_path: Path, monkeypatch: object) -> None:
    golden = tmp_path / "golden.yaml"
    golden.write_text(
        """
name: Shop
cases:
  - id: ping
    category: general
    criticality: critical
    request:
      user: ping
    expected:
      must_contain: ["pong"]
""",
        encoding="utf-8",
    )
    config = tmp_path / "healthcheck.yaml"
    config.write_text(
        """
lang: ru
model: gpt-5
golden: golden.yaml
out_dir: out
target:
  type: http
  url: https://agent.example.com/chat
  body:
    message: "{{prompt}}"
  response_text_path: answer
""",
        encoding="utf-8",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"answer": "nope"})

    def fake_client(*args: object, **kwargs: object) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr("agent_health_check.cli.make_client", fake_client)  # type: ignore[attr-defined]
    code = main(["run", "--config", str(config)])
    assert code == 2


def test_demo_loader_labels_synthetic() -> None:
    golden, _target, baseline = load_demo_parts()
    assert golden.synthetic is True
    assert baseline.synthetic is True
    assert {case.id for case in golden.cases} == {
        "delivery-days",
        "return-window",
        "order-json",
        "payment-methods",
    }


def test_repo_has_no_emdash() -> None:
    root = Path(__file__).resolve().parents[1]
    skip = {".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
    offenders: list[str] = []
    for path in root.rglob("*"):
        if any(part in skip for part in path.parts):
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() in {".png", ".jpg", ".gif", ".webp", ".pyc"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "\u2014" in text:
            offenders.append(str(path.relative_to(root)))
    assert offenders == []
