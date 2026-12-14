"""Thermostat client calls with a fake HTTP session; no network requests."""
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from test_zone_client import Client, module as base_module
from test_command_labels_chunks import FakeResponse
from test_clima_parsing import NUM_AMB_PROG

NAMES = {0: "CAMERETTA 1", 1: "CAMERETTA 2", 2: "BAGNO NOTTE", 3: "MATRIMONIALE",
         4: "BAGNO MATRIM.", 5: "SALA", 6: "CUCINA", 7: "SOPPALCO"}


class ClimaClientTests(unittest.IsolatedAsyncioTestCase):
    def client(self, exec_bs="0D", fail_labels=False):
        client = Client('192.0.2.1', 'unused-test-code')
        calls = []

        def get(url, headers=None, timeout=None):
            calls.append(("GET", url, None))
            if 'reqProg.cgi' in url:
                return FakeResponse(200, '')
            if 'numAmbProg' in url:
                return FakeResponse(200, NUM_AMB_PROG)
            if 'req=255' in url:
                return FakeResponse(200, '39|1;43|1;43|1;41|1;43|65;47|1;57|1;50|1;')
            if 'id=45&req=3' in url:
                return FakeResponse(200, '41|31|1|4')
            return FakeResponse(404, '')

        def post(url, headers=None, data=None, timeout=None):
            calls.append(("POST", url, data))
            if 'labelAmbienti' in url:
                if fail_labels:
                    return FakeResponse(500, '')
                ids = [int(x) for x in data.split('=', 1)[1].split(';') if x]
                body = ''.join(NAMES[i].encode().hex().upper() + '|' for i in ids)
                return FakeResponse(200, '<response>' + body + '</response>')
            if 'execClima' in url:
                return FakeResponse(200, f'<?xml version="1.0" encoding="utf-8" ?><response><bs>{exec_bs}</bs></response>')
            return FakeResponse(404, '')

        session = MagicMock()
        session.get = MagicMock(side_effect=get)
        session.post = MagicMock(side_effect=post)
        client._auth = MagicMock()
        client._auth.is_authenticated.return_value = True
        client._auth.get_session.return_value = session
        client._auth.get_cookie.return_value = 'c=1'
        return client, calls

    async def test_ambients_download_chunked(self):
        client, calls = self.client()
        with patch.object(base_module.asyncio, 'sleep', AsyncMock()):
            ambients = await client._download_ambients_config()
        self.assertEqual([a["ambient_name"] for a in ambients], [NAMES[i] for i in range(8)])
        self.assertEqual(ambients[7]["ambient_type"], 1)
        label_posts = [c[2] for c in calls if c[0] == "POST"]
        self.assertEqual(label_posts, ['comandi=0;1;2;3;', 'comandi=4;5;6;7;'])

    async def test_ambients_labels_fail_keep_cache_or_default(self):
        client, _ = self.client(fail_labels=True)
        client._ambients_config = [{"ambient_id": 3, "ambient_type": 5, "ambient_name": "MATRIMONIALE"}]
        with patch.object(base_module.asyncio, 'sleep', AsyncMock()):
            ambients = await client._download_ambients_config()
        names = {a["ambient_id"]: a["ambient_name"] for a in ambients}
        self.assertEqual(names[3], "MATRIMONIALE")
        self.assertEqual(names[0], "Ambiente 1")

    async def test_list_and_detail(self):
        client, _ = self.client()
        data = await client.get_clima_list()
        self.assertEqual(data[4], {"temp": 43, "flags": 65})
        self.assertEqual(await client.get_clima_detail(3),
                         {"temp": 41, "setpoint": 31, "flags": 1, "thermostat": 4})

    async def test_setpoint_accepted_with_0d(self):
        client, calls = self.client(exec_bs="0D")
        self.assertTrue(await client.set_clima_setpoint(3, 41))
        self.assertIn(("POST", "http://192.0.2.1:80/execClima.xml", "nCmd=3&idc=49&val=41"), calls)

    async def test_setpoint_rejected_otherwise(self):
        client, _ = self.client(exec_bs="05")
        with self.assertLogs(level='ERROR'):
            self.assertFalse(await client.set_clima_setpoint(3, 41))


if __name__ == '__main__':
    unittest.main()
