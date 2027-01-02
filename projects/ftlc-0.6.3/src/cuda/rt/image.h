// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#ifdef FTLC_CUDA_START_CALLBACKS
#include <pthread.h>
extern "C" void* __ftl_cuda_callbacks(void*);
#endif

struct __ftl_cuda_symbol {
    const void* host;
    const char* name;
    unsigned kind;
    unsigned long size;
};

enum : unsigned { __ftl_cuda_kernel, __ftl_cuda_variable, __ftl_cuda_constant, __ftl_cuda_managed_variable };

namespace cudaimage {

struct Header {
    unsigned long base, memory, bytes, entry;
    unsigned long text;
    unsigned relocations, relocation_bytes;
    unsigned long image;
    unsigned long loader, gate;
};

struct Side {
    unsigned long image_fs, host_fs;
    unsigned long entries;
    unsigned long fast;
    unsigned long depth;
    unsigned long saved[7];
    unsigned long back[256];
    Side* next;
    Side* other;
    bool listed;
    int thread;
};

struct Handoff {
    unsigned long gate;
    unsigned long run;
    unsigned long host_fs, image_fs, host_sp;
    unsigned long call;
    const Header* file;
    const __ftl_cuda_symbol* symbols;
    const char* ptx;
    __ftl_cuda_work_t* work;
    int* forks;
    char*** environment;
    int lock;
    bool started, fast;
    Side* spare;
    unsigned long entries;
    long tls[5];
};
static_assert(__builtin_offsetof(Handoff, file) == 48 && __builtin_offsetof(Header, image) == 48
              && __builtin_offsetof(Header, loader) == 56);

enum Ask : long { Flush, Call, StreamCall, Stop, Keep, KeepFirst, StartCallbacks, SizeCall };

#ifdef FTLC_CUDA_START_CALLBACKS
inline bool start_callbacks() {
    pthread_t thread;
    if (pthread_create(&thread, nullptr, __ftl_cuda_callbacks, nullptr)) return false;
    pthread_detach(thread);
    return true;
}
#endif

}
