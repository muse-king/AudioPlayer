"""Desktop keypad shortcuts. Only the numeric pad is reserved."""
import ctypes
import json
import logging
import queue
import sys
import threading

import config

WIN_KEYS = {0x60 + i: str(i) for i in range(10)} | {0x6e: 'decimal'}
MAC_KEYS = dict(zip([82, 83, 84, 85, 86, 87, 88, 89, 91, 92, 65],
                    [*'0123456789', 'decimal']))


class Keypad:
    def __init__(self, window):
        self.window = window
        self.events = queue.SimpleQueue()
        self.stop = threading.Event()
        self.setting = config.DATA_DIR / 'keypad.json'
        try:
            self.enabled = json.loads(self.setting.read_text()) is True
        except (ValueError, OSError):
            self.enabled = False
        self.state = 'unavailable'
        self.started = False

    def loaded(self):
        if not self.started:
            self.started = True
            threading.Thread(target=self.dispatch, daemon=True).start()
            threading.Thread(target=self.listen, daemon=True).start()
        else:
            self.events.put(('state', self.state))

    def dispatch(self):
        while True:
            item = self.events.get()
            if item is None:
                return
            kind, value = item
            if kind == 'state' and value in ('on', 'off'):
                try:
                    config._atomic(self.setting, value == 'on')
                except OSError:
                    logging.warning('Cannot save keypad setting')
            try:
                script = 'window.desktopKeypad(' + json.dumps(kind) + ',' + json.dumps(value) + ')'
                if sys.platform == 'darwin':
                    from PyObjCTools import AppHelper
                    AppHelper.callAfter(self.send_mac, script)
                else:
                    self.window.evaluate_js(script)
            except Exception:
                if not self.stop.is_set():
                    logging.exception('Keypad command failed')

    def send_mac(self, script):
        # Called on the Cocoa main thread. No semaphore or JS result is needed.
        if self.stop.is_set():
            return
        browser = self.window.gui.BrowserView.instances.get(self.window.uid)
        if browser is not None and browser.webview is not None:
            browser.webview.evaluateJavaScript_completionHandler_(script, None)

    def status(self, value):
        self.state = value
        self.events.put(('state', value))

    def listen(self):
        try:
            if sys.platform == 'win32':
                self.windows()
            elif sys.platform == 'darwin':
                self.mac()
            else:
                self.status('unavailable')
        except Exception:
            logging.exception('Global keypad unavailable')
            self.status('unavailable')

    def windows(self):
        from ctypes import wintypes
        user = ctypes.windll.user32
        registered = set()

        def release_controls():
            for vk in registered.copy():
                if vk != 0x69:
                    user.UnregisterHotKey(None, vk)
                    registered.remove(vk)

        def apply(enabled):
            release_controls()
            self.enabled = False
            if enabled:
                for vk in WIN_KEYS:
                    if vk == 0x69:
                        continue
                    if not user.RegisterHotKey(None, vk, 0x4000, vk):
                        release_controls()
                        self.status('conflict')
                        return
                    registered.add(vk)
                self.enabled = True
            self.status('on' if self.enabled else 'off')

        if not user.RegisterHotKey(None, 0x69, 0x4000, 0x69):
            self.status('unavailable')
            return
        registered.add(0x69)
        try:
            apply(self.enabled)
            msg = wintypes.MSG()
            while not self.stop.is_set():
                while user.PeekMessageW(ctypes.byref(msg), None, 0x312, 0x312, 1):
                    vk = msg.wParam
                    if vk == 0x69:
                        apply(not self.enabled)
                    elif self.enabled and vk in registered:
                        self.events.put(('key', WIN_KEYS[vk]))
                self.stop.wait(.01)
        finally:
            for vk in registered:
                user.UnregisterHotKey(None, vk)

    def mac(self):
        from PyObjCTools import AppHelper
        AppHelper.callAfter(self.start_mac)

    def start_mac(self):
        if self.stop.is_set():
            return
        try:
            from mac_keys import MacKeys
            self.mac_keys = MacKeys()
            self.mac_keys.start(self)
        except Exception:
            logging.exception('Cannot register keypad shortcuts')
            if hasattr(self, 'mac_keys'):
                self.mac_keys.close()
            self.status('unavailable')

    def close(self):
        self.stop.set()
        if hasattr(self, 'mac_keys'):
            self.mac_keys.close()
        self.events.put(None)
