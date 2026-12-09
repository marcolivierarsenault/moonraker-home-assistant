"""Read the print files of a Moonraker folder listing."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

# File metadata to keep for each file, as Moonraker names it
_METADATA_FIELDS = (
    "estimated_time",
    "filament_total",
    "filament_weight_total",
    "filament_type",
    "filament_name",
    "slicer",
)


def _modified(value: Any) -> datetime | None:
    """Return a file's modification time, or None if it isn't a usable time."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        if not math.isfinite(value):
            return None
        return datetime.fromtimestamp(value, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _sort_key(item: dict[str, Any]) -> tuple[bool, float]:
    """Sort files newest first; those without a usable time go last."""
    modified = _modified(item.get("modified"))
    return (modified is not None, modified.timestamp() if modified else 0.0)


def _file_entry(item: dict[str, Any]) -> dict[str, Any] | None:
    """Return what is kept of a file in Moonraker's extended listing."""
    filename = item.get("filename")
    if not isinstance(filename, str):
        return None
    # A filename can include its folder: skip hidden and unnamed files in it
    basename = filename.rpartition("/")[2]
    if not basename or basename.startswith("."):
        return None
    entry: dict[str, Any] = {"filename": filename}
    if (modified := _modified(item.get("modified"))) is not None:
        entry["modified"] = modified.isoformat()
    if isinstance(item.get("size"), int):
        entry["size"] = item["size"]
    for field in _METADATA_FIELDS:
        value = item.get(field)
        if value is not None and value != "":
            entry[field] = value
    return entry


def parse_file_list(listing: Any) -> list[dict[str, Any]]:
    """Return the print files of a gcodes listing, newest first."""
    files = listing.get("files") if isinstance(listing, dict) else None
    if not isinstance(files, list):
        return []
    items = [item for item in files if isinstance(item, dict)]
    items.sort(key=_sort_key, reverse=True)
    return [entry for item in items if (entry := _file_entry(item)) is not None]
