"""One owner for the farm flow: lobby, pick, match, result, recovery.

The old cycle mixed menu transitions with the match feed and could send a
second tap before the first one had a frame to answer.  This module keeps one
state, one pending action and one confirmation rule:

* every action is sent only after a captured frame was read;
* after an action, no other action is sent until a new frame confirms the
  expected screen, or the confirmation timeout expires;
* an unknown screen gets time, then one BACK, then one exit-to-lobby attempt,
  then the cycle stops for the supervisor to restart it.

Combat is not owned here.  The live loop still runs the brain during MATCH;
this module only sends the anti-idle nudge and the menu actions.
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from .farmplan import normalise_matches, normalise_streak, normalise_target, normalise_wins
from .farmstats import FarmSession
from .fullauto import (
    CycleState,
    MenuActions,
    Screen,
    ScreenObservation,
    ScreenVision,
)
from .menuflow import mode_guard
from .ocr import NumberOCR
from .pickbutton import annotate_pick, find_pick_button
from .purchaseguard import read_text
from .resources import farm_root
from .streaks import brawler_totals, current_win_streak
from .trophystop import net_trophies, normalise_stop


def is_select_center(point) -> bool:
    """The measured SELECT sits at the left edge of the brawler card."""
    if point is None:
        return False
    try:
        x, y = float(point[0]), float(point[1])
    except (TypeError, ValueError, IndexError):
        return False
    return 0.04 <= x <= 0.45 and 0.80 <= y <= 0.97


def looks_like_idle_dialog(frame) -> bool:
    """A dark modal with a bright RELOAD label, even over a result panel."""
    if frame is None or not hasattr(frame, "shape"):
        return False
    try:
        import cv2
        import numpy as np
    except ImportError:
        return False
    data = np.asarray(frame)
    if data.ndim != 3 or data.shape[0] < 200 or data.shape[1] < 320:
        return False
    height, width = data.shape[:2]
    gray = cv2.cvtColor(data, cv2.COLOR_BGR2GRAY)
    centre = gray[int(height * 0.30):int(height * 0.72),
                  int(width * 0.30):int(width * 0.70)]
    if centre.size == 0:
        return False
    dark = float((centre < 95).mean())
    label = gray[int(height * 0.58):int(height * 0.65),
                 int(width * 0.22):int(width * 0.38)]
    bright = float((label > 150).mean()) if label.size else 0.0
    return dark >= 0.75 and bright >= 0.02


def is_select_point(frame, point) -> bool:
    """True when the measured button is the yellow SELECT, not TRY/UNLOCK."""
    if frame is None or point is None:
        return False
    try:
        height, width = frame.shape[:2]
        x = int(float(point[0]) * width)
        y = int(float(point[1]) * height)
        patch = frame[max(0, y - 8):y + 8, max(0, x - 24):x + 24]
        if patch.size == 0:
            return False
        blue = patch[:, :, 0].astype(int)
        green = patch[:, :, 1].astype(int)
        red = patch[:, :, 2].astype(int)
        yellow = ((red > 120) & (green > 90) & (blue < 90)
                  & (red > blue + 50)).mean()
        return bool(yellow >= 0.15)
    except Exception:
        return False


REWARD_BANNER_WHITE = 0.034


def _reward_banner_share(frame) -> float:
    """White banner text in the top band: the reward overlays' tell.

    Measured on the real 720p captures: DAILY WINS 0.056, COINS 0.035, the
    lobby 0.028, a live match 0.033, a result panel 0.001.  Above 0.034 it
    also lets a reward entry with no seen result panel; 0.034 sits between
    COINS (0.035) and the live-match HUD (0.033), a two-point margin that the
    measured captures support.
    """
    try:
        import numpy as np

        image = np.asarray(frame)
        if image.ndim < 2 or image.shape[0] < 40:
            return 0.0
        height = image.shape[0]
        band = image[int(0.02 * height):int(0.24 * height)].astype("int16")
        if band.ndim < 3 or band.shape[2] < 3:
            return 0.0
        spread = band.max(axis=2) - band.min(axis=2)
        white = ((band[:, :, 0] > 185) & (band[:, :, 1] > 185)
                 & (band[:, :, 2] > 185) & (spread < 40))
        return float(white.mean())
    except Exception:
        return 0.0


def _play_yellow_share(frame) -> float:
    """Yellow share of the PLAY rectangle, from the frame alone.

    `ScreenVision` stops early on an unknown frame, so its `play_yellow`
    signal is absent exactly when an ad or a sheet covers the lobby.  The
    button is still on screen; measuring it here gives the lobby proof the
    menu cycle needs.
    """
    if frame is None:
        return 0.0
    array = getattr(frame, "_numpy", None)
    if array is None:
        array = frame
    try:
        height, width = array.shape[:2]
        roi = array[int(height * 0.86):int(height * 0.97),
                    int(width * 0.80):int(width * 0.97)]
        blue = roi[:, :, 0].astype("int16")
        green = roi[:, :, 1].astype("int16")
        red = roi[:, :, 2].astype("int16")
        yellow = ((red > 150) & (green > 120) & (blue < 110)
                  & (red - blue > 60))
        return float(yellow.mean())
    except Exception:
        return 0.0


class FarmPhase(str, Enum):
    IDLE = "idle"
    LOBBY = "lobby"
    PICK = "pick"
    MATCH = "match"
    RESULT = "result"
    REWARD = "reward"
    RECOVER = "recover"
    ERROR = "error"


PHASE_STATE = {
    FarmPhase.IDLE: CycleState.IDLE,
    FarmPhase.LOBBY: CycleState.LOBBY,
    FarmPhase.PICK: CycleState.BRAWLER_SELECT,
    FarmPhase.MATCH: CycleState.IN_MATCH,
    FarmPhase.RESULT: CycleState.RESULT,
    FarmPhase.REWARD: CycleState.RESULT,
    FarmPhase.RECOVER: CycleState.STUCK,
    FarmPhase.ERROR: CycleState.ERROR,
}


@dataclass
class FarmPolicy:
    """Timeouts and the anti-idle period, in seconds."""

    # A queue that aborts and returns to the lobby is normal; the old 30 s
    # watchdog failed the session right after `matchmaking -> lobby`
    # (10:48 and 10:52 runs).  The lobby keeps pressing PLAY within this
    # window.
    lobby_timeout: float = 90.0
    pick_timeout: float = 45.0
    pick_step_timeout: float = 8.0
    # Two short restarts are enough to prove the pick will not confirm.  The
    # old budget of four turned one stuck draft into a minute of taps.
    pick_restarts_max: int = 2
    match_timeout: float = 900.0
    result_timeout: float = 45.0
    recover_timeout: float = 60.0
    unknown_grace: float = 4.0
    # One doubtful label must not spend the recovery budget.  The grace alone
    # was not enough: a single slow frame could set the clock and a later
    # frame spend the BACK.  Three consecutive UNKNOWN reads are the proof.
    unknown_confirm_frames: int = 3
    # A respawn hides the player bar for several seconds.  The stage machine
    # drops to LOBBY after 30 frames; hold the match for this long before a
    # lobby label is accepted as the end of the match.
    match_blind_grace: float = 20.0
    confirm_timeout: float = 20.0
    nudge_interval: float = 12.0
    # Idle Disconnect is an inactivity timer.  Keep a joystick touch in the
    # match at least every two seconds, and an attack every three seconds.
    joystick_interval: float = 2.0
    attack_interval: float = 3.0
    # Result panel: EXIT (continue) first, then BACK, then the panel centre
    # and Android Back.  All four actions share two-second settle windows.
    result_primary_delay: float = 2.0
    # The victory animation swallowed PROCEED at 0 and 3.55 s.  Press the
    # same button once a second through the intro (stages 2..7), then try
    # the arrow, the centre, Android BACK twice, and at last a real
    # force-stop and relaunch.
    result_back_after: float = 7.5
    result_center_after: float = 9.0
    result_back2_after: float = 11.0
    result_double_back_after: float = 13.0
    result_stuck_after: float = 15.0
    # A result panel can fade its title before the first stable frame.  Poll
    # this many captured frames for the missing outcome; a known outcome acts
    # immediately, and an unread one still leaves after the poll.
    result_probe_frames: int = 12
    # A full-screen reward overlay (COINS x200, DAILY WINS, a star drop, a
    # trophy or level page) is not a result panel: it has no outcome rows and
    # no PLAY AGAIN.  The cycle names it from the match phase instead of
    # waiting for a lobby that the overlay covers, and closes it with a
    # bounded BACK / centre / continue sequence.
    reward_grace: float = 6.0
    reward_center_after: float = 2.5
    reward_continue_after: float = 5.0
    reward_back_after: float = 7.5
    reward_center2_after: float = 10.0
    reward_timeout: float = 16.0
    max_recoveries: int = 80
    # Each stall has its own exit and its own retry budget.  A branch that
    # runs out stops the run with its case, so a stuck screen cannot keep
    # the bot tapping for hours and cannot pass as a normal session.
    loading_timeout: float = 45.0
    # A connecting or reconnecting screen is not a hung load: the game is
    # retrying the network and needs time.  Wait longer before a restart.
    connecting_timeout: float = 90.0
    max_loading_restarts: int = 1
    max_lobby_retries: int = 2
    max_match_exits: int = 2
    max_panel_exits: int = 3
    max_disconnect_dismissals: int = 3
    # One dialog after a restart used to stop the whole session.  A network
    # drop or a stuck modal is common in the emulator; reconnect and go back
    # to the lobby instead, up to this many restarts.
    max_disconnect_restarts: int = 3
    # A connection lost / login failed / session conflict dialog has a wide
    # Try again or Reload button at the bottom centre.  Retry it with a
    # growing wait before restarting the app, and allow a few restarts: a
    # Wi-Fi drop can last minutes and a restart only shows the dialog again.
    max_connection_dismissals: int = 8
    max_connection_restarts: int = 3
    connection_backoff: tuple = (2.0, 4.0, 8.0, 12.0, 15.0)
    # A force-stop and relaunch of Brawl Stars takes longer than the old
    # 30 s wait; the app was still loading when the guard stopped the run.
    relaunch_timeout: float = 90.0
    # A real match moves cups by a few points, not by hundreds.  A sudden
    # jump means the frame was a menu or a reward page, not the lobby.
    # A new season or account can move the trophy total by thousands.  The
    # two-pass crop agreement is the guard here; the jump limit only rejects
    # an impossible OCR value, not a real recalibration.
    cups_jump_limit: int = 5000
    # A finished farm plan is not a failure: the supervisor stops the run
    # instead of retrying it forever.
    retry_failures: bool = True


@dataclass
class MatchRecord:
    started: str
    brawler: str
    mode: str
    result: str = "unknown"
    panel: bool = False
    trophies_before: int | None = None
    trophies_after: int | None = None
    trophy_delta: int | None = None
    failure_state: str = ""
    reason: str = ""
    ended: str = ""
    seconds: float = 0.0
    bad_frames: int = 0
    started_at: float = 0.0
    # Combat and mastery are read from the game's own result panel and pick
    # screen.  `None` is an unread value, never a made-up zero.
    kills: int | None = None
    deaths: int | None = None
    damage: float | None = None
    mastery_before: int | None = None
    mastery_after: int | None = None
    # Combat counters the engine keeps per match.  `None` is "not read",
    # never a made-up zero: a missing counter is visible in the row.
    avoidable_deaths: int | None = None
    dodges_good: int | None = None
    dodges_total: int | None = None
    supers_fired: int | None = None
    actions_sent: int | None = None
    moves_sent: int | None = None
    attacks_sent: int | None = None
    # The result panel's exit: which step closed it and after how many
    # seconds of the panel.  `None` means the panel was never closed by a
    # named step (a timeout or a restart took it).
    exit_action: str | None = None
    exit_seconds: float | None = None
    # Attacks split: the anti-idle's taps and the playstyle's own.  A
    # missing value is unread, never a made-up zero.
    idle_attacks: int | None = None
    play_attacks: int | None = None

    def row(self) -> list[str]:
        kd = "n/d"
        if self.kills is not None and self.deaths is not None:
            kd = ("%.2f" % (self.kills / self.deaths) if self.deaths
                  else "%d" % self.kills)
        return [
            self.started[:10], self.started[11:19], self.mode, self.brawler,
            self.result,
            "n/d" if self.kills is None else str(self.kills),
            "n/d" if self.deaths is None else str(self.deaths),
            kd,
            "n/d" if self.damage is None else "%.0f" % self.damage,
            "n/d", "n/d",
            "n/d" if self.trophies_before is None else str(self.trophies_before),
            "n/d" if self.trophies_after is None else str(self.trophies_after),
            "n/d" if self.trophy_delta is None else "%+d" % self.trophy_delta,
            "%.0f" % self.seconds,
            "si" if self.panel else "no",
            "farm-cycle",
            "logs/farm-live.out",
            "n/d" if self.mastery_before is None else str(self.mastery_before),
            "n/d" if self.mastery_after is None else str(self.mastery_after),
            "n/d" if self.avoidable_deaths is None else str(self.avoidable_deaths),
            "n/d" if self.dodges_good is None else str(self.dodges_good),
            "n/d" if self.dodges_total is None else str(self.dodges_total),
            "n/d" if self.supers_fired is None else str(self.supers_fired),
            "n/d" if self.actions_sent is None else str(self.actions_sent),
            "n/d" if self.moves_sent is None else str(self.moves_sent),
            "n/d" if self.attacks_sent is None else str(self.attacks_sent),
            self.exit_action or "n/d",
            "n/d" if self.exit_seconds is None else "%.1f" % self.exit_seconds,
            "n/d" if self.play_attacks is None else str(self.play_attacks),
            "n/d" if self.idle_attacks is None else str(self.idle_attacks),
        ]


class MatchLedger:
    """Append one honest row per match and keep the failure counts."""

    HEADER = [
        "fecha", "hora", "modo", "brawler", "resultado", "kills", "deaths",
        "kd", "danio", "taps", "taps_aceptados", "copas_antes",
        "copas_despues", "copas_netas", "duracion", "panel",
        "fuente_stats", "log", "maestria_antes", "maestria_despues",
        "muertes_evitables", "esquivas_buenas", "esquivas_total",
        "supers", "acciones", "movimientos", "ataques",
        "salida_panel", "salida_segundos", "ataques_play", "ataques_idle",
    ]

    def __init__(self, root: str, csv_path: str | None = None,
                 jsonl_path: str | None = None, md_path: str | None = None,
                 counters=None):
        self.root = root
        self.csv_path = csv_path or os.path.join(root, "logs", "session-report.csv")
        self.jsonl_path = jsonl_path or os.path.join(root, "logs", "farm-matches.jsonl")
        self.md_path = md_path or os.path.join(root, "logs", "session-report.md")
        self.pending_path = os.path.join(root, "logs", "farm-pending.json")
        self.rows: list[MatchRecord] = []
        self.current: MatchRecord | None = None
        self.pending: MatchRecord | None = None
        self._started_at: float | None = None
        self._md_ready = False
        # A per-match provider of the counters the cycle cannot read alone:
        # actions and supers come from the live device; dodges and avoidable
        # deaths must be supplied by the route that owns the DodgeReport.
        self.counters = counters
        self._load_existing()
        self._load_pending()

    def _load_existing(self) -> None:
        """A daemon restart starts a new ledger; keep the earlier totals."""
        if not os.path.exists(self.jsonl_path):
            return
        try:
            with open(self.jsonl_path, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    # A kill can leave one half-written line. Skip that line
                    # alone: aborting the file here hid every later match and
                    # made the next session count earlier rows as its own.
                    try:
                        data = json.loads(line)
                        self.rows.append(MatchRecord(**data))
                    except (ValueError, TypeError):
                        continue
        except OSError:
            pass

    def _load_pending(self) -> None:
        """A match that started or reached the panel must survive a restart."""
        if not os.path.exists(self.pending_path):
            return
        try:
            with open(self.pending_path, encoding="utf-8") as handle:
                data = json.load(handle)
            self.pending = MatchRecord(**data)
        except (OSError, ValueError, TypeError):
            self.pending = None

    def _save_pending(self) -> None:
        if self.current is None:
            return
        try:
            os.makedirs(os.path.dirname(self.pending_path), exist_ok=True)
            with open(self.pending_path, "w", encoding="utf-8") as handle:
                json.dump(self.current.__dict__, handle, ensure_ascii=False)
        except OSError:
            pass

    def _clear_pending(self) -> None:
        self.pending = None
        try:
            if os.path.exists(self.pending_path):
                os.remove(self.pending_path)
        except OSError:
            pass

    def adopt_pending(self) -> MatchRecord | None:
        """Take ownership of a match left open by the previous process."""
        if self.pending is None or self.current is not None:
            return self.current
        self.current = self.pending
        self._started_at = self.pending.started_at or None
        return self.current

    def start(self, brawler: str, mode: str, now: float,
              trophies_before: int | None = None) -> MatchRecord:
        self.current = MatchRecord(
            started=datetime.now().isoformat(" ", "seconds"),
            brawler=brawler or "n/d", mode=mode or "auto",
            trophies_before=trophies_before, started_at=now)
        self._started_at = now
        self._save_pending()
        return self.current

    def panel(self, observation: ScreenObservation,
              trophies_after: int | None = None) -> MatchRecord | None:
        if self.current is None:
            return None
        outcome = str(observation.signals.get("outcome") or "unknown")
        self.current.result = (outcome if outcome in ("victory", "defeat",
                                                       "draw") else "unknown")
        self.current.panel = self.current.result != "unknown"
        if self.current.trophies_before is not None and trophies_after is not None:
            self.current.trophies_after = trophies_after
            self.current.trophy_delta = trophies_after - self.current.trophies_before
        self._save_pending()
        return self.current

    def finish(self, now: float, reason: str = "", failure_state: str = "",
               panel: bool = False, trophies_after: int | None = None,
               clear_cups: bool = False) -> MatchRecord | None:
        record = self.current
        if record is None:
            return None
        if record.ended:
            return record
        record.ended = datetime.now().isoformat(" ", "seconds")
        started = record.started_at or self._started_at or now
        record.seconds = max(0.0, now - started)
        record.reason = reason
        record.failure_state = failure_state if not panel else ""
        self._fill_counters(record)
        if panel:
            record.panel = True
        else:
            record.panel = False
            if record.result not in ("victory", "defeat", "draw"):
                record.result = "unknown"
        if record.trophies_before is not None and trophies_after is not None:
            record.trophies_after = trophies_after
            record.trophy_delta = trophies_after - record.trophies_before
        elif panel and clear_cups:
            # The panel's +N is not a lobby reading.  Two disagreeing lobby
            # reads must leave both cups empty, not keep the panel guess.
            record.trophies_after = None
            record.trophy_delta = None
        self.rows.append(record)
        self.current = None
        self._write(record)
        self._clear_pending()
        return record

    def _fill_counters(self, record: MatchRecord) -> None:
        """Ask the provider for the fields this cycle cannot see itself."""
        if self.counters is None:
            return
        try:
            data = self.counters() or {}
        except Exception:
            return
        for key in ("avoidable_deaths", "dodges_good", "dodges_total",
                    "supers_fired", "actions_sent", "moves_sent",
                    "attacks_sent", "idle_attacks", "play_attacks"):
            value = data.get(key)
            if getattr(record, key) is None and value is not None:
                try:
                    setattr(record, key, int(value))
                except (TypeError, ValueError):
                    continue

    def _write(self, record: MatchRecord) -> None:
        try:
            os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
            fresh = not os.path.exists(self.csv_path) or os.path.getsize(self.csv_path) == 0
            with open(self.csv_path, "a", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                if fresh:
                    writer.writerow(self.HEADER)
                writer.writerow(record.row())
        except OSError:
            pass
        try:
            with open(self.jsonl_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record.__dict__, ensure_ascii=False) + "\n")
        except OSError:
            pass
        self._write_markdown(record)

    def _write_markdown(self, record: MatchRecord) -> None:
        try:
            marker = "## Automatic farm (new cycle)"
            text = ""
            if os.path.exists(self.md_path):
                with open(self.md_path, encoding="utf-8") as handle:
                    text = handle.read()
            with open(self.md_path, "a", encoding="utf-8") as handle:
                if marker not in text:
                    handle.write("\n\n%s\n\n" % marker)
                    handle.write("| Hora | Modo | Brawler | Resultado | Panel | Copas | Fallo |\n")
                    handle.write("| --- | --- | --- | --- | --- | --- | --- |\n")
                cups = "n/d"
                if record.trophy_delta is not None:
                    cups = "%+d" % record.trophy_delta
                handle.write("| %s | %s | %s | %s | %s | %s | %s |\n" % (
                    record.started, record.mode, record.brawler, record.result,
                    "si" if record.panel else "no", cups,
                    record.failure_state or "-"))
        except OSError:
            pass

    def summary(self) -> dict:
        total = len(self.rows)
        panels = sum(1 for row in self.rows if row.panel)
        failures: dict[str, int] = {}
        for row in self.rows:
            if row.failure_state:
                failures[row.failure_state] = failures.get(row.failure_state, 0) + 1
        worst = max(failures, key=failures.get) if failures else "none"
        return {
            "matches": total,
            "panels": panels,
            "panel_loss_pct": round(100.0 * (total - panels) / total, 1) if total else 0.0,
            "worst_state": worst,
            "failures": failures,
            "panel_read_pct": round(100.0 * panels / total, 1) if total else 0.0,
            "ocr_matches": sum(1 for row in self.rows
                               if row.trophies_before is not None
                               and row.trophies_after is not None),
        }


class FarmCycle:
    """Strict menu cycle.  The live loop calls `observe()` once per frame."""

    def __init__(self, actions: MenuActions, brawlers=("bull",),
                 policy: FarmPolicy | None = None,
                 vision: ScreenVision | None = None,
                 clock=time.monotonic, log=None, on_brawler=None,
                 ledger: MatchLedger | None = None, root: str | None = None,
                 mode: str = "auto", pick_point: tuple[float, float] | None = None,
                 on_pick_point=None, pick_capture_dir: str | None = None,
                 capture_frame=None, cup_watcher: bool = False,
                 combat_source=None, rematch: bool = False,
                 chores: bool = False, targets=None, streaks=None,
                 wins=None, matches=None, trophy_stop=0,
                 data_root: str | None = None):
        names = tuple(str(name).strip().lower() for name in brawlers
                      if str(name).strip())
        if not names:
            raise ValueError("at least one brawler is required")
        self.actions = actions
        self.brawlers = names
        # Farm plan targets: {"bull": 500}. A brawler whose known grid
        # trophies reached its target is skipped at the next pick.
        self.targets = {}
        for name, value in (targets or {}).items():
            clean = str(name).strip().lower()
            target = normalise_target(value)
            if clean and target and clean in names:
                self.targets[clean] = target
        # Matches targets: {"bull": 25}. A brawler that played that many
        # decided matches is skipped at the next pick.
        self.matches = {}
        for name, value in (matches or {}).items():
            clean = str(name).strip().lower()
            target = normalise_matches(value)
            if clean and target and clean in names:
                self.matches[clean] = target
                self.targets.pop(clean, None)
        # Wins targets: {"bull": 10}. A brawler with that many wins is
        # skipped at the next pick.
        self.wins = {}
        for name, value in (wins or {}).items():
            clean = str(name).strip().lower()
            target = normalise_wins(value)
            if clean and target and clean in names:
                self.wins[clean] = target
                self.targets.pop(clean, None)
                self.matches.pop(clean, None)
        # Win-streak targets: {"bull": 3}. A brawler whose current win
        # streak reached its target is skipped at the next pick. A streak
        # target wins over wins, matches and trophy targets for the same
        # brawler.
        self.streaks = {}
        for name, value in (streaks or {}).items():
            clean = str(name).strip().lower()
            target = normalise_streak(value)
            if clean and target and clean in names:
                self.streaks[clean] = target
                self.targets.pop(clean, None)
                self.wins.pop(clean, None)
                self.matches.pop(clean, None)
        # False leaves the result through PROCEED + a lobby PLAY (the default).
        # True taps PLAY AGAIN once after the result and owns the match that
        # starts straight from the panel.
        self.rematch = bool(rematch)
        # Full-auto chore plan: on an OFFER/shop page it taps the claim
        # button once per cycle before leaving, instead of only pressing
        # BACK.  Off by default so every existing caller keeps its route.
        if chores:
            from .fullauto_plan import FullAutoPlan
            self.chores = FullAutoPlan(brawler=names[0], mode=mode or "auto",
                                       max_chores=1, max_unknown=0)
        else:
            self.chores = None
        self.policy = policy or FarmPolicy()
        self.vision = vision or ScreenVision()
        self.clock = clock
        self.log = log
        self.on_brawler = on_brawler
        self.mode = mode or "auto"
        self.root = root or os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        # The ledger, the stats file and the OCR crops are data the owner
        # keeps between runs. A frozen exe unpacks its files into a temp
        # folder, so its data goes to the app data folder instead.
        self.data_root = data_root or (root if root else farm_root())
        self.ledger = ledger or MatchLedger(self.data_root)
        # Trophy stop: 0 is off; 10, 20, 30 or 50 end the sitting after
        # losing that many trophies since this cycle started.  Rows loaded
        # from an older run stay out of the sum.
        self.trophy_stop = normalise_stop(trophy_stop)
        self._ledger_start = len(self.ledger.rows)
        # The combat counters live on the input policy; the cycle snapshots
        # them at the match start and the ledger reads the deltas at the
        # result, so one row carries this match's actions and supers.
        self._counter_snap: dict | None = None
        self.combat_counts: dict = {}
        if getattr(self.ledger, "counters", None) is None:
            self.ledger.counters = self._match_counters
        self.ocr = NumberOCR(self.root,
                             folder=os.path.join(self.data_root, "captures",
                                                 "ocr"))
        # The overlay reads one file; this session owns its numbers.
        self.stats = FarmSession(self.data_root, self.ledger, self.clock())
        self.mastery: int | None = None
        self._mastery_at = -1e9
        self._mastery_failures = 0
        self._result_stats_read = False
        self._result_stats_at = -1e9
        self._result_stats_tries = 0
        # The collection grid's trophy counts, read once or twice per pick.
        self._grid_at = -1e9
        self._grid_tries = 0
        self._grid_failures = 0
        self._pick_named = False
        self._pick_name_at = -1e9
        self.pick_point = (pick_point
                           if is_select_center(pick_point) else None)
        self.on_pick_point = on_pick_point
        self.pick_capture_dir = (pick_capture_dir
                                 or os.path.join(self.data_root, "captures",
                                                 "pick"))
        self.capture_frame = capture_frame
        self.cup_watcher = bool(cup_watcher)
        # The dodge report lives on the bot, not on this cycle.  The live
        # route builds both side by side and passes the bot's capture method
        # and its brawler callback; both close over the bot, so the report is
        # reachable without a second wiring path.  `combat_source` is the
        # explicit door for a caller that has the report itself.
        self.combat_source = combat_source
        self._bot_hint = self._discover_bot(capture_frame, on_brawler)
        self._cup_watcher_pid: int | None = None
        self.pick_button = None
        # The first real lobby read sets this, not an older row: rows written
        # before this change hold the power-point counter, and one of those
        # would turn the new total into a fake session jump.
        self.lobby_cups: int | None = None
        # The result row waits for two lobby reads.  If the process stops in
        # between, `farm-pending.json` keeps the match and the next process
        # adopts it at the first lobby.
        self._result_reached = False
        self._cup_active = False
        self._cup_done = False
        self._cup_due: list[float] = []
        self._cup_samples: list[dict] = []
        self._cup_before: int | None = None
        resumed = self.ledger.adopt_pending()
        if resumed is not None:
            self._result_reached = bool(resumed.panel)
            if resumed.trophies_before is not None:
                self.lobby_cups = resumed.trophies_before
        self.stats.note_brawler(self.ledger.rows[-1].brawler
                                if self.ledger.rows else None)
        # Clear an older run's card before the overlay's first frame.
        self.stats.write(self.clock(), force=True)
        self.bad_frames = 0
        self.idle_disconnects = 0
        self.disconnects_total = 0
        self.disconnect_reloads = 0
        self.disconnect_restarts = 0
        self.disconnect_resolved = 0
        self.connection_reloads = 0
        self.connection_restarts = 0
        self._connection_next_at: float | None = None
        self._restart_wait: float | None = None
        self._last_frame = None
        self._last_ocr_at = -1e9
        self._result_delta: int | None = None
        self._unread_capture_at = -1e9
        self._unread_captures = 0
        self._unread_capture_limit = 120
        self._lobby_ok_at: float | None = None
        self._lobby_gate_at = 0.0
        self._loading_since: float | None = None
        self._connecting_since: float | None = None
        # One counter per recovery case; the policy sets the limit and the
        # summary prints what each branch tried.
        self.recovery_cases: dict[str, int] = {}
        self._pick_confirm_at: float | None = None
        self._pick_step = "header"
        self._pick_step_at = 0.0
        self._pick_backs = 0
        self._mode_label = ""
        self._mode_label_at = -1e9
        self._pick_give_up_at: float | None = None
        self._pick_lobby_since: float | None = None
        self.phase = FarmPhase.IDLE
        self.state = CycleState.IDLE
        self.last_screen = Screen.UNKNOWN
        self.last_observation: ScreenObservation | None = None
        self.entered_at = self.clock()
        self.recoveries = 0
        self.stop_reason: str | None = None
        self.events: list[dict] = []
        self._awaiting: dict | None = None
        self._unknown_since: float | None = None
        self._unknown_streak = 0
        self._dialog_tried = False
        self._match_blind_since: float | None = None
        self._phase_since = self.entered_at
        self._last_nudge = 0.0
        self._pick_index = 0
        self._pick_phase = "choose"
        self._pick_since: float | None = None
        self._result_sent = False
        self._result_started_at = 0.0
        self._result_stage = 0
        self._result_probe_frames = 0
        self._last_result_action: str | None = None
        self._result_exit: str | None = None
        self._result_exit_seconds: float | None = None
        self._last_result_elapsed: float | None = None
        self._result_stuck = False
        self._result_actions = 0
        self._last_joystick_at = 0.0
        self._last_attack_at = 0.0
        self._match_activity_since: float | None = None
        self.idle_touches = 0
        self.idle_attacks = 0
        self._match_started = False
        # True only after this farm pressed PLAY itself; an inherited MATCH
        # screen never sets it (live.py gates the prewarm on it).
        self._play_owned = False
        self._reward_stage = 0
        self._reward_started_at = 0.0
        self._reward_actions = 0
        self._reward_stuck = False
        self._reward_screen = None
        self._last_brawler: str | None = None
        self._failed_actions = 0
        self._back_attempts = 0
        self._recover_attempts = 0
        self._pick_try = 0
        self._pick_captures = 0
        self._pick_total = 0
        self._pick_capture_at = 0.0
        self._pick_points: list[tuple[float, float]] = []
        self._pick_countdown_saved = False
        self._pick_hit = False
        self._last_action: str | None = None
        self._last_action_ok: bool | None = None
        self._screen_stamp: float | None = None
        self._screen_stalls = 0
        # Every frame has a number and every node change keeps its pixels.
        # The line is the only way to rebuild a run that tapped the wrong
        # screen: timestamp, frame, node and the PNG it came from.
        self.frame_count = 0
        self._state_seq = 0

    @property
    def done(self) -> bool:
        return self.phase == FarmPhase.ERROR and self.stop_reason is not None

    def summary(self) -> dict:
        data = self.ledger.summary()
        data.update({
            "session": self.stats.snapshot(self.clock()),
            "state": self.state.value,
            "phase": self.phase.value,
            "flow": "rematch" if self.rematch else "next",
            "recoveries": self.recoveries,
            "recovery_cases": dict(self.recovery_cases),
            "bad_frames": self.bad_frames,
            "idle_disconnects": self.idle_disconnects,
            "disconnects_total": self.disconnects_total,
            "disconnect_reloads": self.disconnect_reloads,
            "disconnect_restarts": self.disconnect_restarts,
            "disconnect_resolved": self.disconnect_resolved,
            "connection_reloads": self.connection_reloads,
            "connection_restarts": self.connection_restarts,
            "lobby_cups": self.lobby_cups,
            "trophy_stop": self.trophy_stop,
            "streaks": dict(self.streaks),
            "wins": dict(self.wins),
            "matches": dict(self.matches),
            "trophy_net": net_trophies(self.ledger.rows, self._ledger_start),
            "brawler": self._last_brawler,
            "reason": self.stop_reason,
            "actions": sum(1 for event in self.events
                           if event.get("event") == "action"
                           and event.get("ok")),
            "pick_resolved": self._pick_hit,
            "pick_point": list(self.pick_point) if self.pick_point else None,
            "pick_captures": self._pick_total,
            "cup_samples": [dict(sample) for sample in self._cup_samples],
            "cup_pending": self._cup_active,
            "cup_done": self._cup_done,
            "result_exit": self._result_exit,
            "result_actions": self._result_actions,
            "idle_touches": self.idle_touches,
            "idle_attacks": self.idle_attacks,
        })
        return data

    # ---------------------------------------------------------- live readings
    def _stats_tick(self, now: float, *, force: bool = False) -> None:
        """Publish the overlay's numbers without making the farm wait for it."""
        self.stats.note_brawler(self._last_brawler)
        self.stats.note_status("stopped" if self.done else "playing")
        self.stats.write(now, force=force)

    def _read_mastery(self, now: float) -> None:
        """Read `157 / 1000` from the pick screen, once it is stable."""
        reader = getattr(self.ocr, "read_mastery", None)
        if reader is None or self._mastery_failures >= 3:
            return
        if now - self._mastery_at < 1.5:
            return
        self._mastery_at = now
        try:
            value = reader(self._last_frame)
        except Exception as error:
            self._mastery_failures += 1
            self._emit("mastery_error", error=str(error) or type(error).__name__)
            return
        if value is None:
            self._mastery_failures += 1
            return
        self._mastery_failures = 0
        self.mastery = int(value)
        # The brawler is announced by the pick card, not by the existing run:
        # a new pick starts a new mastery scale.
        self.stats.note_brawler(self._last_brawler)
        self.stats.note_mastery(self.mastery)
        current = self.ledger.current
        if current is not None and current.mastery_before is None:
            current.mastery_before = self.stats.mastery_start
        if current is not None:
            current.mastery_after = self.mastery
        self._emit("mastery", value=self.mastery,
                   start=self.stats.mastery_start)

    def _read_pick_brawler(self, now: float) -> None:
        """Name the brawler on its card, so its trophy count has an owner."""
        reader = getattr(self.ocr, "read_pick_brawler", None)
        if (reader is None or self._last_frame is None
                or self._pick_named or now - self._pick_name_at < 2.0):
            return
        self._pick_name_at = now
        try:
            name = reader(self._last_frame)
        except Exception as error:
            self._emit("pick_brawler_error",
                       error=str(error) or type(error).__name__)
            return
        if not name:
            return
        self._pick_named = True
        self._last_brawler = name
        self.stats.note_brawler(name)
        self._emit("pick_brawler", brawler=name)

    def _lobby_mode_label(self, now: float) -> str:
        """The lobby's mode label, read at most every 8 s.

        Ranked rejects a brawler below level 11; the mode card is the only
        proof of the mode before PLAY.  A failed OCR keeps the last label and
        must not stop a normal lobby.
        """
        if now - self._mode_label_at < 8.0:
            return self._mode_label
        self._mode_label_at = now
        if self._last_frame is None:
            return self._mode_label
        try:
            text = read_text(self._last_frame)
        except Exception:
            return self._mode_label
        if text and text.strip():
            self._mode_label = text
        return self._mode_label

    def _read_grid_trophies(self, now: float) -> None:
        """Read each visible brawler's trophy count from the collection grid.

        The grid prints every card's count, so the map covers brawlers the
        bot did not pick.  Each number is confirmed by a tight read of its
        own box; a brawler that the read does not confirm stays out of the
        map and the overlay keeps the mastery labels for it.  The read is
        capped at two per pick so a slow OCR cannot hold the pick clock.
        """
        reader = getattr(self.ocr, "read_brawler_grid", None)
        if (reader is None or self._last_frame is None
                or self._grid_tries >= 2 or self._grid_failures >= 3):
            return
        if now - self._grid_at < 4.0:
            return
        self._grid_at = now
        self._grid_tries += 1
        try:
            found = reader(self._last_frame)
        except Exception as error:
            self._grid_failures += 1
            self._emit("brawler_trophies_error",
                       error=str(error) or type(error).__name__)
            return
        if not found:
            self._grid_failures += 1
            return
        self._grid_failures = 0
        self.stats.note_grid_trophies(found)
        self._emit("brawler_trophies",
                   brawlers={name: int(value)
                             for name, value in found.items()})

    def _pick_name(self):
        """The next brawler in the list that is still under its target.

        A brawler with no known trophy count is not skipped: the grid read
        may not have run yet, and a guess must never end the plan. A streak
        target is checked first, then wins, matches and trophies: the
        brawler is skipped once its count reached the target.
        """
        count = len(self.brawlers)
        for step in range(count):
            index = (self._pick_index + step) % count
            name = self.brawlers[index]
            streak = self.streaks.get(name, 0)
            if streak > 0:
                if current_win_streak(self.ledger.rows, name) < streak:
                    return name
                continue
            wins = self.wins.get(name, 0)
            if wins > 0:
                if brawler_totals(self.ledger.rows, name)["wins"] < wins:
                    return name
                continue
            matches = self.matches.get(name, 0)
            if matches > 0:
                if brawler_totals(self.ledger.rows, name)["matches"] < matches:
                    return name
                continue
            target = self.targets.get(name, 0)
            if target <= 0:
                return name
            have = self.stats.grid_trophies.get(name)
            if have is None or have < target:
                return name
        return None

    def _plan_done(self, now: float) -> None:
        """Every brawler in the plan reached its target: stop without retry."""
        self.policy.retry_failures = False
        self._fail("plan done: every brawler reached its target", now,
                   "plan_done")

    def _check_trophy_stop(self, now: float) -> bool:
        """Stop the sitting when the known net trophies reached the stop."""
        if self.done or not self.trophy_stop:
            return False
        net = net_trophies(self.ledger.rows, self._ledger_start)
        if net is None or net > -self.trophy_stop:
            return False
        self.policy.retry_failures = False
        self._fail("trophy stop: lost %d trophies" % (-net), now,
                   "trophy_stop")
        return True

    def read_result_stats(self, frame, now: float | None = None) -> None:
        """Read kills, deaths and damage from the result panel.

        Only a frame in the result phase may start this OCR.  The live loop
        calls the method after every capture, so without the phase guard a
        menu or HUD frame could spend three OCR passes and fill the combat
        fields from a false positive.  A failure stays `None` and never stops
        the next match.
        """
        if self._result_stats_read or self._result_stats_tries >= 3:
            return
        if (self.phase != FarmPhase.RESULT
                and self.last_screen != Screen.RESULT):
            return
        if self.ledger.current is None or frame is None:
            return
        reader = getattr(self.ocr, "read_result_stats", None)
        if reader is None or not hasattr(frame, "shape"):
            return
        now = self.clock() if now is None else float(now)
        if now - self._result_stats_at < 0.5:
            return
        self._result_stats_at = now
        self._result_stats_tries += 1
        try:
            reading = reader(frame)
            if reading is None:
                return
            kills, deaths, damage = reading
            kills, deaths = int(kills), int(deaths)
            damage = float(damage)
            if kills < 0 or deaths < 0 or damage < 0:
                raise ValueError("negative combat value")
            record = self.ledger.current
            if record is None:
                return
            self._result_stats_read = True
            record.kills = kills
            record.deaths = deaths
            record.damage = damage
            if record.mastery_before is None:
                record.mastery_before = self.stats.mastery_start
            record.mastery_after = self.mastery
            self.stats.write(now, force=True)
            self._emit("result_stats", kills=record.kills,
                       deaths=record.deaths, damage=round(record.damage))
        except Exception as error:
            self._emit("result_stats_error",
                       error=str(error) or type(error).__name__)

    @property
    def pending_action(self) -> str | None:
        """The one action waiting for a frame, or None."""
        return None if self._awaiting is None else self._awaiting["name"]

    @property
    def last_action(self) -> str | None:
        return self._last_action

    def step(self, frame, bars=None, now: float | None = None,
             stage: str | None = None, live: bool = False) -> dict:
        """One menu step: read one frame, decide, and send at most one tap.

        The caller owns capture and confirmation.  This method writes one
        `step` line with a wall-clock timestamp, so a stopped chain names the
        screen, the phase, the action and the action still pending.  `live`
        is the live proof from this frame (player bar, attack ring, enemy).
        """
        before = len(self.events)
        self.observe(frame, bars=bars, now=now, stage=stage, live=live)
        action = None
        ok = None
        for event in self.events[before:]:
            if event.get("event") == "action":
                action = event.get("action")
                ok = event.get("ok")
        report = {
            "at": round(time.time(), 4),
            "phase": self.phase.value,
            "screen": self.last_screen.value,
            "action": action,
            "ok": ok,
            "pending": self.pending_action,
            "state": self.state.value,
            "bad_frames": self.bad_frames,
        }
        self._emit("step", **report)
        return report

    def confirm(self, frame, bars=None, now: float | None = None) -> bool | None:
        """Settle the pending action with one new frame; never start another.

        True means the expected screen arrived, False means its timeout did,
        and None means the action is still waiting.  The handler is not run,
        so one call can never send a second tap.
        """
        if self._awaiting is None:
            return None
        now = self.clock() if now is None else float(now)
        if frame is None:
            return None
        self._last_frame = frame
        observation = self.vision.read(frame, bars=None if not bars else bars)
        self.last_observation = observation
        if self.last_screen != observation.screen:
            self._emit("screen", previous=self.last_screen.value,
                       screen=observation.screen.value,
                       confidence=round(float(observation.confidence), 3),
                       reason=observation.reason, signals=observation.signals)
            self.last_screen = observation.screen
        if self._confirmed(observation, now):
            pending, self._awaiting = self._awaiting, None
            self._emit("confirm", action=pending["name"],
                       screen=observation.screen.value,
                       seconds=round(now - pending["at"], 3))
            then = pending.get("then")
            if then is not None:
                then()
            return True
        pending = self._awaiting
        pick_wait = (pending["name"].startswith("pick_")
                     and now - pending["at"] >= self.policy.pick_step_timeout)
        if pick_wait:
            self._emit("pick_confirm_timeout", action=pending["name"],
                       screen=observation.screen.value)
            self._awaiting = None
            return False
        if now - pending["at"] >= self.policy.confirm_timeout:
            self._emit("confirm_timeout", action=pending["name"],
                       expected=[screen.value for screen in pending["expected"]],
                       screen=observation.screen.value)
            self._awaiting = None
            return False
        return None

    def _capture_unread(self, frame, observation, now: float) -> str | None:
        """Keep a raw frame the reader could not classify or finish.

        One PNG per second at most, with a JSON sidecar naming the phase,
        screen, reason and timestamp.  A live MATCH can be UNKNOWN while a
        bar is hidden, so the cap and throttle keep that noise bounded; a
        RESULT without an outcome is the case this tanda exists to explain.
        """
        if frame is None or not hasattr(frame, "shape"):
            return None
        outcome = observation.signals.get("outcome") if observation else None
        screen = getattr(observation, "screen", Screen.UNKNOWN)
        reason = None
        if screen == Screen.UNKNOWN and self.phase in (FarmPhase.MATCH,
                                                       FarmPhase.RESULT):
            reason = "unknown"
        elif screen == Screen.RESULT and outcome not in ("victory", "defeat",
                                                          "draw"):
            reason = "result_no_outcome"
        elif (self.phase == FarmPhase.RESULT
              and screen != Screen.RESULT):
            reason = "result_not_visible"
        if reason is None or now - self._unread_capture_at < 1.0:
            return None
        if self._unread_captures >= self._unread_capture_limit:
            return None
        self._unread_capture_at = now
        try:
            import cv2

            folder = os.path.join(self.data_root, "captures", "debug",
                                  "unknown")
            os.makedirs(folder, exist_ok=True)
            self._unread_captures += 1
            stamp = time.strftime("%Y%m%d-%H%M%S")
            stem = "%s-%03d-%s" % (stamp, self._unread_captures, reason)
            path = os.path.join(folder, stem + ".png")
            ok, data = cv2.imencode(".png", frame)
            if not ok:
                return None
            with open(path, "wb") as handle:
                handle.write(data.tobytes())
            sidecar = os.path.join(folder, stem + ".json")
            with open(sidecar, "w", encoding="utf-8") as handle:
                json.dump({
                    "timestamp": round(time.time(), 3),
                    "phase": self.phase.value,
                    "screen": screen.value,
                    "reason": reason,
                    "outcome_reason": (observation.signals.get(
                        "outcome_reason") if observation else None),
                    "confidence": round(float(getattr(observation,
                                                      "confidence", 0.0)), 3),
                    "signals": observation.signals if observation else {},
                    "frame": self.frame_count,
                }, handle, ensure_ascii=False, default=str)
            self._emit("unclassified", reason=reason, screen=screen.value,
                       path=path)
            return path
        except Exception as error:
            self._emit("unclassified_error",
                       error=str(error) or type(error).__name__)
            return None

    def _save_state_frame(self, screen: Screen) -> str | None:
        """Keep the pixels behind one node change, beside its `state` line."""
        if self._last_frame is None:
            return None
        try:
            import cv2

            os.makedirs(os.path.join(self.data_root, "captures", "states"),
                        exist_ok=True)
            self._state_seq += 1
            name = "state-%s-%03d-%s.png" % (
                time.strftime("%Y%m%d-%H%M%S"), self._state_seq,
                screen.value)
            path = os.path.join(self.data_root, "captures", "states", name)
            ok, data = cv2.imencode(".png", self._last_frame)
            if not ok:
                return None
            with open(path, "wb") as handle:
                handle.write(data.tobytes())
            return path
        except Exception as error:
            self._emit("state_capture_error",
                       error=str(error) or type(error).__name__)
            return None

    def _write_pick_image(self, image, prefix: str, index: int) -> str | None:
        try:
            import cv2
            ok, data = cv2.imencode(".png", image)
            if not ok:
                return None
            os.makedirs(self.pick_capture_dir, exist_ok=True)
            name = "%s-%s-%02d.png" % (prefix, time.strftime("%Y%m%d-%H%M%S"),
                                        index)
            path = os.path.join(self.pick_capture_dir, name)
            with open(path, "wb") as handle:
                handle.write(data.tobytes())
            return path
        except Exception as error:
            self._emit("pick_capture_error",
                       error=str(error) or type(error).__name__)
            return None

    def _save_pick_frame(self, frame, index: int) -> None:
        """Save one marked select frame; it records a box or says `none`."""
        measured = find_pick_button(frame)
        if measured is not None:
            self.pick_button = measured
            self._pick_points.append(measured.center)
        marked = annotate_pick(frame, measured, index)
        path = self._write_pick_image(marked, "pick", index)
        self._pick_captures += 1
        self._pick_total += 1
        self._emit("pick_capture", index=index, path=path,
                   button=measured.as_dict() if measured is not None else None,
                   confidence=(round(measured.confidence, 3)
                               if measured is not None else 0.0))

    def _save_pick_countdown(self, frame, index: int) -> None:
        """Keep one countdown/progress frame only when the reader sees it."""
        if self._pick_countdown_saved:
            return
        try:
            observation = self.vision.read(frame)
        except Exception:
            return
        if (observation.screen not in (Screen.LOADING, Screen.MATCHMAKING)
                and not observation.signals.get("countdown")):
            return
        path = self._write_pick_image(frame, "pick-countdown", index)
        if path:
            self._pick_countdown_saved = True
        self._emit("pick_countdown", index=index, path=path,
                   screen=observation.screen.value,
                   confidence=round(float(observation.confidence), 3))

    def _collect_pick_captures(self, now: float) -> bool:
        """Take ten consecutive select frames.  This part only measures.

        No portrait, SELECT or TRY control is touched here.  The pre-match
        timer starts the game; MATCH is the confirmation that the screen was
        the real picker.  The old code tapped a measured point and mistook the
        brawler-detail SELECT, which returns to the lobby, for the match pick.
        """
        if self._pick_captures >= 10:
            return True
        grab = self.capture_frame
        if grab is None:
            # Tests and replays have no live capture.  Do not invent frames;
            # mark the recording as unavailable and keep the cycle safe.
            self._pick_captures = 10
            self._pick_total += 10
            self._emit("pick_capture_skipped", reason="no capture frame",
                       count=10)
            return True
        while self._pick_captures < 10:
            try:
                frame = grab()
            except Exception as error:
                self._emit("pick_capture_error",
                           error=str(error) or type(error).__name__)
                return False
            if frame is None or not hasattr(frame, "shape"):
                self._emit("pick_capture_error", error="empty frame")
                return False
            self._last_frame = frame
            index = self._pick_captures + 1
            self._save_pick_frame(frame, index)
            self._save_pick_countdown(frame, index)
            if self._pick_captures < 10:
                time.sleep(0.10)
        if self._pick_points:
            xs = sorted(point[0] for point in self._pick_points)
            ys = sorted(point[1] for point in self._pick_points)
            self.pick_point = (xs[len(xs) // 2], ys[len(ys) // 2])
            self._emit("pick_measured", point=list(self.pick_point),
                       frames=len(self._pick_points))
        return True

    def _confirm_pick(self) -> None:
        """Save the measured point only after the game itself starts."""
        if self._pick_hit or self._pick_captures < 10:
            return
        if (not self._pick_points or self.pick_point is None
                or not is_select_center(self.pick_point)):
            self._emit("pick_unresolved", reason="no button in ten frames")
            return
        self._pick_hit = True
        point = self.pick_point
        self._emit("pick_button_saved", point=list(point))
        if self.on_pick_point is not None:
            try:
                self.on_pick_point(point)
            except Exception as error:
                self._emit("pick_save_error",
                           error=str(error) or type(error).__name__)

    def note_bad_frame(self) -> None:
        self.bad_frames += 1
        if self.ledger.current is not None:
            self.ledger.current.bad_frames += 1
        self._emit("bad_frame", total=self.bad_frames)

    def _trophy_reader(self):
        """The account-total reader; the old crop read power points."""
        return (getattr(self.ocr, "read_total", None)
                or getattr(self.ocr, "read_lobby", None))

    def _read_lobby_cups(self, now: float, force: bool = False) -> None:
        if self._last_frame is None:
            return
        if not force and now - self._last_ocr_at < 8.0:
            return
        reader = self._trophy_reader()
        if reader is None:
            return
        self._last_ocr_at = now
        value = reader(self._last_frame)
        if (value is not None and self.lobby_cups is not None
                and abs(value - self.lobby_cups) > self.policy.cups_jump_limit):
            self._emit("ocr_reject", kind="lobby", value=value,
                       expected=self.lobby_cups)
            value = None
        if value is not None:
            self.lobby_cups = value
            self.stats.note_cups(value)
            self._lobby_ok_at = now
            self._emit("ocr", kind="lobby", value=value)
        else:
            self._lobby_ok_at = None
            path = self._write_pick_image(self._last_frame, "ocr-miss-lobby",
                                          int(now * 1000) % 100000)
            self._emit("ocr_miss", kind="lobby",
                       reason=self.ocr.last_reason or self.ocr.last_error,
                       path=path, crops=list(self.ocr.last_crops))

    def _launch_cup_watcher(self) -> None:
        """Read cups from a detached process, not from the live deadline."""
        if not self.cup_watcher or self._cup_watcher_pid is not None:
            return
        serial = os.environ.get("VANTA_CUP_SERIAL", "")
        adb = os.environ.get("VANTA_CUP_ADB", "adb")
        from .cupwatch import watch_command
        command = watch_command(self.root, data_root=self.data_root,
                                adb=adb, serial=serial)
        kwargs = {"cwd": self.data_root, "stdin": subprocess.DEVNULL,
                  "stdout": subprocess.DEVNULL,
                  "stderr": subprocess.DEVNULL, "close_fds": True}
        if os.name == "nt":
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1)
            startup.wShowWindow = 0  # SW_HIDE
            kwargs["startupinfo"] = startup
            kwargs["creationflags"] = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                      | 0x00000008)  # DETACHED_PROCESS
        try:
            child = subprocess.Popen(command, **kwargs)
            self._cup_watcher_pid = child.pid
            self._emit("cup_watcher", pid=child.pid)
        except OSError as error:
            self._emit("cup_watcher_error",
                       error=str(error) or type(error).__name__)

    def _save_cup_frame(self, index: int) -> str | None:
        if self._last_frame is None:
            return None
        try:
            import cv2

            folder = os.path.join(self.data_root, "captures", "cups")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, "ultimo-lobby-%d.png" % index)
            ok, data = cv2.imencode(".png", self._last_frame)
            if not ok:
                return None
            with open(path, "wb") as handle:
                handle.write(data.tobytes())
            return path
        except Exception as error:
            self._emit("cup_capture_error",
                       error=str(error) or type(error).__name__)
            return None

    def _start_cup_sampling(self, now: float) -> None:
        """Schedule the two lobby reads, five seconds apart."""
        if (not self._result_reached or self._cup_active
                or self._cup_done):
            return
        record = self.ledger.current
        self._cup_before = (record.trophies_before if record is not None
                            else self.lobby_cups)
        self._cup_active = True
        self._cup_samples = []
        self._cup_due = [now + 5.0, now + 10.0]
        # A previous run must not leave stale fixed-name frames behind.  The
        # helper below will fill any frame the in-process reader does not.
        for index in (1, 2):
            try:
                os.remove(os.path.join(self.data_root, "captures", "cups",
                                       "ultimo-lobby-%d.png" % index))
            except OSError:
                pass
        self._launch_cup_watcher()
        self._emit("cup_sampling", due=[round(now + 5.0, 3),
                                       round(now + 10.0, 3)],
                   before=self._cup_before)

    def _cup_tick(self, observation, now: float) -> None:
        if (not self._cup_active or observation.screen != Screen.LOBBY
                or not self._cup_due or now < self._cup_due[0]):
            return
        if (self._cup_samples
                and now - self._cup_samples[-1]["at"] < 4.9):
            # A late first read must not collapse the two samples into one
            # burst.  Keep the promised five-second separation.
            return
        self._cup_due.pop(0)
        index = len(self._cup_samples) + 1
        # Save the pixels before OCR: a failed read must still leave a frame
        # an operator can inspect.
        path = self._save_cup_frame(index)
        error = None
        reader = self._trophy_reader()
        try:
            value = (reader(self._last_frame)
                     if reader is not None and self._last_frame is not None
                     else None)
        except Exception as exc:
            value = None
            error = str(exc) or type(exc).__name__
        sample = {"index": index, "at": round(now, 3),
                  "timestamp": round(time.time(), 3), "value": value,
                  "path": path}
        if error is not None:
            sample["error"] = error
        elif value is None:
            sample["error"] = (self.ocr.last_reason or self.ocr.last_error
                              or "ocr returned no number")
        self._cup_samples.append(sample)
        self._emit("cup_sample", **sample)
        if len(self._cup_samples) < 2:
            return
        first, second = self._cup_samples[0], self._cup_samples[1]
        same = (first["value"] is not None
                and first["value"] == second["value"])
        after = first["value"] if same else None
        self._cup_active = False
        self._cup_done = True
        if same:
            self.lobby_cups = after
            self.stats.note_cups(after)
        self.ledger.finish(now, reason="result confirmed", panel=True,
                           trophies_after=after, clear_cups=not same)
        self._result_reached = False
        self._emit("cup_final", readings=[first["value"], second["value"]],
                   after=after, consistent=same,
                   paths=[first["path"], second["path"]])

    def _result_after(self) -> int | None:
        record = self.ledger.current
        if (record is not None and record.trophies_before is not None
                and self._result_delta is not None):
            return record.trophies_before + self._result_delta
        # Without a panel delta, the lobby value is not an "after" value:
        # returning it would turn -6 into a fake 0 delta.
        return None

    # ------------------------------------------------------------- frame entry
    def observe(self, frame, bars=None, now: float | None = None,
                stage: str | None = None,
                observation: ScreenObservation | None = None,
                live: bool = False) -> CycleState:
        now = self.clock() if now is None else float(now)
        if self.done:
            return self.state
        self._last_frame = frame
        self._stats_tick(now)
        self.frame_count += 1
        # The live loop already classified this frame through the stable-node
        # filter.  Reading it again here doubled the work and let the two
        # readers disagree about the node behind the same tap.
        if observation is None:
            observation = self.vision.read(frame,
                                          bars=None if not bars else bars)
        # A loading screen is not a phase: it has no node of its own and the
        # old handler only nudged it.  Track how long it has been on screen
        # so a hung load restarts once and then stops instead of waiting for
        # a phase timeout that never comes.
        if observation.screen == Screen.LOADING:
            if self._loading_since is None:
                self._loading_since = now
            if observation.signals.get("connecting"):
                if self._connecting_since is None:
                    self._connecting_since = now
            else:
                self._connecting_since = None
        else:
            self._loading_since = None
            self._connecting_since = None
        if (observation.screen == Screen.LOBBY
                and observation.confidence < 0.60
                and float(observation.signals.get("play_yellow") or 0.0)
                < 0.10):
            # A shop/offer page can pass the structural lobby rule at a very
            # low score.  A real lobby is above 0.60; a fake one must go to
            # the unknown path so BACK closes it instead of PLAY opening it.
            observation = ScreenObservation(
                Screen.UNKNOWN, 0.0, False, dict(observation.signals),
                reason="weak lobby")
        # A loud banner (an ad, an event sheet) covers the lobby art and the
        # scene reader calls the frame UNKNOWN, but the yellow PLAY button is
        # still there.  That button is the proof; without this the farm spent
        # its UNKNOWN budget and stopped 13 s into a perfectly playable lobby.
        if (observation.screen in (Screen.UNKNOWN, Screen.OFFER,
                                   Screen.EVENT_SELECT)
                and max(float(observation.signals.get("play_yellow") or 0.0),
                        _play_yellow_share(frame)) >= 0.30):
            observation = ScreenObservation(
                Screen.LOBBY, max(0.60, observation.confidence), False,
                dict(observation.signals), reason="yellow play")
        # The live stage machine read the lobby portrait and its name chip as
        # a player bar and called the first frame MATCH (2026-12-10 14:40:58,
        # confidence 0.95, clock false).  A bright yellow PLAY is proof of the
        # lobby; before our own PLAY and before any match clock, it wins over
        # that label.  Without this the anti-idle tapped PLAY every 3 s while
        # the farm believed it was already playing.
        if (observation.screen == Screen.MATCH
                and not self._match_started and not self._play_owned
                and not observation.signals.get("clock")
                and max(float(observation.signals.get("play_yellow") or 0.0),
                        _play_yellow_share(frame)) >= 0.30):
            observation = ScreenObservation(
                Screen.LOBBY, max(0.60, observation.confidence), False,
                dict(observation.signals),
                reason="yellow play over match")
        # The map and the lobby share the same painted background.  Once the
        # live stage machine has seen the player, a lobby template inside the
        # arena is stale; do not tap PLAY into the match.  A real result or
        # dialog keeps its own label and wins over this override.
        if observation.screen == Screen.MATCH and observation.player:
            self._match_blind_since = None
        # Keep the raw label before the MATCH hold below.  A live stage can
        # turn a real UNKNOWN into MATCH for respawn tolerance; saving after
        # that hold would hide the very frame the debug folder is for.
        self._capture_unread(frame, observation, now)
        stage_name = str(getattr(stage, "value", stage) or "").lower()
        if observation.screen in (Screen.LOBBY, Screen.UNKNOWN,
                                  Screen.MATCHMAKING, Screen.OFFER,
                                  Screen.EVENT_SELECT):
            if self.phase == FarmPhase.MATCH:
                if self._match_blind_since is None:
                    self._match_blind_since = now
            # A LOBBY label can be a respawn or a fade; hold it for the blind
            # grace.  A named BRAWLER_SELECT is never held: that is how the
            # bot spent 605 s moving on the collection grid.
            # The hold is for a respawn or a fade, both of which hide the
            # match art for a moment.  A named menu (MATCHMAKING/OFFER) is
            # never held as the match.  An UNKNOWN frame with the white
            # banner of a reward overlay ends the hold early, so the reward
            # phase can close it instead of waiting the 20 s respawn window.
            hold_screen = observation.screen in (Screen.LOBBY, Screen.UNKNOWN)
            if (hold_screen and observation.screen == Screen.UNKNOWN
                    and self._match_started
                    and _reward_banner_share(frame) >= REWARD_BANNER_WHITE):
                hold_screen = False
            hold = (hold_screen and self.phase == FarmPhase.MATCH
                    and (stage_name == "match"
                         or (self._match_blind_since is not None
                             and now - self._match_blind_since
                             < self.policy.match_blind_grace)))
            if hold:
                observation = ScreenObservation(
                    Screen.MATCH, 0.95, True,
                    {"stage": "match", "screen": observation.screen.value})
        # The stable-node filter can call a live match frame by its pre-match
        # name for seconds (7 of the 11 real match frames read brawler_select).
        # The live proof is the stronger evidence: after the farm's own PLAY,
        # a held proof enters the match phase even when the label disagrees.
        if (live and self._play_owned
                and self.phase in (FarmPhase.IDLE, FarmPhase.LOBBY,
                                   FarmPhase.PICK, FarmPhase.MATCH)
                and observation.screen not in (
                    Screen.RESULT, Screen.OFFER, Screen.MATCHMAKING,
                    Screen.DISCONNECT, Screen.EXIT_DIALOG)
                and not observation.signals.get("select_button")):
            observation = ScreenObservation(
                Screen.MATCH, 0.95, True,
                {"stage": "match", "screen": observation.screen.value,
                 "live_proof": True})
            self._enter_match(now)
        self.last_observation = observation
        if (observation.screen == Screen.BRAWLER_SELECT
                and observation.signals.get("select_button")):
            # The card page names the brawler before the pick; reading it
            # from the screen stops a fresh run from keeping an empty name
            # and a restart from lending the count to the wrong brawler.
            self._read_pick_brawler(now)
        if (observation.screen == Screen.BRAWLER_SELECT
                and self._last_brawler):
            self._read_mastery(now)
        if (observation.screen == Screen.BRAWLER_SELECT
                and observation.signals.get("menu_grid")
                and not observation.signals.get("select_button")):
            # The card page has no portrait grid; only the real grid prints
            # the per-brawler counts beside every name.
            self._read_grid_trophies(now)
        # The one gate shared by menu taps and combat input sees this frame
        # before any action can leave.
        see = getattr(self.actions, "see", None)
        if see is not None:
            see(frame, observation.screen.value)
        if (observation.screen == Screen.LOBBY
                and self.last_screen != Screen.LOBBY):
            # A new lobby must prove itself with the trophy OCR.  The lobby
            # template alone scored 0.94 on a Brawl Pass page, and a PLAY tap
            # there opened the purchase sheet.
            self._lobby_ok_at = None
        previous_screen = self.last_screen
        if observation.screen != self.last_screen:
            path = self._save_state_frame(observation.screen)
            self._emit("state", node=observation.screen.value,
                       previous=self.last_screen.value,
                       frame=self.frame_count, timestamp=round(time.time(), 3),
                       path=path,
                       confidence=round(float(observation.confidence), 3),
                       reason=observation.reason, signals=observation.signals)
            self.last_screen = observation.screen
            self._screen_stamp = None
            self._screen_stalls = 0
        if observation.screen == Screen.UNKNOWN:
            if self._unknown_since is None:
                self._unknown_since = now
            self._unknown_streak += 1
        else:
            self._unknown_since = None
            self._unknown_streak = 0
        # The result row is finalized only after the two scheduled lobby
        # reads.  Starting here (not in the result handler) also covers a
        # match adopted from the previous process.
        if (observation.screen == Screen.LOBBY and self._result_reached
                and not self._cup_active and not self._cup_done):
            self._start_cup_sampling(now)
        self._cup_tick(observation, now)
        menu_screens = (Screen.LOBBY, Screen.BRAWLER_SELECT,
                        Screen.EVENT_SELECT, Screen.OFFER)
        if self._screen_stamp is None and observation.screen in menu_screens:
            self._screen_stamp = now
        if (self._screen_stamp is not None and self._awaiting is None
                and now - self._screen_stamp >= 8.0
                and observation.screen in menu_screens):
            self._menu_stall(observation.screen, now)
            return self.state

        # A result panel interrupts whatever the picker was waiting for.  The
        # old pending pick_confirm kept the RESULT handler unreachable until
        # its 20 s timeout, and the run reported `pick stuck` on a VICTORY.
        if (self._awaiting is not None
                and observation.screen == Screen.RESULT
                and self._awaiting.get("name") not in (
                    "result_again", "continue_result", "result_center",
                    "back_after_result")):
            # A pick/play action is stale on a result panel.  The result
            # actions are different: they keep their two-second window so
            # PLAY AGAIN, PROCEED and the fallback do not fire in one burst.
            self._emit("confirm_cancelled",
                       action=self._awaiting.get("name"),
                       screen="result")
            self._awaiting = None
        # A disconnect modal outranks a pending pick or play action: the
        # game is gone, so waiting the 20 s confirmation would leave the
        # dialog untouched while the run looks busy.  Clear the stale tap
        # and let the recovery branch answer this same frame.
        if (self._awaiting is not None
                and observation.screen == Screen.DISCONNECT
                and self._awaiting.get("name") != "dismiss_dialog"):
            self._emit("confirm_cancelled",
                       action=self._awaiting.get("name"),
                       screen="disconnect")
            self._awaiting = None
        # A pending action owns the next decision.  No second tap may leave
        # before a new frame confirms the expected screen or the wait expires.
        if self._awaiting is not None:
            if self._confirmed(observation, now):
                pending, self._awaiting = self._awaiting, None
                then = pending.get("then")
                if then is not None:
                    then()
            elif (self._awaiting["name"] == "dismiss_dialog"
                  and now - self._awaiting["at"] >= 3.0):
                # RELOAD gets three seconds to change the frame.  Waiting the
                # generic timeout let the same dialog sit for 20 s.
                self._awaiting = None
            elif self._awaiting["name"].startswith("pick_") and (
                    now - self._awaiting["at"]
                    >= self.policy.pick_step_timeout):
                self._emit("pick_confirm_timeout",
                           action=self._awaiting["name"],
                           screen=observation.screen.value)
                self._awaiting = None
            elif (observation.screen == Screen.RESULT
                  and self._awaiting.get("timeout") is not None
                  and now - self._awaiting["at"]
                  >= self._awaiting["timeout"]):
                # The result panel often survives its first button.  Clear
                # that pending action after its own short window so the next
                # step in the PLAY AGAIN chain can run.
                self._emit("result_action_timeout",
                           action=self._awaiting["name"],
                           seconds=round(now - self._awaiting["at"], 2))
                self._awaiting = None
            elif (self._awaiting.get("timeout") is not None
                  and self._awaiting["name"].startswith("reward_")
                  and now - self._awaiting["at"]
                  >= self._awaiting["timeout"]):
                # A reward overlay is often UNKNOWN: it cannot confirm a tap
                # by naming the next screen.  Each reward action owns a short
                # window so the BACK/centre/continue chain keeps moving.
                self._emit("reward_action_timeout",
                           action=self._awaiting["name"],
                           seconds=round(now - self._awaiting["at"], 2))
                self._awaiting = None
            elif now - self._awaiting["at"] >= self.policy.confirm_timeout:
                self._emit("confirm_timeout", action=self._awaiting["name"],
                           expected=[screen.value for screen in self._awaiting["expected"]],
                           screen=observation.screen.value)
                self._awaiting = None
            elif (observation.screen == Screen.UNKNOWN
                  and self._awaiting["name"] in ("back_once", "exit_to_lobby")
                  and now - self._awaiting["at"] >= self.policy.unknown_grace):
                # The BACK was sent and the screen is still unknown.  Give
                # the next recovery step its own frame instead of waiting
                # for the generic confirmation timeout.
                self._awaiting = None
            else:
                self._maybe_nudge(observation, now)
                return self.state

        if observation.screen == Screen.EXIT_DIALOG:
            close = getattr(self.actions, "close_panel", None)
            if (self.phase == FarmPhase.IDLE
                    and observation.signals.get("panel_close")
                    and close is not None):
                self._act("close_panel", close,
                          (Screen.LOBBY, Screen.BRAWLER_SELECT,
                           Screen.MATCH, Screen.UNKNOWN), now)
                return self.state
            self._act("cancel_exit", self.actions.cancel_exit,
                      (Screen.LOBBY, Screen.MATCH, Screen.RESULT,
                       Screen.LOADING, Screen.UNKNOWN), now)
            return self.state

        if observation.screen == Screen.DISCONNECT:
            if previous_screen != Screen.DISCONNECT:
                self.idle_disconnects += 1
                self.disconnects_total += 1
                self._emit("idle_disconnect", count=self.idle_disconnects,
                           total=self.disconnects_total,
                           kind=observation.signals.get("dialog_kind")
                           or "idle")
            self._enter_recover(observation, now, "disconnect dialog")
            return self.state

        if (self._unknown_since is not None
                and self._unknown_streak >= self.policy.unknown_confirm_frames
                and now - self._unknown_since >= self.policy.unknown_grace
                and self.phase not in (FarmPhase.MATCH, FarmPhase.RESULT,
                                       FarmPhase.LOBBY, FarmPhase.REWARD)):
            # During a match or a result fade, BACK is what dismisses the
            # panel.  A LOBBY that reads UNKNOWN is a menu re-render, not a
            # lost route: its own timeout and retry budget decide, so the
            # unknown budget is not spent there.
            self._unknown_recovery(observation, now)
            return self.state

        if observation.screen == Screen.LOADING:
            self._maybe_nudge(observation, now)
            connecting = bool(observation.signals.get("connecting"))
            since = (self._connecting_since if connecting
                     else self._loading_since)
            limit = (self.policy.connecting_timeout if connecting
                     else self.policy.loading_timeout)
            if since is not None and now - since >= limit:
                if connecting:
                    reason = "connecting screen stuck for %.0fs" % (
                        now - since)
                else:
                    reason = "loading screen stuck for %.0fs" % (now - since)
                restart = getattr(self.actions, "restart_app", None)
                if restart is not None and self._recover_attempt(
                        "loading", now, reason, "restart_app", restart,
                        (Screen.LOBBY, Screen.MATCH, Screen.LOADING,
                         Screen.BRAWLER_SELECT, Screen.UNKNOWN)):
                    self._loading_since = now
                    if connecting:
                        self._connecting_since = now
            return self.state

        if (self._pick_since is not None
                and now - self._pick_since >= self.policy.pick_timeout
                and self._awaiting is None
                and self.phase in (FarmPhase.LOBBY, FarmPhase.PICK)):
            # The screen can flip LOBBY <-> PICK every frame and reset
            # entered_at.  This timestamp does not reset, so a stuck picker
            # gets one BACK instead of looping for hours.
            self._pick_since = now
            self._act("back_to_lobby", self.actions.back_to_lobby,
                      (Screen.LOBBY, Screen.MATCH, Screen.UNKNOWN), now)
            return

        handlers = {
            FarmPhase.IDLE: self._step_idle,
            FarmPhase.LOBBY: self._step_lobby,
            FarmPhase.PICK: self._step_pick,
            FarmPhase.MATCH: self._step_match,
            FarmPhase.RESULT: self._step_result,
            FarmPhase.REWARD: self._step_reward,
            FarmPhase.RECOVER: self._step_recover,
        }
        handler = handlers.get(self.phase)
        if handler is None:
            return self.state
        handler(observation, now)
        if not self.done:
            self._check_trophy_stop(now)
        self._timeout_check(now)
        return self.state

    # -------------------------------------------------------------- handlers
    def _step_idle(self, observation, now: float) -> None:
        if observation.screen == Screen.LOBBY:
            self._enter_lobby(now)
            self._step_lobby(observation, now)
        elif observation.screen == Screen.MATCH:
            self._enter_match(now)
        elif observation.screen == Screen.RESULT:
            self._enter_result(observation, now)
            self._step_result(observation, now)
        elif observation.screen == Screen.MATCHMAKING:
            self._enter(FarmPhase.LOBBY, "matchmaking", now)
        elif observation.screen == Screen.BRAWLER_SELECT:
            # A brawler card page also has a SELECT button.  It is a pick only
            # within the window that follows our own PLAY; before that it is
            # the collection or the card the lobby nudge opened, and the farm
            # must leave instead of confirming a brawler for no match.
            if now - getattr(self, "_play_at", -1e9) > 25.0:
                self._emit("pick_guard", reason="select without play")
                if self._awaiting is None:
                    self._pick_backs += 1
                    if self._pick_backs <= 2:
                        hard = getattr(self.actions, "back_hard", None)
                        action = hard or self.actions.back_to_lobby
                        self._act("back_to_lobby", action,
                                  (Screen.LOBBY, Screen.MATCH,
                                   Screen.UNKNOWN), now)
                    else:
                        self._pick_backs = 0
                        self._enter(FarmPhase.IDLE,
                                    "collection without play", now)
                return
            # The unlock grid also scores as a picker (it has a wide bottom
            # strip and red cards).  Only a real SELECT button in the lower
            # right corner may open the pick phase; otherwise leave the page.
            measured = find_pick_button(self._last_frame)
            if (measured is None
                    or not 0.05 <= measured.center[0] <= 0.45
                    or not 0.78 <= measured.center[1] <= 0.97
                    or not is_select_point(self._last_frame,
                                           measured.center)):
                self._emit("pick_guard", reason="no select button",
                           button=(measured.as_dict() if measured else None))
                if self._awaiting is None:
                    self._pick_backs += 1
                    if self._pick_backs <= 2:
                        # The collection page's arrow can be swallowed by
                        # its card art.  Android BACK is the same safe menu
                        # exit and is not a combat input.
                        hard = getattr(self.actions, "back_hard", None)
                        action = hard or self.actions.back_to_lobby
                        self._act("back_to_lobby", action,
                                  (Screen.LOBBY, Screen.MATCH,
                                   Screen.UNKNOWN), now)
                    else:
                        self._pick_backs = 0
                        home = getattr(self.actions, "home", None)
                        restart = getattr(self.actions, "restart_app", None)
                        if home is not None:
                            home()
                        if restart is not None:
                            restart()
                        self._emit("menu_restart",
                                   screen="brawler_select",
                                   reason="no select button after 3 attempts")
                        self._enter(FarmPhase.IDLE,
                                    "app restarted from collection", now)
                return
            self._enter(FarmPhase.PICK, "brawler select after menu back", now)
            self._step_pick(observation, now)
        elif observation.screen == Screen.COUNTDOWN:
            self._enter_match(now)
        elif observation.screen in (Screen.OFFER, Screen.EVENT_SELECT):
            if self._collect_daily_wins(observation, now):
                return
            if self._chore_offer(observation, now):
                return
            if self._awaiting is None:
                self._act("back_to_lobby", self.actions.back_to_lobby,
                          (Screen.LOBBY, Screen.MATCH, Screen.UNKNOWN), now)
        else:
            self._maybe_nudge(observation, now)

    def _chore_offer(self, observation, now: float) -> bool:
        """Tap the reward button on an OFFER page once per cycle.

        Returns True when the plan owns this frame (a claim tap was sent or
        is still being confirmed); False lets the caller run its tested
        BACK-to-lobby exit.
        """
        plan = self.chores
        if plan is None:
            return False
        try:
            step = plan.observe_live("offer")
        except Exception as error:            # a plan bug must not stop play
            self._emit("chores_error", error=str(error) or type(error).__name__)
            return False
        if step is None or step.action not in ("claim", "open_box",
                                               "quest_claim"):
            return False
        if self._awaiting is not None:
            return True
        tap_at = getattr(self.actions, "tap_at", None)
        if tap_at is None:
            return False
        self._emit("chores", action=step.action, reason=step.reason,
                   point=[round(step.point[0], 3), round(step.point[1], 3)],
                   cycle=plan.summary())
        self._act("chores_" + step.action,
                  lambda: tap_at(step.point),
                  (Screen.LOBBY, Screen.OFFER, Screen.EVENT_SELECT,
                   Screen.MATCH, Screen.UNKNOWN), now, timeout=3.0)
        return True

    def _note_chores(self, screen: str) -> None:
        """Tell the plan which live screen the cycle just reached."""
        plan = self.chores
        if plan is None:
            return
        try:
            step = plan.observe_live(screen)
        except Exception as error:
            self._emit("chores_error", error=str(error) or type(error).__name__)
            return
        if step is not None and screen == "result":
            self._emit("chores_cycle", summary=plan.summary(),
                       matches=plan.matches, done=plan.done,
                       reason=step.reason)

    def _collect_daily_wins(self, observation, now: float) -> bool:
        """Tap the daily-wins star once; True when the frame is that card.

        The card is collected with one centre tap.  BACK never closes it and
        the route stays idle.  The expected screens are the ones the tap can
        land on; the enum has no REWARD member, and naming one crashed the
        live loop with AttributeError before this helper existed.
        """
        if not observation.signals.get("daily_wins"):
            return False
        center = getattr(self.actions, "result_center", None)
        if self._awaiting is None and center is not None:
            self._act("daily_wins_tap", center,
                      (Screen.LOBBY, Screen.OFFER, Screen.MATCHMAKING,
                       Screen.MATCH, Screen.UNKNOWN), now, timeout=2.0)
        return True

    def _step_lobby(self, observation, now: float) -> None:
        if observation.screen == Screen.LOBBY:
            self._note_chores("lobby")
            self._maybe_nudge(observation, now, in_match=False)
            self._read_lobby_cups(now)
            if self._cup_active and not self._cup_done:
                return
            score = observation.signals.get("template_score")
            # Only a strong lobby template earns a PLAY tap.  A shop page,
            # an event popup or the Daily Streak sheet can pass the structural
            # bottom-button rule; a blind tap there opened the Brawl Pass
            # purchase sheet.  The real lobby scores 0.89 or higher.
            yellow = float(observation.signals.get("play_yellow") or 0.0)
            if (score is None or score < 0.80) and yellow < 0.10:
                return
            if self._lobby_ok_at is None:
                # A yellow PLAY is proof of a real lobby.  Waiting for the
                # trophy OCR kept the bot in `auto lobby` for minutes; the
                # only screen it ever reached on its own was the collection.
                # Give the cups a short grace, then play with null trophies
                # instead of parking the route.
                if self._lobby_gate_at == 0.0:
                    self._lobby_gate_at = now
                waited = now - self._lobby_gate_at
                if waited < 10.0:
                    if waited >= 8.0 and yellow >= 0.30:
                        self._emit("blocked_play",
                                   reason="lobby cups not read",
                                   template_score=score)
                    return
                self._emit("play_without_cups", template_score=score,
                           play_yellow=yellow, seconds=round(waited, 1))
            verdict = mode_guard(self._lobby_mode_label(now))
            if verdict != "play":
                # Ranked needs a level 11 brawler.  Pressing PLAY anyway costs
                # the whole draft and, on this account, the match.  Stop with
                # a named case instead of looping.
                self._emit("mode_blocked", mode=self._mode_label.strip()[:80],
                           reason="ranked needs a level 11 brawler")
                self._fail("ranked lobby: a level 11 brawler is required",
                           now, "mode")
                return
            if self._awaiting is None:
                self._play_at = now
                self._play_owned = True
                self._act("play", self.actions.play,
                          (Screen.LOADING, Screen.MATCHMAKING,
                           Screen.BRAWLER_SELECT, Screen.MATCH), now)
        elif observation.screen == Screen.MATCHMAKING:
            self._maybe_nudge(observation, now, in_match=False)
        elif observation.screen in (Screen.LOADING, Screen.COUNTDOWN):
            if observation.screen == Screen.COUNTDOWN:
                self._enter_match(now)
            self._maybe_nudge(observation, now, in_match=False)
        elif observation.screen in (Screen.OFFER, Screen.EVENT_SELECT):
            if self._collect_daily_wins(observation, now):
                return
            if self._chore_offer(observation, now):
                return
            if self._awaiting is None:
                self._act("back_to_lobby", self.actions.back_to_lobby,
                          (Screen.LOBBY, Screen.MATCH, Screen.UNKNOWN), now)
        elif observation.screen == Screen.BRAWLER_SELECT:
            self._enter_pick(now)
            self._step_pick(observation, now)
        elif observation.screen == Screen.MATCH:
            self._enter_match(now)
        elif observation.screen == Screen.RESULT:
            self._enter_result(observation, now)
            self._step_result(observation, now)
        else:
            self._maybe_nudge(observation, now, in_match=False)

    def _step_pick(self, observation, now: float) -> None:
        # A pick tap on the lobby is not a pick.  The lobby's big brawler sits
        # exactly where the grid tiles are, so a tap there opens the brawler
        # page and then the Brawlers collection; the route then spent minutes
        # moving on that grid.  Hand the frame back to the lobby phase.
        if observation.screen == Screen.LOBBY and self.phase == FarmPhase.PICK:
            self._enter_lobby(now)
            return
        # The step clock is not limited to the brawler grid.  A tap that left
        # the grid for an unknown or matchmaking frame must also restart
        # within 8 s; the old global 45 s timeout let the pick sit there.
        if (observation.screen != Screen.BRAWLER_SELECT
                and self._pick_step != "confirmed"
                and self._pick_step_at is not None
                and now - self._pick_step_at
                >= self.policy.pick_step_timeout):
            self._emit("pick_step_timeout", step=self._pick_step,
                       seconds=round(now - self._pick_step_at, 1),
                       screen=observation.screen.value)
            self._awaiting = None
            self._pick_step = "header"
            self._pick_step_at = now
            self._pick_phase = "choose"
            self._pick_try = 0
            if observation.screen == Screen.LOBBY:
                self._enter_lobby(now)
                return
            self._pick_backs += 1
            if self._pick_backs > self.policy.pick_restarts_max:
                self._fail("pick did not confirm in %d restarts"
                           % self.policy.pick_restarts_max, now, "pick_exit")
                return
            self._act("pick_restart", self.actions.back_to_lobby,
                      (Screen.LOBBY, Screen.MATCH, Screen.BRAWLER_SELECT,
                       Screen.UNKNOWN), now)
            return
        if observation.screen == Screen.BRAWLER_SELECT:
            if self._pick_step in ("header", None):
                self._pick_step = "brawler"
                self._pick_step_at = now
            if (self._pick_step != "confirmed"
                    and self._pick_step_at is not None
                    and now - self._pick_step_at
                    >= self.policy.pick_step_timeout):
                self._emit("pick_step_timeout", step=self._pick_step,
                           seconds=round(now - self._pick_step_at, 1))
                self._awaiting = None
                self._pick_step = "header"
                self._pick_step_at = now
                self._pick_phase = "choose"
                self._pick_try = 0
                self._pick_backs += 1
                if self._pick_backs > self.policy.pick_restarts_max:
                    self._fail("pick did not confirm in %d restarts"
                               % self.policy.pick_restarts_max, now,
                               "pick_exit")
                    return
                self._act("pick_restart", self.actions.back_to_lobby,
                          (Screen.LOBBY, Screen.MATCH, Screen.BRAWLER_SELECT,
                           Screen.UNKNOWN), now)
                return
        if observation.screen == Screen.COUNTDOWN:
            # The game's own timer starts the match.  A tap here cancels it.
            self._enter_match(now)
            return
        if observation.screen == Screen.BRAWLER_SELECT:
            self._pick_lobby_since = None
            # Every pick attempt gets its own capture, including the ones
            # where no SELECT is found and the safe answer is BACK.
            if not self._collect_pick_captures(now):
                return
            if self._pick_give_up_at is not None:
                if now - self._pick_give_up_at >= 10.0:
                    self._fail("pick did not return to lobby", now, "pick_exit")
                return
            measured = find_pick_button(self._last_frame)
            if (measured is not None
                    and (not 0.05 <= measured.center[0] <= 0.45
                         or not 0.78 <= measured.center[1] <= 0.97
                         or not is_select_point(self._last_frame,
                                                measured.center))):
                # A card's TRY or UNLOCK price is not SELECT. Never tap it.
                measured = None
            if measured is None:
                self._emit("pick_no_button")
                if self._awaiting is None:
                    self._act("back_to_lobby", self.actions.back_to_lobby,
                              (Screen.LOBBY, Screen.MATCH,
                               Screen.UNKNOWN), now)
                return
            if self._awaiting is not None:
                return
            if measured is not None:
                self.pick_button = measured
                observation = ScreenObservation(
                    observation.screen, observation.confidence,
                    observation.player, dict(observation.signals,
                                             pick_ready=True,
                                             select_button=measured.as_dict()),
                    observation.selection_changed, action=measured.center)
                self.last_observation = observation
                # The card already shows the brawler and the SELECT button.
                # Tapping a portrait again would open another card.
                if self._pick_phase == "choose":
                    self._pick_phase = "confirm"
            ready = bool(observation.signals.get("pick_ready"))
            if self._pick_phase == "choose":
                if ready and observation.action is not None:
                    self._pick_phase = "confirm"
                else:
                    self._maybe_nudge(observation, now, in_match=False)
                    name = self._pick_name()
                    if name is None:
                        self._plan_done(now)
                        return
                    def chosen():
                        self._last_brawler = name
                        self.stats.note_brawler(name)
                        if self.on_brawler is not None:
                            self.on_brawler(name)
                        self._pick_phase = "confirm"
                        self._pick_step = "select"
                        self._pick_step_at = now
                        self._pick_confirm_at = None
                    self._act("choose:" + name,
                              lambda: self.actions.choose_brawler(name),
                              (Screen.BRAWLER_SELECT,), now, same_ok=True,
                              then=chosen)
                    return
            if self._pick_confirm_at is None:
                self._pick_confirm_at = now
            if now - self._pick_confirm_at >= self.policy.pick_step_timeout:
                self._pick_confirm_at = None
                self._pick_try += 1
                if self._pick_try >= 3:
                    self._pick_backs += 1
                    self._emit("pick_stall", attempts=self._pick_backs,
                               phase=self._pick_phase, tries=self._pick_try)
                    if self._pick_backs <= 2:
                        self._pick_phase = "choose"
                        self._pick_index += 1
                        self._pick_try = 0
                        self._act("pick_back", self.actions.back_to_lobby,
                                  (Screen.BRAWLER_SELECT, Screen.LOBBY,
                                   Screen.MATCH, Screen.LOADING,
                                   Screen.UNKNOWN), now)
                    else:
                        # Three points failed.  One exit to the lobby, then
                        # no more taps: a blind tap is worse than a restart.
                        self._pick_give_up_at = now
                        self._act("pick_exit", self.actions.back_to_lobby,
                                  (Screen.LOBBY, Screen.MATCH,
                                   Screen.UNKNOWN), now)
                    return
                self._emit("pick_retry", attempt=self._pick_try + 1,
                           previous=self.pick_point)
            if not ready or observation.action is None:
                return
            base = self.pick_point or observation.action
            offset = (0.0, -0.06, 0.06)[min(2, self._pick_try)]
            point = (float(base[0]), min(0.97, max(0.80,
                                                 float(base[1]) + offset)))
            selected = point
            def picked():
                if not is_select_center(selected):
                    self._emit("pick_point_rejected", point=list(selected))
                    return
                self._pick_hit = True
                self.pick_point = selected
                self._emit("pick_button_saved", point=list(selected))
                if self.on_pick_point is not None:
                    try:
                        self.on_pick_point(selected)
                    except Exception as error:
                        self._emit("pick_save_error",
                                   error=str(error) or type(error).__name__)
            self._pick_step = "submit"
            self._pick_step_at = now
            self._act("pick_confirm:%d" % (self._pick_try + 1),
                      lambda: self.actions.pick_confirm(point),
                      (Screen.MATCH,), now, then=picked)
            if self._awaiting is not None:
                self._pick_confirm_at = now
            return
        elif observation.screen == Screen.MATCH:
            self._pick_step = "confirmed"
            self._pick_step_at = now
            self._enter_match(now)
        elif observation.screen == Screen.MATCHMAKING:
            self._pick_step = "confirmed"
            self._pick_step_at = now
        elif observation.screen == Screen.LOADING:
            pass
        elif observation.screen == Screen.RESULT:
            # The result panel fades in over the brawler portraits.  A grid
            # label can win for a few frames; the title must still interrupt
            # the pick state when it appears.
            self._enter_result(observation, now)
            self._step_result(observation, now)
        elif observation.screen == Screen.LOBBY:
            if self._pick_give_up_at is not None:
                self._enter_lobby(now)
                return
            if self._pick_since is not None:
                self._pick_lobby_since = self._pick_lobby_since or now
                if now - self._pick_lobby_since < 2.0:
                    return
            self._enter_lobby(now)
            self._step_lobby(observation, now)
        else:
            self._maybe_nudge(observation, now, in_match=False)

    def _step_match(self, observation, now: float) -> None:
        # A full-screen reward overlay is not a match and not a result panel.
        # COINS x200 is named MATCHMAKING and DAILY WINS is UNKNOWN by the
        # scene reader; both arrive after the match HUD stopped.  The named
        # menus (LOBBY, RESULT, MATCH, COUNTDOWN) never take this branch.
        if (self._match_started
                and observation.screen in (Screen.MATCHMAKING, Screen.OFFER,
                                           Screen.EVENT_SELECT,
                                           Screen.UNKNOWN)):
            blind = self._match_blind_since
            if blind is not None and now - blind >= self.policy.reward_grace:
                # The adb source can go black for 20-25 s mid-match; a blind
                # spell alone is not a reward.  Enter only when the result
                # panel was already seen or the frame proves a reward card
                # (a bright kill effect can pass the banner share alone).
                if self._reward_gate_open(observation):
                    self._enter_reward(observation, now,
                                       "post-match overlay: %s"
                                       % observation.screen.value)
                    self._step_reward(observation, now)
                    return
        if observation.screen in (Screen.OFFER, Screen.EVENT_SELECT) \
                and self._match_started:
            # A live scoreboard can pass the offer rule on a frame where the
            # player bar is behind a bush.  BACK here cancelled a real match;
            # once a match is open, this label is ignored until RESULT or a
            # named menu ends it.
            return
        if observation.screen == Screen.BRAWLER_SELECT:
            # The pre-match select ("Match starts in 3") follows our PLAY
            # inside the 25 s pick window.  It is not the collection: a tile
            # tap there abandons the match, and the old loop bounced between
            # this screen and MATCH for 15 minutes.  Wait for the countdown.
            if now - getattr(self, "_play_at", -1e9) <= 25.0:
                return
            # The match ended without a result panel, or the router dropped
            # us into the collection grid.  Leave MATCH at once: combat input
            # must stop on this frame, not after the blind grace.
            self._enter_pick(now)
            self._step_pick(observation, now)
            return
        if observation.screen in (Screen.OFFER, Screen.EVENT_SELECT):
            if self._awaiting is None:
                self._act("back_to_lobby", self.actions.back_to_lobby,
                          (Screen.LOBBY, Screen.MATCH, Screen.UNKNOWN), now)
            return
        if observation.screen in (Screen.MATCH, Screen.COUNTDOWN):
            self._maybe_nudge(observation, now, in_match=True)
            if not self._match_started:
                self._match_started = True
                self.stats.note_brawler(self._last_brawler)
                record = self.ledger.start(self._last_brawler or self.brawlers[0],
                                           self.mode, now,
                                           trophies_before=self.lobby_cups)
                record.mastery_before = self.stats.mastery_start
                record.mastery_after = self.mastery
                self._snap_counters()
        elif observation.screen == Screen.RESULT:
            self._enter_result(observation, now)
            self._step_result(observation, now)
        elif observation.screen == Screen.LOBBY:
            if (self._match_blind_since is not None
                    and now - self._match_blind_since
                    < self.policy.match_blind_grace):
                return
            self._read_lobby_cups(now, force=True)
            self.ledger.finish(now, reason="lobby without a result panel",
                               failure_state="lobby_without_panel", panel=False,
                               trophies_after=self.lobby_cups)
            self._enter_lobby(now)
        elif observation.screen == Screen.UNKNOWN:
            if (self._match_blind_since is not None
                    and now - self._match_blind_since
                    >= self.policy.match_blind_grace):
                self.ledger.finish(now, reason="match screen unknown",
                                   failure_state="match_unknown", panel=False)
                self._enter_recover(observation, now, "match screen unknown")
        elif observation.screen == Screen.MATCHMAKING:
            pass
        else:
            self._maybe_nudge(observation, now, in_match=True)

    def _mark_result_exit(self, screen: Screen, now: float | None = None) -> None:
        if self._result_exit is not None or self._last_result_action is None:
            return
        self._result_exit = self._last_result_action
        # The tap's own elapsed, not the wait for the next screen: a MATCH
        # can take 30 s to appear and that delay is not the exit time.
        self._result_exit_seconds = getattr(
            self, "_last_result_elapsed", None)
        current = self.ledger.current
        if current is not None:
            current.exit_action = self._result_exit
            current.exit_seconds = self._result_exit_seconds
        self._emit("result_exit", method=self._result_exit,
                   seconds=self._result_exit_seconds, screen=screen.value)

    def _step_result(self, observation, now: float) -> None:
        if observation.screen == Screen.RESULT:
            outcome = observation.signals.get("outcome")
            title = observation.signals.get("result_title")
            buttons = bool(observation.signals.get("result_buttons"))
            if outcome is None and not title and not buttons:
                # "Players found 6/10" is a matchmaking screen with a big
                # brawler, not a result panel: no title, no outcome and no
                # result button.  Result actions here close nothing and the
                # match never starts.  Wait for the match; recover only
                # after a longer grace.
                since = getattr(self, "_result_wait_since", None)
                if since is None:
                    self._result_wait_since = now
                    return
                if now - since >= 30.0:
                    self._result_wait_since = None
                    self._enter_recover(observation, now,
                                        "result label without evidence")
                return
            self._result_wait_since = None
            self._maybe_nudge(observation, now, in_match=False)
            if self._awaiting is not None:
                return
            if not self._result_sent:
                self.ledger.panel(observation,
                                  trophies_after=self._result_after())
                outcome = observation.signals.get("outcome")
                self._result_probe_frames += 1
                if (outcome not in ("victory", "defeat", "draw")
                        and self._result_probe_frames
                        < self.policy.result_probe_frames):
                    # Active pixel polling: each captured frame gets another
                    # chance to expose the title.  No fixed sleep and no
                    # guessed outcome; after the probe window the row stays
                    # unknown and the panel is still dismissed.
                    self._emit("result_probe",
                               frame=self._result_probe_frames,
                               title=observation.signals.get("result_title"),
                               buttons=bool(observation.signals.get(
                                   "result_buttons")))
                    return
                buttons = bool(observation.signals.get("result_buttons"))
                # Default: leave through the lobby.  PLAY AGAIN starts a
                # battle the live prewarm does not own unless this cycle owns
                # the rematch, so only the explicit rematch flow taps it and
                # then marks the new match as owned.
                expected = (Screen.LOBBY, Screen.MATCHMAKING,
                            Screen.LOADING, Screen.MATCH, Screen.COUNTDOWN)
                if self.rematch and hasattr(self.actions, "result_again"):
                    name, action = "result_again", self.actions.result_again
                else:
                    name, action = "continue_result", self.actions.continue_result
                self._result_sent = True
                self._result_started_at = now
                self._result_stage = 1
                self._last_result_action = name
                self._result_actions += 1
                self._last_result_elapsed = 0.0
                ok = self._act(name, action, expected, now, timeout=0.9)
                if not ok and name == "result_again":
                    # A device without the rematch control still gets the
                    # safe route: PROCEED and let the lobby own the next one.
                    name = "continue_result"
                    action = self.actions.continue_result
                    self._last_result_action = name
                    self._emit("result_fallback", reason="rematch refused",
                               action=name)
                    ok = self._act(name, action, expected, now, timeout=0.9)
                if name == "result_again" and ok:
                    self._play_owned = True
                self._emit("result_action", action=name, primary=True,
                           buttons=buttons, elapsed=0.0, ok=ok)
                return
            elapsed = now - self._result_started_at
            if (observation.screen == Screen.RESULT
                    and self._result_stage < 7
                    and elapsed >= self._result_stage * 1.0):
                # One PROCEED each second through the intro (stage 1 fired
                # at 0).  Each press names its own second so the row can
                # tell the primary from the retries; the animation swallowed
                # taps at 0 and 3.55 s, a steady press is tried first.
                self._result_stage += 1
                retry_name, retry_action = (
                    ("result_again", self.actions.result_again)
                    if self.rematch and hasattr(self.actions, "result_again")
                    else ("continue_result", self.actions.continue_result))
                label = "%s_%ds" % (retry_name, self._result_stage - 1)
                self._last_result_action = label
                self._last_result_elapsed = round(elapsed, 2)
                self._result_actions += 1
                self._act(label, retry_action,
                          (Screen.LOBBY, Screen.MATCHMAKING,
                           Screen.LOADING, Screen.MATCH, Screen.COUNTDOWN), now,
                          timeout=0.9)
                self._emit("result_action", action=label,
                           elapsed=round(elapsed, 2))
            elif (observation.screen == Screen.RESULT
                  and self._result_stage < 8
                  and elapsed >= self.policy.result_back_after):
                # PROCEED did not leave the panel.  BACK is the safe next
                # exit: it returns to the lobby without a rematch and
                # without a blind retry of the same button.
                self._result_stage = 8
                self._last_result_action = "back_to_lobby"
                self._result_actions += 1
                self._act("back_to_lobby", self.actions.back_to_lobby,
                          (Screen.LOBBY, Screen.MATCHMAKING,
                           Screen.LOADING, Screen.MATCH), now,
                          timeout=self.policy.result_primary_delay)
                self._emit("result_action", action="back_to_lobby",
                           elapsed=round(elapsed, 2))
            elif (observation.screen == Screen.RESULT
                  and self._result_stage < 9
                  and elapsed >= self.policy.result_center_after):
                # Neither button moved the panel: touch its centre once, then
                # use Android Back on the next step.
                center = getattr(self.actions, "result_center", None)
                if center is None:
                    return
                self._result_stage = 9
                self._last_result_action = "result_center"
                self._result_actions += 1
                self._act("result_center", center,
                          (Screen.LOBBY, Screen.MATCHMAKING,
                           Screen.LOADING, Screen.MATCH), now,
                          timeout=self.policy.result_primary_delay)
                self._emit("result_action", action="result_center",
                           elapsed=round(elapsed, 2))
            elif (observation.screen == Screen.RESULT
                  and self._result_stage < 10
                  and elapsed >= self.policy.result_back2_after):
                # The on-screen arrow is not a system BACK: on the victory
                # panel it sits on the banner.  Send Android BACK here.
                back = getattr(self.actions, "system_back", None)
                if back is None:
                    return
                self._result_stage = 10
                self._last_result_action = "system_back"
                self._result_actions += 1
                self._act("system_back", back,
                          (Screen.LOBBY, Screen.MATCHMAKING,
                           Screen.LOADING, Screen.UNKNOWN), now,
                          timeout=self.policy.result_primary_delay)
                self._emit("result_action", action="system_back",
                           elapsed=round(elapsed, 2))
            elif (observation.screen == Screen.RESULT
                  and self._result_stage < 11
                  and elapsed >= self.policy.result_double_back_after):
                back = getattr(self.actions, "system_back", None)
                if back is None:
                    return
                self._result_stage = 11
                self._last_result_action = "system_back"
                self._result_actions += 1
                self._act("system_back_again", back,
                          (Screen.LOBBY, Screen.MATCHMAKING,
                           Screen.LOADING, Screen.UNKNOWN), now,
                          timeout=self.policy.result_primary_delay)
                self._emit("result_action", action="system_back_again",
                           elapsed=round(elapsed, 2))
            elif (observation.screen == Screen.RESULT
                  and self._result_stage >= 11 and not self._result_stuck
                  and elapsed >= self.policy.result_stuck_after):
                self._result_stuck = True
                self._emit("result_panel_stuck", seconds=round(elapsed, 1),
                           exit=self._result_exit)
                # No exit responded.  Close and relaunch the app to a clean
                # lobby; the recover phase waits for the lobby and fails
                # only after relaunch_timeout.
                restart = getattr(self.actions, "restart_app", None)
                ok = False
                if restart is not None:
                    try:
                        ok = bool(restart())
                    except Exception as error:
                        self._emit("action_error", action="restart_app",
                                   error=str(error) or type(error).__name__)
                self._emit("recover", case="panel", attempt=1, limit=1,
                           action="restart_app", ok=ok,
                           reason="result panel stuck after the exit ladder")
                if not ok:
                    self._fail("result panel stuck and no restart", now,
                               "panel")
                    return
                self._restart_wait = now
                self._enter(FarmPhase.RECOVER, "result panel stuck", now)
            return
        if observation.screen in (Screen.MATCHMAKING, Screen.LOADING,
                                  Screen.COUNTDOWN):
            # The continue moved the game past the panel into the queue.  The
            # result phase must not keep probing a pre-match screen and miss
            # the next real panel; hand it to the lobby.
            owned = bool(self._play_owned or (self._result_sent and
                         self._last_result_action in ("result_again",
                                                      "continue_result")))
            self._enter_lobby(now)
            self._play_owned = owned
            return
        if observation.screen in (Screen.LOBBY, Screen.OFFER,
                                  Screen.EVENT_SELECT):
            if observation.screen == Screen.LOBBY:
                self._mark_result_exit(Screen.LOBBY, now)
                # A lobby reached from RESULT starts both reads here, not
                # only when the 10-minute window closes.
                self._start_cup_sampling(now)
                self._enter_lobby(now)
            elif self._awaiting is None:
                # A shop, pass or event page is not a match.  Leave it with
                # Android Back; never tap a card or a price control.
                self._act("back_to_lobby", self.actions.back_to_lobby,
                          (Screen.LOBBY, Screen.MATCH, Screen.UNKNOWN), now)
        elif observation.screen == Screen.MATCH:
            # A result panel's lookalike bar read as a player and opened a
            # row 25 ms after the panel closed.  Only a frame with the match
            # clock is the next match; otherwise re-read the panel.
            if not observation.signals.get("clock"):
                self._emit("match_unproven", phase="result",
                           player=bool(observation.signals.get("player")))
                return
            # PLAY AGAIN skips the lobby.  There are no two reads to make,
            # so close the row honestly instead of losing it.
            self._mark_result_exit(Screen.MATCH, now)
            if self.ledger.current is not None:
                self.ledger.finish(now, reason="result confirmed, no lobby",
                                   panel=True, trophies_after=None)
            self._result_reached = False
            self._cup_active = False
            self._cup_done = True
            self._enter_match(now)
        else:
            self._maybe_nudge(observation, now, in_match=False)

    def _reward_gate_open(self, observation) -> bool:
        """A reward overlay is entered only from a named card or after RESULT.

        The 16:47 row closed as reward_no_panel on an UNKNOWN arena frame
        with a kill effect, 20 s before the real panel.  A reward card reads
        OFFER or MATCHMAKING (the two real 720p captures); UNKNOWN before a
        result is a live frame with a bright effect, whatever its banner.
        """
        if self._result_reached:
            return True
        if observation is None or observation.screen is Screen.UNKNOWN:
            return False
        return self._reward_overlay_proven()

    def _reward_overlay_proven(self) -> bool:
        """A reward card, never a live match with a bright effect.

        The banner share alone fired on a live frame at 07:28:06 (a kill
        effect) and closed the row while the match clock still read 1:37.
        The clock is the stronger evidence: a live match is never a
        post-match reward, whatever the banner says.
        """
        frame = self._last_frame
        if frame is None:
            return False
        try:
            from .hud import match_signals
            live = bool(match_signals(
                frame, frame.shape[1], frame.shape[0])["match"])
        except Exception:
            live = False
        if live:
            return False
        try:
            # A real result panel carries a bright banner too (0.037 on the
            # 720p defeat capture) and no match clock.  It is the panel, not
            # a reward card: never hand it to the reward ladder.  A live
            # arena frame with a bright kill effect reads UNKNOWN and has no
            # clock either; its coloured floor (bottom_colour 0.99, grid
            # texture 1.03 in the 16:42 capture) is the proof it is a match.
            # That frame closed the 16:39 row as reward_no_panel 25 s before
            # the real panel appeared.
            from .fullauto import Screen as _Screen
            from .fullauto import ScreenVision as _Vision
            observation = _Vision().read(frame)
            if observation.screen == _Screen.RESULT:
                return False
            signals = observation.signals or {}
            if (signals.get("bottom_colour", 0.0) >= 0.90
                    and signals.get("grid_texture", 0.0) >= 0.80):
                return False
        except Exception:
            pass
        return _reward_banner_share(frame) >= REWARD_BANNER_WHITE

    def _enter_reward(self, observation, now: float, reason: str) -> None:
        """Name a post-match reward overlay and keep its ledger row open.

        The overlay has no outcome rows and no PLAY AGAIN, so it is not a
        result panel.  The row stays open: the real panel often appears after
        the reward sequence, and closing here lost those panels.  The row
        closes with `panel: false` only when the overlay leads to the lobby or
        a new match without a panel, or on the stuck path.
        """
        if self.phase != FarmPhase.REWARD:
            self._enter(FarmPhase.REWARD, reason, now)
            self._reward_stage = 0
            self._reward_started_at = now
            self._reward_actions = 0
            self._reward_stuck = False
            self._reward_screen = observation.screen
            self._emit("reward_enter", screen=observation.screen.value,
                       reason=reason, signals=dict(observation.signals))
        else:
            self._reward_screen = observation.screen

    def _close_reward_row(self, now: float) -> None:
        """Finish a row that ended in a reward overlay without a result panel.

        Only called when the overlay leaves to the lobby, starts a new match,
        or gets stuck: a real panel gets its own close with `panel: true`.
        """
        if self.ledger.current is None:
            return
        self.ledger.finish(
            now, reason="reward overlay without a result panel",
            failure_state="reward_no_panel", panel=False)

    def _step_reward(self, observation, now: float) -> None:
        """Close one reward overlay and go back to the lobby.

        BACK first (safe on a shop or a pass page), then the centre tap, then
        the measured continue zone, then BACK again.  Every action has a
        settle window and the whole step has a hard timeout with a reason.
        """
        if observation.screen == Screen.LOBBY:
            self._emit("reward_exit", method="lobby",
                       actions=self._reward_actions,
                       screen=(self._reward_screen.value
                               if self._reward_screen is not None else None))
            self._close_reward_row(now)
            self._enter_lobby(now)
            return
        if observation.screen in (Screen.MATCH, Screen.COUNTDOWN):
            self._close_reward_row(now)
            self._enter_match(now)
            return
        if observation.screen == Screen.RESULT:
            self._enter_result(observation, now)
            self._step_result(observation, now)
            return
        elapsed = now - self._reward_started_at
        if elapsed >= self.policy.reward_timeout and not self._reward_stuck:
            self._reward_stuck = True
            self._emit("reward_stuck", seconds=round(elapsed, 1),
                       actions=self._reward_actions,
                       screen=observation.screen.value)
            self._close_reward_row(now)
            self._enter_recover(observation, now,
                                "reward overlay did not close")
            return
        if self._awaiting is not None:
            return
        expected = (Screen.LOBBY, Screen.MATCH, Screen.COUNTDOWN,
                    Screen.RESULT, Screen.MATCHMAKING, Screen.OFFER,
                    Screen.EVENT_SELECT, Screen.UNKNOWN)
        if self._reward_stage == 0:
            self._reward_stage = 1
            self._reward_actions += 1
            self._act("reward_back", self.actions.back_to_lobby,
                      expected, now, same_ok=True,
                      timeout=self.policy.reward_center_after)
            self._emit("reward_action", action="back_to_lobby", stage=1)
        elif (self._reward_stage == 1
              and elapsed >= self.policy.reward_center_after):
            self._reward_stage = 2
            self._reward_actions += 1
            center = getattr(self.actions, "result_center", None)
            if center is not None:
                self._act("reward_center", center, expected, now,
                          same_ok=True,
                          timeout=(self.policy.reward_continue_after
                                   - self.policy.reward_center_after))
                self._emit("reward_action", action="result_center", stage=2)
            else:
                self._reward_stage = 3
        elif (self._reward_stage == 2
              and elapsed >= self.policy.reward_continue_after):
            self._reward_stage = 3
            self._reward_actions += 1
            self._act("reward_continue", self.actions.continue_result,
                      expected, now, same_ok=True,
                      timeout=(self.policy.reward_back_after
                               - self.policy.reward_continue_after))
            self._emit("reward_action", action="continue_result", stage=3)
        elif (self._reward_stage == 3
              and elapsed >= self.policy.reward_back_after):
            self._reward_stage = 4
            self._reward_actions += 1
            self._act("reward_back", self.actions.back_to_lobby,
                      expected, now, same_ok=True,
                      timeout=(self.policy.reward_center2_after
                               - self.policy.reward_back_after))
            self._emit("reward_action", action="back_to_lobby", stage=4)
        elif (self._reward_stage == 4
              and elapsed >= self.policy.reward_center2_after):
            self._reward_stage = 5
            self._reward_actions += 1
            center = getattr(self.actions, "result_center", None)
            if center is not None:
                self._act("reward_center", center, expected, now,
                          same_ok=True,
                          timeout=(self.policy.reward_timeout
                                   - self.policy.reward_center2_after))
                self._emit("reward_action", action="result_center", stage=5)

    def _step_recover(self, observation, now: float) -> None:
        if observation.screen == Screen.LOBBY:
            if self.idle_disconnects:
                self.disconnect_resolved += 1
                self._emit("disconnect_resolved",
                           count=self.disconnect_resolved,
                           reloads=self.disconnect_reloads,
                           restarts=self.disconnect_restarts,
                           connection_reloads=self.connection_reloads,
                           connection_restarts=self.connection_restarts)
            self.idle_disconnects = 0
            self.disconnect_reloads = 0
            self.connection_reloads = 0
            self.connection_restarts = 0
            self._connection_next_at = None
            self._restart_wait = None
            self.ledger.finish(now, reason="recovered to lobby",
                               failure_state="disconnect", panel=False)
            self._enter_lobby(now)
            return
        if self._restart_wait is not None:
            # A connection dialog that comes back after the relaunch is the
            # network still down, not a failed relaunch: answer it with the
            # connection retry path instead of waiting out the timeout.
            if (observation.screen == Screen.DISCONNECT
                    and observation.signals.get("dialog_kind") == "connection"):
                self._restart_wait = None
            else:
                # The app was force-stopped and relaunched.  It needs one
                # load, not a stream of taps on the old dialog.  The
                # relaunch has its own timeout; the recover timer must not
                # stop it early.
                if now - self._restart_wait >= self.policy.relaunch_timeout:
                    self._fail("relaunch did not reach the lobby", now,
                               "relaunch")
                else:
                    self._phase_since = now
                return
        if observation.screen == Screen.MATCH:
            self.connection_reloads = 0
            self.connection_restarts = 0
            self._connection_next_at = None
            self._enter_match(now)
            return
        if observation.screen == Screen.RESULT:
            self.connection_reloads = 0
            self.connection_restarts = 0
            self._connection_next_at = None
            self._enter_result(observation, now)
            self._step_result(observation, now)
            return
        if observation.screen == Screen.DISCONNECT:
            if self._awaiting is not None:
                return
            if observation.signals.get("dialog_kind") == "connection":
                self._step_connection(now)
                return
            if self.disconnect_restarts >= self.policy.max_disconnect_restarts:
                # The cap is a real failure, after several reconnects.
                self._fail(
                    "disconnect came back after %d restarts"
                    % self.disconnect_restarts, now, "disconnect")
                return
            attempt = self.recovery_cases.get("disconnect", 0) + 1
            limit = self.policy.max_disconnect_dismissals
            if attempt > limit:
                self._fail("disconnect dialog did not clear", now,
                           "disconnect")
                return
            self.recovery_cases["disconnect"] = attempt
            self._emit("recover", case="disconnect", attempt=attempt,
                       limit=limit, action="dismiss_dialog",
                       reason="disconnect dialog")
            if self.idle_disconnects >= 2 or self.disconnect_reloads >= 2:
                # Two appearances (or two unanswered RELOAD taps): the
                # renderer will keep showing this modal.  Force-stop once,
                # relaunch, then wait for the lobby above.
                restart = getattr(self.actions, "restart_app", None)
                ok = False
                if restart is not None:
                    try:
                        ok = bool(restart())
                    except Exception as error:
                        self._emit("action_error", action="restart_app",
                                   error=str(error) or type(error).__name__)
                self.disconnect_restarts += 1
                # A new restart begins a new dismissal budget; the old
                # count would hit the limit and stop the session.
                self.recovery_cases["disconnect"] = 0
                self._emit("action", action="restart_app", ok=ok)
                self._emit("disconnect_restart",
                           count=self.disconnect_restarts,
                           appearances=self.idle_disconnects)
                if not ok:
                    self._fail("could not restart the app after disconnect",
                               now, "relaunch")
                    return
                self.disconnect_reloads = 0
                self._restart_wait = now
                return
            self.disconnect_reloads += 1
            self._emit("disconnect_reload", count=self.disconnect_reloads,
                       appearance=self.idle_disconnects)
            self._act("dismiss_dialog", self.actions.dismiss_dialog,
                      (Screen.LOBBY, Screen.MATCH, Screen.RESULT,
                       Screen.LOADING, Screen.UNKNOWN), now)
            return
        self._maybe_nudge(observation, now, in_match=False)

    def _step_connection(self, now: float) -> None:
        """Retry the Try again / Reload button with a growing wait.

        A network drop can last minutes.  Restarting the app after two taps
        only showed the same dialog again, so the connection path keeps its
        own budget: a few taps with backoff, then one restart, and the same
        again until the lobby returns or the restart budget is spent.
        """
        if (self._connection_next_at is not None
                and now < self._connection_next_at):
            return
        if self.connection_restarts >= self.policy.max_connection_restarts:
            self._fail("connection dialog did not clear", now, "disconnect")
            return
        if self.connection_reloads >= self.policy.max_connection_dismissals:
            restart = getattr(self.actions, "restart_app", None)
            ok = False
            if restart is not None:
                try:
                    ok = bool(restart())
                except Exception as error:
                    self._emit("action_error", action="restart_app",
                               error=str(error) or type(error).__name__)
            self.connection_restarts += 1
            self.connection_reloads = 0
            self._connection_next_at = None
            self._phase_since = now
            self._emit("action", action="restart_app", ok=ok)
            self._emit("connection_restart",
                       count=self.connection_restarts,
                       reloads=self.connection_reloads)
            if not ok:
                self._fail("could not restart the app after connection lost",
                           now, "relaunch")
                return
            self._restart_wait = now
            return
        self.connection_reloads += 1
        delays = self.policy.connection_backoff or (2.0,)
        delay = delays[min(self.connection_reloads - 1, len(delays) - 1)]
        self._connection_next_at = now + delay
        self._phase_since = now
        self._emit("connection_reload", count=self.connection_reloads,
                   delay=delay)
        self._act("dismiss_dialog", self.actions.dismiss_dialog,
                  (Screen.LOBBY, Screen.MATCH, Screen.RESULT,
                   Screen.LOADING, Screen.UNKNOWN), now)

    # ------------------------------------------------------------- transitions
    def _enter(self, phase: FarmPhase, reason: str, now: float) -> None:
        previous = self.phase
        self.phase = phase
        self.state = PHASE_STATE[phase]
        self.entered_at = now
        self._phase_since = now
        self._awaiting = None
        self._unknown_since = None
        self._back_attempts = 0
        self._dialog_tried = False
        if phase in (FarmPhase.LOBBY, FarmPhase.PICK):
            self._result_sent = False
            self._match_started = False
            self._recover_attempts = 0
            self._match_blind_since = None
        if phase == FarmPhase.PICK:
            if previous != FarmPhase.PICK and self._pick_since is None:
                self._pick_phase = "choose"
                self._pick_confirm_at = None
                self._pick_since = now
            if previous != FarmPhase.PICK:
                self._pick_captures = 0
                self._pick_capture_at = 0.0
                self._pick_points = []
                self._pick_countdown_saved = False
                self._pick_try = 0
            self._pick_lobby_since = None
        if phase == FarmPhase.LOBBY:
            self._pick_since = None
            self._pick_confirm_at = None
            self._pick_backs = 0
            self._pick_give_up_at = None
            self._pick_lobby_since = None
            self.idle_disconnects = 0
            self.disconnect_reloads = 0
            self.connection_reloads = 0
            self.connection_restarts = 0
            self._connection_next_at = None
            self._restart_wait = None
        if phase == FarmPhase.MATCH:
            self._pick_since = None
        path = self._save_state_frame(self.last_screen)
        self._emit("state", previous=previous.value, phase=phase.value,
                   reason=reason, node=self.last_screen.value,
                   frame=self.frame_count, timestamp=round(time.time(), 3),
                   path=path)

    def _menu_stall(self, screen: Screen, now: float) -> None:
        """Eight seconds on one node: a bounded BACK, then a clean stop.

        This used to restart the app every third stall and jump to IDLE,
        which reset the lobby phase timer: a weak lobby could restart for
        ever without ever reaching `lobby_timeout`.  The stall is now one
        named `lobby` recovery, so the same budget that guards the lobby
        timeout also guards the menu that never moves.
        """
        self._screen_stamp = now
        self._screen_stalls += 1
        self._emit("menu_stall", screen=screen.value,
                   count=self._screen_stalls)
        self._recover_attempt(
            "lobby", now, "menu stalled on %s" % screen.value,
            "back_to_lobby", self.actions.back_to_lobby,
            (Screen.LOBBY, Screen.MATCH, Screen.UNKNOWN,
             Screen.LOADING, Screen.OFFER))

    def _enter_lobby(self, now: float) -> None:
        self._play_owned = False
        self._pick_step = "header"
        self._pick_step_at = now
        self._enter(FarmPhase.LOBBY, "lobby screen", now)

    def _enter_pick(self, now: float) -> None:
        if self.phase != FarmPhase.PICK:
            self._pick_step = "header"
            self._pick_step_at = now
            self._pick_try = 0
            # A new pick gets a fresh mastery read; three misses on a faded
            # panel must not leave the bar empty for the rest of the run.
            self._mastery_failures = 0
            self._mastery_at = -1e9
            self._grid_at = -1e9
            self._grid_tries = 0
            self._grid_failures = 0
            self._pick_named = False
            self._pick_name_at = -1e9
        self._enter(FarmPhase.PICK, "brawler grid", now)

    def _enter_match(self, now: float) -> None:
        if self.phase == FarmPhase.RESULT:
            # A start from RESULT (PLAY AGAIN) owns a new row; the previous
            # result was closed above if it had not been already.
            self._match_started = False
        if self.phase == FarmPhase.PICK:
            # The match started without a tap: this is the confirmation the
            # pick screen was real.  Save only now, not on a LOBBY or loading
            # transition.
            self._confirm_pick()
        if self.phase != FarmPhase.MATCH:
            self._enter(FarmPhase.MATCH, "match screen", now)
            self._match_blind_since = None
            # A new match owns a new result panel.  PLAY AGAIN can go from
            # one result straight into the next match without a lobby, so the
            # old "continue already sent" flag must not suppress its tap.
            self._result_sent = False
            self._result_delta = None
            self._result_reached = False
            self._result_stats_read = False
            self._result_stats_tries = 0
            self._result_stats_at = -1e9
            self._result_probe_frames = 0
            self._cup_active = False
            self._cup_done = False
            self._match_activity_since = now
            self._last_joystick_at = now
            self._last_attack_at = now
        if not self._match_started:
            self._match_started = True
            # A lobby reached after this match is the post-match lobby even
            # when the result panel was missed: read the cups there instead
            # of waiting for a panel that may never be detected.
            self._result_reached = True
            self.stats.note_brawler(self._last_brawler)
            record = self.ledger.start(self._last_brawler or self.brawlers[0],
                                       self.mode, now,
                                       trophies_before=self.lobby_cups)
            record.mastery_before = self.stats.mastery_start
            record.mastery_after = self.mastery
            self._snap_counters()

    @staticmethod
    def _discover_bot(capture_frame, on_brawler):
        """The live bot behind the callbacks the route already passes.

        `live.py` builds the cycle next to the bot and hands over the bot's
        capture method and the brawler callback.  Both close over the bot, so
        its dodge report is reachable without a second wiring path.  A caller
        that passes `combat_source` explicitly wins over this discovery.
        """
        candidates = []
        owner = getattr(capture_frame, "__self__", None)
        if owner is not None:
            candidates.append(owner)
        for cell in getattr(on_brawler, "__closure__", None) or ():
            try:
                candidates.append(cell.cell_contents)
            except ValueError:
                continue
        for value in candidates:
            if (getattr(value, "dodge_report", None) is not None
                    or getattr(value, "combat_report", None) is not None):
                return value
        return None

    def _combat_reports(self) -> list:
        """The per-match source of dodges and avoidable deaths, if any."""
        source = self.combat_source
        if source is None:
            source = getattr(self, "_bot_hint", None)
        reports = []
        if source is None:
            return reports
        for name in ("combat_report", "dodge_report"):
            report = getattr(source, name, None)
            if report is not None and hasattr(report, "summary"):
                reports.append(report)
        if not reports and hasattr(source, "summary"):
            reports.append(source)
        return reports

    @property
    def _counter_device(self):
        """The device the playstyle writes to, when the adapter names it.

        `MenuActions.device` is the raw menu device; the combat gate is a
        different object and owns the live per-kind counters.
        """
        return (getattr(self.actions, "combat_device", None)
                or getattr(self.actions, "device", None))

    def _snap_counters(self) -> None:
        """Fix the device and combat counters at the match start."""
        device = self._counter_device
        snap: dict = {}
        if device is not None:
            kinds = getattr(device, "kinds", {}) or {}
            snap["actions"] = int(getattr(device, "actions", 0) or 0)
            snap["supers"] = int(kinds.get("super", 0) or 0)
            snap["moves"] = int(kinds.get("move", 0) or 0)
            snap["attacks"] = int(kinds.get("attack", 0) or 0)
        snap["idle"] = int(getattr(self, "idle_attacks", 0) or 0)
        for report in self._combat_reports():
            try:
                says = report.summary()
            except Exception:
                continue
            for key, field in (("successful", "dodge_successful"),
                               ("attempted", "dodge_attempted"),
                               ("avoidable_deaths", "avoidable_deaths")):
                value = says.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    snap[field] = int(value)
        self._counter_snap = snap or None

    def _match_counters(self) -> dict:
        """The deltas since the match started, for the ledger provider.

        `actions` is every touch the input gate let through; `super` is the
        per-kind counter.  The dodge totals and the avoidable deaths come
        from the loop's report, diffed against the match-start snapshot so a
        row never carries another match's numbers.  A missing source leaves
        the field absent; the ledger writes null, not a made-up zero.
        """
        data = dict(getattr(self, "combat_counts", None) or {})
        device = self._counter_device
        snap = getattr(self, "_counter_snap", None)
        # No late snapshot: a row closed from another process never measured
        # the start, and a made-up zero would read as "the playstyle sent
        # nothing" when it really means "not measured".  Null is honest here.
        if device is not None and snap is not None and "actions" in snap:
            actions = int(getattr(device, "actions", 0) or 0) - snap["actions"]
            kinds = getattr(device, "kinds", {}) or {}
            supers = int(kinds.get("super", 0) or 0) - snap["supers"]
            moves = (int(kinds.get("move", 0) or 0)
                     - snap.get("moves", 0))
            attacks = (int(kinds.get("attack", 0) or 0)
                       - snap.get("attacks", 0))
            # Every input the gate let through: the taps (attacks and
            # supers, counted in `actions`) plus the joystick moves.  Before
            # this the "actions" column only counted taps and matched the
            # attack column exactly.
            data["actions_sent"] = max(0, actions) + max(0, moves)
            data["supers_fired"] = max(0, supers)
            data["moves_sent"] = max(0, moves)
            data["attacks_sent"] = max(0, attacks)
            # Every attack through the gate is the playstyle's (or the
            # bot's own fight tap); the anti-idle goes through the menu
            # actions and never increments this counter.
            data["play_attacks"] = max(0, attacks)
        if snap is not None and "idle" in snap:
            # Two sources, two columns.  The menu actions' attacks are the
            # anti-idle; the gate's `attack` kind counts every attack the
            # playstyle (or the bot's own fight tap) sent.  The anti-idle
            # never passes the gate, so this copy is the real split.
            data["idle_attacks"] = max(
                0, int(self.idle_attacks) - int(snap["idle"]))
        if snap is None:
            return data
        for report in self._combat_reports():
            try:
                says = report.summary()
            except Exception:
                continue
            for snap_key, live_key, out in (
                    ("dodge_successful", "successful", "dodges_good"),
                    ("dodge_attempted", "attempted", "dodges_total"),
                    ("avoidable_deaths", "avoidable_deaths",
                     "avoidable_deaths")):
                before = snap.get(snap_key)
                after = says.get(live_key)
                if before is None or after is None or out in data:
                    continue
                data[out] = max(0, int(after) - int(before))
        return data

    def _enter_result(self, observation, now: float) -> None:
        self._play_owned = False
        if self.phase != FarmPhase.RESULT:
            self._enter(FarmPhase.RESULT, "result panel", now)
            self._result_sent = False
            self._result_started_at = 0.0
            self._result_stage = 0
            self._last_result_action = None
            self._result_exit = None
            self._result_stuck = False
            self._result_actions = 0
            self._result_reached = True
            self._cup_active = False
            self._cup_done = False
            self._cup_samples = []
            self._cup_due = []
            self._result_stats_read = False
            self._result_stats_tries = 0
            self._result_stats_at = -1e9
            self._result_probe_frames = 0
            self._result_wait_since = None
            # Do not OCR the panel before the first button.  A slow OCR pass
            # once held PLAY AGAIN for 6.6 s, and the result sequence then
            # collapsed into one burst.  The lobby reads own the cup value.
            self._result_delta = None
            self._emit("ocr_deferred", kind="result")
            self._note_chores("result")
            self.ledger.panel(observation,
                              trophies_after=self._result_after())

    def _enter_recover(self, observation, now: float, reason: str) -> None:
        if self.phase != FarmPhase.RECOVER:
            self.recoveries += 1
            if self.recoveries > self.policy.max_recoveries:
                self._fail("too many recoveries", now, "recover_limit")
                return
            self._enter(FarmPhase.RECOVER, reason, now)
            self._recover_attempts = 0
            if self.ledger.current is not None:
                self.ledger.finish(now, reason=reason,
                                   failure_state="disconnect", panel=False)
        self._step_recover(observation, now)

    # --------------------------------------------------------------- actions
    def _act(self, name: str, action, expected, now: float,
             same_ok: bool = False, then=None, timeout=None) -> bool:
        if self._awaiting is not None:
            return False
        try:
            ok = bool(action())
        except Exception as error:
            ok = False
            self._emit("action_error", action=name,
                       error=str(error) or type(error).__name__)
        self._last_action = name
        self._last_action_ok = ok
        self._emit("action", action=name, ok=ok)
        if not ok:
            self._failed_actions += 1
            if self._failed_actions >= 5:
                self._fail("five actions were refused", now, "action_refused")
            return False
        self._failed_actions = 0
        self._awaiting = {
            "name": name,
            "expected": tuple(expected),
            "at": now,
            "same_ok": bool(same_ok),
            "then": then,
        }
        if timeout is not None:
            self._awaiting["timeout"] = float(timeout)
        return True

    def _confirmed(self, observation, now: float) -> bool:
        pending = self._awaiting
        if pending is None:
            return False
        if observation.screen in pending["expected"]:
            if observation.screen == Screen.UNKNOWN:
                return False
            if pending["same_ok"]:
                if observation.selection_changed is not False:
                    return True
                return now - pending["at"] >= 1.5
            return True
        return False

    def _device_stamp(self, name: str) -> float:
        device = getattr(self.actions, "device", None)
        try:
            return float(getattr(device, name, 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def _maybe_nudge(self, observation, now: float,
                     in_match: bool = False) -> None:
        if self._awaiting is not None:
            return
        if observation.screen not in (Screen.LOBBY, Screen.MATCH):
            return
        if in_match and observation.screen == Screen.MATCH:
            self._match_activity(now)
            return
        if not in_match:
            # The lobby has no idle timeout; a nudge there only opens menus
            # (it opened the Bull card, then the collection).
            return
        if now - self._last_nudge < self.policy.nudge_interval:
            return
        nudge = getattr(self.actions, "nudge", None)
        if nudge is None:
            return
        self._last_nudge = now
        try:
            nudge(in_match)
            self._emit("nudge", in_match=bool(in_match))
        except Exception as error:
            self._emit("nudge_error", error=str(error) or type(error).__name__)

    def _match_activity(self, now: float) -> None:
        """Keep one joystick touch every 2 s and one attack every 3 s."""
        if self._match_activity_since is None:
            self._match_activity_since = now
        last_touch = max(self._last_joystick_at,
                         self._match_activity_since,
                         self._device_stamp("last_touch_at"))
        if now - last_touch >= self.policy.joystick_interval:
            nudge = getattr(self.actions, "nudge", None)
            ok = False
            if nudge is not None:
                try:
                    ok = bool(nudge(True))
                except Exception as error:
                    self._emit("nudge_error",
                               error=str(error) or type(error).__name__)
            if ok:
                self._last_joystick_at = now
                self.idle_touches += 1
                self._emit("idle_touch", kind="joystick",
                           seconds=round(now - last_touch, 2))
        last_attack = max(self._last_attack_at,
                          self._match_activity_since,
                          self._device_stamp("last_attack_at"))
        if now - last_attack < self.policy.attack_interval:
            return
        attack = getattr(self.actions, "attack", None)
        if attack is None:
            return
        try:
            ok = bool(attack())
        except Exception as error:
            ok = False
            self._emit("attack_error",
                       error=str(error) or type(error).__name__)
        if ok:
            self._last_attack_at = now
            self.idle_attacks += 1
            self._emit("idle_attack", seconds=round(now - last_attack, 2))

    # -------------------------------------------------------------- timeouts
    def _timeout_check(self, now: float) -> None:
        elapsed = now - self._phase_since
        limit = {
            FarmPhase.LOBBY: self.policy.lobby_timeout,
            FarmPhase.PICK: self.policy.pick_timeout,
            FarmPhase.MATCH: self.policy.match_timeout,
            FarmPhase.RESULT: self.policy.result_timeout,
            FarmPhase.RECOVER: self.policy.recover_timeout,
        }.get(self.phase)
        if limit is None or elapsed < limit:
            return
        reason = "%s stuck for %.0fs" % (self.phase.value, elapsed)
        # A stall gets one bounded exit per case before the run stops.  BACK
        # is a menu action, never combat input, and it is the same safe exit
        # the unknown path already uses.  The counters live for the session:
        # a run that keeps stalling must stop, not reset its budget.
        case = {FarmPhase.LOBBY: "lobby", FarmPhase.MATCH: "match",
                FarmPhase.RESULT: "panel"}.get(self.phase)
        if case is not None:
            self._recover_attempt(
                case, now, reason, "back_to_lobby",
                self.actions.back_to_lobby,
                (Screen.LOBBY, Screen.MATCH, Screen.RESULT,
                 Screen.MATCHMAKING, Screen.LOADING, Screen.UNKNOWN))
            return
        if self.phase == FarmPhase.PICK:
            self.ledger.finish(now, reason="pick timeout",
                               failure_state="pick_timeout", panel=False)
        self._fail(reason, now, self.phase.value)

    def _unknown_recovery(self, observation, now: float) -> None:
        """Unknown frame: wait, one BACK, then one exit-to-lobby, then stop."""
        if (not self._dialog_tried
                and looks_like_idle_dialog(self._last_frame)):
            self._dialog_tried = True
            self._act("dismiss_dialog", self.actions.dismiss_dialog,
                      (Screen.LOBBY, Screen.MATCH, Screen.RESULT,
                       Screen.LOADING, Screen.UNKNOWN), now)
            return
        if self._awaiting is not None:
            if (self._awaiting["name"] in ("back_once", "exit_to_lobby")
                    and now - self._awaiting["at"] >= self.policy.unknown_grace):
                self._awaiting = None
            else:
                return
        self._back_attempts += 1
        if self._back_attempts in (1, 2):
            attempts = self.recovery_cases.get("unknown", 0) + 1
            self.recovery_cases["unknown"] = attempts
            self._emit(
                "recover", case="unknown", attempt=attempts, limit=2,
                action=("back_once" if self._back_attempts == 1
                        else "exit_to_lobby"),
                frames=self._unknown_streak,
                reason="screen unknown for %.0fs in %d frames" % (
                    now - (self._unknown_since or now), self._unknown_streak))
        if self._back_attempts == 1:
            self._act("back_once", self.actions.back_to_lobby,
                      (Screen.LOBBY, Screen.MATCH, Screen.RESULT,
                       Screen.LOADING, Screen.MATCHMAKING), now)
        elif self._back_attempts == 2:
            self._act("exit_to_lobby", self.actions.back_to_lobby,
                      (Screen.LOBBY, Screen.MATCH, Screen.RESULT,
                       Screen.LOADING), now)
        else:
            self._fail("screen unknown for %.0fs" % (now - (self._unknown_since or now)),
                       now, "unknown")

    def _recovery_limit(self, case: str) -> int:
        return {
            "loading": self.policy.max_loading_restarts,
            "lobby": self.policy.max_lobby_retries,
            "match": self.policy.max_match_exits,
            "panel": self.policy.max_panel_exits,
            "disconnect": self.policy.max_disconnect_dismissals,
        }.get(case, 0)

    def _recover_attempt(self, case: str, now: float, reason: str,
                         action_name: str, action, expected) -> bool:
        """One named exit from a stall, or a clean stop when it is spent.

        The event says the case, the attempt and the limit, so the log alone
        answers which branch ran and why the run ended.  A pending action is
        cleared first: the stall owns the frame, and a tap from a screen that
        is already gone must not block the exit.
        """
        limit = self._recovery_limit(case)
        attempts = self.recovery_cases.get(case, 0) + 1
        if attempts > limit:
            self._fail(reason, now, case)
            return False
        self.recovery_cases[case] = attempts
        self._emit("recover", case=case, attempt=attempts, limit=limit,
                   action=action_name, reason=reason)
        self._awaiting = None
        self._phase_since = now
        self._screen_stamp = now
        self._screen_stalls = 0
        return self._act(action_name, action, expected, now)

    def _fail(self, reason: str, now: float, failure_state: str) -> None:
        if self.phase == FarmPhase.ERROR:
            return
        if self.ledger.current is not None:
            self.ledger.finish(now, reason=reason,
                               failure_state=failure_state, panel=False)
        self.phase = FarmPhase.ERROR
        self.state = CycleState.ERROR
        self.entered_at = now
        self.stop_reason = "farm: %s" % reason
        self.stats.note_status("stopped")
        self.stats.write(now, force=True)
        self._emit("stop", reason=self.stop_reason,
                   recoveries=self.recoveries, failure_state=failure_state,
                   cases=dict(self.recovery_cases))

    def record(self, event: str, **fields) -> None:
        """Write one timestamped event to the cycle's log."""
        self._emit(event, **fields)

    def _emit(self, event: str, **fields) -> None:
        record = {"t": round(time.time(), 4), "event": event,
                  "state": self.state.value, "phase": self.phase.value}
        record.update(fields)
        self.events.append(record)
        if self.log is not None:
            try:
                self.log.write(record)
            except (OSError, TypeError, ValueError):
                self.log = None
