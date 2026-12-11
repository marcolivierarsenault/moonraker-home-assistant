"""Test system info caching and Klippy notifications."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.moonraker import async_unload_entry
from custom_components.moonraker.const import (
    DOMAIN,
    METHODS,
    NOTIFY_KLIPPY_DISCONNECTED,
    NOTIFY_KLIPPY_READY,
    NOTIFY_KLIPPY_SHUTDOWN,
)

from .const import MOCK_CONFIG

EXTRUDER = "sensor.mainsail_extruder_temperature"
PRINTER_STATE = "sensor.mainsail_printer_state"
FIRMWARE_RESTART = "button.mainsail_firmware_restart"


@pytest.fixture(name="bypass_connect_client", autouse=True)
def bypass_connect_client_fixture():
    """Skip connecting to Moonraker."""
    with patch("custom_components.moonraker.MoonrakerApiClient.start"):
        yield


async def _setup(hass):
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator = hass.data[DOMAIN][config_entry.entry_id]
    coordinator.update_interval = None
    coordinator._unschedule_refresh()
    return config_entry, coordinator


def _count(call_method, method: METHODS) -> int:
    return sum(
        1
        for call in call_method.call_args_list
        if call.args and call.args[0] == method.value
    )


async def _polls(hass, coordinator, call_method, polls: int) -> None:
    call_method.reset_mock()
    for _ in range(polls):
        await coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_update_running_when_klippy_disconnects(hass, get_default_api_response):
    """An update that ran while Klippy disconnected doesn't bring entities back."""
    config_entry, coordinator = await _setup(hass)

    async def _call_method(method, *args, **kwargs):
        if method == METHODS.PRINTER_INFO.value:
            await coordinator.moonraker.on_notification(
                NOTIFY_KLIPPY_DISCONNECTED, None
            )
        return get_default_api_response

    with patch("moonraker_api.MoonrakerClient.call_method", side_effect=_call_method):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert not coordinator.last_update_success
    assert hass.states.get(EXTRUDER).state == STATE_UNAVAILABLE
    assert await async_unload_entry(hass, config_entry)


async def test_system_info_fetched_once(hass, get_default_api_response):
    """machine.system_info is fetched once per entry, not on every poll."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value=get_default_api_response,
    ) as call_method:
        config_entry, coordinator = await _setup(hass)
        # Sensors and service buttons share one request at setup.
        assert _count(call_method, METHODS.MACHINE_SYSTEM_INFO) == 1
        await _polls(hass, coordinator, call_method, 3)

    assert _count(call_method, METHODS.MACHINE_SYSTEM_INFO) == 0
    assert coordinator.data["system_info"]["cpu_info"]["total_memory"]
    assert await async_unload_entry(hass, config_entry)


async def test_system_info_error_fetched_again(hass, get_default_api_response):
    """An error reply is not kept, so the next poll asks again."""
    response = {**get_default_api_response}
    response.pop("system_info")
    with patch(
        "moonraker_api.MoonrakerClient.call_method", return_value=response
    ) as call_method:
        config_entry, coordinator = await _setup(hass)
        await _polls(hass, coordinator, call_method, 1)

    assert _count(call_method, METHODS.MACHINE_SYSTEM_INFO) == 1
    assert coordinator.data["system_info"] == {}
    assert await async_unload_entry(hass, config_entry)


@pytest.mark.parametrize("reply", [None, {"system_info": None}])
async def test_system_info_malformed_reply(hass, reply):
    """A malformed reply reads as no system information and is asked again."""
    config_entry, coordinator = await _setup(hass)
    coordinator._system_info = None

    with patch.object(
        coordinator, "async_fetch_data", new_callable=AsyncMock, return_value=reply
    ):
        assert await coordinator.async_get_system_info() == {}

    valid = {"system_info": {"available_services": []}}
    with patch.object(
        coordinator, "async_fetch_data", new_callable=AsyncMock, return_value=valid
    ):
        assert await coordinator.async_get_system_info() == valid

    assert await async_unload_entry(hass, config_entry)


async def test_klippy_disconnected_marks_unavailable(hass):
    """Entities are unavailable right away when Klippy disconnects."""
    config_entry, coordinator = await _setup(hass)
    assert hass.states.get(EXTRUDER).state != STATE_UNAVAILABLE

    await coordinator.moonraker.on_notification(NOTIFY_KLIPPY_DISCONNECTED, None)
    await hass.async_block_till_done()
    assert hass.states.get(EXTRUDER).state == STATE_UNAVAILABLE
    assert str(coordinator.last_exception) == "Klippy disconnected"

    # A second notification while unavailable changes nothing.
    with patch.object(coordinator, "async_update_listeners") as update:
        await coordinator.moonraker.on_notification(NOTIFY_KLIPPY_DISCONNECTED, None)
    update.assert_not_called()
    assert await async_unload_entry(hass, config_entry)


async def test_klippy_shutdown_refreshes(hass, get_default_api_response):
    """A Klippy shutdown shows at once, with Firmware Restart available."""
    # Firmware Restart is disabled by default.
    er.async_get(hass).async_get_or_create(
        "button",
        DOMAIN,
        "test_firmware_restart",
        suggested_object_id="mainsail_firmware_restart",
    )
    config_entry, coordinator = await _setup(hass)
    assert hass.states.get(PRINTER_STATE).state == "ready"
    shutdown = {
        **get_default_api_response,
        "state": "shutdown",
        "state_message": "Emergency stop",
    }

    # Through Home Assistant's own request-refresh path.
    with patch("moonraker_api.MoonrakerClient.call_method", return_value=shutdown):
        await coordinator.moonraker.on_notification(NOTIFY_KLIPPY_SHUTDOWN, None)
        await hass.async_block_till_done()

    assert hass.states.get(PRINTER_STATE).state == "shutdown"
    assert hass.states.get(FIRMWARE_RESTART).state != STATE_UNAVAILABLE
    assert await async_unload_entry(hass, config_entry)


async def test_klippy_ready_refreshes(hass, get_default_api_response):
    """Klippy becoming ready brings entities back without waiting for a poll."""
    config_entry, coordinator = await _setup(hass)
    await coordinator.moonraker.on_notification(NOTIFY_KLIPPY_DISCONNECTED, None)
    await hass.async_block_till_done()
    assert hass.states.get(EXTRUDER).state == STATE_UNAVAILABLE

    with (
        patch(
            "moonraker_api.MoonrakerClient.call_method",
            return_value=get_default_api_response,
        ),
        patch.object(
            coordinator, "async_request_refresh", wraps=coordinator.async_refresh
        ) as refresh,
    ):
        await coordinator.moonraker.on_notification(NOTIFY_KLIPPY_READY, None)
        await hass.async_block_till_done(wait_background_tasks=True)

    refresh.assert_called_once()
    assert hass.states.get(EXTRUDER).state != STATE_UNAVAILABLE
    assert await async_unload_entry(hass, config_entry)
