# Agent notes

Acceptance checks for an AI agent after handover. A golden set runs against Yandex, GigaChat, an OpenAI-compatible API, or the contractor's HTTP endpoint. The report covers failures, regressions, a documented shutdown date, and a rough cost. Default language is Russian.

## After compaction

Read only this file and the head of [docs/agent-memory/WORKLOG.md](docs/agent-memory/WORKLOG.md). Open [DECISIONS.md](docs/agent-memory/DECISIONS.md), [archive/](docs/agent-memory/archive/), the README, or source only when the task needs that file. `archive/` is never auto-loaded.

Update the memory files at milestones only, with a brief diff. Do not update them at the end of a turn that did not change a milestone. Never put logs or code in them.

## Layout

| Piece | File |
| --- | --- |
| CLI | `src/agent_health_check/cli.py` |
| Run loop | `runner.py` (`execute` scores a run; reports do not call the network) |
| Golden set | `golden.py` |
| Checks | `checks.py`, `classify.py` |
| Targets | `targets.py` |
| Judge | `judge.py` (optional; cannot overturn a failed check) |
| Shutdowns | `lifecycle.py`, `data/models.yaml` |
| Prices | `cost.py`, `data/pricing.yaml` |
| Reports | `report_terminal.py`, `report_html.py`, `serialize.py`, `i18n.py` |
| Demo | `demo.py`, `data/demo_golden.yaml`, `data/demo_responses.json`, `data/demo_baseline.json` |
| Side-by-side | `compare.py` |
| Baseline | `baseline.py` |

## Commands

Setup: `python -m pip install -e ".[dev]"` (Python 3.11+).

Lint: `ruff check .` and `ruff format --check .`

Typecheck: `mypy`

Test: `pytest`

Demo: `agent-health-check demo --lang ru` and `--lang en` (offline).

Other commands: `init`, `validate`, `run`, `accept`, `registry`, `diff`, `compare`.

Exit `0` passes. Exit `2` is a failed check or a status diff. Exit `1` is unusable input.

CI is `.github/workflows/ci.yml` (3.11, 3.12, then both demos). Tests and demo must not call a paid API.

Release: no workflow and no publish. Bump `0.1.0` in `pyproject.toml` and `src/agent_health_check/__init__.py`, note it in the worklog, and tag. Do not invent an upload.

## Conventions

- Dates and prices come only from the cited vendor page. An empty date stays empty. Do not convert RUB and USD.
- No U+2014. Secrets are env var names, never values.
- English labels are in `i18n.py`. `name_en` is the English title. Case text may stay Russian.
- `demo` uses the fixed clock in `demo.py`. `run` uses the machine date.
- Expected errors print a message. They must not print a traceback.

## Memory

- [WORKLOG.md](docs/agent-memory/WORKLOG.md): last 3 to 5 milestones, about 60 lines. Newest first.
- [archive/](docs/agent-memory/archive/): older worklog entries. Do not open unless looking up history.
- [DECISIONS.md](docs/agent-memory/DECISIONS.md): short decision records. Open only when a decision is in question.
- [CONTRIBUTING.md](CONTRIBUTING.md), [README.md](README.md), [SECURITY.md](SECURITY.md).
