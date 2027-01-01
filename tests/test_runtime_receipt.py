import copy
import json
from pathlib import Path
import unittest
from scripts.install_x86sim import compatible_receipt

class ReceiptTests(unittest.TestCase):
    def test_renderer_change_preserves_installed_artifacts(self):
        expected = json.loads((Path(__file__).resolve().parents[1] / 'runtime.lock.json').read_text())
        installed = copy.deepcopy(expected)
        installed.update(hardware_gpu_allowed=False, renderer='lavapipe')
        self.assertTrue(compatible_receipt(installed, expected))
        installed['x86sim']['sha256'] = 'different'
        self.assertFalse(compatible_receipt(installed, expected))
        self.assertFalse(compatible_receipt([], expected))
