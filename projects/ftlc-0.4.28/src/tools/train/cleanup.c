// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static char* names[16];
static void cleanup(void) {
    for (int i = 0; i < 16; i++) free(names[i]);
}
static void warnf(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
}
int main(int argc, char** argv) {
    assert(argc > 0);
    atexit(cleanup);
    for (int i = 0; i < 16; i++) {
        char buf[32];
        snprintf(buf, sizeof buf, "name%d", i);
        names[i] = strdup(buf);
    }
    int found = 0;
    for (int i = 0; i < 16; i++) found += strcmp(names[i], argv[0]) == 0;
    warnf("%d %s\n", found, names[3]);
    if (argc > 3) exit(3);
    return found;
}
