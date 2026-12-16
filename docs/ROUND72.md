# Round 72: local draft co-pilot on History

## What changed

- `vanta/core/draft.py`: a local draft co-pilot. `normalise_snapshot()` cleans a version 1 meta snapshot (`source`, `updated`, optional `owned`, `brawlers` with tier/score/counters/synergy, `maps` with picks), ignores unknown ids and maps, drops duplicates and self-counters, and clamps scores to 0..1. `load_snapshot()` / `load_from_dir()` return `(snapshot, error)`; `export_snapshot()` writes `draft-meta.json`; `write_template()` writes an editable starter file with the current map slot. `recommend()` ranks the roster for one mode and map from the picker's raw fit, the coach's edge, the meta score (weight 0.12), and the map's pick order (0.10, 0.07, 0.04). Each row keeps base fit, draft score, own W-L (shown after two decided matches), meta tier/score, map pick rank, counter and synergy names, and a why line. An `owned` list filters the pool when it is non-empty.
- `vanta/ui/pages/draft_card.py`: the **draft co-pilot** card at the top of History. Shows the current mode and map, three flat rows with draft score, base fit, reasons, own record, meta/map tags, counters and synergy. Controls: **map** cycles the mode's maps, **meta** writes the loaded snapshot or a starter template to `logs/draft-meta.json`, **load** reads it and shows missing/invalid errors in the card and the log. The card re-fits when wrapped rows grow and auto-loads an existing `logs/draft-meta.json`.
- `vanta/ui/pages/history.py`: builds the card before the live card and refreshes it on every history reload.
- `vanta/ui/i18n.py`: `draft.*` and `log.draft_*` strings in Spanish, English and Portuguese.
- `tests/test_draft.py`: 8 headless tests for snapshot cleaning, rejection, template/export/load, missing/broken files, own sample rules, meta + map lift and reasons, owned filter, and map slug/fallback resolution.
- `tests/test_ui_app.py`: one hidden Tk test for the card's default state, missing-file error, template export, meta load, top row and why line, and map cycle.
- `docs/renders/draft-1920x1080.png`, `draft-1440x900.png`, `draft-390x844.png`: captured on a private desktop and reviewed.

## Sample rules

- Own W-L appears only after two decided matches; before that the card shows `own 0/2` or `own 1/2` when a session exists. Open sessions are never counted as losses.
- A snapshot without brawlers or maps is treated as absent by `recommend()` and shows `local fit only`.
- Map keys may be the numeric map id or its slug; a map from another mode falls back to the mode's default map.

## Sources

1. Draft Lookout: draft board with tier lists, counters, builds and a pick reason. https://draftlookout.com/app
2. BrawlVision: per-brawler, per-map and per-mode battle history and performance. https://brawlvision.com/en/battle-history
3. Brawlify: brawler stats, win rates, streaks and battle log. https://brawlify.com/
4. Brawl Insights: advanced filters, long-term stats and pick suggestions. https://brawlinsights.com/en
5. PylaAI: local screen-only bot dashboard, profiles and match history. https://github.com/PylaAI/PylaAI

## Limits

- Local files and saved matches only; no external API, no telemetry, no OCR, no invented meta numbers.
- The snapshot is the player's own notes; the picker's base fit stays visible beside the draft score.
- Verified with headless tests, hidden Tk checks and private-desktop renders; not against Brawl Stars or a live draft.
