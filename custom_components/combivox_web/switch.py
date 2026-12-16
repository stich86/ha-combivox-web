"""Switches for Combivox Amica Web integration."""

import logging
import time
from typing import Any, Dict, Optional

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .base import CombivoxWebClient
from .const import (
    DOMAIN,
    DATA_COORDINATOR,
    DATA_CONFIG,
    COMMAND_TYPE_TO_ICON,
    COMMAND_DEFAULT_ICON,
    CONF_COMMAND_TYPES_AS_CONTROLS,
    DATA_COMMAND_TYPES_AS_CONTROLS,
)
from .coordinator import CombivoxDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

# Confirmed command state: extra status reads after a command (seconds from
# the command), so the panel's ON/OFF is seen quickly instead of at the next poll
CONFIRM_REFRESH_DELAYS = (1, 2, 3, 5)

# A command sent to a switch less than this many seconds ago may not show in
# the panel status yet: OFF is then always sent
RECENT_COMMAND_WINDOW = 15

# After the panel accepts an OFF the switch shows OFF at once (a cover waits
# only a few seconds for the relay echo, while the panel can stay busy ~5 s
# before its status shows it); an ON still read from the panel in the next
# OFF_HOLD seconds is ignored
OFF_HOLD = 10


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
):
    """Set up switches from a config entry."""
    _LOGGER.info("Setting up command switches")

    # Get coordinator and client
    coordinator: CombivoxDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    client: CombivoxWebClient = hass.data[DOMAIN][entry.entry_id][DATA_CONFIG]

    # Get device info for HA
    device_info = client.get_device_info_for_ha()

    # Get commands configuration
    commands_config = client.get_commands_config()

    # Command types shown as primary controls (option); others stay "config"
    types_as_controls = set(entry.options.get(CONF_COMMAND_TYPES_AS_CONTROLS, []) or [])
    hass.data[DOMAIN][entry.entry_id][DATA_COMMAND_TYPES_AS_CONTROLS] = types_as_controls

    entities = []

    # Create a switch for each command (all commands are switches)
    if commands_config:
        for command in commands_config:
            command_name = command.get("command_name")
            command_id = command.get("command_id")

            # Create switches for all commands with names
            if command_name:
                entities.append(CombivoxCommandSwitch(
                    coordinator,
                    client,
                    device_info,
                    command_id,
                    command_name,
                    command.get("icon_type"),
                    command.get("icon_type") in types_as_controls
                ))

    _LOGGER.info("Adding %d command switches", len(entities))
    async_add_entities(entities, update_before_add=True)


class CombivoxCommandSwitch(CoordinatorEntity, SwitchEntity):
    """Switch for executing commands (type=switch, bistabile)."""

    def __init__(
        self,
        coordinator: CombivoxDataUpdateCoordinator,
        client: CombivoxWebClient,
        device_info: Dict[str, Any],
        command_id: int,
        command_name: str,
        icon_type: Optional[int] = None,
        as_control: bool = False
    ):
        """Initialize the command switch."""
        super().__init__(coordinator)
        self.coordinator = coordinator
        self.client = client
        self.command_id = command_id
        self.command_name = command_name

        # State is read from coordinator.data, not optimistic
        # Initialized as False, will be updated from actual panel state
        self._attr_is_on = False
        # Monotonic time of the last command sent from HA to this switch
        self._last_command: Optional[float] = None
        # Commands for this switch queued or in progress (True = ON, False = OFF)
        self._inflight: list = []
        # Monotonic time the panel accepted the last OFF sent from HA
        self._off_accepted: Optional[float] = None

        # Create unique ID based on command ID
        self._attr_unique_id = f"combivox_switch_{command_id}"
        self._attr_name = command_name
        self._attr_has_entity_name = True
        self._attr_device_info = device_info
        # Primary control (no category) only for the command types chosen in
        # the options; default: configuration entity, as before
        self._attr_entity_category = None if as_control else EntityCategory.CONFIG

        # Icon from the command type configured on the panel (same as web UI)
        self._attr_icon = COMMAND_TYPE_TO_ICON.get(icon_type, COMMAND_DEFAULT_ICON)

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()
        # Register update listener
        if self.coordinator:
            self.coordinator.async_add_listener(self._handle_coordinator_update)

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        # Update switch state from coordinator data
        if self.coordinator.data:
            # While the panel is still executing a command (byte s3 = 05) the
            # state table is not updated yet: keep the current (optimistic)
            # state, as the panel web UI does, to avoid ON -> OFF -> ON flicker.
            if self.coordinator.data.get("command_busy"):
                return
            command_states = self.coordinator.data.get("command_states", {})
            # Get state for this command (False if not in dict = command is off)
            is_on = command_states.get(self.command_id, False)
            if (is_on and self._off_accepted is not None
                    and time.monotonic() - self._off_accepted < OFF_HOLD):
                # Status read before the accepted OFF shows: keep OFF
                return
            if is_on:
                # ON on the panel (e.g. wall button): our last OFF is history
                self._off_accepted = None
            self._attr_is_on = is_on

        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return not self.coordinator._panel_unavailable

    @callback
    def _schedule_confirm_refreshes(self) -> None:
        """Read the panel status a few times right after a command."""
        @callback
        def _refresh(_now) -> None:
            self.hass.async_create_task(self.coordinator._async_refresh_log())

        for delay in CONFIRM_REFRESH_DELAYS:
            async_call_later(self.hass, delay, _refresh)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        if self._inflight and self._inflight[-1] is True:
            _LOGGER.debug("Command switch %d (%s) ON already queued - not sent again",
                          self.command_id, self.command_name)
            return
        _LOGGER.info("Turning on command switch %d (%s)", self.command_id, self.command_name)
        self._last_command = time.monotonic()
        self._off_accepted = None

        success = await self._execute(True)
        if success and self.coordinator.confirmed_command_state:
            # State changes only when the panel status reports the output ON
            _LOGGER.info("Command switch %d (%s) accepted - waiting for panel confirmation",
                         self.command_id, self.command_name)
            self._schedule_confirm_refreshes()
        elif success:
            self._attr_is_on = True
            _LOGGER.info("Command switch %d (%s) turned on successfully", self.command_id, self.command_name)
            self.async_write_ha_state()
        else:
            _LOGGER.error("Failed to turn on command switch %d (%s)", self.command_id, self.command_name)

    async def _execute(self, activate: bool) -> bool:
        """Send the command through the client queue, tracking it while queued."""
        self._inflight.append(activate)
        try:
            if activate:
                return await self.client.execute_command(self.command_id, activate=True)
            return await self.client.execute_command(self.command_id, activate=False,
                                                     on_sent=self._off_sent)
        finally:
            self._inflight.remove(activate)

    @callback
    def _off_sent(self) -> None:
        """Panel accepted the OFF: show it now, before the panel status does."""
        self._off_accepted = time.monotonic()
        self._attr_is_on = False
        self.async_write_ha_state()

    def _panel_reports_off(self) -> bool:
        """True if the panel status says this output is OFF and nothing is pending.

        Not trusted while the panel is executing a command or within
        RECENT_COMMAND_WINDOW seconds of a command sent to this switch (the
        status may not show that command yet).
        """
        data = self.coordinator.data
        if not data or data.get("command_busy"):
            return False
        if (self._last_command is not None
                and time.monotonic() - self._last_command < RECENT_COMMAND_WINDOW):
            return False
        return not data.get("command_states", {}).get(self.command_id, False)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        if self._off_accepted is not None and not self._attr_is_on and not self._inflight:
            # HA turned it off itself (panel accepted) and nothing turned it on
            # since: another OFF would only keep the panel busy
            _LOGGER.debug("Command switch %d (%s) already turned off by HA - not sent",
                          self.command_id, self.command_name)
            self.async_write_ha_state()
            return

        if self._panel_reports_off():
            # No command for an output that is already OFF: the panel would
            # be busy with it and drop the command that follows (e.g. a cover
            # turns the opposite direction off before turning its own on)
            _LOGGER.debug("Command switch %d (%s) already off on the panel - not sent",
                          self.command_id, self.command_name)
            self._attr_is_on = False
            self.async_write_ha_state()
            return

        if self._inflight and self._inflight[-1] is False:
            # Same OFF already waiting in the panel queue (e.g. a cover sends
            # STOP and then OFF of the opposite direction): sending it twice
            # only delays the command after it
            _LOGGER.debug("Command switch %d (%s) OFF already queued - not sent again",
                          self.command_id, self.command_name)
            return

        _LOGGER.info("Turning off command switch %d (%s)", self.command_id, self.command_name)
        self._last_command = time.monotonic()

        success = await self._execute(False)
        if success:
            # Already shown OFF by _off_sent when the panel accepted it
            _LOGGER.info("Command switch %d (%s) turned off (panel done)",
                         self.command_id, self.command_name)
            if self.coordinator.confirmed_command_state:
                self._schedule_confirm_refreshes()
        else:
            _LOGGER.error("Failed to turn off command switch %d (%s)", self.command_id, self.command_name)
