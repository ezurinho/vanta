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
    if any(arg in ("--version", "--selftest", "--live-run", "--apply-update")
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


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--live-run"]:
        sys.exit(_live(args[1:]))
    # The helper is a temp copy of this exe; repairing or handing off from
    # its own folder would write beside the copy, not beside the install.
    if "--apply-update" not in args:
        _mark_installed()
        _repair_update()
        if _hand_to_launcher(args):
            sys.exit(0)
    from vanta.gui import main
    sys.exit(main())
