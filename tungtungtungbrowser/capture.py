"""Evidence-preserving native browsing and response capture, independent of any site."""
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import fnmatch
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
import uuid

from .guest import web_url
from .inspector import InspectorSession, DocumentChangedError


@contextmanager
def bootstrap_page():
    route = '/ttt-' + uuid.uuid4().hex
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'<!doctype html><title>Browser bootstrap</title><body>Browser bootstrap</body>'
            self.send_response(200 if self.path == route else 404)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}{route}'
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=3)


def write_json(path, value):
    with path.open('x') as file:
        json.dump(value, file, indent=2, ensure_ascii=False)
        file.write('\n')


async def capture(browser, url, destination, *, homepage=None, response_url=None,
                  expected_text=None, timeout=120, settle_seconds=5, homepage_seconds=20,
                  keep_tab=False, expected_url=None, homepage_callback=None, page_callback=None):
    web_url(url)
    if homepage is not None:
        web_url(homepage)
    if type(timeout) not in (int, float) or not 1 <= timeout <= 300:
        raise ValueError('Capture timeout must be between 1 and 300 seconds')
    if not 0 <= settle_seconds <= 60 or not 0 <= homepage_seconds <= 60:
        raise ValueError('Settling intervals must be between 0 and 60 seconds')
    if expected_url is not None and (not isinstance(expected_url, str) or not expected_url):
        raise ValueError('expected_url must be a nonempty URL glob')
    if homepage_callback is not None and (homepage is None or not callable(homepage_callback)):
        raise ValueError('homepage_callback requires a homepage and an async callable')
    if page_callback is not None and not callable(page_callback):
        raise ValueError('page_callback must be callable')
    out = Path(destination).resolve()
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = {'backend': 'x86sim', 'phone': browser.guest.phone, 'requested_url': url,
                'started_at': datetime.now(timezone.utc).isoformat(), 'responses': [],
                'page_javascript_injected': False, 'stage': 'launch', 'status': 'started'}
    session = None
    try:
        await asyncio.to_thread(browser.launch)
        with bootstrap_page() as bootstrap:
            session = InspectorSession(browser=browser, new_tab_url=bootstrap, retain_tab=keep_tab,
                                       timeout=min(60, timeout), attachment_timeout=min(120, timeout))
            async with session:
                manifest['page_id'] = session._page.id_
                if homepage:
                    manifest['stage'] = 'homepage'
                    await session.goto(homepage)
                    manifest['homepage_document_url'] = await session.wait_for_url(homepage + '*', timeout=timeout)
                    await asyncio.sleep(homepage_seconds)
                    if homepage_callback is not None:
                        async with asyncio.timeout(timeout):
                            manifest['homepage_actions'] = await homepage_callback(session)
                    (out / 'homepage.html').write_text(await session.content())
                    await session.screenshot(out / 'homepage.png')
                manifest['stage'] = 'product_navigation'
                session.responses.clear()
                session.retained_metadata_bytes = 0
                manifest['navigation_started'] = time.time()
                await session.goto(url)
                seen = set()
                response_bytes = 0
                deadline = time.monotonic() + timeout
                matched_at = None
                page_callback_used = False
                page_callback_running = False
                while time.monotonic() < deadline:
                    if response_url:
                        for key, response in list(session.responses.items()):
                            if key in seen or not fnmatch.fnmatchcase(response.url, response_url) or not response._finished.is_set():
                                continue
                            seen.add(key)
                            try:
                                raw = await response.body(timeout=min(15, max(.1, deadline - time.monotonic())))
                                try:
                                    json.loads(raw)
                                    extension = 'json'
                                except (ValueError, UnicodeDecodeError):
                                    extension = 'bin'
                                if len(manifest['responses']) >= 16 or response_bytes + len(raw) > 64 * 1024**2:
                                    manifest['response_limit_reached'] = True
                                    continue
                                response_bytes += len(raw)
                                name = f'response-{len(manifest["responses"]) + 1}.{extension}'
                                (out / name).write_bytes(raw)
                                manifest['responses'].append({'file': name, 'url': response.url,
                                    'status': response.status, 'mime_type': response.mime_type,
                                    'sha256': hashlib.sha256(raw).hexdigest(), 'captured_at': time.time()})
                            except Exception as error:
                                manifest.setdefault('response_errors', []).append(type(error).__name__)
                    try:
                        current = await session.document_url()
                        manifest['last_document_url'] = current
                        # Serialize the full DOM only when URL/response expectations
                        # have settled, instead of copying large pages on every poll.
                        changed = current and not current.startswith(bootstrap) and current != homepage
                        url_ok = expected_url is None or fnmatch.fnmatchcase(current, expected_url)
                        response_ok = response_url is None or bool(manifest['responses'])
                        if changed and url_ok and response_ok:
                            if matched_at is None:
                                matched_at = time.monotonic()
                            if time.monotonic() - matched_at >= settle_seconds:
                                if page_callback is not None and not page_callback_used:
                                    page_callback_used = True
                                    page_callback_running = True
                                    async with asyncio.timeout(max(.1, deadline - time.monotonic())):
                                        manifest['page_actions'] = await page_callback(session)
                                    page_callback_running = False
                                    # Actions can navigate. Recheck the document before saving it.
                                    matched_at = None
                                    continue
                                html = await session.content()
                                confirmed_url = await session.document_url()
                                text_ok = expected_text is None or expected_text in html
                                if confirmed_url == current and text_ok:
                                    manifest['document_url'] = current
                                    manifest['expected_url'] = expected_url
                                    manifest['expected_text_in_html'] = text_ok if expected_text is not None else None
                                    (out / 'page.html').write_text(html)
                                    break
                        else:
                            matched_at = None
                    except DocumentChangedError:
                        if page_callback_running:
                            raise
                        pass
                    await asyncio.sleep(1)
                else:
                    raise TimeoutError('Capture expectations were not met before the deadline')
                manifest['stage'] = 'native_screenshot'
                shot = await session.screenshot(out / 'screenshot.png')
                write_json(out / 'screenshot.json', shot.metadata())
                manifest['status'] = 'captured'
                manifest['review_required'] = 'Validate the actual page and response data; capture completion alone is not product success.'
        return manifest
    except BaseException as error:
        manifest.update(status='failed', error_type=type(error).__name__, error=str(error))
        try:
            if not (out / 'screenshot.png').exists():
                await asyncio.to_thread(browser.screenshot, out / 'screenshot.png')
        except Exception as screen_error:
            manifest['screenshot_error'] = type(screen_error).__name__
        raise
    finally:
        if session is not None:
            manifest['tab_cleanup'] = session.tab_cleanup
            manifest['cleanup_errors'] = session.cleanup_errors
            manifest['attachment_failure'] = session.attachment_failure
        manifest['finished_at'] = datetime.now(timezone.utc).isoformat()
        write_json(out / 'manifest.json', manifest)
