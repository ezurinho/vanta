# Round 68: training focus, recent form and matches CSV

## What changed

- `vanta/core/coach.py`: `training_plan()` focuses the worst losing brawler with a real sample (`FOCUS_MIN_FINISHED = 2`) and reuses `playstyle_report()` for the suggested style; `form_comparison()` compares the newest five decided matches with the previous five (`FORM_WINDOW = 5`); `export_matches_csv()` writes the local match CSV and `export_coach_report()` now writes it beside the Markdown.
- `vanta/ui/pages/profile.py`: the coach note adds the `focus:` and `form:` lines only when the core says the sample is enough; existing last-session and coach-note lines stay.
- `vanta/ui/i18n.py`: `profile.focus`, `profile.focus_plain`, `profile.form_compare` in Spanish, English and Portuguese.

## Sample rules

- Focus needs two finished matches on one brawler with at least one loss; a winner-only brawler is never flagged. Playstyle suggestion needs the existing two finished playstyle matches.
- Form needs ten decided matches (five recent, five previous). Open sessions are ignored.

## Limits and sources

- Only sessions this app recorded under `learning.json`; no external API or telemetry.
- Verified with unit tests and hidden Tk tests, not against Brawl Stars or an emulator.
- Sources: BrawlStarsAICoach player-stats (sample size, one adjustment next session), BrawlUp BrawlScore (action plan and recent trend from real battles), Brawl Vision (per-brawler history), Brawl Tools (battle insights: recent form and best brawlers).
