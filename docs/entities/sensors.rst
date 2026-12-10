Sensors
==========================================

Most of the sensor objects come straight from the API. It is available
`here <https://moonraker.readthedocs.io/en/latest/printer_objects/>`__

Default Sensors
----------------------------

Sensors that are added on integration startup.


.. list-table:: Default Sensors
  :header-rows: 1

  * - Sensor Name
    - Description
    - Definition
  * - Printer State
    - State of the Printer
    - From Moonraker API (printer info, state)
  * - Printer Message
    - Printer global message
    - From Moonraker API (printer info, state_message)
  * - Current Print Sate
    - State of the print, available values ["standby", "printing", "paused", "complete", "cancelled", "error"]
    - From Moonraker API (print_stats, state)
  * - Current Print Message
    - Message about current print
    - From Moonraker API (print_stats, message)
  * - Current Print Exception
    - The reason the printer gives for stopping, empty while nothing is wrong. Attributes ``id`` and ``level`` carry the printer's code and severity, for automations that should not match on text. Only available when the printer reports it, such as a Snapmaker U1.
    - From Moonraker API (print_stats, exception)
  * - Current Display Message
    - Display Message, sent via SET_DISPLAY_TEXT MSG=<message>
    - From Moonraker API (display_status, message)
  * - Extruder Temperature
    - Extruder Temperature (Multiple extruders are supported)
    - From Moonraker API (extruder, temperature)
  * - Extruder Temperature Target
    - Extruder Temperature Target (Multiple extruders are supported)
    - From Moonraker API (extruder, target)
  * - Extruder Power
    - Extruder current power consumption (in %). 100% = Max, 0% = close (Multiple extruders are supported)
    - From Moonraker API (extruder, power)
  * - Bed Temperature
    - Bed Temperature
    - From Moonraker API (heater_bed, temperature)
  * - Bed Temperature Target
    - Bed Temperature Target
    - From Moonraker API (heater_bed, target)
  * - Bed Power
    - Bed current power consumption (in %). 100% = Max, 0% = close
    - From Moonraker API (heater_bed, power)
  * - Filename
    - Filename of the current or last print, kept until the printer returns to standby
    - From Moonraker API (print_stats, filename)
  * - print Projected Total Duration
    - Total predicted duration of the print
    - Based on our :ref:`percentage`
  * - print time left
    - Total predicted length left for the print
    - Based on our :ref:`percentage`
  * - print ETA
    - Estimated time at which the print will be finished
    - Based on our :ref:`percentage`
  * - print duration
    - Print duration from start to now, kept after the print ends until the printer returns to standby
    - From Moonraker API (print_stats, print_duration)
  * - Filament Used
    - Filament used since the start of current print, kept after the print ends until the printer returns to standby
    - From Moonraker API (print_stats, filament_used)
  * - progress
    - Percentage of the current GCode file printed
    - From Moonraker API (display_status, filament_used)
  * - Fan Speed
    - Percentage of fan speed
    - From Moonraker API (fan, speed)
  * - Slicer Print Duration Estimate
    - Total duration of the print as estimated by the slicer
    - From Moonraker API (files_metadata, estimated_time)
  * - Slicer Print Time Left Estimate
    - Remaining time on the print according to the slicer estimate
    - Based on the slicer print duration estimate and the print duration so far
  * - Toolhead position X
    - X position of the toolhead
    - From Moonraker API (toolhead, position, x)
  * - Toolhead position Y
    - Y position of the toolhead
    - From Moonraker API (toolhead, position, y)
  * - Toolhead position Z
    - Z position of the toolhead
    - From Moonraker API (toolhead, position, z)
  * - Current Layer
    - Current layer being printed.
    - Based on our :ref:`layer`
  * - Object Height
    - Object Height of the current print.
    - From Moonraker API (files_metadata, object_height)
  * - Total Layer
    - Total number of layer in the current print.
    - From Moonraker API (print_stats, info, total_layer). Make sure your Slicer include it. `Details <https://github.com/marcolivierarsenault/moonraker-home-assistant/issues/112#issuecomment-1505664692>`__
  * - Queue State
    - State of the print job queue.
    - From Moonraker API (ready, loading, starting, paused). `Details <https://moonraker.readthedocs.io/en/latest/web_api/#retrieve-the-job-queue-status>`__
  * - Jobs in queue
    - Number of print jobs in the job queue. Attribute ``jobs`` lists the queued files, in the order they will print (not recorded in the history).
    - From Moonraker API (queued_jobs)
  * - Spool ID
    - Active Spoolman spool id used for tracking/reporting. Only available when Spoolman is configured. Can be empty when tracking is disabled.
    - From Moonraker API (server.spoolman.status, spool_id)
  * - E0 Filament Info to E3 Filament Info
    - Filament loaded in each of the four extruders. The state is the filament color as ``#RRGGBBAA``; vendor, type, sub_type, official, sku, edit and soft are attributes when the printer reports them. Only available on Snapmaker U1.
    - From Klipper (print_task_config)
  * - Box Slot 1 Filament to Box Slot N Filament
    - Filament loaded in each slot of a QIDI Box (one sensor per slot the printer reports; slots 1 to 4 are Box 1, 5 to 8 Box 2, and so on). The state is the filament's name, ``Empty`` when the slot's runout switch reports no filament, or unknown. Attributes: ``color`` (``#RRGGBB``, none for an empty slot), ``active`` (the slot that feeds the toolhead), ``vendor``, ``filament_type``, ``filament_code``, ``min_temp``, ``max_temp`` and ``runout``. Older firmware stores only numeric codes, which the integration names from a copy of the printer's filament list; a filament added to that list later shows as unknown, with its code in ``filament_code``. Unavailable while the Box is off. Created when the printer reports a QIDI Box (tested on a Q2 with one Box).
    - From Klipper (box_extras, save_variables, box_stepper slotN)
  * - Box Filament Change
    - Step of a QIDI Box filament change: ``starting``, ``cutting``, ``unloading``, ``loading``, ``paused``, ``changing`` (the nozzle purge after the change), or ``idle``; any other step the firmware reports appears in lower case without its ``BOX_`` prefix (an eject shows ``eject``). Attributes: ``target_slot`` (the slot being loaded, while a change runs), ``loaded_slot`` (the slot that feeds the toolhead, none for the external spool) and ``steps`` (the change's queue, while a change runs). Created when the printer reports a QIDI Box and ``multi_color_controller`` (tested on a Q2 with one Box).
    - From Klipper (multi_color_controller task and operation, box_extras)
  * - Box Warnings
    - Number of warnings the QIDI Box reports, with the warnings in the ``warnings`` attribute. Created with Box Filament Change.
    - From Klipper (multi_color_controller box_warning_info)


History Sensors
----------------------------

History info, *if enabled in moonraker config*.

.. list-table:: History Sensors
  :header-rows: 1

  * - Sensor Name
    - Description
    - Definition
  * - Totals jobs
    - Number of jobs ever ran.
    - From Moonraker API (job_totals, total_jobs)
  * - Totals Print Time
    - Cumulative print time
    - From Moonraker API (job_totals, total_print_time)
  * - Totals Filament Used
    - Cumulative filament used.
    - From Moonraker API (job_totals, total_filament_used)
  * - Longest Print
    - Time of the historical longest print.
    - From Moonraker API (job_totals, longest_print)


Binary Sensors
-----------------------------

Binary Sensors are used to represent a single binary value. They can are used for triggers, main use cases is the filament runout sensor.

.. list-table:: Binary Sensors
  :header-rows: 1

  * - Sensor Name
    - Description
    - Definition
  * - Filament Switch Sensor
    - True if filament is missing
    - From Moonraker API
  * - Filament Width Sensor Active
    - True when the hall filament width sensor reports it is active
    - From Moonraker API (hall_filament_width_sensor, is_active)
  * - Box 1 Drying to Box N Drying
    - True while a QIDI Box dries its filament. One per Box the printer reports; unavailable while the Box is off (tested on a Q2 with one Box).
    - From Klipper (box_extras boxes, dry_state)

Current Layer
-----------------------------

Current layer will be fetched from the value set by `SET_PRINT_STATS_INFO CURRENT_LAYER=[layer_number]` if available,
otherwise it will be calculated based on print height and layer height.

*Note*: In the first min of the prints, it is expected that the probe will move for calibration and aligement. So you should expect that number to move weirdly unlil the actual print starts.


Optional Sensors
-----------------------------

-  For every optional fan object available in [``heater_fan``,
   ``controller_fan``, ``fan_generic``, ``chamber_fan``, ``temperature_fan``] we will create a sensor showing fan speed.
-  For every optional fan object available in [``heater_fan``,
   ``controller_fan``, ``fan_generic``, ``fan``, ``chamber_fan``, ``temperature_fan``] we will create a sensor showing rpm if the data is available.
   For ``temperature_fan`` these sensors are named ``<Name> Speed`` and ``<Name> RPM``.
-  The part cooling fan (``fan``) and every ``fan_generic`` also have a speed slider
   (see :doc:`controls`). Their speed sensor shows the same value as the slider; it is
   kept as a read-only entity with long-term statistics for history graphs.
   ``heater_fan``, ``controller_fan``, ``chamber_fan`` and ``temperature_fan`` have no
   speed slider, so their speed sensor is the only speed entity.
-  For every optional temperature object available in
   [``temperature_sensor``, ``temperature_fan``, ``bme280``, ``htu21d``, ``aht10``, ``aht20_f``, ``sht3x``, ``lm75``]
   we will create a sensor showing sensor temperature.
-  For every optional environmental sensors [``bme280``, ``htu21d``, ``aht10``, ``aht20_f``, ``sht3x``]
   we will create a sensor showing humidity.
- For every ``heater_generic`` object we will create sensors showing the
   temperature, the target and the power.
- For every ``hall_filament_width_sensor`` object we will create sensors showing
   filament Diameter (mm) and Raw readings.


Optional Temperature Sensor
-----------------------------

You can add additional temperature sensor in your moonraker configuration.

In your `printer.cfg`

.. code-block:: yaml

    [temperature_sensor raspberry_pi]
    sensor_type: temperature_host
    min_temp: 10
    max_temp: 100

    [temperature_sensor mcu_temp]
    sensor_type: temperature_mcu
    min_temp: 0
    max_temp: 100
