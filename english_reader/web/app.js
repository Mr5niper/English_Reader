/* English Reader front end.
   The Python side owns all state. This page sends requests, polls a small
   snapshot (get_tick) and draws it. The English text and the voice list are
   fetched only when their revision number changes. */
(() => {
'use strict';

const $ = (id) => document.getElementById(id);
const THEMES = ['system', 'light', 'dark'];
const THEME_LABEL = { system: 'Theme: Auto', light: 'Theme: Light', dark: 'Theme: Dark' };

const S = {
  boot: null,
  settings: {},
  englishRev: -1,
  importedRev: 0,
  voicesRev: -1,
  voicesLoading: false,
  seeking: false,
  tick: null,
  lastMsg: '',
  lastErr: false,
  local: null,
  pollTimer: null,
  toastTimer: null,
};

/* ---- bridge ---------------------------------------------------------- */

async function call(name, ...args) {
  try {
    return await window.pywebview.api[name](...args);
  } catch (err) {
    console.error(name, err);
    return { ok: false, error: String(err) };
  }
}

function whenReady() {
  return new Promise((resolve) => {
    if (window.pywebview && window.pywebview.api) resolve();
    else window.addEventListener('pywebviewready', () => resolve(), { once: true });
  });
}

/* ---- small helpers --------------------------------------------------- */

function fmtTime(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  return Math.floor(sec / 60) + ':' + String(sec % 60).padStart(2, '0');
}

function toast(text) {
  const t = $('toast');
  t.textContent = text;
  t.classList.remove('hidden');
  clearTimeout(S.toastTimer);
  S.toastTimer = setTimeout(() => t.classList.add('hidden'), 2600);
}

function showMsg(text, isError) {
  const m = $('msg');
  m.textContent = text;
  m.classList.toggle('error', !!isError);
}

/* A message that comes from this page (a refused request, a failed file
   open). The poll redraws the status line every tick, so it is held here and
   shown until the backend has a status of its own or `ms` has passed. */
function localMsg(text, isError, ms) {
  S.local = { text, error: !!isError, until: Date.now() + (ms || 8000) };
  showMsg(text, isError);
  S.lastMsg = text;
  S.lastErr = !!isError;
}

function save(key, value) {
  S.settings[key] = value;
  return call('set_setting', key, value);
}

/* ---- theme ----------------------------------------------------------- */

function applyTheme(theme) {
  if (!THEMES.includes(theme)) theme = 'system';
  const root = document.documentElement;
  if (theme === 'system') root.removeAttribute('data-theme');
  else root.setAttribute('data-theme', theme);
  try { localStorage.setItem('er_theme', theme); } catch (e) { /* storage may be off */ }
  $('btn-theme').textContent = THEME_LABEL[theme];
  $('set-theme').value = theme;
  S.settings.theme = theme;
}

function setTheme(theme) {
  applyTheme(theme);
  call('set_setting', 'theme', theme);
}

/* ---- options sent with a request ------------------------------------- */

function options() {
  return {
    translate: $('chk-translate').checked,
    source_lang: $('lang').value,
    voice: $('voice').value,
    speed: parseFloat($('speed').value),
  };
}

async function request(kind) {
  const text = $('src').value;
  const reply = await call(kind, text, options());
  if (!reply.ok) localMsg(reply.error || 'That did not work.', true);
  poll(true);
}

/* ---- voices ---------------------------------------------------------- */

function fillVoices(data) {
  const sel = $('voice');
  const keep = sel.value;
  sel.innerHTML = '';
  const groups = new Map();
  for (const v of data.voices) {
    if (!groups.has(v.group)) {
      const og = document.createElement('optgroup');
      og.label = v.group;
      groups.set(v.group, og);
    }
    const o = document.createElement('option');
    o.value = v.id;
    o.textContent = v.name;
    groups.get(v.group).appendChild(o);
  }
  for (const og of groups.values()) sel.appendChild(og);
  const wanted = [...sel.options].some((o) => o.value === keep) ? keep : data.selected;
  if ([...sel.options].some((o) => o.value === wanted)) sel.value = wanted;
}

async function refreshVoices() {
  fillVoices(await call('get_voices'));
}

/* ---- the poll loop --------------------------------------------------- */

function draw(t) {
  S.tick = t;
  const busy = t.state === 'translating' || t.state === 'synthesizing' || t.state === 'importing';
  const active = t.playing || t.paused;

  $('busy').classList.toggle('on', busy);
  const bar = $('busy');
  if (t.progress && t.progress.total > 0) {
    const pct = Math.min(100, Math.round((t.progress.done / t.progress.total) * 100));
    bar.classList.add('det');
    bar.firstElementChild.style.width = pct + '%';
    $('pct').textContent = pct + '%';
  } else {
    bar.classList.remove('det');
    bar.firstElementChild.style.width = '';
    $('pct').textContent = '';
  }
  for (const id of ['btn-open', 'btn-folder', 'btn-clean']) $(id).disabled = busy;
  $('btn-speak').disabled = busy;
  $('btn-translate').disabled = busy;
  $('btn-stop').disabled = !(busy || active);
  $('btn-save').disabled = !t.has_audio || busy;

  const play = $('btn-play');
  play.disabled = busy || !(active || t.has_audio);
  play.textContent = t.playing ? 'Pause' : (t.paused ? 'Resume' : 'Replay');

  const seek = $('seek');
  seek.disabled = !active;
  if (!S.seeking) {
    seek.value = t.duration > 0 ? Math.round((t.position / t.duration) * 1000) : 0;
    $('t-pos').textContent = fmtTime(t.position);
  }
  $('t-dur').textContent = fmtTime(t.duration);

  let msg = t.message;
  let err = !!t.is_error;
  if (busy || msg) S.local = null;                  // a real status replaces a local one
  if (!msg && S.local && Date.now() < S.local.until) {
    msg = S.local.text;
    err = S.local.error;
  }
  if (!msg) msg = t.playing ? 'Playing.' : (t.paused ? 'Paused.' : 'Ready.');
  if (msg !== S.lastMsg || err !== S.lastErr) {
    showMsg(msg, err);
    S.lastMsg = msg;
    S.lastErr = err;
  }

  $('voices-status').textContent = t.voices_loading ? 'Updating voice list...' : '';
  if (t.voices_rev !== S.voicesRev) {
    S.voicesRev = t.voices_rev;
    refreshVoices();
  }
  if (t.imported_rev !== S.importedRev) {
    S.importedRev = t.imported_rev;
    call('get_imported').then((d) => { $('src').value = d.text || ''; updateCount(); $('src').scrollTop = 0; });
  }
  if (t.english_rev !== S.englishRev) {
    S.englishRev = t.english_rev;
    call('get_english').then((e) => { $('en').value = e.text || ''; });
  }
}

async function poll(now) {
  clearTimeout(S.pollTimer);
  try {
    draw(await call('get_tick'));
  } catch (err) {
    console.error(err);
  }
  const t = S.tick || {};
  const fast = t.state === 'translating' || t.state === 'synthesizing' || t.state === 'importing' || t.playing;
  const delay = document.hidden ? 2000 : (fast ? 150 : 600);
  S.pollTimer = setTimeout(poll, delay);
}

document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(true); });

/* ---- wiring ---------------------------------------------------------- */

function updateCount() {
  const n = $('src').value.length;
  const max = S.boot ? S.boot.max_chars : 200000;
  const c = $('count');
  c.textContent = n ? n.toLocaleString() + ' characters' : '';
  c.classList.toggle('over', n > max);
}

function copyEnglish() {
  const ta = $('en');
  if (!ta.value) { toast('Nothing to copy yet.'); return; }
  ta.focus();
  ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  ta.setSelectionRange(0, 0);
  toast(ok ? 'Copied the English text.' : 'Could not copy. Select the text and press Ctrl+C.');
}

async function startImport(promise) {
  const r = await promise;
  if (!r.ok && !r.cancelled) localMsg(r.error || 'Could not open that.', true);
  poll(true);
}

async function saveText(text, name) {
  const r = await call('save_text', text, name);
  if (r.ok) toast('Saved ' + r.name);
  else if (!r.cancelled) localMsg(r.error || 'Could not save.', true);
}

async function cleanUp() {
  const r = await call('clean_text', $('src').value);
  if (!r.ok) { localMsg(r.error || 'Could not clean up the text.', true); return; }
  $('src').value = r.text;
  updateCount();
  toast('Tidied the text.');
}

/* Settings dialog: what this PC can read scans with. */
async function loadOcrStatus() {
  const r = await call('ocr_status');
  const eng = $('set-ocr-engine');
  const lang = $('set-ocr-lang');
  if (!r.ok) { $('ocr-note').textContent = r.error || 'Could not check.'; return; }
  eng.innerHTML = '';
  for (const e of r.engines) {
    const o = document.createElement('option');
    o.value = e.code;
    const have = e.code === 'windows' ? r.windows.length > 0 : (e.code === 'tesseract' ? r.tesseract.length > 0 : true);
    o.textContent = e.name + (have ? '' : ' (not found)');
    eng.appendChild(o);
  }
  eng.value = S.settings.ocr_engine;
  const list = S.settings.ocr_engine === 'tesseract' ? r.tesseract
    : (S.settings.ocr_engine === 'windows' ? r.windows : (r.windows.length ? r.windows : r.tesseract));
  lang.innerHTML = '';
  const auto = document.createElement('option');
  auto.value = 'auto';
  auto.textContent = 'Automatic';
  lang.appendChild(auto);
  for (const l of list) {
    const o = document.createElement('option');
    o.value = l.code;
    o.textContent = l.name === l.code ? l.code : l.name + ' (' + l.code + ')';
    lang.appendChild(o);
  }
  lang.value = [...lang.options].some((o) => o.value === S.settings.ocr_lang) ? S.settings.ocr_lang : 'auto';
  const parts = [];
  parts.push(r.windows.length ? 'Windows OCR: ' + r.windows.length + ' language' + (r.windows.length > 1 ? 's' : '') + ' installed.' : 'Windows OCR: no language installed.');
  parts.push(r.tesseract_path ? 'Tesseract found.' : 'Tesseract: not installed (optional).');
  $('ocr-note').textContent = parts.join(' ');
}

function wire() {
  $('src').addEventListener('input', updateCount);
  $('btn-clear').addEventListener('click', () => { $('src').value = ''; updateCount(); $('src').focus(); });
  $('btn-open').addEventListener('click', () => startImport(call('open_files')));
  $('btn-folder').addEventListener('click', () => startImport(call('open_folder')));
  $('btn-clean').addEventListener('click', cleanUp);
  $('btn-save-src').addEventListener('click', () => saveText($('src').value, 'Original text'));
  $('btn-save-en').addEventListener('click', () => saveText($('en').value, 'English text'));
  $('btn-copy').addEventListener('click', copyEnglish);

  $('btn-speak').addEventListener('click', () => request('speak'));
  $('btn-translate').addEventListener('click', () => request('translate_text'));
  $('btn-play').addEventListener('click', async () => { await call('play_pause'); poll(true); });
  $('btn-stop').addEventListener('click', async () => { await call('stop'); poll(true); });
  $('btn-save').addEventListener('click', async () => {
    const r = await call('save_audio');
    if (r.ok) toast('Saved ' + r.name);
    else if (!r.cancelled) localMsg(r.error || 'Could not save.', true);
  });

  $('voice').addEventListener('change', () => save('voice', $('voice').value));
  $('lang').addEventListener('change', () => save('source_lang', $('lang').value));
  $('chk-translate').addEventListener('change', () => save('translate', $('chk-translate').checked));

  const speed = $('speed');
  speed.addEventListener('input', () => { $('speed-val').textContent = parseFloat(speed.value).toFixed(2).replace(/0$/, '') + '×'; });
  speed.addEventListener('change', () => save('speed', parseFloat(speed.value)));

  const vol = $('volume');
  let volQueued = false;
  vol.addEventListener('input', () => {
    $('volume-val').textContent = Math.round(vol.value * 100) + '%';
    if (volQueued) return;
    volQueued = true;
    requestAnimationFrame(() => { volQueued = false; call('set_volume', parseFloat(vol.value)); });
  });
  vol.addEventListener('change', () => save('volume', parseFloat(vol.value)));

  const seek = $('seek');
  seek.addEventListener('pointerdown', () => { S.seeking = true; });
  seek.addEventListener('input', () => {
    const d = S.tick ? S.tick.duration : 0;
    $('t-pos').textContent = fmtTime((seek.value / 1000) * d);
  });
  seek.addEventListener('change', async () => {
    await call('seek', seek.value / 1000);
    S.seeking = false;
    poll(true);
  });
  window.addEventListener('pointerup', () => { if (S.seeking) setTimeout(() => { S.seeking = false; }, 50); });

  /* theme and settings */
  $('btn-theme').addEventListener('click', () => {
    const cur = THEMES.includes(S.settings.theme) ? S.settings.theme : 'system';
    setTheme(THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length]);
  });
  $('set-theme').addEventListener('change', () => setTheme($('set-theme').value));
  $('btn-settings').addEventListener('click', () => { $('dlg').showModal(); loadOcrStatus(); });
  $('set-ocr-engine').addEventListener('change', async () => {
    await save('ocr_engine', $('set-ocr-engine').value);
    await save('ocr_lang', 'auto');
    loadOcrStatus();
  });
  $('set-ocr-lang').addEventListener('change', () => save('ocr_lang', $('set-ocr-lang').value));
  for (const [id, key] of [['set-ocr-force', 'ocr_force'], ['set-clean-import', 'clean_import'],
      ['set-clean-hyphens', 'clean_hyphens'], ['set-clean-lines', 'clean_lines'],
      ['set-clean-numbers', 'clean_numbers'], ['set-clean-headers', 'clean_headers']]) {
    $(id).addEventListener('change', () => save(key, $(id).checked));
  }
  $('set-close').addEventListener('click', () => $('dlg').close());
  $('set-translator').addEventListener('change', () => save('translator', $('set-translator').value));
  $('set-proxy').addEventListener('change', () => save('proxy', $('set-proxy').value.trim()));
  $('set-fallback').addEventListener('change', () => save('fallback_offline', $('set-fallback').checked));
  $('set-voices').addEventListener('click', async () => { await call('refresh_voices'); poll(true); toast('Updating the voice list...'); });
  $('set-folder').addEventListener('click', async () => {
    const r = await call('open_data_folder');
    if (!r.ok) toast(r.error || 'Could not open the folder.');
  });

  /* drag and drop a text file onto the original-text card */
  const card = $('src-card');
  let depth = 0;
  window.addEventListener('dragover', (e) => e.preventDefault());
  card.addEventListener('dragenter', (e) => { e.preventDefault(); depth++; card.classList.add('dragging'); });
  card.addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; card.classList.remove('dragging'); } });
  /* The dropped files themselves are handled on the Python side (the page
     is not given file paths); this only clears the highlight. */
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    depth = 0;
    card.classList.remove('dragging');
  });

  /* keyboard */
  document.addEventListener('keydown', (e) => {
    if ($('dlg').open) return;
    if (e.ctrlKey && e.key === 'Enter') { e.preventDefault(); if (!$('btn-speak').disabled) request('speak'); }
    else if (e.key === 'Escape' && !$('btn-stop').disabled) { e.preventDefault(); $('btn-stop').click(); }
  });
}

/* ---- start ----------------------------------------------------------- */

async function start() {
  wire();
  updateCount();
  await whenReady();
  const boot = await call('boot');
  S.boot = boot;
  S.settings = boot.settings;

  const lang = $('lang');
  for (const l of boot.languages) {
    const o = document.createElement('option');
    o.value = l.code;
    o.textContent = l.name;
    lang.appendChild(o);
  }
  lang.value = boot.settings.source_lang;
  const svc = $('set-translator');
  for (const s of boot.services) {
    const o = document.createElement('option');
    o.value = s.code;
    o.textContent = s.name;
    svc.appendChild(o);
  }
  svc.value = boot.settings.translator;
  $('chk-translate').checked = boot.settings.translate;
  $('speed').min = boot.speed_min;
  $('speed').max = boot.speed_max;
  $('speed').value = boot.settings.speed;
  $('speed').dispatchEvent(new Event('input'));
  $('volume').value = boot.settings.volume;
  $('volume-val').textContent = Math.round(boot.settings.volume * 100) + '%';
  $('set-proxy').value = boot.settings.proxy;
  $('set-fallback').checked = boot.settings.fallback_offline;
  $('set-ocr-force').checked = boot.settings.ocr_force;
  $('set-clean-import').checked = boot.settings.clean_import;
  $('set-clean-hyphens').checked = boot.settings.clean_hyphens;
  $('set-clean-lines').checked = boot.settings.clean_lines;
  $('set-clean-numbers').checked = boot.settings.clean_numbers;
  $('set-clean-headers').checked = boot.settings.clean_headers;
  $('about').textContent = 'English Reader ' + boot.version;
  applyTheme(boot.settings.theme);
  updateCount();

  if (boot.player_error) {
    localMsg('The audio engine could not start: ' + boot.player_error, true, 1e12);
  }
  await refreshVoices();
  const v = $('voice');
  if ([...v.options].some((o) => o.value === boot.settings.voice)) v.value = boot.settings.voice;
  poll(true);
  $('src').focus();
}

start();
})();
