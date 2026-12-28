// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <inttypes.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
int main(void) {
    char buf[200];
    printf("%d %d %u %ld %ld %lu %lld %llu\n", INT_MIN, INT_MAX, UINT_MAX, LONG_MIN, LONG_MAX, ULONG_MAX, LLONG_MIN, ULLONG_MAX);
    printf("%hhd %hd %hu %" PRIi8 " %" PRIu16 " %" PRIx32 " %" PRIX64 " %zd %tx\n", (signed char)-5, (short)-300,
           (unsigned short)65000, (int8_t)-8, (uint16_t)9, (uint32_t)0xabcdu, (uint64_t)0xdeadbeefULL, (ssize_t)-1,
           (ptrdiff_t)255);
    int n = snprintf(buf, sizeof buf, "%08x|%-6d|%+i|%#o|%#x", 0x1f, 42, 7, 8, 255);
    sprintf(buf + n, "%c%c", '!', '\n');
    fputs(buf, stdout);
    return 0;
}
