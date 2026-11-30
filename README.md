# Brawl Wraith

An open bot for Brawl Stars. It reads the emulator's screen, decides, and plays
through ADB. No memory reading, no client patching.

**Status: pre-alpha.** The engine, the playstyle runtime and the offline test
harness work today. The vision models and the live loop need an emulator and
model files.

## Every mode, one brain

Modes are **data**, not one file per game: 20 modes with their win condition and
weights (objective, fight, defend, survive). A playstyle reads `mode_weights` and
`objective_point` and plays Gem Grab, Heist, Hot Zone, Bounty, Knockout, Showdown
or Brawl Ball without knowing which one it is in. The paid client ships Brawl
Ball and Showdown only.

## Why another bot

- **Same playstyle API as the paid client**, so existing `.pyla` files run
  unchanged. `playstyles/ball_hawk.pyla` is a 1,700-line Brawl Ball brain that
  runs here with its tests.
- **It exposes what the paid client hides**: `player_hp`, `ammo`,
  `super_charge`. A bot that can see its health can retreat; one that cannot
  can only fight.
- **Testable offline.** The suite runs a playstyle over synthetic worlds with no
  game, no GPU and no emulator. Every behaviour is a test, not a claim.
- **Human hands.** Reaction delay, tremor and curved swipes, so no two frames
  are identical.
- **The loop keeps its memory.** One playstyle instance for the whole match, so
  cooldowns, ball history and timers survive frame to frame.
- **Inputs obey the engine.** `ActionQueue` turns sixty attack calls a second
  into one real tap per 0.5 s, exactly like the paid client.
- **Matches are logged** as JSONL: every frame is replayable offline.

## Quickstart

```bash
pip install -e .
python -m brawl_wraith --selftest
python -m unittest discover -s tests
```

## Layout

```
brawl_wraith/   engine: geometry, nav, world, playstyle API, sandbox, vision, input,
               loop, action queue, stage machine, match logger, mode registry
playstyles/     playstyles (*.pyla), same format as the paid client
tests/          offline suite, no game required
docs/           architecture and the feature audit
```

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.
