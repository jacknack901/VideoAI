// 素材欄：影片、圖片、音效、配樂、素材庫都在同一欄，直接拖到時間軸或畫面。在「素材」分頁時住在分頁裡，其他分頁時住在旁邊的欄（#dock）。
// 後半是時間軸：拖動片段換順序（/api/order）、選一整段（Shift＋點）、鏡像、複製貼上，和每個地方的右鍵選單（vaCtx）
window.DRAGB = null; window.RNG = null;
const BN = { src: LS.get('bn', 'mine'), q: '', type: 'all', sel: new Set(), lib: null, html: '', dock: LS.get('dock', innerWidth >= 1500), play: '' }, BSRC = { mine: '這支影片', lib: '素材庫', sfx: '音效', bgm: '配樂' };
const bin = document.createElement('div'), dock = document.createElement('div'); bin.id = 'bin'; dock.id = 'dock';
bin.innerHTML = `<div class="bh"><div class="bs">${Object.entries(BSRC).map(([k, n]) => `<button data-bs="${k}">${n}</button>`).join('')}</div><button class="icon ghost" data-bx title="收起素材欄">✕</button></div>
  <div class="bq"><input type="text" placeholder="搜尋"><div class="bt_"><button data-ty="all">全部</button><button data-ty="image">圖片</button><button data-ty="video">影片</button></div></div><div class="bl" tabindex="-1"></div><button class="bi" data-bimp>匯入檔案，或把檔案拖進來</button>`;
document.querySelectorAll('.vsplit')[0].after(dock);
const bPos = () => {                                       // 該放在分頁裡還是旁邊
  const own = CUR === 'assets' && AVIEW === 'mine', P_ = $('#assetsPane'), f = document.activeElement, keepF = bin.contains(f) ? f : null, top = bin.querySelector('.bl').scrollTop;
  const host = own ? P_ : dock; if (bin.parentNode !== host) { own ? P_.insertBefore(bin, P_.querySelector('.agrid') || P_.querySelector('.sgd2')) : dock.append(bin); bin.querySelector('.bl').scrollTop = top; if (keepF) keepF.focus(); }
  $('#app').classList.toggle('dock', !own && !!BN.dock); bin.classList.toggle('own', own); $('#tBin').classList.toggle('on', !own && !!BN.dock);
};
$('.tlbar').insertAdjacentHTML('afterbegin', `<button class="ghost" id="tBin" title="打開或收起素材欄">${ic('assets')}素材欄</button><i class="tbs"></i>`);
const dockSet = on => { BN.dock = on; LS.set('dock', on); bPos(); binDraw(); setTimeout(() => dispatchEvent(new Event('resize')), 30); };
$('#tBin').onclick = () => { if (CUR === 'assets' && AVIEW === 'mine') { toast('素材已經在左邊了'); return; } dockSet(!BN.dock); };

const bName = a => a.user_title || a.title || a.file, bThumb = a => a.cut ? `/afile?key=${a.key}&cut=1&th=1&v=${a.keep_bg ? 0 : 1}` : a.thumb ? '/athumb/' + encodeURI(a.thumb.replace(/^asset_thumbs\//, '')) : '', bSec = d => d ? d < 60 ? d.toFixed(1) + 's' : fmt(d) : '';
function binItems() {
  const q = BN.q.trim().toLowerCase(), hit = s => !q || s.toLowerCase().includes(q);
  if (BN.src === 'mine') { const pl = new Set(A.placements.map(p => (aByKey[p.key] || {}).dup_of || p.key)), ins_ = new Set(MARKS.filter(m => m.kind === 'insert').map(m => (aByKey[m.key] || {}).dup_of || m.key));
    return A.assets.filter(a => !a.dup_of && !(a.hf && !pl.has(a.key)) && hit(bName(a) + a.file) && (BN.type === 'all' || a.type === BN.type)).sort((x, y) => NEWK.has(y.key) - NEWK.has(x.key)).map(a => ({ k: 'a', id: a.key, n: bName(a), im: bThumb(a), cut: !!a.cut, v: a.type === 'video' && !a.alpha, d: a.dur, on: pl.has(a.key) || ins_.has(a.key), nw: NEWK.has(a.key) })); }
  if (BN.src === 'lib') return (BN.lib || []).filter(x => hit(x.n + x.g) && (BN.type === 'all' || (BN.type === 'video') === x.v)).map(x => ({ k: 'l', id: x.f, n: x.n, im: '/libthumb?f=' + encodeURIComponent(x.f), v: x.v, g: x.g }));
  const rc = recentSfx(), sf = BN.src === 'sfx'; return (SOUNDS || []).filter(s => (s.kind === 'SFX') === sf && hit(s.p)).sort((x, y) => sf ? (rc.indexOf(y.p) >= 0) - (rc.indexOf(x.p) >= 0) || (y.fav || 0) - (x.fav || 0) : 0).slice(0, 300).map(s => ({ k: sf ? 's' : 'm', id: s.p, n: sf ? SFX_NAME(s.p) : baseName(s.p).replace(/^\d+_/, ''), d: s.d, row: true }));
}
const bImp = () => { window.IMPO = { bgm: 'bgm', sfx: 'sfx' }[BN.src] || ''; $('#aImpF').click(); };      // 在音效、配樂那頁選影片：只取聲音
const bKey = x => x.k + ':' + x.id;
function binDraw() {
  bPos(); if (!bin.classList.contains('own') && !BN.dock) return; const L = binItems(), l = bin.querySelector('.bl'); BN.items = L;
  bin.querySelectorAll('[data-bs]').forEach(b => b.classList.toggle('on', b.dataset.bs === BN.src)); bin.querySelectorAll('[data-ty]').forEach(b => b.classList.toggle('on', b.dataset.ty === BN.type)); bin.querySelector('.bt_').style.display = /mine|lib/.test(BN.src) ? '' : 'none';
  const no = BN.q ? '找不到，換個字試試。' : BN.src === 'mine' ? '還沒有素材。把圖片、影片、聲音拖進來就能用。' : BN.src === 'lib' ? BN.lib ? '素材庫是空的。用過的迷因、動畫片段、網路圖片會放在這裡。' : '讀取中…' : SOUNDS ? '還沒有聲音。把聲音檔拖進來就會存著。' : '讀取中…';
  const h = L.length ? L.map(x => { const id = esc2(bKey(x)), on = BN.sel.has(bKey(x)) ? ' sel' : ''; return x.row
    ? `<div class="br${on}${BN.play === x.id ? ' now' : ''}" draggable="true" data-b="${id}" title="${esc2(x.n)}"><i class="pp"></i><span>${esc2(x.n)}</span><small>${bSec(x.d)}</small></div>`
    : `<div class="bt${on}${x.cut ? ' cut' : ''}${x.nw ? ' nw' : ''}" draggable="true" data-b="${id}" title="${esc2(x.n)}"><div class="th">${x.im ? `<img src="${esc2(x.im)}" loading="lazy" decoding="async" draggable="false">` : ''}${x.v ? `<b>${bSec(x.d) || '影片'}</b>` : ''}${x.on ? '<u title="影片裡已經有放"></u>' : ''}<button data-add title="放在播放頭的位置">＋</button></div><span>${esc2(x.n)}</span></div>`; }).join('') : `<p class="bn">${no}</p>`;
  l.classList.toggle('rows', !!(L[0] && L[0].row)); if (h !== BN.html) { BN.html = h; l.innerHTML = h; }
}
async function binLoad(force) {
  if (BN.src === 'lib' && (!BN.lib || force)) { BN.lib = (await jget('/api/lib').catch(() => ({ items: [] }))).items; binDraw(); } if (/sfx|bgm/.test(BN.src) && (!SOUNDS || force)) { SOUNDS = await jget('/api/sounds'); binDraw(); }
}
const _renderAssetsB = renderAssets; renderAssets = function () { if ($('#assetsPane').contains(bin)) dock.append(bin); _renderAssetsB(); const g = $('#assetsPane > .agrid'); if (g) g.classList.add('old'); $('#assetsPane').classList.remove('one'); const hint = $('#assetsPane > .phint'); if (hint && !/\S/.test(hint.textContent)) hint.remove(); binDraw(); };
const _openTabB = openTab; openTab = function (t) { _openTabB(t); bPos(); binDraw(); };
const _loadMarksB = loadMarks; loadMarks = async function () { const r = await _loadMarksB(); if (BN.src === 'mine') binDraw(); return r; };

// ---- 點、試聽、滑過預覽
const bOf = e => { const x = e.target.closest('[data-b]'); return x && BN.items.find(i => bKey(i) === x.dataset.b); };
bin.querySelector('input').oninput = e => { BN.q = e.target.value; binDraw(); };
bin.addEventListener('keydown', e => { if (e.target.tagName === 'INPUT') { e.stopPropagation(); if (e.key === 'Escape') { e.target.value = BN.q = ''; e.target.blur(); binDraw(); } } });
let bAu = null; const bStop = () => { if (bAu) { bAu.pause(); bAu = null; } BN.play = ''; };
const bListen = x => { const was = BN.play; bStop(); if (was !== x.id) { bAu = new Audio('/asset?' + (x.k === 's' ? 'fx=1&' : '') + 'p=' + encodeURIComponent(x.id)); bAu.volume = x.k === 's' ? .8 : .5; bAu.onended = () => { bStop(); binDraw(); }; bAu.play().catch(() => { }); BN.play = x.id; } binDraw(); };
bin.addEventListener('click', async e => {
  let b; const q = s => e.target.closest(s); if (b = q('[data-bs]')) { BN.src = b.dataset.bs; LS.set('bn', BN.src); BN.sel.clear(); bStop(); bin.querySelector('.bl').scrollTop = 0; binDraw(); return binLoad(); }
  if (b = q('[data-ty]')) { BN.type = b.dataset.ty; return binDraw(); } if (q('[data-bx]')) return dockSet(false); if (q('[data-bimp]')) return bImp();
  const x = bOf(e); if (!x) { if (q('.bl') && BN.sel.size) { BN.sel.clear(); binDraw(); } return; } if (q('[data-add]')) return binPut([x], 'cover');
  const k = bKey(x); if (e.ctrlKey || e.metaKey) BN.sel.has(k) ? BN.sel.delete(k) : BN.sel.add(k);
  else if (e.shiftKey && BN.at) { const i = BN.items.findIndex(y => bKey(y) === BN.at), j = BN.items.indexOf(x); if (i >= 0) BN.items.slice(Math.min(i, j), Math.max(i, j) + 1).forEach(y => BN.sel.add(bKey(y))); }
  else { BN.sel = new Set([k]); if (x.row) return bListen(x); } if (!e.shiftKey) BN.at = k; binDraw();
});
bin.addEventListener('dblclick', e => { const x = bOf(e); if (x && !x.row && !e.target.closest('button')) binBig(x); });
let bHv = null; const bHoff = () => { if (bHv) { bHv.el.remove(); bHv = null; } };
bin.addEventListener('pointermove', e => { const t = e.target.closest('.bt .th'), x = t && bOf(e); if (!x || !x.v || e.buttons) return bHoff(); if (!bHv || bHv.t !== t) { bHoff(); const el = document.createElement('video'); el.muted = true; el.preload = 'auto'; el.src = bUrl(x, 1); t.append(el); bHv = { t, el }; } const r = t.getBoundingClientRect(), d = bHv.el.duration; if (d && !bHv.el.seeking) bHv.el.currentTime = Math.max(0, Math.min(.99, (e.clientX - r.left) / r.width)) * d; });
bin.addEventListener('pointerleave', bHoff);
const bUrl = (x, pv) => x.k === 'l' ? '/libfile?f=' + encodeURIComponent(x.id) : `/afile?key=${x.id}${pv ? '&pv=1' : ''}${x.cut ? '&cut=1' : ''}`;
document.body.insertAdjacentHTML('beforeend', '<div id="bBig"><div></div></div>');
function binBig(x) {
  v.pause(); const B = $('#bBig'); B.style.display = 'flex'; B.firstChild.innerHTML = `${x.v ? `<video src="${esc2(bUrl(x, 1))}" controls autoplay loop playsinline></video>` : `<img src="${esc2(bUrl(x))}">`}<div class="rw"><b>${esc2(x.n)}</b>${x.v ? '<button data-g="part">選片段</button>' : ''}<button data-g="cover">蓋在畫面上</button><button class="primary" data-g="insert">插進影片</button></div>`;
  B.onclick = e => { const g = e.target.closest('[data-g]'); if (e.target !== B && !g) return; bigX(); if (g) g.dataset.g === 'part' ? binPart(x) : binPut([x], g.dataset.g); };
}
const bigX = () => { const B = $('#bBig'); B.style.display = 'none'; B.firstChild.innerHTML = ''; };
addEventListener('keydown', e => { if ($('#bBig').style.display !== 'flex') return; e.stopImmediatePropagation(); if (e.key === 'Escape') bigX(); }, true);
const binPart = async x => { await openIns(); openPick(x.k === 'l' && x.g === '迷因' ? { type: 'lib', f: x.id.replace(/^迷因\//, '') } : { type: 'asset', key: (await binKeys([x]))[0] }, x.n); };

// ---- 拖出去
bin.addEventListener('dragstart', e => {
  const x = bOf(e); if (!x) return; bHoff(); const k = bKey(x); if (!BN.sel.has(k)) { BN.sel = new Set([k]); } const L = x.row ? [x] : BN.items.filter(y => BN.sel.has(bKey(y))); if (L[0] !== x) { L.splice(L.indexOf(x), 1); L.unshift(x); }
  window.DRAGB = { items: L, one: { type: x.v ? 'video' : 'image', dur: x.d || (x.v ? 4 : 0) } }; e.dataTransfer.setData({ a: 'text/va-asset', l: 'text/va-lib', s: 'text/va-sfx', m: 'text/va-bgm' }[x.k], x.id); e.dataTransfer.effectAllowed = 'copy'; if (x.k === 'a') DRAGK = x.id;
  const g = document.createElement('div'); g.id = 'bGh'; g.innerHTML = (x.im ? `<img src="${esc2(x.im)}">` : '') + `<span>${L.length > 1 ? L.length + ' 個素材' : esc2(x.n.slice(0, 16))}</span>`; document.body.append(g); e.dataTransfer.setDragImage(g, 20, 20); setTimeout(() => g.remove(), 0);
});
document.addEventListener('dragend', () => { window.DRAGB = null; });
async function binKeys(L) {                                // 素材庫的先放一份到這支影片
  const out = []; let nw = false; for (const x of L) { if (x.k !== 'l') { out.push(x.id); continue; } const r = await post2('/api/asset_lib', { f: x.id }); if (r.error) { toast(r.error); continue; } out.push(r.key); if (!aByKey[r.key]) nw = true; }
  if (nw) await loadAssets(); return out.filter(k => aByKey[k]);
}
async function binDrop(L, d) {
  const x = L[0]; if (x.k === 's') { v.currentTime = editToRaw(d2e(d.t).et); return addSfx(x.id); } if (x.k === 'm') return binBgm(x.id, d2e(d.t).et);
  if (L.some(y => y.k === 'l')) toast('放進來…'); const ks = await binKeys(L); if (ks.length) await dropPut(ks, d);
}
async function binBgm(p, et) {                             // 有分章節就換掉那一段，沒有就當整支的
  if (!ST) await loadStudio(); const all = bgSegs(), s = all.filter(y => y.et <= et + .01).pop();
  if (s && ST.set.bgm_segs.length) { const S = clone(ST.set.bgm_segs), t = S.find(y => y.id === s.s.id); t.p = p; await setStudio({ bgm_segs: S }, '換這一段的配樂'); toast(`這一段換成「${mxNm(p)}」，正在混音`); } else { await setStudio({ bgm: p }, '換背景音樂'); toast('配樂換好了'); } tlSig = '';
}
async function binPut(L, how) {                            // 放在播放頭
  const x = L[0]; if (x.k === 's') return addSfx(x.id); if (x.k === 'm') return binBgm(x.id, rawToEdit(v.currentTime)); const t = nowD(); if (INS.now) stopIns();
  const ks = await binKeys(L); if (ks.length) await dropPut(ks, how === 'insert' ? { how, tg: insTarget(t, insList(), true), t } : { how: 'cover', t });
}
window.binGot = r => { const s = r.filter(x => x.sound); if (!r.length) return; BN.src = s.length === r.length ? s.every(x => x.bgm) ? 'bgm' : 'sfx' : 'mine'; BN.lib = null; if (!BN.dock && !(CUR === 'assets' && AVIEW === 'mine')) goSub('assets:mine'); bin.querySelector('.bl').scrollTop = 0; binDraw(); };
window.binFind = k => { const a = aByKey[k]; BN.src = 'mine'; BN.q = bin.querySelector('input').value = ''; BN.type = 'all'; BN.sel = new Set(['a:' + ((a && a.dup_of) || k)]); if (!BN.dock) goSub('assets:mine'); binDraw(); const e = bin.querySelector('.bt.sel'); if (e) e.scrollIntoView({ block: 'center' }); };
// 改名、說明、去背：用原本那張完整的卡片，一次只看一張
function binEdit(k) { goSub('assets:mine'); setTimeout(() => { const P_ = $('#assetsPane'), c = P_.querySelector(`.acard[data-key="${k}"]`); if (!c) return; P_.classList.add('one'); P_.querySelectorAll('.acard.pick1').forEach(x => x.classList.remove('pick1')); c.classList.add('pick1'); const d = c.querySelector('details'); if (d) d.open = true; if (!$('#bBack')) P_.querySelector('.agrid').insertAdjacentHTML('beforebegin', '<button id="bBack" class="ghost">‹ 回到素材</button>'); $('#bBack').onclick = () => { P_.classList.remove('one'); $('#bBack').remove(); renderAssets(); }; }, 350); }

// ===================================================================
//  時間軸：拖動片段換順序、選一整段
// ===================================================================
$('#tlc').insertAdjacentHTML('beforeend', '<div id="tlmv"></div>');
const clipIx = k => tlClips().findIndex(x => x.c === k.c && Math.abs(x.s - k.s) < .002);
window.rngHas = k => { if (!RNG) return false; const i = tlClips().findIndex(x => x.c === k.c && k.s >= x.s - .002 && k.s < x.e); return i >= RNG.a && i <= RNG.b; };
window.rngTo = k => { const i = clipIx(k), s = selClip(), j = RNG ? RNG.o : s ? clipIx(s) : -1; if (j < 0 || i < 0) return false; window.RNG = { o: j, a: Math.min(i, j), b: Math.max(i, j) }; tlSig = ''; const L = tlClips(); $('#tlHint').textContent = `選了 ${RNG.b - RNG.a + 1} 段，${(L[RNG.b].ee - L[RNG.a].es).toFixed(1)} 秒`; return true; };
window.rngDel = async () => { const L = tlClips().slice(RNG.a, RNG.b + 1), et = L[0].es; window.RNG = null; push(); L.forEach(k => { cuts = addR(cuts, k.c, k.s, k.e); extra = subR(extra, k.c, k.s, k.e); }); SEL = null; renderInsp(); await afterCut(et); toast(`剪掉 ${L.length} 段，Ctrl+Z 復原`); };
window.mvStart = e => { const i = clipIx(tdr.clip); if (i < 0 || tlClips().length < 2) { tdr.clip = null; return; } const g = RNG && i >= RNG.a && i <= RNG.b ? [RNG.a, RNG.b] : [i, i]; tdr = { mvc: true, x: e.clientX, a: g[0], b: g[1] }; tls.style.cursor = 'grabbing'; mvMove(e); };
window.mvMove = e => {
  const L = tlClips(), D = tdr, dt = evT(e); let best = null; [...L.map((k, i) => [i, e2d(k.es, true)]), [L.length, e2d(editLen, false)]].forEach(([j, t]) => { const q = Math.abs(t - dt); if (!best || q < best.q) best = { q, j, t }; });
  D.j = best.j; D.no = best.j >= D.a && best.j <= D.b + 1; const g = $('#tlmv'), w = Math.min(260, Math.max(24, (L[D.b].ee - L[D.a].es) * PPS)); g.style.cssText = `display:block;left:${dt * PPS - w / 2}px;width:${w}px;top:${$('#tlv').offsetTop + 2}px`; g.textContent = D.b > D.a ? `${D.b - D.a + 1} 段` : `${(L[D.b].ee - L[D.a].es).toFixed(1)} 秒`;
  $('#tlsnap').style.display = D.no ? 'none' : 'block'; $('#tlsnap').style.left = best.t * PPS + 'px'; const ln = !D.no && (SUBS.lines || []).filter(l => l.w0 && rawToEdit(offsets[l.c] + l.s) < (D.j < L.length ? L[D.j].es : editLen) - .1).pop(); $('#tlHint').textContent = D.no ? '放回原位' : D.j ? `移到${ln ? `「${ln.text.slice(0, 12)}」後面` : ` ${fmt(best.t)}`}` : '移到最前面';
  const r = tls.getBoundingClientRect(); if (e.clientX > r.right - 40) tls.scrollLeft += 14; else if (e.clientX < r.left + 40) tls.scrollLeft -= 14;
};
window.mvDrop = async D => { $('#tlmv').style.display = 'none'; tls.style.cursor = ''; if (D.no || D.j === undefined) return; await clipMove(D.a, D.b, D.j); };
let mvBusy = false;
async function clipMove(a, b, j) {                         // 第 a～b 段移到第 j 段前面
  if (mvBusy) return; mvBusy = true; const L = tlClips().map(k => [k.c, r3(k.s), r3(k.e)]), M_ = L.splice(a, b - a + 1), at = j > b ? j - M_.length : j; L.splice(at, 0, ...M_);
  try {
    v.pause(); await save(false, true); const was = snap(), r = await post2('/api/order', { seq: L }); if (r.error) return toast(r.error); EDLREV = r.rev;
    const put = async o => { const x = await post2('/api/order', { back: o }); if (x.error) throw new Error(x.error); EDLREV = x.rev; }, load = async (s, o) => { await put(o); restore(s); await refreshSpans(); paint(); await save(false, true); tlSig = ''; };
    window.RNG = null; ins = {}; extra = []; build(); await refreshSpans(); paint(); const now = snap(); await save(false, true); pushAction('調換片段順序', () => load(was, r.old), () => load(now, r.now));
    const k = M_[0], i = tlClips().findIndex(x => x.c === k[0] && x.s <= k[1] + .01 && x.e > k[1] + .01); if (i >= 0) { const q = tlClips()[i]; SEL = { kind: 'clip', c: q.c, t: k[1] + .02 }; renderInsp(); seekD(e2d(q.es, true) + .01); } tlSig = ''; toast('順序換好了，字幕、字卡、音效會跟著走。Ctrl+Z 復原');
  } finally { mvBusy = false; }
}
async function flipSet(L, on, all) {                       // 左右鏡像
  if (!ST) await loadStudio(); let f = clone(ST.set.flip || []); if (all) f = on ? offsets.map((_, c) => [c, 0, r3(clipDur(c))]) : []; else L.forEach(k => { f = on ? addR(f, k.c, k.s, k.e) : subR(f, k.c, k.s, k.e); });
  await setStudio({ flip: f }, on ? '左右鏡像' : '取消鏡像'); tlSig = '';
}

// ---- 複製、貼上（字卡、音效、素材、插入的片段）
let CLIPB = null; const cpNow = () => { const it = selItem(); if (!it) return false; CLIPB = { pl: it.kind === 'pl', o: clone(it.o) }; navigator.clipboard && navigator.clipboard.writeText('VideoAI 剪貼').catch(() => { }); toast('複製好了，把播放頭移到要放的地方按 Ctrl+V'); return true; };
async function cpPut() {
  if (!CLIPB) return; const o = clone(CLIPB.o), raw = v.currentTime, [c, ct] = clipTime(raw), t = Math.round(ct * 100) / 100;
  if (CLIPB.pl) { const a = aByKey[o.key]; if (!a) return toast('這個素材已經不在了'); const { key, c: _c, t: _t, pid: _p, source: _s, ...rest } = o, n = await coverAdd(a, rawToEdit(raw), rest); selectItem({ kind: 'pl', id: n.key }); ovlKey = null; }
  else if (o.kind === 'insert') { const a = aByKey[o.key]; if (!a) return toast('這個素材已經不在了'); const n = await insAdd(a, insTarget(nowD(), insList(), true)); selectItem({ kind: 'mk', id: n.id }); await saveSel({ ss: o.ss, dur: o.dur, vol: o.vol }); }
  else { delete o.id; delete o.hide_sub; const n = await saveMark({ ...o, c, t }); selectItem({ kind: 'mk', id: n.id }); }
  tlSig = ''; toast('貼上了');
}
const busyDlg = () => ['#insDlg', '#pkDlg', '#ann', '#clWait', '#expDlg'].some(s => $(s) && $(s).style.display === 'flex') || typeof QZ !== 'undefined' && QZ || typeof RE !== 'undefined' && RE, inTxt = t => /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && !/range|checkbox/.test(t.type) || t.isContentEditable;
addEventListener('keydown', e => {
  if (!(e.ctrlKey || e.metaKey) || e.altKey || inTxt(e.target) || busyDlg()) return; const k = e.key.toLowerCase(), it = SEL && selItem(); if (String(getSelection()) && k !== 'd') return;
  if (k === 'c' && it) { e.preventDefault(); cpNow(); } else if (k === 'x' && it) { e.preventDefault(); if (cpNow()) delSel(); } else if (k === 'd' && it) { e.preventDefault(); if (cpNow()) cpPut(); }
});
document.addEventListener('paste', async e => {            // 剪貼簿裡的圖片直接變素材；複製過的東西貼在播放頭
  if (e.defaultPrevented || inTxt(e.target) || busyDlg() || SG_ARM !== null && TAB === 'assets') return; const f = [...e.clipboardData.files];
  if (f.length) { e.preventDefault(); const r = await importAll(f.map((x, i) => /^image\.\w+$/.test(x.name) ? new File([x], `貼上的圖片_${Date.now() % 1e6 + i}.png`, { type: x.type }) : x)); return binGot(r); } if (CLIPB) { e.preventDefault(); cpPut(); }
});

// ===================================================================
//  右鍵選單
// ===================================================================
const askHere = () => { sideTab('cl'); const i = $('#askIn'); i.focus(); if (!i.value) i.value = '這裡'; i.setSelectionRange(i.value.length, i.value.length); };
const mBase = () => [{ t: '復原', k: 'Ctrl+Z', off: !undo.length, f: () => $('#bUndo').click() }, { t: '重做', k: 'Ctrl+Y', off: !redo.length, f: () => $('#bRedo').click() }, '-', { t: BN.dock ? '收起素材欄' : '打開素材欄', f: () => dockSet(!BN.dock) }, { t: '匯入檔案', f: () => $('#aImpF').click() }, { t: '快捷鍵', k: '?', f: () => $('#bKeys').click() }, { t: '輸出影片', f: () => $('#bExport').click() }];
const mPaste = () => CLIPB && { t: '貼上', k: 'Ctrl+V', f: cpPut };
function mItem(kind, id) {                                 // 時間軸或畫面上的一個東西
  if (kind === 'bg') return [{ t: '配樂設定', f: () => openTab('music') }, { t: '從電腦選音樂', f: () => $('#aImpF').click() }]; if (kind === 'vo') return [{ t: '配音設定', f: () => voOpen(id) }];
  if (kind === 'sub') { const l = lineOf(id); if (!l) return; return [{ h: l.text }, { t: '改這句字幕', f: () => { setCapMode('text'); setTimeout(() => { const x = lineEl(id); if (x) { x.scrollIntoView({ block: 'center' }); x.querySelector('input').focus(); } }, 60); } }, { t: '從這句開始播', f: () => { seekRaw(offsets[l.c] + l.s); v.play(); } }, { t: l.hide ? '顯示字幕' : '隱藏字幕', f: () => setHide(l, !l.hide) }, '-', { t: '剪掉這句（連影片）', red: true, f: () => dropWords(lineWords(l)) }]; }
  selectItem({ kind: kind === 'pl' ? 'pl' : 'mk', id }); HOT = 'tl'; const it = selItem(); if (!it) return; const o = it.o, a = aByKey[o.key], ins_ = o.kind === 'insert', n = kind === 'pl' || ins_ ? a && bName(a) : o.text || (o.p && SFX_NAME(o.p)) || o.label;
  return [{ h: n || '' }, { t: '從這裡播', f: () => { seekD(ins_ ? (insList().find(x => x.m.id === id) || { a: 0 }).a : e2d(rawToEdit(it.start), false)); setTimeout(playPause, 80); } }, { t: it.kind === 'tx' ? '改文字和樣式' : '設定', f: () => { sideTab('set', true); const i = $('#inTx'); if (i) { i.focus(); i.select(); } } },
    it.kind === 'sx' && { t: '試聽', f: () => playSfx(o.p, o.vol ?? .8) }, it.kind === 'sx' && { t: '換音效', f: () => openSfx(o) }, it.kind === 'pl' && { t: o.mode === 'full' ? '改成子母畫面' : '改成全螢幕', f: () => saveSel({ mode: o.mode === 'full' ? 'pip' : 'full' }) }, a && a.type === 'video' && { t: (o.vol ?? (ins_ ? 1 : 0)) > 0 ? '靜音' : '打開原音', f: () => saveSel({ vol: (o.vol ?? (ins_ ? 1 : 0)) > 0 ? 0 : 1 }) },
    '-', ins_ ? { t: '往前移', k: 'Alt+←', f: () => insStep(o, -1) } : { t: '移到播放頭', f: () => moveSelTo(v.currentTime) }, ins_ && { t: '往後移', k: 'Alt+→', f: () => insStep(o, 1) }, '-', { t: '複製', k: 'Ctrl+C', f: cpNow }, { t: '剪下', k: 'Ctrl+X', f: () => { if (cpNow()) delSel(); } }, mPaste(), a && { t: '在素材欄找到它', f: () => binFind(o.key) }, a && { t: '去背、改名', f: () => binEdit(a.dup_of || a.key) }, '-', { t: '刪除', k: 'Del', red: true, f: delSel }];
}
function mClip(dt) {
  const q = d2e(dt); if (q.ins) return mItem('mk', q.ins.m.id); v.pause(); if (INS.now) stopIns(); const k = clipAt(q.et); if (!k) return; if (!(RNG && rngHas(k))) { window.RNG = null; SEL = { kind: 'clip', c: k.c, t: (k.s + k.e) / 2 }; renderInsp(); } seekD(dt); HOT = 'tl'; tlSig = '';
  const L = tlClips(), i = clipIx(k), a = RNG ? RNG.a : i, b = RNG ? RNG.b : i, S = L.slice(a, b + 1), n = S.length, fl = S.every(flipOn);
  return [{ h: n > 1 ? `選了 ${n} 段` : `這一段 ${(k.ee - k.es).toFixed(1)} 秒` }, { t: '在這裡切開', k: 'B', f: blade }, n === 1 && { t: '剪掉這段的前面', k: 'Q', f: () => trimTo('l') }, n === 1 && { t: '剪掉這段的後面', k: 'W', f: () => trimTo('r') }, '-',
    { t: '往前移一段', off: !a, f: () => clipMove(a, b, a - 1) }, { t: '往後移一段', off: b >= L.length - 1, f: () => clipMove(a, b, b + 2) }, { t: '移到最前面', off: !a, f: () => clipMove(a, b, 0) }, '-', { t: fl ? '取消鏡像' : '左右鏡像', f: () => flipSet(S, !fl) }, { t: '整支都鏡像', f: () => flipSet(null, true, true) }, ST && (ST.set.flip || []).length > 0 && { t: '整支取消鏡像', f: () => flipSet(null, false, true) }, '-',
    { t: '在這裡插入素材', k: 'I', f: openIns }, { t: '在這裡加字卡', k: 'T', f: () => addCard('white') }, { t: '在這裡加音效', k: 'S', f: () => openSfx() }, mPaste(), { t: '叫 Claude 改這裡', f: askHere }, '-', { t: '補回剪掉的', k: 'R', f: () => $('#qR').click() }, { t: n > 1 ? `刪除這 ${n} 段` : '刪除這段', k: 'Del', red: true, f: delSel }];
}
window.vaCtx = e => {
  const T = e.target, q = s => T.closest(s); let b;
  if (q('#bin')) { const x = bOf(e); if (!x) return [{ t: '匯入檔案', f: bImp }, BN.src === 'mine' && { t: '打開素材資料夾', f: () => post2('/api/assets_folder') }, { t: '重新整理', f: () => { binLoad(true); loadAssets(); } }];
    if (!BN.sel.has(bKey(x))) { BN.sel = new Set([bKey(x)]); binDraw(); } const L = x.row ? [x] : BN.items.filter(y => BN.sel.has(bKey(y))), pl = A.placements.find(p => p.key === x.id);
    if (x.row) return [{ h: x.n }, { t: BN.play === x.id ? '停止' : '試聽', f: () => bListen(x) }, { t: x.k === 's' ? '放在播放頭' : '當成配樂', f: () => binPut([x]) }];
    return [{ h: L.length > 1 ? `選了 ${L.length} 個` : x.n }, { t: '插進影片（播放頭）', f: () => binPut(L, 'insert') }, { t: '蓋在畫面上（播放頭）', f: () => binPut(L, 'cover') }, L.length === 1 && x.v && { t: '選片段再放', f: () => binPart(x) }, x.k === 'a' && L.length === 1 && x.v && { t: '只用聲音當配樂', f: () => takeAud(x.id, 'bgm') }, x.k === 'a' && L.length === 1 && x.v && { t: '只取聲音存成音效', f: () => takeAud(x.id, 'sfx') }, '-', L.length === 1 && { t: '放大看', f: () => binBig(x) }, x.k === 'a' && L.length === 1 && { t: '改名、說明、去背', f: () => binEdit(x.id) }, x.k === 'a' && x.on && L.length === 1 && pl && { t: '跳到影片裡的位置', f: () => { selectItem({ kind: 'pl', id: x.id }); seekRaw(plStart(pl) + .02); } }, x.k === 'a' && { t: '打開素材資料夾', f: () => post2('/api/assets_folder') }]; }
  if (q('#tlw')) { if (b = q('.tb')) return mItem(b.dataset.k, b.dataset.id); if (q('#tls') && spans.length && T.id === 'tlv') return mClip(evT(e)); if (q('#tls') && spans.length) { seekD(evT(e)); return [mPaste(), { t: '在這裡加字卡', k: 'T', f: () => addCard('white') }, { t: '在這裡加音效', k: 'S', f: () => openSfx() }, { t: '在這裡插入素材', k: 'I', f: openIns }, { t: '匯入檔案', f: () => $('#aImpF').click() }, '-', { t: '看整支', f: () => $('#zFit').click() }]; } return mBase(); }
  if (b = q('.stage .ed')) return mItem(b.dataset.ek === 'pl' ? 'pl' : 'mk', b.dataset.id);
  if (q('.stage')) return [{ t: v.paused ? '播放' : '暫停', k: '空白鍵', f: playPause }, '-', { t: '在這裡加字卡', k: 'T', f: () => addCard('white') }, { t: '在這裡加音效', k: 'S', f: () => openSfx() }, { t: '在這裡插入素材', k: 'I', f: openIns }, mPaste(), { t: '叫 Claude 改這裡', f: askHere }];
  if (b = q('.cl')) { const l = b.dataset.w, r = l && mItem('sub', l); if (r) return r; }
  return mBase();
};
bPos(); binDraw(); binLoad();
