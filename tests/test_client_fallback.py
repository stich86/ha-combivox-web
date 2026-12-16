"""Label download fallback keeps cached names; no network requests."""
import unittest
from test_zone_client import Client


class LabelFallbackTests(unittest.TestCase):
    def client(self):
        client = Client('192.0.2.1', 'unused-test-code')
        client._commands_config = [
            {"command_id": 161, "command_name": "CAMERETTA 1_U", "command_type": "switch"},
            {"command_id": 162, "command_name": "CAMERETTA 1_D", "command_type": "switch"},
        ]
        client._macros_config = [{"macro_id": 1, "macro_name": "OPEN SEZIONALE"}]
        return client

    def test_commands_keep_cached_names(self):
        commands = self.client()._fallback_commands([161, 162, 170])
        self.assertEqual([c["command_name"] for c in commands],
                         ["CAMERETTA 1_U", "CAMERETTA 1_D", "Command 170"])

    def test_macros_keep_cached_names(self):
        macros = self.client()._fallback_macros([1, 2])
        self.assertEqual([m["macro_name"] for m in macros], ["OPEN SEZIONALE", "Macro 2"])

    def test_no_cache_gives_generic_names(self):
        client = Client('192.0.2.1', 'unused-test-code')
        self.assertEqual(client._fallback_commands([5])[0]["command_name"], "Command 5")
        self.assertEqual(client._fallback_macros([3])[0]["macro_name"], "Macro 3")


if __name__ == '__main__':
    unittest.main()
