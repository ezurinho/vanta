# Verify VANTA

Open `VANTA.exe`. Home starts the live route when MuMu and Brawl Stars are
ready. With no device, Start names the missing piece. Set `VANTA_SIM=1` to
start a sandbox match without a phone.

## The packaged window

1. Run `VANTA.exe --ui-smoke` from a terminal.
2. The window must appear and close on its own within a few seconds.
3. The exit code must be 0. A code of 1 means Tk did not map the window.
4. If the app cannot start at all, read `startup-error.log` in the app data
   folder. A native message box also names the last line and the log path.

The release workflow runs the same check on the built exe before it
publishes the asset. A Linux host can run the source check with `xvfb-run`,
but it does not prove the Windows build.

## Win rate trend

1. Open History and find `win rate trend` after `win rate by weekday`.
2. The line covers 14 local days. A day with no decided match must be a gap.
3. The header must state both rates and the point change, or `no prior
   sample` when the earlier week has no decided match.
4. Press `table`. Every day must be listed with matches, wins and rate. A
   quiet day must show `—`, not 0%.
5. Tab reaches the table button, Space or Return opens it, and Escape closes
   it.
6. An empty window says `No decided matches in the last 14 days.`

The card reads saved logs only. It does not start a match.

## Check my setup

1. Open the Updates page.
2. Press **Check my setup**.
3. The screen must show six lines: installed version, new release, account and browser, missing data, last error and goal streak.
4. With a complete link, the headline says `Setup ready. The five checks have what they need.` Otherwise it says `Action needed: N checks.` in orange.
5. A complete sandbox says `Nothing. The app has the frame it needs.`
6. If the screen says `Start the emulator`, start MuMu and open Brawl Stars. Run it again.
7. Press **Copy report**. The six lines go to the clipboard and `Report copied.` appears. Press Escape to close.

The screen is read-only. It does not start the emulator and it does not change a file.

## Win rate by weekday

1. Open History.
2. Find the card `win rate by weekday`.
3. Every day must show a percentage and a match count. `—` means no decided match that day.
4. The header names the best day, for example `best Mon 67%`.
5. A draw does not count. An empty week says `No decided matches this week.`


## Trophy drawdown

1. Open History.
2. Find `trophy drawdown` after `trophies by day`.
3. The line is the cumulative net over 28 days. A missing day breaks the line; it is not a zero.
4. The header shows `max -N` and `now -N`. The right side marks the running peak.
5. An empty ledger says `No trophy changes in the farm ledger.`
6. Peak starts at zero. A ledger that only loses shows a fall from zero.

## Trophy underwater

1. Open History.
2. Find `trophy underwater` after `trophy drawdown`.
3. Each bar is one recorded day. A bar goes down from the peak by that day's fall. A small orange mark is a day at a new peak. A missing day is empty and breaks a run.
4. The line above the chart says `underwater N/M recorded · longest Nd · now Nd`. `N` is underwater days, `M` is recorded days, and `longest` and `now` are runs of recorded days.
5. The right side says `peak 0` and `deep -N`. The left side repeats the scale with `0` and the deepest value.
6. An empty ledger says `No recorded trophy days below the peak.` and draws no bar.

## Win rate by mode

1. Open History and scroll the card stack to `win rate by mode`.
2. The card follows `win rate by weekday`.
3. Each bar is one mode with a decided match in the last seven days. Bars start at zero and share one scale. The mode played most comes first.
4. The right side of a bar shows its win rate and match count, for example `67% · 3`. The `best` mode gets the full orange bar.
5. The header says `best <mode> <N>% · <M> decided` when a mode has at least three decided matches. Otherwise it says `<N> modes · <M> decided`, and a quiet week says `No decided matches in the last 7 days.`
6. Press **table**. A text table opens with the headers `mode`, `matches`, `wins` and `rate`, and one row per mode. Tab reaches the button, Space or Return opens the table, and Escape closes it. The button says `hide` while the table is open.
7. A draw, a failed run, a missing mode and a match older than seven days are not counted.

## History scroll

1. Open History at 1120x700.
2. The header and the four totals stay fixed. The card stack scrolls with the wheel, the rail on the right, the arrow keys, Page Up/Down, Home and End after Tab reaches the list.
3. The `win rate by mode` card, `recent form`, the recorded chart and the session rows must all be reachable. The rail hides when the stack fits.

## Recent form

1. Open History.
2. Find the card `recent form`.
3. The strip has ten cells, oldest on the left and newest on the right. Green is a win, red is a loss.
4. The header shows the wins, losses, rate and current streak, for example `6W · 3L · 67% · streak W2`.
5. A draw, a failed run or a match with no start time is not a cell.
6. With no decided match the card says `No decided matches yet.` and draws no fake green cell.

The one real-account step: start MuMu, connect ADB and play one match. Then run **Check my setup** again. If the game window is still missing, send the five lines and the last error.

## Round 53 results

* `python3 -m unittest tests.test_win_trend tests.test_history_cards_render tests.test_ui_smoke tests.test_doctor tests.test_win_weekday tests.test_release_doc` -> 37 tests, OK.
* `python3 -m ruff check vanta tests scripts run_gui.py` -> pass.
* `python3 scripts/headless_suite.py` on this Linux host -> 9 import errors because Tk is not installed here. The same suite passes on Windows and Ubuntu in the release workflow.
* Windows release run [49165078138](https://github.com/ezurinho/vanta/actions/runs/49165078138) -> success. The release job ran `VANTA.exe --ui-smoke` on the built exe and it returned 0, so the packaged window mapped. The Ubuntu and Windows headless gates also passed.
* Downloaded assets from the published release: `VANTA.exe` 91,059,553 bytes, `VANTA-0.5.46-win64.zip` 113,694,608 bytes, `LICENSE` and `SHA256SUMS.txt`. `sha256sum -c SHA256SUMS.txt` passed for all three listed files.
* Not run: a live match on an emulator or phone, and the trend card on a live window. The card was tested on saved entries and the card render test only.

## 0.5.47 gate

* `python3 tools/check_readme_cli.py` -> 73 flags, 5 commands and version 0.5.47 agree. The README now lists `--ui-smoke`, and the flag is public.
* `python3 -m unittest tests.test_quality tests.test_release_doc tests.test_ui_smoke` -> 11 tests, OK.
* Windows release run [49177956301](https://github.com/ezurinho/vanta/actions/runs/49177956301) -> success. The `quality`, `Windows workload capture` and `Release end to end` runs also passed for v0.5.47.
* Downloaded `VANTA.exe` (91,060,095 bytes), `VANTA-0.5.47-win64.zip` (113,697,790 bytes), `LICENSE` and `SHA256SUMS.txt` with curl. `sha256sum -c SHA256SUMS.txt` passed for the three listed files.
* `VANTA.exe` `015a6720fefb0550b50f120371a16d9d85110ffc8b4d52e416aee7c3c3b34dcf`; zip `ac6e83d9aff99bb7032e18d1a44124ceb7fada7628d8639a93ced5d9ec794777`.
* Not run: a live match on an emulator or a phone. The 0.5.46 window and card notes above still apply.

## Round 54: the Home week brief (0.5.48)

* `python3 -m unittest tests.test_week_brief tests.test_ui_home_brief tests.test_ui_home` -> 14 tests, OK.
* `python3 -m ruff check vanta tests scripts run_gui.py` -> pass.
* `DISPLAY=:99 python3 scripts/headless_suite.py` with Tk 8.6 under Xvfb -> 2073 tests, OK; 57 tests skipped and two window modules skipped by design.
* The 1440x900 capture in `docs/screenshots/vanta-1440x900.png` was opened and checked: the brief shows 67%, 4W · 2L, +38 cups and seven day cells. The same capture writes `docs/home.webp`.
* Layout measured on a hidden window: at 1120x700 the rail ends at 640 px, at 1280x720 at 650 px and at 1440x900 at 740 px. The brief ends at 236, 270 and 360 px from the page top. No overlap.
* The 1120x700 floor is the smallest supported window. 360 px is not a supported window width for this desktop app; the brief drops its cell strip under 420 px and keeps the words.
* Not run: a live match on an emulator or a phone. Not run: the full Tk windowed suite on this host; the packaged `VANTA.exe --ui-smoke` maps the real window in the Windows release job.
* Windows release run and downloaded asset hashes: see the 0.5.48 gate below.

## 0.5.48 gate

* `python3 tools/check_readme_cli.py` -> 73 flags, 5 commands and version 0.5.48 agree.
* `python3 -m ruff check vanta tests scripts run_gui.py` -> pass.
* `python3 -m unittest tests.test_week_brief tests.test_ui_home_brief tests.test_ui_home` -> 14 tests, OK.
* `DISPLAY=:99 python3 scripts/headless_suite.py` with Tk 8.6 under Xvfb -> 2073 tests, OK; 57 skipped, two window modules skipped by design.
* `DISPLAY=:99 python3 -m vanta.gui --ui-smoke` -> `UI OK 1376x780`, exit 0.
* Windows release run [49188618438](https://github.com/ezurinho/vanta/actions/runs/49188618438) -> success. The gate passed on Ubuntu and Windows, the release job built the exe, ran `VANTA.exe --ui-smoke` on it, uploaded the assets and verified their hashes.
* Quality run [49188576770](https://github.com/ezurinho/vanta/actions/runs/49188576770) -> success: `full-windows`, `headless` on Windows and Ubuntu, `metrics` and `action-pins`.
* Downloaded `VANTA.exe` (91,064,584 bytes), `VANTA-0.5.48-win64.zip` (113,702,737 bytes), `LICENSE` and `SHA256SUMS.txt` with curl. `sha256sum -c SHA256SUMS.txt` passed for the three listed files.
* `VANTA.exe` `d8486de3047d2586111b8fdeef07c6cf3df582eb2c03759de2e9233374f91301`; zip `50e4e75cb1be8b13b724d29e4fdd0d3c0eeaa3ab828f2eec15e4e029477dfbd4`; licence `05544486234d5e69b0a7fd9b8b0066e96422baa2e174a9afaada54fd0cb333c4`.
* Not run: a live match on an emulator or a phone. The brief was tested on saved entries and a fixture for the capture. The packaged window was mapped by `--ui-smoke`; the new line was not operated on a Windows desktop by hand.

## Round 55: the daily goal (0.5.49)

* `python3 -m unittest tests.test_goal` -> 6 tests, OK. The rules cover the cycle, progress, a reached goal, a missing read and a goal that is off.
* `python3 -m py_compile vanta/core/goal.py vanta/ui/pages/home.py vanta/ui/i18n.py vanta/core/resources.py tests/test_goal.py tests/test_ui_home_goal.py` -> pass.
* `python3 -m ruff check vanta tests scripts run_gui.py` -> pass.
* `python3 -m unittest tests.test_ui_home_goal` -> skipped on this host because Tk is not installed. The same file runs on the Windows and Ubuntu release jobs. It checks the words, the fold at 420 px and the saved cycle.
* `python3 -m unittest tests.test_i18n` -> not run on this host for the same missing Tk import; it runs in the release jobs.
* Not run: the goal line in a mapped window on this Linux host; a live match on an emulator or phone. The 0.5.49 Windows release and its `--ui-smoke` ran; the asset check is below. The app still keeps its 1120x700 floor; the goal line itself drops its bar and note under 420 px, but the whole window is not a 360 px target.

## 0.5.49 gate

* `python3 -m unittest tests.test_goal tests.test_doctor tests.test_release_doc` -> 17 tests, OK.
* `python3 -m py_compile vanta/core/goal.py vanta/ui/pages/home.py vanta/ui/i18n.py vanta/core/resources.py tests/test_goal.py tests/test_ui_home_goal.py` -> pass.
* `python3 -m ruff check vanta tests scripts run_gui.py` -> pass.
* `python3 tools/check_readme_cli.py` -> the README commands and the version agree.
* Not run on this host: the Tk window, `tests.test_ui_home_goal`, `tests.test_i18n` and a real app start; Tk is not installed. The Windows and Ubuntu release jobs run the window suite.
* Windows release run [49222771708](https://github.com/ezurinho/vanta/actions/runs/49222771708) -> success. `Release end to end` [49222772304](https://github.com/ezurinho/vanta/actions/runs/49222772304), `quality` [49222199754](https://github.com/ezurinho/vanta/actions/runs/49222199754) and `Windows workload capture` [49222199750](https://github.com/ezurinho/vanta/actions/runs/49222199750) also passed for v0.5.49. The Windows job built the exe, ran `VANTA.exe --ui-smoke` on it and uploaded the assets.
* Downloaded `VANTA.exe` (91,068,383 bytes), `VANTA-0.5.49-win64.zip` (113,706,581 bytes), `LICENSE` and `SHA256SUMS.txt` with curl. `sha256sum -c SHA256SUMS.txt` passed for all three listed files.
* `VANTA.exe` `8062f7ac762f86987832118ba9f1ae7de57cc1cba7b990417d2906cdb9d422ad`; zip `01145869fc987c3857ba3164e3778037804d1ae2fbca11618305469e6bd7bc69`; licence `05544486234d5e69b0a7fd9b8b0066e96422baa2e174a9afaada54fd0cb333c4`.
* Not run: the goal line in a mapped window on this Linux host; a live match on an emulator or phone. The packaged `--ui-smoke` mapped the real window in the Windows release job.

## Round 56: the goal streak (0.5.50)

* `python3 -m unittest tests.test_goal tests.test_doctor tests.test_ui_home_goal tests.test_i18n` -> 31 tests, OK.
* `tests.test_ui_home_goal` now runs, not skips. Tk 8.6 was installed without sudo from the `python3-tk`, `tk8.6` and `tk8.6-blt2.5` packages, extracted under `/tmp/tkroot`; `libtk8.6` came from the same set. Xvfb was extracted the same way and ran on `:99`.
* The two window tests check the streak word `2d at goal`, the saved goal cycle, the off goal (no streak), the empty and missing reads and the fold at 420 px.
* `python3 -m ruff check vanta tests` -> pass.
* `python3 tools/check_readme_cli.py` -> the README commands and version 0.5.50 agree.
* The streak reads the seven days the Home brief already loads. It adds no scan and no request. A missing read is a dash, not zero.

## 0.5.50 gate

* `tests.test_ui_home_goal` runs on this host, not skipped: Tk 8.6 and `libtk8.6` were extracted from the Ubuntu packages under `/tmp/tkroot`, Xvfb from the same kind of extraction on `:99`. The two window tests pass.
* `python3 -m unittest tests.test_goal tests.test_doctor tests.test_ui_home_goal tests.test_i18n` -> 31 tests, OK.
* `DISPLAY=:99 VANTA_TK=1 python3 -m unittest tests.test_ui_live_panel tests.test_ui_updates_fit` -> 18 tests, OK.
* `DISPLAY=:99 python3 scripts/headless_suite.py` -> 2088 tests, OK; 57 skipped and two window modules skipped by design in that mode.
* `python3 -m vanta.gui --ui-smoke` -> `UI OK 1376x780`, exit 0.
* `python3 -m ruff check vanta tests` -> pass. `python3 tools/check_readme_cli.py` -> 73 flags, 5 commands and version 0.5.50 agree.
* Windows release run [49238677126](https://github.com/ezurinho/vanta/actions/runs/49238677126) -> success: gate on Ubuntu and Windows, exe built, `--ui-smoke` passed, assets uploaded and their hashes checked. `Release end to end` [49238677744](https://github.com/ezurinho/vanta/actions/runs/49238677744) and `Windows workload capture` [49238676213](https://github.com/ezurinho/vanta/actions/runs/49238676213) also passed for v0.5.50.
* Downloaded `VANTA.exe` (91,070,800 bytes), `VANTA-0.5.50-win64.zip` (113,707,629 bytes), `LICENSE` and `SHA256SUMS.txt` with curl. `sha256sum -c SHA256SUMS.txt` passed for all three listed files.
* `VANTA.exe` `bfde5f2b95e9fecf0c77319d7c9fdcc9fd3972dac7e9125db0345eabca3a4653`; zip hash is in `SHA256SUMS.txt` and matches the downloaded file.
* Not run: a live match on an emulator or a phone. The window was mapped by `--ui-smoke`; the streak line was not operated by hand on a Windows desktop.

## Round 57: the goal pace (0.5.51)

1. Set a goal of 10 and open Home before midnight. With 3 matches today the
   line must read `1.4/h to goal` beside `7 to go` when about five hours
   remain. The number is required matches per hour, not a forecast.
2. A met goal must say `goal reached` with no pace. An off goal, an unread
   history and a closed day must show none of the three invented rates.
3. Under 420 px the pace, the note and the bar hide. The big number, the
   streak word and the goal button stay.
4. The release now ships `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt` only.
   The `win64.zip` is not built and is not attached. The workflow writes the
   one-line checksum file itself.

The rules live in `vanta/core/goal.py` (`goal_pace`). The window checks run
with a real Tk 8.6 under Xvfb, not a skip:

```
PYTHONPATH=/tmp/tkroot/usr/lib/python3.12:/tmp/tkroot/usr/lib/python3.12/lib-dynload \
TCL_LIBRARY=/usr/share/tcltk/tcl8.6 TK_LIBRARY=/tmp/tkroot/usr/share/tcltk/tk8.6 \
LD_LIBRARY_PATH=/tmp/tkroot/usr/lib:/tmp/tkroot/usr/lib/x86_64-linux-gnu \
DISPLAY=:99 python3 -m unittest tests.test_goal tests.test_ui_home_goal
```

Result: 15 tests, all pass. The pace test sets 300 minutes left and reads
`1.4/h to goal`; the fold test checks that the pace label hides at 300 px
and returns at 600 px.

## 0.5.51 gate

* `python3 -m ruff check vanta tests` -> pass. `python3 tools/check_readme_cli.py` -> 73 flags, 5 commands and version 0.5.51 agree.
* `python3 -m unittest tests.test_release_doc tests.test_goal tests.test_doctor tests.test_docs_numbers` -> 32 tests, OK (4 skipped by design).
* Windows release run [49268354117](https://github.com/ezurinho/vanta/actions/runs/49268354117) -> success: gate on Ubuntu and Windows, headless suite, exe built, `--ui-smoke` passed, assets uploaded and their digests checked.
* Downloaded `VANTA.exe` (91,072,118 bytes), `LICENSE` and `SHA256SUMS.txt` with curl. `sha256sum -c` passed. The release has no zip.
* `VANTA.exe` sha256 `d2bac87c19e90497108777b76a475288d8e0b76a762df9fcff0eced7a167f769`.

## Round 58: the goal week (0.5.52)

1. Set the goal to 10 and open Home.
2. Find the seven-cell strip under the goal bar.

Pass: a filled cell is a day with 10 or more saved matches. A hollow cell is
a day under 10. An empty cell is a gap. The word says `N of 7 at goal`.
3. Set the goal off.

Pass: the strip and the word are empty.
4. Narrow the window under 420 px.

Pass: the strip, the bar and the note hide. The number, the streak word and
the goal button stay.

## Playstyle harness

1. Run `python -m vanta harness check`. The last line must read `RESULT: PASS / 29 of 29 scenarios returned a valid move`.
2. Run `python -m vanta harness doctor --offline`. The first row must read `Setup: Ready` when a log folder exists; with no logs it names one item to fix.
3. Run `python -m vanta harness doctor --strict --offline` with an empty `PYLA_MATCH_LOGS` folder: it exits 1 and prints the one item.
4. `VANTA_CONFIG=/path/settings.json` must load that file; unset, the app reads `%LOCALAPPDATA%\Vanta\settings.json`.

## Draft co-pilot

1. Open History and find the `draft co-pilot` card above the live sessions card.
2. Without `draft-meta.json` in the logs folder the status says `local fit only · no meta snapshot`; the top three rows come from the picker and show `fit` plus the trait reasons.
3. Press **meta**: it writes `draft-meta.json` to the logs folder and the card says `meta saved: draft-meta.json`.
4. Edit `draft-meta.json` (tier, score, counters, synergy, map picks, optional owned list), press **load**, and the top rows change with `meta` and `map pick` reasons. Unknown brawler ids and maps are ignored; a broken file shows `invalid meta: ...` in the card.
5. Press **map**: the subtitle cycles through the maps of the current mode and the picks re-rank from that map's entries.
6. With fewer than two decided matches for a brawler, its own line shows `own N/2 decided`; with two or more it shows `own W-L`. Open sessions never count as losses.
7. Press **ban**: the three rows become the strongest threats to ban (tag `ban`, meta tier and map rank in the reason line); `python -m vanta draft --mode bounty --ban` prints the same list on stdout and `--banned` skips names already off the board. Press **ban** or the picks to return.
8. The card shows `brief: ban <name> · pick <name>`, and with a `--vs` foe an answer or `no counter for <foe>`; `python -m vanta draft --mode bounty --brief` prints the same line on stdout.

## Draft live state, why and winrate

1. Open History with `draft-meta.json` in the logs folder and press **load**. The card shows `why: ban ... · pick ...` and `winrate: mode own W% (w-l) · map N%` (or `map no data`).
2. Type `bull` in the enemy box and press Enter. The card shows `live: vs Bull: Shelly` (when the snapshot lists `shelly` with `counters: ["bull"]`), the brief adds `answer Shelly to Bull`, `why:` adds `answer ... · counters Bull`, and Bull leaves the pick rows.
3. Add a second enemy with no counter in the snapshot: `live:` adds `vs <foe>: no counter`.
4. Press **clear**. The live line says `add enemies to see the answer for each one` and the brief loses the answer.
5. Put `"maps": {"<map id>": {"winrate": 52}}` and `"modes": {"bounty": {"winrate": 0.5}}` in the snapshot, press **load**: `winrate:` reads `map 52%`; with no own decided matches the mode falls back to `snapshot 50%`.
