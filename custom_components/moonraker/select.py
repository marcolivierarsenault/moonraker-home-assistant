"""Select platform for Moonraker integration."""

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .entity import PrintFileListEntity


async def async_setup_entry(hass, entry, async_add_entities):
    """Set select platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([PrintFileSelect(coordinator, entry)])


class PrintFileSelect(PrintFileListEntity, SelectEntity, RestoreEntity):
    """Choose one of the print files, for example to start it from an automation.

    Choosing a file only remembers it; the moonraker.start_print action starts
    it.
    """

    def __init__(self, coordinator, entry):
        """Init."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_print_file"
        self._attr_name = "Print File"
        self._attr_has_entity_name = True
        self._attr_icon = "mdi:file-document-outline"
        self._chosen: str | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the file chosen before Home Assistant restarted."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            self._chosen = last_state.state

    @property
    def options(self) -> list[str]:
        """Return the print files, newest first."""
        return self.coordinator.files.filenames

    @property
    def current_option(self) -> str | None:
        """Return the chosen file, while it is still on the printer."""
        if self._chosen in self.coordinator.files.filenames:
            return self._chosen
        return None

    async def async_select_option(self, option: str) -> None:
        """Remember the chosen file."""
        self._chosen = option
        self.async_write_ha_state()
