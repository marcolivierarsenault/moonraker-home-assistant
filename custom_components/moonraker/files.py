"""List of the print files on the printer, kept while the printer is off."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.storage import Store
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN, METHODS

if TYPE_CHECKING:
    from . import MoonrakerDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Moonraker notifies each file of an upload or a deleted folder separately.
REFRESH_COOLDOWN = 2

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
    if not isinstance(filename, str) or not filename or filename.startswith("."):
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


def _is_file_listing(listing: Any) -> bool:
    """Return True if a reply is a listing of files.

    A list of entries none of which names a file isn't one, so it doesn't
    replace the files. An empty list, or only hidden files, is.
    """
    files = listing.get("files") if isinstance(listing, dict) else None
    if not isinstance(files, list):
        return False
    return not files or any(
        isinstance(item, dict)
        and isinstance(item.get("filename"), str)
        and item["filename"]
        for item in files
    )


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.files.{entry_id}")


async def async_remove_file_list(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the saved list of a deleted entry."""
    await _store(hass, entry_id).async_remove()


class PrintFileList:
    """Files in the printer's gcodes folder, saved so they outlive the printer.

    Only the top level of the folder is listed. The list is read when the entry
    loads and whenever Moonraker reports a file change, not at every poll, and
    is saved so it can still be shown when the printer is off.
    """

    def __init__(
        self, hass: HomeAssistant, coordinator: MoonrakerDataUpdateCoordinator
    ) -> None:
        """Initialize."""
        self._hass = hass
        self._coordinator = coordinator
        self._store = _store(hass, coordinator.config_entry.entry_id)
        self.files: list[dict[str, Any]] = []
        # When the list was last read from the printer
        self.updated: datetime | None = None
        self._listeners: list[CALLBACK_TYPE] = []
        # The last attempt to read the list failed, so it may be out of date.
        self.stale = False
        # One listing at a time, so an older one can't replace a newer one.
        self._refresh_lock = asyncio.Lock()
        # Set when the entry unloads: a listing that ends later is ignored.
        self._closed = False
        self._debouncer = Debouncer(
            hass,
            _LOGGER,
            cooldown=REFRESH_COOLDOWN,
            immediate=True,
            function=self.async_refresh,
        )

    @property
    def filenames(self) -> list[str]:
        """Return the file names, newest first."""
        return [entry["filename"] for entry in self.files]

    async def async_load(self) -> None:
        """Load the list saved before Home Assistant restarted."""
        data = await self._store.async_load()
        if not isinstance(data, dict):
            return
        files = data.get("files")
        if isinstance(files, list):
            self.files = [
                entry
                for entry in files
                if isinstance(entry, dict) and isinstance(entry.get("filename"), str)
            ]
        updated = data.get("updated")
        if isinstance(updated, str):
            try:
                self.updated = datetime.fromisoformat(updated)
            except ValueError:
                self.updated = None

    async def async_refresh(self) -> bool:
        """Read the list from the printer; keep the saved one if that fails."""
        async with self._refresh_lock:
            try:
                listing = await self._coordinator.async_fetch_data(
                    METHODS.SERVER_FILES_GET_DIRECTORY,
                    {"path": "gcodes", "extended": True},
                    quiet=True,
                )
            except HomeAssistantError as err:
                _LOGGER.debug("Could not list the print files: %s", err)
                self.stale = True
                return False
            if not _is_file_listing(listing):
                _LOGGER.debug("Unexpected print file listing: %s", listing)
                self.stale = True
                return False
            if self._closed:
                return False
            self.files = parse_file_list(listing)
            self.updated = datetime.now(timezone.utc)
            self.stale = False
            self._async_notify()
            # Saved now, so a save can't follow the entry's removal.
            try:
                await self._store.async_save(self._data_to_save())
            except OSError as err:
                _LOGGER.warning("Could not save the print file list: %s", err)
            return True

    @callback
    def async_schedule_refresh(self) -> None:
        """Read the list again soon, once for a burst of file changes."""
        self._coordinator.config_entry.async_create_background_task(
            self._hass, self._debouncer.async_call(), "moonraker file list refresh"
        )

    @callback
    def async_shutdown(self) -> None:
        """Stop refreshing when the entry unloads."""
        self._closed = True
        self._debouncer.async_shutdown()
        self._listeners.clear()

    async def async_wait_idle(self) -> None:
        """Wait for a listing that is running to end."""
        async with self._refresh_lock:
            return

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> Callable[[], None]:
        """Call update_callback when the list changes."""
        self._listeners.append(update_callback)

        @callback
        def remove_listener() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return remove_listener

    @callback
    def _async_notify(self) -> None:
        for update_callback in list(self._listeners):
            update_callback()

    @callback
    def _data_to_save(self) -> dict[str, Any]:
        return {
            "files": self.files,
            "updated": self.updated.isoformat() if self.updated else None,
        }
