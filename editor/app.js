// 獨立視窗（工作台和剪輯器共用）：右鍵選單 vaMenu、不讓瀏覽器的功能跑出來、外面的連結用平常的瀏覽器開
window.VAAPP = matchMedia('(display-mode: standalone)').matches;
(() => {
  const E = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])), hub = !document.querySelector('#tls');
  document.head.insertAdjacentHTML('beforeend', `<link rel="icon" href="data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#ffcc1a"/><path d="M25 18l22 14-22 14z" fill="#1a1500"/></svg>')}"><style>
html, body { overscroll-behavior:none; } img, a { -webkit-user-drag:none; } [draggable=true], [draggable=true] img { -webkit-user-drag:element; } button, header, nav, h1, h2, h3, h4, label, #rail, #tlw, .transport, .card { user-select:none; }
#vaM { position:fixed; z-index:10050; min-width:208px; max-width:320px; padding:5px; background:#22242a; border:1px solid #3a3d47; border-radius:10px; box-shadow:0 14px 40px #000b; font-size:13px; line-height:1.4; color:#ebecef; outline:none; max-height:calc(100vh - 16px); overflow:auto; }
#vaM .mi { display:flex; align-items:center; gap:18px; padding:7px 11px; border-radius:6px; cursor:default; white-space:nowrap; } #vaM .mi span { flex:1; overflow:hidden; text-overflow:ellipsis; } #vaM .mi kbd { font:11.5px Consolas,monospace; color:#747883; background:none; border:0; padding:0; }
#vaM .mi.on { background:#ffcc1a; color:#1a1500; } #vaM .mi.on kbd { color:#1a150099; } #vaM .mi.red { color:#f2696b; } #vaM .mi.red.on { background:#f2696b; color:#fff; } #vaM .mi.off { opacity:.4; }
#vaM hr { border:0; border-top:1px solid #33363f; margin:5px 8px; } #vaM .mt { padding:5px 11px 4px; color:#747883; font-size:12px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }</style>`);

  // ---- 選單。items：{t 名稱, k 快捷鍵, f 做什麼, off, red}、'-' 分隔線、{h 標題}
  let M = null, last = null;
  const shut = () => { if (M) { M.remove(); M = null; if (last && last.isConnected && last !== document.body) last.focus({ preventScroll: true }); } };
  window.vaMenu = (x, y, items) => {
    shut(); items = items.filter(Boolean).filter((a, i, L) => a !== '-' || i && L[i - 1] !== '-' && i < L.length - 1); if (!items.length) return; last = document.activeElement;
    M = document.createElement('div'); M.id = 'vaM'; M.tabIndex = -1; M.setAttribute('role', 'menu');
    M.innerHTML = items.map((a, i) => a === '-' ? '<hr>' : a.h ? `<div class="mt">${E(a.h)}</div>` : `<div class="mi${a.off ? ' off' : ''}${a.red ? ' red' : ''}" role="menuitem" data-i="${i}"><span>${E(a.t)}</span>${a.k ? `<kbd>${E(a.k)}</kbd>` : ''}</div>`).join(''); document.body.append(M);
    const r = M.getBoundingClientRect(); M.style.left = Math.max(6, x + r.width > innerWidth - 6 ? x - r.width : x) + 'px'; M.style.top = Math.max(6, Math.min(y, innerHeight - r.height - 8)) + 'px'; M.focus({ preventScroll: true });
    const on = e => { M.querySelectorAll('.on').forEach(q => q.classList.remove('on')); if (e) { e.classList.add('on'); e.scrollIntoView({ block: 'nearest' }); } }, go = e => { const a = items[+e.dataset.i]; if (a.off) return; shut(); a.f(); };
    M.onpointermove = e => on(e.target.closest('.mi:not(.off)')); M.onpointerleave = () => on(null); M.onclick = e => { const b = e.target.closest('.mi'); if (b) go(b); };
    M.key = e => { e.stopImmediatePropagation(); e.preventDefault(); const L = [...M.querySelectorAll('.mi:not(.off)')], i = L.findIndex(q => q.classList.contains('on')); if (e.key === 'Escape') shut(); else if (e.key === 'ArrowDown') on(L[(i + 1) % L.length]); else if (e.key === 'ArrowUp') on(L[(i - 1 + L.length) % L.length]); else if ((e.key === 'Enter' || e.key === ' ') && i >= 0) go(L[i]); };
  };
  document.addEventListener('pointerdown', e => { if (M && !M.contains(e.target)) { shut(); if (e.button === 0) { e.preventDefault(); e.stopPropagation(); } } }, true);
  addEventListener('keydown', e => { if (M) M.key(e); }, true); addEventListener('blur', shut); addEventListener('resize', shut); document.addEventListener('wheel', e => { if (M && !M.contains(e.target)) shut(); }, { capture: true, passive: true });

  // 右鍵：打字的框和選起來的字留系統的選單（剪下、複製、貼上），其他用自己的。vaCtx(e) 由各個畫面給內容
  const typing = t => t.closest && (t.closest('textarea, [contenteditable=true]') || t.closest('input') && !/^(range|checkbox|radio|button|color)$/.test(t.closest('input').type));
  document.addEventListener('contextmenu', e => {
    if (e.target.closest('#vaM')) return e.preventDefault(); if (e.shiftKey && e.ctrlKey || typing(e.target)) return;
    e.preventDefault(); const L = window.vaCtx && vaCtx(e); if (L && L.length) vaMenu(e.clientX, e.clientY, L);
  });

  // ---- 瀏覽器自己的功能：列印、另存、找字、上一頁、縮放、把檔案打開，都不要跑出來
  addEventListener('keydown', e => { const c = e.ctrlKey || e.metaKey, k = e.key.toLowerCase(); if (c && ('pgujhd'.includes(k) && k.length === 1 || k === 'o' || VAAPP && (k === 'n' || k === 't')) || c && k === 's' || c && (k === '0' || k === '=' || k === '-' || k === '+') || e.altKey && (k === 'arrowleft' || k === 'arrowright') || k === 'f3' || k === 'f1' || k === 'f7' || c && k === 'f' && hub) e.preventDefault(); }, true);
  addEventListener('wheel', e => { if (e.ctrlKey) e.preventDefault(); }, { passive: false }); ['mouseup', 'auxclick', 'mousedown'].forEach(n => addEventListener(n, e => { if (e.button === 3 || e.button === 4 || n === 'mousedown' && e.button === 1) e.preventDefault(); }, true));
  addEventListener('dragover', e => { if (!e.defaultPrevented) { e.preventDefault(); e.dataTransfer.dropEffect = 'none'; } }); addEventListener('drop', e => e.preventDefault());
  document.addEventListener('focusin', e => { const t = e.target; if (/^(INPUT|TEXTAREA)$/.test(t.tagName)) { t.spellcheck = false; if (!t.autocomplete) t.autocomplete = 'off'; } });

  // ---- 連結：獨立視窗裡，外面的網站交給平常用的瀏覽器（帳號、書籤都在那裡）；自己的頁面在新的獨立視窗
  if (VAAPP && !window.VAI_REMOTE) {
    const open_ = u => { fetch('/api/open_url', { method: 'POST', headers: { 'X-VA': '1' }, body: JSON.stringify({ url: String(u) }) }).catch(() => { }); };
    window.VAOPEN = open_; const old = window.open.bind(window); window.open = (u, ...a) => { if (!u || u === 'about:blank') return old(u, ...a); open_(u); return null; };
    document.addEventListener('click', e => { const a = e.target.closest && e.target.closest('a[href]'); if (!a || e.defaultPrevented) return; const u = a.getAttribute('href'); if (a.hasAttribute('download') || u[0] === '#') return; if (a.classList.contains('back')) { a.removeAttribute('target'); return; } if (a.target === '_blank' || /^https?:/.test(u) && new URL(u).origin !== location.origin) { e.preventDefault(); open_(u); } });
  }
})();
