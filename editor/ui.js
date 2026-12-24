// 介面骨架：左邊 8 組、每組裡面的切換、時間軸標題。最後載入。
const GROUPS = [
  { id: 'ai', n: 'AI', t: [['ai', 'AI 助理']] },
  { id: 'caps', n: '字幕', t: [['caps:text', '改字幕'], ['caps:cut', '剪影片']] },
  { id: 'assets', n: '素材', t: [['assets:mine', '我的素材'], ['assets:fix', '固定圖示'], ['assets:anime', '動畫片段'], ['assets:ai', 'AI 產生']] },
  { id: 'text', n: '字卡', t: [['text', '字卡'], ['anim', '動畫']] },
  { id: 'music', n: '聲音', t: [['music', '配樂'], ['sfx', '音效'], ['voice', '配音']] },
  { id: 'look', n: '風格', t: [['look', '調色'], ['beauty', '美顏']] },
  { id: 'reel', n: '精華', t: [['reel', '精華短影音'], ['short', '挑片段']] },
  { id: 'cover', n: '發佈', t: [['cover', '封面'], ['post', '文案'], ['check', '檢查']] },
];
const grpOf = t => GROUPS.find(g => g.t.some(([k]) => k.split(':')[0] === t)), grpLast = {};
RAIL.length = 0; GROUPS.forEach(g => RAIL.push([g.id, g.n]));
$('#rail').innerHTML = GROUPS.map((g, i) => `<button data-g="${g.id}" title="${g.t.map(x => x[1]).join('、')}（${i + 1}）">${ic(g.id)}${g.n}</button>`).join('');
$('#pTitle').insertAdjacentHTML('afterend', '<div id="subt" role="tablist"></div>');
function subKey() { return CUR === 'caps' ? 'caps:' + CAPMODE : CUR === 'assets' ? 'assets:' + AVIEW : CUR; }
function drawSubt() {
  const g = grpOf(CUR), one = !g || g.t.length < 2, k = subKey(); $('#pTitle').style.display = one ? '' : 'none'; if (one && g) $('#pTitle').textContent = g.t[0][1];
  $('#subt').innerHTML = one ? '' : g.t.map(([t, n]) => `<button role="tab" data-sub="${t}" class="${t === k ? 'on' : ''}">${n}</button>`).join(''); if (g) grpLast[g.id] = k;
  document.querySelectorAll('#rail button').forEach(b => b.classList.toggle('on', !!g && b.dataset.g === g.id));
}
function goSub(k) {
  const [t, m] = k.split(':'); if (t === 'caps' && m !== CAPMODE) return setCapMode(m);
  if (t === 'assets' && m !== AVIEW) { AVIEW = m; if (CUR === 'assets') { if (m === 'ai' && !AI) loadAI().then(renderAssets); renderAssets(); return drawSubt(); } }
  openTab(t);
}
const _openTabU = openTab; openTab = function (t) { _openTabU(t); drawSubt(); };
const _renderAssetsU = renderAssets; renderAssets = function () { _renderAssetsU(); if (CUR === 'assets') drawSubt(); };
$('#rail').onclick = e => { const b = e.target.closest('[data-g]'); if (!b) return; const g = GROUPS.find(x => x.id === b.dataset.g); goSub(grpOf(CUR) === g ? subKey() : grpLast[g.id] || g.t[0][0]); };
$('#subt').onclick = e => { const b = e.target.closest('[data-sub]'); if (b) goSub(b.dataset.sub); };
// 時間軸每一軌的標題
[['字卡', 'text'], ['圖片', 'assets'], ['字幕', 'caps'], ['影片', 'play'], ['音效', 'sfx'], ['音樂', 'music']].forEach(([n, i], k) => { const h = document.querySelectorAll('.tlheads .lh')[k]; if (h) { h.innerHTML = ic(i) + n; h.title = k === 1 ? '圖片、動畫、插入的片段' : n; } });
$('#q').placeholder = '搜尋字幕'; $('#q').title = '輸入文字，按 Enter 找下一個';
drawSubt();
