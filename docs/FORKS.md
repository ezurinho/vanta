# The Pyla forks: what each one teaches

PylaAI is the original screen-only Brawl Stars bot, and most of the ecosystem is
forks of it. This page is the map: who does what, which idea is worth taking,
and what VANTA already has. Written after reading the sources and the READMEs,
not the marketing pages.

Licence note: upstream is CC BY-NC 4.0 (no selling). We take *ideas* and write
our own code; no fork's code is copied into this repository.

## The map

| Fork | Source | What it is |
|---|---|---|
| **PylaAI** | `PylaAI/PylaAI` | Upstream. v0.8.x open; v0.9+ closed, four YOLO models (terrain segmentation, entities with a ground point, mode elements, projectiles). Flask dashboard, Discord bot, scrcpy + ADB. |
| **PylaAi-XXZ** | `xxz-888/PylaAi-XXZ` | Showdown trio: analog joystick, teammate follow with hysteresis, team spacing, passive roam, poison-fog escape, wall unstuck + semicircle escape, place-based trophy tracking. Ships a full wall-model pipeline (capture → dataset → train → install). |
| **Pyla-RL** | `CodeBanana69/Pyla-RL` | Showdown: predictive aim, combat-strafe dodge, farm-plan queue, IPS/performance profiles, multi-instance, Discord/Telegram control. |
| **PylaAI-N** | `NorphyOG/PylaAI-N` | Behaviour trees, PPO survival policy with verification monitors, HSV projectile detector, pathfinder, spatial memory, HP estimator, visual ammo reader, water detector, combo engine. |
| **PylaMydd** ("Mydd's fork") | `myddxyz/pylamydd` | IPS governor, state finder by template matching + HSV, lobby automation, trophy observer, recovery events. |
| **Amethyst** | `kittenello/Amethyst` | Multi-instance, no GUI/console, push-all, notifiers; core from PylaAI + XXZ. |
| **lucid-pyla** | `Shurtug/lucid-pyla` | Combat AI, perception, live web debug view. |
| **Pyla-showdown** | `c2camlow/pylashowdown` | Showdown-only state machine (defensive vs aggressive), models not bundled. |
| **IrisAI** | `rarebinary/IrisAI` | macOS, local-first, `.iris` playstyles. |
| **PylaAI-V2** | `euclo/PylaAI-V2` | Early snapshot, no new ideas. |
| **PylaAI-OP** | `MrMuff1nn/PylaAI-OP` | XXZ lineage, same Showdown playbook (analog joystick, teammate follow, passive roam, fog, unstuck), without the trio spacing. |
| **Pyla-Skrilya** | `HOSTI1315/Pyla-Skrilya` | Branched from XXZ. Adds a FastAPI + SPA panel (stats, per-brawler queue, settings), Push All via the Brawl Stars API, brawler-selection OCR, MuMu support with a 50 ms TCP probe that cuts ADB connection from ~54 s to ~2 s, and an experimental performance-profile system. |
| **Lemon-PYLA** | `LemonPepStep/Lemon-PYLA` | PySide6 desktop app around the same core: pre-flight validation (queue, models, ADB), stale-frame timeout, crash recovery, auto ADB reconnect, configurable IPS cap, debug screenshots on stuck. |
| **PylaAI-Biomistik-Realese** | `Biomistik-Official/PylaAI-Biomistik-Realese` | Browser setup wizard, up to five emulator profiles on distinct ADB ports, Telegram/Discord control, and upstream Oct-2026 models that add terrain and spawnable detection. |
| **VvokAI** | local copy in `C:\VvokAI` | Six models (pose, tile, close tile, terrain, terrain segmenter, in-game), a `dodge/` package (tracker, solver, threat, damage sense, per-enemy gun models, HSV palette), `tactics.py` (intents, archetypes, characters with noise, commit windows), `agent/` (aim, arena, brain, navigation), scrcpy control socket, launcher + panel. |
| **kzh-ai, Aisen's fork, Better-PylaAI** | — | No public source found. Mydd V1/V2 are the PylaMydd lineage; "MultiInstance" is a feature in XXZ/RL/Amethyst/Biomistik, not a separate repository. Guessing would be worse than saying so. |

## Ideas worth having, and where we stand

| Technique | Who | VANTA today | Verdict |
|---|---|---|---|
| Analog joystick, not WASD | XXZ, RL, VvokAI | `AdbDevice` is analog; the real gap is one-finger ADB | Adopt scrcpy control socket (multitouch, ~10 ms) |
| Predictive aim (lead the body) | RL, upstream v1.0 | `intercept` + `_track_enemies` | Have it |
| Combat strafe dodge | RL, VvokAI | `threats.dodge` perpendicular, plus close-in for short range | Have it |
| Projectiles as their own class | upstream v0.9, VvokAI | `projectile` class + tracking | Have it (needs the model) |
| HSV projectile fallback | PylaAI-N, VvokAI `palette` | tried and measured, then reverted | Not by colour: on the two real captures the warm rule finds the maps' own props (6 on the Duo frame, 5 on the MuMu one, on the sampled grid), and the two-frame movement check still returned them. **Later (blocked)**: the movement tracker needs a capture of a shell in the air |
| Per-enemy gun/reload model | VvokAI `EnemyGun` | `threats.Guns` exists and is tested, but no playstyle consumes it yet | Engine capability; the playstyle rule was measured and reverted |
| Behaviour tree | PylaAI-N | imperative playstyle with staged blocks | Later: the playstyle is already stage-ordered |
| RL survival policy | PylaAI-N | — | Not now: needs 3k+ episodes and a game-accurate sim |
| Spatial memory of lost targets | PylaAI-N, VvokAI | `track_enemies` keeps an unmatched track at its last position for `TRACK_MEMORY` (2 s); the loop publishes it as `enemy_memory`, never as `enemy_tracks`/`enemy_history`, so no aim rule leads a body behind a bush | Have it |
| HP estimator from pixels | PylaAI-N, VvokAI `damage` | `read_hp` over the sprite + enemy bars | Have the reader, needs real frames |
| State finder by templates | PylaMydd, Skrilya (OCR) | none (stage needs a player box) | **Next**: lobby/match without a model |
| Wall/bush model pipeline | XXZ tools | none | **Phase 3**: capture, label, train, install |
| IPS governor + performance profiles | PylaMydd, RL, Skrilya, Lemon | `--input-bench`, loop stats | Later: belongs to the live loop |
| Recovery (relaunch, idle dialog, frozen feed, stale frame) | XXZ, Skrilya, Lemon | none | **Phase 2**, with the live loop |
| Fast ADB connect probe | Skrilya | none (we `adb connect` and wait) | **Next**: 54 s to 2 s is a session, not a detail |
| Pre-flight validation | Lemon | none | Phase 2: check queue, models, ADB before start |
| Poison fog escape | XXZ | none | Phase 3, needs a `fog` class |
| Wall unstuck + semicircle escape | XXZ | native A* in the sandbox | Not now: A* does not get stuck |
| Team spacing / follow with hysteresis | XXZ | tried, measured, reverted | Reverted: cost kills in our bench |
| Passive roam when alone and safe | XXZ | none (the bot holds a point) | Later: a slow rotation is cheaper than eating a skillshot standing still |
| Damage sense from HP drops | VvokAI `dodge/damage.py` | HP is read and a drop is attributed to the earliest live threat; a drop with no tracked shell is `threat_missed` | One drop is one hit; gas and two hits in one frame are explicit limits, not smoothed away |
| Intents + commit windows | VvokAI `tactics.py` | stage blocks, no committed intent | Later: press/hold/cover/flank/retreat/support with `COMMIT_SECONDS` beats re-deciding every frame |
| Archetype character with noise | VvokAI `tactics.py` | one playstyle for every brawler | Later: aggression/patience/cover per archetype, jittered, stops the bot being predictable |
| Multi-instance | XXZ, RL, Amethyst | — | Last |
| Push-all queue + trophy API | XXZ, RL | — | Last |

## What we took from them

`vanta/core/threats.py::Guns` keeps one firing model per enemy body: last shot, its
own reload estimate (EWMA), and shell attribution — a new shell belongs to the
nearest body behind it, or, at birth (no velocity yet), to the nearest muzzle.
Bodies are matched to their guns one to one through `tracking.pair`, and a
shell born closer to the player or a teammate than to the body is a friendly
shot and arms nobody. `reloading_enemies` reaches every playstyle.

**No playstyle consumes it today.** The rule was written and measured, then
reverted (see below); the capability stays because it is the correct model of
a two-on-one and the live game is where it will be proven, not this bench.

Measured, honestly:

- Nine unit tests cover attribution, the muzzle case, two bodies walking into
  each other, the player's own shell, a teammate's shell, point-blank fire, a
  shell flying *at* a body, and a body that teleports.
- Reload state is live: 18.7% of solo frames and 4.8% of trio frames have at
  least one body marked reloading.
- The **playstyle rule was tried and reverted**. Three consumers (push only
  when every gun in the fight is empty, prefer shooting the body that cannot
  answer, close the stand-off) moved gem_grab to 7.6 kills / 0.49 taken solo
  and 6.4 / 0.15 trio: about 0.3 kills traded for 0.07 less damage taken, with
  the objective unchanged at 10/10 and 100%. That is not a win, so the
  playstyle is back to the learned global rhythm and the bench is back to its
  record: solo 10/10, 100%, 7.7 kills, 8.57 dealt, 0.36 taken; trio 10/10,
  100%, 6.8, 6.76, 0.09 (re-measured on the v1.2 walls).
- `Guns` stays as an engine capability (`reloading_enemies` reaches every
  playstyle) because it is correct, tested and cheap; what is missing is a
  bench where 2v1 happens often enough to prove a rule, not the model.
- Found while measuring: `share` (the stand-off distance) never changed the
  joystick *direction*, so the old `PUNISH` window was invisible to movement;
  it only ever showed up through target choice. Any future punish rule has to
  change a decision, not a distance.

## What the forks change in the plan

The readiness plan expected *one* model. The forks that ship models split them,
from three to six specialised ones (open upstream v0.8: three; XXZ and
PylaAI-N: four; VvokAI: six), or pair one model with HSV fallbacks:

- terrain/walls (the hard one: upstream's wall model reports 100k images and
  45 h of training, and XXZ ships the capture/label/train/install pipeline),
- entities (player, enemy, teammate, with a ground point),
- mode elements (ball, gem, safe, zone, trophy),
- projectiles,
- HUD pieces (bars, ammo, super ring).

That is better than one 16-class model: each part can be retrained alone, and a
miss in one class cannot poison the others. Phase 3 should train the wall model
first (it gates pathing and cover), then entities, then projectiles — the HSV
fallback can carry the dodge until the projectile model exists.
