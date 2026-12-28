"""Apple simulator Remote Web Inspector envelope protocol, using only stdlib."""
import asyncio
import contextlib
import json
import re
from types import SimpleNamespace
import uuid
from .inspector_transport import InspectorError


class InitialInspectorEOF(InspectorError):
    pass


class NativeInspector:
    def __init__(self, service, receive, disconnected):
        self.service = service
        self.receive, self.disconnected = receive, disconnected
        self.connection_id = str(uuid.uuid4()).upper()
        self.connected_application, self.application_pages = {}, {}
        self._subscribers = set()
        self._chunks = {}
        self._recv_task = None
        self.on_application_disconnected = None

    async def _send(self, selector, **arguments):
        arguments['WIRConnectionIdentifierKey'] = self.connection_id
        await self.service.send_plist({'__selector': selector, '__argument': arguments})

    async def connect(self):
        await self._send('_rpc_reportIdentifier:')
        try:
            initial = await self.service.recv_plist()
        except asyncio.IncompleteReadError as error:
            raise InitialInspectorEOF('Inspector closed before identifier acknowledgment') from error
        await self._handle(initial)
        self._recv_task = asyncio.create_task(self._loop())

    async def _loop(self):
        try:
            while True:
                await self._handle(await self.service.recv_plist())
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.disconnected(error)

    async def _application(self, identifier, info):
        bundle = info.get('WIRApplicationBundleIdentifierKey', '')
        if bundle == 'process-MobileSafari':
            bundle = 'com.apple.mobilesafari'
        pid = info.get('WIRApplicationProcessIdentifierKey')
        if pid is None:
            match = re.fullmatch(r'PID:(\d+)', identifier)
            pid = int(match[1]) if match else 0
        self.connected_application[identifier] = SimpleNamespace(id_=identifier, bundle=bundle, pid=int(pid))
        if len(self.connected_application) > 256:
            raise InspectorError('Too many Inspector applications')
        await self._forward_get_listing(identifier)

    async def _handle(self, message):
        selector = message.get('__selector')
        args = message.get('__argument', {})
        if selector == '_rpc_reportConnectedApplicationList:':
            for identifier, info in args.get('WIRApplicationDictionaryKey', {}).items():
                await self._application(identifier, info)
        elif selector in ('_rpc_applicationConnected:', '_rpc_applicationUpdated:'):
            await self._application(args['WIRApplicationIdentifierKey'], args)
        elif selector == '_rpc_applicationDisconnected:':
            identifier = args['WIRApplicationIdentifierKey']
            self.connected_application.pop(identifier, None)
            self.application_pages.pop(identifier, None)
            if self.on_application_disconnected:
                self.on_application_disconnected(identifier)
        elif selector == '_rpc_applicationSentListing:':
            identifier = args['WIRApplicationIdentifierKey']
            listing = args.get('WIRListingKey', {})
            if len(listing) > 1024:
                raise InspectorError('Too many Inspector pages')
            self.application_pages[identifier] = {
                str(p['WIRPageIdentifierKey']): SimpleNamespace(
                    id_=p['WIRPageIdentifierKey'], web_url=p.get('WIRURLKey', ''),
                    web_connection_id=p.get('WIRConnectionIdentifierKey', ''),
                    type_=SimpleNamespace(value=p.get('WIRTypeKey', '')))
                for p in listing.values()}
            for queue in self._subscribers:
                queue.put_nowait(identifier)
        elif selector == '_rpc_applicationSentData:':
            destination = args.get('WIRDestinationKey', getattr(self, '_session_id', None))
            data = args.get('WIRMessageDataKey', b'')
            if isinstance(data, str):
                data = data.encode()
            kind = args.get('WIRMessageDataTypeKey')
            if kind in ('WIRMessageDataTypeChunk', 'WIRMessageDataTypeFinalChunk'):
                data = self._chunks.pop(destination, b'') + data
                if len(data) > 32 * 1024**2 or sum(map(len, self._chunks.values())) + len(data) > 32 * 1024**2:
                    raise InspectorError('Inspector chunks exceed the message limit')
                if kind == 'WIRMessageDataTypeChunk':
                    self._chunks[destination] = data
                    return
            self.receive(destination, json.loads(data))

    async def _get_connected_applications(self):
        await self._send('_rpc_getConnectedApplications:')

    async def _forward_get_listing(self, app_id):
        await self._send('_rpc_forwardGetListing:', WIRApplicationIdentifierKey=app_id)

    def subscribe_listings(self):
        queue = asyncio.Queue(maxsize=2048)
        self._subscribers.add(queue)
        return queue

    def unsubscribe_listings(self, queue):
        self._subscribers.discard(queue)

    async def setup_inspector_socket(self, session_id, app_id, page_id, automatically_pause=False):
        self._session_id = session_id
        await self._send('_rpc_forwardSocketSetup:', WIRApplicationIdentifierKey=app_id,
            WIRPageIdentifierKey=page_id, WIRSenderKey=session_id,
            WIRAutomaticallyPause=automatically_pause, WIRMessageDataTypeChunkSupportedKey=1)

    async def send_socket_data(self, session_id, app_id, page_id, message):
        await self._send('_rpc_forwardSocketData:', WIRApplicationIdentifierKey=app_id,
            WIRPageIdentifierKey=page_id, WIRSenderKey=session_id,
            WIRSocketDataKey=json.dumps(message).encode())

    async def teardown_inspector_socket(self, session_id, app_id, page_id):
        await self._send('_rpc_forwardDidClose:', WIRApplicationIdentifierKey=app_id,
            WIRPageIdentifierKey=page_id, WIRSenderKey=session_id)

    async def close(self):
        if self._recv_task is not None:
            self._recv_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._recv_task
            self._recv_task = None
        self._chunks.clear()
