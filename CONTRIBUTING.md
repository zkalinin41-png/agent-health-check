# Contributing

## Setup

```bash
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
```

Python 3.11 or newer is required.

## Checks

```bash
ruff check .
ruff format --check .
mypy
pytest
agent-health-check demo --lang ru --out demo-out/ru
agent-health-check demo --lang en --out demo-out/en
```

Tests and `demo` must stay offline. Do not add a test that calls Yandex,
GigaChat, OpenAI, or any other paid API.

## Registry and prices

`src/agent_health_check/data/models.yaml` and `pricing.yaml` are snapshots of
vendor pages, with a source URL and a retrieved date on every row.

- Add a shutdown date only after you have read it on an official vendor page.
- If the page does not give a date, leave `shutdown_date` empty and say so
  in `notes`.
- Copy prices in the currency the vendor printed. Do not convert RUB to USD
  or the other way around.
- Do not invent benchmarks, user counts, or quality scores.

The long dash character (U+2014) is not used in this repository. Use a
hyphen, a colon, or a new sentence.

## Pull requests

Keep the change small and describe which vendor page you read if you touch
the registry or the price table. Run the checks above before pushing.
