"""Test the print file list, its entities and the start_print action."""

import re
from datetime import timedelta
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from moonraker_api.const import WEBSOCKET_STATE_CONNECTED
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.moonraker import async_unload_entry
from custom_components.moonraker.const import DOMAIN, METHODS, NOTIFY_FILELIST_CHANGED
from custom_components.moonraker.files import REFRESH_COOLDOWN, parse_file_list

from .const import MOCK_CONFIG

DIRECTORY = METHODS.SERVER_FILES_GET_DIRECTORY.value
INFO = METHODS.PRINTER_INFO.value
QUERY = METHODS.PRINTER_OBJECTS_QUERY.value
START = METHODS.PRINTER_PRINT_START.value

FILES_SENSOR = "sensor.mainsail_print_files"
FILE_SELECT = "select.mainsail_print_file"
STORAGE_KEY = f"{DOMAIN}.files.test"

LISTING = {
    "dirs": [{"dirname": ".thumbs"}],
    "files": [
        {"filename": "old.gcode", "modified": 1000.0, "size": 10},
        {
            "filename": "new.gcode.3mf",
            "modified": 2000.0,
            "size": 20,
            "estimated_time": 3600,
            "filament_total": 1234.5,
            "filament_type": "PLA;PETG",
            "filament_name": "",
            "thumbnails": [{"relative_path": ".thumbs/new.png"}],
        },
        {"filename": ".hidden.gcode", "modified": 3000.0},
    ],
}


class Printer:
    """Answer Moonraker calls and record them."""

    def __init__(self, response) -> None:
        """Init."""
        self.response = response
        self.listing = LISTING
        self.info = {**response, "state": "ready", "state_message": "Printer is ready"}
        self.print_state = "standby"
        self.start_result = "ok"
        self.fail: set[str] = set()
        self.calls = []

    async def call_method(self, method, **kwargs):
        """Answer a call."""
        self.calls.append((method, kwargs))
        if method in self.fail:
            raise ConnectionError
        if method == DIRECTORY and kwargs.get("path") == "gcodes":
            return self.listing
        if method == INFO:
            return self.info
        if method == QUERY and kwargs.get("objects") == {"print_stats": ["state"]}:
            return {"status": {"print_stats": {"state": self.print_state}}}
        if method == START:
            return self.start_result
        return self.response

    def count(self, method):
        """Return how often a method was called."""
        return sum(1 for called, _ in self.calls if called == method)


@pytest.fixture(name="printer")
def printer_fixture(get_default_api_response):
    """Connect to a printer that records the calls made."""
    printer = Printer(get_default_api_response)
    with (
        patch("custom_components.moonraker.MoonrakerApiClient.start"),
        patch(
            "moonraker_api.MoonrakerClient.call_method",
            side_effect=printer.call_method,
        ),
        patch(
            "moonraker_api.MoonrakerClient.is_connected",
            new_callable=PropertyMock,
            return_value=True,
        ),
    ):
        yield printer


async def _setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry, hass.data[DOMAIN][entry.entry_id]


def _device_id(hass, entry):
    return dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0].id


async def _start(hass, entry, filename="new.gcode.3mf"):
    await hass.services.async_call(
        DOMAIN,
        "start_print",
        {"device_id": _device_id(hass, entry), "filename": filename},
        blocking=True,
    )


def test_parse_file_list():
    """Files are kept newest first, with the useful details only."""
    assert parse_file_list(LISTING) == [
        {
            "filename": "new.gcode.3mf",
            "modified": "1970-01-01T00:33:20+00:00",
            "size": 20,
            "estimated_time": 3600,
            "filament_total": 1234.5,
            "filament_type": "PLA;PETG",
        },
        {"filename": "old.gcode", "modified": "1970-01-01T00:16:40+00:00", "size": 10},
    ]


@pytest.mark.parametrize(
    "listing",
    [None, [], {"files": None}, {"files": ["x.gcode", {"filename": ""}, {}]}],
)
def test_parse_file_list_ignores_bad_entries(listing):
    """Malformed listings give no files instead of failing."""
    assert parse_file_list(listing) == []


async def test_files_listed_at_setup(hass, printer):
    """The sensor counts the files and the select offers them."""
    await _setup(hass)

    state = hass.states.get(FILES_SENSOR)
    assert state.state == "2"
    assert [f["filename"] for f in state.attributes["files"]] == [
        "new.gcode.3mf",
        "old.gcode",
    ]
    assert state.attributes["listed_at"]
    select = hass.states.get(FILE_SELECT)
    assert select.attributes["options"] == ["new.gcode.3mf", "old.gcode"]
    assert select.state == "unknown"
    assert printer.calls.count((DIRECTORY, {"path": "gcodes", "extended": True})) == 1


@pytest.mark.parametrize("listing", [None, {"dirs": []}])
async def test_unlisted_files_are_unavailable(hass, printer, listing):
    """Without a listing yet, the file entities are unavailable."""
    printer.listing = listing
    await _setup(hass)

    assert hass.states.get(FILES_SENSOR).state == "unavailable"
    assert hass.states.get(FILE_SELECT).state == "unavailable"


async def test_file_changes_refresh_the_list(hass, printer):
    """A burst of file changes lists the files again, once after the cooldown."""
    printer.fail.add(DIRECTORY)
    _, coordinator = await _setup(hass)
    assert hass.states.get(FILES_SENSOR).state == "unavailable"

    printer.fail.clear()
    # Let the cooldown after the listing at setup end
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=REFRESH_COOLDOWN + 1)
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    for _ in range(3):
        await coordinator.moonraker.on_notification(NOTIFY_FILELIST_CHANGED, [{}])
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(FILES_SENSOR).state == "2"

    printer.listing = {"files": [{"filename": "only.gcode", "modified": 1.0}]}
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=2 * REFRESH_COOLDOWN + 2)
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(FILES_SENSOR).state == "1"
    # One listing at setup (failed), one for the first change, one for the rest
    assert printer.count(DIRECTORY) == 3


async def test_reconnect_refreshes_the_list(hass, printer):
    """Files can change while the printer is off or disconnected."""
    _, coordinator = await _setup(hass)
    printer.listing = {"files": []}

    await coordinator.moonraker.state_changed(WEBSOCKET_STATE_CONNECTED)
    # Just after setup, the refresh waits for the cooldown
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=REFRESH_COOLDOWN + 1)
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(FILES_SENSOR).state == "0"


async def test_list_kept_while_printer_is_off(hass, printer):
    """The last list stays available when the printer can't be reached."""
    _, coordinator = await _setup(hass)

    printer.fail.update({QUERY, DIRECTORY})
    await coordinator.async_refresh()
    await coordinator.files.async_refresh()
    await hass.async_block_till_done()

    assert not coordinator.last_update_success
    assert hass.states.get(FILES_SENSOR).state == "2"
    assert hass.states.get(FILE_SELECT).attributes["options"] == [
        "new.gcode.3mf",
        "old.gcode",
    ]


async def test_saved_list_used_until_the_printer_answers(hass, printer, hass_storage):
    """After a restart, the saved list is shown until the files can be listed."""
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {
            "files": [{"filename": "saved.gcode"}, "junk", {"filename": None}],
            "updated": "2026-12-08T10:00:00+00:00",
        },
    }
    printer.fail.add(DIRECTORY)
    await _setup(hass)

    state = hass.states.get(FILES_SENSOR)
    assert state.state == "1"
    assert state.attributes["listed_at"] == "2026-12-08T10:00:00+00:00"


@pytest.mark.parametrize(
    "data", [None, "junk", {"files": "junk", "updated": "not a date"}, {"updated": 1}]
)
async def test_bad_saved_list_is_ignored(hass, printer, hass_storage, data):
    """A saved list that can't be read counts as no list."""
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": data,
    }
    printer.fail.add(DIRECTORY)
    await _setup(hass)

    assert hass.states.get(FILES_SENSOR).state == "unavailable"


async def test_list_is_saved_and_removed_with_the_entry(hass, printer, hass_storage):
    """The list is saved for restarts, and deleted with the entry."""
    entry, _ = await _setup(hass)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    saved = hass_storage[STORAGE_KEY]["data"]
    assert [f["filename"] for f in saved["files"]] == ["new.gcode.3mf", "old.gcode"]
    assert saved["updated"]

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert STORAGE_KEY not in hass_storage


async def test_unload_stops_following_the_list(hass, printer):
    """Unloaded entities no longer follow the list."""
    entry, coordinator = await _setup(hass)
    assert await async_unload_entry(hass, entry)

    assert coordinator.files._listeners == []


async def test_select_remembers_a_listed_file(hass, printer):
    """A chosen file is shown while it is still on the printer."""
    _, coordinator = await _setup(hass)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": FILE_SELECT, "option": "old.gcode"},
        blocking=True,
    )
    assert hass.states.get(FILE_SELECT).state == "old.gcode"

    printer.listing = {"files": [{"filename": "new.gcode.3mf"}]}
    await coordinator.files.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(FILE_SELECT).state == "unknown"


async def test_select_restores_its_choice(hass, printer):
    """The chosen file survives a restart."""
    mock_restore_cache(hass, [State(FILE_SELECT, "old.gcode")])
    await _setup(hass)

    assert hass.states.get(FILE_SELECT).state == "old.gcode"


async def test_start_print(hass, printer):
    """A ready, idle printer starts the file."""
    entry, _ = await _setup(hass)
    printer.calls.clear()

    await _start(hass, entry)

    assert (START, {"filename": "new.gcode.3mf"}) in printer.calls


@pytest.mark.parametrize(
    ("info", "message"),
    [
        (
            {"state": "shutdown", "state_message": " MCU shutdown \n"},
            "mainsail is not ready (shutdown): MCU shutdown",
        ),
        ({"state": "startup"}, "mainsail is not ready (startup)"),
        ("junk", "mainsail is not ready (None)"),
    ],
)
async def test_start_print_needs_klipper_ready(hass, printer, info, message):
    """Klipper must be ready to print."""
    entry, _ = await _setup(hass)
    printer.info = info

    with pytest.raises(HomeAssistantError, match=f"^{re.escape(message)}$"):
        await _start(hass, entry)
    assert printer.count(START) == 0


@pytest.mark.parametrize("print_state", ["printing", "paused"])
async def test_start_print_refuses_while_printing(hass, printer, print_state):
    """A print that is running or paused isn't replaced."""
    entry, _ = await _setup(hass)
    printer.print_state = print_state

    with pytest.raises(
        HomeAssistantError, match=f"mainsail already has a {print_state} print"
    ):
        await _start(hass, entry)
    assert printer.count(START) == 0


async def test_start_print_refuses_offline_printer(hass, printer):
    """An offline printer is reported as such."""
    entry, coordinator = await _setup(hass)
    coordinator.last_update_success = False

    with pytest.raises(HomeAssistantError, match="mainsail is offline"):
        await _start(hass, entry)


async def test_start_print_reports_unreachable_printer(hass, printer):
    """The printer must answer the readiness checks."""
    entry, _ = await _setup(hass)
    printer.fail.add(INFO)

    with (
        patch(
            "custom_components.moonraker._async_is_tcp_reachable",
            new_callable=AsyncMock,
            return_value=True,
        ),
        pytest.raises(HomeAssistantError, match="Could not reach mainsail"),
    ):
        await _start(hass, entry)


@pytest.mark.parametrize(
    ("result", "message"),
    [
        (
            {"error": {"code": 400, "message": "File does not exist"}},
            "Could not start x.gcode on mainsail: File does not exist",
        ),
        (ConnectionError(), "Could not start x.gcode on mainsail: could not send"),
    ],
)
async def test_start_print_reports_moonraker_error(hass, printer, result, message):
    """Moonraker's reason for refusing the print is shown."""
    entry, _ = await _setup(hass)
    if isinstance(result, Exception):
        printer.fail.add(START)
    else:
        printer.start_result = result

    with pytest.raises(HomeAssistantError, match=message):
        await _start(hass, entry, "x.gcode")


async def test_start_print_needs_one_printer(hass, printer):
    """The action starts one print on one printer."""
    await _setup(hass)

    with pytest.raises(HomeAssistantError, match="Choose one loaded Moonraker printer"):
        await hass.services.async_call(
            DOMAIN,
            "start_print",
            {"device_id": "unknown", "filename": "a.gcode"},
            blocking=True,
        )
