"""Base class entity for Moonraker."""

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class BaseMoonrakerEntity(CoordinatorEntity):
    """Base class entity for Moonraker."""

    def __init__(self, coordinator, config_entry):
        """Init."""
        super().__init__(coordinator)
        self.config_entry = config_entry
        self.api_device_name = coordinator.api_device_name

    @property
    def device_info(self):
        """Entity device info."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.config_entry.entry_id)},
            name=self.api_device_name,
            model=DOMAIN,
            manufacturer=DOMAIN,
        )


class PrintFileListEntity(BaseMoonrakerEntity):
    """Entity showing the print files, which stays available while the printer is off.

    It shows the list last read from the printer, so it is available once the
    list has been read once, and changes when the list does.
    """

    @property
    def available(self) -> bool:
        """Return True once the print files have been listed."""
        return self.coordinator.files.updated is not None

    async def async_added_to_hass(self) -> None:
        """Follow changes to the list."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.files.async_add_listener(self._handle_file_list_update)
        )

    @callback
    def _handle_file_list_update(self) -> None:
        self.async_write_ha_state()
