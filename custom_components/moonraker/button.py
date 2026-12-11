"""Button platform for Moonraker integration."""

from collections.abc import Callable
from dataclasses import dataclass


from homeassistant.components.button import ButtonEntity, ButtonEntityDescription

from .const import DOMAIN, METHODS
from .entity import BaseMoonrakerEntity


@dataclass(frozen=True)
class MoonrakerButtonDescription(ButtonEntityDescription):
    """Class describing Mookraker button entities."""

    press_fn: Callable | None = None
    macro_object: str | None = None
    button_name: str | None = None
    icon: str | None = None
    unit: str | None = None
    device_class: str | None = None
    entity_registry_enabled_default: bool = False


BUTTONS: tuple[MoonrakerButtonDescription, ...] = (
    MoonrakerButtonDescription(
        key="emergency_stop",
        name="Emergency Stop",
        translation_key="emergency_stop",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_EMERGENCY_STOP
        ),
        icon="mdi:alert-octagon-outline",
        entity_registry_enabled_default=True,
    ),
    MoonrakerButtonDescription(
        key="pause_print",
        name="Pause Print",
        translation_key="pause_print",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_PRINT_PAUSE
        ),
        icon="mdi:pause",
        entity_registry_enabled_default=True,
    ),
    MoonrakerButtonDescription(
        key="resume_print",
        name="Resume Print",
        translation_key="resume_print",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_PRINT_RESUME
        ),
        icon="mdi:play",
        entity_registry_enabled_default=True,
    ),
    MoonrakerButtonDescription(
        key="cancel_print",
        name="Cancel Print",
        translation_key="cancel_print",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_PRINT_CANCEL
        ),
        icon="mdi:stop",
        entity_registry_enabled_default=True,
    ),
    MoonrakerButtonDescription(
        key="server_restart",
        name="Server Restart",
        translation_key="server_restart",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.SERVER_RESTART
        ),
        icon="mdi:restart",
    ),
    MoonrakerButtonDescription(
        key="host_restart",
        name="Host Restart",
        translation_key="host_restart",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.HOST_RESTART
        ),
        icon="mdi:restart",
    ),
    MoonrakerButtonDescription(
        key="firmware_restart",
        name="Firmware Restart",
        translation_key="firmware_restart",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_FIRMWARE_RESTART
        ),
        icon="mdi:restart",
    ),
    MoonrakerButtonDescription(
        key="host_shutdown",
        name="Host Shutdown",
        translation_key="host_shutdown",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.HOST_SHUTDOWN
        ),
        icon="mdi:restart",
    ),
    MoonrakerButtonDescription(
        key="machine_update_refresh",
        name="Machine Update Refresh",
        translation_key="machine_update_refresh",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.MACHINE_UPDATE_REFRESH
        ),
        icon="mdi:refresh",
    ),
    MoonrakerButtonDescription(
        key="reset_totals",
        name="Reset Totals",
        translation_key="reset_totals",
        entity_registry_enabled_default=False,
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.SERVER_HISTORY_RESET_TOTALS
        ),
        icon="mdi:history",
    ),
    MoonrakerButtonDescription(
        key="start_print_from_queue",
        name="Start Print from Queue",
        translation_key="start_print_from_queue",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.SERVER_JOB_QUEUE_START
        ),
        icon="mdi:playlist-play",
    ),
    MoonrakerButtonDescription(
        key="home_x_axis",
        name="Home X Axis",
        translation_key="home_x_axis",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_GCODE_SCRIPT, {"script": "G28 X"}
        ),
        icon="mdi:axis-x-arrow",
        entity_registry_enabled_default=True,
    ),
    MoonrakerButtonDescription(
        key="home_y_axis",
        name="Home Y Axis",
        translation_key="home_y_axis",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_GCODE_SCRIPT, {"script": "G28 Y"}
        ),
        icon="mdi:axis-y-arrow",
        entity_registry_enabled_default=True,
    ),
    MoonrakerButtonDescription(
        key="home_z_axis",
        name="Home Z Axis",
        translation_key="home_z_axis",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_GCODE_SCRIPT, {"script": "G28 Z"}
        ),
        icon="mdi:axis-z-arrow",
        entity_registry_enabled_default=True,
    ),
    MoonrakerButtonDescription(
        key="home_all_axes",
        name="Home All Axes",
        translation_key="home_all_axes",
        press_fn=lambda button: button.coordinator.async_send_data(
            METHODS.PRINTER_GCODE_SCRIPT, {"script": "G28"}
        ),
        icon="mdi:axis-arrow",
        entity_registry_enabled_default=True,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Set sensor platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    await async_setup_basic_buttons(coordinator, entry, async_add_entities)
    await async_setup_macros(coordinator, entry, async_add_entities)
    await async_setup_services(coordinator, entry, async_add_entities)


async def async_setup_basic_buttons(coordinator, entry, async_add_entities):
    """Set optional button platform."""
    async_add_entities([MoonrakerButton(coordinator, entry, desc) for desc in BUTTONS])


def _macro_name(cmd: str) -> str:
    """Return the button name for a G-code command.

    Klipper hides commands that start with an underscore. Their names keep
    the leading underscores and get a "(Hidden)" suffix, so they can't take
    the same name (and entity ID) as a public command such as
    BED_MESH_CALIBRATE and _BED_MESH_CALIBRATE.
    """
    key, placeholders = _macro_translation(cmd)
    if key == "hidden_macro":
        return f"Macro {placeholders['name']} (Hidden)"
    return f"Macro {placeholders['name']}"


def _macro_translation(cmd: str) -> tuple[str, dict[str, str]]:
    """Return the translation key and placeholders of a macro button name."""
    words = " ".join(part for part in cmd.lower().split("_") if part).title()
    if cmd.startswith("_"):
        prefix = "_" * (len(cmd) - len(cmd.lstrip("_")))
        return "hidden_macro", {"name": f"{prefix}{words}"}
    return "macro", {"name": words}


async def async_setup_macros(coordinator, entry, async_add_entities):
    """Set optional button platform."""
    cmds = await coordinator.async_fetch_data(METHODS.PRINTER_GCODE_HELP)
    object_list = await coordinator.async_get_printer_objects_list()
    object_names = (
        set(object_list.get("objects", [])) if isinstance(object_list, dict) else set()
    )
    macro_objects = {obj for obj in object_names if obj.startswith("gcode_macro ")}

    macros = []
    added_macro_objects = False
    for cmd, desc in cmds.items():
        enable_by_default = False
        macro_object = None
        if desc == "G-Code macro":
            enable_by_default = False
        candidate_object = f"gcode_macro {cmd}"
        if candidate_object in macro_objects or (
            not macro_objects and desc == "G-Code macro"
        ):
            macro_object = candidate_object
            coordinator.add_query_objects(macro_object, None)
            added_macro_objects = True

        translation_key, translation_placeholders = _macro_translation(cmd)
        macros.append(
            MoonrakerButtonDescription(
                key=cmd,
                name=_macro_name(cmd),
                translation_key=translation_key,
                translation_placeholders=translation_placeholders,
                press_fn=lambda button: button.coordinator.async_send_data(
                    METHODS.PRINTER_GCODE_SCRIPT, {"script": button.invoke_name}
                ),
                icon="mdi:play",
                entity_registry_enabled_default=enable_by_default,
                macro_object=macro_object,
            )
        )

    async_add_entities([MoonrakerButton(coordinator, entry, desc) for desc in macros])
    if added_macro_objects:
        await coordinator.async_refresh_new_data()


async def async_setup_services(coordinator, entry, async_add_entities):
    """Create Start, Stop, and Restart buttons for all allowed services."""
    system_info = await coordinator.async_get_system_info()
    available_services = system_info.get("system_info", {}).get(
        "available_services", []
    )

    service_buttons = []

    for service in available_services:
        # Stop button
        service_buttons.append(
            MoonrakerButtonDescription(
                key=f"stop_{service.lower()}",
                name=f"Stop {service}",
                translation_key="stop_service",
                translation_placeholders={"service": service},
                press_fn=lambda button, svc=service: button.coordinator.async_send_data(
                    METHODS.MACHINE_SERVICES_STOP, {"service": svc}
                ),
                icon="mdi:stop-circle-outline",
                entity_registry_visible_default=False,
            )
        )

        # Start button
        service_buttons.append(
            MoonrakerButtonDescription(
                key=f"start_{service.lower()}",
                name=f"Start {service}",
                translation_key="start_service",
                translation_placeholders={"service": service},
                press_fn=lambda button, svc=service: button.coordinator.async_send_data(
                    METHODS.MACHINE_SERVICES_START, {"service": svc}
                ),
                icon="mdi:play-circle-outline",
                entity_registry_visible_default=False,
            )
        )

        # Restart button
        service_buttons.append(
            MoonrakerButtonDescription(
                key=f"restart_{service.lower()}",
                name=f"Restart {service}",
                translation_key="restart_service",
                translation_placeholders={"service": service},
                press_fn=lambda button, svc=service: button.coordinator.async_send_data(
                    METHODS.MACHINE_SERVICES_RESTART, {"service": svc}
                ),
                icon="mdi:restart",
                entity_registry_visible_default=False,
            )
        )

    async_add_entities(
        [MoonrakerButton(coordinator, entry, desc) for desc in service_buttons]
    )


class MoonrakerButton(BaseMoonrakerEntity, ButtonEntity):
    """MoonrakerSensor Sensor class."""

    def __init__(self, coordinator, entry, description):
        """Intit."""
        super().__init__(coordinator, entry)
        self.coordinator = coordinator
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_has_entity_name = True
        self.entity_description = description
        self._attr_icon = description.icon
        self.invoke_name = description.key
        self.press_fn = description.press_fn
        self.macro_object = description.macro_object

    async def async_press(self) -> None:
        """Press the button."""
        await self.press_fn(self)

    @property
    def extra_state_attributes(self):
        """Return macro variables as entity attributes."""
        if not self.macro_object:
            return None
        status = self.coordinator.data.get("status") or {}
        macro_values = status.get(self.macro_object)
        if not isinstance(macro_values, dict) or not macro_values:
            return None
        return dict(macro_values)
