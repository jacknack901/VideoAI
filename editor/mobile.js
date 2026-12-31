// 手機版面：最後載入。跟電腦版同一頁、同一套剪接和存檔，只是把東西重新排過（樣式在 mobile.css，都以 .mob 開頭）。
// 四個分頁 MV：txt 剪片（一行一句）、cl Claude、tl 時間軸、more 更多；panel 是從「更多」打開的那一塊（原本左邊的分頁）
(() => {
  const touch = matchMedia('(pointer: coarse)').matches, ask = new URLSearchParams(location.search).get('m'); if (ask !== null) LS.set('mob', ask === '' ? null : +ask);
  const want = () => { const s = LS.get('mob', null); return s === 0 ? false : s === 1 || touch && (innerWidth <= 900 || innerHeight <= 500); };
  if (!want() || window.VA_EYE) return;
  const H = document.documentElement, app = $('#app'); H.classList.add('mob'); window.MOB = true;
  document.head.insertAdjacentHTML('beforeend', '<link rel="stylesheet" href="/mobile.css">');
  Object.assign(IC, { m5b: '<path d="M4 12a8 8 0 1 0 2.6-5.9"/><path d="M4 4v4.5h4.5"/>', m5f: '<path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 4v4.5h-4.5"/>', mCl: '<path d="M4 5h16v11H10l-4 4v-4H4z"/>', mTl: '<path d="M4 7h10M4 12h16M8 17h8"/>', mMo: '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>', mPl: '<path d="M7 5l12 7-12 7z" fill="currentColor"/>', mPa: '<path d="M8 5v14M16 5v14" stroke-width="3"/>', mEd: '<path d="M4 20h4L19 9l-4-4L4 16z"/>', mWd: '<path d="M4 8h16M4 16h9"/><path d="M15 13l5 6M20 13l-5 6"/>' });

  // ---------- 骨架
  const add = (id, html, tag = 'div') => { const e = document.createElement(tag); e.id = id; e.innerHTML = html; return e; };
  const bar = add('mBar', `<input id="mSeek" type="range" min="0" max="1" step="0.05" value="0" aria-label="播放位置"><span id="mClock"></span><div class="c"><button data-j="-5" aria-label="往回 5 秒">${ic('m5b')}</button><button id="mPlay" aria-label="播放或暫停">${ic('mPl')}</button><button data-j="5" aria-label="往前 5 秒">${ic('m5f')}</button></div><button id="mRawB">看原片</button>`);
  const txt = add('mTxt', '<div id="mTop"><input type="text" id="mQ" placeholder="搜尋字幕" enterkeyhint="search"><button id="mPkB">選多行</button></div><div id="mL"></div>');
  const more = add('mMore', ''), pk = add('mPk', '<button data-p="x">取消</button><button data-p="all">全選</button><button class="del" data-p="cut">剪掉</button>');
  const nav = add('mNav', [['txt', '剪片', 'cut'], ['cl', 'Claude', 'mCl'], ['tl', '時間軸', 'mTl'], ['more', '更多', 'mMo']].map(([k, n, i]) => `<button data-mv="${k}">${ic(i)}${n}</button>`).join(''), 'nav');
  $('#left').after(bar, txt, more, pk); app.after(nav); document.body.append(add('mSh', '<div></div>'));
  $('#insp').insertAdjacentHTML('beforebegin', '<div class="mtip">左右滑動看整支影片，點一下選取，兩指縮放。選到的字卡、素材、音效可以按住拖動，兩邊的黃條拉長短。</div>');
  document.querySelector('.phead').insertAdjacentHTML('afterbegin', '<button id="mBk" aria-label="回到更多">‹</button>'); const back = document.querySelector('header .back'); back.removeAttribute('target'); $('#bExport').textContent = '輸出'; v.playsInline = true; v.setAttribute('playsinline', '');

  let MV = '';
  const show = k => { MV = k; H.dataset.mv = k; nav.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.mv === k || k === 'panel' && b.dataset.mv === 'more')); };
  function go(k) {
    if (k === 'txt') { quiet = true; goSub('caps:text'); quiet = false; show(k); draw(); follow(true); } else if (k === 'cl') { sideTab('cl', true); show(k); $('#sideCl .scl').scrollTop = 1e6; }
    else if (k === 'tl') { show(k); sideTab('set', true); tlSig = ''; setTimeout(() => { fit(); if (PPS < 8) setZoom(24); tls.scrollLeft = nowD() * PPS - tls.clientWidth / 2; tlSig = ''; }, 30); } else { if (k === 'more') drawMore(); show(k); }
    fit();
  }
  nav.onclick = e => { const b = e.target.closest('[data-mv]'); if (b) go(b.dataset.mv); };
  $('#mBk').onclick = () => go('more');
  const fit = () => { H.classList.toggle('tall', v.videoHeight > v.videoWidth); dispatchEvent(new Event('resize')); }; v.addEventListener('loadedmetadata', fit);
  // 別的地方打開分頁（例如「去看」、素材找到了）就換到那一塊
  let quiet = false; const _open = openTab; openTab = function (t) { _open(t); if (!quiet && MV && !(t === 'caps' && MV === 'txt')) { show('panel'); $('#panel').scrollTop = 0; } };

  // 打字時鍵盤會蓋住下半部：畫面高度跟著縮，影片變小
  const vv = window.visualViewport, size = () => { if (!vv) return; H.style.setProperty('--mh', vv.height + 'px'); const kb = vv.height < Math.max(innerHeight, size.h || 0) * .78 && /^(INPUT|TEXTAREA)$/.test((document.activeElement || {}).tagName); if (vv.scale === 1 && !kb) size.h = innerHeight; if (H.classList.contains('kb') !== kb) { H.classList.toggle('kb', kb); setTimeout(fit, 60); } scrollTo(0, 0); };
  if (vv) { vv.addEventListener('resize', size); vv.addEventListener('scroll', () => scrollTo(0, 0)); size(); }
  addEventListener('orientationchange', () => { size.h = 0; setTimeout(() => { size(); fit(); }, 250); });

  // ---------- 小視窗
  const sh = $('#mSh'); let shX = null; const open = (html, onX) => { sh.firstChild.innerHTML = html; sh.classList.add('on'); shX = onX || null; }, shut = async ok => { const f = shX; shX = null; sh.classList.remove('on'); document.activeElement && document.activeElement.blur(); if (f && ok !== false) await f(); };
  sh.addEventListener('click', e => { if (e.target === sh) shut(); });
  const _toast = toast; toast = m => _toast(String(m).replace(/[，。]?\s*(按 )?Ctrl\+Z 復原/, '，按上面的箭頭可以復原').replace(/按 ?Ctrl\+V/, '再貼上'));

  // ---------- 播放列
  const seek = $('#mSeek'); let drag_ = false, shown = '';
  $('#mPlay').onclick = () => playPause(); bar.querySelectorAll('[data-j]').forEach(b => b.onclick = () => { const p = !v.paused || INS.now, t = Math.max(0, Math.min(outLen() - .05, nowD() + +b.dataset.j)); if (mode === 'edit') seekD(t); else seekRaw(Math.max(0, v.currentTime + +b.dataset.j)); if (p) v.play(); });
  seek.addEventListener('input', () => { if (!drag_) { drag_ = true; seek.was = !v.paused; v.pause(); if (INS.now) stopIns(); } mode === 'edit' ? seekD(+seek.value) : seekRaw(+seek.value); }); seek.addEventListener('change', () => { drag_ = false; if (seek.was) v.play(); follow(true); });
  $('#mRawB').onclick = () => { setMode(mode === 'edit' ? 'raw' : 'edit'); $('#mRawB').textContent = mode === 'edit' ? '看原片' : '看剪後'; toast(mode === 'edit' ? '播剪好的' : '播原片，剪掉的也會出來'); };
  setInterval(() => {
    const on = !v.paused || !!INS.now, L = mode === 'edit' ? outLen() : rawTotal, t = mode === 'edit' ? nowD() : v.currentTime, s = `${on}|${fmt(t)}|${L.toFixed(1)}`; if (!drag_ && L) { if (+seek.max !== L) seek.max = L; if (on || Math.abs(seek.value - t) > .1) seek.value = t; }
    if (s !== shown) { shown = s; $('#mClock').textContent = `${fmt(t)} / ${fmt(L)}`; $('#mPlay').innerHTML = ic(on ? 'mPa' : 'mPl'); } if (MV === 'txt' && SUBS.lines && SUBS.lines !== dFor) soon(); mark();
  }, 200);

  // ---------- 剪片：一行一句。點一下跳過去、打開四個按鈕
  let SEL_ = null, PICK = null, rows = [], touchT = 0, nowI = -1, dt_ = 0, dFor = null;
  const all = () => (SUBS.lines || []).filter(l => l.w0), at = l => offsets[l.c] + l.s, dead = i => (!keep[words[i].id][words[i].k] || inCut(words[i])) && wText(words[i]) !== '';
  const soon = () => { clearTimeout(dt_); dt_ = setTimeout(draw, 40); };
  function draw() {
    if (MV !== 'txt' || !words.length) return; const L = all(), st = L.map(l => wIndex(l.w0)), h = []; rows = L; dFor = SUBS.lines; nowI = -1;
    const gap = (a, b) => { const g = []; for (let i = a; i < b; i++) if (dead(i)) g.push(i); if (g.length) h.push(`<div class="mg" data-a="${g[0]}" data-b="${g[g.length - 1]}"><span>${esc2(g.map(i => wText(words[i])).join('').slice(0, 40))}</span><button data-g="p">聽</button><button data-g="r">還原</button></div>`); };
    if (L.length && st[0]) gap(0, st[0]);
    L.forEach((l, n) => { const on = SEL_ === l.w0 && !PICK; h.push(`<div class="ml${on ? ' on' : ''}${l.key ? ' key' : ''}${l.hide ? ' hid' : ''}${PICK && PICK.has(l.w0) ? ' sel' : ''}" data-w="${l.w0}"><time>${fmt(rawToEdit(at(l)))}</time><p>${esc2(l.text)}${l.card ? '<small>字卡</small>' : l.hide ? '<small>不顯示</small>' : ''}</p>${on ? `<div class="ac"><button data-x="play">${ic('mPl')}播這句</button><button data-x="edit">${ic('mEd')}改字</button><button data-x="word">${ic('mWd')}剪幾個字</button><button data-x="cut" class="del">${ic('cut')}剪掉</button></div>` : ''}</div>`); gap(st[n], n + 1 < L.length ? st[n + 1] : words.length); });
    const box = $('#mL'), y = txt.scrollTop; box.innerHTML = h.join('') || '<div class="mtip">還沒有字幕。</div>'; txt.scrollTop = y; txt.classList.toggle('mpick', !!PICK); if (PICK) pk.querySelector('.del').textContent = PICK.size ? `剪掉 ${PICK.size} 行` : '點選要剪的行'; mark();
  }
  function mark() {                                          // 正在播的那一行
    if (MV !== 'txt' || !rows.length) return; const t = INS.now && INS.now.vt != null ? INS.now.vt : v.currentTime; let i = nowI; const hit = l => l && t >= at(l) - .05 && t < offsets[l.c] + l.e + .05;
    if (!hit(rows[i])) i = rows.findIndex(hit); if (i === nowI || i < 0) return; const E = $('#mL').querySelectorAll('.ml'); if (E[nowI]) E[nowI].classList.remove('now'); nowI = i; if (E[i]) E[i].classList.add('now'); if (!v.paused) follow();
  }
  const follow = force => { if (!force && performance.now() - touchT < 4000 || PICK) return; const e = $('#mL').querySelectorAll('.ml')[nowI]; if (e) { const r = e.getBoundingClientRect(), b = txt.getBoundingClientRect(); if (force || r.top < b.top + 60 || r.bottom > b.bottom - 40) e.scrollIntoView({ block: 'center', behavior: force ? 'auto' : 'smooth' }); } };
  txt.addEventListener('touchmove', () => { touchT = performance.now(); }, { passive: true });
  const _ls = loadSubs; loadSubs = async function () { await _ls(); soon(); }; const _rs = refreshSpans; refreshSpans = async function () { await _rs(); soon(); }; const _pt = paint; paint = function () { _pt(); soon(); };
  $('#mL').addEventListener('click', async e => {
    touchT = performance.now(); const g = e.target.closest('.mg'); if (g) { const b = e.target.closest('[data-g]'); if (!b) return; const a = +g.dataset.a, z = +g.dataset.b, W = words.slice(a, z + 1).filter((_, i) => dead(a + i)); if (b.dataset.g === 'r') return restoreWords(W); const x = W[0], y = W[W.length - 1]; v.currentTime = offsets[x.c] + x.s - .1; peekEnd = offsets[y.c] + y.e + .1; v.play(); return; }
    const r = e.target.closest('.ml'); if (!r) return; const w0 = r.dataset.w, l = lineOf(w0); if (!l) return;
    if (PICK) { PICK.has(w0) ? PICK.delete(w0) : PICK.add(w0); r.classList.toggle('sel'); pk.querySelector('.del').textContent = PICK.size ? `剪掉 ${PICK.size} 行` : '點選要剪的行'; return; }
    const b = e.target.closest('[data-x]'); if (!b) { if (e.target.closest('.ac')) return; const same = SEL_ === w0; SEL_ = same ? null : w0; if (INS.now) stopIns(); if (!same) { v.pause(); if (mode !== 'edit') $('#mRawB').click(); seekRaw(at(l) + .02); } draw(); return; }
    const x = b.dataset.x; if (x === 'play') { seekRaw(at(l) + .01); v.play(); } else if (x === 'cut') { SEL_ = null; dropWords(lineWords(l)); } else if (x === 'edit') edit(l); else cutWords(l);
  });
  $('#mPkB').onclick = () => { PICK = PICK ? null : new Set(); $('#mPkB').textContent = PICK ? '取消' : '選多行'; draw(); };
  pk.onclick = e => { const b = e.target.closest('[data-p]'); if (!b) return; if (b.dataset.p === 'all') { PICK = PICK.size === rows.length ? new Set() : new Set(rows.map(l => l.w0)); return draw(); } const S = PICK; if (b.dataset.p === 'cut') { if (!S.size) return; if (S.size === rows.length && !confirm('這樣會把整支都剪掉，確定嗎？')) return; dropWords(rows.filter(l => S.has(l.w0)).flatMap(lineWords)); } $('#mPkB').click(); };
  let qi = -1, ql = ''; $('#mQ').addEventListener('keydown', e => { if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return; e.preventDefault(); const q = e.target.value.trim(); if (!q) return; const L = rows.filter(l => l.text.toLowerCase().includes(q.toLowerCase())); if (!L.length) return toast('找不到'); if (q !== ql) { ql = q; qi = -1; } qi = (qi + 1) % L.length; e.target.blur(); SEL_ = L[qi].w0; v.pause(); seekRaw(at(L[qi]) + .02); draw(); const r = $('#mL').querySelector('.ml.on'); if (r) r.scrollIntoView({ block: 'center' }); toast(`${qi + 1} / ${L.length}，再按一次找下一個`); });

  // 改字：跟電腦版同一個存法（saveCap 讀字幕清單那一格）
  const cell = l => { if (CUR !== 'caps' || CAPMODE !== 'text') { quiet = true; goSub('caps:text'); quiet = false; } renderCaps(); const e = lineEl(l.w0); return e && e.querySelector('input'); };
  function edit(l) {
    v.pause(); const inp = cell(l); if (!inp) return toast('字幕還在更新，等一下再試'); const w0 = l.w0; let done = false;
    const put = () => { const T = $('#mE'), x = cell(lineOf(w0) || l); if (T && x) { x.value = T.value.replace(/\s*\n\s*/g, ' '); const c = lineOf(w0); if (c) c.text = x.value; } }, keepIt = async () => { if (done) return; done = true; put(); await saveCap(w0); draw(); };
    open(`<h3>改字幕</h3><textarea id="mE" rows="2">${esc2(l.text)}</textarea><div class="rw2"><button data-e="split">從游標分成兩行</button><button data-e="merge">併到上一行</button><button data-e="key" class="${l.key ? 'on2' : ''}">重點黃字${l.key ? '：開' : ''}</button><button data-e="hide" class="${l.hide ? 'on2' : ''}">${l.hide ? '顯示這行' : '不顯示這行'}</button><button data-e="card">改成字卡</button><button data-e="img">放圖片</button></div><div class="rw2 end"><button data-e="no">取消</button><button class="primary" data-e="ok">存好</button></div>`, keepIt);
    const T = $('#mE'); T.focus(); T.setSelectionRange(T.value.length, T.value.length); let p = T.value.length; T.addEventListener('blur', () => { p = T.selectionStart; });
    sh.firstChild.onclick = async e => {
      const b = e.target.closest('[data-e]'); if (!b) return; const k = b.dataset.e; if (document.activeElement === T) p = T.selectionStart; if (k === 'no') { done = true; return shut(false); } if (k === 'ok') return shut();
      put(); done = true; await shut(false); const c = () => lineOf(w0); if (k === 'split') await splitCap(w0, p); else if (k === 'merge') { const q = prevLine(c()); if (!q) toast('已經是第一行了'); else { await mergeCap(q, c()); SEL_ = q.w0; } } else { await saveCap(w0); if (k === 'key') await setKey(c(), !c().key); else if (k === 'hide') await setHide(c(), !c().hide); else pickLine(c(), k); } draw();
    };
  }
  // 剪幾個字：點字或用手指滑過去
  function cutWords(l) {
    v.pause(); const L = all(), n = L.findIndex(x => x.w0 === l.w0), a = wIndex(l.w0), z = n + 1 < L.length ? wIndex(L[n + 1].w0) : words.length, I = []; for (let i = a; i < z; i++) if (wText(words[i]) !== '') I.push(i); const off = new Map(I.map(i => [i, dead(i)])), was = new Map(off);
    open(`<h3>剪幾個字</h3><p>點一下或滑過去就剪掉，影片會跟著剪。紅色是剪掉的，再點一次就留著。</p><div id="mWs">${I.map(i => `<b data-i="${i}" class="${off.get(i) ? 'x' : ''}">${esc2(wText(words[i]).trim() || '·')}</b>`).join('')}</div><div class="rw2 end"><button data-e="no">取消</button><button class="primary" data-e="ok">剪好了</button></div>`);
    const W = $('#mWs'); let to = null; const hit = e => { const b = document.elementFromPoint(e.clientX, e.clientY), i = b && b.dataset && b.closest('#mWs') ? +b.dataset.i : NaN; if (!off.has(i)) return; if (to === null) to = !off.get(i); if (off.get(i) !== to) { off.set(i, to); b.classList.toggle('x', to); } };
    W.onpointerdown = e => { to = null; W.setPointerCapture(e.pointerId); hit(e); }; W.onpointermove = e => { if (to !== null) hit(e); }; W.onpointerup = W.onpointercancel = () => { to = null; };
    sh.firstChild.onclick = async e => {
      const b = e.target.closest('[data-e]'); if (!b) return; await shut(false); if (b.dataset.e === 'no') return; const D = I.filter(i => off.get(i) && !was.get(i)).map(i => words[i]), R = I.filter(i => !off.get(i) && was.get(i)).map(i => words[i]); if (!D.length && !R.length) return;
      const et = rawToEdit(offsets[words[a].c] + words[a].s); push(); D.forEach(w => { keep[w.id][w.k] = 0; }); R.forEach(w => { keep[w.id][w.k] = 1; cuts = subR(cuts, w.c, w.s - .08, w.e + .12); }); SEL = null; await afterCut(et); toast(D.length ? `剪掉 ${D.length} 個字，Ctrl+Z 復原` : '已還原');
    };
  }

  // ---------- 更多
  function drawMore() {
    const G = GROUPS.filter(g => g.id !== 'caps'); more.innerHTML = `<div id="mGrid">${G.map(g => `<button data-g="${g.id}">${ic(g.id)}${g.id === 'ai' ? '進度' : g.n}</button>`).join('')}<button data-k="en">${ic('caps')}英文字幕</button><button data-k="img">${ic('assets')}加素材</button></div>
      <h3>這支影片</h3><div class="ls"><button data-k="files">看成品、下載到手機</button><button data-k="notes">留言和標記</button><button data-k="save">立即儲存</button></div><h3>這支手機</h3><div class="ls"><button data-k="pc">改用電腦版面</button>${window.VAI_REMOTE ? '<button data-k="bye">登出</button>' : ''}</div>`;
  }
  more.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return; const g = b.dataset.g && GROUPS.find(x => x.id === b.dataset.g), k = b.dataset.k;
    if (g) goSub(grpLast[g.id] || g.t[0][0]); else if (k === 'en') goSub('en'); else if (k === 'img') { goSub('assets:mine'); $('#aImpF').click(); } else if (k === 'notes') openTab('notes'); else if (k === 'save') return save(false); else if (k === 'files') return $('#exOpen').click(); else if (k === 'bye') return $('#rOut') && $('#rOut').click(); else if (k === 'pc') { LS.set('mob', 0); return location.replace(location.pathname); }
    if (g || k === 'en' || k === 'img' || k === 'notes') { show('panel'); $('#panel').scrollTop = 0; fit(); }
  });

  // ---------- 時間軸：手指滑是捲動（不會動到剪接），點一下才是選取。已經選到的才可以拖
  let T0 = null, fake = false, pinch = null; const cap = Element.prototype.setPointerCapture; tls.setPointerCapture = function (id) { try { cap.call(this, id); } catch (e) { } };
  tls.addEventListener('pointerdown', e => { if (fake || e.pointerType === 'mouse') return; tlUser = performance.now(); const tb = e.target.closest('.tb'); if (tb && tb.classList.contains('sel') && !pinch) return; e.stopImmediatePropagation(); T0 = pinch ? null : { x: e.clientX, y: e.clientY, t: e.target, at: performance.now() }; }, true);
  tls.addEventListener('pointermove', e => { if (!fake && T0 && Math.hypot(e.clientX - T0.x, e.clientY - T0.y) > 9) T0 = null; }, true); tls.addEventListener('pointercancel', () => { T0 = null; }, true);
  tls.addEventListener('pointerup', e => { if (fake || !T0) return; const p = T0; T0 = null; e.stopImmediatePropagation(); if (performance.now() - p.at > 600) return; fake = true; try { const o = { bubbles: true, cancelable: true, clientX: p.x, clientY: p.y, button: 0, pointerId: e.pointerId, pointerType: 'touch' }; p.t.dispatchEvent(new PointerEvent('pointerdown', o)); if (tdr && tdr.trim) tdr = null; tls.dispatchEvent(new PointerEvent('pointerup', o)); } finally { fake = false; } }, true);
  const two = e => [Math.abs(e.touches[0].clientX - e.touches[1].clientX), (e.touches[0].clientX + e.touches[1].clientX) / 2 - tls.getBoundingClientRect().left];
  tls.addEventListener('touchstart', e => { if (e.touches.length === 2) { T0 = null; const [d] = two(e); pinch = { d: Math.max(20, d), p: PPS }; } }, { passive: true });
  tls.addEventListener('touchmove', e => { if (!pinch || e.touches.length !== 2) return; e.preventDefault(); tlUser = performance.now(); const [d, x] = two(e); setZoom(pinch.p * Math.max(20, d) / pinch.d, x); }, { passive: false }); ['touchend', 'touchcancel'].forEach(n => tls.addEventListener(n, e => { if (e.touches.length < 2) pinch = null; }));
  const _ri = renderInsp; renderInsp = function () { _ri(); if (MV === 'tl') sideTab('set', true); else if (MV === 'cl') sideTab('cl', true); const tip = document.querySelector('.mtip'); if (tip && tip.parentNode.id === 'sideSet') tip.style.display = $('#insp').style.display === 'block' ? 'none' : ''; const on = !!SEL && $('#insp').style.display === 'block', M = document.querySelector('.tlmain'); if (H.classList.contains('hasin') !== on) { H.classList.toggle('hasin', on); setTimeout(fit, 30); } if (on && MV === 'tl') setTimeout(() => { const b = document.querySelector('.tb.sel'); M.scrollTop = b ? b.parentNode.offsetTop - 30 : $('#tlv').offsetTop - 30; }, 120); else M.scrollTop = 0; }; renderInsp();

  // 長按＝電腦的右鍵（Android 自己會送，iPhone 不會）
  let hold = null; const iOS = /iP(hone|ad|od)/.test(navigator.userAgent) || /Mac/.test(navigator.platform) && navigator.maxTouchPoints > 1;
  if (iOS) { document.addEventListener('touchstart', e => { clearTimeout(hold); if (e.touches.length > 1 || !e.target.closest('#bin, #tls, #sfl')) return; const t = e.touches[0], el = e.target; hold = setTimeout(() => { T0 = null; el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: t.clientX, clientY: t.clientY })); }, 550); }, { passive: true }); ['touchmove', 'touchend', 'touchcancel'].forEach(n => document.addEventListener(n, () => clearTimeout(hold), { passive: true })); }

  // ---------- iPhone 的聲音：要手指點過才准播；音量不能用程式調，改走 WebAudio，不然配樂會蓋過講話
  const noVol = (() => { const a = new Audio(); a.volume = .5; return a.volume !== .5; })(); let ctx = null, ready = false, kicked = '';
  const wire = el => { try { const g = ctx.createGain(); ctx.createMediaElementSource(el).connect(g); g.connect(ctx.destination); let x = 1; Object.defineProperty(el, 'volume', { configurable: true, get: () => x, set: n => { x = n; g.gain.value = n; } }); } catch (e) { } };
  const kick = el => { const m = el.muted; el.muted = true; const p = el.play(); if (p) p.then(() => { if (el !== v || !v.dataset.go) el.pause(); el.muted = m; }).catch(() => { el.muted = m; }); };
  const first = e => { if (ctx && ctx.state === 'suspended') ctx.resume(); if (ready) return; ready = true; if (noVol) { ctx = new (window.AudioContext || window.webkitAudioContext)(); wire(bgmEl); if (window.JV) wire(JV.el); } if (window.JV && JV.sig) { kicked = JV.sig; kick(JV.el); } if (iOS && v.paused && !e.target.closest('#mPlay')) kick(v); };
  document.addEventListener('touchend', first, true); document.addEventListener('click', first, true);
  setInterval(() => { if (ready && window.JV && JV.sig && JV.sig !== kicked && JV.el.readyState < 2 && JV.el.paused) { kicked = JV.sig; kick(JV.el); } }, 700);

  // 開好了：從「剪片」開始
  quiet = true; let n = 0; const t = setInterval(() => { if (!(PROJECT && words.length && offsets.length) && n++ < 150) return; clearInterval(t); setTimeout(() => { quiet = false; go('txt'); }, 350); }, 100); show('txt');
  addEventListener('resize', () => { clearTimeout(want.t); want.t = setTimeout(() => { if (!want() && !H.classList.contains('kb')) save(false, true).finally(() => location.reload()); }, 900); });
})();
