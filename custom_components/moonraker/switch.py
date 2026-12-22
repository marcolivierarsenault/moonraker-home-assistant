"""Switch platform for Moonraker integration."""

from dataclasses import dataclass
from datetime import timedelta
import logging

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import UpdateFailed

from .const import DOMAIN, METHODS, U1_CAMERA_MONITOR_INTERVAL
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
    if await coordinator.async_is_snapmaker_u1():
        async_add_devices([MoonrakerCameraLiveViewSwitch(coordinator, entry)])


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


class MoonrakerCameraLiveViewSwitch(BaseMoonrakerEntity, SwitchEntity):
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
        except (HomeAssistantError, UpdateFailed) as error:
            _LOGGER.debug("Could not keep the camera live: %s", error)

    async def async_turn_on(self, **kwargs) -> None:
        """Start the camera and keep it live."""
        await self._async_start_monitor()
        if self._cancel_keep_alive is None:
            self._cancel_keep_alive = async_track_time_interval(
                self.hass,
                self._async_keep_alive,
                timedelta(seconds=U1_CAMERA_MONITOR_INTERVAL),
            )
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        """Stop keeping the camera live; the printer turns it off by itself."""
        self._stop_keep_alive()
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        """Stop the keep-alive when the entity is removed."""
        self._stop_keep_alive()
        await super().async_will_remove_from_hass()

    def _stop_keep_alive(self) -> None:
        if self._cancel_keep_alive is not None:
            self._cancel_keep_alive()
            self._cancel_keep_alive = None
