"""QIDI Box: the filament in each slot of QIDI's multi-filament feeder.

The Box adds ``box_stepper slotN`` and ``box_extras`` objects to Klipper
(seen on a Q2 with one Box). Newer firmware reports decoded
per-slot details in ``box_extras.boxes[N].filament_info``; older firmware only
stores numeric codes in ``save_variables``. The lookup tables below mirror the
printer's own ``officiall_filas_list.cfg`` (``[filaN]``, ``[colordict]`` and
``[vendor_list]``) and only turn those older codes into readable values.
Slots are numbered from 0 in Klipper (``slot0``-``slot3`` are Box 1) and
``slot16`` means nothing from the Box feeds the toolhead.
"""

from __future__ import annotations

import re
from typing import Any

FILAMENTS = {
    1: "PLA Rapido",
    2: "PLA Matte",
    3: "PLA Metal",
    4: "PLA Silk",
    5: "PLA-CF",
    6: "PLA-Wood",
    7: "PLA Basic",
    8: "PLA Matte Basic",
    10: "Support For PLA",
    11: "ABS Rapido",
    12: "ABS-GF",
    13: "ABS-Metal",
    14: "ABS-Odorless",
    15: "TPU-GF",
    18: "ASA",
    19: "ASA-Aero",
    20: "ASA-CF",
    23: "PC",
    24: "UltraPA",
    25: "PA6-CF",
    26: "UltraPA-CF25",
    27: "PA12-CF",
    30: "PAHT-CF",
    31: "PAHT-GF",
    32: "Support For PAHT",
    33: "Support For PET/PA",
    34: "PC/ABS-FR",
    35: "TPEE",
    36: "PEBA",
    37: "PET-CF",
    38: "PET-GF",
    39: "PETG Basic",
    40: "PETG-Tough",
    41: "PETG Rapido",
    42: "PETG-CF",
    43: "PETG-GF",
    44: "PPS-CF",
    45: "PETG Translucent",
    46: "PPS-GF",
    47: "PVA",
    48: "TPU-AERO 64D",
    49: "TPU-Aero",
    50: "TPU 95A-HF",
}
COLORS = {
    1: "#FAFAFA",
    2: "#060606",
    3: "#D9E3ED",
    4: "#5CF30F",
    5: "#63E492",
    6: "#2850FF",
    7: "#FE98FE",
    8: "#DFD628",
    9: "#228332",
    10: "#99DEFF",
    11: "#1714B0",
    12: "#CEC0FE",
    13: "#CADE4B",
    14: "#1353AB",
    15: "#5EA9FD",
    16: "#A878FF",
    17: "#FE717A",
    18: "#FF362D",
    19: "#E2DFCD",
    20: "#898F9B",
    21: "#6E3812",
    22: "#CAC59F",
    23: "#F28636",
    24: "#B87F2B",
}
VENDORS = {
    0: "Generic",
    1: "QIDI",
}

SLOTS_PER_BOX = 4
EXTERNAL_SLOT = 16
_SLOT_RE = re.compile(r"^box_stepper slot(\d+)$")
_SLOT_NAME_RE = re.compile(r"^slot(\d+)$")


def slot_indices(objects: list[str] | set[str]) -> list[int]:
    """Return the 0-based Box slots the printer reports, or [] without a Box.

    ``slot16`` is not a Box slot (see ``EXTERNAL_SLOT``), so it never gets one.
    """
    if "box_extras" not in objects:
        return []
    found = (_SLOT_RE.match(obj) for obj in objects)
    indices = (int(match.group(1)) for match in found if match)
    return sorted(index for index in indices if index < EXTERNAL_SLOT)


def _section(status: dict[str, Any], key: str) -> dict[str, Any]:
    value = status.get(key)
    return value if isinstance(value, dict) else {}


def _variables(status: dict[str, Any]) -> dict[str, Any]:
    variables = _section(status, "save_variables").get("variables")
    return variables if isinstance(variables, dict) else {}


def _filament_info(status: dict[str, Any], index: int) -> dict[str, Any]:
    """Return the decoded ``filament_info`` entry for a slot, else ``{}``."""
    boxes = _section(status, "box_extras").get("boxes")
    number = index // SLOTS_PER_BOX
    box = boxes[number] if isinstance(boxes, list) and number < len(boxes) else None
    info = box.get("filament_info") if isinstance(box, dict) else None
    position = index % SLOTS_PER_BOX
    entry = info[position] if isinstance(info, list) and position < len(info) else None
    return entry if isinstance(entry, dict) else {}


def _lookup(table: dict[int, str], code: Any) -> str | None:
    return table.get(code) if isinstance(code, int) else None


def _hex_color(value: Any) -> str | None:
    """Return ``#RRGGBB`` from a colour id, hex string or list of hex strings."""
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, int):
        return _lookup(COLORS, value)
    if isinstance(value, str) and value:
        return value if value.startswith("#") else f"#{value}"
    return None


def slot_is_empty(status: dict[str, Any], index: int) -> bool:
    """Return True when the slot's runout switch reports no filament."""
    stepper = _section(status, f"box_stepper slot{index}")
    return stepper.get("runout_button") == 1


def slot_number(value: Any) -> int | None:
    """Return the 0-based slot for ``slotN``, or None for ``slot16`` and the rest."""
    match = _SLOT_NAME_RE.match(value) if isinstance(value, str) else None
    if not match or int(match.group(1)) >= EXTERNAL_SLOT:
        return None
    return int(match.group(1))


def slot_is_active(status: dict[str, Any], index: int) -> bool:
    """Return True when the slot feeds the toolhead.

    ``box_extras.loaded_slot`` is what feeds it now (``slot16``: nothing from
    the Box); ``save_variables.slotN == 2`` can still mark an earlier slot, so
    it counts only on firmware without ``loaded_slot``.
    """
    if slot_is_empty(status, index):
        return False
    extras = _section(status, "box_extras")
    if "loaded_slot" in extras:
        return slot_number(extras.get("loaded_slot")) == index
    return _variables(status).get(f"slot{index}") == 2


def slot_filament(status: dict[str, Any], index: int) -> str | None:
    """Return the filament loaded in a slot, ``Empty``, or None when unknown.

    An unrecognised numeric code is in the ``filament_code`` attribute.
    """
    if slot_is_empty(status, index):
        return "Empty"
    name = _filament_info(status, index).get("filament_str")
    if isinstance(name, str) and name:
        return name
    code = _variables(status).get(f"filament_slot{index}")
    if isinstance(code, int):
        return FILAMENTS.get(code)
    if code is not None and str(code):
        return str(code)
    return None


def slot_attributes(status: dict[str, Any], index: int) -> dict[str, Any]:
    """Return a slot's colour, whether it feeds the toolhead, and its filament details.

    ``color`` and ``filament_code`` are None for an empty slot: the printer
    keeps the last spool's values, which would otherwise show a spool that is
    not there. ``filament_code`` is the numeric code older firmware stores.
    """
    variables = _variables(status)
    info = _filament_info(status, index)
    empty = slot_is_empty(status, index)
    vendor = info.get("vendor_str")
    code = variables.get(f"filament_slot{index}")
    return {
        "color": None
        if empty
        else _hex_color(info.get("color_rgb_str"))
        or _hex_color(variables.get(f"color_slot{index}")),
        "active": slot_is_active(status, index),
        "vendor": vendor
        if isinstance(vendor, str) and vendor
        else _lookup(VENDORS, variables.get(f"vendor_slot{index}")),
        "filament_type": info.get("filament_type"),
        "filament_code": code if isinstance(code, int) and not empty else None,
        "min_temp": info.get("min_temp"),
        "max_temp": info.get("max_temp"),
        "runout": empty,
    }


# A filament change on a Box runs as a ``multi_color_controller`` task whose
# queue is BOX_CUT, BOX_UNLOAD, BOX_LOAD. ``box_extras.is_tool_change`` is set
# a few seconds before the task starts and stays set while the nozzle purges.
CHANGE_STEPS = {
    "BOX_CUT": "cutting",
    "BOX_UNLOAD": "unloading",
    "BOX_LOAD": "loading",
}


def _change_task(status: dict[str, Any]) -> dict[str, Any]:
    task = _section(status, "multi_color_controller").get("task")
    return task if isinstance(task, dict) else {}


def _change_running(task: dict[str, Any]) -> bool:
    return task.get("flow_id") is not None or bool(task.get("current_step"))


def _slot_label(value: Any) -> int | None:
    """Return the 1-based slot for ``slotN`` (as in the slot sensors' names)."""
    index = slot_number(value)
    return None if index is None else index + 1


def change_state(status: dict[str, Any]) -> str:
    """Return the step of the filament change, ``changing``, or ``idle``.

    Raises KeyError when the printer reports no ``multi_color_controller``.
    """
    if not isinstance(status.get("multi_color_controller"), dict):
        raise KeyError("multi_color_controller")
    task = _change_task(status)
    if _change_running(task):
        if task.get("is_paused"):
            return "paused"
        step = task.get("current_step")
        if not isinstance(step, str) or not step:
            return "starting"
        return CHANGE_STEPS.get(step, step.lower().removeprefix("box_"))
    if _section(status, "box_extras").get("is_tool_change"):
        return "changing"
    return "idle"


def change_attributes(status: dict[str, Any]) -> dict[str, Any]:
    """Return the slot a change loads, the slot that feeds the toolhead, and the steps.

    ``target_slot`` and ``steps`` are filled only while a change runs.
    """
    task = _change_task(status)
    running = _change_running(task)
    operation = _section(status, "multi_color_controller").get("operation")
    target = operation.get("active_slot") if isinstance(operation, dict) else None
    queue = task.get("current_queue")
    return {
        "target_slot": _slot_label(target) if running else None,
        "loaded_slot": _slot_label(_section(status, "box_extras").get("loaded_slot")),
        "steps": [
            CHANGE_STEPS.get(step, step.lower().removeprefix("box_"))
            for step in queue
            if isinstance(step, str)
        ]
        if running and isinstance(queue, list)
        else [],
    }


def box_warnings(status: dict[str, Any]) -> list[Any]:
    """Return the Box warnings, raising KeyError without ``multi_color_controller``."""
    if not isinstance(status.get("multi_color_controller"), dict):
        raise KeyError("multi_color_controller")
    warnings = status["multi_color_controller"].get("box_warning_info")
    return warnings if isinstance(warnings, list) else []


def box_numbers(indices: list[int]) -> list[int]:
    """Return the 0-based Boxes that hold the 0-based slot ``indices``."""
    return sorted({index // SLOTS_PER_BOX for index in indices})


def box_is_drying(status: dict[str, Any], box: int) -> bool:
    """Return True while Box ``box`` (0-based) dries its filament.

    Raises KeyError when the Box is offline or reports no drying state (off,
    or firmware without it): its last ``dry_state`` may be stale.
    """
    boxes = _section(status, "box_extras").get("boxes")
    entry = boxes[box] if isinstance(boxes, list) and box < len(boxes) else None
    if not isinstance(entry, dict) or "dry_state" not in entry:
        raise KeyError(f"box{box + 1} dry_state")
    if "is_online" in entry and not entry["is_online"]:
        raise KeyError(f"box{box + 1} offline")
    return bool(entry["dry_state"])
