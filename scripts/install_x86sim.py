#!/usr/bin/env python3
"""Install verified upstream tools outside the repository. Apple runtime is separate."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def fetch(url, target, expected):
    if target.exists():
        if digest(target) != expected:
            raise RuntimeError('Existing download has the wrong digest: ' + target.name)
        return
    partial = target.with_suffix(target.suffix + '.part')
    try:
        with urllib.request.urlopen(url, timeout=60) as source, partial.open('wb') as output:
            if not source.url.startswith('https://'):
                raise RuntimeError('Download redirected away from HTTPS')
            shutil.copyfileobj(source, output)
        if digest(partial) != expected:
            raise RuntimeError('Download checksum mismatch: ' + target.name)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def compatible_receipt(installed, expected):
    # Renderer policy metadata can change without changing any installed artifact.
    metadata = {'hardware_gpu_allowed', 'renderer'}
    return isinstance(installed, dict) and {k: v for k, v in installed.items() if k not in metadata} == {
        k: v for k, v in expected.items() if k not in metadata}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, default=Path(os.environ.get('TTT_RUNTIME_DIR', '~/.cache/tungtungtungbrowser/x86sim')).expanduser())
    a = p.parse_args()
    if (platform.system(), platform.machine()) != ('Linux', 'x86_64'):
        p.error('The phone runtime requires Linux x86_64')
    os.umask(0o077)
    root = a.directory.resolve()
    downloads = root / 'downloads'
    downloads.mkdir(parents=True, exist_ok=True)
    (root / 'bin').mkdir(exist_ok=True)
    install_lock = (root / '.install.lock').open('a')
    fcntl.flock(install_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    lock = json.loads((ROOT / 'runtime.lock.json').read_text())
    receipt = root / 'install.json'
    if (root / 'squashfs-root').exists() and (not receipt.exists() or not compatible_receipt(json.loads(receipt.read_text()), lock)):
        raise RuntimeError('Existing runtime is unrecognized or has different pins; use a new installation directory')
    for component in ('mobile_runner', 'x86sim'):
        entry = lock[component]
        fetch(entry['url'], downloads / entry['filename'], entry['sha256'])
    entry = lock['mobile_runner']
    binary = root / 'bin/mobile-runner.new'
    try:
        with zipfile.ZipFile(downloads / entry['filename']) as archive, binary.open('wb') as out:
            out.write(archive.read(entry['member']))
        if digest(binary) != entry['binary_sha256']:
            raise RuntimeError('Mobile Runner binary checksum mismatch')
        binary.chmod(0o700)
        binary.replace(root / 'bin/mobile-runner')
    finally:
        binary.unlink(missing_ok=True)
    image = downloads / lock['x86sim']['filename']
    image.chmod(0o700)
    if not (root / 'squashfs-root').exists():
        staging = root / 'extract-staging'
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        with (downloads / 'extract.log').open('w') as log:
            subprocess.run([str(image), '--appimage-extract'], cwd=staging, stdout=log, stderr=subprocess.STDOUT, check=True)
        (staging / 'squashfs-root').rename(root / 'squashfs-root')
        staging.rmdir()
    if not os.access(root / 'squashfs-root/AppRun', os.X_OK):
        raise RuntimeError('Incomplete x86Sim extraction; inspect downloads/extract.log')
    (root / 'install.json').write_text(json.dumps(lock, indent=2) + '\n')
    print(json.dumps({'backend': 'x86sim', 'directory': str(root), 'apple_runtime_downloaded': False}))


if __name__ == '__main__':
    main()
