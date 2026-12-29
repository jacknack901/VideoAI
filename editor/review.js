// 檢查剪接：剪掉的、可能還要剪的，一個一個很快看過去（資料在 review.py）。開頭預告也在這裡（teaser.py）
let RV = null, rvI = -1, rvF = LS.get('rvf', 'ask'), rvStop = null;
{ const g = GROUPS.find(x => x.id === 'caps'); g.t.push(['review', '檢查剪接']);
  const p = document.createElement('div'); p.id = 'rvPane'; p.className = 'pane'; p.style.display = 'none'; $('#studioPane').after(p); }
const _openTabRv = openTab; openTab = function (t) { _openTabRv(t); const on = t === 'review'; $('#rvPane').style.display = on ? 'block' : 'none'; if (on) { $('#studioPane').style.display = 'none'; rvLoad(); } else rvStop = null; };
const rvKept = x => x.side === 'gap' ? !inR(cuts, x.c, (x.s + x.e) / 2) : x.ws.some(([p, k]) => keep[p] && keep[p][k]);
const rvAsk = x => !x.ok && (x.side !== 'cut' || x.score >= .6), rvList = () => !RV ? [] : RV.items.filter(x => rvF === 'all' ? true : rvF === 'cut' ? x.side === 'cut' : rvF === 'more' ? x.side !== 'cut' : x.hold || rvAsk(x));
async function rvLoad() {
  await rvQ; await save(false, true); const r = await post2('/api/review', {}); if (r.error) { $('#rvPane').innerHTML = `<p class="warn">${esc2(r.error)}</p>`; return; }
  const hold = RV && RV.items.filter(x => x.hold).map(x => x.key); RV = r; if (hold) RV.items.forEach(x => { if (hold.includes(x.key)) x.hold = 1; }); rvI = -1; rvDraw(); const L = rvList(), i = L.findIndex(x => !x.ok); if (L.length) rvPick(i < 0 ? 0 : i, false);
}
function rvDraw() {
  const L = rvList(), n = RV.items.filter(rvAsk).length, F = [['ask', `要你看的 ${n}`], ['cut', `剪掉的 ${RV.items.filter(x => x.side === 'cut').length}`], ['more', `可能還要剪 ${RV.items.filter(x => x.side !== 'cut').length}`], ['all', '全部']];
  $('#pSub').textContent = '';
  $('#rvPane').innerHTML = `<div class="pills2 rvf">${F.map(([k, t]) => `<button data-f="${k}" class="${k === rvF ? 'on' : ''}">${t}</button>`).join('')}</div>
    <p class="rvk"><kbd>↓</kbd><kbd>↑</kbd>換一個　<kbd>空白</kbd>聽這段　<kbd>←</kbd>剪掉　<kbd>→</kbd>保留　<kbd>Enter</kbd>沒問題</p>
    ${L.length ? L.map((x, i) => { const on = rvKept(x); return `<div class="rv ${x.ok ? 'ok' : ''} ${i === rvI ? 'on' : ''} ${on ? 'k' : 'd'}" data-i="${i}"><div class="rvt"><span class="ct">${fmt(offsets[x.c] + x.s)}</span><b>${on ? '保留' : '已剪掉'}</b><span class="rvw">${esc2(x.why)}</span></div>
      <div class="rvx"><i>${esc2(x.a)}</i><u>${esc2(x.text)}</u><i>${esc2(x.b)}</i></div>${x.note ? `<div class="rvn">留著的是：「${esc2(x.note.slice(0, 40))}」</div>` : ''}
      <div class="rvb"><button data-a="play">聽這段</button><button data-a="after">聽剪完</button><span style="flex:1"></span><button data-a="cut" class="${on ? '' : 'on'}">剪掉</button><button data-a="keep" class="${on ? 'on' : ''}">保留</button></div></div>`; }).join('')
      : `<div class="rve"><b>${rvF === 'ask' ? '都看完了' : '沒有東西'}</b><p>${rvF === 'ask' ? '剪接沒有需要你決定的地方。想再看一次就按上面的「剪掉的」。' : ''}</p></div>`}
    ${rvF !== 'ask' && L.some(x => !x.ok) ? '<button id="rvAll" style="width:100%">這一頁都沒問題</button>' : ''}
    <p class="dimt">你在這裡救回和剪掉的，下一支影片粗剪時 Claude 會照著學。${RV.learned ? `目前學了 ${RV.learned} 個例子。` : ''}</p>`;
}
function rvPick(i, play = true) {
  const L = rvList(); if (!L.length) return; rvI = Math.max(0, Math.min(L.length - 1, i)); document.querySelectorAll('.rv').forEach((e, k) => e.classList.toggle('on', k === rvI));
  const e = document.querySelectorAll('.rv')[rvI], x = L[rvI]; if (e) e.scrollIntoView({ block: 'nearest' }); if (play) rvPlay(x); else { v.pause(); seekRaw(offsets[x.c] + x.s); }
}
function rvPlay(x) { rvStop = null; const o = offsets[x.c]; v.currentTime = Math.max(o, o + x.s - .7); peekEnd = o + x.e + .6; v.play().catch(() => { }); }      // 連剪掉的一起聽
function rvAfter(x) { peekEnd = null; const et = rawToEdit(offsets[x.c] + (rvKept(x) ? x.s : Math.max(0, x.s - .05))); seekRaw(editToRaw(Math.max(0, et - 1.6))); rvStop = Math.min(editLen, et + (rvKept(x) ? x.e - x.s : 0) + 1.6); v.play().catch(() => { }); }      // 聽剪完接起來順不順
v.addEventListener('timeupdate', () => { if (rvStop !== null && CUR === 'review' && !v.paused && rawToEdit(v.currentTime) >= rvStop) { rvStop = null; v.pause(); } });
async function rvSet(x, on) {
  if (rvKept(x) === on) return; push();
  if (x.side === 'gap') cuts = on ? subR(cuts, x.c, x.s, x.e) : addR(cuts, x.c, x.s, x.e);
  else { x.ws.forEach(([p, k]) => { if (keep[p]) keep[p][k] = on ? 1 : 0; }); if (on) cuts = subR(cuts, x.c, x.s - .08, x.e + .12); }
  paint(); refreshSpans(); tlSig = '';
}
let rvQ = Promise.resolve();                         // 一個存完再存下一個，按很快才不會互相蓋掉
const rvOk = L => { L.forEach(x => { x.ok = true; x.hold = 1; }); const keys = L.map(x => x.key); rvQ = rvQ.then(() => post2('/api/review', { keys })).catch(() => { }); };
async function rvDo(a) {
  const L = rvList(), x = L[rvI]; if (!x) return;
  if (a === 'play') return rvPlay(x); if (a === 'after') return rvAfter(x);
  if (a === 'cut' || a === 'keep') await rvSet(x, a === 'keep');
  rvOk([x]); const nx = L.findIndex((y, i) => i > rvI && !y.ok); rvDraw();
  if (nx >= 0) rvPick(nx); else { v.pause(); if (!RV.items.some(rvAsk)) { RV.items.forEach(y => y.hold = 0); rvI = -1; rvDraw(); toast('都看完了，剪接的習慣記下來了'); } else document.querySelectorAll('.rv')[rvI]?.classList.add('on'); }
}
$('#rvPane').addEventListener('click', e => {
  const f = e.target.closest('[data-f]'); if (f) { rvF = f.dataset.f; LS.set('rvf', rvF); RV.items.forEach(x => x.hold = 0); rvI = -1; rvDraw(); return rvPick(0, false); }
  if (e.target.id === 'rvAll') { rvOk(rvList()); return rvDraw(); }
  const d = e.target.closest('.rv'); if (!d) return; const i = +d.dataset.i, b = e.target.closest('[data-a]'); if (!b) return rvPick(i); rvI = i; document.querySelectorAll('.rv').forEach((q, k) => q.classList.toggle('on', k === i)); rvDo(b.dataset.a);
});
window.addEventListener('keydown', e => {
  if (CUR !== 'review' || e.ctrlKey || e.metaKey || e.altKey || e.isComposing || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || !RV || ['#expDlg', '#clWait', '#keys', '#insDlg'].some(q => $(q) && getComputedStyle($(q)).display !== 'none')) return;
  const a = { ArrowDown: () => rvPick(rvI + 1), ArrowUp: () => rvPick(rvI - 1), ArrowLeft: () => rvDo('cut'), ArrowRight: () => rvDo('keep'), Enter: () => rvDo('ok'), ' ': () => v.paused ? rvDo('play') : (rvStop = null, v.pause()) }[e.key]; if (!a) return;
  e.preventDefault(); e.stopImmediatePropagation(); a();
}, true);

// ---------- AI 分頁：快速或慢工、檢查剪接、開頭預告 ----------
let TZ = null;
const _renderClaudeRv = renderClaude; renderClaude = function (no) {
  _renderClaudeRv(no); const b = $('#clBox .aibig'); if (!b || $('#rvGo')) return;
  ($('#styWrap') || b).insertAdjacentHTML('beforebegin', `<div class="spd"><span class="seg"><button data-sp="fast" class="${CL.st.speed === 'deep' ? '' : 'on'}">快速</button><button data-sp="deep" class="${CL.st.speed === 'deep' ? 'on' : ''}">慢慢做</button></span><small>${CL.st.speed === 'deep' ? '自己試、自己看、改到好，一次 3～15 分鐘，用量多很多' : '一次想好、看一次成果、修一次，都是真的 Claude'}</small></div>`);
  b.insertAdjacentHTML('afterbegin', `<button id="rvGo">${ic('blade')}<b>檢查剪接</b><small>剪錯的救回來，沒剪乾淨的剪掉</small></button><button id="tzGo">${ic('play')}<b>開頭預告</b><small>挑最強的幾句放最前面</small></button>`);
  b.insertAdjacentHTML('afterend', '<div id="tzBox"></div>');
  $('#rvGo').onclick = () => openTab('review'); $('#tzGo').onclick = () => runClaude('teaser');
  document.querySelectorAll('.spd [data-sp]').forEach(x => x.onclick = async () => { CL.st = { ...CL.st, ...await post2('/api/claude_set', { speed: x.dataset.sp }) }; renderClaude(true); });
  tzDraw();
};
async function tzDraw() {
  if (!TZ) TZ = await post2('/api/teaser', {}).catch(() => null); const b = $('#tzBox'); if (!b || !TZ || !(TZ.plans || []).length) return;
  b.innerHTML = `<h4>開頭預告</h4>${TZ.plans.map((p, i) => `<div class="tzp ${TZ.on === i ? 'on' : ''}" data-tz="${i}"><div><b>${esc2(p.name)}</b><span>${p.score} 分　${p.sec} 秒</span></div><small>${esc2(p.why)}</small><p>${p.clips.map(c => esc2(c.text)).join('<br>')}</p></div>`).join('')}<div class="cr">${TZ.on >= 0 ? '<button data-tz="off">拿掉預告</button>' : ''}<span class="dimt">分數是 Claude 照留住觀眾的程度打的，不是保證。</span></div>`;
  b.querySelectorAll('[data-tz]').forEach(x => x.onclick = async () => { const i = x.dataset.tz; if (+i === TZ.on) return; b.style.opacity = .5; await save(false, true); clearTimeout(saveTimer); const r = await post2('/api/teaser', i === 'off' ? { off: 1 } : { i: +i }); b.style.opacity = ''; if (r.error) return toast(r.error); dirty = false; sessionStorage.setItem('va_msg', i === 'off' ? '預告拿掉了' : '換好了'); sessionStorage.setItem('va_tab', 'ai'); location.reload(); });
}
{ const t = sessionStorage.getItem('va_tab'); if (t) { sessionStorage.removeItem('va_tab'); setTimeout(() => openTab(t), 300); } }
