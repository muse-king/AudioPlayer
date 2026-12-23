"""Manual Windows integration run. Uses isolated audio and a minimized WebView."""
import ctypes
import time
from unittest.mock import patch
import webview
import logging
logging.getLogger("werkzeug").setLevel(logging.ERROR)
import app
from test_storage import StorageTests


def run():
    fixture = StorageTests()
    fixture.setUp()
    start = webview.start
    passed = []

    def verify():
        window = webview.windows[0]
        js = window.evaluate_js
        user = ctypes.windll.user32

        def wait(expr):
            for _ in range(100):
                if js(expr):
                    return
                time.sleep(.05)
            print(js("[players[0].playing,players[0].audio.paused,players[0].audio.currentTime,document.getElementById('status').textContent,document.visibilityState]"))
            raise AssertionError(expr)

        def press(vk):
            assert user.GetKeyState(144) & 1
            assert not any(user.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92))
            scan = user.MapVirtualKeyW(vk, 0)
            user.keybd_event(vk, scan, 0, 0)
            user.keybd_event(vk, scan, 2, 0)

        try:
            window.events.loaded.wait(15)
            wait("document.getElementById('keypad').dataset.state==='off'")
            wait("!!players[0].url && players[0].audio?.duration === 1")
            # The fixture is digital silence.
            window.minimize()
            time.sleep(.5)
            press(0x69)
            wait("document.getElementById('keypad').dataset.state==='on'")
            press(0x61)
            wait("players[0].playing && players[0].audio.currentTime>0")
            assert js("document.hidden || !document.hasFocus()")
            wait("Math.abs(players[0].audio.volume - .4) < .001")
            begin = time.monotonic()
            press(0x61)
            wait("!!players[0].fadeInt")
            time.sleep(.65)
            mid = js("players[0].audio.volume")
            print('Mid-fade volume:', mid)
            assert js("!players[0].audio.paused") and 0 < mid < .4, mid
            wait("!players[0].playing && players[0].audio.paused && players[0].fadeInt === null")
            elapsed = time.monotonic() - begin
            assert 1.4 <= elapsed < 2.2, elapsed
            pos = js("players[0].audio.currentTime")
            time.sleep(.35)
            assert pos == 0 and js("players[0].audio.currentTime") == pos
            print('Background fade-stop seconds:', elapsed, 'position:', pos)
            press(0x61)
            wait("players[0].playing && !players[0].audio.paused")
            assert js("players[0].audio.currentTime < .4")
            wait("Math.abs(players[0].audio.volume - .4) < .001")
            assert js("players[0].audio.currentTime < .4")
            # Begin the fade in the foreground, then switch away mid-fade.
            for throttled in (False, True):
                window.restore()
                wait("!document.hidden")
                if throttled:
                    js("""window.originalInterval = window.setInterval;
                        window.setInterval = (fn, ms) => originalInterval(fn, ms === 50 ? 1000 : ms);""")
                begin = time.monotonic()
                press(0x61)
                wait("!!players[0].fadeInt")
                window.minimize()
                wait("document.hidden || !document.hasFocus()")
                time.sleep(.55)
                mid = js("players[0].audio.volume")
                assert 0 < mid < .4, mid
                wait("players[0].audio.paused && players[0].audio.currentTime === 0 && !players[0].fadeTick")
                elapsed = time.monotonic() - begin
                print('Switch away, throttled:', throttled, 'seconds:', elapsed, 'mid:', mid)
                assert 1.4 <= elapsed < 2.1, elapsed
                if throttled:
                    js("window.setInterval = window.originalInterval")
                press(0x61)
                wait("players[0].playing && players[0].audio.currentTime > 0")
            press(0x6e)
            wait('group===1')
            press(0x60)
            wait('!players[0].playing && players[0].audio.paused && !players[0].audio.currentTime')
            press(0x69)
            wait("document.getElementById('keypad').dataset.state==='off'")
            passed.append(True)
        finally:
            window.destroy()

    try:
        assert fixture.upload().status_code == 200
        assert fixture.client.put('/api/volume/0', json={'volume': .4}).status_code == 200
        with patch.object(webview, 'start', lambda **kw: start(verify, **kw)):
            app.main()
        assert passed
        print('PASS Windows minimized keypad 9, 1, 1, 1, decimal, 0, 9')
    finally:
        fixture.doCleanups()


if __name__ == '__main__':
    run()
