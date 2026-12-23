import json
import logging
import math
import os
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR
if getattr(sys, 'frozen', False):
    if sys.platform == 'darwin':
        DATA_DIR = Path.home() / 'Library' / 'Application Support' / 'Audio Player'
    else:
        DATA_DIR = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'Audio Player'
AUDIO_DIR = DATA_DIR / 'audio'
CONFIG_FILE = DATA_DIR / 'config.json'
BACKUP_FILE = DATA_DIR / 'config.json.bak'
TOTAL_SLOTS = 16
_config_lock = threading.RLock()


def default_slot(index):
    return {"slot": index, "file_name": None, "file_path": None, "volume": 1.0}


def default_config():
    return {"slots": [default_slot(i) for i in range(TOTAL_SLOTS)]}


def resolve_audio_path(value):
    if not isinstance(value, str) or any(ch in value for ch in ':\x00'):
        return None
    path = Path(value.replace('\\', '/'))
    if path.parent != Path('audio') or path.name.endswith((' ', '.')):
        return None
    candidate = AUDIO_DIR / path.name
    if AUDIO_DIR.resolve() != AUDIO_DIR.absolute() or candidate.is_symlink():
        return None
    return candidate


@contextmanager
def _transaction():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _config_lock, (DATA_DIR / '.config.lock').open('a+b') as handle:
        handle.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _read(path):
    try:
        raw = json.loads(path.read_text(encoding='utf-8-sig'))
    except (FileNotFoundError, ValueError, RecursionError):
        return None
    slots = raw.get('slots') if isinstance(raw, dict) else None
    if not isinstance(slots, list) or len(slots) != TOTAL_SLOTS:
        return None
    cfg = default_config()
    seen = set()
    for item in slots:
        if not isinstance(item, dict):
            return None
        i = item.get('slot')
        if type(i) is not int or i not in range(TOTAL_SLOTS) or i in seen:
            return None
        seen.add(i)
        slot = cfg['slots'][i]
        vol = item.get('volume', 1)
        if type(vol) in (int, float) and 0 <= vol <= 1:
            slot['volume'] = round(vol, 2)
        if item.get('file_path'):
            target = resolve_audio_path(item['file_path'])
            if target is None:
                return None
            name = item.get('file_name')
            if not isinstance(name, str) or not name:
                name = target.name
            slot.update(file_name=name, file_path='audio/' + target.name)
    return cfg


def cleanup(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logging.warning('无法清理文件 %s', path, exc_info=True)


def _atomic(path, cfg):
    pending = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=DATA_DIR,
                                         suffix='.tmp', delete=False) as f:
            pending = Path(f.name)
            json.dump(cfg, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(pending, path)
        pending = None
    finally:
        if pending is not None:
            cleanup(pending)


def _load_locked():
    cfg = _read(CONFIG_FILE)
    if cfg is not None:
        return cfg
    cfg = _read(BACKUP_FILE)
    if cfg is not None:
        _atomic(CONFIG_FILE, cfg)
        return cfg
    if CONFIG_FILE.exists() or BACKUP_FILE.exists():
        raise OSError('主配置和备份均不可读，已阻止覆盖')
    return default_config()


def load_config():
    with _transaction():
        return _load_locked()


def _change(slot, **fields):
    if type(slot) is not int or slot not in range(TOTAL_SLOTS):
        raise ValueError('Invalid slot')
    with _transaction():
        cfg = _load_locked()
        item = cfg['slots'][slot]
        old = resolve_audio_path(item['file_path'])
        item.update(fields)
        obsolete = old and not any(resolve_audio_path(s['file_path']) == old for s in cfg['slots'])
        _atomic(CONFIG_FILE, cfg)
        # A backup failure must never roll back an already committed audio file.
        try:
            _atomic(BACKUP_FILE, cfg)
        except OSError:
            logging.warning('备份未更新，保留旧音频', exc_info=True)
        else:
            if obsolete:
                cleanup(old)
        return item['volume']


def update_slot(slot, file_name=None, file_path=None, volume=None):
    fields = {}
    if file_path is not None:
        path = resolve_audio_path(file_path)
        if not path or not path.is_file():
            raise ValueError('Invalid audio path')
        fields.update(file_name=file_name or path.name, file_path='audio/' + path.name)
    if volume is not None:
        if not math.isfinite(volume):
            raise ValueError('Invalid volume')
        fields['volume'] = round(max(0.0, min(1.0, volume)), 2)
    return _change(slot, **fields)


def delete_slot(slot):
    _change(slot, file_path=None, file_name=None, volume=1.0)
