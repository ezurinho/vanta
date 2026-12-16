# Playstyles: the .pyla file, discovery and the console editor

A playstyle is a JSON header on the first line and Python source after it. That
is the shape Pyla uses, so the files in `playstyles/` keep working. VANTA adds a
schema marker, an id and validated parameters without pretending those fields
belong to Pyla.

```
{"schema":"vanta.pyla","schema_version":1,"id":"mine","name":"Mine",...}
<blank line>
movement = (1.0, 0.0)
```

The first line must be the whole JSON object. This is not a multi-line JSON
document: the rest of the file belongs to the Python body.

## What is official Pyla and what is VANTA's

The header fields `name`, `description`, `author`, `date`, `brawlers`,
`gamemodes`, `options` and `pyla`/`api` are the existing Pyla-facing fields.
VANTA reads them and does not invent different meanings for them.

These fields are **VANTA extensions**, not claims about PylaAI:

| Field | Meaning |
|---|---|
| `schema` | `"vanta.pyla"`; its presence adds the versioned VANTA schema. Known-field and type checks apply to every header. |
| `schema_version` | `1`; a different version is rejected with its field and line. |
| `id` | Stable lowercase id used by discovery and `--playstyle`; if omitted, the filename stem is the id. |
| `parameters` | VANTA's validated gameplay parameters (`aggression`, `withdraw_hp`, `gadget_hp`, `super_hp` and `dodge`). |

A file without `schema` is a legacy Pyla file. It gets the same body safety
check and the same known-field and type checks; omitted parameters stay
omitted, so the engine's loaded `assets/projectiles.toml` keeps its values.
The marker adds the VANTA schema version and makes the strict intent explicit.
An unknown header field is rejected in both cases, so a typo cannot silently
change meaning.

## Header fields

| Field | Type | Required | Notes |
|---|---|---|---|
| `schema` | string | no | `"vanta.pyla"`; strict mode when present. |
| `schema_version` | integer | no | Must be `1`; requires `schema`. |
| `id` | string | no | Lowercase letters, digits, `_`, `-`; max 64; defaults to the filename stem. Duplicate ids in one folder are an error. |
| `name` | string | yes in a header | Non-empty. A headerless legacy file is named `unnamed`. |
| `description` | string | no | Defaults to `""`. |
| `author` | string | no | Defaults to `"unknown"`. |
| `date` | string | no | A real `YYYY-MM-DD` calendar date, or empty. |
| `brawlers` | list of strings | no | Defaults to `["all"]`; must be a non-empty list. |
| `gamemodes` | list of strings | no | Defaults to `["all"]`; must be a non-empty list. |
| `options` | list of objects | no | Validated UI options (below). |
| `pyla` or `api` | string | no | `"1.0"` or `"1.1"`; defaults to `"1.1"`. |
| `parameters` | object | no | `aggression`, `withdraw_hp`, `gadget_hp`, `super_hp` and `dodge` (below); omitted values leave the engine config untouched. |

An option has `key` (a unique lowercase id), `type` (`number`, `toggle`,
`text` or `select`), `default`, and optional `label`, `help`, `unit`, `min`,
`max` and `step`. A `select` option also needs a non-empty `choices` list and
its default must be one of them. A number option's default, bounds and step
are checked, and the default must lie inside its own `min`/`max`; a toggle's
default must be a boolean.

## Parameters and dodging

`parameters` is where the pipeline gets the playstyle's own values. The
`dodge` object uses the same names as `assets/projectiles.toml`:

| Parameter | Engine default | What it changes |
|---|---|---|
| `aggression` | `1.0` | Passed to the playstyle's `options` as `aggression` unless the caller supplied its own value. Range `0.0`..`5.0`. |
| `withdraw_hp` | none | Passed to the playstyle's `options` as `withdraw_hp` unless the caller supplied its own value. A health fraction (`player_hp` units), range `0.05`..`0.95`. The bundled `universal.pyla` disengages below it when present; omitted, the brain keeps its computed mode, solo and pressure thresholds. |
| `gadget_hp` | none | Passed to the playstyle's `options` as `gadget_hp` unless the caller supplied its own value. A health fraction, range `0.05`..`0.95`. The bundled `universal.pyla` spends its one gadget charge below it and re-arms the charge above it (a heal or a new life); omitted, the gadget fires below the withdraw threshold as before. |
| `super_hp` | none | Passed to the playstyle's `options` as `super_hp` unless the caller supplied its own value. A health fraction, range `0.05`..`0.95`. The bundled `universal.pyla` holds the super above it and spends it at or below it, on both the engine-gated and the fallback super paths, so the super becomes a panic button instead of a trade-opener; a frame with no health read never vetoes the super. Omitted, the engine's hit-chance gate alone decides as before. |
| `dodge.body_radius` | `0.024` | Body radius in normalized frame units. |
| `dodge.step` | `0.070` | One sampled dodge step. |
| `dodge.samples` | `16` | Directions sampled when looking for a way out. |
| `dodge.horizon_ms` | `450.0` | How far ahead a shell is considered. |
| `dodge.clearance` | `0.008` | Extra clearance around a shell line. |
| `dodge.max_reaction_ms` | `0.0` | A decision slower than this fails; `0` means use `horizon_ms`. |
| `dodge.distance_margin` | `0.0` | Extra distance wanted from a shell line. |
| `dodge.threat_priority` | `"worst"` | `"worst"`, `"closest"` or `"soonest"`; which shell decides. |
| `dodge.cooldown_ms` | `0.0` | Minimum gap between dodge attempts. |

`withdraw_hp`, `gadget_hp` and `super_hp` are not dodge values: they only
ride into the playstyle's `options` dictionary, so a file that never reads
`options.get("withdraw_hp")`, `options.get("gadget_hp")` or
`options.get("super_hp")` is unaffected and a legacy file with no `parameters`
changes nothing. Set any of them with the editor like any other parameter:

```powershell
.\.venv\Scripts\python.exe -m vanta.pyla edit mine --set withdraw_hp=0.6
.\.venv\Scripts\python.exe -m vanta.pyla edit mine --set gadget_hp=0.45
.\.venv\Scripts\python.exe -m vanta.pyla edit mine --set super_hp=0.4
```

The engine overlays only the dodge keys the file declares onto the session's
loaded `ProjectileConfig` before the `Bot` is built. Omitted keys keep the
TOML values; a legacy file with no `parameters` therefore changes nothing.
A playstyle that fails validation never reaches the session: `load` raises
before the first frame, so a broken file cannot half-start a run. Canonical
`export` writes every current value explicitly, which is why importing an
exported file is a complete snapshot rather than a partial override.

A minimal strict document:

```
{"schema":"vanta.pyla","schema_version":1,"id":"mine","name":"Mine","author":"ezurinho","date":"2026-12-07","brawlers":["all"],"gamemodes":["all"],"pyla":"1.1","parameters":{"aggression":1.2,"dodge":{"threat_priority":"closest","max_reaction_ms":320.0}}}

movement = (0.0, 0.0)
```

## Discovery and loading

`vanta.core.pyla.discover(folder)` reads every `.pyla` file, returns documents
sorted by id, and rejects two files with the same id. `resolve(name, folder)`
accepts an explicit path, a filename or an id. The default folder is
`playstyles/`; `VANTA_PLAYSTYLE_DIR` changes it. The CLI's discovery is scoped
to the folder it is given. Every editor write also checks the target folder
plus the app's bundled and user folders, so a file cannot quietly shadow a
bundled id even when a custom `--dir` is used.

```powershell
# list id, name, brawler and author
.\.venv\Scripts\python.exe -m vanta.pyla list

# the same data as JSON
.\.venv\Scripts\python.exe -m vanta.pyla list --dir .\playstyles --json

# the live route resolves a name against the configured folder
.\.venv\Scripts\python.exe -m vanta.live --shadow 20 --playstyle ball_hawk
.\.venv\Scripts\python.exe -m vanta.live --shadow 20 --playstyle .\playstyles\universal.pyla
$env:VANTA_PLAYSTYLE_DIR = "D:\vanta\playstyles"
```

The app's own playstyle list continues to be the folder it always used; this
console path is the explicit discovery and editing layer.

## Validation and errors

Validation parses the header, checks types and ranges, parses the body for
Python syntax and source safety, and **does not execute the body**. It creates
no session, opens no capture, sends no input and writes no file.

```powershell
.\.venv\Scripts\python.exe -m vanta.pyla validate .\playstyles\universal.pyla
```

A bad file names the path, line, field and expected value:

```
playstyles/mine.pyla:1: field 'brawlers': expected a non-empty list of strings; got 'all'
```

The body is checked by the same `check_source` guard the sandbox uses, so an
import or a private attribute is an error before anything is compiled into a
run. A syntax error points at the body line.

## Create, duplicate and edit

```powershell
# create from universal.pyla when it is in the folder, or pass --from
.\.venv\Scripts\python.exe -m vanta.pyla create --id mine --name "Mine"
.\.venv\Scripts\python.exe -m vanta.pyla duplicate ball_hawk --as hawk_copy
.\.venv\Scripts\python.exe -m vanta.pyla edit hawk_copy `
    --set aggression=1.3 `
    --set dodge.threat_priority=soonest
```

`edit` applies every `--set` to a copy, validates the whole result, and only
then writes atomically. `--set` values are JSON when they look like JSON
(numbers, booleans, lists, objects) and strings otherwise. `dodge.field` is an
alias for `parameters.dodge.field`. The same operation is available as
`vanta.core.pyla.set_field`, so a future GUI can paint the fields and call the
data layer instead of reimplementing the rules.

Every write produces the canonical form: one sorted, compact JSON header line,
a blank line, the body with its trailing newline normalised.

## Export the current configuration

The export command reads `assets/projectiles.toml` through the normal engine
loader and writes those dodge values into a canonical playstyle. It uses
`universal.pyla` as the body template when it exists; `--template` chooses
another one.

```powershell
.\.venv\Scripts\python.exe -m vanta.pyla export --out .\playstyles\current.pyla
.\.venv\Scripts\python.exe -m vanta.pyla export --out .\playstyles\current.pyla --force
.\.venv\Scripts\python.exe -m vanta.pyla export            # print, do not write
```

The round trip is byte-stable after the first canonical write: export,
`validate`, import and export again produce the same header and body. The
canonical file always carries the full `parameters` object, so an explicit
export records the values that were in effect rather than relying on defaults.

## Tests

`tests/test_pyla.py` covers a valid load, a missing field, a wrong type, an
unknown schema version, an unknown API version, duplicate ids, canonical
round-trip, validation without execution, the editor commands and the
pipeline using the loaded dodge and aggression values. `tests/test_withdraw_param.py`,
`tests/test_gadget_param.py` and `tests/test_super_param.py` cover the three
health fractions: their range, type checks, the editor aliases, the export
round trip and the universal brain backing off, spending the gadget earlier
and holding the super when the parameter is declared. `tests/test_debug_brain.py`
covers the Debug page's playstyle card and `describe_file`. They use temporary
files and the simulator; no network, emulator or game is involved.
