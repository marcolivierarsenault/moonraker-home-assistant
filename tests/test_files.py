"""Test the print file list, its entities and the job_queue action."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest
import voluptuous as vol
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
QUERY = METHODS.PRINTER_OBJECTS_QUERY.value
STATUS = METHODS.SERVER_JOB_QUEUE_STATUS.value
POST = METHODS.SERVER_JOB_QUEUE_POST_JOB.value
DELETE = METHODS.SERVER_JOB_QUEUE_DELETE_JOB.value

FILES_SENSOR = "sensor.mainsail_print_files"
FILE_SELECT = "select.mainsail_print_file"
QUEUE_SENSOR = "sensor.mainsail_jobs_in_queue"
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
        self.jobs: list[dict] = []
        self.next_job = 1
        # Replaces Moonraker's answer to a queue status or change, when set
        self.status_result = None
        self.change_result = None
        self.fail: set[str] = set()
        self.calls = []
        # Seconds the queue status takes to arrive, to let calls overlap
        self.status_delay = 0.0
        # Awaited during a file listing, to hold it while a test acts
        self.listing_gate: asyncio.Event | None = None

    async def call_method(self, method, **kwargs):
        """Answer a call."""
        self.calls.append((method, kwargs))
        if method in self.fail:
            raise ConnectionError
        if method == DIRECTORY and kwargs.get("path") == "gcodes":
            if self.listing_gate is not None:
                await self.listing_gate.wait()
            return self.listing
        if method == STATUS:
            jobs = [dict(job) for job in self.jobs]
            if self.status_delay:
                await asyncio.sleep(self.status_delay)
            if self.status_result is not None:
                return self.status_result
            return {"queued_jobs": jobs, "queue_state": "paused"}
        if method in (POST, DELETE) and self.change_result is not None:
            return self.change_result
        if method == POST:
            for filename in kwargs["filenames"]:
                self.jobs.append(
                    {"filename": filename, "job_id": f"{self.next_job:04}"}
                )
                self.next_job += 1
            return {"queued_jobs": self.jobs, "queue_state": "paused"}
        if method == DELETE:
            known = {job["job_id"] for job in self.jobs}
            if not set(kwargs["job_ids"]) <= known:
                return {"error": {"code": 400, "message": "Invalid job id"}}
            self.jobs = [j for j in self.jobs if j["job_id"] not in kwargs["job_ids"]]
            return {"queued_jobs": self.jobs, "queue_state": "paused"}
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


async def _queue(hass, entry, action, filename="new.gcode.3mf"):
    await hass.services.async_call(
        DOMAIN,
        "job_queue",
        {"device_id": _device_id(hass, entry), "action": action, "filename": filename},
        blocking=True,
    )
    await hass.async_block_till_done()


def _queued(hass):
    return hass.states.get(QUEUE_SENSOR).attributes["jobs"]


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


@pytest.mark.parametrize(
    "listing",
    [
        None,
        {"dirs": []},
        {"files": None},
        {"error": {"code": 404, "message": "Not found"}},
        {"files": [{}, {"filename": ""}, "x.gcode"]},
    ],
)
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


async def test_queue_add(hass, printer):
    """A file is added to the end of the queue, and the queue sensor follows."""
    entry, _ = await _setup(hass)
    await _queue(hass, entry, "add", "old.gcode")
    printer.calls.clear()

    await _queue(hass, entry, "add")

    assert (POST, {"filenames": ["new.gcode.3mf"], "reset": False}) in printer.calls
    assert hass.states.get(QUEUE_SENSOR).state == "2"
    assert _queued(hass) == ["old.gcode", "new.gcode.3mf"]


async def test_queue_remove_takes_the_first_job(hass, printer):
    """Removing a file queued twice leaves its later job."""
    entry, _ = await _setup(hass)
    for filename in ("a.gcode", "b.gcode", "a.gcode"):
        await _queue(hass, entry, "add", filename)

    await _queue(hass, entry, "remove", "a.gcode")

    assert (DELETE, {"job_ids": ["0001"]}) in printer.calls
    assert _queued(hass) == ["b.gcode", "a.gcode"]


@pytest.mark.parametrize(
    "status",
    [
        None,
        {"queued_jobs": "a.gcode"},
        {"queued_jobs": ["a.gcode", {"filename": "b.gcode", "job_id": "1"}]},
    ],
)
async def test_queue_remove_needs_a_queued_job(hass, printer, status):
    """Removing a file that has no usable queued job fails, and sends nothing."""
    entry, _ = await _setup(hass)
    printer.status_result = status

    with pytest.raises(
        HomeAssistantError, match="^a.gcode is not in the queue on mainsail$"
    ):
        await _queue(hass, entry, "remove", "a.gcode")
    assert printer.count(DELETE) == 0


@pytest.mark.parametrize(
    "first", [{"filename": "a.gcode"}, {"filename": "a.gcode", "job_id": ""}]
)
async def test_queue_remove_never_takes_a_later_job(hass, printer, first):
    """A first job without an id fails the remove instead of removing a later one."""
    entry, _ = await _setup(hass)
    printer.status_result = {
        "queued_jobs": [first, {"filename": "a.gcode", "job_id": "0002"}]
    }

    with pytest.raises(
        HomeAssistantError,
        match="^The queued job for a.gcode on mainsail has no job id$",
    ):
        await _queue(hass, entry, "remove", "a.gcode")
    assert printer.count(DELETE) == 0


async def test_queue_remove_reports_moonraker_error(hass, printer):
    """Moonraker's reason for not answering the queue status is shown."""
    entry, _ = await _setup(hass)
    printer.status_result = {"error": {"code": 404, "message": "Method not found"}}

    with pytest.raises(
        HomeAssistantError,
        match="^Could not read the queue on mainsail: Method not found$",
    ):
        await _queue(hass, entry, "remove", "a.gcode")
    assert printer.count(DELETE) == 0


async def test_simultaneous_removes_remove_two_jobs(hass, printer):
    """Two removes at once each remove a job, not the same one twice."""
    entry, _ = await _setup(hass)
    await _queue(hass, entry, "add", "a.gcode")
    await _queue(hass, entry, "add", "a.gcode")
    # Without the lock, both removes would read the queue before either changes it
    printer.status_delay = 0.05

    await asyncio.gather(
        _queue(hass, entry, "remove", "a.gcode"),
        _queue(hass, entry, "remove", "a.gcode"),
    )

    assert printer.jobs == []


async def test_queue_remove_reports_failed_status(hass, printer):
    """A queue status that fails says the queue couldn't be read."""
    entry, _ = await _setup(hass)
    printer.fail.add(STATUS)

    with (
        patch(
            "custom_components.moonraker._async_is_tcp_reachable",
            new_callable=AsyncMock,
            return_value=True,
        ),
        pytest.raises(
            HomeAssistantError,
            match="^Could not read the queue on mainsail: no answer$",
        ),
    ):
        await _queue(hass, entry, "remove", "a.gcode")


@pytest.mark.parametrize(
    ("action", "result", "message"),
    [
        (
            "add",
            {"error": {"code": 400, "message": "File does not exist"}},
            "Could not add x.gcode to the queue on mainsail: File does not exist",
        ),
        (
            "add",
            ConnectionError(),
            "Could not add x.gcode to the queue on mainsail: could not send",
        ),
        (
            "remove",
            {"error": {"code": 400, "message": "Invalid job id"}},
            "Could not remove x.gcode from the queue on mainsail: Invalid job id",
        ),
    ],
)
async def test_queue_reports_moonraker_error(hass, printer, action, result, message):
    """Moonraker's reason for refusing a queue change is shown."""
    entry, _ = await _setup(hass)
    printer.jobs = [{"filename": "x.gcode", "job_id": "0009"}]
    if isinstance(result, Exception):
        printer.fail.add(POST)
    else:
        printer.change_result = result

    with pytest.raises(HomeAssistantError, match=message):
        await _queue(hass, entry, action, "x.gcode")


async def test_queue_needs_one_printer(hass, printer):
    """The action changes the queue of one printer."""
    await _setup(hass)

    with pytest.raises(HomeAssistantError, match="Choose one loaded Moonraker printer"):
        await hass.services.async_call(
            DOMAIN,
            "job_queue",
            {"device_id": "unknown", "action": "add", "filename": "a.gcode"},
            blocking=True,
        )


async def test_queue_needs_a_known_action(hass, printer):
    """Only add and remove are accepted."""
    entry, _ = await _setup(hass)

    with pytest.raises(vol.Invalid):
        await _queue(hass, entry, "start", "a.gcode")
    assert printer.count(POST) == printer.count(DELETE) == 0


async def test_queue_sensor_skips_unusable_jobs(hass, printer):
    """Queued jobs without a filename aren't listed."""
    _, coordinator = await _setup(hass)
    printer.status_result = {
        "queued_jobs": ["x", {"filename": 5}, {"filename": "a.gcode"}],
        "queue_state": "ready",
    }

    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert _queued(hass) == ["a.gcode"]


def test_parse_file_list_with_unusable_times():
    """Files with unusable times are kept, last, without a date."""
    listing = {
        "files": [
            {"filename": "text.gcode", "modified": "yesterday"},
            {"filename": "huge.gcode", "modified": 1e300},
            {"filename": "nan.gcode", "modified": float("nan")},
            {"filename": "flag.gcode", "modified": True},
            {"filename": "ok.gcode", "modified": 1000},
        ]
    }

    files = parse_file_list(listing)

    assert files[0] == {"filename": "ok.gcode", "modified": "1970-01-01T00:16:40+00:00"}
    assert [f["filename"] for f in files[1:]] == [
        "text.gcode",
        "huge.gcode",
        "nan.gcode",
        "flag.gcode",
    ]
    assert all("modified" not in f for f in files[1:])


async def test_malformed_listing_keeps_the_list(hass, printer):
    """A listing that isn't a file list doesn't replace the files."""
    _, coordinator = await _setup(hass)

    printer.listing = {"files": "junk"}
    assert not await coordinator.files.async_refresh()

    assert hass.states.get(FILES_SENSOR).state == "2"
    assert coordinator.files.stale


async def test_failed_listing_is_retried_after_a_poll(hass, printer):
    """A listing that failed is tried again once a poll succeeds."""
    printer.fail.add(DIRECTORY)
    _, coordinator = await _setup(hass)
    assert hass.states.get(FILES_SENSOR).state == "unavailable"

    printer.fail.clear()
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=REFRESH_COOLDOWN + 1)
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(FILES_SENSOR).state == "2"
    assert not coordinator.files.stale


def test_only_hidden_files_is_an_empty_list():
    """A folder with only hidden files has no print files."""
    assert parse_file_list({"files": [{"filename": ".hidden"}]}) == []


async def test_filename_kept_as_given(hass, printer):
    """Spaces around a filename are part of it."""
    entry, _ = await _setup(hass)

    await _queue(hass, entry, "add", " spaced.gcode ")

    assert (POST, {"filenames": [" spaced.gcode "], "reset": False}) in printer.calls


async def test_blank_filename_is_refused(hass, printer):
    """A blank filename fails before anything is sent."""
    entry, _ = await _setup(hass)

    with pytest.raises(vol.Invalid):
        await _queue(hass, entry, "add", "   ")
    assert printer.count(POST) == 0


def test_parse_file_list_dates_and_sorting():
    """Huge times aren't dates, and undated files follow every dated one."""
    listing = {
        "files": [
            {"filename": "undated.gcode"},
            {"filename": "epoch.gcode", "modified": 0},
            {"filename": "old.gcode", "modified": -1000},
            {"filename": "huge.gcode", "modified": 10**400},
        ]
    }

    assert [f["filename"] for f in parse_file_list(listing)] == [
        "epoch.gcode",
        "old.gcode",
        "undated.gcode",
        "huge.gcode",
    ]


async def test_listing_after_unload_is_ignored(hass, printer, hass_storage):
    """A listing that ends after the entry unloads changes and saves nothing."""
    entry, coordinator = await _setup(hass)
    files = coordinator.files
    hass_storage.pop(STORAGE_KEY, None)
    printer.listing = {"files": []}
    printer.listing_gate = asyncio.Event()

    refresh = hass.async_create_task(files.async_refresh())
    await asyncio.sleep(0)
    unload = hass.async_create_task(async_unload_entry(hass, entry))
    for _ in range(100):
        if files._closed:
            break
        await asyncio.sleep(0.01)
    # The unload has stopped the list and waits for the running listing
    assert files._closed
    await asyncio.sleep(0.05)
    assert not unload.done()
    printer.listing_gate.set()

    assert not await refresh
    assert await unload
    assert len(files.files) == 2
    assert STORAGE_KEY not in hass_storage


async def test_failed_save_still_updates_the_entities(hass, printer):
    """The entities show the new list even if it can't be saved."""
    _, coordinator = await _setup(hass)
    printer.listing = {"files": [{"filename": "only.gcode"}]}

    with patch(
        "homeassistant.helpers.storage.Store.async_save", side_effect=OSError("full")
    ):
        assert await coordinator.files.async_refresh()

    assert hass.states.get(FILES_SENSOR).state == "1"


async def test_listener_can_be_removed(hass, printer):
    """A removed listener isn't called again."""
    _, coordinator = await _setup(hass)
    calls = []
    remove = coordinator.files.async_add_listener(lambda: calls.append(1))

    remove()
    remove()
    await coordinator.files.async_refresh()

    assert calls == []
