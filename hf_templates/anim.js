/* VideoAI 動畫範本：預覽和正式輸出共用這一份。vaiBuild(kind, 參數, 秒數) 會畫好畫面並回傳 GSAP timeline。 */
(function () {
  const COL = { yellow: '#ffe200', red: '#e11e28', blue: '#35a7ff', white: '#ffffff', green: '#46e07a', pink: '#ff5ea8' };
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const units = s => [...String(s)].reduce((n, c) => n + (/[\u2E80-\uFFEF]/.test(c) ? 1 : /[A-Z0-9%@&$]/.test(c) ? .84 : /[ .,:;!|'il]/.test(c) ? .4 : .7), 0);
  const fit = (s, px, max) => Math.floor(Math.min(px, max / Math.max(.5, units(s))));
  const rng = seed => () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const num = s => { const m = /\d[\d,]*(?:\.\d+)?/.exec(s); if (!m) return null; const raw = m[0], v = parseFloat(raw.replace(/,/g, '')), dec = (raw.split('.')[1] || '').length; return { pre: s.slice(0, m.index), suf: s.slice(m.index + raw.length), v, dec, comma: raw.includes(',') }; };
  const show = (n, v) => { let t = v.toFixed(n.dec); if (n.comma) { const [i, d] = t.split('.'); t = i.replace(/\B(?=(\d{3})+$)/g, ',') + (d ? '.' + d : ''); } return n.pre + t + n.suf; };
  const split = (s, re) => String(s || '').split(re).map(x => x.trim()).filter(Boolean);

  const T = {
    title(H, p, tl, D, C) {
      const a = fit(p.text, 210, 1480), b = fit(p.sub, 84, 1300), y = p.sub ? 60 : 130;
      H(`<div class="a c o" id="t" style="top:${y}px;font-size:${a}px;--sw:${a * .15}px;color:${C}">${[...p.text].map(c => `<span style="display:inline-block;white-space:pre">${esc(c)}</span>`).join('')}</div>
        <div class="box" id="l" style="left:300px;right:300px;top:${y + a * 1.22}px;height:12px;background:#e11e28"></div>
        <div class="a c o" id="s" style="top:${y + a * 1.22 + 36}px;font-size:${b}px;--sw:${b * .15}px">${esc(p.sub)}</div>`);
      const n = [...p.text].length;
      tl.from('#t span', { scale: 2.4, opacity: 0, y: -40, duration: .38, ease: 'back.out(1.6)', stagger: Math.min(.06, .5 / Math.max(1, n)) }, 0)
        .from('#l', { scaleX: 0, duration: .35, ease: 'power3.out' }, .45).from('#s', { y: 50, opacity: 0, duration: .35, ease: 'power3.out' }, .6);
    },
    lower(H, p, tl, D, C) {
      const a = fit(p.text, 104, 900), b = fit(p.sub, 54, 900);
      H(`<div class="box" id="k" style="left:10px;top:30px;width:22px;height:210px;border-radius:8px;background:${C}"></div>
        <div id="w" style="position:absolute;left:44px;top:30px;width:1040px;height:210px;overflow:hidden"><div class="box dark" id="b" style="inset:0;border-radius:12px"></div>
        <div class="a" id="t" style="left:44px;top:${p.sub ? 24 : 50}px;font-size:${a}px">${esc(p.text)}</div><div class="a" id="s" style="left:46px;top:138px;font-size:${b}px;color:${C}">${esc(p.sub)}</div></div>`);
      tl.from('#k', { scaleY: 0, duration: .25, ease: 'power3.out' }, 0).from('#b', { xPercent: -101, duration: .4, ease: 'power3.out' }, .15)
        .from('#t', { x: -80, opacity: 0, duration: .35, ease: 'power3.out' }, .35).from('#s', { x: -80, opacity: 0, duration: .35, ease: 'power3.out' }, .48);
    },
    price(H, p, tl, D, C) {
      const n = num(p.value), a = fit(p.value, 210, 930), b = fit(p.label, 84, 1000), c = fit(p.note, 66, 1000);
      H(`<div class="box dark" id="b" style="inset:10px;border:6px solid ${C}"></div><div class="a c" id="l" style="top:44px;font-size:${b}px">${esc(p.label)}</div>
        <div class="a c o" id="v" style="top:${(p.label ? 268 : 230) - a * .575}px;font-size:${a}px;--sw:${a * .1}px;color:${C}">${esc(p.value)}</div><div class="a c" id="n" style="top:404px;font-size:${c}px;opacity:.9">${esc(p.note)}</div>`);
      tl.from('#b', { scale: .7, opacity: 0, duration: .35, ease: 'back.out(1.7)' }, 0).from('#l', { y: 30, opacity: 0, duration: .3 }, .15).from('#v', { opacity: 0, duration: .15 }, .25);
      if (n) { const o = { v: 0 }, e = document.querySelector('#v'); tl.to(o, { v: n.v, duration: Math.min(1.1, D * .4), ease: 'power2.out', onUpdate: () => { e.textContent = show(n, o.v); } }, .25).set({}, {}, '>'); }
      const k = Math.min(1.1, D * .4) + .25;
      tl.to('#v', { scale: 1.1, duration: .12, yoyo: true, repeat: 1 }, k).from('#n', { y: 24, opacity: 0, duration: .3 }, k + .1);
    },
    rank(H, p, tl, D, C) {
      const a = fit(p.rank, 230, 1000), b = fit(p.text, 130, 1040), c = fit(p.note, 72, 1000);
      H(`<div class="a c o" id="r" style="top:10px;font-size:${a}px;--sw:${a * .14}px;color:${C}">${esc(p.rank)}</div><div class="box" id="l" style="left:80px;right:80px;top:286px;height:178px;background:#e11e28;transform:skewX(-8deg)"></div>
        <div class="a c" id="t" style="top:${375 - b * .575}px;font-size:${b}px;text-shadow:4px 5px 0 rgba(0,0,0,.45)">${esc(p.text)}</div><div class="a c o" id="n" style="top:484px;font-size:${c}px;--sw:${c * .16}px">${esc(p.note)}</div>`);
      tl.from('#r', { scale: 3, opacity: 0, duration: .35, ease: 'power4.in' }, 0).to('#r', { x: 8, duration: .04, yoyo: true, repeat: 5 }, .35).set('#r', { x: 0 }, .62)
        .from('#l', { scaleX: 0, duration: .32, ease: 'power3.out' }, .5).from('#t', { x: 160, opacity: 0, duration: .35, ease: 'power3.out' }, .65).from('#n', { y: 26, opacity: 0, duration: .3 }, .95);
    },
    bars(H, p, tl, D, C) {
      const rows = split(p.rows, /[;；\n]/).map(r => r.split(/[:：]/)).filter(r => r.length > 1).slice(0, 6).map(r => ({ a: r[0].trim(), b: r.slice(1).join(':').trim() })).map(r => ({ ...r, n: num(r.b) })).filter(r => r.n);
      const top = Math.max(1e-9, ...rows.map(r => r.n.v)), a = fit(p.text, 84, 1300), st = Math.min(150, 640 / Math.max(1, rows.length));
      H(`<div class="box dark" id="b" style="left:10px;right:10px;top:10px;height:${196 + rows.length * st}px"></div><div class="a c" id="t" style="top:44px;font-size:${a}px">${esc(p.text)}</div>` + rows.map((r, i) => {
        const y = 176 + i * st, w = 1340, hi = r.n.v === top; return `<div class="a" id="n${i}" style="left:80px;top:${y}px;font-size:${fit(r.a, 54, 800)}px">${esc(r.a)}</div><div class="a" id="v${i}" style="right:80px;top:${y}px;font-size:${fit(r.b, 56, 480)}px;color:${hi ? C : '#fff'}">${esc(r.b)}</div>
        <div class="box" style="left:80px;top:${y + 70}px;width:${w}px;height:34px;background:#ffffff1f"></div><div class="box" id="r${i}" style="left:80px;top:${y + 70}px;width:${Math.max(34, w * r.n.v / top)}px;height:34px;background:${hi ? C : '#5c8eff'};transform-origin:0 50%"></div>`; }).join(''));
      tl.from('#b', { scale: .9, opacity: 0, duration: .3, ease: 'power3.out' }, 0).from('#t', { y: 24, opacity: 0, duration: .3 }, .12);
      rows.forEach((r, i) => { const t = .3 + i * .16; tl.from('#n' + i, { opacity: 0, x: -30, duration: .3 }, t).from('#r' + i, { scaleX: 0, duration: .8, ease: 'power3.out' }, t).from('#v' + i, { opacity: 0, duration: .25 }, t + .5); });
    },
    list(H, p, tl, D, C) {
      const rows = split(p.rows, /[;；\n]/).slice(0, 6), a = fit(p.text, 100, 1040), st = Math.min(118, 590 / Math.max(1, rows.length));
      H(`<div class="box dark" id="b" style="left:10px;right:10px;top:10px;height:${210 + rows.length * st}px"></div><div class="a" id="t" style="left:70px;top:46px;font-size:${a}px;color:${C}">${esc(p.text)}</div>` + rows.map((r, i) => `<div id="r${i}" class="a" style="left:70px;top:${186 + i * st}px;font-size:${fit(r, 72, 950)}px"><span style="display:inline-block;width:34px;height:34px;border-radius:50%;background:#e11e28;margin-right:26px"></span>${esc(r)}</div>`).join(''));
      const gap = Math.min(.6, Math.max(.18, (D - 1.6) / Math.max(1, rows.length)));
      tl.from('#b', { scale: .9, opacity: 0, duration: .3, ease: 'power3.out' }, 0).from('#t', { x: -50, opacity: 0, duration: .3 }, .15);
      rows.forEach((r, i) => tl.from('#r' + i, { x: -90, opacity: 0, duration: .35, ease: 'power3.out' }, .45 + i * gap));
    },
    vs(H, p, tl, D, C) {
      const f = (x, m) => fit(x, m, 700);
      H(`<div class="box" id="l" style="left:10px;top:60px;width:830px;height:440px;background:rgba(22,60,150,.92)"></div><div class="box" id="r" style="right:10px;top:60px;width:830px;height:440px;background:rgba(190,24,36,.92)"></div>
        <div class="a" id="lt" style="left:10px;width:760px;text-align:center;top:140px;font-size:${f(p.left, 130)}px">${esc(p.left)}</div><div class="a" id="ln" style="left:10px;width:760px;text-align:center;top:330px;font-size:${f(p.lnote, 76)}px;color:${C}">${esc(p.lnote)}</div>
        <div class="a" id="rt" style="right:10px;width:760px;text-align:center;top:140px;font-size:${f(p.right, 130)}px">${esc(p.right)}</div><div class="a" id="rn" style="right:10px;width:760px;text-align:center;top:330px;font-size:${f(p.rnote, 76)}px;color:${C}">${esc(p.rnote)}</div>
        <div class="a c o" id="v" style="top:150px;font-size:220px;--sw:32px;color:${C}">VS</div>`);
      tl.from(['#l', '#lt'], { x: -900, duration: .42, ease: 'power3.out' }, 0).from(['#r', '#rt'], { x: 900, duration: .42, ease: 'power3.out' }, 0)
        .from('#v', { scale: 4, opacity: 0, duration: .28, ease: 'power4.in' }, .38).to(['#l', '#r'], { y: 8, duration: .04, yoyo: true, repeat: 3 }, .66).from('#ln', { opacity: 0, y: 26, duration: .3 }, .85).from('#rn', { opacity: 0, y: 26, duration: .3 }, 1);
    },
    badge(H, p, tl, D, C) {
      let pts = ''; for (let i = 0; i < 40; i++) { const r = i % 2 ? 252 : 300, a = i * Math.PI / 20; pts += `${310 + r * Math.cos(a)},${310 + r * Math.sin(a)} `; }
      const a = fit(p.text, 220, 440), b = fit(p.sub, 76, 400);
      H(`<svg id="s" style="position:absolute;inset:0;transform-origin:310px 310px" width="620" height="620"><polygon points="${pts}" fill="#e11e28" stroke="#fff" stroke-width="12"/><circle cx="310" cy="310" r="226" fill="none" stroke="${C}" stroke-width="8"/></svg>
        <div class="a c o" id="t" style="top:${(p.sub ? 270 : 310) - a * .575}px;font-size:${a}px;--sw:${a * .13}px;color:${C}">${esc(p.text)}</div><div class="a c" id="n" style="top:396px;font-size:${b}px">${esc(p.sub)}</div>`);
      tl.from('#s', { scale: 0, rotation: -120, duration: .5, ease: 'back.out(1.6)' }, 0).from('#t', { scale: 0, duration: .4, ease: 'back.out(2.2)' }, .28).from('#n', { opacity: 0, y: 20, duration: .25 }, .55)
        .to('#s', { rotation: 24, duration: Math.max(.3, D - .5), ease: 'none' }, .5);
    },
    cta(H, p, tl, D, C) {
      const a = fit(p.text, 84, 560), b = fit(p.btn, 80, 300);
      H(`<div class="box" id="b" style="inset:20px 10px;background:#fff;border-radius:110px;box-shadow:0 10px 24px rgba(0,0,0,.35)"></div><div class="a" id="t" style="left:80px;top:${130 - a * .575}px;font-size:${a}px;color:#14161f">${esc(p.text)}</div>
        <div class="box" id="r" style="right:44px;top:50px;width:380px;height:160px;border-radius:80px;background:#e11e28"></div><div class="a" id="x" style="right:44px;width:380px;text-align:center;top:${130 - b * .575}px;font-size:${b}px">${esc(p.btn)}</div>
        <svg id="m" style="position:absolute;left:880px;top:150px" width="100" height="110" viewBox="0 0 24 26"><path d="M4 2l15 12-7 .8L16 22l-3.4 1.6L8.8 16 4 20z" fill="#fff" stroke="#000" stroke-width="1.6"/></svg>`);
      tl.from('#b', { scale: .2, opacity: 0, duration: .4, ease: 'back.out(1.6)' }, 0).from('#t', { opacity: 0, x: -30, duration: .25 }, .25).from(['#r', '#x'], { scale: 0, duration: .35, ease: 'back.out(1.8)' }, .3)
        .from('#m', { x: 260, y: 160, opacity: 0, duration: .5, ease: 'power2.out' }, .7).to('#m', { scale: .8, duration: .1, yoyo: true, repeat: 1 }, 1.2).to(['#r', '#x'], { scale: .9, duration: .1, yoyo: true, repeat: 1 }, 1.2).to('#r', { backgroundColor: '#3a3f52', duration: .15 }, 1.36);
    },
    bubble(H, p, tl, D, C) {
      const words = [...p.text], two = units(p.text) > 15, a = fit(p.text, 72, two ? 1900 : 960);
      H(`<div class="box" id="b" style="left:150px;top:20px;width:1040px;height:${two ? 300 : 230}px;background:#fff;border-radius:46px"></div><div id="i" style="position:absolute;left:10px;top:60px;width:120px;height:120px;border-radius:50%;background:${C};color:#14161f;font-size:70px;text-align:center;line-height:120px">${esc([...(p.name || '友')][0])}</div>
        <div class="a" id="n" style="left:200px;top:44px;font-size:46px;color:#6b7288">${esc(p.name)}</div><div id="t" style="position:absolute;left:200px;top:112px;width:960px;font-size:${a}px;line-height:1.2;color:#14161f">${words.map(c => `<span>${esc(c)}</span>`).join('')}</div>`);
      tl.from('#i', { scale: 0, duration: .3, ease: 'back.out(2)' }, 0).from('#b', { scale: 0, transformOrigin: '0% 30%', duration: .35, ease: 'back.out(1.5)' }, .15).from('#n', { opacity: 0, duration: .2 }, .4).from('#t span', { opacity: 0, duration: .01, stagger: Math.min(.05, 1.4 / words.length) }, .5);
    },
    count(H, p, tl, D, C) {
      const n = Math.max(1, Math.min(10, parseInt(p.from) || 3)), one = D / n, L = 2 * Math.PI * 210;
      H(`<svg style="position:absolute;inset:0" width="500" height="500"><circle cx="250" cy="250" r="236" fill="rgba(10,13,24,.82)"/><circle id="c" cx="250" cy="250" r="210" fill="none" stroke="${C}" stroke-width="26" stroke-linecap="round" stroke-dasharray="${L}" transform="rotate(-90 250 250)"/></svg>` + Array.from({ length: n }, (_, i) => `<div class="a c o" id="d${i}" style="top:80px;font-size:290px;--sw:30px;opacity:0">${n - i}</div>`).join(''));
      for (let i = 0; i < n; i++) { tl.fromTo('#d' + i, { scale: 1.9, opacity: 0 }, { scale: 1, opacity: 1, duration: Math.min(.25, one * .4), ease: 'power3.out' }, i * one).set('#d' + i, { opacity: i === n - 1 ? 1 : 0 }, (i + 1) * one - .02).fromTo('#c', { strokeDashoffset: 0 }, { strokeDashoffset: L, duration: one - .04, ease: 'none', immediateRender: false }, i * one); }
    },
    confetti(H, p, tl, D, C) {
      const r = rng(7), cols = [C, '#e11e28', '#35a7ff', '#46e07a', '#ff5ea8', '#fff'], N = 130, a = fit(p.text, 230, 1700);
      let h = ''; for (let i = 0; i < N; i++) h += `<div id="p${i}" style="position:absolute;left:${i % 2 ? 1900 : 0}px;top:1040px;width:${14 + r() * 18}px;height:${20 + r() * 26}px;background:${cols[i % cols.length]};border-radius:${i % 5 ? 3 : 30}px"></div>`;
      H(h + `<div class="a c o" id="t" style="top:${540 - a * .6}px;font-size:${a}px;--sw:${a * .15}px;color:${C}">${esc(p.text)}</div>`);
      for (let i = 0; i < N; i++) { const s = i % 2 ? -1 : 1, x = s * (150 + r() * 1500), up = 500 + r() * 620, d0 = r() * .35, up_t = .6 + r() * .4, fall = Math.max(1, D - d0 - up_t);
        tl.to('#p' + i, { x, duration: up_t + fall, ease: 'power2.out' }, d0).to('#p' + i, { y: -up, duration: up_t, ease: 'power2.out' }, d0).to('#p' + i, { y: 120, duration: fall, ease: 'power1.in' }, d0 + up_t).to('#p' + i, { rotation: (r() - .5) * 1600, rotationX: (r() - .5) * 1400, duration: up_t + fall, ease: 'none' }, d0); }
      tl.from('#t', { scale: 0, rotation: -8, duration: .5, ease: 'back.out(2)' }, .15).to('#t', { scale: 1.05, duration: .5, yoyo: true, repeat: Math.max(1, Math.floor((D - .7) / .5) - 1), ease: 'sine.inOut' }, .7);
    },
    circle(H, p, tl, D, C) {
      const b = fit(p.text, 84, 640);
      H(`<svg style="position:absolute;inset:0" width="700" height="560" fill="none" stroke="${C}" stroke-width="16" stroke-linecap="round"><path id="c" pathLength="1" stroke-dasharray="1" d="M350 34C120 26 26 120 34 220c8 116 150 176 326 172 190-4 306-78 304-186C662 92 520 20 300 48"/></svg><div class="a c o" id="t" style="top:430px;font-size:${b}px;--sw:${b * .16}px;color:${C}">${esc(p.text)}</div>`);
      tl.fromTo('#c', { strokeDashoffset: 1 }, { strokeDashoffset: 0, duration: .6, ease: 'power2.inOut' }, 0).from('#t', { y: 26, opacity: 0, duration: .3 }, .5);
    },
    type(H, p, tl, D, C) {
      const cs = [...p.text], a = fit(p.text, 150, 1240), step = Math.min(.12, (D * .55) / Math.max(1, cs.length));
      H(`<div class="box dark" id="b" style="inset:20px"></div><div class="a c" id="t" style="top:${150 - a * .575}px;font-size:${a}px">${cs.map(c => `<span style="white-space:pre">${esc(c)}</span>`).join('')}<i id="k" style="display:inline-block;width:${a * .08}px;height:${a * .95}px;background:${C};margin-left:10px;vertical-align:-12%"></i></div>`);
      tl.from('#b', { scaleX: .1, opacity: 0, duration: .25, ease: 'power3.out' }, 0).set('#t span', { display: 'none' }, 0); cs.forEach((_, i) => tl.set('#t span:nth-child(' + (i + 1) + ')', { display: 'inline' }, .3 + i * step));
      for (let t = .3 + step * cs.length; t < D - .3; t += .5) tl.set('#k', { opacity: 0 }, t + .25).set('#k', { opacity: 1 }, t + .5);
    },
    shake(H, p, tl, D, C) {
      const a = fit(p.text, 330, 1500), r = rng(5); let l = '';
      for (let i = 0; i < 70; i++) { const g = i * Math.PI / 35 + r() * .06, w = .012 + r() * .02, q = .62 + r() * .15; l += `<polygon points="${800 + 1300 * Math.cos(g - w)},${300 + 700 * Math.sin(g - w)} ${800 + 1300 * Math.cos(g + w)},${300 + 700 * Math.sin(g + w)} ${800 + 800 * q * Math.cos(g)},${300 + 300 * q * Math.sin(g)}"/>`; }
      H(`<svg id="l" style="position:absolute;inset:0" width="1600" height="600" fill="#fff" opacity=".9">${l}</svg><div class="a c o" id="t" style="top:${300 - a * .575}px;font-size:${a}px;--sw:${a * .15}px;color:${C}">${esc(p.text)}</div>`);
      tl.from('#t', { scale: 5, opacity: 0, duration: .22, ease: 'power4.in' }, 0).set('#l', { opacity: 0 }, 0).set('#l', { opacity: .9 }, .22);
      for (let i = 0; i < 12; i++) { const k = 26 * (1 - i / 12); tl.set('#t', { x: (r() - .5) * 2 * k, y: (r() - .5) * 2 * k, rotation: (r() - .5) * k * .2 }, .22 + i * .04); }
      tl.set('#t', { x: 0, y: 0, rotation: 0 }, .7).to('#l', { opacity: 0, duration: .5 }, .6).to('#t', { scale: 1.06, duration: Math.max(.3, D - 1), ease: 'none' }, .7);
    },
    news(H, p, tl, D, C) {
      const a = fit(p.text, 100, 1330), b = fit(p.sub || '快訊', 92, 300), n = p.note || p.text;
      H(`<div style="position:absolute;left:20px;top:30px;width:1760px;height:150px;overflow:hidden"><div class="box" id="b" style="inset:0;border-radius:0;background:#fafafa"></div><div class="box" id="r" style="left:0;top:0;width:350px;height:150px;border-radius:0;background:#d6121e"></div>
        <div class="a" id="s" style="left:0;width:350px;text-align:center;top:${75 - b * .575}px;font-size:${b}px">${esc(p.sub || '快訊')}</div><div class="a" id="t" style="left:390px;top:${75 - a * .575}px;font-size:${a}px;color:#14161f">${esc(p.text)}</div></div>
        <div id="w" style="position:absolute;left:20px;top:180px;width:1760px;height:62px;overflow:hidden;background:#12389a"><div class="a" id="m" style="left:0;top:7px;font-size:42px">${(esc(n) + '　●　').repeat(12)}</div></div>`);
      tl.from('#r', { xPercent: -101, duration: .3, ease: 'power3.out' }, 0).from('#b', { scaleX: 0, transformOrigin: '0 50%', duration: .35, ease: 'power3.out' }, .15).from('#s', { opacity: 0, scale: 1.8, duration: .25 }, .2).from('#t', { x: 200, opacity: 0, duration: .35, ease: 'power3.out' }, .4).from('#w', { scaleY: 0, transformOrigin: '50% 0', duration: .25 }, .5).fromTo('#m', { x: 0 }, { x: -150 * D, duration: D, ease: 'none' }, 0);
    },
    neon(H, p, tl, D, C) {
      const a = fit(p.text, 220, 1180), g = C === '#ffffff' ? '#ff2fa8' : C;
      H(`<div class="a c" id="g" style="top:${220 - a * .575}px;font-size:${a}px;color:${g};filter:blur(26px);-webkit-text-stroke:16px ${g}">${esc(p.text)}</div><div class="a c" id="t" style="top:${220 - a * .575}px;font-size:${a}px;color:#fff;-webkit-text-stroke:10px ${g};paint-order:stroke fill;filter:drop-shadow(0 0 10px ${g})">${esc(p.text)}</div><div class="box" id="f" style="inset:40px;border:10px solid ${g};border-radius:50px;box-shadow:0 0 34px ${g},inset 0 0 34px ${g}"></div>`);
      tl.set(['#g', '#f'], { opacity: 0 }, 0).set('#t', { opacity: .18 }, 0);
      [[.15, 1], [.2, 0], [.3, 1], [.34, .2], [.42, 1], [.46, 0], [.62, 1]].forEach(([t, o]) => tl.set(['#g', '#f'], { opacity: o }, t).set('#t', { opacity: Math.max(.18, o) }, t));
      if (D > 2.2) tl.set(['#g', '#f'], { opacity: .25 }, D * .6).set(['#g', '#f'], { opacity: 1 }, D * .6 + .07).set(['#g', '#f'], { opacity: .4 }, D * .6 + .13).set(['#g', '#f'], { opacity: 1 }, D * .6 + .2);
    },
    glitch(H, p, tl, D, C) {
      const a = fit(p.text, 230, 1240), r = rng(11), st = `top:${200 - a * .575}px;font-size:${a}px`;
      H(`<div class="a c" id="x1" style="${st};color:#00f0ff;opacity:.85">${esc(p.text)}</div><div class="a c" id="x2" style="${st};color:#ff005a;opacity:.85">${esc(p.text)}</div><div class="a c o" id="t" style="${st};--sw:${a * .08}px;color:${C}">${esc(p.text)}</div><div class="a c o" id="s" style="${st};--sw:${a * .08}px;color:${C};opacity:0">${esc(p.text)}</div>`);
      const burst = (t0, n) => { for (let i = 0; i < n; i++) { const t = t0 + i * .05, y = 10 + r() * 70; tl.set('#x1', { x: -(8 + r() * 36), y: (r() - .5) * 14 }, t).set('#x2', { x: 8 + r() * 36, y: (r() - .5) * 14 }, t).set('#t', { x: (r() - .5) * 18, opacity: r() < .2 ? .3 : 1 }, t).set('#s', { opacity: 1, x: (r() - .5) * 160, clipPath: `inset(${y}% 0 ${Math.max(0, 88 - y)}% 0)` }, t); } const e = t0 + n * .05; tl.set('#x1', { x: -7, y: 0 }, e).set('#x2', { x: 7, y: 0 }, e).set('#t', { x: 0, opacity: 1 }, e).set('#s', { opacity: 0 }, e); };
      burst(0, 10); for (let t = 1.2; t < D - .5; t += .95) burst(t, 5);
    },
    flip(H, p, tl, D, C) {
      const a = fit(p.text, 190, 560), b = fit(p.sub, 70, 540), h = Math.min(1.1, D * .35), face = 'position:absolute;inset:40px;border-radius:44px;border:12px solid #fff;box-shadow:0 14px 30px rgba(0,0,0,.45)';
      H(`<div id="k" style="position:absolute;inset:0"><div style="${face};background:linear-gradient(135deg,#23307a,#0d1230)"></div><div class="a c o" style="top:120px;font-size:420px;--sw:30px;color:${C}">？</div></div>
        <div id="f" style="position:absolute;inset:0"><div style="${face};background:linear-gradient(135deg,#ff4a3d,#c10e1c)"></div><div class="a c o" style="top:${(p.sub ? 320 : 370) - a * .575}px;font-size:${a}px;--sw:${a * .13}px;color:${C}">${esc(p.text)}</div><div class="a c" style="top:500px;font-size:${b}px">${esc(p.sub)}</div></div>`);
      tl.set('#f', { opacity: 0, scaleX: 0 }, 0).from('#k', { scale: .2, opacity: 0, duration: .35, ease: 'back.out(1.6)' }, 0).to('#k', { rotation: 4, duration: .07, yoyo: true, repeat: Math.max(1, Math.floor((h - .45) / .07) | 1), ease: 'sine.inOut' }, .4)
        .to('#k', { scaleX: 0, rotation: 0, duration: .16, ease: 'power2.in' }, h).set('#k', { opacity: 0 }, h + .16).set('#f', { opacity: 1 }, h + .16).to('#f', { scaleX: 1, duration: .3, ease: 'back.out(2)' }, h + .16).to('#f', { scale: 1.07, duration: .13, yoyo: true, repeat: 1 }, h + .5);
    },
    stamp(H, p, tl, D, C) {
      const a = fit(p.text, 220, 860), w = Math.min(980, units(p.text) * a + 170), g = C === '#ffe200' ? '#e11e28' : C;
      H(`<div id="k" style="position:absolute;left:${550 - w / 2}px;top:90px;width:${w}px;height:330px;transform:rotate(-9deg)"><div class="box" style="inset:0;border:20px solid ${g};border-radius:34px;background:rgba(255,255,255,.93)"></div><div class="box" style="inset:32px;border:5px solid ${g};border-radius:16px"></div><div class="a c" style="top:${165 - a * .575}px;font-size:${a}px;color:${g}">${esc(p.text)}</div></div>`);
      tl.from('#k', { scale: 3.4, opacity: 0, duration: .24, ease: 'power4.in' }, .08).to('#k', { scale: .94, duration: .06, yoyo: true, repeat: 1 }, .32).to('#k', { x: 7, duration: .035, yoyo: true, repeat: 5 }, .34);
    },
    chat(H, p, tl, D, C) {
      const f = s => { const u = units(s), z = Math.min(76, 760 / Math.max(1, u)); return [Math.max(z, 40), Math.min(900, u * z + 110)]; }, [a, wa] = f(p.left), [b, wb] = f(p.right), m = Math.min(1.3, D * .38);
      H(`<div id="l" style="position:absolute;left:10px;top:20px;width:${wa}px;height:180px"><div class="box" style="inset:0;background:#fff;border-radius:60px 60px 60px 12px"></div><div class="a c" style="top:${90 - a * .575}px;font-size:${a}px;color:#14161f">${esc(p.left)}</div></div>
        <div id="d" style="position:absolute;right:10px;top:240px;width:230px;height:120px"><div class="box" style="inset:0;background:#46e07a;border-radius:60px 60px 12px 60px"></div>${[0, 1, 2].map(i => `<i id="d${i}" style="position:absolute;left:${54 + i * 46}px;top:46px;width:28px;height:28px;border-radius:50%;background:#0b3d1c"></i>`).join('')}</div>
        <div id="r" style="position:absolute;right:10px;top:240px;width:${wb}px;height:180px"><div class="box" style="inset:0;background:#46e07a;border-radius:60px 60px 12px 60px"></div><div class="a c" style="top:${90 - b * .575}px;font-size:${b}px;color:#0b2413">${esc(p.right)}</div></div>`);
      tl.from('#l', { scale: 0, transformOrigin: '0 100%', duration: .32, ease: 'back.out(1.6)' }, 0).set('#r', { opacity: 0 }, 0).from('#d', { scale: 0, transformOrigin: '100% 100%', duration: .22 }, .55);
      [0, 1, 2].forEach(i => tl.to('#d' + i, { y: -14, duration: .14, yoyo: true, repeat: 1 }, .75 + i * .1)); tl.set('#d', { opacity: 0 }, m).set('#r', { opacity: 1 }, m).from('#r', { scale: 0, transformOrigin: '100% 100%', duration: .32, ease: 'back.out(1.6)', immediateRender: false }, m);
    },
    ticket(H, p, tl, D, C) {
      const a = fit(p.text, 210, 700), b = fit(p.sub, 66, 700), h = Math.min(.9, D * .3);
      H(`<div id="k" style="position:absolute;inset:0"><div class="box" style="inset:30px;background:#fff6de;border:14px solid #d2101a;border-radius:26px"></div><div class="a c o" id="t" style="top:${(p.sub ? 200 : 235) - a * .575}px;font-size:${a}px;--sw:${a * .12}px;color:${C}">${esc(p.text)}</div><div class="a c" style="top:326px;font-size:${b}px;color:#d2101a">${esc(p.sub)}</div>
        <div id="v" style="position:absolute;left:44px;top:44px;right:44px;bottom:44px;background:repeating-linear-gradient(45deg,#d2101a 0 34px,#b50c15 34px 68px);border-radius:12px"><div class="a c" style="top:98px;font-size:130px;color:#fff6de">一番賞</div><div class="a c" style="top:256px;font-size:44px;color:#ffd9a0">撕 開 揭 曉</div></div></div>`);
      tl.from('#k', { y: 90, opacity: 0, scale: .8, duration: .3, ease: 'back.out(1.5)' }, 0).to('#k', { rotation: 1.6, duration: .06, yoyo: true, repeat: 5 }, h - .36).fromTo('#v', { clipPath: 'inset(0% 0% 0% 0%)' }, { clipPath: 'inset(0% 0% 0% 100%)', duration: .4, ease: 'power2.in' }, h).to('#v', { x: 60, rotation: 3, duration: .4 }, h).from('#t', { scale: .5, duration: .35, ease: 'back.out(2.4)' }, h + .3);
    },
    what(H, p, tl, D, C) {
      const a = fit(p.text, 100, 760), r = rng(3), qs = [[90, 190, 150, -18], [250, 60, 240, -8], [440, 10, 330, 6], [660, 110, 190, 20]];
      H(qs.map((q, i) => `<div class="a o" id="q${i}" style="left:${q[0]}px;top:${q[1]}px;font-size:${q[2]}px;--sw:${q[2] * .13}px;color:${i % 2 ? '#fff' : C}">？</div>`).join('') + `<div class="a c o" id="t" style="top:430px;font-size:${a}px;--sw:${a * .16}px">${esc(p.text)}</div>`);
      qs.forEach((q, i) => tl.from('#q' + i, { scale: 0, rotation: q[3] * 4, duration: .32, ease: 'back.out(2.2)' }, i * .11).fromTo('#q' + i, { rotation: q[3] }, { rotation: -q[3] * .5, y: -16 - r() * 14, duration: .55, yoyo: true, repeat: Math.max(1, Math.floor(D / .55)), ease: 'sine.inOut', immediateRender: false }, .5 + i * .06)); tl.from('#t', { y: 50, opacity: 0, duration: .3, ease: 'power3.out' }, .42);
    },
    marker(H, p, tl, D, C) {
      const a = fit(p.text, 170, 1280), w = Math.min(1340, units(p.text) * a + 60), b = C === '#ffffff' ? '#ffe200' : C;
      H(`<div class="box" id="b" style="left:${700 - w / 2}px;top:${150 - a * .3}px;width:${w}px;height:${a * .98}px;border-radius:8px;background:${b};transform:skewX(-10deg) rotate(-1deg);transform-origin:0 50%"></div><div class="a c" id="t" style="top:${150 - a * .575}px;font-size:${a}px;color:#fff;-webkit-text-stroke:${a * .1}px #000;paint-order:stroke fill">${esc(p.text)}</div>`);
      tl.from('#t', { opacity: 0, y: 26, duration: .25, ease: 'power3.out' }, 0).from('#b', { scaleX: 0, duration: .5, ease: 'power2.inOut' }, .3);
    },
    wave(H, p, tl, D, C) {
      const cs = [...p.text], a = fit(p.text, 200, 1360), cols = [C, '#fff'];
      H(`<div class="a c" id="t" style="top:${190 - a * .575}px;font-size:${a}px">${cs.map((c, i) => `<span class="o" style="--sw:${a * .15}px;display:inline-block;white-space:pre;color:${cols[i % 2]}">${esc(c)}</span>`).join('')}</div>`);
      const g = Math.min(.08, .6 / Math.max(1, cs.length)); tl.from('#t span', { y: 200, opacity: 0, scale: .4, duration: .4, ease: 'back.out(2)', stagger: g }, 0);
      for (let t = .4 + g * cs.length + .15; t < D - .6; t += 1) tl.to('#t span', { y: -44, duration: .18, yoyo: true, repeat: 1, ease: 'sine.inOut', stagger: .05 }, t);
    },
    progress(H, p, tl, D, C) {
      const n = num(p.value) || { pre: '', suf: '%', v: 100, dec: 0 }, k = Math.max(0, Math.min(1, n.v / (/%|％|趴/.test(p.value) || n.v <= 100 ? 100 : n.v))), a = fit(p.text, 84, 820), L = Math.min(1.6, D * .55), o = { v: 0 };
      H(`<div class="box dark" id="b" style="inset:10px"></div><div class="a" id="t" style="left:70px;top:${92 - a * .575}px;font-size:${a}px">${esc(p.text)}</div><div class="a" id="v" style="right:70px;top:${88 - 55}px;font-size:96px;color:${C}">${esc(p.value)}</div><div class="box" style="left:70px;right:70px;top:176px;height:64px;border-radius:32px;background:#ffffff24"></div><div class="box" id="r" style="left:70px;top:176px;width:1160px;height:64px;border-radius:32px;background:${C};clip-path:inset(0 ${100 - k * 100}% 0 0 round 32px)"></div>`);
      tl.from('#b', { scale: .85, opacity: 0, duration: .28, ease: 'power3.out' }, 0).fromTo('#r', { clipPath: 'inset(0 100% 0 0 round 32px)' }, { clipPath: `inset(0 ${100 - k * 100}% 0 0 round 32px)`, duration: L, ease: 'power2.inOut' }, .25).to(o, { v: n.v, duration: L, ease: 'power2.inOut', onUpdate: () => { document.querySelector('#v').textContent = show(n, o.v); } }, .25).to('#v', { scale: 1.15, duration: .12, yoyo: true, repeat: 1 }, .25 + L);
    },
    arrow(H, p, tl, D, C) {
      const a = fit(p.text, 130, 760);
      H(`<div class="a c o" id="t" style="top:20px;font-size:${a}px;--sw:${a * .15}px">${esc(p.text)}</div><svg id="r" style="position:absolute;left:290px;top:210px" width="220" height="300"><path d="M75 10h70v140h62L110 288 13 150h62z" fill="${C}" stroke="#000" stroke-width="16" stroke-linejoin="round"/></svg>`);
      tl.from('#r', { y: -160, opacity: 0, duration: .3, ease: 'back.out(1.6)' }, 0).from('#t', { scale: .4, opacity: 0, duration: .28, ease: 'back.out(1.8)' }, .15); for (let t = .45; t < D - .5; t += .56) tl.to('#r', { y: 34, duration: .28, yoyo: true, repeat: 1, ease: 'sine.inOut' }, t);
    },
  };
  window.vaiT = T; window.vaiH = { esc, units, fit, rng, num, show, split };      // anim_pro.js 會再加更多動畫進來
  window.vaiBuild = function (kind, p, D, size, k) {
    const root = document.getElementById('root'), f = document.getElementById('fit');
    f.style.width = size[0] + 'px'; f.style.height = size[1] + 'px'; f.style.transform = `scale(${k})`;
    const q = {}; Object.keys(p).forEach(x => q[x] = String(p[x] ?? ''));
    ['text', 'sub', 'label', 'value', 'note', 'rank', 'rows', 'left', 'right', 'lnote', 'rnote', 'btn', 'name'].forEach(x => { if (q[x] === undefined) q[x] = ''; });
    const tl = gsap.timeline({ paused: true });
    T[kind](h => { f.innerHTML = h; }, q, tl, D, COL[p.color] || COL.yellow);
    if (!['count', 'push', 'swipe'].includes(kind)) tl.to(f, { opacity: 0, duration: .28, ease: 'power1.in' }, Math.max(.4, D - .28));      // 收尾
    tl.set({}, {}, D);
    return tl;
  };
})();
