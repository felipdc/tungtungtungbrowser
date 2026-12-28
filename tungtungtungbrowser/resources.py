"""Measure a live phone's whole cgroup, keeping cold and warm runs separate."""
import json
import os
from pathlib import Path
import subprocess
import time
from .x86sim import X86SimError, phone_name


def counters(path):
    return {key: int(value) for key, value in (line.split() for line in path.read_text().splitlines())}


def summarize(rows):
    if len(rows) < 2:
        raise ValueError('At least two resource samples are required')
    first, last = rows[0], rows[-1]
    elapsed = last['monotonic'] - first['monotonic']
    cpu = last['cpu']['usage_usec'] - first['cpu']['usage_usec']
    if elapsed <= 0 or cpu < 0:
        raise ValueError('Resource clocks or counters went backward')
    events = {key: last['memory_events'][key] - value for key, value in first['memory_events'].items()}
    if any(value < 0 for value in events.values()):
        raise ValueError('Memory event counters went backward')
    return dict(seconds=elapsed, average_cpu_cores=cpu / 1e6 / elapsed,
        peak_sampled_memory_bytes=max(row['memory_current'] for row in rows),
        lifetime_peak_memory_bytes=last['memory_peak'],
        peak_sampled_anonymous_bytes=max(row['memory_stat'].get('anon', 0) for row in rows),
        minimum_host_available_bytes=min(row['host_available_bytes'] for row in rows),
        memory_event_deltas=events,
        maximum_sample_gap_seconds=max(b['monotonic']-a['monotonic'] for a,b in zip(rows,rows[1:])))


def measure(runtime, phone, output, *, seconds=60, interval=1):
    if type(seconds) not in (int, float) or not 1 <= seconds <= 3600:
        raise ValueError('Measurement duration must be between 1 and 3600 seconds')
    if type(interval) not in (int, float) or not .2 <= interval <= 10 or interval > seconds:
        raise ValueError('Invalid measurement interval')
    phone_name(phone)
    scope = (runtime.catalog / 'var' / ('run-a64-' + phone) / 'scope').read_text().strip()
    result = subprocess.run(['systemctl', '--user', 'show', scope, '-p', 'ControlGroup', '--value'],
        env=runtime.environment(), capture_output=True, text=True, timeout=15, check=True)
    relative = result.stdout.strip().lstrip('/')
    if not relative or '..' in Path(relative).parts:
        raise X86SimError('Cannot resolve live phone cgroup')
    group = Path('/sys/fs/cgroup') / relative
    inode = group.stat().st_ino
    limits = {key: (group / key).read_text().strip() for key in ('cpu.max', 'memory.max', 'memory.swap.max')}
    rows = []
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
        def write(value):
            file.write(json.dumps(value) + '\n'); file.flush()
        write(dict(kind='configuration', phone=phone, cgroup=relative, limits=limits,
                   boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip()))
        try:
            start = time.monotonic()
            while True:
                if group.stat().st_ino != inode or any((group / key).read_text().strip() != value for key,value in limits.items()):
                    raise X86SimError('Phone cgroup identity or limits changed during measurement')
                host = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
                row = dict(kind='sample', monotonic=time.monotonic(), time=time.time(),
                    cpu=counters(group / 'cpu.stat'), memory_current=int((group / 'memory.current').read_text()),
                    memory_peak=int((group / 'memory.peak').read_text()), memory_stat=counters(group / 'memory.stat'),
                    memory_events=counters(group / 'memory.events'),
                    host_available_bytes=int(host['MemAvailable'].split()[0]) * 1024)
                rows.append(row); write(row)
                remaining = seconds - (time.monotonic() - start)
                if remaining <= 0:
                    break
                time.sleep(min(interval, remaining))
            report = summarize(rows)
            write(dict(kind='summary', **report))
            return report
        except BaseException as error:
            write(dict(kind='incomplete', error_type=type(error).__name__))
            raise
