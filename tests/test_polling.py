"""Test how often the coordinator fetches each kind of data."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from pytest_homeassistant.common import MockConfigEntry

from custom_components.moonraker import async_unload_entry
from custom_components.moonraker.const import (
    DOMAIN,
    METHODS,
    NOTIFY_KLIPPY_DISCONNECTED,
    NOTIFY_KLIPPY_READY,
    NOTIFY_KLIPPY_SHUTDOWN,
    SLOW_UPDATE_CYCLES,
)

from .const import MOCK_CONFIG

EXTRUDER = "sensor.mainsail_extruder_temperature"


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


async def test_secondary_updaters_staggered(hass, get_default_api_response):
    """Slow-changing data is fetched once per few polls, power every second."""
    config_entry, coordinator = await _setup(hass)

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value=get_default_api_response,
    ) as call_method:
        await _polls(hass, coordinator, call_method, SLOW_UPDATE_CYCLES * 2)

    polls = SLOW_UPDATE_CYCLES * 2
    assert _count(call_method, METHODS.PRINTER_INFO) == polls
    assert _count(call_method, METHODS.SERVER_HISTORY_TOTALS) == 2
    assert _count(call_method, METHODS.MACHINE_UPDATE_STATUS) == 2
    assert _count(call_method, METHODS.MACHINE_DEVICE_POWER_DEVICES) == polls // 2
    # Skipped polls keep the last result.
    assert coordinator.data["history"] == get_default_api_response
    assert coordinator.data["power_devices"] == get_default_api_response
    assert await async_unload_entry(hass, config_entry)


async def test_error_reply_fetched_again(hass, get_default_api_response):
    """A Moonraker error reply is not reused; the next poll asks again."""
    config_entry, coordinator = await _setup(hass)
    coordinator._update_cycle = 0

    def _call_method(method, *args, **kwargs):
        if method == METHODS.SERVER_HISTORY_TOTALS.value:
            return {"error": "busy"}
        return get_default_api_response

    with patch("moonraker_api.MoonrakerClient.call_method", side_effect=_call_method):
        await coordinator.async_refresh()
    assert coordinator.last_update_success
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value=get_default_api_response,
    ) as call_method:
        # Without the error, history would be skipped on this poll.
        await _polls(hass, coordinator, call_method, 1)

    assert _count(call_method, METHODS.SERVER_HISTORY_TOTALS) == 1
    assert await async_unload_entry(hass, config_entry)


async def test_update_running_when_klippy_goes_down(hass, get_default_api_response):
    """An update that ran while Klippy went down doesn't bring entities back."""
    config_entry, coordinator = await _setup(hass)

    async def _call_method(method, *args, **kwargs):
        if method == METHODS.PRINTER_INFO.value:
            await coordinator.moonraker.on_notification(NOTIFY_KLIPPY_SHUTDOWN, None)
        return get_default_api_response

    with patch("moonraker_api.MoonrakerClient.call_method", side_effect=_call_method):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert not coordinator.last_update_success
    assert hass.states.get(EXTRUDER).state == STATE_UNAVAILABLE
    assert await async_unload_entry(hass, config_entry)


async def test_all_updaters_run_after_failed_update(hass, get_default_api_response):
    """After a failed update, the next one fetches everything again."""
    config_entry, coordinator = await _setup(hass)

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value=get_default_api_response,
    ) as call_method:
        # Move to a poll where the slow updaters are skipped.
        await coordinator.async_refresh()
        coordinator.last_update_success = False
        await _polls(hass, coordinator, call_method, 1)

    assert _count(call_method, METHODS.SERVER_HISTORY_TOTALS) == 1
    assert _count(call_method, METHODS.MACHINE_DEVICE_POWER_DEVICES) == 1
    assert await async_unload_entry(hass, config_entry)


async def test_refresh_all_runs_every_updater(hass, get_default_api_response):
    """A refresh after a user action fetches the skipped data too."""
    config_entry, coordinator = await _setup(hass)

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value=get_default_api_response,
    ) as call_method:
        await coordinator.async_refresh()
        call_method.reset_mock()
        await coordinator.async_refresh_all()
        await hass.async_block_till_done()

    assert _count(call_method, METHODS.SERVER_HISTORY_TOTALS) == 1
    assert _count(call_method, METHODS.MACHINE_DEVICE_POWER_DEVICES) == 1
    assert await async_unload_entry(hass, config_entry)


async def test_system_info_fetched_once(hass, get_default_api_response):
    """machine.system_info is fetched once per entry, not on every poll."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value=get_default_api_response,
    ) as call_method:
        config_entry, coordinator = await _setup(hass)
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


async def test_system_info_non_dict_reply(hass):
    """A reply that is not a dict reads as no system information."""
    config_entry, coordinator = await _setup(hass)
    coordinator._system_info = None

    with patch.object(
        coordinator, "async_fetch_data", new_callable=AsyncMock, return_value=None
    ):
        assert await coordinator.async_get_system_info() == {}

    assert await async_unload_entry(hass, config_entry)


@pytest.mark.parametrize(
    "notification", [NOTIFY_KLIPPY_SHUTDOWN, NOTIFY_KLIPPY_DISCONNECTED]
)
async def test_klippy_down_marks_unavailable(hass, notification):
    """Entities are unavailable right away when Klippy goes down."""
    config_entry, coordinator = await _setup(hass)
    assert hass.states.get(EXTRUDER).state != STATE_UNAVAILABLE

    await coordinator.moonraker.on_notification(notification, None)
    await hass.async_block_till_done()
    assert hass.states.get(EXTRUDER).state == STATE_UNAVAILABLE
    assert str(coordinator.last_exception) == (
        f"Klippy {notification.removeprefix('notify_klippy_')}"
    )

    # A second notification while unavailable changes nothing.
    with patch.object(coordinator, "async_update_listeners") as update:
        await coordinator.moonraker.on_notification(notification, None)
    update.assert_not_called()
    assert await async_unload_entry(hass, config_entry)


async def test_klippy_ready_refreshes(hass, get_default_api_response):
    """Klippy becoming ready brings entities back without waiting for a poll."""
    config_entry, coordinator = await _setup(hass)
    await coordinator.moonraker.on_notification(NOTIFY_KLIPPY_SHUTDOWN, None)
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
