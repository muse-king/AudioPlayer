# Audio Player 1.1.8

本版沿用最早 Source.zip 的 HTML Audio 播放、音量和淡出逻辑。为支持最小化后首次播放，卡片加载时创建音频对象。没有额外的 Web Audio、AVFoundation 播放引擎或超时重试。

在 Source 目录运行。需要 Python、Flask、pywebview 和命令行 FFmpeg。导入时会完整解码检查音轨。缺少 FFmpeg 时会阻止导入，已有音频仍可播放。

```sh
python -m pip install Flask pywebview
ffmpeg -version
python app.py
```

双击卡片可选择音频。小键盘 1 到 8 选择当前组，小数点切换组，0 停止全部。再按同一个数字键，按实际经过的时间淡出 1.5 秒后归零。切换窗口时不会重新计时。系统完全挂起网页时，恢复后会按已经经过的时间更新。按 0 立即停止并归零。AIFF 和播放器无法直接解码的文件会尝试转换为双声道 48 kHz WAV。上传请求上限为 300 MiB，转换结果也有 300 MiB 上限。

## 数据

源码版使用 Source 下的 audio、config.json 和 config.json.bak。主配置和备份均不可读时会停止写入。缺失的音频可按原路径放回并重启，或双击卡片重新选择。

新版 macOS 打包后将数据保存在 `~/Library/Application Support/Audio Player`。打包不包含本机曲库。旧版应用包内的数据不会自动迁移，升级前请另存原配置和音频。

## 验证与打包

```sh
python -m unittest -v
python desktop_smoke.py
```

两组测试使用临时数据。桌面测试需要图形环境，会打开并关闭窗口，测试音轨静音。Windows WebView2 的结果不能代替 macOS WKWebView 实机验证。

Windows 打包时准备独立 FFmpeg 可执行文件并放入 PATH，安装 PyInstaller 后运行 `python -m PyInstaller "Audio Player.spec"`。发布前请在 Mac 上验证应用启动、文件选择、音频输出、重启恢复和签名。

## 全局控制

首次启动默认关闭。开启数字锁定后按小键盘 9 切换，查看窗口右上角。开关状态在重启后保留。全局开启时小键盘 1 到 8、0、小数点由播放器独占。关闭后它们只在播放器前台生效。9 始终保留作开关，要在其他程序用小键盘输入 9 请退出播放器，或使用主键盘。蓝牙设备需发送标准小键盘键码。锁屏和系统安全输入界面不保证响应。

Windows 需要 WebView2 运行时。解压后保留 _internal 目录，运行 Audio Player.exe。按 Alt+F4 退出。

Mac 请先安装 Python 3.12 或 3.13，联网双击 Build Mac.command 生成本机应用，或在该目录执行 bash "Build Mac.command"。移入应用程序目录后再启动，新版只注册小键盘快捷键。若系统拒绝注册，播放器回退为前台控制。可用 ⌘Q、⌘W、菜单退出或红色关闭按钮。构建采用本地临时签名，未经 Apple 公证。


## 许可证 / License

GPL-3.0-or-later，详见 [LICENSE](LICENSE)。发布包内置的 FFmpeg 说明见 [NOTICE.md](NOTICE.md)。

## 下载 / Releases

在 GitHub Releases 页面下载 Windows (zip) 与 macOS (zip) 安装包。推送 `v*` 标签会由 GitHub Actions 自动打包并发布。


## 首次打开说明

本项目没有购买代码签名证书，所以系统第一次可能会拦截，这是正常现象，不影响使用。所有代码和打包过程都公开在本仓库，可自行核对。

- **macOS**：解压后把 `Audio Player.app` 拖进「应用程序」。第一次请在应用上**右键 → 打开**；若提示「已损坏」，在终端执行：`xattr -cr '/Applications/Audio Player.app'`，或到「系统设置 → 隐私与安全性」里点「仍要打开」。
- **Windows**：解压后保留 `_internal` 文件夹，运行 `Audio Player.exe`。若出现「Windows 已保护你的电脑」，点**更多信息 → 仍要运行**。需要系统已安装 WebView2 运行时。