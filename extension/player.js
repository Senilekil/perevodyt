(() => {
  'use strict';
  const markup = `
<style>
:host{all:initial;position:absolute;top:12px;left:12px;z-index:59;display:block;transition:opacity .16s;pointer-events:auto;color:#f6fafb;font:500 14px/1.35 "Segoe UI",Arial,sans-serif;direction:ltr}
:host([hidden]),[hidden]{display:none!important}
:host([quiet]:not(:hover):not(:focus-within)){opacity:0;pointer-events:none}
section{background:rgba(16,21,30,.96);border:1px solid #ffffff20;border-radius:14px;box-shadow:0 3px 20px #0004;padding:6px;max-width:min(325px,80vw)}
header,button,label{display:flex;align-items:center;gap:8px}
header{gap:4px}button{border:none;background:none;color:inherit;font:inherit;cursor:pointer;min-height:32px;padding:5px 10px;border-radius:9px;white-space:nowrap}button:hover{background:#ffffff18}
button:focus-visible,input:focus-visible{outline:2px solid #7cf2cc}button:disabled{opacity:.72;cursor:default}
svg{width:18px;height:18px;color:#7cf2cc;flex:none}
#action{font-weight:600;flex:1}
#extra{padding:5px 8px}#stop{color:#ffb49a;font-size:13px}
#note{padding:4px 10px 6px;font-size:12px;line-height:1.45;color:#d4dce6;max-width:275px;overflow-wrap:anywhere}
progress{display:block;width:calc(100% - 20px);height:4px;margin:6px 10px 4px;accent-color:#7cf2cc}
#mix{border-top:1px solid #ffffff24;margin:6px 6px 0;padding:8px 4px}
label{font-size:13px;justify-content:space-between;min-height:30px}
input{width:105px;accent-color:#7cf2cc;cursor:pointer}
output{min-width:36px;text-align:right;font-variant-numeric:tabular-nums}
</style>
<section aria-label="Perevodyt">
<header>
<button id="action"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4"/></svg><span id="title">Перевести</span></button>
<button id="stop" hidden>Отмена</button>
<button id="extra" aria-label="Громкость" title="Громкость" aria-expanded="false" hidden><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M2 7h3m5 0h12M2 17h12m5 0h3"/><circle cx="7.5" cy="7" r="2.5"/><circle cx="16.5" cy="17" r="2.5"/></svg></button>
</header>
<progress id="progress" max="100" hidden></progress><div id="note" role="status" hidden></div>
<div id="mix" hidden>
<label>Оригинал<input type="range" min="0" max="100" id="source"><output id="sourceVal"></output></label>
<label>Перевод<input type="range" min="0" max="100" id="voice"><output id="voiceVal"></output></label>
</div>
</section>`;

  // Only this constant is eligible for the content script's Trusted Types policy.
  const staticUI = globalThis.trustedTypes
    ? trustedTypes.createPolicy('perevod-static', {createHTML: () => markup}).createHTML(markup)
    : markup;
  const prefs = {source: 18, voice: 100};
  chrome.storage.local.get(prefs).then(saved => Object.assign(prefs, saved)).catch(() => {});
  const currentID = () => location.pathname === '/watch' ? new URLSearchParams(location.search).get('v') : null;

  function remaining(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return 'оцениваю время…';
    const total = Math.max(1, Math.ceil(seconds));
    const pad = n => String(n).padStart(2, '0');
    const minutes = Math.floor(total / 60);
    const clock = minutes < 60 ? minutes : Math.floor(minutes / 60) + ':' + pad(minutes % 60);
    return 'осталось ≈ ' + clock + ':' + pad(total % 60);
  }

  // Запрос принадлежит вкладке и ролику. YouTube может заменить элемент video
  // без смены URL, а на сервере в это время могут идти задания из других вкладок.
  let selection = null;
  function mount(id, player, video) {
    const host = document.createElement('div');
    host.id = 'perevod-panel';
    const root = host.attachShadow({mode: 'open'});
    // Only static extension markup. Messages from the local program are always plain text.
    const template = document.createElement('template');
    template.innerHTML = staticUI;
    root.append(template.content.cloneNode(true));
    const ui = Object.fromEntries([...root.querySelectorAll('[id]')].map(e => [e.id, e]));
    const lifecycle = new AbortController();
    const listen = (element, name, fn) => element.addEventListener(name, fn, {signal: lifecycle.signal});
    for (const event of ['pointerdown','mousedown','mouseup','click','dblclick','keydown','keyup','touchstart']) {
      listen(host, event, e => e.stopPropagation());
    }
    player.append(host);

    const audio = new Audio();
    audio.preload = 'auto';
    let ticket = 0, closed = false, poll, port, url, hovering = false, hideTimer;
    let enabled = false, loaded = false, waiting = false, busy = false, ducked = false;
    let original = video.volume, expected = null, readyAt = 0;
    let action = start;
    const ad = () => player.classList.contains('ad-showing') || player.classList.contains('ad-interrupting');
    const valid = () => !closed && currentID() === id && video.isConnected;
    const selected = () => selection?.id === id;
    const active = () => valid() && !ad() && enabled && loaded;
    function visibility() {
      host.hidden = ad();
      host.toggleAttribute('quiet', !video.paused && !hovering && !busy && ui.mix.hidden && Date.now() > readyAt);
    }
    function reveal() {
      hovering = true;
      clearTimeout(hideTimer);
      hideTimer = setTimeout(() => { hovering = false; visibility(); }, 2600);
      visibility();
    }
    listen(player, 'pointermove', reveal);
    listen(player, 'pointerenter', reveal);
    listen(player, 'pointerleave', () => { hovering = false; visibility(); });
    function panel(title, note, onPress, percent = null, cancel = false) {
      ui.title.textContent = title;
      ui.action.title = enabled ? 'Выключить перевод' : title;
      ui.action.disabled = !onPress;
      action = onPress;
      ui.note.textContent = note || '';
      ui.note.hidden = !note;
      ui.stop.hidden = !cancel;
      ui.progress.hidden = percent == null;
      if (percent != null) ui.progress.value = percent;
      ui.extra.hidden = !loaded;
      if (!loaded) mix(false);
      busy = cancel;
      visibility();
    }
    function mix(open) {
      ui.mix.hidden = !open;
      ui.extra.setAttribute('aria-expanded', String(open));
      visibility();
    }
    // Страница видит DOM панели, но не должна запускать задания через .click().
    const userEvent = (element, event, fn) => listen(element, event, e => {
      if (e.isTrusted && valid() && !ad()) fn();
    });
    userEvent(ui.extra, 'click', () => mix(ui.mix.hidden));
    userEvent(ui.action, 'click', () => action?.());
    userEvent(ui.stop, 'click', () => { if (busy) status('DELETE'); });
    function sliders() {
      for (const key of ['source', 'voice']) {
        ui[key].value = prefs[key];
        ui[key + 'Val'].value = prefs[key] + '%';
      }
    }
    for (const key of ['source', 'voice']) {
      userEvent(ui[key], 'input', () => { prefs[key] = Number(ui[key].value); sliders(); volume(); });
      userEvent(ui[key], 'change', () => chrome.storage.local.set(prefs).catch(() => {}));
    }

    function canPlay() {
      return active() && !video.paused && !video.ended && !waiting && !video.seeking &&
        video.readyState >= 3 && video.currentTime < audio.duration;
    }
    function volume() {
      audio.volume = prefs.voice / 100;
      audio.muted = video.muted;
      if (canPlay() && !audio.ended) {
        if (!ducked) original = video.volume;
        ducked = true;
        expected = original * prefs.source / 100;
        if (video.volume !== expected) video.volume = expected;
      } else if (ducked) {
        ducked = false;
        expected = null;
        video.volume = original;
      }
    }
    listen(video, 'volumechange', () => {
      audio.muted = video.muted;
      if (ducked && Math.abs(video.volume - expected) > 0.011) {
        original = video.volume;
        volume();
      }
    });
    function sync(force = false) {
      visibility();
      if (selected() && selection.holdPause && valid() && !ad()) {
        if (!video.paused) video.pause();
        if (loaded) selection.holdPause = false;
      }
      if (!canPlay()) {
        audio.pause();
        volume();
        return;
      }
      const t = video.currentTime;
      if (audio.playbackRate !== video.playbackRate) audio.playbackRate = video.playbackRate;
      if (force || audio.paused || Math.abs(audio.currentTime - t) > 0.22) audio.currentTime = t;
      volume();
      if (audio.paused) {
        audio.play().catch(err => {
          if (err.name === 'AbortError' || !active()) return;
          enabled = false;
          selection = null;
          volume();
          panel('Включить перевод', 'Браузер приостановил озвучку. Нажми, чтобы продолжить.', toggle);
        });
      }
    }
    for (const event of ['playing','canplay','seeked','play']) {
      listen(video, event, () => { waiting = false; sync(true); });
    }
    for (const event of ['waiting','seeking','emptied']) {
      listen(video, event, () => { waiting = true; sync(); });
    }
    for (const event of ['pause','ended','ratechange','timeupdate']) listen(video, event, () => sync());
    const ads = new MutationObserver(() => sync());
    ads.observe(player, {attributes: true, attributeFilter: ['class']});
    function toggle() {
      enabled = !enabled;
      selection = enabled ? {id, holdPause: false} : null;
      panel(enabled ? (video.paused ? 'Готово' : 'Перевод включён') : 'Включить перевод', '', toggle);
      sync(true);
    }
    function dropTrack() {
      if (port) { port.disconnect(); port = null; }
      loaded = enabled = false;
      audio.pause();
      volume();
      if (url) {
        audio.removeAttribute('src');
        audio.load();
        URL.revokeObjectURL(url);
        url = null;
      }
    }
    function failed() {
      if (!valid()) return;
      selection = null;
      dropTrack();
      panel('Повторить', 'Не удалось открыть озвучку. Проверь, запущена ли программа.', () => prepare('GET'));
    }
    listen(audio, 'error', () => { if (url) failed(); });
    listen(audio, 'loadedmetadata', () => {
      if (!valid() || !url) return;
      loaded = enabled = true;
      sliders();
      readyAt = Date.now() + 5000;
      if (selection?.holdPause || video.paused) panel('Готово', 'Нажми ▶ в плеере, чтобы начать просмотр.', toggle);
      else panel('Перевод включён', '', toggle);
      sync(true);
    });
    listen(video, 'playing', () => {
      if (active() && !video.paused) panel('Перевод включён', '', toggle);
    });
    function load() {
      panel('Загружаю дорожку…', '', null);
      const chunks = [];
      try { port = chrome.runtime.connect({name: 'track'}); }
      catch { return failed(); }
      const channel = port;
      channel.onDisconnect.addListener(() => {
        if (port === channel) { port = null; failed(); }
      });
      channel.onMessage.addListener(msg => {
        if (!valid() || port !== channel) return;
        if (msg.error) return failed();
        if (msg.done) {
          port = null;
          channel.disconnect();
          if (!chunks.length) return failed();
          url = URL.createObjectURL(new Blob(chunks, {type: 'audio/mp4'}));
          chunks.length = 0;
          audio.src = url;
          return;
        }
        const data = atob(msg.bytes);
        const part = new Uint8Array(data.length);
        for (let i = 0; i < part.length; i++) part[i] = data.charCodeAt(i);
        chunks.push(part);
      });
      try { channel.postMessage(id); }
      catch { failed(); }
    }

    function start() { prepare('POST'); }
    function prepare(method) {
      selection = {id, holdPause: true};
      sync();
      if (method) status(method);
      else load();
    }
    async function status(method) {
      const nonce = ++ticket;
      clearTimeout(poll);
      if (method === 'DELETE') selection = null;
      if (method !== 'GET') panel(method === 'POST' ? 'Запускаю…' : 'Отменяю…', '', null);
      else if (selected() && !busy) panel('Проверяю перевод…', '', null);
      let job;
      try { job = await chrome.runtime.sendMessage({id, method}); }
      catch { job = {state: 'offline', message: 'Обнови вкладку и проверь, запущена ли программа.'}; }
      if (!valid() || nonce !== ticket) return;
      const requested = selected();
      switch (job?.state) {
        case 'ready':
          if (requested) load();
          else panel('Включить перевод', '', () => prepare());
          break;
        case 'queued':
        case 'running': {
          const pct = Math.max(0, Math.min(99, Math.round(job.progress || 0)));
          const queued = job.state === 'queued';
          const note = queued ? job.message : [job.message, remaining(job.eta_seconds)].filter(Boolean).join(' · ');
          panel((queued ? 'В очереди' : 'Перевод') + ' · ' + pct + '%', note, null, pct, true);
          poll = setTimeout(() => status('GET'), 1800);
          break;
        }
        case 'offline':
        case 'error':
          selection = null;
          if (method === 'DELETE') panel('Повторить отмену', job.message, () => status('DELETE'));
          else if (method === 'GET' && !requested) panel('Перевести', '', start);
          else if (method === 'GET' && job.state === 'offline') panel('Повторить', job.message, () => prepare('GET'));
          else panel('Повторить', job.message || 'Ошибка перевода', start);
          break;
        default:
          selection = null;
          panel('Перевести', '', start);
      }
    }
    if (selected()) sync();
    else panel('Перевести', '', start);
    status('GET');
    return {id, video, player, host, destroy() {
      if (selected() && loaded && video.paused && !ad()) selection.holdPause = true;
      closed = true;
      ++ticket;
      clearTimeout(poll); clearTimeout(hideTimer);
      lifecycle.abort();
      ads.disconnect();
      dropTrack();
      host.remove();
    }};
  }

  let session;
  function refresh() {
    const id = currentID();
    if (selection?.id !== id || !chrome.runtime.id) selection = null;
    const player = document.getElementById('movie_player');
    const video = player?.querySelector('video.html5-main-video') || player?.querySelector('video');
    if (session && (session.id !== id || session.video !== video || session.player !== player || !chrome.runtime.id)) {
      session.destroy();
      session = null;
    }
    if (!chrome.runtime.id || !video || !/^[\w-]{11}$/.test(id)) return;
    if (!session) session = mount(id, player, video);
    if (!session.host.isConnected) player.append(session.host);
  }
  window.addEventListener('yt-navigate-finish', refresh);
  window.addEventListener('popstate', refresh);
  window.addEventListener('pageshow', refresh);
  window.addEventListener('pagehide', () => { selection = null; session?.destroy(); session = null; });
  setInterval(refresh, 800);
  refresh();
})();
