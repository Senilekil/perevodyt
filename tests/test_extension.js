// Node.js 20+. Проверяем реальные скрипты в отдельных контекстах с имитацией API Chrome,
// DOM и локального HTTP. Декодер, системные уведомления и сайт проверяются отдельно.
'use strict';
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {test} = require('node:test');
const {setMaxListeners} = require('node:events');
const {setImmediate: flush} = require('node:timers/promises');
const {resolveObjectURL} = require('node:buffer');
const manifest = require('../extension/manifest.json');

function run(name, context) {
  const filename = path.resolve(__dirname, '../extension', name + '.js');
  vm.runInNewContext(fs.readFileSync(filename, 'utf8'), context, {filename});
}

class Signal {
  listeners = new Set();
  addListener(fn) { this.listeners.add(fn); }
  removeListener(fn) { this.listeners.delete(fn); }
  emit(...params) { for (const fn of this.listeners) fn(...params); }
}

class DomNode extends EventTarget {
  hidden = false;
  isConnected = true;
  constructor(id) { super(); this.id = id; }
  addEventListener(name, fn, options) {
    // Один сигнал на всю панель, включая события видео и ползунков.
    if (options?.signal) setMaxListeners(48, options.signal);
    super.addEventListener(name, fn, options);
  }
  trigger(name, trusted = true) {
    const event = new Event(name);
    Object.defineProperty(event, 'isTrusted', {value: trusted});
    this.dispatchEvent(event);
  }
  setAttribute() {}
  removeAttribute() {}
  toggleAttribute() {}
  remove() { this.isConnected = false; }
}

class Media extends DomNode {
  paused = true;
  volume = 1;
  currentTime = 0;
  readyState = 4;
  duration = 100;
  playbackRate = 1;
  set src(value) { this.url = value; queueMicrotask(() => this.trigger('loadedmetadata')); }
  async play() { this.paused = false; this.trigger('play'); }
  pause() { if (!this.paused) { this.paused = true; this.trigger('pause'); } }
  load() {}
}

const id = 'AAAAAAAAAAA';
const sampleBytes = Buffer.alloc(500000);
for (let i = 0; i < sampleBytes.length; i++) sampleBytes[i] = i % 251;

async function openTab(state = 'idle', instance = {isolated: false}) {
  const tab = {
    sender: {url: 'https://www.youtube.com/watch?v=' + id, id: 'local', frameId: 0},
    ui: {}, video: new Media(), window: new DomNode(), ads: false,
    requests: [], notifications: [], alarms: new Set(),
    job: {state, message: 'Обработка', progress: 30, eta_seconds: null},
    track: '/v1/audio/' + 'a'.repeat(32) + '.m4a'
  };
  const fetch = async (url, options) => {
    if (url === 'chrome-extension://local/instance.json') return Response.json(instance);
    tab.requests.push({url, ...options});
    if (tab.offline) throw new Error('offline');
    if (url.includes('/audio/')) return new Response(sampleBytes);
    if (options.method === 'POST' && tab.job.state !== 'ready') tab.job.state = 'running';
    if (options.method === 'DELETE') tab.job.state = 'cancelled';
    return Response.json({...tab.job, audio: tab.job.state === 'ready' ? tab.track : undefined});
  };
  const runtime = tab.runtime = {
    id: 'local', onMessage: new Signal(), onConnect: new Signal(),
    getManifest: () => manifest,
    getURL: name => 'chrome-extension://local/' + name,
    sendMessage(msg) { return new Promise(resolve => runtime.onMessage.emit(msg, {...tab.sender}, resolve)); },
    connect({name}) {
      const pair = () => ({name, sender: {...tab.sender}, onMessage: new Signal(), onDisconnect: new Signal()});
      const a = pair(), b = pair();
      a.postMessage = m => b.onMessage.emit(m);
      b.postMessage = m => a.onMessage.emit(m);
      a.disconnect = () => b.onDisconnect.emit();
      b.disconnect = () => a.onDisconnect.emit();
      runtime.onConnect.emit(b);
      return a;
    }
  };
  function storage() {
    const data = {};
    return {
      async get(k) { return typeof k === 'object' ? {...k, ...data} : {[k]: data[k]}; },
      async set(x) { Object.assign(data, x); },
      async remove(k) { delete data[k]; }
    };
  }
  const chrome = {
    runtime, storage: {session: storage(), local: storage()},
    notifications: {async create(key, opts) { tab.notifications.push({key, ...opts}); }},
    alarms: {onAlarm: new Signal(), async create(k) { tab.alarms.add(k); }, async clear(k) { tab.alarms.delete(k); }}
  };
  tab.wakeWorker = () => {
    for (const name of tab.alarms) chrome.alarms.onAlarm.emit({name});
    return flush();
  };
  const player = {
    classList: {contains: name => tab.ads === name},
    append(node) { tab.panel = node; node.isConnected = true; },
    querySelector() { return tab.video; },
    addEventListener() {}
  };
  class Element extends DomNode {
    attachShadow() { return this; }
    set innerHTML(markup) {
      for (const [,key] of String(markup).matchAll(/id="(\w+)"/g)) tab.ui[key] = new DomNode(key);
      this.content = {cloneNode() {}};
    }
    append() {}
    querySelectorAll() { return Object.values(tab.ui); }
  }
  const location = new URL(tab.sender.url);
  tab.navigate = async url => {
    location.href = tab.sender.url = url;
    tab.window.trigger('yt-navigate-finish');
    await flush();
  };
  const timers = new Set();
  tab.poll = async () => {
    for (const callback of [...timers]) { timers.delete(callback); callback(); }
    await flush();
  };
  run('worker', {chrome, fetch, btoa, URL, AbortSignal, AbortController});
  run('player', {
    chrome, window: tab.window, location, URL, URLSearchParams, atob, Blob, AbortController, queueMicrotask,
    document: {createElement: tag => new Element(tag), getElementById: () => player},
    Audio: class extends Media { constructor() { super(); tab.audio = this; } },
    MutationObserver: class {
      constructor(fn) { tab.mutation = fn; }
      observe() {}
      disconnect() {}
    },
    setTimeout(fn) { timers.add(fn); return fn; }, clearTimeout(fn) { timers.delete(fn); }, setInterval() {}
  });
  await flush();
  return tab;
}

test('Изолированное расширение запрашивает задания и звук только у второй службы', async () => {
  const tab = await openTab('ready', {isolated: true});
  tab.ui.action.trigger('click');
  await flush();
  assert(tab.requests.some(r => r.url.includes('/audio/')));
  assert(tab.requests.every(r => r.url.startsWith('http://127.0.0.1:17850/v1/')));
});

test('Некорректная конфигурация не отправляет запросов на стандартный порт', async () => {
  for (const settings of [{isolated: 'true'}, {}, {isolated: false, port: 80}]) {
    const tab = await openTab('idle', settings);
    tab.ui.action.trigger('click');
    await flush();
    assert.equal(tab.requests.length, 0);
    assert.match(tab.ui.note.textContent, /instance.json/);
  }
});

async function translated() {
  const tab = await openTab();
  tab.ui.action.trigger('click');
  await flush();
  tab.job.state = 'ready';
  await tab.poll();
  return tab;
}

test('Перевод по нажатию, отмена и повторная подготовка без автозапуска', async () => {
  const tab = await openTab();
  const {ui, video, audio} = tab;
  assert.equal(ui.title.textContent, 'Перевести');
  await video.play();
  ui.action.trigger('click');
  await flush();
  assert(video.paused);
  assert.equal(tab.requests.at(-1).method, 'POST');
  assert.equal(tab.requests.at(-1).headers['X-Perevod'], '1');
  assert.equal(ui.stop.hidden, false);
  ui.stop.trigger('click');
  await flush();
  assert.equal(tab.job.state, 'cancelled');
  assert.equal(tab.alarms.size, 0);
  ui.action.trigger('click');
  await flush();
  tab.job.state = 'ready';
  await tab.poll();
  assert.equal(ui.title.textContent, 'Готово');
  assert(video.paused && audio.paused);
  assert.equal(tab.notifications.length, 1);
  const bytes = await resolveObjectURL(audio.url).arrayBuffer();
  assert.deepEqual(Buffer.from(bytes), sampleBytes);
  tab.window.trigger('pagehide');
});

test('Пауза, буферизация, перемотка, скорость, реклама, микшер и выход со страницы', async () => {
  const tab = await translated();
  const {ui, video, audio} = tab;
  await video.play();
  assert(!audio.paused);
  assert.equal(video.volume, 0.18);
  video.playbackRate = 1.5;
  video.currentTime = 19;
  video.trigger('seeking');
  assert(audio.paused);
  video.trigger('seeked');
  assert.equal(audio.currentTime, 19);
  assert.equal(audio.playbackRate, 1.5);
  video.trigger('waiting');
  assert(audio.paused);
  video.trigger('playing');
  assert(!audio.paused);
  video.pause();
  assert(audio.paused);
  assert.equal(video.volume, 1);
  await video.play();
  tab.ads = 'ad-showing';
  tab.mutation();
  assert(audio.paused);
  assert.equal(video.volume, 1);
  tab.ads = false;
  tab.mutation();
  await flush();
  assert(!audio.paused);
  assert.equal(video.volume, .18);
  ui.source.value = '42';
  ui.source.trigger('input');
  assert.equal(video.volume, .42);
  ui.voice.value = '58';
  ui.voice.trigger('input');
  assert.equal(audio.volume, .58);
  ui.action.trigger('click');
  assert(audio.paused);
  assert.equal(video.volume, 1);
  ui.action.trigger('click');
  assert(!audio.paused);
  tab.panel.isConnected = false;
  tab.window.trigger('yt-navigate-finish');
  assert(tab.panel.isConnected);
  await tab.navigate('https://www.youtube.com/');
  assert(audio.paused);
  assert.equal(video.volume, 1);
  assert.equal(resolveObjectURL(audio.url), undefined);
});

test('Показывает этап и оценку остатка, не округляет незаконченный перевод до 100%', async () => {
  const tab = await openTab('running');
  assert.match(tab.ui.note.textContent, /Обработка/);
  assert.match(tab.ui.note.textContent, /оцениваю время/i);
  Object.assign(tab.job, {eta_seconds: 91, progress: 99.9, message: 'Синтез речи'});
  await tab.poll();
  assert.match(tab.ui.note.textContent, /Синтез речи.*≈ 1:31/);
  assert.match(tab.ui.title.textContent, /99%/);
  assert.equal(tab.ui.progress.value, 99);
  tab.job.eta_seconds = 3621;
  await tab.poll();
  assert.match(tab.ui.note.textContent, /≈ 1:00:21/);
  tab.job.eta_seconds = 7.3;
  await tab.poll();
  assert.match(tab.ui.note.textContent, /≈ 0:08/);
});

test('Одно уведомление после закрытия вкладки и восстановления связи', async () => {
  const tab = await openTab();
  tab.ui.action.trigger('click');
  await flush();
  tab.window.trigger('pagehide');
  tab.job.state = 'ready';
  tab.offline = true;
  await tab.wakeWorker();
  assert.equal(tab.notifications.length, 0);
  tab.offline = false;
  await Promise.all([tab.wakeWorker(), tab.wakeWorker()]);
  assert.equal(tab.alarms.size, 0);
  assert.equal(tab.notifications.length, 1);
  assert.equal(tab.notifications[0].title, 'Перевод готов');
});

test('Скрипт страницы не может запустить или отменить обработку программным кликом', async () => {
  const tab = await openTab();
  await tab.video.play();
  tab.ui.action.trigger('click', false);
  await flush();
  assert.equal(tab.job.state, 'idle');
  assert(!tab.video.paused);
  tab.ui.action.trigger('click');
  await flush();
  tab.ui.stop.trigger('click', false);
  await flush();
  assert.equal(tab.job.state, 'running');
});

test('Worker принимает только ID текущего видео из верхней вкладки YouTube', async () => {
  const tab = await openTab();
  const other = 'BBBBBBBBBBB';
  const before = tab.requests.length;
  for (const [sender, videoID, method] of [
    [{id: 'foreign'}, id, 'POST'],
    [{frameId: 7}, id, 'POST'],
    [{url: 'https://www.youtube.com.example.org/watch?v=' + id}, id, 'POST'],
    [{url: 'https://www.youtube.com/?v=' + id}, id, 'POST'],
    [{}, other, 'DELETE'],
    [{}, [id], 'POST'],
    [{}, id, 'PUT']
  ]) {
    tab.runtime.onMessage.emit({id: videoID, method}, {...tab.sender, ...sender}, () => {});
  }
  tab.runtime.connect({name: 'track'}).postMessage(tab.track);
  await flush();
  assert.equal(tab.requests.length, before);
});

test('Токен кэша остаётся в worker, при повторном открытии используется актуальная дорожка', async () => {
  const tab = await openTab('ready');
  const job = await tab.runtime.sendMessage({id, method: 'GET'});
  assert.equal(job.state, 'ready');
  assert(!JSON.stringify(job).includes(tab.track));
  tab.track = '/v1/audio/' + 'b'.repeat(32) + '.m4a';
  await tab.video.play();
  tab.ui.action.trigger('click');
  await flush();
  assert.equal(tab.ui.title.textContent, 'Готово');
  assert(tab.video.paused && tab.audio.paused);
  const last = tab.requests.at(-1);
  assert.equal(last.url, 'http://127.0.0.1:17849' + tab.track);
  assert.equal(last.headers['X-Perevod'], '1');
  for (const request of tab.requests) {
    assert.equal(request.credentials, 'omit');
    assert.equal(request.redirect, 'error');
    assert.notEqual(request.method, 'POST');
  }
  tab.window.trigger('pagehide');
});

test('Неверный путь дорожки не передаётся в fetch', async () => {
  const tab = await openTab();
  tab.track = '/v1/audio/not-a-token.m4a';
  tab.ui.action.trigger('click');
  await flush();
  tab.job.state = 'ready';
  await tab.poll();
  assert(!tab.requests.some(r => r.url.includes('/audio/')));
  assert.equal(tab.ui.title.textContent, 'Повторить');
});

test('Пауза держится весь перевод, но снимается после отмены и ошибки', async () => {
  const tab = await openTab();
  const {video, ui} = tab;
  ui.action.trigger('click');
  await video.play();
  assert(video.paused);
  await flush();
  await video.play();
  assert(video.paused);
  ui.stop.trigger('click');
  await flush();
  await video.play();
  assert(!video.paused);
  ui.action.trigger('click');
  await flush();
  tab.job.state = 'error';
  await tab.poll();
  assert.equal(ui.title.textContent, 'Повторить');
  await video.play();
  assert(!video.paused);
  ui.action.trigger('click');
  await flush();
  assert(video.paused);
  tab.job.state = 'ready';
  await tab.poll();
  assert(video.paused && tab.audio.paused);
  await video.play();
  assert(!video.paused && !tab.audio.paused);
  tab.window.trigger('pagehide');
});

test('Фоновая обработка в другой вкладке не меняет воспроизведение без нажатия', async () => {
  const tab = await openTab('queued');
  await tab.video.play();
  tab.job.state = 'running';
  await tab.poll();
  tab.job.state = 'ready';
  await tab.poll();
  assert.equal(tab.ui.title.textContent, 'Включить перевод');
  assert(!tab.video.paused && tab.audio.paused);
  assert.equal(tab.video.volume, 1);
  assert(!tab.requests.some(r => r.url.includes('/audio/')));
});

test('Готовность во время рекламы не прерывает вставку и сохраняет паузу после неё', async () => {
  const tab = await openTab();
  tab.ui.action.trigger('click');
  await flush();
  tab.ads = 'ad-interrupting';
  tab.mutation();
  await tab.video.play();
  tab.job.state = 'ready';
  await tab.poll();
  assert(tab.panel.hidden);
  assert(!tab.video.paused && tab.audio.paused);
  assert.equal(tab.video.volume, 1);
  tab.ads = false;
  tab.mutation();
  assert(tab.video.paused && tab.audio.paused);
  assert(!tab.panel.hidden);
  await tab.video.play();
  assert(!tab.audio.paused);
  tab.window.trigger('pagehide');
});

test('Замена video в ходе обработки сохраняет запрос только для того же ролика', async () => {
  const tab = await openTab();
  tab.ui.action.trigger('click');
  await flush();
  const previous = tab.video;
  previous.isConnected = false;
  tab.video = new Media();
  await tab.video.play();
  tab.window.trigger('yt-navigate-finish');
  await flush();
  assert(tab.video.paused);
  tab.job.state = 'ready';
  await tab.poll();
  assert.equal(tab.ui.title.textContent, 'Готово');
  await tab.video.play();
  assert(!tab.audio.paused);
  const oldTrack = tab.audio;
  await tab.navigate('https://www.youtube.com/watch?v=BBBBBBBBBBB');
  assert(oldTrack.paused);
  assert.equal(tab.video.volume, 1);
  assert.equal(tab.ui.title.textContent, 'Включить перевод');
  assert(!tab.video.paused && tab.audio.paused);
});

test('Повтор после сбоя дорожки не запускает обработку заново и ждёт запуска видео', async () => {
  const tab = await translated();
  await tab.video.play();
  tab.audio.trigger('error');
  assert.equal(tab.video.volume, 1);
  assert.equal(tab.ui.title.textContent, 'Повторить');
  tab.ui.action.trigger('click');
  await flush();
  assert.equal(tab.ui.title.textContent, 'Готово');
  assert(tab.video.paused && tab.audio.paused);
  assert.equal(tab.requests.filter(r => r.method === 'POST').length, 1);
  tab.window.trigger('pagehide');
});

test('Повтор отмены после потери связи отправляет DELETE, не запускает новый перевод', async () => {
  const tab = await openTab();
  tab.ui.action.trigger('click');
  await flush();
  tab.offline = true;
  tab.ui.stop.trigger('click');
  await flush();
  assert.match(tab.ui.note.textContent, /Нет связи/);
  tab.offline = false;
  tab.ui.action.trigger('click');
  await flush();
  assert.equal(tab.requests.at(-1).method, 'DELETE');
  assert.equal(tab.job.state, 'cancelled');
  await tab.video.play();
  assert(!tab.video.paused);
});

test('Повтор проверки статуса после потери связи не отправляет второй POST', async () => {
  const tab = await openTab();
  tab.ui.action.trigger('click');
  await flush();
  tab.offline = true;
  await tab.poll();
  assert.equal(manifest.name, 'Perevodyt');
  assert.match(tab.ui.note.textContent, /Нет связи.*Perevodyt/);
  tab.offline = false;
  tab.job.state = 'ready';
  tab.ui.action.trigger('click');
  await flush();
  assert.equal(tab.ui.title.textContent, 'Готово');
  assert.equal(tab.requests.filter(r => r.method === 'POST').length, 1);
  tab.window.trigger('pagehide');
});

test('Если нет следующего кадра, озвучка ждёт данных и не приглушает оригинал', async () => {
  const tab = await translated();
  tab.video.readyState = 2;
  tab.video.currentTime = 27.1;
  await tab.video.play();
  assert(tab.audio.paused);
  assert.equal(tab.video.volume, 1);
  tab.video.readyState = 3;
  tab.video.trigger('canplay');
  assert(!tab.audio.paused);
  assert.equal(tab.audio.currentTime, 27.1);
  tab.window.trigger('pagehide');
});

test('После рекламы время озвучки сверяется даже при малом смещении', async () => {
  const tab = await translated();
  await tab.video.play();
  tab.ads = 'ad-showing';
  tab.mutation();
  tab.video.currentTime = 0.18;
  tab.ads = false;
  tab.mutation();
  assert.equal(tab.audio.currentTime, 0.18);
  tab.window.trigger('pagehide');
});

test('Микшер позволяет убрать оригинал полностью и учитывает новую громкость плеера', async () => {
  const tab = await translated();
  const {ui, video, audio} = tab;
  video.volume = 0.7;
  await video.play();
  ui.source.value = '0';
  ui.source.trigger('input');
  assert.equal(video.volume, 0);
  assert.equal(audio.volume, 1);
  video.muted = true;
  video.trigger('volumechange');
  assert(audio.muted);
  video.muted = false;
  video.volume = 0.5;
  video.trigger('volumechange');
  assert(!audio.muted);
  assert.equal(video.volume, 0);
  video.pause();
  assert.equal(video.volume, 0.5);
  tab.window.trigger('pagehide');
});

test('Длинная шкала, перемотка назад, смена скорости и конец короткой дорожки', async () => {
  const tab = await translated();
  const {video, audio} = tab;
  video.duration = 4000;
  audio.duration = 3600;
  await video.play();
  for (let second = 1; second <= 3500; second++) {
    video.currentTime = second;
    audio.currentTime += 1.01;
    video.trigger('timeupdate');
    assert(Math.abs(video.currentTime - audio.currentTime) < .23);
  }
  video.currentTime = 3700;
  video.trigger('timeupdate');
  assert(audio.paused);
  assert.equal(video.volume, 1);
  video.currentTime = 5;
  video.trigger('seeking');
  video.trigger('seeked');
  assert.equal(audio.currentTime, 5);
  assert(!audio.paused);
  video.playbackRate = .75;
  video.trigger('ratechange');
  assert.equal(audio.playbackRate, .75);
  video.ended = true;
  video.trigger('ended');
  assert(audio.paused);
  assert.equal(video.volume, 1);
  tab.window.trigger('pagehide');
});

test('Замена video во время вставки сохраняет включённый перевод без озвучивания рекламы', async () => {
  const tab = await translated();
  await tab.video.play();
  const oldAudio = tab.audio;
  tab.ads = 'ad-showing';
  tab.mutation();
  tab.video.isConnected = false;
  tab.video = new Media();
  await tab.video.play();
  tab.window.trigger('yt-navigate-finish');
  await flush();
  assert(oldAudio.paused && tab.audio.paused);
  assert(!tab.video.paused);
  tab.ads = false;
  tab.video.currentTime = 31;
  tab.mutation();
  assert(!tab.video.paused && !tab.audio.paused);
  assert.equal(tab.audio.currentTime, 31);
  assert.equal(tab.requests.filter(r => r.method === 'POST').length, 1);
  tab.ui.action.trigger('click');
  tab.video.isConnected = false;
  tab.video = new Media();
  await tab.video.play();
  tab.window.trigger('yt-navigate-finish');
  await flush();
  assert(!tab.video.paused && tab.audio.paused);
  assert.equal(tab.ui.title.textContent, 'Включить перевод');
  tab.window.trigger('pagehide');
});

test('Замена video после готовности не снимает паузу до первого запуска', async () => {
  const tab = await translated();
  tab.video.isConnected = false;
  tab.video = new Media();
  await tab.video.play();
  tab.window.trigger('yt-navigate-finish');
  await flush();
  assert(tab.video.paused && tab.audio.paused);
  await tab.video.play();
  assert(!tab.audio.paused);
  tab.window.trigger('pagehide');
});

test('Оборванный порт перед загрузкой не оставляет видео заблокированным', async () => {
  const tab = await openTab('ready');
  const connect = tab.runtime.connect;
  tab.runtime.connect = () => { throw new Error('Extension context invalidated'); };
  tab.ui.action.trigger('click');
  await flush();
  assert.equal(tab.ui.title.textContent, 'Повторить');
  await tab.video.play();
  assert(!tab.video.paused);
  tab.runtime.connect = connect;
  tab.ui.action.trigger('click');
  await flush();
  assert.equal(tab.ui.title.textContent, 'Готово');
  tab.window.trigger('pagehide');
});

test('Отказ браузера в воспроизведении возвращает громкость и позволяет включить перевод вручную', async () => {
  const tab = await translated();
  tab.audio.play = () => Promise.reject(new DOMException('autoplay', 'NotAllowedError'));
  await tab.video.play();
  await flush();
  assert.equal(tab.video.volume, 1);
  assert.equal(tab.ui.title.textContent, 'Включить перевод');
  assert.equal(tab.ui.action.title, 'Включить перевод');
  delete tab.audio.play;
  tab.ui.action.trigger('click');
  await flush();
  assert(!tab.audio.paused);
  tab.window.trigger('pagehide');
});
