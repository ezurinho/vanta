# Round 71: tilt guard, best time to play and brawler streaks

## What changed

- `vanta/core/coach.py`: `tilt_guard()` counts consecutive losses at the newest end of the decided history and warns at three in a row; open sessions neither extend nor break the run. `best_time_report()` splits dated decided matches into four local six-hour bands (night 00-06, morning 06-12, afternoon 12-18, evening 18-24) and names the best band only when the history has six dated decided matches and that band has three. `brawler_streaks()` reads the same rows oldest to newest and tracks each brawler's current and best win run, naming a top streak only for a brawler with three decided matches and a three-win run.
- `vanta/ui/pages/profile.py`: adds a `break:` line when the tilt guard fires, a `best time:` line when the band report has enough data and a `streak:` line when one brawler qualifies. Nothing is shown below the sample minimums.
- `vanta/core/coach.py` reports: the Markdown and HTML focus sections add `tilt:`, `best time:` and `streak:` lines from the same functions.
- `vanta/ui/i18n.py`: `profile.tilt`, `profile.best_time` and `profile.streak_top` in Spanish, English and Portuguese.

## Sample rules

- Tilt warning needs three consecutive losses among decided matches; a win or a draw resets it and open sessions do not break it.
- Best time needs six dated decided matches in total and three decided matches in the winning band; rows without a timestamp stay out.
- Brawler streak needs three decided matches on one brawler and a best run of three wins before it is called the top streak.

## Sources

1. Brawl Planet tracker: battle history and long-term win rates per brawler and mode. https://www.brawlplanet.com/players
2. Brawlify player progress: battle log, brawler stats, win rate, active days and streak. https://brawlify.com/
3. BrawlIQ: win rate by brawler, mode and hour of day, plus tilt detection for losing streaks. https://marcotcborges.github.io/brawliq/
4. Brawl Vision: per-brawler battle analytics and performance trends. https://brawlvision.com/en
5. Brawl Insights: battle logs by type and brawler breakdowns. https://www.brawlinsights.com/

## Verification

- `tests/test_coach.py`: tilt runs and reset, time band math and sample guards, streak current/best and top selection, plus report/HTML lines.
- `tests/test_ui_app.py`: hidden Tk test checks the three Profile lines from recorded matches.
- Built only from sessions this app recorded under `learning.json`; no external API, no telemetry. Shadow/Tk tests and off-screen renders only, not against Brawl Stars or an emulator.
