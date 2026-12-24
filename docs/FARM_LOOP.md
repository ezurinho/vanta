# The farm loop

`FarmCycle` answers one frame at a time. `FarmLoop` names the chain around
it, writes one line per change and keeps the recovery cases the cycle
reports. A shadow run replays saved frames through the same code with a
recorded device: no window, no emulator and no input.

```
python -m vanta.core.farmloop --frames captures/states --prefix state-
```

## States

| State | Entered when | Leaves to | Notes |
|---|---|---|---|
| `idle` | the process starts | any first screen | no tap before the first read |
| `lobby` | the lobby template is accepted | `pick`, `match` | taps PLAY only with a trophy read and a strong template |
| `pick` | the brawler grid has a real SELECT button | `match` | reads the brawler name, mastery and grid counts |
| `match` | a player bar or the countdown is visible | `result` | no menu tap; combat input only |
| `result` | a result title, its buttons or a printed trophy sign is visible | `requeue` | reads the outcome and the combat row; a titleless Showdown panel gets `victory` or `defeat` from the printed sign |
| `requeue` | the panel is left | `lobby` or `match` | PLAY AGAIN goes to the next match; PROCEED/BACK goes to the lobby |
| `recover` | a named stall needs its exit | `lobby`, `match` | one tap per attempt, then stop |
| `stopped` | a limit is spent | — | the stop line keeps the reason and the case |

A result that leaves to a lobby writes two lines: `result -> requeue` (left
the panel) and `requeue -> lobby`. A result that goes straight into the next
match writes `result -> requeue` and `requeue -> match`. `requeues` counts
the pairs once.

The transition log is `<work>/transitions.jsonl`; one JSON object per line
has `t`, `from`, `to`, `reason`, `frame` and `phase`. The cycle also writes
its own `state` lines, so a node change and a loop step can be told apart.

## Recovery

Every branch has a named case, a retry budget in `FarmPolicy` and a clean
stop. A branch never sleeps and never retries without a new frame.

| Case | Trigger | Action | Limit | Stop reason |
|---|---|---|---|---|
| `loading` | LOADING for `loading_timeout` (45 s), or a connecting screen (`connecting: 1`) for `connecting_timeout` (90 s) | `restart_app` | 1 | `loading` |
| `lobby` | LOBBY for `lobby_timeout` (30 s) without progress, or 8 s on one menu node | `back_to_lobby` | 2 | `lobby` |
| `match` | MATCH for `match_timeout` (900 s) | `back_to_lobby` | 2 | `match` |
| `panel` | RESULT for `result_timeout` (45 s) | `back_to_lobby` | 3 | `panel` |
| `disconnect` | an Idle Disconnect dialog | `dismiss_dialog` | 5 | `disconnect` |
| `connection` | a connection lost / session conflict dialog | `dismiss_dialog` (2-15 s backoff), then `restart_app` | 8 taps, 3 restarts | `disconnect` |
| `unknown` | UNKNOWN for `unknown_grace` (4 s) | BACK, BACK again | 2 | `unknown` |

Each exit that runs appends one `recover` event with `case`, `attempt`,
`limit`, `action` and `reason`, and increments `recovery_cases[case]`. The
timeout after the budget appends the `stop` line instead of another exit. A
disconnect dialog also cancels a pending menu tap: the game is gone, so
waiting the 20 s confirmation would leave the dialog untouched. A RECOVER
that outlives `recover_timeout` (60 s) stops with the case `recover` and has
no retry of its own.

A match that ends without a result panel is not a panel stall: the next
lobby closes the row with `lobby_without_panel` and the loop requeues. The
`panel` case is a panel that appears and does not close.

A sitting also ends cleanly when every brawler in the farm plan reached its
target (`plan done: every brawler reached its target`) or when the known net
trophies since the cycle started reach the trophy stop (`trophy stop: lost N
trophies`). A plan row may be a trophy target, a win-streak target
(`bull=w3`), a wins target (`carl=wins10`) or a matches target
(`shelly=matches25`): a streak row is skipped once the brawler's current win
run over the ledger rows reaches the target, and a loss resets the run; a
wins row is skipped once the brawler's total wins reach the target; a matches
row is skipped once its decided matches (wins, losses and draws) reach the
target. A streak target wins over wins, matches and trophies for the same
brawler, and wins and matches win over trophies. All of them set
`retry_failures` off so the live loop stops instead of retrying, and the
night daemon stops when it reads that reason in the status file.

The farm's ledger, stats file and captures live under `FarmCycle.data_root`:
the app data folder when the exe is frozen (`resources.farm_root()`), the
checkout root in development, or the explicit `root` a caller passes. The
`push all` button on the Brawlers page builds a plan from the last grid
trophies in `farm-stats.json`: every known brawler under 1000 trophies,
lowest first, up to `MAX_PLAN` rows. `python -m vanta plan --push-all`
builds the same plan from the command line and prints the plan text;
`--target 500` (or 100, 250, 750, 1000) sets the target instead of 1000.
The Brawlers page note adds `N of M done` and the next brawler from the last
grid read, using `farmplan.plan_progress`, and `python -m vanta plan
--progress` prints the same figures on the command line. The `clear plan`
button in the targets row empties the plan in one click. The `ladder` button
in the targets row builds a plan that raises every known brawler one target
at a time: each brawler under the cap gets the next plan target above its
trophies (0 -> 100, 250 -> 500, 750 -> 1000), lowest first, using
`farmplan.ladder_plan`. `python -m vanta plan --ladder [--target N]` builds
the same plan from the command line.

The lobby, match and panel stalls are proven with chosen observations and
short policies. The disconnect and loading branches are also proven on saved
pixels (`captures/states/...-disconnect.png`, `...-loading.png`).

## Shadow run on saved frames

```
python -m vanta.core.farmloop --frames captures/states \
    --prefix state-20261209-150 --step 0.5 --work logs/shadow-farm
```

`ShadowClock` advances 0.5 s per frame, so the timeouts are exercised at a
compressed pace. `ShadowActions` records every tap and sends nothing. The
cycle writes its ledger, stats and crops under `--work`.

Measured in this pass, 76 frames from one saved session:

- 37.5 simulated seconds, 13 recorded calls, 11 accepted menu actions;
- 3 results and 3 requeues: two `result -> requeue -> match`, one
  `result -> requeue -> lobby`;
- 8 entries into a match, 3 disconnect recoveries, ended in the lobby;
- 0 stops, 0 errors, 0 skipped frames.

The tape is a slice: it starts on a match and has no 45 s load and no 900 s
match, so those two limits are proven by the tests, not by this run. The log
shows the label the bot used for each frame.

This named log is emitted by the shadow harness. The live session drives the
same `FarmCycle` through `step`/`confirm`, and its own `state` lines name the
phases, but it does not write the `requeue` pair.

## What is not measured

- No live run. MuMu has services running but no player window, and the owner
  rule forbids opening one. Every number above comes from saved pixels.
- No real DRAW frame; the mapping exists and is untested on pixels.
- The grid reads 8 of 12 counts (BEA now reads 115); ALLI and three others
  still have no confirmed number.

## Tests

- `tests/test_farmloop.py`: the named chain, requeue both ways, the log, the
  real result-to-lobby pair.
- `tests/test_farm_recovery.py`: every recovery branch, the disconnect
  preemption, the clean stops, and the real disconnect and loading frames.
- `tests/test_shadowfarm.py`: frame loading, clock steps, the per-frame log
  and the stop after three frame errors.
