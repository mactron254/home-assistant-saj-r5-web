# Changelog

**English** · [Español](CHANGELOG.es.md)

## 1.0.0 - 2026-12-27

First published version. It is a complete rewrite of an earlier one, 0.1.0, that was never published here. If you have never used that one, there is nothing special to do: follow the [installation steps](README.md#installation).

### If you come from version 0.1.0

**Make a backup before you update** (**Settings** > **System** > **Backups**). The update changes how the inverter is saved in Home Assistant, so the old version cannot start with it again. The only way back is to restore the backup.

Your sensors keep their `entity_id`, their history and the names that you gave them. The ones that you did not rename have clearer names now. Look at these three things:

#### 1. The values of the state have changed

If an automation, a script, a template or a card compares the state of the inverter, change the text:

| Before | Now |
|---|---|
| `Normal` | `normal` |
| `Offline` | `sleeping`, or `unavailable` if it does not answer by day |
| `Waiting` | `waiting` |
| `Not connected` | `not_connected` |
| `Error` | `error` |
| `Upgrading` | `upgrading` |

#### 2. What is not known is no longer a zero

The old version showed zeros whenever the inverter did not answer. Now, by day, all the sensors become unavailable. At night the power is still 0 W, but the voltages, the currents, the frequency and the temperature are unavailable. See [what happens at night](README.md#what-happens-at-night).

#### 3. The old version may have left false energy in your statistics

When the inverter wakes up, it says for a moment that it has never produced anything. The old version believed it, and Home Assistant then added the energy of the whole life of the inverter again, all at once, on many mornings. The Energy dashboard may show thousands or millions of kWh that never existed.

The new version does not do it any more, but **what is already saved does not fix itself**. It can affect **Total energy**, **CO2 avoided** and **Total running time**. To fix it:

1. Make a backup.
2. Go to **Settings** > **Tools** > **Statistics** and find the sensor.
3. Press its **Adjust sum** icon.
4. Choose **Outliers** to see the ten largest changes, or pick the date and the time. The false ones are easy to tell: they happen early in the morning, and each one is about as large as the whole counter.
5. Open one, write in **New value** what was really produced then, which is 0 or almost 0, and choose **Adjust**.
6. Do the same with the rest, one by one. Choose **Outliers** again to see the next ones.

If there are too many, you can do the same thing with a program: it is the `recorder/adjust_sum_statistics` command of the Home Assistant WebSocket API. If you do not mind losing the history of that sensor, you can also delete its statistics in the same page, and it starts again.

In **Energy today**, the old version subtracted the energy of the day when it went back to zero, so some old days may be negative. They can be fixed in the same way.

### New

- **Total solar power**: what all the panels give, before the losses of the inverter. It is not the same as **Current power**, which is what the inverter delivers. See [the difference](README.md#current-power-or-total-solar-power).
- Power of each solar input.
- **Last fault** sensor and **Fault** event, to get a notice when the inverter logs a fault.
- WiFi signal of the inverter, disabled at first.
- Texts in English and Spanish.
- The address, the username and the password can be changed without deleting the inverter. If the router gives it another address, Home Assistant can update it by itself.
- A notice if another inverter answers at the address of yours.
- Diagnostics that you can share, without private data.

### Changed

- It needs Home Assistant 2026.12.3 or newer.
- The inverter is identified by its serial number and not by its address.
- The sensors of solar inputs, strings and phases that your inverter does not have are no longer created. If you had some, Home Assistant says that they are no longer provided, and you can delete them.
- The energy is saved, so restarting Home Assistant at night does not lose it.

### Fixed

- The energy of today no longer subtracts what has been produced when the day ends.
- A short failure of the network no longer looks like the night.
- The device no longer changes if Home Assistant starts at night.
