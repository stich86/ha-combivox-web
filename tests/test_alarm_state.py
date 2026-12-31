"""Alarm byte decoding; run with python3 -m unittest discover -s tests."""
import unittest

from test_zone_open import PACKAGE, payload, parse
import sys

const = sys.modules[PACKAGE + '.const']
parser_module = sys.modules[PACKAGE + '.xml_parser']


def state_for(alarm_hex):
    xml = payload(writes=[(64, alarm_hex)])  # alarm byte: marker_pos - 32
    return parse(xml, variant=None)


class AlarmStateTests(unittest.TestCase):
    def setUp(self):
        parser_module._UNKNOWN_ALARM_HEX_LOGGED.clear()

    def test_known_bytes_are_unchanged(self):
        for raw, expected in const.ALARM_HEX_TO_AP_STATE.items():
            with self.subTest(raw=raw):
                self.assertEqual(state_for(raw)['state'], expected)

    def test_bit_0x10_is_ignored(self):
        # Observed on an Amica 64 + AmicaWeb Plus: 18 at rest and armed,
        # 1A during the exit delay.
        for raw, expected in [('18', 'disarmed_gsm_excluded'), ('1A', 'arming'),
                              ('1C', 'disarmed'), ('9C', 'triggered'),
                              ('98', 'triggered_gsm_excluded')]:
            with self.subTest(raw=raw):
                result = state_for(raw)
                self.assertEqual(result['state'], expected)
                self.assertEqual(result['alarm_hex'], raw)

    def test_state_key(self):
        self.assertEqual(const.alarm_state_key('18'), '08')
        self.assertEqual(const.alarm_state_key('1a'), '0A')
        self.assertEqual(const.alarm_state_key('8C'), '8C')
        self.assertIsNone(const.alarm_state_key(None))
        self.assertEqual(const.alarm_state_key('ZZ'), 'ZZ')

    def test_unknown_byte_reports_unknown_and_warns_once(self):
        logger = parser_module.__name__
        with self.assertLogs(logger, 'WARNING') as logs:
            first = state_for('09')
            second = state_for('09')
        self.assertEqual(first['state'], 'unknown')
        self.assertEqual(second['state'], 'unknown')
        self.assertEqual(len([r for r in logs.records if 'Unknown panel state' in r.getMessage()]), 1)


if __name__ == '__main__':
    unittest.main()
