# Work log

Last 3 to 5 milestones, newest first. About 60 lines. Brief diffs only. Older entries move to [archive/](archive/), which is not auto-loaded. No logs or code. See [AGENTS.md](../../AGENTS.md).

## 2026-12-05 Memory files

Added `AGENTS.md`, this log, and `DECISIONS.md`. After compaction, read `AGENTS.md` and the head of this file only.

## 2026-12-05 Demo clock, English title, side-by-side

Merged `bee0911` ([PR 1](https://github.com/zkalinin41-png/agent-health-check/pull/1)).

- `demo` uses 2026-12-04 17:35:55 UTC. `run` uses the machine date. A past shutdown is `past`. The shutdown day is `warning` (0 days).
- English title uses `name_en` (demo: Example Shop). Case text may stay Russian.
- `compare` runs two configs. `diff` compares two reports. Exit 2 on a status change or a one-sided case.
- Crontab template: `examples/cron/crontab.example`.
- Clean errors for HTTP 500, bad JSON, timeout, bad output path, empty set, unicode.

Next: refresh registry and prices only from cited vendor pages. Topics left to the owner (API 403).

Open: no Yandex shutdown dates (captcha on 2026-12-04). Yandex prices are from a 2025-11-25 blog, not a live price list. Version still 0.1.0. No release automation.
