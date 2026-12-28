import asyncio
import json
from pathlib import Path
import plistlib
import struct
import tempfile
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock

from tungtungtungbrowser.inspector_transport import PlistStream, InspectorError, InspectorTransport
from tungtungtungbrowser.native_inspector import NativeInspector


class StreamTests(IsolatedAsyncioTestCase):
    async def test_unix_round_trip_and_single_use(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'rwi.sock')
            async def peer(reader, writer):
                stream = PlistStream(reader, writer)
                value = await stream.recv_plist()
                await stream.send_plist({'received': value})
                await stream.close()
            server = await asyncio.start_unix_server(peer, path)
            runtime = Mock()
            runtime.inspector_socket.return_value = path
            transport = InspectorTransport(runtime=runtime, phone='phone-2')
            try:
                stream = await transport.open()
                await stream.send_plist({'__selector': 'test', 'bytes': b'abc'})
                self.assertEqual(await stream.recv_plist(), {'received': {'__selector': 'test', 'bytes': b'abc'}})
                runtime.wake_inspector.assert_called_once_with('phone-2')
                with self.assertRaises(InspectorError):
                    await transport.open()
            finally:
                await transport.close()
                server.close(); await server.wait_closed()

    async def test_oversized_frame_rejected_before_body_read(self):
        reader = asyncio.StreamReader()
        reader.feed_data(struct.pack('>I', 40 * 1024**2))
        with self.assertRaises(InspectorError):
            await PlistStream(reader, Mock()).recv_plist()

    async def test_non_dictionary_frame_rejected(self):
        body = plistlib.dumps(['not an envelope'])
        reader = asyncio.StreamReader(); reader.feed_data(struct.pack('>I', len(body)) + body)
        with self.assertRaises(InspectorError):
            await PlistStream(reader, Mock()).recv_plist()

    async def test_chunks_and_per_phone_application_metadata(self):
        from unittest.mock import AsyncMock
        received = Mock()
        inspector = NativeInspector(AsyncMock(), received, Mock())
        await inspector._handle({'__selector': '_rpc_applicationConnected:', '__argument': {
            'WIRApplicationIdentifierKey': 'PID:123', 'WIRApplicationBundleIdentifierKey': 'process-MobileSafari'}})
        self.assertEqual(inspector.connected_application['PID:123'].bundle, 'com.apple.mobilesafari')
        self.assertEqual(inspector.connected_application['PID:123'].pid, 123)
        data = json.dumps({'method': 'Target.targetCreated', 'params': {}}).encode()
        for kind, body in [('WIRMessageDataTypeChunk', data[:8]), ('WIRMessageDataTypeFinalChunk', data[8:])]:
            await inspector._handle({'__selector': '_rpc_applicationSentData:', '__argument': {
                'WIRDestinationKey': 'session', 'WIRMessageDataTypeKey': kind, 'WIRMessageDataKey': body}})
        received.assert_called_once_with('session', {'method': 'Target.targetCreated', 'params': {}})
