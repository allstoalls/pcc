// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdio.h>
int main(int argc, char** argv) {
    if (argc < 3) fprintf(stderr, "usage: %s FILE...\n", argv[0]);
    return argc > 3;
}
