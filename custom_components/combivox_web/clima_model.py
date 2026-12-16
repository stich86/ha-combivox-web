"""Thermostat ("clima") value decoding, without Home Assistant dependencies.

Encodings used by the panel web UI (jscript43.js / jscript45.js):
- temperatures are half degrees: 41 = 20.5 C; values >= 128 are negative
  (-(v - 128) / 2); 255 = not available
- state flags (reqClima): bits 0-3 = 0 off, 1 manual, >1 automatic;
  bit 6 (64) = output active (heating/cooling request);
  bit 7 (128) = cooling (summer), 0 = heating (winter)
"""

from typing import Any, Dict, Optional

from .const import CLIMA_MAX_TEMP, CLIMA_MIN_TEMP

TEMP_NOT_AVAILABLE = 255
STATE_MODE_MASK = 0x0F
STATE_ACTIVE = 0x40
STATE_SUMMER = 0x80


def decode_temp(raw: Optional[int]) -> Optional[float]:
    """Panel half-degree value to Celsius (None if not available)."""
    if raw is None or raw == TEMP_NOT_AVAILABLE:
        return None
    if raw >= 128:
        return -(raw - 128) / 2
    return raw / 2


def encode_setpoint(temperature: float) -> int:
    """Celsius setpoint to the execClima val (half degrees), clamped to the web UI range."""
    temperature = min(max(float(temperature), CLIMA_MIN_TEMP), CLIMA_MAX_TEMP)
    return int(round(temperature * 2))


def decode_state(flags: Optional[int]) -> Dict[str, Any]:
    """Decode reqClima state flags."""
    flags = flags or 0
    mode_code = flags & STATE_MODE_MASK
    if mode_code == 0:
        program = "off"
    elif mode_code == 1:
        program = "manual"
    else:
        program = "auto"
    return {
        "on": mode_code != 0,
        "program": program,
        "program_code": mode_code,
        "active": bool(flags & STATE_ACTIVE),
        "summer": bool(flags & STATE_SUMMER),
        "raw": flags,
    }


def climate_view(entry: Optional[Dict[str, int]], detail: Optional[Dict[str, int]]) -> Dict[str, Any]:
    """
    Home Assistant view of one ambient.

    entry: reqClima list item {"temp", "flags"} (polled every cycle)
    detail: reqClima detail {"temp", "setpoint", "flags", "thermostat"} (polled less often)

    The thermostat cannot be switched off from the web interface, so the only
    controllable mode is the season one: "heat" in winter, "cool" in summer.
    "off" appears only if the panel reports the thermostat off (read-only).
    """
    flags = entry.get("flags") if entry else (detail.get("flags") if detail else None)
    state = decode_state(flags)
    if not state["on"]:
        hvac_mode, hvac_action = "off", "off"
    elif state["summer"]:
        hvac_mode = "cool"
        hvac_action = "cooling" if state["active"] else "idle"
    else:
        hvac_mode = "heat"
        hvac_action = "heating" if state["active"] else "idle"

    current = None
    if entry:
        current = decode_temp(entry.get("temp"))
    if current is None and detail:
        current = decode_temp(detail.get("temp"))

    return {
        "hvac_mode": hvac_mode,
        "hvac_action": hvac_action,
        "current_temperature": current,
        "target_temperature": decode_temp(detail.get("setpoint")) if detail else None,
        "program": state["program"],
        "season": "summer" if state["summer"] else "winter",
        "thermostat": detail.get("thermostat") if detail else None,
        "state_code": state["raw"],
    }


def clima_device_info(panel_info: Dict[str, Any], ambient_id: int, ambient_name: str) -> Dict[str, Any]:
    """Device of one thermostat ambient, linked to the panel device.

    Each thermostat gets its own device named after the ambient, so the
    entity name is just the ambient ("Sala", not "Combivox Alarm Sala") and
    the device can be assigned to its room.
    """
    panel_identifier = next(iter(panel_info["identifiers"]))
    return {
        "identifiers": {(panel_identifier[0], f"{panel_identifier[1]}_clima_{ambient_id}")},
        "name": ambient_name,
        "manufacturer": panel_info.get("manufacturer", "Combivox"),
        "model": "Termostato",
        "via_device": panel_identifier,
    }
