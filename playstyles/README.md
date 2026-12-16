# playstyles

A `.pyla` file is one playstyle: a JSON header on the first line and a Python
body that the engine runs. The app reads the bundled folder first and the
user folder second; a file with the same name in the user folder wins. The
user folder is `%LOCALAPPDATA%\Vanta\playstyles` on Windows.

## the files

| file | name | version | mode | state |
| --- | --- | --- | --- | --- |
| `universal.pyla` | VANTA UNIVERSAL | 1.8 | all | active |
| `showdown_survivor.pyla` | VANTA SHOWDOWN SURVIVOR | 1.0 | showdown solo | |
| `zone_holder.pyla` | VANTA ZONE HOLDER | 1.1 | hot zone, heist | |
| `gem_grabber.pyla` | VANTA GEM GRABBER | 1.2 | gem grab | |
| `bounty_hunter.pyla` | VANTA BOUNTY HUNTER | 1.1 | bounty, knockout | |
| `ball_hawk.pyla` | BALL HAWK | 2.29 | brawl ball | |
| `trio_showdown_v4.pyla` | Trio Showdown v4 - tiles + native nav | 4 | trio showdown | |
| `trio_hybrid_p11_community.pyla` | Trio Hybrid Pro v3.5 (Pyla 1.1) - COMMUNITY | 3.5 | trio showdown | |

`universal.pyla` is the default for the live route and the bench. Pass
`--playstyle playstyles/ball_hawk.pyla` to use another one.

## use one

- In the app: open **playstyles**, pick a row and press **use**.
- In a console: `python -m vanta.pyla list --dir playstyles` lists the folder,
  and `python -m vanta.pyla validate playstyles/universal.pyla` checks one
  file without running it.

## harness

The upstream `pyla-playstyles` checks live in `vanta/harness/`:
`python -m vanta harness check` runs the 29 scenarios, `fuzz` throws hostile
states and `replay` grades match logs. `pyla_ball_hawk.pyla` is the bundled
copy the harness reads by default.

## index

`index.json` is the short catalogue: name, file, version, mode, author and
state for each style. `tests/test_playstyles_index.py` checks that every row
matches its file and that there are no duplicates.
