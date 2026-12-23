// 素材 → 動畫片段：搜尋 Sakugabooru，挑一支、選秒數，存進素材庫（後端 sakuga.py）
const SK = { q: '', tag: '', fx: '', order: 'score', tags: [], items: [], page: 1, more: false, busy: false, err: '', lib: null, name: null, view: 'find', done: false }; let SKC = null;
const _renderAssetsS = renderAssets; renderAssets = function () {
  _renderAssetsS(); const P_ = $('#assetsPane'); P_.classList.toggle('anime', AVIEW === 'anime'); if (!$('#skPane')) P_.insertAdjacentHTML('beforeend', '<div id="skPane"></div>'); if (AVIEW === 'anime') { if (!SK.lib) skLib(); skDraw(); }
};
async function skLib() { const r = await jget('/api/sakuga').catch(() => null); SK.lib = r ? r.items : []; SK.used = r ? r.used : []; SK.fxs = r ? r.fx : []; SK.old = !r; skDraw(); }
const skSize = x => `${x.h ? x.h + 'p' : ''}${x.mb ? `　${x.mb} MB` : ''}`;
function skDraw() {
  const B = $('#skPane'); if (!B || AVIEW !== 'anime') return; if (SK.old) { B.innerHTML = '<p class="phint">這個功能需要新版剪輯器，請按上方的「立即更新剪輯器」。</p>'; return; }
  const L = SK.lib || [];
  keepIn(B, () => { B.innerHTML = `<div class="opts lkc"><button data-skv="find" class="${SK.view === 'find' ? 'on' : ''}">搜尋</button><button data-skv="lib" class="${SK.view === 'lib' ? 'on' : ''}">已存 ${L.length || ''}</button></div>
    ${SK.view === 'lib' ? skLibHtml(L) : `<div class="pogo"><input type="text" id="skQ" placeholder="作品名，打中文就可以" value="${esc2(SK.q)}"><button class="primary" data-sk="go" ${SK.busy ? 'disabled' : ''}>搜尋</button></div>
    ${SK.name ? skName(SK.name) : ''}${SK.tags.length > 1 ? `<div class="opts skt">${SK.tags.map(t => `<button data-skt="${esc2(t.t)}" class="${t.t === SK.tag ? 'on' : ''}">${esc2(t.t.replace(/_/g, ' '))}<small>${t.n}</small></button>`).join('')}</div>` : ''}
    <div class="skr"><select id="skF"><option value="">全部動作</option>${(SK.fxs || []).map(([k, n]) => `<option value="${k}" ${k === SK.fx ? 'selected' : ''}>${n}</option>`).join('')}</select><select id="skO"><option value="score" ${SK.order === 'score' ? 'selected' : ''}>熱門的在前</option><option value="new" ${SK.order === 'new' ? 'selected' : ''}>新的在前</option></select></div>
    ${SK.err ? `<p class="warn">${esc2(SK.err)}</p>` : ''}${SK.items.length ? `<div class="skg">${SK.items.map(x => `<button data-ski="${x.id}" title="${esc2(x.tags.slice(0, 14).join(' '))}"><i><img src="${esc2(x.th)}" loading="lazy" referrerpolicy="no-referrer"></i><small>${skSize(x)}</small></button>`).join('')}</div>` : SK.busy ? '' : SK.done && !SK.err ? `<p class="phint">${SK.name && !SK.fx ? '名稱查到了，但網站上沒有這部的片段。' : '沒有找到，換個作品名或動作試試。'}</p>` : ''}
    ${SK.busy ? '<p class="phint"><i class="spn"></i> 搜尋中…</p>' : SK.more ? '<button data-sk="more" style="width:100%;margin-top:12px">看更多</button>' : ''}
    <p class="phint" style="margin-top:14px">來源是 Sakugabooru。片段的版權屬於動畫公司，放進公開影片可能被認領收益或下架。建議只用幾秒、搭配講解。</p>`}`; });
}
const skName = n => `<p class="skn"><b>${esc2(n.en || n.ro || n.ja)}</b><span>${esc2([n.en ? n.ro : '', n.ja].filter((x, i, a) => x && x !== (n.en || n.ro || n.ja) && a.indexOf(x) === i).join('　'))}</span><button data-sk="ncopy" title="複製英文名">複製</button></p>`;
async function skGetName(q) { SK.name = null; if (!/[\u3040-\u30ff\u3400-\u9fff]/.test(q)) return; const r = await post2('/api/anime_name', { q }).catch(() => null); if (r && r.name && SK.asked === q) { SK.name = r.name; skDraw(); } }
const skLibHtml = L => `${L.length ? `<div class="skg">${L.map(x => `<div data-skl="${esc2(x.f)}"><i data-sk="see"><img src="/sakuga/thumb?f=${encodeURIComponent(x.f)}" loading="lazy"></i><small>${esc2(x.n)}　${x.dur ? x.dur.toFixed(1) + ' 秒' : ''}</small><p><button data-sk="cover">圖層</button><button data-sk="ins">插入</button><button data-sk="del" title="從素材庫刪除">刪除</button></p></div>`).join('')}</div>` : '<p class="phint">還沒有存過片段。到「搜尋」挑一支，存過的每支影片都能用。</p>'}
  ${SK.used && SK.used.length ? `<h4 class="grp">這支影片用到的</h4>${SK.used.map(x => `<div class="sku">${esc2(x.n)}${x.page ? `　<a href="${esc2(x.page)}" target="_blank" rel="noopener">來源</a>` : ''}</div>`).join('')}<button data-sk="copy" style="margin-top:8px">複製來源清單</button>` : ''}`;
async function skFind(more) {
  if (SK.busy) return; SK.busy = true; SK.err = ''; if (!more) { SK.items = []; SK.page = 1; SK.more = false; } skDraw();
  try { const r = await post2('/api/sakuga_find', { q: SK.q, tag: SK.tag, fx: SK.fx, order: SK.order, page: more ? SK.page + 1 : 1 }); if (r.error) SK.err = r.error; else { if (r.tags) { SK.tags = r.tags; SK.tag = r.tag; } SK.items = more ? [...SK.items, ...r.items.filter(x => !SK.items.some(y => y.id === x.id))] : r.items; SK.page = r.page; SK.more = r.more; } } catch (e) { SK.err = '沒有連上剪輯器，請再試一次'; }
  SK.busy = false; SK.done = true; skDraw();
}
// ------------------------------------------------------------------ 選秒數
document.body.insertAdjacentHTML('beforeend', '<div id="skDlg"><div class="box"></div></div>');
function skOpen(x) { v.pause(); SKC = { x, a: 0, b: 3, d: 0, mute: true, busy: '', err: '', name: (SK.tags.find(t => t.t === SK.tag) ? SK.q : '') || '動畫片段' }; $('#skDlg').style.display = 'flex'; skClip(); }
function skClose() { if (SKC && SKC.busy) post2('/api/sakuga_stop', {}); const w = $('#skV'); if (w) { w.pause(); w.removeAttribute('src'); w.load(); } SKC = null; $('#skDlg').style.display = 'none'; $('#skDlg .box').innerHTML = ''; }
function skClip() {
  const { x } = SKC; $('#skDlg .box').innerHTML = `<div class="skh"><b>選要用的幾秒</b><button data-c="x" title="關閉">關閉</button></div><video id="skV" src="${esc2(x.url)}" muted autoplay playsinline preload="auto" referrerpolicy="no-referrer"></video>
    <div id="skB"><div id="skS"><i data-h="a"></i><i data-h="b"></i></div><u id="skP"></u></div><div class="skr2"><span id="skT"></span><button data-c="a">從這裡開始</button><button data-c="b">到這裡結束</button><button data-c="play">播放選取的</button></div>
    <div class="skr2"><label>名稱 <input type="text" id="skN" value="${esc2(SKC.name)}" maxlength="30"></label><label class="chk"><input type="checkbox" id="skM" checked> 不要原音</label><a href="https://www.sakugabooru.com/post/show/${x.id}" target="_blank" rel="noopener">看來源頁</a></div><div id="skFt"></div>`;
  const w = $('#skV'); w.onloadedmetadata = () => { if (!SKC) return; SKC.d = w.duration; SKC.b = Math.min(3, w.duration); skBar(); }; w.onerror = () => { if (SKC) { SKC.err = '這支影片在瀏覽器裡播不出來，請換一支。'; skFoot(); } };
  w.ontimeupdate = () => { if (!SKC || !SKC.d) return; if (SKC.loop && (w.currentTime >= SKC.b || w.currentTime < SKC.a - .1)) w.currentTime = SKC.a; $('#skP').style.left = w.currentTime / SKC.d * 100 + '%'; }; skBar(); skFoot();
}
function skBar() { const { a, b, d } = SKC; $('#skT').textContent = d ? `${a.toFixed(1)} 到 ${b.toFixed(1)}，共 ${(b - a).toFixed(1)} 秒` : '讀取中…'; $('#skS').style.cssText = d ? `left:${a / d * 100}%;width:${(b - a) / d * 100}%` : 'width:0'; }
function skFoot() { const c = SKC; $('#skFt').innerHTML = c.busy ? `<div class="skbusy"><i class="spn"></i><span>${esc2(c.busy)}</span><button data-c="stop">取消</button></div>` : `${c.err ? `<p class="warn">${esc2(c.err)}</p>` : ''}<div class="skr2 end"><button data-c="lib">只存進素材庫</button><button data-c="ins">插進影片</button><button class="primary" data-c="cover">放到圖層</button></div>`; }
const skSet = (a, b, k) => { const d = SKC.d; if (!d) return; a = Math.max(0, Math.min(a, d - .3)); b = Math.min(d, Math.max(b, .3)); if (b - a < .3) k === 'a' ? a = b - .3 : b = a + .3; if (b - a > 15) k === 'a' ? b = a + 15 : a = b - 15; SKC.a = a; SKC.b = b; SKC.loop = true; skBar(); };
async function skSave(how) {
  const c = SKC; if (!c.d) return; c.err = ''; c.busy = '準備下載…'; c.name = $('#skN').value.trim() || '動畫片段'; skFoot(); let r = await post2('/api/sakuga_save', { id: c.x.id, a: c.a, b: c.b, mute: $('#skM').checked, name: c.name });
  while (!r.error && SKC === c) { await new Promise(q => setTimeout(q, 500)); let j; try { j = await jget('/api/sakuga_job'); } catch (e) { continue; } if (j.running) { if (j.msg !== c.busy) { c.busy = j.msg; if (SKC === c) skFoot(); } continue; } r = j.err ? { error: j.err } : j; break; }
  if (SKC !== c) return; c.busy = ''; if (r.error) { c.err = r.error; return skFoot(); } skClose(); if (how === 'lib') { await skLib(); return toast('存進素材庫了，在「已存」裡'); } await skUse(r.result, how); 
}
async function skUse(f, how) {
  const r = await post2('/api/sakuga_use', { f }); if (aiErr(r)) return; await loadAssets(); const a = aByKey[r.key]; if (!a) return toast('沒有加成功，請再試一次');
  try { if (how === 'ins') { const m = await insAdd(a, { et: skNow(), o: 99 }); toast('插進影片了，可以在時間軸拖到別的位置'); } else { const p = await coverAdd(a, skNow(), r.mute ? { vol: 0, duck: 1 } : null); ovlKey = null; tlSig = ''; if (p) selectItem({ kind: 'pl', id: p.key }); toast('放到圖層了，可以在畫面上拖位置和大小'); } } catch (e) { toast('沒有放成功：' + (e.message || e)); }
  skLib();
}
const skNow = () => { const t = d2e(nowD()); return typeof t === 'object' ? t.et : t; };
$('#skDlg').addEventListener('click', e => {
  if (e.target.id === 'skDlg') return skClose(); const b = e.target.closest('[data-c]'); if (!b || !SKC) return; const c = b.dataset.c, w = $('#skV');
  if (c === 'x') skClose(); else if (c === 'a') skSet(w.currentTime, Math.max(SKC.b, w.currentTime + 1), 'a'); else if (c === 'b') skSet(Math.min(SKC.a, w.currentTime - .3), w.currentTime, 'b'); else if (c === 'play') { SKC.loop = true; w.currentTime = SKC.a; w.play(); } else if (c === 'stop') post2('/api/sakuga_stop', {}); else skSave(c);
});
$('#skDlg').addEventListener('pointerdown', e => {
  const B = e.target.closest('#skB'); if (!B || !SKC || !SKC.d) return; e.preventDefault(); const R = B.getBoundingClientRect(), at = x => Math.max(0, Math.min(1, (x.clientX - R.left) / R.width)) * SKC.d, h = e.target.dataset.h, mv = e.target.id === 'skS', w = $('#skV'), a0 = SKC.a, b0 = SKC.b, t0 = at(e); if (!h && !mv) { SKC.loop = false; w.currentTime = t0; return; }
  w.pause(); const f = x => { if (!SKC) return; const t = at(x); if (h === 'a') skSet(t, SKC.b, 'a'); else if (h === 'b') skSet(SKC.a, t, 'b'); else { const k = Math.max(-a0, Math.min(SKC.d - b0, t - t0)); skSet(a0 + k, b0 + k); } w.currentTime = h === 'b' ? Math.max(0, SKC.b - .05) : SKC.a; }; const up = () => { removeEventListener('pointermove', f); removeEventListener('pointerup', up); }; addEventListener('pointermove', f); addEventListener('pointerup', up);
});
addEventListener('keydown', e => { if (!SKC) return; if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); return skClose(); } if (/INPUT|TEXTAREA/.test(e.target.tagName) && e.target.type !== 'checkbox') { e.stopImmediatePropagation(); return; } if (e.key === ' ') { e.preventDefault(); const w = $('#skV'); w.paused ? w.play() : w.pause(); } e.stopImmediatePropagation(); }, true);
$('#assetsPane').addEventListener('click', async e => {
  const q = s => e.target.closest(s); if (!q('#skPane')) return; let b;
  if (b = q('[data-skv]')) { SK.view = b.dataset.skv; if (SK.view === 'lib') skLib(); return skDraw(); } if (b = q('[data-skt]')) { SK.tag = b.dataset.skt; return skFind(); } if (b = q('[data-ski]')) return skOpen(SK.items.find(x => x.id === +b.dataset.ski));
  if (!(b = q('[data-sk]'))) return; const a = b.dataset.sk, c = q('[data-skl]'), f = c && c.dataset.skl;
  if (a === 'go') { SK.q = $('#skQ').value.trim(); SK.tag = ''; SK.tags = []; SK.asked = SK.q; skGetName(SK.q); skFind(); } else if (a === 'ncopy') poCopy(SK.name.en || SK.name.ro || SK.name.ja, '英文名複製好了'); else if (a === 'more') skFind(true); else if (a === 'cover' || a === 'ins') { b.disabled = true; await skUse(f, a); }
  else if (a === 'see') { const i = b; i.innerHTML = `<video src="/sakuga/file?f=${encodeURIComponent(f)}" muted autoplay loop playsinline></video>`; i.removeAttribute('data-sk'); }
  else if (a === 'del') { if (!confirm(`從素材庫刪除「${f.replace(/\.mp4$/, '')}」？刪掉不能復原，已經放進影片的不受影響。`)) return; if (!aiErr(await post2('/api/sakuga_del', { f }))) skLib(); }
  else if (a === 'copy') { poCopy(SK.used.map(x => `${x.n}${x.src ? ' ' + x.src : ''}\n${x.page}`).join('\n\n'), '來源清單複製好了'); }
});
$('#assetsPane').addEventListener('input', e => { if (e.target.id === 'skQ') SK.q = e.target.value; });
$('#assetsPane').addEventListener('keydown', e => { if (e.target.id === 'skQ' && e.key === 'Enter' && !e.isComposing) { e.preventDefault(); $('[data-sk=go]').click(); } });
$('#assetsPane').addEventListener('change', e => { if (e.target.id === 'skF') SK.fx = e.target.value; else if (e.target.id === 'skO') SK.order = e.target.value; else return; if (SK.done || SK.fx) { if (SK.q && !SK.tag) SK.tags = []; skFind(); } });
