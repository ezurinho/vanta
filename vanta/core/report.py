"""The lines every VANTA command prints, after the banner: one CLI voice.

The preflight, a single frame and a session all answer the same questions in
the same shape; the version line they open with lives in `format.py`, with
the rest of the words the window and the CLI share. Nothing here touches a
device or a frame: these are the words, not the work.
"""
from __future__ import annotations

import json
import os
import time

SUMMARY_CAP = 5000


def session_summary(entries, totals=None) -> dict:
    """One bounded, honest summary from the rows History already scanned.

    At most SUMMARY_CAP rows are read, oldest rows ignored when the list is
    longer. Unreadable rows are counted and skipped, never guessed. A draw,
    a failed run and a row without a result are not wins or losses.
    """
    rows = entries if isinstance(entries, list) else []
    cut = rows[-SUMMARY_CAP:]
    sessions = len(cut)
    wins = losses = 0
    seconds = 0.0
    failed = 0
    unreadable = 0
    modes = {}
    brawlers = {}
    decided_seconds = 0.0
    for row in cut:
        if not isinstance(row, dict):
            unreadable += 1
            continue
        try:
            seconds += float(row.get("seconds") or 0.0)
        except (TypeError, ValueError):
            unreadable += 1
        if row.get("failed"):
            failed += 1
        result = row.get("result")
        if result not in ("win", "loss"):
            continue
        try:
            decided_seconds += float(row.get("seconds") or 0.0)
        except (TypeError, ValueError):
            pass
        if result == "win":
            wins += 1
        else:
            losses += 1
        mode = row.get("mode")
        if isinstance(mode, str) and mode.strip():
            key = mode.strip()
            modes[key] = modes.get(key, 0) + 1
        brawler = row.get("brawler")
        if isinstance(brawler, str) and brawler.strip():
            key = brawler.strip().lower()
            brawlers[key] = brawlers.get(key, 0) + 1
    decided = wins + losses
    totals = totals if isinstance(totals, dict) else {}
    return {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sessions": sessions,
        "truncated": max(0, len(rows) - len(cut)),
        "unreadable": unreadable + int(totals.get("damaged") or 0),
        "wins": wins,
        "losses": losses,
        "decided": decided,
        "win_rate": (wins / decided) if decided else None,
        "failed": failed,
        "seconds": round(seconds, 1),
        "avg_seconds": round(decided_seconds / decided, 1) if decided else None,
        "modes": sorted(modes.items(), key=lambda item: (-item[1], item[0]))[:10],
        "brawlers": sorted(brawlers.items(), key=lambda item: (-item[1], item[0]))[:10],
    }


def summary_markdown(data) -> str:
    """A compact markdown sheet for the session summary."""
    data = data if isinstance(data, dict) else {}
    rate = data.get("win_rate")
    lines = [
        "# vanta session summary",
        "",
        "generated: %s" % data.get("generated", ""),
        "sessions: %d" % int(data.get("sessions") or 0),
        "decided: %d (%dW %dL, %s)" % (
            int(data.get("decided") or 0), int(data.get("wins") or 0),
            int(data.get("losses") or 0),
            ("%d%%" % int(round(rate * 100))) if rate is not None else "\u2014"),
        "failed sessions: %d" % int(data.get("failed") or 0),
        "unreadable rows: %d" % int(data.get("unreadable") or 0),
        "recorded time: %.1fs" % float(data.get("seconds") or 0.0),
    ]
    avg = data.get("avg_seconds")
    lines.append("average decided match: %s" % ("%.1fs" % avg if avg is not None else "\u2014"))
    if data.get("truncated"):
        lines.append("older rows skipped: %d" % int(data["truncated"]))
    for title, key in (("modes", "modes"), ("brawlers", "brawlers")):
        rows = data.get(key) or []
        lines.append("")
        lines.append("## %s" % title)
        if not rows:
            lines.append("- none")
        for name, count in rows:
            lines.append("- %s: %d" % (name, int(count)))
    return "\n".join(lines) + "\n"


def write_session_summary(entries, directory, totals=None, now=None) -> dict:
    """Write the markdown sheet and its JSON next to each other.

    Returns `{"markdown": path, "json": path, "data": dict}`. The caller
    names the folder; the filename carries the local timestamp.
    """
    data = session_summary(entries, totals=totals)
    folder = directory or "."
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now if now is not None
                                                          else time.time()))
    base = os.path.join(folder, "summary-%s" % stamp)
    md_path = base + ".md"
    json_path = base + ".json"
    with open(md_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(summary_markdown(data))
    with open(json_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2)
    return {"markdown": md_path, "json": json_path, "data": data}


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
    "hud": "hud", "hud_layout": "archivo hud", "input": "entrada",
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
