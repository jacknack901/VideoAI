/* 本機 AI 工具：AI 圖片、圖片變影片、AI 作曲、動畫範本、配音。全部在自己的電腦跑，不用 Claude 用量。 */
let AI = null, VO = { patches: [] }, AIJ = [], aiPoll = null, AN = null, GEN = { size: null, style: 'none', n: 1 }, GV = null, GVo = { sec: 5, quality: 'low', prompt: '' }, MU = { mood: '輕快', len: 'fit', extra: '', lyrics: '' }, vSam = null, vDraft = {}, AVIEW = 'mine';
const aiErr = r => { if (r && r.error) { toast(r.error); return true; } return false; };
const nowPos = () => { let r = v.currentTime; if (mode === 'edit') { const k = editToRaw(rawToEdit(r)); if (Math.abs(k - r) > .05) r = k + .01; } const [c, ct] = clipTime(r); return { c, t: Math.round(ct * 100) / 100, pid: nearestPid(r) }; };
async function loadAI() { try { AI = await jget('/api/ai'); AIJ = AI.jobs; VO.patches = AI.patches; tlSig = ''; if (busyAI()) pollAI(); } catch (e) { AI = null; } return AI; }
const busyAI = () => AIJ.some(j => j.state === 'run' || j.state === 'wait') || (AI && AI.tools.job.running);
const aiRedraw = () => { if (CUR === 'assets' && AVIEW === 'ai') drawGen(); else if (CUR === 'anim') drawAnimMsg(); else if (CUR === 'voice') drawVoice(); else if (CUR === 'music') drawMusic(); };
const keepIn = (el, f) => { const a = document.activeElement, id = a && el.contains(a) && /INPUT|TEXTAREA/.test(a.tagName) ? a.id : null, s = id ? [a.selectionStart, a.selectionEnd] : null, top = el.parentElement.scrollTop; f(); if (id && document.getElementById(id)) { const n = document.getElementById(id); n.focus(); try { n.setSelectionRange(...s); } catch (e) { } } el.parentElement.scrollTop = top; };
function pollAI() {
  if (aiPoll) return aiPoll;
  aiPoll = (async () => {
    const seen = new Set(AIJ.filter(j => !/run|wait/.test(j.state)).map(j => j.id)); let was = AI && AI.tools.job.running;
    for (;;) {
      await new Promise(r => setTimeout(r, 1200)); let j; try { j = await jget('/api/ai_jobs'); } catch (e) { continue; }
      AIJ = j.jobs; const inst = !!j.install.running; if (AI) AI.tools.job = { ...AI.tools.job, ...j.install, running: inst };
      const fin = AIJ.filter(x => !/run|wait/.test(x.state) && !seen.has(x.id)); fin.forEach(x => seen.add(x.id));
      if (fin.length || was && !inst) { await loadAI(); if (was && !inst) toast(AI.tools.err || '安裝完成，可以用了'); }
      was = inst; for (const x of fin) await jobDone(x);
      aiRedraw(); if (!busyAI()) break;
    }
    aiPoll = null;
  })(); return aiPoll;
}
const JWAIT = {}, JFAIL = {};
async function make(kind, p, done, fail) { await save(false, true); const r = await post2('/api/ai_make', { kind, p }); if (fail && r.error) return fail(r.error); if (aiErr(r)) return; if (done) JWAIT[r.id] = done; if (fail) JFAIL[r.id] = fail; AIJ.push({ id: r.id, kind, state: 'wait', msg: '排隊中', name: '' }); pollAI(); aiRedraw(); return r.id; }
async function jobDone(x) {
  const f = JWAIT[x.id], ng = JFAIL[x.id]; delete JWAIT[x.id]; delete JFAIL[x.id]; if (ng && x.state !== 'done') { if (x.state === 'err') post2('/api/ai_dismiss', {}).catch(() => { }); return ng(x.msg); }
  if (x.state === 'err') return toast(`${x.name}沒有做成：${x.msg}`); if (x.state !== 'done') return;
  if (f) await f(x.result); else if (x.kind === 'image' || x.kind === 'video') toast(`${x.name}做好了，在素材的「AI 產生」裡`);
}
const jobRow = ks => AIJ.filter(j => ks.includes(j.kind) && j.state !== 'done' && j.state !== 'cancel').map(j => `<div class="aij ${j.state}"><span>${j.state === 'err' ? '' : ''}${esc2(j.name)}：${esc2(j.msg)}</span>${j.state === 'err' ? '<button data-ai="dismiss">知道了</button>' : `<button data-ai="stop" data-id="${j.id}">取消</button>`}</div>`).join('');
const NEED = { hyper: '會動的標題、價格、排名、比較圖。透明背景，直接疊在影片上。', image: '打字產生圖片，適合背景、情境圖、示意圖。', music: '選氣氛就能作曲，長度跟影片一樣。模型是 MIT 授權，可以商用。', video: '讓一張圖片動起來，做成 2 到 8 秒的 B 畫面。' };
function needBox(k) {
  const T_ = AI.tools, t = T_.tools[k], j = T_.job, mine = j.running && j.what === k, D = T_.drives, cur = D.find(d => d.dir.toLowerCase() === T_.dir.toLowerCase()), free = cur ? cur.free : null;
  const inUse = Object.values(T_.tools).some(x => x.ok), w = [];
  if (k === 'video' && T_.ram < 48) w.push(`你的電腦有 ${T_.ram} GB 記憶體，這個模型建議 64 GB。可能會非常慢或跑不動，建議先裝其他工具。`);
  if (k !== 'hyper' && !T_.gpu) w.push('沒有偵測到 NVIDIA 顯示卡。'); else if (k !== 'hyper' && parseInt(T_.gpu.driver) < 580) w.push(`顯示卡驅動要先更新到 580 以上（現在是 ${T_.gpu.driver}）。`);
  if (free != null && free < t.gb + 5) w.push(`這個磁碟剩 ${Math.round(free)} GB，不夠裝。`);
  return `<div class="need"><b>${esc2(t.name)} 還沒安裝</b><p>${NEED[k]}免費，在你的電腦跑，不用 Claude 用量。${k === 'video' ? '一段可能要好幾分鐘到幾十分鐘。' : ''}</p>
    ${mine ? `<div class="aibar"><i style="width:${j.pct || 0}%"></i></div><p>${Math.round(j.pct || 0)}%　${esc2(j.msg || '')}</p><p class="dimt">可以先關掉剪輯器，安裝會繼續。</p><button data-ai="instx">取消安裝</button>`
      : `<div class="rw"><span class="dimt">需要約 ${Math.ceil(t.gb)} GB，裝在</span><select id="aiDrv" ${inUse ? 'disabled title="已經有工具裝在這裡，會放在一起"' : ''}>${D.map(d => `<option value="${esc2(d.dir)}" ${cur === d ? 'selected' : ''}>${d.name}（剩 ${Math.round(d.free)} GB）</option>`).join('')}${cur ? '' : `<option selected value="${esc2(T_.dir)}">${esc2(T_.dir)}</option>`}</select></div>
      ${w.map(x => `<p class="warn">${esc2(x)}</p>`).join('')}${T_.err && j.what === k ? `<p class="warn">上次沒有裝完：${esc2(T_.err)}</p>` : ''}
      <button class="primary" data-ai="inst" data-k="${k}" ${j.running ? 'disabled' : ''}>${j.running ? '等另一個安裝完' : '安裝'}</button>`}</div>`;
}
document.addEventListener('click', async e => {
  const b = e.target.closest('[data-ai]'); if (!b) return; const a = b.dataset.ai;
  if (a === 'inst') { b.disabled = true; const d = $('#aiDrv'); if (d && !d.disabled && d.value !== AI.tools.dir) if (aiErr(await post2('/api/ai_dir', { dir: d.value }))) return; if (aiErr(await post2('/api/ai_install', { what: b.dataset.k }))) return; await loadAI(); AI.tools.job.running = true; pollAI(); aiRedrawAll(); }
  else if (a === 'instx') { b.disabled = true; await post2('/api/ai_install_cancel'); toast('正在停止安裝…'); }
  else if (a === 'stop') { b.disabled = true; await post2('/api/ai_cancel', { id: b.dataset.id }); pollAI(); }
  else if (a === 'dismiss') { await post2('/api/ai_dismiss'); AIJ = AIJ.filter(j => /run|wait/.test(j.state)); aiRedraw(); }
});
document.addEventListener('change', async e => { if (e.target.id === 'aiDrv') { if (!aiErr(await post2('/api/ai_dir', { dir: e.target.value }))) { await loadAI(); aiRedrawAll(); } } });
const aiRedrawAll = () => { if (CUR === 'anim') drawAnim(); else aiRedraw(); };
const optB = (m, cur, k) => `<div class="opts" data-o="${k}">${Object.entries(m).map(([a, n]) => `<button data-v="${a}" class="${String(cur) === a ? 'on' : ''}">${n}</button>`).join('')}</div>`;

// ================= 素材 → AI 產生 =================
const _renderAssets = renderAssets;
renderAssets = function () {
  _renderAssets(); const P_ = $('#assetsPane');
  P_.insertAdjacentHTML('afterbegin', `<div class="seg aseg"><button data-av="mine" class="${AVIEW === 'mine' ? 'on' : ''}">我的素材</button><button data-av="ai" class="${AVIEW === 'ai' ? 'on' : ''}">AI 產生</button></div>`);
  const on = {}; A.placements.forEach(p => on[p.key] = 1); P_.querySelectorAll('.acard').forEach(c => { const a = aByKey[c.dataset.key]; if (a && a.hf && !on[a.key]) c.remove(); });
  P_.querySelectorAll('.sgq').forEach(q => { const i = q.querySelector('input'); q.insertAdjacentHTML('beforeend', `<button data-aig="${esc2(i.dataset.q)}" title="用本機 AI 畫一張（真的公仔請用實拍或官方圖）">AI 畫</button>`); });
  P_.classList.toggle('ai', AVIEW === 'ai'); if (!$('#genPane')) P_.insertAdjacentHTML('beforeend', '<div id="genPane"></div>'); if (AVIEW === 'ai') drawGen();
};
$('#assetsPane').addEventListener('click', async e => {
  let b; const q = s => e.target.closest(s);
  if (b = q('[data-av]')) { AVIEW = b.dataset.av; if (AVIEW === 'ai' && !AI) await loadAI(); renderAssets(); return; }
  if (b = q('[data-aig]')) { GEN.prompt = b.parentElement.querySelector('input').value; const s = SG.find(x => String(x.id) === b.dataset.aig); if (s) seekRaw(offsets[s.c] + s.s + .02); AVIEW = 'ai'; if (!AI) await loadAI(); renderAssets(); $('#genT') && $('#genT').focus(); return; }
  if (!q('#genPane')) return;
  if (b = q('[data-o] [data-v]')) { const k = b.closest('[data-o]').dataset.o; if (k[0] === 'v') GVo[k.slice(1)] = k === 'vsec' ? +b.dataset.v : b.dataset.v; else GEN[k] = k === 'n' ? +b.dataset.v : b.dataset.v; drawGen(); }
  else if (q('#genGo')) { const t = $('#genT').value.trim(); if (!t) return toast('先寫想要什麼畫面'); for (let i = 0; i < GEN.n; i++) await make('image', { prompt: t, size: GEN.size, style: GEN.style }); }
  else if (b = q('[data-gu]')) { const pos = nowPos(); b.disabled = true; const r = await post2('/api/ai_use', { id: b.dataset.gu, ...pos }); if (aiErr(r)) return; await loadAssets(); const pl = clone(A.placements.find(x => x.key === r.key)); const set = async p => { await post2('/api/placement_set', { key: r.key, pl: p }); await loadAssets(); ovlKey = null; tlSig = ''; }; pushAction('放 AI 素材', () => set(null), () => set(pl)); selectItem({ kind: 'pl', id: r.key }); ovlKey = null; toast('已放在播放頭，並存進素材資料夾'); }
  else if (b = q('[data-gv]')) { GV = 'ai:' + b.dataset.gv; drawGen(); $('#gvBox') && $('#gvBox').scrollIntoView({ block: 'center' }); }
  else if (b = q('[data-gd]')) { if (!confirm('刪除這個？刪掉就找不回來了。')) return; await post2('/api/ai_del', { id: b.dataset.gd }); if (GV === 'ai:' + b.dataset.gd) GV = null; await loadAI(); drawGen(); }
  else if (q('#gvGo')) { GVo.prompt = $('#gvT').value; if (!GV && !GVo.prompt.trim()) return toast('先選圖片，或寫想要的畫面'); await make('video', { image: GV, prompt: GVo.prompt, sec: GVo.sec, quality: GVo.quality, vert: AI.vert }); }
});
$('#assetsPane').addEventListener('input', e => { if (e.target.id === 'genT') GEN.prompt = e.target.value; if (e.target.id === 'gvT') GVo.prompt = e.target.value; });
$('#assetsPane').addEventListener('change', e => { if (e.target.id === 'gvI') { GV = e.target.value || null; drawGen(); } });
function drawGen() {
  const G = $('#genPane'); if (!G) return; if (!AI) { G.innerHTML = '<p class="phint">讀取中…</p>'; return; }
  GEN.size = GEN.size || (AI.vert ? 'tall' : 'wide'); const T_ = AI.tools.tools;
  keepIn(G, () => { G.innerHTML = (T_.image.ok ? `<div class="stsec"><textarea id="genT" rows="3" placeholder="想要什麼畫面？例：堆滿公仔盒的店內貨架，暖色燈光">${esc2(GEN.prompt || '')}</textarea>
      <div class="strow"><span>用途</span>${optB(AI.sizes, GEN.size, 'size')}</div><div class="strow"><span>風格</span>${optB(AI.styles, GEN.style, 'style')}</div><div class="strow"><span>一次幾張</span>${optB({ 1: '1', 2: '2', 4: '4' }, GEN.n, 'n')}</div>
      <button class="primary" id="genGo">產生圖片</button><p class="phint" style="padding:6px 0 0">AI 畫的公仔和角色不會跟真的一樣。介紹商品請用實拍或官方圖。</p></div>` : needBox('image'))
    + jobRow(['image', 'video'])
    + (AI.gallery.length ? `<div class="agrid ggrid">${AI.gallery.map(x => `<div class="acard">${x.kind === 'video' ? `<video src="/aigen?id=${x.id}" muted loop playsinline preload="metadata" onmouseenter="this.play()" onmouseleave="this.pause()"></video>` : `<img src="/aigen?id=${x.id}" loading="lazy">`}<div class="ti" title="${esc2(x.prompt)}">${esc2(x.prompt)}</div><div class="bin"><button class="primary" data-gu="${x.id}">放上去</button>${x.kind === 'image' && T_.video.ok ? `<button data-gv="${x.id}">動起來</button>` : ''}<button data-gd="${x.id}">刪除</button></div></div>`).join('')}</div>` : '')
    + `<div class="stsec" id="gvBox" style="margin-top:24px"><h3>圖片變影片 <small class="dimt">MiniMax H3</small></h3>` + (T_.video.ok ? `<div class="strow"><span>從哪張圖開始</span><select id="gvI"><option value="">不用圖片，只用文字</option>${AI.gallery.filter(x => x.kind === 'image').map(x => `<option value="ai:${x.id}" ${GV === 'ai:' + x.id ? 'selected' : ''}>AI：${esc2(x.prompt.slice(0, 22))}</option>`).join('')}${A.assets.filter(a => a.type === 'image').map(a => `<option value="${a.key}" ${GV === a.key ? 'selected' : ''}>${esc2((a.user_title || a.title || a.file).slice(0, 26))}</option>`).join('')}</select></div>
      <textarea id="gvT" rows="2" placeholder="怎麼動？例：鏡頭慢慢推近，煙霧飄動">${esc2(GVo.prompt)}</textarea><div class="strow"><span>長度</span>${optB({ 3: '3 秒', 5: '5 秒', 8: '8 秒' }, GVo.sec, 'vsec')}</div><div class="strow"><span>畫質</span>${optB({ low: '快', mid: '普通', high: '最好（很慢）' }, GVo.quality, 'vquality')}</div><button class="primary" id="gvGo">產生影片</button>` : needBox('video')) + '</div>'; });
}

// ================= 動畫 =================
IC.anim = '<path d="M4 17c4 0 4-10 8-10s4 10 8 10"/><circle cx="4" cy="17" r="1.6"/><circle cx="12" cy="7" r="1.6"/><circle cx="20" cy="17" r="1.6"/>'; IC.voice = '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3"/>';
$('#rail').innerHTML = RAIL.map(([k, n], i) => `<button data-t="${k}" title="${n}${i < 10 ? `（${(i + 1) % 10}）` : ''}">${ic(k)}${n}</button>`).join('');
$('#rail').querySelector(`[data-t="${CUR}"]`)?.classList.add('on');
$('#sfxPane').insertAdjacentHTML('afterend', '<div id="animPane" class="pane"></div><div id="voicePane" class="pane"></div>');
const _openTab = openTab;
openTab = function (t) {
  const mine = t === 'anim' || t === 'voice'; _openTab(t); $('#animPane').style.display = t === 'anim' ? 'block' : 'none'; $('#voicePane').style.display = t === 'voice' ? 'block' : 'none';
  if (mine) { TAB = t; $('#pTitle').textContent = t === 'anim' ? '動畫' : '配音'; }
  if (t === 'anim') loadAI().then(drawAnim); else if (t === 'voice') { drawVoice(); loadVoice(); } else if (t === 'assets' && !AI) loadAI().then(() => AVIEW === 'ai' && drawGen()); else if (t === 'music') loadAI().then(drawMusic);
};
showTab = x => openTab({ doc: 'caps', studio: 'ai' }[x] || x);
const anT = k => AI.anim.items.find(x => x.kind === k), anP = () => { const t = anT(AN.kind), empty = !t.fields.some(f => (AN.p[f.k] || '').trim()), o = { color: AN.color }; t.fields.forEach(f => o[f.k] = empty ? f.eg : AN.p[f.k] || ''); return o; };
const prevUrl = (k, p, s) => `/hfprev?kind=${k}&sec=${s}&p=${encodeURIComponent(JSON.stringify(p))}`;
const ANC = { 標題: 'slab rise film halves swipe chap title lower type wave marker shake', 數字和價格: 'hang slot sale trend donut poll progress stars price count', 排名和清單: 'topn rank steps check list bars vs', 揭曉和氣氛: 'flip ticket stamp badge confetti neon glitch what', 對話和通知: 'quote memo find push chat bubble news cta', 指出重點: 'spec pin focus tape circle arrow' };
const anCats = () => { const have = AI.anim.items.map(x => x.kind), used = new Set(), L = Object.entries(ANC).map(([n, k]) => [n, k.split(' ').filter(x => have.includes(x) && used.add(x))]), rest = have.filter(k => !used.has(k)); return [...L, ...(rest.length ? [['其他', rest]] : [])].filter(x => x[1].length); };
function drawAnim() {
  const P_ = $('#animPane'); if (!AI) { P_.innerHTML = '<p class="phint">這個功能需要新版剪輯器，請按上方的「立即更新剪輯器」。</p>'; return; }
  AN = AN || { kind: 'price', p: {}, color: 'yellow', sec: anT('price').dur }; const t = anT(AN.kind), ok = AI.tools.tools.hyper.ok;
  if (!AN.open) { P_.innerHTML = `<div class="ang">${anCats().map(([n, ks]) => `<h4>${n}</h4><div class="cdg">${ks.map(k => `<button data-ak="${k}"><img src="/hf/t_${k}.webp" loading="lazy" alt=""><span>${anT(k).name}</span></button>`).join('')}</div>`).join('')}</div><div id="anMsg"></div>${ok ? '' : needBox('hyper')}`; P_.scrollTop = AN.top || 0; drawAnimMsg(); return; }
  P_.innerHTML = `<div class="anb"><button data-ab>‹ 全部動畫</button><b>${t.name}</b></div>
    <div class="anprev" style="aspect-ratio:${t.size[0]}/${t.size[1]}"><iframe id="anF" src="${prevUrl(AN.kind, anP(), AN.sec)}"></iframe></div>
    <div class="anf">${t.fields.map(f => `<label><span>${esc2(f.label)}</span><input type="text" data-af="${f.k}" value="${esc2(AN.p[f.k] || '')}" placeholder="${esc2(f.eg)}"></label>`).join('')}
    <label><span>顏色</span><div class="cols">${Object.entries(AI.anim.colors).map(([c, n]) => `<button data-ac="${c}" title="${n}" class="c_${c} ${c === AN.color ? 'on' : ''}"></button>`).join('')}</div></label><label><span>秒數</span><input type="number" id="anS" min="1" max="20" step="0.5" value="${AN.sec}"></label></div>
    ${ok ? '<button class="primary" id="anGo">放到播放頭</button>' : ''}<div id="anMsg"></div>${ok ? '' : needBox('hyper')}`;
  P_.scrollTop = 0; drawAnimMsg();
}
function drawAnimMsg() { const m = $('#anMsg'); if (!m) return; if (AI && !AI.tools.tools.hyper.ok) { const n = $('#animPane .need'); if (n) n.outerHTML = needBox('hyper'); } else if (AI && AN && AN.open && !$('#anGo')) return drawAnim(); m.innerHTML = jobRow(['anim', 'anim_edit']); }
let anTm; const anRe = () => { clearTimeout(anTm); anTm = setTimeout(() => { const f = $('#anF'); if (f) f.src = prevUrl(AN.kind, anP(), AN.sec); }, 350); };
$('#animPane').addEventListener('input', e => { if (e.target.dataset.af) { AN.p[e.target.dataset.af] = e.target.value; anRe(); } else if (e.target.id === 'anS') { AN.sec = Math.max(1, Math.min(20, +e.target.value || 3)); anRe(); } });
$('#animPane').addEventListener('click', async e => {
  let b; if (e.target.closest('[data-ab]')) { AN.open = false; drawAnim(); } else if (b = e.target.closest('[data-ak]')) { const o = AN.p; AN = { ...AN, open: true, top: $('#animPane').scrollTop, kind: b.dataset.ak, p: { ...o }, sec: anT(b.dataset.ak).dur }; drawAnim(); }
  else if (b = e.target.closest('[data-ac]')) { AN.color = b.dataset.ac; drawAnim(); }
  else if (e.target.closest('#anGo')) {
    if (!anT(AN.kind).fields.some(f => (AN.p[f.k] || '').trim())) return toast('先把文字填進去'); v.pause();
    await make('anim', { kind: AN.kind, p: anP(), sec: AN.sec, ...nowPos() }, async r => { await loadAssets(); const pl = clone(A.placements.find(x => x.key === r.key)), set = async p => { await post2('/api/placement_set', { key: r.key, pl: p }); await loadAssets(); ovlKey = null; tlSig = ''; }; pushAction('加動畫', () => set(null), () => set(pl)); ovlKey = null; selectItem({ kind: 'pl', id: r.key }); toast('動畫放好了，可以在畫面上拖動和縮放'); });
  }
});
async function animEdit(key, patch) {
  const old = clone(A.placements.find(x => x.key === key));
  return make('anim_edit', { key, ...patch }, async r => {
    await loadAssets(); const nw = clone(A.placements.find(x => x.key === r.key)), sw = async (off, on) => { await post2('/api/placement_set', { key: off.key, pl: null }); await post2('/api/placement_set', { key: on.key, pl: on }); await loadAssets(); ovlKey = null; tlSig = ''; SEL = { kind: 'pl', id: on.key }; renderInsp(); };
    if (nw) pushAction('改動畫', () => sw(nw, old), () => sw(old, nw)); ovlKey = null; selectItem({ kind: 'pl', id: r.key }); toast('動畫更新好了');
  });
}
const _saveSel = saveSel;
saveSel = async function (patch) { const it = selItem(), h = it && it.a && it.a.hf; if (h && patch.dur && Math.abs(patch.dur - h.sec) > .05) { const { dur, ...rest } = patch; if (Object.keys(rest).length) await _saveSel(rest); tlSig = ''; toast('正在依新的長度重做動畫…'); return animEdit(it.o.key, { sec: dur }); } return _saveSel(patch); };
const _defAnim = defAnim; defAnim = (k, a) => a && (a.alpha || a.cutv) ? ['none', 'none'] : _defAnim(k, a);
const _renderInsp = renderInsp;
renderInsp = function () {
  _renderInsp(); const box = $('#insp');
  if (SEL && SEL.kind === 'sub' && lineOf(SEL.id)) { box.querySelector('.ibot').insertAdjacentHTML('beforeend', '<button id="iSay" title="用你的 AI 聲音，照這行字重講一次，換掉原本的聲音">用我的聲音重講</button>'); $('#iSay').onclick = () => { const l = lineOf(SEL.id); T_blur(); sayLine(l); }; return; }
  const it = selItem(), h = it && it.a && it.a.hf; if (!h) return; const m = $('#iMode'); if (m) { m.previousElementSibling.remove(); m.remove(); }
  const go = async () => { const t = AI && anT(h.kind); if (!t || !SEL || SEL.id !== it.o.key || $('#hfE')) return; box.querySelector('h4').insertAdjacentHTML('afterend', `<div id="hfE" class="anf">${t.fields.map(f => `<label><span>${esc2(f.label)}</span><input type="text" data-hf="${f.k}" value="${esc2(h.p[f.k] || '')}"></label>`).join('')}<label><span>顏色</span><div class="cols">${Object.keys(AI.anim.colors).map(c => `<button data-hc="${c}" class="c_${c} ${c === h.p.color ? 'on' : ''}"></button>`).join('')}</div></label><button id="hfGo" class="primary">更新動畫</button></div>`);
    let col = h.p.color; box.querySelectorAll('[data-hc]').forEach(b => b.onclick = () => { col = b.dataset.hc; box.querySelectorAll('[data-hc]').forEach(x => x.classList.toggle('on', x === b)); });
    $('#hfGo').onclick = e => { e.target.disabled = true; e.target.textContent = '更新中…'; const p = { color: col }; box.querySelectorAll('[data-hf]').forEach(i => p[i.dataset.hf] = i.value); animEdit(it.o.key, { p }); }; };
  AI ? go() : loadAI().then(go);
};
const T_blur = () => { const a = document.activeElement; if (a && a.blur) a.blur(); };

// 預覽：同一時間可以有好幾個素材（動畫疊在圖片上）
// 一個素材的畫面。滿版的要等真的有畫面才顯示（.ok）：以前先蓋上黑底再載入，換畫面時會閃一下黑
const ovMk = (p, cf) => {
  const a = aByKey[p.key], sg = p.key + p.mode, media = a.type === 'video' ? `<video src="${vsrc(a.key)}" muted playsinline preload="auto"></video>` : `<img src="/afile?key=${a.key}${a.cut ? '&cut=1' : ''}">`, full = p.mode === 'full' && !a.cut && p.x == null, d = document.createElement('div'), bx = plBox(p, a, v.videoHeight > v.videoWidth);
  d.innerHTML = full ? `<div class="full${a.cutv || a.alpha ? ' cv' : ''}">${media}</div>` : `<div class="ed ${a.cut || a.alpha || a.cutv ? '' : 'box'}" data-ek="pl" data-id="${p.key}" title="拖曳移動、拉右下角調大小、點兩下回到預設位置" style="left:${bx.x * 100}%;top:${bx.y * 100}%;width:${bx.w * 100}%">${media}<i class="hd"></i></div>`;
  const e = d.firstChild, m = e.querySelector('video,img'), ok = () => e.classList.add('ok'); e.dataset.sg = sg; e.dataset.cf = cf;
  if (full) { if (a.type !== 'video') { m.decode ? m.decode().then(ok, ok) : m.onload = ok; } else { const see = () => m.seeking ? m.addEventListener('seeked', see, { once: true }) : ok(); m.readyState >= 2 ? see() : m.addEventListener('loadeddata', see, { once: true }); m.addEventListener('error', ok, { once: true }); } }
  return e;
};
const OVP = new Map();                                           // 接下來 6 秒會出現的，先載好
function ovSoon(cfOf) {
  const now = rawToEdit(v.currentTime), L = mode === 'edit' && !v.paused ? A.placements.map(p => { const s = aByKey[p.key] ? plStart(p) : null; return [p, s === null ? -1 : rawToEdit(s) - now]; }).filter(([, d]) => d > 0 && d < 6).sort((a, b) => a[1] - b[1]).slice(0, 3) : [], keep = new Set();
  L.forEach(([p]) => { const k = p.key + p.mode, cf = cfOf(p); keep.add(k); const e = OVP.get(k); if (!e || e.dataset.cf !== cf) OVP.set(k, ovMk(p, cf)); });
  OVP.forEach((e, k) => { if (!keep.has(k)) { const m = e.isConnected ? null : e.querySelector('video'); if (m && L.length) { m.removeAttribute('src'); m.load(); } OVP.delete(k); } });
}
overlay = function (t) {
  const o = $('#ovl'), n0 = ovNow(t), act = A.placements.map(p => { const s = plStart(p); return [p, s === null ? null : ovAt(n0, s)]; }).filter(([p, w]) => w !== null && w >= 0 && w < p.dur && aByKey[p.key]), vert = v.videoHeight > v.videoWidth, vcf = p => (aByKey[p.key].cutv ? aByKey[p.key].vcut.file : ''), sig = act.map(([p]) => p.key + p.mode + vcf(p)).join();
  if (performance.now() - (overlay.t || 0) > 400) { overlay.t = performance.now(); ovSoon(vcf); }
  if (sig !== ovlKey) {
    const old = ovlKey === null ? new Map() : new Map([...o.children].map(e => [e.dataset.sg, e])); ovlKey = sig; const want = [];
    act.forEach(([p]) => {
      const sg = p.key + p.mode, cf = vcf(p); let e = old.get(sg) || OVP.get(sg); if (e && e.dataset.cf !== cf) e = null; OVP.delete(sg);
      if (!e) e = ovMk(p, cf);
      want.push(e);
    });
    o.replaceChildren(...want);
  }
  act.forEach(([p, w0], i) => {
    const e = o.children[i]; if (!e) return; if (e.classList.contains('ed') && (!drag || drag.el !== e)) { e.style.transformOrigin = 'center'; applyAnim(e, animState(p, 'pl', w0, p.dur - w0, aByKey[p.key])); }
    const vv = e.querySelector('video'); if (vv) { let w = w0; const a_ = aByKey[p.key]; if (a_.alpha && v.paused && SEL && SEL.id === p.key && w < p.dur * .55) w = p.dur * .55; if (Math.abs(vv.currentTime - w) > (v.paused ? .04 : .3) && !vv.seeking) vv.currentTime = w; if (v.paused !== vv.paused) v.paused ? vv.pause() : vv.play().catch(() => { }); }
  });
};
ovlKey = null;

// ================= 音樂 → AI 作曲 =================
const _renderStudio = renderStudio;
renderStudio = function () { _renderStudio(); const a = [...document.querySelectorAll('#studioPane .stsec[data-sec=music]')].pop(); if (a && !$('#muBox')) { a.insertAdjacentHTML('afterend', '<div class="stsec" data-sec="music" id="muBox"></div>'); if (CUR === 'music') drawMusic(); } };
let muEl = new Audio();
function drawMusic() {
  const B = $('#muBox'); if (!B || !AI) return; const mine = (ST ? ST.bgm : []).filter(b => b.p.startsWith('AI配樂\\'));
  keepIn(B, () => { B.innerHTML = `<h3>AI 作曲 <small class="dimt">ACE-Step</small></h3>` + (AI.tools.tools.music.ok ? `<div class="strow"><span>氣氛</span>${optB(Object.fromEntries(AI.moods.map(m => [m, m])), MU.mood, 'mood')}</div>
      <div class="strow"><span>長度</span>${optB({ fit: `跟影片一樣（${fmt(Math.min(240, editLen))}）`, 30: '30 秒', 60: '1 分鐘', 120: '2 分鐘' }, MU.len, 'len')}</div>
      <input type="text" id="muX" placeholder="想加什麼樂器或感覺（可以不填）" value="${esc2(MU.extra)}" style="width:100%"><details ${MU.lyrics ? 'open' : ''}><summary class="dimt" style="margin:8px 0;cursor:pointer">要有人唱歌</summary><textarea id="muL" rows="4" placeholder="貼上你寫的歌詞。留空就是純音樂。">${esc2(MU.lyrics)}</textarea></details>
      <button class="primary" id="muGo">作曲</button>` : needBox('music')) + jobRow(['music'])
    + (mine.length ? `<div style="margin-top:12px">${mine.slice(0, 30).map(b => `<div class="sfi"><button data-mp="${esc2(b.p)}" title="試聽">▶</button><span class="nm">${esc2(baseName(b.p))}</span>${ST.set.bgm === b.p ? '<small>使用中</small>' : `<button data-mu="${esc2(b.p)}">用這首</button>`}</div>`).join('')}</div>` : ''); });
}
$('#studioPane').addEventListener('input', e => { if (e.target.id === 'muX') MU.extra = e.target.value; if (e.target.id === 'muL') MU.lyrics = e.target.value; });
$('#studioPane').addEventListener('click', async e => {
  let b; const q = s => e.target.closest(s); if (!q('#muBox')) return;
  if (b = q('[data-o] [data-v]')) { MU[b.closest('[data-o]').dataset.o] = b.dataset.v; drawMusic(); }
  else if (b = q('[data-mp]')) { const u = '/asset?p=' + encodeURIComponent(b.dataset.mp); if (muEl.dataset.u === u && !muEl.paused) return muEl.pause(); muEl.dataset.u = u; muEl.src = u; muEl.volume = .5; muEl.play().catch(() => { }); }
  else if (b = q('[data-mu]')) { muEl.pause(); await setStudio({ bgm: b.dataset.mu }, '換背景音樂'); tlSig = ''; }
  else if (q('#muGo')) make('music', { mood: MU.mood, extra: MU.extra, lyrics: MU.lyrics, sec: MU.len === 'fit' ? Math.max(15, Math.min(240, editLen)) : +MU.len, name: MU.mood }, async r => { SOUNDS = null; const had = ST && ST.set.bgm; await loadStudio(false); if (!had) await setStudio({ bgm: r.p }, '放 AI 配樂'); if (CUR === 'music') renderStudio(); tlSig = ''; toast(had ? '作曲完成，在下面的清單試聽' : '作曲完成，已經放進影片'); });
});

// ================= 配音 =================
async function loadVoice(f) { try { VO = await jget('/api/voice' + (f === 1 ? '?fresh=1' : '')); } catch (e) { VO = { patches: VO.patches, note: '讀不到配音功能，請更新剪輯器', page: '' }; } tlSig = ''; if (CUR === 'voice') drawVoice(); return VO; }
const voReady = () => VO.up && VO.engine && VO.voice, voAt = p => offsets[p.c] + (p.mode === 'replace' ? p.s : p.t);
const lineNow = () => { const [c, ct] = clipTime(v.currentTime); return (SUBS.lines || []).find(l => l.c === c && ct >= l.s - .05 && ct <= l.e + .1); };
let vLine = null;
function drawVoice() {
  const P_ = $('#voicePane'); if (P_.style.display === 'none') return; const l = vLine ? (SUBS.lines || []).find(x => x.w0 === vLine) : lineNow();
  let h = '', tailH = '';
  if (VO.up === undefined) h = '<p class="phint" style="padding:0">確認 VoiceStudio 有沒有開…</p>';
  else if (!VO.installed) h = `<div class="need"><b>VoiceStudio 還沒安裝</b><p>用你自己的聲音修口誤、補講一句話。免費，在你的電腦跑，不用 Claude 用量。</p><ol><li>打開下載頁，下載最新版檔名結尾是 <b>win-x64.exe</b> 的檔案，點兩下安裝。</li><li>打開 VoiceStudio，在 Settings 的 Model Catalogue 安裝 <b>VoxCPM2</b> 或 <b>Qwen3-TTS Base</b>。這兩個可以商用。</li><li>回來這裡按「我裝好了」。</li></ol><p class="warn">預設的 OmniVoice 聲音模型不允許商業使用。頻道有營利就不要用它。</p><div class="rw"><button class="primary" data-vo="page">打開下載頁</button><button data-vo="re">我裝好了</button></div></div>`;
  else if (!VO.up) h = '<div class="need"><b>VoiceStudio 沒有開</b><p>打開後大約等一分鐘就能用。</p><div class="rw"><button class="primary" data-vo="start">打開 VoiceStudio</button><button data-vo="re">重新檢查</button></div></div>';
  else if (!VO.engines.length) h = `<div class="need"><b>還沒有聲音引擎</b><p>在 VoiceStudio 的 Settings 打開 Model Catalogue，安裝 VoxCPM2 或 Qwen3-TTS Base。</p>${VO.note ? `<p class="warn">${esc2(VO.note)}</p>` : ''}<button data-vo="re">重新檢查</button></div>`;
  else {
    const me = `<div class="stsec"><h3>我的聲音</h3><div class="strow"><span>用誰的聲音</span><select id="voV"><option value="">還沒選</option>${Object.entries(VO.profiles).map(([i, n]) => `<option value="${esc2(i)}" ${i === VO.voice ? 'selected' : ''}>${esc2(n)}</option>`).join('')}</select></div>
      <div class="strow"><span>聲音引擎</span><select id="voE">${VO.engines.map(e => `<option value="${esc2(e.id)}" ${e.id === VO.engine ? 'selected' : ''}>${esc2(e.name)}</option>`).join('')}</select></div>${VO.note ? `<p class="warn">${esc2(VO.note)}</p>` : ''}
      <details id="voNew" ${vSam || !VO.voice ? 'open' : ''}><summary>從這支影片建立聲音</summary><p class="phint" style="padding:6px 0">選一段說話清楚、沒有音樂、只有一個人講話的片段，大約 8 到 12 秒。</p><div class="rw"><button data-vo="auto">自動挑片段</button><button data-vo="here">從播放頭取一段</button></div>
      ${vSam ? `<div class="vsl">${vSam.map((s, i) => `<label class="chk"><input type="radio" name="vs" value="${i}" ${i === (vDraft.i || 0) ? 'checked' : ''}><button data-vplay="${i}" title="聽這段">▶</button><span>${fmt(offsets[s.c] + s.s)}，${(s.e - s.s).toFixed(0)} 秒「${esc2(s.text)}」</span></label>`).join('')}</div><input type="text" id="voN" value="${esc2(vDraft.name || ($('#brandSel') && $('#brandSel').value ? $('#brandSel').value : '我的聲音'))}" placeholder="名稱"><label class="chk" style="margin:8px 0"><input type="checkbox" id="voOk" ${vDraft.ok ? 'checked' : ''}> 這是我自己的聲音，或本人已經同意</label><button class="primary" data-vo="clone">建立聲音</button>` : ''}</details></div>`;
    h = (VO.voice ? '' : me) + `<div class="stsec"><h3>修口誤</h3><p>先把字幕改成正確的字，再按重講。原本那句的聲音會換掉，嘴型不會變。</p>${l ? `<div class="vline"><small>${fmt(offsets[l.c] + l.s)}</small><textarea id="voT" rows="2">${esc2(vDraft.w0 === l.w0 && vDraft.text != null ? vDraft.text : l.text)}</textarea></div><button class="primary" data-vo="say" ${VO.voice ? '' : 'disabled title="先建立或選一個聲音"'}>重講這句</button> <button data-vo="more" title="整句一起重講，語氣會比較自然">加上下一句</button>` : '<p class="dimt">把播放頭移到要修的那句。</p>'}</div>
    <div class="stsec"><h3>加旁白</h3><textarea id="voO" rows="2" placeholder="要補講的話，會從播放頭開始">${esc2(vDraft.over || '')}</textarea><button data-vo="over" ${VO.voice ? '' : 'disabled title="先建立或選一個聲音"'}>放到播放頭</button></div>`; tailH = VO.voice ? me : '';
  }
  h += jobRow(['clone', 'say']) + (VO.patches.length ? `<div class="stsec"><h3>這支影片的配音</h3>${[...VO.patches].sort((a, b) => voAt(a) - voAt(b)).map(p => `<div class="vp" data-id="${p.id}"><a data-vg>${fmt(voAt(p))}</a><span>${p.mode === 'replace' ? '重講' : '旁白'}「${esc2(p.text)}」${p.warn ? `<small class="warn">${esc2(p.warn)}</small>` : ''}</span><button data-vh title="只聽這段">▶</button><button data-vr ${VO.up ? '' : 'disabled'} title="同樣的字，再產生一次">換一次</button><button data-vd>刪除</button></div>`).join('')}</div>` : '') + tailH;
  keepIn(P_, () => { P_.innerHTML = h; });
}
async function voSet(np, label) { const old = clone(VO.patches), go = async x => { await post2('/api/voice_set', { patches: x }); VO.patches = x; tlSig = ''; drawVoice(); }; await go(np); pushAction(label, () => go(old), () => go(np)); }
async function sayIt(p, old) { const before = clone(VO.patches); return make('say', p, async r => { const x = await jget('/api/voice'); VO = x; const after = clone(x.patches), go = async q => { await post2('/api/voice_set', { patches: q }); VO.patches = q; tlSig = ''; drawVoice(); }; pushAction('配音', () => go(before), () => go(after)); tlSig = ''; drawVoice(); const n = VO.patches.find(y => y.id === r.id); if (n) { seekRaw(Math.max(0, voAt(n) - 1)); v.play().catch(() => { }); peekEnd = voAt(n) + n.dur + .8; } toast(r.warn || '好了，正在播給你聽'); }); }
async function sayLine(l) { vLine = l.w0; vDraft.w0 = vDraft.e = null; openTab('voice'); await loadVoice(); if (voReady()) sayIt({ mode: 'replace', c: l.c, s: l.s, e: l.e, text: l.text }); else if (VO.up && VO.engine) toast('先建立你的聲音，再按「重講這句」'); }
$('#voicePane').addEventListener('input', e => { const i = e.target.id; if (i === 'voT') { const l = vLine ? SUBS.lines.find(x => x.w0 === vLine) : lineNow(); if (l && vDraft.w0 !== l.w0) vDraft.e = null; vDraft.w0 = l && l.w0; vDraft.text = e.target.value; vLine = l && l.w0; } else if (i === 'voO') vDraft.over = e.target.value; else if (i === 'voN') vDraft.name = e.target.value; });
$('#voicePane').addEventListener('change', async e => { const x = e.target; if (x.id === 'voV') { await post2('/api/voice_pick', { voice: x.value }); loadVoice(); } else if (x.id === 'voE') { await post2('/api/voice_pick', { engine: x.value }); loadVoice(); } else if (x.id === 'voOk') vDraft.ok = x.checked; else if (x.name === 'vs') vDraft.i = +x.value; });
$('#voicePane').addEventListener('click', async e => {
  const q = s => e.target.closest(s); let b;
  if (b = q('[data-vplay]')) { e.preventDefault(); const s = vSam[+b.dataset.vplay]; seekRaw(offsets[s.c] + s.s); v.play().catch(() => { }); peekEnd = offsets[s.c] + s.e; return; }
  if (b = q('.vp')) { const p = VO.patches.find(x => x.id === b.dataset.id); if (!p) return; if (q('[data-vg]')) seekRaw(voAt(p)); else if (q('[data-vh]')) { muEl.dataset.u = ''; muEl.src = '/voice/' + p.file; muEl.volume = 1; muEl.play().catch(() => { }); } else if (q('[data-vd]')) voSet(VO.patches.filter(x => x !== p), '刪除配音'); else if (q('[data-vr]')) sayIt({ id: p.id, mode: p.mode, c: p.c, s: p.s, e: p.e, t: p.t, exact: true, text: p.text, seed: 1 + Math.floor(Math.random() * 1e6) }); return; }
  if (!(b = q('[data-vo]'))) return; const a = b.dataset.vo;
  if (a === 'page') window.open(VO.page, '_blank'); else if (a === 're') { VO.up = undefined; drawVoice(); loadVoice(1); }
  else if (a === 'start') { b.disabled = true; if (aiErr(await post2('/api/voice_start'))) return; toast('正在打開 VoiceStudio…'); for (let i = 0; i < 40 && CUR === 'voice'; i++) { await new Promise(r => setTimeout(r, 3000)); await loadVoice(); if (VO.up) break; } }
  else if (a === 'auto' || a === 'here') { b.disabled = true; const p = a === 'here' ? nowPos() : {}, r = await post2('/api/voice_samples', a === 'here' ? { c: p.c, t: p.t } : {}); b.disabled = false; if (aiErr(r)) return; vSam = r.items; vDraft.i = 0; drawVoice(); }
  else if (a === 'clone') { if (!$('#voOk').checked) return toast('要先勾選確認'); const s = vSam[vDraft.i || 0]; make('clone', { ...s, name: $('#voN').value.trim(), ok: true }, async () => { vSam = null; await loadVoice(); toast('聲音建立好了，可以開始修口誤'); }); }
  else if (a === 'more') { const l = vLine ? SUBS.lines.find(x => x.w0 === vLine) : lineNow(); if (!l) return; let n = l; while (n && n.e < (vDraft.w0 === l.w0 && vDraft.e || l.e) - .01) n = nextLine(n); n = n && nextLine(n); if (!n || n.c !== l.c) return toast('後面沒有可以接的句子'); const t = $('#voT').value; vLine = vDraft.w0 = l.w0; vDraft.text = t.trim() + '，' + n.text; vDraft.e = n.e; drawVoice(); }
  else if (a === 'say') { const l = vLine ? SUBS.lines.find(x => x.w0 === vLine) : lineNow(); if (!l) return; sayIt({ mode: 'replace', c: l.c, s: l.s, e: vDraft.w0 === l.w0 && vDraft.e || l.e, text: $('#voT').value }); vDraft.text = vDraft.e = null; }
  else if (a === 'over') { const t = $('#voO').value.trim(); if (!t) return toast('先寫要講的話'); const p = nowPos(); sayIt({ mode: 'over', c: p.c, t: p.t, text: t }); vDraft.over = ''; }
});
// 播放預覽：換掉聲音的那幾段，把原音關掉、播配音
const vAud = new Map(); let vNow = null;
function voiceTick() {
  if (CUR === 'voice' && VO.up && v.paused && !$('#voicePane').contains(document.activeElement)) { const l = lineNow(), w = l ? l.w0 : null; if (voiceTick.w !== w) { voiceTick.w = w; if (!vDraft.text) { vLine = null; drawVoice(); } } }
  const t = v.currentTime; let p = null, at = 0;
  if (!v.paused && VO.patches.length && mode === 'edit') { const [c, ct] = clipTime(t); p = VO.patches.find(x => x.mode === 'replace' ? x.c === c && ct >= x.s && ct < x.e : false); if (p) at = ct - p.s; else { const et = rawToEdit(t); p = VO.patches.find(x => { if (x.mode !== 'over') return false; const s = rawToEdit(offsets[x.c] + x.t); if (et >= s && et < s + x.dur) { at = et - s; return true; } return false; }); } }
  const mu = MUTES.length && mode === 'edit' && !v.paused && cur >= 0 && spans[cur] && inR(MUTES, spans[cur].c, spans[cur].ps - offsets[spans[cur].c], spans[cur].pe - offsets[spans[cur].c]);
  const vol = mu ? 0 : p ? p.mode === 'replace' ? 0 : p.duck ?? .15 : v.paused ? 1 : plDuck(); if (v.volume !== vol) v.volume = vol; if (window.JV && JV.el.volume !== vol) JV.el.volume = vol;
  if (vNow && vNow !== (p && p.file)) { const a = vAud.get(vNow); if (a) a.pause(); vNow = null; }
  if (p) { let a = vAud.get(p.file); if (!a) { a = new Audio('/voice/' + p.file); vAud.set(p.file, a); } vNow = p.file; if (Math.abs(a.currentTime - at) > .25 && at < p.dur) a.currentTime = at; if (a.paused && at < p.dur - .03) a.play().catch(() => { }); }
}
setInterval(voiceTick, 40);
const _tlItems = tlItems;
tlItems = function () { const o = _tlItems(); VO.patches.forEach(p => { const a = rawToEdit(voAt(p)); o.push({ k: 'vo', id: p.id, lane: 'sfx', a, b: a + p.dur, n: (p.mode === 'replace' ? '重講 ' : '旁白 ') + p.text }); }); return o; };
function voOpen(id) { const p = VO.patches.find(x => x.id === id); if (p) seekRaw(voAt(p)); openTab('voice'); }

document.head.insertAdjacentHTML('beforeend', `<style>
.aseg { margin:0 0 12px; } #genPane { display:none; } #assetsPane.ai > :not(.aseg):not(#genPane) { display:none !important; } #assetsPane.ai > #genPane { display:block; }
#genPane textarea, #muBox textarea, #voicePane textarea { background:#0f1013; color:var(--text); border:1px solid var(--line2); border-radius:6px; padding:8px 10px; font:inherit; width:100%; resize:vertical; margin-bottom:8px; } .ggrid video, .ggrid img { width:100%; height:92px; object-fit:contain; background:#0b0c0f; border-radius:4px; }
.need { border:1px solid var(--line2); border-radius:10px; padding:14px 16px; margin:12px 0; line-height:1.7; } .need p { margin:4px 0 10px; color:var(--dim); font-size:13px; } .need ol { margin:0 0 10px; padding-left:20px; font-size:13px; } .need .rw { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px; }
.warn { color:#ffb84d !important; font-size:12.5px; line-height:1.6; } .aibar { height:6px; background:#0b0c0f; border-radius:3px; margin:8px 0; } .aibar i { display:block; height:6px; background:var(--accent); border-radius:3px; }
.aij { display:flex; gap:8px; align-items:center; justify-content:space-between; padding:8px 12px; margin:10px 0; background:#1d1b10; border:1px solid #5a5220; border-radius:8px; font-size:13px; } .aij.err { background:#2a1616; border-color:#5a2a2a; } .aij button { flex:none; }
#rail button { gap:1px; flex:1 1 0; height:auto; min-height:32px; max-height:50px; } #anGo { position:sticky; bottom:0; width:100%; height:36px; z-index:2; box-shadow:0 -8px 12px var(--panel); }
.antabs { margin-bottom:12px; } .anprev { width:100%; max-height:300px; background:repeating-conic-gradient(#23262e 0 25%, #1b1d24 0 50%) 0 0/22px 22px; border-radius:8px; overflow:hidden; } .anprev iframe { width:100%; height:100%; border:0; display:block; pointer-events:none; }
.anf { display:grid; gap:8px; margin:12px 0; } .anf label { display:grid; grid-template-columns:88px 1fr; gap:8px; align-items:center; } .anf label > span { color:var(--dim); font-size:12.5px; line-height:1.3; } .anf input { width:100%; } .cols { display:flex; gap:6px; } .cols button { width:26px; height:26px; min-width:0; padding:0; border-radius:50%; border:2px solid transparent; } .cols button.on { border-color:#fff; box-shadow:0 0 0 2px var(--accent); }
.c_yellow { background:#ffe200 !important; } .c_red { background:#e11e28 !important; } .c_blue { background:#35a7ff !important; } .c_green { background:#46e07a !important; } .c_pink { background:#ff5ea8 !important; } .c_white { background:#fff !important; }
.tb.vo { background:#a8653a; cursor:pointer; } .vsl { display:grid; gap:6px; margin:10px 0; font-size:13px; } .vsl label { align-items:flex-start; } .vline { display:grid; grid-template-columns:44px 1fr; } .vline small { color:var(--dim); padding-top:8px; }
.vp { display:flex; gap:6px; align-items:center; padding:6px 0; border-bottom:1px solid var(--line); font-size:13px; } .vp span { flex:1; min-width:0; } .vp a { cursor:pointer; color:var(--accent); } .vp small { display:block; } #voNew summary { cursor:pointer; color:var(--dim); margin:8px 0; } #voicePane select, #gvI { width:100%; } .dimt { color:var(--dim); font-weight:400; font-size:12.5px; }
</style>`);
loadAI();

// ===================================================================
//  插入片段：迷因、動畫、圖片（插進去＝主影片停住；蓋上去＝聲音繼續）
// ===================================================================
let IN = { mode: 'insert', how: null, pos: null, q: '', say: '', url: '', keep: true, up: null, upN: '', ask: null, busy: '', err: '' }, MEME = null, IDEA = null;
document.body.insertAdjacentHTML('beforeend', '<div id="insDlg"><div class="box"></div></div>');
$('#qT').insertAdjacentHTML('beforebegin', `<button id="qI" class="ghost" title="在播放頭插入迷因、動畫或圖片（I）"><svg viewBox="0 0 24 24"><rect x="9" y="5" width="6" height="14" rx="1"/><path d="M4 8v8M20 8v8M12 9.5v5M9.8 12h4.4"/></svg>插入</button>`);
const inPos = () => {           // 對齊最近的一句話結尾，不會插在講到一半的地方
  const et = rawToEdit(v.currentTime); let best = null;
  (SUBS.lines || []).filter(l => l.w0).forEach(l => { const a = rawToEdit(offsets[l.c] + l.s), d = Math.abs(a - et); if (d < 1.5 && (!best || d < best.d)) best = { d, c: l.c, t: Math.max(0, l.s - .04) }; });
  if (editLen - et < 1.5 && (!best || editLen - et <= best.d) && spans.length) { const z = spans[spans.length - 1]; return { c: z.c, t: Math.round(z.e * 100) / 100 }; }      // 靠近片尾就接在最後面
  const p = nowPos(); return best ? { c: best.c, t: Math.round(best.t * 100) / 100, pid: p.pid } : p; };
async function openIns() {
  v.pause(); stopIns(); IN.pos = nowPos(); IN.snap = inPos(); IN.how = null; IN.err = ''; IN.up = null; IN.ask = null; IN.soc = null; IN.url = ''; IDEA = null; $('#insDlg').style.display = 'flex'; drawIns();
  if (!AI) loadAI().then(drawIns); try { await loadSrc(); MEME = await jget('/api/memes'); } catch (e) { MEME = { items: [] }; } drawIns();
}
const closeIns = () => { $('#insDlg').style.display = 'none'; };
$('#qI').onclick = openIns;
const prevLine_ = () => { const et = rawToEdit(offsets[IN.snap.c] + IN.snap.t); return [...(SUBS.lines || [])].filter(l => l.w0 && rawToEdit(offsets[l.c] + l.s) < et - .1).pop(); };
const WEB = { 'Google GIF': q => `https://www.google.com/search?tbm=isch&tbs=itp:animated&q=${q}`, 'Google 圖片': q => `https://www.google.com/search?tbm=isch&q=${q}`, 'GIPHY': q => `https://giphy.com/search/${q}`, 'Pixabay 影片': q => `https://pixabay.com/videos/search/${q}/`, 'Pexels 影片': q => `https://www.pexels.com/search/videos/${q}/` };
function drawIns() {
  const B = $('#insDlg .box'); if ($('#insDlg').style.display !== 'flex') return; const l = prevLine_(), at = IN.mode === 'insert' ? IN.snap : IN.pos, et = rawToEdit(offsets[at.c] + at.t);
  let h = `<h3>插入片段<span style="flex:1"></span><button class="icon ghost" data-in="x">✕</button></h3>
    <p class="dimt" style="margin:0 0 12px">在 ${fmt(et)}${l && IN.mode === 'insert' ? `，「${esc2(l.text)}」講完之後` : ''}</p>
    <div class="ipick"><button data-in="m-insert" class="${IN.mode === 'insert' ? 'on' : ''}"><b>插進去</b><small>影片停一下，播完再繼續講</small></button><button data-in="m-cover" class="${IN.mode === 'cover' ? 'on' : ''}"><b>蓋在畫面上</b><small>你的聲音繼續，畫面換掉</small></button></div>`;
  if (IN.busy) h += `<div class="ind" style="margin-top:20px"><i></i></div><p style="text-align:center">${esc2(IN.busy)}</p><div style="text-align:center"><button data-in="stop">取消</button></div>`;
  else if (IN.ask) {
    const k = IN.ask, left = Math.max(0, tlTotal() - et);
    h += `<h4 style="margin-top:14px">${esc2(k.name)}${k.dur ? ` <small class="dimt">全長 ${lenZh(k.dur)}</small>` : ''}</h4>${IN.err ? `<p class="warn">${esc2(IN.err)}</p>` : ''}
      <div class="ipick big"><button data-in="whole"><b>整支放進去</b><small>${IN.mode === 'insert' ? `從頭播到尾${k.dur ? `，成品會多 ${lenZh(k.dur)}` : ''}` : `從頭蓋到尾${k.dur > left + .5 ? `，但後面只剩 ${lenZh(left)}，超過的不會播。想整支播完請選上面的「插進去」` : ''}`}</small></button><button data-in="part"><b>選片段</b><small>打開整支影片，只挑要用的部分</small></button></div>
      <label class="chk" style="margin:8px 0"><input type="checkbox" id="inC" ${IN.cut ? 'checked' : ''}> 去掉影片的背景（放進去之後在背景處理，3 分鐘以內的影片）</label>
      <p class="dimt">放進去之後，還是可以在右邊改長度。</p><div class="rw"><button data-in="unask">‹ 換一個檔案</button></div>`;
  } else {
    h += `<div class="ipick big"><button data-in="h-web" class="${IN.how === 'web' ? 'on' : ''}"><b>我自己找</b><small>上網找、選檔案，或用迷因庫</small></button><button data-in="h-auto" class="${IN.how === 'auto' ? 'on' : ''}"><b>幫我處理</b><small>看前後幾句，提幾個點子給你選</small></button></div>${IN.err ? `<p class="warn">${esc2(IN.err)}</p>` : ''}`;
    if (IN.how === 'web') {
      const q = IN.q.trim().toLowerCase(), it = (MEME ? MEME.items : []).filter(x => !q || x.f.toLowerCase().includes(q)), as = A.assets.filter(a => !a.motion && (!q || (a.user_title || a.title || a.file).toLowerCase().includes(q)));
      h += `<input type="text" id="inQ" placeholder="想找什麼？例：震驚、傻眼貓咪、鼓掌" value="${esc2(IN.q)}"><div class="rw web">${Object.keys(WEB).map(k => `<button data-web="${k}">${k}</button>`).join('')}</div>
        <div id="inDrop" tabindex="0">${IN.up ? `<b>${esc2(IN.upN)}</b><br><button class="primary" data-in="useup">放進影片</button>` : '找到之後，把檔案或圖片拖進來<br>影片丟進來後，可以整支放，也可以只選片段<br>也可以複製圖片，在這裡按 Ctrl+V<br><button data-in="file">選擇檔案</button>'}</div>
        <div class="rw"><input type="text" id="inU" placeholder="或貼上圖片、影片、GIPHY 的網址" value="${esc2(IN.url)}" style="flex:1"><button data-in="url">使用網址</button></div>
        ${IN.soc ? `<div id="inSoc" class="soc"><b>${IN.soc.n} 不能用網址直接放進來</b><p>${IN.soc.n} 的規定不允許軟體直接下載影片，所以要先有影片檔。拿到檔案後拖進上面的框，就能選整支放或選片段。</p><div class="rw"><button class="primary" data-in="file">選擇影片檔</button><button data-in="socopen">打開這支影片</button>${IN.soc.n === 'YouTube' ? '<button data-in="studio" title="自己頻道的影片：內容 → 影片右邊的選單 → 下載">我自己頻道的影片</button>' : ''}</div><p class="dimt">${IN.soc.n === 'YouTube' ? '自己頻道的影片，可以在 YouTube 工作室下載。' : ''}別人的影片要先取得同意。想找能自由使用的，可以用上面的 Pixabay 或 Pexels。</p></div>` : ''}
        <label class="chk" style="margin:8px 0"><input type="checkbox" id="inK" ${IN.keep ? 'checked' : ''}> 存進迷因庫，下一支影片也能用（1 分鐘以內的影片）</label><label class="chk" style="margin:8px 0"><input type="checkbox" id="inC" ${IN.cut ? 'checked' : ''}> 影片去掉背景</label><input type="file" id="inF" accept="image/*,video/*" hidden>
        ${SRCS.length ? `<h4>選過片段的長影片</h4>${SRCS.map(x => `<div class="sfi"><button class="primary" data-sro="${x.id}">選片段</button><span class="nm">${esc2(x.name)}</span><small>${fmt(x.dur)}，${x.mb} MB</small><button data-srd="${x.id}">刪除</button></div>`).join('')}` : ''}<h4>迷因庫 <small class="dimt">${MEME ? MEME.items.length : '…'} 個</small> <button data-in="open" style="height:26px">打開資料夾</button></h4>${it.length ? `<div class="igrid">${it.slice(0, 60).map(x => `<div class="iw"><button data-lib="${esc2(x.f)}" title="${esc2(x.n)}">${x.v ? `<video src="/meme?f=${encodeURIComponent(x.f)}#t=0.3" muted loop playsinline preload="metadata"></video>` : `<img src="/meme?f=${encodeURIComponent(x.f)}" loading="lazy">`}<span>${esc2(x.n)}</span></button>${x.v ? `<button class="pkb" data-pk="lib:${esc2(x.f)}" data-n="${esc2(x.n)}">選片段</button>` : ''}</div>`).join('')}</div>` : '<p class="dimt">還沒有。從上面加進來的會存在這裡，也可以直接把檔案丟進資料夾。</p>'}
        ${as.length ? `<h4>這支影片的素材</h4><div class="igrid">${as.slice(0, 40).map(a => `<div class="iw"><button data-as="${a.key}" title="${esc2(a.file)}">${a.thumb ? `<img src="/athumb/${encodeURI(a.thumb.replace(/^asset_thumbs\//, ''))}" loading="lazy">` : ''}<span>${esc2(a.user_title || a.title || a.file)}</span></button>${a.type === 'video' ? `<button class="pkb" data-pk="asset:${a.key}" data-n="${esc2(a.user_title || a.title || a.file)}">選片段</button>` : ''}</div>`).join('')}</div>` : ''}`;
    } else if (IN.how === 'auto') {
      h += `<div class="rw"><input type="text" id="inS" placeholder="想要什麼感覺？可以不填，例：誇張一點" value="${esc2(IN.say)}" style="flex:1"><button class="primary" data-in="think">${IDEA ? '再想一次' : '幫我想'}</button></div><p class="dimt">${MEME && MEME.claude ? '由 Claude 想點子，只送前後幾句字幕，用量很少。' : '沒有登入 Claude，會用本機 AI 想，不用用量。'}</p>`;
      if (IDEA) h += (IDEA.note ? `<p class="warn">${esc2(IDEA.note)}</p>` : '') + `<div class="ideas">${IDEA.ideas.map((x, i) => { const no = x.type === 'image' && !(AI && AI.tools.tools.image.ok); return `<div class="idea"><div class="pv">${x.type === 'lib' ? x.v ? `<video src="/meme?f=${encodeURIComponent(x.f)}" muted loop autoplay playsinline></video>` : `<img src="/meme?f=${encodeURIComponent(x.f)}">` : x.type === 'anim' ? `<iframe src="${prevUrl(x.kind, { ...x.p, color: 'yellow' }, 3)}"></iframe>` : '<span>AI 畫圖</span>'}</div><div><b>${esc2(x.type === 'lib' ? '迷因：' + x.n : x.type === 'anim' ? '動畫：' + Object.values(x.p).filter(Boolean).join('　') : x.prompt)}</b><small>${esc2(x.why)}</small></div><button class="primary" data-idea="${i}" ${no ? 'disabled title="要先到素材的「AI 產生」安裝 Z-Image"' : ''}>用這個</button></div>`; }).join('')}</div>${AI && !AI.tools.tools.hyper.ok && IDEA.ideas.some(x => x.type === 'anim') ? '<p class="dimt">HyperFrames 還沒安裝，動畫會先用大字卡代替。</p>' : ''}
        ${IDEA.search.length ? `<div class="rw"><span class="dimt">也可以上網找：</span>${IDEA.search.map(s => `<button data-se="${esc2(s)}">${esc2(s)}</button>`).join('')}</div>` : ''}`;
    }
  }
  const top = B.scrollTop, a = document.activeElement, id = a && B.contains(a) && a.tagName === 'INPUT' ? a.id : null, pos = id ? a.selectionStart : 0; B.innerHTML = h; B.scrollTop = top; if (id && document.getElementById(id)) { const n = document.getElementById(id); n.focus(); try { n.setSelectionRange(pos, pos); } catch (e) { } }
}
let inJob = null;
async function inRun(kind, p, msg, done) {
  IN.err = ''; IN.busy = msg; drawIns(); await save(false, true); const r = await post2('/api/ai_make', { kind, p }); if (r.error) { IN.busy = ''; IN.err = r.error; return drawIns(); } inJob = r.id;
  for (;;) {
    await new Promise(q => setTimeout(q, 700)); let j; try { j = (await jget('/api/ai_jobs')).jobs.find(x => x.id === r.id); } catch (e) { continue; } if (inJob !== r.id) return;
    if (!j || /run|wait/.test(j.state)) { if (j && j.msg !== IN.busy) { IN.busy = j.msg; drawIns(); } if (!j) { IN.busy = ''; return drawIns(); } continue; }
    inJob = null; IN.busy = ''; if (j.state !== 'done') { IN.err = j.msg; post2('/api/ai_dismiss'); return drawIns(); } return done(j.result);
  }
}
const lenZh = d => { d = Math.round(d * 10) / 10; return d < 60 ? `${d} 秒` : `${Math.floor(d / 60)} 分 ${Math.round(d % 60)} 秒`; };
const tlTotal = () => typeof editLen === 'number' && editLen > 0 ? editLen : 1e9;
// 影片：問要整支放還是選片段。迷因庫和素材裡 6 秒以內的直接放（縮圖角落仍有「選片段」）
const askVid = (src, name, dur) => { IN.ask = { src, name, dur: dur || 0 }; IN.err = ''; drawIns(); };
const inTile = (src, name, dur) => dur > 6 ? askVid(src, name, dur) : inPut(src, { whole: true });
const inVcut = k => { if (IN.cut && aByKey[k] && aByKey[k].type === 'video' && !aByKey[k].alpha) vcSet(k, 'auto'); };
const inPut = (src, o) => { const at = IN.mode === 'insert' ? IN.snap : IN.pos; return inRun('insert', { src, mode: IN.mode, ...at, keep: IN.keep, ...o }, '放進影片…', async r => {
  closeIns(); await loadAssets(); inVcut(r.key || r.mark.key);
  if (r.mode === 'insert') { const m = await saveMark(r.mark); selectItem({ kind: 'mk', id: m.id }); seekRaw(Math.max(0, offsets[r.mark.c] + r.mark.t - .9)); tlSig = ''; toast(`插好了，成品會多 ${r.mark.dur} 秒`); setTimeout(() => v.play().catch(() => { }), 300); }
  else { const pl = clone(A.placements.find(x => x.key === r.key)), set = async p => { await post2('/api/placement_set', { key: r.key, pl: p }); await loadAssets(); ovlKey = null; tlSig = ''; }; pushAction('蓋上片段', () => set(null), () => set(pl)); ovlKey = null; tlSig = ''; selectItem({ kind: 'pl', id: r.key }); toast('放好了，右邊可以調長度和原音'); }
}); };
async function inFile(f) { if (!f) return; IN.busy = '讀取檔案…'; drawIns(); const n = f.name && /\.\w+$/.test(f.name) ? f.name : 'x.' + ((f.type || 'image/png').split('/')[1] || 'png').replace('jpeg', 'jpg').replace('quicktime', 'mov'), r = await fetch('/api/ins_upload?name=' + encodeURIComponent(n), { method: 'POST', body: f }).then(x => x.json()).catch(() => ({ error: '檔案讀不進來' })); IN.busy = ''; if (r.error) IN.err = r.error; else { IN.err = ''; IN.up = r.f; IN.upV = /\.(mp4|mov|m4v|mkv|webm)$/i.test(r.f); IN.upD = IN.upV ? await fileLen(f) : 0; IN.upN = n.replace(/\.\w+$/, '') === 'x' || n.startsWith('image.') ? IN.q.trim() || '貼上的圖片' : n.replace(/\.\w+$/, ''); if (IN.upV) return askVid({ type: 'file', f: IN.up }, IN.upN, IN.upD); } drawIns(); }
const SOCIAL = [[/(^|\.)(youtube\.com|youtu\.be)$/, 'YouTube'], [/(^|\.)tiktok\.com$/, 'TikTok'], [/(^|\.)instagram\.com$/, 'Instagram'], [/(^|\.)facebook\.com$|^fb\.watch$/, 'Facebook'], [/(^|\.)bilibili\.com$/, 'Bilibili']];
const socialOf = u => { try { const h = new URL(u).hostname; return (SOCIAL.find(x => x[0].test(h)) || [])[1]; } catch (e) { return null; } };
const inUrl = u => { u = u.trim(); if (/^[\w-]+(\.[\w-]+)+\//.test(u)) u = 'https://' + u; IN.err = ''; IN.soc = null; if (!/^https?:\/\//.test(u)) { IN.err = '這不是網址。請貼上像 https:// 開頭的網址'; return drawIns(); } IN.url = u; const so = socialOf(u);
  if (so) { IN.soc = { n: so, u }; drawIns(); const e = $('#inSoc'); if (e) e.scrollIntoView({ block: 'nearest' }); return; } inRun('ins_fetch', { url: u }, '下載中…', r => { const s = { type: 'file', f: r.f }, n = IN.q.trim() || r.name; return r.video && r.dur > 6 ? askVid(s, n, r.dur) : inPut(s, { title: n, whole: true }); }); };
$('#insDlg').addEventListener('click', e => {
  if (e.target.id === 'insDlg' && !IN.busy) return closeIns(); const q = s => e.target.closest(s); let b;
  if (b = q('[data-sro]')) return showPick(b.dataset.sro); if (b = q('[data-srd]')) { if (confirm('刪除這支長影片？已經切出來的片段不受影響。')) post2('/api/ai_src_del', { id: b.dataset.srd }).then(loadSrc).then(drawIns); return; }
  if (b = q('[data-pk]')) return openPick(b.dataset.pk.startsWith('lib:') ? { type: 'lib', f: b.dataset.pk.slice(4) } : { type: 'asset', key: b.dataset.pk.slice(6) }, b.dataset.n);
  if (b = q('[data-web]')) window.open(WEB[b.dataset.web](encodeURIComponent(IN.q.trim() || '搞笑 迷因')), '_blank');
  else if (b = q('[data-lib]')) { const vd = b.querySelector('video'); inTile({ type: 'lib', f: b.dataset.lib }, b.title, vd && isFinite(vd.duration) ? vd.duration : 0); }
  else if (b = q('[data-as]')) { const a = aByKey[b.dataset.as]; inTile({ type: 'asset', key: b.dataset.as }, b.textContent.trim(), a && a.type === 'video' ? a.dur : 0); }
  else if (b = q('[data-se]')) { IN.q = b.dataset.se; IN.how = 'web'; drawIns(); }
  else if (b = q('[data-idea]')) { const x = IDEA.ideas[+b.dataset.idea]; inPut(x.type === 'lib' ? { type: 'lib', f: x.f } : x.type === 'anim' ? { type: 'anim', kind: x.kind, p: x.p } : { type: 'image', prompt: x.prompt }, { feel: x.feel }); }
  else if (b = q('[data-in]')) {
    const a = b.dataset.in; if (a === 'x') { if (IN.busy && inJob) post2('/api/ai_cancel', { id: inJob }); inJob = null; IN.busy = ''; closeIns(); }
    else if (a === 'stop') { if (inJob) post2('/api/ai_cancel', { id: inJob }); inJob = null; IN.busy = ''; drawIns(); }
    else if (a.startsWith('m-')) { IN.mode = a.slice(2); drawIns(); } else if (a.startsWith('h-')) { IN.how = a.slice(2); drawIns(); }
    else if (a === 'file') $('#inF').click(); else if (a === 'whole') { const k = IN.ask; inPut(k.src, { title: k.name, whole: true }); } else if (a === 'part') openPick(IN.ask.src, IN.ask.name); else if (a === 'unask') { IN.ask = null; IN.up = null; IN.err = ''; drawIns(); } else if (a === 'useup') inPut({ type: 'file', f: IN.up }, { title: IN.upN }); else if (a === 'url') inUrl($('#inU').value); else if (a === 'socopen') window.open(IN.soc.u, '_blank', 'noopener'); else if (a === 'studio') window.open('https://studio.youtube.com/', '_blank', 'noopener'); else if (a === 'open') post2('/api/ai_memes_open');
    else if (a === 'think') inRun('ideas', { ...IN.snap, say: IN.say }, '想點子中…', r => { IDEA = r; drawIns(); });
  }
});
$('#insDlg').addEventListener('input', e => { const i = e.target.id; if (i === 'inQ') { IN.q = e.target.value; clearTimeout(IN.tm); if (!e.isComposing) IN.tm = setTimeout(drawIns, 350); } else if (i === 'inS') IN.say = e.target.value; else if (i === 'inU') { IN.url = e.target.value; if (IN.soc && IN.url.trim() !== IN.soc.u) { IN.soc = null; const x = $('#inSoc'); if (x) x.remove(); } } });
$('#insDlg').addEventListener('change', e => { if (e.target.id === 'inK') IN.keep = e.target.checked; else if (e.target.id === 'inF') inFile(e.target.files[0]); });
$('#insDlg').addEventListener('keydown', e => { e.stopPropagation(); if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Escape' && !IN.busy) closeIns(); else if (e.key === 'Enter') { if (e.target.id === 'inU') inUrl(e.target.value); else if (e.target.id === 'inS') $('[data-in=think]').click(); } });
$('#insDlg').addEventListener('mouseover', e => { const x = e.target.closest('.igrid video'); if (x) x.play().catch(() => { }); }); $('#insDlg').addEventListener('mouseout', e => { const x = e.target.closest('.igrid video'); if (x) x.pause(); });
$('#insDlg').addEventListener('dragover', e => { e.preventDefault(); });
$('#insDlg').addEventListener('drop', e => { e.preventDefault(); e.stopPropagation(); if (IN.busy) return; const d = e.dataTransfer; IN.how = 'web'; if (d.files.length) return inFile(d.files[0]); const u = d.getData('text/uri-list') || d.getData('text/plain'), im = /<img[^>]+src="([^"]+)"/.exec(d.getData('text/html') || ''); const s = im ? im[1].replace(/&amp;/g, '&') : u; if (s.startsWith('data:')) fetch(s).then(r => r.blob()).then(inFile); else if (s) inUrl(s.split('\n')[0]); });
document.addEventListener('paste', e => { if ($('#insDlg').style.display !== 'flex' || IN.busy) return; const f = [...e.clipboardData.files][0]; if (f) { e.preventDefault(); IN.how = 'web'; inFile(f); } }, true);
document.addEventListener('keydown', e => { if ($('#insDlg').style.display === 'flex') { if (!$('#insDlg').contains(e.target)) e.stopImmediatePropagation(); return; } if (e.key.toLowerCase() === 'i' && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && !e.target.isContentEditable && $('#ann').style.display !== 'flex') { e.preventDefault(); e.stopImmediatePropagation(); openIns(); } }, true);

// ---------- 預覽：播到插入點，主影片停住，播插入的片段 ----------
stage.insertAdjacentHTML('beforeend', '<div id="insL"><canvas width="96" height="96"></canvas><div class="m"></div></div>');
let insPrev = null, insWas = false;
const insEt = m => rawToEdit(markRaw(m));
// 插入的影片先載好、停在第一格；畫面真的出來了才蓋上去，切換時才不會閃
const IPOOL = new Map();
function insVid(m) {
  const cv = aByKey[m.key] && aByKey[m.key].cutv, sr = vsrc(m.key); let x = IPOOL.get(m.id); if (x && x.sr === sr) return x.el; if (x) { x.el.pause(); x.el.remove(); }
  const el = document.createElement('video'); el.playsInline = true; el.preload = 'auto'; el.src = sr; el.currentTime = m.ss || 0; IPOOL.set(m.id, { el, sr, cv }); return el;
}
function insWarm() {
  if (mode !== 'edit') return; const n = nowD(), L = insList(), near = L.filter(x => x.b > n - 1).slice(0, 2).filter(x => x.m.video), keepId = new Set(near.map(x => x.m.id)); if (INS.now) keepId.add(INS.now.m.id); if (INS.hold) keepId.add(INS.hold.m.id); const M = $('#insL .m');
  near.forEach(x => { const el = insVid(x.m); if ((!INS.now || INS.now.m.id !== x.m.id) && !M.contains(el) && Math.abs(el.currentTime - (x.m.ss || 0)) > .03 && !el.seeking) el.currentTime = x.m.ss || 0; });
  IPOOL.forEach((x, id) => { if (!keepId.has(id) && !M.contains(x.el)) { x.el.removeAttribute('src'); x.el.load(); IPOOL.delete(id); } });
}
setInterval(insWarm, 500);
function insShow(m, play, off = 0, ready = () => { }, chain = false) {
  const L = $('#insL'), cv_ = L.querySelector('canvas'), M = L.querySelector('.m'); try { cv_.getContext('2d').drawImage(v, 0, 0, 96, 96); } catch (e) { }
  const cv = aByKey[m.key] && aByKey[m.key].cutv; M.className = 'm' + (m.alpha || cv || !m.video ? ' in' : ''); L.style.display = 'block'; L.style.opacity = '';
  if (!m.video) { const mk = m.key; if (M.dataset.k !== mk || !M.querySelector('img')) { M.dataset.k = mk; M.innerHTML = `<img src="/afile?key=${m.key}">`; } return ready(); }
  const vd = insVid(m), at = (m.ss || 0) + (play ? off : m.alpha ? Math.max(off, 1.2) : Math.max(off, .1)), was = M.firstChild === vd; if (!was) { chain ? M.prepend(vd) : M.replaceChildren(vd); M.dataset.k = m.key; }
  vd.volume = m.alpha ? 0 : Math.min(1, m.vol ?? 1); if (Math.abs(vd.currentTime - at) > .03) vd.currentTime = at; if (!play) { vd.pause(); return ready(); }
  if (!chain) L.style.opacity = '0'; let done = false; const go = () => { if (done) return; done = true; if (INS.now && INS.now.m.id === m.id) { [...M.children].forEach(c => c !== vd && c.remove()); L.style.opacity = ''; vd.play().catch(() => { }); ready(); } };
  // 停在第一格、畫好了才蓋上去並開始播，不會少播開頭
  const paint = () => requestAnimationFrame(() => requestAnimationFrame(go)); vd.pause(); if (vd.readyState >= 2 && !vd.seeking) paint(); else ['seeked', 'loadeddata'].forEach(k => vd.addEventListener(k, () => { if (vd.readyState >= 2 && !vd.seeking) paint(); })); setTimeout(go, 900);
}
function stopIns() { if (INS.now) { clearTimeout(INS.now.tm); clearTimeout(INS.now.pre); INS.now = null; } snxStop('ins'); const L = $('#insL'), vd = L && L.querySelector('video'); if (vd) vd.pause(); if (L) { L.style.display = 'none'; L.dataset.k = ''; } }
function playIns(m, off = 0, chain = false) {             // chain：接在另一個插入後面，舊的留到新的畫面出來
  if (off >= m.dur - .05) off = 0; if (chain && m.video) { clearTimeout(INS.now.tm); clearTimeout(INS.now.pre); } else stopIns(); INS.hold = null; const now = INS.now = { m, off, t0: performance.now(), vt: chain && INS.now ? INS.now.vt : v.currentTime }; v.pause();
  insShow(m, true, off, () => {
    if (INS.now !== now) return; now.t0 = performance.now(); if (m.sfx && !off) { snxHit(m.sfx, .7 * (m.vol ?? 1) * SNX.g, 'ins'); }
    now.tm = setTimeout(() => insDone(m), (m.dur - off) * 1000);
    now.pre = setTimeout(() => { const n = insNext(m); if (INS.now === now && n) v.currentTime = n.ps; }, Math.max(60, (m.dur - off) * 1000 - 500));      // 蓋住的時候，先把主影片轉到下一段
  }, chain && m.video);
}
const insNext = m => { const at = insEt(m), i = spans.findIndex((x, k) => Math.abs(cum[k] + x.e - x.s - at) < .03); return i >= 0 && i + 1 < spans.length && Math.abs(spans[i + 1].ps - spans[i].pe) > .04 ? spans[i + 1] : null; };
// 主影片播到片段結尾：這裡有插入就接著播，不要先跳到下一段（會閃一格）
window.insHit = et => { if (INS.now || mode !== 'edit' || peekEnd !== null) return !!INS.now; const x = insList().find(y => !INS.seen.has(y.m.id) && Math.abs(y.et - et) < .03); if (!x) return false; insPrev = et; playIns(x.m); return true; };
function insDone(m) {                 // 播完：同一個位置還有就接著播；後面還有主影片就繼續，片尾就停在插入的最後一格
  INS.seen.add(m.id); const at = insEt(m), nx = insList().find(x => Math.abs(x.et - at) < .02 && !INS.seen.has(x.m.id)); if (nx) return playIns(nx.m, 0, !!INS.now);
  const now = INS.now, end = () => { if (INS.now !== now) return; if (at >= editLen - .08 && m.video) { const L = $('#insL'), x = L.querySelector('video'), h = Math.max(0, m.dur - .04); clearTimeout(now.tm); clearTimeout(now.pre); snxStop('ins'); if (x) x.pause(); INS.now = null; insWas = false; INS.hold = { m, off: h }; L.dataset.k = m.id + m.key + m.ss + '_' + h.toFixed(2); insPrev = rawToEdit(v.currentTime); return; } stopIns(); insPrev = rawToEdit(v.currentTime); if (at < editLen - .08) v.play().catch(() => { }); else insWas = false; }, n = insNext(m);
  if (n && Math.abs(v.currentTime - n.ps) > .05) v.currentTime = n.ps; if (!v.seeking) return end(); v.addEventListener('seeked', end, { once: true }); setTimeout(end, 1200);      // 下一段的畫面好了才拿掉
}
setInterval(() => {
  if (INS.now) { if (!v.paused) stopIns(); return; } if (skT !== null) return;
  const et = rawToEdit(v.currentTime), L = $('#insL'), on = !v.paused;
  if (INS.hold && (on || Math.abs(insEt(INS.hold.m) - et) > .06 || !MARKS.some(x => x.id === INS.hold.m.id))) INS.hold = null;
  INS.seen.forEach(id => { const m = MARKS.find(x => x.id === id); if (!m || Math.abs(et - insEt(m)) > .3) INS.seen.delete(id); });
  // 主影片播到底會自己停下來，片尾的插入要在這時接著播
  const end = !on && insWas && et >= editLen - .1 && mode === 'edit' && !INS.hold; insWas = on;
  if (mode === 'edit' && peekEnd === null && (on || end)) {
    if (L.style.display === 'block') L.style.display = 'none';
    const lo = insPrev === null || Math.abs(et - insPrev) > .5 ? et : Math.min(insPrev, et), hit = insList().find(x => !INS.seen.has(x.m.id) && (x.et >= lo - .001 && x.et <= et + .001 || end && x.et >= editLen - .1));
    insPrev = et; if (hit) return playIns(hit.m); return;
  }
  insPrev = et; const m = INS.hold ? INS.hold.m : SEL && MARKS.find(x => x.id === SEL.id && x.kind === 'insert'), off = INS.hold ? INS.hold.off : 0;
  if (m) { const k = m.id + m.key + m.ss + '_' + off.toFixed(2); const vd = L.querySelector('video'); if ((L.style.display !== 'block' || L.dataset.k !== k) && !(vd && vd.seeking && L.style.display === 'block')) { L.dataset.k = k; insShow(m, false, off); } } else if (L.style.display === 'block') L.style.display = 'none';
}, 40);
const _playPause = playPause; playPause = function () {
  if (INS.now) { const h = insAt(); stopIns(); INS.hold = { m: h.m, off: h.off }; insWas = false; return; }
  if (v.paused && INS.hold) return playIns(INS.hold.m, INS.hold.off);
  if (v.paused && mode === 'edit' && rawToEdit(v.currentTime) >= editLen - .06) { const x = insList().find(y => y.et >= editLen - .1 && !INS.seen.has(y.m.id)); if (x) return playIns(x.m); INS.seen.clear(); }
  return _playPause();
}; $('#bPlay').onclick = () => playPause();
const _tlItems2 = tlItems;
tlItems = function () { const o = _tlItems2(); MARKS.forEach(m => { if (m.kind === 'insert') { const a = insEt(m); o.push({ k: 'mk', id: m.id, ins: m.id, lane: 'img', a, b: a + m.dur, n: '插入 ' + (m.label || ''), cls: ' ins' }); } }); return o; };
const _renderInsp2 = renderInsp;
renderInsp = function () {
  _renderInsp2(); const box = $('#insp'), it = selItem(); if (!it) { const n = MARKS.filter(m => m.kind === 'insert').reduce((s, m) => s + m.dur, 0), e = $('#sIns'); if (e) e.remove(); if (n && $('#sLen')) $('#sLen').insertAdjacentHTML('afterend', `<span id="sIns" class="dimt">＋插入 ${n.toFixed(1)} 秒</span>`); return; }
  const o = it.o, a = it.a, ins = o.kind === 'insert', g = box.querySelector('.g'); if (!g) return;
  const vs = ins ? o.video && aByKey[o.key] : it.kind === 'pl' && a && a.type === 'video' ? a : null; if (vs && vs.dur > 15 && $('#iDurR')) { const mx = Math.ceil(vs.dur); ['#iDurR', '#iDur'].forEach(s => { $(s).max = mx; $(s).value = o.dur; }); }
  if (ins) {
    box.querySelector('h4 span').textContent = '插入：' + (o.label || '片段'); ['#iIn', '#iOut', '#iLoop'].forEach(s => { const e = $(s); if (e) { e.previousElementSibling.remove(); e.remove(); } });
    const src = aByKey[o.key]; g.insertAdjacentHTML('beforeend', (o.video && !o.alpha ? `<span>從第幾秒</span><div class="rw"><input type="number" id="inSS" min="0" max="${src && src.dur || 600}" step="0.1" value="${o.ss || 0}"> <span class="dimt">全長 ${(src && src.dur || 0).toFixed(1)} 秒</span></div>` : '') + (o.video && !o.alpha || o.sfx ? `<span>音量</span><div class="rw"><input type="range" id="inVol" min="0" max="1.5" step="0.05" value="${o.vol ?? 1}"></div>` : ''));
    box.querySelector('.ibot').insertAdjacentHTML('beforebegin', `<p class="tipt">播到這裡影片會停住，播完再繼續。成品會多 ${(+o.dur).toFixed(1)} 秒。後面的影片和字幕會自動往後移。</p><div class="rw insmv"><button data-mv="-1" title="Alt＋←">‹ 往前一句</button><button data-mv="1" title="Alt＋→">往後一句 ›</button></div><p class="tipt">也可以在時間軸直接拖：中間拖位置，兩邊改長短。會自動對齊句子中間，按住 Alt 就不對齊。</p>`);
    box.querySelectorAll('[data-mv]').forEach(b => b.onclick = () => insStep(MARKS.find(x => x.id === o.id) || o, +b.dataset.mv));
    if ($('#inSS')) $('#inSS').onchange = e => saveSel({ ss: Math.max(0, +e.target.value || 0) }); if ($('#inVol')) $('#inVol').onchange = e => saveSel({ vol: +e.target.value });
  } else if (it.kind === 'pl' && a && a.type === 'video' && !a.alpha) {
    g.insertAdjacentHTML('beforeend', `<span>原音</span><div class="rw"><input type="range" id="plV" min="0" max="1.5" step="0.05" value="${o.vol || 0}"></div><span>我的聲音</span><select id="plD"><option value="1" ${(o.duck ?? 1) === 1 ? 'selected' : ''}>照常</option><option value="0.15" ${o.duck > 0 && o.duck < 1 ? 'selected' : ''}>壓低</option><option value="0" ${o.duck === 0 ? 'selected' : ''}>關掉</option></select>`);
    $('#plV').onchange = e => saveSel({ vol: +e.target.value }); $('#plD').onchange = e => saveSel({ duck: +e.target.value });
  }
  if (vs && !vs.alpha && bsOn() && BS.snd[o.key] && (ins ? (o.vol ?? 1) > 0 : o.vol > 0)) { g.insertAdjacentHTML('beforeend', `<span>配樂</span><select id="bsOne"><option value="" ${o.bgm === 'on' ? '' : 'selected'}>播這段時先停</option><option value="on" ${o.bgm === 'on' ? 'selected' : ''}>照樣播</option></select>`); $('#bsOne').onchange = e => saveSel({ bgm: e.target.value || null }); }
  if (vs && !vs.alpha) g.insertAdjacentHTML('beforeend', `<span>去背景</span><div>${vcRow(vs, true)}</div>`);
};
const _saveSel2 = saveSel; saveSel = async function (p) { await _saveSel2(p); const it = selItem(); if (it && it.o.kind === 'insert') $('#insL').dataset.k = ''; };
document.head.insertAdjacentHTML('beforeend', `<style>
#insDlg { position:fixed; inset:0; background:#000a; display:none; align-items:center; justify-content:center; z-index:55; } #insDlg .box { width:680px; max-width:94vw; max-height:88vh; overflow:auto; background:var(--panel); border:1px solid var(--line2); border-radius:12px; padding:18px 20px; } #insDlg h3 { margin:0 0 4px; display:flex; align-items:center; font-size:17px; } #insDlg h4 { margin:18px 0 8px; display:flex; gap:8px; align-items:center; }
#insDlg .soc { border:1px solid #6b5310; background:#1d1b10; border-radius:8px; padding:12px 14px; margin:8px 0; } #insDlg .soc p { margin:6px 0; } #insDlg input[type=text] { width:100%; } #insDlg .rw { display:flex; gap:6px; flex-wrap:wrap; align-items:center; margin:8px 0; } .ipick { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-bottom:10px; } .ipick button { height:auto; padding:10px 14px; display:block; text-align:left; } .ipick button.on { border-color:var(--accent); background:#1d1b10; color:var(--text); } .ipick small { display:block; color:var(--dim); margin-top:2px; } .ipick.big { margin:14px 0; } .ipick.big button { padding:16px; } .ipick.big b { font-size:16px; }
#inDrop { border:2px dashed var(--line2); border-radius:10px; padding:16px; text-align:center; color:var(--dim); line-height:1.8; margin:8px 0; } #inDrop:focus { border-color:var(--accent); outline:0; }
.igrid { display:grid; grid-template-columns:repeat(auto-fill,minmax(110px,1fr)); gap:8px; } .igrid button { height:auto; padding:4px; display:block; } .igrid img, .igrid video { width:100%; height:78px; object-fit:contain; background:#0b0c0f; border-radius:4px; display:block; } .igrid span { display:block; font-size:12px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-top:3px; }
.ideas { display:grid; gap:8px; } .idea { display:grid; grid-template-columns:170px 1fr auto; gap:12px; align-items:center; border:1px solid var(--line2); border-radius:10px; padding:8px; } .idea .pv { height:84px; background:#0b0c0f; border-radius:6px; overflow:hidden; display:flex; align-items:center; justify-content:center; color:var(--dim); } .idea .pv > * { max-width:100%; max-height:100%; } .idea iframe { width:100%; height:100%; border:0; pointer-events:none; } .idea small { display:block; color:var(--dim); margin-top:4px; }
#insL { position:absolute; inset:0; display:none; overflow:hidden; background:#000; z-index:8; pointer-events:none; } #insL canvas { position:absolute; inset:-8%; width:116%; height:116%; filter:blur(18px) brightness(.72); } #insL .m { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; } #insL .m > * { position:absolute; inset:0; margin:auto; width:100%; height:100%; object-fit:contain; background:none !important; } #qI svg { width:17px; height:17px; } #insL .m.in > * { width:90%; height:90%; }
.tb.mk.ins { background:#b8860b; cursor:grab; } .tb.drag { opacity:.75; z-index:5; box-shadow:0 4px 14px #000a; } #insp .insmv { display:flex; gap:6px; margin:8px 0; } #insp .insmv button { flex:1; justify-content:center; }
</style>`);
// 蓋上去的影片：預覽也播原音
const _vt = setInterval(() => {
  $('#ovl').querySelectorAll('video').forEach(x => { const id = (x.closest('[data-id]') || x.closest('[data-sg]') || {}).dataset, p = id && A.placements.find(q => q.key === id.id || q.key + q.mode === id.sg); if (!p) return; const vol = Math.min(1, p.vol || 0); if (x.muted !== !vol) x.muted = !vol; if (vol && x.volume !== vol) x.volume = vol; });
}, 100);
const plDuck = () => { const t = v.currentTime; let d = 1; A.placements.forEach(p => { if (p.vol > 0 && p.duck != null) { const s = plStart(p); const w = s === null ? null : ovAt(ovNow(t), s); if (w !== null && w >= 0 && w < p.dur) d = Math.min(d, p.duck); } }); return d; };

// ===================================================================
//  長影片選片段：整支丟進來，只切要用的幾秒
// ===================================================================
let SRCS = [], PK = null; const loadSrc = async () => { try { SRCS = (await jget('/api/sources')).items; } catch (e) { SRCS = []; } };
const fileLen = f => new Promise(r => { const x = document.createElement('video'), u = URL.createObjectURL(f), z = d => { URL.revokeObjectURL(u); r(d); }; x.preload = 'metadata'; x.onloadedmetadata = () => z(isFinite(x.duration) ? x.duration : 0); x.onerror = () => z(0); setTimeout(() => z(0), 4000); x.src = u; });
document.body.insertAdjacentHTML('beforeend', `<div id="pkDlg"><div class="box"><div class="hd2"><button data-p="back">‹ 返回</button><b id="pkN"></b><span style="flex:1"></span><span class="dimt">空白鍵 播放　← → 移 1 秒　, . 移一格　I 起點　O 終點　Enter 加入</span></div>
  <div class="pkm"><div class="pkl"><video id="pkV" playsinline preload="auto"></video><div class="rw"><button data-p="play">播放</button><span id="pkT" class="mono"></span><span style="flex:1"></span><button data-p="in">設起點</button><button data-p="out">設終點</button><button data-p="seg">聽這段</button></div></div>
  <div class="pkr"><div class="seg"><button data-pt="sc">鏡頭</button><button data-pt="tx">講過的話</button><button data-pt="ls">選好的</button></div><div id="pkP"></div></div></div>
  <canvas id="pkO" height="70" title="整支影片。點一下跳過去"></canvas><canvas id="pkZ" height="76" title="放大。拖黃線調整起點和終點，滾輪縮放"></canvas>
  <div class="rw" id="pkF"></div></div></div>`);
const pv = $('#pkV'), pkOpen = () => $('#pkDlg').style.display === 'flex', t1 = x => `${Math.floor(x / 60)}:${(x % 60).toFixed(1).padStart(4, '0')}`;
const openPick = (src, name) => inRun('src_open', { src, name }, '讀取影片…', r => { IN.up = null; IN.ask = null; loadSrc(); showPick(r.id); });
async function showPick(id) {
  const d = await jget('/api/src/' + id); if (d.error) { IN.err = d.error; return drawIns(); }
  const im = new Image(); im.onload = () => pkDraw(); im.src = `/src/${id}/strip.jpg`;
  PK = { d, im, a: 0, b: Math.min(3, d.dur), z: Math.min(20, d.dur), z0: 0, tab: 'sc', q: '', list: [], end: null, drag: null, busy: '' }; $('#pkN').textContent = d.name; $('#insDlg').style.display = 'none'; $('#pkDlg').style.display = 'flex';
  pv.src = `/src/${id}/play`; pv.volume = 1; pkTab('sc'); pkFoot(); pkDraw();
}
function pkClose(back) { pv.pause(); pv.removeAttribute('src'); pv.load(); $('#pkDlg').style.display = 'none'; PK = null; if (back) { $('#insDlg').style.display = 'flex'; IN.how = 'web'; drawIns(); } }
const pkSeek = t => { pv.currentTime = Math.max(0, Math.min(PK.d.dur - .03, t)); };
const pkView = t => { const p = PK; if (t < p.z0 || t > p.z0 + p.z) p.z0 = t - p.z * .25; p.z0 = Math.max(0, Math.min(p.d.dur - p.z, p.z0)); };
function pkSet(a, b, play) { const p = PK, D = p.d.dur; p.a = Math.max(0, Math.min(D - .1, a)); p.b = Math.max(p.a + .1, Math.min(D, b)); if (p.b - p.a > p.z * .9) p.z = Math.min(D, (p.b - p.a) * 1.3); pkView(p.a); if (p.b > p.z0 + p.z) p.z0 = Math.max(0, Math.min(D - p.z, p.a - p.z * .1)); pkFoot(); pkDraw(); if (play) pkPlay(); }
function pkPlay() { pkSeek(PK.a); PK.end = PK.b; pv.play().catch(() => { }); }
function pkDraw() {
  if (!PK) return; const p = PK, d = p.d, D = d.dur, t = pv.currentTime || 0, dpr = devicePixelRatio || 1;
  $('#pkT').textContent = `${t1(t)} / ${t1(D)}`; $('#pkDlg [data-p=play]').textContent = pv.paused ? '播放' : '暫停';
  const prep = c => { const W = c.clientWidth, H = +c.getAttribute('data-h') || +c.getAttribute('height'); c.setAttribute('data-h', H); if (c.width !== Math.round(W * dpr)) { c.width = Math.round(W * dpr); c.height = H * dpr; c.style.height = H + 'px'; } const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.fillStyle = '#0b0c0f'; g.fillRect(0, 0, W, H); return [g, W, H]; };
  let [g, W, H] = prep($('#pkO')); const [C, R] = d.grid, n = C * R, k = Math.max(1, Math.ceil(W / (H * 16 / 9)));
  if (p.im.width) for (let i = 0; i < k; i++) { const s = Math.min(n - 1, Math.floor((i + .5) / k * n)); g.drawImage(p.im, s % C * 160, Math.floor(s / C) * 90, 160, 90, i * W / k, 0, W / k + 1, H); }
  g.fillStyle = '#0009'; g.fillRect(0, 0, p.a / D * W, H); g.fillRect(p.b / D * W, 0, W, H); p.list.forEach(s => { g.fillStyle = '#3ecf8e'; g.fillRect(s[0] / D * W, H - 5, Math.max(3, (s[1] - s[0]) / D * W), 5); });
  g.strokeStyle = '#ffd400'; g.lineWidth = 2; g.strokeRect(p.a / D * W, 1, Math.max(3, (p.b - p.a) / D * W), H - 2); g.strokeStyle = '#ffffff88'; g.lineWidth = 1; g.strokeRect(p.z0 / D * W + .5, .5, p.z / D * W, H - 1); g.fillStyle = '#fff'; g.fillRect(t / D * W - 1, 0, 2, H);
  [g, W, H] = prep($('#pkZ')); const X = s => (s - p.z0) / p.z * W; g.fillStyle = '#ffd4002b'; g.fillRect(X(p.a), 0, X(p.b) - X(p.a), H);
  g.fillStyle = '#6f9fd8'; for (let x = 0; x < W; x += 2) { const i0 = Math.floor((p.z0 + x / W * p.z) * 50), i1 = Math.max(i0 + 1, Math.floor((p.z0 + (x + 2) / W * p.z) * 50)); let m = 0; for (let i = i0; i < i1; i++) m = Math.max(m, d.peaks[i] || 0); const h = m / 99 * (H - 22); g.fillRect(x, 18 + (H - 20 - h) / 2, 1.5, Math.max(1, h)); }
  g.fillStyle = '#e07bff'; d.scenes.forEach(s => { if (s > 0 && s >= p.z0 && s <= p.z0 + p.z) g.fillRect(X(s), 14, 1, H); }); const st = [.5, 1, 2, 5, 10, 30, 60, 120, 300, 600].find(s => s / p.z * W > 70) || 1200; g.fillStyle = '#8b93a5'; g.font = '11px sans-serif'; for (let s = Math.ceil(p.z0 / st) * st; s < p.z0 + p.z; s += st) g.fillText(st < 1 ? t1(s) : fmt(s), X(s) + 3, 11);
  g.fillStyle = '#ffd400'; [p.a, p.b].forEach((s, i) => { g.fillRect(X(s) - 1.5, 0, 3, H); g.fillRect(i ? X(s) - 9 : X(s), H / 2 - 9, 9, 18); }); g.fillStyle = '#fff'; g.fillRect(X(t) - 1, 0, 2, H);
}
function pkFoot() {
  const p = PK; if (!p) return; const L = p.b - p.a;
  $('#pkF').innerHTML = p.busy ? `<div class="aij run" style="flex:1"><span>${esc2(p.busy)}</span><button data-p="stop">取消</button></div>` : `${p.err ? `<p class="warn" style="flex-basis:100%;margin:0">${esc2(p.err)}</p>` : ''}<b class="mono">${t1(p.a)} 到 ${t1(p.b)}，${L.toFixed(1)} 秒</b><button data-p="a-">起點 −0.1</button><button data-p="a+">＋0.1</button><button data-p="b-">終點 −0.1</button><button data-p="b+">＋0.1</button><button data-p="add">加入「選好的」</button><span style="flex:1"></span><button data-p="save">存進迷因庫${p.list.length ? `（${p.list.length} 段）` : ''}</button><button class="primary" data-p="use">${IN.mode === 'insert' ? '插進影片' : '蓋在畫面上'}${p.list.length > 1 ? `（${p.list.length} 段接起來）` : ''}</button>`;
}
function pkTab(t) {
  const p = PK; if (t) p.tab = t; document.querySelectorAll('[data-pt]').forEach(b => { b.classList.toggle('on', b.dataset.pt === p.tab); if (b.dataset.pt === 'ls') b.textContent = '選好的' + (p.list.length ? ` ${p.list.length}` : ''); }); const P_ = $('#pkP'), d = p.d;
  if (p.tab === 'sc') P_.innerHTML = d.scenes.length > 1 ? `<p class="dimt">點一個鏡頭就會選好整段。</p><div class="igrid">${d.scenes.map((s, i) => `<button data-sc="${i}"><img src="/src/${d.id}/sc_${String(i + 1).padStart(4, '0')}.jpg" loading="lazy"><span>${t1(s)}　${((d.scenes[i + 1] || d.dur) - s).toFixed(1)} 秒</span></button>`).join('')}</div>` : '<p class="dimt">這支影片沒有明顯的鏡頭切換，用下面的時間軸選。</p>';
  else if (p.tab === 'tx') {
    if (!d.audio) P_.innerHTML = '<p class="dimt">這支影片沒有聲音。</p>'; else if (!d.text) P_.innerHTML = `<p class="dimt">把整支影片講的話變成文字，搜尋一句話就能找到那段。在你的電腦跑，不用用量。</p><button class="primary" data-p="asr" ${p.busy ? 'disabled' : ''}>辨識說話內容</button>`;
    else { if (!$('#pkQ')) P_.innerHTML = `<input type="text" id="pkQ" placeholder="搜尋講過的話" value="${esc2(p.q)}" style="width:100%"><div id="pkTx"></div>`; const q = p.q.trim().toLowerCase(), r = d.text.map((x, i) => [x, i]).filter(([x]) => !q || x[2].toLowerCase().includes(q)); $('#pkTx').innerHTML = r.length ? r.slice(0, 400).map(([x, i]) => `<div class="pktx" data-tx="${i}"><small>${fmt(x[0])}</small><span>${esc2(x[2])}</span></div>`).join('') : '<p class="dimt">找不到。</p>'; }
  } else P_.innerHTML = p.list.length ? `<p class="dimt">會依這個順序接起來。名稱會變成迷因庫的檔名。</p>${p.list.map((s, i) => `<div class="pks" data-i="${i}"><button data-ps="go">▶</button><input type="text" value="${esc2(s[2])}" placeholder="名稱"><small>${(s[1] - s[0]).toFixed(1)} 秒</small><button data-ps="up" ${i ? '' : 'disabled'}>↑</button><button data-ps="del">✕</button></div>`).join('')}` : '<p class="dimt">選好一段後按「加入選好的」，可以一次選很多段。只要一段的話不用加，直接按「插進影片」。</p>';
}
const pkSegs = () => PK.list.length ? PK.list : [[+PK.a.toFixed(2), +PK.b.toFixed(2), '']];
function pkAdd() { const p = PK, hit = p.d.text && p.d.text.find(x => x[1] > p.a + .1 && x[0] < p.b - .1); p.list.push([+p.a.toFixed(2), +p.b.toFixed(2), hit ? hit[2].slice(0, 14) : '']); pkTab('ls'); pkFoot(); pkDraw(); }
async function pkJob(kind, a, msg, done) {
  const p = PK; p.err = ''; p.busy = msg; pkFoot(); const r = await post2('/api/ai_make', { kind, p: a }); if (r.error) { p.busy = ''; p.err = r.error; return pkFoot(); } p.job = r.id;
  for (;;) { await new Promise(q => setTimeout(q, 700)); let j; try { j = (await jget('/api/ai_jobs')).jobs.find(x => x.id === r.id); } catch (e) { continue; } if (PK !== p) { if (!j || !/run|wait/.test(j.state)) return; continue; } if (j && /run|wait/.test(j.state)) { if (j.msg !== p.busy) { p.busy = j.msg; pkFoot(); } continue; } p.busy = ''; p.job = null; if (!j || j.state !== 'done') { p.err = j ? j.msg : ''; pkTab(); return pkFoot(); } pkFoot(); return done(j.result); }
}
$('#pkDlg').addEventListener('click', async e => {
  if (!PK) return; const q = s => e.target.closest(s), p = PK; let b;
  if (b = q('[data-pt]')) return pkTab(b.dataset.pt); if (b = q('[data-sc]')) { const i = +b.dataset.sc; return pkSet(p.d.scenes[i], (p.d.scenes[i + 1] || p.d.dur) - (p.d.scenes[i + 1] ? .04 : 0), true); }
  if (b = q('[data-tx]')) { const x = p.d.text[+b.dataset.tx]; document.querySelectorAll('.pktx.on').forEach(y => y.classList.remove('on')); b.classList.add('on'); if (e.shiftKey && p.tx != null) { const o = p.d.text[p.tx]; return pkSet(Math.min(o[0], x[0]) - .05, Math.max(o[1], x[1]) + .1, true); } p.tx = +b.dataset.tx; return pkSet(x[0] - .05, x[1] + .1, true); }
  if (b = q('[data-ps]')) { const i = +b.closest('.pks').dataset.i, s = p.list[i], a = b.dataset.ps; if (a === 'go') return pkSet(s[0], s[1], true); if (a === 'del') p.list.splice(i, 1); else p.list.splice(i - 1, 0, p.list.splice(i, 1)[0]); pkTab(); pkFoot(); return pkDraw(); }
  if (!(b = q('[data-p]'))) return; const a = b.dataset.p, t = pv.currentTime; b.blur();
  if (a === 'back') { if (p.job) post2('/api/ai_cancel', { id: p.job }); pkClose(true); } else if (a === 'stop') { if (p.job) post2('/api/ai_cancel', { id: p.job }); } else if (a === 'play') pkPP(); else if (a === 'in') pkIn(); else if (a === 'out') pkOut(); else if (a === 'seg') pkPlay();
  else if (a === 'a-') pkSet(p.a - .1, p.b, true); else if (a === 'a+') pkSet(p.a + .1, p.b, true); else if (a === 'b-' || a === 'b+') { pkSet(p.a, p.b + (a === 'b+' ? .1 : -.1)); pkSeek(Math.max(p.a, p.b - .8)); p.end = p.b; pv.play().catch(() => { }); }
  else if (a === 'add') pkAdd(); else if (a === 'asr') { pkJob('src_text', { id: p.d.id }, '載入語音模型…', async () => { p.d = await jget('/api/src/' + p.d.id); pkTab('tx'); }); pkTab(); }
  else if (a === 'save') pkJob('src_save', { id: p.d.id, segs: pkSegs() }, '切片段…', async r => { toast(`存好了：${r.files.length} 段，在迷因庫`); p.list = []; pkTab(); pkFoot(); pkDraw(); MEME = await jget('/api/memes'); });
  else if (a === 'use') { const segs = pkSegs(), id = p.d.id; pkClose(false); $('#insDlg').style.display = 'flex'; inPut({ type: 'seg', id, segs }, {}); }
});
const pkPP = () => { PK.end = null; pv.paused ? pv.play().catch(() => { }) : pv.pause(); }, pkIn = () => { const t = pv.currentTime; pkSet(t, PK.b > t + .1 ? PK.b : t + 3); }, pkOut = () => { const t = pv.currentTime; pkSet(PK.a < t - .1 ? PK.a : t - 3, t); };
$('#pkDlg').addEventListener('input', e => { if (e.target.id === 'pkQ') { PK.q = e.target.value; pkTab(); } else if (e.target.closest('.pks')) PK.list[+e.target.closest('.pks').dataset.i][2] = e.target.value; });
window.addEventListener('keydown', e => {
  if (!pkOpen() || !PK) return; e.stopImmediatePropagation(); if (e.target.tagName === 'INPUT' || e.isComposing) return; const k = e.key, t = pv.currentTime, go = f => { e.preventDefault(); f(); };
  if (k === ' ') go(pkPP); else if (k === 'ArrowLeft') go(() => pkSeek(t - (e.shiftKey ? 5 : 1))); else if (k === 'ArrowRight') go(() => pkSeek(t + (e.shiftKey ? 5 : 1))); else if (k === ',') go(() => { pv.pause(); pkSeek(t - 1 / 30); }); else if (k === '.') go(() => { pv.pause(); pkSeek(t + 1 / 30); }); else if (/^i$/i.test(k) && !e.ctrlKey) go(pkIn); else if (/^o$/i.test(k) && !e.ctrlKey) go(pkOut); else if (k === 'Enter' && !PK.busy) go(pkAdd); else if (k === 'Escape' && !PK.busy) go(() => pkClose(true));
}, true);
pv.addEventListener('timeupdate', () => PK && pkDraw()); pv.addEventListener('seeked', () => { if (PK) { pkDraw(); } });
(function loop() { if (PK && !pv.paused) { if (PK.end !== null && pv.currentTime >= PK.end) { pv.pause(); PK.end = null; } if (PK.end === null || pv.currentTime > PK.z0 + PK.z) pkView(pv.currentTime); pkDraw(); } requestAnimationFrame(loop); })();
{ const O = $('#pkO'), Z = $('#pkZ'), fx = (c, e) => { const r = c.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)); };
  O.onpointerdown = e => { O.setPointerCapture(e.pointerId); PK.end = null; O.onpointermove = m => { const t = fx(O, m) * PK.d.dur; pkSeek(t); PK.z0 = Math.max(0, Math.min(PK.d.dur - PK.z, t - PK.z / 2)); pkDraw(); }; O.onpointermove(e); }; O.onpointerup = O.onpointercancel = () => { O.onpointermove = null; };
  Z.onpointerdown = e => { Z.setPointerCapture(e.pointerId); PK.end = null; pv.pause(); const p = PK, W = Z.clientWidth, x = fx(Z, e) * W, xa = (p.a - p.z0) / p.z * W, xb = (p.b - p.z0) / p.z * W, da = Math.abs(x - xa), db = Math.abs(x - xb), w = Math.min(da, db) < 12 ? da <= db ? 'a' : 'b' : 't';
    Z.onpointermove = m => { const t = p.z0 + fx(Z, m) * p.z; if (w === 'a') p.a = Math.max(0, Math.min(p.b - .1, t)); else if (w === 'b') p.b = Math.min(p.d.dur, Math.max(p.a + .1, t)); pkSeek(w === 't' ? t : p[w]); if (w !== 't') pkFoot(); pkDraw(); }; Z.onpointermove(e); };
  Z.onpointerup = Z.onpointercancel = () => { Z.onpointermove = null; };
  Z.addEventListener('wheel', e => { e.preventDefault(); const p = PK, f = fx(Z, e), t = p.z0 + f * p.z; if (e.shiftKey) p.z0 += p.z * .15 * Math.sign(e.deltaY); else { p.z = Math.max(Math.min(2, p.d.dur), Math.min(p.d.dur, p.z * (e.deltaY > 0 ? 1.25 : .8))); p.z0 = t - f * p.z; } p.z0 = Math.max(0, Math.min(p.d.dur - p.z, p.z0)); pkDraw(); }, { passive: false }); }
addEventListener('resize', () => PK && pkDraw());
document.head.insertAdjacentHTML('beforeend', `<style>
#pkDlg { position:fixed; inset:0; background:#000c; display:none; align-items:center; justify-content:center; z-index:56; } #pkDlg .box { width:min(1240px,97vw); max-height:96vh; overflow:auto; background:var(--panel); border:1px solid var(--line2); border-radius:12px; padding:14px 18px; display:flex; flex-direction:column; gap:10px; } .hd2 { display:flex; gap:12px; align-items:center; } #pkN { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:40%; }
.pkm { display:grid; grid-template-columns:minmax(0,1fr) 380px; gap:14px; height:min(52vh,500px); } .pkl { display:flex; flex-direction:column; min-height:0; } #pkV { flex:1; min-height:0; width:100%; background:#000; border-radius:8px; object-fit:contain; } .pkr { display:flex; flex-direction:column; min-height:0; gap:8px; } #pkP { overflow:auto; flex:1; min-height:0; } #pkDlg .rw { display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin:6px 0 0; } #pkDlg canvas { width:100%; border-radius:6px; cursor:pointer; touch-action:none; flex:none; } .mono { font-variant-numeric:tabular-nums; }
.iw { position:relative; min-width:0; } .iw > button:first-child { width:100%; } .igrid .pkb { position:absolute; right:6px; top:6px; padding:2px 7px; height:24px; font-size:12px; background:#000b; }
.pktx { display:grid; grid-template-columns:44px 1fr; gap:6px; padding:6px 8px; border-radius:6px; cursor:pointer; line-height:1.5; } .pktx:hover { background:#ffffff0d; } .pktx.on { background:#1d1b10; outline:1px solid var(--accent); } .pktx small { color:var(--dim); } .pks { display:flex; gap:6px; align-items:center; padding:5px 0; } .pks input { flex:1; min-width:0; } .pks small { color:var(--dim); flex:none; }
</style>`);

// ===================================================================
//  加字卡：打完字當場選一般字卡、特殊字卡或動畫
// ===================================================================
let CD = null; const S_KEYS = Object.keys(STY_ZH), S_BASE = S_KEYS.filter(k => !k.startsWith('s_')), S_SPEC = S_KEYS.filter(k => k.startsWith('s_'));
document.body.insertAdjacentHTML('beforeend', '<div id="cdDlg"><div class="box"><div class="cdl"></div><div class="cdr"></div></div></div><div id="aiPill"></div>');
const RX_NUM = /(?:日幣|台幣|美金|NT\$?|¥|\$)?\s*\d[\d,]*(?:\.\d+)?\s*(?:萬|千|億)?\s*(?:元|塊|日圓|日幣|台幣|%|％|抽|個|張|套|隻|倍|年|天)*/, RX_AWARD = /(?:[A-Za-z]|最後)賞/, RX_RANK = /第[一二三四五六七八九十\d]+名/;
const zhNum = s => { const d = /\d+/.exec(s); if (d) return +d[0]; const z = '一二三四五六七八九', m = /第([一二三四五六七八九十]+)/.exec(s); if (!m) return 1; const x = m[1], i = x.indexOf('十'); return i < 0 ? z.indexOf(x[0]) + 1 : (i ? z.indexOf(x[0]) + 1 : 1) * 10 + (x[i + 1] ? z.indexOf(x[i + 1]) + 1 : 0); };
const cut2 = (t, rx) => { const m = rx.exec(t); return m ? [t.slice(0, m.index).trim(), m[0].trim(), t.slice(m.index + m[0].length).trim()] : null; };
function cdFill(kind, text) {      // 把一句話放進動畫的各個欄位
  const t = text.trim(), T_ = anT(kind), p = {}, first = T_.fields.find(f => f.k === 'text') || T_.fields[0]; let m;
  if (kind === 'price' && (m = cut2(t, RX_NUM)) && /\d/.test(m[1])) return { label: m[0], value: m[1], note: m[2] };
  if (kind === 'price') return { label: '', value: t, note: '' };
  if (kind === 'rank') return (m = cut2(t, RX_RANK)) ? { rank: m[1], text: (m[0] + m[2]).trim() || m[1], note: '' } : { rank: '第1名', text: t, note: '' };
  if (kind === 'progress') { m = cut2(t, /\d+(?:\.\d+)?\s*[%％]/); return m ? { text: (m[0] + m[2]).trim(), value: m[1] } : { text: t, value: '100%' }; }
  if (kind === 'vs' || kind === 'chat') { const a = t.split(/\s*(?:vs\.?|還是|對上|，|,|\s)\s*/i).filter(Boolean); return { left: a[0] || t, right: a.slice(1).join(' ') || (kind === 'vs' ? '？' : '真的假的'), lnote: '', rnote: '' }; }
  if (/^(badge|flip|ticket)$/.test(kind) && (m = cut2(t, RX_AWARD))) return { text: m[1], sub: (m[0] + m[2]).trim() };
  if (kind === 'hang' || kind === 'slot') { m = cut2(t, RX_NUM); return m && /\d/.test(m[1]) ? { label: m[0], value: m[1], note: m[2] } : { label: '', value: t, note: '' }; }
  if (kind === 'sale') { const a = t.match(new RegExp(RX_NUM.source, 'g')).filter(x => /\d/.test(x)); return a.length > 1 ? { left: a[0].trim(), right: a[1].trim(), note: '' } : { left: '', right: a[0] || t, note: '' }; }
  if (kind === 'topn') return (m = cut2(t, RX_RANK)) ? { rank: String(zhNum(m[1])), text: (m[0] + m[2]).trim() || t, note: '' } : { rank: '1', text: t, note: '' };
  if (kind === 'donut') { m = cut2(t, /\d+(?:\.\d+)?\s*[%％]/); return m ? { text: (m[0] + m[2]).trim(), value: m[1] } : { text: t, value: '50%' }; }
  if (kind === 'trend') { const a = t.match(/\d[\d,.]*[萬千]?[元塊]?/g) || []; return { text: t.replace(/\d.*/, '').trim() || t.slice(0, 8), rows: a.join(';'), note: '' }; }
  if (kind === 'poll') { const a = t.split(/\s*(?:vs\.?|還是|，|,|\s)\s*/i).filter(Boolean); return { left: a[0] || t, lnote: '50%', right: a[1] || '', rnote: '50%' }; }
  if (kind === 'steps' || kind === 'check') { const a = t.split(/[，,、;；\s]+/).filter(Boolean); return kind === 'steps' ? { rows: a.join(';') } : { text: a.length > 1 ? a[0] : '清單', rows: (a.length > 1 ? a.slice(1) : a).join(';') }; }
  if (kind === 'chap') return { rank: '01', text: t, sub: '' }; if (kind === 'stars') return { text: t, value: (/\d(?:\.\d)?/.exec(t) || ['5'])[0] }; if (kind === 'push') return { name: '通知', text: t };
  if (kind === 'list' || kind === 'bars') { const a = t.split(/[，,、;；\s]+/).filter(Boolean); return { text: a.length > 1 ? a[0] : '重點', rows: (a.length > 1 ? a.slice(1) : a).join(';') }; }
  if (kind === 'count') return { from: (/\d+/.exec(t) || ['3'])[0] }; if (kind === 'news') return { sub: '快訊', text: t, note: t }; if (kind === 'bubble') return { name: '網友', text: t }; if (kind === 'cta') return { text: t, btn: '訂閱' };
  p[first.k] = t; return p;
}
function cdFit(t) {                // 依內容把最適合的排前面
  const o = [], add = (...x) => x.forEach(y => o.includes(y) || o.push(y));
  if (/\d+\s*[%％]/.test(t)) add('a:progress'); if (/\d{2,}|元|塊/.test(t)) add('a:hang', 'a:price', 's:s_price', 'a:slot'); if (RX_RANK.test(t)) add('a:topn', 'a:rank'); if (RX_AWARD.test(t)) add('a:flip', 'a:ticket', 'a:badge', 's:s_ticket');
  if (/vs|還是|比較/i.test(t)) add('a:vs'); if (/[?？嗎呢]|什麼|怎麼|為什麼|哪/.test(t)) add('a:what', 's:s_think'); if (/中獎|恭喜|抽中|抽到|成功|贏/.test(t)) add('a:confetti', 'a:wave'); if (/扯|傻眼|誇張|竟然|居然|天啊|哇|靠|瘋/.test(t)) add('a:shake', 's:s_burst', 's:s_manga');
  if (/絕版|完售|賣完|限定|認證/.test(t)) add('a:stamp', 's:s_stamp'); if (/漲價|消息|宣布|公告|快訊/.test(t)) add('a:news', 's:s_news'); if (/小心|注意|不要|千萬/.test(t)) add('s:s_warn', 'a:glitch'); if (/訂閱|按讚|追蹤/.test(t)) add('a:cta');
  if (/漲|跌/.test(t)) add('a:trend', 'a:sale'); add('a:slab', 'a:rise', 'a:type', 's:c_yg', 's:s_redline', 'a:marker', 's:s_bubble'); return o.slice(0, 8);
}
async function openCard(o) {
  v.pause(); T_blur(); const n = nowPos(); CD = { text: '', c: n.c, t: n.t, pid: n.pid, dur: 2, pick: 's:white', color: 'yellow', p: null, hide: true, ...o }; CD.kind0 = CD.pick; $('#cdDlg').style.display = 'flex'; if (!AI) await loadAI(); if (!CD) return;
  drawCd(true); const i = $('#cdT'); if (i) { i.focus(); i.select(); }
}
const closeCd = () => { $('#cdDlg').style.display = 'none'; CD = null; };
const cdImg = (k, t, vv, s) => `/cardpng?style=${k}&v=${vv}${s ? '&s=' + (+s).toFixed(2) : ''}&text=${encodeURIComponent(t || '字卡文字')}`, cdV = () => v.videoHeight > v.videoWidth ? 1 : 0;
const cdBtn = id => { const [ty, k] = [id[0], id.slice(2)], an = ty === 'a'; return `<button data-pick="${id}" class="${CD.pick === id ? 'on' : ''}"><img src="${an ? `/hf/t_${k}.webp` : cdImg(k, CD.shown, 0)}" loading="lazy"><span>${an ? `<i>動</i>${anT(k).name}` : STY_ZH[k]}</span></button>`; };
function drawCdList() {
  const R = $('#cdDlg .cdr'), top = R.scrollTop; CD.shown = CD.text.trim(); const sec = (n, ids) => `<h4>${n}</h4><div class="cdg">${ids.map(cdBtn).join('')}</div>`;
  R.innerHTML = (AI && CD.shown ? sec('適合這句', cdFit(CD.shown).filter(x => x[0] === 's' || anT(x.slice(2)))) : '') + sec('一般字卡', S_BASE.map(k => 's:' + k)) + sec('特殊字卡', S_SPEC.map(k => 's:' + k)) + (AI ? anCats().map(([n, ks]) => sec('動畫：' + n, ks.map(k => 'a:' + k))).join('') : ''); R.scrollTop = top;
}
function drawCd(all) {
  const L = $('#cdDlg .cdl'), an = CD.pick[0] === 'a', k = CD.pick.slice(2), T_ = an ? anT(k) : null; if (an && (!CD.p || CD.pk !== k)) { CD.p = cdFill(k, CD.text); CD.pk = k; CD.sec = Math.max(T_.dur, CD.hide_sub ? Math.min(6, CD.dur) : 0); }
  const ok = !an || AI.tools.tools.hyper.ok, multi = an && T_.fields.length > 1;
  L.innerHTML = `<h3>${CD.mark || CD.pl ? '更換字卡' : '加字卡'} <small class="dimt">${fmt(rawToEdit(offsets[CD.c] + CD.t))}</small><span style="flex:1"></span><button class="icon ghost" data-cd="x">✕</button></h3>
    <div class="cdp" style="aspect-ratio:${v.videoWidth || 16}/${v.videoHeight || 9}"><canvas width="640" height="${Math.round(640 * (v.videoHeight || 9) / (v.videoWidth || 16))}"></canvas><div id="cdS"></div></div>
    <input type="text" id="cdT" placeholder="輸入文字" value="${esc2(CD.text)}">
    ${multi ? `<div class="anf">${T_.fields.map(f => `<label><span>${esc2(f.label)}</span><input type="text" data-cf="${f.k}" value="${esc2(CD.p[f.k] || '')}" placeholder="可以不填"></label>`).join('')}</div>` : ''}
    <div class="rw">${an ? `<div class="cols">${Object.entries(AI.anim.colors).map(([c, n]) => `<button data-cc="${c}" title="${n}" class="c_${c} ${c === CD.color ? 'on' : ''}"></button>`).join('')}</div>` : `<span class="dimt">進場</span><select id="cdIn">${Object.entries(ANIM_IN).map(([a, n]) => `<option value="${a}" ${a === (CD.ain || 'pop') ? 'selected' : ''}>${n}</option>`).join('')}</select>`}<span style="flex:1"></span><span class="dimt">秒數</span><input type="number" id="cdD" min="0.5" max="20" step="0.5" value="${an ? CD.sec : CD.dur}" style="width:70px"></div>
    ${CD.hide_sub ? `<label class="chk" style="margin-top:8px"><input type="checkbox" id="cdH" ${CD.hide ? 'checked' : ''}> 藏起這句原本的字幕</label>` : ''}
    ${ok ? `<button class="primary" data-cd="ok" style="width:100%;height:38px;margin-top:12px">${CD.mark || CD.pl ? '換成這個' : '放上去'}（Enter）</button>` : `<p class="warn">動畫要先安裝 HyperFrames。</p><button class="primary" data-cd="inst">去安裝</button>`}`;
  try { L.querySelector('canvas').getContext('2d').drawImage(v, 0, 0, 640, L.querySelector('canvas').height); } catch (e) { } drawCdPrev(); if (all) drawCdList();
}
function drawCdPrev() {
  const S = $('#cdS'); if (!S) return; const an = CD.pick[0] === 'a', k = CD.pick.slice(2), vert = cdV();
  if (an) { const T_ = anT(k), b = vert ? T_.vbox : T_.box, p = { ...CD.p, color: CD.color }; if (!T_.fields.some(f => (p[f.k] || '').trim())) T_.fields.forEach(f => p[f.k] = f.eg); const u = prevUrl(k, p, CD.sec), h = b[2] * v.videoWidth * T_.size[1] / T_.size[0] / v.videoHeight; S.innerHTML = `<iframe src="${u}" style="left:${b[0] * 100}%;top:${b[1] * 100}%;width:${b[2] * 100}%;height:${h * 100}%"></iframe>`; }
  else { const im = new Image(), B = txBox({ style: k }); im.onload = () => { if (!CD || CD.pick !== 's:' + k) return; im.style.cssText = `left:${B.cx * 100}%;top:${B.cy * 100}%;width:${im.naturalWidth / (vert ? 1080 : 1920) * 100}%;transform:translate(-50%,-50%)`; S.replaceChildren(im); }; im.src = cdImg(k, CD.text.trim(), vert); }
}
let cdTm, cdTm2; const cdLater = () => { clearTimeout(cdTm); cdTm = setTimeout(() => CD && drawCdPrev(), 200); clearTimeout(cdTm2); cdTm2 = setTimeout(() => CD && CD.text.trim() !== CD.shown && drawCdList(), 700); };
$('#cdDlg').addEventListener('input', e => {
  if (!CD) return; const x = e.target; if (x.id === 'cdT') { CD.text = x.value; if (CD.pick[0] === 'a') { CD.p = cdFill(CD.pick.slice(2), CD.text); document.querySelectorAll('[data-cf]').forEach(i => i.value = CD.p[i.dataset.cf] || ''); } cdLater(); }
  else if (x.dataset.cf) { CD.p[x.dataset.cf] = x.value; cdLater(); } else if (x.id === 'cdD') { const n = Math.max(.5, Math.min(20, +x.value || 2)); if (CD.pick[0] === 'a') CD.sec = Math.max(1, n); else CD.dur = n; if (CD.pick[0] === 'a') cdLater(); } else if (x.id === 'cdH') CD.hide = x.checked; else if (x.id === 'cdIn') CD.ain = x.value;
});
$('#cdDlg').addEventListener('click', e => {
  if (!CD) return; if (e.target.id === 'cdDlg') return closeCd(); const q = s => e.target.closest(s); let b;
  if (b = q('[data-pick]')) { CD.pick = b.dataset.pick; document.querySelectorAll('#cdDlg [data-pick]').forEach(x => x.classList.toggle('on', x.dataset.pick === CD.pick)); drawCd(); $('#cdT').focus(); } else if (b = q('[data-cc]')) { CD.color = b.dataset.cc; drawCd(); }
  else if (b = q('[data-cd]')) { const a = b.dataset.cd; if (a === 'x') closeCd(); else if (a === 'ok') cdOk(); else if (a === 'inst') { closeCd(); openTab('anim'); } }
});
$('#cdDlg').addEventListener('dblclick', e => { if (CD && e.target.closest('[data-pick]')) cdOk(); });
window.addEventListener('keydown', e => { if (!CD) return; e.stopImmediatePropagation(); if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Escape') { e.preventDefault(); closeCd(); } else if (e.key === 'Enter' && !(e.target.tagName === 'BUTTON' && e.target.dataset.cd !== 'ok')) { e.preventDefault(); cdOk(); } }, true);
async function cdOk() {
  const d = CD, an = d.pick[0] === 'a', k = d.pick.slice(2), hs = d.hide_sub; if (!d.text.trim() && !(an && Object.values(d.p).some(x => (x || '').trim()))) return toast('先輸入文字'); if (an && !AI.tools.tools.hyper.ok) return; closeCd();
  const oldM = d.mark ? clone(MARKS.find(m => m.id === d.mark)) : null, oldP = d.pl ? clone(A.placements.find(p => p.key === d.pl)) : null, setP = async (key, pl) => { await post2('/api/placement_set', { key, pl }); await loadAssets(); ovlKey = null; }, rest = async on => { if (oldM) await (on ? saveMarkRaw(oldM) : delMarkRaw(oldM.id)); if (oldP) await setP(oldP.key, on ? oldP : null); };
  const after = () => { tlSig = ''; loadSubs(); };
  if (!an) {
    const m = { ...(oldM || {}), kind: 'text', c: d.c, t: Math.round(d.t * 100) / 100, dur: Math.round(d.dur * 10) / 10, text: d.text.trim(), style: k }; if (d.ain) m.anim_in = d.ain; delete m.hide_sub; delete m.hide_sub_off; if (hs) m[d.hide ? 'hide_sub' : 'hide_sub_off'] = hs;
    if (oldP) await setP(oldP.key, null); const r = clone(await saveMarkRaw(m)); pushAction(oldM || oldP ? '換字卡' : '加字卡', async () => { if (!oldM) await delMarkRaw(r.id); await rest(true); after(); }, async () => { if (oldP) await setP(oldP.key, null); await saveMarkRaw(r); after(); });
    HOT = 'tl'; selectItem({ kind: 'mk', id: r.id }); after(); return;
  }
  toast('製作動畫中，可以先繼續剪'); const s0 = JSON.stringify(SEL);
  await make('anim', { kind: k, p: { ...d.p, color: d.color }, sec: d.sec, c: d.c, t: d.t, pid: d.pid, ...(hs && d.hide ? { hide_sub: hs } : {}) }, async r => {
    if (oldM) await delMarkRaw(oldM.id); if (oldP) await post2('/api/placement_set', { key: oldP.key, pl: null }); await loadAssets(); let pl = clone(A.placements.find(x => x.key === r.key)); if (!pl) return;
    pushAction(oldM || oldP ? '換成動畫' : '加動畫', async () => { await setP(r.key, null); await rest(true); after(); }, async () => { await rest(false); await setP(r.key, pl); after(); }); ovlKey = null; after(); if (JSON.stringify(SEL) === s0 && v.paused) selectItem({ kind: 'pl', id: r.key }); toast('動畫放好了');
  });
}
// 所有「加字卡」的入口都走這裡
addCard = async function (style, o) { openCard({ pick: 's:' + (style || 'white'), ...(o ? { text: o.text || '', c: o.c, t: o.t, dur: Math.round(o.dur * 10) / 10, hide_sub: o.hide_sub } : {}) }); };
renderTextPane = async function () {
  if (!AI) await loadAI(); const g = (n, ids) => `<h4 style="margin:14px 0 6px">${n}</h4><div class="cdg">${ids.map(id => { const k = id.slice(2), an = id[0] === 'a'; return `<button data-add="${id}"><img src="${an ? `/hf/t_${k}.webp` : cdImg(k, '字卡樣式', 0)}" loading="lazy"><span>${an ? anT(k).name : STY_ZH[k]}</span></button>`; }).join('')}</div>`;
  $('#textPane').innerHTML = `<button class="primary" data-add="s:white" title="快捷鍵 T">在播放頭加字卡</button>` + g('一般字卡', S_BASE.map(k => 's:' + k)) + g('特殊字卡', S_SPEC.map(k => 's:' + k));
  $('#textPane').onclick = e => { const b = e.target.closest('[data-add]'); if (b) openCard({ pick: b.dataset.add }); };
};
const _renderInsp3 = renderInsp;
renderInsp = function () {
  _renderInsp3(); const box = $('#insp'), it = selItem(), bot = box.querySelector('.ibot'); if (!it || !bot) return; const o = it.o;
  if (it.kind === 'tx') { bot.insertAdjacentHTML('afterbegin', '<button id="iSw">換成動畫或其他樣式</button>'); $('#iSw').onclick = () => openCard({ mark: o.id, text: o.text, c: o.c, t: o.t, dur: o.dur, pick: 's:' + (o.style || 'white'), ain: o.anim_in, hide_sub: o.hide_sub || o.hide_sub_off, hide: !o.hide_sub_off }); }
  else if (it.a && it.a.hf) {
    const h = it.a.hf, F = AI && anT(h.kind), f = F && (F.fields.find(x => x.k === 'text') || F.fields[0]), at = o.t != null ? { c: o.c, t: o.t } : null;
    bot.insertAdjacentHTML('afterbegin', '<button id="iSw">換成別種</button>'); $('#iSw').onclick = () => openCard({ pl: o.key, text: (h.kind === 'price' ? (h.p.label || '') + (h.p.value || '') + (h.p.note || '') : h.kind === 'rank' ? (h.p.rank || '') + (h.p.text || '') : '') || h.p.text || h.p.value || h.p.left || (f && h.p[f.k]) || '', ...(at || {}), dur: o.dur, pick: 'a:' + h.kind, color: h.p.color, p: clone(h.p), pk: h.kind, sec: h.sec, hide_sub: o.hide_sub || o.hide_sub_off, hide: !o.hide_sub_off });
    const g = box.querySelector('.g'); if (g && (o.hide_sub || o.hide_sub_off)) { g.insertAdjacentHTML('beforeend', `<span>字幕</span><label class="chk"><input type="checkbox" id="plH" ${o.hide_sub ? 'checked' : ''}> 藏起這句原本的字幕</label>`); $('#plH').onchange = async e => { const hs = o.hide_sub || o.hide_sub_off; await saveSel(e.target.checked ? { hide_sub: hs, hide_sub_off: null } : { hide_sub: null, hide_sub_off: hs }); loadSubs(); }; }
  }
};
const _delSel = delSel; delSel = async function () { const it = selItem(), h = it && it.o.hide_sub; const r = await _delSel.apply(this, arguments); if (h) setTimeout(loadSubs, 300); return r; };
setInterval(() => { const j = AIJ.filter(x => /run|wait/.test(x.state) && /anim/.test(x.kind)), P = $('#aiPill'); P.style.display = j.length ? 'block' : 'none'; if (j.length) P.textContent = `製作動畫中…${j.length > 1 ? `（還有 ${j.length} 個）` : ''}`; }, 500);
document.head.insertAdjacentHTML('beforeend', `<style>
#cdDlg { position:fixed; inset:0; background:#000b; display:none; align-items:center; justify-content:center; z-index:57; } #cdDlg .box { width:min(1120px,96vw); height:min(760px,94vh); background:var(--panel); border:1px solid var(--line2); border-radius:12px; display:grid; grid-template-columns:400px minmax(0,1fr); overflow:hidden; } .cdl { padding:16px 18px; overflow:auto; border-right:1px solid var(--line2); } .cdl h3 { display:flex; gap:8px; align-items:center; margin:0 0 10px; font-size:17px; } .cdr { padding:4px 18px 18px; overflow:auto; } .cdr h4 { margin:16px 0 8px; } .cdl .rw { display:flex; gap:8px; align-items:center; margin-top:10px; }
.cdp { position:relative; overflow:hidden; border-radius:8px; background:#000; max-height:42vh; margin:0 auto 12px; max-width:100%; } .cdp canvas { width:100%; height:100%; display:block; opacity:.8; } #cdS > * { position:absolute; border:0; pointer-events:none; } #cdT { width:100%; font-size:17px; height:42px; }
.cdg { display:grid; grid-template-columns:repeat(auto-fill,minmax(122px,1fr)); gap:8px; } .cdg button { height:92px; display:flex; flex-direction:column; align-items:center; justify-content:space-between; padding:8px 6px 6px; gap:4px; background:#39473f; border:2px solid transparent; min-width:0; } .cdg button:hover { background:#435449; } .cdg button.on { border-color:var(--accent); } .cdg img { flex:1; min-height:0; max-width:100%; object-fit:contain; } .cdg span { font-size:12px; color:#e6e9ee; white-space:nowrap; } .cdg i { font-style:normal; font-size:10.5px; background:var(--accent); color:#111; border-radius:3px; padding:0 4px; margin-right:4px; }
#ovl .ed video { background:none !important; } button.primary { justify-content:center; text-align:center; } #insp .anf label { grid-template-columns:64px minmax(0,1fr); } #insp .cols { flex-wrap:wrap; } .antabs { max-height:34vh; overflow:auto; }
#aiPill { display:none; position:fixed; left:84px; bottom:14px; z-index:40; background:#1d1b10; border:1px solid #5a5220; border-radius:20px; padding:6px 14px; font-size:13px; }
</style>`);

// ===================================================================
//  兩台電腦開同一支影片：一次只有一台能編輯，避免互相蓋掉
// ===================================================================
{
  const rnd = () => Math.random().toString(36).slice(2) + Date.now().toString(36), id = rnd(); let tab, take = false, mine = true, first = true, busy = false;
  try { tab = sessionStorage.getItem('va_tab') || rnd(); sessionStorage.setItem('va_tab', tab); take = sessionStorage.getItem('va_take') === '1'; sessionStorage.removeItem('va_take'); } catch (e) { tab = rnd(); }
  window.VA_CID = id; const who = window.VAI_REMOTE ? '另一台電腦' : '主電腦', reload = (performance.getEntriesByType('navigation')[0] || {}).type === 'reload', F0 = window.fetch;
  window.fetch = (u, o) => { if (o && o.method === 'POST' && typeof u === 'string' && u.startsWith('/') && !u.startsWith('/__hub')) o = { ...o, headers: { ...(o.headers || {}), 'X-VA-Client': id } }; return F0(u, o); };
  document.body.insertAdjacentHTML('beforeend', `<div id="lkDlg" style="position:fixed;inset:0;background:#000d;z-index:9000;display:none;align-items:center;justify-content:center"><div style="width:420px;max-width:92vw;background:var(--panel);border:1px solid var(--line2);border-radius:12px;padding:24px;text-align:center;line-height:1.8"><h3 style="margin:0 0 8px" id="lkT"></h3><p style="color:var(--dim)">同時編輯會互相蓋掉，所以一次只能在一個畫面剪。之前的修改都已經存好了。</p><button class="primary" id="lkGo" style="height:40px;padding:0 24px">改在這裡編輯</button> <button id="lkBack" style="height:40px">回工作台</button></div></div>`);
  const ping = async () => {
    if (busy) return; busy = true;
    try {
      const r = await (await F0('/api/presence', { method: 'POST', body: JSON.stringify({ id, tab, who, take, reload: first && reload, peek: !mine }) })).json(); first = false; take = false;
      if (r.stale) { mine = false; clearTimeout(saveTimer); dirty = false; location.reload(); return; }      // 別的畫面改過，重新載入才是最新的
      if (r.mine === false && mine) { mine = false; clearTimeout(saveTimer); dirty = false; v.pause(); document.activeElement && document.activeElement.blur(); $('#lkT').textContent = r.who === who ? '這支影片已經在另一個視窗打開' : `這支影片正在「${r.who}」編輯`; $('#lkDlg').style.display = 'flex'; }
      else if (r.mine && !mine) $('#lkT').textContent = '對方已經離開，可以在這裡編輯了';
    } catch (e) { } busy = false;
  };
  $('#lkGo').onclick = () => { try { sessionStorage.setItem('va_take', '1'); } catch (e) { } dirty = false; location.reload(); }; $('#lkBack').onclick = () => { dirty = false; location.href = window.VAI_HUBNAV || 'http://localhost:8760/'; };
  window.addEventListener('keydown', e => { if (!mine) { e.stopImmediatePropagation(); if (e.key !== 'Tab' && e.key !== 'Enter' && e.key !== 'F5') e.preventDefault(); } }, true);
  addEventListener('pagehide', () => navigator.sendBeacon('/api/presence', JSON.stringify({ id, leave: true })));
  ping(); setInterval(() => ping(), 4000);
}

// ===================================================================
//  推薦選擇題：Claude 出題，使用者選；選完一次套用
// ===================================================================
let QZ = null;
const QSPOT = { 左上: [0, 0], 上: [.5, 0], 右上: [1, 0], 左: [0, .5], 中: [.5, .5], 右: [1, .5], 左下: [0, 1], 下: [.5, 1], 右下: [1, 1] }, QSIZE = { 小: .7, 大: 1.4, 特大: 1.9 };
const QMOVE = { 淡入: 'fade', 彈出: 'pop', 放大: 'zoom', 左滑入: 'slide_l', 右滑入: 'slide_r', 下滑入: 'slide_u', 上滑入: 'slide_d' }, QOP = { C: '字卡', A: '動畫', P: '素材', N: '上網找圖', I: '插播影片', Z: '只放音效' };
$('#panel').insertAdjacentHTML('beforeend', '<div id="qzBox"></div>'); $('#v').parentElement.insertAdjacentHTML('beforeend', '<div id="qzL"></div>');
document.head.insertAdjacentHTML('beforeend', `<style>#panel { position:relative; } #qzBox { position:absolute; inset:0; background:var(--panel); z-index:20; display:none; flex-direction:column; } #qzBox .qh { display:flex; align-items:center; gap:8px; padding:12px 14px 8px; } #qzBox .qh b { font-size:15px; } #qzBox .qb { height:3px; background:var(--line2); } #qzBox .qb i { display:block; height:3px; background:var(--accent); }
#qzBox .qm { flex:1; overflow:auto; padding:12px 14px; min-height:0; } #qzBox .qs { font-size:17px; line-height:1.55; margin:0 0 4px; } #qzBox .qs mark { background:var(--accent); color:#111; border-radius:3px; padding:0 2px; } #qzBox .qw { color:var(--dim); margin:0 0 12px; }
#qzBox .qo { display:grid; grid-template-columns:1fr 1fr; gap:8px; } #qzBox .qo button { text-align:left; padding:0; height:auto; align-items:stretch; justify-content:flex-start; overflow:hidden; display:flex; flex-direction:column; white-space:normal; border-radius:9px; } #qzBox .qo button.on { outline:2px solid var(--accent); outline-offset:-1px; } #qzBox .qo .im { height:66px; flex:none; background:#3b414d; display:flex; align-items:center; justify-content:center; overflow:hidden; position:relative; } #qzBox .qo .im img { max-width:92%; max-height:88%; object-fit:contain; } #qzBox .qo .im em { font-style:normal; color:#dfe3ea; font-size:13px; padding:0 8px; text-align:center; } #qzBox .qo .im small { position:absolute; left:5px; top:4px; background:#000b; color:#fff; border-radius:4px; padding:0 5px; font-size:11px; } #qzBox .qo span { padding:7px 9px 8px; line-height:1.4; font-size:13px; } #qzBox .qo span small { display:block; color:var(--dim); }
#qzBox .qx { margin-top:14px; border-top:1px solid var(--line); padding-top:12px; display:grid; grid-template-columns:58px 1fr; gap:9px; align-items:center; } #qzBox .qx > span { color:var(--dim); } #qzBox .qc { display:flex; flex-wrap:wrap; gap:5px; } #qzBox .qc button { padding:4px 9px; } #qzBox .qc button.on { background:var(--accent); color:#111; } #qzBox .q9 { display:grid; grid-template-columns:repeat(3,34px); gap:3px; } #qzBox .q9 button { height:20px; padding:0; } #qzBox .q9 button.on { background:var(--accent); } #qzBox .qf { display:flex; gap:8px; padding:10px 14px; border-top:1px solid var(--line); } #qzBox .qf .g { flex:1; }
#qzBox .ql div { display:flex; gap:9px; padding:7px 0; border-bottom:1px solid var(--line); cursor:pointer; align-items:baseline; } #qzBox .ql div span { flex:1; } #qzBox .ql small { color:var(--dim); } .angr { width:100%; color:var(--dim); margin:4px 0 0; }
#qzL { position:absolute; inset:0; pointer-events:none; overflow:hidden; display:none; z-index:6; } #qzL > * { position:absolute; } #qzL iframe { border:0; background:transparent; } #qzL .ph { border:2px dashed #fff; background:#0008; color:#fff; display:flex; align-items:center; justify-content:center; text-align:center; font-size:13px; padding:6px; aspect-ratio:16/9; } #qzBox .im .sc { position:absolute; right:5px; top:4px; background:#000b; color:#fff; border-radius:4px; padding:0 6px; font-size:12px; font-weight:600; font-variant-numeric:tabular-nums; } #qzBox .im .sc.hi { color:var(--ok); } #qzBox .qlb { display:flex; gap:6px; margin-top:12px; } #qzBox .qlb button { flex:1; padding:0; justify-content:center; } #qzBox .qlb button.on { background:var(--tint); color:var(--accent); } #qzBox .qlg { max-height:300px; overflow:auto; margin-top:8px; padding:8px; border:1px solid var(--line); border-radius:8px; } #qzBox .qlg .cdg { grid-template-columns:repeat(3,1fr); } #qzBox .qx:empty { display:none; } #qzBox .qlb { border-top:1px solid var(--line); padding-top:12px; } #qzBox .qlg h4 { margin:8px 0 6px; font-size:12px; color:var(--faint); } #qzBox .qlg button.on { outline:2px solid var(--accent); outline-offset:-1px; } #qzBox .qmo { display:flex; gap:8px; margin-top:12px; } #qzBox .qmo input { flex:1; min-width:0; } #qzBox .qmo p { margin:0; } #qzBox .qsn { margin-top:14px; border-top:1px solid var(--line); padding-top:4px; } #qzBox .qsn h4 { margin:8px 0; font-size:12.5px; font-weight:400; color:var(--dim); } #qzBox .qc small { margin-left:6px; opacity:.7; font-variant-numeric:tabular-nums; } #qzBox .qsl { margin-top:8px; padding:8px; border:1px solid var(--line); border-radius:8px; } #qzBox .qsl input { width:100%; margin-bottom:8px; } #qzBox .qc.sl { max-height:180px; overflow:auto; margin-top:8px; padding-top:8px; border-top:1px solid var(--line); } body.qz .stage #ovlT, body.qz .stage #ovl .ed { outline:none; }</style>`);
const qzAns = (i = QZ.i) => QZ.ans[i], qzOpt = (i = QZ.i) => { const a = qzAns(i); return !a ? null : a.op ? { ...a } : a.o >= 0 ? { ...QZ.items[i].opts[a.o], ...a } : null; };
const qzT = q => offsets[q.c] + q.t, qzDur = o => { const s = o.w.find(x => /秒$/.test(x)); return s ? parseFloat(s) : o.op === 'A' ? Math.max(o.f[0] === 'swipe' ? 2.2 : 3, (anT(qzKind(o)) || { dur: 3 }).dur) : o.op === 'C' ? 2 : o.op === 'Z' ? Math.min(3, (qzSnd(o.snd) || {}).d || 2) : o.op === 'I' ? +(/\d+(\.\d+)?/.exec(o.f[1] || '') || [3])[0] : 4; };
const qzKind = o => o.f[0] === 'num' ? 'price' : o.f[0], qzP = o => { const t = anT(qzKind(o)), p = { color: 'yellow' }; if (t) t.fields.forEach((f, i) => p[f.k] = o.f[i + 1] || ''); return p; };
const qzKey = o => aByKey[(o.f[0] || '').slice(1)], qzPic = a => a ? (a.cut ? `/afile?key=${a.key}&cut=1&th=1` : a.thumb ? '/athumb/' + encodeURI(a.thumb.replace(/^asset_thumbs\//, '')) : '') : '';
const qzSnd = i => i ? QZ.snds[i - 1] : null, qzName = o => o.op === 'Z' ? (qzSnd(o.snd) || {}).n || '還沒選音效' : o.op === 'C' ? o.f[0] : o.op === 'A' ? (anT(qzKind(o)) || {}).name + '：' + o.f.slice(1).filter(Boolean).join('／') : o.op === 'N' ? o.f[0] : (qzKey(o) || {}).user_title || (qzKey(o) || {}).title || '素材';
async function qzOpen(use) {
  if (!AI) await loadAI(); const q = await jget('/api/quiz').catch(() => null); if (!q || !q.items) return toast('請先按「立即更新剪輯器」'); if (!q.items.length) return toast('還沒有題目，按「推薦給我選」');
  QZ = { ...q, ans: q.done ? {} : q.ans || {}, i: 0, use, play: 0 }; QZ.i = Math.max(0, q.items.findIndex((_, i) => !QZ.ans[i])); v.pause(); stopIns(); if (typeof SEL !== 'undefined' && SEL) { SEL = null; renderInsp(); } document.body.classList.add('qz'); $('#qzBox').style.display = 'flex'; qzGo(QZ.i);
}
function qzClose() { if (!QZ) return; qzSave(); QZ = null; document.body.classList.remove('qz'); $('#qzBox').style.display = 'none'; $('#qzL').style.display = 'none'; $('#qzL').innerHTML = ''; }
const qzSave = done => post2('/api/quiz_save', { ans: QZ.ans, done: !!done });
function qzGo(i) { QZ.i = i; QZ.play = 0; v.pause(); if (i < QZ.items.length) { seekRaw(qzT(QZ.items[i]) + .02); const x = rawToEdit(qzT(QZ.items[i])); if (x !== null && !isNaN(x)) tls.scrollLeft = Math.max(0, e2d(x) * PPS - tls.clientWidth * .4); } qzDraw(); qzLay(true); }
const qzOrd = q => q.opts.map((_, k) => k).sort((a, b) => (q.opts[b].sc || 0) - (q.opts[a].sc || 0) || a - b);      // 分數高的在前面；記的是原本的編號，之後補了新做法也不會跑掉
const qzSc = (n, w) => n ? `<em class="sc ${n >= 90 ? 'hi' : ''}" title="${esc2(w || '')}">${n}</em>` : '';
const qzIm = x => x.op === 'C' ? `<img src="${cdImg(QZ.sty[x.f[1]] || 'white', x.f[0], 0)}">` : x.op === 'A' ? `<img src="/hf/t_${qzKind(x)}.webp">` : x.op === 'N' ? '<em>選了才上網找</em>' : x.op === 'Z' ? '<em>畫面不加東西</em>' : `<img src="${qzPic(qzKey(x))}" onerror="this.remove()">`;
function qzDraw() {
  const B = $('#qzBox'), n = QZ.items.length; if (QZ.i >= n) return qzEnd(); const q = QZ.items[QZ.i], a = qzAns(), o = qzOpt(), hi = esc2(q.say).replace(esc2(q.quote) || '\u0000', m => `<mark>${m}</mark>`), own = a && a.op, top = B.querySelector('.qm') && QZ.dr === QZ.i ? B.querySelector('.qm').scrollTop : 0; QZ.dr = QZ.i;
  B.innerHTML = `<div class="qh"><b>第 ${QZ.i + 1} 題</b><span class="dimt">共 ${n} 題　${fmt(rawToEdit(qzT(q)) || 0)}</span><span style="flex:1"></span><button data-qz="end">看選好的</button><button data-qz="close">先離開</button></div><div class="qb"><i style="width:${(QZ.i + 1) / n * 100}%"></i></div>
    <div class="qm"><p class="qs">${hi}</p><p class="qw">${esc2(q.why)}${q.sc ? `<span class="dimt">　這裡值得加 ${q.sc} 分</span>` : ''}</p>
    <div class="qo">${qzOrd(q).map(k => [q.opts[k], k]).map(([x, k]) => `<button data-qo="${k}" class="${a && !own && a.o === k ? 'on' : ''}"><div class="im">${qzIm(x)}<small>${QOP[x.op]}</small>${qzSc(x.sc, x.why)}</div><span>${esc2(qzName(x))}<small>${esc2(x.why || (k ? '' : '最推薦'))}</small></span></button>`).join('')}${own && a.op !== 'Z' ? `<button class="on" data-own><div class="im">${qzIm(o)}<small>自己挑的</small></div><span>${esc2(qzName(o))}<small>${QOP[o.op]}</small></span></button>` : ''}</div>
    ${o ? `${o.op !== 'I' ? qzSnds(q, o) : ''}<div class="qx">${o.op === 'C' ? `<span>文字</span><input type="text" data-qf="0" value="${esc2(o.f[0])}">` : ''}${o.op === 'A' && anT(qzKind(o)) ? anT(qzKind(o)).fields.map((f, i) => `<span title="${esc2(f.label)}">${esc2(f.label.replace(/（.*/, '').slice(0, 4))}</span><input type="text" data-qf="${i + 1}" value="${esc2(o.f[i + 1] || '')}" placeholder="${esc2(f.eg || '')}">`).join('') : ''}
      ${!/[IZ]/.test(o.op) ? `<span>位置</span><div class="q9">${Object.keys(QSPOT).map(k => `<button data-qp="${k}" title="${k}" class="${o.w.includes(k) ? 'on' : ''}"></button>`).join('')}</div>` : ''}</div>` : ''}
    <div class="qlb"><button data-ql="A" class="${QZ.lib === 'A' ? 'on' : ''}">全部動畫</button><button data-ql="C" class="${QZ.lib === 'C' ? 'on' : ''}">全部字卡</button><button data-ql="P" class="${QZ.lib === 'P' ? 'on' : ''}">我的素材</button><button data-ql="Z" class="${own && a.op === 'Z' ? 'on' : ''}">只放音效</button></div>${QZ.lib ? qzLib(q, o) : ''}
    <div class="qmo">${QZ.more === QZ.i ? '<p class="phint"><i class="spn"></i> Claude 正在想更多做法，約半分鐘，可以先做別題</p>' : `<input type="text" id="qzSay" placeholder="想要的感覺，例如更搞笑（可以不填）" maxlength="80"><button data-qz="more" ${QZ.more != null ? 'disabled' : ''}>再給我更多</button>`}</div></div>
    <div class="qf"><button data-qz="prev" ${QZ.i ? '' : 'disabled'}>上一題</button><button data-qz="play" ${o && o.op !== 'I' ? '' : 'disabled'}>播放看看</button><span class="g"></span><button data-qz="skip">這裡不放</button><button class="primary" data-qz="next" ${o && (o.op !== 'Z' || o.snd) ? '' : 'disabled'}>下一題</button></div>`; B.querySelector('.qm').scrollTop = top;
}
// 音效：推薦的（有分數）＋整個音效庫，點一下就聽
function qzSnds(q, o) {
  const rec = q.snds.filter(x => qzSnd(x.i) && !qzSnd(x.i).gone), cur = qzSnd(o.snd), has = rec.some(x => x.i === o.snd), b = (i, n, sc, w) => `<button data-qs="${i}" class="${o.snd === i ? 'on' : ''}" title="${esc2(w || '點一下試聽')}">${esc2(n)}${sc ? `<small>${sc}</small>` : ''}</button>`;
  return `<div class="qsn"><h4>音效</h4><div class="qc"><button data-qs="0" class="${o.snd ? '' : 'on'}">不要</button>${cur && !has ? b(o.snd, cur.n) : ''}${rec.map(x => b(x.i, qzSnd(x.i).n, x.sc, x.why)).join('')}<button data-qz="snds" class="${QZ.sl ? 'on' : ''}">全部音效</button></div>
    ${QZ.sl ? `<div class="qsl"><input type="text" id="qzSq" placeholder="搜尋音效，例如 笑、槍、歡呼" value="${esc2(QZ.sq || '')}"><div class="qc"><button data-qk="" class="${QZ.sc ? '' : 'on'}">全部</button>${QZ.cats.filter(c => QZ.snds.some(x => x.c === c && !x.gone)).map(c => `<button data-qk="${c}" class="${QZ.sc === c ? 'on' : ''}">${c}</button>`).join('')}</div><div class="qc sl" id="qzSl">${qzSl(o)}</div></div>` : ''}</div>`;
}
const qzSl = o => { const k = (QZ.sq || '').trim().toLowerCase(); return QZ.snds.map((x, i) => [x, i + 1]).filter(([x]) => !x.gone && (!QZ.sc || x.c === QZ.sc) && (!k || x.n.toLowerCase().includes(k))).sort((a, b) => b[0].fav - a[0].fav).map(([x, i]) => `<button data-qs="${i}" class="${o.snd === i ? 'on' : ''}">${esc2(x.n)}</button>`).join('') || '<p class="phint">沒有這種音效。</p>'; };
// 自己挑：動畫的文字先用這一題的內容填好
function qzFill(kind) {
  const q = QZ.items[QZ.i], o = qzOpt(), c = q.opts.find(x => x.op === 'C'), main = (o && (o.op === 'C' ? o.f[0] : o.op === 'A' ? qzP(o).text || qzP(o).value : '')) || (c && c.f[0]) || q.quote || q.say.slice(0, 10), num = (/\d[\d,.]*\s*[萬億]?\s*(元|日幣|塊|%)?/.exec(`${main} ${q.say}`) || [''])[0].trim(), t = anT(kind);
  return [kind, ...t.fields.map(f => ({ text: main, value: num || main, right: num || main, rank: (/\d+/.exec(main) || /\d+/.exec(q.say) || ['1'])[0], rows: main, left: f.k === 'left' && t.fields.some(x => x.k === 'text') ? '' : main, from: '3' }[f.k] ?? ''))];
}
function qzLib(q, o) {
  if (QZ.lib === 'A') return `<div class="qlg">${anCats().map(([n, ks]) => `<h4>${n}</h4><div class="cdg">${ks.map(k => `<button data-qa="${k}" class="${o && o.op === 'A' && qzKind(o) === k ? 'on' : ''}"><img src="/hf/t_${k}.webp" loading="lazy"><span>${anT(k).name}</span></button>`).join('')}</div>`).join('')}</div>`;
  if (QZ.lib === 'C') { const t = o && o.op === 'C' ? o.f[0] : qzFill('shake')[1]; return `<div class="qlg"><div class="cdg">${Object.entries(QZ.sty).map(([k, s]) => `<button data-qy="${k}" class="${o && o.op === 'C' && o.f[1] === k ? 'on' : ''}"><img src="${cdImg(s, t.slice(0, 12), 0)}" loading="lazy"><span>${k}</span></button>`).join('')}</div></div>`; }
  const L = A.assets.filter(a => !a.dup_of && !a.hf); return `<div class="qlg">${L.length ? `<div class="cdg">${L.map(a => `<button data-qe="${a.key}" class="${o && o.op === 'P' && o.f[0] === '#' + a.key ? 'on' : ''}"><img src="${qzPic(a)}" loading="lazy" onerror="this.style.visibility='hidden'"><span>${esc2((a.user_title || a.title || '').slice(0, 12))}</span></button>`).join('')}</div>` : '<p class="phint">還沒有素材。</p>'}</div>`;
}
function qzOwn(op, f, w) { const o = qzOpt(), sn = o && o.snd != null ? o.snd : (QZ.items[QZ.i].snds[0] || {}).i || 0; QZ.ans[QZ.i] = { op, f, w: w || (o && o.op !== 'I' ? o.w.filter(x => QSPOT[x]) : []), snd: sn }; QZ.play = 0; v.pause(); seekRaw(qzT(QZ.items[QZ.i]) + .02); qzDraw(); qzLay(true); if (op === 'Z') qzSfx(sn); qzSave(); }
async function qzMore() {
  const i = QZ.i, say = $('#qzSay').value.trim(); QZ.more = i; qzDraw(); await qzSave(); const r = await post2('/api/quiz_more', { i, say }).catch(() => ({ error: '沒有連上剪輯器，請再試一次' })); if (!QZ) return; QZ.more = null; if (r.error) { toast(r.error); if (QZ.i === i) qzDraw(); return; }
  QZ.items[i] = r.item; toast(`第 ${i + 1} 題多了 ${r.n} 個做法`); if (QZ.i === i) qzDraw();
}
function qzEnd() {
  $('#qzL').style.display = 'none'; const B = $('#qzBox'), got = QZ.items.map((_, i) => [i, qzOpt(i)]).filter(x => x[1]), web = new Set(got.filter(x => x[1].op === 'N').map(x => x[1].f[0])).size, left = QZ.items.filter((_, i) => !QZ.ans[i]).length;
  B.innerHTML = `<div class="qh"><b>選了 ${got.length} 個</b><span class="dimt">${left ? `還有 ${left} 題沒看` : '全部看完了'}</span><span style="flex:1"></span><button data-qz="close">先離開</button></div><div class="qm"><div class="ql">${got.map(([i, o]) => `<div data-qg="${i}"><small>${fmt(rawToEdit(qzT(QZ.items[i])) || 0)}</small><span>${esc2(qzName(o))}</span><small>${QOP[o.op]}${o.op !== 'Z' && qzSnd(o.snd) ? '＋' + esc2(qzSnd(o.snd).n) : ''}${o.sc ? `　${o.sc} 分` : ''}</small></div>`).join('') || '<p class="qw">還沒有選任何東西。</p>'}</div></div>
    <div class="qf"><button data-qz="back">回去選</button>${left ? `<button data-qz="auto" title="還沒看的題目，直接選分數最高的做法。之後都可以再改">剩下的選最高分</button>` : ''}<span class="g"></span><button class="primary" data-qz="apply" ${got.length ? '' : 'disabled'}>套用這 ${got.length} 個${web ? `（要上網找 ${web} 張圖）` : ''}</button></div>`;
}
function qzBox(o) {                    // 和 claude_pack.style_of 同一個算法
  const vert = v.videoHeight > v.videoWidth, sp = o.w.find(x => QSPOT[x]), k = o.w.reduce((s, x) => QSIZE[x] || s, 1);
  if (o.op === 'C') { const b = { cx: .5, cy: (QZ.sty[o.f[1]] || 'white') === 'card' ? (vert ? .225 : .17) : .26, s: 1 }; if (sp) { b.cx = vert ? .5 : [.2, .5, .8][QSPOT[sp][0] * 2]; b.cy = (vert ? [.225, .38, .53] : [.12, .5, .86])[QSPOT[sp][1] * 2]; } b.s = k; return b; }
  const t = o.op === 'A' && anT(qzKind(o)), base = t ? (vert ? t.vbox : t.box) : null, a = qzKey(o), logo = o.op === 'N' && /logo|標誌|標題/i.test(o.f[0]); let r = t ? t.size[1] / t.size[0] : o.op === 'N' ? 9 / 16 : (o.r || 1);
  if (!sp && k === 1 && !logo) return base ? { x: base[0], y: base[1], w: base[2] } : vert ? { x: .13, y: .185, w: .66 } : { x: .59, y: .1, w: .38 };
  const [A_, B_] = QSPOT[sp || (logo ? '左上' : '右上')]; let w = Math.min(.96, (base ? base[2] : vert ? .42 : .24) * k), h = w * r * (vert ? 9 / 16 : 16 / 9); if (h > .8) { w = w * .8 / h; h = .8; } if (vert) { const w2 = Math.min(w, SAFE.R - SAFE.L), h2 = w2 * r * 9 / 16; return safeBox({ x: SAFE.L + A_ * (SAFE.R - SAFE.L - w2), y: SAFE.T + B_ * (SAFE.S - SAFE.T - h2), w: w2 }, r); } const m = Math.min(.04, (1 - w) / 2); const r_ = { x: m + A_ * (1 - w - 2 * m), y: .05 + B_ * (.9 - h), w }, y_ = fiClear(r_); return y_ === null ? r_ : { ...r_, y: y_ };
}
function qzLay(fresh) {                 // 把選到的東西畫在影片上
  const L = $('#qzL'), o = QZ && QZ.i < QZ.items.length && qzOpt(); if (!o) { L.style.display = 'none'; L.innerHTML = ''; return; } L.style.display = 'block'; const b = qzBox(o), S = L.clientWidth, vert = v.videoHeight > v.videoWidth, pos = `left:${b.x * 100}%;top:${b.y * 100}%;width:${b.w * 100}%`;
  if (o.op === 'Z') { L.innerHTML = ''; return; }
  if (o.op === 'C') { L.innerHTML = '<img>'; const i = L.firstChild; i.style.cssText = `left:${b.cx * 100}%;top:${b.cy * 100}%;transform:translate(-50%,-50%);visibility:hidden`; i.onload = () => { i.style.width = i.naturalWidth * S / (vert ? 1080 : 1920) + 'px'; i.style.visibility = ''; }; i.src = cdImg(QZ.sty[o.f[1]] || 'white', o.f[0], vert ? 1 : 0, b.s); }
  else if (o.op === 'A') { const t = anT(qzKind(o)); if (!t) return; L.innerHTML = `<iframe src="${prevUrl(qzKind(o), qzP(o), qzDur(o))}" allowtransparency="true" style="${pos};aspect-ratio:${t.size[0]}/${t.size[1]}"></iframe>`; }
  else if (o.op === 'N') L.innerHTML = `<div class="ph" style="${pos}">${esc2(o.f[0])}<br>套用時上網找圖</div>`;
  else if (o.op === 'P') { L.innerHTML = `<img style="${pos}">`; const i = L.firstChild; i.onload = () => { const a = qzAns(), r = i.naturalHeight / i.naturalWidth; if (a && Math.abs((a.r || 1) - r) > .02) { a.r = r; const c = qzBox(qzOpt()); i.style.left = c.x * 100 + '%'; i.style.top = c.y * 100 + '%'; i.style.width = c.w * 100 + '%'; } }; i.src = qzPic(qzKey(o)); }
  else L.innerHTML = `<div class="ph" style="left:25%;top:30%;width:50%">影片停住，插播「${esc2(qzName(o))}」${qzDur(o)} 秒</div>`;
}
const qzFx = new Audio(); const qzSfx = k => { const x = qzSnd(k); if (!x) qzFx.pause(); else { playSfx(x.p, .6); } };
function qzPlay() { const q = QZ.items[QZ.i]; $('#qzL').style.display = 'none'; QZ.play = 1; seekRaw(Math.max(offsets[q.c], qzT(q) - 1.2)); v.play().catch(() => { }); }
setInterval(() => { if (!QZ || !QZ.play) return; const q = QZ.items[QZ.i], o = q && qzOpt(); if (!o) { QZ.play = 0; return; } const t = v.currentTime - qzT(q); if (QZ.play === 1 && t >= 0 && t < 3) { QZ.play = 2; qzLay(true); qzSfx(o.snd); } else if (QZ.play === 2 && (t > qzDur(o) || v.paused)) { QZ.play = 0; v.pause(); seekRaw(qzT(q) + .02); } }, 40);
const qzClean = s => s.replace(/[|\n@`]/g, ' ').trim(), qzLine = i => { const q = QZ.items[i], o = qzOpt(i), sn = o.op !== 'I' && o.snd ? '音' + o.snd : '', x = [...o.w, sn].filter(Boolean).join(' '); if (o.op === 'Z') return sn ? [`Z${q.id}`, q.quote, sn].join('|') : ''; return [`${o.op}${q.id}`, q.quote, ...o.f.map(qzClean), ...(x ? ['@' + x] : [])].join('|'); };
function qzPick(k) { const q = QZ.items[QZ.i]; if (!q || !q.opts[k]) return; const x = q.opts[k]; QZ.ans[QZ.i] = { o: k, f: [...x.f], w: [...x.w], snd: x.snd || 0 }; QZ.play = 0; v.pause(); seekRaw(qzT(q) + .02); qzDraw(); qzLay(true); qzSfx(x.snd); qzSave(); }
async function qzApply() { const lines = QZ.items.map((_, i) => qzOpt(i) ? qzLine(i) : '').filter(Boolean).join('\n'); await qzSave(true); qzClose_(); return runClaude('picked', lines); }
const qzClose_ = () => { QZ = null; document.body.classList.remove('qz'); $('#qzBox').style.display = 'none'; $('#qzL').style.display = 'none'; $('#qzL').innerHTML = ''; };
$('#qzBox').addEventListener('click', e => {
  if (!QZ) return; let b; const a = qzAns();
  if (b = e.target.closest('[data-qo]')) return qzPick(+b.dataset.qo); if (b = e.target.closest('[data-qg]')) return qzGo(+b.dataset.qg);
  if (b = e.target.closest('[data-qs]')) { a.snd = +b.dataset.qs; qzSfx(a.snd); const l = $('#qzSl'), t = l ? l.scrollTop : 0; qzDraw(); if (l && $('#qzSl')) $('#qzSl').scrollTop = t; return qzSave(); }
  if (b = e.target.closest('[data-ql]')) { const k = b.dataset.ql; if (k === 'Z') { QZ.lib = ''; return qzOwn('Z', ['']); } QZ.lib = QZ.lib === k ? '' : k; return qzDraw(); }
  if (b = e.target.closest('[data-qa]')) return qzOwn('A', qzFill(b.dataset.qa), []); if (b = e.target.closest('[data-qe]')) { const x = aByKey[b.dataset.qe]; return x.type === 'video' && !x.alpha ? qzOwn('I', ['#' + x.key, String(Math.min(5, Math.round(x.dur || 3)))], []) : qzOwn('P', ['#' + x.key, '小']); }
  if (b = e.target.closest('[data-qk]')) { QZ.sc = b.dataset.qk; return qzDraw(); }
  if (b = e.target.closest('[data-qy]')) { const o = qzOpt(); if (!o || o.op !== 'C') return qzOwn('C', [qzFill('shake')[1].slice(0, 14), b.dataset.qy]); a.f[1] = b.dataset.qy; qzDraw(); qzLay(true); return qzSave(); }
  if (b = e.target.closest('[data-qp]')) { const was = a.w.includes(b.dataset.qp); a.w = a.w.filter(x => !QSPOT[x]); if (!was) a.w.push(b.dataset.qp); qzDraw(); qzLay(true); return qzSave(); }
  if (!(b = e.target.closest('[data-qz]')) || b.disabled) return; const w = b.dataset.qz;
  if (w === 'close') qzClose(); else if (w === 'next') qzGo(QZ.i + 1); else if (w === 'prev') qzGo(QZ.i - 1); else if (w === 'skip') { QZ.ans[QZ.i] = { o: -1 }; qzSave(); qzGo(QZ.i + 1); } else if (w === 'end') qzGo(QZ.items.length); else if (w === 'back') { const i = QZ.items.findIndex((_, k) => !QZ.ans[k]); qzGo(i < 0 ? 0 : i); } else if (w === 'play') qzPlay(); else if (w === 'more') qzMore(); else if (w === 'snds') { QZ.sl = !QZ.sl; qzDraw(); } else if (w === 'auto') { QZ.items.forEach((q, i) => { if (!QZ.ans[i] && q.opts[0]) { const x = q.opts.reduce((m, y) => (y.sc || 0) > (m.sc || 0) ? y : m); QZ.ans[i] = { o: q.opts.indexOf(x), f: [...x.f], w: [...x.w], snd: x.snd || 0 }; } }); qzSave(); qzEnd(); } else if (w === 'apply') qzApply();
});
let qzTm; $('#qzBox').addEventListener('input', e => { if (e.target.id === 'qzSq') { QZ.sq = e.target.value; $('#qzSl').innerHTML = qzSl(qzOpt()); return; } const k = e.target.dataset.qf; if (k === undefined || !qzAns()) return; qzAns().f[+k] = e.target.value; clearTimeout(qzTm); qzTm = setTimeout(() => { if (!QZ) return; qzLay(true); qzSave(); const s = $('#qzBox .qo button.on span'); if (s) s.textContent = qzName(qzOpt()); }, 400); });
window.addEventListener('keydown', e => {
  if (!QZ || $('#clWait').style.display === 'flex') return; if (/^(INPUT|TEXTAREA)$/.test(e.target.tagName)) { e.stopImmediatePropagation(); if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { if (e.target.id === 'qzSay') qzMore(); else e.target.blur(); } return; }
  if (e.ctrlKey || e.metaKey || e.altKey) return; e.stopImmediatePropagation(); const go = s => { const b = $(`#qzBox [data-qz=${s}]`); if (b && !b.disabled) b.click(); };
  if (/^[1-9]$/.test(e.key)) { const q = QZ.items[QZ.i]; if (q) qzPick(qzOrd(q)[+e.key - 1]); } else if (e.key === 'Enter' || e.key === 'ArrowRight') { e.preventDefault(); go(QZ.i < QZ.items.length ? 'next' : 'none'); } else if (e.key === 'ArrowLeft') { e.preventDefault(); if (QZ.i) qzGo(QZ.i - 1); } else if (e.key === ' ') { e.preventDefault(); go('play'); } else if (e.key === '0') go('skip'); else if (e.key === 'Escape') qzClose();
}, true);
const _openTabQ = openTab; openTab = function (t) { if (QZ) qzClose(); return _openTabQ(t); };

// ===================================================================
//  一鍵配樂：分章節放音樂（後端 music.py，資料在 studio.json 的 bgm_segs）
// ===================================================================
const mxList = () => clone(ST.set.bgm_segs || []), mxSet = (L, n) => setStudio({ bgm_segs: L }, n || '改章節配樂'), mxNm = p => p ? baseName(p).replace(/^\d+_/, '') : '不放音樂';
document.head.insertAdjacentHTML('beforeend', `<style>#mxBox .mx { border:1px solid var(--line); border-radius:9px; padding:9px 10px; margin-top:8px; } #mxBox .mx.on { border-color:var(--accent); } #mxBox .mx .h { display:flex; gap:8px; align-items:center; } #mxBox .mx .h input { flex:1; min-width:0; font-weight:600; background:transparent; border-color:transparent; padding:3px 5px; } #mxBox .mx .h input:hover, #mxBox .mx .h input:focus { border-color:var(--line2); } #mxBox .mx .h small { color:var(--dim); white-space:nowrap; } #mxBox .mx .m { display:flex; gap:6px; margin-top:7px; } #mxBox .mx select { flex:1; min-width:0; } #mxBox > .cr { display:flex; gap:7px; flex-wrap:wrap; } #mxBox .tm { font-variant-numeric:tabular-nums; } .tb.bg.off { opacity:.45; } .tb.bg .e.l { background:#ffffff40; }</style>`);
function mxStat() {                     // 混音的狀態
  if (!MIX) return ''; if (MIX.running) return `<i class="spn"></i>${esc2(MIX.msg || '等你改完就重新混音')}${MIX.k ? '，現在先播上一版' : ''}`; if (MIX.err) return `<i class="wd"></i>混音沒有完成：${esc2(MIX.err)}`;
  const R = MIX.rep || [], n = k => R.filter(x => x.how === k).length; return MIX.k ? `✓ 混好了，輸出就是現在聽到的這條${n('beat') ? `。${n('beat')} 個接點對拍` : ''}${n('echo') ? `，${n('echo')} 個用回音收尾` : ''}` : '';
}
function mxDraw() {
  const B = $('#mxBox'); if (!B || !ST) return; const L = bgSegs(), cur = L.length ? bgNow(rawToEdit(v.currentTime) || 0).id : null, V = ST.opt.bgm_vols;
  if (B.contains(document.activeElement) && /^(INPUT|SELECT)$/.test(document.activeElement.tagName) && B.dataset.n === String(L.length)) return; B.dataset.n = L.length;
  B.innerHTML = `<h3>一鍵配樂</h3><p>Claude 看完整支影片，分好章節，從你的素材庫挑適合的歌，像 DJ 一樣對拍接成一整條。講話時會變小聲。</p>
    <div class="cr"><button class="primary" data-mx="go">${L.length ? '重新配樂' : '一鍵配樂'}</button>${L.length ? '<button data-mx="add">在播放頭換音樂</button><button data-mx="clear">全部拿掉</button>' : ''}</div>${L.length ? `<div id="mxSt">${mxStat()}</div>` : ''}
    ${L.length ? `<div class="strow" style="margin-top:12px"><span>配樂音量</span><div class="opts" data-k="bgm_vol">${Object.entries(V).map(([k, n]) => `<button data-v="${k}" class="${k === ST.set.bgm_vol ? 'on' : ''}">${n}</button>`).join('')}</div></div>` : ''}
    ${L.map((x, i) => { const s = x.s, al = [...new Set([...(s.alts || []), s.p].filter(Boolean))]; return `<div class="mx ${s.id === cur ? 'on' : ''}" data-id="${s.id}"><div class="h"><button data-mx="seek" class="tm" title="跳到這裡播放">▶ ${fmt(e2d(x.et, i > 0))}</button><input type="text" data-mf="name" value="${esc2(s.name || '')}" placeholder="章節名稱"><small>${esc2(s.mood || '')}　${Math.round(x.end - x.et)} 秒</small></div>
      <div class="m"><select data-mf="p"><option value="">不放音樂</option>${al.length ? `<optgroup label="推薦">${al.map(p => `<option value="${esc2(p)}" ${p === s.p ? 'selected' : ''}>${esc2(mxNm(p))}</option>`).join('')}</optgroup>` : ''}<optgroup label="全部">${ST.bgm.filter(b => !al.includes(b.p)).map(b => `<option value="${esc2(b.p)}">${esc2(mxNm(b.p))}</option>`).join('')}</optgroup></select>${al.length > 1 ? '<button data-mx="next" title="換成下一首推薦的">換一首</button>' : ''}${i ? '<button data-mx="del" title="拿掉這段，前一首會接著播">✕</button>' : ''}</div></div>`; }).join('')}`;
}
async function mxGot(segs, use) {
  await setStudio({ bgm_segs: segs }, '一鍵配樂'); openTab('music'); toast(`配好 ${segs.length} 段音樂${use ? `，約 ${((use.in + use.out) / 1000).toFixed(1)}k token` : '（用電腦自己配的，登入 Claude 會更準）'}，正在混成一條`);
}
$('#studioPane').addEventListener('click', async e => {
  const b = e.target.closest('#mxBox [data-mx]'); if (!b) return; e.stopPropagation(); const w = b.dataset.mx, L = mxList(), id = (b.closest('.mx') || {}).dataset?.id, s = L.find(x => x.id === id);
  if (w === 'go') return runClaude('music');
  if (w === 'clear') return mxSet([], '拿掉章節配樂');
  if (w === 'seek') { const x = bgSegs().find(y => y.s.id === id); if (!x) return; stopIns(); seekD(e2d(x.et, x.et > 0)); v.play().catch(() => { }); return; }
  if (w === 'next') { const al = s.alts || []; s.p = al[(al.indexOf(s.p) + 1) % al.length]; await mxSet(L, '換一首配樂'); const x = bgSegs().find(y => y.s.id === id), n = rawToEdit(v.currentTime) || 0; if (x && (n < x.et || n >= x.end)) seekD(e2d(x.et, x.et > 0)); toast(mxNm(s.p)); return; }
  if (w === 'del') return mxSet(L.filter(x => x.id !== id), '拿掉一段配樂');
  if (w === 'add') { const et = rawToEdit(v.currentTime) || 0, now = bgNow(et), me = L.find(x => x.id === now.id); if (et - now.at < 2) return toast('這裡已經是換音樂的地方，把播放頭往後移'); const [c, t] = clipTime(v.currentTime), al = (me && me.alts || []).filter(p => p !== me.p), q = al[0] || (ST.bgm.find(x => x.p !== (me && me.p)) || {}).p || ''; L.push({ id: 'bg' + Date.now(), c, t: Math.round(t * 100) / 100, p: q, name: '', mood: '', alts: me ? me.alts : [] }); return mxSet(L, '在播放頭換音樂'); }
}, true);
$('#studioPane').addEventListener('change', e => { const f = e.target.dataset.mf; if (!f || !e.target.closest('#mxBox')) return; e.stopPropagation(); const L = mxList(), s = L.find(x => x.id === e.target.closest('.mx').dataset.id); if (!s) return; s[f] = e.target.value; e.target.blur(); mxSet(L, f === 'p' ? '換一首配樂' : '改章節名稱'); }, true);
function mxHit(e, tb) {                 // 時間軸上的配樂：拖左邊改換歌的位置，點一下到音樂分頁
  const id = tb.dataset.id, x = bgSegs().find(y => y.s.id === id); if (!x || !e.target.classList.contains('e')) { openTab('music'); if (x) setTimeout(() => { const c = $(`#mxBox [data-id="${id}"]`); if (c) c.scrollIntoView({ block: 'center' }); }, 400); return; }
  const all = bgSegs(), k = all.findIndex(y => y.s.id === id), lo = all[k - 1].et + 1, hi = x.end - 1; let et = null; e.preventDefault(); v.pause();
  const mv = ev => { et = Math.max(lo, Math.min(hi, d2e(evT(ev)).et)); if (!ev.altKey) { let b = null; insStops().forEach(s => { const d = Math.abs(s - et); if (d < 12 / PPS && s > lo && s < hi && (!b || d < b.d)) b = { d, s }; }); if (b) et = b.s; } $('#tlsnap').style.display = 'block'; $('#tlsnap').style.left = e2d(et, true) * PPS + 'px'; $('#tlHint').textContent = `從 ${fmt(e2d(et, true))} 開始換音樂`; };
  const up = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); $('#tlsnap').style.display = 'none'; $('#tlHint').textContent = ''; if (et === null) return; const L = mxList(), s = L.find(y => y.id === id), [c, t] = clipTime(editToRaw(et)); s.c = c; s.t = Math.round(t * 100) / 100; mxSet(L, '移動換音樂的位置'); };
  window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
}
let mxCur = null; setInterval(() => { if (CUR !== 'music' || !ST || !(ST.set.bgm_segs || []).length) return; const id = bgNow(rawToEdit(v.currentTime) || 0).id; if (id === mxCur) return; mxCur = id; document.querySelectorAll('#mxBox .mx').forEach(d => d.classList.toggle('on', d.dataset.id === id)); }, 300);

// ===================================================================
//  發佈文案：各平台的標題、內文、標籤（後端 posts.py）
// ===================================================================
let PO = null, poTm = null; const poHint = {};
$('#sfxPane').insertAdjacentHTML('afterend', '<div id="postPane" class="pane"></div>');
const _openTabP = openTab; openTab = function (t) { _openTabP(t); $('#postPane').style.display = t === 'post' ? 'block' : 'none'; if (t === 'post') { TAB = t; poLoad(); } };
async function poLoad(id) { const d = await jget('/api/post').catch(() => null); if (!d || d.error) { $('#postPane').innerHTML = `<p class="phint">${d ? esc2(d.error) : '這個功能需要新版剪輯器，請按上方的「立即更新剪輯器」。'}</p>`; return; } PO = { id: id || PO && PO.id || 'main', pl: PO && PO.pl, ...d }; if (!PO.targets.some(t => t.id === PO.id)) PO.id = 'main'; poDraw(); }
const poOpen = id => { PO = { ...(PO || {}), id }; openTab('post'); };
const poT = () => PO.targets.find(t => t.id === PO.id), poD = () => (PO.data[PO.id] || {})[PO.pl];
async function poGot(use) { openTab('post'); await poLoad(); toast(`文案寫好了，約 ${((use.in + use.out) / 1000).toFixed(1)}k token`); }
function poText(k, d) {                 // 要貼到平台的整段內文
  const P_ = PO.plats[k], ft = (PO.foot[k] || '').trim(), L = []; if (k === 'bl') return [d.body, ft].filter(Boolean).join('\n\n'); if (!P_.title) L.push(d.titles[d.pick || 0] + (d.body ? '\n' + d.body : '')); else L.push(d.body);
  if (k === 'yt' && !d.nochap && (d.chap || []).length) L.push('章節\n' + d.chap.join('\n')); if (ft) L.push(ft); if (d.tags.length) L.push(d.tags.map(t => '#' + t).join(' ')); return L.filter(Boolean).join('\n\n');
}
const poCmt = d => [d.cmt, !d.nochap && (d.chap || []).length ? '时间点\n' + d.chap.join('\n') : ''].filter(Boolean).join('\n\n');      // B 站置頂留言：留言裡的時間可以點
function poCheck(k, d) {                 // [等級, 說明]：ok、warn、err
  const P_ = PO.plats[k], t = d.titles[d.pick || 0] || '', all = poText(k, d), o = [], n = t.length, ht = k === 'bl' ? d.tags.length : (all.match(/#[^\s#]+/g) || []).length;
  o.push(n > P_.tmax ? ['err', `${P_.title ? '標題' : '第一句'} ${n} 字，超過 ${P_.tmax} 字`] : n > P_.tgood ? ['warn', `${P_.title ? '標題' : '第一句'} ${n} 字，手機上可能看不完，建議 ${P_.tgood} 字內`] : ['ok', `${P_.title ? '標題' : '第一句'} ${n} 字`]);
  o.push(all.length > P_.bmax ? ['err', `內文 ${all.length} 字，超過 ${P_.bmax} 字`] : ['ok', `內文 ${all.length} 字，上限 ${P_.bmax}`]); o.push(ht > P_.hmax ? ['err', `標籤 ${ht} 個，最多 ${P_.hmax} 個`] : ['ok', `標籤 ${ht} 個`]);
  if (!P_.link && /https?:\/\/|www\./i.test(all)) o.push(k === 'bl' ? ['err', 'B 站把導流的連結當成違規推廣，請拿掉'] : ['warn', 'Facebook 說沒有連結的說明表現比較好，連結可以改放留言']);
  if (P_.title && /[<>]/.test(t + all)) o.push(['err', 'YouTube 不能用 < 和 >']); if (k === 'yt') o.push(d.nochap ? ['ok', '沒有放章節'] : (d.chap || []).length ? ['ok', `章節 ${d.chap.length} 個，時間對得上成品`] : ['warn', '章節不到 3 個，YouTube 不會顯示']);
  if (k === 'bl') { const lg = d.tags.filter(x => x.length > 20); if (lg.length) o.push(['err', `標籤太長（20 字內）：${lg.join('、')}`]); }
  const now = [t, all, d.cmt, d.tags].join(' '); (d.warn || []).forEach(x => { const w = x.includes('：') && x.split('：').pop().split('、'); if (!w || w.some(q => now.replace(/(\d)[,，](?=\d)/g, '$1').includes(q))) o.push(['warn', x]); }); return o;      // 已經改掉的字就不再提醒
}
const poChk = (k, d) => poCheck(k, d).map(([l, m]) => `<div class="${l}">${l === 'ok' ? '✓' : '<i class="wd"></i>'} ${esc2(m)}</div>`).join('');
function poDraw() {
  const B = $('#postPane'), t = poT(), D = PO.data[PO.id] || {}; if (!t.plats.includes(PO.pl)) PO.pl = t.plats[0]; const k = PO.pl, P_ = PO.plats[k], d = D[k], any = t.plats.some(x => D[x]);
  B.innerHTML = `${PO.targets.length > 1 ? `<select id="poId" style="width:100%;margin-bottom:12px">${PO.targets.map(x => `<option value="${x.id}" ${x.id === PO.id ? 'selected' : ''}>${esc2(x.n)}</option>`).join('')}</select>` : ''}
    <div class="pogo"><input type="text" id="poH" placeholder="這次想強調什麼（可以不填）" value="${esc2(poHint[PO.id] || '')}"><button class="${any ? '' : 'primary'}" data-po="go">${any ? '全部重寫' : '一鍵產生文案'}</button></div>
    ${any ? '' : `<p class="phint">Claude 看完逐字稿，照平台規定寫標題、內文和標籤：${t.plats.map(x => PO.plats[x].n).join('、')}。</p>`}
    ${any && t.plats.length > 1 ? `<div class="opts popl">${t.plats.map(x => `<button data-pl="${x}" class="${x === k ? 'on' : ''}">${PO.plats[x].n.replace('YouTube Shorts', 'Shorts')}</button>`).join('')}</div>` : ''}
    ${!any ? '' : !d ? `<p class="phint">這個平台還沒有文案。</p><button data-po="one">寫 ${P_.n}</button>` : `
    <h4 class="grp">${P_.title ? '標題' : '開頭第一句'}<small>點一個來用，可以直接改</small></h4>
    <div class="poti">${d.titles.map((x, i) => `<div class="${i === (d.pick || 0) ? 'on' : ''}" data-ti="${i}"><textarea rows="1" data-pt="${i}">${esc2(x)}</textarea><small>${x.length}</small></div>`).join('')}</div>
    ${P_.title ? '<button data-po="ct" class="pocp">複製標題</button>' : ''}
    <h4 class="grp">${P_.title ? '說明' : '內文'}</h4><textarea id="poB" rows="${k === 'yt' ? 11 : 6}">${esc2(d.body)}</textarea>
    ${k !== 'bl' && k === 'yt' && (d.chap || []).length ? `<label class="chk poch"><input type="checkbox" id="poN" ${d.nochap ? '' : 'checked'}> 放章節</label>${d.nochap ? '' : `<pre class="poc">${esc2(d.chap.join('\n'))}</pre>`}` : ''}
    <h4 class="grp">標籤<small>用空格分開</small></h4><input type="text" id="poG" value="${esc2(d.tags.map(x => k === 'bl' ? x : '#' + x).join(' '))}" style="width:100%">
    ${k === 'bl' ? poBili(d) : ''}
    <details class="poft" ${PO.ftOpen ? 'open' : ''}><summary>每次都要放的內容${(PO.foot[k] || '').trim() ? '' : '（還沒設定）'}</summary><textarea id="poF" rows="3" placeholder="例如賣場連結、頻道介紹。${PO.brand ? `「${esc2(PO.brand)}」` : ''}的每支影片都會自動加在最後">${esc2(PO.foot[k] || '')}</textarea></details>
    <button class="primary poall" data-po="ca">${k === 'bl' ? '複製簡介' : `複製${P_.title ? '說明' : '整篇'}（含${k === 'yt' && (d.chap || []).length && !d.nochap ? '章節、' : ''}標籤）`}</button>
    <div class="cr pobt"><button data-po="open">打開 ${P_.n.split(' ')[0]}</button><button data-po="one">只重寫這個平台</button></div>
    ${P_.title && d.keywords && d.keywords.length ? `<h4 class="grp">後台的「標籤」欄<small>影響很小，順手貼就好</small></h4><div class="pokw"><span>${esc2(d.keywords.join(', '))}</span><button data-po="ck">複製</button></div>` : ''}
    <h4 class="grp">檢查</h4><div class="pock">${poChk(k, d)}</div>`}`;
  B.querySelectorAll('.poti textarea').forEach(poFit);
}
function poBili(d) {                     // B 站投稿頁：標籤一個一個貼，分區、聲明、置頂留言
  const sp = [['類型', '自制', '自己拍、自己剪的選這個'], ['分區', d.zone || '—', '建議的，名稱以投稿頁為準。送出後不能改'], ['聲明', (PO.ai || []).length ? '含AI生成内容' : '不用勾', (PO.ai || []).length ? `這支用了 AI ${PO.ai.join('、')}` : '有用 AI 做的畫面或配音才要勾'], ['商業推廣', '看情況', '幫別人宣傳商品要做商業聲明'], ['封面', '4:3 和 16:9', '封面分頁按「做 B 站版」，兩張一起存好'], ['影片', 'B站版_…', '右上角「輸出影片」選 B 站版：字幕換簡體，拿掉帳號和二維碼']];
  return `<div class="blt">${d.tags.map((x, i) => `<button data-blt="${i}" title="點一下複製"><b>${i + 1}</b>${esc2(x)}</button>`).join('')}</div><small class="blh">點一個複製一個，貼上後按 Enter。照順序貼，最精準的在前面</small>
    <h4 class="grp">置頂留言<small>發佈後自己留言再置頂，時間可以點</small></h4><textarea id="poC" rows="3">${esc2(d.cmt || '')}</textarea>${(d.chap || []).length ? `<label class="chk poch"><input type="checkbox" id="poN" ${d.nochap ? '' : 'checked'}> 加上時間點</label>${d.nochap ? '' : `<pre class="poc">${esc2(d.chap.join('\n'))}</pre>`}` : ''}<button data-po="cc" class="pocp">複製置頂留言</button>
    <h4 class="grp">投稿頁要選的</h4><table class="blv">${sp.map(([a, b, c]) => `<tr><td>${a}</td><td><b>${esc2(b)}</b><small>${esc2(c)}</small></td></tr>`).join('')}</table>`;
}
const poFit = x => { x.style.height = 'auto'; x.style.height = x.scrollHeight + 2 + 'px'; };
async function poCopy(t, m) { try { await navigator.clipboard.writeText(t); } catch (e) { const x = document.createElement('textarea'); x.value = t; document.body.appendChild(x); x.select(); document.execCommand('copy'); x.remove(); } toast(m); }
function poSave() { const id = PO.id, plat = PO.pl, d = poD(); clearTimeout(poTm); poTm = setTimeout(() => post2('/api/post_save', { id, plat, d: { titles: d.titles, pick: d.pick, body: d.body, tags: d.tags, keywords: d.keywords, nochap: !!d.nochap, ...(plat === 'bl' ? { cmt: d.cmt || '' } : {}) } }), 500); const c = $('#postPane .pock'); if (c) c.innerHTML = poChk(plat, d); }
function poRun(plats) { if (Object.keys(PO.data[PO.id] || {}).some(k => !plats || plats.includes(k)) && !confirm('會蓋掉現在的文案，包含你改過的字。要重寫嗎？')) return; runClaude('post', JSON.stringify({ id: PO.id, plats, hint: poHint[PO.id] || '' })); }
$('#postPane').addEventListener('click', e => {
  let b; const d = PO && poD(); if (b = e.target.closest('[data-pl]')) { PO.pl = b.dataset.pl; return poDraw(); }
  if (b = e.target.closest('[data-ti]')) { const i = +b.dataset.ti; if (d.pick !== i) { d.pick = i; document.querySelectorAll('.poti > div').forEach((x, k) => x.classList.toggle('on', k === i)); poSave(); } return; }
  if (b = e.target.closest('[data-blt]')) { b.classList.add('ok'); return poCopy(d.tags[+b.dataset.blt], '標籤複製好了'); }
  if (!(b = e.target.closest('[data-po]'))) return; const w = b.dataset.po;
  if (w === 'go') poRun(); else if (w === 'one') poRun([PO.pl]); else if (w === 'ct') poCopy(d.titles[d.pick || 0], '標題複製好了'); else if (w === 'ca') poCopy(poText(PO.pl, d), '複製好了，到平台貼上'); else if (w === 'cc') poCopy(poCmt(d), '置頂留言複製好了'); else if (w === 'ck') poCopy(d.keywords.join(', '), '複製好了'); else if (w === 'open') window.open(PO.plats[PO.pl].url, '_blank', 'noopener');
});
$('#postPane').addEventListener('input', e => {
  const x = e.target, d = poD(); if (x.id === 'poH') { poHint[PO.id] = x.value; return; }
  if (x.dataset.pt !== undefined) { x.value = x.value.replace(/\n/g, ''); d.titles[+x.dataset.pt] = x.value; x.nextElementSibling.textContent = x.value.length; poFit(x); poSave(); }
  else if (x.id === 'poC') { d.cmt = x.value; poSave(); } else if (x.id === 'poB') { d.body = x.value; poSave(); } else if (x.id === 'poG') { d.tags = x.value.split(/[\s,，#＃]+/).filter(Boolean); poSave(); }
  else if (x.id === 'poF') { PO.foot[PO.pl] = x.value; clearTimeout(poSave.f); poSave.f = setTimeout(() => post2('/api/post_foot', { brand: PO.brand, foot: PO.foot }), 600); const c = $('#postPane .pock'); if (c) c.innerHTML = poChk(PO.pl, d); }
});
$('#postPane').addEventListener('change', e => { if (e.target.id === 'poId') { PO.id = e.target.value; PO.pl = null; poDraw(); } else if (e.target.id === 'poN') { poD().nochap = !e.target.checked; poSave(); poDraw(); } });
$('#postPane').addEventListener('toggle', e => { if (e.target.classList.contains('poft')) PO.ftOpen = e.target.open; }, true);

// ===================================================================
//  影片去背：素材卡片和右邊的設定都用這一列。做好的檔案會留著，切換不用重做
// ===================================================================
const VCM = { auto: '自動判斷', person: '真人', object: '商品或其他', anime: '動漫人物', key: '綠幕或純色背景' };
const vcJob = k => AIJ.find(j => j.kind === 'vcut' && VCJ[k] === j.id && /run|wait/.test(j.state)); const VCJ = {}, VCE = {};
function vcRow(a, wide) {
  const j = vcJob(a.key), c = a.vcut || {}, cur = a.cutv ? c.mode : ''; if (j) return `<div class="vc" data-vc="${a.key}"><span class="vcm">${esc2(j.msg || '排隊中')}</span><button data-vcs="${j.id}">取消</button></div>`;
  return `<div class="vc" data-vc="${a.key}"><select title="去掉影片的背景">${`<option value="" ${cur ? '' : 'selected'}>${wide ? '不去背' : '去背：不用'}</option>`}${Object.entries(VCM).map(([k, n]) => `<option value="${k}" ${cur === k ? 'selected' : ''}>${wide ? '' : '去背：'}${n}${cur === k && k === 'auto' && VCM[c.used] ? `（${VCM[c.used]}）` : ''}</option>`).join('')}</select></div>${VCE[a.key] ? `<p class="warn vce">${esc2(VCE[a.key])}</p>` : wide && cur ? `<p class="dimt vce">邊緣不乾淨就換一種。真人只留人，手上的東西要一起留請選「商品或其他」。</p>` : ''}`;
}
window.vcRow = vcRow;
const vcDraw = () => { document.querySelectorAll('.vc[data-vc]').forEach(e => { const a = aByKey[e.dataset.vc]; if (!a || e.contains(document.activeElement) && !vcJob(a.key) && document.activeElement.tagName === 'SELECT') return; const wide = !!e.closest('#insp'), n = document.createElement('div'); n.innerHTML = vcRow(a, wide); const x = e.nextElementSibling; if (x && x.classList.contains('vce')) x.remove(); e.replaceWith(...n.childNodes); }); };
const vcDone = async () => { await loadAssets(); ovlKey = null; const L = $('#insL .m'); if (L) L.dataset.k = ''; $('#insL').dataset.k = ''; tlSig = ''; vcDraw(); };
async function vcSet(key, mode) {
  delete VCE[key]; const a = aByKey[key]; if (!a) return;
  if (!mode) { await post2('/api/asset_edit', { key, vcut: false }); await vcDone(); return toast('已經放回原本的背景'); }
  if (a.dur > 181) { VCE[key] = `這支有 ${lenZh(a.dur)}，去背最多 3 分鐘。先用「選片段」切短再去背。`; return vcDraw(); }
  const id = await make('vcut', { key, mode }, async r => { delete VCJ[key]; await vcDone(); toast(`去背好了（${r.used}）`); }, async m => { delete VCJ[key]; if (m) VCE[key] = m; vcDraw(); });
  if (id) { VCJ[key] = id; vcDraw(); }
}
document.addEventListener('change', e => { const b = e.target.closest && e.target.closest('.vc[data-vc]'); if (b && e.target.tagName === 'SELECT') { e.stopPropagation(); const k = b.dataset.vc, m = e.target.value; e.target.blur(); vcSet(k, m); } if (e.target.id === 'inC') IN.cut = e.target.checked; }, true);
document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-vcs]'); if (b) { e.stopPropagation(); post2('/api/ai_cancel', { id: b.dataset.vcs }); b.disabled = true; } }, true);
setInterval(() => { document.querySelectorAll('.vc[data-vc]').forEach(e => { const j = vcJob(e.dataset.vc), s = e.querySelector('.vcm'); if (!!j !== !!s) vcDraw(); else if (j && s.textContent !== j.msg) s.textContent = j.msg || '排隊中'; }); }, 500);
document.head.insertAdjacentHTML('beforeend', `<style>
.vc { display:flex; gap:6px; align-items:center; margin:4px 0; min-width:0; } .vc select { flex:1; min-width:0; width:100%; } .vc .vcm { flex:1; min-width:0; font-size:12px; color:var(--accent); line-height:1.4; } .vc button { flex:none; } .vce { margin:4px 0 !important; font-size:12px !important; line-height:1.5; } #ovl .full.cv, #ovl .full.cv video { background:none !important; }
</style>`);

// ===================================================================
//  背景音樂避開已經有聲音的地方（算法跟 bgmskip.py 一樣，要一起改）
// ===================================================================
let BS = { snd: {}, job: {} }, bsC = { k: '', v: [] }, bsT = null;
const bsOn = () => !!(ST && (ST.set.bgm || (ST.set.bgm_segs || []).some(x => x.p)));
async function bsLoad() {
  clearTimeout(bsT); if (bsOn()) { try { const was = JSON.stringify(BS); BS = await jget('/api/bgm_skip'); if (was !== JSON.stringify(BS)) { tlSig = ''; bsDraw(); } } catch (e) { } }
  bsT = setTimeout(bsLoad, BS.job.running ? 900 : 4000);
}
const bsClips = () => {      // 有自己聲音的插入和蓋上去的影片
  const L = insList(), o = []; L.forEach(x => { if (x.m.video && !x.m.alpha && (x.m.vol ?? 1) > 0 && BS.snd[x.m.key]) o.push({ m: x.m, a: x.a, b: x.b, n: x.m.label || '插入片段', off: x.m.bgm !== 'on' }); });
  A.placements.forEach(p => { const a = aByKey[p.key], s = plStart(p); if (!a || a.type !== 'video' || a.alpha || !(p.vol > 0) || !BS.snd[p.key] || s === null) return; const e = rawToEdit(s); o.push({ p, a: e2d(e, true, L), b: e2d(e + (p.dur || 4), false, L), n: a.user_title || a.title || a.file, off: p.bgm !== 'on' }); });
  return o.sort((p, q) => p.a - q.a);
};
const bsMute = m => {        // 指定不放的原片範圍，剪掉的部分不算
  const L = insList(), o = []; spans.forEach((x, i) => { const a = Math.max(x.s, m.s), b = Math.min(x.e, m.e); if (x.c === m.c && b - a > .05) o.push([e2d(cum[i] + a - x.s, true, L), e2d(cum[i] + b - x.s, false, L)]); }); return o;
};
window.bsRanges = () => {
  if (!bsOn() || !spans.length) return []; const S = ST.set, k = JSON.stringify([S.bgm_skip, S.bgm_mute, BS.snd, spans.length, editLen, insList().map(x => [x.m.id, x.a, x.b, x.m.vol, x.m.bgm]), A.placements.map(p => [p.key, plStart(p), p.dur, p.vol, p.bgm])]); if (bsC.k === k) return bsC.v;
  const R = [...(S.bgm_skip ? bsClips().filter(x => x.off).map(x => [x.a, x.b]) : []), ...(S.bgm_mute || []).flatMap(bsMute)].filter(r => r[1] - r[0] > .05).sort((p, q) => p[0] - q[0]), o = [];
  R.forEach(r => { const z = o[o.length - 1]; if (z && r[0] - z[1] < 1.5) z[1] = Math.max(z[1], r[1]); else o.push([...r]); }); bsC = { k, v: o }; return o;
};
window.bsGate = t => bsRanges().reduce((g, [a, b]) => g * (1 - Math.max(0, Math.min(1, (t - Math.max(0, a - .25)) / .3)) * Math.max(0, Math.min(1, (b + .55 - t) / .6))), 1);
// 現場聲音關掉的段落（2 秒以上）沒人講話，音樂放大。跟 bgmskip.lifts、lift_filt 一樣
let blC = {};
window.bsLifts = () => {
  if (!bsOn() || !ST.set.bgm_lift || !MUTES.length || !spans.length) return []; const L = insList(), k = JSON.stringify([MUTES, spans.length, editLen, L.map(x => [x.a, x.b])]); if (blC.k === k) return blC.v; const o = [];
  spans.forEach((x, i) => { if (!MUTES.some(m => m[0] === x.c && Math.min(x.e, m[2]) - Math.max(x.s, m[1]) > .6 * (x.e - x.s))) return; const a = e2d(cum[i], true, L), b = a + x.e - x.s, z = o[o.length - 1]; if (z && a - z[1] < .1) z[1] = b; else o.push([a, b]); }); blC = { k, v: o.filter(r => r[1] - r[0] >= 2) }; return blC.v;
};
window.bsLift = t => 1 + 4 * bsLifts().reduce((g, [a, b]) => g + Math.max(0, Math.min(1, (t - a + .05) / .1)) * Math.max(0, Math.min(1, (b - t) / .5)), 0);
const bsSet = (L, n) => setStudio({ bgm_mute: L }, n);
window.bsAdd = async (c, s, e) => {
  if (!bsOn()) return toast('還沒有放背景音樂'); await bsSet([...(ST.set.bgm_mute || []), { id: 'mu' + Date.now(), c, s: Math.round(s * 100) / 100, e: Math.round(e * 100) / 100 }], '這段不放音樂'); tlSig = ''; bsDraw(); toast('這段不放背景音樂。在「聲音」的「避開」可以拿掉');
};
function bsDraw() {
  const B = $('#bsBox'); if (!B || !ST) return; if (!bsOn()) { B.innerHTML = ''; B.style.display = 'none'; return; } B.style.display = ''; const C = bsClips(), M = (ST.set.bgm_mute || []).map(m => ({ m, r: bsMute(m) })).filter(x => x.r.length), J = BS.job, whole = bsRanges().reduce((s, r) => s + r[1] - r[0], 0) > outLen() * .9;
  B.innerHTML = `<h3>避開已經有聲音的地方</h3><p>插入的影片自己有音樂或聲音時，背景音樂先停，播完再回來，才不會兩種音樂疊在一起。</p>
    <label class="chk"><input type="checkbox" id="bsAll" ${ST.set.bgm_skip ? 'checked' : ''}> 自動避開插入和蓋上去的影片</label>${MUTES.length ? `<label class="chk"><input type="checkbox" id="bsUp" ${ST.set.bgm_lift ? 'checked' : ''}> 沒人講話的展示段，音樂放大聲</label>` : ''}
    ${ST.set.bgm_skip && C.length ? `<div class="bsl">${C.map((x, i) => `<div><button data-bs="go" data-t="${x.a}" title="跳到這裡">${fmt(x.a)}</button><span>${esc2(x.n)}</span><select data-bsc="${i}"><option value="" ${x.off ? 'selected' : ''}>先停</option><option value="on" ${x.off ? '' : 'selected'}>照樣播</option></select></div>`).join('')}</div>` : ST.set.bgm_skip ? '<p class="dimt">現在沒有自己有聲音的插入影片。</p>' : ''}
    <h4 class="grp">原片的某一段</h4><p class="phint">在字幕框起一段文字，按「不放音樂」。或讓軟體聽一遍，找出原片本來就有音樂的地方。</p>
    <div class="rw"><button data-bs="find" ${J.running ? 'disabled' : ''}>${J.running ? esc2(J.msg) : '找原片有音樂的地方'}</button></div>${J.err ? `<p class="warn">沒有完成：${esc2(J.err)}</p>` : !J.running && J.n === 0 ? '<p class="dimt">原片沒有聽到音樂。</p>' : ''}
    ${M.length ? `<div class="bsl">${M.map(x => `<div><button data-bs="go" data-t="${x.r[0][0]}" title="跳到這裡">${fmt(x.r[0][0])}</button><span>${x.m.auto ? '原片有音樂' : '指定不放'}，${Math.round(x.r.reduce((s, r) => s + r[1] - r[0], 0))} 秒</span><button data-bs="del" data-id="${x.m.id}" title="這段照樣放背景音樂">拿掉</button></div>`).join('')}</div>` : ''}
    ${whole ? '<p class="warn">整支幾乎都避開了，背景音樂不會播。不需要的請拿掉。</p>' : ''}`;
}
const _mxDraw = mxDraw; mxDraw = function () { _mxDraw(); bsDraw(); };
document.addEventListener('click', async e => {
  const b = e.target.closest && e.target.closest('#bsBox [data-bs]'); if (!b) return; e.stopPropagation(); const w = b.dataset.bs;
  if (w === 'go') { stopIns(); seekD(Math.max(0, +b.dataset.t - 1.5)); v.play().catch(() => { }); }
  else if (w === 'del') { await bsSet(ST.set.bgm_mute.filter(x => x.id !== b.dataset.id), '這段照樣放音樂'); tlSig = ''; bsDraw(); }
  else if (w === 'find') { b.disabled = true; await post2('/api/bgm_find', {}); for (;;) { await bsLoad(); bsDraw(); if (!BS.job.running) break; await new Promise(r => setTimeout(r, 900)); } const r = await jget('/api/studio'); ST.set = r.set; tlSig = ''; bsDraw(); toast(BS.job.err ? '沒有完成' : BS.job.n ? `找到 ${BS.job.n} 段，背景音樂會避開。不對的可以拿掉` : '原片沒有聽到音樂'); }
}, true);
document.addEventListener('change', async e => {
  const x = e.target; if (!x.closest || !x.closest('#bsBox')) return; e.stopPropagation();
  if (x.id === 'bsAll') { const on = x.checked; x.blur(); await setStudio({ bgm_skip: on }, '背景音樂避開插入影片'); }
  else if (x.id === 'bsUp') { const on = x.checked; x.blur(); await setStudio({ bgm_lift: on }, '展示段音樂大小'); }
  else if (x.dataset.bsc) { const c = bsClips()[+x.dataset.bsc], val = x.value || null; x.blur(); if (c.m) { const n = { ...clone(c.m) }; if (val) n.bgm = val; else delete n.bgm; await saveMark(n); } else { await post2('/api/placement', { key: c.p.key, bgm: val }); await loadAssets(); } }
  tlSig = ''; bsDraw();
}, true);
document.head.insertAdjacentHTML('beforeend', `<style>.bsl { display:grid; gap:6px; margin:8px 0; } .bsl > div { display:flex; gap:8px; align-items:center; font-size:13px; } .bsl span { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; } .bsl select { width:96px; } .tb.bg.bsoff { background:repeating-linear-gradient(135deg, #15161a 0 5px, #2a2d35 5px 10px); color:var(--dim); z-index:2; border-color:transparent; } .tb.bg.bsoff .e { display:none; }</style>`);
setTimeout(bsLoad, 2500);
