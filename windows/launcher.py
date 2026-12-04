"""PyInstaller entry point (an entry script cannot use relative imports)."""
import sys

from monitor_t2.win.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
