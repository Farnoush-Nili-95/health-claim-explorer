// "My set": the visitor's own videos as one structured representation, per topic.
// Two views:
// - Average of my videos (default): what an average video in the set says. Every video counts
//   equally, so one long video does not dominate.
// - Compare videos: aspects × videos and labels × videos, each cell the share of that
//   video's claims. This scales to the 20 videos a topic may hold.
header('set');

let TAX = null, DATA = {videos: []};
let topic = null, aspect = '';
const filters = {video: '', ...emptyClaimFilters()};  // filters.aspect mirrors aspect
const seenAtLoad = setSeen();
let newest = null;            // the most recently finished video (notice and "+n" badges)
markSetSeen();

const VIEW_KEY = 'hce.setView';
let view = (() => {
  try { return localStorage.getItem(VIEW_KEY) === 'compare' ? 'compare' : 'average'; } catch (e) { return 'average'; }
})();

const shade = (f) => `rgba(11, 110, 121, ${(0.08 + 0.55 * Math.min(1, f)).toFixed(3)})`;
const pctText = (x) => `${Math.round(100 * x)}%`;
const mean = (xs) => xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0;

function videosOf(t) { return DATA.videos.filter(v => v.topic === t); }
function claimsOf(t) { return videosOf(t).flatMap(v => v.claims.map(c => ({...c, video: v}))); }
function countBy(list, key) {
  const out = {};
  for (const x of list) if (x[key]) out[x[key]] = (out[x[key]] || 0) + 1;
  return out;
}

async function load() {
  const list = mySet();
  const ids = list.filter(x => x.state === 'done').map(x => x.video_id);
  DATA = ids.length ? await api(`/api/set?ids=${ids.map(encodeURIComponent).join(',')}`) : {videos: [], missing: []};
  const order = Object.fromEntries(list.map(x => [x.video_id, x.added_at || '']));
  DATA.videos.sort((a, b) => (order[a.video_id] || '').localeCompare(order[b.video_id] || ''));
  const perTopic = {};  // numbers per topic, in the order added: 1, 2, 3 …
  DATA.videos.forEach(v => { v.n = perTopic[v.topic] = (perTopic[v.topic] || 0) + 1; });
  const fresh = list.filter(x => x.state === 'done' && x.done_at && x.done_at > seenAtLoad)
    .sort((a, b) => b.done_at.localeCompare(a.done_at));
  if (fresh.length && DATA.videos.some(v => v.video_id === fresh[0].video_id)) newest = fresh[0].video_id;
}

function renderNotices() {
  const list = mySet();
  const pending = list.filter(x => UNFINISHED.includes(x.state));
  const notes = [];
  if (!list.length) {
    notes.push(`<div class="notice good"><p style="margin:0;flex:999 1 420px"><strong>Your set is empty.</strong> Paste links to a few YouTube videos on the Analyze videos page, or add a topic’s example videos; they appear here when they are ready.</p>
      <a class="btn small" href="/">${ICON.arrow}Analyze videos</a></div>`);
  }
  if (pending.length) {
    notes.push(`<div class="notice good"><span class="mini-spin" style="border-color:#BFE0E3;border-top-color:var(--accent)" aria-hidden="true"></span>
      <p style="margin:0;flex:999 1 420px">${pending.length} video${pending.length > 1 ? 's are' : ' is'} still being analyzed. ${pending.length > 1 ? 'They appear' : 'It appears'} here when ready; this page updates by itself.</p>
      <a href="/" style="flex:none;font-weight:600;text-decoration:none">See progress</a></div>`);
  }
  const v = newest && DATA.videos.find(x => x.video_id === newest);
  if (v) {
    const aspects = new Set(v.claims.map(c => c.aspect).filter(Boolean)).size;
    const others = videosOf(v.topic).length - 1;
    notes.push(`<div class="notice good">
      <span style="flex:none;width:28px;height:28px;border-radius:50%;background:var(--accent);display:inline-flex;align-items:center;justify-content:center">${ICON.check}</span>
      <p style="flex:999 1 420px;margin:0"><strong>Added “${esc(v.title || v.video_id)}”.</strong> Its ${v.claims.length} claims went into ${aspects} of the ${esc(TAX.topicNames[v.topic])} aspects.${others > 0 ? ` The other ${others} video${others > 1 ? 's' : ''} in this topic ${others > 1 ? 'were' : 'was'} not reprocessed.` : ''}</p></div>`);
  }
  $('#notices').innerHTML = notes.join('');
}

function renderTabs() {
  const topics = TAX.topics.filter(t => videosOf(t.key).length);
  $('#tabs').hidden = topics.length < 2;
  $('#tabs').innerHTML = topics.map(t => {
    const n = videosOf(t.key).length;
    return `<button type="button" class="tab" data-topic="${t.key}"${t.key === topic ? ' aria-current="page"' : ''}>
      <b>${esc(t.name)}</b><span>${n} video${n === 1 ? '' : 's'}</span></button>`;
  }).join('');
}

function renderView() {
  document.querySelectorAll('[data-view]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.view === view)));
  const n = videosOf(topic).length;
  $('#view-note').textContent = view === 'average'
    ? `What an average video in your set says; each of your ${n} video${n === 1 ? '' : 's'} counts equally.`
    : `One column per video; each cell is the share of that video’s claims.`;
  // The comparison tables grow with the number of videos: give both cards the full width.
  $('#aspects-card').style.flex = view === 'compare' ? '1 1 100%' : '';
  $('#profile-card').style.flex = view === 'compare' ? '1 1 100%' : '1 1 400px';
  $('#aspect-legend').hidden = view === 'compare';
}

function renderTiles() {
  const vids = videosOf(topic);
  const claims = claimsOf(topic);
  const minutes = vids.reduce((s, v) => s + (v.duration_seconds || 0), 0) / 60;
  const used = new Set(claims.map(c => c.aspect).filter(Boolean)).size;
  const total = TAX.topics.find(t => t.key === topic).aspects.length;
  $('#tiles').innerHTML = `
    <div class="tile"><b>${vids.length}</b><span>video${vids.length === 1 ? '' : 's'} (up to ${SET_MAX_PER_TOPIC})</span></div>
    <div class="tile"><b>${claims.length}</b><span>claims in total</span></div>
    <div class="tile"><b>${vids.length ? (claims.length / vids.length).toFixed(1) : '–'}</b><span>claims per video on average</span></div>
    <div class="tile"><b>${minutes ? (claims.length / minutes).toFixed(1) : '–'}</b><span>claims per minute of video</span></div>
    <div class="tile"><b>${used} of ${total}</b><span>aspects mentioned</span></div>`;
  $('#videos-title').textContent = `Your ${vids.length} video${vids.length === 1 ? '' : 's'} on ${TAX.topicNames[topic]}`;
  $('#videos-sub').textContent = view === 'compare'
    ? 'The numbers match the columns of the comparison tables.'
    : 'Each video counts equally in the averages below.';
  $('#vchips').innerHTML = vids.map(v => {
    const st = {Positive: 0, Neutral: 0, Negative: 0};
    v.claims.forEach(c => { if (st[c.stance] != null) st[c.stance] += 1; });
    return `<div class="vchip">
      <span class="vnum">${v.n}</span>
      <span class="vchip-main"><a href="/video?id=${encodeURIComponent(v.video_id)}" title="${esc(v.title || v.video_id)}"><b>${esc(v.title || v.video_id)}</b></a>
        <span>${fmtTime(v.duration_seconds)} · ${v.claims.length} claims${v.video_id === newest ? ' · new' : ''}</span>
        ${stanceBar(st)}</span>
      <button type="button" class="vremove" data-remove-set="${esc(v.video_id)}" aria-label="Remove “${esc(v.title || v.video_id)}” from your set">${ICON.x}</button></div>`;
  }).join('');
}

// Per aspect: each video's share of its claims, the average share, stance and mentions.
function aspectRows() {
  const vids = videosOf(topic);
  const per = vids.map(v => ({v, n: v.claims.length, by: countBy(v.claims, 'aspect')}));
  const labels = TAX.topics.find(t => t.key === topic).aspects.map(a => a.label)
    .filter(a => per.some(p => p.by[a]));
  return labels.map(a => {
    const shares = per.map(p => (p.n ? (p.by[a] || 0) / p.n : 0));
    const st = {Positive: 0, Neutral: 0, Negative: 0};
    let added = 0;
    for (const v of vids) for (const c of v.claims) {
      if (c.aspect !== a) continue;
      if (st[c.stance] != null) st[c.stance] += 1;
      if (v.video_id === newest) added += 1;
    }
    return {label: a, avg: mean(shares), shares, counts: per.map(p => p.by[a] || 0),
            mentioned: shares.filter(s => s > 0).length, st, added};
  }).sort((x, y) => y.avg - x.avg);
}

function renderAspects() {
  const vids = videosOf(topic);
  const rows = aspectRows();
  const name = (r) => `<span class="mname">${esc(TAX.aspectNames[r.label] || r.label)}${r.added ? `<span class="chip new">+${r.added}</span>` : ''}</span>`;
  if (view === 'average') {
    $('#aspect-sub').textContent = 'Share of an average video’s claims about each aspect, the stance of those claims, and how many of your videos mention it. Click an aspect to see its profile and claims.';
    const max = Math.max(0.0001, ...rows.map(r => r.avg));
    const seg = (n, color) => n ? `<div style="flex:${n} 1 0px;background:${color}"></div>` : '';
    $('#aspects').style.minWidth = '';
    $('#aspects').innerHTML = `<div class="aspects">${rows.map(r => `
      <button type="button" class="arow${r.label === aspect ? ' on' : ''}" data-aspect="${esc(r.label)}" aria-pressed="${r.label === aspect}" style="grid-template-columns:minmax(150px, 260px) minmax(0, 1fr) 92px">
        ${name(r)}
        <span style="display:block;height:14px"><span class="bar" style="width:${(100 * r.avg / max).toFixed(1)}%">${seg(r.st.Positive, 'var(--pos)')}${seg(r.st.Neutral, 'var(--neu)')}${seg(r.st.Negative, 'var(--neg)')}</span></span>
        <span class="aval"><b>${pctText(r.avg)}</b><small>in ${r.mentioned} of ${vids.length}</small></span>
      </button>`).join('')}</div>`;
  } else {
    $('#aspect-sub').textContent = 'Share of each video’s claims about each aspect. Click an aspect to compare its profile and see its claims.';
    const max = Math.max(0.0001, ...rows.flatMap(r => r.shares));
    const cols = `minmax(170px, 1.5fr) 58px repeat(${vids.length}, 48px)`;
    $('#aspects').style.minWidth = `${250 + 54 * vids.length}px`;
    $('#aspects').innerHTML = `<div class="matrix">
      <div class="mrow mhead" style="grid-template-columns:${cols}">
        <span>Aspect</span><span class="mcell">Avg</span>
        ${vids.map(v => `<span class="mcell" title="${esc(v.title)}"><span class="vnum">${v.n}</span></span>`).join('')}
      </div>${rows.map(r => `
      <button type="button" class="mrow${r.label === aspect ? ' on' : ''}" data-aspect="${esc(r.label)}" aria-pressed="${r.label === aspect}" style="grid-template-columns:${cols}">
        ${name(r)}
        <span class="mcell"><b>${pctText(r.avg)}</b></span>
        ${vids.map((v, i) => `<span class="mcell"><span class="mval" style="background:${r.shares[i] ? shade(r.shares[i] / max) : 'transparent'}" title="${esc(v.title)}: ${r.counts[i]} claim${r.counts[i] === 1 ? '' : 's'} (${pctText(r.shares[i])})">${r.shares[i] ? pctText(r.shares[i]) : '·'}</span></span>`).join('')}
      </button>`).join('')}</div>`;
  }
  const all = TAX.topics.find(t => t.key === topic).aspects;
  const used = new Set(rows.map(r => r.label));
  const unused = all.filter(a => !used.has(a.label)).map(a => a.name);
  $('#unused').textContent = unused.length
    ? `Not mentioned in these videos (${unused.length} of ${all.length}): ${unused.join(', ')}.` : 'Every aspect of this topic is mentioned.';
}

function renderProfile() {
  const vids = videosOf(topic);
  const scoped = (v) => v.claims.filter(c => !aspect || c.aspect === aspect);
  const eligible = vids.filter(v => scoped(v).length);
  $('#prof-name').textContent = aspect ? (TAX.aspectNames[aspect] || aspect) : 'All aspects';
  $('#all-aspects').hidden = !aspect;
  // share of video v's (scoped) claims that carry this label; null when v has none in scope
  const share = (v, key, label) => {
    const cs = scoped(v);
    return cs.length ? cs.filter(c => c[key] === label).length / cs.length : null;
  };
  if (!eligible.length) { $('#profile').innerHTML = '<p class="empty">No claims.</p>'; return; }
  if (view === 'average') {
    $('#prof-sub').textContent = `Average over the ${eligible.length} video${eligible.length === 1 ? '' : 's'} with claims${aspect ? ' on this aspect' : ''}; each video counts equally.`;
    $('#profile').innerHTML = TAX.axes.map(axis => {
      const rows = axis.labels.map(l => ({label: l.label, avg: mean(eligible.map(v => share(v, axis.key, l.label)))}))
        .filter(r => r.avg > 0).sort((a, b) => b.avg - a.avg);
      if (!rows.length) return '';
      return `<div class="prof"><span class="ax">${esc(axis.name)}</span>${rows.map(r => `
        <div class="prow"><span>${esc(labelText(r.label))}</span><div class="pb"><div style="width:${(100 * r.avg).toFixed(1)}%"></div></div><span class="pc">${pctText(r.avg)}</span></div>`).join('')}</div>`;
    }).join('');
    return;
  }
  $('#prof-sub').textContent = `Share of each video’s claims${aspect ? ' on this aspect' : ''} with each label; “–” means the video has no claims there.`;
  const cols = `minmax(170px, 1.5fr) 58px repeat(${vids.length}, 48px)`;
  const body = TAX.axes.map(axis => {
    const labels = axis.labels.filter(l => eligible.some(v => share(v, axis.key, l.label)));
    if (!labels.length) return '';
    return `<div class="hm-axis">${esc(axis.name)}</div>` + labels.map(l => {
      const cells = vids.map(v => share(v, axis.key, l.label));
      const avg = mean(cells.filter(x => x !== null));
      return `<div class="mrow" style="grid-template-columns:${cols}"><span class="mname">${esc(labelText(l.label))}</span>
        <span class="mcell"><b>${pctText(avg)}</b></span>
        ${cells.map((x, i) => `<span class="mcell"><span class="mval" style="background:${x ? shade(x) : 'transparent'}" title="${esc(vids[i].title)}: ${x === null ? 'no claims here' : pctText(x)}">${x === null ? '–' : x ? pctText(x) : '·'}</span></span>`).join('')}
      </div>`;
    }).join('');
  }).join('');
  $('#profile').innerHTML = `<div class="tablebox"><div class="matrix" style="min-width:${250 + 54 * vids.length}px">
    <div class="mrow mhead" style="grid-template-columns:${cols}"><span>Label</span><span class="mcell">Avg</span>
      ${vids.map(v => `<span class="mcell" title="${esc(v.title)}"><span class="vnum">${v.n}</span></span>`).join('')}</div>
    ${body}</div></div>`;
}

function renderFilters() {
  const vids = videosOf(topic);
  const video = `<label class="fsel"><span>Video</span><select data-cf="video"><option value="">All</option>
    ${vids.map(v => `<option value="${esc(v.video_id)}"${filters.video === v.video_id ? ' selected' : ''}>${v.n}. ${esc((v.title || v.video_id).slice(0, 50))}</option>`).join('')}</select></label>`;
  $('#filters').innerHTML = claimFilterBar(TAX, topic, filters, video);
  markClaimFilters($('#filters'), filters);
}

function setAspect(value) {
  aspect = filters.aspect = value;
  markClaimFilters($('#filters'), filters);
  renderAspects(); renderProfile(); renderClaims();
}

let SHOWN = [];  // the claims on screen, for the play window

function renderClaims() {
  const list = claimsOf(topic).filter(c => claimMatches(c, filters)
    && (!filters.video || c.video.video_id === filters.video));
  $('#claims-title').textContent = aspect ? `Claims in ${TAX.aspectNames[aspect] || aspect}` : 'All claims';
  $('#claims-sub').textContent = `${list.length} claim${list.length === 1 ? '' : 's'}${list.length > 300 ? ' (the first 300 are shown)' : ''}. Codes: logic, verifiability, evidence, certainty, temporality, focus.`;
  SHOWN = list.slice(0, 300);
  $('#claims').innerHTML = SHOWN.map((c, i) => `
    <div class="citem">
      <div class="main">
        <button type="button" class="claimbtn" data-clip="${i}">${esc(c.claim)}<span class="play-hint">${ICON.play}Play</span></button>
        <span class="from"><span class="vnum small">${c.video.n}</span>${c.video.video_id === newest ? '<span class="chip new">New</span>' : ''}${esc(c.video.title || c.video.video_id)} · <span class="mono">${fmtTime(c.start_time)}</span>${aspect ? '' : ` · ${esc(TAX.aspectNames[c.aspect] || c.aspect || 'no aspect')}`}</span>
      </div>
      ${stanceChip(c.stance)}${codeChips(c, TAX)}
      <a class="open" href="/video?id=${encodeURIComponent(c.video.video_id)}&t=${Math.floor(c.start_time || 0)}">Full analysis</a>
    </div>`).join('') || '<p class="empty">No claims match these filters.</p>';
}

function render() {
  renderNotices();
  const topics = TAX.topics.filter(t => videosOf(t.key).length).map(t => t.key);
  $('#content').hidden = !topics.length;
  if (!topics.length) { $('#tabs').hidden = true; return; }
  const newestTopic = newest && DATA.videos.find(v => v.video_id === newest)?.topic;
  if (!topics.includes(topic)) topic = newestTopic || topics[0];
  if (aspect && !claimsOf(topic).some(c => c.aspect === aspect)) aspect = '';
  filters.aspect = aspect;
  if (filters.video && !videosOf(topic).some(v => v.video_id === filters.video)) filters.video = '';
  renderTabs();
  renderView();
  renderTiles();
  renderAspects();
  renderProfile();
  renderFilters();
  renderClaims();
}

document.addEventListener('click', async (e) => {
  const clip = e.target.closest('[data-clip]');
  if (clip) {
    const c = SHOWN[Number(clip.dataset.clip)];
    openClip({...c, video_id: c.video.video_id, title: c.video.title});
    return;
  }
  const v = e.target.closest('[data-view]');
  if (v) {
    view = v.dataset.view;
    try { localStorage.setItem(VIEW_KEY, view); } catch (err) { /* not remembered */ }
    renderView(); renderTiles(); renderAspects(); renderProfile();
    return;
  }
  const rm = e.target.closest('[data-remove-set]');
  if (rm) {
    const id = rm.dataset.removeSet;
    removeSetEntry(id);
    if (newest === id) newest = null;
    await load();
    render();
    const count = $('.nav .count');
    if (count) count.textContent = mySet().length || '';
    return;
  }
  const tab = e.target.closest('[data-topic]');
  if (tab) { topic = tab.dataset.topic; aspect = ''; filters.video = ''; render(); return; }
  const row = e.target.closest('[data-aspect]');
  if (row) setAspect(row.dataset.aspect === aspect ? '' : row.dataset.aspect);
});
wireClaimFilters($('#filters'), filters, (keys) => {
  if (keys.includes('aspect')) { aspect = filters.aspect; renderAspects(); renderProfile(); }
  renderClaims();
});
$('#all-aspects').addEventListener('click', () => setAspect(''));
$('#new-set').addEventListener('click', async () => {
  if (!(await startNewSet())) return;
  newest = null;
  await load();
  render();
  const count = $('.nav .count');
  if (count) count.remove();
});

// While some of the visitor's videos are still being analyzed, check every few seconds and
// add each one here as soon as it is ready.
async function follow() {
  const pending = mySet().filter(x => UNFINISHED.includes(x.state));
  if (!pending.length) return;
  await Promise.all(pending.map(refreshEntry));
  const finished = pending.filter(x => setEntry(x.video_id)?.state === 'done');
  if (finished.length) {
    await load();
    newest = finished[finished.length - 1].video_id;
    topic = DATA.videos.find(x => x.video_id === newest)?.topic || topic;
    markSetSeen();
    render();
  } else {
    renderNotices();
  }
  setTimeout(follow, 4000);
}

(async () => {
  try {
    TAX = await taxonomy();
    await load();
    render();
    follow();
  } catch (err) {
    $('#notices').innerHTML = `<div class="notice bad">${esc(err.message)}</div>`;
  }
})();
