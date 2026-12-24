#!/usr/bin/env python3
"""Copy the moonraker-api version from requirements.txt to manifest.json."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = ROOT / "requirements.txt"
MANIFEST = ROOT / "custom_components" / "moonraker" / "manifest.json"

PIN_RE = re.compile(r"^moonraker-api==([0-9][0-9A-Za-z.!+_-]*)\s*(?:[;#].*)?$", re.M)
MANIFEST_RE = re.compile(r'"moonraker-api==[^"]*"')


def sync() -> str:
    """Write the pinned version to manifest.json and return it."""
    pin = PIN_RE.search(REQUIREMENTS.read_text(encoding="utf-8"))
    if not pin:
        raise RuntimeError(f"No valid moonraker-api pin found in {REQUIREMENTS}")
    version = pin.group(1)
    text = MANIFEST.read_text(encoding="utf-8")
    new_text, count = MANIFEST_RE.subn(f'"moonraker-api=={version}"', text)
    if count != 1:
        raise RuntimeError(f"Expected one moonraker-api requirement in {MANIFEST}")
    if new_text != text:
        MANIFEST.write_text(new_text, encoding="utf-8")
    return version


def main() -> int:
    """Run the command line interface."""
    try:
        sys.stdout.write(f"{sync()}\n")
    except RuntimeError as err:
        sys.stderr.write(f"{err}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
