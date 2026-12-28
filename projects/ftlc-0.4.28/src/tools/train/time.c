// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdio.h>
#include <time.h>
int main(void) {
    time_t now = time(0);
    struct tm tm_utc, tm_local;
    gmtime_r(&now, &tm_utc);
    localtime_r(&now, &tm_local);
    char buf[64];
    strftime(buf, sizeof buf, "%Y-%m-%d %H:%M:%S", &tm_utc);
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    clock_t c = clock();
    time_t back = mktime(&tm_local);
    double diff = difftime(back, now);
    printf("%d %d %g %ld\n", buf[0] != 0, ts.tv_nsec >= 0, diff, (long)c >= 0 ? 1L : 0L);
    return 0;
}
