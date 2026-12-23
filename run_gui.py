"""PyInstaller entry point. The package stays importable from the repo root."""
import os
import subprocess
import sys


def _mark_installed():
    """Record the running version before any swap can read it.

    This is the launcher's forward-only baseline. It runs before a handoff,
    so even a window that never opens cannot make an old download win.
    """
    if not getattr(sys, "frozen", False):
        return
    try:
        from vanta import __version__
        from vanta.core.updates import mark_installed
        mark_installed(__version__)
    except Exception:
        pass


def _repair_update():
    """Finish a half-applied install before Tk or any app code is imported.

    This covers a direct start when the stable launcher is missing. The
    launcher does the same check first; a healthy install is not written.
    """
    if not getattr(sys, "frozen", False):
        return
    try:
        from vanta.core.updates import repair_install
        repair_install()
    except Exception:
        # A repair failure must not stop the app from starting; the leftover
        # files are harmless and the next start tries again.
        pass


def _hand_to_launcher(argv) -> bool:
    """Let the stable launcher own this run when it is installed.

    A shortcut that still points at VANTA.exe then uses the launcher too. The
    launcher starts this exe again with VANTA_LAUNCHED set, so the handoff
    happens once. Commands that must print or run in this process are left
    alone: the release checks use `--version` and `--selftest`.
    """
    if not getattr(sys, "frozen", False):
        return False
    if os.environ.get("VANTA_LAUNCHED") == "1":
        return False
    if any(arg in ("--version", "--selftest", "--live-run", "--overlay-run",
                   "--cupwatch-run", "--apply-update")
           for arg in argv):
        return False
    try:
        from vanta.core.input import hidden_kwargs
        from vanta.core.launcher import launcher_exe
        from vanta.core.updates import exe_looks_valid
        launcher = launcher_exe()
        if not exe_looks_valid(launcher):
            return False
        subprocess.Popen([launcher] + list(argv), cwd=os.path.dirname(launcher),
                         close_fds=True, **hidden_kwargs())
    except (ImportError, OSError):
        return False
    return True


def _live(argv):
    """Run the live engine in this process, with its log where the window reads."""
    log = os.environ.get("VANTA_LIVE_LOG", "")
    if log:
        try:
            handle = open(log, "a", encoding="utf-8", buffering=1)
        except OSError:
            handle = None
        if handle is not None:
            sys.stdout = handle
            sys.stderr = handle
    from vanta.core.live import main as live_main
    return live_main(argv)


def _overlay(argv):
    """Run the overlay card in this process, beside a live farm."""
    from vanta.core.overlay import main as overlay_main
    return overlay_main(argv)


def _cupwatch(argv):
    """Run the cup watch helper in this process, after a live deadline."""
    from vanta.core.cupwatch import main as cupwatch_main
    return cupwatch_main(argv)


def _open_failed(exc):
    """Show the reason when the window cannot start.

    A windowed PyInstaller build has no console, so an import or startup
    error used to leave nothing on screen. The traceback goes to a log and a
    native message box says where it is. This runs before Tk, so it still
    works when the UI import is the part that failed.
    """
    import traceback
    text = traceback.format_exc()
    try:
        from vanta.core.resources import app_data_dir
        folder = app_data_dir()
    except Exception:
        import tempfile
        folder = tempfile.gettempdir()
    path = os.path.join(folder, "startup-error.log")
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        path = ""
    last = text.strip().splitlines()[-1] if text.strip() else repr(exc)
    message = ("VANTA could not open.\n\n%s\n\nLog: %s" %
               (last, path or "not written"))
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "VANTA", 0x10)
    else:
        print(message, file=sys.stderr)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--live-run"]:
        sys.exit(_live(args[1:]))
    if args[:1] == ["--overlay-run"]:
        sys.exit(_overlay(args[1:]))
    if args[:1] == ["--cupwatch-run"]:
        sys.exit(_cupwatch(args[1:]))
    # The helper is a temp copy of this exe; repairing or handing off from
    # its own folder would write beside the copy, not beside the install.
    if "--apply-update" not in args:
        _mark_installed()
        _repair_update()
        if _hand_to_launcher(args):
            sys.exit(0)
    try:
        from vanta.gui import main
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        _open_failed(exc)
        sys.exit(1)
