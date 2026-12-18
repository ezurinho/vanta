# Round 74: draft history

## What changed

- `vanta/core/draft.py`: `history_path()`, `load_history()`, `history_add()`,
  `history_result()` and `history_line()` keep `draft-history.json` in the
  logs folder with the last 10 drafts, newest first (`mode`, `map_id`,
  `map_name`, `ban`, `pick`, `answer`, `foes`, `line`, `result`, `at`). A
  repeated brief (same mode, map and line) moves to the top instead of
  duplicating, old rows are cut at 10, bad JSON reads as an empty list, and
  `result` only keeps `w`, `l` or empty.
- `vanta/core/draft_cli.py`: `--history` saves the current brief, prints
  `history · <n> drafts` and the `last:` line; `--result w|l` names the
  outcome and, alone, marks the newest saved draft; `--json` prints the entry,
  the list and the line. An unknown result exits 2.
- `vanta/ui/pages/draft_card.py`: the History draft co-pilot card records each
  new brief once (keyed on mode, map and brief line) and shows a `history:`
  line under the brief; it wraps at 390 px.
- `vanta/ui/i18n.py`: `draft.history` in Spanish, English and Portuguese.
- `tests/test_draft.py`: one history case (empty, add, cap at 10, dedupe,
  result mark, bad JSON, no saved draft, line without pick).
  `tests/test_draft_cli.py`: one `--history`/`--result` case.
  `tests/test_ui_app.py`: the card history line and file.
- `docs/renders/draft-history-{1920x1080,1440x900,390x844}.png`: captured on a
  hidden zero-alpha window and reviewed.

## Sample rules

- The history is local only: one JSON file in the logs folder, no network.
- `last:` reads `<mode> · ban <name> · pick <name> · <result>`; the result
  part is left out when the draft has none.
- An empty history reads `no drafts yet`.

## Sources

1. Slesdrafts: live draft reading plus team scouting over the match history of a team. https://slesdrafts.com/
2. MetaPick AI: draft tool with a personal game history per brawler and mode. https://www.metapick-ai.com/
3. Brawlytix Ranked Drafter: keeps the draft in the browser for 24 hours so a player can review it. https://brawlytix.com/ranked-drafter
4. Brawl Planet Ranked Draft Helper: map, bans and picks board with record of the draft. https://www.brawlplanet.com/powerleague/draft
