// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
typedef int (*compare_fn)(const void*, const void*);
struct row { long id; double score; char name[24]; };
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct row* rows;
static size_t nrows, cap;
static int by_score(const void* a, const void* b) {
    double x = ((const struct row*)a)->score, y = ((const struct row*)b)->score;
    return (x > y) - (x < y);
}
static int by_name(const void* a, const void* b) { return strcmp(((const struct row*)a)->name, ((const struct row*)b)->name); }
static void add(long id, double score) {
    pthread_mutex_lock(&lock);
    if (nrows == cap) {
        cap = cap ? cap * 2 : 16;
        struct row* grown = realloc(rows, cap * sizeof *rows);
        if (!grown) abort();
        rows = grown;
    }
    rows[nrows].id = id;
    rows[nrows].score = score;
    snprintf(rows[nrows].name, sizeof rows[nrows].name, "row%ld", id);
    nrows++;
    pthread_mutex_unlock(&lock);
}
static void* fill(void* arg) {
    long base = *(long*)arg;
    for (long i = 0; i < 50; i++) add(base + i, sin((double)(base + i)) * 100);
    return NULL;
}
static void report(FILE* out, const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vfprintf(out, fmt, ap);
    va_end(ap);
}
static void done(void) { free(rows); }
int main(int argc, char** argv) {
    atexit(done);
    signal(SIGPIPE, SIG_IGN);
    pthread_t t[2];
    long bases[2] = {0, 1000};
    for (int i = 0; i < 2; i++) pthread_create(&t[i], NULL, fill, &bases[i]);
    for (int i = 0; i < 2; i++) pthread_join(t[i], NULL);
    compare_fn order = argc > 1 ? by_name : by_score;
    qsort(rows, nrows, sizeof *rows, order);
    time_t now = time(NULL);
    struct tm local, utc;
    localtime_r(&now, &local);
    gmtime_r(&now, &utc);
    char when[64];
    strftime(when, sizeof when, "%Y-%m-%d %H:%M:%S %Z", &local);
    struct stat st;
    int have = stat(argv[0], &st) == 0;
    errno = 0;
    long parsed = strtol(argc > 2 ? argv[2] : "42", NULL, 10);
    FILE* out = fopen("/dev/null", "w");
    if (!out) return 1;
    for (size_t i = 0; i < nrows; i++) report(out, "%5ld %10.3f %-12s\n", rows[i].id, rows[i].score, rows[i].name);
    fclose(out);
    report(stdout, "%zu rows, first %s, %s, %d %ld %d %d %s\n", nrows, rows[0].name, when, have, parsed, errno,
           (int)getpid() > 0, strerror(EINVAL));
    fprintf(stderr, "%d\n", (int)(utc.tm_year > 100));
    return 0;
}
