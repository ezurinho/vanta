"""Saved values for the options a playstyle header declares.

A `.pyla` header can list controls (`options`): toggles, numbers, selects and
text. The playstyle body reads them from its `options` dictionary. This module
keeps the user's choices in one small JSON file, keyed by playstyle id, and
cleans every value against the header before it is saved or applied.

Only values that differ from the header default are stored. A playstyle that
changes a default in a new version then gives the new default to everyone who
never touched that control, and a saved value can never be a stale copy of an
old default. Nothing here imports Tk, captures a frame or runs a playstyle.
"""
from __future__ import annotations

import json
import math
import os

from .resources import app_data_dir

OPTIONS_FILE = "playstyle-options.json"


def options_path() -> str:
    """Where the saved option values live, beside the other app data."""
    return os.path.join(app_data_dir(), OPTIONS_FILE)


def document_id(document) -> str:
    """The id a playstyle is saved under: `id` or `playstyle_id`."""
    for name in ("id", "playstyle_id"):
        value = getattr(document, name, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def declared(document) -> list:
    """The option controls a parsed document declares, in file order."""
    raw = getattr(document, "options", None)
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get("key"), str) and item["key"]:
            out.append(dict(item))
    return out


def defaults(document) -> dict:
    """The default value of every declared option."""
    return {option["key"]: option.get("default") for option in declared(document)}


def same_value(left, right) -> bool:
    """Equal values, with a small tolerance for numbers."""
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)
    return left == right


def clean_value(option: dict, value):
    """The value if it fits the option, clamped or replaced by the default."""
    kind = option.get("type")
    default = option.get("default")
    if kind == "toggle":
        return value if isinstance(value, bool) else default
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return default
        number = float(value)
        if not math.isfinite(number):
            return default
        low = option.get("min")
        high = option.get("max")
        if isinstance(low, (int, float)) and not isinstance(low, bool):
            number = max(float(low), number)
        if isinstance(high, (int, float)) and not isinstance(high, bool):
            number = min(float(high), number)
        if (isinstance(default, int) and not isinstance(default, bool)
                and number.is_integer()):
            return int(number)
        return number
    if kind == "select":
        choices = option.get("choices")
        if isinstance(choices, list) and value in choices:
            return value
        return default
    if kind == "text":
        return value if isinstance(value, str) else default
    return default


def clean_values(document, values) -> dict:
    """Every declared option with a valid value; missing ones use the default."""
    source = values if isinstance(values, dict) else {}
    out = {}
    for option in declared(document):
        key = option["key"]
        out[key] = clean_value(option, source.get(key, option.get("default")))
    return out


def stored_values(document, values) -> dict:
    """Only the valid values that differ from the header defaults."""
    out = {}
    for option in declared(document):
        key = option["key"]
        default = option.get("default")
        if not isinstance(values, dict) or key not in values:
            continue
        value = clean_value(option, values[key])
        if not same_value(value, default):
            out[key] = value
    return out


def _clean_store(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    out = {}
    for playstyle_id, values in raw.items():
        if not isinstance(playstyle_id, str) or not playstyle_id.strip():
            continue
        if not isinstance(values, dict):
            continue
        clean = {}
        for key, value in values.items():
            if not isinstance(key, str) or not key:
                continue
            if isinstance(value, (bool, int, float, str)):
                clean[key] = value
        if clean:
            out[playstyle_id.strip()] = clean
    return out


def load_store(path: str | None = None) -> dict:
    """Read the saved values. A missing or broken file is an empty store."""
    target = path or options_path()
    try:
        with open(target, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return {}
    return _clean_store(raw)


def save_store(store: dict, path: str | None = None) -> bool:
    """Write the store atomically. Returns False when the disk refuses."""
    target = path or options_path()
    clean = _clean_store(store)
    tmp = None
    try:
        folder = os.path.dirname(target)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(clean, handle, indent=2, sort_keys=True)
        os.replace(tmp, target)
    except OSError:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False
    return True


def saved_for(document, path: str | None = None, store: dict | None = None) -> dict:
    """The saved values for this playstyle that differ from its defaults."""
    playstyle_id = document_id(document)
    if not playstyle_id:
        return {}
    values = store if isinstance(store, dict) else load_store(path)
    entry = values.get(playstyle_id)
    if not isinstance(entry, dict):
        return {}
    return stored_values(document, entry)


def values_for(document, path: str | None = None, store: dict | None = None) -> dict:
    """Every declared option with its saved value or its default."""
    merged = defaults(document)
    merged.update(saved_for(document, path=path, store=store))
    return merged


def update_value(document, key: str, value, path: str | None = None):
    """Save one option value. Returns `(cleaned value, saved ok)`.

    An unknown key returns `(None, False)`. A value equal to the default
    removes the saved entry instead of storing a copy of the default.
    """
    option = next((item for item in declared(document) if item["key"] == key),
                  None)
    playstyle_id = document_id(document)
    if option is None or not playstyle_id:
        return None, False
    cleaned = clean_value(option, value)
    store = load_store(path)
    entry = dict(store.get(playstyle_id) or {})
    if same_value(cleaned, option.get("default")):
        entry.pop(key, None)
    else:
        entry[key] = cleaned
    if entry:
        store[playstyle_id] = entry
    else:
        store.pop(playstyle_id, None)
    return cleaned, save_store(store, path)


def reset_values(document, path: str | None = None) -> bool:
    """Forget every saved value for this playstyle."""
    playstyle_id = document_id(document)
    if not playstyle_id:
        return False
    store = load_store(path)
    if playstyle_id in store:
        store.pop(playstyle_id, None)
    return save_store(store, path)


def has_saved(document, path: str | None = None, store: dict | None = None) -> bool:
    """True when at least one saved value differs from the defaults."""
    return bool(saved_for(document, path=path, store=store))


def format_number(value) -> str:
    """A short number: 3, 4.5, 0.35. No trailing zeros."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        return "0"
    text = ("%.4f" % value).rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def format_value(option: dict, value) -> str:
    """The words a row shows for one option value."""
    if value is None:
        return ""
    kind = option.get("type")
    if kind == "toggle":
        return "on" if value else "off"
    if kind == "number":
        unit = option.get("unit")
        text = format_number(value)
        return "%s %s" % (text, unit) if unit else text
    return str(value)
