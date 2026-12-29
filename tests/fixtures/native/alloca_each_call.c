extern int printf(const char *, ...);
extern void *alloca(unsigned long);
static int misaligned;
static char *checked(void *p) { if ((unsigned long)p & 15) misaligned = misaligned + 1; return p; }
__attribute__((noinline)) static int sum(int n, int size) {
    char *first = checked(alloca(3)), *p[8];
    int i, total = 0;
    first[2] = 7;
    for (i = 0; i < n; i++) { p[i] = checked(alloca(16)); p[i][0] = i + 1; p[i][15] = 2 * i; }
    for (i = n; i < 2 * n; i++) { p[i] = checked(__builtin_alloca(size)); p[i][0] = i + 1; p[i][size - 1] = 2 * i; }
    for (i = 0; i < 2 * n; i++) total = total * 10 + p[i][0];
    return total + first[2];
}
int main(void) {
    int i, again = 0;
    for (i = 0; i < 1000; i++) again = again + (sum(4, 24) == sum(4, 33));
    printf("%d %d %d\n", sum(4, 24), again, misaligned);
    return 0;
}
