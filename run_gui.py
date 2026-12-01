"""PyInstaller entry point. The package stays importable from the repo root."""
import sys

from vanta.gui import main

if __name__ == "__main__":
    sys.exit(main())
