#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
py=""
for candidate in python3.13 python3.12 python3; do
  if "$candidate" -c 'import sys; assert sys.version_info[:2] in ((3,12),(3,13))' 2>/dev/null; then
    py="$candidate"
    break
  fi
done
if [ -z "$py" ]; then
  echo '请先从 python.org 安装 Python 3.12 或 3.13，然后重新打开本文件。'
  exit 1
fi
work="$(mktemp -d)"
"$py" -m venv "$work/venv"
source "$work/venv/bin/activate"
python -m pip install Flask pywebview==6.2.1 pyinstaller imageio-ffmpeg
python -c 'import imageio_ffmpeg,shutil,sys; shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(),sys.argv[1])' "$work/ffmpeg"
chmod +x "$work/ffmpeg"
export PATH="$work:$PATH"
# Configure the temporary build environment before WKWebView is created.
python - <<'PY'
from pathlib import Path
import webview
path = Path(webview.__file__).parent / 'platforms' / 'cocoa.py'
source = path.read_text()
marker = 'config = WebKit.WKWebViewConfiguration.alloc().init()'
if source.count(marker) != 1:
    raise RuntimeError('Unexpected pywebview Cocoa backend')
source = source.replace(marker, marker + """
        config.setMediaTypesRequiringUserActionForPlayback_(0)
        preferences = config.preferences()
        if hasattr(preferences, 'setInactiveSchedulingPolicy_'):
            preferences.setInactiveSchedulingPolicy_(getattr(WebKit, 'WKInactiveSchedulingPolicyNone', 2))
""")
compile(source, str(path), 'exec')
path.write_text(source)
PY
python -m unittest -v
python -m PyInstaller --workpath "$work/build" --distpath "$work/output" "Audio Player.spec"
dest="$PWD/Mac-$(date +%Y%m%d-%H%M%S)"
mkdir "$dest"
ditto "$work/output/Audio Player.app" "$dest/Audio Player.app"
codesign --force --deep --sign - "$dest/Audio Player.app"
codesign --verify --deep --strict "$dest/Audio Player.app"
open -R "$dest/Audio Player.app"
echo '完成。将 Audio Player.app 拖到应用程序文件夹。'
