"""`vanta doctor`: one headless answer to "what is missing to play?".

The doctor deliberately does not open a capture, a window, an emulator or a
game.  It asks the existing adb for the facts a device can answer
(`getprop`, `wm size`, `wm density`, rotation and `pidof`), reads the saved
profile and the playstyle, checks scrcpy, ONNX Runtime and the optional model,
and prints one line per fact.  Everything that is missing names the next
action; the exit code is 5 when an essential piece is absent.

It is a report, not a launcher.  `--json` is the same report for a script.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field, replace

from .. import __version__
from . import emulators, format, live, profiles, setup
from .brawlers import known
from .pyla import resolve_path
from .sandbox import load

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PLAYSTYLE = os.path.join(HERE, "..", "..", "playstyles", "universal.pyla")
EXIT_READY = 0
EXIT_MISSING = 5


def _playstyle(path: str | None, folder: str | None = None) -> tuple[str, str | None, str | None, list]:
    """Return (path, name, error, brawlers) without importing Tk or a window."""
    target = path or DEFAULT_PLAYSTYLE
    if not os.path.isfile(target):
        try:
            target = resolve_path(target, folder)
        except (OSError, ValueError) as error:
            return str(target), None, str(error), []
    try:
        song = load(target)
    except (OSError, ValueError, SyntaxError) as error:
        return str(target), None, str(error), []
    return (str(target), str(getattr(song, "name", None) or
                             os.path.basename(str(target))), None,
            list(getattr(song, "brawlers", []) or []))


def roster_check(brawlers) -> live.Check | None:
    """Warn when a playstyle names a brawler this build's roster lacks.

    The engine resolves an unknown name to Bull, so a typo in the header does
    not fail: it quietly plays the wrong kit. Doctor is where that is named.
    """
    names = [str(name).strip() for name in brawlers or [] if str(name).strip()]
    unknown = sorted({name for name in names
                      if name.lower() != "all" and not known(name)})
    if not unknown:
        return None
    return live.Check(
        "roster", "warn",
        "%s not in the brawler list" % ", ".join(unknown),
        "use a current brawler id or \"all\"",
        detail_es="%s no está en la lista de brawlers" % ", ".join(unknown),
        hint_es="usa un id de brawler actual o \"all\"")


def _running_source() -> str | None:
    """The one emulator whose declared process is running, if exactly one."""
    try:
        specs = setup.emulator_specs()
    except (OSError, ValueError):
        return None
    names = [name for spec in specs for name in spec.processes]
    running = setup.running_processes(names) or set()
    active = [spec.key for spec in specs
              if any(name.lower() in running for name in spec.processes)]
    return active[0] if len(active) == 1 else None


def _emulator_label(source: str | None, model: str | None,
                    serial: str | None = None) -> str:
    if not source:
        return "not detected"
    labels = {
        "mumu": "MuMu Player 12",
        "bluestacks": "BlueStacks 5",
        "ldplayer": "LDPlayer 9",
        "usb": "Android (USB)",
        "generic": "Android (ADB)",
        "profile": "perfil guardado",
    }
    if source in labels:
        label = labels[source]
        # Finding an emulator's adb.exe does not prove its device is online.
        # Say so instead of presenting an installation as a detected device.
        if not serial:
            return label + " (solo adb)"
        return label
    try:
        for profile in emulators.load_profiles():
            if profile.key == source:
                return profile.label
    except emulators.EmulatorConfigError:
        pass
    return source


@dataclass
class DoctorReport:
    """A snapshot of the setup, suitable for a terminal or a JSON client."""

    emulator: str = "not detected"
    serial: str | None = None
    resolution: str | None = None
    dpi: int | None = None
    rotation: int | None = None
    adb: str | None = None
    scrcpy: str | None = None
    onnxruntime: bool | None = None
    model: str | None = None
    playstyle: str | None = None
    playstyle_name: str | None = None
    profile_source: str | None = None
    guide: str | None = None
    checks: list[live.Check] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.missing

    def as_dict(self) -> dict:
        return {
            "schema": 1,
            "emulator": self.emulator,
            "serial": self.serial,
            "resolution": self.resolution,
            "dpi": self.dpi,
            "rotation": self.rotation,
            "adb": self.adb,
            "scrcpy": self.scrcpy,
            "onnxruntime": self.onnxruntime,
            "model": self.model,
            "playstyle": self.playstyle,
            "playstyle_name": self.playstyle_name,
            "guide": self.guide,
            "ready": self.ready,
            "missing": list(self.missing),
            "checks": [check.__dict__ for check in self.checks],
        }

    def lines(self, lang: str = "en") -> list[str]:
        def row(label: str, value) -> str:
            return "%-12s %s" % (label, value if value not in (None, "") else "—")

        if lang == "es":
            rows = [
                row("emulador", self.emulator),
                row("serial", self.serial),
                row("resolución", self.resolution),
                row("dpi", self.dpi),
                row("rotación", self.rotation),
                row("adb", self.adb),
                row("scrcpy", self.scrcpy),
                row("onnxruntime", "instalado" if self.onnxruntime
                    else "no instalado"),
                row("modelo", self.model or "no encontrado"),
                row("playstyle", self.playstyle_name or self.playstyle),
                row("perfil", self.profile_source or "sin perfil"),
            ]
            if self.guide:
                rows.append(row("guía", self.guide))
            if self.missing:
                names = {"profile": "perfil"}
                rows.append(row("missing", ", ".join(
                    names.get(name, name) for name in self.missing)))
            else:
                rows.append(row("estado", "LISTO para comprobar la partida"))
            return rows
        rows = [
            row("emulator", self.emulator),
            row("serial", self.serial),
            row("resolution", self.resolution),
            row("dpi", self.dpi),
            row("rotation", self.rotation),
            row("adb", self.adb),
            row("scrcpy", self.scrcpy),
            row("onnxruntime", "installed" if self.onnxruntime
                else "not installed"),
            row("model", self.model or "not found"),
            row("playstyle", self.playstyle_name or self.playstyle),
            row("profile", self.profile_source or "no profile"),
        ]
        if self.guide:
            rows.append(row("guide", self.guide))
        if self.missing:
            rows.append(row("missing", ", ".join(self.missing)))
        else:
            rows.append(row("state", "READY to check a match"))
        return rows


def resolution_guide(size, dpi=None, model: str | None = None) -> str | None:
    """In-app resolution hint for the emulator, read from the real device.

    The layout is fitted to the pixels `wm size` returns; when that size is
    outside the checked table or the device is a portrait phone panel, the
    user gets the exact profile to set in MuMu instead of hunting a mismatch.
    """
    if not size:
        return None
    width, height = int(size[0]), int(size[1])
    problem = profiles.resolution_problem(width, height)
    if problem is None and width >= height:
        return None
    target = "1280x720 (DPI 240) or 1920x1080"
    return ("device reads %dx%d%s%s: set MuMu to %s in its display settings; "
            "VANTA reads wm size and fits the HUD to that frame, a 720p "
            "profile is the lightest and steadiest" % (
                width, height, " / DPI %d" % dpi if dpi else "",
                (" (%s)" % model) if model else "", target))


def inspect(tools: live.Tools | None = None, playstyle: str | None = None,
            model: str | None = None, classes=None,
            playstyle_dir: str | None = None,
            serial: str | None = None) -> DoctorReport:
    """Build the report without opening any window or capture source."""
    tools = tools or live.find_tools(fresh=True)
    if serial:
        tools = replace(tools, serial=serial)
        try:
            chosen = profiles.load_profile(serial)
        except (OSError, ValueError):
            chosen = None
        # The serial and its adb are one saved choice, and a serial with no
        # saved profile must not inherit another device's geometry: reporting
        # a phone with MuMu's 1920x1080 profile would be a false READY.
        adb = (chosen.adb if chosen is not None and os.path.isfile(chosen.adb)
               else tools.adb)
        tools = replace(tools, profile=chosen, adb=adb,
                        how=(chosen.source if chosen is not None else "missing"))
    profile = tools.profile
    adb = live.Adb(tools.adb, tools.serial) if tools.adb else None
    state = None
    size = dpi = rotation = device_model = None
    if adb is not None and tools.serial:
        state = adb.state()
        if state != "device":
            adb.connect()
            state = adb.state()
        if state == "device":
            size = adb.size()
            dpi = adb.density()
            rotation = adb.rotation()
            device_model = adb.model()
    source = profile.source if profile is not None else None
    if profile is None and tools.how in ("mumu", "bluestacks", "ldplayer"):
        source = tools.how
    if source is None and tools.serial:
        try:
            matched = emulators.profile_for_serial(tools.serial,
                                                   emulators.load_profiles())
        except emulators.EmulatorConfigError:
            matched = None
        if matched is not None:
            source = matched.key
        else:
            # An online serial with no emulator profile is still a device:
            # say Android over ADB (or USB), never "sin detectar". A running
            # emulator process is the only evidence a shared port cannot give.
            loopback = tools.serial.rsplit(":", 1)[0].strip("[]") in (
                "127.0.0.1", "localhost", "::1")
            source = (_running_source() if loopback else None) or (
                "usb" if setup._is_usb(tools.serial) else "generic")
    if source is None and device_model:
        try:
            matched = emulators.profile_for_model(device_model,
                                                   emulators.load_profiles())
        except emulators.EmulatorConfigError:
            matched = None
        if matched is not None:
            source = matched.key

    live_size = size
    if size is None and profile is not None:
        size = (profile.width, profile.height)
        dpi = profile.dpi
        rotation = profile.rotation
    playstyle_path, playstyle_name, playstyle_error, playstyle_brawlers = _playstyle(
        playstyle, playstyle_dir)
    model_path, explicit = live.resolve_model(model)
    model_check = live.model_check(model_path, explicit, classes=classes)
    check_list: list[live.Check] = []
    check_list.append(live.Check(
        "adb", "ok" if tools.adb else "fail",
        tools.adb or "not found (set VANTA_ADB or install MuMu)",
        "" if tools.adb else
        "install Android platform-tools with: winget install --id Google.PlatformTools -e",
        detail_es=tools.adb or "no encontrado (define VANTA_ADB o instala MuMu)",
        hint_es="" if tools.adb else
        "instala Android platform-tools con: winget install --id Google.PlatformTools -e"))
    if tools.adb:
        check_list.append(live.Check(
            "device", "ok" if state == "device" else "fail",
            ("%s · %s" % (state or "unknown", tools.serial or "auto")),
            "" if state == "device" else
            "start the emulator or connect the phone, then run vanta setup",
            detail_es="%s · %s" % (state or "desconocido",
                                   tools.serial or "automático"),
            hint_es="" if state == "device" else
            "inicia el emulador o conecta el teléfono y ejecuta vanta setup"))
    else:
        check_list.append(live.Check(
            "device", "fail", "no adb, so no device",
            "fix the adb line first",
            detail_es="sin adb no hay dispositivo",
            hint_es="arregla primero la línea de adb"))
    # One verdict, the same one `vanta.live --check` uses: an implausible
    # size is a failure, a stale calibration is moved to the live size, and a
    # size read from the saved profile is never presented as the live one.
    screen = live.screen_check(tools, live_size, dpi=dpi, rotation=rotation)
    saved_geometry = live_size is None and size is not None
    if saved_geometry:
        problem = profiles.resolution_problem(size[0], size[1])
        screen = live.Check(
            "screen", "fail" if problem else "warn",
            "%dx%d (saved profile, not read live)%s" % (
                size[0], size[1], "; " + problem if problem else ""),
            ("fix the saved profile: %s" % problem if problem else
             "start the device and run vanta doctor again"),
            detail_es="%dx%d (perfil guardado, sin lectura viva)%s" % (
                size[0], size[1], "; " + problem if problem else ""),
            hint_es=("corrige el perfil guardado: %s" % problem if problem
                     else "inicia el dispositivo y ejecuta vanta doctor otra vez"))
    check_list.append(screen)
    if adb is not None and tools.serial and state == "device":
        pid = adb.game_pid()
        check_list.append(live.Check(
            "game", "ok" if pid else "fail",
            "pid %d" % pid if pid else "%s is not running" % live.PACKAGE,
            "" if pid else "open Brawl Stars on the emulator (%s)" % live.PACKAGE,
            detail_es=("pid %d" % pid if pid else
                       "%s no está en ejecución" % live.PACKAGE),
            hint_es="" if pid else
            "abre Brawl Stars en el emulador (%s)" % live.PACKAGE))
    else:
        check_list.append(live.Check(
            "game", "fail", "no online device",
            "fix the device line first",
            detail_es="sin dispositivo en línea",
            hint_es="arregla primero la línea del dispositivo"))
    if playstyle_error:
        check_list.append(live.Check(
            "playstyle", "fail", playstyle_error,
            "pass --playstyle PATH or set VANTA_PLAYSTYLE_DIR",
            detail_es=playstyle_error,
            hint_es="pasa --playstyle PATH o define VANTA_PLAYSTYLE_DIR"))
    else:
        check_list.append(live.Check(
            "playstyle", "ok", playstyle_name or playstyle_path, "",
            detail_es=playstyle_name or playstyle_path))
    roster = roster_check(playstyle_brawlers)
    if roster is not None:
        check_list.append(roster)
    check_list.append(live.scrcpy_check(tools))
    check_list.append(live.runtime_check())
    check_list.append(model_check)
    check_list.append(live.profile_check(tools, live_size))
    check_list.append(live.hud_layout_check())
    missing = [check.name for check in check_list if check.state == "fail"]
    if "profile" not in missing and profile is None:
        missing.append("profile")
    model_present = bool(model_path and os.path.isfile(model_path))
    return DoctorReport(
        emulator=_emulator_label(source, device_model, tools.serial),
        serial=tools.serial,
        resolution=(("%dx%d (perfil)" % size) if saved_geometry else
                    ("%dx%d" % size) if size else None),
        # Offline, there is no live DPI or rotation: the saved ones are in the
        # screen check detail, not in the header as if they had been read.
        dpi=None if saved_geometry else dpi,
        rotation=None if saved_geometry else rotation,
        adb=tools.adb,
        scrcpy=tools.scrcpy,
        onnxruntime=(next((check.state == "ok" for check in check_list
                           if check.name == "onnxruntime"), False)),
        model=model_path if model_present else None,
        playstyle=playstyle_path,
        playstyle_name=playstyle_name,
        profile_source=(profile.source if profile is not None else None),
        guide=resolution_guide(size, dpi, device_model),
        checks=check_list,
        missing=missing,
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta doctor",
        description="Report the emulator, geometry and live prerequisites. "
                    "Opens no window and starts no emulator.")
    parser.add_argument("--playstyle", default=None,
                        help="playstyle path, filename or id")
    parser.add_argument("--playstyle-dir", default=os.environ.get("VANTA_PLAYSTYLE_DIR"))
    parser.add_argument("--model", default=None)
    parser.add_argument("--model-classes", default=None)
    parser.add_argument("--serial", default=None,
                        help="report this saved serial instead of the newest profile")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--lang", choices=("es", "en"), default="en")
    args = parser.parse_args(argv)
    try:
        # A redirected report is still UTF-8: Windows' cp1252 turns every
        # middle dot and accent into a replacement character.
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    classes = ([part.strip() for part in args.model_classes.split(",")
                if part.strip()] if args.model_classes else None)
    report = inspect(playstyle=args.playstyle, model=args.model,
                     classes=classes, playstyle_dir=args.playstyle_dir,
                     serial=args.serial)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(format.banner("doctor"))
        for line in report.lines(args.lang):
            print(line)
        for check in report.checks:
            if check.state != "ok":
                value = live.report.check_detail(check, args.lang)
                hint = (check.hint_es if args.lang == "es" and check.hint_es
                        else check.hint)
                print("\n%s %s: %s" % (
                    "FALTA" if check.state == "fail" else "AVISO",
                    live.report.check_name(check, args.lang), value))
                if hint:
                    print("  -> " + hint)
        if report.ready:
            print("\nLISTO para comprobar la partida" if args.lang == "es"
                  else "\nREADY to check a match")
        elif args.lang == "es":
            names = {"profile": "perfil"}
            print("\nNO LISTO: falta %s" % ", ".join(
                names.get(name, name) for name in report.missing))
        else:
            print("\nNOT READY: missing %s" % ", ".join(report.missing))
    return EXIT_READY if report.ready else EXIT_MISSING


if __name__ == "__main__":
    sys.exit(main())


def _ok(value):
    """engine_status() stores (ok, key, args) tuples."""
    return bool(value and value[0])


def doctor_rows(*, installed: str = "", latest: str = "", update_error: str = "",
                engine: dict | None = None, last_error: str = "") -> list[dict]:
    """Build the five lines the Check my setup screen shows.

    The caller passes values it already has. This function does not read the
    network, start the emulator, load settings or write a file.
    """
    engine = engine or {}
    capture = _ok(engine.get("capture"))
    device = _ok(engine.get("device"))
    installed = str(installed or __version__)
    latest = str(latest or "")

    if latest and latest != installed:
        release = "New release %s is ready." % latest
    elif latest:
        release = "%s is the newest release." % installed
    elif update_error:
        release = "Could not check for a release."
    else:
        release = "No release check yet."

    if capture and device:
        connected = "Game window and device are connected."
    elif capture:
        connected = "Game window is connected. Device is not."
    elif device:
        connected = "Device is connected. Game window is not."
    else:
        connected = "Game window is not connected."

    missing = []
    if not capture:
        missing.append("Start the emulator and open Brawl Stars.")
    if not device:
        missing.append("Connect ADB to the emulator.")
    if not missing:
        missing.append("Nothing. The app has the frame it needs.")
    if update_error:
        missing.append("Release check: %s" % update_error)
    error = str(last_error or update_error or "").strip()

    return [
        {"label": "Installed version", "value": installed, "ok": True},
        {"label": "New release", "value": release,
         "ok": bool(latest and latest == installed)},
        {"label": "Account and browser", "value": connected,
         "ok": capture and device},
        {"label": "Missing data", "value": " ".join(missing),
         "ok": not missing or missing == ["Nothing. The app has the frame it needs."]},
        {"label": "Last error", "value": error or "None.",
         "ok": not error},
    ]


def doctor_headline(rows) -> str:
    """One plain sentence above the five saved facts.

    A newer release is useful news, not a reason the game cannot start, so
    it does not count as a blocked check. Every other false row does.
    """
    blocked = [row for row in rows or []
               if not row.get("ok") and row.get("label") != "New release"]
    if not rows:
        return "Action needed: no setup facts were read."
    if not blocked:
        words = {5: "five", 6: "six"}.get(len(rows), str(len(rows)))
        return "Setup ready. The %s checks have what they need." % words
    if len(blocked) == 1:
        return "Action needed: 1 check. Read the red line below."
    return "Action needed: %d checks. Read the red lines below." % len(blocked)


def _goal_line(snapshot) -> str:
    """The goal row's words: the streak, an off goal, or an unread one."""
    if not snapshot or not snapshot.get("known"):
        return "not read yet"
    goal = int(snapshot.get("goal") or 0)
    if goal == 0:
        return "goal off"
    days = int(snapshot.get("days") or 0)
    return "%d %s at goal %d" % (days, "day" if days == 1 else "days", goal)


def rows_for_app(app) -> list[dict]:
    """Read the live app's saved state; never call the network."""
    state = getattr(getattr(app, "updates", None), "state", None)
    from .resources import engine_status
    last = ""
    handoff = getattr(app, "_last_handoff", None)
    if handoff is not None and getattr(handoff, "error", ""):
        last = str(handoff.error)
    rows = doctor_rows(
        installed=getattr(app, "version", __version__),
        latest=str(getattr(state, "latest", "") or ""),
        update_error=str(getattr(state, "error", "") or ""),
        engine=engine_status(),
        last_error=last,
    )
    pages = getattr(app, "pages", None)
    page = pages.get("home") if isinstance(pages, dict) else None
    goal = getattr(page, "goal", None)
    snapshot = goal.snapshot() if hasattr(goal, "snapshot") else None
    rows.append({"label": "Goal streak", "value": _goal_line(snapshot),
                 "ok": True})
    return rows


def doctor_text(rows) -> str:
    """Plain text for the copy button and for a terminal check."""
    return "\n".join("%s: %s" % (row["label"], row["value"]) for row in rows)
