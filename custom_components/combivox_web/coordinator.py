"""Data update coordinator for Combivox Amica Web."""

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any, Dict

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.helpers.event import async_track_time_interval

from .base import CombivoxWebClient
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_UNAVAILABLE_AFTER,
    SI_LENGTH_CHANGE_CONFIRMATIONS,
)

_LOGGER = logging.getLogger(__name__)


class CombivoxDataUpdateCoordinator(DataUpdateCoordinator):
    """Unified data update coordinator for polling all panel data."""

    def __init__(self, hass: HomeAssistant, client: CombivoxWebClient, scan_interval: int = None,
                 unavailable_after: int = DEFAULT_UNAVAILABLE_AFTER):
        """Initialize coordinator."""
        self.client = client
        self._custom_interval = None
        self._custom_unsub = None
        self._is_polling = False
        self._consecutive_failures = 0  # Track consecutive failures
        self._panel_unavailable = False  # Custom flag - more reliable than last_update_success
        # Entities keep the last good values until the panel has given no valid
        # answer for this many seconds (a single bad answer is not an outage)
        self.unavailable_after = unavailable_after
        # Command switches follow the panel status only (no optimistic state)
        self.confirmed_command_state = False
        self._last_success = time.monotonic()
        # Length of the last good <si>: an answer of a different length is
        # treated as corrupted until it repeats (see _validate_status)
        self._si_length = None
        self._si_length_candidate = None
        self._si_length_candidate_count = 0
        self._refresh_backoff_until = 0.0  # Monotonic time until which panel requests are skipped

        if scan_interval is None:
            scan_interval = DEFAULT_SCAN_INTERVAL

        _LOGGER.debug("Initializing coordinator with scan_interval: %d seconds", scan_interval)

        # DON'T pass update_interval to parent - we'll manage our own timer
        super().__init__(
            hass,
            _LOGGER,
            name="Combivox Data",
            update_interval=None,  # Disable automatic polling
        )

        # Start our custom polling
        self._start_custom_polling(scan_interval)

        _LOGGER.debug("Coordinator initialized with custom polling every %s seconds", scan_interval)

    def _start_custom_polling(self, interval: int) -> None:
        """Start custom polling with specified interval."""
        # Cancel existing timer if any
        if self._custom_unsub:
            self._custom_unsub()
            self._custom_unsub = None

        self._custom_interval = interval

        # Create a new timer that calls _async_refresh (bypasses debouncer) every N seconds
        @callback
        def _refresh_callback(now):
            """Refresh callback."""
            # Use _async_refresh_log instead of async_refresh to bypass debouncer
            self.hass.async_create_task(self._async_refresh_log())

        self._custom_unsub = async_track_time_interval(
            self.hass,
            _refresh_callback,
            timedelta(seconds=interval)
        )

        _LOGGER.debug("Custom polling timer started - interval: %s seconds", interval)

    async def _async_refresh_log(self) -> None:
        """Refresh data with logging (bypasses debouncer)."""
        # If already polling, skip this update (our own debouncer)
        if self._is_polling:
            _LOGGER.debug("Already polling, skipping this refresh")
            return

        _LOGGER.debug("Starting refresh")
        try:
            await self._async_refresh()
        except Exception as err:
            _LOGGER.error("Error refreshing data: %s", err)
            raise

    async def update_scan_interval(self, scan_interval: int) -> None:
        """Update the polling interval and restart the refresh timer."""
        _LOGGER.debug("Changing scan interval from %s to %s seconds", self._custom_interval, scan_interval)

        # Restart custom polling with new interval
        self._start_custom_polling(scan_interval)

        # Do an immediate refresh
        await self.async_refresh()

        _LOGGER.debug("Scan interval updated to %s seconds", scan_interval)

    async def async_shutdown(self) -> None:
        """Shutdown coordinator and cancel timers."""
        if self._custom_unsub:
            self._custom_unsub()
            self._custom_unsub = None
        await super().async_shutdown()

    def _increase_backoff(self) -> None:
        """Back off exponentially when the panel keeps rejecting requests.

        The panel temporarily locks out authentication after too many failed
        logins: hammering it at every poll would keep the lockout alive even
        after the PIN is fixed. Skip requests for progressively longer
        intervals until a poll succeeds again.
        """
        if self._consecutive_failures < 3:
            self._refresh_backoff_until = 0.0
            return

        backoff = min(30 * (2 ** (self._consecutive_failures - 3)), 300)
        self._refresh_backoff_until = time.monotonic() + backoff
        _LOGGER.warning(
            "Panel unreachable after %d consecutive failures - backing off for %d seconds",
            self._consecutive_failures, backoff,
        )

    def _validate_status(self, status: Dict[str, Any]) -> bool:
        """Accept a parsed status only if its <si> length matches the last good one.

        A truncated or padded answer would otherwise be parsed into wrong
        states (e.g. every command OFF). A new length is accepted once it has
        been seen SI_LENGTH_CHANGE_CONFIRMATIONS times in a row.
        """
        length = status.get("si_length")
        if length is None or self._si_length is None or length == self._si_length:
            if length is not None:
                self._si_length = length
            self._si_length_candidate = None
            self._si_length_candidate_count = 0
            return True

        if length == self._si_length_candidate:
            self._si_length_candidate_count += 1
        else:
            self._si_length_candidate = length
            self._si_length_candidate_count = 1

        if self._si_length_candidate_count >= SI_LENGTH_CHANGE_CONFIRMATIONS:
            _LOGGER.warning("Status length changed from %d to %d chars - accepted",
                            self._si_length, length)
            self._si_length = length
            self._si_length_candidate = None
            self._si_length_candidate_count = 0
            return True

        _LOGGER.warning("Status length %d differs from %d - answer discarded",
                        length, self._si_length)
        return False

    def _last_good_data(self) -> Dict[str, Any]:
        return self.data if self.data else {"state": "unknown", "zones": {}, "areas": {}}

    def _handle_failure(self, reason: str) -> Dict[str, Any]:
        """Keep the last good values; go unavailable only after the timeout."""
        self._consecutive_failures += 1
        self._increase_backoff()
        elapsed = time.monotonic() - self._last_success
        if elapsed >= self.unavailable_after:
            if not self._panel_unavailable:
                _LOGGER.error("No valid answer from the panel for %d seconds (%s) - "
                              "marking entities unavailable", int(elapsed), reason)
            self._panel_unavailable = True
            raise UpdateFailed(
                f"No valid answer from the panel for {int(elapsed)} seconds: {reason}")

        if not self.data:
            # Nothing valid read yet: there are no values to keep
            self._panel_unavailable = True
        _LOGGER.warning("%s (failure %d, last valid answer %d s ago) - keeping last values",
                        reason, self._consecutive_failures, int(elapsed))
        return self._last_good_data()

    async def _async_update_data(self) -> Dict[str, Any]:
        """Fetch all data from the device with a single HTTP request."""
        # Prevent concurrent polls (avoid spam when panel is down)
        if self._is_polling:
            _LOGGER.debug("Already polling, skipping this update")
            return self._last_good_data()

        # Respect the backoff window: do not touch the panel at all
        if time.monotonic() < self._refresh_backoff_until:
            _LOGGER.debug(
                "Backoff active for %d more seconds - skipping panel request",
                int(self._refresh_backoff_until - time.monotonic()),
            )
            if (self._panel_unavailable
                    or time.monotonic() - self._last_success >= self.unavailable_after):
                self._panel_unavailable = True
                raise UpdateFailed("Panel unavailable (backoff active)")
            return self._last_good_data()

        self._is_polling = True
        try:
            try:
                status = await self.client.get_status()
            except Exception as e:  # pylint: disable=broad-except
                return self._handle_failure(f"Error reading status: {e}")

            if not status:
                return self._handle_failure("No valid data received from panel")
            if not self._validate_status(status):
                return self._handle_failure("Corrupted status answer")

            # Success - reset failure counter and unavailable flag
            if self._panel_unavailable:
                _LOGGER.info("Connection recovered - entities will become available")
            elif self._consecutive_failures > 0:
                _LOGGER.debug("Connection recovered after %d failures", self._consecutive_failures)

            self._consecutive_failures = 0
            self._panel_unavailable = False
            self._refresh_backoff_until = 0.0
            self._last_success = time.monotonic()

            _LOGGER.debug("Updated data: %d zones, %d areas, state=%s",
                          len(status.get("zones", {})), len(status.get("areas", {})),
                          status.get("state", "unknown"))
            return status

        finally:
            self._is_polling = False
