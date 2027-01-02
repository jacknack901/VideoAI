// 版面：左邊照剪片順序排（ui.js 的 GROUPS），右邊是「Claude｜設定」。最後載入。
// 「開始」（代號沿用 ai）：自動剪和這支影片做到哪。Claude 的帳號、喜好在「設定」。加新功能時放進對應的那一步，不要再放回「開始」
let HM = LS.get('hm', ''), HD = { t: 0 }, sideNow = LS.get('side', 'cl'), sideBack = null;
{
  const S = $('#side'), cl = document.createElement('div'), st = document.createElement('div'); cl.id = 'sideCl'; st.id = 'sideSet'; st.append($('#insp'), $('#proj'));
  cl.innerHTML = `<div class="scl"><div id="askOut"></div><div id="clBox" class="clbox"></div></div><div class="sci"><div class="askex">${['看完整支，幫我把最弱的地方改好', '開頭不夠抓人，幫我改', '這裡設計一個有質感的動畫', '你覺得這支片哪裡不好'].map(x => `<button data-ex="${x}">${x}</button>`).join('')}</div>
    <div class="askbar"><textarea id="askIn" rows="3" placeholder="想怎麼改，直接打字。說「這裡」就是播放頭停著的地方"></textarea><button class="primary" id="askGo">送出</button></div><div id="spd"></div></div>`;
  S.innerHTML = '<div id="sideT" role="tablist"><button role="tab" data-s="cl">Claude</button><button role="tab" data-s="set">內容設定</button></div>'; S.append(cl, st);
  cl.querySelector('.scl').append($('#clRes')); $('#proj').querySelector('h4').remove();
  for (const id of ['tzPane', 'enPane', 'setPane']) { const p = document.createElement('div'); p.id = id; p.className = 'pane'; p.style.display = 'none'; $('#studioPane').after(p); }
  $('#clMenu').remove();
}
function sideTab(k, keep) { sideNow = k; if (!keep) { LS.set('side', k); sideBack = null; } $('#sideCl').style.display = k === 'cl' ? 'flex' : 'none'; $('#sideSet').style.display = k === 'set' ? 'block' : 'none'; document.querySelectorAll('#sideT button').forEach(b => b.classList.toggle('on', b.dataset.s === k)); if (k === 'cl') $('#sideCl .scl').scrollTop = 1e6; }
$('#sideT').onclick = e => { const b = e.target.closest('[data-s]'); if (b) sideTab(b.dataset.s); };
$('#sideCl').addEventListener('click', e => { const b = e.target.closest('[data-ex]'); if (b) { $('#askIn').value = b.dataset.ex; askNow(); } });
$('#askGo').onclick = () => askNow(); $('#askIn').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); askNow(); } };
// 點了時間軸上的東西，右邊自動換成它的設定；取消選取就換回來
const _renderInspL = renderInsp; renderInsp = function () { _renderInspL(); const on = $('#insp').style.display === 'block' && !!$('#insp').innerHTML && $('#proj').style.display === 'none'; if (on && sideNow !== 'set') { sideBack = sideNow; sideTab('set', true); } else if (!on && sideBack) { const k = sideBack; sideBack = null; sideTab(k, true); } };
const _showPlanL = showPlan; showPlan = function () { _showPlanL(); const none = !askPlan && !((CL && CL.chat) || []).length; $('#sideCl').classList.toggle('empty', none); if (none) $('#askOut').innerHTML = '<div class="hello"><b>要改什麼，直接跟 Claude 說</b><p>它看得到畫面、聽得到聲音，會自己試到好，也能寫程式、上網查、做封面。同一支影片是同一段對話，換帳號也接得下去。每次修改都能還原。</p></div>'; $('#sideCl .scl').scrollTop = 1e6; };

// ---------- 開始 ----------
const hmHas = () => !!(STY && STY.length), hmNow = () => HM || (hmHas() ? 'style' : 'first');
const HMT = { style: ['照我的風格', ''], first: ['只粗剪', '剪掉口誤、重講、停頓，字幕順便修對。只看逐字稿，十幾秒到一分鐘。剪完到「剪接」檢查一遍就好。'], full: ['全部做好', '粗剪、修字幕、加字卡動畫音效一次做完。之後每一樣都可以再改。'] };
function homeDraw() {
  const B = $('#homeBox'); if (!B) return; const ok = CL && CL.st && CL.st.ok, m = hmNow();
  B.innerHTML = `<section class="hs"><h3>這支影片做到哪</h3><div id="hsL"></div></section>
    <section class="hm"><h3>重新自動剪</h3><div class="pills2 hmm">${Object.entries(HMT).map(([k, t]) => `<button data-hm="${k}" class="${k === m ? 'on' : ''}">${t[0]}</button>`).join('')}</div>
    <div id="homeSty" ${m === 'style' ? '' : 'hidden'}></div>${m === 'style' ? '' : `<p>${HMT[m][1]}</p><button class="primary" id="hmGo">開始剪</button>`}${ok ? '' : '<p class="warn">右邊先登入 Claude 才能用。</p>'}</section>`;
  homeRows();
}
function homeRows() {
  const L = $('#hsL'); if (!L) return; const n = k => MARKS.filter(m => m.kind === k).length, S = (ST && ST.set) || {}, D = HD, lines = ((SUBS && SUBS.lines) || []).filter(l => l.w0).length, mu = (S.bgm_segs || []).filter(x => x.p).length || (S.bgm ? 1 : 0), pl = ((A && A.placements) || []).filter(p => p.source !== 'removed').length, tz = MARKS.some(m => m.teaser), rl = ((ST && ST.shorts && ST.shorts.items) || []).length, be = Object.entries(S.beauty || {}).some(([k, x]) => typeof x === 'number' && x);
  const rv = D.rv ? D.rv.wrong + D.rv.more : null, sec = t => t, R = [
    ['剪接', 'review', rv === null ? '' : rv ? `${rv} 個地方要你決定` : '檢查過了', rv === 0, null, rv],
    ['字幕', 'caps:text', lines ? `${lines} 行` : '還沒有字幕', D.fix || !1, ['fix', 'Claude 修字']],
    ['開頭預告', 'teaser', tz ? '放好了' : '沒有放', tz, tz ? null : ['teaser', 'Claude 挑']],
    ['字卡和音效', 'text', n('text') || n('sfx') ? `字卡 ${n('text')}，音效 ${n('sfx')}` : '還沒有', !!n('text'), ['pick', '推薦給我選']],
    ['素材', 'assets:mine', pl ? `放了 ${pl} 個` : '還沒有', !!pl],
    ['配樂', 'music', mu ? `${mu} 段` : '沒有配樂', !!mu, mu ? null : ['music', '一鍵配樂']],
    ['畫面', 'look', [S.look && S.look !== 'none' ? '調色' : '', be ? '美顏' : ''].filter(Boolean).join('、') || '原本的顏色', !!(S.look && S.look !== 'none') || be],
    ['精華', 'reel', rl ? `${rl} 支` : '還沒有', !!rl],
    ['封面', 'cover', D.cv ? `${D.cv} 張` : '還沒做', !!D.cv, D.cv ? null : ['cover', '設計 3 張']],
    ['文案', 'post', D.po ? '寫好了' : '還沒寫', !!D.po],
    ['輸出', 'out', OUT && OUT.final ? (OUT.final.outdated ? '改過了，要重新輸出' : `${OUT.final.time || ''} 輸出過`) : '還沒輸出', !!(OUT && OUT.final && !OUT.final.outdated)]];
  L.innerHTML = R.map(([t, go, s, ok, ai, hot]) => `<div class="hr ${ok ? 'ok' : ''}" data-go2="${go}" role="button" tabindex="0"><i></i><b>${t}</b><span class="${hot ? 'hot' : ''}">${esc2(s)}</span>${ai ? `<button data-ai2="${ai[0]}">${ai[1]}</button>` : ''}</div>`).join('');
}
async function homeLoad() {
  if (Date.now() - HD.t < 4000) return; HD.t = Date.now(); const g = p => p.catch(() => null);
  const [rv, cv, po] = await Promise.all([g(post2('/api/review', {})), g(jget('/api/covers')), g(jget('/api/post'))]); if (rv && rv.n) HD.rv = rv.n; if (cv) HD.cv = (cv.variants || []).length; if (po) HD.po = !!(po.data && Object.keys(po.data).length); homeRows();
}
$('#studioPane').addEventListener('click', e => {
  let b; if (!e.target.closest('#homeBox')) return;
  if (b = e.target.closest('[data-hm]')) { HM = b.dataset.hm; LS.set('hm', HM); renderClaude(true); }
  else if (e.target.closest('#hmGo')) { if (confirm('會重新剪這支影片，現在的剪接會改掉。不滿意可以在右邊按「還原上次修改」。要開始嗎？')) runClaude(hmNow()); }
  else if (b = e.target.closest('[data-ai2]')) runClaude(b.dataset.ai2, b.dataset.ai2 === 'cover' ? JSON.stringify({ say: '' }) : undefined);
  else if (b = e.target.closest('[data-go2]')) b.dataset.go2 === 'out' ? $('#bExport').click() : goSub(b.dataset.go2);
});
$('#studioPane').addEventListener('keydown', e => { const b = e.target.closest && e.target.closest('[data-go2]'); if (b && b === e.target && e.key === 'Enter') { e.preventDefault(); b.click(); } });

// ---------- Claude 的東西分到該放的地方：登入和還原在右邊，風格在「開始」，帳號和喜好在「設定」 ----------
const _renderClaudeL = renderClaude; renderClaude = function (no) {
  document.querySelectorAll('#homeSty, #setPane .slot').forEach(x => x.replaceChildren()); setDraw(); _renderClaudeL(no); homeDraw(); if (!CL || !CL.st) return;
  const b = $('#clBox'), put = (q, to) => { const e = b.querySelector(q), t = $(to); if (e && t) t.append(e); return e; };
  put('#styWrap', '#homeSty'); if (!$('#homeSty > *') && $('#homeSty')) { const w = document.createElement('div'); w.id = 'styWrap'; $('#homeSty').append(w); styDraw(); }
  const ts = put('#tsBox', '#setTs'), ac = put(':scope > .clset:not(#tsBox)', '#setAc'); [ts, ac].forEach(x => { if (x) x.open = true; }); b.querySelectorAll('.aibig, .cltk, h4, #styWrap').forEach(x => x.remove());
  const SP = [['quick', '快速', '想一次、看一次就好，最省用量', '大多 1 分鐘左右，最省用量'], ['auto', '完整', '對話和改封面跟在 Claude 對話裡一樣', '記得前面說過的，自己試到好'], ['deep', '全部慢慢做', '一鍵按鈕也讓它自己試到好', '3～15 分鐘，用量多很多']], now = SP.find(x => x[0] === CL.st.speed) || SP[1];
  $('#spd').innerHTML = `<span class="seg">${SP.map(x => `<button data-sp="${x[0]}" class="${x === now ? 'on' : ''}" title="${x[2]}">${x[1]}</button>`).join('')}</span><small>${now[3]}</small>${CL.talk ? '<button class="lnk" data-tn title="以前說過的重點還是會記得">開新對話</button>' : ''}`;
};
$('#spd').onclick = async e => { if (e.target.closest('[data-tn]')) { const r = await post2('/api/talk_new', {}); if (r.error) return toast(r.error); CL.talk = false; renderClaude(true); return toast('下一句會開新的對話，重點還是記得'); } const x = e.target.closest('[data-sp]'); if (!x) return; CL.st = { ...CL.st, ...await post2('/api/claude_set', { speed: x.dataset.sp }) }; renderClaude(true); };
function setDraw() {
  const P_ = $('#setPane'); if (P_.dataset.on) return; P_.dataset.on = 1;
  P_.innerHTML = `<h3>Claude</h3><div class="slot" id="setAc"></div><h3>你的喜好</h3><div class="slot" id="setTs"></div><h3>其他</h3><div class="cltk"><button data-x="learn"><span>學習報告</span><small>從你的修改學到什麼</small></button><button data-x="keys"><span>快捷鍵</span><small>?</small></button><button data-x="notes"><span>留言和標記</span><small>所有畫圈留言</small></button></div><h3>短影音字幕</h3><p class="phint" style="padding:0">一行最多幾個字。太長會自動斷句，每支短影音都用這個。</p><div class="pills2" id="setSub">${[7, 8, 9, 10].map(n => `<button data-n="${n}">${n} 個字</button>`).join('')}</div>`;
  const sm = async n => { const r = await post2('/api/sub_max', { n }); P_.querySelectorAll('#setSub button').forEach(b => b.classList.toggle('on', +b.dataset.n === r.n)); if (n) { await loadSubs(); toast('字幕重新斷句了'); } }; sm(); P_.querySelector('#setSub').onclick = e => { const b = e.target.closest('[data-n]'); if (b) sm(+b.dataset.n); };
  P_.addEventListener('click', e => { const x = e.target.closest('[data-x]'); if (x) ({ learn: () => $('#bLearn').click(), keys: () => $('#bKeys').click(), notes: () => openTab('notes') })[x.dataset.x](); });
}

// ---------- 開頭預告 ----------
let tzSay = '';
tzDraw = async function (f) {
  if (!TZ || f) TZ = await post2('/api/teaser', {}).catch(() => null); const b = $('#tzPane'), L = (TZ && TZ.plans) || [];
  b.innerHTML = `<p class="phint">Claude 從整支影片挑最強的幾句，剪成開頭預告放在最前面。正片不會動到，時間軸上可以拖、可以刪。</p><textarea id="tzSay" rows="2" placeholder="想強調什麼（可以不寫），例如：一定要有價格那句">${esc2(tzSay)}</textarea>
    <div class="cr"><button class="primary" id="tzGo2">${L.length ? '重新挑' : '挑開頭預告'}</button>${TZ && TZ.on >= 0 ? '<button data-tz="off">拿掉預告</button>' : ''}</div>
    ${L.length ? `<h4 class="grp">三種剪法，點一下就換</h4>${L.map((p, i) => `<div class="tzp ${TZ.on === i ? 'on' : ''}" data-tz="${i}"><div><b>${esc2(p.name)}</b><span>${p.score} 分　${p.sec} 秒</span></div><small>${esc2(p.why)}</small><p>${p.clips.map(c => esc2(c.text)).join('<br>')}</p></div>`).join('')}<p class="phint">分數是 Claude 照留住觀眾的程度打的，不是保證。</p>` : ''}`;
};
$('#tzPane').addEventListener('input', e => { if (e.target.id === 'tzSay') tzSay = e.target.value; });
$('#tzPane').addEventListener('click', async e => {
  if (e.target.closest('#tzGo2')) return runClaude('teaser', tzSay); const x = e.target.closest('[data-tz]'); if (!x || +x.dataset.tz === TZ.on) return; const i = x.dataset.tz;
  $('#tzPane').style.opacity = .5; await save(false, true); clearTimeout(saveTimer); const r = await post2('/api/teaser', i === 'off' ? { off: 1 } : { i: +i }); $('#tzPane').style.opacity = ''; if (r.error) return toast(r.error);
  dirty = false; sessionStorage.setItem('va_msg', i === 'off' ? '預告拿掉了' : '換好了'); location.reload();
});

// ---------- 英文字幕：放在中文下面。Claude 照意思重新斷行，一行配一句 ----------
let EN_ = null;
window.enDraw = async function () {
  EN_ = await jget('/api/en').catch(() => null); const b = $('#enPane'); if (!EN_) return b.innerHTML = '<p class="phint">請先按「立即更新剪輯器」。</p>'; const lost = EN_.n - EN_.done, has = EN_.done > 0;
  b.innerHTML = `<p class="phint">Claude 把整支的話照意思重新斷行，每一行配一句英文，放在中文字幕下面。中文的字不會改。</p>
    <div class="cr"><button class="primary" id="enGo">${has ? '重新順一遍' : '順字幕、配英文'}</button>${has && lost ? `<button id="enMiss">補上缺的 ${lost} 行</button>` : ''}${has ? `<label class="chk"><input type="checkbox" id="enOn" ${EN_.on ? 'checked' : ''}> 顯示英文</label>` : ''}</div>
    ${has ? `<p class="phint">點一行會跳過去，英文可以直接改。中文改過的那一行，英文會先拿掉，按「補上缺的」重翻。</p><div class="enl">${EN_.lines.map((l, i) => `<div data-en="${i}"><span>${esc2(l.text)}</span><input value="${esc2(l.en || '').replace(/"/g, '&quot;')}" placeholder="沒有英文" spellcheck="false"></div>`).join('')}</div>` : ''}`;
};
$('#enPane').addEventListener('click', async e => {
  if (e.target.closest('#enGo')) return EN_.done && !confirm('會重新斷行、重新翻譯，你自己改過的英文會換掉。不滿意可以在右邊按「還原上次修改」。要開始嗎？') ? 0 : runClaude('english'); if (e.target.closest('#enMiss')) return runClaude('english', 'missing');
  const r = e.target.closest('[data-en]'); if (r) { const l = EN_.lines[+r.dataset.en]; v.pause(); seekRaw(offsets[l.c] + l.s + .03); }
});
$('#enPane').addEventListener('change', async e => {
  if (e.target.id === 'enOn') { await post2('/api/en', { on: e.target.checked }); await loadSubs(); return toast(e.target.checked ? '會顯示英文，輸出也有' : '不顯示英文'); }
  const r = e.target.closest('[data-en]'); if (!r) return; const l = EN_.lines[+r.dataset.en]; l.en = e.target.value.trim(); await post2('/api/en', { w0: l.w0, en: l.en }); await loadSubs(); toast('改好了');
});

// 配樂分頁：少用的幾塊先收起來，點標題打開
const FOLD = LS.get('fold', {}), foldKey = e => e.id || 'one';
const foldAll = () => document.querySelectorAll('#studioPane .stsec[data-sec=music]:not(#mxBox)').forEach(e => { e.classList.add('fold'); const k = foldKey(e); e.classList.toggle('open', FOLD[k] ?? (k === 'one' && !!(ST && ST.set.bgm && !(ST.set.bgm_segs || []).length))); });
const _renderStudioL = renderStudio; renderStudio = function () { _renderStudioL(); foldAll(); };
$('#studioPane').addEventListener('click', e => { const h = e.target.closest('.fold > h3'); if (!h || e.target.closest('button, input, select')) return; const x = h.parentNode; x.classList.toggle('open'); FOLD[foldKey(x)] = x.classList.contains('open'); LS.set('fold', FOLD); });

// ---------- 分頁 ----------
const _openTabL = openTab; openTab = function (t) {
  if (t === 'ai' && CL && CL.st && !CL.st.ok) sideTab('cl'); _openTabL(t); const own = t === 'teaser' || t === 'set' || t === 'en'; $('#enPane').style.display = t === 'en' ? 'block' : 'none'; $('#tzPane').style.display = t === 'teaser' ? 'block' : 'none'; $('#setPane').style.display = t === 'set' ? 'block' : 'none';
  if (own) TAB = t; if (t === 'teaser') tzDraw(); if (t === 'en') enDraw(); if (t === 'ai') { homeDraw(); if (hmNow() === 'style') renderClaude(true); homeLoad(); } if (t === 'set') { if (!CL) loadClaude(); }
  try { sessionStorage.setItem('va_key', subKey()); } catch (e) { }
};
const _renderTextPaneL = renderTextPane; renderTextPane = async function () {
  await _renderTextPaneL(); const b = $('#textPane > .primary'); if (!b || $('#tpGo')) return;
  b.insertAdjacentHTML('afterend', `<div class="tpr" id="tpGo"><button data-c2="pick">推薦給我選</button><button data-c2="card">Claude 直接加</button>${CL && CL.quiz ? `<button data-c2="open">上次的 ${CL.quiz} 題</button>` : ''}</div>`);
  $('#tpGo').onclick = e => { const x = e.target.closest('[data-c2]'); if (!x) return; e.stopPropagation(); x.dataset.c2 === 'open' ? qzOpen() : runClaude(x.dataset.c2); };
};
$('#bAuto').remove(); $('#bLearn').style.display = 'none'; $('#bKeys').style.display = 'none'; $('#bNotes2').style.display = 'none';
// 打開時回到上次的分頁；第一次打開這支影片就從「開始」
sideTab(sideNow, true); (async () => { for (let i = 0; i < 30 && !PROJECT; i++) await new Promise(q => setTimeout(q, 100)); let k = null; try { k = sessionStorage.getItem('va_key') || LS.get('tab_' + PROJECT, ''); } catch (e) { } if (k === 'notes') k = ''; goSub(k && grpOf(k) ? k : 'ai'); if (!CL) loadClaude(); })();
addEventListener('pagehide', () => { try { if (PROJECT) LS.set('tab_' + PROJECT, subKey()); } catch (e) { } });
new MutationObserver(() => { if ($('#clRes').style.display !== 'block') return; sideTab('cl', true); $('#clRes').querySelectorAll('.say').forEach(x => { if (x.textContent.startsWith('Claude 說：')) x.remove(); }); }).observe($('#clRes'), { attributes: true, attributeFilter: ['style'] });
