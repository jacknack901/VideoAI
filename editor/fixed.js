// 素材 → 固定圖示：一直放在角落的 Logo、帳號、店名（後端 fixed.py）
let FI = null, fiSel = '', fiT = {}, fiDrag = null, fiPick = false, fiBusy = ''; const FI_POS = [['top_left', '左上'], ['top_right', '右上'], ['bottom_left', '左下'], ['bottom_right', '右下']];
const FI_E = .01, fiFit = x => ({ w: +(Math.min(.15, .05 / x.ar) * (v.videoHeight > v.videoWidth ? 1.8 : 1)).toFixed(4), mx: FI_E, my: FI_E });      // 建議大小和離邊，和 fixed.size 一樣
// 短影音安全範圍（和 safe.py 一樣）：上下左右會被平台的按鈕、說明文字蓋住。S 是字幕上緣
const SAFE = { L: 120 / 1080, R: 1 - 192 / 1080, T: 288 / 1920, B: 1 - 672 / 1920, S: .575 }, isV = () => v.videoHeight > v.videoWidth;
function safeBox(b, ar) { const w = Math.min(b.w, SAFE.R - SAFE.L, (SAFE.S - SAFE.T) / (ar * 9 / 16)), h = w * ar * 9 / 16; return { x: Math.min(Math.max(b.x, SAFE.L), SAFE.R - w), y: Math.min(Math.max(b.y, SAFE.T), SAFE.S - h), w }; }
const safeOut = b => isV() && b.x != null && b.w < .95 && (b.x < SAFE.L - .01 || b.x + b.w > SAFE.R + .01 || b.y < SAFE.T - .01 || b.y > SAFE.B);
const safeEdge = x => { if (!isV()) return [x.mx, x.my]; const [a, h] = x.pos.split('_'); return [Math.max(x.mx, h === 'left' ? SAFE.L : 1 - SAFE.R), Math.max(x.my, (a === 'top' ? SAFE.T : 1 - SAFE.B) * 16 / 9)]; };
const fiOn = () => CUR === 'assets' && AVIEW === 'fix', fiUrl = x => `/fixedfile?id=${x.id}&v=${x.v}_${encodeURIComponent(x.f)}`, fiShown = x => FI && x.show.includes(FI.kind) && !x.off;
$('#ovlI').insertAdjacentHTML('afterend', '<div id="fixL"></div>');
// 上面兩個角落的圖示占的範圍；素材蓋到就往下移（和 fixed.tops、fixed.clear 一樣）
const fiTops = () => { const k = (v.videoWidth || 16) / (v.videoHeight || 9); return (FI ? FI.items : []).filter(x => fiShown(x) && x.pos.startsWith('top')).map(x => { const L = x.pos.endsWith('left'), [mx, my] = safeEdge(x); return [L ? mx : 1 - mx - x.w, L ? mx + x.w : 1 - mx, (my + x.w * x.ar) * k]; }); };
function fiClear(b) { if (b.x == null || b.w > .6) return null; const low = Math.max(0, ...fiTops().filter(t => b.y < t[2] - .005 && Math.min(b.x + b.w, t[1]) - Math.max(b.x, t[0]) > .25 * (t[1] - t[0])).map(t => t[2])); return low ? +(low + .015).toFixed(4) : null; }
async function fiDodge() {
  const L = A.placements.map(p => { const q = clone(p); if (safeOut(q)) Object.assign(q, safeBox(q, (e => e && e.naturalWidth ? e.naturalHeight / e.naturalWidth : .8)(document.querySelector(`#ovl [data-id="${p.key}"] img`)))); const y = fiClear(q); if (y !== null) q.y = y; return [clone(p), q]; }).filter(x => x[0].x !== x[1].x || x[0].y !== x[1].y || x[0].w !== x[1].w); if (!L.length) return toast('都在正常的位置了');
  const go = async i => { for (const x of L) await post2('/api/placement_set', { key: x[0].key, pl: x[i] }); await loadAssets(); ovlKey = null; tlSig = ''; renderInsp(); }; await go(1); pushAction('移到正常位置', () => go(0), () => go(1)); toast(`移開了 ${L.length} 張，按 Ctrl+Z 可以復原`); fiDraw();
}
document.addEventListener('click', async e => { const b = e.target.closest('[data-dodge]'); if (!b) return; e.preventDefault(); await fiDodge(); const r = b.closest('.chkl > div'); if (r) r.remove(); });
async function fiLoad() { const r = await jget('/api/fixed').catch(() => null); FI = r || { old: true, items: [] }; fiStage(); fiDraw(); }
// 位置：哪個角落＋離邊多遠，都是畫面寬度的比例（和 fixed.overlay 一樣）
function fiCss(x) { const [a, b] = x.pos.split('_'), k = (v.videoWidth || 16) / (v.videoHeight || 9), [mx, my] = safeEdge(x); return `${b}:${mx * 100}%;${a}:${my * k * 100}%;width:${x.w * 100}%;opacity:${x.op}`; }
function fiStage() { if (fiDrag) return; $('#fixL').innerHTML = (FI ? FI.items : []).filter(fiShown).map(x => `<div class="fi ${x.pos} ${x.id === fiSel ? 'on' : ''}" data-fi="${x.id}" style="${fiCss(x)}"><img src="${fiUrl(x)}" draggable="false"><i></i></div>`).join(''); }
v.addEventListener('loadedmetadata', fiStage);
// 直式影片暫停時，把會被平台蓋住的地方變暗（輸出不會有）
$('#fixL').insertAdjacentHTML('afterend', `<div id="safeG" hidden><i style="left:0;right:0;top:0;height:${SAFE.T * 100}%"></i><i style="left:0;right:0;bottom:0;height:${(1 - SAFE.B) * 100}%"></i><i style="left:0;width:${SAFE.L * 100}%;top:${SAFE.T * 100}%;height:${(SAFE.B - SAFE.T) * 100}%"></i><i style="right:0;width:${(1 - SAFE.R) * 100}%;top:${SAFE.T * 100}%;height:${(SAFE.B - SAFE.T) * 100}%"></i></div>`);
let safeOn = true; try { safeOn = localStorage.safeOn !== '0'; } catch (e) { }
$('#subOn').closest('label').insertAdjacentHTML('afterend', `<span id="safeT" hidden>安全區</span><label class="chk" id="safeL" hidden><input type="checkbox" id="safeC" ${safeOn ? 'checked' : ''}> 暫停時顯示</label>`); $('#safeC').onchange = e => { safeOn = e.target.checked; try { localStorage.safeOn = safeOn ? '1' : '0'; } catch (x) { } };
setInterval(() => { const g = $('#safeG'), h = !(isV() && v.paused && safeOn && !insAt()); if (g.hidden !== h) g.hidden = h; $('#safeL').hidden = $('#safeT').hidden = !isV(); const L = $('#fixL'), hide = !!insAt(); if (L.hidden !== hide) L.hidden = hide; L.classList.toggle('ed2', fiOn() && v.paused); }, 150);
const _renderAssetsF = renderAssets; renderAssets = function () { _renderAssetsF(); const P_ = $('#assetsPane'); P_.classList.toggle('fix', AVIEW === 'fix'); if (!$('#fixPane')) P_.insertAdjacentHTML('beforeend', '<div id="fixPane"></div><input type="file" id="fiF" accept="image/*" multiple hidden>'); if (AVIEW === 'fix') fiDraw(); };
const _loadBrandF = loadBrand; loadBrand = async function () { await _loadBrandF(); fiLoad(); };
function fiDraw() {
  const B = $('#fixPane'); if (!B || !fiOn()) return; if (!FI) { B.innerHTML = '<p class="phint">讀取中…</p>'; return; } if (FI.old) { B.innerHTML = '<p class="phint">這個功能需要新版剪輯器，請按上方的「立即更新剪輯器」。</p>'; return; }
  const im = A.assets.filter(a => a.type === 'image' && !a.dup_of && !a.hf), g = (s, h) => { const L = FI.items.filter(x => x.scope === s); return L.length ? `<h4 class="grp">${h}</h4>${L.map(fiRow).join('')}` : ''; };
  keepIn(B, () => { B.innerHTML = `<div class="pogo"><button class="primary" data-f="up" ${fiBusy ? 'disabled' : ''}>加入圖片</button><button data-f="pick" class="${fiPick ? 'on' : ''}">從我的素材選</button><button data-f="swap" ${FI.items.some(fiShown) ? '' : 'disabled'}>左右對調</button></div>
    ${fiBusy ? `<p class="phint"><i class="spn"></i> ${fiBusy}</p>` : ''}${fiPick ? im.length ? `<div class="skg fipk">${im.map(a => `<button data-fk="${a.key}"><i><img src="/afile?key=${a.key}${a.cut ? '&cut=1' : ''}" loading="lazy"></i><small>${esc2(a.user_title || a.title || '')}</small></button>`).join('')}</div>` : '<p class="phint">「我的素材」還沒有圖片。</p>' : ''}
    ${(n => n ? `<div class="fihit"><span>${n} 張圖和角落的圖示疊在一起</span><button data-dodge>往下移開</button></div>` : '')(A.placements.filter(p => fiClear(p) !== null).length)}
    ${g('brand', `品牌「${esc2(FI.brand)}」每支影片都放`)}${g('proj', '只放這支影片')}
    <p class="phint" style="margin-top:14px">${FI.items.length ? '圖示會從頭放到尾，插入的片段、片頭和結尾卡不會放。可以直接在畫面上拖，拉小方塊改大小。' : `加入 Logo 或帳號圖，它會從頭到尾固定在角落。${FI.brand ? '' : '選了品牌，就能設定成每支影片都放。'}`}</p>`; });
}
const fiRow = x => { const o = x.id === fiSel, no = !x.show.includes(FI.kind); return `<div class="fir ${o ? 'on' : ''} ${fiShown(x) ? '' : 'dim'}" data-fid="${x.id}"><div class="fih" data-f="sel"><span><img src="${fiUrl(x)}"></span><b>${esc2(x.name)}</b><small>${no ? (FI.kind === 'long' ? '長片不放' : '短片不放') : x.off ? '這支不放' : FI_POS.find(p => p[0] === x.pos)[1]}</small></div>
  ${o ? `<div class="fib"><div class="fic">${FI_POS.map(([k, n]) => `<button data-fp="${k}" class="${k === x.pos ? 'on' : ''}">${n}</button>`).join('')}</div>
  <label>大小<input type="range" data-fr="w" min="3" max="60" step=".5" value="${x.w * 100}"><u>${Math.round(x.w * 100)}%</u></label><label>離左右邊<input type="range" data-fr="mx" min="0" max="20" step=".5" value="${x.mx * 100}"><u>${+(x.mx * 100).toFixed(1)}%</u></label><label>離上下邊<input type="range" data-fr="my" min="0" max="20" step=".5" value="${x.my * 100}"><u>${+(x.my * 100).toFixed(1)}%</u></label><label>不透明度<input type="range" data-fr="op" min="10" max="100" step="5" value="${x.op * 100}"><u>${Math.round(x.op * 100)}%</u></label>
  <div class="fil"><span>放在</span><div class="opts"><button data-fs="long" class="${x.show.includes('long') ? 'on' : ''}">長片</button><button data-fs="short" class="${x.show.includes('short') ? 'on' : ''}">短片</button></div></div>
  <div class="fil"><span>範圍</span><div class="opts"><button data-fg="brand" class="${x.scope === 'brand' ? 'on' : ''}" ${FI.brand ? '' : 'disabled title="先選品牌"'}>每支影片</button><button data-fg="proj" class="${x.scope === 'proj' ? 'on' : ''}">只有這支</button></div></div>
  <div class="fie">${x.scope === 'brand' && !no ? `<label class="chk"><input type="checkbox" data-fx="off" ${x.off ? 'checked' : ''}> 這支影片不放</label>` : ''}${x.can_cut ? `<label class="chk"><input type="checkbox" data-fx="cut" ${x.cut ? 'checked' : ''}> 去背</label>` : ''}<button data-f="fit" title="回到建議的大小，貼齊角落">建議位置</button><button data-f="del">移除</button></div></div>` : ''}</div>`; };
function fiTake(r) { if (!r || aiErr(r)) return false; FI = r; fiStage(); fiDraw(); return true; }
const fiDo = b => post2('/api/fixed', b).then(fiTake).catch(() => toast('沒有存到，請再試一次'));
function fiSet(x, p, wait) { Object.assign(x, p); x._p = { ...x._p, ...p }; clearTimeout(fiT[x.id]); const go = async () => { const q = x._p; delete x._p; const r = await post2('/api/fixed', { op: 'set', id: x.id, v: q }).catch(() => ({ error: '沒有存到，請再試一次' })); aiErr(r); }; if (wait) fiT[x.id] = setTimeout(go, 350); else go(); }
async function fiAdd(url, body) { const n = FI.items.length; fiBusy = '處理圖片，去背中…'; fiDraw(); let r; try { r = await fetch(url, { method: 'POST', body }).then(q => q.json()); } catch (e) { r = { error: '沒有加成功，請再試一次' }; } fiBusy = ''; if (r.added) { fiSel = r.added; fiPick = false; } if (fiTake(r)) toast(`放好了，在${FI_POS.find(p => p[0] === FI.items.find(x => x.id === r.added).pos)[1]}`); else fiDraw(); }
$('#assetsPane').addEventListener('click', async e => {
  const q = s => e.target.closest(s); if (!q('#fixPane')) return; let b; const c = q('[data-fid]'), x = c && FI.items.find(y => y.id === c.dataset.fid);
  if (b = q('[data-fk]')) return fiBusy || fiAdd('/api/fixed', JSON.stringify({ op: 'asset', key: b.dataset.fk }));
  if (b = q('[data-fp]')) { fiSet(x, { pos: b.dataset.fp, mx: Math.min(x.mx, .2), my: Math.min(x.my, .2) }); fiStage(); return fiDraw(); }
  if (b = q('[data-fs]')) { const k = b.dataset.fs; fiSet(x, { show: x.show.includes(k) ? x.show.filter(y => y !== k) : [...x.show, k] }); fiStage(); return fiDraw(); }
  if (b = q('[data-fg]')) { if (b.dataset.fg === x.scope) return; const i = FI.items.map(y => y.id); if (b.dataset.fg === 'proj' && !confirm(`改成只有這支影片？「${FI.brand}」的其他影片就不會放「${x.name}」了。`)) return; await fiDo({ op: 'scope', id: x.id, to: b.dataset.fg }); const n = FI.items.find(y => !i.includes(y.id)); if (n) { fiSel = n.id; fiStage(); fiDraw(); } return; }
  if (!(b = q('[data-f]'))) return; const a = b.dataset.f;
  if (a === 'up') $('#fiF').click(); else if (a === 'pick') { fiPick = !fiPick; if (!A.assets.length) await loadAssets(); fiDraw(); } else if (a === 'swap') fiDo({ op: 'swap' }); else if (a === 'sel') { fiSel = fiSel === x.id ? '' : x.id; fiStage(); fiDraw(); }
  else if (a === 'fit') { fiSet(x, fiFit(x)); fiStage(); fiDraw(); }
  else if (a === 'del') { if (confirm(x.scope === 'brand' ? `移除「${x.name}」？「${FI.brand}」的每支影片都不會再放。只想拿掉這支的，請勾「這支影片不放」。` : `從這支影片移除「${x.name}」？`)) fiDo({ op: 'del', id: x.id }); }
});
$('#assetsPane').addEventListener('input', e => { const k = e.target.dataset.fr; if (!k) return; const x = FI.items.find(y => y.id === e.target.closest('[data-fid]').dataset.fid); fiSet(x, { [k]: +e.target.value / 100 }, true); e.target.nextElementSibling.textContent = `${+(+e.target.value).toFixed(1)}%`; fiStage(); });
$('#assetsPane').addEventListener('change', async e => {
  if (e.target.id === 'fiF') { const L = [...e.target.files]; e.target.value = ''; for (const f of L) await fiAdd('/api/fixed_upload?name=' + encodeURIComponent(f.name), f); return; }
  const k = e.target.dataset.fx; if (!k) return; const id = e.target.closest('[data-fid]').dataset.fid; if (k === 'cut') { fiBusy = '去背中…'; fiDraw(); } await fiDo({ op: k, id, on: e.target.checked }); fiBusy = ''; fiDraw();
});
// ------------------------------------------------------------------ 在畫面上拖
$('#fixL').addEventListener('pointerdown', e => {
  const el = e.target.closest('.fi'); if (!el || !fiOn() || !v.paused) return; e.preventDefault(); e.stopPropagation(); const x = FI.items.find(y => y.id === el.dataset.fi); if (fiSel !== x.id) { fiSel = x.id; fiDraw(); document.querySelectorAll('#fixL .fi').forEach(n => n.classList.toggle('on', n === el)); }
  fiDrag = { x, el, z: e.target.tagName === 'I', sx: e.clientX, sy: e.clientY, r: el.getBoundingClientRect(), s: $('#fixL').getBoundingClientRect(), mv: false }; el.setPointerCapture(e.pointerId);
});
$('#fixL').addEventListener('pointermove', e => {
  const d = fiDrag; if (!d) return; e.stopPropagation(); const W = d.s.width, H = d.s.height, dx = e.clientX - d.sx, dy = e.clientY - d.sy, x = d.x; if (!d.mv && Math.hypot(dx, dy) < 3) return; d.mv = true;
  if (d.z) x.w = Math.max(.03, Math.min(.6, (d.r.width + (x.pos.endsWith('left') ? dx : -dx)) / W));
  else { const w = d.r.width, h = d.r.height, l = Math.max(0, Math.min(W - w, d.r.left - d.s.left + dx)), t = Math.max(0, Math.min(H - h, d.r.top - d.s.top + dy)), R = l + w / 2 > W / 2, B = t + h / 2 > H / 2, sn = m => Math.abs(m - FI_E) < .008 ? FI_E : m; x.pos = `${B ? 'bottom' : 'top'}_${R ? 'right' : 'left'}`; x.mx = Math.min(.45, sn((R ? W - w - l : l) / W)); x.my = Math.min(.8, sn((B ? H - h - t : t) / W)); }
  d.el.className = `fi on ${x.pos}`; d.el.style.cssText = fiCss(x);
});
const fiUp = e => { const d = fiDrag; if (!d) return; e.stopPropagation(); fiDrag = null; if (d.mv) { const { pos, w, mx, my } = d.x; fiSet(d.x, { pos, w, mx, my }); } fiDraw(); fiStage(); };
$('#fixL').addEventListener('pointerup', fiUp); $('#fixL').addEventListener('pointercancel', fiUp); $('#fixL').addEventListener('dblclick', e => { const el = e.target.closest('.fi'); if (!el) return; e.stopPropagation(); fiSet(FI.items.find(y => y.id === el.dataset.fi), { mx: FI_E, my: FI_E }); fiStage(); fiDraw(); });
fiLoad();
