/* 美顏的快速版：beauty.py 的 shade（上色）和最後的「加回去＋變形」。公式和 beauty.py 一樣，改一邊要改另一邊。
   需要 AVX2（2013 年以後的處理器）。沒有這個檔案或處理器不支援時，beauty.py 會用原本的算法。
   編譯：python native/build.py */
#include <immintrin.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
#define VER 3
#define MW 1024
#define IL static inline __attribute__((always_inline))
API int bf_version(void) { return VER; }

IL float mn(float a, float b) { return a < b ? a : b; }
IL float mx(float a, float b) { return a > b ? a : b; }
IL float cl(float v, float a, float b) { return mn(mx(v, a), b); }
IL float sst(float a, float b, float x) { float t = cl((x - a) * (1.f / (b - a)), 0, 1); return t * t * (3 - 2 * t); }
IL float ex(float x) {                                       /* e^x，誤差約百萬分之一 */
    x = mx(x, -80.f) * 1.44269504f;
    float f = floorf(x), r = x - f;
    float p = 1.f + r * (.693147182f + r * (.240226462f + r * (.0555032840f + r * (.00967884300f + r * .00124396f))));
    union { int32_t i; float f; } u;
    u.i = ((int32_t)f + 127) << 23;
    return u.f * p;
}
IL float lum(float r, float g, float b) { return .2126f * r + .7152f * g + .0722f * b; }
IL float cbf(float r, float g, float b) { return -.1146f * r - .3854f * g + .5f * b; }
IL float crf(float r, float g, float b) { return .5f * r - .4542f * g - .0458f * b; }

typedef struct { int i0, i1; float t; } Tap;
static void taps(Tap *t, int n, int m) {                     /* 和 cv2.resize INTER_LINEAR 一樣的對位 */
    for (int x = 0; x < n; x++) {
        float s = (x + .5f) * m / n - .5f;
        int i = (int)floorf(s);
        float f = s - i;
        if (i < 0) i = 0, f = 0;
        if (i >= m - 1) i = m - 1, f = 0;
        t[x].i0 = i; t[x].i1 = i < m - 1 ? i + 1 : i; t[x].t = f;
    }
}

/* k 的順序見 beauty.py 的 ORD */
enum { SMOOTH, EVEN, WHITE, ROSY, BAG, FOLD, MATTE, TEETH, BRIGHT, SHARP, LIP, BLUSH, SHADOW, LINER, BROW, CONTOUR, SPOT, TONE };
enum { FACE, LIPS, INNER, EYES, BROWS, NOSE, UNDER, FOLDS, CHEEKS, SIDES, LIGHT, LIDS, LASH, NM };

/* y3：yuv 小圖（交錯）；y4：補掉小黑點的 yuv 小圖；low：12 層（m、A、B、L 各 rgb）lw×lh；ms：遮罩，沒用到的是 NULL
   g：[X0, X往右, X往下, Y0, Y往右, Y往下]；iris：兩眼各 (X, Y, 半徑)；col：口紅、腮紅、眼影的顏色；out：3 層 w×h，YUV 差多少 */
API int bf_shade(int w, int h, const uint8_t *y3, const uint8_t *y4, int lw, int lh, const float *low, const uint8_t *const *ms,
                 const float *k, const float *g, const float *iris, const float *col, const float *sk, float W, float *out) {
    if (w > MW || lw > MW) return 1;
    static __thread float r_[12][MW + 8] __attribute__((aligned(32))), b_[12][MW + 8] __attribute__((aligned(32))), M[NM][MW + 8] __attribute__((aligned(32)));
    static __thread float R0[MW + 8], G0[MW + 8], B0[MW + 8], R1[MW + 8], G1[MW + 8], B1[MW + 8];
    static __thread Tap tx[MW];
    static __thread int32_t i0[MW], i1[MW];
    static __thread float tf[MW];
    taps(tx, w, lw);
    for (int x = 0; x < w; x++) i0[x] = tx[x].i0, i1[x] = tx[x].i1, tf[x] = tx[x].t;
    Tap *ty = malloc(sizeof(Tap) * h);
    if (!ty) return 2;
    taps(ty, h, lh);
    memset(M, 0, sizeof M);
    const float ys = mx(.05f, lum(sk[0], sk[1], sk[2])), iy = 1.f / ys, u0 = cbf(sk[0], sk[1], sk[2]), t0 = crf(sk[0], sk[1], sk[2]);
    const float spot = 1 - (1 - k[SPOT]) * (1 - .7f * k[SMOOTH]), tint = k[WHITE] != 0 || k[ROSY] != 0 || k[TONE] != 0 || k[EVEN] != 0 ? 1.f : 0.f;
    const float *lp = col, *bl = col + 3, *sh = col + 6;
    for (int y = 0; y < h; y++) {
        for (int q = 0; q < 12; q++) {
            const float *a = low + (size_t)lw * (lh * q + ty[y].i0), *b = low + (size_t)lw * (lh * q + ty[y].i1);
            const float t = ty[y].t;
            float *restrict d = r_[q], *restrict e = b_[q];
            for (int x = 0; x < lw; x++) d[x] = a[x] + (b[x] - a[x]) * t;
            for (int x = 0; x < w; x++) e[x] = d[i0[x]] + (d[i1[x]] - d[i0[x]]) * tf[x];
        }
        for (int q = 0; q < NM; q++)
            if (ms[q]) { const uint8_t *s = ms[q] + (size_t)w * y; float *restrict d = M[q]; for (int x = 0; x < w; x++) d[x] = s[x] * (1.f / 255); }
        for (int j = 0; j < 2; j++) {
            const uint8_t *s = (j ? y4 : y3) + (size_t)w * 3 * y;
            float *restrict r = j ? R1 : R0, *restrict gg = j ? G1 : G0, *restrict b = j ? B1 : B0;
            for (int x = 0; x < w; x++) {
                float Y = (s[3 * x] - 16) * (1.f / 219), U = (s[3 * x + 1] - 128) * (1.f / 224), V = (s[3 * x + 2] - 128) * (1.f / 224);
                r[x] = cl(Y + 1.5748f * V, 0, 1); gg[x] = cl(Y - .18732f * U - .46812f * V, 0, 1); b[x] = cl(Y + 1.8556f * U, 0, 1);
            }
        }
        float *restrict oy = out + (size_t)w * y, *restrict ou = oy + (size_t)w * h, *restrict ov = ou + (size_t)w * h;
        const float X0 = g[0] + g[2] * y, Y0 = g[3] + g[5] * y;
#pragma GCC ivdep
        for (int x = 0; x < w; x++) {
            const float X = X0 + g[1] * x, Yy = Y0 + g[4] * x;
            const float r0 = R0[x], g0 = G0[x], b0 = B0[x];
            float r = r0, gg = g0, b = b0, y1, z, z2;
            const float mr = b_[0][x], mg = b_[1][x], mb = b_[2][x], Lr = b_[9][x], Lg = b_[10][x], Lb = b_[11][x];
            const float ly = lum(mr, mg, mb), ym = ly * iy, du = cbf(mr, mg, mb) - u0, dt = crf(mr, mg, mb) - t0, d2 = du * du + dt * dt;
            const float hair = sst(.34f, .56f, lum(R1[x], G1[x], B1[x]) * iy);
            const float skin = ex(d2 * (-1 / .0065f)) * sst(.25f, .52f, ym) * hair, loose = ex(d2 * (-1 / .009f)) * sst(.25f, .45f, ym) * hair;
            const float face = M[FACE][x], eyes = M[EYES][x], exc = cl(1 - eyes * 1.3f - M[BROWS][x] * .85f - M[LIPS][x] - M[INNER][x], 0, 1), sk0 = face * loose * exc, sm = sk0 * (1 - M[NOSE][x] * .75f);
            const float Dr = Lr - mr, Dg = Lg - mg, Db = Lb - mb, Dy = lum(Dr, Dg, Db);
            const float qr = R1[x] - r0, qg = G1[x] - g0, qb = B1[x] - b0;
            z = sm * (1 - sst(.3f, .5f, lum(qr, qg, qb) * iy)) * spot;
            r += qr * z; gg += qg * z; b += qb * z;
            z = sm * (k[SMOOTH] * .86f);
            r += (b_[3][x] * r + b_[6][x] - r) * z; gg += (b_[4][x] * gg + b_[7][x] - gg) * z; b += (b_[5][x] * b + b_[8][x] - b) * z;
            z = sm * k[EVEN]; z2 = z * .5f * cl(Dy, -.03f, .07f);
            r += z2 + z * .7f * cl(Dr - Dy, -.09f, .09f); gg += z2 + z * .7f * cl(Dg - Dy, -.09f, .09f); b += z2 + z * .7f * cl(Db - Dy, -.09f, .09f);
            z = M[UNDER][x] * loose * (k[BAG] * .8f);
            r += z * cl(Dr, -.02f, .2f); gg += z * cl(Dg, -.02f, .2f); b += z * cl(Db, -.02f, .2f);
            z = M[FOLDS][x] * loose * exc * (k[FOLD] * .7f);
            r += z * cl(Dr, 0, .18f); gg += z * cl(Dg, 0, .18f); b += z * cl(Db, 0, .18f);
            y1 = mx(lum(r, gg, b), .01f);
            z = 1 - sm * (k[MATTE] * .7f) * mx(0, y1 - (lum(Lr, Lg, Lb) + .04f)) / y1;
            r *= z; gg *= z; b *= z;
            z = face * (1 - exc) * (k[SHARP] * .35f);
            r += (r0 - mr) * z; gg += (g0 - mg) * z; b += (b0 - mb) * z;
            /* 美白、冷暖、紅潤：臉、耳朵、脖子一起 */
            z = mx(sk0, (1 - sst(.84f, 1.f, sqrtf(X * X + (Yy - .5f) * (Yy - .5f)) * (1 / 2.1f))) * (1 - sst(1.35f, 1.75f, fabsf(X))) * skin) * tint;
            r += (cl(r, 0, 1) - r) * tint; gg += (cl(gg, 0, 1) - gg) * tint; b += (cl(b, 0, 1) - b) * tint;
            {
                const float y0 = lum(r, gg, b), yn = y0 + z * y0 * (1 - y0) * (.62f * k[WHITE] + .05f * k[ROSY]), ly2 = lum(Lr, Lg, Lb), n = z * (1 - face) * k[EVEN] * .5f;
                float cb = (b - y0) * (1 / 1.8556f), cr = (r - y0) * (1 / 1.5748f);
                cb += ((Lb - ly2) * (1 / 1.8556f) - cb) * n; cr += ((Lr - ly2) * (1 / 1.5748f) - cr) * n;
                cb = cb * (1 - z * .3f * k[WHITE]) + z * (.012f * k[ROSY] - .03f * k[TONE]);
                cr = cr * (1 - z * .3f * k[WHITE]) + z * (.022f * k[ROSY] + .012f * k[TONE]);
                r = yn + 1.5748f * cr; gg = yn - .18732f * cb - .46812f * cr; b = yn + 1.8556f * cb;
            }
            float ir = 1 - sst(iris[2] * .85f, iris[2] * 1.15f, sqrtf((X - iris[0]) * (X - iris[0]) + (Yy - iris[1]) * (Yy - iris[1])));
            ir = cl(ir + 1 - sst(iris[5] * .85f, iris[5] * 1.15f, sqrtf((X - iris[3]) * (X - iris[3]) + (Yy - iris[4]) * (Yy - iris[4]))), 0, 1);
            const float e = eyes * k[BRIGHT], wh = e * (1 - ir), bon = k[BRIGHT] > 0 ? 1.f : 0.f;
            y1 = lum(r, gg, b);
            r += (cl(r, 0, 1) - r) * bon; gg += (cl(gg, 0, 1) - gg) * bon; b += (cl(b, 0, 1) - b) * bon;
            z = wh * .45f + e * ir * .35f; z2 = e * ir * .5f;
            r += (y1 - r) * wh * .35f + z * r * (1 - r) + mx(r0 - mr, 0) * z2; gg += (y1 - gg) * wh * .35f + z * gg * (1 - gg) + mx(g0 - mg, 0) * z2; b += (y1 - b) * wh * .35f + z * b * (1 - b) + mx(b0 - mb, 0) * z2;
            y1 = lum(r, gg, b);
            z = M[INNER][x] * sst(.3f, .55f, y1 * iy) * (1 - sst(-.01f, .04f, crf(r, gg, b) - t0)) * k[TEETH];
            z2 = k[TEETH] > 0 ? 1.f : 0.f;
            r += (cl(r, 0, 1) - r) * z2; gg += (cl(gg, 0, 1) - gg) * z2; b += (cl(b, 0, 1) - b) * z2;
            r += (y1 - r) * z * .8f; gg += (y1 - gg) * z * .8f; b += (y1 * .99f - b) * z * .8f;
            r += z * .8f * r * (1 - r); gg += z * .8f * gg * (1 - gg); b += z * .8f * b * (1 - b);
            z = M[LIDS][x] * (1 - eyes) * loose * (k[SHADOW] * .75f);
            r *= 1 - z * (1 - sh[0]); gg *= 1 - z * (1 - sh[1]); b *= 1 - z * (1 - sh[2]);
            z = 1 - M[LASH][x] * (k[LINER] * .8f);
            r *= z; gg *= z; b *= z;
            z = 1 - M[BROWS][x] * (1 - sst(.6f, .95f, lum(r, gg, b) * iy)) * (k[BROW] * .5f);
            r *= z; gg *= z; b *= z;
            z = M[CHEEKS][x] * skin * face * (k[BLUSH] * .6f);
            r *= 1 - z * (1 - bl[0]); gg *= 1 - z * (1 - bl[1]); b *= 1 - z * (1 - bl[2]);
            z = M[SIDES][x] * skin * face * (k[CONTOUR] * .3f);
            r *= 1 - z * .75f; gg *= 1 - z; b *= 1 - z * 1.12f;
            z = M[LIGHT][x] * skin * (k[CONTOUR] * .4f);
            r += z * r * (1 - r); gg += z * gg * (1 - gg); b += z * b * (1 - b);
            z = cl(.22f + .95f * lum(r, gg, b) / (ys * .8f), 0, 1.7f);
            z2 = M[LIPS][x] * sst(-.012f, .03f, dt + .3f * (ys - ly)) * (k[LIP] * .7f);
            r += (lp[0] * z - r) * z2; gg += (lp[1] * z - gg) * z2; b += (lp[2] * z - b) * z2;
            r = (cl(r, 0, 1) - r0) * W; gg = (cl(gg, 0, 1) - g0) * W; b = (cl(b, 0, 1) - b0) * W;
            z = lum(r, gg, b);
            oy[x] = z * 219; ou[x] = (b - z) * (224 / 1.8556f); ov[x] = (r - z) * (224 / 1.5748f);
        }
    }
    free(ty);
    return 0;
}

#define FR 64
static int16_t CW[FR][4];
static int cw_ok;
static void cubic(void) {
    for (int i = 0; i < FR; i++) {
        double x = i / (double)FR, A = -.75, c[4];
        c[0] = ((A * (x + 1) - 5 * A) * (x + 1) + 8 * A) * (x + 1) - 4 * A;
        c[1] = ((A + 2) * x - (A + 3)) * x * x + 1;
        c[2] = ((A + 2) * (1 - x) - (A + 3)) * (1 - x) * (1 - x) + 1;
        c[3] = 1 - c[0] - c[1] - c[2];
        int s = 0;
        for (int j = 0; j < 4; j++) s += CW[i][j] = (int16_t)lrint(c[j] * 2048);
        CW[i][x < .5 ? 1 : 2] += 2048 - s;
    }
    cw_ok = 1;
}
IL uint8_t samp(const uint8_t *a, const uint8_t *b, const uint8_t *c, const uint8_t *d, int fx, int fy) {
    int32_t v[4];
    memcpy(v, a, 4); memcpy(v + 1, b, 4); memcpy(v + 2, c, 4); memcpy(v + 3, d, 4);
    __m256i p = _mm256_cvtepu8_epi16(_mm_loadu_si128((const __m128i *)v));
    p = _mm256_madd_epi16(p, _mm256_broadcastq_epi64(_mm_loadl_epi64((const __m128i *)CW[fx])));
    __m128i s = _mm_hadd_epi32(_mm256_castsi256_si128(p), _mm256_extracti128_si256(p, 1));
    s = _mm_mullo_epi32(s, _mm_cvtepi16_epi32(_mm_loadl_epi64((const __m128i *)CW[fy])));
    s = _mm_hadd_epi32(s, s); s = _mm_hadd_epi32(s, s);
    int r = (_mm_cvtsi128_si32(s) + (1 << 21)) >> 22;
    return r < 0 ? 0 : r > 255 ? 255 : r;
}

static uint8_t one_px(const uint8_t *ring, int rs, int N, int P, int w, int h, float X, float Y) {
    int qx = (int)lrintf(X * FR), qy = (int)lrintf(Y * FR), sx = qx >> 6, sy = qy >> 6;
    if (sx < -2) sx = -2, qx = 0;
    if (sx > w) sx = w, qx = 0;
    const uint8_t *r[4];
    for (int j = 0; j < 4; j++) { int k = sy - 1 + j; k = k < 0 ? 0 : k >= h ? h - 1 : k; r[j] = ring + (size_t)rs * (k % N) + P + sx - 1; }
    return samp(r[0], r[1], r[2], r[3], qx & 63, qy & 63);
}

/* p：畫面的一塊（w×h，直接改），先加上顏色的差（D，dw×dh，可以是 NULL）再變形（dx、dy，gw×gh，單位是這張圖的像素，可以是 NULL）。
   只留變形用得到的那幾列，資料都在處理器的快取裡 */
API int bf_apply(uint8_t *p, int stride, int w, int h, const float *D, int dw, int dh, const float *dx, const float *dy, int gw, int gh) {
    if (!cw_ok) cubic();
    int warp = dx != NULL, my = 0, rc = 0;
    if (warp) { float m = 0; for (int i = 0; i < gw * gh; i++) m = mx(m, fabsf(dy[i])); my = (int)ceilf(m) + 3; if (my > h) my = h; }
    const int N = 2 * my + 2, P = 4, rs = (w + 2 * P + 63) & ~31;
    uint8_t *ring = warp ? malloc((size_t)rs * N) : NULL;
    float *f = malloc(sizeof(float) * (dw + 8 + 2 * (size_t)(w + 16) + 2 * (gw + 8)));
    int32_t *ix = malloc(sizeof(int32_t) * 4 * (size_t)(w + 16));
    Tap *tx = malloc(sizeof(Tap) * (size_t)(w + h)), *tg = malloc(sizeof(Tap) * (size_t)(w + h));
    if ((warp && !ring) || !f || !ix || !tx || !tg) { rc = 2; goto end; }
    Tap *ty = tx + w, *tv = tg + w;
    float *row = f, *tt = f + dw + 8, *gt = tt + w + 16, *ga = gt + w + 16, *gb = ga + gw + 8;
    int32_t *j0 = ix, *j1 = ix + w + 16, *g0 = j1 + w + 16, *g1 = g0 + w + 16;
    if (D) { taps(tx, w, dw); taps(ty, h, dh); for (int x = 0; x < w; x++) j0[x] = tx[x].i0, j1[x] = tx[x].i1, tt[x] = tx[x].t; }
    if (warp) { taps(tg, w, gw); taps(tv, h, gh); for (int x = 0; x < w; x++) g0[x] = tg[x].i0, g1[x] = tg[x].i1, gt[x] = tg[x].t; }
    int have = 0;                                            /* 已經放進 ring 的列數 */
    for (int y = 0; y < h; y++) {
        int need = warp ? (y + my + 1 < h ? y + my + 1 : h) : y + 1;
        for (; have < need; have++) {
            uint8_t *restrict s = p + (size_t)stride * have, *restrict o = warp ? ring + (size_t)rs * (have % N) + P : s;
            if (D) {
                const float *a = D + (size_t)dw * ty[have].i0, *b = D + (size_t)dw * ty[have].i1, t = ty[have].t;
                float m = 0;
                for (int x = 0; x < dw; x++) { row[x] = a[x] + (b[x] - a[x]) * t; m = mx(m, fabsf(row[x])); }
                if (m < .5f) { if (warp) memcpy(o, s, w); }
                else {
                    int x = 0;
                    for (; x + 8 <= w; x += 8) {
                        __m256 u = _mm256_i32gather_ps(row, _mm256_loadu_si256((__m256i *)(j0 + x)), 4), v = _mm256_i32gather_ps(row, _mm256_loadu_si256((__m256i *)(j1 + x)), 4);
                        u = _mm256_fmadd_ps(_mm256_sub_ps(v, u), _mm256_loadu_ps(tt + x), u);
                        u = _mm256_add_ps(u, _mm256_cvtepi32_ps(_mm256_cvtepu8_epi32(_mm_loadl_epi64((__m128i *)(s + x)))));
                        __m256i q = _mm256_cvtps_epi32(u);
                        __m128i z = _mm_packs_epi32(_mm256_castsi256_si128(q), _mm256_extracti128_si256(q, 1));
                        _mm_storel_epi64((__m128i *)(o + x), _mm_packus_epi16(z, z));
                    }
                    for (; x < w; x++) { float v = row[j0[x]] + (row[j1[x]] - row[j0[x]]) * tt[x] + s[x]; o[x] = (uint8_t)lrintf(cl(v, 0, 255)); }
                }
            } else if (warp) memcpy(o, s, w);
            if (warp) { memset(o - P, o[0], P); memset(o + w, o[w - 1], P + 4); }
        }
        if (!warp) continue;
        uint8_t *o = p + (size_t)stride * y;
        const uint8_t *me = ring + (size_t)rs * (y % N) + P;
        const float *a = dx + (size_t)gw * tv[y].i0, *b = dx + (size_t)gw * tv[y].i1, *c = dy + (size_t)gw * tv[y].i0, *d = dy + (size_t)gw * tv[y].i1, t = tv[y].t;
        float m = 0;
        for (int x = 0; x < gw; x++) { ga[x] = a[x] + (b[x] - a[x]) * t; gb[x] = c[x] + (d[x] - c[x]) * t; m = mx(m, mx(fabsf(ga[x]), fabsf(gb[x]))); }
        const float EPS = .5f / FR;
        if (m < EPS) { memcpy(o, me, w); continue; }
        int l = 0, e = gw - 1;                               /* 左右兩邊沒動的格子直接搬 */
        while (l < e && fabsf(ga[l]) < EPS && fabsf(gb[l]) < EPS) l++;
        while (e > l && fabsf(ga[e]) < EPS && fabsf(gb[e]) < EPS) e--;
        int xa = 0, xb = w;
        while (xa < w && tg[xa].i1 < l) xa++;
        while (xb > xa && tg[xb - 1].i0 > e) xb--;
        if (xa) memcpy(o, me, xa);
        if (xb < w) memcpy(o + xb, me + xb, w - xb);
#define RP(k) (ring + (size_t)rs * (((k) < 0 ? 0 : (k) >= h ? h - 1 : (k)) % N) + P)
        const __m256 A = _mm256_set1_ps(-.75f), one = _mm256_set1_ps(1), seq = _mm256_setr_ps(0, 1, 2, 3, 4, 5, 6, 7), eps = _mm256_set1_ps(EPS), sg = _mm256_set1_ps(-0.f);
        int x = xa;
        for (; x + 8 <= xb; x += 8) {
            __m256i i0 = _mm256_loadu_si256((__m256i *)(g0 + x)), i1 = _mm256_loadu_si256((__m256i *)(g1 + x));
            __m256 t_ = _mm256_loadu_ps(gt + x), u = _mm256_i32gather_ps(ga, i0, 4), v = _mm256_i32gather_ps(gb, i0, 4);
            u = _mm256_fmadd_ps(_mm256_sub_ps(_mm256_i32gather_ps(ga, i1, 4), u), t_, u);
            v = _mm256_fmadd_ps(_mm256_sub_ps(_mm256_i32gather_ps(gb, i1, 4), v), t_, v);
            __m256 big = _mm256_or_ps(_mm256_cmp_ps(_mm256_andnot_ps(sg, u), eps, _CMP_GE_OQ), _mm256_cmp_ps(_mm256_andnot_ps(sg, v), eps, _CMP_GE_OQ));
            if (!_mm256_movemask_ps(big)) { memcpy(o + x, me + x, 8); continue; }
            __m256 fu = _mm256_floor_ps(u), fv = _mm256_floor_ps(v);
            int iu = (int)_mm256_cvtss_f32(fu), iv = (int)_mm256_cvtss_f32(fv), sx = x + iu, sy = y + iv;
            __m256 same = _mm256_and_ps(_mm256_cmp_ps(fu, _mm256_set1_ps((float)iu), _CMP_EQ_OQ), _mm256_cmp_ps(fv, _mm256_set1_ps((float)iv), _CMP_EQ_OQ));
            if (_mm256_movemask_ps(same) == 255 && sx >= 1 && sx + 10 <= w) {      /* 這 8 點剛好搬自連續的 8 點：一起算 */
                __m256 X = _mm256_sub_ps(u, fu), Y = _mm256_sub_ps(v, fv), wx[4], wy[4];
#define CUB(c, q) { __m256 z = _mm256_sub_ps(one, q), qz = _mm256_mul_ps(q, z); c[0] = _mm256_mul_ps(_mm256_mul_ps(A, qz), z); c[3] = _mm256_mul_ps(_mm256_mul_ps(A, qz), q); \
    c[1] = _mm256_fmadd_ps(_mm256_mul_ps(q, q), _mm256_fmsub_ps(_mm256_set1_ps(1.25f), q, _mm256_set1_ps(2.25f)), one); c[2] = _mm256_sub_ps(_mm256_sub_ps(_mm256_sub_ps(one, c[0]), c[1]), c[3]); }
                CUB(wx, X) CUB(wy, Y)
                __m256 S = _mm256_setzero_ps();
                for (int j = 0; j < 4; j++) {
                    const uint8_t *r = RP(sy - 1 + j) + sx - 1;
#define LD(q) _mm256_cvtepi32_ps(_mm256_cvtepu8_epi32(_mm_loadl_epi64((const __m128i *)(q))))
                    __m256 z = _mm256_mul_ps(LD(r), wx[0]);
                    z = _mm256_fmadd_ps(LD(r + 1), wx[1], z); z = _mm256_fmadd_ps(LD(r + 2), wx[2], z); z = _mm256_fmadd_ps(LD(r + 3), wx[3], z);
                    S = _mm256_fmadd_ps(z, wy[j], S);
                }
                __m256i q = _mm256_cvtps_epi32(S);
                __m128i z = _mm_packs_epi32(_mm256_castsi256_si128(q), _mm256_extracti128_si256(q, 1));
                _mm_storel_epi64((__m128i *)(o + x), _mm_packus_epi16(z, z));
                continue;
            }
            float U[8], V[8];
            _mm256_storeu_ps(U, u); _mm256_storeu_ps(V, v);
            for (int j = 0; j < 8; j++) o[x + j] = one_px(ring, rs, N, P, w, h, x + j + U[j], y + V[j]);
        }
        for (; x < xb; x++) o[x] = one_px(ring, rs, N, P, w, h, x + ga[g0[x]] + (ga[g1[x]] - ga[g0[x]]) * gt[x], y + gb[g0[x]] + (gb[g1[x]] - gb[g0[x]]) * gt[x]);
    }
end:
    free(ring); free(f); free(ix); free(tx); free(tg);
    return rc;
}

/* ---------------- NumPy、OpenCV 的暫存記憶體：用完留著下次再用 ----------------
   Windows 的 malloc 一還就把整頁還給系統，下次再要又得重新配頁、清零，好幾個程式一起跑時會慢三十倍。
   beauty.pool() 把這幾個函式交給 NumPy（PyDataMem_SetHandler），OpenCV 的結果也是 NumPy 陣列，所以一起變快 */
typedef struct { void *raw; size_t cap; } Head;
#define KEEP 96
#define BIG 32768
static struct { void *p; size_t cap; } held[KEEP];
static int nheld, lk;
static void lock_(void) { while (__atomic_exchange_n(&lk, 1, __ATOMIC_ACQUIRE)) _mm_pause(); }
static void unlock_(void) { __atomic_store_n(&lk, 0, __ATOMIC_RELEASE); }
API void *bp_malloc(void *ctx, size_t n) {
    (void)ctx;
    size_t cap = n < BIG ? (n + 63) & ~(size_t)63 : (n + 65535) & ~(size_t)65535;
    if (!cap) cap = 64;
    if (n >= BIG) {
        lock_();
        int best = -1;
        for (int i = 0; i < nheld; i++) if (held[i].cap >= n && held[i].cap <= cap * 2 && (best < 0 || held[i].cap < held[best].cap)) best = i;
        if (best >= 0) { void *p = held[best].p; held[best] = held[--nheld]; unlock_(); return p; }
        unlock_();
    }
    char *raw = malloc(cap + 128);
    if (!raw) return NULL;
    char *p = (char *)(((uintptr_t)raw + 64 + 63) & ~(uintptr_t)63);
    ((Head *)(p - 64))->raw = raw; ((Head *)(p - 64))->cap = cap;
    return p;
}
API void bp_free(void *ctx, void *p, size_t n) {
    (void)ctx; (void)n;
    if (!p) return;
    Head *h = (Head *)((char *)p - 64);
    void *raw = h->raw;
    if (h->cap >= BIG && h->cap <= (64u << 20)) {
        lock_();
        if (nheld < KEEP) { held[nheld].p = p; held[nheld++].cap = h->cap; unlock_(); return; }
        raw = ((Head *)((char *)held[0].p - 64))->raw;       /* 滿了：把最舊的還給系統 */
        for (int i = 1; i < KEEP; i++) held[i - 1] = held[i];
        held[KEEP - 1].p = p; held[KEEP - 1].cap = h->cap;
        unlock_();
    }
    free(raw);
}
API void *bp_calloc(void *ctx, size_t a, size_t b) { void *p = bp_malloc(ctx, a * b); if (p) memset(p, 0, a * b); return p; }
API void *bp_realloc(void *ctx, void *p, size_t n) {
    if (!p) return bp_malloc(ctx, n);
    size_t c = ((Head *)((char *)p - 64))->cap;
    if (c >= n) return p;
    void *q = bp_malloc(ctx, n);
    if (q) { memcpy(q, p, c); bp_free(ctx, p, c); }
    return q;
}
