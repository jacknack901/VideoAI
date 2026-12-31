// 音效播放：時間軸上的音效照成品的時間準時響，可以好幾個疊在一起。聲音用 sfx.py 整理過的那一份，跟輸出一樣
const SNX = { ctx: null, buf: new Map(), live: new Set(), done: new Set(), on: false, last: 0, from: 0, g: 1, try: null };
function snxCtx() {
  if (!SNX.ctx) { SNX.ctx = new AudioContext({ latencyHint: 'interactive' }); const c = SNX.ctx.createDynamicsCompressor(); c.threshold.value = -3; c.knee.value = 2; c.ratio.value = 12; c.attack.value = .003; c.release.value = .1; c.connect(SNX.ctx.destination); SNX.out = c; }
  if (SNX.ctx.state === 'suspended') SNX.ctx.resume().catch(() => { }); return SNX.ctx;
}
function snxLoad(p) {
  let x = SNX.buf.get(p); if (x) return x.job;
  x = { b: null, lead: 0 }; SNX.buf.set(p, x);
  x.job = fetch('/asset?fx=1&p=' + encodeURIComponent(p)).then(r => { if (!r.ok) throw 0; x.lead = +r.headers.get('X-Lead') || 0; return r.arrayBuffer(); }).then(b => snxCtx().decodeAudioData(b)).then(b => { x.b = b; return x; }).catch(() => { setTimeout(() => SNX.buf.delete(p), 5000); return null; });
  return x.job;
}
function snxStart(x, vol, at = 0, tag = '') {                 // at：AudioContext 的時間，0 是現在
  const c = snxCtx(), s = c.createBufferSource(), g = c.createGain(); s.buffer = x.b; g.gain.value = Math.max(0, vol); s.connect(g); g.connect(SNX.out); s.start(at); const o = { s, g, tag }; SNX.live.add(o); s.onended = () => SNX.live.delete(o); return o;
}
function snxStop(tag) { const c = SNX.ctx; if (!c) return; [...SNX.live].filter(o => tag === undefined || o.tag === tag).forEach(o => { try { o.g.gain.setTargetAtTime(0, c.currentTime, .012); o.s.stop(c.currentTime + .06); } catch (e) { } SNX.live.delete(o); }); }
playSfx = function (p, vol) { snxStop('try'); SNX.try = p; snxLoad(p).then(x => { if (x && SNX.try === p) snxStart(x, vol ?? .8, 0, 'try'); }); };      // 試聽：換一個就停掉上一個
function snxHit(p, vol, tag = 'hit') { snxLoad(p).then(x => { if (x) snxStart(x, vol, 0, tag); }); }                                              // 直接響，不打斷別的
const snxLead = p => (SNX.buf.get(p) || {}).lead || 0;
// 每個音效在成品的第幾秒。落在剪接縫裡的移到緊接著的鏡頭開頭，被剪掉的不響（跟 studio.mark_time 一樣）
function snxAt(m, L) {
  const r = markRaw(m); let best = null;
  for (let i = 0; i < spans.length; i++) { const s = spans[i]; if (s.c !== m.c) continue; if (r >= s.ps - .001 && r <= s.pe + .001) return e2d(cum[i] + r - s.ps, true, L); if (s.ps - r >= 0 && s.ps - r <= .8 && (best === null || s.ps - r < best[0])) best = [s.ps - r, cum[i]]; }
  return best && e2d(best[1], true, L);
}

function snxNow(L) {                                              // 現在播到成品的第幾秒。正在換鏡頭、位置還不準時回 null
  if (INS.now || cur < 0 || !spans[cur]) return INS.now ? nowD(L) : null;
  const s = spans[cur], t = v.currentTime; if (v.seeking || t < s.ps - .12 || t > s.pe + .12) return null;
  const et = cum[cur] + Math.max(0, Math.min(t, s.pe) - s.ps); return e2d(et, false, L) + L.reduce((q, y) => q + (Math.abs(y.et - et) <= .02 && INS.seen.has(y.m.id) ? y.d : 0), 0);
}
function snxTick() {
  requestAnimationFrame(snxTick); if (!spans.length || typeof insList !== 'function') return;
  const on = !v.paused || !!INS.now, S = MARKS.filter(m => m.kind === 'sfx'); if (!on) { if (SNX.on) snxStop('tl'); SNX.on = false; return; }
  if (!S.length) return;
  const raw = mode !== 'edit' || peekEnd !== null, L = insList(), d = raw ? v.currentTime : snxNow(L); if (d === null) return;
  if (!SNX.on || raw !== SNX.raw || d < SNX.last - .25 || d > SNX.last + .7) { snxStop('tl'); SNX.done.clear(); SNX.from = d; } SNX.on = true; SNX.raw = raw; SNX.last = d;
  const c = snxCtx(), lag = c.outputLatency || c.baseLatency || 0, rate = v.playbackRate || 1;
  for (const m of S) {
    const x = SNX.buf.get(m.p); if (!x) { snxLoad(m.p); continue; } if (!x.b || SNX.done.has(m.id)) continue;
    const at = raw ? markRaw(m) : snxAt(m, L); if (at === null) continue; if (at < SNX.from - .06) { SNX.done.add(m.id); continue; }
    const wait = (at - x.lead - d) / rate - lag; if (wait > .15) continue; SNX.done.add(m.id); if (wait < -.4) continue;
    snxStart(x, (m.vol ?? .8) * SNX.g, wait > 0 ? c.currentTime + wait : 0, 'tl');
  }
}
requestAnimationFrame(snxTick);
setInterval(() => { MARKS.forEach(m => { if (m.kind === 'sfx' && m.p) snxLoad(m.p); }); }, 1500);                                               // 先載好，第一次播才不會慢
document.addEventListener('pointerdown', () => snxCtx(), true); document.addEventListener('keydown', () => snxCtx(), true);                     // 瀏覽器要先有動作才能出聲音
(async () => { for (let i = 0; i < 40; i++) { const r = await fetch('/api/fx').then(r => r.json()).catch(() => null); if (r && r.g) SNX.g = r.g; if (r && r.g && !r.busy) { if (i) SOUNDS = await fetch('/api/sounds').then(r => r.json()).catch(() => SOUNDS); break; } await new Promise(q => setTimeout(q, 3000)); } })();

// ---------------------------------------------------------------- 接好的人聲
// 主影片每一刀都要跳到原片的別處，聲音會斷 0.1～0.3 秒。所以聲音改播伺服器接好的一整條（跟輸出一樣），主影片靜音、畫面跟著聲音走。
// 還沒做好（剛剪完）、看原始素材、試聽單句的時候，用主影片自己的聲音
window.JV = { el: new Audio(), sig: '', want: '', busy: false, lat: .08, exp: -1, t0: 0, sync: true }; JV.el.preload = 'auto';
const jvSig = () => spans.map(s => [s.c, s.s, s.e].join('_')).join() + '|' + JSON.stringify(MUTES);
async function jvMake() {
  if (window.VA_EYE || JV.busy || stale || !spans.length) return; const g = jvSig(); if (g === JV.sig || g === JV.bad) return; if (g !== JV.want) { JV.want = g; return; }      // 停手一下再做，不要每剪一刀就做一次
  JV.busy = true; try { const r = await post2('/api/voicecut', { spans: spans.map(s => [s.c, s.s, s.e]), mute: MUTES }); if (r.k) { JV.el.pause(); JV.el.src = '/voicecut?k=' + r.k; JV.sig = g; JV.sync = true; } else JV.bad = g; } catch (e) { JV.bad = g; } JV.busy = false;
}
setInterval(jvMake, 500);
let jvLast = null, jvOk = false;
const jvReady = () => { if (jvLast !== spans || !jvOk) { jvLast = spans; jvOk = !!JV.sig && JV.sig === jvSig(); } return jvOk && !stale && JV.el.readyState >= 2 && !JV.el.error; };
v.addEventListener('seeking', () => { if (Math.abs(v.currentTime - JV.exp) > .02) { JV.sync = true; JV.el.pause(); } });      // 使用者自己移動播放頭
v.addEventListener('seeked', () => { if (JV.t0) { JV.lat = JV.lat * .7 + .3 * Math.max(.02, Math.min(.25, (performance.now() - JV.t0) / 1000)); JV.t0 = 0; } });
v.addEventListener('pause', () => { JV.el.pause(); if (v.playbackRate !== 1) v.playbackRate = 1; });
function jvTick(t, now) {
  const ok = mode === 'edit' && spans.length > 0 && jvReady() && peekEnd === null; if (v.muted !== ok) v.muted = ok; if (!ok) { if (!JV.el.paused) JV.el.pause(); if (!v.paused && v.playbackRate !== 1) v.playbackRate = 1; JV.sync = true; return false; }
  if (v.paused || INS.now) { if (!JV.el.paused) JV.el.pause(); JV.sync = true; return false; }
  const a = JV.el, go = x => { JV.exp = Math.min(x + JV.lat, spans[cur].pe - .02); JV.t0 = performance.now(); v.currentTime = JV.exp; JV.at = performance.now(); };
  if (JV.sync || a.paused && !a.ended || cur < 0 || cur >= spans.length) {
    if (v.seeking) return true; if (cur < 0 || t < spans[cur].ps - .05 || t > spans[cur].pe + .12) cur = findSpan(t); if (cur < 0) return false;
    if (t < spans[cur].ps - .03) { JV.exp = v.currentTime = spans[cur].ps; return true; }
    const e = cum[cur] + Math.max(0, Math.min(t, spans[cur].pe) - spans[cur].ps); if (Math.abs(a.currentTime - e) > .01) a.currentTime = e; JV.sync = false; JV.at = performance.now(); a.play().catch(() => { JV.sync = true; }); return true;
  }
  if (a.seeking) return true; const n = a.currentTime, end = cum[cur] + spans[cur].e - spans[cur].s;
  if (n >= end - .012 || a.ended) {
    if (window.insHit && insHit(end)) { a.pause(); return true; }
    if (cur + 1 >= spans.length) { a.pause(); v.pause(); JV.sync = true; return true; }
    cur++; while (cur + 1 < spans.length && n >= cum[cur + 1]) cur++;
    const x = spans[cur].ps + Math.max(0, n - cum[cur]); if (Math.abs(x - t) > .06) go(x); return true;
  }
  if (!v.seeking) {                                            // 畫面比聲音慢或快一點點：用播放速度追，差太多才跳
    const x = spans[cur].ps + n - cum[cur], d = x - t; if (Math.abs(d) > .35 && performance.now() - (JV.at || 0) > 400) go(x);
    else { const r = Math.abs(d) < .025 ? 1 : 1 + Math.max(-.15, Math.min(.15, d)); if (Math.abs(v.playbackRate - r) > .01) v.playbackRate = r; }
  }
  return true;
}
window.jvTick = jvTick;
