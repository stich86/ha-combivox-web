# Entities Documentation

The integration creates multiple Home Assistant entities automatically based on your panel configuration.

> **Important:** Only zones, areas, and macros with **configured names** in the panel are created as entities.

## Entity ID Naming Convention

All entity IDs use a prefix based on the **integration name** you choose during setup in Home Assistant.

**Default prefix:** `combivox_alarm_` (if you keep the default name "Combivox Alarm")

**Custom prefix:** The prefix changes if you customize the integration name during setup.

**Examples:**
- Default name → `sensor.combivox_alarm_model`
- Custom name "Casa Allarme" → `sensor.casa_allarme_model`
- Custom name "Alarm" → `sensor.alarm_model`

> **Note:** In this document, we use the default prefix `combivox_alarm_` for all entity ID examples. Your actual entity IDs may differ based on your integration name.

## Alarm Control Panel

### `alarm_control_panel.combivox_alarm`

The main alarm control panel entity.

**Supported States:**
- `disarmed` - Panel is disarmed
- `arming` - Panel is arming (exit delay active)
- `armed_away` - Away mode armed
- `armed_home` - Home mode armed
- `armed_night` - Night mode armed
- `triggered` - ALARM! The panel has detected an alarm
- `pending` - Pre-alarm state

**Configuration:**
- **Arm Away:** Arms areas configured in "Areas for Away Mode"
- **Arm Home:** Arms areas configured in "Areas for Home Mode"
- **Arm Night:** Arms areas configured in "Areas for Night Mode"
- **Disarm:** Disarms areas configured in "Areas for Disarm Mode" (or all areas if empty)

---

## System Sensors

### `sensor.combivox_alarm_ystem_status`
Current alarm state of the panel.

**States:** `disarmed`, `arming`, `armed_away`, `armed_home`, `armed_night`, `triggered`, `pending`

**Attributes:**
- `alarm_hex` - Raw hex code from panel (e.g., `0C`, `8C`)

### `sensor.combivox_alarm_model`
Device model and web interface type.

**States:** Example: `Amica 64 LTE + AmicaWeb Plus`

**Attributes:**
- `model_raw` - Raw model name from panel
- `web_interface` - Web interface type (AmicaWeb, AmicaWeb Plus, SmartWeb)

### `sensor.combivox_alarm_datetime`
Panel date and time.

**Attributes:**
- `datetime` - ISO 8601 formatted datetime with timezone

### `sensor.combivox_alarm_gsm_status`
GSM connection status.

**States:**
- `ok` - GSM connected and working
- `no_sim` - No SIM card detected
- `searching` - Searching for GSM network
- `unknown` - Status unknown

**Attributes:**
- `gsm_hex` - Raw hex status code from panel

### `sensor.combivox_alarm_gsm_operator`
GSM operator name.

**States:** `vodafone`, `tim`, `wind`, `combivox`, `other`, `unknown`

**Attributes:**
- `operator_hex` - Raw hex operator code

### `sensor.combivox_alarm_gsm_signal`
GSM signal strength as percentage.

**States:** `0` to `100` (percentage)

**Attributes:**
- `signal_bars` - Signal strength in bars (0-5)

### `sensor.combivox_alarm_anomalies`
System anomalies/trouble status.

**States:**
- `ok` - No anomalies
- `gsm_trouble` - GSM communication fault
- `bus_trouble` - Bus communication fault
- `unknown` - Unknown status

**Attributes:**
- `anomalies_hex` - Raw hex code (for debugging)

---

## Diagnostic Buttons

### `button.combivox_alarm_reload_configuration`

Download again zones, areas, macros and commands (names included) from the panel, e.g. after changing the panel programming. If anything changed, the integration is reloaded so entities are added or renamed without restarting Home Assistant.

**Icon:** `mdi:refresh`

**Category:** CONFIG

### `button.combivox_alarm_clear_alarm_memory`
Clears alarm memory from the panel.

**Action:** Press the button to clear all alarm memory entries

**Category:** DIAGNOSTIC

---

## Zone Binary Sensors

For each zone with a configured name, the integration creates:

### `binary_sensor.combivox_alarm_<zone_name>`

Zone open/closed status sensor.

**States:**
- `on` - Zone is open (triggered)
- `off` - Zone is closed (normal)

**Device Class:** Automatically detected (window, door, motion, smoke, etc.)

**Attributes:**
- `zone_id` - Zone number (1-64, depending on panel model)
- `alarm` - True if zone is currently in alarm state
- `alarm_memory` - True if zone has alarm memory (past alarm)
- `included` - True if zone is included (not bypassed/excluded)

**Example entity IDs:**
- `binary_sensor.portoncino`
- `binary_sensor.sala`
- `binary_sensor.finestra_camera`

---

## Zone Bypass Buttons

For each zone with a configured name, the integration creates:

### `button.combivox_alarm_<zone_name>_bypass`

Toggle zone inclusion/exclusion (bypass).

**Action:** Press to toggle zone between included and excluded states

**Icon:**
- `mdi:shield` - Zone is included (active)
- `mdi:shield-off` - Zone is excluded (bypassed)

**Category:** CONFIG

**Example entity IDs:**
- `button.portoncino_bypass`
- `button.sala_bypass`

---

## Area Binary Sensors

For each area with a configured name, the integration creates:

### `binary_sensor.combivox_alarm_<area_name>`

Area armed/disarmed status sensor.

**States:**
- `on` - Area is armed
- `off` - Area is disarmed

**Icon:**
- `mdi:shield-lock` - Area is armed
- `mdi:shield-home` - Area is disarmed

**Attributes:**
- `area_id` - Area number (1-8)
- `status` - Text status: "armed" or "disarmed"

**Example entity IDs:**
- `binary_sensor.casa_mamma`
- `binary_sensor.garage`

---

## Macro/Scenario Buttons

For each macro/scenario with a configured name, the integration creates:

### `button.combivox_alarm_<macro_name>`

Execute a macro/scenario on the panel.

**Action:** Press to execute the macro

**Icon:** `mdi:play-box-outline`

**Category:** CONFIG

**Example entity IDs:**
- `button.uscita`
- `button.presto_notturno`

> **Note:** Macros must have names configured in the panel to appear as buttons.

---

## Thermostats

For each ambient with a controllable thermostat (web interface page "Clima", `numAmbProg.xml` type bit 0), the integration creates:

### `climate.combivox_alarm_<ambient_name>`

**State:** the season mode set on the panel: `heat` (winter) or `cool` (summer). The thermostat cannot be switched off or changed season from the web interface, so this is the only mode offered.

**Current temperature / target temperature:** from `reqClima.cgi` (half degrees). Target range 5–34 °C, step 0.5 °C, as in the web interface.

**HVAC action:** `heating` / `cooling` when the thermostat output is active, otherwise `idle`.

**Set temperature:** `execClima.xml` with the thermostat number and the setpoint in half degrees; accepted when the panel answers `<bs>0D</bs>`. The new setpoint is shown at once and read back from the panel after a few seconds.

**Attributes:**
- `program`: `manual`, `auto` or `off`
- `season`: `winter` or `summer`
- `thermostat`: thermostat number used for commands
- `ambient_id`, `state_code`: raw values from the panel

**Polling:** separate from the alarm status, every **Thermostat poll interval** seconds (default 30): each read gets the temperature of all ambients and the setpoint of one ambient in rotation.

**Device:** the panel device, or one device per ambient (named after it) with the option **One device per thermostat**.

> **Note:** Only tested on an Amica 64 LTE + AmicaWeb Plus with heating; the summer flag is decoded as the web interface does but has not been verified on a real panel yet.

---

## Command Switches

For each command programmed on the panel with a configured name (web interface page "Comandi"), the integration creates:

### `switch.combivox_alarm_command_<command_id>`

Turn a panel command (domotic output) on or off, as the web interface does.

**Actions:**
- Turn on → `execCmd.xml` with `val=7`
- Turn off → `execCmd.xml` with `val=0`

The command is accepted only when the panel answers `<bs>05</bs>`; otherwise an error is logged.

**State:** read from the status at every poll. The offsets of the command states are taken from the panel's own JS files (`jscript.js`: `s17`/`s18`, `jscript4.js`: `outN`/`outRfN`), as the web interface does: outputs `1..outN` are a bitmap, outputs above `outN` (e.g. 433 MHz receivers) one byte each. While the panel is still executing a command (status byte `s3` = `05`) the previous state is kept, to avoid ON → OFF → ON flicker.

**Icon:** from the command type set on the panel, as in the web interface (light, gate, heating, air conditioning, irrigation, shutter, roller door, thermostat, door, chime).

**Category:** CONFIG, or none (primary control) for the command types selected in the option **Command types shown as controls**.

**Command sequencing:** the panel accepts (`<bs>05</bs>`) but drops a command sent while it is still executing the previous one. Commands are therefore sent one at a time: after each one the status is read until the panel is no longer busy (byte `s3` ≠ `05`, at most 8 s). An OFF is not sent when the panel already reports the output OFF and nothing is in progress, and the same OFF/ON is not queued twice. This matters when two switches drive one motor (e.g. a time-based cover turning one direction off and the other on a few ms apart).

**OFF state:** shown as soon as the panel accepts the OFF; a stale ON read in the next seconds (the panel can stay busy up to ~5 s) is ignored.

> **Note:** An output with a duration programmed on the panel turns itself off when the duration expires; the switch follows it at the next poll.

> **Note:** Command names are downloaded in requests of 4 ids, as the web interface does: larger requests make the panel send a corrupted HTTP response. Names are cached and kept if a later download fails.
