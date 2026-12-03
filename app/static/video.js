// One video's result: player, timeline, selected claim and tuple table.
header('analyze');
$('#back').innerHTML = `${ICON.back}Analyze another video`;

const params = new URLSearchParams(location.search);
const videoId = params.get('id');
watchMySet();
let V = null, TAX = null, sel = 0, player = null;

function claimAt(seconds) {
  let best = 0;
  V.claims.forEach((c, i) => { if ((c.start_time ?? 0) <= seconds + 0.5) best = i; });
  return best;
}

function pct(t) {
  const d = V.duration_seconds || 1;
  return Math.min(100, Math.max(0, 100 * (t || 0) / d));
}

function renderTop() {
  const s = V.stats || {};
  const topicAspects = TAX.topics.find(t => t.key === V.topic).aspects.length;
  document.title = `${V.title || V.video_id} · Health Claim Explorer`;
  $('#kind').textContent = V.origin === 'live' ? 'Result · analyzed live' : 'Result · from the collection';
  $('#title').textContent = V.title || V.video_id;
  $('#meta').innerHTML = [
    `<span class="chip meta">${fmtTime(V.duration_seconds)}</span>`,
    `<span class="chip meta">Topic: ${esc(TAX.topicNames[V.topic])}</span>`,
    `<span class="chip meta">${esc((V.language || 'en').toUpperCase())}</span>`,
    `<span class="chip ok">Passed screening</span>`,
  ].join('');
  $('#tiles').innerHTML = `
    <div class="tile"><b>${s.claims ?? V.claims.length}</b><span>atomic claims</span></div>
    <div class="tile"><b>${s.claims_per_minute != null ? s.claims_per_minute.toFixed(1) : '–'}</b><span>claims per minute</span></div>
    <div class="tile"><b>${s.aspects_used ?? 0} of ${topicAspects}</b><span>${esc(V.topic)} aspects used</span></div>`;
  $('#stbar').innerHTML = stanceBar(s.stance || {}) + stanceLegend(s.stance || {});
  const inSet = setEntry(V.video_id);
  const mine = inSet
    ? `<span class="btn-pair"><a class="btn outline" href="/set">${ICON.check.replace('#fff', 'currentColor')}In your set</a>
       <button class="linkbtn" id="remove-set" type="button">Remove</button></span>`
    : `<button class="btn" id="add-set" type="button">${ICON.plus}Add to my set</button>`;
  // Only videos added from the live demo can leave the shared collection; the ones the
  // background run built stay.
  const shared = !V.can_edit_collection ? ''
    : V.in_collection
    ? `<span class="btn-pair"><a class="btn ghost" href="/collection?topic=${encodeURIComponent(V.topic)}&added=${encodeURIComponent(V.video_id)}">In the collection</a>
       ${V.origin === 'live' ? '<button class="linkbtn" id="remove-col" type="button">Remove</button>' : ''}</span>`
    : V.benchmark ? ''
    : `<button class="btn ghost" id="add" type="button">Add to the collection</button>`;
  $('#actions').innerHTML = `${mine}${shared}
    <a class="btn ghost" href="/api/video/${encodeURIComponent(V.video_id)}/tuples.json">${ICON.down}Download tuples (JSON)</a>`;
  $('#note').textContent = (inSet
    ? `This video is in your set (${mySet().length} video${mySet().length === 1 ? '' : 's'}).`
    : `Adding it to your set compares its ${V.claims.length} tuples with your other videos; nothing is recomputed.`)
    + (V.in_collection ? ` It is also part of the shared ${V.topic} collection.` : '')
    + (V.benchmark ? ' It is one of the 60 human-annotated benchmark videos, which are kept out of the shared collection.' : '');
  const removeSetBtn = $('#remove-set');
  if (removeSetBtn) removeSetBtn.addEventListener('click', () => {
    removeSetEntry(V.video_id);
    renderTop();
    $('#note').textContent = 'Removed from your set. You can add it again at any time.';
  });
  const removeColBtn = $('#remove-col');
  if (removeColBtn) removeColBtn.addEventListener('click', async () => {
    removeColBtn.disabled = true;
    try {
      await post('/api/collection/remove', {video_id: V.video_id});
      V.in_collection = false;
      V.collection_videos = Math.max(0, (V.collection_videos || 1) - 1);
      renderTop();
      $('#note').textContent = 'Removed from the collection. Its result stays here, and you can add it again.';
    } catch (err) {
      removeColBtn.disabled = false;
      $('#note').textContent = `Could not remove it: ${err.message}`;
    }
  });
  const setBtn = $('#add-set');
  if (setBtn) setBtn.addEventListener('click', () => {
    if (!topicRoom(V.topic)) { $('#note').textContent = `Your set already has ${SET_MAX_PER_TOPIC} videos on this topic; remove one first.`; return; }
    upsertSetEntry({video_id: V.video_id, state: 'done', title: V.title, topic: V.topic,
                    claims: V.claims.length, done_at: new Date().toISOString()});
    location.href = '/set';
  });
  const addBtn = $('#add');
  if (addBtn) addBtn.addEventListener('click', async () => {
    addBtn.disabled = true;
    try {
      await post('/api/collection/add', {video_id: V.video_id});
      location.href = `/collection?topic=${encodeURIComponent(V.topic)}&added=${encodeURIComponent(V.video_id)}`;
    } catch (err) {
      addBtn.disabled = false;
      $('#note').textContent = `Could not add the video: ${err.message}`;
    }
  });
  $('#dur').textContent = fmtTime(V.duration_seconds);
  const color = {Positive: 'var(--pos)', Negative: 'var(--neg)', Neutral: 'var(--neu-ring)'};
  $('#marks').innerHTML = '<div id="played" style="position:absolute;left:0;top:0;bottom:0;width:0;border-radius:999px;background:#CFE6E8"></div>' +
    V.claims.map(c => `<span style="left:${pct(c.start_time)}%;background:${color[c.stance] || 'var(--line)'}"></span>`).join('');
}

function renderTimeline() {
  const order = [];
  const lanes = {};
  V.claims.forEach((c, i) => {
    const key = c.aspect || '';
    if (!(key in lanes)) { lanes[key] = []; order.push(key); }
    lanes[key].push(i);
  });
  const current = V.claims[sel] ? (V.claims[sel].aspect || '') : null;
  $('#lanes').innerHTML = order.map(a => `
    <div class="lane${a === current ? ' on' : ''}">
      <span class="lbl">${esc(a ? (TAX.aspectNames[a] || a) : 'No aspect label')}</span>
      <div class="track">${lanes[a].map(i => {
        const c = V.claims[i];
        return `<button type="button" class="${esc(c.stance || 'none')}${i === sel ? ' sel' : ''}" data-i="${i}"
          style="left:${pct(c.start_time)}%" aria-label="Claim ${i + 1} at ${fmtTime(c.start_time)}"></button>`;
      }).join('')}</div>
    </div>`).join('');
  const d = V.duration_seconds || 60;
  const step = d <= 150 ? 30 : d <= 600 ? 60 : 120;
  const ticks = [];
  for (let t = 0; t < d - step * 0.3; t += step) ticks.push(t);
  $('#ticks').innerHTML = ticks.map(t => `<span style="left:${pct(t)}%">${fmtTime(t)}</span>`).join('');
}

function renderDetail() {
  const c = V.claims[sel];
  if (!c) { $('#detail').innerHTML = '<p class="empty">No claims were found in this video.</p>'; return; }
  const axes = AXIS_ORDER.map(k => `<dt>${esc(TAX.axisNames[k])}</dt><dd>${esc(c[k] || 'not labeled')}</dd>`).join('');
  $('#detail').innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
      <span style="font-size:13px;font-weight:600;color:var(--muted)">Claim ${sel + 1} of ${V.claims.length} · <span class="mono">${fmtTime(c.start_time)}</span></span>
      ${stanceChip(c.stance)}
    </div>
    <p style="margin:0;font-size:19px;line-height:1.4;font-weight:600">${esc(c.claim)}</p>
    <div class="source"><small>Source sentence${c.sentences && c.sentences.length > 1 ? 's' : ''}</small>
      <span style="font-size:14px;line-height:1.5;color:var(--ink-2)">“${esc(c.source_statement)}”</span></div>
    <button class="btn outline small" id="play" type="button" style="align-self:flex-start">${ICON.play}Play from ${fmtTime(c.start_time)}</button>
    <div style="display:flex;flex-direction:column;gap:2px">
      <span style="font-size:12px;font-weight:600;color:var(--faint)">Aspect</span>
      <span style="font-size:14px;font-weight:600">${esc(c.aspect ? (TAX.aspectNames[c.aspect] || c.aspect) : 'not labeled')}</span>
      ${c.aspect_reasoning ? `<span class="sub">${esc(c.aspect_reasoning)}</span>` : ''}
    </div>
    <div style="display:flex;flex-direction:column;gap:8px;padding-top:12px;border-top:1px solid var(--line-2)">
      <span style="font-size:12px;font-weight:600;color:var(--faint)">Pragmatic profile</span>
      <dl class="kv" style="margin:0">${axes}</dl>
    </div>`;
  $('#play').addEventListener('click', () => seek(c.start_time));
}

function renderTable() {
  $('#table').innerHTML = `
    <div class="tr th"><span>#</span><span>Time</span><span>Atomic claim</span><span>Aspect</span><span>Stance</span>
      <span class="codes">${['Logic', 'Verif.', 'Evid.', 'Cert.', 'Temp.', 'Focus'].map(h => `<span>${h}</span>`).join('')}</span></div>` +
    V.claims.map((c, i) => `
    <button type="button" class="tr${i === sel ? ' sel' : ''}" data-i="${i}">
      <span class="n">${i + 1}</span><span class="tm">${fmtTime(c.start_time)}</span>
      <span class="cl">${esc(c.claim)}</span>
      <span class="as">${esc(c.aspect ? (TAX.aspectNames[c.aspect] || c.aspect) : '–')}</span>
      <span>${stanceChip(c.stance)}</span>${codeChips(c, TAX)}
    </button>`).join('');
  $('#legend').innerHTML = codesLegend(TAX);
}

function select(i, scroll) {
  sel = i;
  renderTimeline();
  renderDetail();
  document.querySelectorAll('#table button.tr').forEach(b => b.classList.toggle('sel', Number(b.dataset.i) === sel));
  if (scroll) document.querySelector(`#table button.tr[data-i="${sel}"]`)?.scrollIntoView({block: 'nearest'});
}

let embedBlocked = false, playerReady = false, pendingSeek = null;
let slotInView = true, miniWanted = false, playing = false, lastSeek = null;

function updateMini() {
  $('#player-box').classList.toggle('mini', !slotInView && miniWanted && !embedBlocked);
}

function seek(t) {
  const start = Math.max(0, Math.floor((t || 0) - 0.5));
  if (embedBlocked) {
    // Some owners disable embedding; then play on YouTube itself, from that moment.
    window.open(`https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}&t=${start}s`, '_blank', 'noopener');
    return;
  }
  if (!playerReady) { pendingSeek = start; return; }  // the player is still loading
  lastSeek = {start, at: Date.now()};
  player.seekTo(start, true);
  player.playVideo();
  miniWanted = true;
  updateMini();
}

// Clicking a claim (a table row or a timeline dot) opens it and plays the video from that moment.
document.addEventListener('click', (e) => {
  const b = e.target.closest('#lanes button, #table button.tr');
  if (!b) return;
  const i = Number(b.dataset.i);
  select(i, b.closest('#lanes'));
  seek(V.claims[i].start_time);
});

$('#mini-close').addEventListener('click', () => {
  miniWanted = false;
  updateMini();
  if (playerReady) player.pauseVideo();
});

// The player docks in the corner while its place on the page is scrolled out of view.
new IntersectionObserver((entries) => {
  slotInView = entries[0].isIntersecting;
  if (slotInView) miniWanted = playing;
  updateMini();
}, {threshold: 0.35}).observe($('#player-slot'));

function loadPlayer() {
  window.onYouTubeIframeAPIReady = () => {
    // Opened from a claim (?t=…): the player starts where that claim was said.
    const startAt = params.get('t') ? {start: Math.max(0, Math.floor((V.claims[sel]?.start_time ?? Number(params.get('t'))) - 0.5))} : {};
    player = new YT.Player('player', {videoId, playerVars: {rel: 0, playsinline: 1, ...startAt},
      events: {
        onReady: () => {
          playerReady = true;
          if (pendingSeek != null) { const t = pendingSeek; pendingSeek = null; seek(t + 0.5); }
        },
        onStateChange: (e) => {
          playing = e.data === YT.PlayerState.PLAYING || e.data === YT.PlayerState.BUFFERING;
          if (playing) miniWanted = true;
          if (e.data === YT.PlayerState.ENDED) miniWanted = false;
          updateMini();
        },
        onError: (e) => {
          if ([2, 5, 100, 101, 150, 153].includes(e.data)) {
            embedBlocked = true;
            updateMini();
            // The error can arrive only when playback starts: honor the click that caused it.
            if (lastSeek && Date.now() - lastSeek.at < 4000) { pendingSeek = lastSeek.start; lastSeek = null; }
            if (pendingSeek != null) { const t = pendingSeek; pendingSeek = null; seek(t + 0.5); }
          }
        },
      }});
    setInterval(() => {
      if (!player || !player.getCurrentTime) return;
      const t = player.getCurrentTime();
      $('#now').textContent = fmtTime(t);
      $('#played').style.width = `${pct(t)}%`;
    }, 500);
  };
  const s = document.createElement('script');
  s.src = 'https://www.youtube.com/iframe_api';
  document.head.appendChild(s);
}

(async () => {
  try {
    if (!videoId) throw new Error('No video was given.');
    [TAX, V] = await Promise.all([taxonomy(), api(`/api/video/${encodeURIComponent(videoId)}`)]);
    if (params.get('t')) sel = claimAt(Number(params.get('t')));
    if (params.get('dup')) {
      $('#error').innerHTML = `<div class="notice good"><p style="margin:0"><strong>Already in our database.</strong>
        These are this video’s saved results; nothing was rerun.</p></div>`;
    }
    for (const id of ['#top', '#middle', '#bottom']) $(id).hidden = false;
    renderTop();
    renderTable();
    select(sel, false);
    loadPlayer();
  } catch (err) {
    $('#error').innerHTML = `<div class="notice bad">${esc(err.message)}</div>`;
  }
})();
