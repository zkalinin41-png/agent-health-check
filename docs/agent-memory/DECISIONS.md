# Decisions

Short records. Open only when a decision is in question. Not read after compaction. Update when a decision changes. No logs or code. See [AGENTS.md](../../AGENTS.md).

## D1. One request, one reply

Status: accepted.

The tool scores a single completion against a golden case. It does not time a human queue or a multi-step process. That limit is deliberate.

## D2. Deterministic checks outrank the judge

Status: accepted.

`checks.py` runs first. A failed check cannot be overturned by `judge.py`. A failed judge call leaves the deterministic result in place. The judge is off unless `judge.enabled` is set and the case has a rubric.

## D3. Dates and prices are copied, not invented

Status: accepted.

Every registry and price row has `source_url` and `source_retrieved`. A shutdown date is written only when it was read on that page. An empty date stays empty. Amounts stay in the currency printed on the page. No RUB/USD conversion. The month figure is withheld unless every case has a price in the same currency.

## D4. Demo clock is fixed

Status: accepted (2026-12-05).

`demo` uses `DEMO_AS_OF` and `DEMO_STARTED_AT` in `demo.py` (4 December 2026, 17:35:55 UTC). `run`, `compare`, and the retirement lookup use the machine date unless a caller passes `today`. A shutdown date before that day is level `past`. The shutdown day is level `warning` with 0 days left.

## D5. English chrome, user text left alone

Status: accepted (2026-12-05).

Report labels live in `i18n.py`. The golden-set title may set `name_en`, used when `lang` is `en`. Prompts, replies, baseline text, and expected needles are user data and may contain Cyrillic in an English report.

## D6. Side-by-side compares status, not wording

Status: accepted (2026-12-05).

`diff` and `compare` exit `2` when a case status differs or a case is missing on one side. Two passing replies with different text do not change the exit code. Both replies are still shown.

## D7. No long dash, no secrets in the tree, no live calls in tests

Status: accepted.

U+2014 is banned. Config files store environment variable names. Tests and `demo` must not call Yandex, GigaChat, OpenAI, or any other paid API.

## D8. Errors are messages, not tracebacks

Status: accepted.

`ConfigError`, `TargetError`, HTTP failures, timeouts, bad JSON, and OS errors on the output path are caught at the CLI and printed as text. Exit `1` is a bad input. Exit `2` is a failed check or a diff.
