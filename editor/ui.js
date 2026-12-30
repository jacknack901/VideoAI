// 介面骨架：左邊 8 組、每組裡面的切換、時間軸標題。最後載入。
Object.assign(IC, { ai: '<path d="M4 11l8-7 8 7"/><path d="M6 9.5V20h12V9.5"/><path d="M10 20v-5h4v5"/>', cut: '<circle cx="6" cy="6.5" r="2.5"/><circle cx="6" cy="17.5" r="2.5"/><path d="M8.2 8L20 17M8.2 16L20 7"/>', set: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.2 2.2M16.2 16.2l2.2 2.2M18.4 5.6l-2.2 2.2M7.8 16.2l-2.2 2.2"/>' });
// 照剪片的順序排。t 是裡面的分頁：[代號, 名稱]，同一個代號只能出現一次
const GROUPS = [
  { id: 'ai', n: '開始', t: [['ai', '開始']] },
  { id: 'cut', n: '剪接', t: [['review', '檢查剪接'], ['caps:cut', '用文字剪'], ['teaser', '開頭預告']] },
  { id: 'caps', n: '字幕', t: [['caps:text', '字幕'], ['en', '英文字幕']] },
  { id: 'assets', n: '素材', t: [['assets:mine', '我的素材'], ['assets:anime', '動畫片段'], ['assets:ai', 'AI 產生']] },
  { id: 'text', n: '字卡', t: [['text', '字卡'], ['anim', '動畫']] },
  { id: 'music', n: '聲音', t: [['music', '配樂'], ['sfx', '音效'], ['voice', '配音']] },
  { id: 'look', n: '畫面', t: [['look', '調色'], ['beauty', '美顏'], ['assets:fix', '固定圖示']] },
  { id: 'reel', n: '精華', t: [['reel', '重新剪一支'], ['short', '直接挑片段']] },
  { id: 'cover', n: '發佈', t: [['cover', '封面'], ['post', '文案'], ['check', '檢查']] },
  { id: 'set', n: '設定', t: [['set', '設定']] },
];
const grpOf = k => GROUPS.find(g => g.t.some(([x]) => x === k)), grpLast = {};
RAIL.length = 0; GROUPS.forEach(g => RAIL.push([g.id, g.n]));
$('#rail').innerHTML = GROUPS.map((g, i) => `<button data-g="${g.id}" title="${g.t.map(x => x[1]).join('、')}（${i + 1}）">${ic(g.id)}${g.n}</button>`).join('');
$('#pTitle').insertAdjacentHTML('afterend', '<div id="subt" role="tablist"></div>');
function subKey() { return CUR === 'caps' ? 'caps:' + CAPMODE : CUR === 'assets' ? 'assets:' + AVIEW : CUR; }
function drawSubt() {
  const k = subKey(), g = grpOf(k), one = !g || g.t.length < 2; $('#pTitle').style.display = one ? '' : 'none'; if (one && g) $('#pTitle').textContent = g.t[0][1];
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
$('#rail').onclick = e => { const b = e.target.closest('[data-g]'); if (!b) return; const g = GROUPS.find(x => x.id === b.dataset.g); goSub(grpOf(subKey()) === g ? subKey() : grpLast[g.id] || g.t[0][0]); };
$('#subt').onclick = e => { const b = e.target.closest('[data-sub]'); if (b) goSub(b.dataset.sub); };
// 時間軸每一軌的標題
[['字卡', 'text'], ['圖片', 'assets'], ['字幕', 'caps'], ['影片', 'play'], ['音效', 'sfx'], ['音樂', 'music']].forEach(([n, i], k) => { const h = document.querySelectorAll('.tlheads .lh')[k]; if (h) { h.innerHTML = ic(i) + n; h.title = k === 1 ? '圖片、動畫、插入的片段' : n; } });
$('#q').placeholder = '搜尋字幕'; $('#q').title = '輸入文字，按 Enter 找下一個';
drawSubt();
