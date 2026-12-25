"""Moonraker integration for Home Assistant."""

import asyncio
import logging
from contextlib import suppress
from functools import partial
import os.path
import uuid
from datetime import timedelta
from typing import Any

import aiohappyeyeballs
import voluptuous as vol
from aiohttp import ClientConnectionError

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MoonrakerApiClient
from .const import (
    CONF_API_KEY,
    CONF_PORT,
    CONF_PRINTER_NAME,
    CONF_OPTION_POLLING_RATE,
    CONF_OPTION_QUIET_UNREACHABLE,
    CONF_TLS,
    CONF_URL,
    DEFAULT_POLLING_RATE,
    DEFAULT_PORT,
    DEVICE_TYPE,
    DOMAIN,
    HOSTNAME,
    METHODS,
    MIN_POLLING_RATE,
    NOTIFY_FILELIST_CHANGED,
    NOTIFY_KLIPPY_DISCONNECTED,
    NOTIFY_KLIPPY_READY,
    NOTIFY_KLIPPY_SHUTDOWN,
    NOTIFY_STATUS_UPDATE,
    OBJ,
    PLATFORMS,
    PRINTING_POLLING_RATE,
    PUSH_UPDATE_INTERVAL,
    TIMEOUT,
    PRINTSTATES,
    U1_FILAMENT_ATTRIBUTES,
    U1_PRINT_TASK_CONFIG,
)
from .files import parse_file_list
from .sensor import SENSORS

# How long send_gcode with wait: false waits for the printer to reject a script
GCODE_REJECT_WINDOW = 5

# Only checks wait: Home Assistant adds the action's target fields to the data
SEND_GCODE_SCHEMA = vol.Schema(
    {vol.Optional("wait", default=True): cv.boolean}, extra=vol.ALLOW_EXTRA
)


def _nonblank(value: str) -> str:
    """Reject a blank value without changing it: a filename can end in spaces."""
    if not value.strip():
        raise vol.Invalid("must not be blank")
    return value


# The printer comes in device_id, a field in services.yaml. Calls can also
# give it as target: {device_id: ...}, which Home Assistant merges into the data.
_PRINTER_FIELD = {
    vol.Required("device_id", msg="choose a Moonraker printer"): vol.Any(
        cv.string, [cv.string]
    )
}

JOB_QUEUE_SCHEMA = vol.Schema(
    {
        **_PRINTER_FIELD,
        vol.Required("action"): vol.In(["add", "remove"]),
        vol.Required("filename"): vol.All(cv.string, _nonblank),
    },
    extra=vol.ALLOW_EXTRA,
)

LIST_FILES_SCHEMA = vol.Schema(
    {
        **_PRINTER_FIELD,
        vol.Optional("path", default=""): cv.string,
        vol.Optional("recursive", default=False): cv.boolean,
    },
    extra=vol.ALLOW_EXTRA,
)

_LOGGER = logging.getLogger(__name__)

_LOGGER.debug("loading moonraker init")

_GCODE_ROOT = "gcodes"

# How many folder levels below the chosen folder a recursive listing reads.
# Moonraker doesn't say which folders are symlinks, so this stops a link that
# points back up from making the walk go on forever.
MAX_LIST_DEPTH = 10


def _quiet_unreachable_logs(entry: ConfigEntry) -> bool:
    """Return whether unreachable Moonraker connection logs should be debug-only."""
    return entry.options.get(CONF_OPTION_QUIET_UNREACHABLE, False)


def _entry_polling_interval(entry: ConfigEntry) -> timedelta:
    """Return the polling interval configured for an entry."""
    try:
        polling_rate = int(
            entry.options.get(CONF_OPTION_POLLING_RATE, DEFAULT_POLLING_RATE)
        )
    except (TypeError, ValueError):
        polling_rate = DEFAULT_POLLING_RATE
    if polling_rate < MIN_POLLING_RATE:
        polling_rate = DEFAULT_POLLING_RATE
    return timedelta(seconds=polling_rate)


def _log_unreachable(entry: ConfigEntry, message: str, *args: Any) -> None:
    """Log unreachable-device messages at the configured verbosity."""
    if _quiet_unreachable_logs(entry):
        _LOGGER.debug(message, *args)
    else:
        _LOGGER.warning(message, *args)


class _QuietUnreachableUpdateFailed(UpdateFailed):
    """Refresh failure caused by an unreachable printer in quiet mode.

    Only refreshes aborted by this exception skip the coordinator failure
    log; any other failure keeps its error level.
    """


def _normalize_moonraker_port(port: int | str | None) -> int:
    """Return the effective Moonraker port used at runtime."""
    if port is None or port == "":
        return DEFAULT_PORT
    return int(port)


def _entry_port(entry: ConfigEntry) -> int:
    """Return the effective Moonraker port for a config entry."""
    return _normalize_moonraker_port(entry.data.get(CONF_PORT, DEFAULT_PORT))


async def _async_is_tcp_reachable(
    hass: HomeAssistant, host: str, port: int | str | None
) -> bool:
    """Return whether a TCP connection to the Moonraker endpoint can be opened."""
    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(TIMEOUT):
            normalized_port = _normalize_moonraker_port(port)
            if host.rstrip(".").lower().endswith(".local"):
                # Use the WebSocket client's mDNS resolver when available.
                connector = async_get_clientsession(hass, verify_ssl=False).connector
                if resolve := getattr(connector, "async_resolve_host", None):
                    addr_infos = [
                        addr_info
                        for result in await resolve(host)
                        for addr_info in aiohappyeyeballs.addr_to_addr_infos(
                            (result["host"], normalized_port)
                        )
                    ]
                    # Race addresses like aiohttp rather than letting a silent
                    # address consume the entire connection timeout.
                    sock = await aiohappyeyeballs.start_connection(
                        addr_infos, happy_eyeballs_delay=0.25
                    )
                    sock.close()
                    return True

            _reader, writer = await asyncio.open_connection(host, normalized_port)
        return True
    except (asyncio.TimeoutError, OSError, TypeError, ValueError):
        return False
    finally:
        if writer is not None:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()


async def async_setup(_hass: HomeAssistant, _config: ConfigType):
    """Set up this integration using YAML is not supported."""
    return True


def _normalize_gcode_path(filename: str | None) -> tuple[str, str | None]:
    """Return normalized filename and detected root for gcode metadata calls."""
    if not filename:
        return "", None

    normalized = filename.replace("\\", "/").strip()
    if not normalized:
        return "", None

    normalized = normalized.lstrip("/")
    lowered = normalized.casefold()

    root = None
    root_prefix = f"{_GCODE_ROOT}/"
    if lowered.startswith(root_prefix):
        root = _GCODE_ROOT
        normalized = normalized[len(root_prefix) :]
    else:
        marker = f"/{_GCODE_ROOT}/"
        idx = lowered.find(marker)
        if idx != -1:
            root = _GCODE_ROOT
            normalized = normalized[idx + len(marker) :]

    normalized = normalized.lstrip("/")
    if any(part in ("", ".", "..") for part in normalized.split("/")):
        return "", root

    return normalized, root


def _strip_gcode_root(path: str | None, root: str | None) -> str:
    """Strip a known root prefix from a path for URL usage."""
    if not path:
        return ""

    normalized = path.replace("\\", "/").strip()
    if not normalized:
        return ""

    normalized = normalized.lstrip("/")
    if not root:
        root_prefix = f"{_GCODE_ROOT}/"
        lowered = normalized.casefold()
        if lowered.startswith(root_prefix):
            return normalized[len(root_prefix) :]
        return normalized

    lowered = normalized.casefold()
    root_prefix = f"{root}/"
    if lowered.startswith(root_prefix):
        return normalized[len(root_prefix) :]

    marker = f"/{root}/"
    idx = lowered.find(marker)
    if idx != -1:
        return normalized[idx + len(marker) :]

    return normalized


def _build_thumbnail_path(
    gcode_dir: str, thumbnail_path: str | None, root: str | None
) -> str | None:
    """Build a thumbnail path relative to the gcodes root."""
    normalized = _strip_gcode_root(thumbnail_path, root)
    if not normalized:
        return None

    if normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized:
        return None

    if not gcode_dir:
        return normalized

    gcode_dir = gcode_dir.replace("\\", "/").strip("/")
    if not gcode_dir:
        return normalized

    if normalized.startswith(f"{gcode_dir}/"):
        return normalized

    return os.path.join(gcode_dir, normalized)


def get_user_name(hass: HomeAssistant, entry: ConfigEntry):
    """Get username."""
    device_registry = dr.async_get(hass)
    device_entries = dr.async_entries_for_config_entry(device_registry, entry.entry_id)

    if len(device_entries) < 1:
        return None

    return device_entries[0].name_by_user


def _moonraker_error_message(result: Any) -> str | None:
    """Return the error message in a Moonraker call result, if any.

    moonraker-api returns errors as the call's result ({"error": {...}}) instead
    of raising them. Only that object form is an error: a power device named
    "error" legitimately answers {"error": "on"}.
    """
    error = result.get("error") if isinstance(result, dict) else None
    if not isinstance(error, dict):
        return None
    return str(error.get("message") or "unknown error")


# Errors of a request whose websocket closed while it was sent
_CONNECTION_LOST_ERRORS = (ClientConnectionError, ConnectionError)


def _is_connection_lost(err: BaseException) -> bool:
    """Return True for a connection error that is not a slow answer."""
    return isinstance(err, _CONNECTION_LOST_ERRORS) and not isinstance(
        err, TimeoutError
    )


class _CommandTimedOut(UpdateFailed):
    """Moonraker didn't answer in time, which doesn't mean the command failed."""


def _log_background_gcode_result(name: str, task: asyncio.Task) -> None:
    """Log how a G-code script that was left running in the background ended."""
    if task.cancelled():
        return
    err = task.exception()
    if isinstance(err, _CommandTimedOut):
        _LOGGER.debug("Stopped waiting for G-code on %s: %s", name, err)
    elif err is not None:
        _LOGGER.error(
            "G-code failed on %s: %s", name, str(err) or "the connection was lost"
        )


async def _async_send_gcode(
    hass: HomeAssistant, coordinator, script: str, name: str, wait: bool
) -> None:
    """Send a script, without waiting for it to finish if wait is off.

    With wait off, return if the printer hasn't rejected the script after a
    while, and leave it running in the background.
    """
    send = coordinator.async_send_data(METHODS.PRINTER_GCODE_SCRIPT, {"script": script})
    if wait:
        await send
        return
    task = coordinator.config_entry.async_create_background_task(
        hass, send, f"moonraker send_gcode {name}"
    )
    done: set[asyncio.Task] = set()
    try:
        done, _ = await asyncio.wait({task}, timeout=GCODE_REJECT_WINDOW)
    finally:
        # Also when the action is cancelled, as the script carries on regardless
        if not done:
            task.add_done_callback(partial(_log_background_gcode_result, name))
    if done:
        task.result()


async def _async_change_queue(coordinator, name: str, action: str, filename: str):
    """Add a file to the printer's job queue, or remove it.

    Changes on one printer run one at a time, so two removes of the same file
    remove two jobs instead of the same one twice.
    """
    async with coordinator.queue_lock:
        if action == "add":
            await _async_queue_call(
                coordinator,
                METHODS.SERVER_JOB_QUEUE_POST_JOB,
                {"filenames": [filename], "reset": False},
                f"Could not add {filename} to the queue on {name}",
            )
        else:
            job_id = await _async_queued_job_id(coordinator, name, filename)
            await _async_queue_call(
                coordinator,
                METHODS.SERVER_JOB_QUEUE_DELETE_JOB,
                {"job_ids": [job_id]},
                f"Could not remove {filename} from the queue on {name}",
            )
    await coordinator.async_refresh()


async def _async_queue_call(
    coordinator, method: METHODS, params: dict, failure: str
) -> None:
    """Send a queue change, saying what failed if Moonraker refuses it."""
    try:
        await coordinator.async_send_data(method, params)
    except HomeAssistantError as err:
        raise HomeAssistantError(
            f"{failure}: {str(err) or 'could not send the command'}"
        ) from err


async def _async_queued_job_id(coordinator, name: str, filename: str) -> str:
    """Return the id of the first queued job for a file."""
    try:
        queue = await coordinator.async_fetch_data(
            METHODS.SERVER_JOB_QUEUE_STATUS, quiet=True
        )
    except UpdateFailed as err:
        raise HomeAssistantError(
            f"Could not read the queue on {name}: {str(err) or 'no answer'}"
        ) from err
    if message := _moonraker_error_message(queue):
        raise HomeAssistantError(f"Could not read the queue on {name}: {message}")
    jobs = queue.get("queued_jobs") if isinstance(queue, dict) else None
    for job in jobs if isinstance(jobs, list) else ():
        if isinstance(job, dict) and job.get("filename") == filename:
            job_id = job.get("job_id")
            # Never fall back to a later job for the same file
            if not isinstance(job_id, str) or not job_id:
                raise HomeAssistantError(
                    f"The queued job for {filename} on {name} has no job id"
                )
            return job_id
    raise HomeAssistantError(f"{filename} is not in the queue on {name}")


async def _async_list_files(
    coordinator, name: str, path: str, recursive: bool
) -> dict[str, Any]:
    """Return the print files in a folder of gcodes, newest first.

    With recursive on, the files of its subfolders too, down to
    MAX_LIST_DEPTH levels. Filenames include their folder, as the job_queue
    action takes them.
    """
    found: list[Any] = []
    folders: list[str] = []
    pending = [(path.strip("/"), 0)]
    while pending:
        folder, depth = pending.pop(0)
        listing = await _async_list_folder(coordinator, name, folder)
        prefix = f"{folder}/" if folder else ""
        # parse_file_list decides which files to keep; only add the folder here
        found.extend(
            {**item, "filename": prefix + item["filename"]}
            if isinstance(item, dict) and isinstance(item.get("filename"), str)
            else item
            for item in listing["files"]
        )
        dirs = listing.get("dirs")
        for item in dirs if isinstance(dirs, list) else ():
            dirname = item.get("dirname") if isinstance(item, dict) else None
            if isinstance(dirname, str) and dirname and not dirname.startswith("."):
                folders.append(prefix + dirname)
                if recursive and depth < MAX_LIST_DEPTH:
                    pending.append((prefix + dirname, depth + 1))
                elif recursive:
                    _LOGGER.debug(
                        "Not listing %s on %s: more than %s folders deep",
                        prefix + dirname,
                        name,
                        MAX_LIST_DEPTH,
                    )
    return {"files": parse_file_list({"files": found}), "folders": folders}


async def _async_list_folder(coordinator, name: str, folder: str) -> dict[str, Any]:
    """Return Moonraker's listing of one folder of gcodes, with file details."""
    failure = f"Could not list the files in {folder or 'gcodes'} on {name}"
    try:
        listing = await coordinator.async_fetch_data(
            METHODS.SERVER_FILES_GET_DIRECTORY,
            {"path": f"gcodes/{folder}" if folder else "gcodes", "extended": True},
            quiet=True,
        )
    except UpdateFailed as err:
        raise HomeAssistantError(f"{failure}: {str(err) or 'no answer'}") from err
    if message := _moonraker_error_message(listing):
        raise HomeAssistantError(f"{failure}: {message}")
    if not isinstance(listing, dict) or not isinstance(listing.get("files"), list):
        raise HomeAssistantError(f"{failure}: unexpected answer")
    return listing


async def _async_send_gcode_to_printers(
    hass: HomeAssistant, targets: list[tuple[Any, str]], script: str, wait: bool
) -> list[str]:
    """Send a script to each (coordinator, name) and return the failures."""

    async def _send(coordinator, name: str) -> str | None:
        try:
            await _async_send_gcode(hass, coordinator, script, name, wait)
        except HomeAssistantError as err:
            # Keep going so one failing printer doesn't stop the others
            return f"{name}: {str(err) or 'could not send the command'}"
        return None

    if wait:
        results = [await _send(*target) for target in targets]
    else:
        # Don't make one printer's reject window delay the next printer
        results = await asyncio.gather(*(_send(*target) for target in targets))
    return [failure for failure in results if failure]


def _resolve_printers(
    hass: HomeAssistant, raw_device_ids: Any
) -> list[tuple[Any, str]]:
    """Return (coordinator, name) for each loaded printer of the given devices."""
    dev_reg = dr.async_get(hass)
    if isinstance(raw_device_ids, str):
        device_ids = [raw_device_ids]
    else:
        device_ids = list(raw_device_ids)

    processed_entries: set[str] = set()
    targets: list[tuple[Any, str]] = []

    domain_entries = hass.data.get(DOMAIN, {})

    for device_id in device_ids:
        device = dev_reg.async_get(device_id)
        entry_ids: set[str] = set()

        if device is None:
            if device_id in domain_entries:
                entry_ids.add(device_id)
            else:
                _LOGGER.warning("Unknown Moonraker device_id %s", device_id)
                continue
        else:
            if hasattr(device, "config_entry_id"):
                if device.config_entry_id:
                    entry_ids.add(device.config_entry_id)
            else:
                # HA before 2026.8 has no DeviceEntry.config_entry_id.
                entry_ids.update(getattr(device, "config_entries", None) or ())
            if not entry_ids:
                for domain, identifier in device.identifiers:
                    if domain == DOMAIN:
                        entry_ids.add(identifier)

        if not entry_ids:
            _LOGGER.warning(
                "Moonraker device %s has no associated config entries", device_id
            )
            continue

        for entry_id in entry_ids:
            if entry_id not in hass.data.get(DOMAIN, {}):
                _LOGGER.warning(
                    "Moonraker device %s entry %s not loaded",
                    device_id,
                    entry_id,
                )
                continue

            if entry_id in processed_entries:
                continue

            processed_entries.add(entry_id)

            _LOGGER.debug("Using entry %s for device %s", entry_id, device_id)

            coordinator = hass.data[DOMAIN][entry_id]
            name = (
                device and (device.name_by_user or device.name)
            ) or coordinator.config_entry.title
            targets.append((coordinator, name))

    return targets


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up this integration using UI."""

    if hass.data.get(DOMAIN) is None:
        hass.data.setdefault(DOMAIN, {})

    custom_name = get_user_name(hass, entry)

    url = entry.data.get(CONF_URL)
    port = _entry_port(entry)
    tls = entry.data.get(CONF_TLS, False)
    api_key = entry.data.get(CONF_API_KEY, "")
    printer_name = (
        entry.data.get(CONF_PRINTER_NAME) if custom_name is None else custom_name
    )

    api = MoonrakerApiClient(
        url,
        async_get_clientsession(hass, verify_ssl=False),
        port=port,
        api_key=api_key,
        tls=tls,
    )

    try:
        if not await _async_is_tcp_reachable(hass, url, port):
            _log_unreachable(
                entry,
                "Cannot configure moonraker instance: %s:%s is unreachable",
                url,
                port,
            )
            raise ConfigEntryNotReady(f"Error connecting to {url}:{port}")

        async with asyncio.timeout(TIMEOUT):
            await api.start()
            printer_info = await api.client.call_method("printer.info")
            _LOGGER.debug(printer_info)

            api_device_name = (
                printer_name
                or printer_info.get(HOSTNAME)
                or printer_info.get(DEVICE_TYPE)
                or url
            )

            hass.config_entries.async_update_entry(entry, title=api_device_name)

    except ConfigEntryNotReady:
        await api.stop()
        raise
    except asyncio.CancelledError as exc:
        if (task := asyncio.current_task()) and task.cancelling():
            raise
        # moonraker-api cancelled the request because the websocket closed.
        await api.stop()
        raise ConfigEntryNotReady(
            f"Connection to {url}:{port} lost during setup"
        ) from exc
    except Exception as exc:
        _LOGGER.warning("Cannot configure moonraker instance")
        await api.stop()
        raise ConfigEntryNotReady(f"Error connecting to {url}:{port}") from exc

    coordinator = MoonrakerDataUpdateCoordinator(
        hass, client=api, config_entry=entry, api_device_name=api_device_name
    )

    await coordinator.async_refresh()

    if not coordinator.last_update_success:
        await api.stop()
        raise ConfigEntryNotReady

    hass.data[DOMAIN][entry.entry_id] = coordinator
    for platform in PLATFORMS:
        coordinator.platforms.append(platform)

    lost_before_setup = coordinator.lost_requests
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    finally:
        coordinator.clear_setup_cache()
    if coordinator.lost_requests != lost_before_setup:
        # Some platforms skipped or failed part of their setup, so set the
        # whole entry up again instead of running with missing entities.
        _LOGGER.warning(
            "Connection to moonraker lost during platform setup, retrying setup"
        )
        if await async_unload_entry(hass, entry):
            raise ConfigEntryNotReady(f"Connection to {url}:{port} lost during setup")
        # A platform kept its entities, which still need this client, and a
        # retry could not set that platform up again. Stay loaded instead.
        _LOGGER.error(
            "Could not unload %s to retry its setup; reload the integration "
            "to restore missing entities",
            entry.title,
        )
    # The platforms have added every object they need, so subscribe to them.
    coordinator.async_start_push()
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    async def send_gcode_service(service_call):
        """Handle the service call to send g-code."""
        gcode = service_call.data["gcode"]
        raw_device_ids = service_call.data["device_id"]
        wait = service_call.data["wait"]

        if isinstance(gcode, list):
            script = "\n".join(line for line in gcode if line)
        else:
            script = str(gcode)

        if not script.strip():
            _LOGGER.warning("Received empty G-code payload, skipping send")
            return

        targets = _resolve_printers(hass, raw_device_ids)
        failures = await _async_send_gcode_to_printers(hass, targets, script, wait)
        if failures:
            raise HomeAssistantError(f"G-code failed on {'; '.join(failures)}")

    # Register the new service
    hass.services.async_register(
        DOMAIN, "send_gcode", send_gcode_service, schema=SEND_GCODE_SCHEMA
    )

    async def job_queue_service(service_call):
        """Add a file to a printer's job queue, or remove it."""
        targets = _resolve_printers(hass, service_call.data["device_id"])
        if len(targets) != 1:
            raise HomeAssistantError("Choose one loaded Moonraker printer")
        coordinator, name = targets[0]
        await _async_change_queue(
            coordinator,
            name,
            service_call.data["action"],
            service_call.data["filename"],
        )

    hass.services.async_register(
        DOMAIN, "job_queue", job_queue_service, schema=JOB_QUEUE_SCHEMA
    )

    async def list_files_service(service_call: ServiceCall) -> ServiceResponse:
        """Return the print files in a folder of a printer's gcodes."""
        targets = _resolve_printers(hass, service_call.data["device_id"])
        if len(targets) != 1:
            raise HomeAssistantError("Choose one loaded Moonraker printer")
        coordinator, name = targets[0]
        return await _async_list_files(
            coordinator,
            name,
            service_call.data["path"],
            service_call.data["recursive"],
        )

    hass.services.async_register(
        DOMAIN,
        "list_files",
        list_files_service,
        schema=LIST_FILES_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )

    return True


def _copy_query(query: dict[str, list[str] | None]) -> dict[str, list[str] | None]:
    """Copy a printer object query so later changes don't affect the copy."""
    return {obj: None if keys is None else list(keys) for obj, keys in query.items()}


def _query_difference(
    query: dict[str, list[str] | None], fetched: dict[str, list[str] | None]
) -> dict[str, list[str] | None]:
    """Return the part of ``query`` that ``fetched`` doesn't cover yet."""
    missing: dict[str, list[str] | None] = {}
    for obj, keys in query.items():
        if obj not in fetched:
            missing[obj] = None if keys is None else list(keys)
            continue
        fetched_keys = fetched[obj]
        if fetched_keys is None:
            continue
        if keys is None:
            missing[obj] = None
            continue
        new_keys = [key for key in keys if key not in fetched_keys]
        if new_keys:
            missing[obj] = new_keys
    return missing


def _merge_query(
    fetched: dict[str, list[str] | None], query: dict[str, list[str] | None]
) -> None:
    """Record that ``query`` has now been fetched."""
    for obj, keys in query.items():
        if keys is None:
            fetched[obj] = None
            continue
        fetched_keys = fetched.setdefault(obj, [])
        if fetched_keys is None:
            continue
        fetched_keys.extend(key for key in keys if key not in fetched_keys)


# Fields that change all the time (readings, positions, counters). Pushed
# changes to only these fields reach entities with the next poll, so pushes
# don't multiply the states Home Assistant records.
_MEASURED_FIELDS = frozenset(
    {
        "Diameter",
        "Raw",
        "cputime",
        "estimated_print_time",
        "file_position",
        "filament_used",
        "gas",
        "gcode_position",
        "humidity",
        "last_stats",
        "live_extruder_velocity",
        "live_position",
        "live_velocity",
        "memavail",
        "position",
        "power",
        "pressure",
        "print_duration",
        "print_time",
        "progress",
        "rpm",
        "sysload",
        "temperature",
        "total_duration",
    }
)
# Measured fields that share a name with a setting on other objects, by
# object type ("temperature_fan" covers "temperature_fan <name>")
_MEASURED_OBJECT_FIELDS = {
    "controller_fan": frozenset({"speed"}),
    "gcode_move": frozenset({"speed"}),
    "heater_fan": frozenset({"speed"}),
    "temperature_fan": frozenset({"speed"}),
}


def _is_measured_change(changes: dict[str, Any]) -> bool:
    """Return whether pushed changes are only to always-changing readings."""
    for obj, values in changes.items():
        if not isinstance(values, dict):
            return False
        object_fields = _MEASURED_OBJECT_FIELDS.get(obj.split(" ", 1)[0], ())
        for field in values:
            if field not in _MEASURED_FIELDS and field not in object_fields:
                return False
    return True


def _merge_status(status: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Return the printer status with changed object fields merged in.

    Moonraker sends only the fields that changed, so merge them into each
    object instead of replacing it.
    """
    merged = dict(status)
    for obj, values in changes.items():
        if isinstance(values, dict) and isinstance(merged.get(obj), dict):
            merged[obj] = {**merged[obj], **values}
        else:
            merged[obj] = values
    return merged


async def _printer_objects_updater(coordinator):
    # Keep what is pushed while the query runs, for the update to apply on top
    # of its result (see _async_apply_push).
    coordinator._pushed_since_query = {}
    coordinator._queried_status = {}
    result = await coordinator._async_fetch_data(
        METHODS.PRINTER_OBJECTS_QUERY, coordinator.query_obj
    )
    coordinator._queried_status = result.get("status") or {}
    return result


async def _printer_info_updater(coordinator):
    return {
        "printer.info": await coordinator._async_fetch_data(METHODS.PRINTER_INFO, None)
    }


async def _gcode_file_detail_updater(coordinator):
    # The objects updater runs first. Use its result, with what has been pushed
    # since, instead of querying every object again.
    status = _merge_status(
        coordinator._queried_status, coordinator._pushed_since_query or {}
    )
    print_stats = status.get("print_stats") or {}
    filename = print_stats.get("filename") or ""
    if not filename:
        virtual_sdcard = status.get("virtual_sdcard") or {}
        filename = virtual_sdcard.get("file_path") or ""

    # A new print can be of a file sliced again under the same name, so the
    # details are fetched again when the print state changes too.
    details_for = (filename, print_stats.get("state"))
    if details_for != coordinator._file_details_for:
        coordinator.clear_file_details()
        coordinator._file_details_for = details_for

    return await coordinator._async_get_gcode_file_detail(filename)


class MoonrakerDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from the API."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: MoonrakerApiClient,
        config_entry: ConfigEntry,
        api_device_name: str,
    ) -> None:
        """Initialize."""
        self.moonraker = client
        self.platforms = []
        self.updaters = [
            _printer_objects_updater,
            _printer_info_updater,
            _gcode_file_detail_updater,
        ]
        self.hass = hass
        self.config_entry = config_entry
        self.api_device_name = api_device_name
        self.polling_interval = _entry_polling_interval(config_entry)
        self.query_obj = {OBJ: {}}
        # What the last update fetched, so platform setup can fetch only
        # what it adds (see async_refresh_new_data).
        self._fetched_updaters: set = set()
        self._fetched_query: dict[str, list[str] | None] = {}
        self._new_data_lock = asyncio.Lock()
        # Printer objects and config settings, fetched once per setup and
        # shared by the platforms.
        self._printer_objects_list: dict[str, Any] | None = None
        self._config_settings: dict[str, Any] | None = None
        self._is_snapmaker_u1: bool | None = None
        self._setup_cache_lock = asyncio.Lock()
        # Moonraker system information, fetched once per entry
        self._system_info: dict[str, Any] | None = None
        # Counts Klippy disconnect notifications
        self._klippy_down_count = 0
        # Counts requests lost to a websocket drop
        self.lost_requests = 0
        # Push updates: set once the status subscription is wanted (after
        # setup), so it is restored when Klippy restarts or we reconnect.
        self._push_wanted = False
        self._subscribed = False
        self._subscribe_task: asyncio.Task | None = None
        # Changes pushed while a full update runs, applied on top of its result
        self._pushed_since_query: dict[str, Any] | None = None
        # Changes pushed while a subscribe request runs, applied on its reply
        self._pushed_since_subscribe: dict[str, Any] | None = None
        self._push_flush_unsub = None
        # Printer objects returned by the current update's query
        self._queried_status: dict[str, Any] = {}
        # Details of the last file, kept until it can have changed. The object
        # is replaced when cleared, so a request in flight can tell.
        self._file_details: dict[str, dict[str, Any]] = {}
        # Filename and print state the details were last fetched for
        self._file_details_for: tuple[str, str | None] | None = None
        # Lets one job_queue action at a time read and change the queue.
        self.queue_lock = asyncio.Lock()
        client.notification_handler = self._async_handle_notification
        # A new websocket has no subscription.
        client.connected_handler = self._async_websocket_connected
        self.load_sensor_data(SENSORS)
        self.add_query_objects("virtual_sdcard", "file_path")

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=self.polling_interval,
            config_entry=config_entry,
        )

    async def _async_refresh(self, log_failures: bool = True, *args, **kwargs):
        """Refresh data, keeping unreachable failures quiet when configured."""
        if not _quiet_unreachable_logs(self.config_entry):
            return await super()._async_refresh(log_failures, *args, **kwargs)

        was_successful = self.last_update_success
        await super()._async_refresh(False, *args, **kwargs)
        err = self.last_exception
        if (
            log_failures
            and was_successful
            and not self.last_update_success
            and isinstance(err, (UpdateFailed, TimeoutError))
            and not isinstance(err, _QuietUnreachableUpdateFailed)
        ):
            self.logger.error("Error fetching %s data: %s", self.name, err)

    async def _async_update_data(self):
        """Update data via library."""
        # Platform setup merges new data in async_refresh_new_data. Run one at a
        # time, so an update that started earlier can't overwrite that data.
        async with self._new_data_lock:
            try:
                data = await self._async_fetch_all_data()
            finally:
                self._pushed_since_query = None
        if not self._subscribed:
            # Retry a subscription that failed, now Moonraker answers again.
            self._async_resubscribe()
        return data

    async def _async_fetch_all_data(self):
        """Run every data updater and return the combined data."""
        data = {}
        klippy_down_count = self._klippy_down_count
        updaters = list(self.updaters)
        query = _copy_query(self.query_obj[OBJ])

        for updater in updaters:
            data.update(await updater(self))
        if self._klippy_down_count != klippy_down_count:
            # Klippy disconnected while this update ran; its data is outdated.
            raise UpdateFailed(str(self.last_exception))

        if "status" in data:
            self._fetched_query = query
            if self._pushed_since_query:
                data["status"] = _merge_status(data["status"], self._pushed_since_query)
        else:
            # The object query failed; let platform setup fetch its objects.
            self._fetched_query = {}
        data.setdefault("status", {})
        self._fetched_updaters = set(updaters)

        # --- Dynamic polling logic ---
        prev_state = getattr(self, "_last_print_state", None)
        current_state = data.get("status", {}).get("print_stats", {}).get("state")
        if current_state != prev_state:
            if current_state == PRINTSTATES.PRINTING.value:
                self.update_interval = min(
                    self.polling_interval, timedelta(seconds=PRINTING_POLLING_RATE)
                )
            else:
                self.update_interval = self.polling_interval
            self._schedule_refresh()
        self._last_print_state = current_state
        # --- end dynamic polling logic ---

        return data

    @callback
    def clear_file_details(self) -> None:
        """Fetch the file details again at the next update."""
        self._file_details = {}

    async def _async_get_gcode_file_detail(self, gcode_filename):
        return_gcode = {
            "thumbnails_path": None,
            "estimated_time": 1,
            "filament_total": 1,
            "layer_count": None,
            "layer_height": None,
            "object_height": None,
            "first_layer_height": None,
            "gcode_start_byte": None,
            "gcode_end_byte": None,
        }
        if not gcode_filename:
            return return_gcode

        # Get prefix of the filename to get the appropriate thumbnail
        normalized_filename, root = _normalize_gcode_path(gcode_filename)
        if not normalized_filename:
            return return_gcode

        dirname = os.path.dirname(normalized_filename)

        file_details = self._file_details
        gcode = file_details.get(normalized_filename)
        if gcode is None:
            gcode = await self._async_fetch_data(
                METHODS.SERVER_FILES_METADATA, {"filename": normalized_filename}
            )
            # Keep only complete details: Moonraker can still be reading the
            # file. Clearing meanwhile replaces self._file_details, so details
            # that may be out of date are not kept.
            if gcode.get("estimated_time") is not None:
                file_details[normalized_filename] = gcode
        return_gcode["estimated_time"] = gcode.get("estimated_time", 0)
        return_gcode["object_height"] = gcode.get("object_height", 0)
        return_gcode["filament_total"] = gcode.get("filament_total", 0)
        return_gcode["layer_count"] = gcode.get("layer_count", 0)
        return_gcode["layer_height"] = gcode.get("layer_height", 0)
        return_gcode["first_layer_height"] = gcode.get("first_layer_height", 0)
        return_gcode["gcode_start_byte"] = gcode.get("gcode_start_byte")
        return_gcode["gcode_end_byte"] = gcode.get("gcode_end_byte")

        thumbnails = gcode.get("thumbnails")
        if not thumbnails or not isinstance(thumbnails, list):
            return return_gcode

        best_path = None
        best_size = -1.0
        for thumbnail in thumbnails:
            if not isinstance(thumbnail, dict):
                continue
            relative_path = thumbnail.get("relative_path")
            if not relative_path:
                continue
            size = thumbnail.get("size")
            size_value = None
            if size is not None:
                try:
                    size_value = float(size)
                except (TypeError, ValueError):
                    size_value = None

            if size_value is None:
                if best_path is None:
                    best_path = relative_path
                continue

            if size_value > best_size:
                best_size = size_value
                best_path = relative_path

        if not best_path:
            return return_gcode

        return_gcode["thumbnails_path"] = _build_thumbnail_path(
            dirname, best_path, root
        )
        return return_gcode

    async def _async_fetch_data(
        self, query_path: METHODS, query_object, quiet: bool = False
    ):
        myuuid = str(uuid.uuid4())
        _LOGGER.debug(f"fetching data, uuid: {myuuid}, from: {query_path.value}")
        _LOGGER.debug(f"fetching, uuid: {myuuid}, object: {query_object}")
        if not self.moonraker.client.is_connected:
            if not await _async_is_tcp_reachable(
                self.hass,
                self.config_entry.data.get(CONF_URL),
                _entry_port(self.config_entry),
            ):
                _log_unreachable(
                    self.config_entry,
                    "connection to moonraker down; %s:%s is unreachable",
                    self.config_entry.data.get(CONF_URL),
                    _entry_port(self.config_entry),
                )
                raise self._unreachable_error()
            await self._async_restart_client()
        try:
            if query_object is None:
                result = await self.moonraker.client.call_method(query_path.value)
            else:
                result = await self.moonraker.client.call_method(
                    query_path.value, **query_object
                )
            if not quiet:
                _LOGGER.debug(f"Query Result, uuid: {myuuid}: {result}")
            return result
        except asyncio.CancelledError as exception:
            if (task := asyncio.current_task()) and task.cancelling():
                raise
            raise self._lost_request_error() from exception
        except Exception as exception:
            error = (
                self._lost_request_error()
                if _is_connection_lost(exception)
                else UpdateFailed()
            )
            # The websocket may still look connected right after the printer
            # went offline, so recheck reachability before reporting.
            if _quiet_unreachable_logs(
                self.config_entry
            ) and not await _async_is_tcp_reachable(
                self.hass,
                self.config_entry.data.get(CONF_URL),
                _entry_port(self.config_entry),
            ):
                raise self._unreachable_error() from exception
            raise error from exception

    async def _async_restart_client(self) -> None:
        """Reconnect the websocket, reporting a failure as a failed update."""
        if self.moonraker.stopped:
            # The entry stopped the client while unloading. A refresh that was
            # already running must not open a websocket that nothing closes.
            raise UpdateFailed("moonraker client is stopped")
        _LOGGER.warning("connection to moonraker down, restarting")
        try:
            await self.moonraker.start()
        except Exception as exception:
            if not await _async_is_tcp_reachable(
                self.hass,
                self.config_entry.data.get(CONF_URL),
                _entry_port(self.config_entry),
            ):
                raise self._unreachable_error() from exception
            # Moonraker still answers, so the connection was lost, not the host.
            self.lost_requests += 1
            raise UpdateFailed(
                f"could not reconnect to moonraker: {exception!r}"
            ) from exception

    def _lost_request_error(self) -> UpdateFailed:
        """Count a request lost to a websocket drop and build its failure.

        moonraker-api cancels pending requests when its run loop ends, and a
        request sent while the websocket closes fails with a connection error.
        """
        self.lost_requests += 1
        return UpdateFailed("connection to moonraker lost while waiting for a reply")

    def _unreachable_error(self) -> UpdateFailed:
        """Build the refresh failure for an unreachable Moonraker endpoint."""
        error = (
            f"{self.config_entry.data.get(CONF_URL)}:"
            f"{_entry_port(self.config_entry)} is unreachable"
        )
        if _quiet_unreachable_logs(self.config_entry):
            return _QuietUnreachableUpdateFailed(error)
        return UpdateFailed(error)

    async def _async_send_data(self, query_path: METHODS, query_obj) -> None:
        if not self.moonraker.client.is_connected:
            if not await _async_is_tcp_reachable(
                self.hass,
                self.config_entry.data.get(CONF_URL),
                _entry_port(self.config_entry),
            ):
                _log_unreachable(
                    self.config_entry,
                    "connection to moonraker down; %s:%s is unreachable",
                    self.config_entry.data.get(CONF_URL),
                    _entry_port(self.config_entry),
                )
                raise UpdateFailed(
                    f"{self.config_entry.data.get(CONF_URL)}:"
                    f"{_entry_port(self.config_entry)} is unreachable"
                )
            await self._async_restart_client()
        try:
            if query_obj is None:
                result = await self.moonraker.client.call_method(query_path.value)
            else:
                result = await self.moonraker.client.call_method(
                    query_path.value, **query_obj
                )
        except asyncio.CancelledError as exception:
            if (task := asyncio.current_task()) and task.cancelling():
                raise
            raise self._lost_request_error() from exception
        except TimeoutError as exception:
            raise _CommandTimedOut(
                "timed out waiting for the printer, which may still be running "
                "the command"
            ) from exception
        except _CONNECTION_LOST_ERRORS as exception:
            raise self._lost_request_error() from exception
        except Exception as exception:
            raise UpdateFailed() from exception
        if message := _moonraker_error_message(result):
            raise HomeAssistantError(message)

    async def async_fetch_data(
        self,
        query_path: METHODS,
        query_obj: dict[str, Any] | None = None,
        quiet: bool = False,
    ):
        """Fetch data from moonraker."""
        return await self._async_fetch_data(query_path, query_obj, quiet=quiet)

    async def async_send_data(
        self, query_path: METHODS, query_obj: dict[str, Any] | None = None
    ):
        """Send data to moonraker."""
        return await self._async_send_data(query_path, query_obj)

    async def async_get_printer_objects_list(self) -> dict[str, Any]:
        """Return the printer object list, fetched once per setup."""
        async with self._setup_cache_lock:
            if self._printer_objects_list is not None:
                return self._printer_objects_list
            result = await self.async_fetch_data(METHODS.PRINTER_OBJECTS_LIST)
            # Keep only a usable list, so a later platform can fetch it again.
            if isinstance(result, dict) and result.get("objects"):
                self._printer_objects_list = result
            return result

    async def async_get_config_settings(self) -> dict[str, Any]:
        """Return the configfile settings query result, fetched once per setup."""
        async with self._setup_cache_lock:
            if self._config_settings is not None:
                return self._config_settings
            result = await self.async_fetch_data(
                METHODS.PRINTER_OBJECTS_QUERY,
                {OBJ: {"configfile": ["settings"]}},
                quiet=True,
            )
            settings = (
                result.get("status", {}).get("configfile", {}).get("settings")
                if isinstance(result, dict)
                else None
            )
            if settings:
                self._config_settings = result
            return result

    async def async_get_system_info(self) -> dict[str, Any]:
        """Return the machine.system_info result, fetched once per entry."""
        async with self._setup_cache_lock:
            if self._system_info is not None:
                return self._system_info
            result = await self.async_fetch_data(METHODS.MACHINE_SYSTEM_INFO)
            if isinstance(result, dict) and isinstance(result.get("system_info"), dict):
                self._system_info = result
                return result
            return {}

    async def async_is_snapmaker_u1(self) -> bool:
        """Return True if the printer is a Snapmaker U1, checked once per setup."""
        async with self._setup_cache_lock:
            if self._is_snapmaker_u1 is not None:
                return self._is_snapmaker_u1
            try:
                result = await self.async_fetch_data(
                    METHODS.PRINTER_OBJECTS_QUERY,
                    {OBJ: {U1_PRINT_TASK_CONFIG: U1_FILAMENT_ATTRIBUTES}},
                )
            except UpdateFailed:
                # Not cached, so a later platform can query again.
                _LOGGER.debug("`%s` query failed", U1_PRINT_TASK_CONFIG)
                return False
            filament_colors = (
                (result.get("status") or {})
                .get(U1_PRINT_TASK_CONFIG, {})
                .get("filament_color_rgba")
            )
            # Klipper answers with an empty object when print_task_config is
            # unknown, so only a U1 reports four filament colors.
            self._is_snapmaker_u1 = (
                isinstance(filament_colors, list) and len(filament_colors) == 4
            )
            return self._is_snapmaker_u1

    def clear_setup_cache(self) -> None:
        """Drop the printer objects and config settings once setup is done.

        Only platform setup reads them, and the config settings can be large.
        """
        self._printer_objects_list = None
        self._config_settings = None
        self._is_snapmaker_u1 = None

    async def async_refresh_new_data(self) -> None:
        """Fetch only the data added since the last update and merge it in.

        Platform setup adds query objects and data updaters, and its entities
        need that data. Fetching just the new part, instead of running a full
        update for each platform, keeps setup to a single full update.
        """
        if self.data is None:
            await self.async_refresh()
            return

        async with self._new_data_lock:
            updaters = [
                updater
                for updater in self.updaters
                if updater not in self._fetched_updaters
            ]
            query = _query_difference(self.query_obj[OBJ], self._fetched_query)
            if not updaters and not query:
                return

            new_data = {}
            done = []
            result = {}
            try:
                for updater in updaters:
                    new_data.update(await updater(self))
                    done.append(updater)
                if query:
                    result = await self._async_fetch_data(
                        METHODS.PRINTER_OBJECTS_QUERY, {OBJ: query}
                    )
            except UpdateFailed as err:
                _LOGGER.debug("Could not fetch data for new entities: %s", err)
                query = {}
            if query and (not isinstance(result, dict) or "status" not in result):
                # A Moonraker error response: leave it to be fetched again.
                _LOGGER.debug("Could not fetch data for new entities: %s", result)
                query = {}
            if not done and not query:
                return

            data = dict(self.data)
            status = data.get("status", {})
            data.update(new_data)
            if query:
                status = _merge_status(status, result.get("status") or {})
            data["status"] = status
            self.data = data
            self._fetched_updaters.update(done)
            _merge_query(self._fetched_query, query)
        self.async_update_listeners()

    async def async_subscribe(self) -> None:
        """Subscribe to status updates for every queried printer object.

        Moonraker then pushes changes as they happen, so entities update
        between polls. Polling carries on as before and fills any gaps.
        """
        self._push_wanted = True
        self._subscribed = False
        self._pushed_since_subscribe = {}
        try:
            result = await self._async_fetch_data(
                METHODS.PRINTER_OBJECTS_SUBSCRIBE,
                {OBJ: _copy_query(self.query_obj[OBJ])},
                quiet=True,
            )
        except UpdateFailed as err:
            _LOGGER.debug("Could not subscribe to status updates: %s", err)
            return
        finally:
            pushed = self._pushed_since_subscribe
            self._pushed_since_subscribe = None
        status = result.get("status") if isinstance(result, dict) else None
        if not isinstance(status, dict):
            # e.g. Klippy is not ready; it is retried when Klippy is ready.
            _LOGGER.debug("Could not subscribe to status updates: %s", result)
            return
        self._subscribed = True
        # The reply holds the current values of every subscribed field.
        self._async_apply_push(_merge_status(status, pushed))

    @callback
    def async_start_push(self) -> None:
        """Start the status subscription once setup is done."""
        self._push_wanted = True
        self._async_resubscribe()

    @callback
    def _async_resubscribe(self) -> None:
        """Restore the status subscription, if one is wanted.

        A failed attempt is retried after the next successful poll.
        """
        if not self._push_wanted:
            return
        if self._subscribe_task is not None and not self._subscribe_task.done():
            return
        self._subscribe_task = self.config_entry.async_create_background_task(
            self.hass, self.async_subscribe(), "moonraker status resubscribe"
        )

    @callback
    def _async_websocket_connected(self) -> None:
        """Subscribe again on a new websocket, which has no subscription."""
        self._subscribed = False
        # File changes were not notified while disconnected.
        self.clear_file_details()
        self._async_resubscribe()

    async def _async_handle_notification(self, method: str, params: Any) -> None:
        """Handle a notification pushed by Moonraker."""
        if method == NOTIFY_KLIPPY_READY:
            # Moonraker drops subscriptions when Klippy restarts.
            self._subscribed = False
            self._async_resubscribe()
            await self.async_request_refresh()
            return
        if method == NOTIFY_KLIPPY_SHUTDOWN:
            # Klippy still answers, so entities show the shutdown state and
            # Firmware Restart stays usable.
            await self.async_request_refresh()
            return
        if method == NOTIFY_KLIPPY_DISCONNECTED:
            # Entities are unavailable until the next successful update. Not
            # logged as an error: Klipper restarts are routine.
            _LOGGER.debug("Klippy disconnected, marking entities unavailable")
            self._klippy_down_count += 1
            self.last_exception = UpdateFailed("Klippy disconnected")
            if self.last_update_success:
                self.last_update_success = False
                self.async_update_listeners()
            return
        if method == NOTIFY_FILELIST_CHANGED:
            self.clear_file_details()
            return
        if method != NOTIFY_STATUS_UPDATE:
            return
        # params: [changed status, eventtime]
        if not isinstance(params, list) or not params:
            return
        changes = params[0]
        if isinstance(changes, dict) and changes:
            self._async_apply_push(changes)

    @callback
    def _async_apply_push(self, changes: dict[str, Any]) -> None:
        """Merge pushed status changes and pass them on to entities.

        Changes to settings and states (a switch, a target, the print state)
        reach entities within PUSH_UPDATE_INTERVAL. Changes to readings only
        are merged but wait for the next poll.
        """
        if self.data is None:
            return
        # A reply can be handled after pushes that Moonraker sent later, so
        # requests in flight keep every push for their reply. Applying all of
        # them is safe: each change is pushed, so the last push for a field
        # holds its newest value.
        if self._pushed_since_query is not None:
            self._pushed_since_query = _merge_status(self._pushed_since_query, changes)
        if self._pushed_since_subscribe is not None:
            self._pushed_since_subscribe = _merge_status(
                self._pushed_since_subscribe, changes
            )
        status = self.data.get("status", {})
        old_state = status.get("print_stats", {}).get("state")
        status = _merge_status(status, changes)
        self.data = {**self.data, "status": status}

        if status.get("print_stats", {}).get("state") != old_state:
            self.clear_file_details()
            # Update now, and run a full update for the print's file details
            # and the polling rate that goes with the new state.
            self._async_flush_push()
            self.config_entry.async_create_background_task(
                self.hass, self.async_request_refresh(), "moonraker state refresh"
            )
        elif self._push_flush_unsub is None and not _is_measured_change(changes):
            # Readings alone wait for the next poll.
            self._push_flush_unsub = async_call_later(
                self.hass, PUSH_UPDATE_INTERVAL, self._async_flush_push
            )

    @callback
    def _async_flush_push(self, _now: Any = None) -> None:
        """Pass merged pushed changes on to entities."""
        self._async_cancel_push_flush()
        self.async_update_listeners()

    @callback
    def _async_cancel_push_flush(self) -> None:
        if self._push_flush_unsub is not None:
            self._push_flush_unsub()
            self._push_flush_unsub = None

    async def async_shutdown(self) -> None:
        """Stop handling pushed updates when the entry unloads."""
        self._push_wanted = False
        self.moonraker.notification_handler = None
        self.moonraker.connected_handler = None
        self._async_cancel_push_flush()
        await super().async_shutdown()

    def add_data_updater(self, updater):
        """Update the data."""
        self.updaters.append(updater)

    def load_sensor_data(self, sensor_list):
        """Load sensor data, so we can poll the right object."""
        for sensor in sensor_list:
            for subscriptions in sensor.subscriptions:
                self.add_query_objects(subscriptions[0], subscriptions[1])

    def add_query_objects(self, query_object: str, result_key: str | None):
        """Build the list of object we want to retreive from the server."""
        if result_key is None:
            self.query_obj[OBJ][query_object] = None
            return

        if (
            query_object in self.query_obj[OBJ]
            and self.query_obj[OBJ][query_object] is None
        ):
            return

        if query_object not in self.query_obj[OBJ]:
            self.query_obj[OBJ][query_object] = []
        if result_key not in self.query_obj[OBJ][query_object]:
            self.query_obj[OBJ][query_object].append(result_key)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Handle removal of an entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    unloaded = all(
        await asyncio.gather(
            *[
                hass.config_entries.async_forward_entry_unload(entry, platform)
                for platform in PLATFORMS
                if platform in coordinator.platforms
            ]
        )
    )
    if unloaded:
        await coordinator.moonraker.stop()
        hass.data[DOMAIN].pop(entry.entry_id)

    return unloaded


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry."""
    hass.data[DOMAIN][entry.entry_id].config_entry = entry
    await hass.config_entries.async_reload(entry.entry_id)
