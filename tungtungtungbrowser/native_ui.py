"""Read x86Sim's native process/focus protocol without its web DOM snapshot walker."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import socket
import time

from .x86sim import X86SimError

SAFARI = 'com.apple.mobilesafari'
SPRINGBOARD = 'com.apple.springboard'


class NativeReadUnavailable(X86SimError):
    """A native process did not answer during a transient UI transition."""


class NativeUI:
    def __init__(self, runtime, phone, timeout=3):
        self.runtime, self.phone, self.timeout = runtime, phone, timeout

    def endpoints(self):
        inspector = self.runtime.inspector_socket(self.phone)
        identifier = inspector.name.removeprefix('x86sim-rwi-').removesuffix('.sock')
        paths = sorted(inspector.parent.glob('x86sim-ax-' + identifier + '-*.sock'))
        if len(paths) > 256:
            raise X86SimError('Too many native process sockets for this phone')
        return [path for path in paths if path.with_suffix('.fg').exists()]

    def request(self, path, operation):
        if operation not in ('info', 'focus'):
            raise ValueError('Only native process and focused-field reads are supported')
        with socket.socket(socket.AF_UNIX) as stream:
            stream.settimeout(self.timeout)
            stream.connect(str(path))
            stream.sendall((json.dumps({'op': operation, 'timeout': max(.2, self.timeout - .3)}) + '\n').encode())
            with stream.makefile('rb') as file:
                data = file.readline(1024 * 1024 + 1)
        if not data.endswith(b'\n') or len(data) > 1024 * 1024:
            raise X86SimError('Invalid native UI response length')
        try:
            value = json.loads(data)
        except ValueError as error:
            raise X86SimError('Invalid native UI JSON') from error
        if not isinstance(value, dict):
            raise X86SimError('Native UI process could not answer')
        busy = value.get('error') == 'busy: the main thread did not answer in time'
        if operation == 'info' or busy:
            pid = int(path.stem.rsplit('-', 1)[1])
            if value.get('pid') != pid:
                raise X86SimError('Native process identity does not match its socket')
        if busy:
            raise NativeReadUnavailable('Native UI thread is temporarily busy')
        if value.get('error'):
            raise X86SimError('Native UI process could not answer')
        return value

    def foreground(self):
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                return self._foreground_once()
            except NativeReadUnavailable:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(min(.1, max(0, deadline - time.monotonic())))

    def _foreground_once(self):
        paths = self.endpoints()
        def read(path):
            try:
                return path, self.request(path, 'info')
            except (OSError, X86SimError):
                return path, None
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(read, paths))
        springboard = [(p, v) for p, v in responses if v and v.get('bundle') == SPRINGBOARD]
        if len(springboard) != 1 or springboard[0][1].get('locked') is not False:
            raise X86SimError('Unlocked SpringBoard state could not be verified')
        active = [(p, v) for p, v in responses if v and v.get('state') == 'active'
                  and v.get('bundle') != SPRINGBOARD and any(w.get('key') and w.get('level') == 0 for w in v.get('windows', []))]
        if len(active) > 1:
            raise X86SimError('Native foreground application is ambiguous')
        if not active:
            # A silent app must not be silently treated as the home screen.
            if any(v is None for _, v in responses):
                raise NativeReadUnavailable('A foreground process did not answer')
            active = springboard
        path, value = active[0]
        screen = value.get('screen', [])[:2]
        if len(screen) != 2 or any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in screen):
            raise X86SimError('Native screen geometry is unavailable')
        if value.get('orient') != 1:
            raise X86SimError('Native controller currently requires portrait orientation')
        return path, value, screen

    def snapshot(self):
        # A focus read can lose a UI scheduling window after foreground was
        # verified. Retry the read sequence once, including foreground identity.
        # This method sends no input, and does not retry malformed/ambiguous state.
        for attempt in range(2):
            try:
                return self._snapshot_once()
            except NativeReadUnavailable:
                if attempt:
                    raise
                time.sleep(.1)

    def _snapshot_once(self):
        path, info, screen = self.foreground()
        bundle, pid = info['bundle'], info['pid']
        elements = [{'role': 'application', 'app': bundle, 'pid': pid}]
        if bundle == SAFARI:
            focus = self.request(path, 'focus')
            identified = focus.get('id') == 'URL' and focus.get('label') == 'Address'
            # Fresh Safari can use UnifiedField without accessibility labels.
            # Match the native Safari class and input contract, never a web field.
            unified = (focus.get('class') == 'UnifiedField' and focus.get('text_input') is True
                       and focus.get('placeholder') == 'Search or enter website'
                       and not focus.get('id') and not focus.get('label'))
            if (focus.get('focused') is True and focus.get('kind') == 'textfield'
                    and isinstance(focus.get('value'), str) and (identified or unified)):
                elements.append(dict(focus, app=bundle, pid=pid, role='textfield', label='Address',
                    address_identity='safari_unified_field' if unified else 'accessibility_url'))
        return {'phone': self.phone, 'front': [bundle], 'screen': screen, 'elements': elements,
                'source': 'native_process_and_focus', 'web_content_included': False}
