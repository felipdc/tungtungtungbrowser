import base64
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from tungtungtungbrowser import Browser, Runtime, Screenshot, X86SimError
from tungtungtungbrowser.cli import main
from tungtungtungbrowser.guest import Guest
from test_browser import NativeFixture, controlled_browser


class NativeTests(unittest.TestCase):
    @patch.dict(os.environ)
    def test_default_is_isolated_x86sim(self):
        os.environ.pop('TTT_RENDER_DEVICE', None)
        browser = Browser(phone='ttt-2')
        self.assertEqual(browser.guest.phone, 'ttt-2')
        self.assertIsInstance(browser.guest.runtime, Runtime)
        self.assertEqual(browser.guest.runtime.environment()['MTLVK_DEVICE_ID'], 'cpu')

    def test_input_failure_never_submits_or_retries(self):
        guest = NativeFixture(); guest.drop_text = True
        browser = controlled_browser(guest=guest, input_settle=0)
        with self.assertRaises(X86SimError):
            browser.goto('https://example.org/product', reuse_tab=True, expected_url='https://example.org/')
        self.assertEqual(sum(m == 'input.paste' for m, _ in guest.calls), 1)
        self.assertNotIn(('input.key', {'name': 'return'}), guest.calls)

    def test_wrong_tab_rejected_before_typing(self):
        guest = NativeFixture()
        with self.assertRaises(X86SimError):
            controlled_browser(guest=guest).goto('https://example.org/product', reuse_tab=True, expected_url='https://example.org/other')
        self.assertFalse(any(m == 'input.paste' for m, _ in guest.calls))

    def test_native_tap_uses_points_and_type_avoids_key_emulation(self):
        runtime = Mock()
        guest = Guest(phone='ttt-2', runtime=runtime)
        guest.tap(120, 300)
        self.assertEqual(runtime.run.call_args.args, ('tap', '120,300', '--after', 'none'))
        guest.call('input.paste', text='https://example.org/a?x=1&y=2')
        self.assertEqual(runtime.run.call_args.args, ('type', 'https://example.org/a?x=1&y=2', '--after', 'none'))
        self.assertEqual(runtime.run.call_args.kwargs['phone'], 'ttt-2')

    def test_snapshot_identity_must_match(self):
        with patch('tungtungtungbrowser.guest.NativeUI') as native:
            native.return_value.snapshot.return_value = {'phone': 'other', 'elements': []}
            with self.assertRaises(X86SimError):
                Guest(runtime=Mock()).snapshot()

    def test_screenshot_supports_downscaled_native_png(self):
        from PIL import Image
        from io import BytesIO
        output = BytesIO(); Image.new('RGB', (268, 583)).save(output, format='PNG')
        shot = Screenshot.from_native(dict(data=base64.b64encode(output.getvalue()).decode(),
            width=268, height=583, coordinate_scale=2/3, mime_type='image/png'))
        self.assertEqual(shot.mime_type, 'image/png')
        self.assertEqual(shot.coordinate_scale, 2/3)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'screenshot.png'; shot.save(path)
            with self.assertRaises(FileExistsError):
                shot.save(path)

    def test_cross_process_style_lease_rejects_second_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Runtime(directory=directory, state=directory)
            first, second = Browser(runtime=runtime), Browser(runtime=runtime)
            with first.control():
                with self.assertRaises(X86SimError):
                    with second.control():
                        self.fail('Second browser acquired owned phone')
            with second.control():
                pass

    def test_cli_constructs_phone_and_dispatches_type(self):
        with patch('tungtungtungbrowser.cli.Browser') as browser:
            browser.return_value.type_text.return_value = {'requested': True}
            with patch('builtins.print'):
                self.assertEqual(main(['--phone', 'ttt-2', 'type', 'hello']), 0)
            browser.return_value.type_text.assert_called_once_with('hello')
            self.assertEqual(browser.call_args.kwargs['guest'].phone, 'ttt-2')

    def test_inspector_rejects_same_phone_name_in_other_catalog(self):
        from tungtungtungbrowser import InspectorSession, InspectorTransport
        browser = Browser(runtime=Runtime(state='/tmp/catalog-one'))
        transport = InspectorTransport(runtime=Runtime(state='/tmp/catalog-two'))
        with self.assertRaisesRegex(ValueError, 'different catalogs'):
            InspectorSession(browser=browser, transport=transport)

    def test_swipe_uses_native_duration_position(self):
        runtime = Mock()
        import contextlib
        runtime.lease.return_value = contextlib.nullcontext()
        browser = Browser(guest=Guest(runtime=runtime))
        browser.swipe(20, 300, 20, 100, seconds=.6)
        self.assertEqual(runtime.run.call_args.args, ('swipe', '20,300', '20,100', '600', '--after', 'none'))

    def test_home_uses_native_home_action(self):
        runtime = Mock()
        guest = Guest(runtime=runtime)
        guest.call('input.button', name='home')
        self.assertEqual(runtime.run.call_args.args, ('home', '--after', 'none'))

    def test_multiline_input_uses_explicit_keys_without_web_snapshot(self):
        runtime = Mock()
        Guest(runtime=runtime).call('input.paste', text='one\ntwo')
        self.assertEqual([c.args for c in runtime.run.call_args_list], [
            ('type', 'one', '--after', 'none'), ('key', 'return', '--after', 'none'),
            ('type', 'two', '--after', 'none')])
