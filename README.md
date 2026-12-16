# Combivox Alarm Web Integration for Home Assistant

[![hacs][hacs-shield]][hacs-url]
[![GitHub Release](https://img.shields.io/github/v/release/stich86/ha-combivox-web)](https://github.com/stich86/ha-combivox-web/releases)
[![License](https://img.shields.io/github/license/stich86/ha-combivox-web)](LICENSE)

Home Assistant integration for Combivox alarm panels (Amica/Elisa series) via AmicaWeb/AmicaWeb Plus/SmartWeb HTTP/XML interface.

**This integration will set up the following platforms:**

| Platform | Description |
|----------|-------------|
| `alarm_control_panel` | Main alarm panel with arm/disarm functionality |
| `binary_sensor` | Zone sensors (open/closed) and area sensors (armed/disarmed) |
| `sensor` | System status (model, alarm state, GSM info, date/time, anomalies) |
| `button` | Zone bypass toggles, macro/scenario execution, clear alarm memory |

## Features

- **Real-time Status Monitoring**: Polls alarm status every 5 seconds (configurable 3-300 seconds)
- **Zone Binary Sensors**: Open/closed status with alarm memory and inclusion attributes
- **Area Binary Sensors**: Armed/disarmed status with dynamic icons
- **Alarm Control Panel**: Arm Away/Home/Night, Custom Bypass (optional) and Disarm with configurable arm modes
- **Zone Bypass Buttons**: Toggle zone inclusion/exclusion
- **Macro/Scenario Buttons**: Execute panel macros and scenarios
- **Thermostats**: One climate entity per thermostat ambient (temperature, setpoint, heating/cooling activity)
- **Command Switches**: Turn the panel's programmed commands (domotic outputs, e.g. lights, shutters, gates) on and off, with their state read from the panel
- **System Sensors**: Device model, alarm state, GSM status (signal, operator), anomalies
- **Label Caching**: Saves zone/area/macro names to JSON file for fast loading
- **Smart Polling**: Single unified coordinator for efficient updates
- **Automatic Recovery**: Handles network issues and session expiration with automatic retry
  - A failed or corrupted answer (non-hex, truncated, or of a different length) is discarded and the last good values are kept
  - Entities become unavailable only when the panel gives no valid answer for a configurable time (default 60 s)
  - Automatically reconnects when panel comes back online

## Requirements

- Home Assistant 2025.11 or later
- Combivox alarm panel (Amica/Elisa series) with AmicaWeb/AmicaWeb Plus/SmartWeb module enabled (not tested with SmartWeb Video Plus)
- HTTP access to the alarm panel (default port 80)

## Installation

### Method 1: HACS (Recommended)

1. Open HACS in Home Assistant
2. Go to "Integrations"
3. Click the three dots menu → "Custom repositories"
4. Add this repository URL: `https://github.com/stich86/ha-combivox-web`
5. Click "Download" on the Combivox Alarm Web integration
6. Restart Home Assistant

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=combivox_web)

### Method 2: Manual Installation

1. Using the tool of choice, open the directory (folder) for your HA configuration (where you find `configuration.yaml`)
2. If you do not have a `custom_components` directory (folder) there, create it
3. In the `custom_components` directory (folder), create a new folder called `combivox_web`
4. Download all the files from the `custom_components/combivox_web/` directory in this repository
5. Place the files you downloaded in the new directory you created
6. Restart Home Assistant

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=combivox_web)

## Configuration

### Initial Setup

After installation, add the integration:

1. In Home Assistant, go to **Settings** → **Devices & Services**
2. Click **Add Integration**
3. Search for "Combivox Alarm Web"
4. Enter the following information in the first page:
   - **IP Address**: The IP address of your alarm panel (e.g., `192.168.1.125`)
   - **Port**: HTTP port (default: `80`)
   - **Master PIN Code**: Your master PIN code
     - If less than 6 digits, two zeros are appended to the end
     - Example: `1234` → `123400`
   - **Enable custom bypass**: Check this if you want to enable custom bypass
5. Configure scenarios, areas and arm modes for each state

### Options Configuration

After initial setup, click **Configure** on the integration to access advanced options:

#### Basic Settings
- **Scan Interval**: Polling interval in seconds (1-300, default: 5)
- **Code**: Master Code used to authenticate and arm\disarm areas and macros
- **Unavailable after**: seconds without a valid answer from the panel before entities become unavailable (10-3600, default: 60). Until then the last good values are kept.
- **Command state confirmed by the panel**: command switches turn ON only when the panel status reports the output active (status read again 1, 2, 3 and 5 s after the command), instead of as soon as the command is accepted. Useful with time-based covers that wait for the relay confirmation (e.g. Cover Time Based "wait for relay feedback") (default: off).
- **Thermostat poll interval**: seconds between thermostat reads (10-600, default: 30)
- **One device per thermostat**: each thermostat becomes its own device named after the ambient, linked to the panel, so it can be assigned to its room (default: off, thermostats are entities of the panel device). Changing it reloads the integration.
- **Command types shown as controls**: command types (as set on the panel: lights, shutters, gates, ...) whose switches are shown as primary controls instead of configuration entities (default: none). Changing it reloads the integration.

> **⚠️ Important Note about Alarm Control Panel PIN Code:**
> Home Assistant requires a PIN code to be set in the alarm control panel UI to disarm (this is a HA requirement).
> The code you enter in the alarm panel interface will be checked against the **Master Code** before executing disarm action, if the code provided doesn't match with the **Master Code** disarm action will not be performed.
> All arm/disarm commands will use the **Master Code** configured here in the integration options.

#### Area Configuration
- **Areas for Away Mode**: Multi-select of area names for away arming
- **Areas for Home Mode**: Multi-select of area names for home arming
- **Areas for Night Mode**: Multi-select of area names for night arming
- **Areas for Disarm Mode**: Multi-select of area names for selective disarming

#### Disarm Behavior

The integration supports **selective disarming**:

- **If areas are selected**: Only the selected areas will be disarmed
- **If no areas selected**: ALL areas will be disarmed (complete disarm)
- **If scenario is configured**: The scenario will be executed instead

This allows you to keep the perimeter armed while disarming only interior areas.

#### Arm Modes

For each arm type (Away/Home/Night and Custom Bypass (only if enabled)):
- **Normal**: Arming with exit delay (standard mode)
- **Immediate**: Arming without exit delay
- **Forced**: Bypass open zones and arm with delay

#### Macro/Scenario Configuration
- **Scenario for Away**: Macro to execute when arming away
- **Scenario for Home**: Macro to execute when arming home
- **Scenario for Night**: Macro to execute when arming night
- **Scenario for Disarm**: Macro to execute when disarming
- **Scenario for Custom Bypass**: Macro to execute when arming Custom Bypass (only if enabled)

**Note**: Areas have priority over scenarios when both are configured.

## Documentation

For detailed documentation, see:

- **[XML Analysis](docs/xml_analysis.md)** - Technical analysis of status9.xml byte structure
- **[Services Documentation](docs/services.md)** - Using arm/disarm services
- **[Entities Documentation](docs/entities.md)** - All created entities and their attributes
- **[Authentication Documentation](docs/authentication.md)** - How authentication works
- **[Troubleshooting](docs/troubleshooting.md)** - Common issues and solutions
- **[Supported Models](docs/supported-models.md)** - Compatibility table and reporting

## Download Diagnostics

The integration supports downloading diagnostic data:

1. Go to **Settings** → **Devices & Services**
2. Find **Combivox Alarm Web** integration
3. Click the three dots menu (⋮)
4. Select **Download Diagnostics**

A JSON file will be downloaded with comprehensive diagnostic information (connection, state, configuration, device info, live panel data).

## Support

For issues, questions, or contributions:
- **GitHub Issues**: [Create an issue](https://github.com/stich86/ha-combivox-web/issues)
- **Supported Models**: Help us improve - report your panel model in [Supported Models](docs/supported-models.md)

[hacs-shield]: https://img.shields.io/badge/hacs-default-orange.svg
[hacs-url]: https://hacs.xyz/
