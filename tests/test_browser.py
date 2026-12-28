import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call

from tungtungtungbrowser import Browser, GuestError, Screenshot
from tungtungtungbrowser.guest import Guest


class NativeFixture:
    def __init__(self, foreground='com.apple.mobilesafari', verified=True, locked=False):
        self.foreground = foreground
        self.verified = verified
        self.locked = locked
        self.calls = []
        self.fail = None
        self.address_visible = True
        self.address_value = "https://example.org/"
        self.drop_text = False
        self.editing = True
        self.focus_on_tap = True
        self.address_frame = {'x': 46, 'y': 770, 'width': 213, 'height': 48}
        self.screen = {'width': 393, 'height': 852, 'scale': 3, 'orientation': 0,
                       'locked': False, 'screen_off': False}

    def call(self, method, **params):
        self.calls.append((method, params))
        if method == self.fail:
            raise GuestError('Native operation failed')
        if method == 'screen.unlock':
            return {'locked': self.locked}
        if method == 'device.screen':
            return self.screen
        if method == 'apps.foreground':
            return {'bundle_id': self.foreground, 'verified': self.verified, 'pid': 301}
        if method == 'input.touch_sequence':
            if self.focus_on_tap:
                self.editing = True
            return {'events': 2, 'normalized': False, 'finger_down': False, 'duration_ms': 50}
        if method == 'input.paste' and not self.drop_text:
            self.address_value = params['text']
        if method == 'input.key':
            return {'key': params['name'], 'dispatched': True}
        if method == 'ui.tree':
            raise AssertionError('Implicit daemon UI-tree query is forbidden')
        return {'accepted': True}

    def focused_field(self, pid):
        self.calls.append(('native.focus', {'pid': pid}))
        if self.fail == 'native.focus':
            raise GuestError('Native focus query failed')
        if not self.address_visible:
            return None
        return {'source': 'ax_first_responder', 'pid': pid, 'identifier': 'URL',
                'value': self.address_value, 'traits': 146031247360 if self.editing else 146029150208,
                'frame': self.address_frame}

    def tap(self, x, y, **options):
        return self.call('input.touch_sequence', x=x, y=y)

    def open(self, url):
        return self.call('apps.open_url', url=url, bundle_id='com.apple.mobilesafari')


def controlled_browser(*, guest, **options):
    if isinstance(guest, NativeFixture):
        options.setdefault('address_field_reader', guest.focused_field)
    return Browser(guest=guest, **options)
