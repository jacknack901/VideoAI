// 精華短影音的編輯器（後端 reel_edit.py）。全部在本機算，按「請 Claude 改」才用到 AI。
// 句子（sents）決定片段；畫面（gfx、clips）綁在句子上：a 是出現、b 是消失 {sid, off}，刪句、換順序會跟著走。
let RE = null; const reC = x => JSON.parse(JSON.stringify(x)), reMin = .3, REV = { low: .1, mid: .18, high: .3 };
document.body.insertAdjacentHTML('beforeend', `<div id="rlE"><header><button class="ghost" data-r="close" title="Esc">返回</button><input type="text" id="reT" maxlength="20" title="標題，也是檔名"><span id="reLen"></span><span id="reSt"></span><i class="sp"></i>
  <button class="ghost" data-r="undo" title="Ctrl+Z">復原</button><button class="ghost" data-r="redo" title="Ctrl+Y">重做</button><button class="ghost" data-r="orig">還原成原本的</button><button class="primary" data-r="out">輸出</button></header>
  <section id="reL"></section><section id="reM"><div id="reFit"><div id="reS"><video preload="auto" playsinline></video><video preload="auto" playsinline></video><div id="reG"></div><div id="reSub"></div><div id="reSafe"></div><div id="reBox"><i></i></div><div id="reHit"></div></div></div>
  <div class="tr"><button class="icon" data-r="play" title="空白鍵"></button><span id="reTm"></span></div></section><section id="reR"></section>
  <footer><div class="hd"><span>說話</span><span>畫面</span></div><div id="reTL"></div></footer></div>`);
const reV = document.querySelectorAll('#reS video'), rePlayI = '<svg viewBox="0 0 24 24"><path d="M7 5l12 7-12 7z"/></svg>', rePauseI = '<svg viewBox="0 0 24 24"><path d="M8 5v14M16 5v14"/></svg>';

async function reOpen(id) {
  v.pause(); toast('打開編輯器…'); let d; try { d = await post2('/api/reel_open', { id }); } catch (e) { return toast('請先按「立即更新剪輯器」'); } if (d.error) return alert(d.error);
  if (!SOUNDS) SOUNDS = await jget('/api/sounds');
  let n = 0; const on = (w, ps) => ps.some(([c, a, b]) => c === w[0] && a - .01 <= (w[1] + w[2]) / 2 && (w[1] + w[2]) / 2 < b + .01);
  RE = { id, W: d.W, H: d.H, wide: d.wide, max: d.max, cta: d.cta, d, n: 0, t: 0, k: 0, act: 0, play: false, xs: d.xs, subs: d.subs, hist: [], redo: [], sel: null, html: d.html, css: d.css, st: { title: d.title, bgm: d.bgm, vol: d.bgm_vol, say: d.say, fix: d.fix } };
  RE.sents = d.sents.map(s => ({ id: ++RE.n, i: s.i, shot: s.shot, mute: s.mute, text: s.text, base: s.base, words: s.words, on: s.words.map(w => on(w, s.cur)), cur: s.cur }));
  reCalcParts(); RE.gfx = d.gfx.map(g => ({ ...g, id: ++RE.n })).map(reBind); RE.clips = d.clips.filter(c => c.v).map(c => ({ ...c, id: ++RE.n })).map(reBind);
  $('#rlE').style.display = 'grid'; $('#reT').value = d.title; $('#rlE').classList.toggle('wide', d.wide); $('#reG').innerHTML = ''; RE.fr = {};
  reV.forEach(x => { x.src = '/proxy.mp4'; x.muted = true; }); RE.au = new Audio(); RE.au.loop = true; reMusic(); reLayout(); reFit(); reAll(); reSeek(0); requestAnimationFrame(reTick);
}
async function reClose() { if (!RE) return; rePause(); await reSave(true); if (!RE) return; RE.au.pause(); reV.forEach(x => { x.pause(); x.removeAttribute('src'); x.load(); }); $('#reG').innerHTML = ''; RE = null; $('#rlE').style.display = 'none'; ST = await jget('/api/studio'); openTab('reel'); }

// ---------- 句子 → 片段；綁在句子上的畫面 → 時間
function rePieces(s) {
  if (s.cur) return s.cur; const out = [];
  for (const [c, a, b] of s.base) {
    const W = s.words.map((w, k) => ({ w, on: s.on[k] })).filter(x => x.w[0] === c && (x.w[1] + x.w[2]) / 2 >= a - .01 && (x.w[1] + x.w[2]) / 2 < b + .01); if (!W.some(x => x.on)) continue; let p = a;
    W.forEach((x, k) => { if (x.on) return; const s0 = k ? Math.max(x.w[1], p) : a, e0 = W[k + 1] ? Math.max(W[k + 1].w[1] - .02, s0) : b; if (s0 - p > .08) out.push([c, p, s0]); p = Math.max(p, e0); }); if (b - p > .08) out.push([c, p, b]);
  } return out;
}
function reCalcParts() {
  let at = 0; RE.parts = []; for (const s of RE.sents) { s.s = at; s.p = rePieces(s); for (const [c, a, b] of s.p) { const l = RE.parts[RE.parts.length - 1]; if (l && l[0] === c && Math.abs(l[2] - a) < .012) { at += b - l[2]; l[2] = b; } else { RE.parts.push([c, a, b]); at += b - a; } } s.e = at; }
  RE.total = at; let q = 0; RE.at = RE.parts.map(([, a, b]) => { const r = q; q += b - a; return r; });
}
const reSent = t => RE.sents.find(s => t < s.e - .001) || RE.sents[RE.sents.length - 1];
function reBind(g) { const a = reSent(g.s), b = RE.sents.find(s => g.e <= s.e + .03) || RE.sents[RE.sents.length - 1]; return { ...g, a: { id: a.id, off: g.s - a.s }, b: { id: b.id, off: Math.min(b.e, g.e) - b.s, end: b.e - g.e < .35 }, cov: RE.sents.filter(s => s.e > g.s + .05 && s.s < g.e - .05).map(s => s.id) }; }
function reLayout() {
  reCalcParts(); const by = Object.fromEntries(RE.sents.map(s => [s.id, s])), put = g => {
    const cv = g.cov.map(i => by[i]).filter(Boolean); if (!cv.length) { g.gone = true; return; } g.gone = false; let a = by[g.a.id], b = by[g.b.id];
    g.s = a ? a.s + Math.min(g.a.off, Math.max(0, a.e - a.s - .3)) : Math.min(...cv.map(x => x.s)); g.e = b ? (g.b.end ? b.e : b.s + Math.min(g.b.off, b.e - b.s)) : Math.max(...cv.map(x => x.e)); if (g.e - g.s < reMin) g.e = Math.min(RE.total, Math.max((a || cv[0]).e, g.s + reMin)); };
  [...RE.gfx, ...RE.clips].forEach(put); const L = RE.gfx.filter(g => !g.gone).sort((x, y) => x.s - y.s);
  L.forEach((g, i) => { const n = L[i + 1]; if (n && (g.e > n.s || n.s - g.e < .12)) g.e = n.s; }); L.forEach(g => { if (g.e - g.s < reMin - .001) g.gone = true; }); RE.sfx = L.filter(g => !g.gone && g.snd);
}
// ---------- 改動、復原、存檔
const reShot = () => ({ sents: RE.sents.map(s => ({ ...s, on: [...s.on] })), gfx: reC(RE.gfx), clips: reC(RE.clips), html: { ...RE.html }, st: reC(RE.st) });
function reSnap(k) { const now = Date.now(); if (k && RE.sk === k && now - RE.skT < 1200) { RE.skT = now; return; } RE.sk = k; RE.skT = now; RE.hist.push(reShot()); if (RE.hist.length > 80) RE.hist.shift(); RE.redo = []; }
function reBack(from, to) { if (!RE[from].length) return; const c = reShot(), h = RE[from].pop(); RE[to].push(c); const old = RE.html; RE.sents = h.sents; RE.gfx = h.gfx; RE.clips = h.clips; RE.html = h.html; RE.st = h.st; RE.sk = null; for (const n in RE.fr) if (old[n] !== RE.html[n]) reFrame(n, true); if (RE.sel && RE.sel.el) RE.sel = { g: RE.sel.g }; $('#reT').value = RE.st.title; reMusic(); reDid(true); }
function reDid(parts, quiet) { reLayout(); if (!quiet) reAll(); else { reTL(); reHead(); } if (parts) reCalcSoon(); clearTimeout(RE.sv); $('#reSt').textContent = '還沒存'; RE.dirty = true; RE.sv = setTimeout(() => reSave(), 1500); reSeek(Math.min(RE.t, RE.total + RE.cta - .05), true); }
function reCalcSoon() { clearTimeout(RE.ct); RE.ct = setTimeout(async () => { const R = RE, r = await post2('/api/reel_calc', { id: R.id, wide: R.wide, parts: R.parts, fix: R.st.fix, mute: reMutes() }).catch(() => null); if (RE !== R || !r || r.error) return; if (r.parts.length === R.parts.length) R.xs = r.xs; R.subs = r.subs; reDraw(); }, 350); }
async function reSave(now) {
  if (!RE || !RE.dirty) return true; clearTimeout(RE.sv); const R = RE; R.dirty = false; $('#reSt').textContent = '儲存中'; const keep = g => ({ name: g.name, full: g.full, s: g.s, e: g.e, snd: g.snd });
  const r = await post2('/api/reel_save', { id: R.id, title: R.st.title, parts: R.parts, gfx: R.gfx.filter(g => !g.gone).map(keep), clips: R.clips.filter(g => !g.gone).map(c => ({ v: c.v, ss: c.ss, s: c.s, e: c.e })), html: R.html, bgm: R.st.bgm, bgm_vol: R.st.vol, say: R.st.say, fix: R.st.fix, ...(R.d.cut ? { mute: reMutes() } : {}) }).catch(() => ({ error: '連不到剪輯器' }));
  if (r.error) { R.dirty = true; if (RE === R) $('#reSt').textContent = r.error; if (now) toast(r.error); return false; } if (RE === R && !R.dirty) $('#reSt').textContent = '已儲存'; return true;
}
// ---------- 設計的畫面：每張一個 iframe（不能執行程式碼），時間用動畫的 currentTime 控制
const RE_FONT = [['超粗黑', 'NotoSansTC-Black.otf'], ['粗明', 'NotoSerifTC-Black.ttf'], ['饅頭黑', 'MantouSans-Regular.ttf'], ['手寫', 'Iansui-Regular.ttf'], ['Anton', 'Anton-Regular.ttf']];
function reFrame(n, again) {
  let f = RE.fr[n]; if (f && !again) return f; if (!f) { f = document.createElement('iframe'); f.setAttribute('sandbox', 'allow-same-origin'); f.style.cssText = `width:${RE.W}px;height:${RE.H}px;visibility:hidden`; $('#reG').append(f); RE.fr[n] = f; }
  f.onload = () => { f.ok = true; if (RE) reDraw(); }; f.ok = false;
  f.srcdoc = `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><base href="${location.origin}/reelpic/${RE.id}/"><style>${RE_FONT.map(([k, u]) => `@font-face{font-family:'${k}';src:url('/font/${u}')}`).join('')}*{box-sizing:border-box}html,body{margin:0;padding:0;width:${RE.W}px;height:${RE.H}px;overflow:hidden;background:transparent;font-family:'超粗黑','Microsoft JhengHei',sans-serif}</style><style>${RE.css}</style></head><body>${RE.html[n]}</body></html>`; return f;
}
const reKeep = n => { RE.html[n] = RE.fr[n].contentDocument.body.innerHTML; };
const reNow = () => RE.t >= RE.total ? { name: 'cta', s: RE.total, e: RE.total + RE.cta, full: true, cta: true } : RE.gfx.find(g => !g.gone && g.s <= RE.t + .001 && RE.t < g.e - .001);

// ---------- 播放
const reMutes = () => RE.sents.filter(s => s.shot && s.mute).map(s => s.cur[0]);
const reMute = k => { const [c, a, b] = RE.parts[k] || [0, 0, 1]; return reMutes().some(q => q[0] === c && Math.min(b, q[2]) - Math.max(a, q[1]) > (b - a) * .6); };      // 只要畫面的鏡頭（reel.ranges）
const reSrc = (k, t) => offsets[RE.parts[k][0]] + RE.parts[k][1] + t - RE.at[k], rePart = t => { let k = RE.parts.length - 1; while (k > 0 && RE.at[k] > t + .0005) k--; return k; };
function reSeek(t, keep) { if (!RE) return; RE.t = Math.max(0, Math.min(t, RE.total + RE.cta - .03)); const k = rePart(Math.min(RE.t, RE.total - .01)); RE.k = k; const a = reV[RE.act], w = reSrc(k, Math.min(RE.t, RE.total - .02)); if (Math.abs(a.currentTime - w) > .02) a.currentTime = w; reNext(); if (RE.play) reStart(); if (!keep && RE.sel && RE.sel.el) { const g = reNow(); if (!g || g.name !== RE.sel.name) { RE.sel = null; reSide(); } } reDraw(); }
function reNext() { const b = reV[1 - RE.act]; b.pause(); b.muted = true; if (RE.k + 1 < RE.parts.length) { const w = reSrc(RE.k + 1, RE.at[RE.k + 1]); if (Math.abs(b.currentTime - w) > .02) b.currentTime = w; } }
function reStart() { const a = reV[RE.act]; reV[1 - RE.act].muted = true; a.muted = reMute(RE.k); if (RE.t < RE.total) a.play().catch(() => { }); else a.pause(); RE.last = performance.now(); if (RE.st.bgm) { try { RE.au.currentTime = RE.t % (RE.au.duration || 1e9); } catch (e) { } RE.au.play().catch(() => { }); } }
function rePlay() { if (RE.t >= RE.total + RE.cta - .05) RE.t = 0; RE.play = true; RE.sel = RE.sel && RE.sel.el ? null : RE.sel; reSeek(RE.t, true); reSide(); }
function rePause() { RE.play = false; snxStop('reel'); reV.forEach(x => x.pause()); RE.au.pause(); reDraw(); }
function reMusic() { const u = RE.st.bgm ? '/asset?p=' + encodeURIComponent(RE.st.bgm) : ''; if (RE.auU !== u) { RE.auU = u; RE.au.pause(); if (u) RE.au.src = u; } RE.au.volume = REV[RE.st.vol] || .18; if (RE.play && u) RE.au.play().catch(() => { }); }
function reTick(now) {
  if (!RE) return; requestAnimationFrame(reTick); if (!RE.play) return; const was = RE.t;
  if (RE.t < RE.total) {
    const a = reV[RE.act], [c, s, e] = RE.parts[RE.k], x = a.currentTime - offsets[c] - s; if (!a.seeking) RE.t = Math.max(RE.t, RE.at[RE.k] + Math.min(x, e - s));
    if (!a.seeking && x >= e - s - .012) { if (RE.k + 1 < RE.parts.length) { a.pause(); a.muted = true; RE.act = 1 - RE.act; RE.k++; RE.t = RE.at[RE.k]; const b = reV[RE.act]; b.muted = reMute(RE.k); b.play().catch(() => { }); reNext(); } else { a.pause(); RE.t = RE.total; } }
  } else RE.t += Math.min(.1, (now - RE.last) / 1000);
  RE.last = now; for (const g of RE.sfx) { const at = Math.max(0, g.s - snxLead(g.snd)); if (was <= at && at < RE.t || was === 0 && at === 0 && RE.t > 0) snxHit(g.snd, .55 * SNX.g, 'reel'); } if (RE.t >= RE.total + RE.cta - .04) { RE.t = RE.total + RE.cta - .04; rePause(); } reDraw();
}
function reDraw() {
  if (!RE) return; const t = RE.t, g = reNow(), a = reV[RE.act]; reV[1 - RE.act].style.opacity = 0; a.style.opacity = 1; $('#reS').style.setProperty('--on', 1);
  const ar = (a.videoWidth || 16) / (a.videoHeight || 9), tall = !RE.wide, w = tall ? Math.max(RE.W, RE.H * ar) : RE.W, h = w / ar, x = reAt(reFrm().xs[RE.k], t - RE.at[RE.k]); const z = reFrm().zoom.has(RE.k) ? RE.d.zoom : 1;
  a.style.width = w + 'px'; a.style.height = h + 'px'; a.style.left = -Math.min(Math.max(x * w - RE.W / 2, 0), w - RE.W) + 'px'; a.style.top = (RE.H - h) / 2 + 'px'; a.style.transformOrigin = `${Math.min(Math.max(x * w, RE.W / 2), w - RE.W / 2)}px 45%`; a.style.transform = z > 1 ? `scale(${z})` : '';
  const near = [...RE.gfx.filter(q => !q.gone && q.e > t - .2 && q.s < t + 6), ...(t > RE.total - 6 ? [{ name: 'cta' }] : [])]; near.forEach(q => reFrame(q.name)); const sl = t < RE.total ? reSlide(t) : {}; for (const n in RE.fr) { const f = RE.fr[n], q_ = sl[n], s = !!g && g.name === n || !!q_ && q_[0] !== 0; if (f.vis !== s) { f.vis = s; f.style.visibility = s ? 'visible' : 'hidden'; } f.style.transform = q_ && q_[0] ? `translateX(${q_[0]}px)` : ''; f.style.zIndex = q_ && q_[0] > 0 ? 2 : 1; if (s && f.ok) { const ms = Math.min((q_ ? q_[1] : t - g.s) * 1000, g && g.cta ? RE.cta * 1000 : 1400); try { f.contentDocument.getAnimations().forEach(q => { q.pause(); q.currentTime = ms; }); } catch (e) { } } }
  RE.clips.forEach(c => { let e = $(`#reG [data-cl="${c.id}"]`); const s = !c.gone && t >= c.s && t < c.e && t < RE.total; if (!e && !c.gone && t > c.s - 4 && t < c.e) { e = document.createElement('video'); e.dataset.cl = c.id; e.muted = true; e.preload = 'auto'; e.src = `/reelclip?id=${RE.id}&v=${c.v}`; $('#reG').prepend(e); } if (!e) return; e.style.visibility = s ? 'visible' : 'hidden'; if (s) { const w_ = c.ss + t - c.s; if (Math.abs(e.currentTime - w_) > (RE.play ? .25 : .03)) e.currentTime = w_; if (RE.play && e.paused) e.play().catch(() => { }); } if ((!s || !RE.play) && !e.paused) e.pause(); });
  const sb = t < RE.total && RE.subs.find(q => t >= q.s - .01 && t < q.e); const S = $('#reSub'); if (S.dataset.o !== (sb ? sb.org + sb.text : '')) { S.dataset.o = sb ? sb.org + sb.text : ''; S.innerHTML = sb ? `<b>${sb.hl && sb.text.includes(sb.hl) ? sb.text.split(sb.hl).map(esc2).join(`<i>${esc2(sb.hl)}</i>`) : esc2(sb.text)}</b>` : ''; const b = S.firstChild; if (b && b.offsetWidth > RE.W * .84) b.style.fontSize = `${.84 * RE.W / b.offsetWidth}em`; }
  $('#reTm').textContent = `${fmt(t)} / ${fmt(RE.total + RE.cta)}`; const pb = $('#rlE [data-r=play]'); if (pb.dataset.p !== String(RE.play)) { pb.dataset.p = RE.play; pb.innerHTML = RE.play ? rePauseI : rePlayI; }
  const ph = $('#rePh'); if (ph) ph.style.left = t / (RE.total + RE.cta) * 100 + '%'; const cs = t < RE.total ? reSent(t).id : 0; if (RE.cs !== cs) { RE.cs = cs; document.querySelectorAll('#reL .rs').forEach(e => { const o = +e.dataset.s === cs; e.classList.toggle('on', o); if (o && RE.play) e.scrollIntoView({ block: 'nearest' }); }); } reBoxDraw();
}
// 看得到人的連續一段用同一個裁切位置，跳接的地方才換大小；滿版畫面滑進滑出。跟 reel.py 的 framing、layers 一樣，要一起改
const reAt = (L, t) => { if (!L || !L.length) return .5; let i = 0; while (i < L.length - 1 && L[i + 1][0] <= t) i++; const a = L[i], b = L[i + 1]; return b ? a[1] + (b[1] - a[1]) * Math.max(0, t - a[0]) / (b[0] - a[0]) : a[1]; };
function reFrm() {
  const key = JSON.stringify([RE.parts, RE.xs, RE.gfx.map(g => [g.s, g.e, g.full, g.gone]), RE.clips.map(g => [g.s, g.e, g.gone])]); if (RE.fk === key) return RE.fm; RE.fk = key;
  const hide = [...RE.gfx.filter(g => g.full), ...RE.clips].filter(g => !g.gone), xs = [...RE.xs], zoom = new Set(); let run = [];
  const flush = () => { const v_ = run.filter(k => xs[k] && xs[k].length === 1).map(k => [xs[k][0][1], RE.parts[k][2] - RE.parts[k][1]]).sort((a, b) => a[0] - b[0]); if (v_.length && v_.length === run.length && v_[v_.length - 1][0] - v_[0][0] < .07) { const half = v_.reduce((a, b) => a + b[1], 0) / 2; let acc = 0, x = 0; for (const q of v_) { acc += q[1]; x = q[0]; if (acc >= half) break; } run.forEach(k => xs[k] = [[0, x]]); } run.forEach((k, n) => { if (n % 2) zoom.add(k); }); };
  RE.parts.forEach((_, k) => { const at = RE.at[k], l = RE.parts[k - 1], gap = k ? _[1] - l[2] : 0, far = RE.d.cut && k && (l[0] !== _[0] || gap < 0 || gap >= 20); if (!k || far || hide.some(g => g.s <= at + .02 && g.e >= at - .02)) { flush(); run = []; } run.push(k); }); flush(); RE.parts.forEach(([c, a, b], k) => { if ((RE.d.zoomed || []).some(q => q[0] === c && Math.min(b, q[2]) - Math.max(a, q[1]) > (b - a) * .6)) zoom.add(k); }); return RE.fm = { xs, zoom };
}
function reSlide(t) {
  const G = RE.gfx.filter(g => !g.gone), A = [...G, ...RE.clips.filter(c => !c.gone)], D = RE.d.slide, out = {};
  G.forEach(g => { if (!g.full) return; const near = A.filter(x => x !== g), go = g.s > .3 && !near.some(x => x.s < g.s - .01 && x.e - x.s < .7 && Math.abs(x.e - g.s) < .05), ex = g.e < RE.total - .3 && !near.some(x => x.s < g.e + D * 2 && x.e > g.e + .05); if (go && t >= g.s - D && t < g.s) out[g.name] = [RE.W * Math.pow((g.s - t) / D, 3), t - g.s + D]; else if (ex && t >= g.e && t < g.e + D) { const u = (t - g.e) / D; out[g.name] = [-RE.W * u * u * (3 - 2 * u), 1.4]; } else if (go && t >= g.s && t < g.e) out[g.name] = [0, t - g.s + D]; }); return out;
}
function reFit() { if (!RE) return; const b = $('#reFit').getBoundingClientRect(), k = Math.min(b.width / RE.W, b.height / RE.H); RE.z = k; const s = $('#reS'); s.style.width = RE.W + 'px'; s.style.height = RE.H + 'px'; s.style.transform = `translate(-50%,-50%) scale(${k})`; }
new ResizeObserver(reFit).observe($('#reFit'));

// ---------- 畫面上的東西：點選、拖、放大
const reDoc = () => RE.fr[RE.sel.name] && RE.fr[RE.sel.name].contentDocument, reEls = doc => [...doc.body.querySelectorAll('[data-t],img')].filter(e => e.tagName === 'IMG' || e.textContent.trim()), reEl = () => { if (!RE || !RE.sel || !RE.sel.el) return null; const d = reDoc(); return d ? reEls(d)[RE.sel.el - 1] || null : null; };
function rePick(x, y) { const g = reNow(); if (!g) return null; const f = RE.fr[g.name]; if (!f || !f.ok) return null; const L = reEls(f.contentDocument); for (const e of f.contentDocument.elementsFromPoint(x, y)) { const h = e.tagName === 'IMG' ? e : e.closest('[data-t]'), i = L.indexOf(h); if (i >= 0) { const r = h.getBoundingClientRect(); if (h.tagName === 'IMG' && r.width > RE.W * .98 && r.height > RE.H * .98) continue; return { g: g.id || 0, name: g.name, el: i + 1 }; } } return { g: g.id || 0, name: g.name }; }
function reBoxDraw() { const B = $('#reBox'), e = !RE.play && reEl(), g = e && reNow(); if (!e || !g || g.name !== RE.sel.name) { B.style.display = 'none'; return; } const r = e.getBoundingClientRect(); B.style.cssText = `display:block;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;--z:${1 / RE.z}`; }
const reTr = e => { const a = (e.style.translate || '0px 0px').split(' ').map(parseFloat); return [a[0] || 0, a[1] || 0]; }, reSc = e => parseFloat(e.style.scale) || 1, reBlk = e => { if (getComputedStyle(e).display === 'inline') e.style.display = 'inline-block'; };
$('#reHit').onpointerdown = ev => {
  if (RE.play) return rePause(); const R = $('#reS').getBoundingClientRect(), p = m => [(m.clientX - R.left) / RE.z, (m.clientY - R.top) / RE.z], [x0, y0] = p(ev), B = $('#reBox'), old = reEl(); let grow = false;
  if (old && B.style.display === 'block') { const r = old.getBoundingClientRect(); grow = Math.hypot(x0 - r.right, y0 - r.bottom) < 16 / RE.z; }
  if (!grow) { const sb = $('#reSub b'), q = sb && sb.getBoundingClientRect(); const h = rePick(x0, y0); if (q && !(h && h.el) && ev.clientX > q.left && ev.clientX < q.right && ev.clientY > q.top && ev.clientY < q.bottom) { RE.sel = { sub: $('#reSub').dataset.o && RE.subs.find(z => RE.t >= z.s - .01 && RE.t < z.e) }; reSide(); reBoxDraw(); return; } RE.sel = h; reSide(); reTL(); reBoxDraw(); if (!h || !h.el) return; }
  const e = reEl(); if (!e) return; const [tx, ty] = reTr(e), s0 = reSc(e), r = e.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2, d0 = Math.hypot(x0 - cx, y0 - cy) || 1; let mv = false; $('#reHit').setPointerCapture(ev.pointerId);
  $('#reHit').onpointermove = m => { const [x, y] = p(m); if (!mv && Math.hypot(x - x0, y - y0) * RE.z < 3) return; if (!mv) { mv = true; reSnap(); reBlk(e); if (!RE.wide) $('#reSafe').style.display = 'block'; } if (grow) { e.style.scale = Math.max(.2, Math.min(4, s0 * Math.hypot(x - cx, y - cy) / d0)).toFixed(3); const i = $('#reR [data-k=size]'); if (i) i.value = reSc(e) * 100; } else e.style.translate = `${Math.round(tx + x - x0)}px ${Math.round(ty + y - y0)}px`; reBoxDraw(); };
  $('#reHit').onpointerup = () => { $('#reHit').onpointermove = $('#reHit').onpointerup = null; $('#reSafe').style.display = 'none'; if (mv) { reKeep(RE.sel.name); reDid(false, true); } };
};

// ---------- 介面
function reAll() { reHead(); reList(); reSide(); reTL(); }
function reHead() { const s = RE.total + RE.cta; $('#reLen').textContent = `${s.toFixed(1)} 秒`; $('#reLen').className = s > RE.max + .05 ? 'bad' : ''; $('#reLen').title = s > RE.max + .05 ? `超過 ${RE.max} 秒。YouTube Shorts 超過 1 分鐘又有音樂版權聲明會被封鎖` : ''; $('#rlE [data-r=undo]').disabled = !RE.hist.length; $('#rlE [data-r=redo]').disabled = !RE.redo.length; }
const reShot1 = s => { const [c, a, b] = s.cur[0]; return `<span class="sh1"><img src="/reelshot?c=${c}&t=${((a + b) / 2).toFixed(1)}" loading="lazy"><span class="in">第 ${c + 1} 支 <label>從<input type="number" data-sh="a" step="0.1" min="0" value="${a.toFixed(1)}">秒</label><label>長<input type="number" data-sh="d" step="0.1" min="0.2" value="${(b - a).toFixed(1)}">秒</label><label><input type="checkbox" data-sh="m" ${s.mute ? '' : 'checked'}>現場聲音</label></span></span>`; };
function reList() {
  const B = $('#reL'), top = B.scrollTop; if (RE.add != null) return reAddList();
  const cov = s => [...RE.gfx.filter(g => g.full), ...RE.clips].filter(g => !g.gone).reduce((a, g) => a + Math.max(0, Math.min(s.e, g.e) - Math.max(s.s, g.s)), 0) > (s.e - s.s) * .6;
  B.innerHTML = `<h3>${RE.d.cut ? '鏡頭和說話內容' : '說話內容'}</h3><p class="phint">點字是刪掉，再點一次補回。拖左邊的把手換順序。</p>` + RE.sents.map((s, i) => `<div class="rs ${s.id === RE.cs ? 'on' : ''}" data-s="${s.id}"><i class="gr" draggable="true" title="拖曳換順序"></i><div><small><a data-r="go">${fmt(s.s)}</a>　${(s.e - s.s).toFixed(1)} 秒${s.i != null && RE.d.away.includes(s.i) && !cov(s) ? '<em>人沒看鏡頭，建議用畫面蓋住</em>' : ''}</small><p>${s.words.length ? s.words.map((w, k) => `<span data-w="${k}" class="${s.on[k] ? '' : 'x'}">${esc2(w[3])}</span>`).join('') : s.shot ? reShot1(s) : esc2(s.text)}</p></div><button class="icon ghost" data-r="del" title="刪掉這句"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div><button class="ad" data-r="add" data-i="${i + 1}">${RE.d.cut ? '加一句或一個鏡頭' : '加一句'}</button>`).join('');
  B.scrollTop = top;
}
function reAddList() {
  const B = $('#reL'), used = new Set(RE.sents.map(s => s.i)), q = (RE.q || '').trim();
  if (!$('#reQ')) { B.innerHTML = `<h3>加一句 <button data-r="addx">返回</button></h3>${RE.d.cut ? `<div class="adsh"><select id="reSc">${RE.d.secs.map((x, i) => `<option value="${i}">第 ${i + 1} 支（${fmt(x)}）</option>`).join('')}</select><input type="range" id="reSs" min="0" step="0.1" value="0"><img id="reSi"><button data-r="addsh">加這個鏡頭</button></div>` : ''}<input type="text" id="reQ" placeholder="搜尋整支影片說過的話"><div id="reQL"></div>`; $('#reQ').oninput = e => { RE.q = e.target.value; reAddList(); }; $('#reQ').focus(); const up = () => { const c = +$('#reSc').value; $('#reSs').max = RE.d.secs[c] - .3; $('#reSi').src = `/reelshot?c=${c}&t=${(+$('#reSs').value).toFixed(1)}`; }; if ($('#reSc')) { $('#reSc').onchange = $('#reSs').onchange = up; up(); } }
  $('#reQL').innerHTML = RE.d.lines.filter(l => !q || l.text.includes(q)).map(l => `<button class="ln2 ${used.has(l.i) ? 'us' : ''}" data-ln="${l.i}"><small>${fmt(l.o)}${used.has(l.i) ? '　已經有了' : ''}</small>${esc2(l.text)}</button>`).join('') || '<p class="phint">沒有找到</p>';
}
const reSndN = p => p ? baseName(p).replace(/\.\w+$/, '') : '沒有';
function reSide() {
  const B = $('#reR'), s = RE.sel, g = s && (s.name === 'cta' ? { name: 'cta', cta: true } : RE.gfx.find(x => x.id === s.g)), c = s && RE.clips.find(x => x.id === s.c), e = reEl();
  const snd = x => `<label>出現時的音效</label><div class="rw"><select data-k="snd"><option value="">沒有</option>${SOUNDS.filter(q => q.kind === 'SFX').map(q => `<option value="${esc2(q.p)}" ${q.p === x.snd ? 'selected' : ''}>${esc2(reSndN(q.p))}</option>`).join('')}</select><button data-r="hear" ${x.snd ? '' : 'disabled'}>試聽</button></div>`;
  const ask = p => `<h4>請 Claude 改</h4><textarea data-k="ask" rows="3" placeholder="${p}"></textarea><button data-r="ask">送出</button><p class="phint">會另外做一支新的，這支留著。大約 5～10 分鐘，會用到用量。</p>`;
  if (s && s.sub) { B.innerHTML = `<h3>字幕</h3><textarea rows="2" data-k="sub">${esc2(s.sub.text)}</textarea><p class="phint">只改這支精華的字，長片不會變。</p><button data-r="none">完成</button>`; return; }
  if (e) {
    const nodes = reTexts(e), img = e.tagName === 'IMG', col = !img && getComputedStyle(nodes.length ? nodes[0].parentElement : e).color.match(/\d+/g), hex = col ? '#' + col.slice(0, 3).map(x => (+x).toString(16).padStart(2, '0')).join('') : '#ffffff';
    B.innerHTML = `<h3>${img ? '圖片' : '文字'} <button data-r="gsel">返回</button></h3>${img ? '' : nodes.map((n, i) => `<input type="text" data-tx="${i}" value="${esc2(n.nodeValue.trim())}">`).join('')}<label>大小</label><input type="range" data-k="size" min="30" max="250" value="${reSc(e) * 100}">${img ? '' : `<label>顏色</label><input type="color" data-k="color" value="${hex}">`}
      <p class="phint">直接在畫面上拖動，拉右下角的方塊放大。</p>${img ? `<h4>換一張圖</h4><button data-r="up">從電腦選圖</button><div class="rp">${RE.d.pics.map(n => `<button data-pic="${n}" class="${(e.getAttribute('src') || '').endsWith('/' + n) ? 'on' : ''}"><img src="/reelpic/${RE.id}/pic/${n}" loading="lazy"></button>`).join('')}</div>` : ''}<div class="rw end"><button data-r="base">位置還原</button><button data-r="edel">刪掉</button></div>`; return;
  }
  if (c) { B.innerHTML = `<h3>B 畫面 <button data-r="none">返回</button></h3><p>${esc2((RE.d.vids[c.v] || {}).n || '')}</p><label>從影片的第幾秒開始</label><input type="number" data-k="ss" min="0" step="0.5" value="${c.ss.toFixed(1)}"><p class="phint">在下面的時間軸拖動位置和長度。</p><div class="rw end"><button data-r="gdel">刪掉</button></div>`; return; }
  if (g) {
    const f = RE.fr[g.name], L = f && f.ok ? reEls(f.contentDocument) : [];
    B.innerHTML = `<h3>${g.cta ? '結尾引導' : g.full ? '滿版畫面' : '疊在人上的畫面'} <button data-r="none">返回</button></h3><p class="phint">點畫面上的字或圖就能改，也可以從這裡選。</p><div class="re">${L.map((x, i) => `<button data-e="${i + 1}">${x.tagName === 'IMG' ? '<span>圖片</span>' : esc2(x.textContent.trim().slice(0, 18))}</button>`).join('')}</div>
      ${g.cta ? '' : snd(g) + `<div class="rw"><button data-r="copy">複製一張</button><button data-r="gdel">刪掉這張</button></div>`}${ask(g.cta ? '例如：結尾那句話更勾人' : '例如：這張換成更有質感的版面')}`; return;
  }
  B.innerHTML = `<h3>整支設定</h3><label>背景音樂</label><div class="rw"><select data-k="bgm"><option value="">不放音樂</option>${ST.bgm.map(b => `<option value="${esc2(b.p)}" ${b.p === RE.st.bgm ? 'selected' : ''}>${esc2(baseName(b.p))}</option>`).join('')}</select></div><div class="pills2">${[['low', '小聲'], ['mid', '適中'], ['high', '明顯']].map(([k, n]) => `<button data-vol="${k}" class="${RE.st.vol === k ? 'on' : ''}">${n}</button>`).join('')}</div>
    <label>結尾要唸的話（要開著 VoiceStudio 才會配音）</label><input type="text" data-k="say" maxlength="40" value="${esc2(RE.st.say)}">
    <h4>在現在的位置加畫面</h4><div class="re"><button data-r="new">加一張設計的畫面</button></div>${Object.keys(RE.d.vids).length ? `<details><summary>加 B 畫面（插入過的影片）</summary><div class="rp v">${Object.entries(RE.d.vids).map(([k, x]) => `<button data-addv="${k}" title="${esc2(x.n)}"><video muted preload="metadata" src="/reelclip?id=${RE.id}&v=${k}#t=${(x.ss + .5).toFixed(1)}"></video></button>`).join('')}</div></details>` : ''}
    ${ask('例如：開頭更快、整體再熱鬧一點')}<p class="phint">預覽不會顯示調色、美顏和角落的圖示，輸出才有。</p>`;
}
const reTexts = e => { const w = e.ownerDocument.createTreeWalker(e, 4), o = []; while (w.nextNode()) if (w.currentNode.nodeValue.trim()) o.push(w.currentNode); return o; };
function reTL() {
  const T = RE.total + RE.cta, pc = x => (x / T * 100).toFixed(3) + '%', sel = g => RE.sel && (RE.sel.g === g.id && g.id || RE.sel.c === g.id) ? 'on' : '', lb = g => { const d = new DOMParser().parseFromString(RE.html[g.name] || '', 'text/html'); return d.body.textContent.trim().replace(/\s+/g, ' ').slice(0, 20) || '圖片'; };
  $('#reTL').innerHTML = `<div class="ln">${RE.sents.map(s => `<div class="b s" style="left:${pc(s.s)};width:${pc(s.e - s.s)}" title="${esc2(s.text)}">${s.shot ? '鏡頭' : esc2(s.text)}</div>`).join('')}</div><div class="ln">${[...RE.clips.map(c => [c, 'c', 'B 畫面']), ...RE.gfx.map(g => [g, g.full ? 'f' : 'o', lb(g)])].filter(x => !x[0].gone).map(([g, k, n]) => `<div class="b ${k} ${sel(g)}" data-b="${g.id}" style="left:${pc(g.s)};width:${pc(g.e - g.s)}" title="${esc2(n)}"><i class="e l"></i>${esc2(n)}<i class="e r"></i></div>`).join('')}<div class="b f ${RE.sel && RE.sel.name === 'cta' ? 'on' : ''}" data-b="cta" style="left:${pc(RE.total)};width:${pc(RE.cta)}">結尾引導</div></div><div id="rePh" style="left:${pc(RE.t)}"></div>`;
}
$('#reTL').onpointerdown = ev => {
  const box = $('#reTL').getBoundingClientRect(), T = RE.total + RE.cta, tm = m => (m.clientX - box.left) / box.width * T, b = ev.target.closest('[data-b]'); if (RE.play) rePause();
  const scrub = () => { reSeek(tm(ev)); $('#reTL').setPointerCapture(ev.pointerId); $('#reTL').onpointermove = m => reSeek(tm(m)); $('#reTL').onpointerup = () => { $('#reTL').onpointermove = $('#reTL').onpointerup = null; }; };
  if (!b) { RE.sel = null; reSide(); reTL(); return scrub(); } if (b.dataset.b === 'cta') { RE.sel = { g: 0, name: 'cta' }; reSeek(RE.total + 1.5, true); reTL(); setTimeout(reSide, 300); return; }
  const id = +b.dataset.b, g = [...RE.gfx, ...RE.clips].find(x => x.id === id), cl = RE.clips.includes(g), md = ev.target.classList.contains('l') ? 'l' : ev.target.classList.contains('r') ? 'r' : 'm', x0 = tm(ev), s0 = g.s, e0 = g.e; let mv = false; const O = (cl ? RE.clips : RE.gfx).filter(x => x !== g && !x.gone), lo = Math.max(0, ...O.filter(x => x.e <= s0 + .01).map(x => x.e)), hi = Math.min(RE.total, ...O.filter(x => x.s >= e0 - .01).map(x => x.s)), edge = [...RE.sents.map(s => s.s), RE.total], near = x => { const q = edge.find(y => Math.abs(y - x) < 6 / box.width * T); return q ?? x; };
  RE.sel = cl ? { c: id } : { g: id, name: g.name }; $('#reTL').setPointerCapture(ev.pointerId);
  $('#reTL').onpointermove = m => { const d = tm(m) - x0; if (!mv && Math.abs(d) / T * box.width < 3) return; if (!mv) { mv = true; reSnap(); } if (md === 'l') g.s = Math.max(lo, Math.min(near(s0 + d), e0 - .4)); else if (md === 'r') g.e = Math.min(hi, Math.max(near(e0 + d), s0 + .4)); else { const n = Math.max(lo, Math.min(near(s0 + d), hi - (e0 - s0))); g.s = n; g.e = n + e0 - s0; } reTL(); };
  $('#reTL').onpointerup = () => { $('#reTL').onpointermove = $('#reTL').onpointerup = null; if (mv) { Object.assign(g, reBind(g)); reDid(false); } reSeek(Math.min(g.s + Math.min(1.35, (g.e - g.s) * .8), g.e - .05), true); reTL(); reSide(); if (!RE.fr[g.name] || !RE.fr[g.name].ok) setTimeout(() => RE && reSide(), 500); };
};
// 左邊
$('#reL').onclick = e => {
  const q = s => e.target.closest(s), row = q('.rs'), s = row && RE.sents.find(x => x.id === +row.dataset.s); let b;
  if (b = q('[data-w]')) { const k = +b.dataset.w; if (s.on[k] && s.on.filter(Boolean).length === 1) return toast('整句都不要的話，按右邊的刪掉'); reSnap(); s.on[k] = !s.on[k]; s.cur = null; reDid(true); if (!RE.play) reSeek(s.s, true); }
  else if (b = q('[data-r=del]')) { if (RE.sents.length < 2) return toast('至少要留一句'); reSnap(); RE.sents = RE.sents.filter(x => x !== s); reDid(true); toast('刪掉了，Ctrl+Z 可以復原'); }
  else if (b = q('[data-r=add]')) { RE.add = +b.dataset.i; RE.q = ''; reList(); } else if (q('[data-r=addx]')) { RE.add = null; reList(); }
  else if (b = q('[data-ln]')) { const l = RE.d.lines[+b.dataset.ln]; reSnap(); RE.sents.splice(RE.add, 0, { id: ++RE.n, i: l.i, text: l.text, base: l.base, words: l.words, on: l.words.map(() => true), cur: l.base }); RE.add = null; reDid(true); toast('加進來了'); }
  else if (q('[data-r=addsh]')) { const c = +$('#reSc').value, a = +$('#reSs').value, cur = [[c, a, Math.min(a + 1, RE.d.secs[c])]]; reSnap(); RE.sents.splice(RE.add, 0, { id: ++RE.n, i: null, shot: true, mute: true, text: '', base: cur, words: [], on: [], cur }); RE.add = null; reDid(true); toast('加進來了'); }
  else if (q('input,select,label')) return;
  else if (s) reSeek(s.s);
};
$('#reL').addEventListener('change', e => {
  const k = e.target.dataset.sh, row = e.target.closest('.rs'); if (!k || !row) return; const s = RE.sents.find(x => x.id === +row.dataset.s), [c, a, b] = s.cur[0], top = RE.d.secs[c]; reSnap(); const q = +e.target.value;
  if (k === 'm') s.mute = !e.target.checked; else { const a1 = k === 'a' ? Math.max(0, Math.min(q || 0, top - .2)) : a, d = k === 'd' ? Math.max(.2, q || .2) : b - a; s.cur = s.base = [[c, a1, Math.min(top, a1 + d)]]; }
  reDid(true); reSeek(s.s, true);
});
$('#reL').ondragstart = e => { const r = e.target.closest('.rs'); if (!r) return e.preventDefault(); RE.dr = +r.dataset.s; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/x-va', '1'); e.dataTransfer.setDragImage(r, 10, 10); };
$('#reL').ondragover = e => { if (!RE.dr) return; e.preventDefault(); e.stopPropagation(); const r = e.target.closest('.rs'); document.querySelectorAll('#reL .rs').forEach(x => x.classList.remove('up', 'dn')); if (r) { const b = r.getBoundingClientRect(); r.classList.add(e.clientY < b.top + b.height / 2 ? 'up' : 'dn'); } };
$('#reL').ondrop = e => { const r = document.querySelector('#reL .up,#reL .dn'), id = RE.dr; RE.dr = 0; if (!r || !id) return; e.preventDefault(); e.stopPropagation(); const s = RE.sents.find(x => x.id === id), t = RE.sents.find(x => x.id === +r.dataset.s); const up = r.classList.contains('up'); r.classList.remove('up', 'dn'); if (s === t) return; reSnap(); RE.sents = RE.sents.filter(x => x !== s); RE.sents.splice(RE.sents.indexOf(t) + (up ? 0 : 1), 0, s); reDid(true); };
$('#reL').ondragend = () => { if (RE) RE.dr = 0; document.querySelectorAll('#reL .rs').forEach(x => x.classList.remove('up', 'dn')); };
// 右邊
const reCopy = (n, s) => { let k = 1; while (RE.html['c' + k]) k++; const nn = 'c' + k, o = RE.gfx.find(x => x.name === n); RE.html[nn] = RE.html[n]; const nx = Math.min(RE.total, ...RE.gfx.filter(x => !x.gone && x.s > s + .01).map(x => x.s)); let g = reBind({ id: ++RE.n, name: nn, full: o.full, snd: o.snd, s, e: Math.min(nx, s + 2.5) }); RE.gfx.push(g); RE.sel = { g: g.id, name: nn }; reDid(false); reSeek(g.s + Math.min(1.3, (g.e - g.s) * .8), true); setTimeout(() => RE && reSide(), 500); };
const reFree = (s, L) => { const c = L.find(x => !x.gone && x.s <= s + .01 && s < x.e - .01); if (c) s = c.e; const nx = Math.min(RE.total, ...L.filter(x => !x.gone && x.s >= s - .01).map(x => x.s)); return nx - s >= .5 ? s : null; };
$('#reR').onclick = async e => {
  const q = s => e.target.closest(s); let b; const s = RE.sel, el = reEl(), g = s && RE.gfx.find(x => x.id === s.g);
  if (b = q('[data-e]')) { RE.sel = { ...s, el: +b.dataset.e }; if (!reNow() || reNow().name !== s.name) reSeek((g ? g.s : RE.total) + 1.3, true); reSide(); reBoxDraw(); }
  else if (b = q('[data-pic]')) { reSnap(); el.setAttribute('src', 'pic/' + b.dataset.pic); el.removeAttribute('srcset'); reKeep(s.name); reDid(false, true); reSide(); }
  else if (b = q('[data-vol]')) { reSnap(); RE.st.vol = b.dataset.vol; reMusic(); reDid(false); }
  else if (b = q('[data-addv]')) { const t = reFree(RE.t, RE.clips), x = RE.d.vids[b.dataset.addv]; if (t == null) return toast('這裡已經有 B 畫面了'); reSnap(); const c = reBind({ id: ++RE.n, v: b.dataset.addv, ss: x.ss, s: t, e: Math.min(RE.total, t + Math.min(3, x.sec), ...RE.clips.filter(y => !y.gone && y.s > t).map(y => y.s)) }); RE.clips.push(c); RE.sel = { c: c.id }; reDid(false); }
  else if (b = q('[data-r]')) {
    const a = b.dataset.r; if (a === 'new') { const t = reFree(RE.t, RE.gfx), L = RE.gfx.filter(x => !x.gone), o = L.filter(x => x.s <= RE.t).pop() || L[0]; if (!o || t == null) return toast('這裡沒有空位，先把旁邊的畫面縮短'); reSnap(); reCopy(o.name, t); toast('照前一張的版面加好了，點字和圖就能換'); } else if (a === 'none') { RE.sel = null; reSide(); reTL(); reBoxDraw(); } else if (a === 'gsel') { RE.sel = { g: s.g, name: s.name }; reSide(); reBoxDraw(); } else if (a === 'up') { const f = document.createElement('input'), id = RE.id; f.type = 'file'; f.accept = 'image/*'; f.onchange = async () => { if (!f.files[0]) return; toast('放進來…'); const r = await fetch('/api/reel_pic?id=' + id, { method: 'POST', body: f.files[0] }).then(x => x.json()).catch(() => ({ error: '沒有傳成功' })); if (r.error) return toast(r.error); if (!RE || RE.id !== id || reEl() !== el) return; reSnap(); RE.d.pics.unshift(r.name); el.setAttribute('src', 'pic/' + r.name); reKeep(s.name); reDid(false, true); reSide(); }; f.click(); } else if (a === 'hear') playSfx(g.snd, .7);
    else if (a === 'base') { reSnap(); el.style.translate = ''; el.style.scale = ''; reKeep(s.name); reDid(false, true); reSide(); reBoxDraw(); } else if (a === 'edel') { reSnap(); el.remove(); reKeep(s.name); RE.sel = { g: s.g, name: s.name }; reDid(false); }
    else if (a === 'gdel') { reSnap(); RE.gfx = RE.gfx.filter(x => x !== g); RE.clips = RE.clips.filter(x => x.id !== s.c); const v_ = s.c && $(`#reG [data-cl="${s.c}"]`); if (v_) v_.remove(); RE.sel = null; reDid(false); toast('刪掉了，Ctrl+Z 可以復原'); }
    else if (a === 'copy') { const t = reFree(g.e, RE.gfx); if (t == null) return toast('後面沒有空位，先把旁邊的畫面縮短'); reSnap(); reCopy(g.name, t); }
    else if (a === 'ask') { const t = $('#reR [data-k=ask]').value.trim(); if (!t) return toast('先寫想改哪裡'); const id = RE.id, nm = s && s.name; await reClose(); if (RE) return; runClaude('reel', JSON.stringify({ id, say: nm ? `只改「${nm}」那張畫面，其他都不要動：${t}` : t })); }
  }
};
$('#reR').oninput = e => {
  const k = e.target.dataset.k, el = reEl(), s = RE.sel;
  if (e.target.dataset.tx != null) { reSnap('tx' + e.target.dataset.tx); const n = reTexts(el)[+e.target.dataset.tx] || RE.txN; if (n) { RE.txN = n; n.nodeValue = e.target.value || ' '; } reKeep(s.name); reDid(false, true); }
  else if (k === 'size') { reSnap('size'); reBlk(el); el.style.scale = e.target.value / 100; reKeep(s.name); reDid(false, true); } else if (k === 'color') { reSnap('color'); const n = reTexts(el); (n.length ? [...new Set(n.map(x => x.parentElement))] : [el]).forEach(x => x.style.color = e.target.value); reKeep(s.name); reDid(false, true); }
  else if (k === 'sub') { reSnap('sub'); RE.st.fix = { ...RE.st.fix, [s.sub.org]: e.target.value }; RE.subs.forEach(x => { if (x.org === s.sub.org) x.text = e.target.value; }); reDid(false, true); } else if (k === 'say') { reSnap('say'); RE.st.say = e.target.value; reDid(false, true); }
};
$('#reR').onchange = e => { const k = e.target.dataset.k, s = RE.sel; if (k === 'snd') { reSnap(); RE.gfx.find(x => x.id === s.g).snd = e.target.value || null; if (e.target.value) playSfx(e.target.value, .7); reDid(false); } else if (k === 'bgm') { reSnap(); RE.st.bgm = e.target.value; reMusic(); reDid(false); } else if (k === 'ss') { reSnap(); RE.clips.find(x => x.id === s.c).ss = Math.max(0, +e.target.value || 0); reDid(false); } };
$('#reT').oninput = e => { reSnap('title'); RE.st.title = e.target.value; reDid(false, true); };
$('#rlE header').onclick = $('#reM .tr').onclick = async e => {
  const b = e.target.closest('[data-r]'); if (!b) return; const a = b.dataset.r;
  if (a === 'close') reClose(); else if (a === 'play') RE.play ? rePause() : rePlay(); else if (a === 'undo') reBack('hist', 'redo'); else if (a === 'redo') reBack('redo', 'hist');
  else if (a === 'orig') { if (!confirm('還原成 Claude 剪好的樣子？你在這裡改的都會不見。')) return; clearTimeout(RE.sv); const id = RE.id, r = await post2('/api/reel_orig', { id }); if (r.error) return toast(r.error); RE.dirty = false; rePause(); RE = null; reOpen(id); }
  else if (a === 'out') { const s = RE.total + RE.cta; if (s > RE.max + .05 && !confirm(`現在 ${s.toFixed(1)} 秒，超過 ${RE.max} 秒。YouTube Shorts 超過 1 分鐘又有音樂版權聲明會被封鎖。還是要輸出嗎？`)) return; const id = RE.id; rePause(); if (!await reSave(true)) return; await reClose(); await renderShorts([id]); }
};
window.addEventListener('keydown', e => {
  if (!RE || $('#clWait').style.display === 'flex') return; e.stopImmediatePropagation(); const inp = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== 'range', k = e.key.toLowerCase(); if (e.isComposing || e.keyCode === 229) return;
  if (k === 'escape') { e.preventDefault(); if (inp) e.target.blur(); else if (RE.add != null) { RE.add = null; reList(); } else if (RE.sel) { RE.sel = null; reSide(); reTL(); reBoxDraw(); } else reClose(); return; } if (inp) return; const go = f => { e.preventDefault(); f(); };
  if ((e.ctrlKey || e.metaKey) && k === 'z') go(() => e.shiftKey ? reBack('redo', 'hist') : reBack('hist', 'redo')); else if ((e.ctrlKey || e.metaKey) && k === 'y') go(() => reBack('redo', 'hist')); else if (e.ctrlKey || e.metaKey) return; else if (k === ' ') go(() => RE.play ? rePause() : rePlay());
  else if (k === 'arrowleft' || k === 'arrowright') go(() => { const d = k === 'arrowleft' ? -1 : 1, el = reEl(); if (el) { reSnap('nudge'); reBlk(el); const [x, y] = reTr(el); el.style.translate = `${x + d * (e.shiftKey ? 20 : 4)}px ${y}px`; reKeep(RE.sel.name); reDid(false, true); } else reSeek(RE.t + d * (e.shiftKey ? 1 : .1)); });
  else if (k === 'arrowup' || k === 'arrowdown') go(() => { const el = reEl(); if (!el) return; reSnap('nudge'); reBlk(el); const [x, y] = reTr(el); el.style.translate = `${x}px ${y + (k === 'arrowup' ? -1 : 1) * (e.shiftKey ? 20 : 4)}px`; reKeep(RE.sel.name); reDid(false, true); });
  else if (k === 'delete' || k === 'backspace') go(() => { const b = $('#reR [data-r=edel]') || $('#reR [data-r=gdel]'); if (b) b.click(); });
}, true);
window.addEventListener('beforeunload', e => { if (RE && RE.dirty) { reSave(); e.preventDefault(); } });
