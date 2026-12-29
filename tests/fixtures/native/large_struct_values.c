extern int printf(const char *, ...);
#define TYPE(N) typedef struct { unsigned char c[N]; } t##N; static t##N g##N, h##N; \
    __attribute__((noinline)) static unsigned hash##N(t##N v, int salt) { unsigned h = salt; int i; \
        for (i = 0; i < N; i++) h = h * 31 + v.c[i]; v.c[0] = 0; return h; } \
    __attribute__((noinline)) static t##N change##N(int a, t##N v, int b) { v.c[N - 1] = (unsigned char)(a + b); return v; } \
    __attribute__((noinline)) static unsigned test##N(int flag) { \
        struct { unsigned char before; t##N v; unsigned char after; } s = { 0 }; t##N local; unsigned h; int i; \
        for (i = 0; i < N; i++) g##N.c[i] = (unsigned char)(i * 7 + i / 251); \
        s.before = 1; s.after = 2; s.v = change##N(3, g##N, 4); local = flag ? s.v : h##N; h##N = local; \
        h = hash##N(local, 1) + hash##N(h##N, 2) + hash##N(g##N, 3); \
        __builtin_memset(&s.v, 0, N); h = h * 31 + hash##N(s.v, 4); \
        __builtin_memset(&s.v, 0x5a, N); h = h * 31 + hash##N(s.v, 5); \
        return h + (s.before == 1 && s.after == 2); }
TYPE(255) TYPE(256) TYPE(257) TYPE(263) TYPE(264) TYPE(4096) TYPE(5003) TYPE(70001)
int main(void) {
    printf("%u %u %u %u ", test255(1), test256(1), test257(1), test263(0));
    printf("%u %u %u %u\n", test264(1), test4096(1), test5003(1), test70001(1));
    return 0;
}
