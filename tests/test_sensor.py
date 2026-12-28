"""Test moonraker sensor."""

import datetime as dt
from unittest.mock import MagicMock, patch

from homeassistant.helpers import entity_registry as er
import pytest
from homeassistant.helpers.entity_registry import async_get as get_entity_registry
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.moonraker.const import DOMAIN, PRINTSTATES
from custom_components.moonraker.sensor import (
    MoonrakerSensor,
    MoonrakerSensorDescription,
    _get_progress_value,
    _print_exception_attributes,
    _print_exception_message,
    calculate_current_layer,
    calculate_memory_used,
    calculate_pct_job,
    calculate_print_progress,
    calculate_projected_total,
    calculate_time_left,
    calculate_total_layer,
    format_idle_timeout_state,
)

from .const import MOCK_CONFIG

DEFAULT_VALUES = [
    ("mainsail_mcu_temp", "32.43"),
    ("mainsail_eddy_temp", "32.43"),
    ("mainsail_bed_temperature", "60.01"),
    ("mainsail_extruder_temperature", "205.02"),
    ("mainsail_extruder1_temperature", "220.01"),
    ("mainsail_progress", "90.7810423766328"),
    ("mainsail_print_speed", "123.46"),
    ("mainsail_printer_state", "ready"),
    ("mainsail_idle_timeout_state", "Ready"),
    ("mainsail_filename", "CE3E3V2_picture_frame_holder.gcode"),
    ("mainsail_current_display_message", "Custom Message"),
    ("mainsail_printer_message", "Printer is ready"),
    ("mainsail_current_print_state", "printing"),
    ("mainsail_current_print_message", ""),
    ("mainsail_print_projected_total_duration", "2.55485108570028"),
    ("mainsail_print_time_left", "0.328593266620827"),
    ("mainsail_print_duration", "133.575469144767"),
    ("mainsail_filament_used", "5.0"),
    ("mainsail_progress", "90.7810423766328"),
    ("mainsail_bed_power", "26.0537452725334"),
    ("mainsail_extruder_power", "66.6710806392505"),
    ("mainsail_fan_speed", "51.23"),
    ("mainsail_fan_rpm", "3000.12321"),
    ("mainsail_fan_temp", "32.43"),
    ("mainsail_fan_temp_speed", "50.0"),
    ("mainsail_fan_temp_rpm", "1500.0"),
    ("mainsail_fan_case_speed", "100.0"),
    ("mainsail_missing_config_speed", "25.0"),
    ("mainsail_tmc2240_stepper_x_temp", "32.43"),
    ("mainsail_bme280_temp", "32.43"),
    ("mainsail_htu21d_temp", "32.43"),
    ("mainsail_bme280_temp_humidity", "26.7836192965663"),
    ("mainsail_bme280_temp_pressure", "988.147871919303"),
    ("mainsail_bme280_temp_gas", "36351.7462559177"),
    ("mainsail_htu21d_temp_humidity", "55.0"),
    ("mainsail_aht10_temp", "32.43"),
    ("mainsail_aht10_temp_humidity", "42.0"),
    ("mainsail_heater_box1_temp", "23.74"),
    ("mainsail_heater_box1_humidity", "26.0"),
    ("mainsail_heater_box2_temp", "24.5"),
    ("mainsail_heater_box2_humidity", "30.0"),
    ("mainsail_sht3x_temp", "32.43"),
    ("mainsail_sht3x_temp_humidity", "43.0"),
    ("mainsail_lm75_temp", "32.43"),
    ("mainsail_heater_fan", "51.23"),
    ("mainsail_controller_fan", "51.23"),
    ("mainsail_controller_fan_rpm", "5000.32123"),
    ("mainsail_nevermore_fan", "12.34"),
    ("mainsail_totals_print_time", "3h 9m 9s"),
    ("mainsail_totals_jobs", "3"),
    ("mainsail_totals_filament_used", "11.615718840002"),
    ("mainsail_longest_print", "3h 9m 9s"),
    ("mainsail_total_layer", "33"),
    ("mainsail_current_layer", "22"),
    ("mainsail_toolhead_position_x", "23.30234"),
    ("mainsail_toolhead_position_y", "22.20234"),
    ("mainsail_toolhead_position_z", "10.20234"),
    ("mainsail_slicer_print_duration_estimate", "2.28666666666667"),
    ("mainsail_object_height", "62.6"),
    ("mainsail_my_super_heater_temperature", "32.43"),
    ("mainsail_my_super_heater_power", "12.34"),
    ("mainsail_mixed_case_temperature", "33.21"),
    ("mainsail_mixed_case_power", "45.67"),
]


@pytest.fixture(name="bypass_connect_client", autouse=True)
def bypass_connect_client_fixture():
    """Skip calls to get data from API."""
    with patch("custom_components.moonraker.MoonrakerApiClient.start"):
        yield


@pytest.fixture(name="data_for_calculate_pct")
def data_for_calculate_pct_fixture():
    """data_for_calculate_pct."""
    return {
        "estimated_time": 10,
        "status": {
            "print_stats": {"print_duration": 6, "filament_used": 1},
            "display_status": {"progress": 0.60},
        },
        "filament_total": 2,
    }


async def test_sensor_services_update(hass, get_data):
    """Test sensor services."""
    # Create a mock entry so we don't have to go through config flow

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_bed_temperature")

    assert state.state == "60.01"

    get_data["status"]["heater_bed"]["temperature"] = 100.0

    async_fire_time_changed(
        hass,
        dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5),
    )
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_bed_temperature").state == "100.0"


"""test all sensors"""


async def test_sensors(hass):
    """Test."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    for sensor, value in DEFAULT_VALUES:
        state = hass.states.get(f"sensor.{sensor}")
        assert state is not None, f"Missing sensor.{sensor}"
        assert state.state == value

    assert hass.states.get("sensor.mainsail_my_super_heater_target") is None
    assert hass.states.get("sensor.mainsail_mixed_case_target") is None


TEMPERATURE_SENSORS = [
    # temperature_sensor, temperature_probe, temperature_fan, tmc2240 and
    # environmental sensors (bme280, htu21d, aht10, aht20_f, sht3x, lm75)
    "mainsail_mcu_temp",
    "mainsail_eddy_temp",
    "mainsail_fan_temp",
    "mainsail_tmc2240_stepper_x_temp",
    "mainsail_bme280_temp",
    "mainsail_htu21d_temp",
    "mainsail_aht10_temp",
    "mainsail_heater_box1_temp",
    "mainsail_sht3x_temp",
    "mainsail_lm75_temp",
    # extruders and the bed
    "mainsail_bed_temperature",
    "mainsail_extruder_temperature",
    "mainsail_extruder1_temperature",
    # heater_generic
    "mainsail_my_super_heater_temperature",
    "mainsail_mixed_case_temperature",
]


async def test_temperature_sensors_have_device_class(hass):
    """Temperature sensors report the temperature device class."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    for sensor in TEMPERATURE_SENSORS:
        state = hass.states.get(f"sensor.{sensor}")
        assert state is not None, f"Missing sensor.{sensor}"
        assert state.attributes["device_class"] == "temperature", sensor
        assert state.attributes["unit_of_measurement"] == "°C", sensor
        assert state.attributes["state_class"] == "measurement", sensor

    # Power and humidity readings next to them are not temperatures
    for sensor in ("mainsail_bed_power", "mainsail_heater_box1_humidity"):
        state = hass.states.get(f"sensor.{sensor}")
        assert state.attributes.get("device_class") != "temperature", sensor


@pytest.mark.parametrize(
    ("sensor", "device_class", "unit"),
    [
        ("mainsail_bme280_temp_pressure", "atmospheric_pressure", "hPa"),
        ("mainsail_bme280_temp_humidity", "humidity", "%"),
        ("mainsail_htu21d_temp_humidity", "humidity", "%"),
        ("mainsail_aht10_temp_humidity", "humidity", "%"),
        ("mainsail_sht3x_temp_humidity", "humidity", "%"),
        ("mainsail_heater_box1_humidity", "humidity", "%"),
        ("mainsail_heater_box2_humidity", "humidity", "%"),
    ],
)
async def test_environmental_sensors_have_device_class(
    hass, sensor, device_class, unit
):
    """Pressure and humidity sensors report their device class."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(f"sensor.{sensor}")
    assert state is not None, f"Missing sensor.{sensor}"
    assert state.attributes["device_class"] == device_class
    assert state.attributes["unit_of_measurement"] == unit
    assert state.attributes["state_class"] == "measurement"


async def test_idle_timeout_state_normalized(hass, get_data):
    """Idle timeout state should be title-cased regardless of source casing."""
    get_data["status"]["idle_timeout"]["state"] = "standby"

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_idle_timeout_state")
    assert state.state == "Standby"


async def test_idle_timeout_state_complete(hass, get_data):
    """Idle timeout state should accept completed prints."""
    get_data["status"]["idle_timeout"]["state"] = "complete"

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_idle_timeout_state")
    assert state.state == "Complete"
    assert "Complete" in state.attributes["options"]


def test_idle_timeout_state_handles_missing():
    """format_idle_timeout_state returns None when state missing."""
    data = {"status": {"idle_timeout": {}}}
    assert format_idle_timeout_state(data) is None


def test_idle_timeout_state_non_string_returns_none():
    """format_idle_timeout_state returns None for non-string states."""
    data = {"status": {"idle_timeout": {"state": 5}}}
    assert format_idle_timeout_state(data) is None


def test_idle_timeout_state_unknown_returns_none():
    """format_idle_timeout_state returns None for unsupported states."""
    data = {"status": {"idle_timeout": {"state": "mystery_mode"}}}
    assert format_idle_timeout_state(data) is None


def test_idle_timeout_state_blank_returns_none():
    """format_idle_timeout_state returns None for blank values."""
    data = {"status": {"idle_timeout": {"state": "   "}}}
    assert format_idle_timeout_state(data) is None


# test all sensors
@pytest.mark.parametrize(
    "sensor, value",
    [
        ("mainsail_machine_update_system", "8 packages can be upgraded"),
        ("mainsail_version_crownest", "v4.0.4-6 > v4.1.1-1"),
        ("mainsail_version_mainsail", "v2.8.0"),
    ],
)
async def test_disabled_sensors(
    hass,
    sensor,
    value,
):
    """Test."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entity = entity_registry.async_get(f"sensor.{sensor}")
    assert entity
    assert entity.disabled
    entity_registry.async_update_entity(
        f"sensor.{sensor}",
        disabled_by=None,
    )
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    entity = entity_registry.async_get(f"sensor.{sensor}")
    assert entity
    assert not entity.disabled

    state = hass.states.get(f"sensor.{sensor}")
    assert state.state == value


# test sensor affected by not printing state
@pytest.mark.parametrize(
    "sensor_not_printing, value",
    [
        ("mainsail_filename", ""),
        ("mainsail_current_print_state", "standby"),
        ("mainsail_filament_used", "0.0"),
        ("mainsail_print_duration", "0.0"),
        ("mainsail_print_time_left", "0.0"),
        ("mainsail_print_projected_total_duration", "0.0"),
        ("mainsail_progress", "0.0"),
        ("mainsail_print_speed", "0.0"),
        ("mainsail_total_layer", "0.0"),
        ("mainsail_current_layer", "0"),
    ],
)
async def test_sensors_not_printing(
    hass,
    sensor_not_printing,
    value,
    get_data,
):
    """Test."""
    get_data["status"]["print_stats"]["state"] = PRINTSTATES.STANDBY.value
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(f"sensor.{sensor_not_printing}").state == value


@pytest.mark.parametrize(
    "print_state",
    [
        PRINTSTATES.PAUSED.value,
        PRINTSTATES.COMPLETE.value,
        PRINTSTATES.CANCELLED.value,
        PRINTSTATES.ERROR.value,
    ],
)
@pytest.mark.parametrize(
    "sensor, value",
    [
        ("mainsail_filename", "CE3E3V2_picture_frame_holder.gcode"),
        ("mainsail_print_duration", "133.575469144767"),
        ("mainsail_filament_used", "5.0"),
    ],
)
async def test_job_sensors_kept_until_standby(
    hass,
    print_state,
    sensor,
    value,
    get_data,
):
    """Job sensors keep the last job's values until the printer is in standby."""
    get_data["status"]["print_stats"]["state"] = print_state
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(f"sensor.{sensor}").state == value


async def test_print_speed_missing_speed(hass, get_data):
    """Print speed sensor reports unknown when data missing while printing."""

    get_data["status"]["gcode_move"].pop("speed", None)
    get_data["status"].pop("motion_report", None)

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_print_speed")
    assert state.state == "unknown"


async def test_print_speed_preheating(hass, get_data):
    """Print speed reports 0 while heating before motion starts."""

    get_data["status"]["toolhead"]["print_time"] = 0.0
    get_data["status"]["motion_report"]["live_velocity"] = 0.0

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_print_speed")
    assert state.state == "0.0"


async def test_print_speed_without_motion_report(hass, get_data):
    """Fallback to gcode_move speed when motion_report is unavailable."""

    get_data["status"].pop("motion_report", None)

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_print_speed")
    assert state.state == "123.46"


async def test_opt_sensor_missing(hass, get_data, get_printer_objects_list):
    """Test."""
    get_data["status"].pop("temperature_sensor mcu_temp", None)
    get_printer_objects_list["objects"].remove("temperature_sensor mcu_temp")

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_mcu_temp")
    assert state is None


async def test_opt_probe_missing(hass, get_data, get_printer_objects_list):
    """Test."""
    get_data["status"].pop("temperature_probe eddy_temp", None)
    get_printer_objects_list["objects"].remove("temperature_probe eddy_temp")

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_eddy_temp")
    assert state is None


async def test_eta(hass):
    """Test."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    before = dt.datetime.now(dt.timezone.utc)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    after = dt.datetime.now(dt.timezone.utc)

    state = hass.states.get("sensor.mainsail_print_eta")
    eta = dt.datetime.strptime(state.state, "%Y-%m-%dT%H:%M:%S%z")

    # The ETA is computed at some point during setup and rounded to the
    # nearest minute, so it is within 30 s of (that moment + time left).
    time_left = dt.timedelta(seconds=1182.94)
    rounding = dt.timedelta(seconds=30)
    assert before + time_left - rounding <= eta <= after + time_left + rounding


async def test_slicer_time_left(hass, get_data):
    """Test."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_slicer_print_time_left_estimate")

    target = (
        get_data["estimated_time"] - get_data["status"]["print_stats"]["print_duration"]
    ) / 3600
    assert state.state == f"{target:.15f}"


async def test_eta_no_current_data(hass, get_data):
    """Test."""
    get_data["status"]["print_stats"]["print_duration"] = 0

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_print_eta")

    assert state.state == "unknown"


async def test_calculate_pct_job(data_for_calculate_pct):
    """Test."""
    assert calculate_pct_job(data_for_calculate_pct) == 0.55


async def test_calculate_pct_job_no_time(data_for_calculate_pct):
    """Test."""
    data_for_calculate_pct["estimated_time"] = 0
    assert calculate_pct_job(data_for_calculate_pct) == 0.5


async def test_calculate_pct_job_no_filament(data_for_calculate_pct):
    """Test."""
    data_for_calculate_pct["filament_total"] = 0
    assert calculate_pct_job(data_for_calculate_pct) == 0.6


async def test_calculate_pct_job_no_filament_no_time(data_for_calculate_pct):
    """test_calculate_pct_job_no_filament_no_time."""

    data_for_calculate_pct["filament_total"] = 0
    data_for_calculate_pct["estimated_time"] = 0
    assert calculate_pct_job(data_for_calculate_pct) == 0.6


@pytest.mark.parametrize("filament_used", [2, 4])
async def test_calculate_pct_job_filament_over_estimate(
    data_for_calculate_pct, filament_used
):
    """Filament used beyond the slicer's total leaves the filament estimate out."""
    data_for_calculate_pct["status"]["print_stats"]["filament_used"] = filament_used
    assert calculate_pct_job(data_for_calculate_pct) == 0.6


async def test_eta_after_start_macro_purge(hass, get_data):
    """A purge longer than the print's filament doesn't hide the ETA.

    Seen on a QIDI Q2: the slicer expected 50 mm, the start macro had already
    purged about 105 mm while file progress was still 1.2%.
    """
    get_data["status"]["print_stats"]["filament_used"] = 105.0
    get_data["status"]["print_stats"]["print_duration"] = 180.0
    get_data["status"]["display_status"]["progress"] = 0.5
    with patch(
        "custom_components.moonraker.MoonrakerDataUpdateCoordinator._async_get_gcode_file_detail",
        return_value={
            "estimated_time": 678,
            "filament_total": 50.0,
            "thumbnails_path": None,
        },
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        before = dt.datetime.now(dt.timezone.utc)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        after = dt.datetime.now(dt.timezone.utc)

    # 180 s at 50%: about 180 s left, rounded to the nearest minute
    eta = dt.datetime.fromisoformat(hass.states.get("sensor.mainsail_print_eta").state)
    time_left = dt.timedelta(seconds=180)
    rounding = dt.timedelta(seconds=30)
    assert before + time_left - rounding <= eta <= after + time_left + rounding
    assert float(hass.states.get("sensor.mainsail_print_time_left").state) == 0.05


async def test_time_left_unknown_before_first_progress(hass, get_data):
    """No progress yet: time left and projected total are unknown, not negative.

    Seen on a QIDI Q2: during the start macro the printer reports progress 0
    while the purge (about 300 mm) is already past the slicer's 50 mm, so
    only the zero progress is left to estimate from.
    """
    get_data["status"]["print_stats"]["filament_used"] = 307.0
    get_data["status"]["print_stats"]["print_duration"] = 180.0
    get_data["status"]["display_status"]["progress"] = 0.0
    with patch(
        "custom_components.moonraker.MoonrakerDataUpdateCoordinator._async_get_gcode_file_detail",
        return_value={
            "estimated_time": 678,
            "filament_total": 50.0,
            "thumbnails_path": None,
        },
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_print_time_left").state == "unknown"
    assert (
        hass.states.get("sensor.mainsail_print_projected_total_duration").state
        == "unknown"
    )
    assert hass.states.get("sensor.mainsail_print_eta").state == "unknown"


async def test_calculate_time_left(data_for_calculate_pct):
    """Projected total and time left in seconds, None without progress."""
    # progress 0.6 and filament 1 of 2: 55% done after 6 s
    assert calculate_projected_total(data_for_calculate_pct) == pytest.approx(6 / 0.55)
    assert calculate_time_left(data_for_calculate_pct) == pytest.approx(6 / 0.55 - 6)

    data_for_calculate_pct["status"]["display_status"]["progress"] = 0.0
    data_for_calculate_pct["status"]["print_stats"]["filament_used"] = 2
    assert calculate_projected_total(data_for_calculate_pct) is None
    assert calculate_time_left(data_for_calculate_pct) is None


async def test_calculate_pct_job_missing_progress(data_for_calculate_pct):
    """Progress defaults to 0 when missing."""
    data_for_calculate_pct["status"]["display_status"]["progress"] = None

    assert calculate_pct_job(data_for_calculate_pct) == 0.25


async def test_calculate_print_progress_file_relative():
    """File-relative progress should use gcode byte offsets."""
    data = {
        "gcode_start_byte": 100,
        "gcode_end_byte": 1100,
        "status": {
            "print_stats": {"filename": "test.gcode"},
            "virtual_sdcard": {"file_position": 600, "progress": 0.2},
            "display_status": {"progress": 0.3},
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.5)


async def test_calculate_print_progress_file_relative_bounds():
    """File-relative progress should clamp to start/end bounds."""
    data = {
        "gcode_start_byte": 100,
        "gcode_end_byte": 1100,
        "status": {
            "print_stats": {"filename": "test.gcode"},
            "virtual_sdcard": {"file_position": 100, "progress": 0.2},
        },
    }

    assert calculate_print_progress(data) == 0.0

    data["status"]["virtual_sdcard"]["file_position"] = 1100
    assert calculate_print_progress(data) == 1.0


async def test_calculate_print_progress_fallback_display_status():
    """Fallback to display_status when file-relative progress isn't available."""
    data = {"status": {"display_status": {"progress": 0.6}}}

    assert calculate_print_progress(data) == pytest.approx(0.6)


async def test_get_progress_value_invalid_status():
    """Invalid status should return no progress."""
    assert _get_progress_value([]) is None


async def test_calculate_print_progress_no_progress_values():
    """Missing progress values should return 0."""
    data = {
        "status": {
            "print_stats": {"filename": "test.gcode"},
            "display_status": {"progress": None},
            "virtual_sdcard": {"progress": None},
        }
    }

    assert calculate_print_progress(data) == 0.0


async def test_calculate_print_progress_invalid_bytes_fallback():
    """Invalid gcode byte offsets should fall back to display_status."""
    data = {
        "gcode_start_byte": "bad",
        "gcode_end_byte": "data",
        "status": {
            "print_stats": {"filename": "test.gcode"},
            "display_status": {"progress": 0.25},
            "virtual_sdcard": {"file_position": 200},
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.25)


async def test_calculate_print_progress_null_bytes():
    """Null gcode byte offsets should fall back to display_status."""
    data = {
        "gcode_start_byte": None,
        "gcode_end_byte": None,
        "status": {
            "print_stats": {"filename": "test.gcode"},
            "display_status": {"progress": 0.7},
            "virtual_sdcard": {"file_position": None},
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.7)


async def test_calculate_print_progress_display_invalid_uses_virtual():
    """Invalid display_status progress should fall back to virtual_sdcard."""
    data = {
        "status": {
            "display_status": {"progress": "bad"},
            "virtual_sdcard": {"progress": 0.45},
        }
    }

    assert calculate_print_progress(data) == pytest.approx(0.45)


async def test_calculate_print_progress_fallback_virtual_sdcard():
    """Fallback to virtual_sdcard when display_status is missing."""
    data = {"status": {"virtual_sdcard": {"progress": 0.4}}}

    assert calculate_print_progress(data) == pytest.approx(0.4)


async def test_calculate_print_progress_invalid_status():
    """Invalid status containers should return 0 progress."""
    assert calculate_print_progress({}) == 0.0
    assert calculate_print_progress({"status": None}) == 0.0
    assert calculate_print_progress(None) == 0.0


async def test_calculate_print_progress_multi_plate_secondary_uses_status():
    """Secondary plates in multi-plate files should not use plate 1 byte offsets."""
    data = {
        "gcode_start_byte": 19813,
        "gcode_end_byte": 4787415,
        "status": {
            "print_stats": {
                "filename": "model.gcode.3mf",
                "plateindex": "2",
            },
            "virtual_sdcard": {
                "file_position": 7390167,
                "file_size": 11143159,
                "plate_index": "2",
                "progress": 0.6632,
            },
            "display_status": {"progress": 0.62},
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.62)


async def test_calculate_print_progress_multi_plate_first_plate_uses_offsets():
    """Plate 1 of a multi-plate file keeps the file-relative calculation."""
    data = {
        "gcode_start_byte": 100,
        "gcode_end_byte": 1100,
        "status": {
            "print_stats": {
                "filename": "model.gcode.3mf",
                "plateindex": "1",
            },
            "virtual_sdcard": {
                "file_position": 600,
                "file_size": 5000,
                "plate_index": "1",
                "progress": 0.12,
            },
            "display_status": {"progress": 0.1},
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.5)


async def test_calculate_print_progress_zero_file_size_uses_offsets():
    """A zero file_size is treated as unknown and does not block the offsets."""
    data = {
        "gcode_start_byte": 100,
        "gcode_end_byte": 1100,
        "status": {
            "print_stats": {"filename": "model.gcode"},
            "virtual_sdcard": {
                "file_position": 350,
                "file_size": 0,
                "progress": 0.9,
            },
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.25)


async def test_calculate_print_progress_multi_plate_print_stats_plateindex():
    """Verify plateindex in print_stats triggers fallback when > 1."""
    data = {
        "gcode_start_byte": 100,
        "gcode_end_byte": 1100,
        "status": {
            "print_stats": {
                "filename": "model.gcode.3mf",
                "plateindex": "3",
            },
            "virtual_sdcard": {
                "file_position": 600,
                "progress": 0.42,
            },
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.42)


async def test_calculate_print_progress_multi_plate_indexes_disagree():
    """Either plate field above 1 triggers the fallback, even if the other is unusable."""
    data = {
        "gcode_start_byte": 100,
        "gcode_end_byte": 1100,
        "status": {
            "print_stats": {
                "filename": "model.gcode.3mf",
                "plateindex": "2",
            },
            "virtual_sdcard": {
                "file_position": 600,
                "plate_index": "unknown",
                "progress": 0.42,
            },
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.42)


async def test_calculate_print_progress_end_byte_exceeds_file_size():
    """Fallback when metadata gcode_end_byte exceeds virtual_sdcard file_size."""
    data = {
        "gcode_start_byte": 100,
        "gcode_end_byte": 5000,
        "status": {
            "print_stats": {"filename": "model.gcode.3mf"},
            "virtual_sdcard": {
                "file_position": 1000,
                "file_size": 2000,
                "progress": 0.5,
            },
            "display_status": {"progress": 0.48},
        },
    }

    assert calculate_print_progress(data) == pytest.approx(0.48)


async def test_no_history_data(
    hass,
    get_data,
    get_printer_info,
    get_printer_objects_list,
    get_camera_info,
    get_gcode_help,
):
    """Test no history."""

    get_history = {"error": "method not found"}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value={
            **get_data,
            **get_printer_info,
            **get_printer_objects_list,
            **get_history,
            **get_camera_info,
            **get_gcode_help,
        },
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_totals_jobs")
    assert state is None


@pytest.mark.parametrize(
    ("time_s", "expected"),
    [
        (0, "0h 0m 0s"),
        (59.4, "0h 0m 59s"),
        (59.7, "0h 1m 0s"),
        (3599.7, "1h 0m 0s"),
    ],
)
async def test_history_times_round_to_whole_seconds(
    hass, get_history, time_s, expected
):
    """Seconds that round up to 60 carry over into minutes and hours."""
    totals = get_history["job_totals"]
    totals["total_print_time"] = time_s
    totals["longest_print"] = time_s

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_totals_print_time").state == expected
    assert hass.states.get("sensor.mainsail_longest_print").state == expected


async def test_double_sensor_data(hass, get_data, get_printer_objects_list):
    """Test."""
    get_printer_objects_list["objects"].append("heater_fan controller_fan")
    get_data["status"]["heater_fan controller_fan"] = {"speed": 0.1234, "rpm": 3000}

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    registry = get_entity_registry(hass)

    assert (
        registry.async_get_entity_id(
            "sensor", DOMAIN, "test_controller_fan_controller_fan"
        )
        is not None
    )

    assert (
        registry.async_get_entity_id("sensor", DOMAIN, "test_heater_fan_controller_fan")
        is not None
    )


async def test_no_fan_sensor(hass, get_data, get_printer_objects_list):
    """Test."""
    get_data["status"].pop("fan")
    get_printer_objects_list["objects"].remove("fan")

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_fan_speed") is None
    assert hass.states.get("sensor.mainsail_fan_rpm") is None


async def test_no_fan_rpm(hass, get_data, get_printer_objects_list):
    """Test."""
    get_data["status"]["fan"]["rpm"] = None

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_fan_rpm") is None
    assert hass.states.get("sensor.mainsail_fan_speed").state == "51.23"

    # Already None in the data
    assert hass.states.get("sensor.mainsail_heater_fan_rpm") is None
    assert hass.states.get("sensor.mainsail_fan_case_rpm") is None

    # Field missing from the data
    assert hass.states.get("sensor.mainsail_missing_config_rpm") is None


async def test_stopped_fan_rpm(hass, get_data, get_printer_objects_list):
    """Test a stopped fan with a tachometer still gets an RPM sensor."""
    get_data["status"]["temperature_fan fan_temp"]["rpm"] = 0.0
    get_data["status"]["heater_fan heater_fan"]["rpm"] = 0.0
    get_data["status"]["fan"]["rpm"] = 0.0

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_fan_temp_rpm").state == "0.0"
    assert hass.states.get("sensor.mainsail_heater_fan_rpm").state == "0.0"
    assert hass.states.get("sensor.mainsail_fan_rpm").state == "0.0"


async def test_multi_mcu_sensor_data(hass, get_data, get_printer_objects_list):
    """Test."""
    get_printer_objects_list["objects"].append("mcu Extruder")
    get_data["status"]["mcu Extruder"] = {
        "last_stats": {
            "mcu_awake": 0.031,
            "mcu_task_avg": 0.000002,
            "mcu_task_stddev": 0.000012,
        },
    }

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    registry = get_entity_registry(hass)

    assert (
        registry.async_get_entity_id("sensor", DOMAIN, "test_mcu_Extruder_load")
        is not None
    )

    assert (
        registry.async_get_entity_id("sensor", DOMAIN, "test_mcu_Extruder_awake")
        is not None
    )


async def test_multi_mcu_sensor_missing_data(hass, get_data, get_printer_objects_list):
    """Test."""
    get_printer_objects_list["objects"].append("mcu Extruder")
    get_data["status"]["mcu Extruder"] = {
        "last_stats": None,
    }

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    registry = get_entity_registry(hass)

    assert (
        registry.async_get_entity_id("sensor", DOMAIN, "test_mcu_Extruder_load")
        is not None
    )

    assert (
        registry.async_get_entity_id("sensor", DOMAIN, "test_mcu_Extruder_awake")
        is not None
    )


async def test_current_layer_not_in_info(hass, get_data):
    """Test."""
    get_data["status"]["print_stats"]["info"].pop("current_layer")

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_current_layer")
    assert state.state == "51"


async def test_total_layer_not_in_info(hass, get_data):
    """Test."""
    get_data["status"]["print_stats"]["info"].pop("total_layer")

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_total_layer")
    assert state.state == "313"


async def test_total_layer_info_is_none(hass, get_data):
    """Test."""
    get_data["status"]["print_stats"]["info"] = None

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_total_layer")
    assert state.state == "313"


async def test_total_layer_in_info_0(hass, get_data):
    """Test."""
    get_data["status"]["print_stats"]["info"]["total_layer"] = 0

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_total_layer")
    assert state.state == "313"


async def test_total_layer_in_info_is_none(hass, get_data):
    """Test."""
    get_data["status"]["print_stats"]["info"]["total_layer"] = None

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_total_layer")
    assert state.state == "313"


async def test_total_layer_parses_string_info():
    """Use total layer reported as a string."""
    data = {"status": {"print_stats": {"info": {"total_layer": "12"}}}}

    assert calculate_total_layer(data) == 12


async def test_total_layer_uses_layer_count_string():
    """Fallback to parsed layer count when info is empty."""
    data = {
        "status": {"print_stats": {"info": {"total_layer": 0}}},
        "layer_count": "33.0",
    }

    assert calculate_total_layer(data) == 33


async def test_total_layer_uses_virtual_sdcard():
    """Fallback to virtual_sdcard total layer when info is empty."""
    data = {
        "status": {
            "print_stats": {"info": {"total_layer": 0}},
            "virtual_sdcard": {"total_layer": 128},
        }
    }

    assert calculate_total_layer(data) == 128


async def test_total_layer_calculated_from_object_height():
    """Calculate total layers using height metadata."""
    data = {
        "status": {"print_stats": {"info": {"total_layer": 0}}},
        "layer_count": 0,
        "object_height": 8.4,
        "layer_height": 0.2,
        "first_layer_height": None,
    }

    assert calculate_total_layer(data) == 42


async def test_total_layer_invalid_metadata_returns_zero():
    """Return zero when height metadata is not usable."""
    data = {
        "status": {"print_stats": {"info": {"total_layer": 0}}},
        "layer_count": 0,
        "object_height": "bad",
        "layer_height": "bad",
    }

    assert calculate_total_layer(data) == 0


async def test_missing_estimated_time(hass, get_data, get_printer_info):
    """Test."""
    del get_data["estimated_time"]

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value={**get_data, **get_printer_info},
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_slicer_print_time_left_estimate")
    assert state.state == "0"

    state2 = hass.states.get("sensor.mainsail_slicer_print_duration_estimate")
    assert state2.state == "0"


async def test_current_layer_calculated():
    """Test."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 42


async def test_current_layer_calculated_layer_height_str():
    """Test."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": "0.2",
    }
    assert calculate_current_layer(data) == 42


async def test_current_layer_info_float_str():
    """Return current layer when the info value is a float string."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {"current_layer": "22.0"},
            }
        },
        "layer_height": 0,
    }
    assert calculate_current_layer(data) == 22


async def test_current_layer_calculated_layer_height_0():
    """Test."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0,
    }
    assert calculate_current_layer(data) == 0


async def test_current_layer_calculate_missing_layer_height():
    """Test."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 0


async def test_current_layer_calculated_partial_info():
    """Test."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {},
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 42


async def test_current_layer_uses_virtual_sdcard_filename():
    """Use virtual_sdcard file path when print_stats filename is empty."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "",
                "print_duration": 120,
                "info": {},
            },
            "virtual_sdcard": {"file_path": "TheUniverse.gcode"},
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 42


async def test_current_layer_uses_virtual_sdcard_value():
    """Use virtual_sdcard layer when print_stats info is invalid."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {"current_layer": 0},
            },
            "virtual_sdcard": {"current_layer": 21},
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 21


async def test_current_layer_calculated_no_layer_bounce_from_z_jitter():
    """Do not bounce layers from toolhead Z jitter within one logical layer."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {"current_layer": 0},
            },
            "toolhead": {"position": [0, 0, 8.302]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }

    layers = []
    for z_height in (8.302, 8.298, 8.302):
        data["status"]["toolhead"]["position"][2] = z_height
        layers.append(calculate_current_layer(data))

    assert layers == [41, 41, 41]


async def test_current_layer_zero_info_fallback():
    """Ensure we fall back when current layer info is stuck at zero."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {"current_layer": 0, "total_layer": 0},
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 42


async def test_current_layer_defaults_first_layer_height():
    """Default first layer height to layer height when missing."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {},
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 42


async def test_current_layer_non_numeric_position():
    """Return 0 when Z height cannot be interpreted."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {},
            },
            "toolhead": {"position": [0, 0, "bad-data"]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 0


async def test_current_layer_negative_progress_clamped():
    """Clamp calculated layer at zero when Z is below first layer."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {},
            },
            "toolhead": {"position": [0, 0, 0.1]},
        },
        "first_layer_height": 0.4,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 0


async def test_current_layer_returns_zero_from_info_when_no_fallback():
    """Surface the reported layer when fallback cannot compute."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 120,
                "info": {"current_layer": 0},
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "layer_height": 0,
    }
    assert calculate_current_layer(data) == 0


async def test_current_layer_preheating():
    """Ensure we report 0 while the job is still in preparation."""
    data = {
        "status": {
            "print_stats": {
                "state": PRINTSTATES.PRINTING.value,
                "filename": "TheUniverse.gcode",
                "print_duration": 0,
                "info": {},
            },
            "toolhead": {"position": [0, 0, 8.4]},
        },
        "first_layer_height": 0.2,
        "layer_height": 0.2,
    }
    assert calculate_current_layer(data) == 0


async def test_update_no_system_update(hass, get_machine_update_status):
    """Test update available."""
    del get_machine_update_status["version_info"]["system"]

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entity = entity_registry.async_get("sensor.mainsail_machine_update_system")
    assert entity is None


async def test_update_no_info_item(hass, get_machine_update_status):
    """Test update available."""
    get_machine_update_status["version_info"]["mainsail"] = {}

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entity = entity_registry.async_get("sensor.mainsail_version_mainsail")
    assert entity is None

    entity = entity_registry.async_get("sensor.mainsail_machine_update_system")
    assert entity is not None


async def test_optional_sensor_is_none(hass, get_default_api_response):
    """Test."""
    get_default_api_response["status"]["temperature_sensor mcu_temp"]["temperature"] = (
        None
    )
    del get_default_api_response["queued_jobs"]

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value={**get_default_api_response},
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entity = entity_registry.async_get("sensor.mainsail_mcu_temp")
    assert entity is not None

    state = hass.states.get("sensor.mainsail_mcu_temp")
    assert state.state == "unknown"

    entity = entity_registry.async_get("sensor.mainsail_queue_state")
    assert entity is None

    entity = entity_registry.async_get("sensor.mainsail_jobs_in_queue")
    assert entity is None


async def test_spoolman_spool_id_sensor_created(hass, get_default_api_response):
    """Create Spool ID sensor when Moonraker/Klipper returns a spool_id."""
    spoolman_status = {
        "spoolman_connected": True,
        "pending_reports": [],
        "spool_id": 1,  # arbitrary test value
    }

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return spoolman_status
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entity_registry = get_entity_registry(hass)
    entries = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)

    spool_entry = next(
        (e for e in entries if e.unique_id == f"{config_entry.entry_id}_spool_id"),
        None,
    )
    assert spool_entry is not None

    state = hass.states.get(spool_entry.entity_id)
    assert state is not None
    assert state.state == "1"


async def test_queue_and_spoolman_sensors_add_no_printer_objects(
    hass, get_default_api_response
):
    """Queue and Spoolman sensors don't add objects to the printer query."""
    spoolman_status = {
        "spoolman_connected": True,
        "pending_reports": [],
        "spool_id": 1,
    }

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return spoolman_status
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_queue_state") is not None
    assert hass.states.get("sensor.mainsail_spool_id") is not None
    query_objects = hass.data[DOMAIN][config_entry.entry_id].query_obj["objects"]
    # A bare string subscription such as ("queue_state") used to add the
    # objects "q" and "s" with fields "u" and "p".
    assert "q" not in query_objects
    assert "s" not in query_objects


async def test_spoolman_spool_id_sensor_not_created_on_error(
    hass, get_default_api_response
):
    """Expose Spool ID sensor with state 'unknown' when Moonraker/Klipper returns null."""
    spoolman_status = {"error": "not configured"}

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return spoolman_status
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entity_registry = get_entity_registry(hass)
    entries = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)

    spool_entry = next(
        (e for e in entries if e.unique_id == f"{config_entry.entry_id}_spool_id"),
        None,
    )
    assert spool_entry is None


async def test_spoolman_spool_id_sensor_null_value(hass, get_default_api_response):
    """Do not create Spool ID sensor when Moonraker reports a spoolman error."""
    spoolman_status = {
        "spoolman_connected": True,
        "pending_reports": [],
        "spool_id": None,
    }

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return spoolman_status
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entity_registry = get_entity_registry(hass)
    entries = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)

    spool_entry = next(
        (e for e in entries if e.unique_id == f"{config_entry.entry_id}_spool_id"),
        None,
    )
    assert spool_entry is not None

    state = hass.states.get(spool_entry.entity_id)
    assert state is not None
    # When native_value is None, HA state shows as "unknown"
    assert state.state == "unknown"


async def test_spoolman_spool_id_sensor_not_created_when_spool_id_missing(
    hass, get_default_api_response, caplog
):
    """Do not create Spool ID sensor when Moonraker reports no spoolman status."""

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return {}
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entity_registry = get_entity_registry(hass)
    entries = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)

    spool_entry = next(
        (e for e in entries if e.unique_id == f"{config_entry.entry_id}_spool_id"),
        None,
    )
    assert spool_entry is None
    assert "Error while setting up moonraker platform" not in caplog.text


async def test_spoolman_spool_id_sensor_spool_id_lost(hass, get_default_api_response):
    """Show 'unknown' when a later spoolman status has no spool_id."""
    spoolman_status = {
        "spoolman_connected": True,
        "pending_reports": [],
        "spool_id": 1,
    }

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return spoolman_status
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get("sensor.mainsail_spool_id").state == "1"

        spoolman_status = {"error": "not configured"}
        await hass.data[DOMAIN][config_entry.entry_id].async_refresh()
        await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_spool_id").state == "unknown"


U1_FILAMENT_VENDOR = ["Vendor1", "Vendor2", "Vendor3", "Vendor4"]
U1_FILAMENT_TYPE = ["PLA", "PETG", "ABS", "TPU"]
U1_FILAMENT_SUB_TYPE = ["SubType1", "SubType2", "SubType3", "SubType4"]
U1_FILAMENT_COLOR_RGBA = ["E2DEDBFF", "E72F1DFF", "F4C032FF", "080A0DFF"]
U1_FILAMENT_OFFICIAL = [True, False, True, False]
U1_FILAMENT_SKU = [900000, 900002, 900003, 900001]
U1_FILAMENT_EDIT = [True, False, True, False]
U1_FILAMENT_SOFT = [False, True, False, True]


def _u1_print_task_config():
    return {
        "filament_vendor": list(U1_FILAMENT_VENDOR),
        "filament_type": list(U1_FILAMENT_TYPE),
        "filament_sub_type": list(U1_FILAMENT_SUB_TYPE),
        "filament_color_rgba": list(U1_FILAMENT_COLOR_RGBA),
        "filament_official": list(U1_FILAMENT_OFFICIAL),
        "filament_sku": list(U1_FILAMENT_SKU),
        "filament_edit": list(U1_FILAMENT_EDIT),
        "filament_soft": list(U1_FILAMENT_SOFT),
    }


async def _setup_with_print_task_config(hass, get_default_api_response, config):
    """Set up the integration with Klipper reporting the given print_task_config."""

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return {"error": "not configured"}
        response = {**get_default_api_response}
        if method == "printer.objects.query" and "print_task_config" in kwargs.get(
            "objects", {}
        ):
            response["status"] = {
                **get_default_api_response["status"],
                "print_task_config": config,
            }
        return response

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    return config_entry


async def test_u1_filament_sensor_created(hass, get_default_api_response):
    """Create u1 filament sensor for the u1 print_task_config result."""
    await _setup_with_print_task_config(
        hass, get_default_api_response, _u1_print_task_config()
    )

    for index in range(4):
        state = hass.states.get(f"sensor.mainsail_e{index}_filament_info")
        assert state is not None
        assert state.state == f"#{U1_FILAMENT_COLOR_RGBA[index]}"
        assert state.attributes.get("vendor") == U1_FILAMENT_VENDOR[index]
        assert state.attributes.get("type") == U1_FILAMENT_TYPE[index]
        assert state.attributes.get("sub_type") == U1_FILAMENT_SUB_TYPE[index]
        assert state.attributes.get("official") == U1_FILAMENT_OFFICIAL[index]
        assert state.attributes.get("sku") == U1_FILAMENT_SKU[index]
        assert state.attributes.get("edit") == U1_FILAMENT_EDIT[index]
        assert state.attributes.get("soft") == U1_FILAMENT_SOFT[index]
        assert "color_rgba" not in state.attributes


async def test_u1_filament_sensor_not_created_without_print_task_config(
    hass, get_default_api_response
):
    """Do not create u1 filament sensors when Klipper has no print_task_config."""
    config_entry = await _setup_with_print_task_config(
        hass, get_default_api_response, {}
    )

    entity_registry = get_entity_registry(hass)
    entries = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)
    assert not [e for e in entries if e.unique_id.endswith("_filament_info")]
    assert hass.states.get("sensor.mainsail_bed_temperature") is not None


async def test_u1_filament_sensor_query_failure(hass, get_default_api_response, caplog):
    """A failing print_task_config probe does not abort sensor setup."""

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return {"error": "not configured"}
        if method == "printer.objects.query" and "print_task_config" in kwargs.get(
            "objects", {}
        ):
            raise TimeoutError
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_e0_filament_info") is None
    assert hass.states.get("sensor.mainsail_bed_temperature") is not None
    assert "Error while setting up moonraker platform" not in caplog.text


async def test_u1_filament_sensor_partial_print_task_config(
    hass, get_default_api_response
):
    """Missing or short attribute lists only drop those attributes."""
    config = {
        "filament_color_rgba": list(U1_FILAMENT_COLOR_RGBA),
        "filament_vendor": ["Vendor1", "Vendor2"],
    }
    await _setup_with_print_task_config(hass, get_default_api_response, config)

    assert hass.states.get("sensor.mainsail_bed_temperature") is not None
    state = hass.states.get("sensor.mainsail_e1_filament_info")
    assert state.state == f"#{U1_FILAMENT_COLOR_RGBA[1]}"
    assert state.attributes.get("vendor") == "Vendor2"
    assert "type" not in state.attributes
    state = hass.states.get("sensor.mainsail_e3_filament_info")
    assert state.state == f"#{U1_FILAMENT_COLOR_RGBA[3]}"
    assert "vendor" not in state.attributes


async def test_u1_filament_sensor_update(hass, get_default_api_response):
    """Attributes follow the latest print_task_config, dropping removed fields."""
    config = _u1_print_task_config()
    config_entry = await _setup_with_print_task_config(
        hass, get_default_api_response, config
    )

    config["filament_color_rgba"][0] = "000000FF"
    del config["filament_vendor"]
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=lambda method, *args, **kwargs: {
            **get_default_api_response,
            "status": {
                **get_default_api_response["status"],
                "print_task_config": config,
            },
        },
    ):
        await hass.data[DOMAIN][config_entry.entry_id].async_refresh()
        await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_e0_filament_info")
    assert state.state == "#000000FF"
    assert "vendor" not in state.attributes
    assert state.attributes.get("type") == U1_FILAMENT_TYPE[0]


async def test_hall_filament_width_sensor_diameter_and_raw_created(
    hass, get_data, get_printer_objects_list
):
    """Create Diameter/Raw sensors when hall_filament_width_sensor exposes those keys."""
    if "hall_filament_width_sensor" not in get_printer_objects_list["objects"]:
        get_printer_objects_list["objects"].append("hall_filament_width_sensor")

    get_data["status"]["hall_filament_width_sensor"] = {
        "is_active": True,
        "Diameter": 1.75,
        "Raw": 1234,
    }

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    diameter = hass.states.get("sensor.mainsail_filament_width_sensor_diameter")
    raw = hass.states.get("sensor.mainsail_filament_width_sensor_raw")

    assert diameter is not None
    assert diameter.state == "1.75"

    assert raw is not None
    assert raw.state == "1234"


async def test_named_hall_filament_width_sensor_diameter_and_raw(
    hass, get_data, get_printer_objects_list
):
    """A named hall filament width sensor's sensors use its name."""
    get_printer_objects_list["objects"].append("hall_filament_width_sensor left")
    get_data["status"]["hall_filament_width_sensor left"] = {
        "is_active": True,
        "Diameter": 1.75,
        "Raw": 1234,
    }

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    diameter = hass.states.get("sensor.mainsail_left_diameter")
    raw = hass.states.get("sensor.mainsail_left_raw")
    assert diameter.state == "1.75"
    assert diameter.attributes["friendly_name"] == "mainsail Left Diameter"
    assert raw.state == "1234"
    assert raw.attributes["friendly_name"] == "mainsail Left Raw"


async def test_hall_filament_width_sensor_diameter_and_raw_not_created_when_missing(
    hass, get_data, get_printer_objects_list
):
    """Do not create Diameter/Raw sensors when the keys are absent."""
    if "hall_filament_width_sensor" not in get_printer_objects_list["objects"]:
        get_printer_objects_list["objects"].append("hall_filament_width_sensor")

    # Keys absent -> should not create entities
    get_data["status"]["hall_filament_width_sensor"] = {"is_active": True}

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_filament_width_sensor_diameter") is None
    assert hass.states.get("sensor.mainsail_filament_width_sensor_raw") is None


async def test_optional_sensors_ignores_empty_object_name(
    hass, get_printer_objects_list
):
    """Empty object names in objects list should be ignored safely."""
    # Inject an empty/whitespace object name to exercise `if not split_obj: continue`
    get_printer_objects_list["objects"].append("")
    get_printer_objects_list["objects"].append("   ")

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)

    # If the guard works, setup completes without raising.
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def test_toolhead_position_short_list(hass, get_data):
    """Position sensors are unavailable while the position list is too short."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][config_entry.entry_id]

    get_data["status"]["toolhead"]["position"] = []
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_toolhead_position_z")
    assert state.state == "unavailable"


async def test_optional_sensors_follow_up_query_error(hass, get_default_api_response):
    """Optional sensors are skipped when the setup probe query fails."""
    probed = {"bme280 bme280_temp", "heater_fan heater_fan", "fan"}
    probes = []

    def call_method(method, **kwargs):
        objects = kwargs.get("objects") or {}
        # The setup probe asks for every field of the probed objects at once.
        if probed <= set(objects) and all(v is None for v in objects.values()):
            probes.append(method)
            return {"error": {"code": 503, "message": "Klippy Host not connected"}}
        return get_default_api_response

    with patch("moonraker_api.MoonrakerClient.call_method", side_effect=call_method):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert config_entry.state.value == "loaded"
    assert probes == ["printer.objects.query"]
    assert hass.states.get("sensor.mainsail_bme280_temp_pressure") is None
    assert hass.states.get("sensor.mainsail_heater_fan_rpm") is None
    assert hass.states.get("sensor.mainsail_fan_rpm") is None
    assert hass.states.get("sensor.mainsail_bed_temperature") is not None


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"status": {}},
        {"system_info": {"cpu_info": {"total_memory": 100}}, "status": {}},
        {
            "system_info": {"cpu_info": {"total_memory": 100}},
            "status": {"system_stats": {"memavail": None}},
        },
        {
            "system_info": {"cpu_info": {}},
            "status": {"system_stats": {"memavail": 25}},
        },
    ],
)
def test_calculate_memory_used_missing_data(data):
    """Missing memory figures give no value instead of an error."""
    assert calculate_memory_used(data) is None


def test_calculate_memory_used():
    """Memory used is a percentage of the total."""
    data = {
        "system_info": {"cpu_info": {"total_memory": 100}},
        "status": {"system_stats": {"memavail": 25}},
    }
    assert calculate_memory_used(data) == 75


async def _setup_with_print_exception(hass, get_default_api_response, exception):
    """Set up the integration with print_stats reporting the given exception."""

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return {"error": "not configured"}
        response = {**get_default_api_response}
        response["status"] = {
            **get_default_api_response["status"],
            "print_stats": {
                **get_default_api_response["status"]["print_stats"],
                "exception": exception,
            },
        }
        return response

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    return config_entry


async def test_print_exception_sensor_created(hass, get_default_api_response):
    """Report the reason the printer gives for stopping."""
    await _setup_with_print_exception(
        hass,
        get_default_api_response,
        {"id": 523, "message": "e0_filament runout", "level": 2},
    )

    state = hass.states.get("sensor.mainsail_current_print_exception")
    assert state is not None
    assert state.state == "e0_filament runout"
    assert state.attributes["id"] == 523
    assert state.attributes["level"] == 2


async def test_print_exception_sensor_empty_exception(hass, get_default_api_response):
    """An empty exception object still gets a sensor, with nothing to report."""
    await _setup_with_print_exception(hass, get_default_api_response, {})

    state = hass.states.get("sensor.mainsail_current_print_exception")
    assert state.state == ""
    assert "id" not in state.attributes
    assert "level" not in state.attributes


async def test_print_exception_sensor_not_a_mapping(hass, get_default_api_response):
    """An exception that is not an object reports no message."""
    await _setup_with_print_exception(hass, get_default_api_response, "runout")

    state = hass.states.get("sensor.mainsail_current_print_exception")
    assert state.state == ""
    assert "id" not in state.attributes


async def test_print_exception_sensor_not_created_without_field(hass):
    """Klipper does not report print_stats.exception, so there is no sensor."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_current_print_exception") is None
    assert hass.states.get("sensor.mainsail_bed_temperature") is not None


async def test_print_exception_sensor_query_failure(
    hass, get_default_api_response, caplog
):
    """A failing exception probe does not abort sensor setup."""

    def _call_method_side_effect(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return {"error": "not configured"}
        if method == "printer.objects.query" and kwargs.get("objects") == {
            "print_stats": ["exception"]
        }:
            raise TimeoutError
        return {**get_default_api_response}

    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_call_method_side_effect,
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get("sensor.mainsail_current_print_exception") is None
    assert hass.states.get("sensor.mainsail_bed_temperature") is not None
    assert "Error while setting up moonraker platform" not in caplog.text


async def test_print_exception_sensor_without_print_stats(
    hass, get_default_api_response, caplog
):
    """While Klipper restarts, print_stats is missing and the sensor is unavailable."""
    config_entry = await _setup_with_print_exception(
        hass,
        get_default_api_response,
        {"id": 523, "message": "e0_filament runout", "level": 2},
    )
    coordinator = hass.data[DOMAIN][config_entry.entry_id]

    data = {**coordinator.data, "status": {**coordinator.data["status"]}}
    del data["status"]["print_stats"]
    coordinator.async_set_updated_data(data)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.mainsail_current_print_exception")
    assert state.state == "unavailable"
    assert "Unexpected error updating listener" not in caplog.text


def test_print_exception_sensor_created_without_print_stats():
    """A sensor created while print_stats is missing starts unavailable."""
    coordinator = MagicMock()
    coordinator.data = {"status": {}}
    description = MoonrakerSensorDescription(
        key="print_exception",
        name="Current Print Exception",
        value_fn=_print_exception_message,
        extra_state_fn=_print_exception_attributes,
    )

    sensor = MoonrakerSensor(coordinator, MagicMock(entry_id="test"), description)

    assert sensor._attr_available is False
    assert sensor.extra_state_attributes is None
