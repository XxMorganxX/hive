# North house: zone temperature limits

Each zone has a maximum air temperature set by the crop it holds. Sensor-to-zone assignments are in
`sensors/sensors.json`.

| Zone | Crop | Maximum temperature |
|---|---|---|
| A | seedlings | 27.0 °C |
| B | tomatoes | 30.0 °C |
| C | citrus | 32.0 °C |
| D | orchids | 25.0 °C |

A reading is an exceedance when it is strictly above its zone's maximum. A reading exactly at the
maximum is within the limit.

Humidity has its own targets (see the irrigation plan) and is not part of these limits.
