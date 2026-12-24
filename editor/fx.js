// 調色和美顏的即時預覽（WebGL2）和介面。調色用後端 color.py 算好的色彩表，美顏公式和 beauty.py 的 paint 一樣，改一邊要改另一邊。
// ------------------------------------------------------------------ 畫圖
const FXV = `#version 300 es
out vec2 uv; void main(){ vec2 p=vec2(gl_VertexID==1?3.:-1., gl_VertexID==2?3.:-1.); uv=p*.5+.5; gl_Position=vec4(p,0,1); }`, FXH = `#version 300 es
precision highp float; precision highp sampler3D; in vec2 uv;
`;
const FXS = {
  copy: 'uniform sampler2D a; out vec4 o; void main(){ o=texture(a,uv); }',
  lut: 'uniform sampler2D a; uniform sampler3D t; uniform float n; out vec4 o; void main(){ vec3 c=texture(a,uv).rgb; o=vec4(texture(t,(clamp(c,0.,1.)*(n-1.)+.5)/n).rgb,1); }',
  // 臉附近裁成 512 格的 YUV，再做四次 morph：小黑點、痘疤、鬍渣就補掉了（beauty.py 的 y4）
  yuv: 'uniform sampler2D a; uniform vec4 bx; out vec4 o; void main(){ vec3 c=texture(a,bx.xy+uv*bx.zw).rgb; float y=dot(c,vec3(.2126,.7152,.0722)); o=vec4(y,(c.b-y)/1.8556+.5,(c.r-y)/1.5748+.5,1); }',
  morph: 'uniform sampler2D a; uniform ivec2 d; uniform int r; uniform float sg; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec3 g=vec3(sg,sg,-sg), m=vec3(-9); for(int i=-r;i<=r;i++) m=max(m,g*texelFetch(a,clamp(p+d*i,ivec2(0),ivec2(511)),0).rgb); o=vec4(g*m,1); }',
  // 256 格，黑點先補掉。bx 是範圍（畫面比例）
  crop: `uniform sampler2D a,C; uniform vec4 bx; uniform float ys,spt; layout(location=0) out vec4 o; layout(location=1) out vec4 q; void main(){ vec3 c=texture(a,bx.xy+uv*bx.zw).rgb, z=texture(C,uv).rgb-vec3(0,.5,.5), l=vec3(z.x+1.5748*z.z,z.x-.18732*z.y-.46812*z.z,z.x+1.8556*z.y)-c; float t=clamp((dot(l,vec3(.2126,.7152,.0722))/ys-.3)/.2,0.,1.);
    c+=l*(1.-t*t*(3.-2.*t))*spt; o=vec4(c,1); q=vec4(c*c,1); }`,
  blur: 'uniform sampler2D a,b; uniform ivec2 d; uniform int r; layout(location=0) out vec4 o; layout(location=1) out vec4 q; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec4 s=vec4(0),t=vec4(0); for(int i=-r;i<=r;i++){ ivec2 k=clamp(p+d*i,ivec2(0),ivec2(255)); s+=texelFetch(a,k,0); t+=texelFetch(b,k,0);} float n=float(2*r+1); o=s/n; q=t/n; }',
  coef: 'uniform sampler2D a,b; uniform float eps; layout(location=0) out vec4 o; layout(location=1) out vec4 q; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec3 m=texelFetch(a,p,0).rgb, v=max(texelFetch(b,p,0).rgb-m*m,0.); vec3 A=v/(v+eps); o=vec4(A,1); q=vec4(m*(1.-A),1); }',
  pre: `uniform sampler2D a,mm,k1,k2; uniform vec3 sk; layout(location=0) out vec4 o; layout(location=1) out vec4 q; vec2 cb(vec3 c){ return vec2(dot(c,vec3(-.1146,-.3854,.5)),dot(c,vec3(.5,-.4542,-.0458))); } float ss(float a,float b,float x){ float t=clamp((x-a)/(b-a),0.,1.); return t*t*(3.-2.*t); }
    void main(){ vec3 c=texture(a,uv).rgb, m=texture(mm,uv).rgb, W=vec3(.2126,.7152,.0722), K1=texture(k1,uv).rgb, K2=texture(k2,uv).rgb; vec2 d=cb(m)-cb(sk); float g=exp(-dot(d,d)/.005)*ss(.45,.8,dot(m,W)/max(.05,dot(sk,W)))*K1.r*clamp(1.-K2.r-K2.g-K1.g-K1.b,0.,1.); o=vec4(c*g,g); q=o; }`,
  // 一張臉：先推形狀，再算顏色（和 beauty.py 的 push、shade 一樣）
  face: `uniform sampler2D a,A,B,M,L,C,k1,k2,k3,k4,k5; uniform vec4 bx; uniform vec2 sz,ec,rr,dd; uniform vec3 sk,lipC,bluC,shaC,ir1,ir2; uniform vec4 e12; uniform float S,w; uniform vec4 br[64]; uniform float bw[64]; uniform int n1,n2;
uniform float spt,ton,smo,eve,whi,ros,bag,fol,mat,tee,bri,sha,eye,lip,blu,shd,lin,bro,con; out vec4 o; const vec3 W=vec3(.2126,.7152,.0722);
float ss(float a,float b,float x){ float t=clamp((x-a)/(b-a),0.,1.); return t*t*(3.-2.*t); } vec2 cb(vec3 c){ return vec2(dot(c,vec3(-.1146,-.3854,.5)),dot(c,vec3(.5,-.4542,-.0458))); }
void main(){ vec2 p=uv*sz; vec3 org=texture(a,uv).rgb; vec2 q=(p-ec)/S; float X=dot(q,rr), Y=dot(q,dd), far=length(vec2(X,Y-.5))/2.1; if(far>1.){ o=vec4(org,1); return; }
  vec2 D=vec2(0), t=vec2(0); float sw=0.; for(int i=0;i<n1;i++){ vec2 h=vec2(X,Y)-br[i].xy; float e=exp(-dot(h,h)/(bw[i]*bw[i])); t+=e*br[i].zw; sw+=e; } D+=t/max(sw,1.);
  t=vec2(0); sw=0.; for(int i=n1;i<n1+n2;i++){ vec2 h=vec2(X,Y)-br[i].xy; float e=exp(-dot(h,h)/(bw[i]*bw[i])); t+=e*br[i].zw; sw+=e; } D+=t/max(sw,1.);
  vec2 h=vec2(X,Y)-e12.xy; float z=pow(clamp(1.-dot(h,h)/.1764,0.,1.),2.)*eye*.2; D+=h*z; h=vec2(X,Y)-e12.zw; z=pow(clamp(1.-dot(h,h)/.1764,0.,1.),2.)*eye*.2; D+=h*z; D*=-(1.-ss(.82,1.,far))*w;
  p+=(D.x*rr+D.y*dd)*S; X+=D.x; Y+=D.y; vec2 u=p/sz, g=(u-bx.xy)/bx.zw; vec3 c0=texture(a,u).rgb, c=c0, m=texture(M,g).rgb, K1=texture(k1,g).rgb, K2=texture(k2,g).rgb, K3=texture(k3,g).rgb, K4=texture(k4,g).rgb; vec4 l4=texture(L,g); vec3 lg=(l4.rgb+sk*.02)/(l4.a+.02);
  float face=K1.r, lips=K1.g, inn=K1.b, eyes=K2.r, brow=K2.g, ys=max(.05,dot(sk,W)), ym=dot(m,W)/ys; vec2 cs=cb(sk), cc=cb(m)-cs; float d2=dot(cc,cc), y; vec3 zc=texture(C,g).rgb-vec3(0,.5,.5), cl=clamp(vec3(zc.x+1.5748*zc.z,zc.x-.18732*zc.y-.46812*zc.z,zc.x+1.8556*zc.y),0.,1.);
  float hair=ss(.34,.56,dot(cl,W)/ys), skin=exp(-d2/.0065)*ss(.25,.52,ym)*hair, loose=exp(-d2/.009)*ss(.25,.45,ym)*hair;
  float ex=clamp(1.-eyes*1.3-brow*.85-lips-inn,0.,1.), sk0=face*loose*ex, sm=sk0*(1.-texture(k5,g).r*.75), z1; vec3 df=lg-m, qd=cl-c0; float dy=dot(df,W);
  c+=qd*sm*(1.-ss(.3,.5,dot(qd,W)/ys))*spt; c+=(texture(A,g).rgb*c+texture(B,g).rgb-c)*sm*smo*.86;
  z1=sm*eve; c+=z1*.5*clamp(dy,-.03,.07)+z1*.7*clamp(df-dy,-.09,.09); c+=K2.b*loose*bag*.8*clamp(df,-.02,.2); c+=K3.r*loose*ex*fol*.7*clamp(df,0.,.18);
  y=max(dot(c,W),.01); c*=1.-sm*mat*.7*max(0.,y-(dot(lg,W)+.04))/y; c+=(c0-m)*face*(1.-ex)*sha*.35;
  if(whi!=0.||ros!=0.||ton!=0.||eve!=0.){ z1=max(sk0,(1.-ss(.84,1.,length(vec2(X,Y-.5))/2.1))*(1.-ss(1.35,1.75,abs(X)))*skin); c=clamp(c,0.,1.); y=dot(c,W); float yl=dot(lg,W), yn=y+z1*y*(1.-y)*(.62*whi+.05*ros), cn=z1*(1.-face)*eve*.5, cu=(c.b-y)/1.8556, cv=(c.r-y)/1.5748;
    cu+=((lg.b-yl)/1.8556-cu)*cn; cv+=((lg.r-yl)/1.5748-cv)*cn; cu=cu*(1.-z1*.3*whi)+z1*(.012*ros-.03*ton); cv=cv*(1.-z1*.3*whi)+z1*(.022*ros+.012*ton); c=vec3(yn+1.5748*cv,yn-.18732*cu-.46812*cv,yn+1.8556*cu); }
  if(bri>0.){ float ir=clamp(2.-ss(ir1.z*.85,ir1.z*1.15,length(vec2(X,Y)-ir1.xy))-ss(ir2.z*.85,ir2.z*1.15,length(vec2(X,Y)-ir2.xy)),0.,1.), e=eyes*bri, wh=e*(1.-ir); y=dot(c,W); c=clamp(c,0.,1.); c+=(y-c)*wh*.35+(wh*.45+e*ir*.35)*c*(1.-c)+max(c0-m,0.)*e*ir*.5; }
  if(tee>0.){ y=dot(c,W); float q=inn*ss(.3,.55,y/ys)*(1.-ss(-.01,.04,cb(c).y-cs.y))*tee; c=clamp(c,0.,1.); c+=(y*vec3(1.,1.,.99)-c)*q*.8; c+=q*.8*c*(1.-c); }
  c*=1.-K4.g*(1.-eyes)*loose*shd*.75*(1.-shaC); c*=1.-K4.b*lin*.8; c*=1.-brow*(1.-ss(.6,.95,dot(c,W)/ys))*bro*.5; c*=1.-K3.g*skin*face*blu*.6*(1.-bluC); c*=1.-K3.b*skin*face*con*.3*vec3(.75,1.,1.12); c+=K4.r*skin*con*.4*c*(1.-c);
  if(lip>0.){ y=dot(c,W); c+=(lipC*clamp(.22+.95*y/(ys*.8),0.,1.7)-c)*lips*ss(-.012,.03,cb(m).y-cs.y+.3*(ys-dot(m,W)))*lip*.7; }
  o=vec4(mix(c0,clamp(c,0.,1.),w),1); }`,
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
    for (const x in U) { const l = P.u[x] ??= g.getUniformLocation(P.p, x), y = U[x]; if (y instanceof WebGLTexture) { g.activeTexture(g.TEXTURE0 + n); g.bindTexture(x === 't' ? g.TEXTURE_3D : g.TEXTURE_2D, y); g.uniform1i(l, n++); } else if (x === 'd') g.uniform2i(l, ...y); else if (x === 'r' || x === 'n1' || x === 'n2') g.uniform1i(l, y); else if (x === 'br') g.uniform4fv(l, y); else if (x === 'bw') g.uniform1fv(l, y); else if (Array.isArray(y)) g['uniform' + y.length + 'f'](l, ...y); else g.uniform1f(l, y); }
    g.drawArrays(g.TRIANGLES, 0, 3); g.activeTexture(g.TEXTURE0);
  }
  up(im) { const g = this.g; g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, this.src); g.pixelStorei(g.UNPACK_FLIP_Y_WEBGL, false); g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, im); }
  setLut(d) { if (this.lk === d) return; this.lk = d; const g = this.g, n = Math.round(Math.cbrt(d.length / 3)), z = new Uint8Array(n * n * n * 4); for (let i = 0, j = 0; i < d.length; i += 3, j += 4) { z[j] = d[i]; z[j + 1] = d[i + 1]; z[j + 2] = d[i + 2]; z[j + 3] = 255; } this.ln = n; g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_3D, this.lt); g.texImage3D(g.TEXTURE_3D, 0, g.RGBA8, n, n, n, 0, g.RGBA, g.UNSIGNED_BYTE, z); }
  draw(im, w, h, lut, faces, B) {                  // 畫面的第一列在貼圖的最上面：所有中間步驟都是「上下顛倒」，最後一步轉回來
    const g = this.g; if (this.cv.width !== w || this.cv.height !== h) { this.cv.width = w; this.cv.height = h; this.pp = null; } this.up(im); let t = this.src;
    if (faces && faces.length && this.hq) {
      const f32 = [g.RGBA32F, g.NEAREST], f16 = [g.RGBA16F, g.LINEAR]; this.S ??= { a: this.buf(256, 256, [f32, f32]), b: this.buf(256, 256, [f32, f32]), m: this.buf(256, 256, [f16, f32]), k: this.buf(256, 256, [f16, f16]), l: this.buf(256, 256, [f16, f16]), y: [0, 1].map(() => this.buf(512, 512, [[g.RGBA8, g.LINEAR]])), c: [1, 2, 3, 4, 5].map(() => { const c = document.createElement('canvas'); c.width = c.height = 512; return { x: c.getContext('2d', { willReadFrequently: false }), t: this.tex(g.LINEAR), c }; }) };
      this.pp ??= [0, 1].map(() => this.buf(w, h, [[g.RGBA8, g.LINEAR]])); let i = 0; const k_ = q => (B[q] || 0) / 100;
      for (const F of faces) {
        const P = F.p.map(q => [q[0] * h, q[1] * h]), G = faceAxes(P), { ec, S, r: rr, d: dd, L } = G, R = 2.15 * S, c = [ec[0] + dd[0] * .5 * S, ec[1] + dd[1] * .5 * S], bx = [(c[0] - R) / w, (c[1] - R) / h, 2 * R / w, 2 * R / h], r = 7, { a, b, m, k, l } = this.S;
        faceMasks(this.S.c, P, G, c[0] - R, c[1] - R, 512 / (2 * R), B); this.S.c.forEach(q => { g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, q.t); g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, q.c); }); const [k1, k2, k3, k4, k5] = this.S.c.map(q => q.t), Y = this.S.y, ys = Math.max(.05, F.sk[0] * .2126 + F.sk[1] * .7152 + F.sk[2] * .0722), spt = 1 - (1 - k_('spot')) * (1 - .7 * k_('smooth'));
        this.run('yuv', { a: t, bx }, Y[0]); [[0, 1, 1], [1, 0, 1], [0, 1, -1], [1, 0, -1]].forEach(([x, y, sg], n) => this.run('morph', { a: Y[n & 1].T[0], d: [x, y], r: 6, sg }, Y[1 - (n & 1)])); const C = Y[0].T[0];
        this.run('crop', { a: t, C, bx, ys, spt }, a); this.run('blur', { a: a.T[0], b: a.T[1], d: [1, 0], r }, b); this.run('blur', { a: b.T[0], b: b.T[1], d: [0, 1], r }, m);
        this.run('pre', { a: a.T[0], mm: m.T[0], k1, k2, sk: F.sk }, l); for (let n = 0; n < 2; n++) { this.run('blur', { a: l.T[0], b: l.T[0], d: [1, 0], r: 18 }, b); this.run('blur', { a: b.T[0], b: b.T[0], d: [0, 1], r: 18 }, l); }
        this.run('coef', { a: m.T[0], b: m.T[1], eps: .0045 + .003 * k_('smooth') }, a); this.run('blur', { a: a.T[0], b: a.T[1], d: [1, 0], r }, b); this.run('blur', { a: b.T[0], b: b.T[1], d: [0, 1], r }, k);
        const [o1, o2] = faceBrushes(P, B, G), bs = [...o1, ...o2].slice(0, 64), br = new Float32Array(256), bw = new Float32Array(64).fill(1); bs.forEach((q, n) => { br.set(q.slice(0, 4), n * 4); bw[n] = q[4]; });
        const iris = n => { const q = FACES.ix[n].map(j => P[j]), z = L(q[0]); return [z[0], z[1], q.slice(1).reduce((s, y) => s + Math.hypot(y[0] - q[0][0], y[1] - q[0][1]), 0) / 4 / S]; }, col = n => { const x = ST.opt.beautyC[n][B[n + 'C']] || Object.values(ST.opt.beautyC[n])[0]; return [1, 3, 5].map(j => parseInt(x[1].slice(j, j + 2), 16) / 255); };
        const to = this.pp[i ^= 1]; this.run('face', { a: t, A: k.T[0], B: k.T[1], M: m.T[0], L: l.T[0], C, k1, k2, k3, k4, k5, bx, sz: [w, h], ec, rr, dd, S, w: F.w, sk: F.sk, lipC: col('lip'), bluC: col('blush'), shaC: col('shadow'), ir1: iris('irl'), ir2: iris('irr'), e12: [...L(G.e1), ...L(G.e2)], br, bw, n1: o1.length, n2: o2.length,
          spt, ton: k_('tone'), smo: k_('smooth'), eve: k_('even'), whi: k_('white'), ros: k_('rosy'), bag: k_('bag'), fol: k_('fold'), mat: k_('matte'), tee: k_('teeth'), bri: k_('bright'), sha: k_('sharp'), eye: k_('eye'), lip: k_('lip'), blu: k_('blush'), shd: k_('shadow'), lin: k_('liner'), bro: k_('brow'), con: k_('contour') }, to); t = to.T[0];
      }
    }
    if (lut) { this.setLut(lut); this.out('lut', { a: t, t: this.lt, n: this.ln }); } else this.out('copy', { a: t });
  }
  out(k, U) { this.run(k + 'F', U); }
}
// ------------------------------------------------------------------ 臉：座標、遮罩、美型（和 beauty.py 的 axes、shapes、brushes 一樣）
const mean2 = a => [a.reduce((s, q) => s + q[0], 0) / a.length, a.reduce((s, q) => s + q[1], 0) / a.length], sst = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const fpt = (P, k) => FACES.ix[k].map(i => P[i]);
function faceAxes(P) {
  const e1 = mean2(fpt(P, 'eyl')), e2 = mean2(fpt(P, 'eyr')), lo = fpt(P, 'lipo'), mo = mean2([lo[0], lo[10]]), ec = mean2([e1, e2]), v = [mo[0] - ec[0], mo[1] - ec[1]], n = Math.hypot(...v), S = Math.max(Math.hypot(e2[0] - e1[0], e2[1] - e1[1]), n, 1e-6), d = [v[0] / (n + 1e-9), v[1] / (n + 1e-9)], r = [d[1], -d[0]];
  return { e1, e2, ec, S, d, r, L: q => { const x = q[0] - ec[0], y = q[1] - ec[1]; return [(x * r[0] + y * r[1]) / S, (x * d[0] + y * d[1]) / S]; } };
}
function faceMasks(C, P, { S, d, r }, x0, y0, z, B) {
  const g = k => fpt(P, k), dn = (a, t) => a.map(q => [q[0] + d[0] * S * t, q[1] + d[1] * S * t]), px = S * z, el = g('eyl'), er = g('eyr'), up = [0, 15, 14, 13, 12, 11, 10, 9, 8], sh = (q, t) => [q[0] + r[0] * S * t, q[1] + r[1] * S * t], one = q => dn([q], .14)[0];
  C.forEach(({ x }) => { x.globalCompositeOperation = 'source-over'; x.filter = 'none'; x.fillStyle = '#000'; x.fillRect(0, 0, 512, 512); x.globalCompositeOperation = 'lighter'; x.lineCap = x.lineJoin = 'round'; });
  const put = (i, j, bl, S_) => { const x = C[i].x; x.filter = `blur(${Math.max(.3, bl * px)}px)`; x.fillStyle = x.strokeStyle = ['#f00', '#0f0', '#00f'][j]; x.beginPath(); const T = q => [(q[0] - x0) * z, (q[1] - y0) * z]; let line = 0;
    for (const s of S_) { if (s[0] === 'dot') { const c = T(s[1]); x.moveTo(c[0] + s[2] * px, c[1]); x.arc(c[0], c[1], s[2] * px, 0, 7); } else for (const q of s[0] === 'line' ? [s[1]] : s[1]) { q.forEach((y, n) => n ? x.lineTo(...T(y)) : x.moveTo(...T(y))); if (s[0] === 'poly') x.closePath(); else line = s[2]; } }
    if (line) { x.lineWidth = Math.max(1, line * px); x.stroke(); } else x.fill('evenodd'); };
  put(0, 0, .07, [['poly', [g('oval')]]]); put(0, 1, .018, [['poly', [g('lipo'), g('lipi')]]]); put(0, 2, .012, [['poly', [g('lipi')]]]); put(1, 0, .014, [['poly', [el, er]]]); put(1, 1, .03, [['poly', [g('brl'), g('brr')]]]);
  { const [n1, n2, n3, n4] = g('alar'), mx = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]; put(4, 0, .045, [['line', dn([mx(n3, n4, .2), mx(n3, n4, .8)], .05), .17]]); put(4, 0, .045, [['line', [n1, n3], .07], ['line', [n2, n4], .07]]); }
  if (B.bag) put(1, 2, .05, [['poly', [[...dn(el.slice(1, 8), .05), ...dn(g('unl').reverse(), .04)], [...dn(er.slice(1, 8), .05), ...dn(g('unr').reverse(), .04)]]]]); if (B.fold) put(2, 0, .05, [['line', g('fol'), .12], ['line', g('for'), .12]]);
  if (B.blush) put(2, 1, .13, [['dot', sh(mean2(g('chl')), -.04), .27], ['dot', sh(mean2(g('chr')), .04), .27]]);
  if (B.contour) { put(2, 2, .12, [['line', g('oval').slice(8, 16), .3], ['line', g('oval').slice(21, 29), .3]]); put(3, 0, .06, [['line', g('bridge'), .09]]); put(3, 0, .06, [['dot', one(mean2(g('unl').slice(1, 4))), .1], ['dot', one(mean2(g('unr').slice(1, 4))), .1]]); }
  if (B.shadow) put(3, 1, .045, [['poly', [[...up.map(i => el[i]), ...g('upl').reverse()], [...up.map(i => er[i]), ...g('upr').reverse()]]]]); if (B.liner) put(3, 2, .01, [['line', up.slice(0, 8).map(i => el[i]), .03], ['line', up.slice(0, 8).map(i => er[i]), .03]]);
}
function faceBrushes(P, B, { L }) {
  const O = ['slim', 'small', 'vface', 'jaw', 'cheek'], lim = 1.5 / Math.max(1.5, O.reduce((s, q) => s + (B[q] || 0) / 100, 0)), k = q => (B[q] || 0) / 100 * (O.includes(q) ? lim : 1), I = FACES.ix, g = (x, c, w) => Math.exp(-(((x - c) / w) ** 2)), out = [], mid = [];
  if (['slim', 'small', 'vface', 'jaw', 'cheek', 'chin', 'fore'].some(q => k(q))) {
    for (const i of I.oval) { const [X, Y] = L(P[i]), vx = -X * (k('slim') * .13 * sst(-.4, .5, Y) + k('small') * .08 + k('vface') * .22 * sst(.7, 1.4, Y) + k('jaw') * .15 * g(Y, 1.2, .38) + k('cheek') * .12 * g(Y, .4, .38)), vy = -(Y - .6) * k('small') * .09 + k('chin') * .17 * sst(1.25, 1.8, Y) - k('fore') * .17 * (1 - sst(-.9, -.35, Y)); out.push([X + vx, Y + vy, vx, vy, .36]); }
    for (const i of [I.eyl[0], I.eyr[0], I.eyl[8], I.eyr[8], I.bridge[5], I.lipo[0], I.lipo[10], I.lipo[5]]) { const [X, Y] = L(P[i]), vx = -X * k('small') * .09, vy = -(Y - .6) * k('small') * .09; out.push([X + vx, Y + vy, vx, vy, .3]); }
  }
  const F = (i, vx, vy, w) => { const [X, Y] = L(P[i]); mid.push([X + vx, Y + vy, vx, vy, w]); }, X = i => L(P[i])[0];
  if (k('nose') || k('nlen')) { for (const i of I.alar) F(i, -(X(i) - X(I.bridge[5])) * k('nose') * .24, k('nlen') * .05, .19); F(I.bridge[5], 0, k('nlen') * .09, .16); F(I.bridge[2], 0, 0, .15); }
  if (k('mouth') || k('smile') || k('lipt')) { const c = (X(I.lipo[0]) + X(I.lipo[10])) / 2; for (const i of [I.lipo[0], I.lipo[10]]) F(i, (X(i) - c) * (k('mouth') * .2 + k('smile') * .07), -k('smile') * .11, .2); F(I.lipo[15], 0, -k('lipt') * .055 - k('mouth') * .03, .13); F(I.lipo[5], 0, k('lipt') * .065 + k('mouth') * .03, .15); }
  if (k('eyed')) for (const [a, b] of [['eyl', -1], ['eyr', 1]]) { const q = L(mean2(fpt(P, a))); mid.push([q[0] + b * k('eyed') * .06, q[1], b * k('eyed') * .06, 0, .3]); }
  if (k('browh')) { for (const a of ['brl', 'brr']) for (const i of [0, 2, 4]) F(I[a][i], 0, -k('browh') * .08, .17); for (const a of ['eyl', 'eyr']) { const q = L(mean2(fpt(P, a))); mid.push([q[0], q[1], 0, 0, .17]); } }
  return [out, mid];
}
// ------------------------------------------------------------------ 預覽
const FXC = document.createElement('canvas'); FXC.id = 'fx'; v.insertAdjacentElement('afterend', FXC);
let FX = null, FXT = null, FXL = null, FXLk = '', FACES = null, FSt = null, fxRaw = false, fxLive = null, fxT = 0, LUTS = null, LKT = null, LKC = 'tip';
const AK = { amt: '風格強度', ev: '亮度', con: '對比', sat: '鮮豔', temp: '色溫', tint: '色調', hi: '亮部', sh: '暗部' };
const fxSet = () => fxLive ? { ...ST.set, ...fxLive } : ST.set;
const adjOn = a => Object.keys(AK).some(k => k !== 'amt' && a && a[k]), beaOn = b => !!(ST && ST.opt.beautyK && b && Object.keys(ST.opt.beautyK).some(k => b[k]));
function facesAt(t, who) {
  if (!FACES) return []; const x = t * FACES.fps, o = [], N = FACES.k * 2 + 4, D = FACES.d, U = FACES.unit;
  for (const k of FACES.tracks) { const n = k.n, p = x - k.s; if (p < -3 || p > n + 2) continue; const q = Math.min(Math.max(p, 0), n - 1), i = Math.floor(q), a = (k.o + i) * N, b = (k.o + Math.min(i + 1, n - 1)) * N, y = j => (D[a + j] + (D[b + j] - D[a + j]) * (q - i)) / U, w = y(N - 1) * Math.min(1, (p + 3) / 6, (n + 2 - p) / 6); if (w <= .01) continue; const P = []; for (let j = 0; j < N - 4; j += 2) P.push([y(j), y(j + 1)]); o.push({ p: P, sk: [y(N - 4), y(N - 3), y(N - 2)], w, z: k.z }); }
  return who === 'main' && o.length > 1 ? [o.reduce((a, b) => b.z > a.z ? b : a)] : o;
}
function fxDraw() {
  if (!ST || !FX || !FX.g) return; const S = fxSet(), b = beaOn(S.beauty) && FACES, on = !fxRaw && (FXL || b) && v.readyState >= 2 && v.videoWidth; FXC.style.display = on ? 'block' : 'none'; if (!on) return;
  if (FXC.style.transform !== v.style.transform) { FXC.style.transformOrigin = '50% 38%'; FXC.style.transform = v.style.transform; }
  FX.draw(v, v.videoWidth, v.videoHeight, FXL, b ? facesAt(fxT || v.currentTime, S.beauty.who) : null, S.beauty);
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
  if (FSt.ready && !FACES) { const j = await jget('/facedata').catch(() => null), b = j && await fetch('/facebin?id=' + j.id).then(r => r.ok ? r.arrayBuffer() : null).catch(() => null); if (b) { j.d = new Int16Array(b); FACES = j; } fxDraw(); } const b = $('#beSt'); if (b) b.innerHTML = beStat(); if (FSt.running) fcT = setTimeout(facePoll, 1000);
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
let BEC = 'one'; const beCol = k => ST.opt.beautyC[k] ? k + 'C' : null, bePre = () => Object.entries(ST.opt.beauty).find(([, x]) => Object.keys(ST.opt.beautyK).every(k => (x.v[k] || 0) === (ST.set.beauty[k] || 0) && (!beCol(k) || !x.v[k] || x.v[beCol(k)] === ST.set.beauty[beCol(k)])));
function beStat() {
  const n = beaOn(ST.set.beauty); if (!FSt) return ''; if (FSt.running) return `<i class="spn"></i>正在找臉的位置 ${FSt.pct}%，好了會直接看到效果`; if (FSt.err) return `<i class="wd"></i>${esc2(FSt.err)}`;
  if (FSt.ready && FACES && !FACES.tracks.length) return '<i class="wd"></i>這支影片沒有找到夠大的正臉，美顏不會有效果'; return n && FSt.ready ? '✓ 只處理人臉，商品不會變。輸出時和切片段一起做' : '';
}
function beDraw() {
  if (!ST) return; const B = $('#beautyPane'); if (!ST.opt.beautyK) { B.innerHTML = '<p class="phint">這個功能需要新版剪輯器，請按上方的「立即更新剪輯器」。</p>'; return; } const b = ST.set.beauty, on = bePre();
  const K = ST.opt.beautyK, used = c => Object.keys(K).filter(k => K[k].c === c && b[k]).length, cats = [['one', '一鍵'], ['skin', '美顏'], ['shape', '美型'], ['make', '美妝']];
  const row = k => `${slid(k, K[k].n, b[k] || 0, K[k].lo)}${ST.opt.beautyC[k] ? `<div class="bsw">${Object.entries(ST.opt.beautyC[k]).map(([c, x]) => `<button data-sw="${k}" data-v="${c}" class="${b[k + 'C'] === c ? 'on' : ''}" title="${x[0]}"><i style="background:${x[1]}"></i>${x[0]}</button>`).join('')}</div>` : ''}`;
  B.innerHTML = `<div class="fxtop"><button id="beRaw">按住看原本</button><button id="beGo">跳到有臉的地方</button>${beaOn(b) ? '<button data-b="off">全部關掉</button>' : ''}</div>
    <div class="opts lkc">${cats.map(([c, n]) => `<button data-bc="${c}" class="${c === BEC ? 'on' : ''}">${n}${c !== 'one' && used(c) ? ` ${used(c)}` : ''}</button>`).join('')}</div>
    ${BEC === 'one' ? `<div class="bep">${Object.entries(ST.opt.beauty).map(([k, x]) => `<button data-b="${k}" class="${on && on[0] === k ? 'on' : ''}">${x.n}</button>`).join('')}</div><p class="phint" style="margin-top:12px">選一個最接近的，再到旁邊的「美顏」「美型」「美妝」調細節。</p>` : `<div class="fxsl">${Object.keys(K).filter(k => K[k].c === BEC).map(row).join('')}</div><p class="phint" style="margin-top:12px">在滑桿上點兩下會歸零。</p>`}
    <div id="beSt">${beStat()}</div><h4 class="grp">套用到</h4><div class="opts">${[['all', '所有人'], ['main', '只有主角']].map(([k, n]) => `<button data-who="${k}" class="${(b.who || 'all') === k ? 'on' : ''}">${n}</button>`).join('')}</div>`; hold($('#beRaw'));
}
const bePut = async (p, l) => { await fxPut({ beauty: p }, l); beDraw(); };
$('#beautyPane').addEventListener('click', e => { let b; const S = ST.set.beauty; if (b = e.target.closest('[data-bc]')) { BEC = b.dataset.bc; return beDraw(); } if (b = e.target.closest('[data-b]')) return bePut({ ...ST.opt.beauty[b.dataset.b].v, who: S.who }, '改美顏'); if (b = e.target.closest('[data-who]')) return bePut({ ...S, who: b.dataset.who }, '改美顏'); if (b = e.target.closest('[data-sw]')) return bePut({ ...S, [b.dataset.sw + 'C']: b.dataset.v, [b.dataset.sw]: S[b.dataset.sw] || 40 }, '改美顏'); if (e.target.id === 'beGo') { if (!FACES) return toast('先選一個美顏程度，找到臉之後就能跳過去'); const T = [...FACES.tracks].sort((a, b) => b.n - a.n)[0]; if (T) { let x = (T.s + T.n / 2) / FACES.fps; const s = spans.find(q => q.pe > T.s / FACES.fps + .5 && q.ps < (T.s + T.n) / FACES.fps - .5); if (s) x = Math.min(Math.max(x, s.ps + .2), s.pe - .2); seekRaw(x); } } });
$('#beautyPane').addEventListener('input', e => { const k = e.target.dataset.s; if (!k) return; e.target.nextElementSibling.textContent = e.target.value; fxTry({ beauty: { ...ST.set.beauty, ...(fxLive && fxLive.beauty), [k]: +e.target.value } }); });
$('#beautyPane').addEventListener('change', e => { const k = e.target.dataset.s; if (k) bePut({ ...ST.set.beauty, [k]: +e.target.value }, '改美顏'); });
$('#beautyPane').addEventListener('dblclick', e => { const x = e.target.closest('.fxs'); if (x) bePut({ ...ST.set.beauty, [x.querySelector('input').dataset.s]: 0 }, '改美顏'); });
if (ST) applyStudioPreview();
