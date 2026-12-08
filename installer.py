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
        raise InstallerError("no se pudo leer %s: %s" % (path, error)) from error
    if data.get("schema") != 1:
        raise InstallerError("manifest schema no soportado en %s" % path)
    python = data.get("python") or {}
    builds = python.get("builds") or {}
    if not builds:
        raise InstallerError("el manifest no declara builds de Python")
    for arch, build in builds.items():
        for kind in ("embeddable", "full"):
            archive = (build or {}).get(kind) or {}
            url = str(archive.get("url", ""))
            digest = str(archive.get("sha256", ""))
            if not url.startswith("https://") or len(digest) != 64:
                raise InstallerError("archivo %s/%s incompleto en el manifest" % (arch, kind))
    pip = data.get("pip") or {}
    if not str(pip.get("url", "")).startswith("https://") or len(str(pip.get("sha256", ""))) != 64:
        raise InstallerError("el manifest no declara un wheel de pip verificable")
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
            "arquitectura no soportada (%s). VANTA instala Python para Windows "
            "x64 o ARM64; descarga el paquete oficial adecuado desde "
            "https://www.python.org/downloads/windows/" % (machine or platform.machine()))
    return arch


def select_build(manifest: dict, arch: str) -> PythonBuild:
    builds = manifest["python"]["builds"]
    if arch not in builds:
        raise InstallerError(
            "no hay un Python oficial para %s. Se soportan amd64 y arm64." % arch)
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
        candidates.append((sys.executable, (), "este intérprete"))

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
        return ("instala Android platform-tools con: %s\n"
                "     o descarga %s y descomprime platform-tools"
                % (links.get("adb_command", "winget install --id Google.PlatformTools -e"),
                   links.get("adb_download", "")))
    if kind == "scrcpy":
        return ("instala scrcpy con: %s\n"
                "     o descarga %s (hace falta scrcpy 2.x/3.x)"
                % (links.get("scrcpy_command", "winget install --id Genymobile.scrcpy -e"),
                   links.get("scrcpy_download", "")))
    if kind == "onnxruntime":
        return ("instala el runtime con: python -m pip install onnxruntime\n"
                "     o vuelve a ejecutar install.cmd; documentación: %s"
                % links.get("onnxruntime_download", "https://onnxruntime.ai/"))
    if kind == "model":
        return ("no hay ningún .onnx en la carpeta models; el modo sin modelo usa "
                "barras + escena. Para el detector, pon un .onnx en models o define "
                "VANTA_MODEL. Ver docs/LIVESETUP.md.")
    if kind == "device":
        return (
            "conecta el emulador o el teléfono y comprueba que `adb devices` "
            "dice `device` (no `offline` ni `unauthorized`); luego ejecuta "
            "`vanta.cmd setup`.")
    if kind == "python":
        return ("descarga Python 3.12 desde %s o deja que install.cmd instale "
                "el runtime privado de VANTA." % links.get("python_download", ""))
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
        return False, "no instalado en el runtime de VANTA: no se pueden leer los pesos"
    if not probe:
        return True, "instalado en %s" % target[1]
    code, text = run([str(target[0]), "-c",
                      "import onnxruntime; print(onnxruntime.__version__)"],
                     timeout=15.0)
    if code == 0 and text.strip():
        return True, "instalado (%s)" % text.strip().splitlines()[-1]
    return False, "la carpeta existe, pero onnxruntime no carga: vuelve a instalar"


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
                            ("runtime privado %s · %s" % (embedded, ".".join(
                                str(part) for part in version))) if version
                            else "runtime privado presente, pero no responde: %s" % embedded,
                            "" if version else "borra .vanta y vuelve a ejecutar install.cmd"))
    elif system_python is not None:
        checks.append(Check("python", "ok",
                            "sistema %s (%s); se usará un .venv local"
                            % (system_python.label, system_python.version_text), ""))
    else:
        checks.append(Check("python", "missing",
                            "no hay Python 3.11/3.12; install.cmd puede instalar "
                            "un runtime privado", missing_hint("python", manifest)))

    emulators = detect_emulators(env, exists=exists)
    checks.append(Check(
        "emuladores", "ok" if emulators else "warn",
        ", ".join(emulators) if emulators else "MuMu, BlueStacks y LDPlayer no encontrados",
        "" if emulators else "instala uno y ábrelo; VANTA no inicia emuladores."))

    if adb is None:
        adb_path, adb_source = discover_adb(env, which=which, exists=exists)
    else:
        adb_path, adb_source = (adb or None), ("prueba" if adb else "")
    if not adb_path:
        checks.append(Check("adb", "missing", "no encontrado", missing_hint("adb", manifest)))
        checks.append(Check("dispositivo", "missing", "sin adb no se puede detectar",
                            "instala ADB y conecta el emulador o el teléfono."))
        checks.append(Check("teléfono", "missing", "no comprobado", missing_hint("device", manifest)))
    else:
        checks.append(Check("adb", "ok", "%s · %s" % (adb_path, adb_source)))
        if not probe_devices:
            checks.append(Check(
                "dispositivo", "unverified",
                "no comprobado: -DryRun/-Check son de solo lectura y no ejecutan adb",
                "usa `vanta.cmd setup` o el preflight de `vanta.cmd --check`."))
            checks.append(Check(
                "teléfono", "unverified",
                "no comprobado en modo de solo lectura",
                "conecta el teléfono con depuración USB y ejecuta `vanta.cmd setup`."))
        else:
            code, text = run([adb_path, "devices"], timeout=8.0)
            rows = parse_adb_devices(text) if code == 0 else []
            devices = [serial for serial, state in rows if state == "device"]
            if devices:
                checks.append(Check("dispositivo", "ok", "device · " + ", ".join(devices)))
                phone = [serial for serial in devices
                         if not serial.startswith("127.0.0.1") and not serial.startswith("emulator-")]
                checks.append(Check("teléfono", "ok" if phone else "warn",
                                    (", ".join(phone)) if phone else
                                    "no hay un teléfono USB conectado; se usará el emulador",
                                    "" if phone else "conecta el teléfono con depuración USB y "
                                    "ejecuta `vanta.cmd setup`."))
            else:
                unauthorized = [serial for serial, state in rows if state == "unauthorized"]
                offline = [serial for serial, state in rows if state == "offline"]
                detail = "adb responde, pero no hay un dispositivo listo"
                if unauthorized:
                    detail += "; unauthorized: " + ", ".join(unauthorized)
                elif offline:
                    detail += "; offline: " + ", ".join(offline)
                checks.append(Check("dispositivo", "missing", detail,
                                    missing_hint("device", manifest)))
                checks.append(Check("teléfono", "missing", "no detectado",
                                    missing_hint("device", manifest)))

    scrcpy = str(env.get("VANTA_SCRCPY", "")).strip()
    if not scrcpy or not exists(scrcpy):
        scrcpy = which("scrcpy")
    checks.append(Check("scrcpy", "ok" if scrcpy else "warn",
                        str(scrcpy) if scrcpy else "no instalado (la captura por ventana no lo necesita)",
                        "" if scrcpy else missing_hint("scrcpy", manifest)))

    onnx, onnx_detail = _find_onnxruntime(paths, embedded, run, probe=probe_runtime)
    checks.append(Check("onnxruntime", "ok" if onnx else "missing", onnx_detail,
                        "" if onnx else missing_hint("onnxruntime", manifest)))

    model_env = str(env.get("VANTA_MODEL", "")).strip()
    if model_env:
        model_ok = exists(model_env)
        checks.append(Check("modelo", "ok" if model_ok else "warn",
                            model_env if model_ok else "VANTA_MODEL no existe: " + model_env,
                            "" if model_ok else missing_hint("model", manifest)))
    else:
        model_dir = paths.root / "models"
        try:
            models = sorted(str(path) for path in model_dir.glob("*.onnx"))
        except OSError:
            models = []
        checks.append(Check("modelo", "warn" if not models else "ok",
                            models[0] if models else "ninguno en %s (barras + escena)" % model_dir,
                            "" if models else missing_hint("model", manifest)))

    critical = [check for check in checks if check.name in
                ("python", "adb", "dispositivo", "onnxruntime")]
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
            "Usar Python del sistema %s (%s); no se descarga Python."
            % (system_python.label, system_python.version_text),
            "Crear o reutilizar el entorno %s." % paths.venv,
            'Ejecutar: "%s" -m pip install -e ".[live]" en %s.'
            % (paths.venv_python, paths.root),
            "Escribir %s y el generado vanta_boot.py con el python del .venv y un "
            "acceso que abra la app." % paths.launcher,
        ])
    else:
        actions.extend([
            "Descargar el Python embeddable oficial: %s" % build.embeddable.url,
            "Verificar SHA-256 %s antes de extraer." % build.embeddable.sha256,
            "Extraerlo en %s." % paths.python_dir,
            "Descargar el ZIP completo oficial para copiar Tk (el embeddable no lo trae): %s"
            % build.full.url,
            "Verificar SHA-256 %s y copiar solo DLLs/_tkinter.pyd, DLLs/tcl86t.dll, "
            "DLLs/tk86t.dll, DLLs/zlib1.dll, Lib/tkinter y tcl." % build.full.sha256,
            "Habilitar DLLs, Lib, Lib\\site-packages e `import site` en python312._pth.",
            "Descargar pip %s y verificar SHA-256 %s antes de extraerlo."
            % (manifest["pip"]["version"], pip.sha256),
            'Ejecutar: "%s" -m pip install %s.' % (paths.embedded_python, deps),
            "Escribir %s y el generado vanta_boot.py con el python privado y un "
            "acceso que abra la app." % paths.launcher,
        ])
    if paths.root.resolve() != ROOT.resolve():
        actions.append(
            "Copiar vanta, assets, playstyles, models y pyproject.toml desde %s a %s."
            % (ROOT, paths.root))
    actions.extend([
        "Escribir el log de instalación en %s." % paths.log,
        "Escribir el estado .vanta/install.json.",
        "Ejecutar la comprobación de entorno (solo lectura) y explicar cada falta.",
    ])
    return actions


def print_dry_run(paths: Paths, manifest: dict, arch: str,
                  system_python: Candidate | None, env=None) -> None:
    print("VANTA installer · DryRun")
    print("No se descarga ni se escribe nada. Estas son las acciones preparadas:")
    print("")
    print("Arquitectura detectada: %s" % arch)
    print("Carpeta de la app: %s" % paths.root)
    print("Runtime privado: %s" % paths.python_dir)
    print("Launcher: %s" % paths.launcher)
    print("")
    for number, action in enumerate(plan_actions(manifest, arch, system_python, paths), 1):
        print("%2d. %s" % (number, action))
    print("")
    print("Comprobación de entorno (sin escribir):")
    report = environment_report(paths, manifest, system_python=system_python, env=env)
    print_report(report)


def print_check(paths: Paths, manifest: dict, system_python: Candidate | None,
                embedded_python: Path | None = None, env=None, *,
                probe_devices: bool = False,
                probe_runtime: bool = False,
                read_only: bool = True) -> None:
    print("VANTA installer · Check" if read_only else "VANTA installer · Informe final")
    if read_only:
        print("Solo lectura: no descarga, no crea carpetas y no modifica el sistema.")
    else:
        print("Informe posterior a la instalación: puede consultar ADB e importar el runtime.")
    print("Carpeta de la app: %s" % paths.root)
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
            "la carpeta %s existe pero no tiene un Python válido; renómbrala o "
            "bórrala y vuelve a ejecutar install.cmd." % paths.venv)
    if version and not supported_version(version):
        raise InstallerError(
            "el .venv usa Python %d.%d, no 3.11/3.12; renómbralo o bórralo." % version)
    if version:
        print("Reusing %s (Python %d.%d)." % (paths.venv, *version))
        return
    print("Creating local environment %s..." % paths.venv)
    code, text = _run_logged([*candidate.argv, "-m", "venv", str(paths.venv)], paths)
    if code != 0 or not paths.venv_python.exists():
        raise InstallerError("no se pudo crear el entorno virtual: %s" % _tail(text))


def _pip_install(python: Path, args: list[str], paths: Paths) -> None:
    print("Installing dependencies; this can take a few minutes...")
    command = [str(python), "-m", "pip", "install", "--disable-pip-version-check",
               "--no-input", "--no-warn-script-location", *args]
    code, text = _run_logged(command, paths, cwd=paths.root)
    if code != 0:
        raise InstallerError("pip falló (código %d):\n%s" % (code, _tail(text)))


def _tail(text: str, lines: int = 14) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _verify_runtime(python: Path, paths: Paths) -> None:
    code = ("import numpy, onnxruntime, mss, cv2, tkinter; "
            "print('numpy', numpy.__version__, 'onnxruntime', onnxruntime.__version__, "
            "'opencv', cv2.__version__, 'tk', tkinter.TkVersion)")
    code, text = _run_logged([str(python), "-c", code], paths, timeout=60.0)
    if code != 0:
        raise InstallerError(
            "el runtime quedó instalado pero no puede importar todas las piezas:\n%s"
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
            "no se pudo escribir el launcher en %s: %s" % (paths.root, error)) from error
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
            "no existe el runtime privado %s; deja que install.ps1 lo descargue." % python)
    if version_of(python) is None:
        raise InstallerError("el runtime privado no responde: %s" % python)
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
        description="Instalador de VANTA para Windows; no abre ventanas ni emuladores.")
    parser.add_argument("mode", nargs="?", default="install",
                        choices=("install", "dry-run", "check"),
                        help="install (default), dry-run or check")
    parser.add_argument("--dry-run", action="store_true", help="alias de dry-run")
    parser.add_argument("--check", action="store_true", help="alias de check")
    parser.add_argument("--root", default="", help="carpeta de la app")
    parser.add_argument("--embedded-python", default="",
                        help="python.exe privado ya extraído por install.ps1")
    parser.add_argument("--python", default="", help="intérprete de sistema explícito")
    parser.add_argument("--python-arg", action="append", default=[],
                        help="argumento del intérprete (por ejemplo -3.12)")
    parser.add_argument("--python-label", default="intérprete elegido con --python",
                        help="etiqueta del intérprete para el plan")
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
                    "--python debe ser Python 3.11 o 3.12 de 64 bits: %s" % args.python)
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
                "no hay Python 3.11/3.12; ejecuta install.cmd, que descarga el "
                "runtime privado, o instala Python desde python.org.")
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
