"""x86Sim installation, persistent phone profiles and native commands."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import time
import uuid


class X86SimError(RuntimeError):
    """A bounded simulator command failed; input is never automatically replayed."""


def phone_name(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', value):
        raise ValueError('Phone and pool names must use 1–64 letters, digits, underscores or hyphens')
    return value


class Runtime:
    """One dedicated local catalog; constructing it neither boots nor installs anything."""
    def __init__(self, directory=None, state=None):
        self.directory = Path(directory or os.environ.get('TTT_RUNTIME_DIR',
            '~/.cache/tungtungtungbrowser/x86sim')).expanduser().resolve()
        self.state = Path(state or os.environ.get('TTT_STATE_DIR',
            '~/.local/state/tungtungtungbrowser')).expanduser().resolve()
        self.runner = self.directory / 'bin/mobile-runner'
        self.catalog = self.state / 'catalog'

    def environment(self):
        env = os.environ.copy()
        renderer = env.get('TTT_RENDER_DEVICE', 'cpu')
        if renderer not in {'cpu', 'auto'} and not re.fullmatch(
                r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12},[0-9a-fA-F]{4}:[0-9a-fA-F]{4}', renderer):
            raise ValueError('TTT_RENDER_DEVICE must be cpu, auto, or a Vulkan UUID and PCI vendor:device ID')
        env.update(X86SIM_DATA=str(self.catalog), X86SIM_CACHE=str(self.state / 'cache'),
                   MOBILE_X86SIM_BIN=str(self.directory / 'squashfs-root/AppRun'),
                   MTLVK_DEVICE_ID=renderer, MOBILE_X86SIM_LOW_RAM='1', MOBILE_X86SIM_SHARED_MCP='1')
        for name, default, maximum in [('LP_NUM_THREADS', '4', 64), ('SIMFB_HZ', '12', 120)]:
            value = env.get(name, default)
            if not value.isdigit() or not 1 <= int(value) <= maximum:
                raise ValueError('Invalid ' + name)
            env[name] = value
        env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
        env.setdefault('DBUS_SESSION_BUS_ADDRESS', 'unix:path=' + env['XDG_RUNTIME_DIR'] + '/bus')
        env.setdefault('X86SIM_MIN_FREE_MEM', '4G')
        env.setdefault('MALLOC_MMAP_THRESHOLD_', '262144')
        return env

    def run(self, *args, phone=None, timeout=60, json_output=False):
        if not self.runner.is_file():
            raise X86SimError('x86Sim is not installed; run bash scripts/build_runtime.sh first')
        if not 0 < timeout <= 3600:
            raise ValueError('Command timeout must be between 0 and 3600 seconds')
        command = [str(self.runner), 'x86sim']
        if phone is not None:
            command += ['--phone', phone_name(phone)]
        command += [str(a) for a in args]
        if json_output:
            command.append('--json')
        try:
            result = subprocess.run(command, env=self.environment(), cwd=self.directory,
                                    capture_output=True, text=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as error:
            raise X86SimError(f'x86Sim {args[0]} timed out; action outcome is unknown') from error
        if result.returncode:
            # Do not include typed text, URLs, proxy credentials or native page
            # content in exceptions. Callers retain their own private evidence.
            raise X86SimError(f'x86Sim {args[0]} exited with status {result.returncode}')
        if not json_output:
            return result.stdout
        try:
            return json.loads(result.stdout)
        except ValueError as error:
            raise X86SimError(f'x86Sim {args[0]} returned invalid JSON') from error

    def status(self, pool='ttt'):
        return self.run('pool', 'status', '--pool', phone_name(pool), json_output=True)

    def create(self, count=1, *, pool='ttt', os_version='27.2', model='iPhone 17 Pro', fast=True):
        """Create a new pool, refusing to resize or replace an existing one."""
        phone_name(pool)
        if len(pool) > 60:
            raise ValueError('Pool names must leave room for the phone number (maximum 60 characters)')
        if type(count) is not int or not 1 <= count <= 100:
            raise ValueError('count must be between 1 and 100')
        with self.lease(pool + '-pool' if len(pool) <= 59 else pool):
            if self.status(pool).get('members'):
                raise X86SimError('Pool already exists; start its existing phones instead')
            result = self.run('pool', 'up', count, '--pool', pool, '--os', os_version,
                '--model', model, '--freeze', 'off', '--reserve-mb', '4096',
                '--no-boot', '--wait', '180', timeout=900, json_output=True)
            # A newly created template can boot once during preparation. Only
            # edit offline members; never change running device configuration.
            if fast:
                for member in self.status(pool).get('members', []):
                    if member['phase'] == 'off':
                        self.device_dir(member['phone']).joinpath('fidelity').write_text('fast\n')
            return result

    def start(self, phone='ttt-1', *, pool='ttt', timeout=240):
        with self.lease(phone_name(phone)):
            return self._start(phone, pool=pool, timeout=timeout)

    def _start(self, phone, *, pool, timeout):
        if type(timeout) not in (int, float) or not 1 <= timeout <= 900:
            raise ValueError('Startup timeout must be between 1 and 900 seconds')
        deadline = time.monotonic() + timeout
        self.run('start', phone, '--wait', min(180, timeout), timeout=timeout)
        while time.monotonic() < deadline:
            member = next((m for m in self.status(pool).get('members', []) if m['phone'] == phone), None)
            if member and member.get('ready') and not member.get('frozen') and not member.get('hung'):
                saved_proxy = self.state / 'proxies' / (phone + '.json')
                if saved_proxy.exists():
                    from .proxy import configure
                    configure(self, phone, **json.loads(saved_proxy.read_text()), persist=False)
                return member
            if member and member['phase'] == 'off':
                raise X86SimError('Phone stopped during boot')
            time.sleep(1)
        raise X86SimError('Phone did not become ready before its startup deadline')

    def stop(self, phone='ttt-1'):
        with self.lease(phone_name(phone)):
            return self.run('stop', phone, timeout=120)

    def device_dir(self, phone):
        return self.catalog / 'var' / ('device-a64-' + phone_name(phone))

    def inspector_socket(self, phone):
        config = (self.device_dir(phone) / 'sim.env').read_text()
        match = re.search(r'^SIMULATOR_UDID=["\']?([0-9A-Fa-f-]{36})["\']?$', config, re.M)
        if not match:
            raise X86SimError('Device has no simulator UDID')
        identifier = str(uuid.UUID(match[1])).upper()
        return Path(self.environment()['XDG_RUNTIME_DIR']) / ('x86sim-rwi-' + identifier + '.sock')

    def wake_inspector(self, phone):
        """Ask the simulator's native helper to wake webinspectord once."""
        queue = self.device_dir(phone) / 'data/tmp/x86sim-openurl'
        identifier = uuid.uuid4().hex
        staging = queue.with_name(queue.name + '.ttt-' + identifier)
        try:
            with queue.with_name(queue.name + '.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                deadline = time.monotonic() + 10
                while queue.exists() and time.monotonic() < deadline:
                    time.sleep(.05)
                if queue.exists():
                    raise X86SimError('Simulator helper queue is busy')
                staging.write_text('req ' + identifier + ' ' + json.dumps(
                    {'cmd': 'xpcping', 'service': 'com.apple.webinspector'}) + '\n')
                staging.replace(queue)
        finally:
            staging.unlink(missing_ok=True)
        time.sleep(.3)

    @contextmanager
    def lease(self, name):
        """Serialize ownership across processes without locking unrelated phones."""
        directory = self.state / 'leases'
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (directory / (phone_name(name) + '.lock')).open('a') as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise X86SimError('This phone or pool already has a controller') from error
            try:
                yield
            finally:
                fcntl.flock(file, fcntl.LOCK_UN)
