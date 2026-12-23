import os
import sys
import threading
from keypad import Keypad
from werkzeug.serving import make_server

import webview
from flask import Flask, send_from_directory

from config import BASE_DIR
from routes import bp

HOST = "127.0.0.1"
PORT = 6412
MIN_WINDOW_SIZE = (415, 415)
DEFAULT_WINDOW_SIZE = (800, 800)
HIGH_RES_WINDOW_SIZE = (1024, 1024)
HIGH_RES_THRESHOLD = (2560, 1440)

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"))
app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024
app.register_blueprint(bp)


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(str(BASE_DIR / "static"), "icon.png", mimetype="image/png")


def get_display_size():
    try:
        if sys.platform == 'darwin':
            import AppKit
            frame = AppKit.NSScreen.mainScreen().visibleFrame()
            return int(frame.size.width), int(frame.size.height)
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        size = (root.winfo_screenwidth(), root.winfo_screenheight())
        root.destroy()
        return size
    except Exception as exc:
        print(f"Warning: failed to detect display size: {exc}")
        return None


def get_window_size():
    display_size = get_display_size()
    if not display_size:
        return DEFAULT_WINDOW_SIZE

    width, height = display_size
    high_res = width >= HIGH_RES_THRESHOLD[0] or height >= HIGH_RES_THRESHOLD[1]
    preferred = HIGH_RES_WINDOW_SIZE if high_res else DEFAULT_WINDOW_SIZE
    side = max(MIN_WINDOW_SIZE[0], min(preferred[0], width - 32, height - 80))
    return side, side


def install_mac_exit():
    import AppKit
    from PyObjCTools import AppHelper

    def setup():
        app = AppKit.NSApplication.sharedApplication()

        def on_key(event):
            mods = event.modifierFlags() & AppKit.NSEventModifierFlagDeviceIndependentFlagsMask
            if mods == AppKit.NSEventModifierFlagCommand and event.keyCode() in (12, 13):
                target = app.mainWindow()
                if target:
                    target.performClose_(None)
                else:
                    app.terminate_(None)
                return None
            return event

        # Route Command-Q/W through the window-close path, including WebKit focus.
        install_mac_exit.monitor = AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
            AppKit.NSEventMaskKeyDown, on_key)
        menu = app.mainMenu().itemAtIndex_(0).submenu()
        for item in menu.itemArray():
            if item.keyEquivalent() == 'q':
                item.setTarget_(app.mainWindow())
                item.setAction_('performClose:')

    AppHelper.callAfter(setup)


def main(enable_keys=True):
    if sys.platform == 'win32':
        # Keep original HTML audio and 50 ms fade timer working when minimized.
        name = 'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'
        os.environ[name] = (os.environ.get(name, '') +
            ' --disable-background-timer-throttling').strip()
    window_width, window_height = get_window_size()

    with make_server(HOST, 0, app, threaded=True) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = webview.create_window(
                "Audio Player", f"http://{HOST}:{server.server_port}/",
                width=window_width, height=window_height,
                resizable=True, min_size=MIN_WINDOW_SIZE,
            )
            if sys.platform == 'win32':
                from windows_about import install
                window.events.shown += lambda: install(window.native)
            keys = Keypad(window)
            if enable_keys:
                window.events.loaded += keys.loaded
                if sys.platform == 'darwin':
                    window.events.shown += install_mac_exit
            try:
                if sys.platform == 'win32' and enable_keys:
                    webview.start(icon=str(BASE_DIR / 'build_assets' / 'icon.ico'))
                else:
                    webview.start()
            finally:
                keys.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
