"""Strict .pyla documents, discovery and canonical writing.

The real Pyla format is a one-line JSON header followed by Python source. We
keep that shape so existing files load unchanged, and put every VANTA-only
field behind an explicit ``schema`` marker instead of pretending Pyla owns it::

    {"schema": "vanta.pyla", "schema_version": 1, ...}
    <python source>

A file without the marker is a legacy Pyla playstyle: its known fields are
accepted, its body is checked, and its absent VANTA parameters leave the
engine's loaded ``assets/projectiles.toml`` untouched. A file that declares the
marker is validated strictly, including unknown fields and the schema version.

Nothing here imports Tk, captures a frame, calls a process or executes the
body. ``validate_file`` only parses; ``apply_dodge_config`` returns a copy of
the projectile config for the pipeline.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import date as calendar_date
from pathlib import Path

from .projectiles import DodgeConfig, ProjectileConfig, load_config

SCHEMA = "vanta.pyla"
SCHEMA_VERSION = 1
API_VERSIONS = ("1.0", "1.1")
DODGE_KEYS = tuple(asdict(DodgeConfig()).keys())
TOP_LEVEL_KEYS = {
    "schema", "schema_version", "id", "name", "description", "author",
    "date", "brawlers", "gamemodes", "options", "parameters", "pyla", "api",
}
OPTION_KEYS = {
    "key", "type", "label", "default", "choices", "min", "max", "step",
    "help", "unit",
}
OPTION_TYPES = ("number", "toggle", "text", "select")
# The parameters that ride into the playstyle's `options` dictionary. The
# health fractions share one unit and one range; a file that never reads them
# from `options` is unaffected by declaring them.
HP_PARAMETERS = ("withdraw_hp", "gadget_hp", "super_hp")
# `strafe` is the weave angle the brain adds to its walk while it fights, in
# radians: 0 walks the line straight, 1.0 turns the hardest weave. `engage`
# is the share of the brawler's attack range the brain holds while it fights,
# so 1.0 stands at the edge of the range and 0.5 half way in. Both share the
# scalar path with `aggression` and the three health fractions.
SCALAR_PARAMETERS = ("aggression", "strafe", "engage")
PARAMETER_KEYS = ("aggression", "withdraw_hp", "gadget_hp", "super_hp",
                  "strafe", "engage", "dodge")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class PylaError(ValueError):
    """A playstyle file that cannot be used, with its location and field."""

    def __init__(self, path: str, field: str, expected: str,
                 got=None, line: int = 1):
        self.path = str(path)
        self.field = field
        self.expected = expected
        self.got = got
        self.line = int(line)
        detail = "%s:%d: field %r: expected %s" % (
            self.path, self.line, self.field, expected)
        if got is not None:
            detail += "; got %r" % (got,)
        super().__init__(detail)


def _slug(value, path: str, field_name: str):
    if not isinstance(value, str):
        raise PylaError(path, field_name, "a string id", got=value)
    text = value.strip()
    if not SLUG_RE.fullmatch(text):
        raise PylaError(path, field_name,
                        "a lowercase id (letters, digits, _ or -), "
                        "starting with a letter or digit", got=value)
    return text


def _number(value, path: str, field_name: str, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PylaError(path, field_name, "a finite number", got=value)
    number = float(value)
    if not math.isfinite(number):
        raise PylaError(path, field_name, "a finite number", got=value)
    if low is not None and number < low:
        raise PylaError(path, field_name, "a number >= %s" % low, got=value)
    if high is not None and number > high:
        raise PylaError(path, field_name, "a number <= %s" % high, got=value)
    return number


def _string(value, path: str, field_name: str, *, nonempty=False):
    if not isinstance(value, str):
        raise PylaError(path, field_name, "a string", got=value)
    if nonempty and not value.strip():
        raise PylaError(path, field_name, "a non-empty string", got=value)
    return value


def _string_list(value, path: str, field_name: str):
    if not isinstance(value, list) or not value:
        raise PylaError(path, field_name, "a non-empty list of strings",
                        got=value)
    out = []
    for index, item in enumerate(value):
        out.append(_string(item, path, "%s[%d]" % (field_name, index),
                           nonempty=True))
    return out


def _validate_options(value, path: str):
    if not isinstance(value, list):
        raise PylaError(path, "options", "a list", got=value)
    keys = set()
    out = []
    for index, option in enumerate(value):
        label = "options[%d]" % index
        if not isinstance(option, dict):
            raise PylaError(path, label, "an object", got=option)
        unknown = sorted(set(option) - OPTION_KEYS)
        if unknown:
            raise PylaError(path, "%s.%s" % (label, unknown[0]),
                            "a known option field", got=option[unknown[0]])
        key = _slug(option.get("key"), path, label + ".key")
        if key in keys:
            raise PylaError(path, label + ".key", "a unique option key",
                            got=key)
        keys.add(key)
        kind = option.get("type")
        if kind not in OPTION_TYPES:
            raise PylaError(path, label + ".type",
                            "one of %s" % ", ".join(OPTION_TYPES), got=kind)
        if "label" in option:
            _string(option["label"], path, label + ".label")
        if "help" in option:
            _string(option["help"], path, label + ".help")
        if "unit" in option:
            _string(option["unit"], path, label + ".unit")
        if "default" not in option:
            raise PylaError(path, label + ".default", "a default value")
        default = option["default"]
        if kind == "toggle":
            if not isinstance(default, bool):
                raise PylaError(path, label + ".default", "a boolean",
                                got=default)
        elif kind == "number":
            default_number = _number(default, path, label + ".default")
            for name in ("min", "max", "step"):
                if name in option:
                    _number(option[name], path, label + "." + name)
            if "min" in option and "max" in option and option["min"] > option["max"]:
                raise PylaError(path, label + ".min", "<= max",
                                got=option["min"])
            if "step" in option and option["step"] <= 0:
                raise PylaError(path, label + ".step", "a positive number",
                                got=option["step"])
            # A default outside its own min/max is a contradiction: the option
            # can never start at the value the author declared.
            if "min" in option and default_number < float(option["min"]):
                raise PylaError(path, label + ".default",
                                "a number >= min (%s)" % option["min"],
                                got=default)
            if "max" in option and default_number > float(option["max"]):
                raise PylaError(path, label + ".default",
                                "a number <= max (%s)" % option["max"],
                                got=default)
        elif kind == "select":
            choices = option.get("choices")
            if not isinstance(choices, list) or not choices:
                raise PylaError(path, label + ".choices",
                                "a non-empty list of strings")
            for index, choice in enumerate(choices):
                _string(choice, path, "%s.choices[%d]" % (label, index),
                        nonempty=True)
            if default not in choices:
                raise PylaError(path, label + ".default",
                                "one of the select choices", got=default)
        elif kind == "text":
            _string(default, path, label + ".default")
        else:
            _string(default, path, label + ".default")
        if kind != "select" and "choices" in option:
            raise PylaError(path, label + ".choices",
                            "only allowed on a select option")
        out.append(dict(option))
    return out


def _validate_parameters(value, path: str):
    if not isinstance(value, dict):
        raise PylaError(path, "parameters", "an object", got=value)
    unknown = sorted(set(value) - set(PARAMETER_KEYS))
    if unknown:
        raise PylaError(path, "parameters." + unknown[0],
                        "one of %s" % ", ".join(PARAMETER_KEYS),
                        got=value[unknown[0]])
    declared = {}
    if "aggression" in value:
        declared["aggression"] = _number(
            value["aggression"], path, "parameters.aggression", 0.0, 5.0)
    if "strafe" in value:
        # Radians of rotation on the fighting walk: 0.45 is the brain's own
        # weave and both ends of the range are legal, so a header can turn
        # the weave off or turn it all the way up.
        declared["strafe"] = _number(
            value["strafe"], path, "parameters.strafe", 0.0, 1.0)
    if "engage" in value:
        # A share of the brawler's own attack range: the floor keeps the
        # body out of the enemy's face, 1.0 is the edge of the range.
        declared["engage"] = _number(
            value["engage"], path, "parameters.engage", 0.25, 1.0)
    for key in HP_PARAMETERS:
        if key not in value:
            continue
        # A health fraction, not a percentage: the same 0..1 unit the HUD
        # reports through `player_hp`. 0 and 1 are refused because a bot that
        # never retreats or always retreats is a broken setting, not a taste.
        # `gadget_hp` and `super_hp` use the same range: each is one charge,
        # and the threshold below which it is spent is read on the same bar.
        declared[key] = _number(value[key], path, "parameters." + key,
                                0.05, 0.95)
    if "dodge" not in value:
        return declared
    dodge_value = value["dodge"]
    if not isinstance(dodge_value, dict):
        raise PylaError(path, "parameters.dodge", "an object", got=dodge_value)
    unknown = sorted(set(dodge_value) - set(DODGE_KEYS))
    if unknown:
        raise PylaError(path, "parameters.dodge." + unknown[0],
                        "one of %s" % ", ".join(DODGE_KEYS),
                        got=dodge_value[unknown[0]])
    for key, raw in dodge_value.items():
        if key == "samples":
            if isinstance(raw, bool) or not isinstance(raw, int):
                raise PylaError(path, "parameters.dodge.samples",
                                "an integer", got=raw)
            if not 4 <= raw <= 128:
                raise PylaError(path, "parameters.dodge.samples",
                                "an integer 4..128", got=raw)
        elif key == "threat_priority":
            priority = _string(raw, path, "parameters.dodge." + key,
                               nonempty=True).strip().lower()
            if priority not in DodgeConfig.PRIORITIES:
                raise PylaError(path, "parameters.dodge." + key,
                                "one of %s" % ", ".join(DodgeConfig.PRIORITIES),
                                got=raw)
        else:
            number = _number(raw, path, "parameters.dodge." + key)
            if key in ("body_radius", "step", "horizon_ms"):
                if number <= 0.0:
                    raise PylaError(path, "parameters.dodge." + key,
                                    "a positive number", got=raw)
            elif number < 0.0:
                raise PylaError(path, "parameters.dodge." + key,
                                "a non-negative number", got=raw)
    try:
        dodge = DodgeConfig.from_table(dodge_value)
    except (TypeError, ValueError) as error:
        raise PylaError(path, "parameters.dodge",
                        "valid dodge settings (%s)" % error,
                        got=dodge_value) from None
    normalized = asdict(dodge)
    # Keep provenance: only keys the file declared may override the engine's
    # loaded ProjectileConfig. Synthesizing all defaults here erased a custom
    # assets/projectiles.toml whenever a legacy playstyle was loaded.
    declared["dodge"] = {key: normalized[key] for key in dodge_value}
    return declared


def _body_check(body: str, path: str, start_line: int):
    # Imported lazily: sandbox.load imports this module to build a Playstyle;
    # an eager import would make that cycle at import time.
    from .sandbox import check_source_detail
    safe, why, relative_line = check_source_detail(body or "", path)
    if not safe:
        raise PylaError(path, "code", "safe Python (%s)" % why,
                        line=start_line + max(relative_line, 1) - 1)
    if not (body or "").strip():
        raise PylaError(path, "code", "a non-empty Python body", line=start_line)


def _header_values(header: dict, path: str, body: str, start_line: int):
    if not header:
        return {
            "id": _slug(Path(path).stem, path, "id"),
            "name": "unnamed",
            "description": "",
            "author": "unknown",
            "date": "",
            "brawlers": ["all"],
            "gamemodes": ["all"],
            "options": [],
            "api_version": "1.1",
            "parameters": {},
            "body": body,
        }
    unknown = sorted(set(header) - TOP_LEVEL_KEYS)
    if unknown:
        raise PylaError(path, unknown[0], "a known playstyle field",
                        got=header[unknown[0]])
    if "schema" in header:
        if header["schema"] != SCHEMA:
            raise PylaError(path, "schema", "the string %r" % SCHEMA,
                            got=header["schema"])
    if "schema_version" in header:
        if "schema" not in header:
            raise PylaError(path, "schema_version",
                            "schema to be present before schema_version")
        version = header["schema_version"]
        if isinstance(version, bool) or not isinstance(version, int) or version != SCHEMA_VERSION:
            raise PylaError(path, "schema_version",
                            "version %d" % SCHEMA_VERSION, got=version)
    if "name" not in header:
        raise PylaError(path, "name", "a non-empty string")
    name = _string(header["name"], path, "name", nonempty=True)
    description = _string(header.get("description", ""), path, "description")
    author = _string(header.get("author", "unknown"), path, "author")
    date = _string(header.get("date", ""), path, "date")
    if date and not DATE_RE.fullmatch(date):
        raise PylaError(path, "date", "YYYY-MM-DD", got=date)
    if date:
        try:
            calendar_date.fromisoformat(date)
        except ValueError:
            raise PylaError(path, "date", "a real YYYY-MM-DD date",
                            got=date) from None
    brawlers = _string_list(header.get("brawlers", ["all"]), path, "brawlers")
    gamemodes = _string_list(header.get("gamemodes", ["all"]), path,
                             "gamemodes")
    options = (_validate_options(header["options"], path)
               if "options" in header else [])
    raw_api = header["pyla"] if "pyla" in header else header.get("api", "1.1")
    api_version = _string(raw_api, path, "pyla", nonempty=True)
    if api_version not in API_VERSIONS:
        raise PylaError(path, "pyla", "one of %s" % ", ".join(API_VERSIONS),
                        got=api_version)
    parameters = (_validate_parameters(header["parameters"], path)
                  if "parameters" in header else {})
    if "id" in header:
        playstyle_id = header["id"]
        if not isinstance(playstyle_id, str):
            raise PylaError(path, "id", "a string id", got=playstyle_id)
    else:
        playstyle_id = Path(path).stem
    return {
        "id": _slug(playstyle_id, path, "id"),
        "name": name,
        "description": description,
        "author": author,
        "date": date,
        "brawlers": brawlers,
        "gamemodes": gamemodes,
        "options": options,
        "api_version": api_version,
        "parameters": parameters,
        "body": body,
    }


def _parse_text(text: str, path: str = "playstyle.pyla") -> "PylaDocument":
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines()
    header = {}
    if lines and lines[0].lstrip().startswith("{"):
        first = lines[0]
        try:
            header = json.loads(first)
        except (TypeError, ValueError):
            raise PylaError(path, "header", "a JSON object", got=first,
                            line=1) from None
        if not isinstance(header, dict):
            raise PylaError(path, "header", "a JSON object", got=header,
                            line=1)
        raw_body = "\n".join(lines[1:])
        leading = len(raw_body) - len(raw_body.lstrip("\n"))
        body = raw_body[leading:]
        start_line = 2 + leading
    else:
        body = text
        start_line = 1
    _body_check(body, path, start_line)
    values = _header_values(header, path, body, start_line)
    return PylaDocument(path=path, **values)


@dataclass
class PylaDocument:
    """A validated header and Python body, ready to write or load."""

    id: str
    name: str
    description: str = ""
    author: str = "unknown"
    date: str = ""
    brawlers: list = field(default_factory=lambda: ["all"])
    gamemodes: list = field(default_factory=lambda: ["all"])
    options: list = field(default_factory=list)
    api_version: str = "1.1"
    # Only fields the document declares. Applying a full default set here
    # would overwrite the engine's own TOML with code constants.
    parameters: dict = field(default_factory=dict)
    body: str = "movement = (0.0, 0.0)\n"
    path: str = ""

    def header(self) -> dict:
        return {
            "schema": SCHEMA,
            "schema_version": SCHEMA_VERSION,
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "author": self.author,
            "date": self.date,
            "brawlers": self.brawlers,
            "gamemodes": self.gamemodes,
            "options": self.options,
            "pyla": self.api_version,
            "parameters": self.parameters,
        }

    def canonical(self) -> str:
        line = json.dumps(self.header(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))
        return line + "\n\n" + self.body.strip("\n") + "\n"


def parse_text(text: str, path: str = "playstyle.pyla") -> PylaDocument:
    """Parse text without reading a file; useful to tests and the editor."""
    return _parse_text(text, path)


def parse_file(path: str) -> PylaDocument:
    """Read and validate one file. No code is executed."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeError) as error:
        raise PylaError(path, "file", "a readable UTF-8 file",
                        got=str(error)) from None
    return _parse_text(text, path)


def validate_file(path: str) -> PylaDocument:
    """Alias with the operator-facing verb: validation has no effects."""
    return parse_file(path)


def describe_file(path: str) -> dict:
    """What one playstyle file declares, or why it cannot be used.

    The Debug page prints the thresholds the engine would hand the brain
    from this: it parses and validates the header and never executes the
    body, so a broken file shows its own error line instead of a blank row.
    `parameters` holds only what the file declares; a missing key means the
    engine's own default is in effect, not zero.
    """
    if not path:
        return {"ok": False, "error": "no playstyle selected", "id": "",
                "name": "", "parameters": {}}
    try:
        document = parse_file(path)
    except PylaError as error:
        return {"ok": False, "error": str(error), "id": "", "name": "",
                "parameters": {}}
    parameters = {}
    for key, value in document.parameters.items():
        parameters[key] = dict(value) if isinstance(value, dict) else value
    return {"ok": True, "error": "", "id": document.id,
            "name": document.name, "parameters": parameters}


def _assert_unique_id(path: str, document: PylaDocument) -> None:
    """A write must not create the duplicate that discovery would reject."""
    folder = os.path.dirname(os.path.abspath(path))
    target = os.path.abspath(path)
    folders = [folder]
    try:
        # The app's own folders are the bundled one and the user's one. A
        # custom --dir is a separate namespace, but a write into either app
        # folder must not shadow an id that is already listed there.
        from .resources import playstyles_dirs
        folders.extend(playstyles_dirs())
    except Exception:
        pass
    seen = set()
    for candidate in folders:
        candidate = os.path.abspath(candidate)
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            names = sorted(os.listdir(candidate))
        except OSError:
            continue
        for name in names:
            if not name.endswith(".pyla"):
                continue
            other = os.path.abspath(os.path.join(candidate, name))
            if other == target or not os.path.isfile(other):
                continue
            try:
                sibling = parse_file(other)
            except PylaError:
                # A broken unrelated file is not this write's business;
                # loading its folder will report it with its own field/line.
                continue
            if sibling.id == document.id:
                raise PylaError(path, "id",
                                "a unique playstyle id (already in %s)"
                                % other, got=document.id)


def save_document(path: str, document: PylaDocument) -> PylaDocument:
    """Validate once more, then write atomically; return the written doc."""
    # Serializing and parsing is validation, not execution: the body is only
    # parsed for syntax and safety.
    checked = _parse_text(document.canonical(), path)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    _assert_unique_id(path, checked)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(checked.canonical())
        os.replace(tmp, path)
    except OSError as error:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise PylaError(path, "file", "a writable path",
                        got=str(error)) from None
    return checked


def discover(folder: str) -> list[PylaDocument]:
    """Every .pyla in a folder, sorted by id, with duplicate ids rejected."""
    docs = []
    seen = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError as error:
        raise PylaError(folder, "folder", "a readable directory",
                        got=str(error)) from None
    for name in names:
        if not name.endswith(".pyla"):
            continue
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        document = parse_file(path)
        if document.id in seen:
            raise PylaError(path, "id", "a unique playstyle id (already in %s)"
                            % seen[document.id], got=document.id)
        seen[document.id] = path
        docs.append(document)
    return sorted(docs, key=lambda item: (item.id, item.path))


def resolve(name: str, folder: str | None = None) -> PylaDocument:
    """Resolve an id, a filename or an explicit path to one validated file.

    Without a folder or VANTA_PLAYSTYLE_DIR, look in the bundled playstyles
    and then in the user's playstyle folder. A broken file in one folder does
    not stop a valid playstyle in the other folder from being found.
    """
    from .resources import playstyle_path, user_playstyles_dir

    if not name:
        name = "universal.pyla"
    if os.path.isabs(name) and os.path.isfile(name):
        return parse_file(name)
    if os.path.isfile(name):
        return parse_file(name)
    explicit = folder or os.environ.get("VANTA_PLAYSTYLE_DIR")
    folders = ([explicit] if explicit
               else [playstyle_path(""), user_playstyles_dir()])
    for target_folder in folders:
        for candidate in (name, name + ".pyla"):
            path = os.path.join(target_folder, candidate)
            if os.path.isfile(path):
                return parse_file(path)
    if explicit and not os.path.isdir(explicit):
        raise PylaError(explicit, "folder", "a readable directory", got=name)
    known = []
    seen = set()
    for target_folder in folders:
        try:
            names = sorted(os.listdir(target_folder))
        except OSError:
            continue
        ids_in_folder = {}
        for filename in names:
            if not filename.endswith(".pyla"):
                continue
            path = os.path.join(target_folder, filename)
            if not os.path.isfile(path):
                continue
            try:
                document = parse_file(path)
            except PylaError:
                # One broken file must not hide the other valid playstyles.
                continue
            if document.id in ids_in_folder:
                raise PylaError(path, "id",
                                "a unique playstyle id (already in %s)"
                                % ids_in_folder[document.id], got=document.id)
            ids_in_folder[document.id] = path
            if document.id not in seen:
                seen.add(document.id)
                known.append(document.id)
            if document.id == name or Path(path).stem == name:
                return document
    listed = ", ".join(known) or "none"
    raise PylaError(folders[0], "playstyle",
                    "an id or .pyla file; known ids: %s" % listed, got=name)


def resolve_path(name: str, folder: str | None = None) -> str:
    """The absolute path for a playstyle id, filename or path."""
    return os.path.abspath(resolve(name, folder).path)


def apply_dodge_config(document: PylaDocument,
                       config: ProjectileConfig | None = None) -> ProjectileConfig:
    """The projectile config with this playstyle's validated dodge values."""
    base = config or load_config()
    values = document.parameters.get("dodge") or {}
    return replace(base, dodge=replace(base.dodge, **values))


def apply_playstyle_options(document: PylaDocument,
                            options: dict | None = None,
                            saved: dict | None = None) -> dict:
    """Give the sandbox the option values and parameters the header declares.

    Lowest first: the declared option defaults, the header parameters, the
    saved option values, and the caller's own options. A saved value only
    counts for a key the header declares, and only when it fits the control.
    """
    merged = {}
    declared = getattr(document, "options", None)
    if isinstance(declared, list):
        for option in declared:
            if isinstance(option, dict) and option.get("key"):
                merged[option["key"]] = option.get("default")
    for key in SCALAR_PARAMETERS:
        if key in document.parameters:
            merged[key] = document.parameters[key]
    for key in HP_PARAMETERS:
        if key in document.parameters:
            merged[key] = document.parameters[key]
    if isinstance(saved, dict) and isinstance(declared, list):
        from . import playstyle_options as _option_store
        for option in declared:
            if not isinstance(option, dict) or not option.get("key"):
                continue
            key = option["key"]
            if key not in saved:
                continue
            value = _option_store.clean_value(option, saved[key])
            if not _option_store.same_value(value, option.get("default")):
                merged[key] = value
    merged.update(options or {})
    return merged


def set_field(document: PylaDocument, path: str, value) -> PylaDocument:
    """Return a copy with one dotted field changed.

    The editor uses this and then calls ``save_document``; nothing is written
    until the whole document validates. ``dodge.key`` is accepted as an alias
    for ``parameters.dodge.key``.
    """
    field_name = str(path or "").strip()
    if not field_name:
        raise PylaError(document.path or "<document>", "field",
                        "a dotted field name")
    if field_name.startswith("dodge."):
        field_name = "parameters." + field_name
    elif field_name in SCALAR_PARAMETERS or field_name in HP_PARAMETERS:
        field_name = "parameters." + field_name
    if field_name.startswith("parameters."):
        parts = field_name.split(".")[1:]
        if len(parts) == 1 and (parts[0] in SCALAR_PARAMETERS
                                or parts[0] in HP_PARAMETERS):
            parameters = dict(document.parameters)
            parameters[parts[0]] = value
        elif parts == ["dodge"]:
            if not isinstance(value, dict):
                raise PylaError(document.path or "<document>",
                                "parameters.dodge", "an object", got=value)
            parameters = dict(document.parameters)
            parameters["dodge"] = value
        elif len(parts) == 2 and parts[0] == "dodge":
            if parts[1] not in DODGE_KEYS:
                raise PylaError(document.path or "<document>",
                                field_name, "one of %s" % ", ".join(DODGE_KEYS),
                                got=parts[1])
            dodge = dict(document.parameters.get("dodge") or {})
            dodge[parts[1]] = value
            parameters = dict(document.parameters)
            parameters["dodge"] = dodge
        else:
            raise PylaError(document.path or "<document>", field_name,
                            "parameters.aggression, parameters.withdraw_hp, "
                            "parameters.gadget_hp, parameters.super_hp, "
                            "parameters.strafe, parameters.engage or a "
                            "dodge field")
    else:
        if field_name not in TOP_LEVEL_KEYS - {
                "schema", "schema_version", "pyla", "api", "parameters"}:
            raise PylaError(document.path or "<document>", field_name,
                            "an editable top-level field")
        parameters = document.parameters
    values = document.__dict__.copy()
    if field_name.startswith("parameters."):
        values["parameters"] = parameters
    else:
        values[field_name] = value
    # Reuse the parser so every edit gets the same type, range and option
    # checks as a freshly read file.
    candidate = PylaDocument(**{key: val for key, val in values.items()
                                if key in PylaDocument.__dataclass_fields__})
    checked = _parse_text(candidate.canonical(), document.path or "<document>")
    return checked


def parse_value(text: str):
    """CLI value parser: JSON when it looks like JSON, otherwise a string."""
    raw = str(text).strip()
    if not raw:
        return ""
    try:
        return json.loads(raw)
    except ValueError:
        return str(text)
