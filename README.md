# agent-health-check

A plain-language acceptance check for someone who was handed an AI agent and has no ML team: keep a golden set of real requests, run it on a schedule, and read what broke, what got worse, whether the model version is near a vendor shutdown, and what each request roughly costs.

[![CI](https://github.com/zkalinin41-png/agent-health-check/actions/workflows/ci.yml/badge.svg)](https://github.com/zkalinin41-png/agent-health-check/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

This is not a trace dashboard. It does not replace Langfuse or LangSmith. It answers the questions a process owner can ask after the contractor has left.

The screenshot below is the **synthetic** demo (a made-up store, recorded replies). It is not a measurement of a live model.

![Synthetic Russian report: red stop light, gpt-5 shutdown warning, contractor section](docs/images/demo-report-ru.png)

Terminal output of the same run: [docs/demo-terminal-ru.txt](docs/demo-terminal-ru.txt). A still of that output: [docs/images/demo-terminal-ru.png](docs/images/demo-terminal-ru.png).

## Quickstart

From a clone of this repository:

```bash
python -m pip install .
agent-health-check init
agent-health-check demo
```

`demo` is offline. It writes `demo-out/report.html` and `demo-out/report.json`. The default language is Russian. Add `--lang en` for English. The demo clock is pinned to 4 December 2026, 17:35:55 UTC, so the report does not change when the wall clock does. `run` uses the machine date.

`init` writes `healthcheck.yaml` and `golden.yaml`. Put secrets in the environment (names are in [.env.example](.env.example)), point `target` at the agent, then:

```bash
agent-health-check run --config healthcheck.yaml
```

Exit code `0` means the `fail_on` rule passed. Exit code `2` means it did not (by default: a critical case failed). Exit code `1` means the config or the golden file is unusable. `demo` always exits `0`, because the failures in it are illustrations.

## How it works

```mermaid
flowchart TD
  golden[Golden set]
  target[Target adapter]
  checks[Deterministic checks]
  judge[Optional judge]
  base[Last accepted run]
  life[Model registry]
  price[Price table]
  report[Report in Russian or English]
  golden --> target --> checks
  checks --> judge
  checks --> base
  judge --> report
  base --> report
  life --> report
  price --> report
```

1. You store requests and the answer you would accept.
2. An adapter calls Yandex AI Studio, GigaChat, any OpenAI-compatible API, or the contractor's own HTTP endpoint.
3. Deterministic checks run first: required text, forbidden text, JSON Schema, regex, numeric tolerance, a short refusal list.
4. The result is compared with the last run you accepted (`accept`). A content miss that used to pass is marked worse.
5. The model id is looked up in a versioned registry. A warning fires when a documented shutdown date is inside `warn_days` (default 30), or already past.
6. Token counts from the response are priced from a table copied off vendor pages. Amounts stay in the currency printed there. No exchange rate is applied.
7. You get a terminal view, one HTML page, and JSON.

An optional judge model can grade a case that already passed the deterministic checks, and only when that case has a `judge_rubric` and `judge.enabled` is true. The instructions are the constant `JUDGE_INSTRUCTIONS` in `src/agent_health_check/judge.py`. A judge cannot overturn a failed deterministic check. If the judge call itself fails, the deterministic result stands.

## Why this shape

On 4 December 2026 the page [vc.ru/ai/3298223](https://vc.ru/ai/3298223-chto-proverit-v-pervye-dve-nedeli-posle-sdachi-ii-agenta) was retrieved with the title "ИИ-агента сдал подрядчик, а вести его некому: что проверить в первые две недели". The byline on the page is Антон Про. The extracted text does not include a calendar date. The article argues that an agent keeps changing after handover because the vendor retires model versions, the incoming requests drift, and the bill grows with token volume, and that the process owner should keep a set of real examples and a one-page monthly report. This tool is that set and that page. It does not measure the rest of the business process (for example a human queue after the agent). That limit is deliberate and listed below.

## Golden set

YAML or JSON. `agent-health-check init` writes a commented template in `golden.yaml`.

```yaml
name: Support bot
cases:
  - id: return-window
    category: returns
    criticality: critical   # critical | normal | low
    request:
      system: "Answer from the store rules only."
      user: "How many days do I have to return an item?"
    expected:
      must_contain: ["14"]
      must_not_contain: ["30 days"]
      # also: answer, answer_mode contains|equals, json_schema,
      # regex, regex_is_format, numeric.expected, numeric.tolerance,
      # numeric.json_path, expects_refusal, judge_rubric
```

`critical` cases are the ones that fail a scheduled run when `fail_on` is `critical`. Ids are lowercase letters, digits, and hyphens.

## Targets

Secrets are environment variables. The config only stores the variable name.

| `target.type` | What it calls | Auth |
| --- | --- | --- |
| `http` | The contractor's endpoint. Body is a JSON template with `{{prompt}}`, `{{transcript}}`, `{{model}}`, `{{case_id}}` and `${ENV}`. The reply is read with a dot path (`choices.0.message.content`). | Whatever header you set |
| `yandex` | Foundation Models completion API, default `https://llm.api.cloud.yandex.net/foundationModels/v1/completion`. Body is `modelUri`, `completionOptions` (`stream: false`, `maxTokens` as a string), `messages[].text`. | API key: `Authorization: Api-Key`. IAM token: `Authorization: Bearer`. Set one of `YANDEX_API_KEY` or `YANDEX_IAM_TOKEN`. |
| `yandex` with `protocol: openai` | `https://ai.api.cloud.yandex.net/v1/chat/completions`, the base URL in the current Yandex Cloud Functions tutorial in `yandex-cloud/docs`. The model is a `gpt://<folder>/<name>` URI. | API key is sent as `Bearer`, which is what the OpenAI SDK does in that tutorial. |
| `gigachat` | `POST https://ngw.devices.sberbank.ru:9443/api/v2/oauth` with `Authorization: Basic`, a `RqUID` uuid4, and `scope` (`GIGACHAT_API_PERS`, `GIGACHAT_API_B2B`, or `GIGACHAT_API_CORP`). Then `POST https://api.giga.chat/v1/chat/completions` with the access token. | `GIGACHAT_CREDENTIALS` is the authorization key from the studio, not the 30-minute access token. |
| `openai` | `POST {base_url}/chat/completions`. Default base `https://api.openai.com/v1`. Use this for any compatible endpoint, including Yandex `/v1` if you already have a URI. | `Authorization: Bearer` from `OPENAI_API_KEY`. |

The completion host above is the one in Yandex's own foundation-models example notebook. Override `target.endpoint` if your folder uses another host. The model catalog page on aistudio.yandex.ru returned a captcha on 4 December 2026, so this repository does not claim a newer completion URL than the notebook and the Cloud Functions tutorial.

GigaChat's hosts use a certificate chain that may be missing from the default trust store. The official docs say to install the Russian trusted root CA. Set `ca_bundle` to that file, or `verify_ssl: false`. When verification is off, the report says so.

For an HTTP agent, set top-level `model` to the id the contractor actually pinned. The retirement warning and the price row use that id even though the HTTP body does not have to send it.

## Retirement registry

`src/agent_health_check/data/models.yaml` is a snapshot. Every row has `source_url` and `source_retrieved`. A shutdown date is present only when it was read on that page. `agent-health-check registry` prints the rows.

Retrieved 4 December 2026.

| Id | Shutdown | Where it was read |
| --- | --- | --- |
| `gpt-5` and the snapshot `gpt-5-2025-08-07` | 2026-12-11 | [OpenAI deprecations](https://developers.openai.com/api/docs/deprecations) |
| `gpt-5-mini`, `gpt-5-nano`, `gpt-5-pro`, `o3`, `o3-pro` | 2026-12-11 | same page, upcoming table |
| `gpt-4o` (snapshots `gpt-4o-2024-08-06`, `gpt-4o-2024-11-20`), `gpt-4o-mini`, `gpt-4.1`, `gpt-4.1-mini` | 2027-01-14 | same page |
| `gpt-5.1` | 2027-04-01 | same page |
| `gpt-4`, `gpt-4-turbo`, `gpt-3.5-turbo`, `o1`, `o3-mini` | 2026-10-23 (already past on the retrieval day) | same page, past table |
| GigaChat, GigaChat-2, Pro, Max ids listed on the tariffs page | 2026-11-30 | [GigaChat legal tariffs](https://developers.sber.ru/docs/ru/gigachat/tariffs/legal-tariffs), updated 4 December 2026. The page says pay-as-you-go works through 30 November 2026 inclusive and that requests are not processed after that. The same page says `https://gigachat.devices.sberbank.ru/` keeps working through 24 December 2026 inclusive, and names `https://api.giga.chat` as the target address. |
| `GigaChat-3-Ultra` | no date | [Model selection](https://developers.sber.ru/docs/ru/gigachat/guides/selecting-a-model). The tariffs table does not list this id, so the 30 November date is not copied onto it. |
| `yandexgpt-5-lite`, `yandexgpt-5-pro`, `yandexgpt-5.1`, `aliceai-llm`, `yandexgpt/latest` | no date | The catalog URL `https://aistudio.yandex.ru/docs/ru/ai-studio/concepts/generation/models` returned a captcha on 4 December 2026. No date was copied from secondary articles. |

The OpenAI file in this repo is a chat-model subset of that deprecations page, not the whole page (audio, image, and realtime rows are omitted). The page itself is the source of truth.

`warn_days` controls the warning. On the pinned demo clock (4 December 2026) the model `gpt-5` is 7 days from the documented shutdown, inside the default 30-day window, so the synthetic report shows the warning. `run` uses the machine date. On the shutdown day the row is still inside the window (0 days left). The next day it is reported as already past. That is the calendar, not a new fact.

## Cost

`src/agent_health_check/data/pricing.yaml`, also retrieved 4 December 2026. Figures are per 1M tokens so the rows share one unit. The tool does not convert RUB to USD.

| Row | Input / output | Currency | Source |
| --- | --- | --- | --- |
| `gpt-5` | 1.25 / 10 per 1M, cached input 0.125 | USD | [OpenAI pricing](https://developers.openai.com/api/docs/pricing), Standard tier |
| `gpt-4o` | 2.50 / 10, cached 1.25 | USD | same page |
| `gpt-4.1` | 2 / 8, cached 0.50 | USD | same page |
| GigaChat 2 Lite (`GigaChat-2`, `GigaChat`) | 65 / 65 per 1M (0.065 RUB per 1,000, same rate in and out) | RUB | [Legal tariffs](https://developers.sber.ru/docs/ru/gigachat/tariffs/legal-tariffs). The token-purchase page's worked example uses 0.065 for GigaChat 2 Lite. A lower table on the tariffs page is not applied: this tool calls the synchronous completions method, and the page says async is the cheaper mode. The page also states a 600 RUB monthly minimum when the service is used and the metered sum is lower. This estimator does not replace the token sum with 600. |
| GigaChat 2 Pro | 500 / 500 per 1M | RUB | same page, 0.5 RUB per 1,000 |
| GigaChat 2 Max | 650 / 650 per 1M | RUB | same page, 0.65 RUB per 1,000 |
| `aliceai-llm` | 500 / 2,000 per 1M (0.50 and 2.00 RUB per 1,000) | RUB | [Yandex Cloud blog, 25 November 2025](https://yandex.cloud/ru/blog/alice-ai-november-2025), synchronous, VAT included. Not reconfirmed on the live price list. |
| `yandexgpt-5.1` | 400 / 400 per 1M (0.40 RUB per 1,000) | RUB | Same blog, column "YandexGPT Pro 5.1". The blog does not print the URI. Confirm the id in your folder. |

If a response has no token counts, or the model id matches no row, that case is "no estimate". The month figure is withheld unless every case has a price in the same currency. The month figure is `average cost of one golden-set request x requests_per_month`. It is an estimate, and it assumes live requests look like the golden set. The demo sets `requests_per_month: 4000` and labels that volume synthetic.

## Reports and language

`--lang ru` (default) or `--lang en`. The English demo titles the store `Example Shop (synthetic)`. The Russian demo titles it `Лавка Пример (synthetic)`. The recorded requests and replies stay in Russian in both reports. Those lines are the case text. A golden file can set `name_en` for the English title. When `name_en` is absent, the report keeps `name`.

- Terminal, via [Rich](https://github.com/Textualize/rich).
- `report.html`: one page, traffic light on top (`СТОП` / `ВНИМАНИЕ` / `НОРМА`), then the model calendar, the cost estimate, and a section "Что сказать подрядчику" / "What to tell the contractor" with the failing cases.
- `report.json` for automation.

The light is red when any critical case failed, amber when only non-critical cases failed or a documented shutdown is inside the warning window (or already past), and green otherwise. A model with no date in the registry does not by itself turn the light amber.

`agent-health-check accept --run reports/report.json` stores that run as the baseline. The next `run` compares against it.

## Two endpoints

`compare` runs one golden set against two configs and writes a side-by-side page. Use it for the contractor's endpoint against a baseline endpoint. `diff` reads two `report.json` files that already exist and writes the same page. Exit code `2` means a case status differs, or a case is only in one run. Exit code `0` means the statuses match. Exit code `1` means a file could not be read. Different wording that still passes does not change the exit code. The page still shows both replies.

```bash
agent-health-check compare \
  --left-config contractor.yaml \
  --right-config baseline.yaml \
  --lang en \
  --out compare-out
agent-health-check diff \
  --left compare-out/left.json \
  --right compare-out/right.json \
  --lang en \
  --out diff-out
```

`compare` writes `left.json`, `right.json`, `diff.html`, and `diff.json`.

## GitHub Action

The composite action is [`action.yml`](action.yml) at the repository root.

```yaml
- uses: zkalinin41-png/agent-health-check@main
  with:
    config: healthcheck.yaml
    lang: ru
    fail_on: critical
  env:
    AGENT_HTTP_TOKEN: ${{ secrets.AGENT_HTTP_TOKEN }}
```

It installs this package, runs the golden set, and uploads `report.html` as an artifact. The job fails when the fail-on rule says so. A copy-paste workflow with a Monday cron is in [`examples/github/scheduled-health-check.yml`](examples/github/scheduled-health-check.yml). It is not enabled in this repository, because a cron here would call the placeholder URL. A local crontab line, also a template, is in [`examples/cron/crontab.example`](examples/cron/crontab.example).

CI (`.github/workflows/ci.yml`) runs Ruff, mypy, and pytest on Python 3.11 and 3.12, then a job that runs `demo` in both languages and uploads the HTML. Tests and the demo do not call a live model API.

## Limitations

- One request in, one reply out. It does not time the rest of the process, and it does not count handoffs to a person.
- The golden set is only as good as the examples you keep. This repository does not ship a quality score for anyone's agent.
- The registry and the price table are snapshots from 4 December 2026. Refresh them from the vendor pages. Do not invent a date to fill a gap.
- Yandex shutdown dates are absent because the catalog page could not be read. Yandex unit prices in the table are from a November 2025 blog example, not from a price-list page opened that day.
- The judge sees the agent reply. A reply can try to confuse the judge. Deterministic checks stay in force. Leave the judge off unless you want the extra call.
- Reports quote the request and the reply. Treat them as business data. Do not commit a golden set that contains personal data. The demo set is synthetic.
- There is no bug bounty. See [SECURITY.md](SECURITY.md).

## Roadmap

- Refresh the registry when the vendor pages change, still without filling dates that the page does not print.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md). Python 3.11+, `pip install -e ".[dev]"`, then `ruff`, `mypy`, and `pytest`. MIT license: [LICENSE](LICENSE).

## Русский

Проверка приёмки для человека, которому сдали ИИ-агента и у которого нет ML-команды. Храните набор реальных обращений с ожидаемым ответом, гоняйте его по расписанию и читайте обычным языком: что сломалось, что стало хуже, не подходит ли срок отключения модели у поставщика, и сколько примерно стоит один запрос.

Это не панель трассировки. Langfuse и LangSmith она не заменяет.

Скриншот выше снят с команды `demo`. Магазин вымышленный, ответы записаны заранее. Это не замер живой модели.

### Три команды

Из клона репозитория:

```bash
python -m pip install .
agent-health-check init
agent-health-check demo
```

`demo` ничего не вызывает по сети и пишет `demo-out/report.html`. Язык по умолчанию русский. Английский отчет: `agent-health-check demo --lang en`.

`init` создает `healthcheck.yaml` и `golden.yaml`. Секреты кладутся в окружение, имена переменных в [.env.example](.env.example). Дальше:

```bash
agent-health-check run --config healthcheck.yaml
```

Код выхода `2` значит, что сработало правило `fail_on`. По умолчанию это критичный пример. Код `1` значит, что конфиг или набор не читается. Код `0` значит, что правило прошло. У `demo` код всегда `0`: сбои там показаны нарочно.

### Как устроено

```mermaid
flowchart TD
  golden[Набор примеров]
  target[Адаптер цели]
  checks[Проверки без модели]
  judge[Необязательный судья]
  base[Последний принятый запуск]
  life[Реестр моделей]
  price[Таблица цен]
  report[Отчет на русском или английском]
  golden --> target --> checks
  checks --> judge
  checks --> base
  judge --> report
  base --> report
  life --> report
  price --> report
```

Сначала детерминированные проверки: обязательный текст, запрещенный текст, JSON Schema, регулярное выражение, допуск числа, короткий список фраз отказа. Потом сравнение с запуском, который вы приняли командой `accept`. Если пример раньше проходил, а теперь ответ неверный по содержанию, итог будет «хуже принятого запуска». Сломанный JSON остается «сломан формат», даже если раньше пример проходил: в отчете при этом есть пометка, что регресс есть.

Судья (другая модель) выключен, пока в конфиге не стоит `judge.enabled: true` и у примера нет `judge_rubric`. Он не отменяет уже проваленную проверку. Текст инструкции лежит в `JUDGE_INSTRUCTIONS`.

### Откуда задача

4 декабря 2026 года открыта страница <https://vc.ru/ai/3298223-chto-proverit-v-pervye-dve-nedeli-posle-sdachi-ii-agenta>. Заголовок на странице: «ИИ-агента сдал подрядчик, а вести его некому: что проверить в первые две недели». Подпись на странице: Антон Про. В снятом тексте нет календарной даты публикации. Статья про то, что после сдачи агент меняется без вашей правки: поставщик снимает версии модели, поток обращений уезжает, счет растет от объема текста. Владельцу процесса нужен свой набор примеров и одна страница отчета. Этот инструмент делает набор и страницу. Срок всей заявки от входа до результата для клиента он не измеряет: смотрит один запрос и один ответ.

### Набор примеров

Поля: `id`, `category`, `criticality` (`critical`, `normal`, `low`), `request.user` или `request.messages`, блок `expected`. Критичный пример роняет плановый запуск. Шаблон с комментариями на двух языках пишет `init`.

### Цели

| Тип | Куда ходит | Как авторизуется |
| --- | --- | --- |
| `http` | Адрес агента подрядчика. В теле JSON можно подставить `{{prompt}}`, `{{transcript}}`, `{{model}}`, `{{case_id}}` и `${ИМЯ}`. Текст ответа берется по пути, например `answer` или `choices.0.message.content`. | Заголовок, который вы задали |
| `yandex` | API генерации Foundation Models. По умолчанию `https://llm.api.cloud.yandex.net/foundationModels/v1/completion`. В теле `modelUri`, `completionOptions.stream=false`, `maxTokens` строкой, у сообщений поле `text`. | Ключ: `Authorization: Api-Key`. IAM-токен: `Authorization: Bearer`. Одна из переменных `YANDEX_API_KEY` или `YANDEX_IAM_TOKEN`. |
| `yandex`, `protocol: openai` | `https://ai.api.cloud.yandex.net/v1/chat/completions`. Этот базовый URL указан в учебнике Cloud Functions в репозитории `yandex-cloud/docs`. Модель задается как `gpt://<каталог>/<имя>`. | Ключ уходит как `Bearer`, так его шлет OpenAI SDK в том учебнике. |
| `gigachat` | Сначала `POST https://ngw.devices.sberbank.ru:9443/api/v2/oauth`: `Authorization: Basic`, заголовок `RqUID` в формате uuid4, поле `scope` (`GIGACHAT_API_PERS`, `GIGACHAT_API_B2B` или `GIGACHAT_API_CORP`). Затем `POST https://api.giga.chat/v1/chat/completions`. | `GIGACHAT_CREDENTIALS` это ключ авторизации из кабинета, не получасовой access token. |
| `openai` | `POST {base_url}/chat/completions`. По умолчанию `https://api.openai.com/v1`. Так же можно вызвать любой совместимый адрес. | `Authorization: Bearer`, переменная `OPENAI_API_KEY`. |

Хост completion API взят из учебного ноутбука Yandex по Foundation Models. Если у каталога другой хост, задайте `target.endpoint`. Страница каталога моделей aistudio.yandex.ru 4 декабря 2026 года открылась капчей, поэтому более новый URL completion сюда не вписан.

У GigaChat цепочка сертификата может отсутствовать в стандартном хранилище. В документации Сбера указано поставить корневой сертификат НУЦ. Путь к нему: `ca_bundle`. Если поставить `verify_ssl: false`, отчет напишет, что проверка TLS выключена.

Для HTTP-агента поле `model` в конфиге это идентификатор модели, которую закрепил подрядчик. Предупреждение о сроке и цена считаются по нему, даже если в тело запроса модель не подставляется.

### Срок модели

Файл `src/agent_health_check/data/models.yaml`. У каждой строки есть адрес источника и дата, когда страница была прочитана. Дата отключения записана только если она была на этой странице. Команда `agent-health-check registry` печатает реестр.

Снято 4 декабря 2026 года.

- `gpt-5` (и снимок `gpt-5-2025-08-07`): отключение 11 декабря 2026. Страница [Deprecations](https://developers.openai.com/api/docs/deprecations). Там же на эту дату указаны `gpt-5-mini`, `gpt-5-nano`, `gpt-5-pro`, `o3`, `o3-pro`.
- `gpt-4o` (снимки `gpt-4o-2024-08-06` и `gpt-4o-2024-11-20`), `gpt-4o-mini`, `gpt-4.1`, `gpt-4.1-mini`: 14 января 2027. Та же страница.
- `gpt-5.1`: 1 апреля 2027. Та же страница.
- `gpt-4`, `gpt-4-turbo`, `gpt-3.5-turbo`, `o1`, `o3-mini`: 23 октября 2026, на день снятия дата уже прошла. Та же страница, таблица прошлых отключений.
- Идентификаторы GigaChat, GigaChat-2, Pro и Max со страницы тарифов: 30 ноября 2026. Страница [тарифов для юрлиц](https://developers.sber.ru/docs/ru/gigachat/tariffs/legal-tariffs) обновлена 4 декабря 2026 и пишет, что pay-as-you-go работает по 30 ноября 2026 включительно, а после этой даты запросы к GigaChat API не обрабатываются. Там же: адрес `https://gigachat.devices.sberbank.ru/` работает по 24 декабря 2026 включительно, целевой адрес `https://api.giga.chat`.
- `GigaChat-3-Ultra`: даты нет. Страница выбора модели ее не дает, в таблице тарифов этого id нет, поэтому 30 ноября на него не перенесено.
- `yandexgpt-5-lite`, `yandexgpt-5-pro`, `yandexgpt-5.1`, `aliceai-llm`, `yandexgpt/latest`: даты нет. Каталог `https://aistudio.yandex.ru/docs/ru/ai-studio/concepts/generation/models` 4 декабря 2026 года открылся капчей. Из чужих статей дата не копировалась.

В файле нет всех строк страницы OpenAI: аудио, картинки и realtime не включены. Источник это сама страница.

`warn_days` (по умолчанию 30) задает, за сколько дней предупреждать. Команда `demo` всегда считает дату как 4 декабря 2026, 17:35:55 UTC. На этих часах до отключения `gpt-5` 7 дней, поэтому отчет показывает предупреждение. Команда `run` берет дату машины. В день отключения строка еще внутри окна (0 дней). На следующий день отчет пишет, что дата уже прошла.

Светофор красный, если не прошел критичный пример. Желтый, если критичные прошли, но есть слабый пример или близкая (или уже прошедшая) дата отключения. Зеленый в остальных случаях. Пустая дата сама по себе свет не красит.

### Цена

Файл `src/agent_health_check/data/pricing.yaml`. Суммы в той валюте, которую напечатал поставщик. Пересчета рублей в доллары нет.

Цены OpenAI ниже взяты из таблицы Standard на [странице цен](https://developers.openai.com/api/docs/pricing): `gpt-5` 1,25 / 10 USD за 1 млн токенов (вход / выход), кешированный вход 0,125. `gpt-4o`: 2,50 / 10, кеш 1,25. `gpt-4.1`: 2 / 8, кеш 0,50.

GigaChat, синхронный режим, страница тарифов для юрлиц: Lite 0,065 ₽ за 1000 токенов (65 ₽ за 1 млн) на вход и на выход, Pro 0,5 ₽ за 1000, Max 0,65 ₽ за 1000. Пример на странице покупки токенов использует 0,065 для GigaChat 2 Lite. Вторая, более низкая таблица на странице тарифов здесь не применяется: инструмент вызывает синхронный метод, а страница пишет, что асинхронный режим дешевле. Минимальные 600 ₽ в месяц, если сервисом пользовались и насчитали меньше, оценщик сам не подставляет: он показывает сумму по токенам.

Alice AI LLM и YandexGPT Pro 5.1 взяты из [блога Yandex Cloud от 25 ноября 2025](https://yandex.cloud/ru/blog/alice-ai-november-2025): в примере 0,50 / 2,00 ₽ и 0,40 / 0,40 ₽ за 1000 токенов, синхронно, с НДС. Живой прайс 4 декабря 2026 не открылся (капча). Блог не печатает URI для Pro 5.1. Строка матчится на `yandexgpt-5.1`. Проверьте идентификатор в своем каталоге.

Если в ответе нет числа токенов или модель не нашлась в таблице, у примера будет «нет оценки». Месяц считается как средняя оценка одного примера, умноженная на `requests_per_month`, и только если цена есть у всех примеров и валюта одна. Это оценка, не счет. В демо объем 4000 обращений помечен как синтетический.

### Отчет

Сверху светофор, затем срок модели, оценка расхода и блок «Что сказать подрядчику»: запрос, ответ, почему это не зачет, и был ли пример принят раньше. Рядом лежат JSON и вывод в терминале.

`agent-health-check accept --run reports/report.json` сохраняет запуск как базу. Следующий `run` сравнивает с ней.

Английский демо-отчет называет магазин `Example Shop (synthetic)`. Русский оставляет `Лавка Пример (synthetic)`. Тексты обращений и ответов в обоих языках записаны по-русски: это текст примеров, не подписи отчета. В наборе можно задать `name_en`. Если поля нет, заголовок берется из `name`.

### Два адреса

`compare` гоняет один набор на двух конфигах и пишет страницу, где ответы стоят рядом. Так сравнивают адрес подрядчика с базовым адресом. `diff` читает два уже сохраненных `report.json` и пишет ту же страницу. Код `2` значит, что статус примера разошелся или примера нет в одном из запусков. Код `0` значит, что статусы совпали. Код `1` значит, что файл не прочитался. Разный текст при том же статусе «зачет» код выхода не меняет. Оба ответа на странице видны.

`compare` пишет `left.json`, `right.json`, `diff.html` и `diff.json`.

### GitHub Action

Файл [`action.yml`](action.yml). Пример с понедельничным cron: [`examples/github/scheduled-health-check.yml`](examples/github/scheduled-health-check.yml). В этом репозитории cron не включен: здесь нечего вызывать, URL в шаблоне учебный. Секреты только через GitHub Secrets. Локальная строка crontab, тоже шаблон: [`examples/cron/crontab.example`](examples/cron/crontab.example).

CI гоняет ruff, mypy и pytest на Python 3.11 и 3.12 и отдельно `demo` на двух языках. Живых вызовов моделей в тестах нет.

### Ограничения

Инструмент не измеряет путь заявки после ответа агента и не считает передачи человеку. Набор примеров хорош ровно настолько, насколько вы его ведете. Реестр и цены это снимок 4 декабря 2026 года. Даты Yandex в реестре нет, потому что каталог не прочитан. Цены Yandex из блога ноября 2025, не из прайса, открытого в день снятия. Судья видит текст ответа агента, ответ может пытаться его сбить. Проверки без модели при этом не отменяются. Отчет цитирует запросы и ответы: это данные компании, в git их лучше не класть, если там персональные данные. Демо помечено как синтетика.

Дальше: обновлять реестр с тех же официальных страниц, не дописывая даты.

Разработка: [CONTRIBUTING.md](CONTRIBUTING.md). Лицензия MIT: [LICENSE](LICENSE). Вопросы безопасности: [SECURITY.md](SECURITY.md).
