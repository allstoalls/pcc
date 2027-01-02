// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#ifdef __FTL_LOOKS_UP__
#include <string.h>

#include <cuda.h>
#include <cuda_runtime_api.h>

template <auto F> struct OnThreadStream;
template <class... A, CUresult (*F)(A...)> struct OnThreadStream<F> {
    static CUresult call(A... a) {
        __ftl_cuda_default_stream(1);
        const CUresult error = F(a...);
        __ftl_cuda_default_stream(0);
        return error;
    }
    static constexpr bool takes_stream = ((__is_same(A, CUstream) || __is_same(A, const CUlaunchConfig*)) || ...);
    static constexpr CUresult (*address)(A...) = takes_stream ? call : F;
};
extern "C" {
struct Entry {
    const char* name;
    unsigned length;
    int version;
    void* f;
    void* on_thread_stream;
    bool linker_only() const { return length >= 3 && name[length - 3] == '_' && name[length - 2] == 'v'; }
};
static const Entry* driver_entry(const char* name, size_t length, int version) {
    static const Entry all[] = {
#define __FTL_DRIVER_FUNCTION(NAME, VERSION) \
    {#NAME, sizeof #NAME - 1, VERSION, (void*)&NAME, (void*)OnThreadStream<&NAME>::address},
#define __FTL_DRIVER_FUNCTION_BEFORE(NAME, VERSION, FUNCTION) \
    {#NAME, sizeof #NAME - 1, VERSION, (void*)&FUNCTION, (void*)OnThreadStream<&FUNCTION>::address},
#include <crt/driver_functions.h>
#undef __FTL_DRIVER_FUNCTION
#undef __FTL_DRIVER_FUNCTION_BEFORE
    };
    static constexpr unsigned buckets = 1024;
    static const auto bucket = [](const char* s, size_t n) {
        unsigned h = 0;
        for (size_t k = 0; k < n; ++k) h = h * 31 + (unsigned char)s[k];
        return h % buckets;
    };
    static const struct Index {
        const Entry *first[buckets] = {}, *next[sizeof all / sizeof *all] = {};
        Index() {
            for (const Entry* e = all + sizeof all / sizeof *all; e-- != all;) {
                const Entry*& f = first[bucket(e->name, e->length)];
                next[e - all] = f, f = e;
            }
        }
    } index;
    const Entry* found = nullptr;
    for (const Entry* entry = index.first[bucket(name, length)]; entry; entry = index.next[entry - all])
        if (entry->length == length && !memcmp(entry->name, name, length) && (!found || entry->version <= version))
            found = entry;
    return found;
}
CUresult cuGetProcAddress(const char* symbol, void** pfn, int version, unsigned long long flags,
                          CUdriverProcAddressQueryResult* found) {
    if (!symbol || !pfn) return CUDA_ERROR_INVALID_VALUE;
    const Entry* e = driver_entry(symbol, strlen(symbol), version);
    if (e && e->linker_only()) e = nullptr;
    const bool ok = e && version >= e->version;
    *pfn = !ok ? nullptr : flags & CU_GET_PROC_ADDRESS_PER_THREAD_DEFAULT_STREAM ? e->on_thread_stream : e->f;
    if (found)
        *found = ok ? CU_GET_PROC_ADDRESS_SUCCESS : e ? CU_GET_PROC_ADDRESS_VERSION_NOT_SUFFICIENT
            : CU_GET_PROC_ADDRESS_SYMBOL_NOT_FOUND;
    return CUDA_SUCCESS;
}
cudaError_t cudaGetDriverEntryPointByVersion(const char* symbol, void** f, unsigned int version,
                                             unsigned long long flags, enum cudaDriverEntryPointQueryResult* status) {
    CUdriverProcAddressQueryResult r = CU_GET_PROC_ADDRESS_SUCCESS;
    const CUresult e = cuGetProcAddress(symbol, f, int(version), flags, status ? &r : nullptr);
    if (status) *status = cudaDriverEntryPointQueryResult(int(r));
    return e == CUDA_SUCCESS ? cudaSuccess : cudaErrorInvalidValue;
}
cudaError_t cudaGetDriverEntryPoint(const char* symbol, void** f, unsigned long long flags,
                                    enum cudaDriverEntryPointQueryResult* status) {
    return cudaGetDriverEntryPointByVersion(symbol, f, CUDA_VERSION, flags, status);
}
}

extern "C" void* (*__ftl_dl_own)(const char* file, const char* name);
static const bool dl_cuda = (__ftl_dl_own = [](const char* file, const char* name) -> void* {
    static char handle;
    if (!name) return file && (!strcmp(file, "libcuda.so.1") || !strcmp(file, "libcuda.so")) ? &handle : nullptr;
    size_t length = strlen(name);
    if (length > 5 && !strcmp(name + length - 5, "_ptsz")) length -= 5;
    const Entry* e = driver_entry(name, length, 0);
    if (!e && length > 3 && name[length - 3] == '_' && name[length - 2] == 'v')
        e = driver_entry(name, length - 3, CUDA_VERSION);
    return e ? e->f : nullptr;
}, true);
#endif
#undef __FTL_LOOKS_UP__
