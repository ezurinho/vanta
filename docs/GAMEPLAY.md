# How the game actually plays

The brain is only as good as its idea of the game. This is the reference the
playstyle code is written against: the rules of each mode, the geometry every
map shares, and what a strong player does with both. The sources are public —
the wiki's mode pages and the lane/gem guides linked at the bottom — because
none of this needs the game's internals, only its rules.

## The rules that decide matches

| Mode | Win condition | The ground that matters |
|---|---|---|
| Gem Grab | Bank 10 gems, hold them for a 15 s countdown | The mine and the two bushes flanking it |
| Brawl Ball | Two goals, or lead at the bell; overtime drops the walls | Wide carrying lanes; the middle is the keeper's |
| Heist | Break the safe (40,000 HP at power 1, immune 3 s every 25%) | One lane attacks, the other two hold |
| Hot Zone | Hold the zone for the percentage (60 s to fill one, 3.33 tiles of radius) | The circle itself — ground *is* the score |
| Bounty | 20 stars; kills score, deaths hand stars over | Lane control, then protecting the carrier |
| Knockout | Best of three, wipe the team, poison closes in | Every lane is a life |
| Showdown | Survive the closing gas | Bushes and the map edge |

Gem Grab's timing is what shapes every decision in it: a gem pops out of the
mine every 7 seconds, a death drops every gem the body was carrying, and the
countdown resets the moment a team falls back under ten. That makes the mode a
control problem with a sudden-death ending, not a deathmatch.

## What every map shares

Every competitive map is symmetrical across the middle and built on three
lanes. That single fact is most of the map knowledge a bot needs:

* **Lanes protect the middle.** They exist so the enemy cannot walk around the
  objective, not so each player can farm a 1v1.
* **The bushes beside the objective are the real objective.** In Gem Grab the
  team that owns them makes the other team walk into fire to collect.
* **Standing on the point is the worst place to hold it.** It is the first
  thing every aimed shot reaches; three tiles in front of it contests without
  being the target.
* **Dying in the open with the objective is how leads are lost.** If a death is
  unavoidable, drop the objective somewhere hard to reach, not in the middle
  of the lane. Backing fully into spawn is a trap: fewer walls, fewer exits.

## What VANTA does with this

`vanta/core/maps.py` turns that into geometry: `lane_of` (thirds of the field),
`hold_point` (three tiles on this side of the objective), `retreat_anchor`
(a short step towards this edge, not the corner), and a per-mode playbook with
the win condition and the mistake to avoid. `vanta/core/threats.py` covers the other
half of reading a fight: the shells already in the air. It tracks them frame to
frame for a velocity, tests closest approach against the body, and steps off
the line of every shell that reaches the body — perpendicular when one shell is
all there is, and a searched diagonal when two lines cross, because the
perpendicular to one shell is the other one's line. It also learns the enemy's
firing rhythm, so the brain knows when the magazine is empty and the push is
free.

The dodge is now measured, not just asserted: `vanta/core/dodge_report.py`
keeps one event per shell that enters the reaction geometry, records the
source frame, decision latency, direction, whether the final joystick command
carried it and whether the HUD's player health fell afterwards. A session
summary separates no decision, a late decision, a blocked direction, a
movement conflict, an undetected threat and a detected-but-impacted shell.
`--dodge-report` writes the local JSON; `--dodge-replay` runs the tracker and
decision over a frame trace without a game or a model. See
[DODGE_REPORT.md](DODGE_REPORT.md).

The playstyle (`playstyles/universal.pyla`) reads all of it through the API:
`incoming_shots`, `dodge_point`, `escape_area` for a super's ground, `lane`,
`hold_point`, `retreat_point`, and `seconds_since_enemy_shot` /
`enemy_shot_interval` for the punish window. It fires while it walks (the shot
is decided by hittability and ammo, not by which movement branch won) and
spends a gadget once, below its withdraw threshold, re-arming it on a heal.
Every one of those falls back to nothing on an engine that does not provide it,
which is why the same file still runs on the paid client.

## What this does not do yet

* The brain can only dodge what the detector reports. The new classes
  (`projectile`, `super_area`, `pet`) have to exist in the model, or the
  playstyle sees an empty sky and falls back to its old behaviour.
* The dodge numbers are local and screen-only. Damage is inferred from the
  player's HUD fraction; one drop is one hit, and gas or a shell the detector
  never saw can only appear as `threat_missed`. There is no real-match dodge
  dataset yet, so an offline trace is a measurement of the pipeline, not of a
  player population.
* Enemy health, ammo and supers are read from the HUD, not from enemy state:
  the bot cannot know an enemy's cooldown, only how long it has been since the
  last shell it fired.
* The sandbox now leads its shots: an enemy aims at the body's walk, through
  the same intercept the brain uses, at `LEAD_SHARE` 0.75 of a perfect
  prediction. That makes a measured dodge honest instead of free, but 0.75 is
  a mid-ladder judgement, not a measurement of real players, and the capture
  latency of a live frame is still missing from the sandbox.

## Sources

* [Gem Grab — Brawl Stars Wiki](https://brawlstars.fandom.com/wiki/Gem_Grab)
  (gem every 7 s, ten to win, 15 s countdown, drop on death).
* [Gem Grab guide — u7buy](https://www.u7buy.com/blog/brawl-stars-gem-grab-guide/)
  (lane control, carrier behind the team, die smart, punish the carrier).
* [Gem Grab — IGN wiki](https://www.ign.com/wikis/brawl-stars/Gem_Grab)
  (fall back during your own countdown, do not over-extend with gems).
* [Map guides — theriagames](https://theriagames.com/guide/brawl-stars-undermine)
  (open middle, bushy flanks, choke points around the mine).
* [Game modes — Supercell Support](https://support.supercell.com/brawl-stars/en/articles/game-modes-12.html)
  (2 goals in Brawl Ball, overtime clears the walls, 20 stars in Bounty).
* [Hot Zone — Brawl Stars Wiki](https://brawlstars.fandom.com/wiki/Hot_Zone)
  (3.33 tile zones, 60 s to capture, percentage decides at the bell).
* [Heist — Brawl Stars Wiki](https://brawlstars.fandom.com/wiki/Heist)
  (safe HP by power level, 3 s of immunity every 25% taken).
* [Game modes explained — MobileMatters](https://mobilematters.gg/brawl-stars/game-modes-explained)
  (carrying the ball disables attacks; a knocked-back carrier drops it).
