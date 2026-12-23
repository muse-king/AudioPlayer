import math
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request, send_from_directory

import config

bp = Blueprint("audio", __name__)

ALLOWED_AUDIO_EXTENSIONS = {
    ".aac",
    ".aiff",
    ".flac",
    ".m4a",
    ".mp3",
    ".ogg",
    ".opus",
    ".wav",
    ".weba",
    ".webm",
}


@bp.before_request
def check_request():
    if 'slot' in request.view_args and request.view_args['slot'] not in range(config.TOTAL_SLOTS):
        return jsonify(error='无效卡位'), 400
    if request.method in {'POST', 'DELETE', 'PUT'}:
        origin = request.headers.get('Origin')
        if origin and origin != request.host_url.rstrip('/'):
            return jsonify(error='无效请求来源'), 403


@bp.errorhandler(OSError)
def storage_failure(error):
    if request.endpoint == 'audio.index':
        return '无法读取配置，请检查 config.json、config.json.bak 和文件权限。原文件已保留。', 500
    return jsonify(error='读写失败，请检查文件权限、磁盘空间和配置'), 500


@bp.app_errorhandler(413)
def too_large(error):
    return jsonify(error='上传请求超过 300 MB 限制'), 413


@bp.route('/')
def index():
    slots = config.load_config()['slots']
    for slot in slots:
        path = config.resolve_audio_path(slot['file_path'])
        slot['missing'] = bool(path and not path.is_file())
    return render_template('index.html', slots=slots)


@bp.route('/audio/<path:filename>')
def serve_audio(filename):
    path = config.resolve_audio_path('audio/' + filename)
    if not path or path.name != filename or path.suffix.lower() not in ALLOWED_AUDIO_EXTENSIONS:
        return jsonify(error='无效音频路径'), 400
    return send_from_directory(str(config.AUDIO_DIR), filename, conditional=True)


def validate_audio(path, converted=None):
    bundled = config.BASE_DIR / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')
    exe = str(bundled) if bundled.is_file() else shutil.which('ffmpeg')
    if not exe:
        return '找不到 FFmpeg，无法验证音频'
    # Bound decoded WAV size. A capped output is discarded, never committed.
    output = ['-f', 'null', '-'] if converted is None else [
        '-ac', '2', '-ar', '48000', '-c:a', 'pcm_s16le', '-fs', str(300 * 1024**2),
        '-f', 'wav', '-y', str(converted)
    ]
    try:
        result = subprocess.run([
            exe, '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'file',
            '-format_whitelist', 'wav,mp3,ogg,aac,flac,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,asf,aiff',
            '-i', str(path), '-map', '0:a:0', '-abort_on', 'empty_output', *output
        ], timeout=150, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        return '音频验证超时'
    if result.returncode:
        return '音频损坏、无音轨或格式不受支持'
    if converted and converted.stat().st_size >= 300 * 1024**2:
        return '转换后的音频超过 300 MB，请先转换为 MP3 再导入'


@bp.post('/api/upload/<int:slot>')
def upload(slot):
    file = request.files.get('file')
    if not file or not file.filename:
        return jsonify(error='请选择音频文件'), 400
    name = Path(file.filename).name
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_AUDIO_EXTENSIONS:
        return jsonify(error='不支持此音频类型'), 400
    convert = suffix == '.aiff' or request.form.get('convert') == 'wav'
    if convert:
        suffix = '.wav'
    relative = f'audio/slot_{slot}_{uuid.uuid4().hex}{suffix}'
    final = config.resolve_audio_path(relative)
    if not final:
        raise OSError('Invalid audio directory')
    config.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    pending = None
    converted = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, dir=config.AUDIO_DIR, suffix='.tmp') as tmp:
            pending = Path(tmp.name)
            file.save(tmp)
            if not tmp.tell():
                return jsonify(error='音频文件为空'), 400
            tmp.flush()
            os.fsync(tmp.fileno())
        if convert:
            with tempfile.NamedTemporaryFile(delete=False, dir=config.AUDIO_DIR, suffix='.tmp') as out:
                converted = Path(out.name)
        error = validate_audio(pending, converted)
        if error:
            return jsonify(error=error), 422
        if converted:
            config.cleanup(pending)
            pending, converted = converted, None
        os.replace(pending, final)
        pending = final
        volume = config.update_slot(slot, file_name=name, file_path=relative)
        pending = None
    finally:
        if converted is not None:
            config.cleanup(converted)
        if pending is not None:
            config.cleanup(pending)
    return jsonify(success=True, audio_url='/' + relative, file_name=name, volume=volume)


@bp.delete('/api/remove/<int:slot>')
def remove(slot):
    config.delete_slot(slot)
    return jsonify(success=True)


@bp.put('/api/volume/<int:slot>')
def volume(slot):
    data = request.get_json(silent=True)
    try:
        if not isinstance(data, dict) or isinstance(data.get('volume'), bool):
            raise ValueError
        value = float(data.get('volume'))
        if not math.isfinite(value):
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        return jsonify(error='无效音量'), 400
    return jsonify(success=True, volume=config.update_slot(slot, volume=value))
