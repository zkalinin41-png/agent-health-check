"""Model retirement warnings from the vendored registry.

Dates are copied from vendor pages. A row without a date stays without a date.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from importlib.resources import files

import yaml

from agent_health_check.domain import LifecycleWarning
from agent_health_check.errors import ConfigError
from agent_health_check.jsonutil import JsonObject, as_object, expect_str

_PACKAGE_FILE = "models.yaml"


@dataclass(frozen=True)
class RegistryEntry:
    id: str
    vendor: str
    match: tuple[str, ...]
    shutdown_date: date | None
    replacement: str | None
    source_url: str
    source_retrieved: str
    notes: str | None
    kind: str


@dataclass(frozen=True)
class Registry:
    retrieved: str
    entries: tuple[RegistryEntry, ...]


def load_registry_text(text: str, *, where: str = "models.yaml") -> Registry:
    raw = yaml.safe_load(text)
    data = as_object(raw, where=where)
    retrieved = expect_str(data.get("retrieved", ""), where=f"{where}.retrieved")
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries:
        raise ConfigError([f"{where}: entries must be a non-empty list"])
    entries: list[RegistryEntry] = []
    for index, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            raise ConfigError([f"{where}.entries[{index}]: expected a mapping"])
        obj: JsonObject = item
        match_raw = obj.get("match")
        if not isinstance(match_raw, list) or not match_raw:
            raise ConfigError([f"{where}.entries[{index}].match: expected a list"])
        match = tuple(expect_str(piece, where=f"{where}.entries[{index}].match") for piece in match_raw)
        shutdown = _parse_date(obj.get("shutdown_date"), where=f"{where}.entries[{index}].shutdown_date")
        entries.append(
            RegistryEntry(
                id=expect_str(obj.get("id", ""), where=f"{where}.entries[{index}].id"),
                vendor=expect_str(obj.get("vendor", ""), where=f"{where}.entries[{index}].vendor"),
                match=match,
                shutdown_date=shutdown,
                replacement=_optional(obj.get("replacement")),
                source_url=expect_str(obj.get("source_url", ""), where=f"{where}.entries[{index}].source_url"),
                source_retrieved=expect_str(
                    obj.get("source_retrieved", ""),
                    where=f"{where}.entries[{index}].source_retrieved",
                ),
                notes=_optional(obj.get("notes")),
                kind=_optional(obj.get("kind")) or "model",
            )
        )
    return Registry(retrieved=retrieved, entries=tuple(entries))


def bundled_registry() -> Registry:
    return _bundled()


@lru_cache(maxsize=1)
def _bundled() -> Registry:
    text = files("agent_health_check").joinpath("data", _PACKAGE_FILE).read_text(encoding="utf-8")
    return load_registry_text(text)


def model_keys(model: str) -> set[str]:
    """Keys used to match a configured model id against the registry.

    Matching is exact. `gpt-5` does not match `gpt-5-mini`. A Yandex URI
    `gpt://<folder>/<name>` also matches `<name>` and the path after the folder.
    """
    keys = {model.strip()}
    body = model.strip()
    if "://" in body:
        body = body.split("://", 1)[1]
    parts = [part for part in body.split("/") if part]
    if len(parts) >= 2:
        keys.add("/".join(parts[1:]))
        keys.add(parts[-1])
    elif parts:
        keys.add(parts[0])
    return {key for key in keys if key}


def lookup(model: str, registry: Registry, *, today: date, warn_days: int) -> LifecycleWarning:
    keys = model_keys(model)
    matches = [entry for entry in registry.entries if keys.intersection(entry.match) or model.strip() == entry.id]
    if not matches:
        return LifecycleWarning(
            model=model,
            matched_id=None,
            shutdown_date=None,
            days_left=None,
            level="unknown",
            replacement=None,
            source_url=None,
            source_retrieved=None,
            notes="This model id is not in the local registry.",
        )

    # Prefer the longest matching token so a snapshot id wins over a short alias.
    def rank(entry: RegistryEntry) -> int:
        hit = keys.intersection(entry.match)
        if not hit:
            return len(entry.id)
        return max(len(item) for item in hit)

    chosen = sorted(matches, key=rank, reverse=True)[0]
    if chosen.shutdown_date is None:
        level = "undated"
        days_left = None
    else:
        days_left = (chosen.shutdown_date - today).days
        if days_left < 0:
            level = "past"
        elif days_left <= warn_days:
            level = "warning"
        else:
            level = "ok"
    return LifecycleWarning(
        model=model,
        matched_id=chosen.id,
        shutdown_date=chosen.shutdown_date,
        days_left=days_left,
        level=level,  # type: ignore[arg-type]
        replacement=chosen.replacement,
        source_url=chosen.source_url,
        source_retrieved=chosen.source_retrieved,
        notes=chosen.notes,
    )


def _parse_date(value: object, *, where: str) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError([f"{where}: expected YYYY-MM-DD or empty"])
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ConfigError([f"{where}: expected YYYY-MM-DD"]) from exc


def _optional(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(["registry: expected a string or empty"])
    stripped = value.strip()
    return stripped or None
