"""Last good values kept on bad answers; unavailable only after the timeout.

Home Assistant is stubbed: only the names the coordinators import exist.
"""
import importlib.util
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

from test_zone_client import module as base_module  # loads PACKAGE.base
from test_zone_open import COMPONENT, PACKAGE
from test_command_states import LAYOUT, si_payload, rf_pos, Parser


class _UpdateFailed(Exception):
    pass


class _DataUpdateCoordinator:
    def __init__(self, hass, logger, name=None, update_interval=None):
        self.hass = hass
        self.update_interval = update_interval
        self.data = None


class _Any:
    def __init__(self, *args, **kwargs):
        pass


class _AnyEntity:
    def __init__(self, *args, **kwargs):
        pass


def _stub_modules():
    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        return m

    enum_ns = types.SimpleNamespace(TARGET_TEMPERATURE=1)
    return {
        'homeassistant': mod('homeassistant'),
        'homeassistant.core': mod('homeassistant.core', HomeAssistant=object,
                                  callback=lambda f: f),
        'homeassistant.helpers': mod('homeassistant.helpers',
                                     device_registry=mod('homeassistant.helpers.device_registry')),
        'homeassistant.helpers.update_coordinator': mod(
            'homeassistant.helpers.update_coordinator',
            DataUpdateCoordinator=_DataUpdateCoordinator, UpdateFailed=_UpdateFailed,
            CoordinatorEntity=_Any),
        'homeassistant.helpers.event': mod(
            'homeassistant.helpers.event',
            async_track_time_interval=lambda *a, **k: (lambda: None)),
        'homeassistant.helpers.device_registry': mod('homeassistant.helpers.device_registry'),
        'homeassistant.helpers.entity_platform': mod(
            'homeassistant.helpers.entity_platform', AddEntitiesCallback=object),
        'homeassistant.components': mod('homeassistant.components'),
        'homeassistant.components.climate': mod(
            'homeassistant.components.climate', ClimateEntity=_AnyEntity,
            ClimateEntityFeature=enum_ns, HVACAction=str, HVACMode=str),
        'homeassistant.config_entries': mod('homeassistant.config_entries', ConfigEntry=object),
        'homeassistant.const': mod('homeassistant.const', ATTR_TEMPERATURE='temperature',
                                   UnitOfTemperature=types.SimpleNamespace(CELSIUS='°C')),
        'homeassistant.exceptions': mod('homeassistant.exceptions',
                                        HomeAssistantError=Exception),
    }


def _load(name):
    spec = importlib.util.spec_from_file_location(f'{PACKAGE}.{name}', COMPONENT / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


with patch.dict(sys.modules, _stub_modules()):
    for _name in ('const', 'clima_model'):
        if f'{PACKAGE}.{_name}' not in sys.modules:
            _load(_name)
    coordinator_module = _load('coordinator')
    climate_module = _load('climate')


def wrap(si):
    return '<response><si>' + si + '</si></response>'


class StatusValidationTests(unittest.TestCase):
    def test_truncated_si_discarded(self):
        si = si_payload([(rf_pos(161), '07')])
        self.assertEqual(Parser.parse_status_xml(wrap(si[:900]), zone_ids=[1],
                                                 command_layout=LAYOUT), {})

    def test_non_hex_si_discarded(self):
        si = si_payload()
        si = si[:500] + 'ZZ' + si[502:]
        self.assertEqual(Parser.parse_status_xml(wrap(si), zone_ids=[1],
                                                 command_layout=LAYOUT), {})

    def test_good_si_has_length(self):
        status = Parser.parse_status_xml(wrap(si_payload()), zone_ids=[1], command_layout=LAYOUT)
        self.assertEqual(status["si_length"], len(si_payload()))


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class CoordinatorTests(unittest.IsolatedAsyncioTestCase):
    def make(self, answers, unavailable_after=60):
        self.clock = FakeClock()
        self.time_patch = patch.object(coordinator_module, 'time', types.SimpleNamespace(monotonic=self.clock))
        self.time_patch.start()
        self.addCleanup(self.time_patch.stop)
        client = types.SimpleNamespace(get_status=AsyncMock(side_effect=answers))
        coord = coordinator_module.CombivoxDataUpdateCoordinator(
            object(), client, scan_interval=5, unavailable_after=unavailable_after)
        return coord

    async def poll(self, coord):
        coord.data = await coord._async_update_data()
        return coord.data

    async def test_failures_keep_last_values_until_timeout(self):
        good = {"state": "disarmed", "si_length": 1524, "command_states": {161: True}}
        coord = self.make([good, None, RuntimeError("bad status line"), {}, None])
        self.assertEqual(await self.poll(coord), good)
        for _ in range(3):
            self.clock.now += 5
            self.assertEqual(await self.poll(coord), good)
            self.assertFalse(coord._panel_unavailable)
        self.clock.now += 60
        with self.assertRaises(_UpdateFailed):
            await coord._async_update_data()
        self.assertTrue(coord._panel_unavailable)

    async def test_recovery_after_unavailable(self):
        good = {"state": "disarmed", "si_length": 1524}
        coord = self.make([good, None, good])
        await self.poll(coord)
        self.clock.now += 61
        with self.assertRaises(_UpdateFailed):
            await coord._async_update_data()
        coord._refresh_backoff_until = 0.0
        self.assertEqual(await self.poll(coord), good)
        self.assertFalse(coord._panel_unavailable)

    async def test_length_change_discarded_then_accepted(self):
        good = {"state": "disarmed", "si_length": 1524, "n": 0}
        short = {"state": "disarmed", "si_length": 1500, "n": 1}
        coord = self.make([good, short, short, short])
        await self.poll(coord)
        self.assertEqual(await self.poll(coord), good)   # 1st different length: discarded
        self.assertEqual(await self.poll(coord), good)   # 2nd: discarded
        self.assertEqual(await self.poll(coord), short)  # 3rd in a row: accepted

    async def test_no_data_yet_is_unavailable(self):
        coord = self.make([None])
        await self.poll(coord)
        self.assertTrue(coord._panel_unavailable)


class ClimaCoordinatorTests(unittest.IsolatedAsyncioTestCase):
    def make(self, lists):
        self.clock = FakeClock()
        p = patch.object(climate_module, 'time', types.SimpleNamespace(monotonic=self.clock))
        p.start()
        self.addCleanup(p.stop)
        client = types.SimpleNamespace(
            get_clima_list=AsyncMock(side_effect=lists),
            get_clima_detail=AsyncMock(return_value={"temp": 40, "setpoint": 40,
                                                     "flags": 1, "thermostat": 1}))
        return climate_module.CombivoxClimaCoordinator(object(), client, [0, 1], 30, 60)

    async def test_partial_and_failed_answers_keep_values(self):
        full = {0: {"temp": 40, "flags": 1}, 1: {"temp": 42, "flags": 1}}
        coord = self.make([full, {0: {"temp": 41, "flags": 1}}, None, RuntimeError("x")])
        data = await coord._async_update_data()
        self.assertEqual(data["list"], full)
        self.clock.now += 30
        data = await coord._async_update_data()
        self.assertEqual(data["list"][0]["temp"], 41)
        self.assertEqual(data["list"][1]["temp"], 42)   # missing ambient kept
        self.clock.now += 30
        self.assertEqual((await coord._async_update_data())["list"][1]["temp"], 42)
        self.clock.now += 60                             # 90 s > max(60, 2*30+5)
        with self.assertRaises(_UpdateFailed):
            await coord._async_update_data()

    async def test_first_failure_raises(self):
        coord = self.make([None])
        with self.assertRaises(_UpdateFailed):
            await coord._async_update_data()


if __name__ == '__main__':
    unittest.main()
