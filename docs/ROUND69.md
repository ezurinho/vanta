# Round 69: per-mode pick and the coach report on the command line

## What changed

- `vanta/core/learning.py`: `mode_rows(mode_id=None)` returns one row per brawler
  for one mode, or across every mode, with lifetime counters, `rate` and
  `win_rate` (`None` until the first decided match). Open-only brawlers sort
  after the decided ones instead of showing a 0% rate.
- `vanta/core/coach.py`: `mode_brawler_report(learning, mode_id)` picks the
  brawler with the best own record in that mode (`FOCUS_MIN_FINISHED = 2`
  decided matches there), marks `confident` at four finished and 55% (the same
  line as the playstyle pick), keeps every row as evidence and writes the
  `best in <mode>: <brawler> W-L (rate)` text or the matches it still needs.
  `playstyle_report()` now reads every mode when `mode_id` is empty, and
  `coach_report_text()` adds the `## mode pick` section and headers `all modes`
  when no mode is given.
- `vanta/core/coach_cli.py`: `python -m vanta coach [--mode ID]` prints the
  report on stdout, reads `learning.json` and writes nothing; `--mode all` is
  the default and an unknown mode id exits 2 with the list of modes.
- `vanta/__main__.py`: `coach` is dispatched beside `setup`, `doctor`, `pyla`,
  `harness`, `capture` and `bench`.
- `vanta/ui/pages/profile.py`: the coach note adds `best in <mode>: ...` only
  when the mode has a pick; the existing last-session, focus, form and base
  lines stay. `vanta/ui/i18n.py`: `profile.mode_pick` in Spanish, English and
  Portuguese.

## Sample rules

- Mode pick needs two decided matches on one brawler in that one mode; wins in
  another mode never crown it. Open sessions are listed, never counted.
- `confident` needs four finished matches and a 55% win rate, the same
  threshold the playstyle pick uses.

## Limits and sources

- Only sessions this app recorded under `learning.json`; no external API or
  telemetry. Nothing is written by the CLI command.
- Verified with unit tests and hidden Tk tests, not against Brawl Stars or an
  emulator.
- Sources: BrawlIQ (win rate by brawler and mode, sample visible), BrawlUp
  BrawlScore (picks judged on real battles and stated sample), Brawl Tools
  (best brawlers and results by game mode).
