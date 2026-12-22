# Research for round 0.7.9

Date: 2026-12-22. Scope: a small, honest Logs-console improvement and a check
against what the best free and paid Brawl Stars automation tools ship.

## Free and paid tools compared

| Tool | Price | What it offers | What we took |
| --- | --- | --- | --- |
| [PylaAI](https://pyla-ai.angelfirela.dev/) / [PylaAI on GitHub](https://github.com/PylaAI/PylaAI) | Free core (CC BY-NC 4.0), paid Early Access 8.99 EUR ([pricing](https://pyla-ai.angelfirela.dev/pricing)) | Screen-only bot over ADB: computer vision, per-brawler playstyles, farm-plan queue, multi-instance, match history, emulator-delay test, Discord/Telegram remote | Filtering a long console is a basic need for any multi-account or multi-hour run; a plain word filter costs nothing and stays in the free tier |
| [Alyp](https://github.com/sonREvenge/Alyp) | Free, open source | External ADB bot with vision models, brawler queue and targets, dashboard, Windows ZIP | The dashboard's live console is the closest match: our filter hides rows without rewriting the stored log, so copy and save still keep every line |
| [BrawlJS](https://github.com/ssxbaa/BrawlJS) | Free, self-hosted | JavaScript bot driven by the official Brawl Stars API key and a Telegram bot | No account or API key here; the Logs page only reads the local engine's own words |
| [JirGear](https://jirgear.com/en) | Paid mod | In-game aim assist, auto dodge, auto attack and auto farm | Not compatible with the screen-only, no-injection rule; skipped |
| [VANTA](https://github.com/ezurinho/vanta) (this repo) | Free, MIT | Screen-only bot, 20 modes, sandboxed `.pyla` playstyles, local dashboard, no memory reading or client patching | Keeps the local console as the main debugging aid; the filter is the smallest change that makes a 2,000-line session usable |

## What we implemented

1. **Logs filter** (`vanta/core/logview.py`): `filter_terms` splits the query
   into folded words, `filter_text` keeps every line that contains all words
   in any order and returns 1-based matched lines plus the hidden runs,
   `filter_count` reports kept lines and `unique_log_name` prevents a saved log
   from overwriting another saved in the same second.
2. **Logs page**: a `filter` field in the header tags hidden rows with `elide`
   and never rewrites the stored console text. The count reads `N of M lines`
   or `no lines match`; clearing restores every row and returns to the tail.
3. **Tests**: `tests/test_round199.py` (18 checks), including the three
   languages, the lifecycle re-apply while the engine writes and Clear reset.

No paid feature was copied, and no runtime dependency was added.
