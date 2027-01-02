// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char** argv) {
    const char* name = argc > 1 ? argv[1] : "train.tmp";
    FILE* f = fopen(name, "w+");
    if (!f) return 1;
    for (int i = 0; i < 100; i++) fprintf(f, "line %d %s\n", i, "text");
    fwrite("raw", 1, 3, f);
    fseek(f, 0, SEEK_SET);
    char line[128];
    int n = 0, a, total = 0;
    while (fgets(line, sizeof line, f)) {
        if (sscanf(line, "line %d", &a) == 1) total += a;
        n++;
    }
    rewind(f);
    char buf[64];
    size_t got = fread(buf, 1, sizeof buf, f);
    long pos = ftell(f);
    int c = fgetc(f);
    ungetc(c, f);
    int ok = feof(f) + ferror(f);
    fclose(f);
    remove(name);
    FILE* in = fopen("/dev/null", "r");
    if (in) {
        int x;
        if (fscanf(in, "%d", &x) == EOF) ok++;
        fclose(in);
    }
    char tmp[32];
    if (scanf("%31s", tmp) == 1) ok += (int)strlen(tmp);
    printf("%d %d %zu %ld %d\n", n, total, got, pos, ok);
    return 0;
}
