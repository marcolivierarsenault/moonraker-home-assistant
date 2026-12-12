Entity names and languages
==========================================

Entity names follow the language set in Home Assistant (**Settings** >
**System** > **General**). The integration ships entity names in English,
Dutch, French and Spanish. For any other language the names stay in English.

Names that contain a Klipper object name, such as a fan, heater, sensor,
macro or service, keep that object name as it is and only translate the rest,
for example ``Chamber Temp`` becomes ``Temperatura de Chamber`` in Spanish.

What changes after updating
----------------------------

* **Existing entities keep their entity IDs.** Automations, scripts and
  dashboards that use them keep working.
* **Existing entities show a translated name** when Home Assistant is set to
  Dutch, French or Spanish. A name you changed yourself in the entity settings
  is kept.

New entities in your own language
----------------------------------

For many languages, including Dutch, French and Spanish, Home Assistant
creates the entity ID of a *new* entity from its translated name. So entities
that are created after the update get entity IDs in your language, for
example ``sensor.voron_estado_de_la_impresora`` instead of
``sensor.voron_printer_state``. This happens when you:

* add a second printer,
* remove and re-add a printer (see :doc:`../support/reload`),
* or get an entity that did not exist before, such as a new fan or a new
  macro.

Your existing entities are not affected, so the same installation can end up
with English entity IDs for the first printer and translated ones for the
next. If you want consistent entity IDs, you can rename an entity ID in
**Settings** > **Devices & services** > **Entities**. Remember to update
automations and dashboards that refer to it.
