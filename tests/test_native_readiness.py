import unittest
from unittest.mock import Mock, patch

from tungtungtungbrowser.guest import Guest, GuestError, AddressFieldUnavailable


class NativeReadinessTests(unittest.TestCase):
    def test_launch_retries_observation_after_transient_cold_failure(self):
        guest=Guest(runtime=Mock())
        ready={'front':['com.apple.mobilesafari'],
               'elements':[{'app':'com.apple.mobilesafari','pid':12}]}
        with patch.object(guest,'snapshot',side_effect=[GuestError('A foreground process did not answer'),ready]),patch('tungtungtungbrowser.guest.time.sleep'):
            result=guest.call('apps.launch',bundle_id='com.apple.mobilesafari')
        self.assertTrue(result['frontmost_verified'])
        self.assertEqual(result['pid'],12)
        guest.runtime.run.assert_called_once()
        self.assertEqual(guest.runtime.run.call_args.args,('launch','com.apple.mobilesafari'))

    def test_launch_deadline_preserves_failure_and_never_relaunches(self):
        guest=Guest(runtime=Mock())
        failure=GuestError('A foreground process did not answer')
        with patch.object(guest,'snapshot',side_effect=failure),patch('tungtungtungbrowser.guest.time.monotonic',side_effect=[0,31]):
            with self.assertRaisesRegex(GuestError,'foreground was not verified') as raised:
                guest.call('apps.launch',bundle_id='com.apple.mobilesafari')
        self.assertIs(raised.exception.__cause__,failure)
        guest.runtime.run.assert_called_once()

    def test_focus_waits_for_field_after_single_key_dispatch(self):
        guest=Guest(runtime=Mock())
        field={'pid':12,'value':'https://example.org/','frame':[0,0,222,48],'screen':[402,874]}
        with patch.object(guest,'read_address',side_effect=[AddressFieldUnavailable('not focused'),field]),patch('tungtungtungbrowser.guest.time.sleep'):
            self.assertEqual(guest.focus_address(12),field)
        guest.runtime.run.assert_called_once()
        self.assertEqual(guest.runtime.run.call_args.args,('key','cmd+l','--after','none'))

    def test_focus_rejects_changed_foreground_without_retrying(self):
        guest=Guest(runtime=Mock())
        with patch.object(guest,'read_address',side_effect=GuestError('Safari foreground changed')) as read:
            with self.assertRaisesRegex(GuestError,'foreground changed'):
                guest.focus_address(12)
        read.assert_called_once_with(12)
        guest.runtime.run.assert_called_once()

    def test_focus_deadline_is_bounded_and_does_not_repeat_key(self):
        guest=Guest(runtime=Mock())
        with patch.object(guest,'read_address',side_effect=AddressFieldUnavailable('not focused')),patch('tungtungtungbrowser.guest.time.monotonic',side_effect=[0,6]):
            with self.assertRaises(AddressFieldUnavailable):guest.focus_address(12)
        guest.runtime.run.assert_called_once()
