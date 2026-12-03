// The collection, per topic. Two views:
// - Aspects and claims: aspects by stance, the six-axis profile and the claims, which can be
//   filtered by text, aspect, stance and every axis.
// - All videos: every video of the topic, searchable, each of which can be added to the
//   visitor's set.
header('collection');
watchMySet();

const params = new URLSearchParams(location.search);
let topic = params.get('topic') || 'TRT';
const added = params.get('added') || '';
let view = params.get('view') === 'videos' ? 'videos' : 'overview';
let TAX = null, DATA = null, OVERVIEW = null;
const filters = emptyClaimFilters();
filters.aspect = params.get('aspect') || '';
let offset = 0;
const PAGE = 20;
const vlist = {q: '', sort: 'claims', offset: 0};
const VPAGE = 12;

function setUrl() {
  const p = new URLSearchParams({topic});
  if (added) p.set('added', added);
  if (filters.aspect) p.set('aspect', filters.aspect);
  if (view === 'videos') p.set('view', 'videos');
  history.replaceState(null, '', `/collection?${p}`);
}

function renderTabs() {
  const suffix = view === 'videos' ? '&view=videos' : '';
  $('#tabs').innerHTML = OVERVIEW.map(t => `
    <a class="tab" href="/collection?topic=${t.topic}${suffix}"${t.topic === topic ? ' aria-current="page"' : ''}>
      <b>${esc(TAX.topicNames[t.topic])}</b><span>${t.videos.toLocaleString()} video${t.videos === 1 ? '' : 's'} · ${t.claims.toLocaleString()} claims</span>
    </a>`).join('');
}

function renderHeader() {
  const d = DATA;
  if (d.added) {
    $('#added').innerHTML = `<div class="notice good">
      <span style="flex:none;width:28px;height:28px;border-radius:50%;background:var(--accent);display:inline-flex;align-items:center;justify-content:center">${ICON.check}</span>
      <p style="flex:999 1 420px;margin:0"><strong>Added “${esc(d.added.title)}”.</strong> Its ${d.added.claims} claims went into ${d.added.aspects} of the existing ${esc(topic)} aspects.${d.videos > 1 ? ` The other ${(d.videos - 1).toLocaleString()} video${d.videos === 2 ? ' was' : 's were'} not reprocessed.` : ''}</p>
      <a href="/" style="flex:none;display:inline-flex;align-items:center;min-height:44px;font-size:14px;font-weight:600;text-decoration:none">Analyze another video</a>
      ${d.can_edit ? '<button class="pill" type="button" id="undo">Remove it again</button>' : ''}</div>`;
    if (d.can_edit) $('#undo').addEventListener('click', async () => {
      try { await post('/api/collection/remove', {video_id: added}); location.href = `/video?id=${encodeURIComponent(added)}`; }
      catch (err) { alert(err.message); }
    });
  }
  const plus = (n) => d.added ? `<span class="delta">+${n}</span>` : '';
  $('#tiles').innerHTML = `
    <div class="tile"><span><b>${d.videos.toLocaleString()}</b>${plus(1)}</span><span>video${d.videos === 1 ? '' : 's'}</span></div>
    <div class="tile"><span><b>${d.claims.toLocaleString()}</b>${d.added ? plus(d.added.claims) : ''}</span><span>atomic claims</span></div>
    <div class="tile"><b>${d.claims_per_minute ?? '–'}</b><span>claims per minute of video</span></div>
    <div class="tile"><b>${d.aspects_used} of ${d.aspects_total}</b><span>aspects in use</span></div>`;
  $('#videos-btn').textContent = `All videos (${d.videos.toLocaleString()})`;
}

function renderView() {
  for (const b of document.querySelectorAll('[data-view]')) b.setAttribute('aria-pressed', String(b.dataset.view === view));
  $('#overview').hidden = view !== 'overview';
  $('#videos-view').hidden = view !== 'videos';
  const n = topicCount(topic);
  $('#view-note').textContent = view === 'videos'
    ? `Add any video to your set to see it next to your own. Your set has ${n} of ${SET_MAX_PER_TOPIC} videos on this topic.`
    : '';
}

// ---------------------------------------------------------------- aspects and claims

function renderAspects() {
  const max = Math.max(1, ...DATA.aspects.map(a => a.total));
  $('#aspect-sub').textContent = DATA.added
    ? 'Claims per aspect; a badge shows what the new video added. Click an aspect to see its profile and claims.'
    : 'Claims per aspect. Click an aspect to see its profile and claims.';
  const seg = (n, color) => n ? `<div style="flex:${n} 1 0px;background:${color}"></div>` : '';
  $('#aspects').innerHTML = DATA.aspects.map(a => `
    <button type="button" class="arow${a.label === filters.aspect ? ' on' : ''}" data-aspect="${esc(a.label)}" aria-pressed="${a.label === filters.aspect}">
      <span class="nm">${esc(a.name)}${a.added ? `<span class="chip new">+${a.added}</span>` : ''}</span>
      <span style="display:block;height:14px"><span class="bar" style="width:${(100 * a.total / max).toFixed(1)}%">${seg(a.Positive, 'var(--pos)')}${seg(a.Neutral, 'var(--neu)')}${seg(a.Negative, 'var(--neg)')}</span></span>
      <span class="tot">${a.total.toLocaleString()}</span>
    </button>`).join('');
}

async function renderProfile() {
  const p = await api(`/api/collection/${topic}/profile?aspect=${encodeURIComponent(filters.aspect)}`);
  $('#prof-name').textContent = p.name;
  const st = p.stance || {};
  $('#prof-sub').textContent = `${p.claims.toLocaleString()} claims · ${st.Positive || 0} positive · ${st.Neutral || 0} neutral · ${st.Negative || 0} negative`;
  $('#all-aspects').hidden = !filters.aspect;
  $('#profile').innerHTML = p.claims ? p.axes.map(axis => {
    const total = axis.rows.reduce((s, r) => s + r.count, 0) || 1;
    return `<div class="prof"><span class="ax">${esc(axis.name)}</span>${axis.rows.map(r => `
      <div class="prow"><span>${esc(labelText(r.label))}</span><div class="pb"><div style="width:${(100 * r.count / total).toFixed(1)}%"></div></div>
      <span class="pc">${Math.round(100 * r.count / total)}%</span></div>`).join('')}</div>`;
  }).join('') : '<p class="empty">No claims yet.</p>';
}

function renderFilters() {
  $('#filters').innerHTML = claimFilterBar(TAX, topic, filters);
  markClaimFilters($('#filters'), filters);
}

let SHOWN = [];  // the claims on screen, for the play window
let claimsRequest = 0;

async function renderClaims() {
  const mine = ++claimsRequest;
  const q = new URLSearchParams({...filters, added, limit: PAGE, offset});
  const r = await api(`/api/collection/${topic}/claims?${q}`);
  if (mine !== claimsRequest) return;  // a newer filter change is on its way
  const filtered = Object.keys(filters).some(k => filters[k]);
  $('#claims-title').textContent = filters.aspect ? `Claims in ${TAX.aspectNames[filters.aspect] || filters.aspect}` : `Claims in ${TAX.topicNames[topic]}`;
  $('#claims-sub').textContent = r.total
    ? `Showing ${offset + 1}–${offset + r.claims.length} of ${r.total.toLocaleString()}${filtered ? ' matching' : ''} claims, mixed across videos. Codes: logic, verifiability, evidence, certainty, temporality, focus.`
    : 'No claims match.';
  SHOWN = r.claims;
  $('#claims').innerHTML = r.claims.map((c, i) => `
    <div class="citem">
      <div class="main">
        <button type="button" class="claimbtn" data-clip="${i}">${esc(c.claim)}<span class="play-hint">${ICON.play}Play</span></button>
        <span class="from">${c.is_new ? '<span class="chip new">New</span>' : ''}${esc(c.title || c.video_id)} · <span class="mono">${fmtTime(c.start_time)}</span>${filters.aspect ? '' : ` · ${esc(TAX.aspectNames[c.aspect] || c.aspect || 'no aspect')}`}</span>
      </div>
      ${stanceChip(c.stance)}${codeChips(c, TAX)}
      <a class="open" href="/video?id=${encodeURIComponent(c.video_id)}&t=${Math.floor(c.start_time || 0)}">Full analysis</a>
    </div>`).join('') || '<p class="empty">No claims match these filters.</p>';
  $('#pager').innerHTML = pager(offset, PAGE, r.total, 'claims');
}

function pager(at, size, total, name) {
  const prev = at > 0, next = at + size < total;
  return (prev || next) ? `
    <button class="pill" type="button" data-page="${name}:-1"${prev ? '' : ' disabled'}>Previous</button>
    <span>Page ${Math.floor(at / size) + 1} of ${Math.ceil(total / size)}</span>
    <button class="pill" type="button" data-page="${name}:1"${next ? '' : ' disabled'}>Next</button>` : '';
}

function selectAspect(value) {
  filters.aspect = value;
  offset = 0;
  setUrl();
  markClaimFilters($('#filters'), filters);
  renderAspects();
  renderProfile();
  renderClaims();
}

// ---------------------------------------------------------------- all videos

let VIDS = [];
let videosRequest = 0;

async function loadVideos() {
  const mine = ++videosRequest;
  const q = new URLSearchParams({q: vlist.q, sort: vlist.sort, limit: VPAGE, offset: vlist.offset});
  const r = await api(`/api/collection/${topic}/videos?${q}`);
  if (mine !== videosRequest) return;
  VIDS = r.videos;
  $('#videos-title').textContent = `Videos on ${TAX.topicNames[topic]}`;
  $('#videos-sub').textContent = r.total
    ? `Showing ${vlist.offset + 1}–${vlist.offset + r.videos.length} of ${r.total.toLocaleString()}${vlist.q ? ' matching' : ''}. Each video’s stance mix and its two largest aspects.`
    : 'No videos match.';
  drawVideos();
  $('#vpager').innerHTML = pager(vlist.offset, VPAGE, r.total, 'videos');
}

function setControl(v, i) {
  const e = setEntry(v.video_id);
  if (e && !NOT_IN_SET.includes(e.state)) {
    return `<span class="inset">${ICON.check}In my set</span><button class="linkbtn" type="button" data-set-remove="${i}">Remove</button>`;
  }
  if (!topicRoom(topic)) {
    return `<button class="pill" type="button" disabled title="Your set already has ${SET_MAX_PER_TOPIC} videos on this topic">Set is full</button>`;
  }
  return `<button class="pill addset" type="button" data-set-add="${i}">${ICON.plus}Add to my set</button>`;
}

function drawVideos() {
  $('#vlist').innerHTML = VIDS.map((v, i) => {
    const n = v.n_claims || 0, minutes = (v.duration_seconds || 0) / 60;
    const st = v.stance, total = st.Positive + st.Neutral + st.Negative;
    const pct = (k) => total ? Math.round(100 * st[k] / total) : 0;
    return `<div class="vrow">
      <div class="vmain">
        <a href="/video?id=${encodeURIComponent(v.video_id)}"><b>${esc(v.title || v.video_id)}</b></a>
        <span class="vmeta"><span class="mono">${fmtTime(v.duration_seconds)}</span> · ${n.toLocaleString()} claims${minutes ? ` · ${(n / minutes).toFixed(1)} per minute` : ''}</span>
        ${v.top_aspects.length ? `<span class="vmeta">Mostly ${v.top_aspects.map(a => `${esc(a.name)} ${Math.round(100 * a.share)}%`).join(', ')}</span>` : ''}
      </div>
      <div class="vstance" title="${pct('Positive')}% positive, ${pct('Neutral')}% neutral, ${pct('Negative')}% negative">
        ${stanceBar(st)}
        <span><span class="dot Positive"></span>${pct('Positive')}% <span class="dot Neutral"></span>${pct('Neutral')}% <span class="dot Negative"></span>${pct('Negative')}%</span>
      </div>
      <div class="vact">${setControl(v, i)}</div>
    </div>`;
  }).join('') || '<p class="empty">No videos match this search.</p>';
}

function afterSetChange() {
  updateSetCount();
  drawVideos();
  renderView();
}

// ---------------------------------------------------------------- events

document.addEventListener('click', (e) => {
  const clip = e.target.closest('[data-clip]');
  if (clip) { openClip(SHOWN[Number(clip.dataset.clip)]); return; }
  const v = e.target.closest('[data-view]');
  if (v) {
    view = v.dataset.view;
    setUrl(); renderTabs(); renderView();
    if (view === 'videos' && !VIDS.length) loadVideos();
    return;
  }
  const row = e.target.closest('.arow');
  if (row) { selectAspect(row.dataset.aspect === filters.aspect ? '' : row.dataset.aspect); return; }
  const page = e.target.closest('[data-page]');
  if (page) {
    const [name, step] = page.dataset.page.split(':');
    if (name === 'claims') { offset += Number(step) * PAGE; renderClaims(); }
    else { vlist.offset += Number(step) * VPAGE; loadVideos(); }
    page.closest('.card').scrollIntoView({block: 'start'});
    return;
  }
  const add = e.target.closest('[data-set-add]');
  if (add) {
    const vid = VIDS[Number(add.dataset.setAdd)];
    if (topicRoom(topic)) {
      upsertSetEntry({video_id: vid.video_id, state: 'done', title: vid.title, topic,
                      claims: vid.n_claims, done_at: new Date().toISOString()});
    }
    afterSetChange();
    return;
  }
  const rm = e.target.closest('[data-set-remove]');
  if (rm) { removeSetEntry(VIDS[Number(rm.dataset.setRemove)].video_id); afterSetChange(); }
});

wireClaimFilters($('#filters'), filters, (keys) => {
  offset = 0;
  if (keys.includes('aspect')) { setUrl(); renderAspects(); renderProfile(); }
  renderClaims();
});
let titleTimer = null;
$('#vq').addEventListener('input', (e) => {
  clearTimeout(titleTimer);
  titleTimer = setTimeout(() => { vlist.q = e.target.value; vlist.offset = 0; loadVideos(); }, 300);
});
$('#vsort').addEventListener('change', (e) => { vlist.sort = e.target.value; vlist.offset = 0; loadVideos(); });
$('#all-aspects').addEventListener('click', () => selectAspect(''));
// The set may change in another tab (or a video finishes there).
window.addEventListener('storage', (e) => { if (e.key === SET_KEY && VIDS.length) afterSetChange(); });

(async () => {
  try {
    TAX = await taxonomy();
    if (!TAX.topicNames[topic]) topic = 'TRT';
    [DATA, OVERVIEW] = await Promise.all([
      api(`/api/collection/${topic}?added=${encodeURIComponent(added)}`), api('/api/overview')]);
    if (!filters.aspect && DATA.added) {
      const hit = DATA.aspects.filter(a => a.added).sort((a, b) => b.added - a.added)[0];
      if (hit) filters.aspect = hit.label;
    }
    if (filters.aspect && !DATA.aspects.some(a => a.label === filters.aspect)) filters.aspect = '';
    setUrl();
    renderTabs();
    renderHeader();
    renderView();
    renderAspects();
    renderFilters();
    await Promise.all([renderProfile(), renderClaims(), view === 'videos' ? loadVideos() : null]);
  } catch (err) {
    $('#tiles').innerHTML = `<div class="notice bad">${esc(err.message)}</div>`;
  }
})();
