// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
int main(int argc, char** argv) {
    time_t t = 1700000000 + argc;
    struct tm* g = gmtime(&t);
    char buf[128];
    strftime(buf, sizeof buf, "%A %d %B %Y %H:%M:%S %j %U", g);
    struct tm* l = localtime(&t);
    char lbuf[64];
    strftime(lbuf, sizeof lbuf, "%c %Z", l);
    char line[] = "alpha,beta;gamma delta";
    char* rest = line;
    int n = 0;
    for (char* tok = strsep(&rest, ",;"); tok; tok = strsep(&rest, ",;")) n += (int)strlen(tok);
    const char* s = "key=value; other=thing";
    printf("%s|%s|%d %zu %s %s %d\n", buf, lbuf, n, strspn(s, "abcdefghijklmnopqrstuvwxyz"), strpbrk(s, "=;"),
           strrchr(s, '='), toupper((unsigned char)argv[0][0]));
    return 0;
}
