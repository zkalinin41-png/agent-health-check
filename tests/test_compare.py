"""Side-by-side diff of two saved runs and of two endpoints."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from agent_health_check.cli import main
from agent_health_check.compare import diff_runs, load_run_snapshot


def test_diff_of_identical_demos_matches(tmp_path: Path) -> None:
    left = tmp_path / "left"
    right = tmp_path / "right"
    assert main(["demo", "--lang", "en", "--out", str(left)]) == 0
    assert main(["demo", "--lang", "en", "--out", str(right)]) == 0
    code = main(
        [
            "diff",
            "--left",
            str(left / "report.json"),
            "--right",
            str(right / "report.json"),
            "--lang",
            "en",
            "--out",
            str(tmp_path / "diff"),
        ]
    )
    assert code == 0
    html = (tmp_path / "diff" / "diff.html").read_text(encoding="utf-8")
    assert "Two runs side by side" in html
    assert "Example Shop (synthetic)" in html
    assert "Matched 4" in html
    payload = json.loads((tmp_path / "diff" / "diff.json").read_text(encoding="utf-8"))
    assert payload["changed"] == 0


def test_diff_status_change_exits_2(tmp_path: Path) -> None:
    left = tmp_path / "left"
    assert main(["demo", "--lang", "en", "--out", str(left)]) == 0
    report = json.loads((left / "report.json").read_text(encoding="utf-8"))
    report["cases"][0]["status"] = "wrong"
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(report), encoding="utf-8")
    code = main(
        [
            "diff",
            "--left",
            str(left / "report.json"),
            "--right",
            str(changed),
            "--lang",
            "en",
            "--out",
            str(tmp_path / "diff"),
        ]
    )
    assert code == 2
    html = (tmp_path / "diff" / "diff.html").read_text(encoding="utf-8")
    assert "differed" in html
    assert "wrong answer" in html


def test_diff_rejects_a_file_that_is_not_a_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    other = tmp_path / "other.json"
    other.write_text("[]", encoding="utf-8")
    assert main(["diff", "--left", str(bad), "--right", str(other), "--out", str(tmp_path / "out")]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_missing_case_is_a_difference(tmp_path: Path) -> None:
    left = tmp_path / "left.json"
    right = tmp_path / "right.json"
    left.write_text(
        json.dumps(
            {
                "run_id": "a",
                "golden_name": "Shop",
                "model": "gpt-4o",
                "cases": [{"id": "ping", "status": "pass", "answer": "pong"}],
            }
        ),
        encoding="utf-8",
    )
    right.write_text(
        json.dumps({"run_id": "b", "golden_name": "Shop", "model": "gpt-4o", "cases": []}),
        encoding="utf-8",
    )
    diff = diff_runs(load_run_snapshot(left), load_run_snapshot(right))
    assert diff.only_right == 0
    assert diff.only_left == 1
    assert diff.changed_count == 1
    assert diff.cases[0].right_status is None


def test_compare_two_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "golden.yaml").write_text(
        """
name: Shop
name_en: "Example Shop"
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
    (tmp_path / "contractor.yaml").write_text(
        """
lang: en
model: gpt-4o
golden: golden.yaml
fail_on: none
target:
  type: http
  url: https://contractor.example/chat
  body:
    message: "{{prompt}}"
  response_text_path: answer
""",
        encoding="utf-8",
    )
    (tmp_path / "baseline.yaml").write_text(
        """
lang: en
model: gpt-4o
golden: golden.yaml
fail_on: none
target:
  type: http
  url: https://baseline.example/chat
  body:
    message: "{{prompt}}"
  response_text_path: answer
""",
        encoding="utf-8",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "contractor.example":
            return httpx.Response(200, json={"answer": "nope"})
        return httpx.Response(200, json={"answer": "pong"})

    def fake_client(*args: object, **kwargs: object) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr("agent_health_check.cli.make_client", fake_client)
    code = main(
        [
            "compare",
            "--left-config",
            str(tmp_path / "contractor.yaml"),
            "--right-config",
            str(tmp_path / "baseline.yaml"),
            "--lang",
            "en",
            "--out",
            str(tmp_path / "out"),
        ]
    )
    captured = capsys.readouterr()
    assert "Traceback" not in captured.out + captured.err
    assert code == 2
    html = (tmp_path / "out" / "diff.html").read_text(encoding="utf-8")
    assert "Example Shop" in html
    assert "wrong answer" in html
    assert "pass" in html
    assert "nope" in html
    assert "pong" in html
    assert (tmp_path / "out" / "left.json").is_file()
    assert (tmp_path / "out" / "right.json").is_file()
