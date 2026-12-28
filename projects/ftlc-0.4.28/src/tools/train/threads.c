// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <pthread.h>
#include <stdio.h>
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static int counter;
static void* work(void* arg) {
    for (int i = 0; i < 1000; i++) {
        pthread_mutex_lock(&lock);
        counter += *(int*)arg;
        pthread_mutex_unlock(&lock);
    }
    return 0;
}
int main(void) {
    pthread_t t[4];
    int one = 1;
    for (int i = 0; i < 4; i++) pthread_create(&t[i], 0, work, &one);
    for (int i = 0; i < 4; i++) pthread_join(t[i], 0);
    printf("%d\n", counter);
    return 0;
}
