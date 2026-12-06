# Session supervisor

`vanta/core/supervisor.py` keeps the MuMu emulator and Brawl Stars alive while the
project is being tested, and records what the machine looked like when they
died. It only uses manager, process and ADB queries: it never touches the game.

## Use

```bat
python -m vanta.supervisor --check           :: JSON status
python -m vanta.supervisor --check --strict  :: exit 2 unless everything is up
python -m vanta.supervisor --once            :: one repair pass
python -m vanta.supervisor --watch           :: keep the session alive
python -m vanta.supervisor --watch --dry-run
```

Exit codes: `0` fine, `1` `--once` ended with the session down, `2` strict
check found the session down, `3` needs an elevated shell, `4` gave up after a
budget.

The defaults point at `C:\Program Files\Netease\MuMuPlayer\nx_main` and
instance `0`. Override with `VANTA_MUMU_MANAGER`, `VANTA_ADB`,
`VANTA_ADB_SERIAL`, `VANTA_MUMU_INDEX` or `--instance`.

`--check` does not repair anything; it does start the adb daemon if it is not
running, because that is the only way to ask whether the device is there.

## How it decides

The manager is the authority: `MuMuManager info -v 0` reports
`is_process_started` and `is_android_started`, so a booting instance is not
mistaken for a dead one. Process names are only a fallback when the manager
cannot answer.

| Layer | Signal | Repair |
|---|---|---|
| Emulator | `is_process_started` | shutdown, relaunch, wait for boot and ADB |
| Android | `is_android_started` | wait: booting is not a fault |
| Device | `adb devices` for the serial | restart the adb server if adb failed, then `adb connect` again on the next pass; never relaunch MuMu or open a second match for an ADB hiccup |
| Game | `pidof com.supercell.brawlstars`, else `ps -A` | `am start` the game activity |

Every ADB call goes through `MuMuManager adb -v <instance> --cmd ...`, so the
instance flag is the same one the manager uses and there is no fixed serial to
get wrong. The direct `adb connect` remains only for instance 0.

A device the manager says is up but ADB cannot reach is an **ADB problem**: the
game is the user's, so the supervisor keeps it and repairs the connection on
the next pass instead of shutting MuMu down. It also never starts the game
through an unreachable device, so a live match is not opened a second time. A
relaunch is only for an emulator the manager says exited.

A bundle is written once per failure: an ADB outage that lasts minutes
leaves one bundle (copying its dump once), and only a new failure after the
connection returns leaves another. Writing one per five-second pass would
copy the same dump until the disk filled.

`--once` follows the whole chain: a relaunch that comes up also starts the
game, so one call leaves a complete session. Budgets: 6 emulator relaunches per
hour, 10 game starts per hour. A budget that runs out writes a bundle and the
command exits `4`.

The last observed state is kept in `crashes\state.json`, so running `--once`
after a crash still records it, even though this process never saw the session
up. A state older than 15 minutes is ignored (a reboot or a manual shutdown is
not evidence), and a bundle from a cold start says when the session was last
seen up.

## The crash bundle

MuMu catches its own crashes with **Crashpad** before Windows sees them: the
real dumps live in `nx_device\<version>\shell\crash-files\reports` (UUID names)
and the Sentry folders under `nx_main`. Those are the primary source. WER
LocalDumps stays configured as a backup for a crash that escapes Crashpad.

Each unexpected death writes `%LOCALAPPDATA%\Vanta\logs\crashes\<timestamp>-<reason>/`
with:

- `crash.json` — driver version (`nvidia-smi`), player build (`MuMuManager
  version`), the instance JSON (`MuMuManager info`), `adb devices`, top
  processes by RSS, Windows Application Error events
  (IDs 1000/1001/1002, last 30 minutes, each with its raw properties so the
  faulting module survives even when the message is empty) and the dumps it
  found;
- any `*.dmp` / `*.mdmp` from the Crashpad folders, `%LOCALAPPDATA%\CrashDumps`,
  `%TEMP%\CrashDumps` or `%LOCALAPPDATA%\Vanta\logs\crashes\dumps`, copied in
  (up to 1 GiB each). Only dumps newer than the last time the session was seen
  up are evidence; in the WER folders only files named after `MuMuNx*` count,
  while the Crashpad folders are trusted by location. The bundle waits up to
  30 s for the dump;
- `supervisor.log` — the last 400 lines of the session.

## Minidumps exist only if Windows is told to write them

WER does not keep dumps by default. One elevated run enables LocalDumps (mini
dumps, three kept, only `MuMuNx*` files) for every `MuMuNx*.exe` that is
actually installed, including the renderer under `nx_device\<version>\shell`:

```bat
python -m vanta.supervisor --install-dumps
```

Without elevation the command writes
`%LOCALAPPDATA%\Vanta\logs\crashes\enable-dumps.reg` and exits with code `3`;
double-click that file (or run the same command in an administrator prompt) and
the next crash leaves a dump the supervisor copies. To undo it:

```bat
reg delete "HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps" /f
```

A mini dump keeps the faulting module and the stack, which is what names
`nvoglv64.dll`; a full dump would be several GB and would not be copied inside
the wait window. The supervisor only accepts dumps named after a MuMu
executable and newer than the last time the session was seen up: a Discord dump
landing at the same moment is not evidence.

Bundles are pruned to the newest 20 after each write: a 30 MB dump every two
minutes would otherwise fill the disk.

## Limits

- Windows only: `MuMuManager`, `adb`, `reg` and `nvidia-smi` are the interfaces.
- The supervisor cannot tell a crash from a deliberate shutdown; both look like
  a missing process and both get a relaunch (subject to the budget).
- A hung emulator whose process still answers `is_process_started` is alive to
  this supervisor. Frozen-frame detection belongs to the state finder.
- It does not press menus, dismiss the idle dialog or detect a ban screen.
- Enabling LocalDumps is a machine-wide policy for the MuMu executables (mini
  dumps, three kept). It is the only system change the project makes.
- Crashpad folders are shared by every instance, so a crash of another instance
  in the same window can be copied too; the file name is a UUID, not an
  instance id.
