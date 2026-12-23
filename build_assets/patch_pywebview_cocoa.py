"""Patch pywebview's Cocoa backend so audio keeps playing in the background (macOS build only)."""
from pathlib import Path
import webview

path = Path(webview.__file__).parent / "platforms" / "cocoa.py"
source = path.read_text()
marker = "config = WebKit.WKWebViewConfiguration.alloc().init()"
if source.count(marker) != 1:
    raise RuntimeError("Unexpected pywebview Cocoa backend")
source = source.replace(marker, marker + """
        config.setMediaTypesRequiringUserActionForPlayback_(0)
        preferences = config.preferences()
        if hasattr(preferences, 'setInactiveSchedulingPolicy_'):
            preferences.setInactiveSchedulingPolicy_(getattr(WebKit, 'WKInactiveSchedulingPolicyNone', 2))
""")
compile(source, str(path), "exec")
path.write_text(source)