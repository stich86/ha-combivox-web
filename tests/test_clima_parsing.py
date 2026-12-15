"""Thermostat (clima) parsing; run with python3 -m unittest discover -s tests.

Payloads observed on Amica 64 LTE + Amicaweb PLUS (panel fw 6.9, web fw 3.9).
"""
import importlib.util
from pathlib import Path
import sys
import types
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / 'custom_components' / 'combivox_web').is_dir())
COMPONENT = ROOT / 'custom_components' / 'combivox_web'
PACKAGE = '_combivox_clima_tests'
pkg = types.ModuleType(PACKAGE)
pkg.__path__ = [str(COMPONENT)]
sys.modules[PACKAGE] = pkg
mods = {}
for name in ('const', 'xml_parser', 'clima_model'):
    spec = importlib.util.spec_from_file_location(f'{PACKAGE}.{name}', COMPONENT / f'{name}.py')
    mods[name] = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mods[name]
    spec.loader.exec_module(mods[name])
Parser = mods['xml_parser'].CombivoxXMLParser
model = mods['clima_model']

NUM_AMB_PROG = ('<?xml version="1.0" encoding="utf-8" ?>\n<response>'
                '<c0   >0   </c0   ><c1   >5   </c1   ><c2   >1   </c2   ><c3   >5   </c3   >'
                '<c4   >2   </c4   ><c5   >5   </c5   ><c6   >3   </c6   ><c7   >5   </c7   >'
                '<c8   >4   </c8   ><c9   >5   </c9   ><c10  >5   </c10  ><c11  >5   </c11  >'
                '<c12  >6   </c12  ><c13  >5   </c13  ><c14  >7   </c14  ><c15  >1   </c15  ></response>')


class AmbientConfigTests(unittest.TestCase):
    def test_ambient_ids_and_types(self):
        ambients = Parser.parse_ambient_ids(NUM_AMB_PROG)
        self.assertEqual([a["ambient_id"] for a in ambients], list(range(8)))
        self.assertEqual([a["ambient_type"] for a in ambients], [5] * 7 + [1])

    def test_ambient_labels(self):
        xml = ('<?xml version="1.0" encoding="utf-8" ?>\n<response>'
               '4241474E4F204D415452494D2E|53414C41|435543494E41|534F5050414C434F|</response>')
        self.assertEqual(Parser.parse_ambient_labels(xml), ["BAGNO MATRIM.", "SALA", "CUCINA", "SOPPALCO"])

    def test_ambient_labels_empty_entry(self):
        self.assertEqual(Parser.parse_ambient_labels('<response>53414C41||</response>'), ["SALA", None])


class ClimaDataTests(unittest.TestCase):
    def test_list(self):
        data = Parser.parse_clima_list("39|1;43|1;43|1;41|1;43|65;47|1;57|1;50|1;")
        self.assertEqual(len(data), 8)
        self.assertEqual(data[3], {"temp": 41, "flags": 1})
        self.assertEqual(data[4]["flags"], 65)

    def test_list_invalid(self):
        self.assertIsNone(Parser.parse_clima_list("RESEND"))
        self.assertIsNone(Parser.parse_clima_list(""))

    def test_detail(self):
        self.assertEqual(Parser.parse_clima_detail("41|31|1|4"),
                         {"temp": 41, "setpoint": 31, "flags": 1, "thermostat": 4})

    def test_detail_not_available(self):
        self.assertIsNone(Parser.parse_clima_detail("255|31|1|4"))
        self.assertIsNone(Parser.parse_clima_detail("41|31|1|0"))
        self.assertIsNone(Parser.parse_clima_detail("RESEND"))


class ClimaModelTests(unittest.TestCase):
    def test_temperatures(self):
        self.assertEqual(model.decode_temp(41), 20.5)
        self.assertEqual(model.decode_temp(31), 15.5)
        self.assertEqual(model.decode_temp(130), -1.0)
        self.assertIsNone(model.decode_temp(255))
        self.assertIsNone(model.decode_temp(None))

    def test_setpoint_encoding(self):
        # observed: 20.5 -> 41, 21 -> 42, 19 -> 38
        self.assertEqual([model.encode_setpoint(t) for t in (20.5, 21, 19)], [41, 42, 38])
        self.assertEqual(model.encode_setpoint(2), 10)
        self.assertEqual(model.encode_setpoint(40), 68)

    def test_state_flags(self):
        manual = model.decode_state(1)
        self.assertTrue(manual["on"])
        self.assertEqual(manual["program"], "manual")
        self.assertFalse(manual["active"])
        self.assertFalse(manual["summer"])
        self.assertTrue(model.decode_state(65)["active"])
        self.assertEqual(model.decode_state(2)["program"], "auto")
        self.assertFalse(model.decode_state(0)["on"])
        self.assertTrue(model.decode_state(129)["summer"])


class ClimaDeviceTests(unittest.TestCase):
    def test_device_per_ambient_linked_to_panel(self):
        panel = {"identifiers": {("combivox_web", "alarm_192_0_2_1")}, "name": "Combivox Alarm",
                 "manufacturer": "Combivox", "model": "Amica 64 LTE"}
        info = model.clima_device_info(panel, 5, "SALA")
        self.assertEqual(info["identifiers"], {("combivox_web", "alarm_192_0_2_1_clima_5")})
        self.assertEqual(info["name"], "SALA")
        self.assertEqual(info["via_device"], ("combivox_web", "alarm_192_0_2_1"))
        self.assertEqual(info["model"], "Termostato")


class ClimateViewTests(unittest.TestCase):
    def test_manual_winter_idle(self):
        view = model.climate_view({"temp": 41, "flags": 1}, {"temp": 41, "setpoint": 31, "flags": 1, "thermostat": 4})
        self.assertEqual((view["hvac_mode"], view["hvac_action"]), ("heat", "idle"))
        self.assertEqual((view["current_temperature"], view["target_temperature"]), (20.5, 15.5))
        self.assertEqual((view["program"], view["season"], view["thermostat"]), ("manual", "winter", 4))

    def test_heating_request(self):
        self.assertEqual(model.climate_view({"temp": 43, "flags": 65}, None)["hvac_action"], "heating")

    def test_summer(self):
        view = model.climate_view({"temp": 50, "flags": 128 + 64 + 2}, None)
        self.assertEqual((view["hvac_mode"], view["hvac_action"], view["program"]), ("cool", "cooling", "auto"))

    def test_off_and_missing_detail(self):
        view = model.climate_view({"temp": 40, "flags": 0}, None)
        self.assertEqual((view["hvac_mode"], view["hvac_action"]), ("off", "off"))
        self.assertIsNone(view["target_temperature"])
        self.assertIsNone(view["thermostat"])


if __name__ == '__main__':
    unittest.main()
