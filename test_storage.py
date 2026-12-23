import io
import os
import tempfile
import unittest
import wave
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from flask import Flask
import config as c
from routes import bp


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        paths = patch.multiple(c, DATA_DIR=root, AUDIO_DIR=root/'audio',
                               CONFIG_FILE=root/'config.json', BACKUP_FILE=root/'config.json.bak')
        paths.start()
        self.addCleanup(paths.stop)
        app = Flask(__name__)
        app.testing = True
        app.register_blueprint(bp)
        self.client = app.test_client()

    def upload(self):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', ''))
            wav.writeframes(bytes(32000))
        buf.seek(0)
        return self.client.post('/api/upload/0', data={'file': (buf, 'a.wav')})

    def test_recovery(self):
        c.update_slot(0, volume=.4)
        backup = c.BACKUP_FILE.read_bytes()
        c.CONFIG_FILE.unlink()
        for bad in (None, b'{', b'{}', b'\xff'):
            if bad:
                c.CONFIG_FILE.write_bytes(bad)
            self.assertEqual(c.load_config()['slots'][0]['volume'], .4)
            self.assertEqual(c.CONFIG_FILE.read_bytes(), backup)
            self.assertEqual(c.BACKUP_FILE.read_bytes(), backup)

    def test_rollback(self):
        self.assertEqual(self.upload().status_code, 200)
        before = c.CONFIG_FILE.read_bytes()
        files = list(c.AUDIO_DIR.iterdir())
        replace = os.replace

        def fail(src, dst):
            if dst == c.CONFIG_FILE:
                raise PermissionError
            replace(src, dst)

        with patch('config.os.replace', fail):
            self.assertEqual(self.upload().status_code, 500)
            self.assertEqual(self.client.delete('/api/remove/0').status_code, 500)
            with self.assertRaises(PermissionError):
                c.update_slot(1, volume=.2)
        self.assertEqual(c.CONFIG_FILE.read_bytes(), before)
        self.assertEqual(list(c.AUDIO_DIR.iterdir()), files)
        self.assertFalse(list(c.DATA_DIR.glob('*.tmp')))

    def test_replace_and_remove(self):
        c.update_slot(0, volume=.3)
        old = self.upload().json['audio_url']
        new = self.upload().json
        self.assertNotEqual(old, new['audio_url'])
        self.assertEqual(new['volume'], .3)
        self.assertFalse((c.DATA_DIR / old[1:]).exists())
        self.assertEqual(self.client.delete('/api/remove/0').status_code, 200)
        self.assertFalse(list(c.AUDIO_DIR.iterdir()))

    def test_threads(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda i: c.update_slot(i, volume=.25), range(16)))
        self.assertEqual([s['volume'] for s in c.load_config()['slots']], [.25]*16)

    def test_validation(self):
        self.assertEqual(self.client.delete('/api/remove/16').status_code, 400)
        self.assertEqual(self.client.put('/api/volume/0', json={'volume': 'nan'}).status_code, 400)
        self.assertIsNone(c.resolve_audio_path('audio/../config.json'))
        self.assertFalse(c.CONFIG_FILE.exists())

    def test_invalid_replacement(self):
        url = self.upload().json['audio_url']
        old = c.DATA_DIR / url[1:]
        before = c.CONFIG_FILE.read_bytes()
        for bad in (b'test', old.read_bytes()[:500], b''):
            res = self.client.post('/api/upload/0', data={'file': (io.BytesIO(bad), 'bad.wav')})
            self.assertIn(res.status_code, (400, 422))
            self.assertEqual(c.CONFIG_FILE.read_bytes(), before)
            self.assertEqual(list(c.AUDIO_DIR.iterdir()), [old])

    def test_missing_file_keeps_reference(self):
        url = self.upload().json['audio_url']
        (c.DATA_DIR / url[1:]).unlink()
        c.update_slot(1, volume=.2)
        self.assertEqual(c.load_config()['slots'][0]['file_path'], url[1:])
        page = self.client.get('/').data
        self.assertIn(b'data-name="a.wav"', page)
        self.assertNotIn(url.encode(), page)

    def test_both_configs_damaged(self):
        for path in (c.CONFIG_FILE, c.BACKUP_FILE):
            path.write_bytes(b'broken')
        self.assertEqual(self.client.get('/').status_code, 500)
        self.assertEqual(self.client.put('/api/volume/0', json={'volume': .8}).status_code, 500)
        for path in (c.CONFIG_FILE, c.BACKUP_FILE):
            self.assertEqual(path.read_bytes(), b'broken')

    def test_range_and_shared_file(self):
        url = self.upload().json['audio_url']
        c.update_slot(1, file_name='shared.wav', file_path=url[1:])
        c.delete_slot(0)
        with self.client.get(url, headers={'Range': 'bytes=0-3'}) as res:
            self.assertEqual(res.status_code, 206)
            self.assertEqual(res.data, b'RIFF')

    def test_cross_origin_and_large_body(self):
        response = self.client.delete('/api/remove/0', headers={'Origin': 'https://other.invalid'})
        self.assertEqual(response.status_code, 403)
        self.client.application.config['MAX_CONTENT_LENGTH'] = 64
        self.assertEqual(self.upload().status_code, 413)
        self.assertFalse(c.CONFIG_FILE.exists())

    def test_process_writes(self):
        script = """
import config as c, sys
from pathlib import Path
root = Path(sys.argv[1])
c.DATA_DIR = root
c.CONFIG_FILE = root/'config.json'
c.BACKUP_FILE = root/'config.json.bak'
c.AUDIO_DIR = root/'audio'
for i in range(int(sys.argv[2]), 16, 4):
    c.update_slot(i, volume=.37)
"""
        def worker(n):
            subprocess.run([sys.executable, '-c', script, str(c.DATA_DIR), str(n)],
                           check=True, cwd=Path(__file__).parent, timeout=40)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(worker, range(4)))
        self.assertEqual([s['volume'] for s in c.load_config()['slots']], [.37]*16)

    def test_conversion_failure_preserves_previous_file(self):
        old = self.upload().json['audio_url']
        res = self.client.post('/api/upload/0', data={
            'file': (io.BytesIO(b'not audio'), 'invalid.aiff'), 'convert': 'wav'})
        self.assertEqual(res.status_code, 422)
        self.assertEqual(list(c.AUDIO_DIR.iterdir()), [c.DATA_DIR / old[1:]])
        self.assertEqual(c.load_config()['slots'][0]['file_path'], old[1:])

    def test_backup_failure_preserves_both_tracks(self):
        old = self.upload().json['audio_url']
        replace = os.replace

        def fail_backup(src, dst):
            if dst == c.BACKUP_FILE:
                raise PermissionError
            replace(src, dst)

        with patch('config.os.replace', fail_backup), self.assertLogs(level='WARNING'):
            new = self.upload().json['audio_url']
        self.assertEqual(c.load_config()['slots'][0]['file_path'], new[1:])
        self.assertTrue((c.DATA_DIR / new[1:]).exists())
        self.assertTrue((c.DATA_DIR / old[1:]).exists())
        c.CONFIG_FILE.unlink()
        self.assertEqual(c.load_config()['slots'][0]['file_path'], old[1:])

    def test_unrelated_files_preserved(self):
        c.AUDIO_DIR.mkdir()
        unrelated = c.AUDIO_DIR / 'recording.wav'
        unrelated.write_bytes(b'original')
        self.client.get('/')
        self.upload()
        c.delete_slot(0)
        self.assertEqual(unrelated.read_bytes(), b'original')
