// 調色和美顏的即時預覽（WebGL2）和介面。調色用後端 color.py 算好的色彩表，美顏公式和 beauty.py 的 paint 一樣，改一邊要改另一邊。
// ------------------------------------------------------------------ 畫圖
const FXV = `#version 300 es
out vec2 uv; void main(){ vec2 p=vec2(gl_VertexID==1?3.:-1., gl_VertexID==2?3.:-1.); uv=p*.5+.5; gl_Position=vec4(p,0,1); }`, FXH = `#version 300 es
precision highp float; precision highp sampler3D; in vec2 uv;
`;
const FXS = {
  copy: 'uniform sampler2D a; out vec4 o; void main(){ o=texture(a,uv); }',
  lut: 'uniform sampler2D a; uniform sampler3D t; uniform float n; out vec4 o; void main(){ vec3 c=texture(a,uv).rgb; o=vec4(texture(t,(clamp(c,0.,1.)*(n-1.)+.5)/n).rgb,1); }',
  // 把臉附近裁成 256 格。bx 是範圍（畫面比例）
  crop: 'uniform sampler2D a; uniform vec4 bx; layout(location=0) out vec4 o; layout(location=1) out vec4 q; void main(){ vec3 c=texture(a,bx.xy+uv*bx.zw).rgb; o=vec4(c,1); q=vec4(c*c,1); }',
  blur: 'uniform sampler2D a,b; uniform ivec2 d; uniform int r; layout(location=0) out vec4 o; layout(location=1) out vec4 q; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec4 s=vec4(0),t=vec4(0); for(int i=-r;i<=r;i++){ ivec2 k=clamp(p+d*i,ivec2(0),ivec2(255)); s+=texelFetch(a,k,0); t+=texelFetch(b,k,0);} float n=float(2*r+1); o=s/n; q=t/n; }',
  coef: 'uniform sampler2D a,b; layout(location=0) out vec4 o; layout(location=1) out vec4 q; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec3 m=texelFetch(a,p,0).rgb, v=max(texelFetch(b,p,0).rgb-m*m,0.); vec3 A=v/(v+.0045); o=vec4(A,1); q=vec4(m*(1.-A),1); }',
  face: `uniform sampler2D a,A,B,M; uniform vec4 bx; uniform vec2 sz,e1,e2,mo; uniform vec3 sk; uniform float w,smo,whi,ros,bri,eye,sli; out vec4 o;
float ss(float a,float b,float x){ float t=clamp((x-a)/(b-a),0.,1.); return t*t*(3.-2.*t); }
void main(){ vec2 p=uv*sz, ec=(e1+e2)*.5, v=mo-ec; float S=max(length(e2-e1),length(v)); vec2 d=v/(length(v)+1e-6), r=vec2(d.y,-d.x);
  vec2 q=(p-ec)/S; float X=dot(q,r), Y=dot(q,d); vec3 org=texture(a,uv).rgb; if(length(vec2(X,Y-.5))>2.1){ o=vec4(org,1); return; }
  vec2 l=vec2(dot(e1-ec,r),dot(e1-ec,d))/S, k=vec2(dot(e2-ec,r),dot(e2-ec,d))/S, D=vec2(0);
  float t=clamp(1.-pow(X/1.9,2.)-pow((Y-1.)/1.6,2.),0.,1.); D.x+=X*sli*.17*w*t*t*ss(.15,.95,abs(X))*ss(-.1,.9,Y);
  float z=pow(clamp(1.-dot(vec2(X,Y)-l,vec2(X,Y)-l)/.1764,0.,1.),2.)*eye*.2*w; D-=(vec2(X,Y)-l)*z; z=pow(clamp(1.-dot(vec2(X,Y)-k,vec2(X,Y)-k)/.1764,0.,1.),2.)*eye*.2*w; D-=(vec2(X,Y)-k)*z;
  p+=(D.x*r+D.y*d)*S; X+=D.x; Y+=D.y; vec2 u=p/sz, h=(u-bx.xy)/bx.zw; vec3 c=texture(a,u).rgb, m=texture(M,h).rgb;
  vec2 cc=vec2(dot(m,vec3(-.1146,-.3854,.5)),dot(m,vec3(.5,-.4542,-.0458)))-vec2(dot(sk,vec3(-.1146,-.3854,.5)),dot(sk,vec3(.5,-.4542,-.0458))); vec3 W=vec3(.2126,.7152,.0722);
  float skin=exp(-dot(cc,cc)/.0032)*ss(.3,.62,dot(m,W)/max(.05,dot(sk,W))), ell=sqrt(pow(X/1.25,2.)+pow((Y-.4)/1.6,2.)), m1=1.-ss(.72,1.05,ell), m2=1.-ss(.7,1.,length(vec2(X,Y-.5))/2.1);
  float x1=exp(-(pow((X-l.x)/.34,2.)+pow((Y-l.y)/.2,2.))), x2=exp(-(pow((X-k.x)/.34,2.)+pow((Y-k.y)/.2,2.))), lip=exp(-(pow(X/.5,2.)+pow((Y-1.)/.2,2.))), keep=clamp(1.-x1-x2-.75*lip,0.,1.);
  float me=clamp(exp(-(pow((X-l.x)/.2,2.)+pow((Y-l.y)/.11,2.)))+exp(-(pow((X-k.x)/.2,2.)+pow((Y-k.y)/.11,2.))),0.,1.)*bri*w;
  c+=(texture(A,h).rgb*c+texture(B,h).rgb-c)*(m1*skin*keep*smo*.92*w); vec3 g=vec3(.62*whi+.22*ros,.60*whi-.10*ros,.70*whi+.02*ros); c+=(m2*skin*w*g+me*.7)*c*(1.-c); o=vec4(clamp(c,0.,1.),1); }`,
};
for (const k of ['copy', 'lut']) FXS[k + 'F'] = FXS[k].replaceAll('texture(a,uv)', 'texture(a,vec2(uv.x,1.-uv.y))');
class FXGL {
  constructor(cv) {
    this.cv = cv; const g = this.g = cv.getContext('webgl2', { alpha: false, antialias: false, premultipliedAlpha: false, powerPreference: 'high-performance' }); if (!g) return;
    this.hq = !!g.getExtension('EXT_color_buffer_float'); g.getExtension('OES_texture_float_linear'); this.P = {}; this.lk = null;
    for (const k in FXS) { const p = g.createProgram(); [[g.VERTEX_SHADER, FXV], [g.FRAGMENT_SHADER, FXH + FXS[k]]].forEach(([t, s]) => { const h = g.createShader(t); g.shaderSource(h, s); g.compileShader(h); if (!g.getShaderParameter(h, g.COMPILE_STATUS)) console.error('fx', k, g.getShaderInfoLog(h)); g.attachShader(p, h); }); g.linkProgram(p); this.P[k] = { p, u: {} }; }
    g.bindVertexArray(g.createVertexArray()); this.src = this.tex(g.LINEAR); this.lt = g.createTexture(); g.bindTexture(g.TEXTURE_3D, this.lt); for (const [a, b] of [[g.TEXTURE_MIN_FILTER, g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_R, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_3D, a, b);
  }
  tex(f) { const g = this.g, t = g.createTexture(); g.bindTexture(g.TEXTURE_2D, t); for (const [a, b] of [[g.TEXTURE_MIN_FILTER, f], [g.TEXTURE_MAG_FILTER, f], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_2D, a, b); return t; }
  buf(w, h, fmts) { const g = this.g, f = g.createFramebuffer(), T = fmts.map(([i, l]) => { const t = this.tex(l); g.texStorage2D(g.TEXTURE_2D, 1, i, w, h); return t; }); g.bindFramebuffer(g.FRAMEBUFFER, f); T.forEach((t, i) => g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0 + i, g.TEXTURE_2D, t, 0)); g.drawBuffers(T.map((_, i) => g.COLOR_ATTACHMENT0 + i)); return { f, T, w, h }; }
  run(k, U, to) {                                  // 跑一個步驟，to 沒給就畫到畫布
    const g = this.g, P = this.P[k]; g.useProgram(P.p); g.bindFramebuffer(g.FRAMEBUFFER, to ? to.f : null); g.viewport(0, 0, to ? to.w : this.cv.width, to ? to.h : this.cv.height); let n = 0;
    for (const x in U) { const l = P.u[x] ??= g.getUniformLocation(P.p, x), y = U[x]; if (y instanceof WebGLTexture) { g.activeTexture(g.TEXTURE0 + n); g.bindTexture(x === 't' ? g.TEXTURE_3D : g.TEXTURE_2D, y); g.uniform1i(l, n++); } else if (x === 'd') g.uniform2i(l, ...y); else if (x === 'r') g.uniform1i(l, y); else if (Array.isArray(y)) g['uniform' + y.length + 'f'](l, ...y); else g.uniform1f(l, y); }
    g.drawArrays(g.TRIANGLES, 0, 3); g.activeTexture(g.TEXTURE0);
  }
  up(im) { const g = this.g; g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, this.src); g.pixelStorei(g.UNPACK_FLIP_Y_WEBGL, false); g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, im); }
  setLut(d) { if (this.lk === d) return; this.lk = d; const g = this.g, n = Math.round(Math.cbrt(d.length / 3)), z = new Uint8Array(n * n * n * 4); for (let i = 0, j = 0; i < d.length; i += 3, j += 4) { z[j] = d[i]; z[j + 1] = d[i + 1]; z[j + 2] = d[i + 2]; z[j + 3] = 255; } this.ln = n; g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_3D, this.lt); g.texImage3D(g.TEXTURE_3D, 0, g.RGBA8, n, n, n, 0, g.RGBA, g.UNSIGNED_BYTE, z); }
  draw(im, w, h, lut, faces, B) {                  // 畫面的第一列在貼圖的最上面：所有中間步驟都是「上下顛倒」，最後一步轉回來
    const g = this.g; if (this.cv.width !== w || this.cv.height !== h) { this.cv.width = w; this.cv.height = h; this.pp = null; } this.up(im); let t = this.src;
    if (faces && faces.length && this.hq) {
      const f32 = [g.RGBA32F, g.NEAREST], f16 = [g.RGBA16F, g.LINEAR]; this.S ??= { a: this.buf(256, 256, [f32, f32]), b: this.buf(256, 256, [f32, f32]), m: this.buf(256, 256, [f16, f32]), k: this.buf(256, 256, [f16, f16]) };
      this.pp ??= [0, 1].map(() => this.buf(w, h, [[g.RGBA8, g.LINEAR]])); let i = 0;
      for (const [f, wt] of faces) {
        const p = f.slice(0, 6).map(x => x * h), ec = [(p[0] + p[2]) / 2, (p[1] + p[3]) / 2], v = [p[4] - ec[0], p[5] - ec[1]], L = Math.hypot(...v), S = Math.max(Math.hypot(p[2] - p[0], p[3] - p[1]), L), R = 2.15 * S, c = [ec[0] + v[0] / L * .5 * S, ec[1] + v[1] / L * .5 * S];
        const bx = [(c[0] - R) / w, (c[1] - R) / h, 2 * R / w, 2 * R / h], r = 7, { a, b, m, k } = this.S;
        this.run('crop', { a: t, bx }, a); this.run('blur', { a: a.T[0], b: a.T[1], d: [1, 0], r }, b); this.run('blur', { a: b.T[0], b: b.T[1], d: [0, 1], r }, m);
        this.run('coef', { a: m.T[0], b: m.T[1] }, a); this.run('blur', { a: a.T[0], b: a.T[1], d: [1, 0], r }, b); this.run('blur', { a: b.T[0], b: b.T[1], d: [0, 1], r }, k);
        const to = this.pp[i ^= 1]; this.run('face', { a: t, A: k.T[0], B: k.T[1], M: m.T[0], bx, sz: [w, h], e1: p.slice(0, 2), e2: p.slice(2, 4), mo: p.slice(4, 6), sk: f.slice(6, 9), w: wt, smo: B.smooth / 100, whi: B.white / 100, ros: B.rosy / 100, bri: B.bright / 100, eye: B.eye / 100, sli: B.slim / 100 }, to); t = to.T[0];
      }
    }
    if (lut) { this.setLut(lut); this.out('lut', { a: t, t: this.lt, n: this.ln }); } else this.out('copy', { a: t });
  }
  out(k, U) { this.run(k + 'F', U); }
}
// ------------------------------------------------------------------ 預覽
const FXC = document.createElement('canvas'); FXC.id = 'fx'; v.insertAdjacentElement('afterend', FXC);
let FX = null, FXT = null, FXL = null, FXLk = '', FACES = null, FSt = null, fxRaw = false, fxLive = null, fxT = 0, LUTS = null, LKT = null, LKC = 'tip';
const BK = { smooth: '磨皮', white: '亮白', rosy: '紅潤', bright: '亮眼', eye: '大眼', slim: '瘦臉' }, AK = { amt: '風格強度', ev: '亮度', con: '對比', sat: '鮮豔', temp: '色溫', tint: '色調', hi: '亮部', sh: '暗部' };
const fxSet = () => fxLive ? { ...ST.set, ...fxLive } : ST.set;
const adjOn = a => Object.keys(AK).some(k => k !== 'amt' && a && a[k]), beaOn = b => Object.keys(BK).some(k => b && b[k]);
function facesAt(t) {
  if (!FACES) return []; const x = t * FACES.fps, o = [];
  for (const k of FACES.tracks) { const n = k.d.length, p = x - k.s; if (p < -1 || p > n) continue; const w = Math.min(1, (p + 1) / 2, (n - p) / 2), q = Math.min(Math.max(p, 0), n - 1), i = Math.floor(q), a = k.d[i], b = k.d[Math.min(i + 1, n - 1)]; if (w > 0) o.push([a.map((y, j) => y + (b[j] - y) * (q - i)), w]); } return o;
}
function fxDraw() {
  if (!ST || !FX || !FX.g) return; const S = fxSet(), b = beaOn(S.beauty) && FACES, on = !fxRaw && (FXL || b) && v.readyState >= 2 && v.videoWidth; FXC.style.display = on ? 'block' : 'none'; if (!on) return;
  if (FXC.style.transform !== v.style.transform) { FXC.style.transformOrigin = '50% 38%'; FXC.style.transform = v.style.transform; }
  FX.draw(v, v.videoWidth, v.videoHeight, FXL, b ? facesAt(fxT || v.currentTime) : null, S.beauty);
}
const fxLoop = (n, m) => { fxT = m.mediaTime; fxDraw(); v.requestVideoFrameCallback(fxLoop); };
async function fxApply() {                         // 設定變了：拿新的色彩表，需要臉的位置就去找
  if (!ST) return; if (!FX) { FX = new FXGL(FXC); if (!FX.g) { toast('這台電腦的瀏覽器不能即時預覽調色，輸出時還是會套用'); } else if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(fxLoop); else setInterval(fxDraw, 40); }
  const S = fxSet(), on = S.look !== 'none' && (S.adj.amt ?? 100) > 0 || adjOn(S.adj), k = on ? S.look + JSON.stringify(S.adj) : '';
  if (k !== FXLk) { FXLk = k; const d = k ? await fetch(`/lut?look=${encodeURIComponent(S.look)}&adj=${encodeURIComponent(JSON.stringify(S.adj))}`).then(r => r.ok ? r.arrayBuffer() : null).catch(() => null) : null; if (FXLk !== k) return; FXL = d ? new Uint8Array(d) : null; }
  if (beaOn(S.beauty) && !FACES) facePoll(true); fxDraw();
}
let fcT = null;
async function facePoll(start) {                   // 找臉的進度
  clearTimeout(fcT); try { FSt = start ? await post2('/api/face_track', {}) : await jget('/api/faces'); } catch (e) { return; }
  if (FSt.ready && !FACES) { FACES = await jget('/facedata').catch(() => null); fxDraw(); } const b = $('#beSt'); if (b) b.innerHTML = beStat(); if (FSt.running) fcT = setTimeout(facePoll, 1000);
}
applyStudioPreview = (f => function () { f(); v.style.filter = ''; fxApply(); })(applyStudioPreview);
v.addEventListener('seeked', () => { fxT = v.currentTime; fxDraw(); }); v.addEventListener('loadeddata', () => { fxT = v.currentTime; fxDraw(); });
// 拉滑桿時先看效果，放開才存
let fxW = null; const fxTry = p => { fxLive = { ...(fxLive || {}), ...p }; if (fxW) return; fxW = setTimeout(async () => { fxW = null; await fxApply(); }, 40); };
const fxPut = async (p, l) => { clearTimeout(fxW); fxW = null; await setStudio(p, l); fxLive = null; fxApply(); };
const hold = b => { const f = x => { fxRaw = x; fxDraw(); }; b.onpointerdown = e => { b.setPointerCapture(e.pointerId); f(true); }; b.onpointerup = b.onpointercancel = () => f(false); };
const slid = (k, n, x, min, dis) => `<label class="fxs"><span>${n}</span><input type="range" min="${min}" max="100" value="${x}" data-s="${k}" ${dis ? 'disabled' : ''}><b>${x}</b></label>`;
// ------------------------------------------------------------------ 調色
const _renderStudioF = renderStudio; renderStudio = function () { _renderStudioF(); lkDraw(); };
async function lkLoad() {
  if (!LKT) { LKT = {}; jget('/api/look_tips').then(d => { LKT = d; if (CUR === 'look') lkDraw(); }).catch(() => { LKT = { err: 1 }; lkDraw(); }); }
  if (!LUTS) { LUTS = {}; const r = await fetch('/lut?all=1'); if (!r.ok) return; const d = new Uint8Array(await r.arrayBuffer()), ks = Object.keys(ST.opt.looks), n = d.length / ks.length; ks.forEach((k, i) => LUTS[k] = d.subarray(i * n, i * n + n)); lkThumbs(); }
}
let lkIm = null;
function lkThumbs() {
  if (!LUTS || !LUTS.none) return; const shot = P.length ? (phraseStart(P[Math.floor(P.length / 3)].id) ?? 1) + .5 : 1;
  if (!lkIm) { lkIm = new Image(); lkIm.onload = lkThumbs; lkIm.src = '/sframe?t=' + shot.toFixed(1); return; } if (!lkIm.complete || !lkIm.naturalWidth) return;
  FXT ??= new FXGL(document.createElement('canvas')); if (!FXT.g) return; const w = lkIm.naturalWidth, h = lkIm.naturalHeight;
  document.querySelectorAll('#lkBox canvas[data-l]').forEach(c => { if (!LUTS[c.dataset.l]) return; FXT.draw(lkIm, w, h, LUTS[c.dataset.l]); c.width = w; c.height = h; c.getContext('2d').drawImage(FXT.cv, 0, 0); });
}
const lkCard = (k, why) => { const l = ST.opt.looks[k]; return l ? `<button class="lookb ${ST.set.look === k ? 'on' : ''}" data-lk="${esc2(k)}" title="${esc2(l.d || '')}"><canvas data-l="${esc2(k)}"></canvas>${esc2(l.n)}<small>${esc2(why || l.d || '')}</small></button>` : ''; };
function lkDraw() {
  const B = $('#lkBox'); if (!B || !ST.opt.cats) return; const L = ST.opt.looks, S = ST.set, a = S.adj, T = LKT || {}, my = Object.keys(L).filter(k => k.startsWith('u:'));
  const cats = [['tip', '推薦'], ...ST.opt.cats, ...[['mine', '我的']]], ks = LKC === 'tip' ? [] : LKC === 'mine' ? my : Object.keys(L).filter(k => L[k].c === LKC);
  B.innerHTML = `<div class="fxtop"><button class="primary" id="lkFix" ${T.fix ? '' : 'disabled'}>自動校正顏色</button><button id="lkRaw">按住看原本</button>${S.look !== 'none' || adjOn(a) ? '<button data-lk="none" data-rs="1">全部還原</button>' : ''}</div>
    <p class="phint">${T.m ? lkSay(T.m) : T.err ? '' : '正在看這支影片的亮度和顏色…'}</p>
    <div class="opts lkc">${cats.map(([k, n]) => `<button data-c="${k}" class="${k === LKC ? 'on' : ''}">${n}</button>`).join('')}</div>
    <div class="lkg">${lkCard('none')}${LKC === 'tip' ? (T.tips || []).map(x => lkCard(x.look, x.why)).join('') : ks.map(k => lkCard(k)).join('')}</div>
    ${LKC === 'mine' ? `<p class="phint" style="margin-top:10px">${my.length ? '' : '還沒有自己的 LUT。'}網路上下載的 .cube 檔可以直接放進來用。</p><button id="lkUp">加入 LUT 檔</button><input type="file" id="lkF" accept=".cube" multiple hidden>` : ''}
    ${S.look !== 'none' ? `<div class="fxsl" style="margin-top:14px">${slid('amt', AK.amt, a.amt, 0)}</div>` : ''}
    <h4 class="grp">微調</h4><div class="fxsl">${Object.keys(AK).filter(k => k !== 'amt').map(k => slid(k, AK[k], a[k], -100)).join('')}</div>`;
  hold($('#lkRaw')); lkThumbs(); if (CUR === 'look') lkLoad();
}
const lkSay = m => { const o = []; if (m.y < .34) o.push('偏暗'); else if (m.y > .66) o.push('偏亮'); if (m.warm > .1) o.push('偏黃'); else if (m.warm < -.08) o.push('偏藍'); if (Math.abs(m.green) > .035) o.push(m.green > 0 ? '偏綠' : '偏洋紅'); if (m.hi - m.lo < .66) o.push('對比不夠'); if (m.sat < .14) o.push('顏色偏淡'); return o.length ? `這支影片${o.join('、')}。先按自動校正，再挑風格。` : '這支影片的亮度和顏色都正常，可以直接挑風格。'; };
$('#studioPane').addEventListener('click', e => {
  let b; if (!e.target.closest('#lkBox')) return; if (b = e.target.closest('[data-c]')) { LKC = b.dataset.c; return lkDraw(); }
  if (b = e.target.closest('[data-lk]')) return fxPut(b.dataset.rs ? { look: 'none', adj: {} } : { look: b.dataset.lk, adj: { ...ST.set.adj, amt: 100 } }, '換調色風格');
  if (e.target.id === 'lkFix') { fxPut({ adj: { ...LKT.fix, amt: ST.set.adj.amt } }, '自動校正顏色'); return toast(adjOn(LKT.fix) ? '校正好了，下面的微調可以再改' : '這支影片的顏色已經正常，不用校正'); } if (e.target.id === 'lkUp') $('#lkF').click();
});
$('#studioPane').addEventListener('input', e => { const k = e.target.dataset.s; if (!k || !e.target.closest('#lkBox')) return; e.target.nextElementSibling.textContent = e.target.value; fxTry({ adj: { ...ST.set.adj, ...(fxLive && fxLive.adj), [k]: +e.target.value } }); });
$('#studioPane').addEventListener('change', async e => {
  if (e.target.id === 'lkF') { for (const f of e.target.files) { const r = await post2('/api/lut_upload', { name: f.name, text: await f.text() }); if (r.error) toast(`${f.name}：${r.error}`); } LUTS = null; await loadStudio(true); return; }
  const k = e.target.dataset.s; if (k && e.target.closest('#lkBox')) fxPut({ adj: { ...ST.set.adj, [k]: +e.target.value } }, '微調顏色');
});
$('#studioPane').addEventListener('dblclick', e => { const x = e.target.closest('#lkBox .fxs'); if (x) { const k = x.querySelector('input').dataset.s; fxPut({ adj: { ...ST.set.adj, [k]: k === 'amt' ? 100 : 0 } }, '微調顏色'); } });
// ------------------------------------------------------------------ 美顏
$('#studioPane').insertAdjacentHTML('afterend', '<div id="beautyPane" class="pane"></div>');
const _openTabF = openTab; openTab = function (t) { _openTabF(t); $('#beautyPane').style.display = t === 'beauty' ? 'block' : 'none'; if (t === 'beauty') { TAB = t; beDraw(); facePoll(); } if (t === 'look') lkLoad(); };
const bePre = () => Object.entries(ST.opt.beauty).find(([, x]) => Object.keys(BK).every(k => (x.v[k] || 0) === (ST.set.beauty[k] || 0)));
function beStat() {
  const n = beaOn(ST.set.beauty); if (!FSt) return ''; if (FSt.running) return `<i class="spn"></i>正在找臉的位置 ${FSt.pct}%，好了會直接看到效果`; if (FSt.err) return `<i class="wd"></i>${esc2(FSt.err)}`;
  if (FSt.ready && FACES && !FACES.tracks.length) return '<i class="wd"></i>這支影片沒有找到夠大的正臉，美顏不會有效果'; return n && FSt.ready ? '✓ 只處理人臉，商品和背景不會變。輸出時間會變長' : '';
}
function beDraw() {
  if (!ST) return; const B = $('#beautyPane'); if (!ST.opt.beauty) { B.innerHTML = '<p class="phint">這個功能需要新版剪輯器，請按上方的「立即更新剪輯器」。</p>'; return; } const b = ST.set.beauty, on = bePre();
  B.innerHTML = `<p class="phint">會跟著臉移動，整支影片都套用。第一次使用會先在電腦上找臉，不花用量。</p><div class="opts bep">${Object.entries(ST.opt.beauty).map(([k, x]) => `<button data-b="${k}" class="${on && on[0] === k ? 'on' : ''}">${x.n}</button>`).join('')}</div><div id="beSt">${beStat()}</div>
    <div class="fxsl" style="margin-top:14px">${Object.keys(BK).map(k => slid(k, BK[k], b[k], 0)).join('')}</div><div class="fxtop" style="margin-top:14px"><button id="beRaw">按住看原本</button><button id="beGo">跳到有臉的地方</button></div>`; hold($('#beRaw'));
}
const bePut = async (p, l) => { await fxPut({ beauty: p }, l); beDraw(); };
$('#beautyPane').addEventListener('click', e => { const b = e.target.closest('[data-b]'); if (b) return bePut(ST.opt.beauty[b.dataset.b].v, '改美顏'); if (e.target.id === 'beGo') { if (!FACES) return toast('先選一個美顏程度，找到臉之後就能跳過去'); const T = [...FACES.tracks].sort((a, b) => b.d.length - a.d.length)[0]; if (T) { let x = (T.s + T.d.length / 2) / FACES.fps; const s = spans.find(q => q.pe > T.s / FACES.fps + .5 && q.ps < (T.s + T.d.length) / FACES.fps - .5); if (s) x = Math.min(Math.max(x, s.ps + .2), s.pe - .2); seekRaw(x); } } });
$('#beautyPane').addEventListener('input', e => { const k = e.target.dataset.s; if (!k) return; e.target.nextElementSibling.textContent = e.target.value; fxTry({ beauty: { ...ST.set.beauty, ...(fxLive && fxLive.beauty), [k]: +e.target.value } }); });
$('#beautyPane').addEventListener('change', e => { const k = e.target.dataset.s; if (k) bePut({ ...ST.set.beauty, [k]: +e.target.value }, '改美顏'); });
if (ST) applyStudioPreview();
