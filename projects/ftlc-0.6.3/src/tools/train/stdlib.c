// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int cmp(const void* a, const void* b) { return *(const int*)a - *(const int*)b; }
static void done(void) { puts("done"); }
int main(int argc, char** argv) {
    atexit(done);
    int v[16];
    for (int i = 0; i < 16; i++) v[i] = (i * 7919 + argc) % 101;
    qsort(v, 16, sizeof v[0], cmp);
    int key = v[5];
    int* hit = bsearch(&key, v, 16, sizeof v[0], cmp);
    long l = strtol("-123", 0, 10) + strtol("ff", 0, 16) + atoi("42") + atol("7");
    unsigned long ul = strtoul("4000000000", 0, 10);
    long long ll = strtoll("-9000000000", 0, 10) + atoll("5");
    double d = strtod("2.5e3", 0) + atof("1.25");
    float f = strtof("0.5", 0);
    char* end;
    errno = 0;
    strtol("99999999999999999999", &end, 10);
    const char* home = getenv("HOME");
    srand(1);
    int r = rand();
    int up = 0;
    for (const char* s = argv[0]; *s; s++) up += isalpha((unsigned char)*s) + isdigit((unsigned char)*s) + toupper(*s) + tolower(*s) + isspace(*s);
    printf("%d %ld %lu %lld %g %g %d %s %d %d %d %s\n", hit != 0, l, ul, ll, d, f, errno, home ? "home" : "-", r, abs(-3), up, strerror(ENOENT));
    div_t q = div(17, 5);
    if (argc > 5) exit(q.rem);
    return 0;
}
