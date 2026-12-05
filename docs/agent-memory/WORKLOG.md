# Work log

Newest first. One entry per milestone: what changed, why, what is next, open issues. Update this before ending a turn that landed a milestone. See [AGENTS.md](../../AGENTS.md).

## 2026-12-05: Demo clock, English title, side-by-side

Merged as `bee0911` on main ([PR #1](https://github.com/zkalinin41-png/agent-health-check/pull/1)). CI on that commit: [run 47565507551](https://github.com/zkalinin41-png/agent-health-check/actions/runs/47565507551).

What:

- `demo` no longer reads the wall clock. It uses 4 December 2026, 17:35:55 UTC, so the gpt-5 warning stays at 7 days and `docs/demo-terminal-ru.txt` stays stable. `run` still uses the machine date.
- A date after a documented shutdown is reported as already past. The shutdown day itself is still a warning (0 days left).
- English reports use `name_en` when set. The demo store title is Example Shop. Recorded tickets stay Russian. A test rejects Cyrillic in the English report outside that case text.
- `compare` runs two configs. `diff` compares two saved `report.json` files. Exit `2` when a status differs or a case is only on one side.
- Local crontab template: `examples/cron/crontab.example`. The GitHub Action and HTML report were already there.
- Edge tests: HTTP 500, non-JSON, wrong JSON shape, timeout, unwritable output path, empty golden set, unicode. Those paths do not print a traceback.
- 42 tests. Ruff, mypy, and both demo languages passed.

Why: an external pass found the demo output moving with the calendar, and a Russian store name in the English report.

Next:

- Refresh `models.yaml` and `pricing.yaml` only from the vendor pages already cited, when those pages change. Do not fill a date the page does not print.
- GitHub topics were not set (the token returned 403). The owner will set them.

Open:

- Yandex shutdown dates are still empty. The catalog page returned a captcha on 4 December 2026.
- Yandex prices are from a 25 November 2025 blog example, not a price list opened on the retrieval day.
- No release automation. Version is still `0.1.0`.
- Actions warn that Node.js 20 is deprecated on the runner. The jobs still pass. Not changed in this pass.
