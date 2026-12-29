#include <setjmp.h>
#include <stdio.h>
static jmp_buf env;
extern int printf(const char *, ...);
__attribute__((noinline)) static int id(int x) { return x; }
__attribute__((noinline)) static void leave(int n) { if (n == 0) longjmp(env, 3); leave(n - 1); }
__attribute__((noinline)) static int run(int a) {
    int k0 = id(a), k1 = id(a + 1), k2 = id(a + 2), k3 = id(a + 3), k4 = id(a + 4), k5 = id(a + 5);
    int k6 = id(a + 6), k7 = id(a + 7), k8 = id(a + 8), k9 = id(a + 9), k10 = id(a + 10), k11 = id(a + 11);
    int k12 = id(a + 12), k13 = id(a + 13), k14 = id(a + 14);
    int r = setjmp(env);
    if (r == 0) {
        int m0 = id(100), m1 = id(101), m2 = id(102), m3 = id(103), m4 = id(104), m5 = id(105), m6 = id(106);
        int m7 = id(107), m8 = id(108), m9 = id(109), m10 = id(110), m11 = id(111), m12 = id(112), m13 = id(113);
        int m14 = id(114), m15 = id(115), m16 = id(116);
        int s = id(1) ;
        s += m0 * m1 + m2 * m3 + m4 * m5 + m6 * m7 + m8 * m9 + m10 * m11 + m12 * m13 + m14 * m15 + m16;
        id(s);
        leave(4 + (m0 + m1 + m2 + m3 + m4 + m5 + m6 + m7 + m8 + m9 + m10 + m11 + m12 + m13 + m14 + m15 + m16) % 2);
        return -1;
    }
    return r * 1000 + k0 + k1 * 2 + k2 * 3 + k3 * 5 + k4 * 7 + k5 * 11 + k6 * 13 + k7 * 17 + k8 * 19 + k9 * 23
         + k10 * 29 + k11 * 31 + k12 * 37 + k13 * 41 + k14 * 43;
}
int main(void) { printf("%d\n", run(1)); printf("%d\n", run(7)); return 0; }
