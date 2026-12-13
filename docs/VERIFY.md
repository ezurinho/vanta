# Verify VANTA

Open `VANTA.exe`. Home starts a sandbox match without a phone.

## Check my setup

1. Open the Updates page.
2. Press **Check my setup**.
3. The screen must show five lines: installed version, new release, account and browser, missing data, last error.
4. A complete sandbox says `Nothing. The app has the frame it needs.`
5. If the screen says `Start the emulator`, start MuMu and open Brawl Stars. Run it again.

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

## Recent form

1. Open History.
2. Find the card `recent form`.
3. The strip has ten cells, oldest on the left and newest on the right. Green is a win, red is a loss.
4. The header shows the wins, losses, rate and current streak, for example `6W · 3L · 67% · streak W2`.
5. A draw, a failed run or a match with no start time is not a cell.
6. With no decided match the card says `No decided matches yet.` and draws no fake green cell.

The one real-account step: start MuMu, connect ADB and play one match. Then run **Check my setup** again. If the game window is still missing, send the five lines and the last error.
