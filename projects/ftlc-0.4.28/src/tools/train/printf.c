// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <inttypes.h>
#include <stdio.h>
#include <string.h>
int main(int argc, char** argv) {
    char buf[256];
    long long big = 1234567890123LL * argc;
    unsigned u = 0xdeadbeefu;
    double d = 3.14159 * argc;
    printf("%d %i %u %x %X %o %c %s %p %%\n", argc, -argc, u, u, u, u, 'x', argv[0], (void*)buf);
    printf("%ld %lld %llu %zu %td %jd %" PRId64 " %" PRIu32 "\n", (long)big, big, (unsigned long long)big, sizeof buf,
           (ptrdiff_t)argc, (intmax_t)big, (int64_t)big, (uint32_t)u);
    printf("%f %e %g %a %.3f %10.4e %-8g| %+d % d %05d %*d %.*s\n", d, d, d, d, d, d, d, argc, argc, argc, 6, argc, 3,
           "abcdef");
    printf("%Lf %Lg\n", (long double)d, (long double)d / 7);
    snprintf(buf, sizeof buf, "%s-%d-%.2f", "x", argc, d);
    sprintf(buf + strlen(buf), "%c", 'y');
    fprintf(stderr, "%s\n", buf);
    fputs(buf, stdout);
    putchar('\n');
    fflush(stdout);
    return 0;
}
