# Round 70: weekly recap, mode breakdown and HTML coach report

## What changed

- `vanta/core/coach.py`: `weekly_recap()` compares the last seven days with the seven before using the dated saved rows (timestamp zero stays out; prior week with no decided match yields no delta). `mode_breakdown()` totals sessions, W-L, win rate, goals and time per mode. `coach_report_text()` adds the week line and a `## by mode` table. `coach_report_html()` builds one self-contained dark HTML page with inline CSS, no scripts and escaped cells; `export_coach_html()` writes it and `export_coach_report()` now writes Markdown, HTML and CSV together.
- `vanta/ui/pages/profile.py`: adds the `week:` and `modes:` lines when the data supports them and an **html** button beside **export**.
- `vanta/ui/ui_app_actions.py`: `export_coach_html()` logs the saved path.
- `vanta/ui/i18n.py`: `profile.week`, `profile.week_plain`, `profile.modes`, `profile.export_html` and the export log line in Spanish, English and Portuguese.

## Sample rules

- Weekly recap reads the last 25 saved sessions only; undated rows are skipped. The previous-week comparison needs at least one decided match in each week.
- Mode breakdown counts open rows as sessions but not as wins or losses; a mode with no decided match shows no win rate.
- HTML report is local-only and contains no external requests.

## Sources

1. Brawlify player tracker: progress tracking with battle log, brawler stats, battles, win rate, active days and streak. https://brawlify.com/
2. Brawl Planet: battle history and long-term win rates per brawler. https://www.brawlplanet.com/players
3. BrawlUp BrawlScore: coaching readout with recent trend and performance by mode. https://brawl-up.com/brawlscore
4. Brawl Insights: advanced battle log filters and long-term stats. https://www.brawlinsights.com/
5. Brawl Tools (App Store): battle insights with recent form, best brawlers and results by game mode. https://apps.apple.com/us/app/brawl-stats-for-bs/id6757462609

## Limits

- Built only from sessions this app recorded under `learning.json`; no external API, no telemetry, no OCR.
- Verified with unit tests, one hidden Tk test and off-screen renders; not against Brawl Stars or an emulator.
