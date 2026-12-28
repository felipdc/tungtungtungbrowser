"""Per-phone native system proxy and a loopback HTTPS CONNECT relay."""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import ssl
import stat
import subprocess

from .x86sim import X86SimError, phone_name


def port_number(value):
    if type(value) is not int or not 1024 <= value <= 65535:
        raise ValueError('Proxy port must be between 1024 and 65535')
    return value


def load_config(path):
    """Read credentials only from an owner-only regular file, never command arguments."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('Proxy config must be an owner-only regular file (chmod 600)')
        if info.st_size > 16384:
            raise ValueError('Proxy config is too large')
        config = json.load(file)
    host = config.get('host', '')
    if not isinstance(host, str) or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', host):
        raise ValueError('Invalid upstream proxy hostname')
    if config.get('scheme', 'https') not in ('https', 'http'):
        raise ValueError('Proxy scheme must be https or http')
    if type(config.get('port')) is not int or not 1 <= config['port'] <= 65535:
        raise ValueError('Invalid upstream proxy port')
    for field in ('username', 'password'):
        value = config.get(field, '')
        if not isinstance(value, str) or any(ord(c) < 32 for c in value):
            raise ValueError('Invalid upstream proxy credentials')
    if ':' in config.get('username', ''):
        raise ValueError('Proxy username cannot contain a colon')
    return config


class ConnectRelay:
    """Forward encrypted website traffic without decrypting or modifying it."""
    def __init__(self, config, *, maximum_connections=128):
        self.config = config
        self.maximum_connections = maximum_connections
        self.active = 0
        self.unavailable_status = None
        self.metrics = dict(connections=0, errors=0, up=0, down=0, statuses={})

    async def handle(self, reader, writer):
        if self.active >= self.maximum_connections:
            writer.close()
            return
        self.active += 1
        far = None
        tasks = []
        acknowledged = False
        try:
            request = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 15)
            if len(request) > 16384:
                raise ValueError('Oversized CONNECT header')
            method, target, version = request.split(b'\r\n', 1)[0].decode('ascii').split()
            if method != 'CONNECT' or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}:443', target):
                raise ValueError('Only HTTPS CONNECT on port 443 is supported')
            self.metrics['connections'] += 1
            if self.unavailable_status is not None:
                raise ConnectionError('Upstream credentials or session require renewal')
            config = self.config
            tls = ssl.create_default_context() if config.get('scheme', 'https') == 'https' else None
            fr, far = await asyncio.wait_for(asyncio.open_connection(config['host'], config['port'],
                ssl=tls, server_hostname=config['host'] if tls else None, limit=16384), 30)
            auth = base64.b64encode((config.get('username', '') + ':' + config.get('password', '')).encode())
            far.write(b'CONNECT ' + target.encode() + b' HTTP/1.1\r\nHost: ' + target.encode() +
                      b'\r\nProxy-Authorization: Basic ' + auth + b'\r\n\r\n')
            await far.drain()
            reply = await asyncio.wait_for(fr.readuntil(b'\r\n\r\n'), 40)
            status = reply.split(b'\r\n', 1)[0].split()[1].decode('ascii')
            self.metrics['statuses'][status] = self.metrics['statuses'].get(status, 0) + 1
            if status in ('407', '410'):
                # Invalid credentials / gone sessions cannot recover by replaying
                # the same CONNECT. Stop gateway retries until the relay restarts.
                self.unavailable_status = status
                self.metrics['blocked_upstream_status'] = status
            if status != '200':
                raise ConnectionError('Upstream proxy rejected CONNECT')
            writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n')
            await writer.drain()
            acknowledged = True
            async def pipe(source, destination, key):
                while data := await asyncio.wait_for(source.read(65536), 120):
                    self.metrics[key] += len(data)
                    destination.write(data)
                    await destination.drain()
            tasks = [asyncio.create_task(pipe(reader, far, 'up')), asyncio.create_task(pipe(fr, writer, 'down'))]
            done, _ = await asyncio.wait(tasks, timeout=600, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except Exception:
            self.metrics['errors'] += 1
            if not acknowledged:
                try:
                    writer.write(b'HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n')
                    await writer.drain()
                except (ConnectionError, OSError):
                    pass
        finally:
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            if far:
                far.close()
            writer.close()
            self.active -= 1


async def serve(config_path, port, metrics=None):
    relay = ConnectRelay(load_config(config_path))
    server = await asyncio.start_server(relay.handle, '127.0.0.1', port_number(port), limit=16384)
    print(json.dumps({'ready': True, 'listen': '127.0.0.1', 'port': port}), flush=True)
    async with server:
        while True:
            if metrics:
                path = Path(metrics)
                temporary = path.with_suffix(path.suffix + '.tmp')
                with temporary.open('w') as file:
                    os.chmod(temporary, 0o600)
                    json.dump(dict(relay.metrics, active=relay.active), file)
                temporary.replace(path)
            await asyncio.sleep(2)


def _command(args, *, check=True):
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if check and result.returncode:
        raise X86SimError('Proxy firewall command failed; noninteractive sudo and cgroup firewall support are required')
    return result


def _chain(runtime, phone):
    return 'TTT_' + hashlib.sha256((str(runtime.catalog) + '/' + phone_name(phone)).encode()).hexdigest()[:20]


def firewall(runtime, phone, *, clear=False):
    chain = _chain(runtime, phone)
    if not clear:
        scope = (runtime.catalog / 'var' / ('run-a64-' + phone_name(phone)) / 'scope').read_text().strip()
        cgroup = _command(['systemctl', '--user', 'show', scope, '-p', 'ControlGroup', '--value']).stdout.strip().lstrip('/')
        if not cgroup or '..' in Path(cgroup).parts or not (Path('/sys/fs/cgroup') / cgroup).is_dir():
            raise X86SimError('Cannot resolve this phone’s live cgroup')
    for binary, loopback in [('iptables', '127.0.0.0/8'), ('ip6tables', '::1/128')]:
        base = ['sudo', '-n', binary, '-w', '5']
        exists = _command([*base, '-S', chain], check=False).returncode == 0
        if clear:
            if exists:
                _command([*base, '-D', 'OUTPUT', '-j', chain], check=False)
                _command([*base, '-F', chain])
                _command([*base, '-X', chain])
            continue
        if not exists:
            _command([*base, '-N', chain])
        # Add new cgroups without flushing the live guard. Old cgroups are inert.
        for rule in [['-m', 'cgroup', '--path', cgroup, '-d', loopback, '-j', 'RETURN'],
                     ['-m', 'cgroup', '--path', cgroup, '-j', 'REJECT']]:
            if _command([*base, '-C', chain, *rule], check=False).returncode:
                _command([*base, '-A', chain, *rule])
        if _command([*base, '-C', 'OUTPUT', '-j', chain], check=False).returncode:
            _command([*base, '-I', 'OUTPUT', '1', '-j', chain])


def configure(runtime, phone, port=None, *, strict_egress=False, persist=True):
    """Apply the real iOS dynamic-store proxy; no JavaScript or TLS interception."""
    phone_name(phone)
    if port is not None:
        port_number(port)
    if strict_egress:
        firewall(runtime, phone)
    device = runtime.device_dir(phone)
    seed = plistlib.loads((device / 'data/var/run/x86sim-hostnet.plist').read_bytes())
    proxy = dict(HTTPEnable=int(port is not None), HTTPSEnable=int(port is not None))
    if port is not None:
        proxy.update(HTTPProxy='127.0.0.1', HTTPPort=port, HTTPSProxy='127.0.0.1', HTTPSPort=port,
                     ExcludeSimpleHostnames=0, ExceptionsList=['localhost', '127.0.0.1'])
    keys = {'State:/Network/Global/Proxies': proxy, 'Setup:/Network/Global/Proxies': proxy}
    for key in seed:
        if key.startswith('Setup:/Network/Service/') and key.endswith('/Interface'):
            prefix = key[:-len('/Interface')]
            keys[prefix + '/Proxies'] = proxy
            keys[prefix.replace('Setup:', 'State:') + '/Proxies'] = proxy
    config = (device / 'data/tmp/ttt-system-proxy.plist').resolve()
    config.write_bytes(plistlib.dumps(keys))
    helper = runtime.catalog / 'host/netconfig/arm64/netconfig'
    runtime.run('spawn', '--timeout', 45, '--env', 'X86SIM_HOST_STORE=1', helper,
                '/Volumes/SystemRoot' + str(config), phone=phone, timeout=60)
    actual = runtime.run('spawn', '--timeout', 45, helper, '-dump', phone=phone, timeout=60)
    expected = f'HTTPPort = {port};' if port else 'HTTPEnable = 0;'
    if expected not in actual or f'HTTPSEnable = {int(port is not None)};' not in actual:
        raise X86SimError('Native system proxy did not retain the requested settings')
    directory = runtime.state / 'proxies'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    saved = directory / (phone + '.json')
    if persist and port is not None:
        saved.write_text(json.dumps({'port': port, 'strict_egress': strict_egress}))
    if port is None:
        saved.unlink(missing_ok=True)
        firewall(runtime, phone, clear=True)
    return {'phone': phone, 'port': port, 'strict_egress': strict_egress}
