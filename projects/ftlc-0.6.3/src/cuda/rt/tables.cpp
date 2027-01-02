// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_cuda_symbol {
    const void* host;
    const char* name;
    unsigned kind;
    unsigned long size;
};
extern "C" const char __ftl_cuda_ptx[4] = {1, 2, 3, 0};
extern "C" const __ftl_cuda_symbol __ftl_cuda_symbols[2] = {{(const void*)1, "", 0, 0}, {}};
extern "C" const unsigned char __ftl_cuda_image[4] = {1, 2, 3, 0};
extern "C" const char __ftl_cuda_libraries[4] = {1, 2, 3, 0};
