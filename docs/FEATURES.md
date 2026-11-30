# Feature audit

What the paid client ships, what Wraith has today, and what the difference is
worth. "Today" means this commit, not the roadmap.

| Capability | Paid client | Wraith today | Notes |
|---|---|---|---|
| Playstyle format | `.pyla`, JSON header + Python | same | Existing playstyles run unchanged |
| Playstyle sandbox | exec with `__builtins__ = {}` | same, audited whitelist | `bool` is missing there too; we match it on purpose |
| Brawl Ball API | `find_ball`, `ball_kick_point`, `is_in_brawlball_goal` | implemented | Kick point only exists while you actually hold the ball |
| Pathfinding | `move_towards`, `find_path` | A* over walls, body-radius inflation | No corner cutting |
| Screen capture | scrcpy / bettercam | `MssSource` interface | Same idea |
| Touch input | ADB | ADB + joystick + curved swipes | Humanised |
| Detection models | ONNX entity + wall models | `OnnxDetector` + NMS + YOLO decoder | **Model files not included** |
| Lobby automation | yes | no | Roadmap |
| Match logging | yes | no | Roadmap |
| Web UI | yes | no | Roadmap |
| Auto update | yes | no | Roadmap |
| **Health in the API** | **no** | **yes** (`player_hp`) | The paid client detects bars but never passes them |
| **Ammo in the API** | **no** | **yes** (`ammo`) | Same |
| **Ball velocity** | inferred from frames only | exposed | Interception gets a better input |
| **Offline test suite** | none public | 27 tests, runs a real playstyle | The point of this repo |
| **Simulation harness** | no | yes (`--selftest`) | Develop without the game |

## What "twice as good" needs

1. Model files. Detection is the whole game: without boxes there is no world.
   YOLO weights for entities, walls, bushes and the ball, trained on frames
   captured from the same emulator resolution.
2. HP and ammo wired end to end (interface exists, model classes do not).
3. A Brawl Ball simulator so a playstyle can play thousands of matches a minute
   instead of one every three minutes.

Items 1 and 2 turn the two blind spots of the paid client into decisions. Item 3
is what actually makes a playstyle good: iteration speed.
