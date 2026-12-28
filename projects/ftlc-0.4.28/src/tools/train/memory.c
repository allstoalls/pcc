// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdlib.h>
#include <string.h>
int main(int argc, char** argv) {
    char* a = malloc(100 + argc);
    char* b = calloc(50, 2);
    if (!a || !b) return 1;
    memset(a, 'a', 99);
    a[99] = 0;
    memcpy(b, a, 50);
    memmove(b + 1, b, 40);
    int r = memcmp(a, b, 10) + (memchr(a, 'a', 100) != 0);
    a = realloc(a, 1000);
    strcpy(a, argv[0]);
    strcat(a, "-x");
    strncpy(b, a, 20);
    strncat(b, "yz", 2);
    r += (int)strlen(a) + strcmp(a, b) + strncmp(a, b, 3) + (strchr(a, 'x') != 0) + (strrchr(a, '/') != 0);
    r += (strstr(a, "-x") != 0) + (int)strspn(a, "./") + (int)strcspn(a, "x");
    char* d = strdup(a);
    char* tok = strtok(d, "/");
    while (tok) tok = strtok(0, "/");
    free(d);
    free(a);
    free(b);
    void* p[64];
    for (int i = 0; i < 64; i++) p[i] = malloc((size_t)i * 24 + 8);
    for (int i = 0; i < 64; i += 2) free(p[i]);
    for (int i = 1; i < 64; i += 2) free(p[i]);
    return r & 1;
}
