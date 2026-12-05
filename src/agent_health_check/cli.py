"""Command line: init, validate, run, accept, demo, registry, diff, compare."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

import httpx
from rich.console import Console

from agent_health_check import __version__
from agent_health_check.baseline import load_baseline, write_baseline
from agent_health_check.compare import (
    RunDiff,
    diff_runs,
    diff_to_dict,
    load_run_snapshot,
    render_diff_html,
    render_diff_text,
)
from agent_health_check.config import Config, load_config
from agent_health_check.cost import bundled_prices
from agent_health_check.demo import DEMO_AS_OF, DEMO_STARTED_AT, demo_config, load_demo_parts
from agent_health_check.domain import CostReport, Lang, LifecycleWarning, RunReport, Status, Summary
from agent_health_check.errors import ConfigError, HealthCheckError, TargetError
from agent_health_check.golden import load_golden
from agent_health_check.i18n import t
from agent_health_check.lifecycle import bundled_registry
from agent_health_check.report_html import render_html
from agent_health_check.report_terminal import render_terminal
from agent_health_check.runner import execute, exit_code
from agent_health_check.serialize import report_to_dict
from agent_health_check.targets import OpenAICompatibleTarget, build_target, make_client


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None and not args.demo:
        parser.print_help()
        return 1
    try:
        if args.demo or args.command == "demo":
            lang = _lang(args.lang) or "ru"
            out = Path(args.out) if args.out else Path("demo-out")
            return _demo(lang, out)
        if args.command == "init":
            return _init(Path(args.dir))
        if args.command == "validate":
            return _validate(Path(args.config))
        if args.command == "run":
            return _run(Path(args.config), lang=_lang(args.lang), out=args.out, fail_on=args.fail_on)
        if args.command == "accept":
            return _accept(Path(args.run), Path(args.baseline) if args.baseline else None)
        if args.command == "registry":
            return _registry(_lang(args.lang) or "ru")
        if args.command == "diff":
            return _diff(
                Path(args.left),
                Path(args.right),
                _lang(args.lang) or "ru",
                Path(args.out) if args.out else Path("diff-out"),
            )
        if args.command == "compare":
            return _compare(
                Path(args.left_config),
                Path(args.right_config),
                lang=_lang(args.lang),
                out=Path(args.out) if args.out else Path("compare-out"),
            )
    except (ConfigError, TargetError, HealthCheckError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    parser.print_help()
    return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-health-check",
        description=(
            "Run a golden set against an AI agent and write a plain-language report. Default language is Russian."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Offline synthetic demo (same as the demo command).",
    )
    parser.add_argument("--lang", choices=["ru", "en"], default=None)
    parser.add_argument("--out", default=None, help="Directory for HTML and JSON reports.")
    sub = parser.add_subparsers(dest="command")

    init_p = sub.add_parser("init", help="Write a commented config and golden-set template.")
    init_p.add_argument("--dir", default=".")

    val_p = sub.add_parser("validate", help="Check a config and its golden set.")
    val_p.add_argument("--config", required=True)

    run_p = sub.add_parser("run", help="Call the target and write reports.")
    run_p.add_argument("--config", required=True)
    run_p.add_argument("--lang", choices=["ru", "en"], default=None)
    run_p.add_argument("--out", default=None)
    run_p.add_argument("--fail-on", choices=["critical", "any", "none"], default=None)

    acc_p = sub.add_parser("accept", help="Save a run JSON as the baseline.")
    acc_p.add_argument("--run", required=True)
    acc_p.add_argument("--baseline", default=None)

    demo_p = sub.add_parser("demo", help="Offline synthetic report in Russian or English.")
    demo_p.add_argument("--lang", choices=["ru", "en"], default=None)
    demo_p.add_argument("--out", default=None)

    reg_p = sub.add_parser("registry", help="Print model shutdown rows and price-row sources.")
    reg_p.add_argument("--lang", choices=["ru", "en"], default=None)

    diff_p = sub.add_parser("diff", help="Compare two saved report.json files side by side.")
    diff_p.add_argument("--left", required=True, help="report.json from the first run.")
    diff_p.add_argument("--right", required=True, help="report.json from the second run.")
    diff_p.add_argument("--lang", choices=["ru", "en"], default=None)
    diff_p.add_argument("--out", default=None)

    cmp_p = sub.add_parser("compare", help="Run two configs and compare the results side by side.")
    cmp_p.add_argument("--left-config", required=True, help="Config for the first endpoint.")
    cmp_p.add_argument("--right-config", required=True, help="Config for the second endpoint.")
    cmp_p.add_argument("--lang", choices=["ru", "en"], default=None)
    cmp_p.add_argument("--out", default=None)
    return parser


def _lang(value: str | None) -> Lang | None:
    if value == "en":
        return "en"
    if value == "ru":
        return "ru"
    return None


def _init(directory: Path) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    template = files("agent_health_check").joinpath("data", "golden_template.yaml").read_text(encoding="utf-8")
    config = files("agent_health_check").joinpath("data", "config_template.yaml").read_text(encoding="utf-8")
    golden_path = directory / "golden.yaml"
    config_path = directory / "healthcheck.yaml"
    if golden_path.exists() or config_path.exists():
        print("Refusing to overwrite golden.yaml or healthcheck.yaml.", file=sys.stderr)
        return 1
    golden_path.write_text(template, encoding="utf-8")
    config_path.write_text(config, encoding="utf-8")
    print(f"Wrote {config_path}")
    print(f"Wrote {golden_path}")
    print("Next: put secrets in the environment (see .env.example), then")
    print("  agent-health-check run --config healthcheck.yaml")
    return 0


def _validate(path: Path) -> int:
    config = load_config(path)
    golden = load_golden(config.golden_path)
    print(f"OK: {golden.name}, {len(golden.cases)} cases, model {config.model}, target {config.target_type}")
    return 0


def _run(path: Path, *, lang: Lang | None, out: str | None, fail_on: str | None) -> int:
    config = load_config(path)
    if lang is not None or out is not None or fail_on is not None:
        config = _override_config(config, lang=lang, out=Path(out) if out else None, fail_on=fail_on)
    report = _execute_config(config)
    _write_reports(report, config.out_dir)
    return exit_code(report, config.fail_on)


def _execute_config(config: Config) -> RunReport:
    golden = load_golden(config.golden_path)
    baseline = load_baseline(config.baseline_path)
    client = make_client(config)
    judge_client: httpx.Client | None = None
    try:
        target = build_target(config, client)
        judge = None
        if config.judge.enabled and config.judge.target is not None:
            judge_client = httpx.Client(timeout=60)
            judge = OpenAICompatibleTarget(judge_client, config.judge.target)
        return execute(config, golden, target, baseline=baseline, judge=judge)
    finally:
        client.close()
        if judge_client is not None:
            judge_client.close()


def _override_config(config: Config, *, lang: Lang | None, out: Path | None, fail_on: str | None) -> Config:
    from dataclasses import replace

    from agent_health_check.domain import FailOn

    new_lang = lang if lang is not None else config.lang
    new_out = out if out is not None else config.out_dir
    new_fail: FailOn = config.fail_on
    if fail_on == "critical":
        new_fail = "critical"
    elif fail_on == "any":
        new_fail = "any"
    elif fail_on == "none":
        new_fail = "none"
    return replace(config, lang=new_lang, out_dir=new_out, fail_on=new_fail)


def _demo(lang: Lang, out: Path) -> int:
    golden, target, baseline = load_demo_parts()
    config = demo_config(lang, out)
    report = execute(
        config,
        golden,
        target,
        baseline=baseline,
        today=DEMO_AS_OF,
        started_at=DEMO_STARTED_AT,
    )
    _write_reports(report, out)
    return 0


def _diff(left: Path, right: Path, lang: Lang, out: Path) -> int:
    diff = diff_runs(load_run_snapshot(left), load_run_snapshot(right))
    _write_diff(diff, lang, out)
    return 2 if diff.changed_count else 0


def _compare(left_config: Path, right_config: Path, *, lang: Lang | None, out: Path) -> int:
    left_cfg = load_config(left_config)
    right_cfg = load_config(right_config)
    if lang is not None:
        left_cfg = _override_config(left_cfg, lang=lang, out=None, fail_on=None)
        right_cfg = _override_config(right_cfg, lang=lang, out=None, fail_on=None)
    page_lang: Lang = lang or left_cfg.lang
    left_report = _execute_config(left_cfg)
    right_report = _execute_config(right_cfg)
    out.mkdir(parents=True, exist_ok=True)
    (out / "left.json").write_text(
        json.dumps(report_to_dict(left_report), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (out / "right.json").write_text(
        json.dumps(report_to_dict(right_report), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    diff = diff_runs(load_run_snapshot(out / "left.json"), load_run_snapshot(out / "right.json"))
    _write_diff(diff, page_lang, out)
    return 2 if diff.changed_count else 0


def _write_diff(diff: RunDiff, lang: Lang, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    html_path = out / "diff.html"
    json_path = out / "diff.json"
    html_path.write_text(render_diff_html(diff, lang), encoding="utf-8")
    json_path.write_text(
        json.dumps(diff_to_dict(diff), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(render_diff_text(diff, lang), end="")
    print(f"{t(lang, 'wrote_html')}: {html_path}")


def _accept(run_path: Path, baseline_path: Path | None) -> int:
    raw: object = json.loads(run_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError([f"{run_path} is not a run report"])
    # accept stores status and text from the report file without re-running.
    cases = raw.get("cases")
    if not isinstance(cases, list):
        raise ConfigError(["run report has no cases"])
    started = raw.get("started_at")
    run_id = raw.get("run_id")
    synthetic = raw.get("synthetic") is True
    if not isinstance(started, str) or not isinstance(run_id, str):
        raise ConfigError(["run report is missing started_at or run_id"])
    from datetime import datetime

    from agent_health_check.domain import CaseResult

    built: list[CaseResult] = []
    for item in cases:
        if not isinstance(item, dict):
            raise ConfigError(["a case in the run report is not an object"])
        case_id = item.get("id")
        status = item.get("status")
        answer = item.get("answer")
        if not isinstance(case_id, str) or not isinstance(status, str):
            raise ConfigError(["a case is missing id or status"])
        built.append(
            CaseResult(
                case_id=case_id,
                category=str(item.get("category") or ""),
                criticality="normal",
                status=_status(status),
                regressed=False,
                prompt="",
                transcript="",
                answer=answer if isinstance(answer, str) else None,
                failures=(),
                baseline_status=None,
                baseline_text=None,
                usage=None,
                latency_ms=None,
                cost=None,
                cost_reason=None,
                notes=None,
            )
        )
    report = RunReport(
        version=1,
        run_id=run_id,
        started_at=datetime.fromisoformat(started),
        model=str(raw.get("model") or ""),
        synthetic=synthetic,
        lang="ru",
        golden_name=str(raw.get("golden_name") or ""),
        summary=_empty_summary(),
        lifecycle=_empty_life(),
        cost=_empty_cost(),
        cases=built,
    )
    destination = baseline_path or Path(".agent-health-check/baseline.json")
    saved = write_baseline(destination, report, note="Accepted from the run report.")
    print(f"Accepted {saved.run_id} -> {destination}")
    return 0


def _registry(lang: Lang) -> int:
    registry = bundled_registry()
    prices = bundled_prices()
    print(f"registry retrieved {registry.retrieved}")
    for entry in registry.entries:
        when = entry.shutdown_date.isoformat() if entry.shutdown_date else "no official date"
        print(f"- {entry.id} [{entry.vendor}] {when}")
        print(f"  {entry.source_url} (retrieved {entry.source_retrieved})")
    print(f"prices retrieved {prices.retrieved}")
    print(prices.note)
    for row in prices.rows:
        print(f"- {row.id} {row.currency} in {row.input_per_million}/1M out {row.output_per_million}/1M")
        print(f"  {row.source_url} (retrieved {row.source_retrieved})")
    if lang == "ru":
        print("Даты и цены скопированы со страниц поставщиков. Пустая дата значит, что на странице ее не было.")
    else:
        print("Dates and prices are copied from vendor pages. An empty date means the page did not give one.")
    return 0


def _write_reports(report: RunReport, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "report.html"
    json_path = out_dir / "report.json"
    text_path = out_dir / "terminal.txt"
    html_path.write_text(render_html(report), encoding="utf-8")
    json_path.write_text(
        json.dumps(report_to_dict(report), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    console = Console(record=True, width=100)
    render_terminal(report, console)
    text_path.write_text(console.export_text(), encoding="utf-8")
    lang = report.lang
    print(f"{t(lang, 'wrote_html')}: {html_path}")
    print(f"{t(lang, 'wrote_json')}: {json_path}")
    print(t(lang, "accept_hint"))


def _status(value: str) -> Status:
    if value == "pass":
        return "pass"
    if value == "wrong":
        return "wrong"
    if value == "worse":
        return "worse"
    if value == "format_break":
        return "format_break"
    if value == "refusal":
        return "refusal"
    if value == "error":
        return "error"
    raise ConfigError([f"unknown status {value}"])


def _empty_summary() -> Summary:
    return Summary(0, 0, 0, 0, {}, {}, "green")


def _empty_life() -> LifecycleWarning:
    return LifecycleWarning("?", None, None, None, "unknown", None, None, None, None)


def _empty_cost() -> CostReport:
    return CostReport((), None, None, None, None, None, "")
