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
  * - Start print
    - Start printing a file that is on the printer.
    - | **Target**: (DEVICE) Moonraker device that should print.
      | **File**: Name of the file in the printer's ``gcodes`` folder, as the **Print files** sensor lists it. Files in subfolders include the folder, for example ``parts/bracket.gcode``.

If the printer rejects a command, for example because Klipper reports ``Must home axis first``, the action fails and shows Klipper's message. An automation or script stops at that step unless the step sets ``continue_on_error: true``.

The action waits for the command to finish, for up to 120 seconds. If that time runs out, the action fails, but the printer may still be running the command. For long commands, such as filament changes or some homing and levelling macros, turn **Wait** off (``wait: false``). The action then only waits about 5 seconds, however many printers are selected, so it still fails if the command is rejected straight away. The command carries on after that. An error in about the next two minutes appears in the Home Assistant log instead of failing the action, and a later error isn't reported to Home Assistant, so check the printer's console.

When several printers are selected, every printer still receives the command, and the error names each printer that failed.

Buttons, numbers, switches and lights report a rejected command in the same way. Numbers, switches and lights keep showing their previous value.

Start print
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The **Start print** action (``moonraker.start_print``) first checks that the printer is reachable, that Klipper is ready and that no print is running or paused, and fails with the reason if not. Otherwise it starts the file, as the printer's own interface would, so the printer runs its usual start macro. Moonraker's reason for refusing a print, such as a file that doesn't exist, fails the action too.

For example, to print the file chosen in the **Print file** select at 3:00:

.. code-block:: yaml

   triggers:
     - trigger: time
       at: "03:00:00"
   actions:
     - action: moonraker.start_print
       data:
         device_id: YOUR_PRINTER_DEVICE_ID
         filename: "{{ states('select.my_printer_print_file') }}"

Nobody checks that the bed is clear before an unattended print starts.

Print files
---------------------------------

.. list-table:: Print file entities
  :header-rows: 1

  * - Entity
    - Description
  * - Print files (sensor)
    - The number of files at the top level of the printer's ``gcodes`` folder. Its ``files`` attribute lists them, newest first, with the details Moonraker has for each: ``modified``, ``size``, ``estimated_time`` (seconds), ``filament_total`` (mm), ``filament_weight_total`` (g), ``filament_type``, ``filament_name`` and ``slicer``. ``listed_at`` is when the list was read from the printer.
  * - Print file (select)
    - Choose one of the files, for example for an automation that starts it with the **Start print** action. Choosing a file doesn't start it.

The list is read when the integration loads, when Moonraker reports a file change and when the integration reconnects to the printer. It is saved, so both entities keep showing the last list while the printer is off. The ``files`` attribute isn't recorded in the history, because it can be long.

Both entities are unavailable until the files have been listed once. If Home Assistant starts while the printer is off, the integration doesn't load until the printer answers, so the entities are unavailable until then.
