"""Command labels are requested in chunks of 4 ids; no network requests."""
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from test_zone_client import Client, module as base_module

NUM_XML = '<response>' + ''.join(
    f'<c{i}>{cid}</c{i}>' for i, cid in enumerate([1, 2, 3, 161, 162, 163, 164, 165, 166])) + '</response>'


def label(name, icon=6):
    return name.encode().hex().upper() + f'~{icon}|'


class FakeResponse:
    def __init__(self, status, text):
        self.status = status
        self._text = text

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class LabelChunkTests(unittest.IsolatedAsyncioTestCase):
    def client(self, fail_chunk_with=None):
        client = Client('192.0.2.1', 'unused-test-code')
        client._commands_config = [{"command_id": 161, "command_name": "CACHED 161", "command_type": "switch"}]
        payloads = []

        def post(url, headers=None, data=None, timeout=None):
            payloads.append(data)
            ids = [int(x) for x in data.split('=', 1)[1].split(';') if x]
            if fail_chunk_with in ids:
                return FakeResponse(500, '')
            return FakeResponse(200, '<response>' + ''.join(label(f'CMD {i}') for i in ids) + '</response>')

        session = MagicMock()
        session.get = MagicMock(side_effect=lambda url, **kw: FakeResponse(200, NUM_XML if 'numComandiProg' in url else ''))
        session.post = MagicMock(side_effect=post)
        client._auth = MagicMock()
        client._auth.is_authenticated.return_value = True
        client._auth.get_session.return_value = session
        client._auth.get_cookie.return_value = 'c=1'
        return client, payloads

    async def test_requests_are_chunked_by_four(self):
        client, payloads = self.client()
        with patch.object(base_module.asyncio, 'sleep', AsyncMock()):
            commands = await client._download_commands_config()
        self.assertEqual(payloads, ['comandi=1;2;3;161;', 'comandi=162;163;164;165;', 'comandi=166;'])
        self.assertEqual([c["command_id"] for c in commands], [1, 2, 3, 161, 162, 163, 164, 165, 166])
        self.assertEqual(commands[3]["command_name"], "CMD 161")
        self.assertEqual(commands[3]["icon_type"], 6)

    async def test_failed_chunk_keeps_cached_names_only_for_that_chunk(self):
        client, _ = self.client(fail_chunk_with=161)
        with patch.object(base_module.asyncio, 'sleep', AsyncMock()):
            commands = await client._download_commands_config()
        names = {c["command_id"]: c["command_name"] for c in commands}
        self.assertEqual(names[161], "CACHED 161")   # failed chunk, cached name
        self.assertEqual(names[1], "Command 1")      # failed chunk, no cache
        self.assertEqual(names[162], "CMD 162")      # other chunks downloaded
        self.assertEqual(len(commands), 9)


if __name__ == '__main__':
    unittest.main()
