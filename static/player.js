
function destroyPlayer(i) {
    if (!players[i]) return;
    players[i].playing = false;
    clearFade(i);
    if (timers[i]) {
        clearInterval(timers[i]);
        timers[i] = null;
    }
    if (players[i].audio) {
        try {
            players[i].audio.pause();
            players[i].audio.src = '';
            players[i].audio.load();
        } catch(e) {}
        players[i].audio = null;
    }
    players[i].curVol = 0;
    dragging[i] = false;
}

const TOTAL_SLOTS = 16;
const FADE_STEP_MS = 50;
const FADE_DURATION_MS = 1500;
const UPLOAD_TIMEOUT_MS = 240000;
let players = new Array(TOTAL_SLOTS).fill(null).map(() => ({
    audio: null, name: null, playing: false, url: null,
    curVol: 0, volFactor: 1.0, fadeInt: null
}));
let timers = new Array(TOTAL_SLOTS).fill(null);
let dragging = new Array(TOTAL_SLOTS).fill(false);
let uploading = new Array(TOTAL_SLOTS).fill(false);
let group = 0;

// ---------- 【空间穿透算法：彻底解决残影与相邻卡片无法选中问题】 ----------
let currentHoverCard = null;
let zoomTimeout = null;

function parseJsonResponse(res) {
    return res.json().catch(() => ({})).then(data => {
        if (!res.ok) {
            throw new Error(data.error || '请求失败');
        }
        return data;
    });
}

function setUploadState(i, active, fileName = '') {
    uploading[i] = active;
    let card = document.querySelector('.card[data-idx="' + i + '"]');
    if (!card) return;

    card.classList.toggle('uploading-slot', active);
    if (!active) return;

    card.innerHTML = '';

    let badge = document.createElement('div');
    badge.className = 'badge';
    let displayNum = i + 1;
    badge.textContent = displayNum < 10 ? '0' + displayNum : displayNum;
    card.appendChild(badge);

    let main = document.createElement('div');
    main.className = 'main';

    let tip = document.createElement('div');
    tip.className = 'track-name-empty upload-tip';
    tip.textContent = fileName ? '上传中：' + fileName : '上传中...';

    main.appendChild(tip);
    card.appendChild(main);
}

function setCardZoom(card, targetScale = 2) {
    if (!card) return;
    
    requestAnimationFrame(() => {
        card.style.pointerEvents = 'auto';
        
        const rect = card.getBoundingClientRect();
        const shift = (pos, size, limit) => {
            const extra = size * (targetScale - 1) / 2;
            return Math.max(extra - pos, Math.min(0, limit - pos - size - extra));
        };
        const deltaX = shift(rect.left, rect.width, innerWidth);
        const deltaY = shift(rect.top, rect.height, innerHeight);
        card.style.setProperty('--zoom-transform', "scale(" + targetScale + ") translate(" + (deltaX / targetScale) + "px, " + (deltaY / targetScale) + "px) translateZ(0)");
        card.classList.add('hover-zoom');
    });
}

function resetCardZoom(card) {
    if (!card) return;
    requestAnimationFrame(() => {
        card.style.pointerEvents = 'none';
        card.classList.remove('hover-zoom');
        card.style.removeProperty('--zoom-transform');
        
        setTimeout(() => {
            card.style.pointerEvents = 'auto';
        }, 150); 
    });
}

function attachZoomEvents(card) {
    card.addEventListener('mouseenter', (e) => {
        if (card.style.pointerEvents === 'none') return;

        if (zoomTimeout) clearTimeout(zoomTimeout);
        
        zoomTimeout = setTimeout(() => {
            currentHoverCard = card;
            setCardZoom(card);
        }, 40); 
    });

    card.addEventListener('mouseleave', () => {
        if (zoomTimeout) {
            clearTimeout(zoomTimeout);
            zoomTimeout = null;
        }
        
        if (currentHoverCard === card) {
            currentHoverCard = null;
            resetCardZoom(card);
        }
    });
}

// ---------- 核心逻辑绑定 ----------
function attachCardEvents(card, i) {
    card.addEventListener('click', (e) => {
        let playBtn = e.target.closest('.play-btn');
        if (playBtn) { togglePlay(i); return; }
        let stopBtn = e.target.closest('.stop-btn');
        if (stopBtn) { stopTrack(i, true); return; }
    });

    card.addEventListener('dblclick', (e) => {
        if (e.target.closest('.play-btn, .stop-btn, .vol-slider-horizontal, .vol-value, .progress-slider, .time-left, .time-right')) {
            return;
        }
        triggerUpload(i); 
    });
}

function notifyPlayer(message) {
    const status = document.getElementById('status');
    status.textContent = message;
    clearTimeout(status.timeout);
    status.timeout = setTimeout(() => { status.textContent = ''; }, 7000);
}

function checkPlayback(file) {
    return new Promise((resolve, reject) => {
        const probe = new Audio();
        const url = URL.createObjectURL(file);
        function finish(ok) {
            clearTimeout(timeout);
            probe.oncanplay = probe.onerror = null;
            probe.removeAttribute('src');
            probe.load();
            URL.revokeObjectURL(url);
            if (ok) resolve();
            else reject(new Error('当前播放器无法解码此文件，请检查音频格式'));
        }
        const timeout = setTimeout(() => finish(false), 20000);
        probe.oncanplay = () => finish(true);
        probe.onerror = () => finish(false);
        probe.src = url;
    });
}

function triggerUpload(i) {
    if (uploading[i]) return;

    let input = document.createElement('input');
    input.type = 'file';
    input.accept = 'audio/*';
    input.style.position = 'fixed';
    input.style.left = '-9999px';
    input.style.top = '-9999px';
    document.body.appendChild(input);

    let cleanupInput = () => {
        if (input.parentNode) {
            input.parentNode.removeChild(input);
        }
    };
    
    input.onchange = () => {
        if (uploading[i] || !input.files || input.files.length === 0) {
            cleanupInput();
            return;
        }
        let file = input.files[0];
        if (file.size >= 300 * 1024 * 1024) {
            notifyPlayer('上传请求不能超过 300 MB');
            cleanupInput();
            return;
        }
        let formData = new FormData();
        formData.append('file', file);

        let controller = new AbortController();
        let timeout = setTimeout(() => controller.abort(), UPLOAD_TIMEOUT_MS);
        setUploadState(i, true, file.name);

        checkPlayback(file)
        .catch(() => { formData.append('convert', 'wav'); })
        .then(() => fetch('/api/upload/' + i, {
            method: 'POST',
            body: formData,
            signal: controller.signal
        }))
        .then(parseJsonResponse)
        .then(data => {
            if (!data.success || !data.audio_url || !data.file_name)
                throw new Error('上传响应异常，请重新打开播放器确认');
            destroyPlayer(i);
            players[i].url = data.audio_url;
            players[i].name = data.file_name;
        })
        .catch(err => {
            console.error(err);
            let message = err.name === 'AbortError' ? '上传超时，请重新选择文件再试。' : err.message;
            notifyPlayer('上传失败：' + message);
        })
        .finally(() => {
            clearTimeout(timeout);
            setUploadState(i, false);
            renderSlotUI(i);
            cleanupInput();
        });
    };
    input.oncancel = cleanupInput;
    input.click();
}

// ---------- UI 渲染 ----------
function renderSlotUI(i) {
    let card = document.querySelector('.card[data-idx="' + i + '"]');
    if (!card) return;
    if (uploading[i]) return;
    
    card.innerHTML = '';
    card.classList.remove('uploading-slot');
    
    if (players[i].playing) {
        card.classList.add('playing-pulse');
    } else {
        card.classList.remove('playing-pulse');
    }
    
    let badge = document.createElement('div');
    badge.className = 'badge';
    let displayNum = i + 1;
    badge.textContent = displayNum < 10 ? '0' + displayNum : displayNum;
    card.appendChild(badge);

    let main = document.createElement('div');
    main.className = 'main';

    if (!players[i].url) {
        card.classList.add('empty-slot');
        let emptyTip = document.createElement('div');
        emptyTip.className = 'track-name-empty';
        emptyTip.textContent = players[i].name ? '文件缺失：' + players[i].name : '双击空白处添加音频';
        emptyTip.title = emptyTip.textContent;
        main.appendChild(emptyTip);
        card.appendChild(main);
        return;
    }

    card.classList.remove('empty-slot');

    let row1 = document.createElement('div');
    row1.className = 'new-row-top';
    let tName = document.createElement('div');
    tName.className = 'track-name';
    let tNameText = document.createElement('span');
    tNameText.className = 'track-name-text';
    tNameText.textContent = players[i].name || '未命名轨道';
    tName.appendChild(tNameText);
    row1.appendChild(tName);

    let row2 = document.createElement('div');
    row2.className = 'new-row-mid';
    
    let tLeft = document.createElement('div');
    tLeft.className = 'time-left';
    tLeft.textContent = '00:00';
    
    let pSlider = document.createElement('input');
    pSlider.type = 'range';
    pSlider.className = 'progress-slider';
    pSlider.min = '0';
    pSlider.max = '100';
    pSlider.step = '0.01';
    pSlider.value = '0';
    
    let tRight = document.createElement('div');
    tRight.className = 'time-right';
    tRight.textContent = '00:00';
    
    row2.appendChild(tLeft);
    row2.appendChild(pSlider);
    row2.appendChild(tRight);

    let row3 = document.createElement('div');
    row3.className = 'new-row-bottom';
    
    let pBtn = document.createElement('button');
    pBtn.className = 'play-btn';
    let sBtn = document.createElement('button');
    sBtn.className = 'stop-btn';
    sBtn.innerHTML = '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16"/></svg>';
    
    let vCtx = document.createElement('div');
    vCtx.className = 'volume-container';
    let vSlider = document.createElement('input');
    vSlider.type = 'range';
    vSlider.className = 'vol-slider-horizontal';
    vSlider.min = '0';
    vSlider.max = '1';
    vSlider.step = '0.01';
    vSlider.value = players[i].volFactor;
    
    let vVal = document.createElement('div');
    vVal.className = 'vol-value';
    vVal.textContent = Math.round(players[i].volFactor * 100) + '%';
    
    vCtx.appendChild(vSlider);
    vCtx.appendChild(vVal);

    row3.appendChild(pBtn);
    row3.appendChild(sBtn);
    row3.appendChild(vCtx);

    main.appendChild(row1);
    main.appendChild(row2);
    main.appendChild(row3);
    card.appendChild(main);

    prepareTrack(i);
    updateCardPulseUI(i);
    updateProgressUI(i);
    tName.title = tNameText.textContent;
    pSlider.setAttribute('aria-label', '播放进度');
    vSlider.setAttribute('aria-label', '音量');
    sBtn.setAttribute('aria-label', '停止');
    requestAnimationFrame(() => measureName(tName));
    updateVolumeFill(i, players[i].volFactor);

    vSlider.addEventListener('input', (e) => {
        let val = parseFloat(e.target.value);
        vVal.textContent = Math.round(val * 100) + '%';
        updateVolumeFill(i, val);
    });
    vSlider.addEventListener('change', (e) => {
        let val = parseFloat(e.target.value);
        updateVolumeFill(i, val);
        vVal.textContent = Math.round(val * 100) + '%';
        saveVolumeBackend(i, val);
    });

    pSlider.addEventListener('pointerdown', () => { dragging[i] = true; });
    pSlider.addEventListener('pointerup', () => { dragging[i] = false; });
    pSlider.addEventListener('lostpointercapture', () => { dragging[i] = false; });
    pSlider.addEventListener('change', (e) => {
        dragging[i] = false;
        if (players[i].audio && Number.isFinite(players[i].audio.duration) && players[i].audio.duration > 0) {
            let pct = parseFloat(e.target.value);
            players[i].audio.currentTime = (pct / 100) * players[i].audio.duration;
        }
    });
    pSlider.addEventListener('pointercancel', () => { dragging[i] = false; });
    pSlider.addEventListener('blur', () => { dragging[i] = false; });
    pSlider.addEventListener('input', (e) => {
        let pct = parseFloat(e.target.value);
        card.style.setProperty('--progress-percentage', pct / 100); 
        if (players[i].audio && Number.isFinite(players[i].audio.duration) && players[i].audio.duration > 0) {
            let cur = (pct / 100) * players[i].audio.duration;
            tLeft.textContent = formatTime(cur);
        }
    });
}

function measureName(name) {
    const text = name.firstElementChild;
    if (!text) return;
    name.classList.remove('scrolling');
    if (text.scrollWidth > name.clientWidth) {
        const seconds = Math.max(8, Math.min(24, text.scrollWidth / 18));
        name.style.setProperty('--name-scroll-duration', seconds + 's');
        name.style.setProperty('--name-visible-width', name.clientWidth + 'px');
        name.classList.add('scrolling');
    }
}

window.addEventListener('resize', () => {
    if (currentHoverCard) resetCardZoom(currentHoverCard);
    currentHoverCard = null;
    document.querySelectorAll('.track-name').forEach(measureName);
});

function togglePlay(i) {
    if (!players[i].url) return;
    if (players[i].playing) {
        stopTrack(i, false);
    } else {
        playTrack(i);
    }
}

// Prepare the same HTML audio element before background shortcuts arrive.
function prepareTrack(i) {
    if (!players[i].audio) {
        players[i].audio = new Audio(players[i].url);
        players[i].audio.loop = true; 
        
        players[i].audio.addEventListener('ended', () => {
            players[i].playing = false;
            renderSlotUI(i);
            updateCardPulseUI(i); 
            if (timers[i]) { clearInterval(timers[i]); timers[i] = null; }
        });
        players[i].audio.addEventListener('loadedmetadata', () => updateProgressUI(i));
        players[i].audio.addEventListener('error', () => {
            players[i].playing = false;
            clearFade(i);
            if (timers[i]) { clearInterval(timers[i]); timers[i] = null; }
            renderSlotUI(i);
            updateCardPulseUI(i);
        });
    }
}

function playTrack(i) {
    if (!players[i].url) return;
    for (let k = 0; k < TOTAL_SLOTS; k++) {
        if (k !== i && players[k].playing) stopTrack(k, true);
    }
    clearFade(i);
    
    prepareTrack(i);
    players[i].playing = true;
    renderSlotUI(i);
    updateCardPulseUI(i); 
    
    players[i].curVol = players[i].volFactor;
    players[i].audio.volume = players[i].volFactor;
    players[i].audio.play().catch(err => {
        console.error(err);
        players[i].playing = false;
        clearFade(i);
        if (timers[i]) { clearInterval(timers[i]); timers[i] = null; }
        renderSlotUI(i);
        updateCardPulseUI(i);
    });

    if (timers[i]) clearInterval(timers[i]);
    timers[i] = setInterval(() => { updateProgressUI(i); }, 200);
}

function clearFade(i) {
    const p = players[i];
    if (!p.fadeTick) return;
    clearInterval(p.fadeInt);
    clearTimeout(p.fadeEnd);
    p.fadeEnd = null;
    p.audio.removeEventListener('timeupdate', p.fadeTick);
    document.removeEventListener('visibilitychange', p.fadeTick);
    p.fadeTick = p.fadeInt = null;
}

function stopTrack(i, immediate = false) {
    const p = players[i];
    const audio = p.audio;
    if (!p.url || !audio) return;
    const start = performance.now();
    const startVol = p.curVol;
    clearFade(i);
    p.playing = false;
    renderSlotUI(i);
    updateCardPulseUI(i);
    clearInterval(timers[i]);
    timers[i] = null;

    function finish() {
        clearFade(i);
        p.curVol = audio.volume = 0;
        audio.pause();
        audio.currentTime = 0;
        dragging[i] = false;
        updateProgressUI(i);
    }
    if (immediate) return finish();

    // Use elapsed time, not a count of callbacks. Media events keep the
    // fade moving when a background WebView slows its JavaScript timers.
    function tick() {
        if (p.fadeTick !== tick || p.audio !== audio) return;
        const fraction = (performance.now() - start) / FADE_DURATION_MS;
        if (fraction >= 1) return finish();
        p.curVol = audio.volume = startVol * (1 - fraction);
    }
    // Schedule the last update independently of the 50 ms volume steps.
    function endFade() {
        if (p.fadeTick !== tick || p.audio !== audio) return;
        const remaining = FADE_DURATION_MS - (performance.now() - start);
        if (remaining <= 0) return finish();
        p.fadeEnd = setTimeout(endFade, Math.ceil(remaining));
    }
    p.fadeTick = tick;
    p.fadeInt = setInterval(tick, FADE_STEP_MS);
    audio.addEventListener('timeupdate', tick);
    document.addEventListener('visibilitychange', tick);
    endFade();
}

function stopAll() {
    for (let i = 0; i < TOTAL_SLOTS; i++) {
        if (players[i].playing) stopTrack(i, true);
    }
}

function updateCardPulseUI(i) {
    const card = document.querySelector('.card[data-idx="' + i + '"]');
    card.classList.toggle('playing-pulse', players[i].playing);
    const pBtn = card.querySelector('.play-btn');
    if (!pBtn) return;
    pBtn.setAttribute('aria-label', players[i].playing ? '淡出停止' : '播放');
    if (players[i].playing) {
        pBtn.className = 'play-btn playing';
        pBtn.innerHTML = '<svg viewBox="0 0 24 24"><path d="M3 5v14l12-7zM17 5h4v14h-4z"/></svg>';
    } else {
        pBtn.className = 'play-btn';
        pBtn.innerHTML = '<svg viewBox="0 0 24 24"><polygon points="5,3 19,12 5,21"/></svg>';
    }
    
}

function updateProgressUI(i) {
    if (dragging[i] || !players[i].audio) return;
    let card = document.querySelector('.card[data-idx="' + i + '"]');
    if (!card) return;
    let pSlider = card.querySelector('.progress-slider');
    let tLeft = card.querySelector('.time-left');
    let tRight = card.querySelector('.time-right');
    if (!pSlider || !tLeft || !tRight) return;

    let cur = players[i].audio.currentTime;
    let dur = Number.isFinite(players[i].audio.duration) ? players[i].audio.duration : 0;
    let ratio = dur > 0 ? (cur / dur) : 0;
    
    pSlider.value = ratio * 100;
    tLeft.textContent = formatTime(cur);
    tRight.textContent = formatTime(dur);
    
    card.style.setProperty('--progress-percentage', ratio); 
}

function updateVolumeFill(i, val) {
    players[i].volFactor = val;
    if (players[i].audio && players[i].playing && !players[i].fadeInt) {
        players[i].curVol = val;
        players[i].audio.volume = val;
    }
    let card = document.querySelector('.card[data-idx="' + i + '"]');
    if (card) {
        card.style.setProperty('--vol-percentage', val); 
    }
}

async function saveVolumeBackend(i, val) {
    const p = players[i];
    p.pendingVolume = val;
    if (p.saving) return;
    p.saving = true;
    while (p.pendingVolume !== undefined) {
        const volume = p.pendingVolume;
        p.pendingVolume = undefined;
        try {
            const result = await fetch('/api/volume/' + i, {
                method: 'PUT', keepalive: true,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ volume })
            }).then(parseJsonResponse);
            if (!result.success) throw new Error();
        } catch {
            if (p.pendingVolume === undefined)
                notifyPlayer('第 ' + (i + 1) + ' 格音量未保存，请重新调整');
        }
    }
    p.saving = false;
}

function formatTime(secs) {
    if (!Number.isFinite(secs) || secs < 0) return '00:00';
    let m = Math.floor(secs / 60);
    let s = Math.floor(secs % 60);
    return (m < 10 ? '0' + m : m) + ':' + (s < 10 ? '0' + s : s);
}

function initApp() {
    for (let i = 0; i < TOTAL_SLOTS; i++) {
        let card = document.querySelector('.card[data-idx="' + i + '"]');
        if (!card) continue;
        
        let url = card.getAttribute('data-url');
        let name = card.getAttribute('data-name');
        let vol = parseFloat(card.getAttribute('data-vol') || '1.0');
        
        players[i].url = (url && url !== 'None' && url !== '') ? url : null;
        players[i].name = (name && name !== 'None' && name !== '') ? name : null;
        players[i].volFactor = vol;

        renderSlotUI(i);
        attachCardEvents(card, i);
        attachZoomEvents(card);
    }
    updateGroupHighlight();
}

function updateGroupHighlight() {
    for (let i = 0; i < TOTAL_SLOTS; i++) {
        let card = document.querySelector('.card[data-idx="' + i + '"]');
        if (!card) continue;
        let active = (group === 0 && i < 8) || (group === 1 && i >= 8);
        if (active) card.classList.add('active-group');
        else card.classList.remove('active-group');
    }
}

function getNumpadShortcut(e) {
    let match = e.code && e.code.match(/^Numpad([0-9])$/);
    if (match) return match[1];
    if (e.code === 'NumpadDecimal') return 'decimal';

    if (e.location !== KeyboardEvent.DOM_KEY_LOCATION_NUMPAD) return null;

    const numLockOffKeys = {
        End: '1',
        ArrowDown: '2',
        PageDown: '3',
        ArrowLeft: '4',
        Clear: '5',
        ArrowRight: '6',
        Home: '7',
        ArrowUp: '8',
        PageUp: '9',
        Insert: '0',
        Delete: 'decimal'
    };

    return numLockOffKeys[e.key] || null;
}

function toggleGroup() {
    group = group === 0 ? 1 : 0;
    updateGroupHighlight();
}

function runShortcut(key) {
    if (key === 'decimal') toggleGroup();
    else if (key === '0') {
        stopAll();
        // A fading track has already cleared its playing flag.
        players.forEach((p, i) => { if (p.fadeInt) stopTrack(i, true); });
    }
    else if (/^[1-8]$/.test(key)) togglePlay(group * 8 + Number(key) - 1);
}

window.desktopKeypad = (kind, value) => {
    if (kind === 'key') {
        runShortcut(value);
        return;
    }
    const badge = document.getElementById('keypad');
    const labels = {
        on: '9 · 全局开', off: '9 · 全局关', conflict: '按键冲突 · 9 重试',
        permission: '请授权辅助功能后重启', unavailable: '仅前台 · 全局键不可用'
    };
    badge.textContent = labels[value] || '';
    badge.dataset.state = value;
    badge.hidden = false;
};

function bindKeys() {
    window.addEventListener('keydown', (e) => {
        const shortcut = getNumpadShortcut(e);
        if (!shortcut || e.isComposing || e.altKey || e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        if (e.repeat) return;
        if (e.target?.matches?.('input[type="range"]')) e.target.blur();
        // Registered system shortcuts are consumed before this listener.
        if (shortcut === '9') notifyPlayer('全局控制未就绪，请检查快捷键冲突');
        else runShortcut(shortcut);
    });
}

document.addEventListener('DOMContentLoaded', () => {
    initApp();
    bindKeys();
});
