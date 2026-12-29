'use strict';

// The packaged setting selects a fixed loopback pair. A bad file must never
// send jobs to a different copy of the application.
const endpoint = fetch(chrome.runtime.getURL('instance.json')).then(async response => {
  if (!response.ok) return null;
  const settings = await response.json();
  if (!settings || Object.keys(settings).length !== 1 || typeof settings.isolated !== 'boolean') return null;
  return settings.isolated ? 'http://127.0.0.1:17850' : 'http://127.0.0.1:17849';
}).catch(() => null);
const videoID = /^[A-Za-z0-9_-]{11}$/;
const audioPath = /^\/v1\/audio\/[0-9a-f]{32}\.m4a$/;
const tag = 'perevod:';
const unavailable = `Нет связи с программой «${chrome.runtime.getManifest().name}». Запусти Start.cmd из папки этого расширения.`;

function watchID(sender) {
  if (sender?.id !== chrome.runtime.id || sender.frameId !== 0 ||
      !/^https:\/\/(www\.)?youtube\.com\/watch\?/.test(sender.url || '')) return null;
  const id = new URL(sender.url).searchParams.get('v');
  return videoID.test(id) ? id : null;
}

async function request(id, method) {
  const server = await endpoint;
  if (!server) return {state: 'offline', message: 'Проверь extension/instance.json и перезагрузи расширение.'};
  const response = await fetch(server + '/v1/jobs/' + id, {
    method, headers: {'X-Perevod': '1'}, cache: 'no-store', credentials: 'omit',
    redirect: 'error', signal: AbortSignal.timeout(15000)
  });
  const result = await response.json();
  if (!response.ok || !result.state) {
    return {state: 'error', message: result.message || 'Ошибка службы (' + response.status + ')'};
  }
  return result;
}

// A backgrounded tab may be frozen. Keep the notification independent of its timers.
const finishing = new Set();
async function monitor(id, job, start = false) {
  const key = tag + id;
  if (start && ['queued', 'running'].includes(job.state)) {
    await chrome.storage.session.set({[key]: true});
    await chrome.alarms.create(key, {periodInMinutes: 0.5});
  } else if (['ready', 'error', 'cancelled', 'idle'].includes(job.state) && !finishing.has(id)) {
    finishing.add(id);
    try {
      if (!(await chrome.storage.session.get(key))[key]) return;
      await chrome.storage.session.remove(key);
      await chrome.alarms.clear(key);
      if (job.state === 'ready') {
        await chrome.notifications.create(key, {
          type: 'basic', iconUrl: 'icon.png', title: 'Перевод готов',
          message: 'Можно запускать видео на YouTube. Воспроизведение начнётся по твоей команде.'
        });
      }
    } finally { finishing.delete(id); }
  }
}

chrome.alarms.onAlarm.addListener(async ({name}) => {
  if (!name.startsWith(tag)) return;
  const id = name.slice(tag.length);
  if (!videoID.test(id) || !(await chrome.storage.session.get(name))[name]) {
    await chrome.alarms.clear(name);
    return;
  }
  try { await monitor(id, await request(id, 'GET')); } catch { /* Retry on next alarm. */ }
});

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const id = watchID(sender);
  if (!id || msg?.id !== id || !['GET', 'POST', 'DELETE'].includes(msg.method)) return;
  request(id, msg.method).then(async job => {
    try { await monitor(id, job, msg.method === 'POST'); } catch { /* Notifications are optional. */ }
    const {state, progress, message, eta_seconds} = job;
    reply({state, progress, message, eta_seconds});
  }).catch(() => reply({state: 'offline', message: unavailable}));
  return true;
});

// Chrome extension messages are JSON, so split the track well below the per-message limit.
// Only the worker contacts loopback. The page never receives the server's private URL.
chrome.runtime.onConnect.addListener(port => {
  const id = watchID(port.sender);
  if (!id || port.name !== 'track') { port.disconnect(); return; }
  const abort = new AbortController();
  port.onDisconnect.addListener(() => abort.abort());
  port.onMessage.addListener(async function download(video) {
    port.onMessage.removeListener(download);
    try {
      if (video !== id) throw Error('video');
      // Токен может измениться между открытием вкладки и нажатием на кнопку.
      const {state, audio} = await request(id, 'GET');
      if (state !== 'ready' || typeof audio !== 'string' || !audioPath.test(audio)) throw Error('audio path');
      const response = await fetch((await endpoint) + audio, {
        headers: {'X-Perevod': '1'}, credentials: 'omit', redirect: 'error', cache: 'no-store',
        signal: AbortSignal.any([abort.signal, AbortSignal.timeout(120000)])
      });
      if (!response.ok) throw Error('audio unavailable');
      const reader = response.body.getReader();
      while (true) {
        const {value, done} = await reader.read();
        if (done) break;
        for (let offset = 0; offset < value.length; offset += 196608) {
          const piece = value.subarray(offset, offset + 196608);
          let chars = '';
          for (let j = 0; j < piece.length; j += 8192) {
            chars += String.fromCharCode(...piece.subarray(j, j + 8192));
          }
          port.postMessage({bytes: btoa(chars)});
        }
      }
      port.postMessage({done: true});
    } catch {
      if (!abort.signal.aborted) port.postMessage({error: true});
    }
  });
});
