from __future__ import annotations

import json
import re
import socket
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from agent_health_check.cli import main
from agent_health_check.demo import demo_config, load_demo_parts
from agent_health_check.i18n import TEXT
from agent_health_check.lifecycle import bundled_registry, lookup
from agent_health_check.report_html import render_html
from agent_health_check.runner import execute

_CYRILLIC = re.compile(r"[А-Яа-яЁё]+")


def test_translation_keys_match() -> None:
    for key, value in TEXT.items():
        assert set(value) == {"ru", "en"}, key
        assert "\u2014" not in value["ru"]
        assert "\u2014" not in value["en"]
        assert _CYRILLIC.search(value["en"]) is None, key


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
    assert report["lifecycle"]["level"] == "warning"
    assert report["lifecycle"]["days_left"] == 7
    assert report["run_id"] == "20261204T173555Z"
    assert report["started_at"] == "2026-12-04T17:35:55+00:00"
    assert report["golden_name"] == "Лавка Пример (synthetic)"
    again = tmp_path / "ru-again"
    assert main(["demo", "--lang", "ru", "--out", str(again)]) == 0
    assert (again / "report.json").read_text(encoding="utf-8") == (tmp_path / "ru" / "report.json").read_text(
        encoding="utf-8"
    )
    assert report["cost"]["monthly"]["currency"] == "USD"
    html = (tmp_path / "ru" / "report.html").read_text(encoding="utf-8")
    assert "Что сказать подрядчику" in html
    assert "Нет обязательного текста" in html
    assert "СИНТЕТИЧЕСКИЕ ДАННЫЕ" in html
    assert "return-window" in html
    assert "\u2014" not in html
    en_html = (tmp_path / "en" / "report.html").read_text(encoding="utf-8")
    en_terminal = (tmp_path / "en" / "terminal.txt").read_text(encoding="utf-8")
    en_report = json.loads((tmp_path / "en" / "report.json").read_text(encoding="utf-8"))
    assert "What to tell the contractor" in en_html
    assert "SYNTHETIC DATA" in en_html
    assert "Example Shop (synthetic)" in en_html
    assert en_report["golden_name"] == "Example Shop (synthetic)"
    golden, _target, _baseline = load_demo_parts()
    blobs = _user_data_blobs(en_report, golden)
    for surface in (en_html, en_terminal):
        stray = _cyrillic_outside_user_data(surface, blobs)
        assert stray == [], stray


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


def test_past_shutdown_is_reported_as_already_retired() -> None:
    registry = bundled_registry()
    on_shutdown_day = lookup("gpt-5", registry, today=date(2026, 12, 11), warn_days=30)
    assert on_shutdown_day.level == "warning"
    assert on_shutdown_day.days_left == 0
    for model in ("gpt-5", "o3"):
        past = lookup(model, registry, today=date(2026, 12, 12), warn_days=30)
        assert past.level == "past"
        assert past.days_left == -1
        assert past.shutdown_date == date(2026, 12, 11)
    golden, target, baseline = load_demo_parts()
    report = execute(
        demo_config("en", Path("unused")),
        golden,
        target,
        baseline=baseline,
        today=date(2026, 12, 12),
        started_at=datetime(2026, 12, 12, 9, 0, tzinfo=UTC),
        run_id="past-clock",
    )
    assert report.lifecycle.level == "past"
    assert "already past" in render_html(report)
    ru = execute(
        demo_config("ru", Path("unused")),
        golden,
        target,
        baseline=baseline,
        today=date(2026, 12, 12),
        started_at=datetime(2026, 12, 12, 9, 0, tzinfo=UTC),
        run_id="past-clock",
    )
    assert "уже прошла" in render_html(ru)


def test_run_uses_the_real_clock(tmp_path: Path, monkeypatch: object) -> None:
    golden = tmp_path / "golden.yaml"
    golden.write_text(
        """
name: Shop
cases:
  - id: ping
    category: general
    criticality: low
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
fail_on: none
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
        return httpx.Response(200, json={"answer": "pong"})

    def fake_client(*args: object, **kwargs: object) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr("agent_health_check.cli.make_client", fake_client)  # type: ignore[attr-defined]
    assert main(["run", "--config", str(config), "--out", str(tmp_path / "out")]) == 0
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    days_left = (date(2026, 12, 11) - date.today()).days
    assert report["lifecycle"]["days_left"] == days_left
    assert report["run_id"] != "20261204T173555Z"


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


def _user_data_blobs(report: dict[str, object], golden: object) -> list[str]:
    from agent_health_check.domain import GoldenSet

    assert isinstance(golden, GoldenSet)
    blobs: list[str] = []
    cases = report["cases"]
    assert isinstance(cases, list)
    for case in cases:
        assert isinstance(case, dict)
        for key in ("prompt", "answer", "baseline_text", "notes", "category"):
            value = case.get(key)
            if isinstance(value, str) and value:
                blobs.append(value)
    for case in golden.cases:
        blobs.extend(case.expected.must_contain)
        blobs.extend(case.expected.must_not_contain)
        if case.expected.answer:
            blobs.append(case.expected.answer)
    return blobs


def _cyrillic_outside_user_data(text: str, blobs: list[str]) -> list[str]:
    stray: list[str] = []
    for match in _CYRILLIC.finditer(text):
        word = match.group(0)
        if not any(word in blob for blob in blobs):
            stray.append(word)
    return stray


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
