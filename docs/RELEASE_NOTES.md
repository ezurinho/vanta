# VANTA 0.5.54

Tilt guard, streaks and shareable session recaps land in the History and Home pages.

- Tilt guard: Settings row cycles off, 2, 3 or 5 losses in one sitting and saves the choice (`tilt_guard`). Home shows `N losses in a row · break at N` and, at the cap, `break suggested · 10 min`. A win or a gap over 30 minutes resets the run; unreadable rows are skipped.
- History streaks card: best win run, worst loss run and the current run (`W3` / `L2`) from the same indexed logs.
- History actions: `copy recap` copies a seven-day plain-text card (record, win rate, net trophies, best brawler and mode, goal days, best streak) and saves it; `md summary` writes a markdown and JSON summary of the scanned sessions, capped at 5,000 rows and counting unreadable rows.
- Settings and History fit checks cover the new row and the four header buttons at 1366x768; labels stay lowercase and motion stays 160 ms with reduced-motion honored.
- README no longer claims Heist and Hot Zone play without an objective: the zoned playstyles use objective geometry, still no screen read of the zone.

# VANTA 0.5.53

The harness now fuzzes any playstyle, the bundled files survive it, and Gem Grab plus Hot Zone / Heist brains ship with the app.

- New bundled `showdown_survivor.pyla` for Solo Showdown: escapes the poison gas first, collects power cubes while safe, keeps a shooting band, finishes weak enemies in reach and backs off to cover against two nearby bodies. All ten bundled files pass `fuzz --all` at 200 seeds.
- Stronger `zone_holder.pyla` v1.1 (shoots the enemy safe in Heist, shell dodge, cover retreat, stays on the zone), `gem_grabber.pyla` v1.2 (shell dodge, cover retreat) and `bounty_hunter.pyla` v1.1 (shell dodge, cover retreat). Sandbox bench: Heist 0% -> 100%, Hot Zone deaths 0.3 -> 0.0 and damage taken 1.70 -> 0.51, Gem Grab damage taken 0.62 -> 0.17.
- `vanta harness fuzz --playstyle PATH` fuzzes one playstyle and `--all` fuzzes
  every bundled file with a per-file report and an exit code.
- `universal.pyla`, `trio_hybrid_p11_community.pyla` and `trio_showdown_v4.pyla`
  no longer lose the frame on a missing helper, a dead range read or an
  out-of-range stick vector. All bundled files pass fuzz --all.
- New bundled `bounty_hunter.pyla` for Bounty and Knockout: keeps a shooting
  band of `keep_distance` tiles from the nearest enemy, fires inside attack
  range, supers in reach and backs off below `retreat_at` health (slides
  sideways when the map edge blocks the retreat). All nine bundled files pass
  `fuzz --all` at 200 seeds.
- The capture-choice test now keeps the window source mocked for both calls,
  so the headless suite passes on a desktop with real windows.
- New bundled `gem_grabber.pyla` for Gem Grab: chases a loose gem from
  `find_gem()` inside `gem_radius`, walks back to the centre or
  `objective_point`, shoots and supers in reach, and backs off below
  `retreat_at` health. A missing or raising gem helper costs the gem read,
  not the frame.
- New bundled `zone_holder.pyla` for Hot Zone and Heist: holds the objective,
  fights in reach, supers when ready and retreats below 34% health.
- New `rgb` option in the settings theme row (next to dark and light): the
  dark ramp with an accent that walks the hue wheel every 9 s (title rule
  redrawn on each tick, frozen for hidden windows and systems with animations
  off). Contrast floors hold at every hue; `theme: "rgb"` survives a restart.
- New renders at 1920x1080 and 1366x768 in `docs/renders/`; the 1366x768 rail
  switches to compact spacing at 800 px so both footer links stay visible.

# VANTA 0.5.53

The Updates page now answers from a six-hour cache, so a launch does not wait
on GitHub:

- A background check reuses the saved release answer for six hours. Only a
  click on **check now** skips the cache and asks GitHub again.
- A failed background check never replaces a good answer with an error. A click
  that fails names the failure in its own line and keeps the last release it
  saw under it.
- The cache lives beside the app's other data, is written atomically and is
  bounded: a corrupt or missing file is a cache miss, not a crash.
- The page still shows installed, latest and published versions, the changelog,
  the release link, the download and the restart action. Download size and
  SHA-256 are verified before a file is staged.
- Updates remain opt-in: with the policy set to **notify only**, nothing is
  downloaded until the button is pressed.

The 0.5.52 window check, the Home goal strip and the 1120x700 floor stay as
they were. The headless suite, the installer dry-run and the documentation
checks pass.

`VANTA.exe` is an unsigned Windows preview. Windows SmartScreen may warn.
