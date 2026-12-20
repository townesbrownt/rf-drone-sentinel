// Fixed 256-bin, 8-tap bank. Build with scripts/build_channel.py.
// Each vector holds two adjacent bins. All integer products fit exactly in
// doubles. Keep ties-to-even and saturation at every original rounding point.
#include <wasm_simd128.h>
typedef double pair __attribute__((vector_size(16)));
enum { N = 256, V = N / 2, T = 8 };
static double io[14][N] __attribute__((aligned(16)));
static pair hi[T][V], hq[T][V], re[V], im[V];
static unsigned slot, warm;

__attribute__((export_name("buffer")))
double *buffer(void) { return io[0]; }

static inline pair rounded(pair x) {
    v128_t y = wasm_f64x2_nearest((v128_t)x);
    return (pair)wasm_f64x2_pmax(wasm_f64x2_splat(-131072),
           wasm_f64x2_pmin(wasm_f64x2_splat(131071), y));
}

__attribute__((export_name("push")))
int push(void) {
    for (int k = 0; k < V; ++k) {
        hi[slot][k] = (pair)wasm_v128_load(&io[0][2*k]);
        hq[slot][k] = (pair)wasm_v128_load(&io[1][2*k]);
    }
    slot = (slot + 1) % T;
    if (warm < T - 1) { ++warm; return 0; }
    for (int k = 0; k < V; ++k) {
        pair r = {0, 0}, q = {0, 0};
        #pragma clang loop unroll(full)
        for (int t = 0; t < T; ++t) {
            pair c = (pair)wasm_v128_load(&io[2+t][2*k]);
            r += hi[(slot+t)%T][k] * c;
            q += hq[(slot+t)%T][k] * c;
        }
        re[k] = rounded(r * (1.0 / 4096));
        im[k] = rounded(q * (1.0 / 4096));
    }
    // Twiddles are laid out by stage and pre-scaled by an exact power of two.
    for (int span = V/2; span; span /= 2) {
        for (int base = 0; base < V; base += 2*span) {
            for (int j = 0; j < span; ++j) {
                int a = base+j, b = a+span, w = 2*(span+j);
                pair wr = (pair)wasm_v128_load(&io[10][w]);
                pair wi = (pair)wasm_v128_load(&io[11][w]);
                pair dr = re[a]-re[b], di = im[a]-im[b];
                re[a] = rounded((re[a]+re[b])*0.5);
                im[a] = rounded((im[a]+im[b])*0.5);
                re[b] = rounded(dr*wr-di*wi);
                im[b] = rounded(dr*wi+di*wr);
            }
        }
    }
    // Last butterflies pair adjacent bins. Store directly in natural order.
    for (int k = 0; k < V; ++k) {
        int j = __builtin_bitreverse8((unsigned char)(2*k));
        pair a = {re[k][0], im[k][0]}, b = {re[k][1], im[k][1]};
        pair sum = rounded((a+b)*0.5), diff = rounded((a-b)*0.5);
        io[12][j] = sum[0]; io[13][j] = sum[1];
        io[12][j+V] = diff[0]; io[13][j+V] = diff[1];
    }
    return 1;
}
