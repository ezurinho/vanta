"""PyInstaller entry point. The package stays importable from the repo root."""
import sys

from brawl_wraith.gui import main

if __name__ == "__main__":
    sys.exit(main())
