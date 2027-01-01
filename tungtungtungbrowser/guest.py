"""Native simulator control through the pinned x86Sim CLI; no firmware daemon."""
import base64
import math
import re
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit
from .x86sim import Runtime, X86SimError, phone_name
from .native_ui import NativeUI

GuestError = X86SimError


class AddressFieldUnavailable(GuestError):
    """Safari is verified, but its native URL field is not focused yet."""


class GuestTransportError(GuestError):
    def __init__(self, phase, cause):
        self.phase = phase
        self.request_may_have_been_sent = phase != 'connect'
        super().__init__(f'Native transport failed during {phase}: {type(cause).__name__}')


def web_url(value):
    if not isinstance(value, str) or len(value) > 16384 or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise ValueError('URL must not contain whitespace or control characters')
    url = urlsplit(value)
    if url.scheme not in {'https', 'http'} or not url.hostname or url.username or url.password:
        raise ValueError('Only absolute HTTP(S) URLs without embedded credentials are supported')
    _ = url.port
    return value


def contact_hold_ms(value):
    if type(value) is not int or not 0 <= value <= 1000:
        raise ValueError('Contact hold must be between 0 and 1000 milliseconds')
    return value


class Guest:
    native_touch_capable = True

    def __init__(self, *, phone='ttt-1', runtime=None, timeout=120):
        self.phone = phone_name(phone)
        self.runtime = runtime or Runtime()
        if type(timeout) not in (int, float) or not 0 < timeout <= 300:
            raise ValueError('timeout must be between 0 and 300 seconds')
        self.timeout = timeout

    def command(self, *args, json_output=False):
        return self.runtime.run(*args, phone=self.phone, timeout=self.timeout, json_output=json_output)

    def snapshot(self):
        result = NativeUI(self.runtime, self.phone).snapshot()
        if result.get('phone') != self.phone or not isinstance(result.get('elements'), list):
            raise GuestError('Native snapshot does not identify the selected phone')
        return result

    @staticmethod
    def foreground_from(snapshot):
        front = snapshot.get('front', [])
        if len(front) != 1:
            return {'verified': False, 'bundle_id': '', 'pid': 0}
        pids = {e['pid'] for e in snapshot['elements'] if e.get('app') == front[0] and type(e.get('pid')) is int}
        return {'bundle_id': front[0], 'verified': len(pids) == 1,
                'pid': next(iter(pids)) if len(pids) == 1 else 0}

    def read_address(self, expected_pid):
        snapshot = self.snapshot()
        foreground = self.foreground_from(snapshot)
        if not foreground['verified'] or foreground['bundle_id'] != 'com.apple.mobilesafari' or foreground['pid'] != expected_pid:
            raise GuestError('Safari foreground changed; address input stopped')
        fields = [e for e in snapshot['elements'] if e.get('role') == 'textfield'
                  and e.get('label') == 'Address' and e.get('app') == 'com.apple.mobilesafari'
                  and e.get('pid') == expected_pid]
        if len(fields) != 1 or not isinstance(fields[0].get('value'), str):
            raise AddressFieldUnavailable('Unique native Safari address field is unavailable')
        field = dict(fields[0])
        field['value'] = field['value'].lstrip('\u200e\u200f')
        field['source'] = 'native_focused_field'
        field['screen'] = snapshot.get('screen')
        field['blank'] = field['value'] == '' and field.get('placeholder') == 'Search or enter website'
        return field

    def focus_address(self, expected_pid):
        self.call('input.key', name='cmd+l')
        deadline = time.monotonic() + min(5, self.timeout)
        while True:
            try:
                field = self.read_address(expected_pid)
                break
            except AddressFieldUnavailable:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.1)
        frame, screen = field.get('frame'), field.get('screen')
        if (not isinstance(frame, list) or len(frame) != 4 or not isinstance(screen, list) or len(screen) != 2
                or any(type(v) not in (float, int) or not math.isfinite(v) for v in frame + screen)):
            raise GuestError('Native address geometry is invalid')
        x, y, width, height = frame
        if min(x, y) < 0 or min(width, height) <= 0 or x + width > screen[0] or y + height > screen[1]:
            raise GuestError('Native address is outside the screen')
        # Cmd-L already focused this verified native UITextField. No DOM walk
        # or redundant touch is needed before typing.
        return field

    def health(self):
        snapshot = self.snapshot()
        return {'backend': 'x86sim', 'phone': self.phone, 'responsive': True,
                'foreground': self.foreground_from(snapshot), 'screen': snapshot.get('screen')}

    def open(self, url):
        return self.call('apps.open_url', url=web_url(url), bundle_id='com.apple.mobilesafari')

    def tap(self, x, y, *, hold_ms=0):
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in (x, y)):
            raise ValueError('Tap coordinates must be finite nonnegative points')
        contact_hold_ms(hold_ms)
        point = f'{x:g},{y:g}'  # A single x,y argument is logical points, not framebuffer pixels.
        if hold_ms:
            self.command('long-press', point, '--ms', str(hold_ms), '--after', 'none')
        else:
            self.command('tap', point, '--after', 'none')
        return {'requested': True, 'x': x, 'y': y, 'page_result_verified': False}

    def call(self, method, **params):
        if method in ('device.snapshot', 'device.info', 'ui.tree'):
            return self.snapshot()
        if method == 'apps.foreground':
            return self.foreground_from(self.snapshot())
        if method == 'apps.launch':
            if params['bundle_id'] != 'com.apple.mobilesafari':
                raise ValueError('This controller launches Safari only')
            self.command('launch', params['bundle_id'])
            deadline = time.monotonic() + min(30, self.timeout)
            while True:
                error = None
                try:
                    result = self.foreground_from(self.snapshot())
                    if result['verified'] and result['bundle_id'] == params['bundle_id']:
                        return {**result, 'frontmost_verified': True}
                except (OSError, GuestError) as cause:
                    # Launch is dispatched once. Only readiness reads may retry.
                    error = cause
                if time.monotonic() >= deadline:
                    raise GuestError('Safari launch was requested but its foreground was not verified') from error
                time.sleep(.25)
        if method == 'apps.open_url':
            if params.get('bundle_id', 'com.apple.mobilesafari') != 'com.apple.mobilesafari':
                raise ValueError('This controller opens URLs in Safari only')
            url = web_url(params['url'])
            self.command('openurl', url)
            return {'requested': True, 'url': url, 'navigation_verified': False}
        if method == 'input.key':
            key = params['name']
            if not isinstance(key, str) or not key or key.startswith('-') or len(key) > 64:
                raise ValueError('Invalid native key name')
            self.command('key', key, '--after', 'none')
            return {'key': key, 'dispatched': True}
        if method == 'input.paste':
            text = params['text']
            if not isinstance(text, str) or not 0 < len(text.encode()) <= 65536 or '\x00' in text:
                raise ValueError('Text must contain 1–65536 UTF-8 bytes without NUL')
            pieces = re.split(r'(\r\n|\r|\n)', text)
            if any(piece.startswith('-') for piece in pieces):
                raise ValueError('Leading-hyphen text is not supported by the pinned native CLI')
            # The upstream type-with-newline helper reads a full web snapshot.
            # Send explicit native Return keys instead; never invoke that path.
            for piece in pieces:
                if piece in ('\r', '\n', '\r\n'):
                    self.command('key', 'return', '--after', 'none')
                elif piece:
                    self.command('type', piece, '--after', 'none')
            return {'requested': True}
        if method == 'input.button' and params.get('name') == 'home':
            self.command('home', '--after', 'none')
            return {'button': 'home', 'dispatched': True}
        if method == 'screen.screenshot':
            with tempfile.TemporaryDirectory(prefix='ttt-screen-') as directory:
                path = Path(directory) / 'frame.png'
                metadata = self.command('screenshot', str(path), '3', '--fresh=1000', json_output=True)
                data = path.read_bytes()
            snapshot = self.snapshot()
            width, height = metadata['width'], metadata['height']
            screen = snapshot.get('screen')
            if not isinstance(screen, list) or len(screen) != 2 or min(screen) <= 0:
                raise GuestError('Native screen geometry is unavailable')
            scale = width / screen[0]
            if abs(height / screen[1] - scale) > .01:
                raise GuestError('Frame and logical screen geometry disagree')
            return {'mime_type': 'image/png', 'data': base64.b64encode(data).decode(),
                    'width': width, 'height': height, 'coordinate_scale': scale,
                    'frame_age_ms': metadata.get('age_ms'), 'frame_seq': metadata.get('seq'), 'frame_fresh': metadata.get('fresh')}
        raise GuestError('Unsupported simulator operation: ' + method)
