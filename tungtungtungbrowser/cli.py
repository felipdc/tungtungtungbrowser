"""Command-line interface; x86Sim is the only/default phone backend."""
import argparse
import asyncio
import json
from .browser import Browser
from .capture import capture
from .guest import Guest
from .x86sim import Runtime


def parser():
    p = argparse.ArgumentParser(description='CPU-only iOS Safari automation with persistent x86Sim phones')
    p.add_argument('--phone', default='ttt-1')
    p.add_argument('--runtime-dir')
    p.add_argument('--state-dir')
    commands = p.add_subparsers(dest='command', required=True)
    runtime = commands.add_parser('runtime').add_subparsers(dest='action', required=True)
    runtime.add_parser('list')
    fetch = runtime.add_parser('fetch'); fetch.add_argument('build', nargs='?', default='24B8117')
    phones = commands.add_parser('phone').add_subparsers(dest='action', required=True)
    create = phones.add_parser('create'); create.add_argument('--count', type=int, default=1)
    create.add_argument('--pool', default='ttt'); create.add_argument('--full-resolution', action='store_true')
    start = phones.add_parser('start'); start.add_argument('--pool', default='ttt')
    phones.add_parser('stop')
    status = phones.add_parser('status'); status.add_argument('--pool', default='ttt')
    for name in ('health', 'device', 'launch', 'home'):
        commands.add_parser(name)
    go = commands.add_parser('goto'); go.add_argument('url')
    screen = commands.add_parser('screenshot'); screen.add_argument('path')
    tap = commands.add_parser('tap'); tap.add_argument('x', type=float); tap.add_argument('y', type=float)
    key = commands.add_parser('key'); key.add_argument('key')
    text = commands.add_parser('type'); text.add_argument('text')
    cap = commands.add_parser('capture'); cap.add_argument('url'); cap.add_argument('--output', required=True)
    cap.add_argument('--expect-url'); cap.add_argument('--homepage'); cap.add_argument('--response-url'); cap.add_argument('--expect-text')
    cap.add_argument('--timeout', type=float, default=120); cap.add_argument('--settle-seconds', type=float, default=5)
    cap.add_argument('--homepage-seconds', type=float, default=20); cap.add_argument('--keep-tab', action='store_true')
    sample = commands.add_parser('measure'); sample.add_argument('--output', required=True)
    sample.add_argument('--seconds', type=float, default=60); sample.add_argument('--interval', type=float, default=1)
    proxy = commands.add_parser('proxy').add_subparsers(dest='action', required=True)
    relay = proxy.add_parser('serve'); relay.add_argument('--config', required=True); relay.add_argument('--port', type=int, required=True)
    relay.add_argument('--metrics')
    set_proxy = proxy.add_parser('set'); set_proxy.add_argument('--port', type=int, required=True)
    set_proxy.add_argument('--strict-egress', action='store_true')
    proxy.add_parser('clear')
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    runtime = Runtime(args.runtime_dir, args.state_dir)
    browser = Browser(guest=Guest(phone=args.phone, runtime=runtime))
    try:
        if args.command == 'runtime':
            result = runtime.run('runtime', args.action, *([args.build] if args.action == 'fetch' else []), timeout=3600)
        elif args.command == 'phone':
            if args.action == 'create':
                result = runtime.create(args.count, pool=args.pool, fast=not args.full_resolution)
            elif args.action == 'start':
                result = runtime.start(args.phone, pool=args.pool)
            elif args.action == 'stop':
                result = runtime.stop(args.phone)
            else:
                result = runtime.status(args.pool)
        elif args.command == 'measure':
            from .resources import measure
            result = measure(runtime, args.phone, args.output, seconds=args.seconds, interval=args.interval)
        elif args.command == 'proxy':
            from .proxy import serve, configure
            if args.action == 'serve':
                return asyncio.run(serve(args.config, args.port, args.metrics))
            with browser.control():
                result = configure(runtime, args.phone, args.port if args.action == 'set' else None,
                                   strict_egress=getattr(args, 'strict_egress', False))
        elif args.command == 'capture':
            result = asyncio.run(capture(browser, args.url, args.output, homepage=args.homepage,
                response_url=args.response_url, expected_text=args.expect_text, expected_url=args.expect_url, timeout=args.timeout,
                settle_seconds=args.settle_seconds, homepage_seconds=args.homepage_seconds, keep_tab=args.keep_tab))
        elif args.command == 'screenshot':
            result = browser.screenshot(args.path).metadata()
        elif args.command == 'goto':
            result = browser.goto(args.url)
        elif args.command == 'tap':
            result = browser.tap(args.x, args.y)
        elif args.command == 'key':
            result = browser.press(args.key)
        elif args.command == 'type':
            result = browser.type_text(args.text)
        else:
            result = getattr(browser, args.command)()
        print(json.dumps(result, indent=2, default=str) if not isinstance(result, str) else result)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        # Private page evidence remains in the requested capture directory.
        print(json.dumps({'error': type(error).__name__, 'message': str(error)}))
        return 1
