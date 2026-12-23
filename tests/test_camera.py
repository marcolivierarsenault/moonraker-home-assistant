"""test moonraker camera."""

import datetime as dt
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import ClientError
from homeassistant.components import camera
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from PIL import Image
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.moonraker.camera import MAX_FALLBACK_THUMBNAILS
from custom_components.moonraker.const import DOMAIN, METHODS, PRINTSTATES

from .const import MOCK_CONFIG, MOCK_OPTIONS
from custom_components.moonraker.const import (
    CONF_API_KEY,
    CONF_TLS,
    CONF_OPTION_CAMERA_STREAM,
    CONF_OPTION_CAMERA_SNAPSHOT,
    CONF_OPTION_CAMERA_PORT,
    CONF_OPTION_THUMBNAIL_PORT,
)


@pytest.fixture(name="bypass_connect_client", autouse=True)
def bypass_connect_client_fixture():
    """Skip calls to get data from API."""
    with patch("custom_components.moonraker.MoonrakerApiClient.start"):
        yield


async def test_camera_services(hass, caplog):
    """Test camera services."""

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_webcam")

    assert entry is not None
    assert (
        "Connecting to camera: http://1.2.3.4:80/webcam/?action=stream" in caplog.text
    )


async def test_camera_services_full_path(hass, get_camera_info, caplog):
    """Test camera services."""
    get_camera_info["webcams"][0]["stream_url"] = (
        "http://1.2.3.4/webcam/?action=2stream"
    )
    get_camera_info["webcams"][0]["snapshot_url"] = (
        "http://1.2.3.4/webcam/?action=2snapshot"
    )
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_webcam")

    assert entry is not None
    assert "Connecting to camera: http://1.2.3.4/webcam/?action=2stream" in caplog.text


async def test_two_cameras_services(hass, get_camera_info):
    """Test cameras Services."""
    get_camera_info["webcams"].append(
        {
            "name": "webcam2",
            "stream_url": "/webcam2/?action=stream",
            "snapshot_url": "/webcam2/?action=snapshot",
        }
    )

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    assert entity_registry.async_get("camera.mainsail_webcam") is not None
    assert entity_registry.async_get("camera.mainsail_webcam2") is not None


async def test_two_cameras_same_name_services(hass, get_camera_info):
    """Test two cameras same name."""
    get_camera_info["webcams"].append(
        {
            "name": "webcam",
            "stream_url": "/webcam/?action=stream",
            "snapshot_url": "/webcam/?action=snapshot",
        }
    )

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    assert entity_registry.async_get("camera.mainsail_webcam") is not None
    assert entity_registry.async_get("camera.mainsail_webcam_2") is not None


async def test_setup_thumbnail_camera(hass, get_data):
    """Test setup thumbnail camera."""
    get_data["status"]["print_stats"]["filename"] = "CE3E3V2_picture_frame_holder.gcode"

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_thumbnail")

    assert entry is not None


async def test_hardcoded_camera_empty_list(hass, get_default_api_response):
    """Test hardcoded camera."""
    get_default_api_response["webcams"] = []

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_webcam")

    assert entry is not None


async def test_hardcoded_camera_API_error(hass, get_default_api_response):
    """Test hardcoded camera."""
    get_default_api_response["webcams"] = None

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_webcam")

    assert entry is not None


async def test_thumbnail_camera_image(
    hass, aioclient_mock, get_data, _moonraker_default_mock
):
    """Test thumbnail camera image."""

    get_data["status"]["print_stats"]["filename"] = "CE3E3V2_picture_frame_holder.gcode"

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = (
        "http://1.2.3.4/server/files/gcodes/.thumbs/CE3E3V2_picture_frame_holder.png"
    )

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_camera_from_img_to_none(hass, aioclient_mock):
    """Test thumbnail camera from img to none."""

    del aioclient_mock

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(Exception):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_no_thumbnail(hass, get_data):
    """Test setup thumbnail camera."""
    get_data["status"]["print_stats"]["filename"] = ""

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_thumbnail")

    assert entry is not None


async def test_thumbnail_not_printing(hass, aioclient_mock, get_data):
    """Test setup thumbnail camera."""
    get_data["status"]["print_stats"]["state"] = PRINTSTATES.STANDBY.value

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = (
        "http://1.2.3.4/server/files/gcodes/.thumbs/CE3E3V2_picture_frame_holder.png"
    )

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    with pytest.raises(Exception):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_no_thumbnail_after_update(
    hass,
    aioclient_mock,
    get_data,
):
    """Test setup thumbnail camera."""

    get_data["status"]["print_stats"]["filename"] = "CE3E3V2_picture_frame_holder.gcode"

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = (
        "http://1.2.3.4/server/files/gcodes/.thumbs/CE3E3V2_picture_frame_holder.png"
    )

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")

    get_data["status"]["print_stats"]["filename"] = ""

    async_fire_time_changed(
        hass,
        dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5),
    )
    await hass.async_block_till_done()

    with pytest.raises(Exception):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_data_failing(
    hass, get_data, get_printer_info, get_camera_info
):
    """Test setup thumbnail camera."""

    get_data["status"]["print_stats"]["filename"] = "CE3E3V2_picture_frame_holder.gcode"
    del get_data["thumbnails"]
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        return_value={**get_data, **get_printer_info, **get_camera_info},
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_thumbnail")

    assert entry is not None


async def test_thumbnail_on_subfolder(hass, get_data, aioclient_mock):
    """Test thumbnail on subfolder."""

    get_data["status"]["print_stats"]["filename"] = (
        "subfolder/CE3E3V2_picture_frame_holder.gcode"
    )

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = "http://1.2.3.4/server/files/gcodes/subfolder/.thumbs/CE3E3V2_picture_frame_holder.png"

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_with_gcodes_prefix(hass, get_data, aioclient_mock):
    """Test thumbnail path when filename includes gcodes root."""
    get_data["status"]["print_stats"]["filename"] = (
        "gcodes/subfolder/CE3E3V2_picture_frame_holder.gcode"
    )

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = "http://1.2.3.4/server/files/gcodes/subfolder/.thumbs/CE3E3V2_picture_frame_holder.png"

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_space_in_path(hass, get_data, aioclient_mock):
    """Test thumbnail with space in URL."""

    get_data["thumbnails"][1]["relative_path"] = (
        ".thumbs/CE3E3V2_picture frame_holder-32x32.png"
    )

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = "http://1.2.3.4/server/files/gcodes/.thumbs/CE3E3V2_picture%20frame_holder-32x32.png"

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_uses_virtual_sdcard_path(hass, get_data, aioclient_mock):
    """Use virtual_sdcard.file_path when print_stats filename is empty."""
    get_data["status"]["print_stats"]["filename"] = ""
    get_data["status"]["virtual_sdcard"] = {
        "file_path": "subfolder/CE3E3V2_picture_frame_holder.gcode"
    }

    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = "http://1.2.3.4/server/files/gcodes/subfolder/.thumbs/CE3E3V2_picture_frame_holder.png"

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")


THUMBS_URL = "http://1.2.3.4/server/files/gcodes/.thumbs"


async def _setup_printer(hass):
    """Set up the integration and return its coordinator."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][config_entry.entry_id]


def _use_plate_thumbnail(api_response, files):
    """Report a QIDI-style 3MF plate whose metadata names plate_1.png."""
    api_response["status"]["print_stats"]["filename"] = "chess_plate_6.gcode.3mf"
    api_response["thumbnails"] = [
        {"size": 0, "relative_path": ".thumbs/chess_plate_6.gcode/plate_1.png"}
    ]
    api_response["files"] = files


async def test_thumbnail_error_response_is_not_cached(hass, get_data, aioclient_mock):
    """An HTTP error is not served as the image, and the next request retries."""
    await _setup_printer(hass)
    test_path = f"{THUMBS_URL}/CE3E3V2_picture_frame_holder.png"

    aioclient_mock.get(test_path, status=404, text='{"error": {"code": 404}}')
    with pytest.raises(HomeAssistantError, match="Unable to get image"):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")

    aioclient_mock.clear_requests()
    aioclient_mock.get(test_path, content=b"image")
    image = await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    assert image.content == b"image"


async def test_thumbnail_falls_back_to_image_in_file_folder(
    hass, get_default_api_response, aioclient_mock
):
    """Use the image in the file's thumbnail folder when the named one is missing."""
    _use_plate_thumbnail(
        get_default_api_response,
        [
            "not a dict",
            {"filename": "notes.txt", "size": 999999},
            {"filename": "small.png", "size": "unknown"},
            {"filename": "plate_6.png", "size": 94791},
        ],
    )
    coordinator = await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)
    aioclient_mock.get(
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6.png", content=b"plate 6"
    )

    with patch.object(
        coordinator, "async_fetch_data", wraps=coordinator.async_fetch_data
    ) as fetch:
        image = await camera.async_get_image(hass, "camera.mainsail_thumbnail")
        assert image.content == b"plate 6"
        fetch.assert_awaited_once_with(
            METHODS.SERVER_FILES_GET_DIRECTORY,
            {"path": "gcodes/.thumbs/chess_plate_6.gcode", "extended": False},
            quiet=True,
        )

        # The found image is cached for the rest of the print
        image = await camera.async_get_image(hass, "camera.mainsail_thumbnail")
        assert image.content == b"plate 6"
        assert fetch.await_count == 1
    assert aioclient_mock.call_count == 2


async def test_thumbnail_fallback_skips_shared_thumbs_folder(
    hass, get_data, aioclient_mock
):
    """Do not guess from a .thumbs folder shared by every file."""
    coordinator = await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/CE3E3V2_picture_frame_holder.png", status=404)

    with (
        patch.object(coordinator, "async_fetch_data", AsyncMock()) as fetch,
        pytest.raises(HomeAssistantError, match="Unable to get image"),
    ):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    fetch.assert_not_awaited()
    assert aioclient_mock.call_count == 1
    assert str(aioclient_mock.mock_calls[0][1]) == (
        f"{THUMBS_URL}/CE3E3V2_picture_frame_holder.png"
    )


async def test_thumbnail_fallback_listing_fails(
    hass, get_default_api_response, aioclient_mock
):
    """No image is shown when the thumbnail folder cannot be listed."""
    _use_plate_thumbnail(get_default_api_response, [])
    coordinator = await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)

    with (
        patch.object(
            coordinator, "async_fetch_data", AsyncMock(side_effect=UpdateFailed)
        ) as fetch,
        pytest.raises(HomeAssistantError, match="Unable to get image"),
    ):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    fetch.assert_awaited_once()


@pytest.mark.parametrize(
    "files",
    [
        None,
        5,
        [{"filename": "notes.txt", "size": 10}],
        [{"filename": "plate_1.png", "size": 10}],
    ],
    ids=["no-files", "files-not-a-list", "no-images", "only-the-missing-image"],
)
async def test_thumbnail_fallback_finds_nothing(
    hass, get_default_api_response, aioclient_mock, files
):
    """No image is shown when the folder has no other image to use."""
    _use_plate_thumbnail(get_default_api_response, files)
    await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)

    with pytest.raises(HomeAssistantError, match="Unable to get image"):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    assert aioclient_mock.call_count == 1


async def test_thumbnail_fallback_ignores_non_dict_listing(
    hass, get_default_api_response, aioclient_mock
):
    """A listing that is not a dict is treated as empty."""
    _use_plate_thumbnail(get_default_api_response, [])
    coordinator = await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)

    with (
        patch.object(
            coordinator, "async_fetch_data", AsyncMock(return_value=[])
        ) as fetch,
        pytest.raises(HomeAssistantError, match="Unable to get image"),
    ):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    fetch.assert_awaited_once()


async def test_option_config_camera_services(hass, caplog):
    """Test camera services."""

    custom_options = {
        key: MOCK_OPTIONS[key]
        for key in [CONF_OPTION_CAMERA_STREAM, CONF_OPTION_CAMERA_SNAPSHOT]
    }

    config_entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, options=custom_options, entry_id="test"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_webcam")

    assert entry is not None
    assert "Connecting to camera: http://1.2.3.4/stream" in caplog.text


async def test_option_config_camera_port(hass, caplog):
    """Test camera services."""

    custom_options = {key: MOCK_OPTIONS[key] for key in [CONF_OPTION_CAMERA_PORT]}

    config_entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, options=custom_options, entry_id="test"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_webcam")

    assert entry is not None
    assert (
        "Connecting to camera: http://1.2.3.4:1234/webcam/?action=stream" in caplog.text
    )


async def test_option_config_bypass_custom_port(hass, caplog):
    """Test camera services."""

    custom_options = {
        key: MOCK_OPTIONS[key]
        for key in [
            CONF_OPTION_CAMERA_PORT,
            CONF_OPTION_CAMERA_STREAM,
            CONF_OPTION_CAMERA_SNAPSHOT,
        ]
    }

    config_entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, options=custom_options, entry_id="test"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get("camera.mainsail_webcam")

    assert entry is not None
    assert "Connecting to camera: http://1.2.3.4/stream" in caplog.text


async def test_option_config_thumbnail_port(hass, aioclient_mock, get_data):
    """Test camera services."""

    custom_options = {key: MOCK_OPTIONS[key] for key in [CONF_OPTION_THUMBNAIL_PORT]}

    config_entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, options=custom_options, entry_id="test"
    )

    get_data["status"]["print_stats"]["filename"] = "CE3E3V2_picture_frame_holder.gcode"

    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = "http://1.2.3.4:5678/server/files/gcodes/.thumbs/CE3E3V2_picture_frame_holder.png"

    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_fallback_skips_stale_listing_entry(
    hass, get_default_api_response, aioclient_mock
):
    """A listing that still names the missing file uses another image."""
    _use_plate_thumbnail(
        get_default_api_response,
        [
            {"filename": "plate_1.png", "size": 999999},
            {"filename": "plate_6.png", "size": 94791},
        ],
    )
    await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)
    aioclient_mock.get(
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6.png", content=b"plate 6"
    )

    image = await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    assert image.content == b"plate 6"
    # plate_1.png is asked for once (the named file), not again from the listing
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png",
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6.png",
    ]


async def test_thumbnail_fallback_tries_next_image(
    hass, get_default_api_response, aioclient_mock
):
    """If the largest listed image can't be fetched, the next one is used."""
    _use_plate_thumbnail(
        get_default_api_response,
        [
            # Listed smallest first: the largest must still be tried first
            {"filename": "plate_6_small.png", "size": 1000},
            {"filename": "plate_6.png", "size": 94791},
        ],
    )
    await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_6.png", status=404)
    aioclient_mock.get(
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6_small.png", content=b"small"
    )

    image = await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    assert image.content == b"small"
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png",
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6.png",
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6_small.png",
    ]


async def test_thumbnail_fallback_skips_connection_errors(
    hass, get_default_api_response, aioclient_mock
):
    """A connection error on one folder image moves on to the next."""
    _use_plate_thumbnail(
        get_default_api_response,
        [
            {"filename": "plate_6.png", "size": 94791},
            {"filename": "plate_6_small.png", "size": 1000},
        ],
    )
    await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)
    aioclient_mock.get(
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6.png", exc=ClientError("reset")
    )
    aioclient_mock.get(
        f"{THUMBS_URL}/chess_plate_6.gcode/plate_6_small.png", content=b"small"
    )

    image = await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    assert image.content == b"small"


async def test_thumbnail_fallback_is_capped(
    hass, get_default_api_response, aioclient_mock
):
    """At most MAX_FALLBACK_THUMBNAILS folder images are requested."""
    _use_plate_thumbnail(
        get_default_api_response,
        [{"filename": f"plate_{n}.png", "size": 1000 - n} for n in range(2, 8)],
    )
    await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=404)
    for n in range(2, 8):
        aioclient_mock.get(
            f"{THUMBS_URL}/chess_plate_6.gcode/plate_{n}.png", status=404
        )

    with pytest.raises(HomeAssistantError, match="Unable to get image"):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    assert aioclient_mock.call_count == 1 + MAX_FALLBACK_THUMBNAILS


@pytest.mark.parametrize("status", [403, 500])
async def test_thumbnail_fallback_only_for_missing_file(
    hass, get_default_api_response, aioclient_mock, status
):
    """Other HTTP errors are a failed fetch, not a reason to pick another plate."""
    _use_plate_thumbnail(
        get_default_api_response, [{"filename": "plate_6.png", "size": 94791}]
    )
    coordinator = await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/chess_plate_6.gcode/plate_1.png", status=status)

    with (
        patch.object(coordinator, "async_fetch_data", AsyncMock()) as fetch,
        pytest.raises(HomeAssistantError, match="Unable to get image"),
    ):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    fetch.assert_not_awaited()
    assert aioclient_mock.call_count == 1


async def test_thumbnail_reserved_characters_in_path(
    hass, get_default_api_response, aioclient_mock
):
    """URL-reserved characters in a thumbnail name are percent-encoded."""
    get_default_api_response["thumbnails"] = [
        {"size": 0, "relative_path": ".thumbs/part #2 ?v1.png"}
    ]
    await _setup_printer(hass)
    aioclient_mock.get(f"{THUMBS_URL}/part%20%232%20%3Fv1.png", content=b"image")

    image = await camera.async_get_image(hass, "camera.mainsail_thumbnail")
    assert image.content == b"image"


async def test_thumbnail_print_stats_missing(hass, get_data):
    """No thumbnail is served while print_stats is missing."""
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][config_entry.entry_id]

    get_data["status"].pop("print_stats")
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    with pytest.raises(Exception):
        await camera.async_get_image(hass, "camera.mainsail_thumbnail")


async def test_thumbnail_sends_api_key(
    hass, aioclient_mock, get_data, _moonraker_default_mock
):
    """Test thumbnail request sends the API key."""
    get_data["status"]["print_stats"]["filename"] = "CE3E3V2_picture_frame_holder.gcode"

    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={**MOCK_CONFIG, CONF_API_KEY: "A7ylD3EuPWWxGlsshlCIJjzRBNbQzlre"},
        entry_id="test",
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = (
        "http://1.2.3.4/server/files/gcodes/.thumbs/CE3E3V2_picture_frame_holder.png"
    )
    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")

    assert aioclient_mock.mock_calls[-1][3] == {
        "X-Api-Key": "A7ylD3EuPWWxGlsshlCIJjzRBNbQzlre"
    }


async def test_thumbnail_uses_https_with_tls(
    hass, aioclient_mock, get_data, _moonraker_default_mock
):
    """Test thumbnail request uses HTTPS when TLS is enabled."""
    get_data["status"]["print_stats"]["filename"] = "CE3E3V2_picture_frame_holder.gcode"

    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            **MOCK_CONFIG,
            CONF_TLS: True,
            CONF_API_KEY: "A7ylD3EuPWWxGlsshlCIJjzRBNbQzlre",
        },
        entry_id="test",
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    test_path = (
        "https://1.2.3.4/server/files/gcodes/.thumbs/CE3E3V2_picture_frame_holder.png"
    )
    aioclient_mock.get(test_path, content=Image.new("RGB", (30, 30)))

    await camera.async_get_image(hass, "camera.mainsail_thumbnail")

    assert aioclient_mock.mock_calls[-1][1].scheme == "https"


async def test_iframe_camera_uses_snapshot(
    hass, get_camera_info, aioclient_mock, caplog
):
    """Test a non-MJPEG webcam is served from its snapshot URL."""
    get_camera_info["webcams"].append(
        {
            "name": "gui",
            "service": "iframe",
            "stream_url": "/screen/",
            "snapshot_url": "/screen/snapshot",
        }
    )
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    assert entity_registry.async_get("camera.mainsail_webcam") is not None
    assert entity_registry.async_get("camera.mainsail_gui") is not None
    assert (
        "Connecting to iframe camera via snapshots: http://1.2.3.4:80/screen/snapshot"
        in caplog.text
    )

    aioclient_mock.get("http://1.2.3.4/screen/snapshot", content=b"image")
    image = await camera.async_get_image(hass, "camera.mainsail_gui")
    assert image.content == b"image"


async def test_camera_without_stream_url_uses_snapshot(
    hass, get_camera_info, aioclient_mock
):
    """Test a webcam with only a snapshot URL."""
    get_camera_info["webcams"][0] = {
        "name": "webcam",
        "service": "mjpegstreamer-adaptive",
        "snapshot_url": "http://5.6.7.8/webcam/snapshot.jpg",
    }
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    aioclient_mock.get("http://5.6.7.8/webcam/snapshot.jpg", content=b"image")
    image = await camera.async_get_image(hass, "camera.mainsail_webcam")
    assert image.content == b"image"


async def test_webrtc_camera_without_snapshot(hass, get_camera_info):
    """Test a non-MJPEG webcam without a snapshot URL returns no image."""
    get_camera_info["webcams"][0] = {
        "name": "webcam",
        "service": "webrtc-camerastreamer",
        "stream_url": "/webcam/webrtc",
        "snapshot_url": "",
    }
    config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(Exception):
        await camera.async_get_image(hass, "camera.mainsail_webcam")


async def test_snapshot_camera_sends_api_key_with_tls(
    hass, get_camera_info, aioclient_mock
):
    """Test a snapshot camera on the printer uses TLS and sends the API key."""
    get_camera_info["webcams"][0] = {
        "name": "gui",
        "service": "iframe",
        "stream_url": "/screen/",
        "snapshot_url": "/screen/snapshot",
    }
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={**MOCK_CONFIG, CONF_TLS: True, CONF_API_KEY: "secret"},
        entry_id="test",
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    aioclient_mock.get("https://1.2.3.4:80/screen/snapshot", content=b"image")
    image = await camera.async_get_image(hass, "camera.mainsail_gui")

    assert image.content == b"image"
    assert aioclient_mock.mock_calls[-1][1].scheme == "https"
    assert aioclient_mock.mock_calls[-1][3] == {"X-Api-Key": "secret"}


async def test_snapshot_camera_absolute_url_no_api_key(
    hass, get_camera_info, aioclient_mock
):
    """Test the API key is not sent to an absolute snapshot URL."""
    get_camera_info["webcams"][0] = {
        "name": "webcam",
        "service": "webrtc-camerastreamer",
        "stream_url": "/webcam/webrtc",
        "snapshot_url": "http://5.6.7.8/snapshot.jpg",
    }
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={**MOCK_CONFIG, CONF_API_KEY: "secret"},
        entry_id="test",
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    aioclient_mock.get("http://5.6.7.8/snapshot.jpg", content=b"image")
    await camera.async_get_image(hass, "camera.mainsail_webcam")

    assert aioclient_mock.mock_calls[-1][3] is None


def _u1_call_method(get_default_api_response, webcams):
    """Answer like a stock Snapmaker U1 with the given webcam list."""

    def _call_method(method, *args, **kwargs):
        if method == "server.spoolman.status":
            return {"error": "not configured"}
        if method == "server.webcams.list":
            return {"webcams": webcams}
        response = {**get_default_api_response}
        if method == "printer.objects.query" and "print_task_config" in kwargs.get(
            "objects", {}
        ):
            response["status"] = {
                **get_default_api_response["status"],
                "print_task_config": {"filament_color_rgba": ["FFFFFFFF"] * 4},
            }
        return response

    return _call_method


async def test_u1_stock_camera(hass, get_default_api_response, caplog):
    """A U1 with no webcam gets a snapshot camera for its stock camera picture."""
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response, []),
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entry = er.async_get(hass).async_get("camera.mainsail_webcam")
    assert entry is not None
    assert entry.unique_id == "test_webcam_0"
    assert (
        "Connecting to snapmaker-u1 camera via snapshots: "
        "http://1.2.3.4:80/server/files/camera/monitor.jpg" in caplog.text
    )
    assert "trying hardcoded" not in caplog.text


async def test_u1_listed_webcam_is_kept(hass, get_default_api_response, caplog):
    """A U1 whose webcam list is not empty keeps the listed webcam."""
    webcam = {
        "name": "webcam",
        "service": "mjpegstreamer-adaptive",
        "stream_url": "",
        "snapshot_url": "/listed.jpg",
    }
    with patch(
        "moonraker_api.MoonrakerClient.call_method",
        side_effect=_u1_call_method(get_default_api_response, [webcam]),
    ):
        config_entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert "http://1.2.3.4:80/listed.jpg" in caplog.text
    assert "Snapmaker U1 camera" not in caplog.text
    assert hass.states.get("switch.mainsail_camera_live_view") is None
