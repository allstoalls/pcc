// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <immintrin.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static unsigned long long checksum(const unsigned char* data, size_t n) {
    __m256i acc = _mm256_setzero_si256();
    size_t i = 0;
    for (; i + 32 <= n; i += 32) acc = _mm256_add_epi64(acc, _mm256_sad_epu8(_mm256_loadu_si256((const __m256i*)(data + i)), _mm256_setzero_si256()));
    unsigned long long lanes[4];
    _mm256_storeu_si256((__m256i*)lanes, acc);
    unsigned long long s = lanes[0] + lanes[1] + lanes[2] + lanes[3];
    for (; i < n; i++) s += data[i];
    return s;
}
static double dot(const double* a, const double* b, int n) {
    __m128d acc = _mm_setzero_pd();
    for (int i = 0; i + 2 <= n; i += 2) acc = _mm_add_pd(acc, _mm_mul_pd(_mm_loadu_pd(a + i), _mm_loadu_pd(b + i)));
    double out[2];
    _mm_storeu_pd(out, acc);
    return out[0] + out[1];
}
int main(int argc, char** argv) {
    size_t n = 4096;
    unsigned char* buf = malloc(n);
    if (!buf) return 1;
    memset(buf, argc, n);
    memcpy(buf, argv[0], strlen(argv[0]));
    double a[8], b[8];
    for (int i = 0; i < 8; i++) a[i] = i * 0.5, b[i] = argc + i;
    printf("%llx %g %d\n", checksum(buf, n), dot(a, b, 8), _mm_popcnt_u32((unsigned)argc));
    free(buf);
    return 0;
}
