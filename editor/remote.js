/* 從其他電腦連進來時才會載入：把「在主電腦開視窗」的動作，換成在這台能用的做法。 */
(() => {
  window.VAI_REMOTE = true; window.VAI_HUB = '/__hub'; window.VAI_HUBNAV = `http://${location.hostname}:9760/`;
  const F = window.fetch.bind(window), J = o => new Response(JSON.stringify(o), { headers: { 'Content-Type': 'application/json' } }), E = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const get = u => F(u).then(r => r.json()); let box;
  const dlg = h => { if (!box) { box = document.createElement('div'); box.id = 'rDlg'; box.style.cssText = 'position:fixed;inset:0;background:#000b;z-index:9999;display:flex;align-items:center;justify-content:center'; box.innerHTML = '<div style="width:640px;max-width:95vw;max-height:88vh;overflow:auto;background:#1b1e26;color:#e6e9ee;border:1px solid #333947;border-radius:12px;padding:20px;font-size:15px"></div>'; box.addEventListener('keydown', e => e.stopPropagation()); document.body.appendChild(box); } box.style.display = 'flex'; box.firstChild.innerHTML = h; return box.firstChild; };
  const shut = () => { if (box) box.style.display = 'none'; };
  const up = (file, qs, on) => new Promise((ok, no) => { const x = new XMLHttpRequest(); x.open('POST', '/__r/up?' + new URLSearchParams({ name: file.name, ...qs })); x.upload.onprogress = e => on(e.loaded / Math.max(1, e.total)); x.onload = () => { let j; try { j = JSON.parse(x.responseText); } catch (e) { j = { error: '上傳失敗' }; } j.path ? ok(j.path) : no(new Error(j.error || '上傳失敗')); }; x.onerror = () => no(new Error('連線中斷，請再試一次')); x.send(file); box._x = x; });
  async function sendAll(files, qs, D) {
    const out = []; files = [...files]; D.innerHTML = '<h2 style="margin:0 0 14px">上傳中</h2><p id="rM"></p><div style="height:8px;background:#0b0c0f;border-radius:4px"><div id="rB" style="height:8px;width:0;background:#ffd400;border-radius:4px"></div></div><p style="color:#9aa3b5">上傳完之前，不要關掉這一頁。</p>';
    for (let i = 0; i < files.length; i++) out.push(await up(files[i], qs, p => { const m = D.querySelector('#rM'); if (m) { m.textContent = `${i + 1}/${files.length}　${files[i].name}　${Math.round(p * 100)}%`; D.querySelector('#rB').style.width = p * 100 + '%'; } })); return out;
  }
  const pick = kind => new Promise(done => {
    const fin = v => { shut(); done(v); };
    if (kind === 'library') { alert('素材庫的位置要在主電腦上換。'); return done([]); }
    const inp = document.createElement('input'); inp.type = 'file'; inp.multiple = true; inp.accept = '.mp4,.mov,.mkv,.m4v,.mts,.webm,.avi,.lrf,video/*';
    if (kind === 'image') { alert('Logo 請在主電腦上選。'); return done([]); }
    const out = kind === 'outdir', folder = out || kind === 'folder', sel = new Set();
    const home = () => { const D = dlg(`<h2 style="margin:0 0 14px">影片在哪裡？</h2><button id="rU" style="display:block;width:100%;height:auto;padding:14px;text-align:left;margin-bottom:10px"><b>這台電腦</b><br><small>上傳到主電腦。檔案大的話要等一下</small></button><button id="rH" style="display:block;width:100%;height:auto;padding:14px;text-align:left"><b>主電腦</b><br><small>直接用主電腦裡的影片，不用上傳</small></button><div style="text-align:right;margin-top:14px"><button id="rX">取消</button></div>`);
      D.querySelector('#rX').onclick = () => fin([]); D.querySelector('#rH').onclick = () => go(''); D.querySelector('#rU').onclick = () => inp.click(); inp.onchange = async () => { if (!inp.files.length) return; try { fin(await sendAll(inp.files, {}, D)); } catch (e) { alert(e.message); home(); } }; };
    const go = async d => { const r = await get('/__r/browse?dir=' + encodeURIComponent(d)); if (r.error) return alert(r.error); if (!d) sel.clear();
      const D = dlg(`<h2 style="margin:0 0 6px">${folder ? '選資料夾' : '選影片'}</h2><p style="color:#9aa3b5;margin:0 0 10px;word-break:break-all">${E(r.dir || '主電腦')}</p><div style="max-height:50vh;overflow:auto;border:1px solid #333947;border-radius:8px">${r.up !== null ? `<div data-d="${E(r.up)}" class="rr">‹ 上一層</div>` : ''}${r.dirs.map(x => `<div data-d="${E(x.p)}" class="rr">📁 ${E(x.n)}</div>`).join('')}${r.files.map(x => folder ? `<div class="rr" style="opacity:.5">${E(x.n)}</div>` : `<label class="rr"><input type="checkbox" value="${E(x.p)}" ${sel.has(x.p) ? 'checked' : ''}> ${E(x.n)} <small style="color:#9aa3b5">${x.mb} MB</small></label>`).join('')}${r.dir && !r.dirs.length && !r.files.length ? '<div class="rr">這裡沒有影片</div>' : ''}</div><div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px"><button id="rB1">返回</button><button id="rOk" class="primary">${folder ? '用這個資料夾' : '選好了'}</button></div>`);
      D.querySelectorAll('[data-d]').forEach(e => e.onclick = () => go(e.dataset.d)); D.querySelectorAll('input').forEach(e => e.onchange = () => e.checked ? sel.add(e.value) : sel.delete(e.value)); D.querySelector('#rB1').onclick = out ? () => fin([]) : home; D.querySelector('#rOk').onclick = () => { if (folder) return r.dir ? fin([r.dir]) : alert('先點進一個資料夾'); sel.size ? fin([...sel]) : alert('先勾選影片'); }; };
    out ? go('') : home();
  });
  async function files(proj, sub) {
    const asset = sub === '素材', r = await get('/__r/files?' + new URLSearchParams({ proj, sub })); if (r.error) return alert(r.error);
    const D = dlg(`<h2 style="margin:0 0 12px">${asset ? '素材' : sub.startsWith('output') ? '成品' : '專案檔案'}</h2>${r.files.length ? `<div style="max-height:52vh;overflow:auto">${r.files.map(f => `<div class="rr" style="display:flex;gap:10px;align-items:center"><span style="flex:1;word-break:break-all">${E(f.f.split('/').pop())} <small style="color:#9aa3b5">${f.mb} MB</small></span><a href="/__r/dl?${new URLSearchParams({ proj, f: f.f })}" style="color:#ffd400;flex:none">下載</a></div>`).join('')}</div>` : '<p>還沒有檔案。</p>'}<div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px">${asset ? '<button id="rA" class="primary">上傳素材</button>' : ''}<button id="rX">關閉</button></div>`);
    D.querySelector('#rX').onclick = shut; if (asset) D.querySelector('#rA').onclick = () => { const i = document.createElement('input'); i.type = 'file'; i.multiple = true; i.accept = 'image/*,video/*'; i.onchange = async () => { try { await sendAll(i.files, { to: 'asset', proj }, D); files(proj, sub); } catch (e) { alert(e.message); files(proj, sub); } }; i.click(); };
  }
  window.fetch = async (u, o) => {
    const s = typeof u === 'string' ? u : u.url, p = s.replace(/^\/__hub/, '').split('?')[0], b = () => { try { return JSON.parse(o.body); } catch (e) { return {}; } };
    if (p === '/api/pick') return J({ paths: await pick(b().kind || 'files') });
    if (p === '/api/open_folder') { files(b().name, b().sub || ''); return J({ ok: true }); }
    if (p === '/api/open_output') { const n = window.VAI_PROJ || (window.VAI_PROJ = (await get('/api/presence')).proj); files(n, b().what === 'shorts' ? 'output/精華短片' : 'output'); return J({ ok: true }); }
    if (p === '/api/open_library' || p === '/api/ai_memes_open') { alert('這個資料夾在主電腦上。要加迷因的話，用「插入 → 我自己找」把檔案拖進來就會存進去。'); return J({ ok: true }); }
    if (p === '/api/claude_login' || p === '/api/claude_install') { alert('請到主電腦上按這個按鈕，登入視窗會開在那裡。'); return J({ error: '要在主電腦上操作' }); }
    const r = await F(u, o); if (r.status === 401) location.reload(); return r;
  };
  document.addEventListener('DOMContentLoaded', () => {
    document.head.insertAdjacentHTML('beforeend', '<style>.rr{display:block;padding:9px 12px;border-bottom:1px solid #2a2f3b;cursor:pointer}.rr:hover{background:#ffffff0d}.rr input{display:inline-block;width:auto;height:auto;margin:0 6px 0 0;vertical-align:middle}#bShortcut{display:none}</style>');
    document.querySelectorAll('a.back').forEach(a => a.href = window.VAI_HUBNAV); const h = document.querySelector('header #bReport');
    if (h) { h.insertAdjacentHTML('beforebegin', '<button class="ghost" id="rOut" title="離開後要重新輸入密碼">登出</button>'); document.querySelector('#rOut').onclick = async () => { await F('/__r/logout', { method: 'POST' }); location.href = '/'; }; }
  });
})();
