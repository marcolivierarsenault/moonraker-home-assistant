Controls
=================================

Different controls are available to send command to the printer.

Default Buttons
---------------------------------

A series of buttons are available by default. They are:

.. list-table:: Default Buttons
  :header-rows: 1

  * - Button Name
    - Description
    - Definition
  * - Emergency Stop
    - Complete and immediate stop of the printer.
    - From Moonraker API (*printer.emergency_stop*)
  * - Pause Print
    - Pause the current print.
    - From Moonraker API (*printer.print.pause*)
  * - Resume Print
    - Resume the print (after a pause).
    - From Moonraker API (*printer.print.resume*)
  * - Cancel Print
    - Cancel current print.
    - From Moonraker API (*printer.print.cancel*)
  * - Start Print from Queue
    - Start the next print job in the queue.
    - From Moonraker API (*server.job_queue.start*)
  * - Server Restart
    - Restart Klipper software.
    - From Moonraker API (*server.restart*)
  * - Host Restart
    - Restart the device running Klipper (Rpi).
    - From Moonraker API (*machine.restart*)
  * - Host Shutdown
    - Shutdown the device running Klipper (Rpi).
    - From Moonraker API (*machine.shutdown*)
  * - Firmware Restart
    - Restart the printer onboard controller.
    - From Moonraker API (*printer.firmware_restart*)
  * - Printer Switch
    - Power On/Off the printer.
    - From Moonraker API (*machine.device_power.devices*)
  * - Reset Totals
    - Reset moonraker statistics. Button is disabled by default.
    - From Moonraker API (*server.history.reset_totals*)
  * - Home X Axis
    - Home the X axis only.
    - From Moonraker API (*printer.gcode.script*, G-code: G28 X)
  * - Home Y Axis
    - Home the Y axis only.
    - From Moonraker API (*printer.gcode.script*, G-code: G28 Y)
  * - Home Z Axis
    - Home the Z axis only.
    - From Moonraker API (*printer.gcode.script*, G-code: G28 Z)
  * - Home All Axes
    - Home all axes (X, Y, Z).
    - From Moonraker API (*printer.gcode.script*, G-code: G28)

Macros
---------------------------------

Each macro configured in Klipper is available as a button.

Macro buttons are disabled by default. You can enable a specific macro by enabling its entity in Home Assistant, like any other disabled entity.

Klipper hides commands whose name starts with an underscore, such as ``_BED_MESH_CALIBRATE``. Their buttons keep the leading underscores and end in ``(Hidden)``, for example **Macro _Bed Mesh Calibrate (Hidden)**, so they don't share a name or entity ID with a public command of the same name. Buttons that already exist keep their entity ID.

.. note::

   Current limitation, we cannot change any parameters for those macros.

Services
---------------------------------

Each service listed in Moonraker's ``available_services`` is exposed as a set of control buttons in Home Assistant:
**Start**, **Stop**, and **Restart**.

These buttons allow you to manage services such as ``klipper``, ``moonraker``, ``crowsnest``, and others directly from the Home Assistant interface.

All service control buttons are enabled by default.
You can disable or re-enable them through the Home Assistant entity settings, like any other entity.

.. note::

   The service state (e.g., running, stopped, or failed) is not currently used to filter or disable buttons.
   All services returned by Moonraker will have all three control buttons created regardless of their current status.


Default Switches
---------------------------------

A series of switches are available by default. They are:

.. list-table:: Default Switches
  :header-rows: 1

  * - Switch Name
    - Description
    - Definition
  * - Printer Switch
    - Power On/Off the printer.
    - From Moonraker API (*machine.device_power.devices*)
  * - Output pin digital
    - Set a digital output pin to on or off.
    - From Moonraker API (*printer.gcode.script*)
  * - Camera Live View
    - Keep the camera picture live. The stock firmware renews the picture only while it is asked to, so while the switch is on the integration asks every 60 seconds; the printer stops the camera 6 minutes after the switch is turned off. It keeps its state across restarts. Only available on Snapmaker U1, when a camera shows the stock camera picture.
    - From Moonraker API (*camera.start_monitor*)

Default Numbers
---------------------------------

A series of Numbers are available by default as slider. They are:

.. list-table:: Default Numbers
  :header-rows: 1

  * - Number Name
    - Description
    - Definition
  * - Output pin pwm
    - Set a pwm output pin to a value.
    - From Moonraker API (*printer.gcode.script*)
  * - Fan Speed
    - Set the part cooling fan (``fan``) speed in percent.
    - From Moonraker API (*printer.gcode.script*, ``M106``)
  * - <Name> Speed
    - Set the speed of each ``fan_generic`` in percent.
    - From Moonraker API (*printer.gcode.script*, ``SET_FAN_SPEED``)

The fan sliders show the speed reported by Klipper, which is also available as a
read-only fan speed sensor (see :doc:`sensors`). The sensor duplicates the slider's
value and keeps long-term statistics for history graphs.

Default LEDs
---------------------------------

A series of LEDs are available by default as a light control. They are:

.. list-table:: Default LEDs
  :header-rows: 1

  * - LED Name
    - Description
    - Definition
  * - <type> <name> e.g. neopixel strip
    - Set a light to a given brightness or rgb value. Setting only a brightness while the light is off turns it on in white.
    - From Moonraker API (*printer.gcode.script*)


Action (Service Call)
---------------------------------

List of actions available to send command to the printer.


.. list-table:: Actions
  :header-rows: 1

  * - Action
    - Description
    - Parameters
  * - G-code
    - G-code command to send to the printer. *(You can send one command at a time)*
    - | **Target**: (DEVICE) Moonraker device to send the command to.
      | **G-Code**: Select the GCode command you want to send
      | **Wait**: Wait for the command to finish (default on)
  * - Job queue
    - Add a file that is on the printer to Moonraker's job queue, or remove it.
    - | **Target**: (DEVICE) Moonraker device whose queue to change.
      | **Action**: ``add`` puts the file at the end of the queue; ``remove`` takes out its first queued job.
      | **File**: Name of the file in the printer's ``gcodes`` folder, as the **List print files** action returns it. Files in subfolders include the folder, for example ``parts/bracket.gcode``.
  * - List print files
    - Return the print files in a folder of the printer's ``gcodes``, as the action's response.
    - | **Target**: (DEVICE) Moonraker device whose files to list.
      | **Folder**: Folder inside ``gcodes``, for example ``parts`` (default: the top of ``gcodes``).
      | **Include subfolders**: Also list the files in its subfolders (default off).

If the printer rejects a command, for example because Klipper reports ``Must home axis first``, the action fails and shows Klipper's message. An automation or script stops at that step unless the step sets ``continue_on_error: true``.

The action waits for the command to finish, for up to 120 seconds. If that time runs out, the action fails, but the printer may still be running the command. For long commands, such as filament changes or some homing and levelling macros, turn **Wait** off (``wait: false``). The action then only waits about 5 seconds, however many printers are selected, so it still fails if the command is rejected straight away. The command carries on after that. An error in about the next two minutes appears in the Home Assistant log instead of failing the action, and a later error isn't reported to Home Assistant, so check the printer's console.

When several printers are selected, every printer still receives the command, and the error names each printer that failed.

Buttons, numbers, switches and lights report a rejected command in the same way. Numbers, switches and lights keep showing their previous value.

List print files
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The **List print files** action (``moonraker.list_files``) asks the printer for the files in one folder of ``gcodes`` and returns them as its response; nothing is read from the printer otherwise. The response has:

* ``files``: the files, newest first. Each has ``filename`` (including its folder, as the **Job queue** action takes it) and, when Moonraker knows them, ``modified``, ``size``, ``estimated_time`` (seconds), ``filament_total`` (mm), ``filament_weight_total`` (g), ``filament_type``, ``filament_name`` and ``slicer``.
* ``folders``: the subfolders found, which can be listed in turn. With **Include subfolders** on, every subfolder at any depth.

Hidden files and folders, such as ``.thumbs``, are left out. A folder that doesn't exist fails the action with Moonraker's message.

For example, to fill a dropdown helper (``input_select.print_files``) with the files in a ``to_print`` folder:

.. code-block:: yaml

   actions:
     - action: moonraker.list_files
       data:
         device_id: YOUR_PRINTER_DEVICE_ID
         path: to_print
       response_variable: listing
     - action: input_select.set_options
       target:
         entity_id: input_select.print_files
       data:
         options: "{{ listing.files | map(attribute='filename') | list or ['(none)'] }}"

Job queue
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The **Job queue** action (``moonraker.job_queue``) changes Moonraker's job queue, and the **Start Print from Queue** button starts it. The printer then prints the queued files one after another, as it would when the queue is started from its own interface, so it runs its usual start macro for each. Moonraker's reason for refusing a change, such as a file that doesn't exist, fails the action, and removing a file that isn't queued fails too. The **Jobs in queue** sensor's ``jobs`` attribute lists the queued files.

Moonraker keeps the queue in memory only, so it is empty again after the printer or Moonraker restarts. To print later, choose the file while the printer is on (for example in the dropdown above), and queue it once the printer is on again. For example, to print the chosen file at 3:00 on a printer that is already on:

.. code-block:: yaml

   triggers:
     - trigger: time
       at: "03:00:00"
   actions:
     - action: moonraker.job_queue
       data:
         device_id: YOUR_PRINTER_DEVICE_ID
         action: add
         filename: "{{ states('input_select.print_files') }}"
     - action: button.press
       target:
         entity_id: button.my_printer_start_print_from_queue

Nobody checks that the bed is clear before an unattended print starts.

The printer starts a queued file with its current settings. On a printer with a multi-material unit, the filament or slot for each tool is whatever was last set on the printer, not something the file chooses, so set it on the printer before queueing. How that is done depends on the printer and its firmware.

.. note::

   **QIDI Q2 with a QIDI Box only** (seen on QIDI Q2 firmware 01.01.03.04, December 2026; other printers and firmware store this differently, so don't copy it to them): the mapping is saved as ``value_t0``, ``value_t1`` and so on. An automation can set it with the **G-code** action (``moonraker.send_gcode``) while the printer is idle, for example ``SAVE_VARIABLE VARIABLE=value_t0 VALUE='"slot2"'`` to feed tool 0 from slot 2.
