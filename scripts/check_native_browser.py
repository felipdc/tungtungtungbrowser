#!/usr/bin/env python3
"""Live, local-only x86Sim qualification; preserve all evidence outside source."""
import argparse
import asyncio
import json
from pathlib import Path
import selectors
import subprocess
import sys
import time

from tungtungtungbrowser import Browser, InspectorSession

ROOT = Path(__file__).resolve().parents[1]


async def exercise(phone, output, url):
    browser = Browser(phone=phone)
    await asyncio.to_thread(browser.launch)
    session = InspectorSession(browser=browser, new_tab_url=url, timeout=45)
    result = dict(phone=phone, requested_url=url, started=time.time(), page_javascript_injected=False)
    try:
        async with session:
            await session.wait_for_selector('#delayed-marker', timeout=20)
            async with session.expect_response('*api-fixture-data.json*', timeout=30) as response:
                result['click'] = await session.click('#load-data', timeout=30)
            received = response.value
            data = await received.json()
            if received.status != 200 or data.get('error') is not None or data.get('item', {}).get('id') != 'fixture-item':
                raise RuntimeError('The native page did not return the expected fixture response')
            result.update(response_status=received.status, response=data, document_url=await session.document_url())
            html = await session.content()
            if 'JSON response received' not in html or '&quot;trusted&quot;:true' not in html and '"trusted":true' not in html:
                raise RuntimeError('The fixture did not record trusted native input and the response')
            (output / 'page.html').write_text(html)
            shot = await session.screenshot(output / 'screenshot.png')
            result['screenshot'] = shot.metadata()
        result['status'] = 'passed'
        return result
    except BaseException as error:
        result.update(status='failed', error_type=type(error).__name__, error=str(error))
        try:
            if not (output / 'screenshot.png').exists():
                await asyncio.to_thread(browser.screenshot, output / 'screenshot.png')
        except Exception as screen_error:
            result['screenshot_error'] = type(screen_error).__name__
        raise
    finally:
        result.update(tab_cleanup=session.tab_cleanup, cleanup_errors=session.cleanup_errors, finished=time.time())
        with (output / 'result.json').open('x') as file:
            json.dump(result, file, indent=2); file.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phone', default='ttt-1')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    with (args.output / 'server-errors.log').open('x') as errors:
        process = subprocess.Popen([sys.executable, str(ROOT / 'scripts/serve_probe.py'),
            '--port', '0', '--output', str(args.output / 'callbacks')], stdout=subprocess.PIPE,
            stderr=errors, text=True)
        try:
            with selectors.DefaultSelector() as ready:
                ready.register(process.stdout, selectors.EVENT_READ)
                if not ready.select(10):
                    raise TimeoutError('Local fixture server did not start')
            config = json.loads(process.stdout.readline())
            result = asyncio.run(exercise(args.phone, args.output, config['phone_url'] + 'api-workflow.html'))
            print(json.dumps(result, indent=2))
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)
            process.stdout.close()


if __name__ == '__main__':
    main()
