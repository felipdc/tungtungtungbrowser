"""Persistent simulator configuration; each phone retains its own Safari data."""
import json
from pathlib import Path
from .browser import Browser
from .inspector import InspectorSession
from .x86sim import Runtime, phone_name


class BrowserProfile:
    def __init__(self, directory=None, *, phone='ttt-1', runtime=None):
        if directory is not None:
            value = json.loads((Path(directory) / 'profile.json').read_text())
            if value.get('version') != 2 or value.get('backend') != 'x86sim':
                raise ValueError('This is a firmware profile; create a new x86Sim profile (see docs/migration.md)')
            phone = value['phone']
            runtime = Runtime(value['runtime'], value['state'])
        self.phone = phone_name(phone)
        self.runtime = runtime or Runtime()

    def save(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / 'profile.json').open('x') as file:
            json.dump({'version': 2, 'backend': 'x86sim', 'phone': self.phone,
                       'runtime': str(self.runtime.directory), 'state': str(self.runtime.state)}, file, indent=2)

    def browser(self, **options):
        return Browser(phone=self.phone, runtime=self.runtime, **options)

    def session(self, *, browser, **options):
        if browser.guest.phone != self.phone or browser.guest.runtime.state != self.runtime.state:
            raise ValueError('Browser and profile target different phones or catalogs')
        return InspectorSession(browser=browser, **options)
