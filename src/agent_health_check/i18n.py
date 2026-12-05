"""Plain-language labels. The default language is Russian."""

from __future__ import annotations

from agent_health_check.domain import Lang

Catalog = dict[str, dict[str, str]]

TEXT: Catalog = {
    "product": {
        "ru": "Проверка агента",
        "en": "Agent health check",
    },
    "synthetic_banner": {
        "ru": "СИНТЕТИЧЕСКИЕ ДАННЫЕ. Это учебный магазин и записанные ответы, а не замер живой модели.",
        "en": "SYNTHETIC DATA. This is a made-up store and recorded replies, not a measurement of a live model.",
    },
    "light_red": {"ru": "СТОП", "en": "STOP"},
    "light_amber": {"ru": "ВНИМАНИЕ", "en": "ATTENTION"},
    "light_green": {"ru": "НОРМА", "en": "OK"},
    "light_red_text": {
        "ru": "Есть критичные примеры, которые не прошли. Их нужно отдать подрядчику.",
        "en": "Critical examples failed. Send those to the contractor.",
    },
    "light_amber_text": {
        "ru": "Критичные примеры прошли, но есть замечание: слабый пример или срок модели.",
        "en": "Critical examples passed, but something still needs a look: a weaker case, or the model calendar.",
    },
    "light_green_text": {
        "ru": "Все примеры прошли, и в реестре нет близкой даты отключения этой модели.",
        "en": "Every example passed, and the registry has no near shutdown date for this model.",
    },
    "summary_title": {"ru": "Сводка", "en": "Summary"},
    "passed": {"ru": "Прошли", "en": "Passed"},
    "failed": {"ru": "Не прошли", "en": "Failed"},
    "critical_failed": {"ru": "Критичные сбои", "en": "Critical failures"},
    "total": {"ru": "Всего примеров", "en": "Examples"},
    "model": {"ru": "Модель", "en": "Model"},
    "golden": {"ru": "Набор примеров", "en": "Golden set"},
    "run": {"ru": "Запуск", "en": "Run"},
    "lifecycle_title": {"ru": "Срок модели", "en": "Model calendar"},
    "lifecycle_unknown": {
        "ru": "Этого идентификатора нет в локальном реестре. Дата отключения неизвестна.",
        "en": "This model id is not in the local registry. No shutdown date is known.",
    },
    "lifecycle_undated": {
        "ru": "В реестре нет официальной даты отключения. Это не значит, что модель бессрочная.",
        "en": "The registry has no official shutdown date. That does not mean the model stays forever.",
    },
    "lifecycle_ok": {
        "ru": "До даты отключения больше, чем окно предупреждения ({days} дн., порог {warn}).",
        "en": "Shutdown is further away than the warning window ({days} days, threshold {warn}).",
    },
    "lifecycle_warning": {
        "ru": "До отключения осталось {days} дн. Порог предупреждения: {warn} дн.",
        "en": "{days} days left before shutdown. Warning threshold: {warn} days.",
    },
    "lifecycle_past": {
        "ru": "Дата отключения {date} уже прошла ({days} дн. назад по календарю запуска).",
        "en": "The shutdown date {date} is already past ({days} days before this run).",
    },
    "replacement": {"ru": "На что указывает источник", "en": "Replacement named by the source"},
    "source": {"ru": "Источник", "en": "Source"},
    "retrieved": {"ru": "Дата снятия", "en": "Retrieved"},
    "registry_retrieved": {"ru": "Реестр снят", "en": "Registry retrieved"},
    "cost_title": {"ru": "Оценка расхода", "en": "Cost estimate"},
    "cost_disclaimer": {
        "ru": "Это оценка по таблице цен, а не счет. Суммы в валюте поставщика. Курс не считается.",
        "en": "This is an estimate from the price table, not an invoice. Currency stays as printed. No exchange rate.",
    },
    "cost_case": {"ru": "Пример", "en": "Example"},
    "cost_average": {"ru": "Средняя оценка одного примера", "en": "Average estimate for one example"},
    "cost_month": {"ru": "Оценка за месяц", "en": "Month estimate"},
    "cost_month_formula": {
        "ru": "Месяц = средняя оценка одного примера x {count}. Верно, если живые обращения похожи на этот набор.",
        "en": "Month = average estimate of one example x {count}. Holds only if live requests look like this set.",
    },
    "cost_no_volume": {
        "ru": "Месяц не посчитан: в конфиге нет requests_per_month.",
        "en": "No month figure: requests_per_month is not set.",
    },
    "cost_unknown": {"ru": "нет оценки", "en": "no estimate"},
    "contractor_title": {"ru": "Что сказать подрядчику", "en": "What to tell the contractor"},
    "contractor_empty": {
        "ru": "Нечего прикладывать: все примеры прошли.",
        "en": "Nothing to attach: every example passed.",
    },
    "contractor_intro": {
        "ru": "Ниже примеры, которые не совпали с договоренностью. Можно переслать этот блок как есть.",
        "en": "These examples did not match the agreement. You can forward this block as it is.",
    },
    "request": {"ru": "Запрос", "en": "Request"},
    "expected_fail": {"ru": "Почему это не зачет", "en": "Why this is not a pass"},
    "answer": {"ru": "Ответ агента", "en": "Agent reply"},
    "baseline_was": {"ru": "В прошлом принятом запуске", "en": "On the last accepted run"},
    "baseline_answer": {"ru": "Тогда агент ответил", "en": "The reply then was"},
    "no_baseline": {"ru": "Принятого запуска для сравнения нет.", "en": "There is no accepted run to compare with."},
    "regressed": {
        "ru": "Раньше этот пример проходил, сейчас нет.",
        "en": "This example used to pass. It does not now.",
    },
    "category": {"ru": "Тип обращения", "en": "Request type"},
    "criticality": {"ru": "Важность", "en": "Weight"},
    "status": {"ru": "Итог", "en": "Result"},
    "latency": {"ru": "Время ответа", "en": "Reply time"},
    "ms": {"ru": "мс", "en": "ms"},
    "cases_title": {"ru": "Все примеры", "en": "All examples"},
    "by_category": {"ru": "По типам обращений", "en": "By request type"},
    "tls_off": {
        "ru": "Проверка TLS для этой цели выключена.",
        "en": "TLS verification is off for this target.",
    },
    "truncated": {
        "ru": "Ответ обрезан по лимиту токенов.",
        "en": "The reply was cut off at the token limit.",
    },
    "notes": {"ru": "Заметка", "en": "Note"},
    "status_pass": {"ru": "зачет", "en": "pass"},
    "status_wrong": {"ru": "неверный ответ", "en": "wrong answer"},
    "status_worse": {"ru": "хуже принятого запуска", "en": "worse than the accepted run"},
    "status_format_break": {"ru": "сломан формат", "en": "format break"},
    "status_refusal": {"ru": "отказ", "en": "refusal"},
    "status_error": {"ru": "ошибка или таймаут", "en": "error or timeout"},
    "criticality_critical": {"ru": "критичный", "en": "critical"},
    "criticality_normal": {"ru": "обычный", "en": "normal"},
    "criticality_low": {"ru": "низкий", "en": "low"},
    "wrote_html": {"ru": "HTML-отчет", "en": "HTML report"},
    "wrote_json": {"ru": "JSON-отчет", "en": "JSON report"},
    "accept_hint": {
        "ru": "Если этот запуск устраивает, зафиксируйте его: agent-health-check accept --run <json>",
        "en": "If this run is good enough, keep it: agent-health-check accept --run <json>",
    },
    "volume_note": {"ru": "Пояснение к объему", "en": "Note on the volume"},
    "price_table": {"ru": "Таблица цен снята", "en": "Price table retrieved"},
    "diff_title": {"ru": "Два запуска рядом", "en": "Two runs side by side"},
    "diff_left": {"ru": "Слева", "en": "Left"},
    "diff_right": {"ru": "Справа", "en": "Right"},
    "diff_case": {"ru": "Пример", "en": "Example"},
    "diff_missing": {"ru": "нет этого примера", "en": "not in this run"},
    "diff_summary": {
        "ru": "Совпало {same}, разошлось {changed}, только слева {left}, только справа {right}.",
        "en": "Matched {same}, differed {changed}, only on the left {left}, only on the right {right}.",
    },
}


def t(lang: Lang, key: str, **kwargs: object) -> str:
    try:
        template = TEXT[key][lang]
    except KeyError as exc:
        raise KeyError(f"missing translation {lang}:{key}") from exc
    if not kwargs:
        return template
    return template.format(**kwargs)


def status_label(lang: Lang, status: str) -> str:
    return t(lang, f"status_{status}")


def criticality_label(lang: Lang, criticality: str) -> str:
    return t(lang, f"criticality_{criticality}")


def light_word(lang: Lang, light: str) -> str:
    return t(lang, f"light_{light}")
