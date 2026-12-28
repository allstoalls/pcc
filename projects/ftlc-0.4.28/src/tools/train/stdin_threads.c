// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static long lines, total;
static void* reader(void* arg) {
    (void)arg;
    char buf[256];
    for (;;) {
        pthread_mutex_lock(&lock);
        char* got = fgets(buf, sizeof buf, stdin);
        if (got) lines++, total += strtol(buf, NULL, 10);
        pthread_mutex_unlock(&lock);
        if (!got) return NULL;
    }
}
int main(void) {
    pthread_t t[3];
    for (int i = 0; i < 3; i++) pthread_create(&t[i], NULL, reader, NULL);
    for (int i = 0; i < 3; i++) pthread_join(t[i], NULL);
    char out[64];
    int n = snprintf(out, sizeof out, "%ld lines, sum %ld\n", lines, total);
    if (write(1, out, (size_t)n) != n) return 1;
    char block[16];
    size_t got = fread(block, 1, sizeof block, stdin);
    return (int)got;
}
