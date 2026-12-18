# Round 75: live draft, why and win rate by map and mode

## What changed

- `vanta/core/draft.py`: `live_draft()` takes the enemy picks in order and
  returns, for each foe, the best snapshotted answer that is still free (an
  earlier answer is not offered twice), its reason, `covered`, and the line
  `vs Bull: Shelly · vs Piper: no counter`; a foe without a counter in the
  snapshot says `no counter` instead of guessing. `winrate_table()` returns
  the own mode record (`wins`, `finished`, `rate`, `mode_source`), the
  snapshot map rate for the chosen map, every map of the mode with its rate
  and the snapshot mode rates, and the line
  `mode own 75% (3-1) · map 52%` (`mode no decided games`, `map no data` when
  there is nothing real to show). `team_brief()` now carries `why` with the
  reason of the ban, the pick and the answer. `normalise_snapshot()` accepts
  an optional `winrate` on brawler rows, map rows and a `modes` object
  (fraction 0..1, percent, or `55%`) and a row that only has a winrate is
  kept. `_rate()` is the pure parser; `recommend()` says `local fit` when a
  row has no other reason.
- `vanta/ui/pages/draft_card.py`: the History draft co-pilot card adds an
  enemy box (name or id, then Enter, or the `enemy` button; up to five, the
  oldest drops out; `clear` empties the list), a `why:` line, a `live:` line
  and a `winrate:` line. Picks and the plan skip the enemies; the brief, the
  live line, the why and the winrate refresh on every enemy added. The card
  still wraps at 390 px.
- `vanta/ui/i18n.py`: `draft.why`, `draft.why_none`, `draft.live`,
  `draft.live_none`, `draft.winrate`, `draft.foe_add`, `draft.foe_clear`,
  `draft.foe_hint` in English, Spanish and Portuguese.
- `tests/test_draft.py`: live answers in pick order, no-counter honesty,
  why per decision, rate parsing, winrate table with own record and snapshot
  map, empty state.
- `tests/test_ui_app.py`: card enemy box, live line, why, winrate, duplicate
  foe, clear.
- `tests/test_update_exe_asset.py`: the real v0.5.78 release shape (LICENSE,
  SHA256SUMS.txt, VANTA.exe only) parsed and downloaded through a fake
  opener; `check_for_update` reads the real API shape.
- `docs/renders/draft-live-{1920x1080,1440x900,390x844}.png`: captured on a
  hidden zero-alpha window and reviewed.

## Updater verification

The real release v0.5.78 carries `VANTA.exe` (91,455,171 bytes),
`SHA256SUMS.txt` (`<hash>  VANTA.exe`, two spaces) and `LICENSE`. A live check
of `check_for_update("0.5.77")` returned `available=True`, version `0.5.78`,
asset `VANTA.exe`; `download_update` fetched the exe, matched the SHA-256
and staged `payload/VANTA.exe`; the `UpdateController` moved from `idle` to
`available` with the same asset. No zip is needed.

## Sample rules

- `live:` reads `vs <foe>: <answer>` per enemy in pick order, `·` between
  pairs; `vs <foe>: no counter` when the snapshot has no counter for it.
- `why:` reads `ban <reason> · pick <reason> · answer <reason>` from the
  same rows the card shows; `no data to explain` when every reason is empty.
- `winrate:` prefers the own learning store for the mode; the snapshot map
  rate is used only when the file carries one.
- Map win rates are not stored by the learning record: without snapshot
  `winrate` the line says `map no data`.

## Sources

1. DraftMeta: live drafter that shows the best pick with its breakdown (`vs Brock +2.6%`, `strong on Flowing Springs +1.4%`, chance to win now). https://draftmeta.com/
2. Brawl Counter: ranked draft assistant that re-ranks counters in real time as enemy and ally picks are added. https://brawlcounter.com/draft
3. Brawl Draft: the board re-ranks after every tap and breaks the top pick into the components that moved the score. https://brawldraft.com/faq
4. MetaPick AI: draft tool where typing a brawler name and Enter fills a pick, with map win rate, counters and synergy. https://metapick-ai.com/draft-tool
5. Slesdrafts: live draft reader with pick/win/ban rates per brawler, mode and map. https://slesdrafts.com/
