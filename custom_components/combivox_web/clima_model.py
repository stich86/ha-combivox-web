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
