"""Switch platform for Moonraker integration."""

from dataclasses import dataclass
from datetime import timedelta
import logging

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.restore_state import RestoredExtraData, RestoreEntity

from .const import (
    CONF_OPTION_CAMERA_SNAPSHOT,
    CONF_OPTION_CAMERA_STREAM,
    DOMAIN,
    METHODS,
    U1_CAMERA_MONITOR_INTERVAL,
    U1_CAMERA_SNAPSHOT_URL,
)
from .entity import BaseMoonrakerEntity
from custom_components.moonraker.__init__ import MoonrakerDataUpdateCoordinator


_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class MoonrakerSwitchSensorDescription(SwitchEntityDescription):
    """Class describing Mookraker binary_sensor entities."""

    sensor_name: str | None = None
    icon: str | None = None
    subscriptions: list | None = None


async def async_setup_entry(hass, entry, async_add_devices):
    """Set up the switch platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    await async_setup_power_device(coordinator, entry, async_add_devices)
    await async_setup_output_pin(coordinator, entry, async_add_devices)
    if await _async_uses_u1_stock_camera(coordinator, entry):
        async_add_devices([MoonrakerCameraLiveViewSwitch(coordinator, entry)])


async def _async_uses_u1_stock_camera(coordinator, entry) -> bool:
    """Return True if a camera shows the U1 stock camera picture.

    The camera platform shows it when the webcam list is empty; a listed or
    configured webcam can also point at it.
    """
    if not await coordinator.async_is_snapmaker_u1():
        return False
    if entry.options.get(CONF_OPTION_CAMERA_STREAM):
        snapshot_urls = [entry.options.get(CONF_OPTION_CAMERA_SNAPSHOT)]
    else:
        try:
            webcams = (await coordinator.async_fetch_data(METHODS.SERVER_WEBCAMS_LIST))[
                "webcams"
            ]
        except Exception:
            webcams = []
        if not webcams:
            return True
        snapshot_urls = [webcam.get("snapshot_url") for webcam in webcams]
    return any(
        url and url.split("?")[0].endswith(U1_CAMERA_SNAPSHOT_URL)
        for url in snapshot_urls
    )


async def _power_device_updater(coordinator):
    return {
        "power_devices": await coordinator.async_fetch_data(
            METHODS.MACHINE_DEVICE_POWER_DEVICES
        )
    }


async def async_setup_output_pin(coordinator, entry, async_add_entities):
    """Set optional switch platform for non-PWM output pins."""

    object_list = await coordinator.async_get_printer_objects_list()

    settings = await coordinator.async_get_config_settings()

    config_settings = (
        settings.get("status", {}).get("configfile", {}).get("settings", {})
    )

    switches = []

    for obj in object_list.get("objects", []):
        if not obj.startswith("output_pin "):
            continue

        output_pin_config = config_settings.get(obj.lower())

        if not output_pin_config:
            continue

        if output_pin_config.get("pwm", False):
            continue

        desc = MoonrakerSwitchSensorDescription(
            key=obj,
            sensor_name=obj,
            name=obj.replace("_", " ").title(),
            icon="mdi:switch",
            subscriptions=[(obj, "value")],
        )
        switches.append(desc)

    coordinator.load_sensor_data(switches)
    await coordinator.async_refresh_new_data()
    async_add_entities(
        [MoonrakerDigitalOutputPin(coordinator, entry, desc) for desc in switches]
    )


async def async_setup_power_device(coordinator, entry, async_add_entities):
    """Set optional binary sensor platform."""

    power_devices = await coordinator.async_fetch_data(
        METHODS.MACHINE_DEVICE_POWER_DEVICES
    )
    if power_devices.get("error"):
        return

    coordinator.add_data_updater(_power_device_updater)

    sensors = []
    for device in power_devices.get("devices", []):
        desc = MoonrakerSwitchSensorDescription(
            key=device["device"],
            sensor_name=device["device"],
            name=device["device"].replace("_", " ").title(),
            icon="mdi:power",
            subscriptions=[],
        )
        sensors.append(desc)

    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities(
        [MoonrakerPowerDeviceSwitchSensor(coordinator, entry, desc) for desc in sensors]
    )


class MoonrakerSwitchSensor(BaseMoonrakerEntity, SwitchEntity):
    """Moonraker switch class."""

    def __init__(
        self,
        coordinator,
        entry,
        description,
    ) -> None:
        """Initialize the switch class."""
        super().__init__(coordinator, entry)
        self.entity_description = description
        self.sensor_name = description.sensor_name
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_name = description.name
        self._attr_has_entity_name = True
        self._attr_icon = description.icon
        self.coordinator: MoonrakerDataUpdateCoordinator = coordinator


class MoonrakerPowerDeviceSwitchSensor(MoonrakerSwitchSensor):
    """Moonraker power device switch class."""

    @property
    def available(self) -> bool:
        """Return True if last update succeeded and the device's power state is known."""
        devices = self.coordinator.data.get("power_devices", {}).get("devices", [])
        return super().available and any(
            device["device"] == self.sensor_name and "status" in device
            for device in devices
        )

    @property
    def is_on(self) -> bool:
        """Return true if the switch is on."""
        current_state = False
        devices = self.coordinator.data.get("power_devices", {}).get("devices", [])
        for device in devices:
            if device["device"] == self.sensor_name:
                current_state = device["status"] == "on"
        return current_state

    async def async_turn_on(self, **kwargs) -> None:
        """Turn on the switch."""
        await self.coordinator.async_send_data(
            METHODS.MACHINE_DEVICE_POWER_POST_DEVICE,
            {"device": self.sensor_name, "action": "on"},
        )
        await self.coordinator.async_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        """Turn off the switch."""
        await self.coordinator.async_send_data(
            METHODS.MACHINE_DEVICE_POWER_POST_DEVICE,
            {"device": self.sensor_name, "action": "off"},
        )
        await self.coordinator.async_refresh()


class MoonrakerDigitalOutputPin(MoonrakerSwitchSensor):
    """Moonraker power device switch class."""

    def __init__(self, coordinator, entry, description) -> None:
        """Init."""
        super().__init__(coordinator, entry, description)
        self.pin = description.sensor_name.replace("output_pin ", "")

    @property
    def available(self) -> bool:
        """Return True if last update succeeded and the pin's value is known."""
        status = self.coordinator.data.get("status", {}).get(self.sensor_name)
        return super().available and isinstance(status, dict) and "value" in status

    @property
    def is_on(self) -> bool:
        """Return true if the switch is on."""
        return self.coordinator.data["status"][self.sensor_name]["value"] == 1

    async def async_turn_on(self, **kwargs) -> None:
        """Turn on the switch."""
        await self.coordinator.async_send_data(
            METHODS.PRINTER_GCODE_SCRIPT,
            {"script": f"SET_PIN PIN={self.pin} VALUE=1"},
        )
        await self.coordinator.async_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        """Turn off the switch."""
        await self.coordinator.async_send_data(
            METHODS.PRINTER_GCODE_SCRIPT,
            {"script": f"SET_PIN PIN={self.pin} VALUE=0"},
        )
        await self.coordinator.async_refresh()


class MoonrakerCameraLiveViewSwitch(BaseMoonrakerEntity, SwitchEntity, RestoreEntity):
    """Keep the Snapmaker U1 camera picture live.

    The stock firmware renews its camera picture only while a client repeats
    camera.start_monitor, and stops the camera 6 minutes after the last call.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "camera_live_view"
    _attr_icon = "mdi:cctv"

    def __init__(self, coordinator, entry) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_camera_live_view"
        self._cancel_keep_alive = None

    @property
    def is_on(self) -> bool:
        """Return true while the camera is kept live."""
        return self._cancel_keep_alive is not None

    async def _async_start_monitor(self) -> None:
        await self.coordinator.async_send_data(
            METHODS.SNAPMAKER_CAMERA_START_MONITOR, {"domain": "lan", "interval": 0}
        )

    async def _async_keep_alive(self, _now) -> None:
        try:
            await self._async_start_monitor()
        except HomeAssistantError as error:
            _LOGGER.debug("Could not keep the camera live: %s", error)

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Save is_on: the saved state is unavailable while the printer is offline."""
        return RestoredExtraData({"is_on": self.is_on})

    async def async_added_to_hass(self) -> None:
        """Turn back on if the switch was on before a restart or reload."""
        await super().async_added_to_hass()
        last_data = await self.async_get_last_extra_data()
        if last_data is not None and last_data.as_dict().get("is_on"):
            self._start_keep_alive()
            await self._async_keep_alive(None)
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs) -> None:
        """Start the camera and keep it live."""
        await self._async_start_monitor()
        self._start_keep_alive()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        """Stop keeping the camera live; the printer turns it off by itself."""
        self._stop_keep_alive()
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        """Stop the keep-alive when the entity is removed."""
        self._stop_keep_alive()
        await super().async_will_remove_from_hass()

    def _start_keep_alive(self) -> None:
        if self._cancel_keep_alive is None:
            self._cancel_keep_alive = async_track_time_interval(
                self.hass,
                self._async_keep_alive,
                timedelta(seconds=U1_CAMERA_MONITOR_INTERVAL),
            )

    def _stop_keep_alive(self) -> None:
        if self._cancel_keep_alive is not None:
            self._cancel_keep_alive()
            self._cancel_keep_alive = None
