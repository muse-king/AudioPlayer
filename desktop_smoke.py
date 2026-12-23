"""Run directly to exercise the real desktop window against isolated storage."""
import logging
import subprocess
import socket
import time
import traceback
from unittest.mock import patch

import webview
import app
import config
from test_storage import StorageTests


def run():
    fixture = StorageTests()
    fixture.setUp()
    start = webview.start
    passed = []

    def verify():
        window = webview.windows[0]
        js = window.evaluate_js

        def wait(expression):
            for _ in range(180):
                if js(expression):
                    return
                time.sleep(.1)
            raise AssertionError(expression)

        try:
            window.events.loaded.wait(15)
            wait("document.querySelectorAll('.card').length === 16 && players[0].url && players[0].audio?.duration === 1")
            js("""
                window.key = (code,repeat=false) => window.dispatchEvent(new KeyboardEvent('keydown',{code,repeat}));
                document.querySelector('.play-btn').click();
            """)
            wait("players[0].audio?.currentTime > .1 && !players[0].audio.paused")
            time.sleep(1.1)
            assert js("players[0].audio.loop && !players[0].audio.paused")
            js("key('Numpad1',true)")
            assert js("players[0].playing")
            for val in [.5,.1,0,.25,1]:
                js("""
                    const slider = document.querySelector('.vol-slider-horizontal');
                    slider.value = %s;
                    slider.dispatchEvent(new Event('input'));
                    slider.dispatchEvent(new Event('change'));
                """ % val)
                wait("!players[0].saving")
                assert js("players[0].audio.volume") == val
                assert config.load_config()['slots'][0]['volume'] == val
            start_time = time.monotonic()
            js("key('Numpad1')")
            time.sleep(.65)
            assert js("players[0].audio.volume > 0 && players[0].audio.volume < 1")
            wait("players[0].audio.paused && players[0].audio.currentTime === 0")
            print('Foreground fade seconds', time.monotonic()-start_time)
            js("key('Numpad1'); key('NumpadDecimal'); key('Numpad1')")
            wait("players[0].audio.paused && players[8].audio.currentTime > .1")
            js("""for(let i=0;i<60;i++) playTrack(i%2?0:8);
                key('Numpad0'); for(let i=0;i<=75;i++) saveVolumeBackend(0,i/100)""")
            wait("players.every(p=>!p.playing && !p.fadeInt && (!p.audio || p.audio.paused)) && !players[0].saving")
            assert config.load_config()['slots'][0]['volume'] == .75
            js("""fetch(players[0].url).then(r=>r.blob()).then(checkPlayback)
                .then(()=>window.checked=true).catch(()=>window.checked=false)""")
            wait("window.checked === true")
            js("""
              const original = HTMLInputElement.prototype.click;
              HTMLInputElement.prototype.click = function() {
                HTMLInputElement.prototype.click = original;
                const input = this;
                fetch(players[0].url).then(r=>r.blob()).then(blob=>{
                    const data = new DataTransfer();
                    data.items.add(new File([blob], 'test.wav', {type:'audio/wav'}));
                    input.files = data.files;
                    input.dispatchEvent(new Event('change'));
                });
              };
              triggerUpload(2);
            """)
            wait("!!players[2].url && !uploading[2]")
            js("document.querySelector('.progress-slider').value=50; document.querySelector('.progress-slider').dispatchEvent(new Event('change'))")
            wait("Math.abs(players[0].audio.currentTime - .5)<.02")
            js("""key('Numpad1'); key('Numpad1'); key('Numpad0')""")
            wait("!players[8].fadeInt && players[8].audio.paused && !players[8].audio.currentTime")
            for size in [1024, 800, 710, 600, 550, 480, 415]:
                window.resize(size,size)
                time.sleep(.4)
                layout = js("""[innerWidth,innerHeight,...Array.from(document.querySelectorAll('.card:not(.empty-slot)'),c=>[c.scrollWidth-c.clientWidth,c.scrollHeight-c.clientHeight])]""")
                print('layout',layout[:2])
                assert all(x == [0,0] for x in layout[2:]), layout
            for i in range(3,13):
                js(f"playTrack({i})")
                wait(f"players[{i}].audio.currentTime > .05")
                js("stopAll()")
            for i in range(40):
                slot = 8 if i%2 else 0
                js(f"playTrack({slot})")
                wait(f"players[{slot}].audio.currentTime > 0")
                assert js("players.filter(p=>p.audio && !p.audio.paused).length===1")
            js("stopAll()")
            assert js("timers.every(t=>!t) && players.every(p=>!p.fadeInt && (!p.audio || p.audio.paused))")
            print('Desktop playback, loop, fade-stop, switching, keys, stop, volume, decode PASS')
            passed.append(True)
        except Exception:
            traceback.print_exc()
        finally:
            window.destroy()

    try:
        logging.getLogger('werkzeug').setLevel(logging.ERROR)
        tone = subprocess.check_output([
            'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=mono:d=1',
            '-f', 'wav', '-'
        ])
        source = config.DATA_DIR / 'tone.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-i', '-', str(source)], input=tone, check=True)
        with source.open('rb') as f:
            url = fixture.client.post('/api/upload/0', data={'file': (f,'tone.wav')}).json['audio_url']
        for i, ext in enumerate(['aac','aiff','m4a','mp3','ogg','wav','webm','opus','weba','flac'],3):
            path = config.DATA_DIR / ('tone.'+ext)
            if ext != 'wav':
                subprocess.run(['ffmpeg','-v','error','-i', str(source),
                                *(['-f','webm'] if ext=='weba' else []), str(path)], check=True)
            with path.open('rb') as f:
                response = fixture.client.post(f'/api/upload/{i}',data={'file':(f,path.name)})
                assert response.status_code == 200, (ext, response.json)
        with socket.socket() as occupied:
            try:
                occupied.bind((app.HOST, app.PORT))
                occupied.listen()
            except OSError:
                pass  # An existing listener also exercises the conflict.
            with patch.object(webview, 'start', lambda: start(verify)):
                app.main(enable_keys=False)
        assert passed
    finally:
        fixture.doCleanups()


if __name__ == '__main__':
    run()
