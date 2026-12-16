"""Thermostats (Combivox "clima") as climate entities.

Read: reqClima.cgi?id=43&req=255 every clima_scan_interval seconds (option, all
ambients in one request) plus one reqClima.cgi?id=45&req=N per cycle in
rotation for the setpoint (all of them on the first cycle).
Write: execClima.xml with the new setpoint. The web interface cannot switch a
thermostat off or change manual/automatic or summer/winter: those are shown
as attributes only.
"""

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .base import CombivoxWebClient
from .clima_model import clima_device_info, climate_view, encode_setpoint
from .const import (
    CONF_UNAVAILABLE_AFTER,
    DEFAULT_UNAVAILABLE_AFTER,
    CONF_CLIMA_SEPARATE_DEVICES,
    DEFAULT_CLIMA_SEPARATE_DEVICES,
    DATA_CLIMA_SEPARATE_DEVICES,
    DOMAIN,
    DATA_CONFIG,
    AMBIENT_TYPE_CLIMA,
    CLIMA_SCAN_INTERVAL,
    CONF_CLIMA_SCAN_INTERVAL,
    DATA_CLIMA_COORDINATOR,
    CLIMA_MIN_TEMP,
    CLIMA_MAX_TEMP,
    CLIMA_TEMP_STEP,
)

_LOGGER = logging.getLogger(__name__)

# After a setpoint change: read the ambient back after this delay, and keep
# showing the requested setpoint until the panel reports it (or the timeout)
CLIMA_READBACK_DELAY = 8
CLIMA_PENDING_TIMEOUT = 60


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
):
    """Set up thermostat entities from a config entry."""
    client: CombivoxWebClient = hass.data[DOMAIN][entry.entry_id][DATA_CONFIG]
    ambients = [a for a in client.get_ambients_config()
                if a.get("ambient_type", 0) & AMBIENT_TYPE_CLIMA]
    if not ambients:
        _LOGGER.info("No thermostat ambients on this panel")
        return

    interval = entry.options.get(CONF_CLIMA_SCAN_INTERVAL, CLIMA_SCAN_INTERVAL) or CLIMA_SCAN_INTERVAL
    coordinator = CombivoxClimaCoordinator(
        hass, client, [a["ambient_id"] for a in ambients], interval,
        int(entry.options.get(CONF_UNAVAILABLE_AFTER, DEFAULT_UNAVAILABLE_AFTER) or DEFAULT_UNAVAILABLE_AFTER),
    )
    # Kept so an options change can update the interval without a reload
    hass.data[DOMAIN][entry.entry_id][DATA_CLIMA_COORDINATOR] = coordinator
    # Not async_config_entry_first_refresh: a busy panel must not fail the
    # platform; entities stay unavailable until the first successful poll
    await coordinator.async_refresh()

    device_info = client.get_device_info_for_ha()
    separate = bool(entry.options.get(CONF_CLIMA_SEPARATE_DEVICES, DEFAULT_CLIMA_SEPARATE_DEVICES))
    # Kept so the options listener can reload the entry when it changes
    hass.data[DOMAIN][entry.entry_id][DATA_CLIMA_SEPARATE_DEVICES] = separate
    if not separate:
        _detach_clima_devices(hass, entry, device_info)
    async_add_entities(
        CombivoxClimate(coordinator, client, device_info, a["ambient_id"], a["ambient_name"],
                        separate)
        for a in ambients
    )
    _LOGGER.info("Adding %d thermostats", len(ambients))


def _detach_clima_devices(hass: HomeAssistant, entry: ConfigEntry,
                          panel_info: Dict[str, Any]) -> None:
    """Remove the per-thermostat devices left over when the option is turned off."""
    domain, panel_id = next(iter(panel_info["identifiers"]))
    prefix = f"{panel_id}_clima_"
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if any(i[0] == domain and str(i[1]).startswith(prefix) for i in device.identifiers):
            _LOGGER.info("Removing thermostat device %s (separate devices disabled)", device.name)
            registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


class CombivoxClimaCoordinator(DataUpdateCoordinator):
    """Polls the thermostats, separately from the 5-second alarm status."""

    def __init__(self, hass: HomeAssistant, client: CombivoxWebClient, ambient_ids: List[int],
                 scan_interval: int = CLIMA_SCAN_INTERVAL,
                 unavailable_after: int = DEFAULT_UNAVAILABLE_AFTER):
        super().__init__(
            hass,
            _LOGGER,
            name="Combivox Clima",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self._ambient_ids = ambient_ids
        self._next = 0
        self.details: Dict[int, Dict[str, int]] = {}
        self.unavailable_after = unavailable_after
        self._last_success = time.monotonic()
        # Last good reading of every ambient: a failed or partial answer keeps them
        self._last_list: Dict[int, Dict[str, int]] = {}

    def _timeout(self) -> float:
        # Never shorter than two polls, or a slow interval would flap
        interval = self.update_interval.total_seconds() if self.update_interval else 0
        return max(self.unavailable_after, 2 * interval + 5)

    async def _async_update_data(self) -> Dict[str, Any]:
        try:
            clima_list = await self.client.get_clima_list()
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.debug("reqClima error: %s", err)
            clima_list = None
        if not clima_list:
            elapsed = time.monotonic() - self._last_success
            if not self._last_list or elapsed >= self._timeout():
                raise UpdateFailed(
                    f"No valid thermostat data from panel (reqClima) for {int(elapsed)} seconds")
            _LOGGER.warning("No valid thermostat data (last valid %d s ago) - keeping last values",
                            int(elapsed))
            return {"list": dict(self._last_list), "details": dict(self.details)}

        self._last_success = time.monotonic()
        # Ambients missing from a partial answer keep their previous reading
        self._last_list.update(clima_list)
        clima_list = dict(self._last_list)

        # Setpoints: every missing one (first cycle), then one ambient per cycle
        missing = [a for a in self._ambient_ids if a not in self.details]
        if missing:
            targets = missing
        else:
            targets = [self._ambient_ids[self._next % len(self._ambient_ids)]]
            self._next += 1
        for ambient_id in targets:
            detail = await self.client.get_clima_detail(ambient_id)
            if detail:
                self.details[ambient_id] = detail

        return {"list": clima_list, "details": dict(self.details)}

    async def async_refresh_ambient(self, ambient_id: int) -> None:
        """Read one ambient now (after a command) and notify the entities."""
        detail = await self.client.get_clima_detail(ambient_id)
        if detail and self.data is not None:
            self.details[ambient_id] = detail
            # Keep the list temperature/flags in step with the fresh detail
            clima_list = dict(self.data.get("list") or {})
            clima_list[ambient_id] = {"temp": detail["temp"], "flags": detail["flags"]}
            self.async_set_updated_data({"list": clima_list, "details": dict(self.details)})


class CombivoxClimate(CoordinatorEntity, ClimateEntity):
    """One Combivox thermostat ambient."""

    _attr_has_entity_name = True
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = CLIMA_MIN_TEMP
    _attr_max_temp = CLIMA_MAX_TEMP
    _attr_target_temperature_step = CLIMA_TEMP_STEP
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE

    def __init__(
        self,
        coordinator: CombivoxClimaCoordinator,
        client: CombivoxWebClient,
        device_info: Dict[str, Any],
        ambient_id: int,
        ambient_name: str,
        separate_device: bool = False,
    ):
        super().__init__(coordinator)
        self.client = client
        self.ambient_id = ambient_id
        self._attr_unique_id = f"combivox_climate_{ambient_id}"
        if separate_device:
            # Own device per ambient: the entity takes the device name (the ambient)
            self._attr_name = None
            self._attr_device_info = clima_device_info(device_info, ambient_id, ambient_name)
        else:
            self._attr_name = ambient_name
            self._attr_device_info = device_info
        self._pending_target: Optional[float] = None
        self._pending_until = 0.0

    def _view(self) -> Dict[str, Any]:
        data = self.coordinator.data or {}
        return climate_view(
            (data.get("list") or {}).get(self.ambient_id),
            (data.get("details") or {}).get(self.ambient_id),
        )

    @property
    def available(self) -> bool:
        data = self.coordinator.data or {}
        return super().available and self.ambient_id in (data.get("list") or {})

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode(self._view()["hvac_mode"])

    @property
    def hvac_modes(self) -> List[HVACMode]:
        # Only the current (season) mode: it cannot be changed from the web interface
        return [self.hvac_mode]

    @property
    def hvac_action(self) -> HVACAction:
        return HVACAction(self._view()["hvac_action"])

    @property
    def native_current_temperature(self) -> Optional[float]:
        return self._view()["current_temperature"]

    @property
    def native_target_temperature(self) -> Optional[float]:
        reported = self._view()["target_temperature"]
        if self._pending_target is not None:
            if reported == self._pending_target or time.monotonic() > self._pending_until:
                self._pending_target = None
            else:
                return self._pending_target
        return reported

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        view = self._view()
        return {
            "program": view["program"],          # manual / auto / off
            "season": view["season"],            # winter / summer
            "thermostat": view["thermostat"],    # nCmd for execClima.xml
            "ambient_id": self.ambient_id,
            "state_code": view["state_code"],
        }

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        thermostat = self._view()["thermostat"]
        if thermostat is None:
            await self.coordinator.async_refresh_ambient(self.ambient_id)
            thermostat = self._view()["thermostat"]
        if thermostat is None:
            raise HomeAssistantError(f"Thermostat {self.name} not available on the panel")

        value = encode_setpoint(temperature)
        if not await self.client.set_clima_setpoint(thermostat, value):
            raise HomeAssistantError(f"Panel rejected the setpoint for {self.name}")

        self._pending_target = value / 2
        self._pending_until = time.monotonic() + CLIMA_PENDING_TIMEOUT
        self.async_write_ha_state()

        async def _read_back() -> None:
            await asyncio.sleep(CLIMA_READBACK_DELAY)
            await self.coordinator.async_refresh_ambient(self.ambient_id)

        self.hass.async_create_task(_read_back())

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == self.hvac_mode:
            return
        raise HomeAssistantError(
            "The Combivox web interface cannot change the thermostat mode "
            "(off, summer/winter); set it on the thermostat or the panel"
        )
