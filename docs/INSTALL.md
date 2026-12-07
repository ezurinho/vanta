# Install VANTA on Windows

This is the operator path for a Windows machine that has no Python. You do not
need to install Git, Python, pip or an IDE, and you never need to activate a
virtual environment. You need a connection for the first install: the installer
downloads the private runtime and the live dependencies.

The installer is a source checkout installer. Download the repository ZIP from
GitHub, extract it, and keep that folder; VANTA and its private runtime live
inside it.

## Before you start

- Windows 10 or 11, x64 or ARM64. A 32-bit Windows install is refused with a
  message; it is not supported by the pinned python.org archive.
- About 250 MB free for the runtime, the two Python archives (they stay in the
  local download cache) and the live dependencies. The cache can be deleted
  after a successful install.
- MuMu Player, BlueStacks, LDPlayer or a USB phone with debugging is optional
  for the install. The installer reports what is missing; it does not start or
  open any of them.
- No administrator prompt is needed for the normal path. Everything is written
  under the extracted VANTA folder and under your user profile. The installer
  does not write to the registry or change the system `PATH`.

## Step by step, by double click

1. Open the repository page in a browser. Press **Code**, then **Download ZIP**.
   The exact button is the green one above the file list. Extract the ZIP to a
   folder you can write to, for example
   `C:\Users\<you>\Documents\vanta`. Do not run it from inside the ZIP viewer:
   Windows gives a temporary read-only path there.
2. Open the extracted folder in File Explorer. You should see `install.cmd`,
   `install.ps1`, `installer-manifest.json`, `installer.py`, `README.md` and the
   `vanta` folder.
3. Double-click `install.cmd`. A console window opens and prints the steps. The
   first time, Windows may show **Windows protected your PC** (SmartScreen)
   because the script is not code-signed. The choice is yours: read the
   [SmartScreen and Defender](#smartscreen-and-defender) section below before
   choosing **More info** → **Run anyway**. Do not disable Defender to install.
4. If Windows asks for administrator rights, stop and read the message. The
   normal path never asks. The installer is per-user; a prompt would mean the
   folder or a security policy is blocking user writes, not that VANTA needs
   admin.
5. The installer downloads the official Python embeddable ZIP, verifies its
   SHA-256, copies the matching Tk runtime from the official full ZIP (the
   embeddable package does not contain Tk), seeds pip and installs the live
   extras. It writes `vanta.cmd` and the small generated `vanta_boot.py` entry
   point (the embeddable interpreter ignores the current directory, so the
   boot file adds the checkout to `sys.path` wherever it is extracted). It
   prints `OK`, `AVISO` and `FALTA` for the environment and finishes with a line
   naming `vanta.cmd`.
6. Double-click `vanta.cmd` in the same folder. It opens the VANTA desktop app
   with the private runtime. The console window closes after the app starts.
   The app's data remains in `%LOCALAPPDATA%\Vanta`; the runtime remains in the
   checkout's `.vanta` folder.

The first console window stays open at the end when you started it by double
click without arguments, so you can read an error. If you ran it with a flag,
it exits with that flag's status for scripting.

### If the machine already has Python 3.11 or 3.12

The installer uses it and creates a project-local `.venv` instead of downloading
the embeddable runtime. It still writes only inside the checkout. Python 3.10,
3.13 and newer are not accepted by this path; the bootstrap uses its own 3.12
runtime instead. `-Python <path>` selects a specific interpreter, and the
installer checks that it is 3.11 or 3.12.

## The flags

| Flag | What it does |
|---|---|
| `-DryRun` | Prints the architecture, every download with its SHA-256, every target path, the source copy when `-InstallRoot` differs, the log/state files and every command, then prints the environment report. It downloads nothing and writes nothing. |
| `-Check` | Prints the environment report only. Device and phone are `SIN VERIF.` because this mode does not start ADB. It does not install, download, create folders or change the system. |
| `-Python <path>` | Uses that Python 3.11/3.12 instead of searching `py`, `python3.12`, `python3.11` and `python`. |
| `-InstallRoot <path>` | Puts the private runtime, download cache, launcher, log and a copy of the app source/assets under another folder. Useful for tests and for a second checkout that does not depend on this one. Paths with spaces are supported. |

Examples from a terminal in the checkout:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Check
powershell -ExecutionPolicy Bypass -File .\install.ps1 -InstallRoot "D:\VANTA App"
```

`install.cmd` forwards the same flags. The PowerShell wrapper uses
`-ExecutionPolicy Bypass` for its own process only; it does not change the
machine policy. If a company policy blocks even that, use the PowerShell command
above from an allowed session.

`-DryRun` and `-Check` return 0 and are strictly read-only: they do not run
`adb devices`, import a runtime, download or create folders. That is deliberate:
starting the ADB server can write under the user profile, which would violate
"check only". Device and phone are shown as `SIN VERIF.` and the final line can
be `LISTO (sin verificar: dispositivo, teléfono; usa vanta.cmd --check)`: that
is an honest partial result, not a claim that the device is reachable. The
install report (after a real install) does query adb, and the live preflight
`vanta.cmd --check` is the full device check. An install returns
0 even when the environment report says a device or scrcpy is missing: those
are setup findings, not an installer failure. They return 2 for an unsupported
architecture or a bad interpreter and 4 for a download/hash/extraction failure.
The report always names the missing part and its next step.

## What the environment report means

The names are deliberately separate so a missing piece cannot hide inside a
generic "setup failed".

| Line | Meaning | Next step |
|---|---|---|
| `python` | The private runtime or a supported system Python | If it is `FALTA`, install again; the bootstrap downloads the pinned runtime. |
| `emuladores` | MuMu, BlueStacks and LDPlayer were found by their usual folders | Open the emulator you use; VANTA never starts one. |
| `adb` | An ADB executable was found in `VANTA_ADB`, `PATH`, the emulator folders or the Android SDK | `winget install --id Google.PlatformTools -e`, or download Android platform-tools from the official page and unzip it. |
| `dispositivo` | The installer's read-only modes do not execute adb; this line says `SIN VERIF.` and the final line names the limitation. The install report and `vanta.cmd --check` do query adb. | Connect the emulator/phone and run `vanta.cmd setup`; `offline` and `unauthorized` are named when they are queried. |
| `teléfono` | A USB phone is visible when adb is queried; a loopback emulator is not a phone | Connect USB debugging and accept the RSA prompt on the phone, then run `vanta.cmd setup`. |
| `scrcpy` | The headless capture helper | `winget install --id Genymobile.scrcpy -e`, or the official release page. Window capture works without it. |
| `onnxruntime` | The model runtime can be imported | Re-run the installer, or `python -m pip install onnxruntime` inside the private runtime. |
| `modelo` | At least one `.onnx` in `models` | Optional. Put a model there or set `VANTA_MODEL`; without it the rule-based bars and scene path runs. |

The exact commands and links are printed under each line, not kept in a
troubleshooting wiki:

```text
winget install --id Google.PlatformTools -e
https://developer.android.com/tools/releases/platform-tools
winget install --id Genymobile.scrcpy -e
https://github.com/Genymobile/scrcpy/releases
python -m pip install onnxruntime
https://onnxruntime.ai/
```

After the installer, the complete live preflight is still `vanta.cmd setup` and
then `vanta.cmd --check`; see [LIVESETUP.md](LIVESETUP.md) for MuMu ports, the
layout and the shadow/armed distinction. The installer's report is the short
form; it does not start the game or send a touch.

## What is downloaded, and why it is safe to check

The manifest pins every archive by URL and SHA-256:

| File | Official source | Use |
|---|---|---|
| `python-3.12.10-embeddable-amd64.zip` (or `arm64`) | python.org | The private interpreter. 3.12.10 is the last Python 3.12 release with Windows binaries. |
| `python-3.12.10-amd64.zip` (or `arm64`) | python.org | Only the matching `_tkinter.pyd`, `tcl86t.dll`, `tk86t.dll`, `zlib1.dll`, `Lib/tkinter` and `tcl` are copied. The embeddable ZIP has no Tk and the desktop app needs it. |
| `pip-26.2-py3-none-any.whl` | pythonhosted.org (PyPI's file host) | Seed for `python -m pip` inside the private runtime. |

The archives stay in `<install root>\.vanta\downloads`; the folder is ignored by
git. Existing files are reused only after their hash matches. A mismatch stops
the install before extraction and names both hashes. The installer does not use
a package mirror, a third-party Python build or a prebuilt `.venv` from someone
else.

The runtime is **not** put on `PATH`, is not registered as the system Python and
is not visible to other applications. `vanta.cmd` calls the private
`pythonw.exe` by absolute path.

## Upgrade

- **Source checkout with the private runtime:** run `install.cmd` again. It
  verifies the cached archives and reinstalls the live extras into the same
  private runtime. Settings, profiles, logs and models are not touched.
- **Source checkout with system Python 3.11/3.12:** run `install.ps1` again; it
  reuses the project-local `.venv`.
- **Packaged `VANTA.exe`:** replace the file with the newer release. The packaged
  app does not use this installer.

## Uninstall cleanly

1. Close VANTA. Stop any live session first; do not delete a folder while the
   app is writing.
2. Delete the checkout folder (or at least `.vanta`, `.venv`, `vanta.cmd`,
   `vanta_boot.py`, `install.log` and the download cache). This removes the
   private runtime, the dependencies and the launcher. No registry entry or
   `PATH` entry remains.
3. Optional user data lives in `%LOCALAPPDATA%\Vanta`: settings, profiles,
   playstyle copies, recordings and logs. Delete it only if you also want to
   lose that data. The installer never puts credentials, sessions or API keys
   there.
4. If you installed system Python yourself for the old flow, remove it with
   **Settings → Apps** as usual. The VANTA installer did not install or register
   it.

There is no service, scheduled task, startup entry or driver to remove.

## SmartScreen and Defender

VANTA's scripts and the private app are **not code-signed**. A downloaded ZIP
and an unsigned `vanta.cmd` can therefore trigger **Windows protected your PC**
or a Defender reputation warning. That is a warning about provenance and
reputation, not proof that the file is malicious; it is also not a guarantee
that every copy is safe.

What to do:

- Download the checkout from the project's official GitHub repository, not a
  repost or a file-sharing link.
- Inspect `install.ps1`, `installer.py` and `installer-manifest.json` in a text
  editor. The manifest shows the exact URLs and SHA-256 values; the script only
  downloads those URLs and writes under the checkout.
- If you trust the source, open **More info** on the SmartScreen panel and choose
  **Run anyway**. If you do not, close the panel and do not run it.
- Do not disable Defender, add a broad exclusion or turn off SmartScreen to make
  the warning disappear. If Defender quarantines a downloaded archive, restore
  it only after checking the hash against the manifest yourself with
  `Get-FileHash -Algorithm SHA256`.
- `install.cmd` uses a per-process `-ExecutionPolicy Bypass`; it does not weaken
  the machine's execution policy. A managed computer may still block it, and
  that block should be handled by its administrator, not bypassed.

The official CPython files are published by the Python Software Foundation and
the pip wheel by PyPI. The installer still verifies them because HTTPS alone
does not prove that a cached file is the one the manifest selected.

## What was not tested by the installer

The installer verifies that the private runtime imports numpy, onnxruntime,
mss, OpenCV and Tk. It does **not** install an emulator, start Brawl Stars,
connect a phone, run an armed session or prove that a particular emulator build
accepts touches. Those remain `docs/LIVESETUP.md` steps and require the real
device. A headless `--check` is a setup report, not a live run.

## Troubleshooting

| Symptom | What it means |
|---|---|
| `No se pudo descargar ...` | The machine is offline, a proxy blocks python.org/PyPI, or TLS is intercepted. Fix the connection; do not use an unverified mirror. |
| `Hash incorrecto` | The cached file is not the pinned archive. Delete that file under `.vanta\downloads` and retry; if it repeats, stop and inspect the network/proxy. |
| `No encontré python312._pth` | The embeddable ZIP was not the expected layout. Delete `.vanta` and retry; do not mix files from another Python build. |
| `pip falló` | The log tail is printed and `install.log` has the full output. Check the connection and free space, then rerun. |
| `no puede importar ... tkinter` | The Tk copy is incomplete. Delete `.vanta` and rerun; the installer must copy `DLLs/zlib1.dll` as well as the Tcl/Tk DLLs. |
| `vanta.cmd` says the Python is missing | The checkout was moved or `.vanta` was deleted. Run `install.cmd` again from the new location. |
| SmartScreen blocks `install.cmd` | See the honest warning above. Use the repository copy and decide for yourself; do not disable security globally. |

## See also

- [README installation](../README.md#install-in-three-steps)
- [Live setup: MuMu, ADB, layout](LIVESETUP.md)
- [Troubleshooting](TROUBLESHOOTING.md)
- [Architecture](ARCHITECTURE.md)
