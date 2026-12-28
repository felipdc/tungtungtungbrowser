import asyncio
import base64
import json
import os
from pathlib import Path
import tempfile
import unittest
from tungtungtungbrowser.proxy import ConnectRelay, load_config


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    def test_credentials_require_private_regular_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            path.write_text(json.dumps({'host': 'proxy.example.org', 'port': 443, 'username': 'user', 'password': 'secret'}))
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                load_config(path)
            path.chmod(0o600)
            self.assertEqual(load_config(path)['port'], 443)
            link = path.with_name('link'); link.symlink_to(path)
            with self.assertRaises(OSError):
                load_config(link)

    async def test_connect_forwards_bytes_with_auth_only_to_proxy(self):
        seen = []
        async def gateway(reader, writer):
            seen.append(await reader.readuntil(b'\r\n\r\n'))
            writer.write(b'HTTP/1.1 200 OK\r\n\r\n'); await writer.drain()
            data = await reader.readexactly(5)
            writer.write(data.upper()); await writer.drain(); writer.close()
        upstream = await asyncio.start_server(gateway, '127.0.0.1', 0)
        relay = ConnectRelay({'scheme': 'http', 'host': '127.0.0.1',
            'port': upstream.sockets[0].getsockname()[1], 'username': 'user', 'password': 'secret'})
        local = await asyncio.start_server(relay.handle, '127.0.0.1', 0)
        try:
            reader, writer = await asyncio.open_connection('127.0.0.1', local.sockets[0].getsockname()[1])
            writer.write(b'CONNECT example.org:443 HTTP/1.1\r\nHost: example.org:443\r\n\r\n'); await writer.drain()
            reply = await reader.readuntil(b'\r\n\r\n')
            self.assertIn(b'200', reply); self.assertNotIn(b'Authorization', reply)
            writer.write(b'hello'); await writer.drain()
            self.assertEqual(await reader.readexactly(5), b'HELLO')
            self.assertIn(b'Proxy-Authorization: Basic ' + base64.b64encode(b'user:secret'), seen[0])
            writer.close(); await writer.wait_closed()
        finally:
            local.close(); upstream.close()
            await local.wait_closed(); await upstream.wait_closed()

    async def test_http_request_is_rejected_without_upstream_connection(self):
        relay = ConnectRelay({'host': 'invalid.example.org', 'port': 1})
        server = await asyncio.start_server(relay.handle, '127.0.0.1', 0)
        try:
            reader, writer = await asyncio.open_connection('127.0.0.1', server.sockets[0].getsockname()[1])
            writer.write(b'GET http://example.org/ HTTP/1.1\r\n\r\n'); await writer.drain()
            self.assertIn(b'502', await reader.read())
            self.assertEqual(relay.metrics['connections'], 0)
            writer.close(); await writer.wait_closed()
        finally:
            server.close(); await server.wait_closed()

    async def test_expired_session_stops_further_gateway_attempts(self):
        requests=[]
        async def gateway(reader,writer):
            requests.append(await reader.readuntil(b'\r\n\r\n'))
            writer.write(b'HTTP/1.1 410 Gone\r\n\r\n');await writer.drain();writer.close()
        upstream=await asyncio.start_server(gateway,'127.0.0.1',0)
        relay=ConnectRelay({'scheme':'http','host':'127.0.0.1','port':upstream.sockets[0].getsockname()[1]})
        local=await asyncio.start_server(relay.handle,'127.0.0.1',0)
        try:
            for _ in range(2):
                reader,writer=await asyncio.open_connection('127.0.0.1',local.sockets[0].getsockname()[1])
                writer.write(b'CONNECT example.org:443 HTTP/1.1\r\n\r\n');await writer.drain()
                self.assertIn(b'502',await reader.read())
                writer.close();await writer.wait_closed()
            self.assertEqual(len(requests),1)
            self.assertEqual(relay.metrics['blocked_upstream_status'],'410')
        finally:
            local.close();upstream.close();await local.wait_closed();await upstream.wait_closed()
