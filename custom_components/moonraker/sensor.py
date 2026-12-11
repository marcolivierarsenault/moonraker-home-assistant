"""Sensor platform for Moonraker integration."""

import math
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    UnitOfLength,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import UpdateFailed

from . import qidi_box
from .const import (
    DOMAIN,
    METHODS,
    OBJ,
    PRINTERSTATES,
    PRINTSTATES,
    U1_PRINT_TASK_CONFIG,
    U1_FILAMENT_ATTRIBUTES,
)
from .entity import BaseMoonrakerEntity

_LOGGER = logging.getLogger(__name__)

IDLE_TIMEOUT_STATE_OPTIONS = (
    "Printing",
    "Ready",
    "Idle",
    "Standby",
    "Paused",
    "Complete",
)
IDLE_TIMEOUT_STATE_MAP = {
    option.casefold(): option for option in IDLE_TIMEOUT_STATE_OPTIONS
}


@dataclass(frozen=True)
class MoonrakerSensorDescription(SensorEntityDescription):
    """Class describing Mookraker sensor entities."""

    value_fn: Callable = lambda sensor: None
    sensor_name: str | None = None
    status_key: str | None = None
    icon: str | None = None
    unit: str | None = None
    device_class: str | None = None
    subscriptions: list | None = None
    extra_state_fn: Callable = lambda sensor: None


SENSORS: tuple[MoonrakerSensorDescription, ...] = (
    MoonrakerSensorDescription(
        key="state",
        name="Printer State",
        translation_key="state",
        value_fn=lambda sensor: sensor.coordinator.data["printer.info"]["state"],
        device_class=SensorDeviceClass.ENUM,
        options=PRINTERSTATES.list(),
        subscriptions=[],
    ),
    MoonrakerSensorDescription(
        key="message",
        name="Printer Message",
        translation_key="message",
        value_fn=lambda sensor: sensor.coordinator.data["printer.info"][
            "state_message"
        ],
        subscriptions=[],
    ),
    MoonrakerSensorDescription(
        key="print_state",
        name="Current Print State",
        translation_key="print_state",
        value_fn=lambda sensor: sensor.coordinator.data["status"]["print_stats"][
            "state"
        ],
        device_class=SensorDeviceClass.ENUM,
        options=PRINTSTATES.list(),
        subscriptions=[("print_stats", "state")],
    ),
    MoonrakerSensorDescription(
        key="print_message",
        name="Current Print Message",
        translation_key="print_message",
        value_fn=lambda sensor: sensor.coordinator.data["status"]["print_stats"][
            "message"
        ],
        subscriptions=[("print_stats", "message")],
    ),
    MoonrakerSensorDescription(
        key="idle_timeout_state",
        name="Idle Timeout State",
        translation_key="idle_timeout_state",
        value_fn=lambda sensor: format_idle_timeout_state(sensor.coordinator.data),
        device_class=SensorDeviceClass.ENUM,
        options=list(IDLE_TIMEOUT_STATE_OPTIONS),
        subscriptions=[("idle_timeout", "state")],
    ),
    MoonrakerSensorDescription(
        key="display_message",
        name="Current Display Message",
        translation_key="display_message",
        value_fn=lambda sensor: (
            sensor.coordinator.data["status"]["display_status"]["message"]
            if sensor.coordinator.data["status"]["display_status"]["message"]
            is not None
            else ""
        ),
        subscriptions=[("display_status", "message")],
    ),
    MoonrakerSensorDescription(
        key="filename",
        name="Filename",
        translation_key="filename",
        value_fn=lambda sensor: sensor.empty_result_when_standby(
            sensor.coordinator.data["status"]["print_stats"]["filename"]
        ),
        subscriptions=[("print_stats", "filename")],
    ),
    MoonrakerSensorDescription(
        key="print_projected_total_duration",
        name="Print Projected Total Duration",
        translation_key="print_projected_total_duration",
        value_fn=lambda sensor: sensor.empty_result_when_not_printing(
            _seconds_to_hours(calculate_projected_total(sensor.coordinator.data))
        ),
        subscriptions=[
            ("print_stats", "total_duration"),
            ("display_status", "progress"),
            ("virtual_sdcard", "progress"),
        ],
        icon="mdi:timer",
        unit=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="print_time_left",
        name="Print Time Left",
        translation_key="print_time_left",
        value_fn=lambda sensor: sensor.empty_result_when_not_printing(
            _seconds_to_hours(calculate_time_left(sensor.coordinator.data))
        ),
        subscriptions=[
            ("print_stats", "print_duration"),
            ("display_status", "progress"),
            ("virtual_sdcard", "progress"),
        ],
        icon="mdi:timer",
        unit=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="print_eta",
        name="Print ETA",
        translation_key="print_eta",
        value_fn=lambda sensor: calculate_eta(sensor.coordinator.data),
        subscriptions=[
            ("print_stats", "print_duration"),
            ("display_status", "progress"),
            ("virtual_sdcard", "progress"),
        ],
        icon="mdi:timer",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    MoonrakerSensorDescription(
        key="slicer_print_duration_estimate",
        name="Slicer Print Duration Estimate",
        translation_key="slicer_print_duration_estimate",
        value_fn=lambda sensor: sensor.empty_result_when_not_printing(
            max(0, sensor.coordinator.data["estimated_time"] / 3600)
        ),
        subscriptions=[],
        icon="mdi:timer",
        device_class=SensorDeviceClass.DURATION,
        unit=UnitOfTime.HOURS,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="slicer_print_time_left_estimate",
        name="Slicer Print Time Left Estimate",
        translation_key="slicer_print_time_left_estimate",
        value_fn=lambda sensor: sensor.empty_result_when_not_printing(
            (
                sensor.coordinator.data["estimated_time"]
                - sensor.coordinator.data["status"]["print_stats"]["print_duration"]
            )
            / 3600
            if sensor.coordinator.data["estimated_time"] > 0
            else 0
        ),
        subscriptions=[("print_stats", "print_duration")],
        icon="mdi:timer",
        device_class=SensorDeviceClass.DURATION,
        unit=UnitOfTime.HOURS,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="print_duration",
        name="Print Duration",
        translation_key="print_duration",
        value_fn=lambda sensor: sensor.empty_result_when_standby(
            sensor.coordinator.data["status"]["print_stats"]["print_duration"] / 60,
        ),
        subscriptions=[("print_stats", "print_duration")],
        icon="mdi:timer",
        unit=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="filament_used",
        name="Filament Used",
        translation_key="filament_used",
        value_fn=lambda sensor: sensor.empty_result_when_standby(
            sensor.coordinator.data["status"]["print_stats"]["filament_used"] / 1000,
        ),
        subscriptions=[("print_stats", "filament_used")],
        icon="mdi:tape-measure",
        unit=UnitOfLength.METERS,
        suggested_display_precision=3,
    ),
    MoonrakerSensorDescription(
        key="progress",
        name="Progress",
        translation_key="progress",
        value_fn=lambda sensor: sensor.empty_result_when_not_printing(
            calculate_print_progress(sensor.coordinator.data) * 100
        ),
        subscriptions=[
            ("display_status", "progress"),
            ("virtual_sdcard", "progress"),
            ("virtual_sdcard", "file_position"),
            ("virtual_sdcard", "file_size"),
            ("virtual_sdcard", "plate_index"),
            ("print_stats", "plateindex"),
        ],
        icon="mdi:percent",
        unit=PERCENTAGE,
        suggested_display_precision=0,
    ),
    MoonrakerSensorDescription(
        key="print_speed",
        name="Print Speed",
        translation_key="print_speed",
        value_fn=lambda sensor: calculate_print_speed(sensor.coordinator.data),
        subscriptions=[("gcode_move", "speed"), ("motion_report", "live_velocity")],
        icon="mdi:speedometer",
        unit="mm/s",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    MoonrakerSensorDescription(
        key="total_layer",
        name="Total Layer",
        translation_key="total_layer",
        value_fn=lambda sensor: sensor.empty_result_when_not_printing(
            calculate_total_layer(sensor.coordinator.data)
        ),
        subscriptions=[
            ("print_stats", "info", "total_layer"),
            ("virtual_sdcard", "total_layer"),
        ],
        icon="mdi:layers-triple",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    MoonrakerSensorDescription(
        key="current_layer",
        name="Current Layer",
        translation_key="current_layer",
        value_fn=lambda sensor: calculate_current_layer(sensor.coordinator.data),
        subscriptions=[
            ("print_stats", "info", "current_layer"),
            ("virtual_sdcard", "current_layer"),
            ("toolhead", "position"),
        ],
        icon="mdi:layers-edit",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    MoonrakerSensorDescription(
        key="toolhead_position_x",
        name="Toolhead position X",
        translation_key="toolhead_position_x",
        value_fn=lambda sensor: sensor.coordinator.data["status"]["toolhead"][
            "position"
        ][0],
        subscriptions=[("toolhead", "position")],
        icon="mdi:axis-x-arrow",
        unit=UnitOfLength.MILLIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="toolhead_position_y",
        name="Toolhead position Y",
        translation_key="toolhead_position_y",
        value_fn=lambda sensor: sensor.coordinator.data["status"]["toolhead"][
            "position"
        ][1],
        subscriptions=[("toolhead", "position")],
        icon="mdi:axis-y-arrow",
        unit=UnitOfLength.MILLIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="toolhead_position_z",
        name="Toolhead position Z",
        translation_key="toolhead_position_z",
        value_fn=lambda sensor: sensor.coordinator.data["status"]["toolhead"][
            "position"
        ][2],
        subscriptions=[("toolhead", "position")],
        icon="mdi:axis-z-arrow",
        unit=UnitOfLength.MILLIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="object_height",
        name="Object Height",
        translation_key="object_height",
        value_fn=lambda sensor: sensor.empty_result_when_not_printing(
            sensor.coordinator.data["object_height"]
        ),
        subscriptions=[],
        icon="mdi:axis-z-arrow",
        device_class=SensorDeviceClass.DISTANCE,
        unit=UnitOfLength.MILLIMETERS,
    ),
    MoonrakerSensorDescription(
        key="sysload",
        name="System Load",
        translation_key="sysload",
        value_fn=lambda sensor: (
            sensor.coordinator.data["status"]["system_stats"]["sysload"] or 0
        ),
        subscriptions=[("system_stats", "sysload")],
        icon="mdi:cpu-64-bit",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    MoonrakerSensorDescription(
        key="memused",
        name="Memory Used",
        translation_key="memused",
        value_fn=lambda sensor: calculate_memory_used(sensor.coordinator.data) or 0.0,
        subscriptions=[("system_stats", "memavail")],
        icon="mdi:memory",
        state_class=SensorStateClass.MEASUREMENT,
        unit=PERCENTAGE,
        suggested_display_precision=1,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Set sensor platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    await async_setup_basic_sensor(coordinator, entry, async_add_entities)
    await async_setup_optional_sensors(coordinator, entry, async_add_entities)
    await async_setup_history_sensors(coordinator, entry, async_add_entities)
    await async_setup_machine_update_sensors(coordinator, entry, async_add_entities)
    await async_setup_queue_sensors(coordinator, entry, async_add_entities)
    await async_setup_spoolman_sensors(coordinator, entry, async_add_entities)
    await async_setup_u1_sensors(coordinator, entry, async_add_entities)
    await async_setup_qidi_box_sensors(coordinator, entry, async_add_entities)
    await async_setup_print_exception_sensor(coordinator, entry, async_add_entities)


async def _machine_system_info_updater(coordinator):
    system_info = await coordinator.async_get_system_info()
    return {"system_info": system_info.get("system_info", {})}


async def async_setup_basic_sensor(coordinator, entry, async_add_entities):
    """Set basic sensor platform."""
    coordinator.add_data_updater(_machine_system_info_updater)
    coordinator.load_sensor_data(SENSORS)
    async_add_entities([MoonrakerSensor(coordinator, entry, desc) for desc in SENSORS])


def _fan_sensor_descriptions(obj, key, name, fan_status, speed_suffix=""):
    """Build fan speed and, if reported, RPM sensor descriptions.

    fan_status is the fan's current status from the setup probe.
    speed_suffix is appended to the speed sensor's key and name only, so the
    RPM sensor is always <key>_rpm / <name> RPM.
    """
    descs = [
        MoonrakerSensorDescription(
            key=f"{key}_{speed_suffix.lower()}" if speed_suffix else key,
            status_key=obj,
            name=f"{name} {speed_suffix}" if speed_suffix else name,
            # Without a suffix the name is the fan's own Klipper name
            translation_key=(
                ("fan_speed" if obj == "fan" else "named_fan_speed")
                if speed_suffix
                else None
            ),
            translation_placeholders={"name": name},
            value_fn=lambda sensor: (
                sensor.coordinator.data["status"][sensor.status_key]["speed"] * 100
            ),
            subscriptions=[(obj, "speed")],
            icon="mdi:fan",
            unit=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=0,
        )
    ]

    if fan_status.get("rpm") is not None:
        descs.append(
            MoonrakerSensorDescription(
                key=f"{key}_rpm",
                status_key=obj,
                name=f"{name} RPM",
                translation_key="fan_rpm" if obj == "fan" else "named_fan_rpm",
                translation_placeholders={"name": name},
                value_fn=lambda sensor: sensor.coordinator.data["status"][
                    sensor.status_key
                ]["rpm"],
                subscriptions=[(obj, "rpm")],
                icon="mdi:fan",
                unit=REVOLUTIONS_PER_MINUTE,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=0,
            )
        )
    return descs


async def async_setup_optional_sensors(coordinator, entry, async_add_entities):
    """Set optional sensor platform."""

    temperature_keys = [
        "temperature_sensor",
        "temperature_fan",
        "temperature_probe",
        "tmc2240",
        "bme280",
        "htu21d",
        "lm75",
        "aht10",
        "aht20_f",
        "sht3x",
    ]
    environmental_keys = [
        "bme280",
        "htu21d",
        "aht10",
        "aht20_f",
        "sht3x",
    ]

    fan_keys = ["heater_fan", "controller_fan", "fan_generic", "chamber_fan"]

    sensors = []
    object_list = await coordinator.async_get_printer_objects_list()
    objects = set(object_list.get("objects", []))

    # Some sensors depend on what an object reports (fan RPM, pressure,
    # humidity, filament width). Query all of those objects at once rather
    # than one request per object.
    probe_kinds = {
        "fan",
        "temperature_fan",
        "hall_filament_width_sensor",
        *environmental_keys,
        *fan_keys,
    }
    probe_query = {
        obj: None
        for obj in objects
        if (obj.split(maxsplit=1) or [""])[0] in probe_kinds
    }
    probe_status = {}
    if probe_query:
        probe = await coordinator.async_fetch_data(
            METHODS.PRINTER_OBJECTS_QUERY, {OBJ: probe_query}, quiet=True
        )
        probe_status = probe.get("status") or {}

    # Build a set of names that already have a generic temperature_sensor <name>
    # This will be used to deduplicate sensors reported both as a generic temperature_sensor
    # and as a temperature sensor exposed via a klipper module (eg. BME280)
    generic_temp_names = set()
    for obj in objects:
        parts = obj.split(maxsplit=1)
        if len(parts) == 2 and parts[0] == "temperature_sensor":
            generic_temp_names.add(parts[1])

    for obj in object_list.get("objects", []):
        split_obj = obj.split()

        if not split_obj:
            continue
        if split_obj[0] in temperature_keys and len(split_obj) > 1:
            # If we already have a temperature_sensor <name>, don't also create a Temp entity
            # from bme280/aht10/etc for the same <name>.
            if not (
                split_obj[0] in environmental_keys
                and split_obj[1] in generic_temp_names
            ):
                desc = MoonrakerSensorDescription(
                    key=f"{split_obj[0]}_{split_obj[1]}",
                    status_key=obj,
                    name=split_obj[1].removesuffix("_temp").replace("_", " ").title()
                    + " Temp",
                    translation_key="named_temperature",
                    translation_placeholders={
                        "name": split_obj[1]
                        .removesuffix("_temp")
                        .replace("_", " ")
                        .title()
                    },
                    value_fn=lambda sensor: sensor.coordinator.data["status"][
                        sensor.status_key
                    ]["temperature"],
                    subscriptions=[(obj, "temperature")],
                    icon="mdi:thermometer",
                    unit=UnitOfTemperature.CELSIUS,
                    device_class=SensorDeviceClass.TEMPERATURE,
                    state_class=SensorStateClass.MEASUREMENT,
                    suggested_display_precision=2,
                )
                sensors.append(desc)

            if split_obj[0] in environmental_keys:
                env_status = probe_status.get(obj) or {}

                if "pressure" in env_status:
                    desc = MoonrakerSensorDescription(
                        key=f"{split_obj[0]}_{split_obj[1]}_pressure",
                        status_key=obj,
                        name=split_obj[1].replace("_", " ").title() + " Pressure",
                        translation_key="named_pressure",
                        translation_placeholders={
                            "name": split_obj[1].replace("_", " ").title()
                        },
                        value_fn=lambda sensor: sensor.coordinator.data["status"][
                            sensor.status_key
                        ]["pressure"],
                        subscriptions=[(obj, "pressure")],
                        icon="mdi:gauge",
                        unit=UnitOfPressure.HPA,
                        device_class=SensorDeviceClass.ATMOSPHERIC_PRESSURE,
                        state_class=SensorStateClass.MEASUREMENT,
                        suggested_display_precision=1,
                    )
                    sensors.append(desc)

                if "humidity" in env_status:
                    desc = MoonrakerSensorDescription(
                        key=f"{split_obj[0]}_{split_obj[1]}_humidity",
                        status_key=obj,
                        name=split_obj[1].replace("_", " ").title() + " Humidity",
                        translation_key="named_humidity",
                        translation_placeholders={
                            "name": split_obj[1].replace("_", " ").title()
                        },
                        value_fn=lambda sensor: sensor.coordinator.data["status"][
                            sensor.status_key
                        ]["humidity"],
                        subscriptions=[(obj, "humidity")],
                        icon="mdi:water-percent",
                        unit=PERCENTAGE,
                        device_class=SensorDeviceClass.HUMIDITY,
                        state_class=SensorStateClass.MEASUREMENT,
                        suggested_display_precision=0,
                    )
                    sensors.append(desc)

                if "gas" in env_status:
                    desc = MoonrakerSensorDescription(
                        key=f"{split_obj[0]}_{split_obj[1]}_gas",
                        status_key=obj,
                        name=split_obj[1].replace("_", " ").title() + " Gas",
                        translation_key="named_gas",
                        translation_placeholders={
                            "name": split_obj[1].replace("_", " ").title()
                        },
                        value_fn=lambda sensor: sensor.coordinator.data["status"][
                            sensor.status_key
                        ]["gas"],
                        subscriptions=[(obj, "gas")],
                        icon="mdi:eye",
                        unit=None,
                        state_class=SensorStateClass.MEASUREMENT,
                        suggested_display_precision=0,
                    )
                    sensors.append(desc)

            if split_obj[0] == "temperature_fan":
                sensors += _fan_sensor_descriptions(
                    obj,
                    f"{split_obj[0]}_{split_obj[1]}",
                    split_obj[1].replace("_", " ").title(),
                    probe_status.get(obj) or {},
                    speed_suffix="Speed",
                )
        elif split_obj[0] == "mcu":
            if len(split_obj) > 1:
                key = f"{split_obj[0]}_{split_obj[1]}"
                name = obj.replace("_", " ").title()
            else:
                key = split_obj[0]
                name = split_obj[0].title()
            desc = MoonrakerSensorDescription(
                key=f"{key}_load",
                status_key=obj,
                name=f"{name} Load",
                translation_key="mcu_load",
                translation_placeholders={"name": name},
                value_fn=lambda sensor: (
                    (
                        (
                            sensor.coordinator.data["status"][sensor.status_key][
                                "last_stats"
                            ]["mcu_task_avg"]
                            + 3
                            * sensor.coordinator.data["status"][sensor.status_key][
                                "last_stats"
                            ]["mcu_task_stddev"]
                        )
                        / 0.0025
                        * 100
                    )
                    if sensor.coordinator.data["status"][sensor.status_key][
                        "last_stats"
                    ]
                    is not None
                    else 0
                ),
                subscriptions=[(obj, "last_stats")],
                icon="mdi:cpu-64-bit",
                state_class=SensorStateClass.MEASUREMENT,
                unit=PERCENTAGE,
                suggested_display_precision=0,
            )
            sensors.append(desc)
            desc = MoonrakerSensorDescription(
                key=f"{key}_awake",
                status_key=obj,
                name=f"{name} Awake",
                translation_key="mcu_awake",
                translation_placeholders={"name": name},
                value_fn=lambda sensor: (
                    (
                        sensor.coordinator.data["status"][sensor.status_key][
                            "last_stats"
                        ]["mcu_awake"]
                        / 5
                        * 100
                    )
                    if sensor.coordinator.data["status"][sensor.status_key][
                        "last_stats"
                    ]
                    is not None
                    else 0
                ),
                icon="mdi:cpu-64-bit",
                subscriptions=[(obj, "last_stats")],
                state_class=SensorStateClass.MEASUREMENT,
                unit=PERCENTAGE,
                suggested_display_precision=0,
            )
            sensors.append(desc)
        elif split_obj[0] in fan_keys:
            sensors += _fan_sensor_descriptions(
                obj,
                f"{split_obj[0]}_{split_obj[1]}",
                split_obj[1].replace("_", " ").title(),
                probe_status.get(obj) or {},
            )
        elif obj == "fan":
            sensors += _fan_sensor_descriptions(
                obj, obj, "Fan", probe_status.get(obj) or {}, speed_suffix="Speed"
            )
        elif split_obj[0] == "hall_filament_width_sensor":
            # Hall filament width sensor: expose Diameter (mm) and Raw readings
            status = probe_status.get(obj) or {}

            base_key = obj.replace(" ", "_")
            base_name = (
                split_obj[1].replace("_", " ").title()
                if len(split_obj) > 1
                else "Filament Width Sensor"
            )
            # The unnamed sensor has a fixed, translatable name
            base_translation_key = (
                "named_filament_width" if len(split_obj) > 1 else "filament_width"
            )

            if "Diameter" in status:
                sensors.append(
                    MoonrakerSensorDescription(
                        key=f"{base_key}_diameter",
                        status_key=obj,
                        name=f"{base_name} Diameter",
                        translation_key=f"{base_translation_key}_diameter",
                        translation_placeholders={"name": base_name},
                        value_fn=lambda sensor: sensor.coordinator.data["status"][
                            sensor.status_key
                        ]["Diameter"],
                        subscriptions=[(obj, "Diameter")],
                        icon="mdi:tape-measure",
                        unit=UnitOfLength.MILLIMETERS,
                        device_class=SensorDeviceClass.DISTANCE,
                        state_class=SensorStateClass.MEASUREMENT,
                        suggested_display_precision=3,
                    )
                )

            if "Raw" in status:
                sensors.append(
                    MoonrakerSensorDescription(
                        key=f"{base_key}_raw",
                        status_key=obj,
                        name=f"{base_name} Raw",
                        translation_key=f"{base_translation_key}_raw",
                        translation_placeholders={"name": base_name},
                        value_fn=lambda sensor: sensor.coordinator.data["status"][
                            sensor.status_key
                        ]["Raw"],
                        subscriptions=[(obj, "Raw")],
                        icon="mdi:counter",
                        state_class=SensorStateClass.MEASUREMENT,
                        suggested_display_precision=0,
                    )
                )
        elif split_obj[0] == "heater_generic":
            desc = MoonrakerSensorDescription(
                key=f"{split_obj[0]}_{split_obj[1]}_power",
                status_key=obj,
                name=f"{split_obj[1].replace('_', ' ')} Power".title(),
                translation_key="heater_power",
                translation_placeholders={
                    "name": split_obj[1].replace("_", " ").title()
                },
                value_fn=lambda sensor: (
                    (
                        sensor.coordinator.data["status"][sensor.status_key]["power"]
                        or 0.0
                    )
                    * 100
                ),
                subscriptions=[(obj, "power")],
                icon="mdi:flash",
                unit=PERCENTAGE,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=0,
            )
            sensors.append(desc)

            desc = MoonrakerSensorDescription(
                key=f"{split_obj[0]}_{split_obj[1]}_temperature",
                status_key=obj,
                name=f"{split_obj[1].replace('_', ' ')} Temperature".title(),
                translation_key="heater_temperature",
                translation_placeholders={
                    "name": split_obj[1].replace("_", " ").title()
                },
                value_fn=lambda sensor: sensor.coordinator.data["status"][
                    sensor.status_key
                ]["temperature"],
                subscriptions=[(obj, "temperature")],
                icon="mdi:thermometer",
                unit=UnitOfTemperature.CELSIUS,
                device_class=SensorDeviceClass.TEMPERATURE,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=2,
            )
            sensors.append(desc)
        elif obj.startswith("extruder") or obj.startswith("heater_bed"):
            if obj.startswith("extruder"):
                icon = "mdi:printer-3d-nozzle-heat"
                base_name = obj
                base_translation_key = "heater"
            else:
                icon = "mdi:radiator"
                base_name = "Bed"
                base_translation_key = "bed"

            desc = MoonrakerSensorDescription(
                key=f"{obj}_temp",
                status_key=obj,
                name=f"{base_name} Temperature".title(),
                translation_key=f"{base_translation_key}_temperature",
                translation_placeholders={"name": base_name.title()},
                value_fn=lambda sensor: sensor.coordinator.data["status"][
                    sensor.status_key
                ]["temperature"],
                subscriptions=[(obj, "temperature")],
                icon=icon,
                unit=UnitOfTemperature.CELSIUS,
                device_class=SensorDeviceClass.TEMPERATURE,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=2,
            )
            sensors.append(desc)

            desc = MoonrakerSensorDescription(
                key=f"{obj}_power",
                status_key=obj,
                name=f"{base_name} Power".title(),
                translation_key=f"{base_translation_key}_power",
                translation_placeholders={"name": base_name.title()},
                value_fn=lambda sensor: (
                    (
                        sensor.coordinator.data["status"][sensor.status_key]["power"]
                        or 0.0
                    )
                    * 100
                ),
                subscriptions=[(obj, "power")],
                icon="mdi:flash",
                unit=PERCENTAGE,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=0,
            )
            sensors.append(desc)

    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities([MoonrakerSensor(coordinator, entry, desc) for desc in sensors])


async def _history_updater(coordinator):
    return {
        "history": await coordinator.async_fetch_data(METHODS.SERVER_HISTORY_TOTALS)
    }


async def async_setup_history_sensors(coordinator, entry, async_add_entities):
    """Set history sensors."""
    history = await coordinator.async_fetch_data(METHODS.SERVER_HISTORY_TOTALS)
    if history.get("error"):
        return

    coordinator.add_data_updater(_history_updater)

    sensors = [
        MoonrakerSensorDescription(
            key="total_jobs",
            name="Totals jobs",
            translation_key="total_jobs",
            value_fn=lambda sensor: sensor.coordinator.data["history"]["job_totals"][
                "total_jobs"
            ],
            subscriptions=[],
            icon="mdi:numeric",
            unit="Jobs",
            state_class=SensorStateClass.TOTAL_INCREASING,
            suggested_display_precision=0,
        ),
        MoonrakerSensorDescription(
            key="total_print_time",
            name="Totals Print Time",
            translation_key="total_print_time",
            value_fn=lambda sensor: convert_time(
                sensor.coordinator.data["history"]["job_totals"]["total_print_time"]
            ),
            subscriptions=[],
            icon="mdi:clock-outline",
        ),
        MoonrakerSensorDescription(
            key="total_filament_used",
            name="Totals Filament Used",
            translation_key="total_filament_used",
            value_fn=lambda sensor: (
                sensor.coordinator.data["history"]["job_totals"]["total_filament_used"]
                / 1000
            ),
            subscriptions=[],
            icon="mdi:clock-outline",
            unit=UnitOfLength.METERS,
            state_class=SensorStateClass.TOTAL_INCREASING,
            suggested_display_precision=2,
        ),
        MoonrakerSensorDescription(
            key="longest_print",
            name="Longest Print",
            translation_key="longest_print",
            value_fn=lambda sensor: convert_time(
                sensor.coordinator.data["history"]["job_totals"]["longest_print"]
            ),
            subscriptions=[],
            icon="mdi:clock-outline",
        ),
    ]

    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities([MoonrakerSensor(coordinator, entry, desc) for desc in sensors])


async def _queue_updater(coordinator):
    return {
        "queue": await coordinator.async_fetch_data(METHODS.SERVER_JOB_QUEUE_STATUS)
    }


async def async_setup_queue_sensors(coordinator, entry, async_add_entities):
    """Job queue sensors."""
    queue = await coordinator.async_fetch_data(METHODS.SERVER_JOB_QUEUE_STATUS)
    if queue.get("queue_state") is None or queue.get("queued_jobs") is None:
        return

    coordinator.add_data_updater(_queue_updater)

    sensors = [
        MoonrakerSensorDescription(
            key="queue_state",
            name="Queue State",
            translation_key="queue_state",
            value_fn=lambda sensor: sensor.coordinator.data["queue"]["queue_state"],
            subscriptions=[],
        ),
        MoonrakerSensorDescription(
            key="queue_count",
            name="Jobs in queue",
            translation_key="queue_count",
            value_fn=lambda sensor: len(
                sensor.coordinator.data["queue"]["queued_jobs"]
            ),
            subscriptions=[],
            icon="mdi:numeric",
            unit="Jobs",
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=0,
        ),
    ]

    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities(
        [
            (QueueSensor if desc.key == "queue_count" else MoonrakerSensor)(
                coordinator, entry, desc
            )
            for desc in sensors
        ]
    )


async def _spoolman_updater(coordinator):
    return {"spoolman": await coordinator.async_fetch_data(METHODS.SERVER_SPOOLMAN_ID)}


async def async_setup_spoolman_sensors(coordinator, entry, async_add_entities):
    """Spoolman sensors."""
    spoolman = await coordinator.async_fetch_data(METHODS.SERVER_SPOOLMAN_ID)
    if spoolman.get("error") or "spool_id" not in spoolman:
        return

    coordinator.add_data_updater(_spoolman_updater)

    sensors = [
        MoonrakerSensorDescription(
            key="spool_id",
            name="Spool ID",
            translation_key="spool_id",
            value_fn=lambda sensor: sensor.coordinator.data["spoolman"].get("spool_id"),
            subscriptions=[],
        ),
    ]

    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities([MoonrakerSensor(coordinator, entry, desc) for desc in sensors])


def _u1_filament_field(sensor, field, extruder_index):
    """Return one extruder's value of a print_task_config field, or None."""
    values = (
        sensor.coordinator.data.get("status", {})
        .get(U1_PRINT_TASK_CONFIG, {})
        .get(field)
    )
    if not isinstance(values, list) or extruder_index >= len(values):
        return None
    return values[extruder_index]


async def async_setup_u1_sensors(coordinator, entry, async_add_entities):
    """U1 Extruder Filament Info sensors."""
    try:
        u1_print_task_query = await coordinator.async_fetch_data(
            METHODS.PRINTER_OBJECTS_QUERY,
            {OBJ: {U1_PRINT_TASK_CONFIG: U1_FILAMENT_ATTRIBUTES}},
        )
    except UpdateFailed:
        _LOGGER.debug(
            "`%s` query failed, don't setup U1 Filament Sensors", U1_PRINT_TASK_CONFIG
        )
        return

    filament_colors = (
        (u1_print_task_query.get("status") or {})
        .get(U1_PRINT_TASK_CONFIG, {})
        .get("filament_color_rgba")
    )

    # Klipper answers with an empty object when print_task_config is unknown,
    # so only a U1 reports four filament colors.
    if not isinstance(filament_colors, list) or len(filament_colors) != 4:
        _LOGGER.debug(
            "`%s` is not available, don't setup U1 Filament Sensors",
            U1_PRINT_TASK_CONFIG,
        )
        return

    sensors = [create_u1_filament_sensor_description(i) for i in range(4)]

    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities([MoonrakerSensor(coordinator, entry, desc) for desc in sensors])


def create_u1_filament_sensor_description(extruder_index):
    """Create a U1 filament sensor description for the given extruder index."""

    def _color(sensor):
        color = _u1_filament_field(sensor, "filament_color_rgba", extruder_index)
        return f"#{color}" if color else None

    def _attributes(sensor):
        attributes = {}
        for field in U1_FILAMENT_ATTRIBUTES:
            if field == "filament_color_rgba":
                continue
            value = _u1_filament_field(sensor, field, extruder_index)
            if value is not None:
                attributes[field.replace("filament_", "")] = value
        return attributes

    return MoonrakerSensorDescription(
        key=f"e{extruder_index}_filament_info",
        name=f"E{extruder_index} Filament Info",
        translation_key="extruder_filament_info",
        translation_placeholders={"index": str(extruder_index)},
        value_fn=_color,
        extra_state_fn=_attributes,
        subscriptions=[
            (U1_PRINT_TASK_CONFIG, field) for field in U1_FILAMENT_ATTRIBUTES
        ],
        icon="mdi:format-color-highlight",
    )


async def async_setup_qidi_box_sensors(coordinator, entry, async_add_entities):
    """QIDI Box slot filament sensors, one per slot the printer reports."""
    try:
        object_list = await coordinator.async_get_printer_objects_list()
    except UpdateFailed:
        _LOGGER.debug("Printer object list failed, don't set up QIDI Box sensors")
        return
    objects = object_list.get("objects", [])
    indices = qidi_box.slot_indices(objects)
    if not indices:
        return

    sensors = [create_qidi_box_slot_sensor_description(i) for i in indices]
    if "multi_color_controller" in objects:
        sensors += QIDI_BOX_CHANGE_SENSORS
    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities([MoonrakerSensor(coordinator, entry, desc) for desc in sensors])


def _qidi_box_status(sensor):
    """Return the printer's status while the Box reports, else raise KeyError.

    A Box that is off or still starting reports an empty ``box_extras`` while
    ``save_variables`` keeps the last filaments: those are not loaded spools.
    """
    status = sensor.coordinator.data["status"]
    if not status.get("box_extras"):
        raise KeyError("box_extras")
    return status


def _qidi_box_warning_attributes(sensor):
    try:
        return {"warnings": qidi_box.box_warnings(sensor.coordinator.data["status"])}
    except KeyError:
        return {}


def create_qidi_box_slot_sensor_description(slot_index):
    """Create the filament sensor of QIDI Box slot ``slot_index`` (0-based)."""

    def _attributes(sensor):
        try:
            return qidi_box.slot_attributes(_qidi_box_status(sensor), slot_index)
        except KeyError:
            return {}

    return MoonrakerSensorDescription(
        key=f"box_slot{slot_index}_filament",
        name=f"Box Slot {slot_index + 1} Filament",
        translation_key="box_slot_filament",
        translation_placeholders={"slot": str(slot_index + 1)},
        value_fn=lambda sensor: qidi_box.slot_filament(
            _qidi_box_status(sensor), slot_index
        ),
        extra_state_fn=_attributes,
        subscriptions=[
            ("box_extras", "boxes"),
            ("box_extras", "loaded_slot"),
            ("save_variables", "variables"),
            (f"box_stepper slot{slot_index}", "runout_button"),
        ],
        icon="mdi:printer-3d-nozzle",
    )


QIDI_BOX_CHANGE_SENSORS = [
    MoonrakerSensorDescription(
        key="box_filament_change",
        name="Box Filament Change",
        translation_key="box_filament_change",
        value_fn=lambda sensor: qidi_box.change_state(
            sensor.coordinator.data["status"]
        ),
        extra_state_fn=lambda sensor: qidi_box.change_attributes(
            sensor.coordinator.data["status"]
        ),
        subscriptions=[
            ("multi_color_controller", "task"),
            ("multi_color_controller", "operation"),
            ("box_extras", "is_tool_change"),
            ("box_extras", "loaded_slot"),
        ],
        icon="mdi:swap-horizontal-circle-outline",
    ),
    MoonrakerSensorDescription(
        key="box_warnings",
        name="Box Warnings",
        translation_key="box_warnings",
        value_fn=lambda sensor: len(
            qidi_box.box_warnings(sensor.coordinator.data["status"])
        ),
        extra_state_fn=_qidi_box_warning_attributes,
        subscriptions=[("multi_color_controller", "box_warning_info")],
        icon="mdi:alert-outline",
    ),
]


def _print_exception_message(sensor):
    """Return the reason the printer gives for stopping, or an empty string."""
    exception = sensor.coordinator.data["status"]["print_stats"]["exception"]
    if not isinstance(exception, dict):
        return ""
    return exception.get("message") or ""


def _print_exception_attributes(sensor):
    """Return the exception's id and level, so automations need not match text."""
    exception = sensor.coordinator.data["status"]["print_stats"].get("exception")
    if not isinstance(exception, dict):
        return {}
    return {key: exception[key] for key in ("id", "level") if key in exception}


async def async_setup_print_exception_sensor(coordinator, entry, async_add_entities):
    """Set up the print exception sensor on printers that report one.

    `print_stats.exception` is not an upstream Klipper field. Snapmaker's firmware
    reports it and leaves `print_stats.message` empty, so without it a filament
    runout arrives as a bare "paused" with no reason attached.
    """
    try:
        query = await coordinator.async_fetch_data(
            METHODS.PRINTER_OBJECTS_QUERY,
            {OBJ: {"print_stats": ["exception"]}},
        )
    except UpdateFailed:
        _LOGGER.debug(
            "`print_stats.exception` query failed, don't setup Print Exception sensor"
        )
        return

    print_stats = (query.get("status") or {}).get("print_stats") or {}

    # Klipper leaves out a field it does not know, and the object is empty while
    # nothing is wrong, so the key's presence decides this, not its value.
    if "exception" not in print_stats:
        _LOGGER.debug(
            "`print_stats.exception` is not reported, don't setup Print Exception sensor"
        )
        return

    sensors = [
        MoonrakerSensorDescription(
            key="print_exception",
            name="Current Print Exception",
            translation_key="print_exception",
            value_fn=_print_exception_message,
            extra_state_fn=_print_exception_attributes,
            subscriptions=[("print_stats", "exception")],
            icon="mdi:printer-alert",
        )
    ]

    coordinator.load_sensor_data(sensors)
    await coordinator.async_refresh_new_data()
    async_add_entities([MoonrakerSensor(coordinator, entry, desc) for desc in sensors])


async def _machine_update_updater(coordinator):
    return {
        "machine_update": await coordinator.async_fetch_data(
            METHODS.MACHINE_UPDATE_STATUS
        )
    }


async def async_setup_machine_update_sensors(coordinator, entry, async_add_entities):
    """Test update available."""
    machine_status = await coordinator.async_fetch_data(METHODS.MACHINE_UPDATE_STATUS)
    if machine_status.get("error"):
        return
    coordinator.add_data_updater(_machine_update_updater)
    sensors = []

    for version_info in machine_status.get("version_info", {}):
        if version_info == "system":
            sensors.append(
                MoonrakerSensorDescription(
                    key="machine_update_system",
                    name="Machine Update System",
                    translation_key="machine_update_system",
                    value_fn=lambda sensor: (
                        f"{sensor.coordinator.data['machine_update']['version_info']['system']['package_count']} packages can be upgraded"
                    ),
                    subscriptions=[],
                    icon="mdi:update",
                    entity_registry_enabled_default=False,
                )
            )
        elif (
            "version" in machine_status["version_info"][version_info]
            and "remote_version" in machine_status["version_info"][version_info]
        ):
            sensors.append(
                MoonrakerSensorDescription(
                    key=f"machine_update_{version_info}",
                    name=f"Version {version_info.title()}",
                    translation_key="version",
                    translation_placeholders={"name": version_info.title()},
                    status_key=version_info,
                    value_fn=lambda sensor: (
                        lambda v, rv: f"{v} > {rv}" if v != rv else v
                    )(
                        sensor.coordinator.data["machine_update"]["version_info"][
                            sensor.status_key
                        ]["version"],
                        sensor.coordinator.data["machine_update"]["version_info"][
                            sensor.status_key
                        ]["remote_version"],
                    ),
                    subscriptions=[],
                    icon="mdi:update",
                    entity_registry_enabled_default=False,
                )
            )
    if len(sensors) > 0:
        coordinator.load_sensor_data(sensors)
        await coordinator.async_refresh_new_data()
        async_add_entities(
            [MoonrakerSensor(coordinator, entry, desc) for desc in sensors]
        )


class MoonrakerSensor(BaseMoonrakerEntity, SensorEntity):
    """MoonrakerSensor Sensor class."""

    def __init__(self, coordinator, entry, description):
        """Init."""
        super().__init__(coordinator, entry)
        self.coordinator = coordinator
        self.status_key = description.status_key
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_has_entity_name = True
        self.entity_description: MoonrakerSensorDescription = description
        self._attr_available = True
        try:
            self._attr_native_value = description.value_fn(self)
        except (KeyError, IndexError, TypeError):
            self._attr_native_value = None
            self._attr_available = False
        self._attr_icon = description.icon
        self._attr_native_unit_of_measurement = description.unit
        self._attr_extra_state_attributes = description.extra_state_fn(self)

    @property
    def available(self) -> bool:
        """Return True if last update succeeded and this sensor's data is present."""
        return super().available and self._attr_available

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._attr_extra_state_attributes = self.entity_description.extra_state_fn(self)
        try:
            self._attr_native_value = self.entity_description.value_fn(self)
        except (KeyError, IndexError, TypeError):
            self._attr_available = False
            self.async_write_ha_state()
            return
        self._attr_available = True
        self.async_write_ha_state()

    def empty_result_when_not_printing(self, value=""):
        """Return empty string when not printing."""
        state = self.coordinator.data["status"]["print_stats"]["state"]
        if state != PRINTSTATES.PRINTING.value:
            return "" if isinstance(value, str) else 0.0
        return value

    def empty_result_when_standby(self, value=""):
        """Return empty string when no job is loaded."""
        state = self.coordinator.data["status"]["print_stats"]["state"]
        if state == PRINTSTATES.STANDBY.value:
            return "" if isinstance(value, str) else 0.0
        return value


def calculate_print_speed(data):
    """Calculate the current print speed in mm/s."""

    state = data["status"]["print_stats"]["state"]
    if state != PRINTSTATES.PRINTING.value:
        return 0.0

    motion_report = data["status"].get("motion_report", {})
    live_velocity = motion_report.get("live_velocity")
    if live_velocity is not None:
        return 0.0 if live_velocity <= 0 else round(live_velocity, 2)

    gcode_move = data["status"].get("gcode_move", {})
    speed = gcode_move.get("speed")
    if speed is None:
        return None

    return 0.0 if speed <= 0 else round(speed, 2)


def _parse_progress(value) -> float | None:
    if value is None:
        return None

    try:
        return max(0.0, min(float(value), 1.0))
    except (TypeError, ValueError):
        return None


def _get_progress_value(status) -> float | None:
    if not isinstance(status, dict):
        return None

    display_status = status.get("display_status")
    if isinstance(display_status, dict):
        progress = _parse_progress(display_status.get("progress"))
        if progress is not None:
            return progress

    virtual_sdcard = status.get("virtual_sdcard")
    if isinstance(virtual_sdcard, dict):
        progress = _parse_progress(virtual_sdcard.get("progress"))
        if progress is not None:
            return progress

    return None


def _as_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _coerce_positive_float(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    if number <= 0:
        return None

    return number


def _coerce_positive_int(value) -> int | None:
    number = _coerce_positive_float(value)
    if number is None:
        return None

    return int(round(number, 0))


def _as_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_multi_plate_secondary(virtual_sdcard: dict, print_stats: dict) -> bool:
    """Return True when printing a plate other than plate 1 of a multi-plate file.

    Neither field is part of standard Klipper; vendor firmware such as Qidi's
    (seen on the Q2) reports the active plate, counted from 1, in one or both.
    """
    for plate_index in (
        virtual_sdcard.get("plate_index"),
        print_stats.get("plateindex"),
    ):
        plate_num = _as_int(plate_index)
        if plate_num is not None and plate_num > 1:
            return True
    return False


def calculate_print_progress(data) -> float:
    """Calculate print progress using file-relative progress when available."""
    if not isinstance(data, dict):
        return 0.0

    status = data.get("status")
    if not isinstance(status, dict):
        return 0.0

    print_stats = status.get("print_stats")
    if not isinstance(print_stats, dict):
        print_stats = {}

    virtual_sdcard = status.get("virtual_sdcard")
    if not isinstance(virtual_sdcard, dict):
        virtual_sdcard = {}

    file_position = virtual_sdcard.get("file_position")
    gcode_start_byte = data.get("gcode_start_byte")
    gcode_end_byte = data.get("gcode_end_byte")
    filename = print_stats.get("filename")

    if filename and not _is_multi_plate_secondary(virtual_sdcard, print_stats):
        start = _as_int(gcode_start_byte)
        end = _as_int(gcode_end_byte)
        position = _as_int(file_position)
        # Offsets past the end of the file being read cannot belong to it.
        file_size = _as_int(virtual_sdcard.get("file_size"))
        if (
            start is not None
            and end is not None
            and position is not None
            and (file_size is None or file_size <= 0 or end <= file_size)
        ):
            if end > start and end > 0:
                if position <= start:
                    return 0.0
                if position >= end:
                    return 1.0

                current_position = position - start
                max_position = end - start
                if current_position > 0 and max_position > 0:
                    return max(0.0, min(current_position / max_position, 1.0))

    progress = _get_progress_value(status)
    return progress if progress is not None else 0.0


def format_idle_timeout_state(data):
    """Return the idle timeout state in title case when available."""

    state = data["status"].get("idle_timeout", {}).get("state")
    if state is None:
        return None

    if not isinstance(state, str):
        return None

    normalized = state.replace("_", " ").strip()
    if not normalized:
        return None

    mapped = IDLE_TIMEOUT_STATE_MAP.get(normalized.casefold())
    if mapped is not None:
        return mapped

    return None


def calculate_pct_job(data) -> float:
    """Get a pct estimate of the job based on a mix of progress value and fillament used.

    This strategy is inline with Mainsail estimate.
    """
    print_expected_duration = data["estimated_time"]
    filament_used = data["status"]["print_stats"]["filament_used"]
    expected_filament = data["filament_total"]
    divider = 0
    time_pct = 0
    filament_pct = 0
    progress = _get_progress_value(data.get("status", {}))
    if progress is None:
        progress = 0.0

    if print_expected_duration != 0:
        time_pct = progress
        divider += 1

    # Leave the filament estimate out once the filament used reaches the
    # slicer's total (e.g. after a purge in the printer's start macro): it no
    # longer says how much of the print is left.
    if expected_filament != 0 and filament_used < expected_filament:
        filament_pct = 1.0 * filament_used / expected_filament
        divider += 1

    if divider == 0:
        return progress

    return (time_pct + filament_pct) / divider


def calculate_projected_total(data) -> float | None:
    """Projected total print duration in seconds, or None when unknown.

    With no progress and no filament estimate to go on (for example when the
    start macro's purge has used up the slicer's total before the first
    progress report), there is nothing to project from.
    """
    percent_job = calculate_pct_job(data)
    if percent_job <= 0:
        return None
    return data["status"]["print_stats"]["print_duration"] / percent_job


def calculate_time_left(data) -> float | None:
    """Print time left in seconds, or None when unknown."""
    projected_total = calculate_projected_total(data)
    if projected_total is None:
        return None
    return projected_total - data["status"]["print_stats"]["print_duration"]


def _seconds_to_hours(seconds: float | None) -> float | None:
    return None if seconds is None else seconds / 3600


def calculate_eta(data):
    """Calculate ETA of current print."""
    if data["status"]["print_stats"]["state"] != PRINTSTATES.PRINTING.value:
        return None

    time_left = calculate_time_left(data)
    if time_left is None or time_left <= 0:
        return None

    eta = datetime.now(timezone.utc) + timedelta(seconds=time_left)
    # Round to nearest minute by adding 30s bias before truncating seconds
    return (eta + timedelta(seconds=30)).replace(second=0, microsecond=0)


def calculate_current_layer(data):
    """Calculate current layer."""

    print_stats = data["status"]["print_stats"]
    print_duration = print_stats.get("print_duration")
    filename = print_stats.get("filename") or ""
    if not filename:
        filename = data["status"].get("virtual_sdcard", {}).get("file_path") or ""

    if (
        print_stats.get("state") != PRINTSTATES.PRINTING.value
        or filename == ""
        or print_duration is None
        or print_duration <= 0
    ):
        return 0

    info = print_stats.get("info")
    if not isinstance(info, dict):
        info = {}
    virtual_sdcard = data["status"].get("virtual_sdcard", {})
    virtual_current_layer = _coerce_positive_int(virtual_sdcard.get("current_layer"))

    current_layer_raw = info.get("current_layer")
    current_layer = _as_int(current_layer_raw)
    if current_layer is None:
        current_layer_float = _as_float(current_layer_raw)
        if current_layer_float is not None:
            current_layer = int(current_layer_float)

    if current_layer is not None and current_layer > 0:
        return current_layer

    if virtual_current_layer is not None and virtual_current_layer > 0:
        return virtual_current_layer

    calculated_layer = 0
    layer_height = _as_float(data.get("layer_height"))
    if layer_height is not None and layer_height > 0:
        toolhead = data["status"].get("toolhead", {})
        position = toolhead.get("position")
        if position and len(position) >= 3:
            first_layer_height = _as_float(data.get("first_layer_height"))
            if first_layer_height is None:
                first_layer_height = layer_height
            z_height = _as_float(position[2])

            if z_height is not None:
                progress_height = z_height - (first_layer_height or 0)
                # Use floor to avoid round-threshold jitter from bed compensation.
                calculated_layer = math.floor(progress_height / layer_height) + 1
                if calculated_layer < 0:
                    calculated_layer = 0

    if calculated_layer > 0:
        return calculated_layer

    if current_layer is not None:
        return current_layer

    return 0


def calculate_total_layer(data):
    """Calculate total layer."""
    print_stats = data.get("status", {}).get("print_stats", {})
    info = print_stats.get("info") or {}

    info_total_layer = _coerce_positive_int(info.get("total_layer"))
    if info_total_layer:
        return info_total_layer

    virtual_sdcard = data.get("status", {}).get("virtual_sdcard", {})
    virtual_total_layer = _coerce_positive_int(virtual_sdcard.get("total_layer"))
    if virtual_total_layer:
        return virtual_total_layer

    layer_count = _coerce_positive_int(data.get("layer_count"))
    if layer_count:
        return layer_count

    layer_height = _coerce_positive_float(data.get("layer_height"))
    object_height = _coerce_positive_float(data.get("object_height"))
    if layer_height and object_height:
        first_layer_height = _coerce_positive_float(data.get("first_layer_height"))
        if not first_layer_height:
            first_layer_height = layer_height

        remaining_height = max(0.0, object_height - first_layer_height)
        total_layers = int(round(remaining_height / layer_height, 0)) + 1
        return max(total_layers, 0)

    return 0


def convert_time(time_s):
    """Convert time in seconds to a human readable string."""
    return (
        f"{round(time_s // 3600)}h {round(time_s % 3600 // 60)}m {round(time_s % 60)}s"
    )


def calculate_memory_used(data):
    """Calculate memory used."""
    cpu_info = (data.get("system_info") or {}).get("cpu_info") or {}
    system_stats = (data.get("status") or {}).get("system_stats") or {}
    total_memory = cpu_info.get("total_memory")
    memavail = system_stats.get("memavail")
    if not total_memory or memavail is None:
        return None

    return (total_memory - memavail) / total_memory * 100


class QueueSensor(MoonrakerSensor):
    """Number of queued jobs, with the queued files as an attribute."""

    # Changes with every queued job; history has the count already.
    _unrecorded_attributes = frozenset({"jobs"})

    @property
    def extra_state_attributes(self) -> dict:
        """Return the queued files, in the order they will print."""
        queue = self.coordinator.data.get("queue")
        jobs = queue.get("queued_jobs") if isinstance(queue, dict) else None
        return {
            "jobs": [
                job["filename"]
                for job in (jobs if isinstance(jobs, list) else ())
                if isinstance(job, dict) and isinstance(job.get("filename"), str)
            ]
        }
