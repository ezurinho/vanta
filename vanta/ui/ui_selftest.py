"""The UI's own smoke test: build every page, run a session, write a report.

This is not a test module: it builds the real shell, runs a real session and
checks what a person would see, so it is what runs when nobody can open a
window. Each section adds its own lines and makes its own claims, and a
failed claim names what was expected; the report is the file a failed build
prints, and it counts the claims it made, so deleting one is visible.
"""
from __future__ import annotations

import time

from ..core.brawlers import ROSTER
from ..core.modes import DEFAULT_MODE, MODES
from ..core.resources import engine_status
from .ui_tokens import HALO_R, NAV, bar_boxes


class Report:
    """The selftest's lines, its claims and its verdict."""

    def __init__(self):
        self.lines = []
        self.ok = True
        self.checks = 0

    def add(self, text):
        self.lines.append(text)

    def check(self, holds, fail):
        self.checks += 1
        if not holds:
            self.ok = False
            self.lines.append(fail)

    def text(self):
        return "\n".join(self.lines)


def run(App, out_path: str = "ui-selftest.txt") -> int:
    """Build every page headlessly, run a session, write the result."""
    report = Report()
    try:
        app = _build(App, report)
        _picks(app, report)
        _queue(app, report)
        _palette(app, report)
        _session(app, report)
        _pitch(app, report)
        _view(app, report)
        _stop(app, report)
        _data(app, report)
        _debug(app, report)
        _idle(app, report)
        app.destroy()
    except Exception as exc:  # noqa: BLE001 - selftest reports everything
        report.ok = False
        report.add("EXCEPTION: %r" % (exc,))
    report.add("checks: %d" % report.checks)
    report.add("OK" if report.ok else "FAILED")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(report.text() + "\n")
    return 0 if report.ok else 1


def _build(App, report: Report):
    """The window, its pages and its nav, with the machine's pin cleared."""
    # The selftest checks the English shell by name, whatever the saved
    # preference is on the machine running it.
    app = App(DEFAULT_MODE, persist=False, hidden=True, language="en")
    # No mapped window here, but the selftest must still exercise the live
    # dashboard cards. This override is local to the smoke test.
    app._visible = lambda: True
    # The selftest is a smoke test of the shell, not of this machine's
    # saved pin: a user who pinned a brawler must not fail the build.
    app.autopick = True
    app.pinned = ""
    app.settings["pinned"] = ""
    app._refresh_pick()
    app.update_idletasks()
    app.update()
    report.add("requested: %s" % app.geometry().split("+")[0])
    report.add("pages: %d  (%s)" % (len(app.pages), ", ".join(app.pages)))
    report.add("nav items: %d" % len(app.nav))
    # Every nav entry must have a page and nothing else: a page the menu
    # cannot reach is not part of the app.
    report.check(len(app.pages) == len(NAV) and len(app.nav) == len(NAV),
                 "FAIL: a page or a nav item is missing")
    return app


def _picks(app, report: Report):
    """The brawler grid, the mode's best fit and the pin's round trip."""
    app.show_page("brawlers")
    app.update()
    page = app.pages["brawlers"]
    _match, _score, best = app.picker.best("brawl_ball")
    report.add("brawler cards: %d  pick: %s %d%% match  why: %s"
               % (len(page.cards), app.pick.name, app.pick.match, app.pick.why))
    report.check(len(page.cards) == len(ROSTER) and app.pick.id == best.id,
                 "FAIL: the brawler grid or the auto pick is not ready")
    # The roster photo of every card: the packaged app used to ship a build
    # whose cards had initials and no images, and the shell is English now,
    # so the smoke test paints the photos in English by name. The faces
    # arrive in batches on timers; a single update can return between the
    # last two batches, so pump until the card list is complete.
    deadline = time.monotonic() + 5.0
    while (any(not card._photo_loaded for card in page.cards)
           and time.monotonic() < deadline):
        app.update()
        time.sleep(0.004)
    photos = sum(1 for card in page.cards if card._photo_loaded)
    report.add("brawler photos: %d of %d" % (photos, len(page.cards)))
    report.check(photos == len(page.cards),
                 "FAIL: a brawler card is missing its photo")
    app.set_pinned("bull")
    app.update()
    report.add("pinned: %s  session card: %s"
               % (app.pick.name, app.session_card.brawler.cget("text")))
    report.check(app.pick.pinned and app.pick.id == "bull"
                 and app.session_card.brawler.cget("text") == "Bull",
                 "FAIL: pinning did not reach the pick or the session card")
    app.set_pinned("bull")
    app.update()
    report.check(not app.pick.pinned and app.pick.id == best.id,
                 "FAIL: unpinning did not return to the mode's best fit")
    app.show_page("dashboard")
    app.update()


def _queue(app, report: Report):
    """The queue page: the header's title and one row per mode."""
    app.show_page("queue")
    app.update()
    report.add("queue title: %s  rows: %d"
               % (app.title_lbl.cget("text"), len(app.pages["queue"].rows)))
    report.check(app.title_lbl.cget("text") == "queue"
                 and len(app.pages["queue"].rows) == len(MODES),
                 "FAIL: the queue page did not open with one row per mode")
    app.show_page("dashboard")
    app.update()


def _palette(app, report: Report):
    """The command palette must filter, run a command and close."""
    app.palette.open()
    app.update()
    app.palette.entry.insert(0, "gem grab")
    app.palette._refresh()
    app.palette._run_selected()
    app.update()
    report.add("palette mode: %s" % app.mode_id)
    report.check(app.mode_id == "gem_grab" and not app.palette_open,
                 "FAIL: the command palette did not select Gem Grab and close")
    app.set_mode("brawl_ball")
    app.update()


def _session(app, report: Report):
    """A real session: frames, the picked brawler, pause and resume."""
    app.start()
    # Wait for a frame with a clock, not only for the frame counter: the
    # first sandbox frame can land before the clock is set, and stopping on
    # it left Debug with a dash where the last frame should be.
    for _ in range(150):
        app.update()
        time.sleep(0.02)
        if (app.stat_cards[1].value.cget("text") != "0"
                and app.snaps and app.snaps[-1].get("clock")):
            break
    frames = app.stat_cards[1].value.cget("text")
    report.add("frames after start: %s" % frames)
    report.add("session state: %s" % app.session_card.state.cget("text"))
    report.add("top status: %s" % app.status_pill.text)
    report.add("situation: objective %s  health %s"
               % (app.situation_card.big.cget("text"),
                  app.situation_card.meters["health"]._text))
    report.check(frames != "0"
                 and app.session_card.state.cget("text") == "running",
                 "FAIL: the session did not start")
    report.add("session brawler: %s" % app.runner.brawler)
    report.check(app.runner.brawler == app.pick.id,
                 "FAIL: the session did not start with the picked brawler")
    report.check(app.snaps and app.snaps[-1].get("brawler") == app.pick.id,
                 "FAIL: the frame does not carry the picked brawler")
    report.check(app.status_pill.text == "running",
                 "FAIL: the status pill still says idle")
    report.check(app.situation_card.radar.state.get("player") is not None,
                 "FAIL: the radar has no player")

    app.toggle_pause()
    app.update()
    report.add("pause state: %s  top status: %s"
               % (app.session_card.state.cget("text"), app.status_pill.text))
    report.check(app.paused and app._pause_event.is_set()
                 and app.session_card.state.cget("text") == "paused"
                 and app.status_pill.text == "paused",
                 "FAIL: pause did not hold the session")
    app.toggle_pause()
    app.update()
    report.add("resume state: %s  top status: %s"
               % (app.session_card.state.cget("text"), app.status_pill.text))
    report.check(not app.paused and not app._pause_event.is_set()
                 and app.session_card.state.cget("text") == "running",
                 "FAIL: resume did not restart the session")


def _pitch(app, report: Report):
    """The field: one bar per known enemy, above its halo, and the marks."""
    # The canvas must show one bar per enemy whose health is known, each bar
    # on its own enemy, with a track and a gap above the sprite halo.
    pitch = app.pitch
    live = app.view.get("enemies") or []
    want = [m for m in live if m[2] is not None]
    live_bars = pitch.find_withtag("enemy_hp")
    report.add("live health bars: %d of %d" % (len(live_bars), len(want)))
    report.check(len(live_bars) == len(want),
                 "FAIL: live health bars do not match the enemies")
    problems = []
    s, ox, oy = pitch._scale()
    for item, (ex, ey, hp) in zip(live_bars, want, strict=False):
        x1, y1, x2, y2 = pitch.coords(item)
        _track, fill = bar_boxes(ox + ex * s, oy + ey * s, s, hp)
        if (abs(x1 - fill[0]) > 0.01 or abs(y1 - fill[1]) > 0.01
                or abs(x2 - fill[2]) > 0.01 or abs(y2 - fill[3]) > 0.01):
            problems.append("FAIL: a live health bar is not on its enemy")
        if y2 > oy + ey * s - HALO_R:
            problems.append("FAIL: a live health bar sits inside the halo")
    report.check(not problems, "\n".join(problems))

    s, ox, oy = pitch._scale()
    known = [(400.0, 300.0, 1.0), (700.0, 350.0, 0.5)]
    pitch.set_view({"enemies": known + [(900.0, 500.0, None)]}, [], 0.0)
    pitch.update_idletasks()
    bars = pitch.find_withtag("enemy_hp")
    tracks = pitch.find_withtag("enemy_hp_track")
    report.add("drawn health bars: %d of 2" % len(bars))
    report.add("health tracks: %d of 2" % len(tracks))
    report.check(len(bars) == 2 and len(tracks) == 2,
                 "FAIL: an unknown health must not draw a bar")
    problems = []
    for item, (ex, ey, hp) in zip(bars, known, strict=False):
        x1, y1, x2, y2 = pitch.coords(item)  # exact, bbox rounds out
        cx, cy = ox + ex * s, oy + ey * s
        track, fill = bar_boxes(cx, cy, s, hp)
        if (abs(x1 - fill[0]) > 0.01 or abs(x2 - fill[2]) > 0.01
                or abs(y1 - fill[1]) > 0.01 or abs(y2 - fill[3]) > 0.01):
            problems.append("FAIL: a health bar is not on its enemy")
        if abs((x2 - x1) - (track[2] - track[0]) * hp) > 0.01:
            problems.append("FAIL: the fill is not the health fraction")
        if (x2 - x1) < 8.0 or (y2 - y1) < 3.0:
            problems.append("FAIL: a health bar is too small to read")
        if y2 > cy - HALO_R:
            problems.append("FAIL: a health bar sits inside the halo")
    report.check(not problems, "\n".join(problems))

    pitch.set_view({"player": (450.0, 400.0), "teammates": [(520.0, 380.0)],
                    "aim": (600.0, 400.0)}, [], 0.0)
    pitch.update_idletasks()
    mates = len(pitch.find_withtag("mate"))
    aims = len(pitch.find_withtag("aim"))
    report.add("teammate marks: %d  aim marks: %d" % (mates, aims))
    report.check(mates == 2 and aims >= 2,
                 "FAIL: the ally or the aim point is not drawn")

    try:
        pitch.set_view({"enemies": [(500.0, 400.0)]}, [], 0.0)
        pitch.update_idletasks()
        two = len(pitch.find_withtag("enemy_hp"))
        report.add("two-field mark: %d bars" % two)
        report.check(not two, "FAIL: a position-only mark drew a bar")
    except Exception as exc:  # noqa: BLE001 - the selftest reports it
        report.check(False, "FAIL: a position-only mark crashed: %r" % (exc,))


def _view(app, report: Report):
    """The eased view: health follows the enemy, not its index in the row."""
    app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
    app._ease_view({"enemies": [(700.0, 350.0, 0.75), (400.0, 300.0, 0.25)]})
    held = [m[2] for m in app.view["enemies"]]
    report.add("health after reorder: %s" % held)
    report.check(held == [0.25, 0.75],
                 "FAIL: health followed the index, not the enemy")

    app.view = {}
    app._ease_view({"player": (450.0, 400.0), "hp": 0.5, "stale": ["hp"]})
    report.add("held reading reaches the view: %s" % (app.view.get("stale"),))
    report.check(app.view.get("stale") == ["hp"],
                 "FAIL: the view dropped the held readings")
    app._ease_view({"player": (460.0, 400.0), "hp": 0.4, "stale": []})
    report.check(app.view.get("stale") == [],
                 "FAIL: a fresh frame did not clear the held readings")

    app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
    app._ease_view({"enemies": [(404.0, 300.0, 0.25)]})
    rest = app.view["enemies"]
    report.add("one enemy leaves: %d at x=%.1f"
               % (len(rest), rest[0][0] if rest else -1.0))
    report.check(len(rest) == 1 and rest[0][2] == 0.25 and rest[0][0] <= 402.0,
                 "FAIL: a count change teleported the survivors")


def _stop(app, report: Report):
    """Stopping a session returns the whole shell to idle."""
    app.stop()
    # Stopping is a transition with a 50 ms poll, not one repaint: the
    # smoke test waits for the state it promises instead of reading the
    # first Stopping frame and calling the app broken.
    deadline = time.monotonic() + 3.0
    while (app.session_card.state.cget("text") == app.t("state.stopping")
           and time.monotonic() < deadline):
        app.update()
        time.sleep(0.005)
    app.update()
    report.add("stop state: %s  top status: %s"
               % (app.session_card.state.cget("text"), app.status_pill.text))
    report.check(app.session_card.state.cget("text") == "ready"
                 and app.status_pill.text == "idle",
                 "FAIL: stopping did not return the app to idle")


def _data(app, report: Report):
    """The pages that read the disk must build with the real folders."""
    for page in ("playstyles", "history", "profile", "settings", "logs"):
        app.show_page(page)
        app.update()
        # Playstyles and History read their folders in a page worker now.
        # Wait for the page to settle before leaving it, or hiding it would
        # cancel the answer the probe is about to read.
        if page in ("playstyles", "history"):
            # History reads a folder of thousands of logs on its first
            # run: about 16 s here, off the Tk thread. 30 s is a timeout,
            # not a wait; a quick folder returns at once.
            deadline = time.monotonic() + 30.0
            jobs = app.pages[page].jobs
            while jobs.busy and time.monotonic() < deadline:
                app.update()
                time.sleep(0.005)
            report.check(not jobs.busy,
                         "FAIL: the %s page worker did not settle" % page)
    report.add("playstyle rows: %d" % len(app.pages["playstyles"].rows))
    report.add("history rows: %d" % len(app.pages["history"].rows))
    report.add("profile sessions: %s"
               % app.pages["profile"].cards["sessions"].value.cget("text"))
    report.add("engine: %s" % {k: v[1] for k, v in engine_status().items()})
    report.check(bool(app.pages["playstyles"].rows),
                 "FAIL: no playstyle was listed")
    report.check(bool(app.pages["history"].rows),
                 "FAIL: no history row was listed")
    report.check(bool(app.pages["logs"].text.get("1.0", "end").strip()),
                 "FAIL: the session wrote nothing to the log page")


def _debug(app, report: Report):
    """The Debug page: its own rows, the last frame and a copied report."""
    app.show_page("debug")
    app.update()
    page = app.pages["debug"]
    # The engine probe is a subprocess, like Settings': wait for the lane
    # instead of reading the dash it has not painted.
    deadline = time.monotonic() + 30.0
    while page.jobs.busy and time.monotonic() < deadline:
        app.update()
        time.sleep(0.005)
    app.update()
    rows = (len(page.runtime_rows) + len(page.files_rows)
            + len(page.engine_rows) + len(page.field_rows))
    report.add("debug rows: %d  engine: %s  clock: %s"
               % (rows, page.engine.state,
                  page.field_rows["clock"].reading.cget("text")))
    report.check(bool(page.files_rows["logs"].reading.cget("text"))
                 and not page.jobs.busy,
                 "FAIL: the Debug page did not fill its rows")
    report.check(page.engine.state in ("ready", "failed"),
                 "FAIL: the engine card never left asking")
    # The sandbox frame has no match clock, so the clock row is a dash by
    # design. The stage row proves the last frame reached the page.
    report.check(page.field_rows["stage"].reading.cget("text") != "\u2014",
                 "FAIL: the Debug page lost the session's last frame")
    page.copy_report()
    copied = app.clipboard_get()
    report.add("debug report: %d lines  banner: %s"
               % (len(copied.splitlines()), copied.splitlines()[0]))
    report.check(copied.startswith("VANTA ")
                 and app.t("debug.runtime") in copied,
                 "FAIL: Copy did not write the Debug report")
    app.show_page("home")
    app.update()


def _idle(app, report: Report):
    """With no session the shell must stop redrawing its field."""
    before = app.draws
    end = time.time() + 0.4
    while time.time() < end:
        app.update()
        time.sleep(0.01)
    report.add("draws idle: %d (before: %d)" % (app.draws, before))
    report.check(app.draws == before, "FAIL: still redrawing with no session")
