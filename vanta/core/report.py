"""The lines every VANTA command prints, after the banner: one CLI voice.

The preflight, a single frame and a session all answer the same questions in
the same shape; the version line they open with lives in `format.py`, with
the rest of the words the window and the CLI share. Nothing here touches a
device or a frame: these are the words, not the work.
"""
from __future__ import annotations


def stage(value) -> str:
    """The stage a person reads: `MATCH`, from `Stage.MATCH` or `match`."""
    if value is None:
        return "unknown"
    return str(getattr(value, "name", value)).rsplit(".", 1)[-1].upper()


def device_line(device: dict) -> str:
    """One readable line from a device summary, never a JSON blob."""
    if not device:
        return "none"
    parts = ["%d %s" % (device[key], label)
             for key, label in (("moves", "moves"), ("actions", "actions"),
                                ("blocked", "blocked"))
             if key in device]
    if "would_send" in device:
        commands = "%d commands" % device["would_send"]
        if device.get("shown"):
            commands += " (%d shown)" % device["shown"]
        parts.append(commands)
    return " · ".join(parts) or "none"


NAMES_ES = {
    "adb": "adb", "device": "dispositivo", "game": "juego",
    "screen": "pantalla", "scrcpy": "scrcpy",
    "onnxruntime": "onnxruntime", "model": "modelo", "profile": "perfil",
    "capture": "captura", "layout": "layout", "geometry": "geometría",
    "hud": "hud", "input": "entrada",
}
MARKS = {
    "en": {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"},
    "es": {"ok": "OK  ", "warn": "FALTA", "fail": "FALLA"},
}


def check_name(check, lang: str = "en") -> str:
    return NAMES_ES.get(check.name, check.name) if lang == "es" else check.name


def check_detail(check, lang: str = "en") -> str:
    if lang == "es" and getattr(check, "detail_es", ""):
        return check.detail_es
    return check.detail


def check_hint(check, lang: str = "en") -> str:
    if lang == "es" and getattr(check, "hint_es", ""):
        return check.hint_es
    return check.hint


def print_checks(checks, lang: str = "en") -> None:
    """One line per preflight check, a hint under each that is not OK, a tally.

    The continuation is indented and has no mark of its own, so it can never
    be mistaken for a check: every marked line is still exactly one line of
    OK, WARN or FAIL, and the hint is the next step that a FAIL used to lack.
    Spanish keeps the same shape: OK, FALTA or FALLA.
    """
    marks = MARKS.get(lang, MARKS["en"])
    for check in checks:
        mark = marks[check.state]
        print("%s %-8s %s" % (mark, check_name(check, lang),
                               check_detail(check, lang)))
        hint = check_hint(check, lang)
        if hint and check.state != "ok":
            print("     -> %s" % hint)
    if checks:
        ok = sum(1 for check in checks if check.state == "ok")
        warn = sum(1 for check in checks if check.state == "warn")
        if lang == "es":
            missing = "falta" if warn == 1 else "faltan"
            failed = "falla" if len(checks) - ok - warn == 1 else "fallan"
            print("%d comprobaciones · %d OK · %d %s · %d %s"
                  % (len(checks), ok, warn, missing,
                     len(checks) - ok - warn, failed))
        else:
            print("%d checks · %d ok · %d warn · %d fail"
                  % (len(checks), ok, warn, len(checks) - ok - warn))
