"""Alarm control panel for Combivox Amica Web integration."""

import logging
import asyncio
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional, List

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    CodeFormat,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .base import CombivoxWebClient
from .exceptions import CombivoxAuthenticationError
from .const import (
    DOMAIN,
    DATA_COORDINATOR,
    DATA_CONFIG,
    CONF_AREAS_AWAY,
    CONF_AREAS_HOME,
    CONF_AREAS_NIGHT,
    CONF_ENABLE_CUSTOM_BYPASS,
    CONF_AREAS_CUSTOM_BYPASS,
    CONF_AREAS_DISARM,
    CONF_ARM_MODE_AWAY,
    CONF_ARM_MODE_HOME,
    CONF_ARM_MODE_NIGHT,
    CONF_ARM_MODE_CUSTOM_BYPASS,
    CONF_USE_USER_CODE,
    CONF_REQUIRE_ARM_CODE,
    CONF_MACRO_AWAY,
    CONF_MACRO_HOME,
    CONF_MACRO_NIGHT,
    CONF_MACRO_CUSTOM_BYPASS,
    CONF_MACRO_DISARM,
    ALARM_HEX_TO_HA_STATE,
)
from .coordinator import CombivoxDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
):
    """Set up alarm control panel from a config entry."""
    _LOGGER.info("Setting up alarm control panel")

    # Get coordinator and client
    coordinator: CombivoxDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    client: CombivoxWebClient = hass.data[DOMAIN][entry.entry_id][DATA_CONFIG]

    # Get device info for HA
    device_info = client.get_device_info_for_ha()

    # Get custom bypass enabling status
    enable_bypass = entry.options.get(CONF_ENABLE_CUSTOM_BYPASS, False)

    # Get area mappings from options (not data!)
    areas_away = entry.options.get(CONF_AREAS_AWAY, [])
    areas_home = entry.options.get(CONF_AREAS_HOME, [])
    areas_night = entry.options.get(CONF_AREAS_NIGHT, [])
    areas_custom_bypass = entry.options.get(CONF_AREAS_CUSTOM_BYPASS, [])
    areas_disarm = entry.options.get(CONF_AREAS_DISARM, [])

    # Get macro mappings from options
    macro_away = entry.options.get(CONF_MACRO_AWAY, "")
    macro_home = entry.options.get(CONF_MACRO_HOME, "")
    macro_night = entry.options.get(CONF_MACRO_NIGHT, "")
    macro_custom_bypass = entry.options.get(CONF_MACRO_CUSTOM_BYPASS, "")
    macro_disarm = entry.options.get(CONF_MACRO_DISARM, "")

    # Get arm mode mappings from options
    arm_mode_away = entry.options.get(CONF_ARM_MODE_AWAY, "normal")
    arm_mode_home = entry.options.get(CONF_ARM_MODE_HOME, "normal")
    arm_mode_night = entry.options.get(CONF_ARM_MODE_NIGHT, "normal")
    arm_mode_custom_bypass = entry.options.get(CONF_ARM_MODE_CUSTOM_BYPASS, "normal")

    _LOGGER.info("Alarm panel loading - arm modes: away=%s, home=%s, night=%s, custom_bypass=%s", 
                arm_mode_away, arm_mode_home, arm_mode_night, arm_mode_custom_bypass)

    entity = CombivoxAlarmControlPanel(
        client=client,
        coordinator=coordinator,
        device_info=device_info,
        areas_away=areas_away,
        areas_home=areas_home,
        areas_night=areas_night,
        areas_custom_bypass=areas_custom_bypass,
        areas_disarm=areas_disarm,
        macro_away=macro_away,
        macro_home=macro_home,
        macro_night=macro_night,
        enable_bypass=enable_bypass,
        macro_custom_bypass=macro_custom_bypass,
        macro_disarm=macro_disarm,
        arm_mode_away=arm_mode_away,
        arm_mode_home=arm_mode_home,
        arm_mode_night=arm_mode_night,
        arm_mode_custom_bypass=arm_mode_custom_bypass,
        use_user_code=entry.options.get(CONF_USE_USER_CODE, False),
        require_arm_code=entry.options.get(CONF_REQUIRE_ARM_CODE, False),
    )

    async_add_entities([entity], update_before_add=True)

    # Store entity reference for dynamic updates
    hass.data[DOMAIN][entry.entry_id]["alarm_panel_entity"] = entity

    _LOGGER.info("Alarm control panel added")


class CombivoxAlarmControlPanel(CoordinatorEntity, AlarmControlPanelEntity):
    """Alarm control panel for Combivox."""

    def __init__(
        self,
        client: CombivoxWebClient,
        coordinator: CombivoxDataUpdateCoordinator,
        device_info: Dict[str, Any],
        areas_away: List[int],
        areas_home: List[int],
        areas_night: List[int],
        areas_custom_bypass: List[int],
        areas_disarm: List[int],
        macro_away: str = "",
        macro_home: str = "",
        macro_night: str = "",
        enable_bypass: bool = False,
        macro_custom_bypass: str = "",
        macro_disarm: str = "",
        arm_mode_away: str = "normal",
        arm_mode_home: str = "normal",
        arm_mode_night: str = "normal",
        arm_mode_custom_bypass: str = "normal",
        use_user_code: bool = False,
        require_arm_code: bool = False,
    ):
        """Initialize the alarm control panel."""
        super().__init__(coordinator)
        self.client = client
        self.coordinator = coordinator

        self.enable_bypass = enable_bypass

        # Store area mappings for each arm mode (NO DEFAULTS - use exactly what's configured)
        # Empty list = no areas configured for this mode
        self.areas_away = areas_away if areas_away else []
        self.areas_home = areas_home if areas_home else []
        self.areas_night = areas_night if areas_night else []
        self.areas_disarm = areas_disarm if areas_disarm else []
        self.areas_custom_bypass = areas_custom_bypass if areas_custom_bypass else []

        # Store macro mappings for each arm/disarm action
        self.macro_away = macro_away
        self.macro_home = macro_home
        self.macro_night = macro_night
        self.macro_disarm = macro_disarm
        self.macro_custom_bypass = macro_custom_bypass

        # Store arm mode for each arm action
        self.arm_mode_away = arm_mode_away
        self.arm_mode_home = arm_mode_home
        self.arm_mode_night = arm_mode_night
        self.arm_mode_custom_bypass = arm_mode_custom_bypass

        self._attr_unique_id = "combivox_alarm_panel"
        self._attr_name = "Combivox Alarm"
        self._attr_device_info = device_info
        self._attr_code_format = CodeFormat.NUMBER
        self._attr_supported_features = (
            AlarmControlPanelEntityFeature.ARM_HOME
            | AlarmControlPanelEntityFeature.ARM_AWAY
            | AlarmControlPanelEntityFeature.ARM_NIGHT            
        )

        if enable_bypass:
            self._attr_supported_features |= AlarmControlPanelEntityFeature.ARM_CUSTOM_BYPASS

        # Tell the card whether to ask for a PIN; enforce this server-side too.
        self.use_user_code = use_user_code
        self.require_arm_code = require_arm_code
        self._attr_code_arm_required = require_arm_code

        _LOGGER.debug("Alarm panel initialized - arm modes: away=%s, home=%s, night=%s, custom_bypass=%s",
                     self.arm_mode_away, self.arm_mode_home, self.arm_mode_night, self.arm_mode_custom_bypass)

    def update_use_user_code(self, enabled: bool) -> None:
        """Update command authentication without replacing polling credentials."""
        self.use_user_code = enabled
        self.async_write_ha_state()

    def update_require_arm_code(self, enabled: bool) -> None:
        """Update both the card's PIN requirement and backend enforcement."""
        self.require_arm_code = enabled
        self._attr_code_arm_required = enabled
        self.async_write_ha_state()

    @asynccontextmanager
    async def _command_client(self, code: Optional[str], disarm: bool = False):
        """Choose legacy authentication or delegate PIN validation to the panel."""
        if not disarm and self.require_arm_code:
            if not isinstance(code, str) or not code:
                raise ServiceValidationError("An arming PIN is required")
            if not self.use_user_code and code != self.client.code:
                raise ServiceValidationError("Invalid arming PIN")

        if not self.use_user_code:
            if disarm and (not code or code != self.client.code):
                raise ServiceValidationError("Invalid disarm PIN")
            yield self.client
            return

        if not disarm and code in (None, ""):
            # Code-free arming is an existing feature. Only an absent PIN may
            # use the configured session; a supplied but invalid PIN must fail.
            yield self.client
            return

        try:
            async with self.client.command_session(code) as client:
                yield client
        except CombivoxAuthenticationError:
            raise ServiceValidationError(
                "The panel could not authenticate the supplied user PIN"
            ) from None

    async def async_added_to_hass(self) -> None:
        """Run when entity is added to HA."""
        await super().async_added_to_hass()
        # Register for coordinator updates
        self.async_on_remove(
            self.coordinator.async_add_listener(self._handle_coordinator_update)
        )

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()

    def update_areas(self, areas_away: List[int], areas_home: List[int], areas_night: List[int], areas_custom_bypass: List[int], areas_disarm: List[int]) -> None:
        """Update the area mappings dynamically."""
        # NO DEFAULTS - use exactly what's configured
        self.areas_away = areas_away if areas_away else []
        self.areas_home = areas_home if areas_home else []
        self.areas_night = areas_night if areas_night else []
        self.areas_custom_bypass = areas_custom_bypass if areas_custom_bypass else []
        self.areas_disarm = areas_disarm if areas_disarm else []
        _LOGGER.info("Alarm panel areas UPDATED - away: %s, home: %s, night: %s, custom_bypass: %s, disarm: %s",
                     self.areas_away or "(none)", self.areas_home or "(none)",
                     self.areas_night or "(none)", self.areas_custom_bypass or "(none)", self.areas_disarm or "(none)")

    def update_macros(self, macro_away: str, macro_home: str, macro_night: str, macro_custom_bypass: str, macro_disarm: str) -> None:
        """Update the macro mappings dynamically."""
        self.macro_away = macro_away
        self.macro_home = macro_home
        self.macro_night = macro_night
        self.macro_custom_bypass = macro_custom_bypass
        self.macro_disarm = macro_disarm
        _LOGGER.debug("Alarm panel macros updated - away: %s, home: %s, night: %s, custom_bypass: %s, disarm: %s",
                     self.macro_away or "(none)", self.macro_home or "(none)",
                     self.macro_night or "(none)", self.macro_custom_bypass or "(none)", self.macro_disarm or "(none)")

    def update_arm_modes(self, arm_mode_away: str, arm_mode_home: str, arm_mode_night: str, arm_mode_custom_bypass: str) -> None:
        """Update the arm mode configurations dynamically."""
        self.arm_mode_away = arm_mode_away
        self.arm_mode_home = arm_mode_home
        self.arm_mode_night = arm_mode_night
        self.arm_mode_custom_bypass = arm_mode_custom_bypass
        _LOGGER.debug("Alarm panel arm modes updated - away: %s, home: %s, night: %s, night: %s, custom_bypass: %s",
                     self.arm_mode_away, self.arm_mode_home, self.arm_mode_night, self.arm_mode_custom_bypass)

    def update_enable_bypass(self, enable_bypass: bool) -> None:
        """Update custom bypass enabling status."""
        self.enable_bypass = enable_bypass
        if enable_bypass:
            # Add features
            self._attr_supported_features |= AlarmControlPanelEntityFeature.ARM_CUSTOM_BYPASS
        else:
            # Remove features
            self._attr_supported_features &= ~AlarmControlPanelEntityFeature.ARM_CUSTOM_BYPASS
        
        # Force Home Assistant to redraw entity UI
        self.async_write_ha_state()

    @property
    def state(self) -> str:
        """Return the state of the alarm."""
        # First check alarm state (triggered/pending/arming)
        alarm_hex = (self.coordinator.data or {}).get("alarm_hex", "")

        # Check priority alarm states from hex mapping
        if alarm_hex in ALARM_HEX_TO_HA_STATE:
            return ALARM_HEX_TO_HA_STATE[alarm_hex]

        # Determine mode from armed areas
        mode = self._determine_current_mode()

        # If no area armed → disarmed
        if mode == "unknown":
            return "disarmed"

        # Return armed_{mode} state
        return f"armed_{mode}"

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        """Return additional state attributes."""
        armed_areas = (self.coordinator.data or {}).get("armed_areas", [])
        current_mode = self._determine_current_mode()

        attrs = {
            "armed_areas": armed_areas,
            "status_hex": (self.coordinator.data or {}).get("status_hex", ""),
            "alarm_hex": (self.coordinator.data or {}).get("alarm_hex", ""),
            "alarm_state": (self.coordinator.data or {}).get("alarm_state", ""),
            "areas_away_mode": self.areas_away,
            "areas_home_mode": self.areas_home,
            "areas_night_mode": self.areas_night,
            "areas_custom_bypass_mode": self.areas_custom_bypass,
            "areas_disarm_mode": self.areas_disarm,
            "arm_mode_away": self.arm_mode_away,
            "arm_mode_home": self.arm_mode_home,
            "arm_mode_night": self.arm_mode_night,
            "arm_mode_custom_bypass": self.arm_mode_custom_bypass,
            "current_mode": current_mode,
        }
        return attrs

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return not self.coordinator._panel_unavailable

    def _determine_current_mode(self) -> str:
        """Determine current mode from armed areas.

        Returns:
            Mode string: "away", "home", "night", or "custom_bypass"
        """
        armed_areas = (self.coordinator.data or {}).get("armed_areas", [])

        # If no area armed → no mode
        if not armed_areas:
            return "unknown"

        # Compare with configuration to determine mode
        if set(armed_areas) == set(self.areas_away):
            return "away"
        elif set(armed_areas) == set(self.areas_home):
            return "home"
        elif set(armed_areas) == set(self.areas_night):
            return "night"
        else:
            # Non-standard configuration
            return "custom_bypass"

    async def _execute_macro_if_configured(
        self, macro_id: str, client: Optional[CombivoxWebClient] = None,
        log_failure: bool = True,
    ) -> bool:
        """Execute a macro if configured."""
        if not macro_id:
            return False

        try:
            # Convert macro_id to int
            macro_id_int = int(macro_id)

            # Get macros config from client
            macros_config = self.client.get_macros_config()

            # Find macro name for logging
            macro_name = "Unknown"
            for macro in macros_config:
                if macro.get("macro_id") == macro_id_int:
                    macro_name = macro.get("macro_name", "Unknown")
                    break

            _LOGGER.info("Executing macro %s: %s", macro_id, macro_name)

            success = await (client or self.client).execute_macro(macro_id_int, macro_name)

            if success:
                _LOGGER.info("Macro %s (%s) executed successfully", macro_id, macro_name)
            elif log_failure:
                _LOGGER.error("Failed to execute macro %s (%s)", macro_id, macro_name)

            return success

        except Exception as e:
            _LOGGER.error("Error executing macro %s: %s", macro_id, e)
            return False

    async def _confirm_scenario_disarm(self, before: Optional[Dict[str, Any]]) -> bool:
        """Verify through the polling account after the command session closes.

        Only read status: never repeat a scenario with the configured PIN.
        Require an actual transition, not an already disarmed panel.
        """
        _LOGGER.warning(
            "Disarm scenario %s monitoring verification: before_state=%s, before_armed_areas=%s",
            self.macro_disarm,
            before.get("state") if before else None,
            before.get("armed_areas") if before else None,
        )
        if (not before or not isinstance(before.get("armed_areas"), list)
                or not before["armed_areas"]):
            return False

        for attempt in range(6):
            if attempt:
                await asyncio.sleep(2)
            updated = await self.client.get_status()
            _LOGGER.warning(
                "Disarm scenario %s monitoring verification %d/6: state=%s, armed_areas=%s",
                self.macro_disarm, attempt + 1,
                updated.get("state") if updated else None,
                updated.get("armed_areas") if updated else None,
            )
            if (updated and updated.get("state") in (
                    "disarmed", "disarmed_gsm_excluded")
                    and updated.get("armed_areas") == []):
                _LOGGER.info("Disarm scenario confirmed by monitoring session")
                return True
        return False

    def _determine_arm_strategy(self, macro: str, areas: List[int], mode: str) -> Dict[str, Any]:
        """Determine arm strategy based on macro/areas configuration.

        Args:
            macro: Macro ID string
            areas: List of area IDs
            mode: Arm mode (away/home/night/custom_bypass) for logging

        Returns:
            Dict with 'type' ('areas' or 'macro') and 'data' (areas list or macro ID)
        """
        if macro and areas:
            _LOGGER.warning("Arm %s - BOTH scenario (macro=%s) and areas (%s) configured. Using AREAS (priority).",
                          mode, macro, areas)
            return {"type": "areas", "data": areas}
        elif macro:
            return {"type": "macro", "data": macro}
        else:
            return {"type": "areas", "data": areas}

    async def _execute_arm_strategy(
        self, strategy: Dict[str, Any], mode: str, arm_mode: str,
        code: Optional[str] = None,
    ) -> bool:
        """Execute arm strategy and refresh state.

        Args:
            strategy: Dict from _determine_arm_strategy with 'type' and 'data'
            mode: Arm mode (away/home/night)
            arm_mode: Arm mode type (normal/immediate/forced)

        Returns:
            bool: True if successful, False otherwise
        """
        async with self._command_client(code) as client:
            if strategy["type"] == "areas":
                areas = strategy["data"]
                _LOGGER.info("Arm %s - areas: %s, mode: %s", mode, areas, arm_mode)
                success = await client.arm_areas(areas, mode=mode, arm_mode=arm_mode)
            else:
                success = await self._execute_macro_if_configured(strategy["data"], client)

        if not success and self.use_user_code:
            raise HomeAssistantError("The panel did not confirm the requested arm command")

        if success:
            # Wait for command to take effect
            await asyncio.sleep(2)
            # Refresh coordinator to get new state
            await self.coordinator.async_refresh()
        else:
            _LOGGER.error("Failed to arm %s", mode)

        return success

    async def _arm_with_mode(
        self, mode: str, areas: List[int], macro_id: str, arm_mode: str,
        code: Optional[str] = None,
    ) -> None:
        """Generic arm method with macro/areas priority logic.

        Args:
            mode: Arm mode (away/home/night/custom_bypass)
            areas: List of area IDs for this mode
            macro_id: Macro ID for this mode
            arm_mode: Arm mode type (normal/immediate/forced)
        """
        _LOGGER.debug("Arm %s - macro_%s='%s', areas_%s=%s, arm_mode=%s",
                     mode, mode, macro_id, mode, areas, arm_mode)

        # Determine strategy (areas vs macro)
        strategy = self._determine_arm_strategy(macro_id, areas, mode)

        # Check if we have something to execute
        if strategy["type"] == "areas" and not strategy["data"]:
            # No areas and no macro configured
            _LOGGER.error("Arm %s - FAILED: No scenario or areas configured for %s mode! "
                         "Please configure at least one in integration options.",
                         mode.capitalize(), mode.capitalize())
            return

        # Execute the determined strategy
        await self._execute_arm_strategy(strategy, mode, arm_mode, code)

    async def async_alarm_arm_away(self, code: Optional[str] = None) -> None:
        """Send arm away command."""
        await self._arm_with_mode("away", self.areas_away, self.macro_away, self.arm_mode_away, code)

    async def async_alarm_arm_home(self, code: Optional[str] = None) -> None:
        """Send arm home command."""
        await self._arm_with_mode("home", self.areas_home, self.macro_home, self.arm_mode_home, code)

    async def async_alarm_arm_night(self, code: Optional[str] = None) -> None:
        """Send arm night command."""
        await self._arm_with_mode("night", self.areas_night, self.macro_night, self.arm_mode_night, code)

    async def async_alarm_arm_custom_bypass(self, code: Optional[str] = None) -> None:
        """Send arm custom bypass command."""
        await self._arm_with_mode("custom_bypass", self.areas_custom_bypass, self.macro_custom_bypass, self.arm_mode_custom_bypass, code)

    async def async_alarm_disarm(self, code: Optional[str] = None) -> None:
        """Send disarm command."""
        if not self.use_user_code and (not code or code != self.client.code):
            _LOGGER.warning("Disarm attempted without a valid configured PIN")
            return

        _LOGGER.debug("Disarm called - macro_disarm='%s', areas_disarm=%s (type: %s)",
                     self.macro_disarm, self.areas_disarm, type(self.areas_disarm))

        verify_scenario = bool(self.use_user_code and self.macro_disarm and not self.areas_disarm)
        before = await self.client.get_status() if verify_scenario else None

        async with self._command_client(code, disarm=True) as client:
            if self.macro_disarm and self.areas_disarm:
                _LOGGER.warning(
                    "Disarm has both scenario and areas configured; using areas"
                )

            if self.macro_disarm and not self.areas_disarm:
                success = await self._execute_macro_if_configured(
                    self.macro_disarm, client, log_failure=not verify_scenario
                )
            elif self.areas_disarm:
                success = await client.disarm_areas(self.areas_disarm)
            else:
                areas_config = client.get_areas_config()
                all_areas = [area["area_id"] for area in areas_config] if areas_config else list(range(1, 9))
                success = await client.disarm_areas(all_areas)

        if not success and verify_scenario:
            success = await self._confirm_scenario_disarm(before)
            if not success:
                _LOGGER.error("Disarm scenario %s could not be confirmed by monitoring session", self.macro_disarm)

        if not success and self.use_user_code:
            raise HomeAssistantError("The panel did not confirm the requested disarm command")

        if success:
            # Wait for command to take effect
            await asyncio.sleep(2)
            # Refresh coordinator to get new state
            await self.coordinator.async_refresh()
        else:
            _LOGGER.error("Failed to disarm")
