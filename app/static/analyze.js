// "Analyze videos": add one or more YouTube links to the visitor's set and follow their
// analysis. The analyses run on the server one after another; the set is kept in this
// browser (common.js), so leaving the page and coming back resumes the view.
header('analyze');

const jobs = {};          // video_id -> latest job status from the server
let autoOpen = null;      // a single video submitted and watched on this page: open it when done
let timer = null;

const ID_RE = /(?:v=|youtu\.be\/|shorts\/|embed\/|live\/|\/v\/)([A-Za-z0-9_-]{11})/;
function clientVideoId(text) {
  const t = text.trim();
  if (/^[A-Za-z0-9_-]{11}$/.test(t)) return t;
  const m = ID_RE.exec(t);
  return m ? m[1] : null;
}

function message(html, kind = 'bad') {
  $('#message').innerHTML = html ? `<div class="notice ${kind}">${html}</div>` : '';
}

function render(tax) {
  const list = mySet().slice().sort((a, b) => (b.added_at || '').localeCompare(a.added_at || ''));
  $('#live').hidden = !list.length;
  if (!list.length) return;
  const ready = list.filter(x => x.state === 'done').length;
  const busy = list.filter(x => UNFINISHED.includes(x.state)).length;
  $('#set-sub').textContent = `${list.length} video${list.length === 1 ? '' : 's'} · ${ready} ready${busy ? ` · ${busy} being analyzed` : ''}`;
  $('#open-set').hidden = !ready;
  $('#vlist').innerHTML = list.map(x => {
    const job = jobs[x.video_id];
    const title = x.title || job?.title || x.url || x.video_id;
    const topic = x.topic ? (tax.topicNames[x.topic] || x.topic) : '';
    let icon, meta, extra = '';
    if (x.state === 'done') {
      icon = `<span class="vic done">${ICON.check}</span>`;
      meta = [topic, x.claims != null ? `${x.claims} claims` : ''].filter(Boolean).join(' · ');
      extra = `<a class="vopen" href="/video?id=${encodeURIComponent(x.video_id)}">Open result</a>`;
    } else if (x.state === 'over_limit') {
      icon = `<span class="vic bad">${ICON.cross}</span>`;
      meta = `${topic ? topic + ' · ' : ''}analyzed, but not added: ${x.reason || ''} Remove one, then add it from its result page.`;
      extra = `<a class="vopen" href="/video?id=${encodeURIComponent(x.video_id)}">Open result</a>`;
    } else if (x.state === 'cancelled') {
      icon = '<span class="vic stopped" aria-hidden="true"></span>';
      meta = 'Stopped by you';
      extra = `<button type="button" class="linkbtn" data-again="${esc(x.video_id)}">Analyze again</button>`;
    } else if (x.state === 'rejected' || x.state === 'failed') {
      icon = `<span class="vic bad">${ICON.cross}</span>`;
      meta = `${x.state === 'rejected' ? 'Not analyzed' : 'Failed'}: ${x.reason || ''}`;
    } else {
      const pct = job ? jobPercent(job) : 0;
      icon = '<span class="vic run" aria-hidden="true"></span>';
      meta = job ? jobActivity(job) : 'Waiting…';
      extra = `<div class="progress" style="margin-top:8px"><div style="width:${pct}%"></div></div>`;
    }
    const name = x.state === 'done'
      ? `<a href="/video?id=${encodeURIComponent(x.video_id)}">${esc(title)}</a>` : esc(title);
    const stop = UNFINISHED.includes(x.state) && x.job_id
      ? `<button type="button" class="stopbtn" data-stop="${esc(x.video_id)}">Stop</button>` : '';
    const inline = extra.startsWith('<div') ? extra : '';
    const side = extra && !inline ? extra : '';
    return `<li class="vitem">
      ${icon}
      <div class="vmain"><span class="vtitle">${name}</span><span class="vmeta">${esc(meta)}</span>${inline}</div>
      ${side}${stop}
      <button type="button" class="vremove" data-remove="${esc(x.video_id)}" aria-label="Remove from your set">${ICON.x}</button>
    </li>`;
  }).join('');

  const running = list.find(x => x.state === 'running' && jobs[x.video_id]);
  $('#stream-card').hidden = !running;
  if (running) {
    const claims = jobs[running.video_id].claims_so_far || [];
    $('#stream-title').textContent = running.title ? `“${running.title}”` : '';
    $('#claim-count').textContent = `${claims.length} claim${claims.length === 1 ? '' : 's'}`;
    $('#stream').innerHTML = claims.map(c =>
      `<li><span class="t">${esc(fmtTime(c.start_time))}</span><span>${esc(c.claim)}</span></li>`).join('');
  }
}

// Fill in title and claim count for finished videos (once each).
async function fillDone() {
  for (const x of mySet().filter(e => e.state === 'done' && e.claims == null)) {
    try {
      const v = await api(`/api/video/${encodeURIComponent(x.video_id)}`);
      upsertSetEntry({video_id: x.video_id, title: v.title, topic: v.topic, claims: (v.claims || []).length});
    } catch (e) { /* not available: leave it */ }
  }
}

async function tick(tax) {
  const pending = mySet().filter(x => UNFINISHED.includes(x.state) && x.job_id);
  const results = await Promise.all(pending.map(refreshEntry));
  pending.forEach((x, i) => { if (results[i]) jobs[x.video_id] = results[i]; });
  await fillDone();
  render(tax);
  if (autoOpen) {
    const e = setEntry(autoOpen);
    if (e && e.state === 'done') { location.href = `/video?id=${encodeURIComponent(autoOpen)}`; return; }
    if (!e || !UNFINISHED.includes(e.state)) autoOpen = null;
  }
  clearTimeout(timer);
  if (mySet().some(x => UNFINISHED.includes(x.state))) timer = setTimeout(() => tick(tax), 2000);
}

$('#form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const tax = await taxonomy();
  message('');
  const raw = $('#urls').value.split(/[\s,]+/).map(s => s.trim()).filter(Boolean);
  const seen = new Set(), links = [], bad = [];
  for (const r of raw) {
    const id = clientVideoId(r);
    if (!id) { bad.push(r); continue; }
    if (!seen.has(id)) { seen.add(id); links.push({id, url: r}); }
  }
  const inSet = links.filter(l => setEntry(l.id));
  let fresh = links.filter(l => !setEntry(l.id));
  const notes = [];
  if (fresh.length > 5) { notes.push(`Only the first 5 links were added; add the rest afterwards.`); fresh = fresh.slice(0, 5); }
  // A chosen topic is checked now; an auto-detected one when its topic is known (common.js).
  const chosen = $('#topic').value;
  if (chosen !== 'auto' && fresh.length > topicRoom(chosen)) {
    notes.push(`Your set holds up to ${SET_MAX_PER_TOPIC} videos per topic; remove some to add more.`);
    fresh = fresh.slice(0, topicRoom(chosen));
  }
  $('#go').disabled = true;
  let started = 0, cached = 0;
  for (const l of fresh) {
    try {
      const res = await post('/api/analyze', {url: l.url, topic: $('#topic').value});
      if (res.duplicate) {
        upsertSetEntry({video_id: res.video_id, state: 'done', title: res.title, topic: res.topic,
                        claims: res.claims, done_at: new Date().toISOString(), url: l.url});
        cached += 1;
      } else {
        upsertSetEntry({video_id: res.video_id, job_id: res.job_id, state: 'queued', url: l.url,
                        topic_choice: $('#topic').value});
        started += 1;
      }
    } catch (err) {
      bad.push(`${l.url} (${err.message})`);
    }
  }
  $('#go').disabled = false;
  $('#urls').value = '';
  autoOpen = (fresh.length === 1 && started === 1 && mySet().length === 1) ? fresh[0].id : null;
  const parts = [];
  if (started) parts.push(`${started} video${started > 1 ? 's are' : ' is'} being analyzed`);
  if (cached) parts.push(`${cached} ${cached > 1 ? 'are' : 'is'} already in our database and ready now`);
  if (inSet.length) parts.push(`${inSet.length} ${inSet.length > 1 ? 'were' : 'was'} already in your set`);
  let html = parts.length ? `<p style="margin:0;flex:999 1 420px"><strong>Added to your set.</strong> ${esc(parts.join('; '))}.${notes.length ? ' ' + esc(notes.join(' ')) : ''}</p>` : '';
  if (bad.length) html += `<p style="margin:0;flex:999 1 420px">Not added: ${bad.map(esc).join(', ')}. Check that these are YouTube video links.</p>`;
  if (html) message(html, bad.length && !parts.length ? 'bad' : 'good');
  tick(tax);
});

document.addEventListener('click', async (e) => {
  const tax = await taxonomy();
  const rm = e.target.closest('[data-remove]');
  if (rm) {
    const entry = setEntry(rm.dataset.remove);
    // Removing a video that is still being analyzed also stops its analysis.
    if (entry && UNFINISHED.includes(entry.state) && entry.job_id) {
      post(`/api/jobs/${entry.job_id}/cancel`, {}).catch(() => {});
    }
    removeSetEntry(rm.dataset.remove);
    render(tax);
    return;
  }
  const stop = e.target.closest('[data-stop]');
  if (stop) {
    const entry = setEntry(stop.dataset.stop);
    stop.disabled = true;
    stop.textContent = 'Stopping…';
    try {
      await post(`/api/jobs/${entry.job_id}/cancel`, {});
      upsertSetEntry({video_id: entry.video_id, state: 'cancelled'});
      if (autoOpen === entry.video_id) autoOpen = null;
    } catch (err) {
      message(`Could not stop it: ${esc(err.message)}`);
    }
    render(tax);
    return;
  }
  const again = e.target.closest('[data-again]');
  if (again) {
    const entry = setEntry(again.dataset.again);
    again.disabled = true;
    try {
      const url = entry.url || `https://www.youtube.com/watch?v=${entry.video_id}`;
      const res = await post('/api/analyze', {url, topic: entry.topic_choice || 'auto'});
      if (res.duplicate) {
        upsertSetEntry({video_id: res.video_id, state: 'done', title: res.title, topic: res.topic,
                        claims: res.claims, done_at: new Date().toISOString()});
      } else {
        upsertSetEntry({video_id: res.video_id, job_id: res.job_id, state: 'queued'});
      }
    } catch (err) {
      message(`Could not start it again: ${esc(err.message)}`);
    }
    tick(tax);
  }
});

let EXAMPLES = [];

async function loadExamples(tax) {
  EXAMPLES = await api('/api/examples');
  renderExamples(tax);
}

function renderExamples(tax) {
  const items = EXAMPLES;
  $('#examples-card').hidden = !items.length;
  if (!items.length) return;
  const card = (x, showTopic) => `
    <a class="example" href="/video?id=${encodeURIComponent(x.video_id)}">
      <b>${esc(x.title || x.video_id)}</b>
      <span>${showTopic ? `${esc(tax.topicNames[x.topic] || x.topic)} · ` : ''}${fmtTime(x.duration_seconds)} · ${x.claims} claims${setEntry(x.video_id) ? ' · in your set' : ''}</span>
    </a>`;
  // Grouped by topic (in the site's topic order) once there are videos from two or more topics.
  const groups = tax.topics.map(t => ({topic: t, videos: items.filter(x => x.topic === t.key)}))
    .filter(g => g.videos.length);
  if (groups.length < 2) {
    $('#examples').innerHTML = `<div class="examples">${items.map(x => card(x, true)).join('')}</div>`;
    return;
  }
  $('#examples').innerHTML = groups.map(g => {
    const missing = g.videos.filter(x => !setEntry(x.video_id)).length;
    return `<section class="example-group">
      <h3>${esc(g.topic.name)} <span>${g.videos.length} video${g.videos.length === 1 ? '' : 's'}</span>
        ${missing ? `<button type="button" class="linkbtn" data-add-examples="${g.topic.key}" style="min-height:32px;margin-left:auto">${ICON.plus}Add these to my set</button>` : ''}</h3>
      <div class="examples">${g.videos.map(x => card(x, false)).join('')}</div>
    </section>`;
  }).join('');
}

document.addEventListener('click', async (e) => {
  const b = e.target.closest('[data-add-examples]');
  if (!b) return;
  const tax = await taxonomy();
  const now = new Date().toISOString();
  let added = 0;
  for (const x of EXAMPLES.filter(v => v.topic === b.dataset.addExamples)) {
    if (setEntry(x.video_id)) continue;
    if (!topicRoom(x.topic)) break;
    upsertSetEntry({video_id: x.video_id, state: 'done', title: x.title, topic: x.topic, claims: x.claims, done_at: now});
    added += 1;
  }
  message(added
    ? `<p style="margin:0;flex:999 1 420px"><strong>Added ${added} example video${added > 1 ? 's' : ''} to your set.</strong></p><a class="btn small" href="/set">${ICON.arrow}Open your set</a>`
    : `Your set already has ${SET_MAX_PER_TOPIC} videos on this topic. Remove some, or start a new set.`, added ? 'good' : 'bad');
  render(tax);
  renderExamples(tax);
});

$('#new-set').addEventListener('click', async () => {
  if (await startNewSet()) {
    const tax = await taxonomy();
    message('');
    render(tax);
    renderExamples(tax);
  }
});

(async () => {
  const tax = await taxonomy();
  // An old link with ?job=… (from before the set existed) still works.
  const fromUrl = new URLSearchParams(location.search).get('job');
  if (fromUrl) {
    try {
      const job = await api(`/api/jobs/${fromUrl}`);
      if (job.video_id && !setEntry(job.video_id)) upsertSetEntry({video_id: job.video_id, job_id: fromUrl, state: job.state});
    } catch (e) { /* unknown job */ }
    history.replaceState(null, '', '/');
  }
  render(tax);
  tick(tax);
  loadExamples(tax).catch(() => {});
})();
