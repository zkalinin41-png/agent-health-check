"""Offline demo: a synthetic support bot for a made-up online store."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from importlib.resources import files
from pathlib import Path

import yaml

from agent_health_check.baseline import baseline_from_object
from agent_health_check.config import Config, DemoTargetConfig, JudgeConfig
from agent_health_check.domain import Baseline, GoldenSet, Lang
from agent_health_check.errors import ConfigError
from agent_health_check.golden import parse_golden
from agent_health_check.jsonutil import JsonObject, as_object
from agent_health_check.targets import DemoTarget

# The demo does not read the wall clock. 4 December 2026 is the day the
# bundled registry was retrieved. gpt-5 and o3 shut down on 2026-12-11,
# which is 7 days after this date, inside the default 30-day warning.
# The time of day matches the checked-in terminal capture, so
# docs/demo-terminal-ru.txt stays a copy of `demo --lang ru`.
DEMO_AS_OF = date(2026, 12, 4)
DEMO_STARTED_AT = datetime(2026, 12, 4, 17, 35, 55, tzinfo=UTC)


def demo_config(lang: Lang, out_dir: Path) -> Config:
    return Config(
        lang=lang,
        warn_days=30,
        requests_per_month=4000,
        requests_per_month_note=(
            "Synthetic volume for the demo, not a measured traffic figure."
            if lang == "en"
            else "Синтетический объем для демонстрации, не замер реального трафика."
        ),
        golden_path=Path("demo"),
        baseline_path=Path("demo"),
        out_dir=out_dir,
        model="gpt-5",
        fail_on="none",
        target_type="demo",
        target=DemoTargetConfig(responses_file=None),
        judge=JudgeConfig(enabled=False, model=None, target=None),
        temperature=0,
        max_tokens=800,
        synthetic=True,
    )


def load_demo_parts() -> tuple[GoldenSet, DemoTarget, Baseline]:
    root = files("agent_health_check").joinpath("data")
    golden_raw = yaml.safe_load(root.joinpath("demo_golden.yaml").read_text(encoding="utf-8"))
    golden = parse_golden(as_object(golden_raw, where="demo_golden.yaml"), where="demo_golden.yaml")
    baseline_raw = json.loads(root.joinpath("demo_baseline.json").read_text(encoding="utf-8"))
    baseline = baseline_from_object(baseline_raw, where="demo_baseline.json")
    payload = as_object(
        json.loads(root.joinpath("demo_responses.json").read_text(encoding="utf-8")),
        where="demo_responses.json",
    )
    cases = payload.get("cases")
    if not isinstance(cases, dict):
        raise ConfigError(["demo_responses.json: cases must be an object"])
    responses: dict[str, JsonObject] = {}
    for key, value in cases.items():
        responses[str(key)] = as_object(value, where=f"demo_responses.json.cases.{key}")
    return golden, DemoTarget(responses), baseline
