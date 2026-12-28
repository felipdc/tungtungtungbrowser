"""Bounded native Web Inspector plist stream over a per-simulator Unix socket."""
import asyncio
import contextlib
import plistlib
import struct
from .x86sim import Runtime, phone_name


class InspectorError(RuntimeError):
    """Native inspection failed; actions are never automatically replayed."""


class PlistStream:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.max_frame_size = 32 * 1024**2
        self.lock = asyncio.Lock()

    async def send_plist(self, value):
        data = plistlib.dumps(value, fmt=plistlib.FMT_BINARY)
        if len(data) > self.max_frame_size:
            raise InspectorError('Inspector frame exceeds the size limit')
        async with self.lock:
            self.writer.write(struct.pack('>I', len(data)) + data)
            await self.writer.drain()

    async def recv_plist(self):
        size = struct.unpack('>I', await self.reader.readexactly(4))[0]
        if not 0 < size <= self.max_frame_size:
            raise InspectorError('Invalid Inspector frame length')
        value = plistlib.loads(await self.reader.readexactly(size))
        if not isinstance(value, dict):
            raise InspectorError('Inspector frame must be a dictionary')
        return value

    async def close(self):
        self.writer.close()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self.writer.wait_closed(), 3)


class InspectorTransport:
    def __init__(self, *, runtime=None, phone='ttt-1', timeout=30, max_open_attempts=4):
        self.runtime = runtime or Runtime()
        self.phone = phone_name(phone)
        if type(timeout) not in (int, float) or not 0 < timeout <= 300:
            raise ValueError('timeout must be between 0 and 300 seconds')
        if type(max_open_attempts) is not int or not 1 <= max_open_attempts <= 12:
            raise ValueError('max_open_attempts must be between 1 and 12')
        self.timeout, self.max_open_attempts = timeout, max_open_attempts
        self.service = None
        self.closed = False
        self.failure = None
        self.handoff_attempts = []
        self._open_requested = False

    async def open(self):
        if self._open_requested or self.closed:
            raise InspectorError('Inspector transport is single-use')
        self._open_requested = True
        self._deadline = asyncio.get_running_loop().time() + self.timeout
        return await self._open_stream()

    async def _open_stream(self):
        async with asyncio.timeout_at(self._deadline):
            while len(self.handoff_attempts) < self.max_open_attempts:
                record = {'attempt': len(self.handoff_attempts) + 1}
                self.handoff_attempts.append(record)
                await asyncio.to_thread(self.runtime.wake_inspector, self.phone)
                try:
                    reader, writer = await asyncio.open_unix_connection(self.runtime.inspector_socket(self.phone))
                except (FileNotFoundError, ConnectionRefusedError):
                    record['status'] = 'listener_not_ready'
                    if len(self.handoff_attempts) == self.max_open_attempts:
                        raise InspectorError('Simulator Inspector listener did not become ready')
                    await asyncio.sleep(2)
                else:
                    record['status'] = 'opened'
                    self.service = PlistStream(reader, writer)
                    return self.service
        raise InspectorError('Inspector connection attempt budget exhausted')

    async def _recover_initial_eof(self):
        # Only after identifier registration, before any page or tab command.
        if self.service is None or self.closed:
            raise InspectorError('No initial Inspector stream to recover')
        await self.service.close()
        self.service = None
        if len(self.handoff_attempts) >= self.max_open_attempts:
            return None
        await asyncio.sleep(.5)
        return await self._open_stream()

    async def close(self):
        if self.closed:
            return
        self.closed = True
        if self.service is not None:
            await self.service.close()
            self.service = None
