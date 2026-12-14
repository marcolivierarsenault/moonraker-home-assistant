Full reload of the integration
====================================================


After some update, you need to completely delete the moonraker
integration and reload your devices.

#. Open your Home Assistant
#. Click **Settings**
#. Click **HACS**
#. Click **Integration**
#. Select **Moonraker** integration
#. Select **Delete**
#. Restart Home Assistant
#. After Reload, go back to **Integration** and re add all your printers

.. note::

   Re-added printers get new entities. When Home Assistant is set to a
   language such as Dutch, French or Spanish, their entity IDs are created
   in that language. See :doc:`../entities/names`.
