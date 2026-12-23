import unittest
from unittest.mock import MagicMock, patch

from mac_keys import MacKeys, SIGNATURE, NOT_HANDLED


class KeyTests(unittest.TestCase):
    def setUp(self):
        self.api = MagicMock()
        self.api.InstallEventHandler.return_value = 0
        self.api.RegisterEventHotKey.return_value = 0
        self.api.GetEventParameter.side_effect = self.read_event
        self.owner = MagicMock(enabled=False)
        with patch('mac_keys.c.CDLL', return_value=self.api):
            self.keys = MacKeys()
        self.keys.start(self.owner)
        self.addCleanup(self.keys.close)

    def read_event(self, event, name, kind, actual, size, used, output):
        output._obj.signature = SIGNATURE
        output._obj.code = event
        return 0

    def press(self, code, kind=5):
        self.api.GetEventKind.return_value = kind
        return self.keys.handle(None, code, None)

    def test_registration_and_release(self):
        self.assertEqual(set(self.keys.refs), {92})
        self.press(92)
        self.press(92)
        self.assertEqual(set(self.keys.refs), {65,82,83,84,85,86,87,88,89,91,92})
        for other in [0, 1, 2, 12, 18, 25, 36, 49, 53]:
            self.assertEqual(self.press(other), NOT_HANDLED)
        self.press(83)
        self.press(83)
        self.owner.events.put.assert_called_once_with(('key','1'))
        self.press(92, 6)
        self.press(92)
        self.assertEqual(set(self.keys.refs), {92})
        self.assertEqual(self.press(83), NOT_HANDLED)

    def test_conflict_rolls_back(self):
        self.api.RegisterEventHotKey.side_effect = [0,0,1]
        self.press(92)
        self.assertEqual(set(self.keys.refs), {92})
        self.owner.status.assert_called_with('conflict')
        self.assertFalse(self.owner.enabled)

    def test_mac_dispatch_never_waits_for_webkit_result(self):
        from keypad import Keypad
        window = MagicMock(uid='main')
        browser = MagicMock()
        window.gui.BrowserView.instances = {'main': browser}
        keys = Keypad(window)
        helper = MagicMock()
        helper.AppHelper.callAfter.side_effect = lambda fn, script: fn(script)
        keys.events.put(('key', '1'))
        keys.events.put(('key', '0'))
        keys.events.put(None)
        with patch.dict('sys.modules', {'PyObjCTools': helper}), patch('sys.platform', 'darwin'):
            keys.dispatch()
        window.evaluate_js.assert_not_called()
        deliver = browser.webview.evaluateJavaScript_completionHandler_
        self.assertEqual([c.args for c in deliver.call_args_list], [
            ('window.desktopKeypad("key","1")', None),
            ('window.desktopKeypad("key","0")', None)])
        keys.close()
        keys.send_mac('stale')
        self.assertEqual(deliver.call_count, 2)
