"""Inngang for PyInstaller-bygget program."""
import sys

from xlent_scanner_light.app import main

if __name__ == "__main__":
    sys.exit(main())
