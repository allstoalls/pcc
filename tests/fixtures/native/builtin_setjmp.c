extern int printf(const char*,...);
static void *buffer[5]; static long guard = 77;
static int inner(int depth) { if (depth == 0) __builtin_longjmp(buffer, 1); return inner(depth - 1) + 1; }
int main(void) {
    volatile int rounds = 0; int held = 5; long area[4] = {1, 2, 3, 4}; void *local[5]; long after = 99;
    if (__builtin_setjmp(buffer)) rounds = rounds + 1;
    held = held + 1;
    if (rounds < 3) inner(rounds);
    if (!__builtin_setjmp(local)) __builtin_longjmp(local, 1);
    printf("%d %d %ld %ld %ld\n", rounds, held, guard, after, area[0] + area[3]);
    return 0;
}
