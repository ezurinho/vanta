"""PyInstaller entry point. The package stays importable from the repo root."""
import os
import sys


def _cleanup_update():
    """Restore or drop swap files before Tk or any app code is imported."""
    if not getattr(sys, "frozen", False):
        return
    try:
        from vanta.core.updates import cleanup_swap
        cleanup_swap()
    except Exception:
        # A cleanup failure must not stop the app from starting; the swap
        # files are harmless and the next start tries again.
        pass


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
    _cleanup_update()
    from vanta.gui import main
    sys.exit(main())
