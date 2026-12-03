// Shared helpers for all pages.
const $ = (sel, root = document) => root.querySelector(sel);

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch]));
}

function fmtTime(seconds) {
  if (seconds == null || !isFinite(seconds)) return '';
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60), r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

async function api(path, options = {}) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let message = `${res.status}`;
    try { message = (await res.json()).detail || message; } catch (e) { /* keep status */ }
    throw new Error(message);
  }
  return res.json();
}

function post(path, body) {
  return api(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
}

const ICON = {
  logo: '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#7FD0D8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3"></rect><path d="M7 9h6M7 13h10M7 17h4"></path></svg>',
  check: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L19 7"></path></svg>',
  cross: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"></path></svg>',
  x: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"></path></svg>',
  arrow: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"></path></svg>',
  back: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M11 6l-6 6 6 6"></path></svg>',
  plus: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"></path></svg>',
  down: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"></path></svg>',
  play: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"></path></svg>',
};

// ---------------------------------------------------------------- "My set"
// The visitor's own videos, kept in this browser (each visitor has their own set; the
// analysis results themselves are stored on the server and shared, so a video that was
// analyzed before is ready at once).
const SET_KEY = 'hce.mySet';
const SET_SEEN_KEY = 'hce.mySetSeen';
// Up to 20 videos per topic in one set.
const SET_MAX_PER_TOPIC = 20;
const NOT_IN_SET = ['rejected', 'failed', 'cancelled', 'over_limit'];

function mySet() {
  try {
    const value = JSON.parse(localStorage.getItem(SET_KEY) || '[]');
    return Array.isArray(value) ? value : [];
  } catch (e) { return []; }
}

function saveMySet(list) {
  try { localStorage.setItem(SET_KEY, JSON.stringify(list)); } catch (e) { /* storage unavailable */ }
}

function setEntry(videoId) { return mySet().find(x => x.video_id === videoId); }

function upsertSetEntry(entry) {
  const list = mySet();
  const i = list.findIndex(x => x.video_id === entry.video_id);
  if (i >= 0) list[i] = {...list[i], ...entry};
  else list.push({added_at: new Date().toISOString(), ...entry});
  saveMySet(list);
}

// How many videos of this topic the set holds or is analyzing (a waiting video counts for
// the topic the visitor chose; an auto-detected one counts once its topic is known).
function topicCount(topic, exceptId) {
  return mySet().filter(x => x.video_id !== exceptId && !NOT_IN_SET.includes(x.state)
    && (x.topic || x.topic_choice) === topic).length;
}

function topicRoom(topic) { return Math.max(0, SET_MAX_PER_TOPIC - topicCount(topic)); }

function removeSetEntry(videoId) { saveMySet(mySet().filter(x => x.video_id !== videoId)); }

// The count next to "My set" in the header, after the set changed on this page.
function updateSetCount() {
  const link = document.querySelector('.nav a[href="/set"]');
  if (!link) return;
  const n = mySet().length;
  link.innerHTML = `My set${n ? ` <span class="count">${n}</span>` : ''}`;
}

// "Start a new set": for a shared computer. Stops this browser's unfinished analyses and
// forgets the list; the saved results stay on the server, so videos can be added back at once.
async function startNewSet() {
  if (!confirm('Start a new set? Your current videos will be removed from this browser.')) return false;
  for (const x of mySet().filter(e => UNFINISHED.includes(e.state) && e.job_id)) {
    try { await post(`/api/jobs/${x.job_id}/cancel`, {}); } catch (e) { /* already gone */ }
  }
  saveMySet([]);
  markSetSeen();
  return true;
}

function setSeen() { try { return localStorage.getItem(SET_SEEN_KEY) || ''; } catch (e) { return ''; } }
function markSetSeen() { try { localStorage.setItem(SET_SEEN_KEY, new Date().toISOString()); } catch (e) { /* ignore */ } }

const UNFINISHED = ['queued', 'running'];

// Ask the server how an unfinished video is doing; updates the stored entry. Returns the job.
async function refreshEntry(entry) {
  if (!entry.job_id || !UNFINISHED.includes(entry.state)) return null;
  let job;
  try { job = await api(`/api/jobs/${entry.job_id}`); }
  catch (e) {
    if (/Unknown job/.test(e.message)) upsertSetEntry({video_id: entry.video_id, state: 'failed', reason: 'The analysis was lost; add the video again.'});
    return null;
  }
  const update = {video_id: entry.video_id, state: job.state, title: job.title || entry.title, topic: job.topic || entry.topic};
  if (job.state === 'done') update.done_at = job.finished_at || new Date().toISOString();
  if (job.state === 'done' && update.topic && topicCount(update.topic, entry.video_id) >= SET_MAX_PER_TOPIC) {
    // An auto-detected video landed in a topic that is already full: analyzed, but not added.
    update.state = 'over_limit';
    update.reason = `Your set already has ${SET_MAX_PER_TOPIC} videos on this topic.`;
  }
  if (job.state === 'rejected' || job.state === 'failed') update.reason = job.rejected_reason || job.error || '';
  upsertSetEntry(update);
  return job;
}

// Older pages kept one "active job"; fold it into the set once.
(function migrate() {
  try {
    const old = JSON.parse(localStorage.getItem('hce.activeJob') || 'null');
    if (old && old.job_id && old.video_id && !setEntry(old.video_id)) {
      upsertSetEntry({video_id: old.video_id, job_id: old.job_id, state: 'queued'});
    }
    localStorage.removeItem('hce.activeJob');
  } catch (e) { /* ignore */ }
})();

// ---------------------------------------------------------------- header

function header(active) {
  const n = mySet().length;
  const link = (href, label, key) =>
    `<a href="${href}"${active === key ? ' aria-current="page"' : ''}>${label}</a>`;
  document.body.insertAdjacentHTML('afterbegin', `
    <header class="top"><div class="top-in">
      <a class="brand" href="/">${ICON.logo}Health Claim Explorer</a>
      <nav class="nav" aria-label="Main">
        ${link('/', 'Analyze videos', 'analyze')}
        ${link('/set', `My set${n ? ` <span class="count">${n}</span>` : ''}`, 'set')}
        ${link('/collection', 'Collection', 'collection')}
      </nav>
      <a class="job-pill" id="job-pill" hidden></a>
      <span class="top-note">Structured claim representations of health videos</span>
    </div></header>`);
}

// On pages other than "Analyze videos": a small indicator in the header while the visitor's
// videos are being analyzed, linking back to their progress.
function watchMySet() {
  const pill = $('#job-pill');
  const tick = async () => {
    const pending = mySet().filter(x => UNFINISHED.includes(x.state));
    await Promise.all(pending.map(refreshEntry));
    const list = mySet();
    const still = list.filter(x => UNFINISHED.includes(x.state));
    const fresh = list.filter(x => x.state === 'done' && x.done_at && x.done_at > setSeen());
    if (still.length) {
      const ready = list.filter(x => x.state === 'done').length;
      pill.href = '/';
      pill.innerHTML = `<span class="mini-spin" aria-hidden="true"></span>Analyzing your videos · ${ready} of ${list.length} ready`;
      pill.hidden = false;
      return true;
    }
    if (fresh.length && location.pathname !== '/set') {
      pill.href = '/set';
      pill.innerHTML = `${ICON.check}${fresh.length === 1 ? 'A new video is' : `${fresh.length} new videos are`} ready · open your set`;
      pill.hidden = false;
    } else {
      pill.hidden = true;
    }
    return false;
  };
  (async function loop() { if (await tick()) setTimeout(loop, 3000); })();
}

// ---------------------------------------------------------------- progress of one job

// Share of the total time each stage usually takes.
const STAGE_WEIGHT = {download: 3, transcribe: 6, screen: 6, denoise: 12, extract: 20, aspect: 20, axes: 33};

function stepCounts(step) {
  // "… 12 of 31" or "… 9 so far" in the step's detail text
  const of = /(\d+) of (\d+)/.exec(step.detail || '');
  if (of) return [Number(of[1]), Number(of[2])];
  const far = /(\d+) (?:so far|claims)/.exec(step.detail || '');
  return far ? [Number(far[1]), 0] : [0, 0];
}

function jobPercent(job) {
  if (job.state === 'done') return 100;
  const steps = job.steps || [];
  const total = steps.reduce((s, x) => s + (STAGE_WEIGHT[x.key] || 0), 0) || 1;
  let share = 0;
  for (const s of steps) {
    const w = STAGE_WEIGHT[s.key] || 0;
    if (s.status === 'done') share += w;
    else if (s.status === 'running') {
      const [n, t] = stepCounts(s);
      share += w * (t ? Math.min(1, n / t) : 0.3);
    }
  }
  return Math.round(100 * share / total);
}

// What the visitor reads while a stage runs.
const STAGE_SAY = {
  download: () => 'Downloading the audio from YouTube',
  transcribe: () => 'Transcribing the speech',
  screen: () => 'Checking the topic, the language and that the video makes claims',
  denoise: (n, t) => t ? `Cleaning up the transcript (part ${n} of ${t})` : 'Cleaning up the transcript',
  extract: (n) => n ? `Splitting the transcript into atomic claims (${n} found so far)` : 'Splitting the transcript into atomic claims',
  aspect: (n, t) => t ? `Assigning an aspect and a stance to each claim (${n} of ${t})` : 'Assigning an aspect and a stance to each claim',
  axes: (n, t) => t ? `Labeling the six pragmatic dimensions (claim ${n} of ${t})` : 'Labeling the six pragmatic dimensions',
};

function jobActivity(job) {
  if (!job) return '';
  if (job.state === 'queued') return job.ahead ? `Waiting for ${job.ahead} other video${job.ahead > 1 ? 's' : ''} to finish` : 'Starting…';
  const current = (job.steps || []).find(s => s.status === 'running');
  if (current && STAGE_SAY[current.key]) {
    const [n, t] = stepCounts(current);
    return `${STAGE_SAY[current.key](n, t)}…`;
  }
  return job.state === 'running' ? 'Working…' : '';
}

// ---------------------------------------------------------------- play a claim in place
// Clicking a claim in a list opens a small window with the YouTube player, starting where the
// claim was said, with links to the video's full analysis and to YouTube itself (for videos
// whose owners do not allow playback on other sites).
function openClip(c) {
  closeClip();
  const start = Math.max(0, Math.floor((c.start_time || 0) - 0.5));
  const yt = `https://www.youtube.com/watch?v=${encodeURIComponent(c.video_id)}&t=${start}s`;
  const full = `/video?id=${encodeURIComponent(c.video_id)}&t=${Math.floor(c.start_time || 0)}`;
  document.body.insertAdjacentHTML('beforeend', `
    <dialog class="clip" id="clip" aria-label="Play this claim">
      <div class="clip-head">
        <div style="min-width:0;display:flex;flex-direction:column;gap:4px">
          <p class="clip-claim">${esc(c.claim)}</p>
          <p class="sub">${esc(c.title || c.video_id)} · <span class="mono">${fmtTime(c.start_time)}</span></p>
        </div>
        <button type="button" class="vremove" id="clip-close" aria-label="Close">${ICON.x}</button>
      </div>
      <div class="player-slot"><div class="player">
        <iframe src="https://www.youtube.com/embed/${encodeURIComponent(c.video_id)}?start=${start}&autoplay=1&rel=0&playsinline=1"
          title="${esc(c.title || 'YouTube video')}" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
      </div></div>
      <div class="clip-foot">
        <a class="btn small" href="${full}">${ICON.arrow}Full analysis of this video</a>
        <a class="linkbtn" href="${yt}" target="_blank" rel="noopener" style="display:inline-flex;align-items:center;text-decoration:none">Watch on YouTube</a>
      </div>
    </dialog>`);
  const dlg = $('#clip');
  dlg.addEventListener('close', () => dlg.remove());           // removing the iframe stops playback
  dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });  // click outside
  $('#clip-close').addEventListener('click', () => dlg.close());
  dlg.showModal();
}

function closeClip() {
  const dlg = $('#clip');
  if (dlg) dlg.close();
}

// ---------------------------------------------------------------- taxonomy and labels

let TAXONOMY = null;
async function taxonomy() {
  if (!TAXONOMY) {
    TAXONOMY = await api('/api/taxonomy');
    TAXONOMY.codes = {};
    TAXONOMY.axisNames = {};
    for (const axis of TAXONOMY.axes) {
      TAXONOMY.codes[axis.key] = Object.fromEntries(axis.labels.map(l => [l.label, l.code]));
      TAXONOMY.axisNames[axis.key] = axis.name;
    }
    TAXONOMY.topicNames = Object.fromEntries(TAXONOMY.topics.map(t => [t.key, t.name]));
    TAXONOMY.aspectNames = {};
    for (const t of TAXONOMY.topics) for (const a of t.aspects) TAXONOMY.aspectNames[a.label] = a.name;
  }
  return TAXONOMY;
}

const AXIS_ORDER = ['logical', 'verifiability', 'evidence', 'certainty', 'temporality', 'focus'];

function codeChips(claim, tax) {
  return `<span class="codes">${AXIS_ORDER.map(k => {
    const label = claim[k];
    const code = label ? (tax.codes[k][label] || '?') : '–';
    return `<span class="code" title="${esc(tax.axisNames[k])}: ${esc(label || 'not labeled')}">${esc(code)}</span>`;
  }).join('')}</span>`;
}

function stanceChip(stance) {
  return stance ? `<span class="chip ${esc(stance)}">${esc(stance)}</span>` : '<span class="chip meta">no label</span>';
}

function codesLegend(tax) {
  return '<strong>Codes.</strong> ' + tax.axes.map(a =>
    `${esc(a.name)}: ${a.labels.map(l => `${esc(l.code)} ${esc(l.label)}`).join(', ')}.`).join(' ');
}

function stanceBar(counts) {
  const total = (counts.Positive || 0) + (counts.Neutral || 0) + (counts.Negative || 0);
  if (!total) return '<div class="stbar"></div>';
  const seg = (n, color) => n ? `<div style="flex:${n} 1 0px;background:${color}"></div>` : '';
  return `<div class="stbar">${seg(counts.Positive, 'var(--pos)')}${seg(counts.Neutral, 'var(--neu)')}${seg(counts.Negative, 'var(--neg)')}</div>`;
}

function stanceLegend(counts) {
  return `<div class="legend">
    <span><span class="dot Positive"></span>${counts ? (counts.Positive || 0) + ' positive' : 'Positive'}</span>
    <span><span class="dot Neutral"></span>${counts ? (counts.Neutral || 0) + ' neutral' : 'Neutral'}</span>
    <span><span class="dot Negative"></span>${counts ? (counts.Negative || 0) + ' negative' : 'Negative'}</span></div>`;
}

// ---------------------------------------------------------------- claim filters
// The same filters on the collection and on My set: claim text, aspect, stance and all six
// axes.
const CLAIM_FILTER_KEYS = ['aspect', 'stance', ...AXIS_ORDER];

function emptyClaimFilters() {
  return Object.fromEntries(['q', ...CLAIM_FILTER_KEYS].map(k => [k, '']));
}

function labelText(label) { return label === 'None_Logical' ? 'None' : label; }

// lead: controls placed first (My set's video picker), in the same .fsel markup.
function claimFilterBar(tax, topic, f, lead = '') {
  const field = (key, name, options) => `<label class="fsel${f[key] ? ' on' : ''}"><span>${esc(name)}</span>
    <select data-cf="${key}"><option value="">All</option>${options.map(([v, l]) =>
      `<option value="${esc(v)}"${f[key] === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>`;
  const t = tax.topics.find(x => x.key === topic);
  return `${lead}<label class="fsel fsearch${f.q ? ' on' : ''}"><span>Claim text</span>
      <input type="search" data-cf="q" value="${esc(f.q)}" placeholder="Search the claims" autocomplete="off"></label>
    ${field('aspect', 'Aspect', (t ? t.aspects : []).map(a => [a.label, a.name]))}
    ${field('stance', 'Stance', ['Positive', 'Neutral', 'Negative'].map(s => [s, s]))}
    ${tax.axes.map(a => field(a.key, a.name, a.labels.map(l => [l.label, labelText(l.label)]))).join('')}
    <div class="fclear"><button type="button" class="linkbtn" data-cf-clear>Clear filters</button></div>`;
}

function claimMatches(c, f) {
  const q = (f.q || '').trim().toLowerCase();
  if (q && !String(c.claim || '').toLowerCase().includes(q)) return false;
  return CLAIM_FILTER_KEYS.every(k => !f[k] || c[k] === f[k]);
}

// Marks the active filters and shows how many there are, without redrawing the bar (so the
// text field keeps its focus while typing).
function markClaimFilters(root, f) {
  for (const el of root.querySelectorAll('[data-cf]')) {
    el.closest('.fsel').classList.toggle('on', !!f[el.dataset.cf]);
    if (el.value !== f[el.dataset.cf]) el.value = f[el.dataset.cf];
  }
  const n = Object.keys(f).filter(k => f[k]).length;
  const clear = root.querySelector('[data-cf-clear]');
  if (clear) { clear.disabled = !n; clear.textContent = n ? `Clear filters (${n})` : 'Clear filters'; }
}

// Listens once on root. f holds every filter on the bar (a page may add its own, such as
// video); onChange(keys) runs after f changes; typing waits 300 ms.
function wireClaimFilters(root, f, onChange) {
  let timer = null;
  root.addEventListener('input', (e) => {
    const el = e.target.closest('[data-cf="q"]');
    if (!el) return;
    clearTimeout(timer);
    timer = setTimeout(() => { f.q = el.value; markClaimFilters(root, f); onChange(['q']); }, 300);
  });
  root.addEventListener('change', (e) => {
    const el = e.target.closest('select[data-cf]');
    if (!el) return;
    f[el.dataset.cf] = el.value;
    markClaimFilters(root, f);
    onChange([el.dataset.cf]);
  });
  root.addEventListener('click', (e) => {
    if (!e.target.closest('[data-cf-clear]')) return;
    const keys = Object.keys(f).filter(k => f[k]);
    for (const k of keys) f[k] = '';
    markClaimFilters(root, f);
    onChange(keys);
  });
}
