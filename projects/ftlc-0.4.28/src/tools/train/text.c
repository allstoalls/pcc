// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <locale.h>
#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
static jmp_buf env;
static void on_signal(int s) { (void)s; }
int main(int argc, char** argv) {
    setlocale(LC_ALL, "C");
    signal(SIGUSR1, on_signal);
    wchar_t w[32];
    mbstowcs(w, "wide", 32);
    char back[32];
    wcstombs(back, w, sizeof back);
    int r = (int)wcslen(w) + (int)strlen(back) + wcscmp(w, L"wide");
    char buf[64];
    snprintf(buf, sizeof buf, "%ls", w);
    if (setjmp(env) == 0) longjmp(env, 1);
    printf("%d %s %d\n", r, buf, argc + (int)strlen(argv[0]) > 0);
    return 0;
}
