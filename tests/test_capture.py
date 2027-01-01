import contextlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from tungtungtungbrowser.capture import capture
from tungtungtungbrowser.inspector import DocumentChangedError


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    async def test_failure_preserves_requested_url_and_screenshot(self):
        browser = Mock(); browser.guest.phone = 'ttt-1'
        browser.launch.side_effect = RuntimeError('native launch failed')
        browser.screenshot.side_effect = lambda path: Path(path).write_bytes(b'native-frame')
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'attempt'
            with self.assertRaisesRegex(RuntimeError, 'native launch failed'):
                await capture(browser, 'https://example.org/product', out)
            manifest = json.loads((out / 'manifest.json').read_text())
            self.assertEqual(manifest['status'], 'failed')
            self.assertEqual(manifest['requested_url'], 'https://example.org/product')
            self.assertEqual((out / 'screenshot.png').read_bytes(), b'native-frame')
            self.assertEqual(out.stat().st_mode & 0o777, 0o700)
            with self.assertRaises(FileExistsError):
                await capture(browser, 'https://example.org/product', out)

    async def test_success_retains_body_and_cleanup_evidence(self):
        class Session:
            _page = SimpleNamespace(id_=9)
            tab_cleanup = {'status': 'open'}
            cleanup_errors = []
            attachment_failure = None
            responses = {}
            async def __aenter__(self): return self
            async def __aexit__(self, *args): self.tab_cleanup = {'status': 'closed'}
            async def goto(self, url):
                done = __import__('asyncio').Event(); done.set()
                self.responses['one'] = SimpleNamespace(url='https://example.org/api/product', status=200,
                    mime_type='application/json', _finished=done, body=AsyncMock(return_value=b'{"name":"Example product"}'))
            async def document_url(self): return 'https://example.org/product'
            async def content(self): return '<h1>Example product</h1>'
            async def screenshot(self, path):
                Path(path).write_bytes(b'native-frame')
                return SimpleNamespace(metadata=lambda: {'source': 'native_simulator_frame'})
        browser = Mock(); browser.guest.phone = 'ttt-1'
        with tempfile.TemporaryDirectory() as directory, patch('tungtungtungbrowser.capture.InspectorSession', return_value=Session()), patch('tungtungtungbrowser.capture.bootstrap_page', return_value=contextlib.nullcontext('http://127.0.0.1/bootstrap')):
            out = Path(directory) / 'attempt'
            callback = AsyncMock(return_value={'dismissed': True})
            result = await capture(browser, 'https://example.org/product', out, response_url='*/api/*',
                                   page_callback=callback,
                                   expected_text='Example product', settle_seconds=0)
            self.assertEqual(result['status'], 'captured')
            callback.assert_awaited_once()
            self.assertEqual(result['page_actions'], {'dismissed': True})
            self.assertEqual(result['tab_cleanup']['status'], 'closed')
            self.assertEqual(json.loads((out / 'response-1.json').read_text())['name'], 'Example product')
            self.assertEqual(result['responses'][0]['status'], 200)
            self.assertIn('review_required', result)

    async def test_unexpected_redirect_never_qualifies_capture(self):
        class Session:
            _page = SimpleNamespace(id_=9)
            tab_cleanup = {'status': 'open'}
            cleanup_errors = []
            attachment_failure = None
            responses = {}
            async def __aenter__(self): return self
            async def __aexit__(self, *args): self.tab_cleanup = {'status': 'closed'}
            async def goto(self, url): pass
            async def document_url(self): return 'https://example.org/login'
            async def content(self): return '<h1>Expected product hidden in markup</h1>'
        browser = Mock(); browser.guest.phone = 'ttt-1'
        browser.screenshot.side_effect = lambda path: Path(path).write_bytes(b'native-frame')
        with tempfile.TemporaryDirectory() as directory, patch('tungtungtungbrowser.capture.InspectorSession', return_value=Session()), patch('tungtungtungbrowser.capture.bootstrap_page', return_value=contextlib.nullcontext('http://127.0.0.1/bootstrap')):
            out = Path(directory) / 'attempt'
            with self.assertRaises(TimeoutError):
                await capture(browser, 'https://example.org/product', out, expected_url='https://example.org/product*', timeout=1, settle_seconds=0)
            manifest=json.loads((out/'manifest.json').read_text())
            self.assertEqual(manifest['status'],'failed')
            self.assertEqual(manifest['tab_cleanup']['status'],'closed')

    async def test_page_callback_redirect_is_revalidated_without_replay(self):
        class Session:
            _page = SimpleNamespace(id_=9)
            tab_cleanup = {'status': 'open'}
            cleanup_errors = []
            attachment_failure = None
            responses = {}
            url = 'https://example.org/product'
            async def __aenter__(self): return self
            async def __aexit__(self, *args): self.tab_cleanup = {'status': 'closed'}
            async def goto(self, url): pass
            async def document_url(self): return self.url
            async def content(self): raise AssertionError('Redirected HTML must not be captured')
        session=Session()
        async def redirect(page): page.url='https://example.org/login'
        callback=AsyncMock(side_effect=redirect)
        browser=Mock();browser.guest.phone='ttt-1'
        browser.screenshot.side_effect=lambda path:Path(path).write_bytes(b'failure-frame')
        with tempfile.TemporaryDirectory() as directory, patch('tungtungtungbrowser.capture.InspectorSession', return_value=session), patch('tungtungtungbrowser.capture.bootstrap_page', return_value=contextlib.nullcontext('http://127.0.0.1/bootstrap')):
            out=Path(directory)/'attempt'
            with self.assertRaises(TimeoutError):
                await capture(browser,'https://example.org/product',out,expected_url='https://example.org/product',page_callback=callback,timeout=1,settle_seconds=0)
            callback.assert_awaited_once()
            self.assertFalse((out/'page.html').exists())

            session.url='https://example.org/product'
            failed_callback=AsyncMock(side_effect=DocumentChangedError('callback document changed'))
            with self.assertRaisesRegex(DocumentChangedError,'callback document changed'):
                await capture(browser,session.url,Path(directory)/'callback-error',page_callback=failed_callback,timeout=1,settle_seconds=0)
            failed_callback.assert_awaited_once()
