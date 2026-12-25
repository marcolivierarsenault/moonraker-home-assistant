"""Constants for Moonraker."""

from enum import Enum

from homeassistant.const import Platform

# Base component constants
DOMAIN = "moonraker"
DOMAIN_DATA = f"{DOMAIN}_data"
VERSION = "1.16.0"
MANIFACTURER = "@marcolivierarsenault"

# Platforms
PLATFORMS = [
    Platform.SENSOR,
    Platform.CAMERA,
    Platform.BUTTON,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.LIGHT,
]

CONF_API_KEY = "api_key"
CONF_URL = "url"
CONF_PORT = "port"
CONF_TLS = "tls"
CONF_PRINTER_NAME = "printer_name"
CONF_OPTION_CAMERA_STREAM = "camera_stream_url"
CONF_OPTION_CAMERA_SNAPSHOT = "camera_snapshot_url"
CONF_OPTION_POLLING_RATE = "polling_rate"

# Polling intervals in seconds
DEFAULT_POLLING_RATE = 30
MIN_POLLING_RATE = 1
PRINTING_POLLING_RATE = 2

# Pushed changes to settings and states are passed to entities at most once
# per this many seconds (a print state change is passed on straight away)
PUSH_UPDATE_INTERVAL = 1

# Moonraker websocket notifications
NOTIFY_FILELIST_CHANGED = "notify_filelist_changed"
NOTIFY_KLIPPY_DISCONNECTED = "notify_klippy_disconnected"
NOTIFY_KLIPPY_READY = "notify_klippy_ready"
NOTIFY_KLIPPY_SHUTDOWN = "notify_klippy_shutdown"
NOTIFY_STATUS_UPDATE = "notify_status_update"

CONF_OPTION_QUIET_UNREACHABLE = "quiet_unreachable_devices"
CONF_OPTION_CAMERA_PORT = "camera_port"
CONF_OPTION_THUMBNAIL_PORT = "thumbnail_port"

# API dict keys
DEVICE_TYPE = "device_type"
HOSTNAME = "hostname"
OBJ = "objects"

# API timeout
TIMEOUT = 10

# U1 Custom Filament Attributes
U1_PRINT_TASK_CONFIG = "print_task_config"
U1_FILAMENT_ATTRIBUTES = [
    "filament_color_rgba",
    "filament_vendor",
    "filament_type",
    "filament_sub_type",
    "filament_official",
    "filament_sku",
    "filament_edit",
    "filament_soft",
]

# U1 Camera
# The U1's stock camera picture, renewed only while camera.start_monitor is
# repeated; the firmware stops the camera 6 minutes after the last call.
U1_CAMERA_SNAPSHOT_URL = "/server/files/camera/monitor.jpg"
# Well inside that window, so a missed call does not stop the camera and it
# comes back soon after a printer restart.
U1_CAMERA_MONITOR_INTERVAL = 60
# CONNECTION DATA
DEFAULT_PORT = 7125


class METHODS(Enum):
    """API methods."""

    HOST_RESTART = "machine.reboot"
    HOST_SHUTDOWN = "machine.shutdown"
    MACHINE_DEVICE_POWER_DEVICES = "machine.device_power.devices"
    MACHINE_DEVICE_POWER_GET_DEVICE = "machine.device_power.get_device"
    MACHINE_DEVICE_POWER_POST_DEVICE = "machine.device_power.post_device"
    MACHINE_SERVICES_START = "machine.services.start"
    MACHINE_SERVICES_STOP = "machine.services.stop"
    MACHINE_SERVICES_RESTART = "machine.services.restart"
    MACHINE_UPDATE_REFRESH = "machine.update.refresh"
    MACHINE_UPDATE_STATUS = "machine.update.status"
    MACHINE_SYSTEM_INFO = "machine.system_info"
    PRINTER_EMERGENCY_STOP = "printer.emergency_stop"
    PRINTER_INFO = "printer.info"
    PRINTER_GCODE_HELP = "printer.gcode.help"
    PRINTER_GCODE_SCRIPT = "printer.gcode.script"
    PRINTER_OBJECTS_LIST = "printer.objects.list"
    PRINTER_OBJECTS_QUERY = "printer.objects.query"
    PRINTER_OBJECTS_SUBSCRIBE = "printer.objects.subscribe"
    PRINTER_PRINT_CANCEL = "printer.print.cancel"
    PRINTER_PRINT_PAUSE = "printer.print.pause"
    PRINTER_PRINT_RESUME = "printer.print.resume"
    PRINTER_FIRMWARE_RESTART = "printer.firmware_restart"
    SERVER_FILES_GET_DIRECTORY = "server.files.get_directory"
    SERVER_FILES_METADATA = "server.files.metadata"
    SERVER_HISTORY_TOTALS = "server.history.totals"
    SERVER_HISTORY_RESET_TOTALS = "server.history.reset_totals"
    SERVER_JOB_QUEUE_STATUS = "server.job_queue.status"
    SERVER_JOB_QUEUE_START = "server.job_queue.start"
    SERVER_JOB_QUEUE_POST_JOB = "server.job_queue.post_job"
    SERVER_JOB_QUEUE_DELETE_JOB = "server.job_queue.delete_job"
    SERVER_RESTART = "server.restart"
    SERVER_WEBCAMS_LIST = "server.webcams.list"
    SERVER_SPOOLMAN_ID = "server.spoolman.status"
    SNAPMAKER_CAMERA_START_MONITOR = "camera.start_monitor"


class ExtendedEnum(Enum):
    """Extended Enum class."""

    @classmethod
    def list(cls):
        """Return a list of all enum values."""
        return [c.value for c in cls]


class PRINTSTATES(ExtendedEnum):
    """Printer state."""

    STANDBY = "standby"
    PRINTING = "printing"
    PAUSED = "paused"
    COMPLETE = "complete"
    CANCELLED = "cancelled"
    ERROR = "error"


class PRINTERSTATES(ExtendedEnum):
    """Printer state."""

    READY = "ready"
    STARTUP = "startup"
    SHUTDOWN = "shutdown"
    ERROR = "error"


# Image files the thumbnail camera can fall back to in a thumbnail folder
THUMBNAIL_EXTENSIONS = (".png", ".jpg", ".jpeg")
# Folder images tried when the named thumbnail is missing, largest first
MAX_FALLBACK_THUMBNAILS = 3
