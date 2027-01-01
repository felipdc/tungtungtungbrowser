import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from tungtungtungbrowser.native_ui import NativeUI, NativeReadUnavailable
from tungtungtungbrowser import X86SimError


class NativeUITests(unittest.TestCase):
    def test_native_protocol_is_bounded_and_reads_no_web_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'x86sim-ax-device-12.sock'
            server=socket.socket(socket.AF_UNIX);server.bind(str(path));server.listen()
            seen=[]
            def peer():
                stream,_=server.accept()
                with stream,stream.makefile('rb') as file:
                    seen.append(json.loads(file.readline()))
                    stream.sendall(b'{"pid":12,"bundle":"com.apple.mobilesafari"}\n')
            thread=threading.Thread(target=peer);thread.start()
            try:
                ui=NativeUI(Mock(),'ttt-1')
                self.assertEqual(ui.request(path,'info')['pid'],12)
                with self.assertRaises(ValueError):ui.request(path,'tree')
            finally:
                thread.join(timeout=3);server.close()
            self.assertEqual(seen[0]['op'],'info')

    def test_native_focus_preserves_long_address_and_empty_blank(self):
        ui=NativeUI(Mock(),'ttt-1')
        value='https://example.org/'+('a'*1000)
        info={'pid':12,'bundle':'com.apple.mobilesafari'}
        field={'focused':True,'kind':'textfield','id':'URL','label':'Address','value':value,'frame':[1,2,3,4]}
        with patch.object(ui,'foreground',return_value=(Path('/tmp/socket'),info,[402,874])),patch.object(ui,'request',return_value=field):
            snapshot=ui.snapshot()
            self.assertEqual(snapshot['elements'][1]['value'],value)
            self.assertFalse(snapshot['web_content_included'])

    def test_locked_phone_is_not_reported_as_safari(self):
        ui=NativeUI(Mock(),'ttt-1')
        info={'pid':12,'bundle':'com.apple.springboard','locked':True}
        with patch.object(ui,'endpoints',return_value=[Path('/tmp/socket')]),patch.object(ui,'request',return_value=info):
            with self.assertRaisesRegex(X86SimError,'Unlocked'):
                ui.foreground()

    def test_fresh_safari_unified_field_is_recognized_without_ax_labels(self):
        ui=NativeUI(Mock(),'ttt-1')
        info={'pid':12,'bundle':'com.apple.mobilesafari'}
        field={'focused':True,'kind':'textfield','class':'UnifiedField','text_input':True,
               'placeholder':'Search or enter website','value':'https://example.org/',
               'frame':[0,0,222,48]}
        with patch.object(ui,'foreground',return_value=(Path('/tmp/socket'),info,[402,874])),patch.object(ui,'request',return_value=field):
            address=ui.snapshot()['elements'][1]
            self.assertEqual(address['value'],field['value'])
            self.assertEqual(address['pid'],12)
            self.assertEqual(address['label'],'Address')
            self.assertEqual(address['address_identity'],'safari_unified_field')
            self.assertNotIn('id',address)
            for change in ({'class':'WKContentView'}, {'class':'UITextField'}, {'kind':'web'},
                           {'text_input':False}, {'focused':False}, {'placeholder':'Email'},
                           {'id':'page-input'}, {'label':'Password'}, {'value':None}):
                with self.subTest(change=change),patch.object(ui,'request',return_value={**field,**change}):
                    self.assertEqual(len(ui.snapshot()['elements']),1)

    def test_unified_field_in_other_app_is_not_safari_address(self):
        ui=NativeUI(Mock(),'ttt-1')
        with patch.object(ui,'foreground',return_value=(Path('/tmp/socket'),{'pid':12,'bundle':'other.app'},[402,874])),patch.object(ui,'request') as request:
            self.assertEqual(len(ui.snapshot()['elements']),1)
            request.assert_not_called()

    def test_transient_silent_process_is_reread_without_input(self):
        ui=NativeUI(Mock(), 'ttt-1', timeout=.5)
        answer=(Path('/tmp/socket'), {'pid':12,'bundle':'com.apple.mobilesafari'}, [402,874])
        with patch.object(ui,'_foreground_once',side_effect=[NativeReadUnavailable('silent'),answer]) as read:
            self.assertEqual(ui.foreground(), answer)
            self.assertEqual(read.call_count, 2)
        with patch.object(ui,'_foreground_once',side_effect=X86SimError('ambiguous')) as read:
            with self.assertRaisesRegex(X86SimError,'ambiguous'): ui.foreground()
            self.assertEqual(read.call_count, 1)

    def test_silent_process_read_has_a_deadline(self):
        ui=NativeUI(Mock(), 'ttt-1', timeout=.01)
        with patch.object(ui,'_foreground_once',side_effect=NativeReadUnavailable('silent')) as read:
            with self.assertRaisesRegex(NativeReadUnavailable,'silent'): ui.foreground()
            self.assertLessEqual(read.call_count, 3)
