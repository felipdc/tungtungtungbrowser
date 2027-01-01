import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from tungtungtungbrowser.x86sim import Runtime, X86SimError, phone_name


class RuntimeTests(unittest.TestCase):
    def test_explicit_renderer_override(self):
        with patch.dict('os.environ', {'TTT_RENDER_DEVICE': 'auto'}):
            self.assertEqual(Runtime().environment()['MTLVK_DEVICE_ID'], 'auto')

    def test_renderer_accepts_stable_gpu_id_and_rejects_ambiguous_values(self):
        identifier = 'e6eaf032-1aa4-4d1c-8123-123456789abc,10de:1eb8'
        with patch.dict('os.environ', {'TTT_RENDER_DEVICE': identifier}):
            self.assertEqual(Runtime().environment()['MTLVK_DEVICE_ID'], identifier)
        for value in ['', 'gpu', '0', 'cpu\n', '../device']:
            with patch.dict('os.environ', {'TTT_RENDER_DEVICE': value}):
                with self.assertRaises(ValueError):
                    Runtime().environment()

    def test_environment_is_cpu_only_and_catalogs_are_isolated(self):
        with patch.dict('os.environ', {'MTLVK_DEVICE_ID': 'gpu'}):
            os.environ.pop('TTT_RENDER_DEVICE', None)
            a = Runtime('/tmp/tool directory', '/tmp/one')
            b = Runtime('/tmp/tool directory', '/tmp/two')
            self.assertEqual(a.environment()['MTLVK_DEVICE_ID'], 'cpu')
            self.assertNotEqual(a.environment()['X86SIM_DATA'], b.environment()['X86SIM_DATA'])

    def test_commands_preserve_argument_boundaries_and_never_retry_input(self):
        with tempfile.TemporaryDirectory() as directory:
            r = Runtime(directory, directory)
            r.runner.parent.mkdir(); r.runner.touch()
            with patch('subprocess.run', return_value=SimpleNamespace(returncode=1, stdout='', stderr='private text')) as run:
                with self.assertRaisesRegex(X86SimError, 'status 1') as error:
                    r.run('type', 'hello; $(false)', '--after', 'none', phone='ttt-1')
                run.assert_called_once()
                self.assertIn('hello; $(false)', run.call_args.args[0])
                self.assertNotIn('private text', str(error.exception))

    def test_existing_pool_is_never_resized(self):
        with tempfile.TemporaryDirectory() as directory:
            r = Runtime(directory, directory)
            with patch.object(r, 'status', return_value={'members': [{'phone': 'ttt-1'}]}), patch.object(r, 'run') as run:
                with self.assertRaisesRegex(X86SimError, 'already exists'):
                    r.create(2)
                run.assert_not_called()

    def test_phone_names_cannot_escape_state_directory(self):
        for value in ['../other', '/tmp/file', '-option', 'a/b', 'a\n', '', 'x' * 65]:
            with self.assertRaises(ValueError):
                phone_name(value)

    def test_boot_wait_requires_ready_not_just_command_success(self):
        with tempfile.TemporaryDirectory() as directory:
            r = Runtime(directory, directory)
            with patch.object(r, 'run'), patch.object(r, 'status', return_value={'members': [{'phone': 'ttt-1', 'phase': 'off'}]}):
                with self.assertRaisesRegex(X86SimError, 'stopped during boot'):
                    r.start()

    def test_controller_lease_is_released_after_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            r = Runtime(directory, directory)
            with r.lease('ttt-1'):
                with self.assertRaises(X86SimError):
                    with r.lease('ttt-1'):
                        pass
            with r.lease('ttt-1'):
                pass
