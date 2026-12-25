"""Switch Tests."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.components.switch.const import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    STATE_ON,
    STATE_UNAVAILABLE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.core import State
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)

from custom_components.moonraker import MoonrakerDataUpdateCoordinator
from custom_components.moonraker.const import DOMAIN, METHODS
from custom_components.moonraker.switch import async_setup_output_pin

from .const import MOCK_CONFIG


@pytest.fixture(name="bypass_connect_client", autouse=True)
def bypass_connect_client_fixture():
    """Skip calls to get data from API."""
    with patch("custom_components.moonraker.MoonrakerApiClient.start"):
        yield


async def test_output_pins_missing_config_are_skipped(hass):
    """Skip unknown and vendor-specific output pin objects without failing setup."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("number.mainsail_output_pin_missing_config") is None
    assert hass.states.get("switch.mainsail_output_pin_missing_config") is None
    assert hass.states.get("number.mainsail_smart_output_pin_polar_cooler") is None
    assert hass.states.get("switch.mainsail_smart_output_pin_polar_cooler") is None


async def test_switch_setup_skips_output_pin_without_config():
    """Skip a standard output pin when its config section is absent."""

    class FakeCoordinator:
        """Return an incomplete output-pin response."""

        def __init__(self):
            self.loaded = None
            self.refreshed = False

        async def async_fetch_data(self, method, params=None, quiet=False):
            if method == METHODS.PRINTER_OBJECTS_LIST:
                return {
                    "objects": [
                        "output_pin missing_config",
                        "smart_output_pin polar_cooler",
                    ]
                }
            if method == METHODS.PRINTER_OBJECTS_QUERY:
                return {"status": {"configfile": {"settings": {}}}}
            raise AssertionError(f"Unexpected method: {method}")

        def load_sensor_data(self, sensors):
            self.loaded = sensors

        async def async_get_config_settings(self):
            return await self.async_fetch_data(METHODS.PRINTER_OBJECTS_QUERY)

        async def async_get_printer_objects_list(self):
            return await self.async_fetch_data(METHODS.PRINTER_OBJECTS_LIST)

        async def async_refresh_new_data(self):
            self.refreshed = True

    coordinator = FakeCoordinator()
    added_entities = []

    await async_setup_output_pin(coordinator, object(), added_entities.extend)

    assert coordinator.loaded == []
    assert coordinator.refreshed
    assert added_entities == []


# test switches
@pytest.mark.parametrize(
    "switch, switch_type",
    [
        ("mainsail_light", "power"),
        ("mainsail_printer", "power"),
        ("mainsail_output_pin_digital", "pin"),
    ],
)
async def test_switch_turn_on(hass, switch, switch_type, get_default_api_response):
    """Test."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value={**get_default_api_response},
    ) as mock_api:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {
                ATTR_ENTITY_ID: f"switch.{switch}",
            },
            blocking=True,
        )

        if switch_type == "power":
            mock_api.assert_any_call(
                METHODS.MACHINE_DEVICE_POWER_POST_DEVICE.value,
                device=switch.split("_")[1],
                action="on",
            )
        elif switch_type == "pin":
            mock_api.assert_any_call(
                METHODS.PRINTER_GCODE_SCRIPT.value,
                script=f"SET_PIN PIN={switch.split('_')[3]} VALUE=1",
            )


# test switches
@pytest.mark.parametrize(
    "switch, switch_type",
    [
        ("mainsail_light", "power"),
        ("mainsail_printer", "power"),
        ("mainsail_output_pin_digital", "pin"),
    ],
)
async def test_switch_turn_off(hass, switch, switch_type, get_default_api_response):
    """Test."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value={**get_default_api_response},
    ) as mock_api:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_OFF,
            {
                ATTR_ENTITY_ID: f"switch.{switch}",
            },
            blocking=True,
        )

        if switch_type == "power":
            mock_api.assert_any_call(
                METHODS.MACHINE_DEVICE_POWER_POST_DEVICE.value,
                device=switch.split("_")[1],
                action="off",
            )
        elif switch_type == "pin":
            mock_api.assert_any_call(
                METHODS.PRINTER_GCODE_SCRIPT.value,
                script=f"SET_PIN PIN={switch.split('_')[3]} VALUE=0",
            )


async def test_power_devices_missing_key(hass, get_default_api_response):
    """Missing 'devices' key (e.g. Moonraker offline) must not crash setup."""
    response_without_devices = {**get_default_api_response}
    response_without_devices.pop("devices", None)

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value=response_without_devices,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert config_entry.state.value == "loaded"
    assert hass.states.get("switch.mainsail_printer") is None


async def test_power_device_missing_from_coordinator_data(hass, get_power_devices):
    """Power state going missing after setup marks the switch unavailable, not crashed."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("switch.mainsail_printer")
    assert state is not None
    assert state.state != STATE_UNAVAILABLE

    get_power_devices["devices"] = []
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value={"devices": []},
    ):
        coordinator = hass.data[DOMAIN][config_entry.entry_id]
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    state = hass.states.get("switch.mainsail_printer")
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


async def test_output_pin_config_missing_skips_entity(hass, get_data):
    """An output pin with unknown config must be skipped, not guessed as digital."""
    get_data["status"]["configfile"]["settings"].pop("output_pin digital", None)

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("switch.mainsail_output_pin_digital") is None


async def test_output_pin_unavailable_while_value_missing(hass, get_data):
    """A digital output pin is unavailable while its value is missing."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][config_entry.entry_id]
    entity_id = "switch.mainsail_output_pin_digital"

    saved = get_data["status"].pop("output_pin digital")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    get_data["status"]["output_pin digital"] = saved
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "on"


async def test_power_device_missing_status(hass, get_power_devices):
    """A power device without a status is unavailable."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][config_entry.entry_id]

    get_power_devices["devices"][0].pop("status")
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("switch.mainsail_printer").state == STATE_UNAVAILABLE


def _u1_call_method(
    get_default_api_response,
    u1=True,
    fail_monitor=False,
    webcams=(),
    fail_webcams=False,
):
    """Answer like a Snapmaker U1, or like another printer when u1 is False."""

    def _call_method(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return {"error": "not configured"}
        if method == "server.webcams.list" and fail_webcams:
            raise TimeoutError
        if method == "server.webcams.list":
            return {"webcams": list(webcams)}
        if method == "camera.start_monitor" and fail_monitor:
            raise TimeoutError
        if method == "camera.start_monitor":
            return {"state": "success", "url": "/files/camera/monitor.jpg"}
        response = {**get_default_api_response}
        if (
            u1
            and method == "printer.objects.query"
            and "print_task_config" in kwargs.get("objects", {})
        ):
            response["status"] = {
                **get_default_api_response["status"],
                "print_task_config": {"filament_color_rgba": ["FFFFFFFF"] * 4},
            }
        return response

    return _call_method


async def _setup(hass, options=None):
    config_entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, options=options or {}, entry_id="test"
    )
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


def _monitor_calls(mock_api):
    return [c for c in mock_api.call_args_list if c.args[0] == "camera.start_monitor"]


async def test_camera_live_view_switch(hass, get_default_api_response):
    """The U1 camera live view switch repeats camera.start_monitor while on."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response),
    ) as mock_api:
        await _setup(hass)
        assert hass.states.get("switch.mainsail_camera_live_view").state == "off"
        assert not _monitor_calls(mock_api)

        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: "switch.mainsail_camera_live_view"},
            blocking=True,
        )
        assert hass.states.get("switch.mainsail_camera_live_view").state == "on"
        assert _monitor_calls(mock_api)[0].kwargs == {"domain": "lan", "interval": 0}

        # Turning it on again does not start a second keep-alive.
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: "switch.mainsail_camera_live_view"},
            blocking=True,
        )
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done()
        assert len(_monitor_calls(mock_api)) == 3

        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_OFF,
            {ATTR_ENTITY_ID: "switch.mainsail_camera_live_view"},
            blocking=True,
        )
        assert hass.states.get("switch.mainsail_camera_live_view").state == "off"
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=200))
        await hass.async_block_till_done()
        assert len(_monitor_calls(mock_api)) == 3


async def test_camera_live_view_keep_alive_failure(hass, get_default_api_response):
    """A failed keep-alive leaves the switch on and tries again later."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response),
    ):
        config_entry = await _setup(hass)
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: "switch.mainsail_camera_live_view"},
            blocking=True,
        )
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response, fail_monitor=True),
    ) as mock_api:
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done()
        assert _monitor_calls(mock_api)
        assert hass.states.get("switch.mainsail_camera_live_view").state == "on"

        # Unloading while on stops the keep-alive.
        assert await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()
        calls = len(_monitor_calls(mock_api))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=200))
        await hass.async_block_till_done()
        assert len(_monitor_calls(mock_api)) == calls


async def test_camera_live_view_switch_only_on_u1(hass, get_default_api_response):
    """Other printers get no camera live view switch."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response, u1=False),
    ):
        await _setup(hass)
    assert hass.states.get("switch.mainsail_camera_live_view") is None


async def test_camera_live_view_switch_with_listed_webcam(
    hass, get_default_api_response
):
    """A U1 whose listed webcam is not the stock camera gets no switch."""
    webcam = {"name": "webcam", "service": "webrtc-camerastreamer"}
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(
            get_default_api_response,
            webcams=[{**webcam, "snapshot_url": "/webcam/snapshot.jpg"}],
        ),
    ):
        await _setup(hass)
    assert hass.states.get("switch.mainsail_camera_live_view") is None


async def test_camera_live_view_switch_with_listed_stock_camera(
    hass, get_default_api_response
):
    """A listed webcam that shows the stock camera picture keeps the switch."""
    webcam = {
        "name": "U1",
        "service": "mjpegstreamer-adaptive",
        "snapshot_url": "/server/files/camera/monitor.jpg?t=1",
    }
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response, webcams=[webcam]),
    ):
        await _setup(hass)
    assert hass.states.get("switch.mainsail_camera_live_view") is not None


@pytest.mark.parametrize(
    ("snapshot_url", "has_switch"),
    [("/server/files/camera/monitor.jpg", True), ("/webcam/snapshot.jpg", False)],
)
async def test_camera_live_view_switch_with_configured_camera(
    hass, get_default_api_response, snapshot_url, has_switch
):
    """A camera set in the options keeps the switch only if it is the stock one."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response),
    ):
        await _setup(
            hass,
            options={
                "camera_stream_url": "/webcam/stream",
                "camera_snapshot_url": snapshot_url,
            },
        )
    state = hass.states.get("switch.mainsail_camera_live_view")
    assert (state is not None) == has_switch


async def test_camera_live_view_switch_when_webcams_fail(
    hass, get_default_api_response
):
    """If the webcam list cannot be read, the stock camera is shown, with the switch."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response, fail_webcams=True),
    ):
        await _setup(hass)
    assert hass.states.get("switch.mainsail_camera_live_view") is not None


@pytest.mark.parametrize("last_state", [STATE_ON, STATE_UNAVAILABLE])
async def test_camera_live_view_switch_restored_on(
    hass, get_default_api_response, last_state
):
    """A switch on before a restart is on again, even if the printer was offline."""
    mock_restore_cache_with_extra_data(
        hass,
        [(State("switch.mainsail_camera_live_view", last_state), {"is_on": True})],
    )
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response),
    ) as mock_api:
        await _setup(hass)
        assert hass.states.get("switch.mainsail_camera_live_view").state == STATE_ON
        assert len(_monitor_calls(mock_api)) == 1
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done()
        assert len(_monitor_calls(mock_api)) == 2


async def test_camera_live_view_switch_saves_is_on(hass, get_default_api_response):
    """The switch saves whether it is on, whatever state it shows."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response),
    ):
        await _setup(hass)
        entity = hass.data["entity_components"]["switch"].get_entity(
            "switch.mainsail_camera_live_view"
        )
        assert entity.extra_restore_state_data.as_dict() == {"is_on": False}
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: "switch.mainsail_camera_live_view"},
            blocking=True,
        )
        assert entity.extra_restore_state_data.as_dict() == {"is_on": True}


async def test_u1_detection_queried_once(hass, get_default_api_response):
    """The sensor, camera and switch platforms share one U1 detection query."""
    fetch = MoonrakerDataUpdateCoordinator.async_fetch_data
    with (
        patch(
            "moonraker_api.MoonrakerClient.call_method",
            side_effect=_u1_call_method(get_default_api_response),
        ),
        patch.object(
            MoonrakerDataUpdateCoordinator,
            "async_fetch_data",
            autospec=True,
            side_effect=fetch,
        ) as mock_fetch,
    ):
        await _setup(hass)
    queries = [
        c
        for c in mock_fetch.call_args_list
        if c.args[1] == METHODS.PRINTER_OBJECTS_QUERY
        and list(c.args[2].get("objects", {})) == ["print_task_config"]
    ]
    assert len(queries) == 1
    assert hass.states.get("switch.mainsail_camera_live_view") is not None
