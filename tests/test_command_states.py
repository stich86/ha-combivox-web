"""Command state parsing; run with python3 -m unittest discover -s tests.

Uses a namespace package to avoid importing Home Assistant's integration setup.
Fixtures keep only the observed bytes and the layout published by an
Amica 64 LTE + Amicaweb PLUS (panel fw 6.9, web fw 3.9), not private payloads.
"""
import importlib.util
from pathlib import Path
import sys
import types
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / 'custom_components' / 'combivox_web').is_dir())
COMPONENT = ROOT / 'custom_components' / 'combivox_web'
PACKAGE = '_combivox_command_tests'
pkg = types.ModuleType(PACKAGE)
pkg.__path__ = [str(COMPONENT)]
sys.modules[PACKAGE] = pkg
for name in ('const', 'xml_parser'):
    spec = importlib.util.spec_from_file_location(f'{PACKAGE}.{name}', COMPONENT / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
Parser = module.CombivoxXMLParser

# Excerpts of the panel's own JS (Amica 64 LTE + Amicaweb PLUS)
JSCRIPT = """var chkacc = "checked";
var s0 = 0;
s1 = 2;
s2 = 4;
s3 = 52;
s4 = 54;
s5 = 64;
s16 = 442;
s17 = 826;
s18 = 862;
s19 = 1118;
s20 = 1134;
s21 = 1134;
s22 = 1518;
tZn = 722;
"""
JSCRIPT4 = """var lbl4 = new Array("Attendere","Comandi");
var outN = 144
var outRfN = 64
"""
LAYOUT = {"s17": 826, "s18": 862, "out_n": 144, "out_rf_n": 64, "s3": 52}

SI_LEN_STATUS9 = 1524  # status9.xml <si> length on this panel


def si_payload(writes=(), length=SI_LEN_STATUS9):
    chars = list('0' * length)
    chars[96:102] = 'FFFFFF'          # legacy marker position (hex 96)
    chars[96 - 32:96 - 30] = '08'     # disarmed
    chars[846:862] = 'F' * 16         # commands 81-144 absent -> bits set (observed)
    for pos, value in writes:
        chars[pos:pos + len(value)] = value
    return ''.join(chars)


def rf_pos(command_id):
    return 862 + (command_id - 144 - 1) * 2


class CommandLayoutTests(unittest.TestCase):
    def test_layout_from_panel_js(self):
        self.assertEqual(Parser.parse_command_layout(JSCRIPT, JSCRIPT4), LAYOUT)

    def test_layout_missing_values(self):
        self.assertIsNone(Parser.parse_command_layout("s3 = 52;", JSCRIPT4))
        self.assertIsNone(Parser.parse_command_layout(JSCRIPT, "var x = 1"))
        self.assertIsNone(Parser.parse_command_layout(None, None))

    def test_layout_inconsistent(self):
        # bitmap between s17 and s18 too small for outN bits
        js = JSCRIPT.replace("s18 = 862;", "s18 = 830;")
        self.assertIsNone(Parser.parse_command_layout(js, JSCRIPT4))


class CommandStateTests(unittest.TestCase):
    def test_rf_commands_observed(self):
        # Observed: 161 ON -> byte 447 (hex 894), 162 -> 448, 183 -> 469
        si = si_payload([(rf_pos(161), '07'), (rf_pos(183), '07')])
        self.assertEqual(rf_pos(161), 894)
        self.assertEqual(rf_pos(183), 938)
        states = Parser.parse_command_states(si, LAYOUT)
        self.assertTrue(states[161])
        self.assertFalse(states[162])
        self.assertTrue(states[183])
        self.assertFalse(states[188])
        self.assertEqual(max(states), 144 + 64)

    def test_bitmap_command_observed(self):
        # Observed: command 2 ON -> byte 413 (hex 826) = 02
        states = Parser.parse_command_states(si_payload([(826, '02')]), LAYOUT)
        self.assertTrue(states[2])
        self.assertFalse(states[1])
        self.assertFalse(states[3])

    def test_dimmer_level_is_on(self):
        states = Parser.parse_command_states(si_payload([(rf_pos(150), '03')]), LAYOUT)
        self.assertTrue(states[150])

    def test_short_si_does_not_raise(self):
        states = Parser.parse_command_states('0' * 900, LAYOUT)
        self.assertIn(1, states)
        self.assertNotIn(208, states)


class StatusIntegrationTests(unittest.TestCase):
    def wrap(self, si):
        return '<response><si>' + si + '</si></response>'

    def test_status_uses_panel_layout_and_busy_flag(self):
        si = si_payload([(52, '05'), (rf_pos(161), '07')])
        status = Parser.parse_status_xml(self.wrap(si), zone_ids=[1], command_layout=LAYOUT)
        self.assertTrue(status["command_states"][161])
        self.assertTrue(status["command_busy"])

    def test_status_not_busy(self):
        status = Parser.parse_status_xml(self.wrap(si_payload()), zone_ids=[1], command_layout=LAYOUT)
        self.assertFalse(status["command_busy"])

    def test_legacy_offsets_without_layout(self):
        # Without a layout the previous fixed offsets from the end still apply
        legacy_pos = SI_LEN_STATUS9 - 484
        si = si_payload([(legacy_pos, '07')])
        status = Parser.parse_status_xml(self.wrap(si), zone_ids=[1])
        self.assertTrue(status["command_states"][145])
        self.assertFalse(status["command_busy"])


class CommandLabelTests(unittest.TestCase):
    def test_labels_and_invalid_utf8(self):
        xml = ('<response>43414D45524554544120315F55~6|'
               '4241474EFF4F~6|'
               '504F4D5041205249434952434F4C4F~5|</response>')
        commands = Parser.parse_command_labels(xml, [161, 162, 2])
        self.assertEqual([c["command_id"] for c in commands], [161, 162, 2])
        self.assertEqual(commands[0]["command_name"], "CAMERETTA 1_U")
        self.assertEqual(commands[1]["command_name"], "BAGN�O")
        self.assertEqual(commands[2]["command_name"], "POMPA RICIRCOLO")
        self.assertEqual([c["icon_type"] for c in commands], [6, 6, 5])

    def test_label_without_type(self):
        commands = Parser.parse_command_labels('<response>4C554345~|</response>', [7])
        self.assertIsNone(commands[0]["icon_type"])


if __name__ == '__main__':
    unittest.main()
