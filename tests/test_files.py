"""Test the list_files and job_queue actions."""

import asyncio
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest
import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.moonraker import MAX_LIST_DEPTH
from custom_components.moonraker.const import DOMAIN, METHODS
from custom_components.moonraker.files import parse_file_list

from .const import MOCK_CONFIG

DIRECTORY = METHODS.SERVER_FILES_GET_DIRECTORY.value
STATUS = METHODS.SERVER_JOB_QUEUE_STATUS.value
POST = METHODS.SERVER_JOB_QUEUE_POST_JOB.value
DELETE = METHODS.SERVER_JOB_QUEUE_DELETE_JOB.value

QUEUE_SENSOR = "sensor.mainsail_jobs_in_queue"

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
        # Listing of each folder, by its path as Moonraker takes it
        self.folders = {"gcodes": LISTING}
        self.jobs: list[dict] = []
        self.next_job = 1
        # Replaces Moonraker's answer to a queue status or change, when set
        self.status_result = None
        self.change_result = None
        self.fail: set[str] = set()
        self.calls = []
        # Seconds the queue status takes to arrive, to let calls overlap
        self.status_delay = 0.0

    async def call_method(self, method, **kwargs):
        """Answer a call."""
        self.calls.append((method, kwargs))
        if method in self.fail:
            raise ConnectionError
        if method == DIRECTORY and kwargs.get("path", "").startswith("gcodes"):
            path = kwargs["path"]
            if path not in self.folders:
                return {"error": {"code": 404, "message": f"{path} does not exist"}}
            return self.folders[path]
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


async def _list(hass, entry, **data):
    return await hass.services.async_call(
        DOMAIN,
        "list_files",
        {"device_id": _device_id(hass, entry), **data},
        blocking=True,
        return_response=True,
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
            match="^Could not read the queue on mainsail: connection to moonraker lost while waiting for a reply$",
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
            "Could not add x.gcode to the queue on mainsail: connection to moonraker lost while waiting for a reply",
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


async def test_list_files(hass, printer):
    """The top of gcodes is listed, newest first, with its subfolders."""
    entry, _ = await _setup(hass)
    printer.calls.clear()

    response = await _list(hass, entry)

    assert response == {
        "files": parse_file_list(LISTING),
        "folders": [],
    }
    assert printer.calls == [(DIRECTORY, {"path": "gcodes", "extended": True})]


async def test_files_are_not_listed_without_the_action(hass, printer):
    """Setting up the printer doesn't list its files."""
    await _setup(hass)

    assert printer.count(DIRECTORY) == 0


FOLDERS = {
    "gcodes": {
        "dirs": [{"dirname": "parts"}, {"dirname": ".thumbs"}, {"x": 1}, "junk"],
        "files": [{"filename": "top.gcode", "modified": 1000.0}],
    },
    "gcodes/parts": {
        "dirs": [{"dirname": "old"}],
        "files": [
            {"filename": "bracket.gcode", "modified": 3000.0, "size": 5},
            {"filename": ".hidden.gcode", "modified": 4000.0},
            {"filename": ""},
            {"modified": 5000.0},
            "junk",
        ],
    },
    "gcodes/parts/old": {"files": [{"filename": "v1.gcode", "modified": 2000.0}]},
}


@pytest.mark.parametrize("path", ["parts", "/parts/"])
async def test_list_files_in_a_folder(hass, printer, path):
    """A folder's files include the folder in their name."""
    entry, _ = await _setup(hass)
    printer.folders = FOLDERS

    response = await _list(hass, entry, path=path)

    assert response == {
        "files": [
            {
                "filename": "parts/bracket.gcode",
                "modified": "1970-01-01T00:50:00+00:00",
                "size": 5,
            }
        ],
        "folders": ["parts/old"],
    }


async def test_list_files_recursive(hass, printer):
    """With subfolders, every file is listed, newest first across folders."""
    entry, _ = await _setup(hass)
    printer.folders = FOLDERS

    response = await _list(hass, entry, recursive=True)

    assert [f["filename"] for f in response["files"]] == [
        "parts/bracket.gcode",
        "parts/old/v1.gcode",
        "top.gcode",
    ]
    assert response["folders"] == ["parts", "parts/old"]


@pytest.mark.parametrize(
    ("folders", "fail", "message"),
    [
        ({}, False, "gcodes/missing does not exist"),
        ({"gcodes/missing": None}, False, "unexpected answer"),
        ({"gcodes/missing": {"files": "x"}}, False, "unexpected answer"),
        ({}, True, "connection to moonraker lost while waiting for a reply"),
    ],
)
async def test_list_files_reports_failures(hass, printer, folders, fail, message):
    """A folder that can't be listed fails the action with the reason."""
    entry, _ = await _setup(hass)
    printer.folders = folders
    if fail:
        printer.fail.add(DIRECTORY)

    with (
        patch(
            "custom_components.moonraker._async_is_tcp_reachable",
            new_callable=AsyncMock,
            return_value=True,
        ),
        pytest.raises(
            HomeAssistantError,
            match=f"^Could not list the files in missing on mainsail: {message}$",
        ),
    ):
        await _list(hass, entry, path="missing")


async def test_list_files_failure_names_gcodes(hass, printer):
    """A failure at the top of gcodes names it."""
    entry, _ = await _setup(hass)
    printer.folders = {}

    with pytest.raises(
        HomeAssistantError, match="^Could not list the files in gcodes on mainsail: "
    ):
        await _list(hass, entry)


async def test_list_files_needs_one_printer(hass, printer):
    """The action lists the files of one printer."""
    await _setup(hass)

    with pytest.raises(HomeAssistantError, match="Choose one loaded Moonraker printer"):
        await hass.services.async_call(
            DOMAIN,
            "list_files",
            {"device_id": "unknown"},
            blocking=True,
            return_response=True,
        )


def test_hidden_files_in_a_folder_are_left_out():
    """Hidden and unnamed files are left out when the name includes a folder."""
    listing = {
        "files": [
            {"filename": "parts/.hidden.gcode"},
            {"filename": "parts/"},
            {"filename": "parts/ok.gcode"},
        ]
    }

    assert parse_file_list(listing) == [{"filename": "parts/ok.gcode"}]


async def test_list_files_recursive_stops_at_max_depth(hass, printer):
    """A folder that links back to itself is followed only MAX_LIST_DEPTH levels."""
    entry, _ = await _setup(hass)

    class LoopingFolders(dict):
        """Every folder holds one file and a subfolder "loop"."""

        def __contains__(self, path):
            return path.startswith("gcodes")

        def __getitem__(self, path):
            return {"dirs": [{"dirname": "loop"}], "files": [{"filename": "a.gcode"}]}

    printer.folders = LoopingFolders()
    printer.calls.clear()

    response = await _list(hass, entry, recursive=True)

    assert printer.count(DIRECTORY) == MAX_LIST_DEPTH + 1
    assert len(response["files"]) == MAX_LIST_DEPTH + 1
    deepest = "/".join(["loop"] * MAX_LIST_DEPTH)
    assert f"{deepest}/a.gcode" in [f["filename"] for f in response["files"]]
    # The folder below the cap is still reported, but not read
    assert response["folders"][-1] == f"{deepest}/loop"


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("list_files", {}),
        ("job_queue", {"action": "add", "filename": "new.gcode.3mf"}),
    ],
)
async def test_actions_need_a_printer(hass, printer, action, data):
    """Leaving out the printer gives a readable error, not a KeyError."""
    await _setup(hass)

    with pytest.raises(vol.Invalid, match="choose a Moonraker printer"):
        await hass.services.async_call(
            DOMAIN,
            action,
            data,
            blocking=True,
            return_response=action == "list_files",
        )


async def test_list_files_with_a_target(hass, printer):
    """The printer can also be given as the action's target."""
    entry, _ = await _setup(hass)

    response = await hass.services.async_call(
        DOMAIN,
        "list_files",
        {},
        target={"device_id": _device_id(hass, entry)},
        blocking=True,
        return_response=True,
    )

    assert response["files"] == parse_file_list(LISTING)
