# Round 73: the draft brief

## What changed

- `vanta/core/draft.py`: `team_brief()` wraps `ban_advice()`, `recommend()` and
  `vs_picks()` into one line for the whole draft: the top threat to ban
  (ranked modes only), the best first pick (owned filter and bans applied) and
  the top snapshotted answer to the foes already known (`foes=`). The result
  keeps `ban`, `pick`, `answer`, `foes`, `line` and `has_meta`; a foe with no
  counter in the snapshot prints `no counter for <foe>` instead of a guess.
- `vanta/core/draft_cli.py`: `--brief` prints `brief · <mode> · <map>` then
  the line (`ban Piper · pick Piper · answer Shelly to Bull`); `--vs` feeds the
  foes, `--banned` skips names already off the board, `--json` prints the
  object, and no snapshot adds `local fit only`.
- `vanta/ui/pages/draft_card.py`: the History draft co-pilot card shows the
  same `brief:` line under the status; it wraps at 390 px and is rewritten on
  every map cycle, reload and mode change.
- `vanta/ui/i18n.py`: `draft.brief` and `draft.no_pick` in Spanish, English
  and Portuguese.
- `tests/test_draft.py`: two brief cases (ban, pick and answer; foes and bans;
  no-counter line; no snapshot). `tests/test_draft_cli.py`: one `--brief` case
  with `--vs` and `--json`. `tests/test_ui_app.py`: the card brief line.
- `docs/renders/draft-brief-{1920x1080,1440x900,390x844}.png`: captured on a
  hidden zero-alpha window and reviewed.

## Sample rules

- The ban target is the enemy's gain (full pool, owned filter lifted); the
  pick is our own best after the owned filter and `--banned`. They can be the
  same brawler and the line then reads `ban Piper · pick Piper`.
- A foe only gets an answer from the snapshot counters; with no snapshot the
  line says `no counter for <foe>`.
- Modes without a ranked draft get no ban part.

## Sources

1. Draft Lookout: draft board with tier lists, counters and a pick reason. https://draftlookout.com/app
2. Brawl Vision: per-brawler, per-map and per-mode battle history. https://brawlvision.com/en/battle-history
3. Brawlify: brawler stats, win rates and streaks. https://brawlify.com/
4. Brawl Insights: filters, long-term stats and pick suggestions. https://brawlinsights.com/en
5. Brawl Stars Draft guides (pick order and bans): https://brawlstars.fandom.com/wiki/Draft

## Limits

- Local files and saved matches only; no external API, no telemetry, no
  invented meta numbers.
- Verified with unit tests, hidden-window captures and the README/CLI/English
  checks; not against Brawl Stars or a live draft.
