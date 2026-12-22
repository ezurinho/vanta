"""The session worker: one playstyle, one sandbox match, one summary.

It has no Tk dependency on purpose, so the engine can be tested and reused
without a display. Every message carries its session number; the app uses that
to discard frames from a session it has already replaced.
"""
from __future__ import annotations

import math
import queue
import threading
import time

from .logger import FRAMES_PER_LINE, MatchLogger
from .modes import get
from .resources import logs_dir
from .session import build
from .sim import MODE_SECONDS


def enemy_marks(world) -> list:
    """One (x, y, health) record per enemy.

    Position and health travel together so an index shift (the detector
    reorders enemies between frames) can never hand one bar to another.
    """
    health = list(world.enemy_hp)
    if len(health) < len(world.enemies):
        health += [None] * (len(world.enemies) - len(health))
    return [(e.center[0], e.center[1], hp)
            for e, hp in zip(world.enemies, health, strict=True)]


def held_fields(bot) -> list:
    """The HUD readings the last frame served from a hold, for the field to dim."""
    return list(getattr(getattr(bot, "last_hud", None), "stale", ()) or ())


def _decision_target(api, best) -> dict | None:
    """The chosen target with its distance in ground tiles, or None."""
    if not isinstance(best, dict):
        return None
    row = {"tiles": None, "hp": best.get("hp"),
           "in_range": bool(best.get("in_range")),
           "threat": bool(best.get("threat"))}
    try:
        world = api.world
        origin = world.player_pos
        tile_px = world.tile_px
        if origin is not None and tile_px:
            x = float(best["x"]) * world.width
            y = float(best["y"]) * world.height
            row["tiles"] = round(math.hypot(x - origin[0], y - origin[1])
                                 / tile_px, 2)
    except (AttributeError, KeyError, TypeError, ValueError):
        # The view is normalised to the frame: a snapshot with no world to
        # measure against still carries the target, just without a distance.
        row["tiles"] = None
    return row


def decision_snapshot(bot) -> dict:
    """The engine's last combat answer: target, super gate and the sky.

    The Debug page reads this to answer "why did it not fire?" without
    recomputing anything: the view is the one the playstyle saw on that
    frame. A frame that carried no decision reports `None`, never a zero
    the page would print as a real reading.
    """
    api = getattr(bot, "api", None)
    view = getattr(api, "last_view", None)
    view = view if isinstance(view, dict) else None
    actions = getattr(bot, "actions", None)
    actions = actions if isinstance(actions, dict) else {}

    def count(key):
        try:
            return len(actions.get(key) or ())
        except TypeError:
            return 0

    if view is None:
        return {"target": None, "super": None, "shots": None,
                "reloading": None}
    sup = view.get("super")
    if isinstance(sup, dict):
        chance = sup.get("chance")
        sup_row = {
            "fire": bool(sup.get("fire")),
            "chance": (float(chance)
                       if isinstance(chance, (int, float))
                       and not isinstance(chance, bool) else None),
            "reason": str(sup.get("reason") or ""),
        }
    else:
        sup_row = None
    return {
        "target": _decision_target(api, view.get("best")),
        "super": sup_row,
        "shots": count("predicted_shots"),
        "reloading": count("reloading_enemies"),
    }


class Runner(threading.Thread):
    def __init__(self, mode_id: str, playstyle_file: str, out: queue.Queue,
                 stop: threading.Event, *, record: bool = True, session: int = 0,
                 brawler: str = "bull", pause: threading.Event | None = None,
                 aggression: float = 1.0, volley: float | None = None,
                 map_id: str | None = None):
        super().__init__(daemon=True)
        self.mode_id = mode_id
        self.playstyle_file = playstyle_file
        self.out = out
        self.stop = stop
        self.pause = pause or threading.Event()
        self.record = record
        self.session = session
        self.brawler = brawler
        self.aggression = aggression
        self.volley = volley
        self.map_id = map_id
        self.start_time = time.perf_counter()
        self.last_progress = time.monotonic()

    def _emit(self, kind, **payload):
        """Every message carries its session: a restart must not paint old frames."""
        payload["type"] = kind
        payload["session"] = self.session
        self.out.put(payload)

    def _summary(self, **overrides):
        """One terminal shape for a failed build and a finished match.

        Keeping every field here means the app never has to guess whether a
        key is absent because the engine failed or because it never started.
        """
        summary = {
            "frames": 0, "actions": 0, "errors": 0, "hud_errors": 0,
            "last_hud_error": None, "goals": 0, "uptime": 0.0,
            "active": 0.0, "avg_fps": 0.0, "mode": self.mode_id,
            "map": "", "map_id": "",
            "brawler": self.brawler, "ended": False, "finished": False,
            "won": False, "result": "open",
            "aggression": round(self.aggression, 3), "kills": 0,
            "deaths": 0, "damage": 0.0, "failed": False, "error": None,
        }
        summary.update(overrides)
        # One truth for the terminal record: a session that broke is open and
        # never won, even if the detector had already decided before the
        # failure. Enforcing it here means no consumer has to un-decide a
        # match the engine could not finish reporting.
        if summary["failed"]:
            summary["ended"] = False
            summary["finished"] = False
            summary["won"] = False
            summary["result"] = "open"
        return summary

    def run(self):
        mode = get(self.mode_id)
        try:
            song, detector, bot = build(self.mode_id, self.playstyle_file,
                                        brawler=self.brawler,
                                        map_id=self.map_id,
                                        options={"aggression": self.aggression,
                                                 "volley_prior": self.volley},
                                        use_saved=True)
        except Exception as exc:  # a broken playstyle must not kill the app
            error = str(exc) or type(exc).__name__
            self._emit("log", level="err", key="log.run_playstyle",
                       fmt={"error": error})
            # A summary, even an empty one, lets the app apply the same
            # bounded retry policy as an error during a running frame.
            self._emit("stopped", summary=self._summary(failed=True, error=error))
            return

        log = None
        if self.record:
            try:
                prefix = time.strftime("match_%Y%m%d_%H%M%S")
                log = MatchLogger(logs_dir(), self.mode_id, prefix=prefix)
                self._emit("log", level="dim", key="log.run_recording",
                           fmt={"path": log.path})
            except OSError as exc:
                self._emit("log", level="err", key="log.run_logfile",
                               fmt={"error": str(exc)})

        self.last_progress = time.monotonic()
        self._emit("log", level="ok", key="log.run_started",
                   fmt={"mode": mode.name, "song": song.name})
        if abs(self.aggression - 1.0) > 1e-6:
            self._emit("log", level="dim", key="log.run_coach_risk",
                       fmt={"ratio": self.aggression,
                            "brawler": self.brawler})

        summary = None
        try:
            summary = self._loop(bot, detector, log)
        finally:
            if log is not None:
                log.close(summary)

    def _loop(self, bot, detector, log):
        frame = 0
        last_actions = 0
        last_supers = 0
        last_report = time.perf_counter()
        match_len = MODE_SECONDS.get(self.mode_id, 150.0)
        active = 0.0
        hud_error = None
        last_playstyle_error = None
        failed = None
        while not self.stop.is_set():
            # Paused means the world is frozen: no step, no detector clock, no
            # wasted taps. The HUD clock comes from the detector, so the match
            # clock holds too. Stop still works while paused.
            if self.pause.is_set():
                time.sleep(0.05)
                continue
            started = time.perf_counter()
            try:
                movement = bot.step()
                attacked = bot.stats.actions > last_actions
                last_actions = bot.stats.actions
                super_used = bot.stats.supers > last_supers
                last_supers = bot.stats.supers
                detector.advance(movement, attacked, super_used, bot.last_aim)
                if bot.stats.hud_errors and bot.stats.last_hud_error != hud_error:
                    hud_error = bot.stats.last_hud_error
                    self._emit("log", level="err", key="log.run_hud",
                               fmt={"error": hud_error})
                last_playstyle_error = self._report_playstyle_error(
                    bot, last_playstyle_error)
                self.last_progress = time.monotonic()
                frame += 1
                if log is not None and frame % FRAMES_PER_LINE == 0:
                    try:
                        log.frame(bot.api.world, movement, bot.mode)
                    except OSError as exc:
                        # A full or disconnected disk must not end the match.
                        self._emit("log", level="err", key="log.run_logfile",
                               fmt={"error": str(exc)})
                        log = None

                now = time.perf_counter()
                if now - last_report >= 1 / 30.0:
                    elapsed = now - self.start_time
                    self._emit("frame", **self._snapshot(bot, detector, movement,
                                                         elapsed, frame, match_len,
                                                         self.mode_id))
                    last_report = now

                budget = 1 / 60.0 - (time.perf_counter() - started)
                if budget > 0:
                    time.sleep(budget)
                active += time.perf_counter() - started
            except Exception as exc:
                # Without this the thread died silently and the UI kept saying
                # "running" with no frames and no result to learn from.
                failed = str(exc) or type(exc).__name__
                self._emit("log", level="err", key="log.run_engine_stopped",
                           fmt={"error": failed})
                break
            if getattr(detector, "finished", False):
                break

        uptime = max(1e-6, time.perf_counter() - self.start_time)
        ended = bool(getattr(detector, "finished", False))
        result = getattr(detector, "result", None)
        if result not in ("win", "loss", "open"):
            result = ("win" if ended and getattr(detector, "won", False)
                      else ("loss" if ended else "open"))
        won = result == "win"
        finished = result in ("win", "loss")
        summary = self._summary(
            frames=bot.stats.frames,
            actions=bot.stats.actions,
            errors=bot.stats.exceptions,
            hud_errors=bot.stats.hud_errors,
            last_hud_error=bot.stats.last_hud_error,
            goals=detector.goals,
            uptime=uptime,
            active=active,
            avg_fps=bot.stats.frames / max(1e-6, active),
            ended=ended,
            finished=finished,
            won=won,
            result=result,
            kills=int(getattr(detector, "kills", 0)),
            deaths=int(getattr(detector, "deaths", 0)),
            damage=round(float(getattr(detector, "damage_taken", 0.0)), 2),
            volley=(None if getattr(bot, "volley_interval", None) is None
                    else round(float(bot.volley_interval), 3)),
            failed=bool(failed),
            error=failed,
        )
        # Read back the normalised record: a failed loop is never "match over".
        self._emit("log", level="dim",
                   key=("log.run_over" if summary["ended"]
                        else "log.run_stopped"),
                   fmt={"frames": bot.stats.frames,
                        "actions": bot.stats.actions})
        self._emit("stopped", summary=summary)
        return summary

    def _report_playstyle_error(self, bot, previous):
        """Emit a playstyle failure once, not on every 30 fps report."""
        if not bot.stats.exceptions:
            return previous
        message = str(bot.stats.last_error or "unknown")
        if message != previous:
            self._emit("log", level="err", key="log.run_playstyle_error",
                       fmt={"error": message})
        return message

    @staticmethod
    def _snapshot(bot, detector, movement, elapsed, frame, match_len,
                  mode_id=None):
        """One frame message: the numbers the window draws and the card reads."""
        world = bot.api.world
        player = world.player_pos
        objective = bot.api.objective_point
        distance = None
        if player and objective:
            distance = world.to_tiles(math.hypot(objective[0] - player[0],
                                                 objective[1] - player[1]))
        nearest = None
        if player:
            for enemy in world.enemies:
                gap = world.to_tiles(math.hypot(enemy.center[0] - player[0],
                                                enemy.center[1] - player[1]))
                nearest = gap if nearest is None else min(nearest, gap)
        threat = max(0.0, min(1.0, 1.0 - (nearest or 0.0) / 9.0)) if nearest is not None else 0.0
        hp = world.player_hp
        ammo = world.ammo
        pressure = round((1.0 - (hp if hp is not None else 1.0)) * 2.0 + threat, 1)
        return {
            "fps": frame / max(1e-6, elapsed),
            "brawler": bot.actions.get("brawler"),
            "frames": bot.stats.frames,
            "actions": bot.stats.actions,
            "errors": bot.stats.exceptions,
            "hud_errors": bot.stats.hud_errors,
            "uptime": elapsed,
            "stage": bot.stage.stage.value,
            # The mode this frame was played in: the app's own pick can
            # move after the session, and the card must not follow it.
            "mode": mode_id,
            "map": getattr(world, "map_name", ""),
            "map_id": getattr(world, "map_id", ""),
            "player": player,
            "enemies": enemy_marks(world),
            "teammates": [m.center for m in world.teammates],
            "aim": bot.last_aim,
            "ball": world.ball,
            "gems": [g.center for g in world.gems],
            "safes": [s.center for s in world.safes],
            "zone": world.zones[0].center if world.zones else None,
            "objective": objective,
            "urgency": bot.api.objective_urgency,
            "distance": distance,
            "threat": threat,
            "pressure": pressure,
            "range": world.tile_px * 8.0,
            "move": movement,
            "goals": detector.goals,
            "gem_count": len(detector.gems),
            "hp": hp,
            "ammo": ammo,
            "super": world.super_charge,
            # A number the HUD served from its own hold is not a fresh read:
            # the field draws it as held instead of as the truth.
            "stale": held_fields(bot),
            "clock": bot.api.time_left,
            "match_len": match_len,
            # The combat answer the playstyle saw this frame: the Debug page
            # shows it so a hold reads as a reason, not as a missing shot.
            "decision": decision_snapshot(bot),
        }
