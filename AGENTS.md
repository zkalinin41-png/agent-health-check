# Agent notes

Plain-language acceptance checks for an AI agent after handover. A golden set of requests is run against Yandex, GigaChat, an OpenAI-compatible API, or the contractor's HTTP endpoint. The report says what failed, what got worse, whether a documented shutdown date is near, and a rough cost. Default language is Russian.

This file is the map. Keep it short. Update it, [docs/agent-memory/WORKLOG.md](docs/agent-memory/WORKLOG.md), and [docs/agent-memory/DECISIONS.md](docs/agent-memory/DECISIONS.md) at each milestone and before ending a turn when the milestone changed the behavior, the commands, or an open issue.

## Layout

| Piece | File |
| --- | --- |
| CLI | `src/agent_health_check/cli.py` |
| Run loop | `src/agent_health_check/runner.py` |
| Golden set | `src/agent_health_check/golden.py` |
| Checks | `src/agent_health_check/checks.py`, `classify.py` |
| Targets | `src/agent_health_check/targets.py` |
| Optional judge | `src/agent_health_check/judge.py` |
| Shutdown registry | `src/agent_health_check/lifecycle.py`, `data/models.yaml` |
| Prices | `src/agent_health_check/cost.py`, `data/pricing.yaml` |
| Reports | `report_terminal.py`, `report_html.py`, `serialize.py`, `i18n.py` |
| Demo clock and data | `demo.py`, `data/demo_*.yaml`, `data/demo_*.json` |
| Side-by-side | `compare.py` (`diff` and `compare`) |
| Baseline | `baseline.py` |

`execute` in `runner.py` is the only place a run is scored. Reports render a `RunReport`. They do not call the network.

## Commands

```bash
python3.11 -m venv .venv && . .venv/bin/activate
python -m pip install -e ".[dev]"
ruff check . && ruff format --check .
mypy
pytest
agent-health-check demo --lang ru --out demo-out/ru
agent-health-check demo --lang en --out demo-out/en
```

CI (`.github/workflows/ci.yml`) runs those checks on Python 3.11 and 3.12, then `demo` in both languages. Tests and `demo` must stay offline. Do not call a paid model API from a test.

Other commands: `init`, `validate`, `run`, `accept`, `registry`, `diff`, `compare`. Exit `0` passes, `2` means the fail-on rule failed (or a diff found a status change), `1` means the input was unusable.

There is no release workflow and no package publish. Version is `0.1.0` in `pyproject.toml` and `src/agent_health_check/__init__.py`. A release is a version bump in both files, a changelog note in the worklog, and a git tag. Do not invent a registry upload.

## Conventions

- Shutdown dates and prices come only from the vendor page cited on that row. An empty date stays empty.
- Do not convert RUB and USD.
- No U+2014. Use a hyphen, a colon, or a new sentence.
- Secrets are environment variable names in the config, never values.
- English chrome is `i18n.py`. A golden set may set `name_en`. Requests and replies are user data and may stay in Russian.
- `demo` uses the clock in `demo.py`. `run` uses the machine date.
- Expected errors print a message and return `1` or `2`. They must not print a traceback.

## Memory

- [docs/agent-memory/WORKLOG.md](docs/agent-memory/WORKLOG.md): dated notes on what changed, why, what is next, and open issues.
- [docs/agent-memory/DECISIONS.md](docs/agent-memory/DECISIONS.md): short decision records.
- [CONTRIBUTING.md](CONTRIBUTING.md), [README.md](README.md), [SECURITY.md](SECURITY.md).
