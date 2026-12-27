# SAJ Local Web

**English** · [Español](README.es.md)

A [Home Assistant](https://www.home-assistant.io) integration for the R5 solar inverters made by [SAJ](https://www.saj-electric.com). It shows what your solar panels produce, the energy of each day, the state of the inverter and its faults. It reads the web page that the inverter has in your own network, so it needs no cloud, no SAJ account and no Modbus.

> [!IMPORTANT]
> This is not an official integration. It is not made, supported or reviewed by SAJ or by Home Assistant. The SAJ name and logo belong to SAJ. Home Assistant has [another integration for SAJ inverters](https://www.home-assistant.io/integrations/saj), which is not this one.

- [Use cases](#use-cases)
- [Supported devices](#supported-devices)
- [Installation](#installation)
- [Configuration](#configuration)
- [What you get](#what-you-get)
- [What happens at night](#what-happens-at-night)
- [Data updates](#data-updates)
- [Examples](#examples)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Updating](#updating)
- [Removing the integration](#removing-the-integration)

## Use cases

- See how much solar power you have right now, in total and for each solar input.
- Add your solar production to the Energy dashboard of Home Assistant, and keep its history.
- Turn on the water heater, the washing machine or the car charger when there is plenty of sun.
- Get a notice when the inverter logs a fault, such as a power cut or a grid voltage that is too high.
- Notice that one group of panels produces less than the other, because of shade, dirt or a broken cable.

## Supported devices

| Inverter | Does it work? |
|---|---|
| SAJ R5, three-phase, with its built-in WiFi module | Yes. This is the one it was made and tested with. |
| Other SAJ R5, also single-phase | It should, if they have the same local web page. Not tested. |
| Sununo Plus, Suntrio Plus and Sunfree | Maybe. The integration knows their model names, but it has not been tested with them. |

To know if yours can work, open `http://` followed by the address of the inverter, such as `http://192.0.2.10`, in a browser in your network. If you see a page with the live data of the inverter, it may well work.

### Unsupported devices

- Inverters without that local web page, which only send their data to the SAJ cloud.
- Hybrid inverters and batteries. The integration only knows about solar production.
- Meters. The inverter does not know what your home uses, or what you buy from or sell to the grid.

If you try it with another model, please [tell how it went](https://github.com/mactron254/home-assistant-saj-r5-web/issues).

## Installation

### Before you start

1. You need Home Assistant 2026.12.3 or newer.
2. The inverter has to be connected to your WiFi, in the same network as Home Assistant.
3. Find the IP address of the inverter in your router, and set it as a fixed address there.
4. Do it by day. The inverter turns itself off when there is no sun, and then nothing answers.
5. Check that the location and the time zone of Home Assistant are right. They are used to know if it is night.

### Step 1: install it from the Marketplace

The Marketplace, which used to be called HACS, comes with Home Assistant.

[![Open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mactron254&repository=home-assistant-saj-r5-web&category=integration)

1. Press the button above. If it does not work, open **Settings** > **Marketplace**, choose **Add from link**, paste `https://github.com/mactron254/home-assistant-saj-r5-web` and pick the type **Integration**.
2. If you have not connected the Marketplace to a GitHub account yet, it asks you to do it. It is needed to add repositories that are not in its catalog.
3. Choose **Install**.
4. Restart Home Assistant.

<details>
<summary>Install it by hand, without the Marketplace</summary>

1. Download the code of the [latest version](https://github.com/mactron254/home-assistant-saj-r5-web/releases/latest).
2. Copy the folder `custom_components/saj_local_web` into the `custom_components` folder of your Home Assistant configuration. Create that one if it is not there.
3. Restart Home Assistant.

</details>

### Step 2: add your inverter

[![Add the integration to Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=saj_local_web)

1. Press the button above, or go to **Settings** > **Devices & services** > **Add integration** and search for **SAJ Local Web**.
2. Enter the address of the inverter.
3. If the inverter asks for a username and a password, enter them too.

If you have several inverters, add the integration once for each one.

## Configuration

These are the fields that you may have to fill in:

| Field | What it is |
|---|---|
| **Address** | The IP address of the inverter, such as `192.0.2.10`, or its name in the network. You can see it in the router. If the web page uses another port, add it at the end: `192.0.2.10:8080`. |
| **Username** | The one you use to open the web page of the inverter. It is only asked for if the inverter wants it. |
| **Password** | The password of that username. |

There are no other options. If the address changes, open the integration in **Settings** > **Devices & services** and choose **Reconfigure** in the menu of your inverter. Home Assistant can also notice the change by itself and update the address.

## What you get

One device with these entities. The ones of solar inputs and phases are only created if your inverter has them: up to three inputs, with up to four strings each, and up to three phases.

### Sensors

| Sensor | Unit | What it shows |
|---|---|---|
| **Current power** | W | What the inverter is delivering now, already converted for your home and the grid. |
| **Total solar power** | W | What all the solar panels are giving now, before the inverter converts it. |
| **Solar input 1 power** | W | What the panels of one input are giving. One for each input. |
| **Solar input 1 voltage**, **Solar input 1 current** | V, A | One of each for each input. |
| **Solar input 1 string 1 current** | A | One for each string, if the inverter measures them. Disabled at first. |
| **Energy today** | kWh | What has been produced since midnight. |
| **Total energy** | kWh | What has been produced in the whole life of the inverter. |
| **CO2 avoided** | kg | The estimate of the inverter for its whole life. |
| **State** | | What the inverter is doing. See [State](#state). |
| **Phase 1 voltage**, **Phase 1 current** | V, A | One of each for each phase. |
| **Grid frequency** | Hz | The frequency of the electricity of the grid. |
| **Internal temperature** | °C | Diagnostic. The one inside the inverter. |
| **Running time today**, **Total running time** | h | Diagnostic. How long it has been working. |
| **Last fault** | | Diagnostic. When the last fault happened, with its details as attributes. |
| **Internal DC voltage** | V | Diagnostic. Disabled at first. |
| **WiFi signal** | dBm | Diagnostic. Disabled at first. |

To use one that is disabled, open it from the page of the device and enable it.

#### Current power or total solar power?

They look alike, but they measure two different places:

- **Total solar power** is what goes **into** the inverter: the sum of the power of all its solar inputs.
- **Current power** is what comes **out** of the inverter, and what your home can really use.

The first one is normally a bit higher, because the inverter loses some energy when it converts it. For example, with 1018 W from the panels it may deliver 993 W. Use **Current power** to decide what you can turn on, and **Total solar power** to watch the panels.

The inverter does not give the power of the panels, only their voltage and current. The integration multiplies them, so with very little sun the two sensors may not match well. If one of the inputs does not give one of its two values, the total is unknown until the next reading, instead of showing an incomplete sum.

#### State

| Value | You see | Meaning |
|---|---|---|
| `normal` | Working | It is producing. |
| `waiting` | Waiting to start | It is on, but there is not enough sun yet or any more. |
| `sleeping` | Asleep, no sun | It is off because there is no sun. The inverter cannot say this: see [What happens at night](#what-happens-at-night). |
| `not_connected` | Not connected | It says so for a moment when it turns on. |
| `error` | Fault | It says that it has a fault. |
| `upgrading` | Updating | It is updating its own software. |

In automations use the value of the first column, in lower case.

### Events

The **Fault** entity, a diagnostic one, sends an event for each new fault in the log of the inverter. The faults that were already there when you add the inverter do not count as new. These are the types:

| Type | You see |
|---|---|
| `insulation` | Insulation or grounding of the panels |
| `residual_current` | Leakage current |
| `grid_outage` | Power cut |
| `grid_voltage` | Grid voltage out of range |
| `grid_frequency` | Grid frequency out of range |
| `temperature` | Inverter too hot or too cold |
| `pv_input` | Problem in a solar input |
| `internal` | Internal fault of the inverter |

Each event has these attributes: `time`, when it happened; `codes`, the numbers that SAJ gives to the faults; and `descriptions`, their official texts, in English. The **Last fault** sensor has `category`, with one of the types above, `codes` and `descriptions`.

## What happens at night

The inverter runs on solar power. Every night it turns itself off and disappears from the network, and that is not a failure. So, if it does not answer and the sun is low (less than 10 degrees above the horizon), the integration takes it as asleep:

| | While it sleeps | If it does not answer by day |
|---|---|---|
| Power | 0 W | Unavailable |
| Energy, CO2 and running time | They keep their value. The ones of today go to 0 at midnight. | Unavailable |
| State | `sleeping` | Unavailable |
| Last fault and fault event | They can still be seen | Unavailable |
| Voltages, currents, frequency, temperature and WiFi signal | Unavailable | Unavailable |

You can restart Home Assistant at night: the energy is saved and it is not lost.

At dawn and at dusk the state may go from `waiting` to `sleeping` and back a few times. The inverter does that when there is hardly any sun.

## Data updates

The integration asks the inverter for its data (local polling):

| What | How often |
|---|---|
| Power, energy, state, voltages and the rest | Every 30 seconds |
| WiFi signal and fault log | Every 10 minutes |
| While the inverter sleeps | Every 2 minutes, to know when it wakes up |

It cannot be changed. The web server of the inverter is very small, so the integration never sends it two requests at the same time. It only reads: it never changes anything in the inverter.

One or two failed readings in a row do not matter: the last data stays. With the third one, after a minute or two, the sensors become unavailable, or the inverter is taken as asleep if the sun is low.

The counters of energy, CO2 and time are protected. When it wakes up, the inverter says for a moment that it has never produced anything, which would ruin your statistics. A counter that drops or that jumps too much is ignored until it has been read ten times in a row.

## Examples

These examples use the names that Home Assistant gives to the entities when its language is English. Yours may be different: you can see them in the page of the device. The notices appear in Home Assistant itself. To get them on your phone, change `persistent_notification.create` for the action of your phone.

<details>
<summary>Energy dashboard</summary>

Go to **Settings** > **Energy**, choose **Add solar production** and pick:

- In **Solar production energy**: **Total energy**.
- In **Solar production power**, which is optional: **Current power**.

</details>

<details>
<summary>Get a notice when there is a fault</summary>

- **Trigger**: the inverter logs a new fault.
- **Action**: show when it happened and what it was.

```yaml
alias: Notice of an inverter fault
mode: queued
triggers:
  - trigger: event.received
    target:
      entity_id: event.saj_r5_fault
    options:
      event_type:
        - insulation
        - residual_current
        - grid_outage
        - grid_voltage
        - grid_frequency
        - temperature
        - pv_input
        - internal
actions:
  - action: persistent_notification.create
    data:
      title: Fault in the solar inverter
      message: >-
        {{ (trigger.to_state.attributes.time | as_datetime).strftime('%H:%M') }}:
        {{ trigger.to_state.attributes.descriptions | join(', ') }}
```

</details>

<details>
<summary>Turn on the water heater when there is plenty of sun</summary>

- **Trigger**: the inverter delivers more than 2000 W for 10 minutes, or less than 500 W for 10 minutes.
- **Action**: turn the water heater on or off.

At night the power is 0 W, so the water heater does not stay on. The inverter does not know what the rest of your home is using: if you have a meter, it is better to use what you send to the grid.

```yaml
alias: Heat the water with the sun
triggers:
  - trigger: numeric_state
    entity_id: sensor.saj_r5_current_power
    above: 2000
    for: "00:10:00"
    id: "on"
  - trigger: numeric_state
    entity_id: sensor.saj_r5_current_power
    below: 500
    for: "00:10:00"
    id: "off"
actions:
  - action: "switch.turn_{{ trigger.id }}"
    target:
      entity_id: switch.water_heater
```

</details>

<details>
<summary>Know every evening what has been produced</summary>

- **Trigger**: one hour after sunset.
- **Action**: show the energy of the day.

```yaml
alias: Solar energy of the day
triggers:
  - trigger: sun
    event: sunset
    offset: "01:00:00"
actions:
  - action: persistent_notification.create
    data:
      title: Solar energy
      message: "Today: {{ states('sensor.saj_r5_energy_today') }} kWh"
```

</details>

<details>
<summary>Get a notice if the inverter stops answering by day</summary>

- **Trigger**: the state is unavailable for one hour. At night it is `sleeping`, so there is no notice.
- **Action**: tell you to have a look at it.

```yaml
alias: The inverter does not answer
triggers:
  - trigger: state
    entity_id: sensor.saj_r5_state
    to: unavailable
    for: "01:00:00"
actions:
  - action: persistent_notification.create
    data:
      title: Solar inverter
      message: It has not answered for an hour, and it is not night.
```

</details>

## Known limitations

- It can only read. You cannot turn the inverter on or off, or change its settings.
- It does not know what your home uses, or what you buy from or sell to the grid.
- To know if it is night it uses the location and the time zone of Home Assistant. If they are wrong, the sensors will be wrong at dawn and at dusk.
- If there is a failure while the sun is low, it looks as if the inverter were asleep. Where the sun does not go over 10 degrees in winter, that is the whole day.
- On a very dark morning, or with shade on the panels, the sensors may be unavailable for a while, until the inverter has enough light to turn on.
- The time of the faults is the one of the clock of the inverter. If that clock is wrong, so is the time.
- Only the last 10 entries of the fault log are read, every 10 minutes, and the inverter often writes the same fault twice. If there are many faults in a few minutes, some may be missed.
- The descriptions of the faults are only in English, as SAJ wrote them.
- Home Assistant cannot find a new inverter by itself, because nothing that it sends to the network tells what it is.
- The web page of the inverter does not use encryption, so someone in your network could see its data, and also its password if it has one.

## Troubleshooting

<details>
<summary>"Nothing answers at that address" when adding the inverter</summary>

1. If it is dark, wait for the day. The inverter is off.
2. Open the address of the inverter in a browser. If it does not open there either, look in the router for its current address.
3. Check that the inverter is connected to your WiFi, and that Home Assistant is in the same network.

</details>

<details>
<summary>"Something answers at that address, but not like a SAJ R5 inverter"</summary>

1. Check that the address is the one of the inverter, and not the one of another device.
2. If the inverter has just turned on, wait a few minutes and try again.
3. If it is another model, it may not be supported. See [Supported devices](#supported-devices).

</details>

<details>
<summary>All the sensors are unavailable by day</summary>

1. Open the web page of the inverter in a browser. If it does not open, the problem is in the WiFi or in the inverter.
2. If its address has changed, choose **Reconfigure** in the menu of your inverter and enter the new one. Then set it as a fixed address in the router.
3. If it is early and very cloudy, wait. The inverter needs some light to turn on.

</details>

<details>
<summary>"Another inverter answers instead of…" in the repairs of Home Assistant</summary>

The router has given the address to another inverter. So that their data does not get mixed, it is not used. Look in the router for the current address of yours and change it with **Reconfigure**. The notice goes away by itself when the right inverter answers.

</details>

<details>
<summary>Home Assistant asks for the username and the password again</summary>

The inverter rejects the ones that are saved, probably because someone has changed them. Enter the new ones in the notice of **Settings** > **Devices & services**.

</details>

<details>
<summary>The energy is unknown</summary>

This happens if the first start is at night: the inverter is off and there is nothing saved yet. The energy appears in the morning, when the inverter starts to produce. The sensors of the solar inputs and of the phases also appear in the morning.

</details>

<details>
<summary>The Energy dashboard shows an impossible amount of energy</summary>

If you used the first version of the integration, it was left by it. See how to fix it in the [list of changes](CHANGELOG.md).

</details>

<details>
<summary>Ask for help</summary>

1. Go to **Settings** > **Devices & services** > **SAJ Local Web**.
2. In the menu of your inverter, choose **Download diagnostics**. That file does not have the serial number, the address, the password or the name of your WiFi.
3. If you are asked for a log, choose **Enable debug logging** in the menu of the integration, wait until the problem happens again and choose **Disable debug logging**: the log is downloaded. It has the address of your inverter in your network, so remove it from the file if you do not want to share it.
4. [Open an issue](https://github.com/mactron254/home-assistant-saj-r5-web/issues), explain what happens and attach the file.

</details>

## Updating

The Marketplace tells you when there is a new version. Before you update, make a backup and read the [list of changes](CHANGELOG.md). After the update, restart Home Assistant.

## Removing the integration

1. Go to **Settings** > **Devices & services** > **SAJ Local Web**, open the menu of your inverter and choose **Delete**. Its device, its entities and what the integration had saved are deleted.
2. Home Assistant asks if you also want to uninstall it from the Marketplace. Choose **Uninstall**. If you installed it by hand, delete the folder `custom_components/saj_local_web`.
3. Restart Home Assistant.

There is nothing to undo in the inverter, because the integration never changes it. The history of the energy stays in Home Assistant. If you do not want it, delete it in **Settings** > **Tools** > **Statistics**.

## Quality

The integration follows the rules of the platinum level of the [Home Assistant quality scale](https://www.home-assistant.io/docs/quality_scale/). It is a self-assessment: Home Assistant only grades its own integrations. The rules, one by one, are in [quality_scale.yaml](custom_components/saj_local_web/quality_scale.yaml).

To work on the code you need Python 3.14:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check && ruff format --check && mypy && pytest --cov
```

The notes about the protocol of the inverter and the design are in [docs](docs), in Spanish.

## License

The code has the [MIT license](LICENSE). The SAJ name and logo belong to SAJ, and are used here only to tell which device this is for.
