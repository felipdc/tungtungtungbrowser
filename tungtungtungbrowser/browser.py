"""Native Safari navigation, input and composed simulator screenshots."""
import base64
from contextlib import contextmanager
from dataclasses import dataclass, field
import math
from pathlib import Path
import re
import threading
import time
from urllib.parse import quote, urlsplit
from .guest import Guest, GuestError, contact_hold_ms, web_url
from .inspector_transport import InspectorError

SAFARI = 'com.apple.mobilesafari'
_CONFIGURED_TOUCH_HOLD = object()


def _expected_address(url):
    """An existing HTTP(S) document or Safari's explicit blank-page state."""
    return url if url == 'about:blank' else web_url(url)


def _unicode_address_key(value):
    """Match UTF-8 display forms without decoding delimiters or the authority."""
    scheme = re.match(r'https?://', value, re.IGNORECASE)
    address = value[scheme.end():] if scheme else value
    boundary = re.search(r'[/?#]', address)
    if boundary is None:
        return value
    offset = len(value) - len(address) + boundary.start()
    suffix = re.sub(r'[^\x00-\x7f]+', lambda match: quote(match[0], safe=''), value[offset:])
    # Only UTF-8's non-ASCII bytes participate. Keep ASCII escapes, including
    # %2F, %3F, %23 and %25, distinct from literal URL syntax.
    suffix = re.sub(r'%[89a-fA-F][0-9a-fA-F]', lambda match: match[0].upper(), suffix)
    return value[:offset] + suffix


def _native_address_key(url):
    """Comparison key for a full native address, including Safari's root form."""
    if url in ('', 'about:blank'):
        return 'about:blank'
    if isinstance(url, str) and url.lower().startswith(('http://', 'https://')):
        address = url.split('://', 1)[1]
        parsed = urlsplit(url)
        if parsed.path == '/' and not parsed.query and not parsed.fragment:
            address = address[:-1]
        return _unicode_address_key(address)
    return _unicode_address_key(url) if isinstance(url, str) else url


def _matches_active_url(value, url):
    if url == 'about:blank':
        return isinstance(value, str) and value in ('', 'about:blank')
    forms = {url, url.split('://', 1)[1]}
    parsed = urlsplit(url)
    if parsed.path == '/' and not parsed.query and not parsed.fragment:
        forms.update({url[:-1], url.split('://', 1)[1][:-1]})
    return isinstance(value, str) and _unicode_address_key(value) in {
        _unicode_address_key(form) for form in forms}


@dataclass(frozen=True)
class Screenshot:
    data: bytes = field(repr=False)
    width: int
    height: int
    coordinate_scale: float
    mime_type: str = 'image/jpeg'
    frame_age_ms: int | float | None = None
    frame_seq: int | None = None
    frame_fresh: bool | None = None

    @property
    def jpeg(self):
        """Compatibility image bytes; use mime_type to distinguish PNG and JPEG."""
        return self.data

    @classmethod
    def from_native(cls, value):
        try:
            raw = base64.b64decode(value['data'], validate=True)
            width, height, scale = value['width'], value['height'], value.get('coordinate_scale', 1)
            mime = value['mime_type']
            if any(type(v) is not int or v <= 0 for v in (width, height)) or width * height > 32_000_000:
                raise ValueError('Invalid dimensions')
            if type(scale) not in (int, float) or not math.isfinite(scale) or not 0 < scale <= 4:
                raise ValueError('Invalid coordinate scale')
            if mime == 'image/png':
                from .page_capture import decode_page_png
                _, actual_w, actual_h = decode_page_png('data:image/png;base64,' + value['data'], 32 * 1024**2)
                if (actual_w, actual_h) != (width, height):
                    raise ValueError('PNG dimensions disagree')
            elif mime != 'image/jpeg' or not raw.startswith(b'\xff\xd8') or not raw.endswith(b'\xff\xd9'):
                raise ValueError('Invalid image format')
        except (KeyError, TypeError, ValueError, InspectorError) as error:
            raise GuestError('Invalid native screenshot') from error
        return cls(raw, width, height, scale, mime, value.get('frame_age_ms'), value.get('frame_seq'), value.get('frame_fresh'))

    def save(self, path, *, overwrite=False):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('wb' if overwrite else 'xb') as output:
            output.write(self.data)
        return path

    def metadata(self):
        return {'source': 'native_simulator_frame', 'mime_type': self.mime_type, 'bytes': len(self.data),
                'width': self.width, 'height': self.height, 'coordinate_scale': self.coordinate_scale,
                'frame_age_ms': self.frame_age_ms, 'frame_seq': self.frame_seq, 'frame_fresh': self.frame_fresh}


class Browser:
    """One persistent x86Sim phone. Construction neither boots nor navigates it."""
    def __init__(self, *, phone='ttt-1', runtime=None, timeout=120, guest=None,
                 input_settle=.2, touch_hold_ms=0, address_field_reader=None):
        if type(input_settle) not in (int, float) or not math.isfinite(input_settle) or not 0 <= input_settle <= 10:
            raise ValueError('input_settle must be between 0 and 10 seconds')
        self.guest = guest if guest is not None else Guest(phone=phone, runtime=runtime, timeout=timeout)
        self.input_settle = input_settle
        self.touch_hold_ms = contact_hold_ms(touch_hold_ms)
        self.address_field_reader = address_field_reader
        self._lock = threading.RLock()
        self._control_depth = 0
        self._lease = None

    @contextmanager
    def control(self):
        """Hold exclusive cross-process ownership over a complete browser workflow."""
        with self._lock:
            if self._control_depth == 0 and isinstance(self.guest, Guest):
                self._lease = self.guest.runtime.lease(self.guest.phone)
                self._lease.__enter__()
            self._control_depth += 1
        try:
            yield self
        finally:
            with self._lock:
                self._control_depth -= 1
                if self._control_depth == 0 and self._lease is not None:
                    self._lease.__exit__(None, None, None)
                    self._lease = None

    def health(self):
        with self._lock, self.control():
            return self.guest.health()

    def device(self):
        with self._lock, self.control():
            return self.guest.call('device.snapshot')

    def launch(self):
        with self._lock, self.control():
            result = self.guest.call('apps.launch', bundle_id=SAFARI)
            return {**result, 'browser': SAFARI, 'requested': True, 'visual_readiness_verified': False}

    def home(self):
        with self._lock, self.control():
            return self.guest.call('input.button', name='home')

    def _foreground(self, expected_pid=None):
        result = self.guest.call('apps.foreground')
        if (not isinstance(result, dict) or result.get('verified') is not True
                or result.get('bundle_id') != SAFARI or type(result.get('pid')) is not int or result['pid'] <= 1
                or expected_pid is not None and result['pid'] != expected_pid):
            raise GuestError('Expected Safari process is not in the foreground; input not sent')
        return result

    def _address(self, foreground, *, focus=False):
        if self.address_field_reader is not None:
            if focus:
                self.guest.call('input.key', name='cmd+l')
            field = self.address_field_reader(foreground['pid'])
        else:
            operation = self.guest.focus_address if focus else self.guest.read_address
            field = operation(foreground['pid'])
        if not isinstance(field, dict) or field.get('pid') != foreground['pid'] or not isinstance(field.get('value'), str):
            raise GuestError('Native address-field ownership is unavailable')
        return field

    def goto(self, url, *, reuse_tab=False, expected_url=None, expected_pid=None, focus_read_timeout=0):
        web_url(url)
        if type(focus_read_timeout) not in (int, float) or not math.isfinite(focus_read_timeout) or not 0 <= focus_read_timeout <= 30:
            raise ValueError('focus_read_timeout must be between 0 and 30 seconds')
        if expected_pid is not None and (type(expected_pid) is not int or expected_pid <= 1):
            raise ValueError('expected_pid must be a positive Safari process identifier')
        if expected_url is not None:
            _expected_address(expected_url)
        if (expected_url is not None or expected_pid is not None) and not reuse_tab:
            raise ValueError('Expected tab identity requires reuse_tab')
        with self._lock, self.control():
            if not reuse_tab:
                self.guest.open(url)
                return {'url': url, 'requested': True, 'method': 'native_open_url', 'navigation_verified': False}
            foreground = self._foreground(expected_pid)
            field = self._address(foreground, focus=True)
            read_deadline = time.monotonic() + focus_read_timeout
            while (focus_read_timeout and expected_url is not None and not _matches_active_url(field['value'], expected_url)
                   and time.monotonic() < read_deadline):
                time.sleep(.1)
                field = self._address(foreground)
            if expected_url is not None and not (_matches_active_url(field['value'], expected_url)
                    or expected_url == 'about:blank' and field.get('blank') is True and field['value'] in ('', 'Search or enter website')):
                raise GuestError('Active Safari tab does not contain the expected URL; navigation not submitted')
            self.guest.call('input.key', name='cmd+a')
            self.guest.call('input.paste', text=url)
            time.sleep(self.input_settle)
            self._foreground(foreground['pid'])
            if self._address(foreground)['value'] != url:
                raise GuestError('Safari address field does not contain the requested URL; navigation not submitted')
            self.guest.call('input.key', name='return')
            return {'url': url, 'requested': True, 'method': 'native_address_bar', 'navigation_verified': False}

    def new_tab(self, *, expected_pid):
        with self._lock, self.control():
            self._foreground(expected_pid)
            self.guest.call('input.key', name='cmd+t')
            return {'requested': True, 'method': 'native_new_tab', 'tab_created_verified': False}

    def close_tab(self, *, expected_url, expected_pid):
        _expected_address(expected_url)
        with self._lock, self.control():
            foreground = self._foreground(expected_pid)
            field = self._address(foreground, focus=True)
            if not (_matches_active_url(field['value'], expected_url)
                    or expected_url == 'about:blank' and field.get('blank') is True and field['value'] in ('', 'Search or enter website')):
                raise GuestError('Active Safari tab does not contain the expected URL; tab not closed')
            self.guest.call('input.key', name='cmd+w')
            return {'requested': True, 'method': 'native_close_tab', 'tab_closed_verified': False}

    def screenshot(self, path=None, *, overwrite=False):
        with self._lock, self.control():
            shot = Screenshot.from_native(self.guest.call('screen.screenshot'))
            if path is not None:
                shot.save(path, overwrite=overwrite)
            return shot

    def tap(self, x, y, *, hold_ms=None):
        with self._lock, self.control():
            return self.guest.tap(x, y, hold_ms=self.touch_hold_ms if hold_ms is None else hold_ms)

    def type_text(self, text):
        with self._lock, self.control():
            return self.guest.call('input.paste', text=text)

    def press(self, name):
        with self._lock, self.control():
            return self.guest.call('input.key', name=name)

    def swipe(self, x1, y1, x2, y2, *, seconds=.5):
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in (x1, y1, x2, y2)) or not .1 <= seconds <= 10:
            raise ValueError('Swipe requires nonnegative points and 0.1–10 seconds')
        with self._lock, self.control():
            self.guest.command('swipe', f'{x1:g},{y1:g}', f'{x2:g},{y2:g}', str(round(seconds * 1000)), '--after', 'none')
            return {'requested': True, 'page_result_verified': False}
