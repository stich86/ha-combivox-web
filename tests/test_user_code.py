"""Per-command PIN isolation and alarm routing; no real panel is contacted."""

import asyncio
import ast
from contextlib import asynccontextmanager
from enum import IntFlag
import importlib.util
import sys
import types
import unittest
from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, MagicMock, patch

from test_zone_client import Client, module as client_module
from test_zone_open import COMPONENT, PACKAGE
from importlib import import_module

AuthenticationError = import_module(PACKAGE + '.exceptions').CombivoxAuthenticationError
ClientAuthenticationError = client_module.CombivoxAuthenticationError


class CommandSessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = Client('192.0.2.1', '123456')
        self.client._areas_config = [{'area_id': 1, 'area_name': 'Test'}]
        self.auths = []

        def make_auth(*args):
            auth = MagicMock()
            auth.authenticate = AsyncMock(return_value=True)
            auth.close = AsyncMock()
            self.auths.append((args, auth))
            return auth

        self.patch = patch.object(client_module, 'CombivoxAuth', side_effect=make_auth)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    async def test_short_pin_preserves_leading_zero_and_polling_credentials(self):
        polling_auth = self.client._auth
        async with self.client.command_session('0012') as command:
            self.assertEqual(command.code, '001200')
            self.assertIsNot(command._auth, polling_auth)
            self.assertIsNone(command._config_file_path)
            self.assertEqual(command.get_areas_config(), self.client.get_areas_config())
            self.assertEqual(self.client.code, '123456')
        self.assertIs(self.client._auth, polling_auth)
        self.auths[0][1].close.assert_awaited_once()

    async def test_auth_failure_does_not_yield_or_use_master(self):
        factory = client_module.CombivoxAuth.side_effect
        def rejected(*args):
            auth = factory(*args)
            auth.authenticate.return_value = False
            return auth
        client_module.CombivoxAuth.side_effect = rejected
        with self.assertRaises(ClientAuthenticationError):
            async with self.client.command_session('987654'):
                self.fail('Rejected user must never get a command client')
        self.assertEqual(len(self.auths), 1)
        self.assertEqual(self.auths[0][0][1], '987654')
        self.auths[0][1].close.assert_awaited_once()
        self.assertEqual(self.client.code, '123456')

    async def test_invalid_or_missing_pin_never_authenticates(self):
        for value in (None, '', '12', '123456789', 'abcd', '１２３４', 1234):
            with self.subTest(value=value), self.assertRaises(ClientAuthenticationError):
                async with self.client.command_session(value):
                    self.fail('Invalid PIN was accepted')
        self.assertEqual(self.auths, [])

    async def test_commands_are_serialized_and_pins_do_not_mix(self):
        events = []
        async def run(pin):
            async with self.client.command_session(pin) as command:
                events.append(('start', command.code))
                await asyncio.sleep(0)
                events.append(('end', command.code))
        await asyncio.gather(run('111111'), run('222222'))
        self.assertEqual(events, [('start', '111111'), ('end', '111111'),
                                  ('start', '222222'), ('end', '222222')])
        self.assertEqual(self.client.code, '123456')

    async def test_session_closed_after_command_error_or_cancellation(self):
        for error in (RuntimeError('test'), asyncio.CancelledError()):
            with self.assertRaises(type(error)):
                async with self.client.command_session('1234'):
                    raise error
            self.auths[-1][1].close.assert_awaited_once()

    async def test_missing_status_does_not_fall_back_to_full_user_disarm(self):
        async with self.client.command_session('1234') as command:
            command._auth.is_authenticated.return_value = True
            command.get_status = AsyncMock(return_value=None)
            with self.assertLogs(PACKAGE + '.base', level='ERROR'):
                self.assertFalse(await command.disarm_areas([1]))
            command._auth.get_session.assert_not_called()

    async def test_triggered_disarm_keeps_the_user_authentication(self):
        async with self.client.command_session('4321') as command:
            command._auth.is_authenticated.return_value = True
            command.get_status = AsyncMock(return_value={'state': 'triggered', 'alarm_hex': '8C'})
            command._send_alarm_registration = AsyncMock(return_value=True)
            self.assertTrue(await command.disarm_areas([1]))
            command._send_alarm_registration.assert_awaited_once()
            self.assertEqual(command.code, '432100')

    async def test_html_login_page_is_not_a_successful_user_command(self):
        async with self.client.command_session('4321') as command:
            command._auth.is_authenticated.return_value = True
            response = MagicMock(status=200)
            response.text = AsyncMock(return_value='<html>Login required</html>')
            command._auth.get_session.return_value.post.return_value.__aenter__.return_value = response
            command.get_status = AsyncMock(return_value={'state': 'disarmed', 'armed_areas': []})
            with self.assertLogs(PACKAGE + '.base', level='ERROR'):
                self.assertFalse(await command.arm_areas([1]))
                self.assertFalse(await command.disarm_areas([1]))

    async def test_html_disarm_response_requires_the_exact_area_transition(self):
        cases = [
            ({'state': 'armed_home', 'armed_areas': [2]}, True),
            ({'state': 'armed_home', 'armed_areas': [1, 2]}, False),
            ({'state': 'disarmed', 'armed_areas': []}, False),
            ({'state': 'triggered', 'armed_areas': [2]}, False),
            ({'state': 'disarmed'}, False),
            (None, False),
        ]
        for updated, expected in cases:
            with self.subTest(updated=updated):
                async with self.client.command_session('4321') as command:
                    command._auth.is_authenticated.return_value = True
                    response = MagicMock(status=200)
                    response.text = AsyncMock(return_value='<html>Redirect</html>')
                    session = command._auth.get_session.return_value
                    session.post.return_value.__aenter__.return_value = response
                    before = {'state': 'armed_home', 'armed_areas': [1, 2]}
                    command.get_status = AsyncMock(side_effect=[before, updated, updated, updated])
                    with patch.object(client_module.asyncio, 'sleep', new=AsyncMock()):
                        with self.assertLogs(PACKAGE + '.base'):
                            self.assertEqual(await command.disarm_areas([1]), expected)
                    session.post.assert_called_once()
                    self.assertIn('bIns0=2&', session.post.call_args.kwargs['data'])

    async def test_html_disarm_can_confirm_a_delayed_status_without_resending(self):
        async with self.client.command_session('4321') as command:
            command._auth.is_authenticated.return_value = True
            response = MagicMock(status=200)
            response.text = AsyncMock(return_value='<!DOCTYPE html><html>Redirect</html>')
            session = command._auth.get_session.return_value
            session.post.return_value.__aenter__.return_value = response
            before = {'state': 'armed_home', 'armed_areas': [1]}
            command.get_status = AsyncMock(side_effect=[
                before, before, {'state': 'disarmed', 'armed_areas': []}])
            with patch.object(client_module.asyncio, 'sleep', new=AsyncMock()):
                self.assertTrue(await command.disarm_areas([1]))
            session.post.assert_called_once()


class HAError(Exception):
    pass


class ValidationError(HAError):
    pass


class Features(IntFlag):
    ARM_HOME = 1
    ARM_AWAY = 2
    ARM_NIGHT = 4
    ARM_CUSTOM_BYPASS = 8


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


stubs = {
    'homeassistant': types.ModuleType('homeassistant'),
    'homeassistant.components': types.ModuleType('homeassistant.components'),
    'homeassistant.components.alarm_control_panel': types.SimpleNamespace(
        AlarmControlPanelEntity=type('AlarmEntity', (), {}),
        AlarmControlPanelEntityFeature=Features,
        CodeFormat=types.SimpleNamespace(NUMBER='number'),
    ),
    'homeassistant.config_entries': types.SimpleNamespace(ConfigEntry=object),
    'homeassistant.core': types.SimpleNamespace(HomeAssistant=object),
    'homeassistant.helpers': types.ModuleType('homeassistant.helpers'),
    'homeassistant.helpers.entity_platform': types.SimpleNamespace(AddEntitiesCallback=object),
    'homeassistant.helpers.update_coordinator': types.SimpleNamespace(CoordinatorEntity=CoordinatorEntity),
    'homeassistant.exceptions': types.SimpleNamespace(
        HomeAssistantError=HAError, ServiceValidationError=ValidationError),
    PACKAGE + '.coordinator': types.SimpleNamespace(CombivoxDataUpdateCoordinator=object),
}
with patch.dict(sys.modules, stubs):
    spec = importlib.util.spec_from_file_location(PACKAGE + '.alarm_control_panel', COMPONENT / 'alarm_control_panel.py')
    panel_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(panel_module)


class AlarmRoutingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.master = MagicMock(code='123456')
        self.master.arm_areas = AsyncMock(return_value=True)
        self.master.disarm_areas = AsyncMock(return_value=True)
        self.master.get_status = AsyncMock(return_value=None)
        self.user = MagicMock()
        self.user.arm_areas = AsyncMock(return_value=True)
        self.user.disarm_areas = AsyncMock(return_value=True)
        self.user.execute_macro = AsyncMock(return_value=True)
        self.user.get_status = AsyncMock(return_value=None)
        self.pins = []
        @asynccontextmanager
        async def session(code):
            self.pins.append(code)
            if not code:
                raise AuthenticationError('PIN required')
            yield self.user
        self.master.command_session = session
        self.coordinator = MagicMock()
        self.coordinator.async_refresh = AsyncMock()
        self.panel = panel_module.CombivoxAlarmControlPanel(
            self.master, self.coordinator, {}, [1, 2], [1], [1], [2], [1],
            enable_bypass=True, arm_mode_night='immediate', use_user_code=True,
        )
        self.sleep = patch.object(panel_module.asyncio, 'sleep', new=AsyncMock())
        self.sleep.start()
        self.addCleanup(self.sleep.stop)

    async def test_all_arm_modes_pass_pin_and_preserve_configuration(self):
        for mode, areas, arm_mode in [('away', [1, 2], 'normal'), ('home', [1], 'normal'),
                                      ('night', [1], 'immediate'), ('custom_bypass', [2], 'normal')]:
            await getattr(self.panel, 'async_alarm_arm_' + mode)(code='9876')
            self.user.arm_areas.assert_awaited_with(areas, mode=mode, arm_mode=arm_mode)
        self.assertEqual(self.pins, ['9876'] * 4)
        self.master.arm_areas.assert_not_awaited()

    async def test_selective_disarm_uses_user_client(self):
        await self.panel.async_alarm_disarm(code='9876')
        self.user.disarm_areas.assert_awaited_once_with([1])
        self.master.disarm_areas.assert_not_awaited()

    async def test_disarm_without_explicit_areas_uses_user_client(self):
        self.panel.areas_disarm = []
        self.user.get_areas_config.return_value = [{'area_id': 1}, {'area_id': 2}]
        await self.panel.async_alarm_disarm(code='9876')
        self.user.disarm_areas.assert_awaited_once_with([1, 2])

    async def test_arm_and_disarm_macros_use_user_client(self):
        self.panel.areas_night = []
        self.panel.macro_night = '2'
        self.panel.areas_disarm = []
        self.panel.macro_disarm = '3'
        self.master.get_macros_config.return_value = []
        await self.panel.async_alarm_arm_night(code='9876')
        self.user.execute_macro.assert_awaited_with(2, 'Unknown')
        await self.panel.async_alarm_disarm(code='9876')
        self.user.execute_macro.assert_awaited_with(3, 'Unknown')
        self.master.execute_macro.assert_not_called()

    async def test_missing_user_pin_is_reported_without_master_fallback(self):
        with self.assertRaises(ValidationError):
            await self.panel.async_alarm_disarm()
        self.master.disarm_areas.assert_not_awaited()
        self.master.arm_areas.assert_not_awaited()
        self.user.arm_areas.assert_not_awaited()

    async def test_nonstandard_disarm_scenario_result_is_confirmed_by_state(self):
        self.panel.areas_disarm = []
        self.panel.macro_disarm = '3'
        self.user.execute_macro.return_value = False
        before = {'state': 'armed_home', 'armed_areas': [2]}
        self.master.get_status.side_effect = [before, before,
            {'state': 'disarmed', 'armed_areas': []}]
        await self.panel.async_alarm_disarm(code='9876')
        self.user.execute_macro.assert_awaited_once_with(3, 'Unknown')
        self.coordinator.async_refresh.assert_awaited_once()
        self.master.execute_macro.assert_not_called()
        self.user.get_status.assert_not_awaited()

    async def test_nonstandard_disarm_scenario_result_does_not_hide_failures(self):
        self.panel.areas_disarm = []
        self.panel.macro_disarm = '3'
        self.user.execute_macro.return_value = False
        armed = {'state': 'armed_home', 'armed_areas': [2]}
        disarmed = {'state': 'disarmed', 'armed_areas': []}
        for before, after in [(armed, armed), (armed, None),
                (armed, {'state': 'disarmed'}),
                (armed, {'state': 'triggered', 'armed_areas': []}),
                (disarmed, disarmed), (None, disarmed)]:
            with self.subTest(before=before, after=after):
                self.user.execute_macro.reset_mock()
                self.master.get_status.side_effect = [before] + [after] * 6
                with self.assertLogs(PACKAGE + '.alarm_control_panel', level='ERROR'):
                    with self.assertRaises(HAError):
                        await self.panel.async_alarm_disarm(code='9876')
                self.user.execute_macro.assert_awaited_once_with(3, 'Unknown')
        self.coordinator.async_refresh.assert_not_awaited()

    async def test_disarm_scenario_accepts_disarmed_without_gsm(self):
        self.panel.areas_disarm = []
        self.panel.macro_disarm = '3'
        self.user.execute_macro.return_value = False
        self.master.get_status.side_effect = [
            {'state': 'disarmed', 'armed_areas': [2]},
            {'state': 'disarmed_gsm_excluded', 'armed_areas': []},
        ]
        with self.assertLogs(PACKAGE + '.alarm_control_panel', level='WARNING') as logs:
            await self.panel.async_alarm_disarm(code='9876')
        self.assertTrue(any('before_armed_areas=[2]' in line for line in logs.output))
        self.assertTrue(any('state=disarmed_gsm_excluded, armed_areas=[]' in line for line in logs.output))
        self.assertFalse(any('9876' in line for line in logs.output))
        self.user.execute_macro.assert_awaited_once_with(3, 'Unknown')
        self.coordinator.async_refresh.assert_awaited_once()

    async def test_monitoring_confirmation_runs_after_user_session_closes(self):
        self.panel.areas_disarm = []
        self.panel.macro_disarm = '3'
        self.user.execute_macro.return_value = False
        events = []
        @asynccontextmanager
        async def session(code):
            events.append('user_open')
            try:
                yield self.user
            finally:
                events.append('user_closed')
        self.master.command_session = session
        async def status():
            events.append('monitoring_status')
            if events == ['monitoring_status']:
                return {'state': 'disarmed_gsm_excluded', 'armed_areas': [2]}
            self.assertEqual(events[-2], 'user_closed')
            return {'state': 'disarmed_gsm_excluded', 'armed_areas': []}
        self.master.get_status.side_effect = status
        with self.assertLogs(PACKAGE + '.alarm_control_panel', level='WARNING'):
            await self.panel.async_alarm_disarm(code='9876')
        self.assertEqual(events, ['monitoring_status', 'user_open', 'user_closed', 'monitoring_status'])
        self.user.execute_macro.assert_awaited_once_with(3, 'Unknown')
        self.master.execute_macro.assert_not_called()
        self.master.disarm_areas.assert_not_awaited()

    async def test_monitoring_confirmation_allows_ten_seconds_for_status(self):
        self.panel.areas_disarm = []
        self.panel.macro_disarm = '3'
        self.user.execute_macro.return_value = False
        before = {'state': 'disarmed_gsm_excluded', 'armed_areas': [2]}
        self.master.get_status.side_effect = [before] * 6 + [
            {'state': 'disarmed_gsm_excluded', 'armed_areas': []}]
        with self.assertLogs(PACKAGE + '.alarm_control_panel', level='WARNING'):
            await self.panel.async_alarm_disarm(code='9876')
        self.assertEqual(self.master.get_status.await_count, 7)
        self.user.execute_macro.assert_awaited_once()
        self.master.execute_macro.assert_not_called()

    async def test_failed_arming_scenario_is_not_confirmed_as_disarm(self):
        self.panel.areas_night = []
        self.panel.macro_night = '2'
        self.user.execute_macro.return_value = False
        self.user.get_status.return_value = {'state': 'disarmed', 'armed_areas': []}
        with self.assertLogs(PACKAGE + '.alarm_control_panel', level='ERROR'):
            with self.assertRaises(HAError):
                await self.panel.async_alarm_arm_night(code='9876')
        self.user.get_status.assert_not_awaited()

    async def test_failed_user_command_is_reported(self):
        self.user.disarm_areas.return_value = False
        with self.assertRaises(HAError):
            await self.panel.async_alarm_disarm(code='9876')
        self.coordinator.async_refresh.assert_not_awaited()

    async def test_legacy_mode_preserves_code_free_arming_and_pin_check(self):
        self.panel.update_use_user_code = MagicMock()
        self.panel.use_user_code = False
        await self.panel.async_alarm_arm_home()
        self.master.arm_areas.assert_awaited_once_with([1], mode='home', arm_mode='normal')
        self.assertEqual(self.pins, [])
        await self.panel.async_alarm_disarm(code='wrong')
        self.master.disarm_areas.assert_not_awaited()
        await self.panel.async_alarm_disarm(code='123456')
        self.master.disarm_areas.assert_awaited_once_with([1])

    async def test_user_mode_preserves_code_free_arming(self):
        self.assertFalse(self.panel._attr_code_arm_required)
        await self.panel.async_alarm_arm_night()
        self.master.arm_areas.assert_awaited_once_with([1], mode='night', arm_mode='immediate')
        self.assertEqual(self.pins, [])
        self.user.arm_areas.assert_not_awaited()

    async def test_live_option_update_keeps_arming_code_free(self):
        self.panel.async_write_ha_state = MagicMock()
        self.panel.update_use_user_code(False)
        self.assertFalse(self.panel._attr_code_arm_required)
        self.panel.update_use_user_code(True)
        self.assertFalse(self.panel._attr_code_arm_required)
        self.assertTrue(self.panel.use_user_code)
        self.assertEqual(self.panel.async_write_ha_state.call_count, 2)

    async def test_empty_arming_pin_uses_configured_session(self):
        await self.panel.async_alarm_arm_home(code='')
        self.master.arm_areas.assert_awaited_once_with([1], mode='home', arm_mode='normal')
        self.assertEqual(self.pins, [])

    async def test_rejected_supplied_arming_pin_does_not_use_configured_session(self):
        @asynccontextmanager
        async def rejected(code):
            raise AuthenticationError('Rejected')
            yield  # pragma: no cover
        self.master.command_session = rejected
        with self.assertRaises(ValidationError):
            await self.panel.async_alarm_arm_home(code='9999')
        self.master.arm_areas.assert_not_awaited()
        self.user.arm_areas.assert_not_awaited()

    async def test_arming_pin_requirement_is_updated_live(self):
        self.panel.async_write_ha_state = MagicMock()
        self.panel.update_require_arm_code(True)
        self.assertTrue(self.panel.require_arm_code)
        self.assertTrue(self.panel._attr_code_arm_required)
        self.panel.update_use_user_code(False)
        self.assertTrue(self.panel._attr_code_arm_required)
        self.panel.update_require_arm_code(False)
        self.assertFalse(self.panel._attr_code_arm_required)
        self.assertEqual(self.panel.async_write_ha_state.call_count, 3)

    async def test_required_arming_pin_blocks_direct_calls_without_a_pin(self):
        self.panel.require_arm_code = True
        for mode in ('home', 'night', 'away', 'custom_bypass'):
            for pin in (None, '', 1234):
                with self.subTest(mode=mode, pin=pin), self.assertRaises(ValidationError):
                    await getattr(self.panel, 'async_alarm_arm_' + mode)(code=pin)
        self.master.arm_areas.assert_not_awaited()
        self.user.arm_areas.assert_not_awaited()
        self.assertEqual(self.pins, [])

    async def test_required_arming_pin_is_validated_locally_in_legacy_mode(self):
        self.panel.require_arm_code = True
        self.panel.use_user_code = False
        with self.assertRaises(ValidationError):
            await self.panel.async_alarm_arm_home(code='wrong')
        self.master.arm_areas.assert_not_awaited()
        await self.panel.async_alarm_arm_home(code='123456')
        self.master.arm_areas.assert_awaited_once_with([1], mode='home', arm_mode='normal')
        self.assertEqual(self.pins, [])

    async def test_required_arming_pin_is_forwarded_in_user_mode(self):
        self.panel.require_arm_code = True
        await self.panel.async_alarm_arm_night(code='9876')
        self.assertEqual(self.pins, ['9876'])
        self.user.arm_areas.assert_awaited_once_with([1], mode='night', arm_mode='immediate')
        self.master.arm_areas.assert_not_awaited()


class OptionsTests(unittest.TestCase):
    def test_option_is_extracted_and_detected_without_overwriting_pin(self):
        # Exercise the real options helpers without loading Home Assistant.
        source = ast.parse((COMPONENT / '__init__.py').read_text(encoding='utf-8'))
        functions = [node for node in source.body if isinstance(node, ast.FunctionDef)
                     and node.name in ('_extract_new_config', '_get_current_config', '_detect_changes')]
        namespace = {
            '__package__': PACKAGE, 'Any': Any, 'Dict': Dict, 'Optional': Optional,
            'ConfigEntry': object, '_LOGGER': MagicMock(),
            **vars(import_module(PACKAGE + '.const')),
        }
        exec(compile(ast.Module(body=functions, type_ignores=[]), '<options helpers>', 'exec'), namespace)
        entry = types.SimpleNamespace(options={})
        current = namespace['_get_current_config'](None)
        disabled = namespace['_extract_new_config'](entry)
        self.assertFalse(disabled['use_user_code'])
        self.assertFalse(disabled['require_arm_code'])
        entry.options = {'use_user_code': True, 'require_arm_code': True}
        enabled = namespace['_extract_new_config'](entry)
        self.assertTrue(enabled['use_user_code'])
        self.assertTrue(enabled['require_arm_code'])
        changes = namespace['_detect_changes'](enabled, current, 5)
        self.assertTrue(changes['use_user_code'])
        self.assertTrue(changes['require_arm_code'])
        self.assertNotIn('code', enabled)


if __name__ == '__main__':
    unittest.main()
