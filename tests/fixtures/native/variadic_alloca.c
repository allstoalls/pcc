#include <stdarg.h>
extern int printf(const char *, ...);
extern void *alloca(unsigned long);
__attribute__((noinline)) static double sum(int n, const char *kinds, ...) {
    va_list list, again;
    double total = 0;
    char *last = 0;
    int i, round;
    va_start(list, kinds);
    va_copy(again, list);
    for (round = 0; round < 2; round++) {
        for (i = 0; i < n; i++) {
            char *p = alloca(24 + 8 * i);
            double value = kinds[i] == 'd' ? va_arg(list, double) : va_arg(list, long);
            __builtin_memset(p, i + 1, 24 + 8 * i);
            if (last && last[23] != (i ? i : n)) return -1;
            last = p;
            total = total * 3 + value;
        }
        if (round == 0) { va_end(list); va_copy(list, again); }
    }
    va_end(list);
    va_end(again);
    return total;
}
int main(void) {
    int i, same = 0;
    double first = sum(14, "ldldldldldldll", 1L, 2.5, 3L, 4.5, 5L, 6.5, 7L, 8.5, 9L, 10.5, 11L, 12.5, 13L, 14L);
    for (i = 0; i < 1000; i++)
        same += sum(14, "ldldldldldldll", 1L, 2.5, 3L, 4.5, 5L, 6.5, 7L, 8.5, 9L, 10.5, 11L, 12.5, 13L, 14L) == first;
    printf("%.1f %d\n", first, same);
    return 0;
}
