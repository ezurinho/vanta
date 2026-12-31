"""VANTA's Windows installer logic.

This module is deliberately dependency-free: it runs before numpy, OpenCV or
onnxruntime exist, and the PowerShell bootstrap may call it with the private
embeddable interpreter. It never imports the VANTA package, so a check or a
dry run cannot touch project state through an accidental import.

The PowerShell script owns the one job Python cannot do before Python exists:
downloading and unpacking the private interpreter. Everything after that is
here, where it can be tested without a window, an emulator or a network.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
MANIFEST_PATH = ROOT / "installer-manifest.json"
SUPPORTED_VERSIONS = {(3, 11), (3, 12)}
DEFAULT_MANIFEST = MANIFEST_PATH
_VERSION_RE = re.compile(r"(?<!\d)(\d+)\.(\d+)(?:\.(\d+))?")


class InstallerError(RuntimeError):
    """A setup failure with a message the operator can act on."""


@dataclass(frozen=True)
class Archive:
    url: str
    sha256: str

    @classmethod
    def from_dict(cls, data):
        return cls(str(data["url"]), str(data["sha256"]).lower())


@dataclass(frozen=True)
class PythonBuild:
    arch: str
    embeddable: Archive
    full: Archive


@dataclass(frozen=True)
class Candidate:
    executable: str
    prefix: tuple[str, ...]
    version: tuple[int, int]
    label: str

    @property
    def argv(self):
        return [self.executable, *self.prefix]

    @property
    def version_text(self):
        return "%d.%d" % self.version


@dataclass(frozen=True)
class Paths:
    root: Path
    downloads: Path
    python_dir: Path
    venv: Path
    venv_python: Path
    launcher: Path
    log: Path
    install_json: Path

    @property
    def embedded_python(self):
        return self.python_dir / "python.exe"

@dataclass(frozen=True)
class Check:
    name: str
    state: str
    detail: str
    hint: str = ""


@dataclass(frozen=True)
class CheckReport:
    checks: tuple[Check, ...]
    ready: bool


def load_manifest(path: Path | str = DEFAULT_MANIFEST) -> dict:
    """Read and validate the small manifest both layers share."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InstallerError("could not read %s: %s" % (path, error)) from error
    if data.get("schema") != 1:
        raise InstallerError("manifest schema is not supported in %s" % path)
    python = data.get("python") or {}
    builds = python.get("builds") or {}
    if not builds:
        raise InstallerError("the manifest does not declare Python builds")
    for arch, build in builds.items():
        for kind in ("embeddable", "full"):
            archive = (build or {}).get(kind) or {}
            url = str(archive.get("url", ""))
            digest = str(archive.get("sha256", ""))
            if not url.startswith("https://") or len(digest) != 64:
                raise InstallerError("incomplete %s/%s archive in the manifest" % (arch, kind))
    pip = data.get("pip") or {}
    if not str(pip.get("url", "")).startswith("https://") or len(str(pip.get("sha256", ""))) != 64:
        raise InstallerError("the manifest does not declare a verifiable pip wheel")
    return data


def normalize_arch(machine: str | None = None) -> str | None:
    """Map process/OS names to the two architectures python.org publishes."""
    value = (machine or platform.machine() or "").strip().lower()
    if value in ("amd64", "x86_64", "x64", "i686", "i386", "x86"):
        return "amd64" if value not in ("i686", "i386", "x86") else None
    if value in ("arm64", "aarch64"):
        return "arm64"
    return None


def detect_arch(machine: str | None = None) -> str:
    arch = normalize_arch(machine)
    if arch is None:
        raise InstallerError(
            "unsupported architecture (%s). VANTA installs Python for Windows "
            "x64 or ARM64; download the matching official package from "
            "https://www.python.org/downloads/windows/" % (machine or platform.machine()))
    return arch


def select_build(manifest: dict, arch: str) -> PythonBuild:
    builds = manifest["python"]["builds"]
    if arch not in builds:
        raise InstallerError(
            "there is no official Python for %s. amd64 and arm64 are supported." % arch)
    data = builds[arch]
    return PythonBuild(arch, Archive.from_dict(data["embeddable"]),
                       Archive.from_dict(data["full"]))


def pip_archive(manifest: dict) -> Archive:
    return Archive.from_dict(manifest["pip"])


def parse_version(text: str) -> tuple[int, int] | None:
    match = _VERSION_RE.search(text or "")
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def supported_version(version: tuple[int, int] | None) -> bool:
    return version in SUPPORTED_VERSIONS


def _startup_kwargs():
    """Keep every probe hidden; the installer never steals focus."""
    if os.name != "nt":
        return {}
    kwargs = {}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if flags:
        kwargs["creationflags"] = flags
    startupinfo = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo is not None:
        info = startupinfo()
        info.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
        info.wShowWindow = 0
        kwargs["startupinfo"] = info
    return kwargs


def run_hidden(argv, timeout: float = 10.0, cwd: str | os.PathLike | None = None,
               env: dict | None = None):
    """Run a local helper with no console and a bounded wait."""
    try:
        done = subprocess.run(
            [str(item) for item in argv], capture_output=True, text=True,
            errors="replace", timeout=timeout, cwd=str(cwd) if cwd else None,
            env=env, **_startup_kwargs())
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.SubprocessError) as error:
        return 1, "%s: %s" % (type(error).__name__, error)


def _candidate_from_probe(executable: str, prefix, label: str, run) -> Candidate | None:
    code = ("import sys; print('%d.%d %s' % (sys.version_info[0], "
            "sys.version_info[1], '64' if sys.maxsize > 2**32 else '32'))")
    code, text = run([executable, *prefix, "-c", code], timeout=8.0)
    if code != 0:
        return None
    last = text.strip().splitlines()[-1] if text.strip() else ""
    version = parse_version(last)
    if version is None or last.rstrip().endswith(" 32"):
        return None
    return Candidate(str(executable), tuple(prefix), version, label)


def probe_pythons(env=None, which=shutil.which, run=run_hidden,
                  include_current=True):
    """Return (first supported candidate, labels of every interpreter seen)."""
    env = env if env is not None else os.environ
    seen: list[str] = []
    candidates: list[tuple[str, tuple[str, ...], str]] = []
    configured = str(env.get("VANTA_PYTHON", "")).strip()
    if configured:
        candidates.append((configured, (), "VANTA_PYTHON"))
    py = which("py") if which is not None else None
    if py:
        candidates.extend([
            (str(py), ("-3.12",), "py -3.12"),
            (str(py), ("-3.11",), "py -3.11"),
        ])
    for name in ("python3.12", "python3.11", "python"):
        found = which(name)
        if found:
            candidates.append((str(found), (), name))
    if include_current and supported_version(parse_version(platform.python_version())):
        candidates.append((sys.executable, (), "this interpreter"))

    seen_paths = set()
    for executable, prefix, label in candidates:
        key = (os.path.normcase(os.path.abspath(executable)), prefix)
        if key in seen_paths:
            continue
        seen_paths.add(key)
        if "windowsapps" in os.path.normcase(executable):
            # The Store alias can open the Store instead of running Python.
            continue
        found = _candidate_from_probe(executable, prefix, label, run)
        if found is None:
            continue
        seen.append("%s (%d.%d)" % (label, *found.version))
        if supported_version(found.version):
            return found, seen
    return None, seen


def find_supported_python(env=None, which=shutil.which, run=run_hidden,
                          include_current=True):
    candidate, _seen = probe_pythons(env, which=which, run=run,
                                    include_current=include_current)
    return candidate


def version_of(python: str | os.PathLike, run=run_hidden) -> tuple[int, int] | None:
    code = "import sys; print('%d.%d' % sys.version_info[:2])"
    code, text = run([str(python), "-c", code], timeout=8.0)
    return parse_version(text.strip()) if code == 0 else None


def resolve_paths(root: str | os.PathLike | None = None, *,
                  version: str = "3.12.10", arch: str = "amd64",
                  embedded_python: str | os.PathLike | None = None) -> Paths:
    root_path = Path(root).expanduser() if root else ROOT
    try:
        root_path = root_path.resolve()
    except OSError:
        root_path = root_path.absolute()
    if embedded_python:
        python_dir = Path(embedded_python).expanduser().resolve().parent
    else:
        python_dir = root_path / ".vanta" / ("python-%s-%s" % (version, arch))
    venv = root_path / ".venv"
    return Paths(
        root=root_path,
        downloads=root_path / ".vanta" / "downloads",
        python_dir=python_dir,
        venv=venv,
        venv_python=venv / "Scripts" / "python.exe",
        launcher=root_path / "vanta.cmd",
        log=root_path / "install.log",
        install_json=root_path / ".vanta" / "install.json",
    )


def parse_adb_devices(text: str) -> list[tuple[str, str]]:
    """Rows from `adb devices`, with the daemon banner ignored."""
    rows = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.lower().startswith("list of devices"):
            continue
        if line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] in (
                "device", "offline", "unauthorized", "bootloader"):
            rows.append((parts[0], parts[1]))
    return rows


def _env_paths(env=None) -> dict:
    env = env if env is not None else os.environ
    program_files = env.get("ProgramFiles") or r"C:\Program Files"
    program_files_x86 = env.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    drive = env.get("SystemDrive") or "C:"
    return {
        "pf": program_files,
        "pf86": program_files_x86,
        "drive": drive,
    }


def emulator_adb_paths(env=None) -> dict[str, list[str]]:
    paths = _env_paths(env)
    return {
        "MuMu": [
            os.path.join(paths["pf"], "Netease", "MuMuPlayer", "nx_main", "adb.exe"),
            os.path.join(paths["pf"], "Netease", "MuMuPlayer-12.0", "shell", "adb.exe"),
            os.path.join(paths["pf"], "Netease", "MuMuPlayer-12.0", "nx_main", "adb.exe"),
            os.path.join(paths["pf86"], "Netease", "MuMuPlayer", "nx_main", "adb.exe"),
        ],
        "BlueStacks": [
            os.path.join(paths["pf"], "BlueStacks_nxt", "HD-Adb.exe"),
            os.path.join(paths["pf"], "BlueStacks", "HD-Adb.exe"),
            os.path.join(paths["pf"], "BlueStacks_msi5", "HD-Adb.exe"),
        ],
        "LDPlayer": [
            os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer9", "adb.exe"),
            os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer4.0", "adb.exe"),
            os.path.join(paths["pf"], "LDPlayer", "LDPlayer9", "adb.exe"),
        ],
    }


def discover_adb(env=None, which=shutil.which, exists=os.path.isfile):
    """Find an adb without starting an emulator or changing PATH."""
    env = env if env is not None else os.environ
    configured = str(env.get("VANTA_ADB", "")).strip()
    if configured and exists(configured):
        return configured, "VANTA_ADB"
    found = which("adb")
    if found:
        return found, "PATH"
    for name, candidates in emulator_adb_paths(env).items():
        for path in candidates:
            if exists(path):
                return path, name
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = str(env.get(key, "")).strip()
        if root:
            candidate = os.path.join(root, "platform-tools", "adb.exe")
            if exists(candidate):
                return candidate, key
    local = str(env.get("LOCALAPPDATA", "")).strip()
    if local:
        candidate = os.path.join(local, "Android", "Sdk", "platform-tools", "adb.exe")
        if exists(candidate):
            return candidate, "Android SDK"
    return None, ""


def emulator_dirs(env=None) -> dict[str, list[str]]:
    paths = _env_paths(env)
    return {
        "MuMu": [
            os.path.join(paths["pf"], "Netease", "MuMuPlayer"),
            os.path.join(paths["pf"], "Netease", "MuMuPlayer-12.0"),
            os.path.join(paths["pf86"], "Netease", "MuMuPlayer"),
        ],
        "BlueStacks": [
            os.path.join(paths["pf"], "BlueStacks_nxt"),
            os.path.join(paths["pf"], "BlueStacks"),
            os.path.join(paths["pf"], "BlueStacks_msi5"),
        ],
        "LDPlayer": [
            os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer9"),
            os.path.join(paths["drive"] + os.sep, "LDPlayer", "LDPlayer4.0"),
            os.path.join(paths["pf"], "LDPlayer", "LDPlayer9"),
        ],
    }


def detect_emulators(env=None, exists=os.path.isfile, isdir=os.path.isdir) -> list[str]:
    adb_paths = emulator_adb_paths(env)
    install_dirs = emulator_dirs(env)
    found = []
    for name, paths in adb_paths.items():
        if (any(exists(path) for path in paths)
                or any(isdir(path) for path in install_dirs[name])):
            found.append(name)
    return found


def missing_hint(kind: str, manifest: dict) -> str:
    links = manifest.get("links") or {}
    if kind == "adb":
        return ("install Android platform-tools with: %s\n"
                "     or download %s and unzip platform-tools"
                % (links.get("adb_command", "winget install --id Google.PlatformTools -e"),
                   links.get("adb_download", "")))
    if kind == "scrcpy":
        return ("install scrcpy with: %s\n"
                "     or download %s (scrcpy 2.x or 3.x is required)"
                % (links.get("scrcpy_command", "winget install --id Genymobile.scrcpy -e"),
                   links.get("scrcpy_download", "")))
    if kind == "onnxruntime":
        return ("install the runtime with: python -m pip install onnxruntime\n"
                "     or run install.cmd again; docs: %s"
                % links.get("onnxruntime_download", "https://onnxruntime.ai/"))
    if kind == "model":
        return ("there is no .onnx file in the models folder; model-free mode uses "
                "bars + scene. For the detector, put an .onnx in models or set "
                "VANTA_MODEL. See docs/LIVESETUP.md.")
    if kind == "device":
        return (
            "connect the emulator or phone and check that `adb devices` "
            "says `device` (not `offline` or `unauthorized`); then run "
            "`vanta.cmd setup`.")
    if kind == "python":
        return ("download Python 3.12 from %s or let install.cmd install "
                "VANTA's private runtime." % links.get("python_download", ""))
    return ""


def _line_for_check(check: Check) -> str:
    label = {"ok": "OK", "warn": "WARN", "missing": "MISSING",
             "unverified": "UNVERIFIED"}.get(check.state, check.state)
    line = "%-9s %-13s %s" % (label, check.name, check.detail)
    if check.hint:
        line += "\n     -> " + check.hint
    return line


def print_report(report: CheckReport) -> None:
    for check in report.checks:
        print(_line_for_check(check))
    print("")
    unverified = [check.name for check in report.checks
                  if check.state == "unverified"]
    if report.ready:
        note = (" (unverified: %s; use vanta.cmd --check)" % ", ".join(unverified)
                if unverified else "")
        print("READY" + note)
    else:
        print("NOT READY: resolve the MISSING and WARN lines above.")


def _find_onnxruntime(paths: Paths, embedded_python: Path,
                      run, probe: bool = False) -> tuple[bool, str]:
    """Check only the runtime VANTA will use, never the system interpreter.

    A read-only report inspects the target's site-packages; an install may
    import it to prove the DLL actually loads. `importlib.find_spec` is not
    used here because finding onnxruntime in the installer's own interpreter
    says nothing about the private runtime or .venv.
    """
    sites = []
    if embedded_python.exists():
        sites.append((embedded_python,
                      embedded_python.parent / "Lib" / "site-packages"))
    if paths.venv_python.exists():
        sites.append((paths.venv_python, paths.venv / "Lib" / "site-packages"))
    target = None
    for python, site in sites:
        package = site / "onnxruntime"
        if package.is_dir():
            target = (python, package)
            break
    if target is None:
        return False, "not installed in VANTA's runtime: the weights cannot be read"
    if not probe:
        return True, "instalado en %s" % target[1]
    code, text = run([str(target[0]), "-c",
                      "import onnxruntime; print(onnxruntime.__version__)"],
                     timeout=15.0)
    if code == 0 and text.strip():
        return True, "instalado (%s)" % text.strip().splitlines()[-1]
    return False, "the folder exists, but onnxruntime does not load: reinstall"


def environment_report(paths: Paths, manifest: dict, *,
                       embedded_python: Path | None = None,
                       system_python: Candidate | None = None,
                       env=None, which=shutil.which, exists=os.path.isfile,
                       adb: str | None = None, run=run_hidden,
                       probe_devices: bool = False,
                       probe_runtime: bool = False) -> CheckReport:
    """Build the same report for -Check and for the end of an install.

    Every detection is read-only. `adb` may be passed explicitly by tests;
    None means discover, and an empty string means "pretend it is missing".
    """
    env = env if env is not None else os.environ
    embedded = Path(embedded_python or paths.embedded_python)
    checks: list[Check] = []

    if embedded.exists():
        version = version_of(embedded, run=run)
        checks.append(Check("python", "ok" if version else "warn",
                            ("private runtime %s · %s" % (embedded, ".".join(
                                str(part) for part in version))) if version
                            else "private runtime present, but it does not respond: %s" % embedded,
                            "" if version else "delete .vanta and run install.cmd again"))
    elif system_python is not None:
        checks.append(Check("python", "ok",
                            "system %s (%s); a local .venv will be used"
                            % (system_python.label, system_python.version_text), ""))
    else:
        checks.append(Check("python", "missing",
                            "no Python 3.11/3.12; install.cmd can install a private runtime", missing_hint("python", manifest)))

    emulators = detect_emulators(env, exists=exists)
    checks.append(Check(
        "emulators", "ok" if emulators else "warn",
        ", ".join(emulators) if emulators else "MuMu, BlueStacks and LDPlayer not found",
        "" if emulators else "install one and open it; VANTA does not start emulators."))

    if adb is None:
        adb_path, adb_source = discover_adb(env, which=which, exists=exists)
    else:
        adb_path, adb_source = (adb or None), ("prueba" if adb else "")
    if not adb_path:
        checks.append(Check("adb", "missing", "not found", missing_hint("adb", manifest)))
        checks.append(Check("device", "missing", "without adb no device can be detected",
                            "install ADB and connect the emulator or phone."))
        checks.append(Check("phone", "missing", "not checked", missing_hint("device", manifest)))
    else:
        checks.append(Check("adb", "ok", "%s · %s" % (adb_path, adb_source)))
        if not probe_devices:
            checks.append(Check(
                "device", "unverified",
                "not checked: -DryRun/-Check are read-only and do not run adb",
                "use `vanta.cmd setup` or the `vanta.cmd --check` preflight."))
            checks.append(Check(
                "phone", "unverified",
                "not checked in read-only mode",
                "connect the phone with USB debugging and run `vanta.cmd setup`."))
        else:
            code, text = run([adb_path, "devices"], timeout=8.0)
            rows = parse_adb_devices(text) if code == 0 else []
            devices = [serial for serial, state in rows if state == "device"]
            if devices:
                checks.append(Check("device", "ok", "device · " + ", ".join(devices)))
                phone = [serial for serial in devices
                         if not serial.startswith("127.0.0.1") and not serial.startswith("emulator-")]
                checks.append(Check("phone", "ok" if phone else "warn",
                                    (", ".join(phone)) if phone else
                                    "no USB phone connected; the emulator will be used",
                                    "" if phone else "connect the phone with USB debugging and "
                                    "run `vanta.cmd setup`."))
            else:
                unauthorized = [serial for serial, state in rows if state == "unauthorized"]
                offline = [serial for serial, state in rows if state == "offline"]
                detail = "adb responds, but no device is ready"
                if unauthorized:
                    detail += "; unauthorized: " + ", ".join(unauthorized)
                elif offline:
                    detail += "; offline: " + ", ".join(offline)
                checks.append(Check("device", "missing", detail,
                                    missing_hint("device", manifest)))
                checks.append(Check("phone", "missing", "not detected",
                                    missing_hint("device", manifest)))

    scrcpy = str(env.get("VANTA_SCRCPY", "")).strip()
    if not scrcpy or not exists(scrcpy):
        scrcpy = which("scrcpy")
    checks.append(Check("scrcpy", "ok" if scrcpy else "warn",
                        str(scrcpy) if scrcpy else "not installed (window capture does not need it)",
                        "" if scrcpy else missing_hint("scrcpy", manifest)))

    onnx, onnx_detail = _find_onnxruntime(paths, embedded, run, probe=probe_runtime)
    checks.append(Check("onnxruntime", "ok" if onnx else "missing", onnx_detail,
                        "" if onnx else missing_hint("onnxruntime", manifest)))

    model_env = str(env.get("VANTA_MODEL", "")).strip()
    if model_env:
        model_ok = exists(model_env)
        checks.append(Check("model", "ok" if model_ok else "warn",
                            model_env if model_ok else "VANTA_MODEL does not exist: " + model_env,
                            "" if model_ok else missing_hint("model", manifest)))
    else:
        model_dir = paths.root / "models"
        try:
            models = sorted(str(path) for path in model_dir.glob("*.onnx"))
        except OSError:
            models = []
        checks.append(Check("model", "warn" if not models else "ok",
                            models[0] if models else "none in %s (bars + scene)" % model_dir,
                            "" if models else missing_hint("model", manifest)))

    critical = [check for check in checks if check.name in
                ("python", "adb", "device", "onnxruntime")]
    ready = all(check.state in ("ok", "unverified") for check in critical)
    return CheckReport(tuple(checks), ready)


def plan_actions(manifest: dict, arch: str, system_python: Candidate | None,
                 paths: Paths) -> list[str]:
    """The human-readable installation plan, shared by DryRun and docs."""
    build = select_build(manifest, arch)
    pip = pip_archive(manifest)
    deps = " ".join(manifest.get("dependencies") or [])
    actions: list[str] = []
    if system_python is not None:
        actions.extend([
            "Use system Python %s (%s); Python is not downloaded."
            % (system_python.label, system_python.version_text),
            "Create or reuse the environment %s." % paths.venv,
            'Run: "%s" -m pip install -e ".[live]" in %s.'
            % (paths.venv_python, paths.root),
            "Write %s and the generated vanta_boot.py with the .venv Python and a "
            "shortcut that opens the app." % paths.launcher,
        ])
    else:
        actions.extend([
            "Download the official embeddable Python: %s" % build.embeddable.url,
            "Verify SHA-256 %s before extracting." % build.embeddable.sha256,
            "Extract it to %s." % paths.python_dir,
            "Download the official full ZIP to copy Tk (the embeddable build does not include it): %s"
            % build.full.url,
            "Verify SHA-256 %s and copy only DLLs/_tkinter.pyd, DLLs/tcl86t.dll, "
            "DLLs/tk86t.dll, DLLs/zlib1.dll, Lib/tkinter and tcl." % build.full.sha256,
            "Enable DLLs, Lib, Lib\\site-packages and `import site` in python312._pth.",
            "Download pip %s and verify SHA-256 %s before extracting it."
            % (manifest["pip"]["version"], pip.sha256),
            'Run: "%s" -m pip install %s.' % (paths.embedded_python, deps),
            "Write %s and the generated vanta_boot.py with the private Python and a "
            "shortcut that opens the app." % paths.launcher,
        ])
    if paths.root.resolve() != ROOT.resolve():
        actions.append(
            "Copy vanta, assets, playstyles, models and pyproject.toml from %s to %s."
            % (ROOT, paths.root))
    actions.extend([
        "Write the install log to %s." % paths.log,
        "Write the .vanta/install.json state.",
        "Run the read-only environment check and explain every missing item.",
    ])
    return actions


def print_dry_run(paths: Paths, manifest: dict, arch: str,
                  system_python: Candidate | None, env=None) -> None:
    print("VANTA installer · DryRun")
    print("Nothing is downloaded or written. These are the prepared actions:")
    print("")
    print("Detected architecture: %s" % arch)
    print("App folder: %s" % paths.root)
    print("Private runtime: %s" % paths.python_dir)
    print("Launcher: %s" % paths.launcher)
    print("")
    for number, action in enumerate(plan_actions(manifest, arch, system_python, paths), 1):
        print("%2d. %s" % (number, action))
    print("")
    print("Environment check (no writes):")
    report = environment_report(paths, manifest, system_python=system_python, env=env)
    print_report(report)


def print_check(paths: Paths, manifest: dict, system_python: Candidate | None,
                embedded_python: Path | None = None, env=None, *,
                probe_devices: bool = False,
                probe_runtime: bool = False,
                read_only: bool = True) -> None:
    print("VANTA installer · Check" if read_only else "VANTA installer · Informe final")
    if read_only:
        print("Read-only: downloads nothing, creates no folders and changes nothing on the system.")
    else:
        print("Post-install report: it may query ADB and import the runtime.")
    print("App folder: %s" % paths.root)
    print("")
    report = environment_report(paths, manifest, embedded_python=embedded_python,
                                system_python=system_python, env=env,
                                probe_devices=probe_devices,
                                probe_runtime=probe_runtime)
    print_report(report)


def _log(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text.rstrip() + "\n")
    except OSError:
        pass


def _run_logged(argv, paths: Paths, timeout: float = 1800.0,
                cwd: str | os.PathLike | None = None) -> tuple[int, str]:
    code, text = run_hidden(argv, timeout=timeout, cwd=cwd)
    _log(paths.log, "$ " + " ".join(str(item) for item in argv))
    if text:
        _log(paths.log, text)
    return code, text


def _venv_python(candidate: Candidate, paths: Paths) -> None:
    version = version_of(paths.venv_python) if paths.venv_python.exists() else None
    if paths.venv.exists() and not version:
        raise InstallerError(
            "the folder %s exists but does not contain a valid Python; rename or "
            "delete it and run install.cmd again." % paths.venv)
    if version and not supported_version(version):
        raise InstallerError(
            "the .venv uses Python %d.%d, not 3.11/3.12; rename or delete it." % version)
    if version:
        print("Reusing %s (Python %d.%d)." % (paths.venv, *version))
        return
    print("Creating local environment %s..." % paths.venv)
    code, text = _run_logged([*candidate.argv, "-m", "venv", str(paths.venv)], paths)
    if code != 0 or not paths.venv_python.exists():
        raise InstallerError("could not create the virtual environment: %s" % _tail(text))


def _pip_install(python: Path, args: list[str], paths: Paths) -> None:
    print("Installing dependencies; this can take a few minutes...")
    command = [str(python), "-m", "pip", "install", "--disable-pip-version-check",
               "--no-input", "--no-warn-script-location", *args]
    code, text = _run_logged(command, paths, cwd=paths.root)
    if code != 0:
        raise InstallerError("pip failed (exit code %d):\n%s" % (code, _tail(text)))


def _tail(text: str, lines: int = 14) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _verify_runtime(python: Path, paths: Paths) -> None:
    code = ("import numpy, onnxruntime, mss, cv2, tkinter, psutil, PIL; "
            "print('numpy', numpy.__version__, 'onnxruntime', onnxruntime.__version__, "
            "'opencv', cv2.__version__, 'tk', tkinter.TkVersion)")
    code, text = _run_logged([str(python), "-c", code], paths, timeout=60.0)
    if code != 0:
        raise InstallerError(
            "the runtime installed but cannot import every component:\n%s"
            % _tail(text))


def boot_text() -> str:
    """The generated entry point that adds the checkout to sys.path.

    A Python embeddable ZIP uses `._pth`, which deliberately drops the current
    directory and ignores PYTHONPATH. The launcher therefore starts this file;
    it can insert its own folder before importing VANTA, wherever the checkout
    was moved.
    """
    return (
        '"""Generated by install.cmd; adds this checkout to sys.path."""\n'
        "import sys\n"
        "from pathlib import Path\n"
        "sys.dont_write_bytecode = True\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
        "_TOP = {\"setup\", \"doctor\", \"capture\", \"bench\", \"pyla\", \"--ui\", \"--version\", \"--selftest\", "
        "\"--bench\", \"--bench-aim\", \"--practice\", \"--input-bench\", "
        "\"--update\"}\n"
        "if len(sys.argv) > 1 and sys.argv[1] not in _TOP:\n"
        "    from vanta.live import main\n"
        "else:\n"
        "    from vanta.__main__ import main\n"
        "raise SystemExit(main())\n"
    )


def _write_launcher(paths: Paths, python: Path) -> None:
    boot = paths.root / "vanta_boot.py"
    try:
        boot.write_text(boot_text(), encoding="utf-8", newline="")
        text = launcher_text(paths.root, python, python.with_name("pythonw.exe"))
        paths.launcher.write_text(text, encoding="utf-8", newline="")
    except OSError as error:
        raise InstallerError(
            "could not write the launcher at %s: %s" % (paths.root, error)) from error
    print("Shortcut created: %s (double-click opens VANTA)." % paths.launcher)


def launcher_text(root: str | os.PathLike, python: str | os.PathLike,
                  pythonw: str | os.PathLike) -> str:
    root = str(Path(root))
    python = str(Path(python))
    pythonw = str(Path(pythonw))
    boot = Path(root) / "vanta_boot.py"
    return (
        "@echo off\r\n"
        "setlocal DisableDelayedExpansion\r\n"
        'cd /d "%~dp0"\r\n'
        f'if not exist "{python}" (\r\n'
        "  echo VANTA's private Python was not found.\r\n"
        "  echo Run install.cmd again.\r\n"
        '  if "%~1"=="" pause\r\n'
        "  exit /b 3\r\n"
        ")\r\n"
        f'if not exist "{boot}" (\r\n'
        "  echo vanta_boot.py was not found.\r\n"
        "  echo Run install.cmd again.\r\n"
        '  if "%~1"=="" pause\r\n'
        "  exit /b 3\r\n"
        ")\r\n"
        'if "%~1"=="" (\r\n'
        f'  start "VANTA" /b "{pythonw}" "{boot}" --ui\r\n'
        "  exit /b 0\r\n"
        ")\r\n"
        f'"{python}" "{boot}" %*\r\n'
        "exit /b %errorlevel%\r\n"
    )


def _install_json(paths: Paths, kind: str, python: Path, manifest: dict) -> None:
    data = {
        "schema": 1,
        "kind": kind,
        "python": str(python),
        "version": manifest["python"]["version"],
        "launcher": str(paths.launcher),
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    paths.install_json.parent.mkdir(parents=True, exist_ok=True)
    paths.install_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def install_embedded(paths: Paths, manifest: dict) -> int:
    python = paths.embedded_python
    if not python.exists():
        raise InstallerError(
            "private runtime %s does not exist; let install.ps1 download it." % python)
    if version_of(python) is None:
        raise InstallerError("private runtime does not respond: %s" % python)
    _pip_install(python, list(manifest.get("dependencies") or []), paths)
    _verify_runtime(python, paths)
    _write_launcher(paths, python)
    _install_json(paths, "embedded", python, manifest)
    return 0


def install_system(candidate: Candidate, paths: Paths, manifest: dict) -> int:
    _venv_python(candidate, paths)
    print("Installing VANTA and the live extra into the local environment...")
    _pip_install(paths.venv_python, ["-e", ".[live]"], paths)
    _verify_runtime(paths.venv_python, paths)
    _write_launcher(paths, paths.venv_python)
    _install_json(paths, "venv", paths.venv_python, manifest)
    return 0


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="vanta-installer",
        description="VANTA installer for Windows; it opens no windows and starts no emulators.")
    parser.add_argument("mode", nargs="?", default="install",
                        choices=("install", "dry-run", "check"),
                        help="install (default), dry-run or check")
    parser.add_argument("--dry-run", action="store_true", help="alias for dry-run")
    parser.add_argument("--check", action="store_true", help="alias for check")
    parser.add_argument("--root", default="", help="app folder")
    parser.add_argument("--embedded-python", default="",
                        help="private python.exe already extracted by install.ps1")
    parser.add_argument("--python", default="", help="explicit system interpreter")
    parser.add_argument("--python-arg", action="append", default=[],
                        help="interpreter argument (for example -3.12)")
    parser.add_argument("--python-label", default="interpreter label chosen with --python",
                        help="interpreter label for the plan")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv)
    mode = "dry-run" if args.dry_run else "check" if args.check else args.mode
    try:
        manifest = load_manifest()
        arch = detect_arch()
        root = Path(args.root).expanduser().resolve() if args.root else ROOT
        paths = resolve_paths(root, version=manifest["python"]["version"],
                              arch=arch, embedded_python=args.embedded_python or None)
        if args.python:
            candidate = _candidate_from_probe(
                args.python, tuple(args.python_arg), args.python_label, run_hidden)
            if candidate is None or not supported_version(candidate.version):
                raise InstallerError(
                    "--python must be 64-bit Python 3.11 or 3.12: %s" % args.python)
        else:
            candidate = find_supported_python()
        if mode == "dry-run":
            print_dry_run(paths, manifest, arch, candidate)
            return 0
        if mode == "check":
            print_check(paths, manifest, candidate,
                        embedded_python=Path(args.embedded_python) if args.embedded_python else None)
            return 0
        if args.embedded_python:
            code = install_embedded(paths, manifest)
        elif candidate is not None:
            code = install_system(candidate, paths, manifest)
        else:
            raise InstallerError(
                "no Python 3.11/3.12; run install.cmd, which downloads the private "
                "runtime, or install Python from python.org.")
        print("")
        print("Installation finished. Open VANTA by double-clicking %s." % paths.launcher)
        print_check(paths, manifest, candidate,
                    embedded_python=paths.embedded_python if args.embedded_python else None,
                    probe_devices=True, probe_runtime=True, read_only=False)
        return code
    except InstallerError as error:
        print("ERROR: %s" % error, file=sys.stderr)
        return 2
    except OSError as error:
        print("ERROR: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
