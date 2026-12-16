"""Commands sent one at a time; OFF not sent for an output already OFF.

Amica 64 LTE: a command sent while the panel is still executing the previous
one is answered bs=05 but dropped. No network requests; Home Assistant stubbed.
"""
import asyncio
import importlib.util
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

from test_zone_client import Client, module as base_module
from test_zone_open import COMPONENT, PACKAGE
import test_availability  # noqa: F401  loads PACKAGE.coordinator with HA stubs
from test_availability import _stub_modules


class _Entity:
    def __init__(self, *args, **kwargs):
        pass


class _SwitchEntity:
    pass


def _switch_stubs():
    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        return m

    stubs = _stub_modules()
    stubs['homeassistant.helpers.update_coordinator'].CoordinatorEntity = _Entity
    stubs['homeassistant.helpers.event'].async_call_later = lambda *a, **k: (lambda: None)
    stubs['homeassistant.components.switch'] = mod('homeassistant.components.switch',
                                                   SwitchEntity=_SwitchEntity)
    stubs['homeassistant.helpers.entity'] = mod('homeassistant.helpers.entity',
                                                EntityCategory=types.SimpleNamespace(CONFIG='config'))
    return stubs


with patch.dict(sys.modules, _switch_stubs()):
    spec = importlib.util.spec_from_file_location(f'{PACKAGE}.switch', COMPONENT / 'switch.py')
    switch_module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = switch_module
    spec.loader.exec_module(switch_module)


def fast(test):
    """Shorten the client's polling constants for the test."""
    return patch.multiple(base_module, COMMAND_DONE_POLL=0.001, COMMAND_DONE_TIMEOUT=0.05,
                          COMMAND_DONE_FALLBACK=0.001)(test)


class ClientSequencingTests(unittest.IsolatedAsyncioTestCase):
    def client(self, statuses):
        client = Client('192.0.2.1', 'unused-test-code')
        client._command_layout = {"s3": 52}
        client.get_status = AsyncMock(side_effect=statuses)
        return client

    @fast
    async def test_next_command_waits_until_panel_done(self):
        events = []
        busy = [{"command_busy": True}, {"command_busy": True}, {"command_busy": False},
                {"command_busy": False}]
        client = self.client(busy)

        async def send(command_id, activate):
            events.append((command_id, activate))
            return True
        client._send_command = send
        await asyncio.gather(client.execute_command(173, False), client.execute_command(174, True))
        self.assertEqual(events, [(173, False), (174, True)])
        # first command waited through two busy answers, the second through none
        self.assertEqual(client.get_status.await_count, 4)

    @fast
    async def test_second_send_starts_after_first_wait(self):
        order = []
        client = self.client([{"command_busy": False}] * 2)

        async def send(command_id, activate):
            order.append(f"send {command_id}")
            return True

        async def status():
            order.append("status")
            return {"command_busy": False}
        client._send_command = send
        client.get_status = status
        await asyncio.gather(client.execute_command(173, False), client.execute_command(174, True))
        self.assertEqual(order, ["send 173", "status", "send 174", "status"])

    @fast
    async def test_on_sent_called_before_wait(self):
        order = []
        client = self.client(None)

        async def status():
            order.append("status")
            return {"command_busy": False}
        client.get_status = status
        client._send_command = AsyncMock(return_value=True)
        await client.execute_command(173, False, on_sent=lambda: order.append("sent"))
        self.assertEqual(order, ["sent", "status"])

    @fast
    async def test_gives_up_when_always_busy(self):
        client = self.client(None)
        client.get_status = AsyncMock(return_value={"command_busy": True})
        client._send_command = AsyncMock(return_value=True)
        with self.assertLogs(PACKAGE + '.base', level='WARNING'):
            self.assertTrue(await client.execute_command(174, True))

    @fast
    async def test_rejected_command_does_not_wait(self):
        client = self.client(None)
        client.get_status = AsyncMock()
        client._send_command = AsyncMock(return_value=False)
        self.assertFalse(await client.execute_command(174, True))
        client.get_status.assert_not_awaited()

    @fast
    async def test_without_layout_fixed_pause(self):
        client = self.client(None)
        client._command_layout = None
        client.get_status = AsyncMock()
        client._send_command = AsyncMock(return_value=True)
        self.assertTrue(await client.execute_command(174, True))
        client.get_status.assert_not_awaited()


class SwitchOffTests(unittest.IsolatedAsyncioTestCase):
    def assert_sent(self, client, values):
        self.assertEqual([c.kwargs["activate"] for c in client.execute_command.await_args_list],
                         values)
        for c in client.execute_command.await_args_list:
            self.assertEqual(c.args, (173,))
    def switch(self, states, busy=False):
        coordinator = types.SimpleNamespace(
            data={"command_states": states, "command_busy": busy},
            confirmed_command_state=True, _panel_unavailable=False)
        client = types.SimpleNamespace(execute_command=AsyncMock(return_value=True))
        sw = switch_module.CombivoxCommandSwitch(coordinator, client, {}, 173, "SCORREVOLE SAL_U")
        sw.async_write_ha_state = lambda: None
        sw._schedule_confirm_refreshes = lambda: None
        return sw, client

    async def test_off_not_sent_when_panel_reports_off(self):
        sw, client = self.switch({174: True})
        await sw.async_turn_off()
        client.execute_command.assert_not_awaited()
        self.assertFalse(sw._attr_is_on)

    async def test_off_sent_when_panel_reports_on(self):
        sw, client = self.switch({173: True})
        await sw.async_turn_off()
        self.assert_sent(client, [False])

    async def test_off_sent_while_panel_busy(self):
        sw, client = self.switch({}, busy=True)
        await sw.async_turn_off()
        self.assert_sent(client, [False])

    async def test_off_sent_right_after_on(self):
        # ON just sent: the status may not show it yet, so OFF (stop) must go
        sw, client = self.switch({})
        await sw.async_turn_on()
        await sw.async_turn_off()
        self.assertEqual([c.kwargs["activate"] for c in client.execute_command.await_args_list],
                         [True, False])

    async def test_off_skipped_again_after_window(self):
        sw, client = self.switch({})
        sw._last_command = switch_module.time.monotonic() - switch_module.RECENT_COMMAND_WINDOW - 1
        await sw.async_turn_off()
        client.execute_command.assert_not_awaited()

    async def test_duplicate_off_while_queued_not_sent(self):
        # cover STOP (OFF) then OPEN (OFF of this direction again): one OFF only
        sw, client = self.switch({173: True})
        gate = asyncio.Event()

        async def slow(command_id, activate, on_sent=None):
            await gate.wait()
            return True
        client.execute_command = AsyncMock(side_effect=slow)
        first = asyncio.create_task(sw.async_turn_off())
        await asyncio.sleep(0)
        await sw.async_turn_off()
        gate.set()
        await first
        self.assert_sent(client, [False])
        self.assertEqual(sw._inflight, [])

    async def test_on_after_queued_off_is_sent(self):
        sw, client = self.switch({173: True})
        gate = asyncio.Event()

        async def slow(command_id, activate, on_sent=None):
            await gate.wait()
            return True
        client.execute_command = AsyncMock(side_effect=slow)
        first = asyncio.create_task(sw.async_turn_off())
        await asyncio.sleep(0)
        second = asyncio.create_task(sw.async_turn_on())
        await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(first, second)
        self.assertEqual([c.kwargs["activate"] for c in client.execute_command.await_args_list],
                         [False, True])

    async def test_off_shown_when_panel_accepts(self):
        sw, client = self.switch({173: True})
        sw._attr_is_on = True
        seen = []

        async def accept(command_id, activate, on_sent=None):
            on_sent()
            seen.append(sw._attr_is_on)  # before the queue wait ends
            return True
        client.execute_command = AsyncMock(side_effect=accept)
        await sw.async_turn_off()
        self.assertEqual(seen, [False])

    async def test_stale_on_ignored_after_accepted_off(self):
        sw, client = self.switch({173: True})
        sw._attr_is_on = True

        async def accept(command_id, activate, on_sent=None):
            on_sent()
            return True
        client.execute_command = AsyncMock(side_effect=accept)
        await sw.async_turn_off()
        sw._handle_coordinator_update()  # panel status still says ON
        self.assertFalse(sw._attr_is_on)
        sw._off_accepted -= switch_module.OFF_HOLD + 1
        sw._handle_coordinator_update()
        self.assertTrue(sw._attr_is_on)

    async def test_second_off_after_accepted_off_not_sent(self):
        sw, client = self.switch({173: True})
        sw._attr_is_on = True

        async def accept(command_id, activate, on_sent=None):
            if on_sent:
                on_sent()
            return True
        client.execute_command = AsyncMock(side_effect=accept)
        await sw.async_turn_off()
        await sw.async_turn_off()  # e.g. cover endpoint stop, then close
        self.assert_sent(client, [False])

    async def test_off_sent_after_panel_reports_on_again(self):
        sw, client = self.switch({173: True})
        sw._attr_is_on = True

        async def accept(command_id, activate, on_sent=None):
            if on_sent:
                on_sent()
            return True
        client.execute_command = AsyncMock(side_effect=accept)
        await sw.async_turn_off()
        sw._off_accepted -= switch_module.OFF_HOLD + 1
        sw._handle_coordinator_update()  # wall button: panel says ON
        self.assertTrue(sw._attr_is_on)
        self.assertIsNone(sw._off_accepted)
        await sw.async_turn_off()
        self.assert_sent(client, [False, False])

    async def test_on_clears_off_hold(self):
        sw, client = self.switch({173: True})
        sw._off_accepted = switch_module.time.monotonic()
        await sw.async_turn_on()
        self.assertIsNone(sw._off_accepted)

    async def test_off_sent_without_panel_data(self):
        sw, client = self.switch({})
        sw.coordinator.data = None
        await sw.async_turn_off()
        self.assert_sent(client, [False])


if __name__ == '__main__':
    unittest.main()
