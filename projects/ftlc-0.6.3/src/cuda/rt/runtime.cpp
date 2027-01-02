// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <condition_variable>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <algorithm>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include <cuda.h>
#include <cuda_runtime_api.h>
#include "host_dl.cpp"
#include "ptx_parts.h"

static_assert(sizeof(CUgraphNodeParams) == sizeof(cudaGraphNodeParams));
static_assert(sizeof(CUDA_MEM_ALLOC_NODE_PARAMS_v2) == sizeof(cudaMemAllocNodeParams));

#ifndef FTLC_CUDA_IMAGE
#define FTLC_CUDA_START_CALLBACKS
#endif
#include "image.h"

#ifdef FTLC_CUDA_IMAGE
cudaimage::Handoff* __ftl_image;
#define __ftl_cuda_symbols (__ftl_image->symbols)
#define __ftl_cuda_ptx (__ftl_image->ptx)
#define __ftl_cuda_work (*__ftl_image->work)
#define __ftl_cuda_forks (*__ftl_image->forks)
extern "C" __attribute__((naked, noinline)) void __ftl_call_out(unsigned long gate, long kind, void* fn, long a, long b,
                                                                long c) {
    __asm__(
        "mov %rdi, %r11\n mov %rsi, %rdi\n mov %rdx, %rsi\n mov %rcx, %rdx\n mov %r8, %rcx\n mov %r9, %r8\n"
        " jmp *%r11");
}
static void call_program(cudaHostFn_t f, void* data) {
    __ftl_call_out(__ftl_image->call, cudaimage::Call, (void*)f, (long)data, 0, 0);
}
static void call_program(cudaStreamCallback_t f, cudaStream_t s, cudaError_t e, void* data) {
    __ftl_call_out(__ftl_image->call, cudaimage::StreamCall, (void*)f, (long)s, long(e), (long)data);
}
static size_t call_program(size_t (*f)(int), int n) {
    size_t r = 0;
    __ftl_call_out(__ftl_image->call, cudaimage::SizeCall, (void*)f, n, (long)&r, 0);
    return r;
}
static void flush_program() { __ftl_call_out(__ftl_image->call, cudaimage::Flush, nullptr, 0, 0, 0); }
#else
extern "C" const __ftl_cuda_symbol __ftl_cuda_symbols[];
extern "C" const char __ftl_cuda_ptx[];
extern "C" __ftl_cuda_work_t __ftl_cuda_work = {};
extern "C" int __ftl_cuda_forks = 0;
template <class F, class... A> auto call_program(F* f, A... a) { return f(a...); }
static void flush_program() { fflush(stdout); }
#endif

struct cudaArray {
    cudaChannelFormatDesc desc{};
    cudaExtent extent{};
    unsigned flags = 0, elem = 0;
    size_t pitch = 0, rows = 1, slices = 1;
    CUarray real = nullptr;
    bool borrowed = false;
};
struct cudaMipmappedArray {
    CUmipmappedArray real = nullptr;
    std::vector<cudaArray*> levels;
    bool borrowed = false;
};
struct GraphReference;

namespace {

using std::string;

constexpr int most_devices = 64;

enum class Kind : uint8_t { Device, Host, Managed };

struct Gpu;
Gpu* open_driver(int& devices);

struct State {
    std::recursive_mutex lock;
    Gpu* gpu;
    std::unordered_map<const void*, const __ftl_cuda_symbol*> symbols;
    std::unordered_map<const void*, std::vector<PtxParameter>> kernels;
    bool loaded = false;
    int devices = 0;
    cudaFuncCache cache = cudaFuncCachePreferNone;
    std::map<int, unsigned long long> legacy_streams;
    unsigned long long last_stream = 0;

    State() { gpu = open_driver(devices); }
};
State& state() {
    static State* s = new State;
    return *s;
}
using Guard = std::lock_guard<std::recursive_mutex>;

thread_local cudaError_t last_error = cudaSuccess;
thread_local bool on_callback_thread = false;
thread_local int current_device = 0;
thread_local cudaStreamCaptureMode capture_mode = cudaStreamCaptureModeGlobal;
struct Config {
    dim3 grid, block;
    size_t shared;
    cudaStream_t stream;
};
thread_local std::vector<Config> configs;

cudaError_t fail(cudaError_t e) {
    if (e == cudaErrorInvalidDevice && !state().devices) e = cudaErrorNoDevice;
    if (e != cudaSuccess && e != cudaErrorNotReady) last_error = e;
    return e;
}

struct Library {
    void* handle = nullptr;
    char log[4096] = "";
};
struct Gpu {
    void* library = nullptr;
    void* error_name = nullptr;
    int version = 0;
    int forks = 0;
    void* primary[most_devices] = {};
    std::map<int, Library> libraries;
    std::map<std::pair<void*, int>, void*> modules;
    std::map<std::pair<void*, const void*>, void*> functions;
    std::map<std::pair<void*, int>, int> attributes;
    std::unordered_map<const void*, cudaLibrary_t> library_kernels;
    std::atomic<bool> has_library_kernels = false;
    std::map<std::pair<void*, cudaTextureObject_t>, std::pair<cudaResourceDesc, cudaTextureDesc>> textures;
    std::map<std::pair<void*, cudaSurfaceObject_t>, cudaArray_t> surfaces;
    void* flush = nullptr;
    std::atomic<bool> prints = false;
    bool managed = false;
    std::atomic<bool> placed = false;
    std::vector<void*> ended;
    std::atomic<size_t> resets = 0;
    cudaMemPool_t scratch[64] = {};
};
Gpu* gpu() { return state().gpu; }

thread_local void* context = nullptr;
thread_local void* bound = nullptr;
struct NoSignals {
    sigset_t old;
    NoSignals() {
        sigset_t all;
        sigfillset(&all), pthread_sigmask(SIG_SETMASK, &all, &old);
    }
    ~NoSignals() { pthread_sigmask(SIG_SETMASK, &old, nullptr); }
};

thread_local bool per_thread_stream = false;
cudaStream_t stream_of(cudaStream_t s) { return !s && per_thread_stream ? cudaStreamPerThread : s; }
template <class T> T argument(T a) {
    if constexpr (std::is_same_v<T, cudaStream_t>) return stream_of(a);
    else return a;
}
bool forked() { return gpu()->forks != __ftl_cuda_forks; }
template <class... A> cudaError_t driver_call(void*& slot, const char* name, A... a) {
    if (!gpu()->library) return cudaErrorNoDevice;
    if (forked()) return cudaErrorInitializationError;
    if (!slot) slot = hostdl::symbol(gpu()->library, name);
    if (!slot) {
        fprintf(stderr, "ftlc: the installed driver has no %s\n", name);
        return cudaErrorCallRequiresNewerDriver;
    }
    return cudaError_t(int(hostdl::invoke(slot, argument(a)...)));
}
#define DRIVER(NAME, ...) \
    ([&] { \
        static void* slot; \
        return driver_call(slot, #NAME __VA_OPT__(, ) __VA_ARGS__); \
    }())

cudaError_t retain_primary(int device, void** out) {
    Gpu& g = *gpu();
    Guard guard(state().lock);
    if (!g.primary[device]) {
        NoSignals quiet;
        if (cudaError_t e = DRIVER(cuDevicePrimaryCtxRetain, &g.primary[device], device)) return e;
    }
    *out = g.primary[device];
    return cudaSuccess;
}
std::atomic<bool> own_waits_only = false;
thread_local std::vector<void*> used_contexts;
void see_context(void* c) {
    static std::atomic<void*> first = nullptr;
    void* seen = nullptr;
    if (c && !first.compare_exchange_strong(seen, c) && seen != c) own_waits_only = true;
    if (c && std::find(used_contexts.begin(), used_contexts.end(), c) == used_contexts.end()) used_contexts.push_back(c);
}
cudaError_t bind_context() {
    if (bound == context) return cudaSuccess;
    cudaError_t e = DRIVER(cuCtxSetCurrent, context);
    if (!e) bound = context, see_context(context);
    return e;
}
thread_local size_t resets_seen = 0;
void see_resets() {
    Gpu& g = *gpu();
    if (resets_seen == g.resets.load(std::memory_order_acquire)) return;
    Guard guard(state().lock);
    if (std::find(g.ended.begin() + ptrdiff_t(resets_seen), g.ended.end(), context) != g.ended.end()) context = nullptr;
    resets_seen = g.ended.size(), bound = nullptr;
}
template <class F> cudaError_t in_runtime(F f) {
    if (on_callback_thread) return cudaErrorNotPermitted;
    if (gpu()->library && forked()) return cudaErrorInitializationError;
    see_resets();
    if (!context)
        if (cudaError_t e = retain_primary(current_device, &context)) return e;
    cudaError_t e = bind_context();
    return e ? e : f();
}
template <class F> cudaError_t in_driver(F f) {
    cudaError_t e = bind_context();
    return e ? e : f();
}
#define GPU(NAME, ...) in_runtime([&] { return DRIVER(NAME __VA_OPT__(, ) __VA_ARGS__); })
#define FORWARD(NAME, ...) CUresult(int(in_driver([&] { return DRIVER(NAME __VA_OPT__(, ) __VA_ARGS__); })))

}
extern "C" void __ftl_cuda_finish();
namespace {

Gpu* open_driver(int& devices) {
    Gpu* g = new Gpu;
    g->forks = __ftl_cuda_forks;
    const auto exists = [](const char* file) { return access(file, F_OK) == 0; };
    const char* other = getenv("FTLC_CUDA_DRIVER");
    if (other && !*other) other = nullptr;
    if (!other && !exists("/dev/nvidiactl") && !exists("/proc/driver/nvidia/version") && !exists("/dev/dxg")
        && !exists("/dev/nvhost-gpu"))
        return g;
    NoSignals quiet;
    void* library = hostdl::open(other ? other : "libcuda.so.1");
    string why = library ? "the driver has no cuInit" : hostdl::error();
    for (const char* p : {"/usr/lib/wsl/lib/libcuda.so.1", "/run/opengl-driver/lib/libcuda.so.1",
                          "/usr/lib64/nvidia/libcuda.so.1"})
        if (!library && !other && exists(p)) library = hostdl::open(p);
    void* const init = library ? hostdl::symbol(library, "cuInit") : nullptr;
    void* const count = library ? hostdl::symbol(library, "cuDeviceGetCount") : nullptr;
    if (void* const f = library ? hostdl::symbol(library, "cuDriverGetVersion") : nullptr) hostdl::invoke(f, &g->version);
    if (library) g->error_name = hostdl::symbol(library, "cuGetErrorName");
    int n = 0, e = 0;
    if (init && count && !(e = int(hostdl::invoke(init, 0)))) e = int(hostdl::invoke(count, &n));
    if (e) why = "cuInit failed with error " + std::to_string(e);
    if (e != CUDA_ERROR_NO_DEVICE && (e || !init || !count))
        fprintf(stderr, "ftlc: no GPU can be used: %s\n", why.c_str());
    if (e || n <= 0) return g;
    devices = std::min(n, most_devices);
    g->library = library;
    if (void* c = hostdl::open("libc.so.6")) g->flush = hostdl::symbol(c, "fflush");
    for (const __ftl_cuda_symbol* y = __ftl_cuda_symbols; y->host || y->name; ++y)
        g->managed |= y->kind == __ftl_cuda_managed_variable;
#ifndef FTLC_CUDA_IMAGE
    atexit(__ftl_cuda_finish);
    pthread_atfork(nullptr, nullptr, [] { ++__ftl_cuda_forks; });
#endif
    return g;
}

cudaError_t gpu_global(const char* name, void** p, size_t* size);
template <class F> cudaError_t each_managed(F f) {
    for (const __ftl_cuda_symbol* y = __ftl_cuda_symbols; y->host || y->name; ++y)
        if (y->kind == __ftl_cuda_managed_variable)
            if (cudaError_t e = f(y)) return e;
    return cudaSuccess;
}
cudaError_t place_managed() {
    Gpu& g = *gpu();
    if (!g.managed || g.placed) return cudaSuccess;
    Guard guard(state().lock);
    if (g.placed) return cudaSuccess;
    const cudaError_t e = each_managed([](const __ftl_cuda_symbol* y) {
        void* p = nullptr;
        size_t size = 0;
        if (cudaError_t e = gpu_global(y->name, &p, &size)) return e;
        state().symbols[p] = y;
        return GPU(cuMemcpyHtoD_v2, p, y->host, y->size);
    });
    g.placed = !e;
    return e;
}
thread_local struct { void* context; unsigned long long given; } waited_here;
struct GivesWork {
    ~GivesWork() { __atomic_fetch_add(&__ftl_cuda_work.given, 1, __ATOMIC_SEQ_CST); }
};
std::shared_mutex recording_lock;
cudaError_t wait_for_context() {
    std::shared_lock guard(recording_lock);
    return GPU(cuCtxSynchronize);
}
void before_wait() {
    if (gpu()->prints) flush_program();
}
cudaError_t waited(cudaError_t e) {
    Gpu& g = *gpu();
    if (g.prints && g.flush) hostdl::invoke(g.flush, nullptr);
    return e;
}
cudaError_t wait_for_all() {
    before_wait();
    const unsigned long long given = __atomic_load_n(&__ftl_cuda_work.given, __ATOMIC_SEQ_CST);
    const cudaError_t e = waited(wait_for_context());
    waited_here = {context, given};
    if (!own_waits_only) __atomic_store_n(&__ftl_cuda_work.waited_for, given, __ATOMIC_SEQ_CST);
    return e;
}

template <class C> void set_src(C& c, const void* p, CUarray array, cudaMemcpyKind kind) {
    if (array) c.srcMemoryType = CU_MEMORYTYPE_ARRAY, c.srcArray = array;
    else if (kind == cudaMemcpyHostToDevice || kind == cudaMemcpyHostToHost)
        c.srcMemoryType = CU_MEMORYTYPE_HOST, c.srcHost = p;
    else
        c.srcMemoryType = kind == cudaMemcpyDefault ? CU_MEMORYTYPE_UNIFIED : CU_MEMORYTYPE_DEVICE,
        c.srcDevice = CUdeviceptr(p);
}
template <class C> void set_dst(C& c, void* p, CUarray array, cudaMemcpyKind kind) {
    if (array) c.dstMemoryType = CU_MEMORYTYPE_ARRAY, c.dstArray = array;
    else if (kind == cudaMemcpyDeviceToHost || kind == cudaMemcpyHostToHost)
        c.dstMemoryType = CU_MEMORYTYPE_HOST, c.dstHost = p;
    else
        c.dstMemoryType = kind == cudaMemcpyDefault ? CU_MEMORYTYPE_UNIFIED : CU_MEMORYTYPE_DEVICE,
        c.dstDevice = CUdeviceptr(p);
}

std::string_view program_text() {
    const char* const text = __ftl_cuda_ptx;
    const auto* headers = (const Elf64_Phdr*)getauxval(AT_PHDR);
    unsigned long moved = 0;
    for (unsigned long k = 0; headers && k < getauxval(AT_PHNUM); ++k) {
        const Elf64_Phdr& h = headers[k];
        if (h.p_type == PT_PHDR) moved = (unsigned long)headers - h.p_vaddr;
        const bool here = h.p_type == PT_LOAD && h.p_vaddr + moved == (unsigned long)text && h.p_filesz;
        if (here && !text[h.p_filesz - 1]) return {text, h.p_filesz - 1};
    }
    return text;
}
PtxParts* program_parts() {
    static PtxParts* const parts = [] {
        const std::string_view all = program_text();
        if (gpu()->managed || !PtxParts::split(all)) return (PtxParts*)nullptr;
        auto whole = std::make_unique<PtxParts>(all);
        return whole->launches_kernels() ? nullptr : whole.release();
    }();
    return parts;
}

bool needs_device_runtime(const char* kernel) {
    static const char* const line = program_parts() ? nullptr : strstr(__ftl_cuda_ptx, "// device runtime: ");
    const char* end = line ? strchr(line, '\n') : nullptr;
    size_t n = strlen(kernel);
    for (const char* p = line; p && (p = strstr(p + 1, kernel)) && p < end;)
        if (p[-1] == ' ' && (p[n] == ' ' || p[n] == '\n')) return true;
    return false;
}
string gpu_text(const char* ptx) {
    string s = ptx;
    const string from = "); // device runtime\n", head = ".extern .func ";
    for (size_t at = 0; (at = s.find(from, at)) != string::npos;) {
        size_t line = s.rfind('\n', at) + 1;
        if (s.compare(line, head.size(), head) != 0) { ++at; continue; }
        s.replace(at, from.size(), ") { trap; ret; }\n");
        s.erase(line, 8);
        at = line;
    }
    return s;
}

cudaError_t rejected(cudaError_t e, const char* log) {
    const char* target = strstr(__ftl_cuda_ptx, ".target sm_");
    int major = 0, minor = 0;
    DRIVER(cuDeviceGetAttribute, &major, int(cudaDevAttrComputeCapabilityMajor), current_device);
    DRIVER(cuDeviceGetAttribute, &minor, int(cudaDevAttrComputeCapabilityMinor), current_device);
    const int compiled = target ? atoi(target + 11) : 0, present = major * 10 + minor;
    if (compiled > present)
        fprintf(stderr, "ftlc: the program was compiled for sm_%d, this GPU is sm_%d: compile it with -arch=sm_%d\n",
                compiled, present, present);
    else fprintf(stderr, "ftlc: the driver rejected the program's PTX: %s\n%s\n", cudaGetErrorString(e), log);
    return e;
}
constexpr int log_options[] = {CU_JIT_ERROR_LOG_BUFFER, CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES};
cudaError_t load_whole(const char* ptx, void** out) {
    static char log[8192];
    void* values[] = {log, (void*)sizeof log};
    static void* library = nullptr;
    cudaError_t e = cudaSuccess;
    if (!gpu()->managed) e = DRIVER(cuModuleLoadDataEx, out, ptx, 2, log_options, values);
    else {
        if (!library) e = DRIVER(cuLibraryLoadData, &library, ptx, log_options, values, 2, nullptr, nullptr, 0);
        if (!e) e = DRIVER(cuLibraryGetModule, out, library);
    }
    return e ? rejected(e, log) : e;
}
void load_ptx_compiler() {
    static bool loaded = false;
    if (std::exchange(loaded, true)) return;
    void* linker = nullptr;
    if (!DRIVER(cuLinkCreate_v2, 0u, nullptr, nullptr, &linker)) DRIVER(cuLinkDestroy, linker);
}
cudaError_t load_parts(PtxParts& parts, int part) {
    std::map<int, Library>& known = gpu()->libraries;
    const size_t most = std::clamp(std::thread::hardware_concurrency(), 1u, 16u);
    const std::vector<int> missing = parts.loaded_with(part, most, [&](int k) { return known.contains(k); });
    std::vector<Library*> made;
    for (int k : missing) made.push_back(&known[k]);
    std::vector<cudaError_t> errors(missing.size());
    std::atomic<size_t> next = 0;
    auto work = [&, here = context] {
        context = here;
        const cudaError_t bad = bind_context();
        for (size_t k; (k = next++) < missing.size();) {
            void* values[] = {made[k]->log, (void*)sizeof made[k]->log};
            errors[k] = bad ? bad
                : DRIVER(cuLibraryLoadData, &made[k]->handle, parts.text(missing[k]).c_str(), log_options, values, 2,
                         nullptr, nullptr, 0);
        }
    };
    const size_t threads = std::min(most, missing.size());
    if (threads > 1) load_ptx_compiler();
    PtxParts::on_threads(threads, work);
    const cudaError_t error = errors[0] ? rejected(errors[0], made[0]->log) : cudaSuccess;
    for (size_t k = 0; k < missing.size(); ++k)
        if (errors[k]) known.erase(missing[k]);
    return error;
}
void hold_active_primary(int device) {
    unsigned flags;
    int active = 0;
    void*& primary = gpu()->primary[device];
    if (!primary && !DRIVER(cuDevicePrimaryCtxGetState, device, &flags, &active) && active)
        DRIVER(cuDevicePrimaryCtxRetain, &primary, device);
}
cudaError_t gpu_module(const char* name, void** out) {
    return in_runtime([&] {
        Gpu& g = *gpu();
        Guard guard(state().lock);
        PtxParts* parts = program_parts();
        const int part = parts ? parts->part_of(name) : 0;
        if (part < 0) return cudaErrorInvalidSymbol;
        void*& known = g.modules[{context, part}];
        if (!known) {
            NoSignals quiet;
            if (void*& primary = g.primary[current_device]; !primary) {
                hold_active_primary(current_device);
                if (primary && primary != context)
                    DRIVER(cuDevicePrimaryCtxRelease_v2, current_device), primary = nullptr;
            }
            if (!parts) {
                const bool calls_runtime = strstr(__ftl_cuda_ptx, "// device runtime:");
                if (cudaError_t e = load_whole(calls_runtime ? gpu_text(__ftl_cuda_ptx).c_str() : __ftl_cuda_ptx,
                                               &known))
                    return e;
            } else {
                if (!g.libraries.contains(part))
                    if (cudaError_t e = load_parts(*parts, part)) return e;
                const Library& library = g.libraries[part];
                if (cudaError_t e = DRIVER(cuLibraryGetModule, &known, library.handle)) return rejected(e, library.log);
            }
        }
        *out = known;
        return cudaSuccess;
    });
}
cudaError_t gpu_global(const char* name, void** p, size_t* size) {
    void* m = nullptr;
    if (cudaError_t e = gpu_module(name, &m)) return e;
    return GPU(cuModuleGetGlobal_v2, p, size, m, name) ? cudaErrorInvalidSymbol : cudaSuccess;
}
bool library_kernel(const void* kernel) {
    if (!gpu()->has_library_kernels) return false;
    Guard guard(state().lock);
    return gpu()->library_kernels.contains(kernel);
}
const __ftl_cuda_symbol* kernel_symbol(const void* id) {
    for (const auto* entry = __ftl_cuda_symbols; entry->host || entry->name; ++entry)
        if (entry->kind == __ftl_cuda_kernel && (entry->host == id || entry == id)) return entry;
    return nullptr;
}
cudaError_t gpu_function(const void* id, void** f) {
    if (cudaError_t e = in_runtime([] { return cudaSuccess; })) return e;
    Guard guard(state().lock);
    if (gpu()->library_kernels.contains(id)) return GPU(cuKernelGetFunction, f, id);
    void*& known = gpu()->functions[{context, id}];
    if (!known) {
        const auto* entry = kernel_symbol(id);
        if (!entry) return cudaErrorInvalidDeviceFunction;
        const char* name = entry->name;
        if (needs_device_runtime(name)) {
            fprintf(stderr,
                    "ftlc: kernel %s launches kernels, or calls the runtime API: that needs a library of NVIDIA's "
                    "toolkit (cudadevrt) which FTLC cannot use\n",
                    name);
            return cudaErrorNotSupported;
        }
        void* m = nullptr;
        if (cudaError_t e = gpu_module(name, &m)) return e;
        if (cudaError_t e = GPU(cuModuleGetFunction, &known, m, name)) return e;
    }
    *f = known;
    return cudaSuccess;
}

bool with_fewer_registers(const void* id, size_t threads, void** f) {
    Gpu& g = *gpu();
    Guard guard(state().lock);
    const auto it = g.functions.find({context, id});
    int in_block = 0;
    if (it == g.functions.end()
        || DRIVER(cuDeviceGetAttribute, &in_block, int(CU_DEVICE_ATTRIBUTE_MAX_REGISTERS_PER_BLOCK), current_device))
        return false;
    const int limit = int(size_t(in_block) / ((threads + 127) / 128 * 128)) / 8 * 8;
    auto fits = [&](void* function) {
        int registers = 0;
        return !GPU(cuFuncGetAttribute, &registers, int(CU_FUNC_ATTRIBUTE_NUM_REGS), function) && registers <= limit;
    };
    void* const old = it->second;
    if (fits(old)) return std::exchange(*f, old) != old;
    static const PtxParts* const parts = program_parts() ? program_parts() : new PtxParts(__ftl_cuda_ptx);
    const char* name = kernel_symbol(id)->name;
    if (parts->has_variables(name)) return false;
    NoSignals quiet;
    const int option = CU_JIT_MAX_REGISTERS;
    void *value = (void*)uintptr_t(limit), *module = nullptr, *made = nullptr;
    if (GPU(cuModuleLoadDataEx, &module, parts->alone(name).c_str(), 1, &option, &value)) return false;
    bool good = !GPU(cuModuleGetFunction, &made, module, name) && fits(made);
    for (const auto& [key, value] : g.attributes)
        if (key.first == old) good = good && !GPU(cuFuncSetAttribute, made, key.second, value);
    if (!good) return GPU(cuModuleUnload, module), false;
    for (const auto& [key, value] : std::map(g.attributes))
        if (key.first == old) g.attributes[{made, key.second}] = value;
    *f = it->second = made;
    return true;
}

std::atomic<unsigned> contexts_gone;
void forget_context(void* gone) {
    Gpu& g = *gpu();
    ++contexts_gone;
    auto of_it = [&](const auto& entry) { return entry.first.first == gone; };
    std::erase_if(g.modules, of_it), std::erase_if(g.functions, of_it);
    g.attributes.clear();
}

cudaError_t load_module() {
    State& s = state();
    if (!s.devices) return cudaErrorNoDevice;
    if (std::exchange(s.loaded, true)) return cudaSuccess;
    PtxParts* parts = program_parts();
    if (parts ? parts->part_of("vprintf") >= 0 : strstr(__ftl_cuda_ptx, "vprintf") != nullptr) gpu()->prints = true;
    const string text = parts ? parts->signatures() : PtxParts::complete(__ftl_cuda_ptx);
    const PtxIndex index(text.c_str());
    for (const __ftl_cuda_symbol* y = __ftl_cuda_symbols; y->host || y->name; ++y) {
        if (y->kind != __ftl_cuda_kernel) s.symbols[y->host] = y;
        else if (const auto it = index.entries.find(y->name); it != index.entries.end())
            s.kernels[y->host] = PtxIndex::parameters(it->second);
    }
    return cudaSuccess;
}

int block_limit_of(const char* name) {
    static std::unordered_map<string, int> known;
    auto [it, fresh] = known.try_emplace(name, 1024);
    int& limit = it->second;
    if (!fresh) return limit;
    const PtxParts* parts = program_parts();
    const string alone = parts ? parts->alone(name) : "";
    static const PtxIndex whole(parts ? "" : __ftl_cuda_ptx);
    const PtxIndex own(alone.c_str());
    const PtxIndex& index = parts ? own : whole;
    auto at = index.entries.find(name);
    if (at == index.entries.end()) return limit;
    const string head(at->second, strcspn(at->second, "{"));
    unsigned x = 0, y = 1, z = 1;
    if (const size_t m = head.find(".maxntid");
        m != string::npos && sscanf(head.c_str() + m + 8, " %u , %u , %u", &x, &y, &z) >= 1 && x)
        limit = std::min(int(x * y * z), 1024);
    return limit;
}
int block_limit(const void* func) {
    static const std::unordered_map<const void*, const char*> names = [] {
        std::unordered_map<const void*, const char*> all;
        for (const __ftl_cuda_symbol* y = __ftl_cuda_symbols; y->host || y->name; ++y)
            if (y->kind == __ftl_cuda_kernel) all.try_emplace(y->host, y->name);
        return all;
    }();
    if (auto name = names.find(func); name != names.end()) return block_limit_of(name->second);
    const auto* entry = kernel_symbol(func);
    return entry ? block_limit_of(entry->name) : 1024;
}

bool find_symbol(const void* host, void** address, size_t* size) {
    if (load_module()) return false;
    const auto it = state().symbols.find(host);
    if (it == state().symbols.end()) return false;
    if (it->second->kind == __ftl_cuda_managed_variable && place_managed() != cudaSuccess) return false;
    return gpu_global(it->second->name, address, size) == cudaSuccess;
}

constexpr size_t default_shared = 48 << 10;

struct HostCallback {
    cudaStream_t stream;
    cudaHostFn_t host;
    cudaStreamCallback_t callback;
    void* data;
    std::vector<std::shared_ptr<GraphReference>> objects;
    HostCallback* next = nullptr;
    bool* finished = nullptr;
    cudaError_t status = cudaSuccess;
};
struct CallbackQueue {
    std::mutex lock;
    std::condition_variable changed;
    HostCallback *first = nullptr, *last = nullptr;
    bool started = false;

    void run(HostCallback* call) {
        bool finished = false;
        std::unique_lock guard(lock);
        call->finished = &finished;
        if (last) last->next = call;
        else first = call;
        last = call;
        changed.notify_all();
        changed.wait(guard, [&] { return finished; });
    }
} callbacks;

extern "C" [[gnu::used]] void __ftl_driver_callback(CUstream, CUresult status, void* data) {
    auto* call = static_cast<HostCallback*>(data);
    call->status = static_cast<cudaError_t>(status);
    callbacks.run(call);
}
extern "C" unsigned long __ftl_callback_address(int host);
asm(".text\n.globl __ftl_callback_address\n__ftl_callback_address:\n"
    "lea 3f(%rip), %rax\n test %edi, %edi\n jz 1f\n lea 2f(%rip), %rax\n"
    "1: ret\n 2: mov %rdi, %rdx\n xor %esi, %esi\n 3: jmp __ftl_driver_callback\n");

thread_local bool cooperative = false;

bool good_shape(dim3 grid, dim3 block, size_t threads) {
    return grid.x && grid.y && grid.z && block.x && block.y && block.z && block.x <= 1024 && block.y <= 1024
        && block.z <= 64 && size_t(block.x) * block.y * block.z <= threads && grid.x <= 2147483647u && grid.y <= 65535
        && grid.z <= 65535;
}

thread_local const std::vector<CUlaunchAttribute>* attributes = nullptr;
cudaError_t run_on_gpu(void* f, dim3 grid, dim3 block, size_t shared, void** args, cudaStream_t stream) {
    Gpu& g = *gpu();
    if (cudaError_t e = place_managed()) return e;
    if (g.prints) flush_program();
    const GivesWork work;
    if (attributes && !attributes->empty()) {
        const CUlaunchConfig c = {grid.x, grid.y, grid.z, block.x, block.y, block.z, unsigned(shared),
                                  stream_of(stream), const_cast<CUlaunchAttribute*>(attributes->data()),
                                  unsigned(attributes->size())};
        return GPU(cuLaunchKernelEx, &c, f, args, nullptr);
    }
    if (cooperative)
        return GPU(cuLaunchCooperativeKernel, f, grid.x, grid.y, grid.z, block.x, block.y, block.z, unsigned(shared),
                   stream, args);
    return GPU(cuLaunchKernel, f, grid.x, grid.y, grid.z, block.x, block.y, block.z, unsigned(shared), stream, args,
               nullptr);
}

using Operation = std::function<cudaError_t(cudaStream_t)>;

}

struct cudaGraphNode {
    Operation run;
    std::vector<cudaGraphNode*> after;
    cudaGraphNodeType type = cudaGraphNodeTypeEmpty;
    cudaGraphNodeParams given{};
    std::vector<std::vector<uint64_t>> args;
    std::vector<void*> arg_ptrs;
    std::map<cudaLaunchAttributeID, cudaLaunchAttributeValue> attributes;
    std::shared_ptr<cudaGraph> child;
    std::vector<std::shared_ptr<cudaGraph>> bodies;
    std::vector<cudaGraph_t> body_list;
    void name_bodies() {
        body_list.clear();
        for (const auto& b : bodies) body_list.push_back(b.get());
        given.conditional.phGraph_out = body_list.data();
    }
    cudaGraphNode* original = nullptr;
    cudaGraph* graph = nullptr;
};
struct GraphMemory {
    void* p = nullptr;
    size_t size = 0;
    const cudaGraphNode* freed_by = nullptr;
    bool of_node = false;
    std::atomic<bool> left = false;
    ~GraphMemory();
};
struct GraphCondition {
    cudaGraphConditionalHandle handle;
    unsigned value;
    bool assign;
};
struct cudaUserObject {
    void* p;
    cudaHostFn_t destroy;
    std::atomic<unsigned> references;
    void release(unsigned n) {
        if ((references -= n) == 0) call_program(destroy, p), delete this;
    }
};
struct GraphReference {
    cudaUserObject* object;
    ~GraphReference() { object->release(1); }
};
struct GraphKeeps {
    std::vector<std::shared_ptr<GraphMemory>> memory;
    std::vector<void*> frees;
    std::vector<GraphCondition> conditions;
    std::vector<std::shared_ptr<GraphReference>> objects;
    void add(const GraphKeeps& o) {
        memory.insert(memory.end(), o.memory.begin(), o.memory.end());
        frees.insert(frees.end(), o.frees.begin(), o.frees.end());
        conditions.insert(conditions.end(), o.conditions.begin(), o.conditions.end());
        objects.insert(objects.end(), o.objects.begin(), o.objects.end());
    }
};
struct cudaGraph : GraphKeeps {
    bool invalidated = false;
    std::vector<cudaGraphNode*> nodes;
    ~cudaGraph() {
        for (cudaGraphNode* n : nodes) delete n;
    }
};
struct GraphStep {
    const cudaGraphNode* node;
    cudaGraphNodeType type;
    Operation run;
    std::vector<size_t> after;
    bool enabled = true;
    void* driver_node = nullptr;
    using Bodies = std::vector<std::vector<GraphStep>>;
    std::shared_ptr<Bodies> bodies = nullptr;
};
struct DestroyDriverGraph {
    void operator()(void* exec) const { GPU(cuGraphExecDestroy, exec); }
};
struct LibraryWork {
    void* graph;
    void* exec = nullptr;
    explicit LibraryWork(void* g) : graph(g) {}
    LibraryWork(const LibraryWork&) = delete;
    ~LibraryWork() {
        if (exec) GPU(cuGraphExecDestroy, exec);
        GPU(cuGraphDestroy, graph);
    }
    cudaError_t run(cudaStream_t s) const {
        int status = 0;
        void *into = nullptr, *node = nullptr;
        void* const* after = nullptr;
        unsigned long long id = 0;
        size_t n = 0;
        if (cudaError_t e = GPU(cuStreamGetCaptureInfo_v2, s, &status, &id, &into, &after, &n)) return e;
        if (!status) {
            const GivesWork work;
            return GPU(cuGraphLaunch, exec, s);
        }
        if (cudaError_t e = GPU(cuGraphAddChildGraphNode, &node, into, after, n, graph)) return e;
        return GPU(cuStreamUpdateCaptureDependencies, s, &node, size_t(1), 1 );
    }
};
struct DestroyDriverRecording {
    void operator()(void* graph) const { GPU(cuGraphDestroy, graph); }
};
struct DestroyDriverEvent {
    void operator()(void* event) const { GPU(cuEventDestroy_v2, event); }
};
struct cudaGraphExec : GraphKeeps {
    std::recursive_mutex launching;
    std::vector<GraphStep> steps;
    unsigned flags = 0;
    cudaStream_t stream = nullptr;
    std::unique_ptr<void, DestroyDriverEvent> ended;
    void* ended_context = nullptr;
    bool stepped = false;
    int launches = 0;
    std::unique_ptr<void, DestroyDriverRecording> recording;
    std::unique_ptr<void, DestroyDriverGraph> driver;
    void* driver_context = nullptr;
    void changed() { launches = 0, driver.reset(), recording.reset(); }
};

namespace {

std::mutex graph_memory_lock;
std::map<void*, GraphMemory*> graph_memory;
bool is_graph_memory(void* p) {
    std::lock_guard guard(graph_memory_lock);
    return graph_memory.contains(p);
}
bool free_graph_memory(void* p) {
    std::lock_guard guard(graph_memory_lock);
    const auto it = graph_memory.find(p);
    if (it == graph_memory.end()) return false;
    it->second->left = false;
    return true;
}
bool real_stream(cudaStream_t stream) { return uintptr_t(stream) > 2; }
thread_local std::map<int, unsigned long long> thread_streams;
unsigned long long default_stream_id(cudaStream_t stream) {
    unsigned long long& id =
        (stream_of(stream) == cudaStreamPerThread ? thread_streams : state().legacy_streams)[current_device];
    if (!id) id = ++state().last_stream;
    return id;
}

struct CaptureStream {
    cudaStream_t handle;
    unsigned long long default_id;
    CaptureStream(cudaStream_t stream)
        : handle(real_stream(stream) ? stream : nullptr), default_id(handle ? 0 : default_stream_id(stream)) {}
    auto operator<=>(const CaptureStream&) const = default;
};
struct Capture {
    cudaGraph* graph;
    std::vector<cudaGraphNode*> after;
    cudaStreamCaptureMode mode;
    std::thread::id owner;
    int device;
    bool blocking, borrowed;

    void join(const cudaGraphNode* const* nodes, size_t n) {
        for (size_t i = 0; i < n; ++i)
            if (std::find(after.begin(), after.end(), nodes[i]) == after.end())
                after.push_back(const_cast<cudaGraphNode*>(nodes[i]));
    }
};
std::map<CaptureStream, Capture> captures;
std::map<cudaEvent_t, Capture> capture_events;

std::atomic<bool> capturing;
enum class CaptureUse { Device, Stream, Event, Work, Allocation, Callback, Inspect };

cudaError_t check_capture(CaptureUse use, cudaStream_t stream = nullptr, cudaEvent_t event = nullptr) {
    if (!capturing.load(std::memory_order_acquire)) return cudaSuccess;
    Guard guard(state().lock);
    const auto recorded = capture_events.find(event);
    const bool uses_stream = use == CaptureUse::Stream || use == CaptureUse::Work || use == CaptureUse::Callback
        || use == CaptureUse::Inspect;
    const bool legacy = uses_stream && (!stream_of(stream) || stream == cudaStreamLegacy);
    const CaptureStream wanted(stream);
    cudaError_t error = cudaSuccess;
    for (const auto& [on, capture] : captures) {
        if (capture.device != current_device) continue;
        const bool same = on == wanted;
        const bool local = capture.owner == std::this_thread::get_id();
        const bool restricted = capture_mode != cudaStreamCaptureModeRelaxed
            && capture.mode != cudaStreamCaptureModeRelaxed
            && (local || (capture_mode == cudaStreamCaptureModeGlobal && capture.mode == cudaStreamCaptureModeGlobal));
        if (use == CaptureUse::Work && same && capture.graph->invalidated)
            return fail(cudaErrorStreamCaptureInvalidated);
        if (use == CaptureUse::Event && recorded != capture_events.end() && recorded->second.graph == capture.graph)
            error = cudaErrorCapturedEvent;
        else if (legacy && capture.blocking)
            error = cudaErrorStreamCaptureImplicit;
        else if (use == CaptureUse::Device || (use == CaptureUse::Callback && same)
                 || (use == CaptureUse::Stream && (same || restricted))
                 || ((use == CaptureUse::Allocation || use == CaptureUse::Event) && restricted)) {
            if (!error) error = cudaErrorStreamCaptureUnsupported;
        } else continue;
        if (use != CaptureUse::Inspect) capture.graph->invalidated = true;
    }
    return fail(error);
}

cudaError_t check_synchronous(const cudaStream_t* stream) {
    if (stream) return cudaSuccess;
    return on_callback_thread ? cudaErrorNotPermitted : check_capture(CaptureUse::Work);
}

cudaGraphNode* add_node(cudaGraph* g, Operation run, cudaGraphNodeType type, cudaGraphNode* const* after = nullptr,
                        size_t n = 0) {
    auto* node = new cudaGraphNode;
    node->run = std::move(run), node->type = type, node->graph = g;
    node->after.assign(after, after + n);
    g->nodes.push_back(node);
    return node;
}
bool in_capture(cudaStream_t stream) {
    if (!capturing.load(std::memory_order_acquire)) return false;
    Guard guard(state().lock);
    return captures.contains(stream);
}
thread_local std::vector<cudaStream_t> library_streams;
void forget_event(cudaEvent_t event) {
    if (!capturing.load(std::memory_order_acquire)) return;
    Guard guard(state().lock);
    capture_events.erase(event);
}
cudaGraphNode* captured(cudaStream_t stream, cudaGraphNodeType type, const Operation& run) {
    if (!capturing.load(std::memory_order_acquire)) return nullptr;
    Guard guard(state().lock);
    auto it = captures.find(stream);
    if (it == captures.end()) return nullptr;
    Capture& c = it->second;
    cudaGraphNode* node = add_node(c.graph, run, type, c.after.data(), c.after.size());
    c.after.assign(1, node);
    return node;
}
cudaError_t record_or_run(cudaStream_t stream, cudaGraphNodeType type, const Operation& run) {
    if (const auto error = check_capture(CaptureUse::Work, stream)) return error;
    return captured(stream, type, run) ? cudaSuccess : run(stream);
}

cudaError_t known_kernel(const void* func) {
    if (cudaError_t e = load_module()) return e;
    return state().kernels.contains(func) ? cudaSuccess : cudaErrorInvalidResourceHandle;
}
cudaError_t check_shape(dim3 grid, dim3 block, size_t threads) {
    if (!good_shape(grid, block, 1024)) return cudaErrorInvalidConfiguration;
    return size_t(block.x) * block.y * block.z > threads ? cudaErrorInvalidValue : cudaSuccess;
}
struct Launched {
    const void* func;
    void *context, *function;
    size_t threads;
    unsigned age;
};
thread_local Launched recently_launched[64];
cudaError_t launch_on_gpu(const void* func, dim3 grid, dim3 block, void** args, size_t shared, cudaStream_t stream) {
    Launched& k = recently_launched[uintptr_t(func) % std::size(recently_launched)];
    const unsigned age = contexts_gone;
    if (k.func != func || !k.function || k.context != context || k.age != age) {
        Guard guard(state().lock);
        k.function = nullptr;
        if (cudaError_t e = known_kernel(func)) return e;
        void* f = nullptr;
        if (cudaError_t e = gpu_function(func, &f)) return e;
        k = {func, context, f, size_t(block_limit(func)), age};
    }
    if (cudaError_t e = check_shape(grid, block, k.threads)) return e;
    const cudaError_t e = run_on_gpu(k.function, grid, block, shared, args, stream);
    if (e != cudaErrorLaunchOutOfResources
        || !with_fewer_registers(func, size_t(block.x) * block.y * block.z, &k.function))
        return e;
    return run_on_gpu(k.function, grid, block, shared, args, stream);
}
cudaError_t prepare_launch(const void* func, dim3 grid, dim3 block, void** args, size_t shared, cudaStream_t stream,
                           Operation* out) {
    if (!out) return launch_on_gpu(func, grid, block, args, shared, stream);
    Guard guard(state().lock);
    if (cudaError_t e = known_kernel(func)) return e;
    if (cudaError_t e = check_shape(grid, block, size_t(block_limit(func)))) return e;
    std::vector<std::vector<uint64_t>> values;
    for (const PtxParameter& p : state().kernels[func])
        memcpy(values.emplace_back((p.size + 7) / 8).data(), *args++, p.size);
    *out = [=](cudaStream_t stream) mutable {
        std::vector<void*> each;
        for (auto& v : values) each.push_back(v.data());
        return launch_on_gpu(func, grid, block, each.data(), shared, stream);
    };
    return cudaSuccess;
}
void remember_kernel(cudaGraphNode* n, const cudaKernelNodeParams& p) {
    Guard guard(state().lock);
    const std::vector<PtxParameter>& params = state().kernels[p.func];
    std::vector<std::vector<uint64_t>> args;
    for (size_t i = 0; i < params.size(); ++i) {
        args.emplace_back((params[i].size + 7) / 8 + 1);
        memcpy(args.back().data(), p.kernelParams[i], params[i].size);
    }
    n->args = std::move(args), n->arg_ptrs.clear();
    for (auto& a : n->args) n->arg_ptrs.push_back(a.data());
    cudaKernelNodeParamsV2& k = n->given.kernel;
    k = {}, k.func = p.func, k.gridDim = p.gridDim, k.blockDim = p.blockDim, k.sharedMemBytes = p.sharedMemBytes;
}
cudaError_t launch(const void* func, dim3 grid, dim3 block, void** args, size_t shared, cudaStream_t stream) {
    if (!capturing.load(std::memory_order_acquire))
        return prepare_launch(func, grid, block, args, shared, stream, nullptr);
    if (const auto error = check_capture(CaptureUse::Work, stream)) return error;
    Operation run;
    if (cudaError_t e = prepare_launch(func, grid, block, args, shared, nullptr, &run)) return e;
    cudaGraphNode* node = captured(stream, cudaGraphNodeTypeKernel, run);
    if (!node) return run(stream);
    remember_kernel(node, {const_cast<void*>(func), grid, block, unsigned(shared), args, nullptr});
    if (cooperative) node->attributes[cudaLaunchAttributeCooperative].cooperative = 1;
    if (attributes)
        for (const CUlaunchAttribute& a : *attributes)
            node->attributes[cudaLaunchAttributeID(a.id)] = __builtin_bit_cast(cudaLaunchAttributeValue, a.value);
    return cudaSuccess;
}

cudaError_t allocate(void** out, size_t size, Kind kind, unsigned flags = 0) {
    if (!out) return cudaErrorInvalidValue;
    if (!state().devices) return cudaErrorNoDevice;
    *out = nullptr;
    if (!size) return cudaSuccess;
    if (kind == Kind::Host) return GPU(cuMemHostAlloc, out, size, flags);
    if (kind == Kind::Managed) return GPU(cuMemAllocManaged, out, size, flags ? flags : 1);
    cudaError_t e = GPU(cuMemAlloc_v2, out, size);
    if (cudaMemPool_t kept = gpu()->scratch[current_device]; e == cudaErrorMemoryAllocation && kept) {
        wait_for_context(), DRIVER(cuMemPoolTrimTo, kept, size_t(0));
        e = GPU(cuMemAlloc_v2, out, size);
    }
    return e;
}

cudaError_t release(void* p, bool host) {
    if (!state().devices) return cudaErrorNoDevice;
    if (!p) return cudaSuccess;
    if (free_graph_memory(p)) return cudaSuccess;
    return host ? GPU(cuMemFreeHost, p) : GPU(cuMemFree_v2, p);
}

cudaError_t queued(cudaError_t e, const cudaStream_t* stream) {
    if (!stream) return waited(e);
    const GivesWork work;
    return e;
}
cudaError_t gpu_copy(void* dst, const void* src, size_t n, cudaMemcpyKind kind, const cudaStream_t* stream) {
    if (!stream) before_wait();
    cudaError_t e;
    switch (kind) {
    case cudaMemcpyHostToDevice:
        e = stream ? GPU(cuMemcpyHtoDAsync_v2, dst, src, n, *stream) : GPU(cuMemcpyHtoD_v2, dst, src, n);
        break;
    case cudaMemcpyDeviceToHost:
        e = stream ? GPU(cuMemcpyDtoHAsync_v2, dst, src, n, *stream) : GPU(cuMemcpyDtoH_v2, dst, src, n);
        break;
    case cudaMemcpyDeviceToDevice:
        e = stream ? GPU(cuMemcpyDtoDAsync_v2, dst, src, n, *stream) : GPU(cuMemcpyDtoD_v2, dst, src, n);
        break;
    default: e = stream ? GPU(cuMemcpyAsync, dst, src, n, *stream) : GPU(cuMemcpy, dst, src, n);
    }
    return queued(e, stream);
}
cudaError_t gpu_copy2d(const CUDA_MEMCPY2D& c, const cudaStream_t* stream) {
    if (!stream) before_wait();
    return queued(stream ? GPU(cuMemcpy2DAsync_v2, &c, *stream) : GPU(cuMemcpy2DUnaligned_v2, &c), stream);
}
cudaError_t gpu_fill2d(void* p, size_t pitch, int value, size_t w, size_t h, const cudaStream_t* stream) {
    const unsigned char v = (unsigned char)value;
    const GivesWork work;
    if (!stream && h == 1) return GPU(cuMemsetD8_v2, p, v, w);
    return queued(!stream ? GPU(cuMemsetD2D8_v2, p, pitch, v, w, h) : h == 1 ? GPU(cuMemsetD8Async, p, v, w, *stream)
                  : GPU(cuMemsetD2D8Async, p, pitch, v, w, h, *stream), stream);
}

cudaError_t copy(void* dst, const void* src, size_t n, cudaMemcpyKind kind, const cudaStream_t* stream = nullptr) {
    if (const auto error = check_synchronous(stream)) return error;
    if (unsigned(kind) > 4) return cudaErrorInvalidMemcpyDirection;
    return !n ? cudaSuccess : !dst || !src ? cudaErrorInvalidValue : gpu_copy(dst, src, n, kind, stream);
}

cudaError_t copy2d(void* dst, size_t dpitch, const void* src, size_t spitch, size_t w, size_t h, cudaMemcpyKind kind,
                   const cudaStream_t* stream = nullptr) {
    if (const auto error = check_synchronous(stream)) return error;
    if (unsigned(kind) > 4) return cudaErrorInvalidMemcpyDirection;
    if (!w || !h) return cudaSuccess;
    if (h > 1 && (w > dpitch || w > spitch)) return cudaErrorInvalidPitchValue;
    CUDA_MEMCPY2D c{};
    set_src(c, src, nullptr, kind), set_dst(c, dst, nullptr, kind);
    c.srcPitch = spitch, c.dstPitch = dpitch, c.WidthInBytes = w, c.Height = h;
    return dst && src ? gpu_copy2d(c, stream) : cudaErrorInvalidValue;
}

cudaError_t fill(void* p, int value, size_t n, const cudaStream_t* stream = nullptr) {
    if (const auto error = check_synchronous(stream)) return error;
    return !n ? cudaSuccess : p ? gpu_fill2d(p, n, value, n, 1, stream) : cudaErrorInvalidValue;
}

cudaError_t fill3d(cudaPitchedPtr p, int value, cudaExtent e, const cudaStream_t* stream = nullptr) {
    if (const auto error = check_synchronous(stream)) return error;
    if (!e.width || !e.height || !e.depth) return cudaSuccess;
    if (!p.ptr || (e.width > p.pitch && (e.height > 1 || e.depth > 1))) return cudaErrorInvalidValue;
    size_t slice = p.pitch * (p.ysize ? p.ysize : e.height);
    for (size_t z = 0; z < e.depth; ++z)
        if (cudaError_t err = gpu_fill2d((char*)p.ptr + z * slice, p.pitch, value, e.width, e.height, stream))
            return err;
    return cudaSuccess;
}

cudaError_t copy3d(cudaArray* sa, cudaPitchedPtr sp, cudaPos spos, cudaArray* da, cudaPitchedPtr dp, cudaPos dpos,
                   cudaExtent e, cudaMemcpyKind kind, const cudaStream_t* stream = nullptr) {
    if (const auto error = check_synchronous(stream)) return error;
    if (!e.width || !e.height || !e.depth) return cudaSuccess;
    if ((sa && sp.ptr) || (da && dp.ptr)) return cudaErrorInvalidValue;
    if (sa || da) e.width *= (da ? da : sa)->elem;
    if ((!sa && !sp.ptr) || (!da && !dp.ptr)) return cudaErrorInvalidValue;
    CUDA_MEMCPY3D c{};
    set_src(c, sp.ptr, sa ? sa->real : nullptr, kind), set_dst(c, dp.ptr, da ? da->real : nullptr, kind);
    c.srcXInBytes = spos.x * (sa ? sa->elem : 1), c.srcY = spos.y, c.srcZ = spos.z;
    c.dstXInBytes = dpos.x * (da ? da->elem : 1), c.dstY = dpos.y, c.dstZ = dpos.z;
    if (!sa) c.srcPitch = sp.pitch, c.srcHeight = sp.ysize ? sp.ysize : e.height;
    if (!da) c.dstPitch = dp.pitch, c.dstHeight = dp.ysize ? dp.ysize : e.height;
    c.WidthInBytes = e.width, c.Height = e.height, c.Depth = e.depth;
    if (!stream) before_wait();
    return queued(stream ? GPU(cuMemcpy3DAsync_v2, &c, *stream) : GPU(cuMemcpy3D_v2, &c), stream);
}
cudaError_t copy_array(cudaArray* a, size_t w, size_t h, void* host, size_t hpitch, size_t width, size_t height,
                       bool to_array, cudaMemcpyKind kind, const cudaStream_t* stream = nullptr) {
    if (const auto error = check_synchronous(stream)) return error;
    if (!width || !height) return cudaSuccess;
    if (!a) return cudaErrorInvalidResourceHandle;
    if (!host || w + width > a->pitch || h + height > a->rows || (height > 1 && hpitch < width))
        return cudaErrorInvalidValue;
    CUDA_MEMCPY2D c{};
    c.WidthInBytes = width, c.Height = height;
    if (to_array) {
        set_src(c, host, nullptr, kind), set_dst(c, nullptr, a->real, kind);
        c.srcPitch = hpitch, c.dstXInBytes = w, c.dstY = h;
    } else {
        set_src(c, nullptr, a->real, kind), set_dst(c, host, nullptr, kind);
        c.dstPitch = hpitch, c.srcXInBytes = w, c.srcY = h;
    }
    return gpu_copy2d(c, stream);
}
cudaError_t copy_array_run(cudaArray* a, size_t w, size_t h, void* host, size_t n, bool to_array, cudaMemcpyKind kind) {
    if (const auto error = check_capture(CaptureUse::Work)) return error;
    if (!a) return cudaErrorInvalidResourceHandle;
    size_t at = h * a->pitch + w;
    if (!host || at + n > a->pitch * a->rows) return cudaErrorInvalidValue;
    for (size_t done = 0; done < n;) {
        const size_t x = (at + done) % a->pitch, width = std::min(a->pitch - x, n - done),
            rows = width == a->pitch ? (n - done) / width : 1;
        if (cudaError_t e = copy_array(a, x, (at + done) / a->pitch, (char*)host + done, width, width, rows,
                                       to_array, kind))
            return e;
        done += width * rows;
    }
    return cudaSuccess;
}

unsigned channel_count(const cudaChannelFormatDesc& format) {
    if (format.f == cudaChannelFormatKindFloat) {
        if (format.x != 16 && format.x != 32) return 0;
    } else {
        if (format.f != cudaChannelFormatKindSigned && format.f != cudaChannelFormatKindUnsigned) return 0;
        if (format.x != 8 && format.x != 16 && format.x != 32) return 0;
    }
    if (!format.y && !format.z && !format.w) return 1;
    if (format.y != format.x) return 0;
    if (!format.z && !format.w) return 2;
    return format.z == format.x && format.w == format.x ? 4 : 0;
}
cudaError_t validate_array_format(const cudaChannelFormatDesc& format) {
    if (format.f == cudaChannelFormatKindNV12) return cudaErrorInvalidValue;
    return channel_count(format) ? cudaSuccess : cudaErrorInvalidChannelDescriptor;
}

CUarray_format driver_format(const cudaChannelFormatDesc& d) {
    if (d.f == cudaChannelFormatKindNV12) return CU_AD_FORMAT_NV12;
    const int size = d.x == 8 ? 0 : d.x == 16 ? 1 : 2;
    if (d.f == cudaChannelFormatKindFloat) return d.x == 16 ? CU_AD_FORMAT_HALF : CU_AD_FORMAT_FLOAT;
    const bool with_sign = d.f == cudaChannelFormatKindSigned;
    return CUarray_format((with_sign ? CU_AD_FORMAT_SIGNED_INT8 : CU_AD_FORMAT_UNSIGNED_INT8) + size);
}
cudaChannelFormatDesc channel_desc(CUarray_format f, unsigned n) {
    if (f == CU_AD_FORMAT_NV12) return {8, 8, 8, 0, cudaChannelFormatKindNV12};
    int bits = f == CU_AD_FORMAT_UNSIGNED_INT8 || f == CU_AD_FORMAT_SIGNED_INT8 ? 8
        : f == CU_AD_FORMAT_UNSIGNED_INT16 || f == CU_AD_FORMAT_SIGNED_INT16 || f == CU_AD_FORMAT_HALF ? 16 : 32;
    cudaChannelFormatKind k = f >= CU_AD_FORMAT_HALF ? cudaChannelFormatKindFloat
        : f >= CU_AD_FORMAT_SIGNED_INT8              ? cudaChannelFormatKindSigned
                                                     : cudaChannelFormatKindUnsigned;
    return {bits, n > 1 ? bits : 0, n > 2 ? bits : 0, n > 3 ? bits : 0, k};
}
CUDA_ARRAY3D_DESCRIPTOR driver_array(const cudaChannelFormatDesc& d, cudaExtent e, unsigned flags) {
    const unsigned channels = d.f == cudaChannelFormatKindNV12 ? 1 : channel_count(d);
    return {e.width, e.height, e.depth, driver_format(d), channels, flags};
}
cudaError_t gpu_resource(const cudaResourceDesc& r, CUDA_RESOURCE_DESC& o) {
    memset(&o, 0, sizeof o);
    o.resType = CUresourcetype(r.resType), o.flags = r.flags;
    switch (r.resType) {
    case cudaResourceTypeArray:
        if (!r.res.array.array) return cudaErrorInvalidResourceHandle;
        o.res.array.hArray = r.res.array.array->real;
        break;
    case cudaResourceTypeMipmappedArray:
        if (!r.res.mipmap.mipmap) return cudaErrorInvalidResourceHandle;
        o.res.mipmap.hMipmappedArray = r.res.mipmap.mipmap->real;
        break;
    case cudaResourceTypeLinear:
        o.res.linear.devPtr = CUdeviceptr(r.res.linear.devPtr), o.res.linear.format = driver_format(r.res.linear.desc);
        o.res.linear.numChannels = channel_count(r.res.linear.desc);
        o.res.linear.sizeInBytes = r.res.linear.sizeInBytes;
        break;
    case cudaResourceTypePitch2D:
        o.res.pitch2D.devPtr = CUdeviceptr(r.res.pitch2D.devPtr);
        o.res.pitch2D.format = driver_format(r.res.pitch2D.desc);
        o.res.pitch2D.numChannels = channel_count(r.res.pitch2D.desc);
        o.res.pitch2D.width = r.res.pitch2D.width;
        o.res.pitch2D.height = r.res.pitch2D.height;
        o.res.pitch2D.pitchInBytes = r.res.pitch2D.pitchInBytes;
        break;
    default: return cudaErrorInvalidValue;
    }
    return cudaSuccess;
}

cudaError_t new_array(cudaArray_t* out, const cudaChannelFormatDesc& desc, cudaExtent e, unsigned flags) {
    *out = nullptr;
    unsigned bits = unsigned(desc.x + desc.y + desc.z + desc.w);
    if (!e.width || !bits || bits % 8) return cudaErrorInvalidValue;
    auto* a = new cudaArray;
    a->desc = desc, a->extent = e, a->flags = flags, a->elem = bits / 8;
    a->pitch = e.width * a->elem;
    a->rows = e.height ? e.height : 1, a->slices = e.depth ? e.depth : 1;
    CUDA_ARRAY3D_DESCRIPTOR d = driver_array(desc, e, flags);
    if (const cudaError_t error = GPU(cuArray3DCreate_v2, &a->real, &d)) return delete a, error;
    *out = a;
    return cudaSuccess;
}

bool device_ok(int d) { return d >= 0 && d < state().devices; }
constexpr int warp_size = 32;

}

#define DEVICE_ATTRIBUTES(X) \
    X(MaxThreadsPerBlock, maxThreadsPerBlock) \
    X(MaxBlockDimX, maxThreadsDim[0]) \
    X(MaxBlockDimY, maxThreadsDim[1]) \
    X(MaxBlockDimZ, maxThreadsDim[2]) \
    X(MaxGridDimX, maxGridSize[0]) \
    X(MaxGridDimY, maxGridSize[1]) \
    X(MaxGridDimZ, maxGridSize[2]) \
    X(MaxSharedMemoryPerBlock, sharedMemPerBlock) \
    X(MaxSharedMemoryPerBlockOptin, sharedMemPerBlockOptin) \
    X(TotalConstantMemory, totalConstMem) \
    X(WarpSize, warpSize) \
    X(MaxPitch, memPitch) \
    X(MaxRegistersPerBlock, regsPerBlock) \
    X(ClockRate, clockRate) \
    X(TextureAlignment, textureAlignment) \
    X(GpuOverlap, deviceOverlap) \
    X(MultiProcessorCount, multiProcessorCount) \
    X(KernelExecTimeout, kernelExecTimeoutEnabled) \
    X(Integrated, integrated) \
    X(CanMapHostMemory, canMapHostMemory) \
    X(ComputeMode, computeMode) \
    X(MaxTexture1DWidth, maxTexture1D) \
    X(MaxTexture2DWidth, maxTexture2D[0]) \
    X(MaxTexture2DHeight, maxTexture2D[1]) \
    X(MaxTexture3DWidth, maxTexture3D[0]) \
    X(MaxTexture3DHeight, maxTexture3D[1]) \
    X(MaxTexture3DDepth, maxTexture3D[2]) \
    X(MaxTexture2DLayeredWidth, maxTexture2DLayered[0]) \
    X(MaxTexture2DLayeredHeight, maxTexture2DLayered[1]) \
    X(MaxTexture2DLayeredLayers, maxTexture2DLayered[2]) \
    X(SurfaceAlignment, surfaceAlignment) \
    X(ConcurrentKernels, concurrentKernels) \
    X(EccEnabled, ECCEnabled) \
    X(PciBusId, pciBusID) \
    X(PciDeviceId, pciDeviceID) \
    X(TccDriver, tccDriver) \
    X(MemoryClockRate, memoryClockRate) \
    X(GlobalMemoryBusWidth, memoryBusWidth) \
    X(L2CacheSize, l2CacheSize) \
    X(MaxThreadsPerMultiProcessor, maxThreadsPerMultiProcessor) \
    X(AsyncEngineCount, asyncEngineCount) \
    X(UnifiedAddressing, unifiedAddressing) \
    X(MaxTexture1DLayeredWidth, maxTexture1DLayered[0]) \
    X(MaxTexture1DLayeredLayers, maxTexture1DLayered[1]) \
    X(PciDomainId, pciDomainID) \
    X(TexturePitchAlignment, texturePitchAlignment) \
    X(MaxTexture1DLinearWidth, maxTexture1DLinear) \
    X(MaxTexture2DLinearWidth, maxTexture2DLinear[0]) \
    X(MaxTexture2DLinearHeight, maxTexture2DLinear[1]) \
    X(MaxTexture2DLinearPitch, maxTexture2DLinear[2]) \
    X(ComputeCapabilityMajor, major) \
    X(ComputeCapabilityMinor, minor) \
    X(StreamPrioritiesSupported, streamPrioritiesSupported) \
    X(GlobalL1CacheSupported, globalL1CacheSupported) \
    X(LocalL1CacheSupported, localL1CacheSupported) \
    X(MaxSharedMemoryPerMultiprocessor, sharedMemPerMultiprocessor) \
    X(MaxRegistersPerMultiprocessor, regsPerMultiprocessor) \
    X(ManagedMemory, managedMemory) \
    X(IsMultiGpuBoard, isMultiGpuBoard) \
    X(MultiGpuBoardGroupID, multiGpuBoardGroupID) \
    X(HostNativeAtomicSupported, hostNativeAtomicSupported) \
    X(SingleToDoublePrecisionPerfRatio, singleToDoublePrecisionPerfRatio) \
    X(PageableMemoryAccess, pageableMemoryAccess) \
    X(ConcurrentManagedAccess, concurrentManagedAccess) \
    X(ComputePreemptionSupported, computePreemptionSupported) \
    X(CanUseHostPointerForRegisteredMem, canUseHostPointerForRegisteredMem) \
    X(CooperativeLaunch, cooperativeLaunch) \
    X(HostRegisterSupported, hostRegisterSupported) \
    X(MaxBlocksPerMultiprocessor, maxBlocksPerMultiProcessor) \
    X(MaxPersistingL2CacheSize, persistingL2CacheMaxSize) \
    X(MaxAccessPolicyWindowSize, accessPolicyMaxWindowSize) \
    X(ClusterLaunch, clusterLaunch) \
    X(MemoryPoolsSupported, memoryPoolsSupported) \
    X(MaxTexture1DMipmappedWidth, maxTexture1DMipmap) \
    X(MaxTexture2DMipmappedWidth, maxTexture2DMipmap[0]) \
    X(MaxTexture2DMipmappedHeight, maxTexture2DMipmap[1]) \
    X(MaxTexture2DGatherWidth, maxTexture2DGather[0]) \
    X(MaxTexture2DGatherHeight, maxTexture2DGather[1]) \
    X(MaxTexture3DWidthAlt, maxTexture3DAlt[0]) \
    X(MaxTexture3DHeightAlt, maxTexture3DAlt[1]) \
    X(MaxTexture3DDepthAlt, maxTexture3DAlt[2]) \
    X(MaxTextureCubemapWidth, maxTextureCubemap) \
    X(MaxTextureCubemapLayeredWidth, maxTextureCubemapLayered[0]) \
    X(MaxTextureCubemapLayeredLayers, maxTextureCubemapLayered[1]) \
    X(MaxSurface1DWidth, maxSurface1D) \
    X(MaxSurface2DWidth, maxSurface2D[0]) \
    X(MaxSurface2DHeight, maxSurface2D[1]) \
    X(MaxSurface3DWidth, maxSurface3D[0]) \
    X(MaxSurface3DHeight, maxSurface3D[1]) \
    X(MaxSurface3DDepth, maxSurface3D[2]) \
    X(MaxSurface1DLayeredWidth, maxSurface1DLayered[0]) \
    X(MaxSurface1DLayeredLayers, maxSurface1DLayered[1]) \
    X(MaxSurface2DLayeredWidth, maxSurface2DLayered[0]) \
    X(MaxSurface2DLayeredHeight, maxSurface2DLayered[1]) \
    X(MaxSurface2DLayeredLayers, maxSurface2DLayered[2]) \
    X(MaxSurfaceCubemapWidth, maxSurfaceCubemap) \
    X(MaxSurfaceCubemapLayeredWidth, maxSurfaceCubemapLayered[0]) \
    X(MaxSurfaceCubemapLayeredLayers, maxSurfaceCubemapLayered[1]) \
    X(CooperativeMultiDeviceLaunch, cooperativeMultiDeviceLaunch) \
    X(PageableMemoryAccessUsesHostPageTables, pageableMemoryAccessUsesHostPageTables) \
    X(DirectManagedMemAccessFromHost, directManagedMemAccessFromHost) \
    X(ReservedSharedMemoryPerBlock, reservedSharedMemPerBlock) \
    X(SparseCudaArraySupported, sparseCudaArraySupported) \
    X(HostRegisterReadOnlySupported, hostRegisterReadOnlySupported) \
    X(TimelineSemaphoreInteropSupported, timelineSemaphoreInteropSupported) \
    X(GPUDirectRDMASupported, gpuDirectRDMASupported) \
    X(GPUDirectRDMAFlushWritesOptions, gpuDirectRDMAFlushWritesOptions) \
    X(GPUDirectRDMAWritesOrdering, gpuDirectRDMAWritesOrdering) \
    X(MemoryPoolSupportedHandleTypes, memoryPoolSupportedHandleTypes) \
    X(DeferredMappingCudaArraySupported, deferredMappingCudaArraySupported) \
    X(IpcEventSupport, ipcEventSupported)

cudaError_t gpu_properties(cudaDeviceProp* p, int device) {
    cudaError_t e = DRIVER(cuDeviceGetName, p->name, int(sizeof p->name), device);
    if (!e) e = DRIVER(cuDeviceTotalMem_v2, &p->totalGlobalMem, device);
    if (!e) e = DRIVER(cuDeviceGetUuid_v2, &p->uuid, device);
    if (e) return e;
    auto get = [&](cudaDeviceAttr a) {
        int v = 0;
        return DRIVER(cuDeviceGetAttribute, &v, int(a), device) ? 0 : v;
    };
#define A(NAME, FIELD) p->FIELD = decltype(p->FIELD + 0)(get(cudaDevAttr##NAME));
    DEVICE_ATTRIBUTES(A)
#undef A
    p->unifiedFunctionPointers = get(cudaDeviceAttr(129));
    return cudaSuccess;
}

bool read_file(const char* path, string& text) {
    FILE* f = fopen(path, "rb");
    if (!f) return false;
    char buffer[65536];
    text.clear();
    for (size_t n; (n = fread(buffer, 1, sizeof buffer, f)) > 0;) text.append(buffer, n);
    fclose(f);
    return true;
}

extern "C" {

cudaError_t cudaGetLastError(void) {
    cudaError_t e = last_error;
    last_error = cudaSuccess;
    return e;
}
cudaError_t cudaPeekAtLastError(void) { return last_error; }
void __ftl_cuda_restore_error(cudaError_t error) { last_error = error; }
const char* cudaGetErrorName(cudaError_t error) {
    switch (int(error)) {
    case 0: return "cudaSuccess";
#define X(N, V, S) \
    case V: return "cudaError" #N;
        __FTL_CUDA_ERRORS(X)
#undef X
    }
    return "unrecognized error code";
}
const char* cudaGetErrorString(cudaError_t error) {
    switch (int(error)) {
    case 0: return "the call succeeded";
#define X(N, V, S) \
    case V: return S;
        __FTL_CUDA_ERRORS(X)
#undef X
    }
    return "unrecognized error code";
}

cudaError_t cudaGetDeviceCount(int* count) {
    if (!count) return fail(cudaErrorInvalidValue);
    *count = state().devices;
    return *count ? cudaSuccess : fail(cudaErrorNoDevice);
}
cudaError_t cudaGetDevice(int* device) {
    if (!device) return fail(cudaErrorInvalidValue);
    if (!state().devices) return fail(cudaErrorNoDevice);
    *device = current_device;
    return cudaSuccess;
}
cudaError_t cudaSetDevice(int device) {
    if (!device_ok(device)) return fail(state().devices ? cudaErrorInvalidDevice : cudaErrorNoDevice);
    current_device = device;
    return fail(in_runtime([&] { return retain_primary(device, &context); }));
}
static cudaError_t set_device_flags(int device, unsigned flags) {
    if (flags & ~unsigned(cudaDeviceMask)) return cudaErrorInvalidValue;
    return DRIVER(cuDevicePrimaryCtxSetFlags_v2, device, flags);
}
cudaError_t cudaInitDevice(int device, unsigned int device_flags, unsigned int flags) {
    if (!device_ok(device)) return fail(cudaErrorInvalidDevice);
    if (flags & cudaInitDeviceFlagsAreValid)
        if (const cudaError_t e = set_device_flags(device, device_flags)) return fail(e);
    void* made = nullptr;
    return fail(retain_primary(device, &made));
}
cudaError_t cudaGetDeviceProperties_v2(struct cudaDeviceProp* p, int device) {
    if (!p) return fail(cudaErrorInvalidValue);
    if (!device_ok(device)) return fail(cudaErrorInvalidDevice);
    memset(p, 0, sizeof *p);
    return fail(gpu_properties(p, device));
}
cudaError_t cudaDeviceGetTexture1DLinearMaxWidth(size_t* width, const struct cudaChannelFormatDesc* format,
                                                 int device) {
    if (!width || !format) return fail(cudaErrorInvalidValue);
    if (!device_ok(device)) return fail(cudaErrorInvalidDevice);
    const unsigned channels = channel_count(*format);
    if (!channels) return fail(cudaErrorInvalidChannelDescriptor);
    return fail(DRIVER(cuDeviceGetTexture1DLinearMaxWidth, width, driver_format(*format), channels, device));
}
cudaError_t cudaDeviceGetAttribute(int* value, enum cudaDeviceAttr attr, int device) {
    if (!value) return fail(cudaErrorInvalidValue);
    return fail(device_ok(device) ? DRIVER(cuDeviceGetAttribute, value, int(attr), device) : cudaErrorInvalidDevice);
}
cudaError_t cudaChooseDevice(int* device, const struct cudaDeviceProp* wanted) {
    if (!device || !wanted) return fail(cudaErrorInvalidValue);
    if (!state().devices) return fail(cudaErrorNoDevice);
    *device = 0;
    return cudaSuccess;
}
cudaError_t cudaDeviceSynchronize(void) {
    if (on_callback_thread) return fail(cudaErrorNotPermitted);
    if (const auto error = check_capture(CaptureUse::Device)) return error;
    return fail(wait_for_all());
}
static bool plain_scratch = false;
static cudaMemPool_t scratch_pool() {
    cudaMemPool_t& pool = gpu()->scratch[current_device];
    if (cudaMemPool_t p = __atomic_load_n(&pool, __ATOMIC_ACQUIRE)) return p;
    Guard guard(state().lock);
    if (pool) return pool;
    cudaMemPoolProps props{};
    props.allocType = cudaMemAllocationTypePinned;
    props.location.type = cudaMemLocationTypeDevice;
    props.location.id = current_device;
    cudaMemPool_t p = nullptr;
    if (in_driver([&] { return DRIVER(cuMemPoolCreate, &p, &props); })) return nullptr;
    size_t capacity = 0;
    in_driver([&] { return DRIVER(cuDeviceTotalMem_v2, &capacity, current_device); });
    unsigned long long keep = std::clamp<size_t>(capacity / 64, 256ull << 20, 2ull << 30);
    in_driver([&] { return DRIVER(cuMemPoolSetAttribute, p, int(cudaMemPoolAttrReleaseThreshold), &keep); });
    __atomic_store_n(&pool, p, __ATOMIC_RELEASE);
    return p;
}
cudaError_t __ftl_cuda_scratch(void** p, size_t size, cudaStream_t s) {
    *p = nullptr;
    if (!plain_scratch && !in_runtime([&] {
            cudaMemPool_t pool = context == gpu()->primary[current_device] ? scratch_pool() : nullptr;
            if (pool && !DRIVER(cuMemAllocFromPoolAsync, p, size, pool, s)) return cudaSuccess;
            return DRIVER(cuMemAllocAsync, p, size, s);
        })) return cudaSuccess;
    plain_scratch = true;
    return fail(GPU(cuMemAlloc_v2, p, size));
}
cudaError_t __ftl_cuda_scratch_free(void* p, cudaStream_t s) {
    if (!p) return cudaSuccess;
    if (!plain_scratch) return fail(GPU(cuMemFreeAsync, p, s));
    cudaStreamSynchronize(s);
    return fail(GPU(cuMemFree_v2, p));
}
unsigned long __ftl_cuda_library(const char* library, const char* name, void** function) {
    const char* why = "there is no GPU";
    if (state().devices) {
        if (gpu()->prints) flush_program();
        cudaError_t e = in_runtime(place_managed);
        own_waits_only = true;
        const GivesWork work;
        if (e) why = cudaGetErrorString(e);
        else if (!__atomic_load_n(function, __ATOMIC_ACQUIRE)) {
            NoSignals quiet;
            void* l = hostdl::open(library);
            __atomic_store_n(function, l ? hostdl::symbol(l, name) : nullptr, __ATOMIC_RELEASE);
            why = l ? "the library does not have it" : hostdl::error();
        }
        if (!e && *function) return hostdl::thread_pointer();
    }
    fprintf(stderr, "ftlc: cannot call %s of %s: %s\n", name, library, why);
    fprintf(stderr, "%s\n",
            state().devices ? "Set LD_LIBRARY_PATH to the folder of NVIDIA's libraries." : "NVIDIA's libraries need a GPU.");
    _exit(127);
}
void __ftl_cuda_host_sync(void) {
    if (!state().devices) return;
    if (context && waited_here.context == context
        && waited_here.given == __atomic_load_n(&__ftl_cuda_work.given, __ATOMIC_SEQ_CST))
        return;
    cudaDeviceSynchronize();
}
void __ftl_cuda_other_contexts_sync(void) {
    see_resets();
    void* const here = context;
    std::erase_if(used_contexts, [&](void* used) {
        if (used == here) return false;
        if (unsigned version; DRIVER(cuCtxGetApiVersion, used, &version)) return true;
        context = used;
        before_wait(), waited(wait_for_context());
        return false;
    });
    context = here;
    if (here) bind_context();
}
void* __ftl_cuda_managed(void** at, const void* start) {
    Guard g(state().lock);
    void* p = nullptr;
    size_t size = 0;
    if (!find_symbol(start, &p, &size)) {
        fprintf(stderr, "ftlc: a __managed__ variable has no memory on this device\n");
        _exit(127);
    }
    return *at = p;
}
static cudaError_t reset_device(int device) {
    if (on_callback_thread) return cudaErrorNotPermitted;
    Guard guard(state().lock);
    Gpu& g = *gpu();
    hold_active_primary(device);
    cudaError_t e = DRIVER(cuDevicePrimaryCtxReset_v2, device);
    if (g.primary[device]) DRIVER(cuDevicePrimaryCtxRelease_v2, device);
    g.ended.push_back(std::exchange(g.primary[device], nullptr));
    g.resets = g.ended.size();
    forget_context(g.ended.back());
    g.scratch[device] = nullptr;
    see_resets();
    return e;
}
cudaError_t cudaDeviceReset(void) { return fail(reset_device(current_device)); }
cudaError_t cudaDeviceSetLimit(enum cudaLimit limit, size_t value) {
    return fail(GPU(cuCtxSetLimit, int(limit), value));
}
cudaError_t cudaDeviceGetLimit(size_t* value, enum cudaLimit limit) {
    return fail(value ? GPU(cuCtxGetLimit, value, int(limit)) : cudaErrorInvalidValue);
}
cudaError_t cudaDeviceGetCacheConfig(enum cudaFuncCache* config) {
    if (!config) return fail(cudaErrorInvalidValue);
    *config = state().cache;
    return cudaSuccess;
}
cudaError_t cudaDeviceSetCacheConfig(enum cudaFuncCache config) {
    if (unsigned(config) > cudaFuncCachePreferEqual) return fail(cudaErrorInvalidValue);
    state().cache = config;
    return cudaSuccess;
}
cudaError_t cudaDeviceGetPCIBusId(char* id, int len, int device) {
    if (!id || len < 13) return fail(cudaErrorInvalidValue);
    if (!device_ok(device)) return fail(cudaErrorInvalidDevice);
    return fail(DRIVER(cuDeviceGetPCIBusId, id, len, device));
}
cudaError_t cudaDeviceGetByPCIBusId(int* device, const char* id) {
    if (!device || !id) return fail(cudaErrorInvalidValue);
    return fail(DRIVER(cuDeviceGetByPCIBusId, device, id));
}
cudaError_t cudaSetValidDevices(int*, int) { return cudaSuccess; }
cudaError_t cudaSetDeviceFlags(unsigned int flags) {
    const cudaError_t e = set_device_flags(current_device, flags);
    return e ? fail(e) : cudaSetDevice(current_device);
}
cudaError_t cudaGetDeviceFlags(unsigned int* flags) {
    if (!flags) return fail(cudaErrorInvalidValue);
    int active;
    *flags = 0;
    const cudaError_t e = DRIVER(cuDevicePrimaryCtxGetState, current_device, flags, &active);
    *flags |= cudaDeviceMapHost;
    return fail(e);
}
cudaError_t cudaDeviceCanAccessPeer(int* can, int device, int peer) {
    if (!can) return fail(cudaErrorInvalidValue);
    if (!device_ok(device) || !device_ok(peer)) return fail(cudaErrorInvalidDevice);
    return fail(DRIVER(cuDeviceCanAccessPeer, can, device, peer));
}
cudaError_t cudaDeviceGetP2PAttribute(int* v, enum cudaDeviceP2PAttr attr, int a, int b) {
    if (!v || a == b) return fail(cudaErrorInvalidValue);
    if (!device_ok(a) || !device_ok(b)) return fail(cudaErrorInvalidDevice);
    return fail(DRIVER(cuDeviceGetP2PAttribute, v, int(attr), a, b));
}
cudaError_t cudaStreamSetAttribute(cudaStream_t stream, enum cudaStreamAttrID attribute,
                                   const union cudaStreamAttrValue* value) {
    if (!value) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuStreamSetAttribute, stream, int(attribute), value));
}
cudaError_t cudaStreamGetAttribute(cudaStream_t stream, enum cudaStreamAttrID attribute,
                                   union cudaStreamAttrValue* value) {
    if (!value) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuStreamGetAttribute, stream, int(attribute), value));
}
struct IpcWords {
    long w[8];
};
#define IPC_CALL(NAME, OUT, FLAGS, H) \
    GPU(NAME, OUT, FLAGS, 0, 0, 0, 0, (H).w[0], (H).w[1], (H).w[2], (H).w[3], (H).w[4], (H).w[5], (H).w[6], (H).w[7])
cudaError_t cudaIpcGetMemHandle(cudaIpcMemHandle_t* h, void* p) {
    if (!h) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuIpcGetMemHandle, h, p));
}
cudaError_t cudaIpcOpenMemHandle(void** p, cudaIpcMemHandle_t h, unsigned int flags) {
    const IpcWords w = __builtin_bit_cast(IpcWords, h);
    return fail(IPC_CALL(cuIpcOpenMemHandle_v2, p, flags, w));
}
cudaError_t cudaIpcCloseMemHandle(void* p) {
    return fail(GPU(cuIpcCloseMemHandle, p));
}
cudaError_t cudaIpcGetEventHandle(cudaIpcEventHandle_t* h, cudaEvent_t e) {
    if (!h) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuIpcGetEventHandle, h, e));
}
cudaError_t cudaIpcOpenEventHandle(cudaEvent_t* e, cudaIpcEventHandle_t h) {
    const IpcWords w = __builtin_bit_cast(IpcWords, h);
    return fail(IPC_CALL(cuIpcOpenEventHandle, e, 0, w));
}
#undef IPC_CALL
cudaError_t cudaMemPoolSetAccess(cudaMemPool_t pool, const struct cudaMemAccessDesc* d, size_t n) {
    if (!pool || (n && !d)) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemPoolSetAccess, pool, d, n));
}
cudaError_t cudaMemPoolGetAccess(enum cudaMemAccessFlags* f, cudaMemPool_t pool, struct cudaMemLocation* l) {
    if (!f || !pool || !l) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemPoolGetAccess, f, pool, l));
}
cudaError_t cudaMemPoolExportToShareableHandle(void* h, cudaMemPool_t pool, enum cudaMemAllocationHandleType type,
                                               unsigned int flags) {
    return fail(GPU(cuMemPoolExportToShareableHandle, h, pool, int(type), (unsigned long long)flags));
}
cudaError_t cudaMemPoolImportFromShareableHandle(cudaMemPool_t* pool, void* h, enum cudaMemAllocationHandleType type,
                                                 unsigned int flags) {
    return fail(GPU(cuMemPoolImportFromShareableHandle, pool, h, int(type), (unsigned long long)flags));
}
cudaError_t cudaMemPoolExportPointer(struct cudaMemPoolPtrExportData* d, void* p) {
    return fail(GPU(cuMemPoolExportPointer, d, p));
}
cudaError_t cudaMemPoolImportPointer(void** p, cudaMemPool_t pool, struct cudaMemPoolPtrExportData* d) {
    return fail(GPU(cuMemPoolImportPointer, p, pool, d));
}
static cudaError_t gpu_peer(int peer, bool enable) {
    if (!device_ok(peer)) return cudaErrorInvalidDevice;
    return in_runtime([&] {
        void* other = nullptr;
        if (cudaError_t e = retain_primary(peer, &other)) return e;
        return enable ? DRIVER(cuCtxEnablePeerAccess, other, 0) : DRIVER(cuCtxDisablePeerAccess, other);
    });
}
cudaError_t cudaDeviceEnablePeerAccess(int peer, unsigned int) {
    return fail(gpu_peer(peer, true));
}
cudaError_t cudaDeviceDisablePeerAccess(int peer) {
    return fail(gpu_peer(peer, false));
}
cudaError_t cudaDeviceGetDefaultMemPool(cudaMemPool_t* pool, int device) {
    return fail(GPU(cuDeviceGetDefaultMemPool, pool, device));
}
cudaError_t cudaDeviceGetMemPool(cudaMemPool_t* pool, int device) {
    return fail(GPU(cuDeviceGetMemPool, pool, device));
}
cudaError_t cudaDeviceSetMemPool(int device, cudaMemPool_t pool) {
    return fail(GPU(cuDeviceSetMemPool, device, pool));
}
cudaError_t cudaDeviceFlushGPUDirectRDMAWrites(int target, int scope) {
    if (target != cudaFlushGPUDirectRDMAWritesTargetCurrentDevice
        || (scope != cudaFlushGPUDirectRDMAWritesToOwner && scope != cudaFlushGPUDirectRDMAWritesToAllDevices))
        return fail(cudaErrorInvalidValue);
    return fail(GPU(cuFlushGPUDirectRDMAWrites, target, scope));
}
cudaError_t cudaDriverGetVersion(int* v) {
    if (!v) return fail(cudaErrorInvalidValue);
    if (!gpu()->version) return fail(cudaErrorNoDevice);
    *v = gpu()->version;
    return cudaSuccess;
}
cudaError_t cudaRuntimeGetVersion(int* v) {
    if (!v) return fail(cudaErrorInvalidValue);
    *v = CUDART_VERSION;
    return cudaSuccess;
}

cudaError_t cudaStreamCreateWithPriority(cudaStream_t* stream, unsigned int flags, int priority) {
    if (!stream || flags > 1) return fail(cudaErrorInvalidValue);
    return fail(priority ? GPU(cuStreamCreateWithPriority, stream, flags, priority)
                : GPU(cuStreamCreate, stream, flags));
}
cudaError_t cudaStreamCreateWithFlags(cudaStream_t* stream, unsigned int flags) {
    return cudaStreamCreateWithPriority(stream, flags, 0);
}
cudaError_t cudaStreamCreate(cudaStream_t* stream) { return cudaStreamCreateWithPriority(stream, 0, 0); }
cudaError_t cudaStreamGetPriority(cudaStream_t s, int* priority) {
    if (!priority) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuStreamGetPriority, s, priority));
}
cudaError_t cudaStreamGetFlags(cudaStream_t s, unsigned int* flags) {
    if (!flags) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuStreamGetFlags, s, flags));
}
cudaError_t cudaStreamGetId(cudaStream_t s, unsigned long long* id) {
    if (!id) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuStreamGetId, s, id));
}
cudaError_t cudaStreamGetDevice(cudaStream_t s, int* device) {
    if (!device) return fail(cudaErrorInvalidValue);
    *device = current_device;
    if (!real_stream(s)) return cudaSuccess;
    CUcontext context;
    if (const cudaError_t error = GPU(cuStreamGetCtx, s, &context)) return fail(error);
    if (const cudaError_t error = GPU(cuCtxPushCurrent_v2, context)) return fail(error);
    const cudaError_t error = GPU(cuCtxGetDevice, device);
    GPU(cuCtxPopCurrent_v2, &context);
    return fail(error);
}
cudaError_t cudaDeviceGetStreamPriorityRange(int* least, int* greatest) {
    return fail(GPU(cuCtxGetStreamPriorityRange, least, greatest));
}
cudaError_t cudaStreamDestroy(cudaStream_t s) {
    if (!real_stream(s)) return fail(cudaErrorInvalidResourceHandle);
    {
        Guard guard(state().lock);
        captures.erase(s);
        capturing = !captures.empty();
    }
    return fail(GPU(cuStreamDestroy_v2, s));
}
static Operation event_operation(cudaGraphNodeType type, cudaEvent_t event) {
    if (type == cudaGraphNodeTypeEventRecord) return [=](cudaStream_t s) { return cudaEventRecord(event, s); };
    return [=](cudaStream_t s) { return cudaStreamWaitEvent(s, event, 0); };
}
static cudaGraphNode* captured_event(cudaStream_t s, cudaGraphNodeType type, cudaEvent_t event) {
    cudaGraphNode* node = captured(s, type, event_operation(type, event));
    if (node) node->given.eventRecord.event = event;
    return node;
}
cudaError_t cudaStreamWaitEvent(cudaStream_t s, cudaEvent_t event, unsigned int flags) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (flags & ~unsigned(cudaEventWaitExternal)) return fail(cudaErrorInvalidValue);
    if (flags && event && captured_event(s, cudaGraphNodeTypeWaitEvent, event)) return cudaSuccess;
    if (!flags && capturing.load(std::memory_order_acquire)) {
        Guard guard(state().lock);
        if (auto it = capture_events.find(event); it != capture_events.end()) {
            const Capture& from = it->second;
            auto [pos, joined] = captures.try_emplace(s, from);
            Capture& c = pos->second;
            if (c.graph != from.graph) return fail(cudaErrorStreamCaptureMerge);
            if (joined) {
                unsigned flags;
                if (const auto error = cudaStreamGetFlags(s, &flags)) return error;
                c.blocking = !(flags & cudaStreamNonBlocking);
            } else c.join(from.after.data(), from.after.size());
            return cudaSuccess;
        }
    }
    return fail(event ? GPU(cuStreamWaitEvent, s, event, 0) : cudaErrorInvalidResourceHandle);
}
void* __ftl_cuda_callbacks(void*) {
    on_callback_thread = true;
    std::unique_lock guard(callbacks.lock);
    for (;;) {
        callbacks.changed.wait(guard, [] { return callbacks.first != nullptr; });
        HostCallback* call = callbacks.first;
        guard.unlock();
        call->objects.clear();
        if (call->host) call_program(call->host, call->data);
        else if (call->callback) call_program(call->callback, call->stream, call->status, call->data);
        guard.lock();
        *call->finished = true;
        callbacks.first = call->next;
        if (!callbacks.first) callbacks.last = nullptr;
        delete call;
        callbacks.changed.notify_all();
    }
}
static cudaError_t enqueue_callback(cudaStream_t stream, cudaHostFn_t host, cudaStreamCallback_t callback, void* data,
                                    std::vector<std::shared_ptr<GraphReference>> objects = {}) {
    if (!state().devices) return fail(cudaErrorNoDevice);
    {
        std::lock_guard guard(callbacks.lock);
        if (!callbacks.started) {
#ifdef FTLC_CUDA_IMAGE
            __ftl_call_out(__ftl_image->call, cudaimage::StartCallbacks, &callbacks.started, 0, 0, 0);
#else
            callbacks.started = cudaimage::start_callbacks();
#endif
            if (!callbacks.started) return fail(cudaErrorMemoryAllocation);
        }
    }
    const GivesWork work;
    auto* call = new HostCallback{stream, host, callback, data, std::move(objects)};
    const auto address = __ftl_callback_address(!callback);
    const cudaError_t error = !callback ? GPU(cuLaunchHostFunc, stream, address, call)
        : GPU(cuStreamAddCallback, stream, address, call, 0);
    if (error) delete call;
    return fail(error);
}
cudaError_t cudaStreamAddCallback(cudaStream_t s, cudaStreamCallback_t callback, void* data, unsigned int flags) {
    if (!callback || flags) return fail(cudaErrorInvalidValue);
    if (const auto error = check_capture(CaptureUse::Callback, s)) return error;
    return enqueue_callback(s, nullptr, callback, data);
}
cudaError_t cudaLaunchHostFunc(cudaStream_t s, cudaHostFn_t fn, void* data) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (!fn) return fail(cudaErrorInvalidValue);
    if (auto* node = captured(s, cudaGraphNodeTypeHost, [=](cudaStream_t on) {
            return cudaLaunchHostFunc(on, fn, data);
        })) {
        node->given.host = {fn, data};
        return cudaSuccess;
    }
    return enqueue_callback(s, fn, nullptr, data);
}
static cudaError_t gpu_wait_stream(cudaStream_t s) {
    before_wait();
    return waited(GPU(cuStreamSynchronize, s));
}
static cudaError_t gpu_ask(cudaError_t e) { return e == cudaErrorNotReady ? e : fail(e ? e : waited(e)); }
cudaError_t cudaStreamSynchronize(cudaStream_t s) {
    if (on_callback_thread) return fail(cudaErrorNotPermitted);
    if (const auto error = check_capture(CaptureUse::Stream, s)) return error;
    return fail(gpu_wait_stream(s));
}
cudaError_t cudaStreamQuery(cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Stream, s)) return error;
    return gpu_ask(GPU(cuStreamQuery, s));
}
cudaError_t cudaStreamAttachMemAsync(cudaStream_t, void*, size_t, unsigned int) { return cudaSuccess; }
cudaError_t cudaCtxResetPersistingL2Cache(void) { return cudaSuccess; }
cudaError_t cudaProfilerStart(void) { return fail(GPU(cuProfilerStart)); }
cudaError_t cudaProfilerStop(void) { return fail(GPU(cuProfilerStop)); }

cudaError_t cudaEventCreateWithFlags(cudaEvent_t* event, unsigned int flags) {
    if (!event || flags > 7) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuEventCreate, event, flags));
}
cudaError_t cudaEventCreate(cudaEvent_t* event) { return cudaEventCreateWithFlags(event, 0); }
cudaError_t cudaEventRecordWithFlags(cudaEvent_t event, cudaStream_t s, unsigned int flags) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (flags & ~unsigned(cudaEventRecordExternal)) return fail(cudaErrorInvalidValue);
    if (!event) return fail(cudaErrorInvalidResourceHandle);
    if (flags && captured_event(s, cudaGraphNodeTypeEventRecord, event)) return cudaSuccess;
    if (in_capture(s)) {
        Guard guard(state().lock);
        capture_events.insert_or_assign(event, captures.at(s));
        return cudaSuccess;
    }
    forget_event(event);
    return fail(GPU(cuEventRecord, event, s));
}
cudaError_t cudaEventRecord(cudaEvent_t event, cudaStream_t stream) {
    return cudaEventRecordWithFlags(event, stream, 0);
}
cudaError_t cudaEventQuery(cudaEvent_t event) {
    if (const auto error = check_capture(CaptureUse::Event, nullptr, event)) return error;
    return event ? gpu_ask(in_driver([&] { return DRIVER(cuEventQuery, event); })) : fail(cudaErrorInvalidResourceHandle);
}
cudaError_t cudaEventSynchronize(cudaEvent_t event) {
    if (on_callback_thread) return fail(cudaErrorNotPermitted);
    if (const auto error = check_capture(CaptureUse::Event, nullptr, event)) return error;
    if (!event) return fail(cudaErrorInvalidResourceHandle);
    before_wait();
    return fail(waited(GPU(cuEventSynchronize, event)));
}
cudaError_t cudaEventDestroy(cudaEvent_t event) {
    if (!event) return fail(cudaErrorInvalidResourceHandle);
    forget_event(event);
    return fail(GPU(cuEventDestroy_v2, event));
}
cudaError_t cudaEventElapsedTime(float* ms, cudaEvent_t a, cudaEvent_t b) {
    if (!ms) return fail(cudaErrorInvalidValue);
    return a && b ? gpu_ask(GPU(cuEventElapsedTime, ms, a, b)) : fail(cudaErrorInvalidResourceHandle);
}

unsigned __cudaPushCallConfiguration(dim3 grid, dim3 block, size_t shared, cudaStream_t stream) {
    configs.push_back({grid, block, shared, stream});
    return 0;
}
void __ftl_cuda_default_stream(int per_thread) { per_thread_stream = per_thread; }
void __ftl_cuda_launch(const void* func, void** args) {
    if (configs.empty()) {
        fprintf(stderr, "ftlc: a kernel was called without <<<grid, block>>> and did not run\n");
        fail(cudaErrorMissingConfiguration);
        return;
    }
    Config c = configs.back();
    configs.pop_back();
    fail(launch(func, c.grid, c.block, args, c.shared, c.stream));
}
cudaError_t cudaLaunchKernel(const void* func, dim3 grid, dim3 block, void** args, size_t shared, cudaStream_t stream) {
    if (library_kernel(func)) {
        if (in_capture(stream)) return fail(cudaErrorStreamCaptureUnsupported);
        CUfunction function;
        if (const cudaError_t error = cudaGetFuncBySymbol(&function, func)) return error;
        const GivesWork work;
        if (cooperative && (!attributes || attributes->empty()))
            return fail(GPU(cuLaunchCooperativeKernel, function, grid.x, grid.y, grid.z, block.x, block.y, block.z,
                            unsigned(shared), stream, args));
        const CUlaunchConfig config = {grid.x, grid.y, grid.z, block.x, block.y, block.z, unsigned(shared),
                                       stream_of(stream),
                                       attributes ? const_cast<CUlaunchAttribute*>(attributes->data()) : nullptr,
                                       attributes ? unsigned(attributes->size()) : 0};
        return fail(GPU(cuLaunchKernelEx, &config, function, args, nullptr));
    }
    return fail(launch(func, grid, block, args, shared, stream));
}
cudaError_t cudaLaunchKernelExC(const cudaLaunchConfig_t* c, const void* func, void** args) {
    if (!c) return fail(cudaErrorInvalidValue);
    static_assert(sizeof(cudaLaunchAttribute) == sizeof(CUlaunchAttribute));
    std::vector<CUlaunchAttribute> list;
    bool whole_grid = false;
    for (unsigned i = 0; i < c->numAttrs; ++i) {
        const CUlaunchAttribute a = __builtin_bit_cast(CUlaunchAttribute, c->attrs[i]);
        if (a.id == CU_LAUNCH_ATTRIBUTE_IGNORE) continue;
        whole_grid |= a.id == CU_LAUNCH_ATTRIBUTE_COOPERATIVE && a.value.cooperative;
        list.push_back(a);
    }
    attributes = &list, cooperative = whole_grid;
    const cudaError_t e = cudaLaunchKernel(func, c->gridDim, c->blockDim, args, c->dynamicSmemBytes, c->stream);
    attributes = nullptr, cooperative = false;
    return fail(e);
}
template <class F> cudaError_t about_clusters(int* n, const void* func, const cudaLaunchConfig_t* c, F ask) {
    if (!n || !c) return fail(cudaErrorInvalidValue);
    std::vector<CUlaunchAttribute> list;
    for (unsigned i = 0; i < c->numAttrs; ++i) list.push_back(__builtin_bit_cast(CUlaunchAttribute, c->attrs[i]));
    void* f = nullptr;
    if (cudaError_t e = gpu_function(func, &f)) return fail(e);
    const dim3 g = c->gridDim, b = c->blockDim;
    const CUlaunchConfig d = {g.x, g.y, g.z, b.x, b.y, b.z, unsigned(c->dynamicSmemBytes), stream_of(c->stream),
                              list.data(), unsigned(list.size())};
    return fail(ask(f, &d));
}
cudaError_t cudaOccupancyMaxPotentialClusterSize(int* n, const void* func, const cudaLaunchConfig_t* c) {
    return about_clusters(n, func, c, [&](void* f, const CUlaunchConfig* d) {
        return GPU(cuOccupancyMaxPotentialClusterSize, n, f, d);
    });
}
cudaError_t cudaOccupancyMaxActiveClusters(int* n, const void* func, const cudaLaunchConfig_t* c) {
    return about_clusters(n, func, c, [&](void* f, const CUlaunchConfig* d) {
        return GPU(cuOccupancyMaxActiveClusters, n, f, d);
    });
}
cudaError_t cudaLaunchCooperativeKernel(const void* func, dim3 grid, dim3 block, void** args, size_t shared,
                                        cudaStream_t stream) {
    cooperative = true;
    cudaError_t e = cudaLaunchKernel(func, grid, block, args, shared, stream);
    cooperative = false;
    return fail(e);
}
cudaError_t cudaFuncSetCacheConfig(const void*, enum cudaFuncCache) { return cudaSuccess; }
cudaError_t cudaFuncSetAttribute(const void* func, enum cudaFuncAttribute a, int value) {
    Guard g(state().lock);
    if (cudaError_t e = load_module()) return fail(e);
    if (!state().kernels.contains(func)) return fail(cudaErrorInvalidDeviceFunction);
    void* f = nullptr;
    if (cudaError_t e = gpu_function(func, &f)) return fail(e);
    const int attribute = a == cudaFuncAttributeSharedMemoryMode ? int(CU_FUNC_ATTRIBUTE_SHARED_MEMORY_MODE) : int(a);
    std::map<std::pair<void*, int>, int>& known = gpu()->attributes;
    if (auto it = known.find({f, attribute}); it != known.end() && it->second == value) return cudaSuccess;
    if (cudaError_t e = GPU(cuFuncSetAttribute, f, attribute, value)) return fail(e);
    known[{f, attribute}] = value;
    return cudaSuccess;
}
static cudaError_t gpu_attributes(const void* func, struct cudaFuncAttributes* attr) {
    void* f = nullptr;
    if (cudaError_t e = gpu_function(func, &f)) return e;
    int v[7] = {};
    for (int i = 0; i < 7; ++i)
        if (cudaError_t e = GPU(cuFuncGetAttribute, &v[i], i, f)) return e;
    attr->maxThreadsPerBlock = v[0], attr->sharedSizeBytes = size_t(v[1]), attr->constSizeBytes = size_t(v[2]);
    attr->localSizeBytes = size_t(v[3]), attr->numRegs = v[4], attr->ptxVersion = v[5], attr->binaryVersion = v[6];
    attr->maxDynamicSharedSizeBytes = int(default_shared) - v[1];
    int* const more[] = {&attr->cacheModeCA, &attr->maxDynamicSharedSizeBytes, &attr->preferredShmemCarveout,
                         &attr->clusterDimMustBeSet, &attr->requiredClusterWidth, &attr->requiredClusterHeight,
                         &attr->requiredClusterDepth};
    for (int i = 0; i < 7; ++i)
        if (int x; !GPU(cuFuncGetAttribute, &x, int(CU_FUNC_ATTRIBUTE_CACHE_MODE_CA) + i, f))
            *more[i] = x;
    return cudaSuccess;
}
cudaError_t cudaFuncGetAttributes(struct cudaFuncAttributes* attr, const void* func) {
    if (!attr) return fail(cudaErrorInvalidValue);
    Guard g(state().lock);
    if (cudaError_t e = load_module()) return fail(e);
    if (!state().kernels.contains(func) && !library_kernel(func)) return fail(cudaErrorInvalidResourceHandle);
    memset(attr, 0, sizeof *attr);
    return fail(gpu_attributes(func, attr));
}

template <class F> static cudaError_t best_block(int* grid, int* block, size_t (*to_size)(int), size_t shared,
                                                 int limit, int most, F resident) {
    if (!grid || !block) return cudaErrorInvalidValue;
    int processors = 0, full = 0;
    if (cudaError_t e = cudaDeviceGetAttribute(&processors, cudaDevAttrMultiProcessorCount, current_device)) return e;
    if (cudaError_t e = cudaDeviceGetAttribute(&full, cudaDevAttrMaxThreadsPerMultiProcessor, current_device)) return e;
    if (!limit || limit > most) limit = most;
    int best = 0, best_grid = 0, best_size = 0;
    for (int size = limit; size > 0 && best < full; size = (size - 1) / warp_size * warp_size) {
        int n = 0;
        if (cudaError_t e = resident(&n, size, to_size ? call_program(to_size, size) : shared)) return e;
        if (n * size > best) best = n * size, best_size = size, best_grid = n * processors;
    }
    *grid = best_grid, *block = best_size;
    return cudaSuccess;
}
cudaError_t cudaOccupancyMaxActiveBlocksPerMultiprocessorWithFlags(int* blocks, const void* func, int size,
                                                                   size_t shmem, unsigned int flags) {
    if (!blocks || size <= 0 || flags & ~unsigned(cudaOccupancyDisableCachingOverride))
        return fail(cudaErrorInvalidValue);
    void* f = nullptr;
    if (cudaError_t e = gpu_function(func, &f)) return fail(e);
    return fail(GPU(cuOccupancyMaxActiveBlocksPerMultiprocessor, blocks, f, size, shmem));
}
cudaError_t cudaOccupancyMaxActiveBlocksPerMultiprocessor(int* blocks, const void* func, int size, size_t shmem) {
    return cudaOccupancyMaxActiveBlocksPerMultiprocessorWithFlags(blocks, func, size, shmem, 0);
}
cudaError_t cudaOccupancyAvailableDynamicSMemPerBlock(size_t* bytes, const void* func, int blocks, int size) {
    if (!bytes || blocks <= 0 || size <= 0) return fail(cudaErrorInvalidValue);
    void* f = nullptr;
    if (cudaError_t e = gpu_function(func, &f)) return fail(e);
    return fail(GPU(cuOccupancyAvailableDynamicSMemPerBlock, bytes, f, blocks, size));
}
cudaError_t __ftl_cudaOccupancyMaxPotentialBlockSize(int* grid, int* block, const void* func, size_t shared, int limit,
                                                     unsigned flags) {
    if (flags & ~unsigned(cudaOccupancyDisableCachingOverride)) return fail(cudaErrorInvalidValue);
    cudaFuncAttributes a;
    if (cudaError_t e = cudaFuncGetAttributes(&a, func)) return e;
    return fail(best_block(grid, block, nullptr, shared, limit, a.maxThreadsPerBlock,
                           [&](int* n, int size, size_t bytes) {
                               return cudaOccupancyMaxActiveBlocksPerMultiprocessor(n, func, size, bytes);
                           }));
}

cudaError_t cudaMalloc(void** p, size_t size) {
    if (const auto error = check_capture(CaptureUse::Allocation)) return error;
    return fail(allocate(p, size, Kind::Device));
}
cudaError_t cudaFree(void* p) {
    if (const auto error = check_capture(CaptureUse::Allocation)) return error;
    return fail(release(p, false));
}
cudaError_t cudaHostAlloc(void** p, size_t size, unsigned int flags) {
    if (const auto error = check_capture(CaptureUse::Allocation)) return error;
    constexpr unsigned known = cudaHostAllocPortable | cudaHostAllocMapped | cudaHostAllocWriteCombined;
    return fail(flags & ~known ? cudaErrorInvalidValue : allocate(p, size, Kind::Host, flags));
}
cudaError_t cudaMallocHost(void** p, size_t size) { return cudaHostAlloc(p, size, 0); }
cudaError_t cudaFreeHost(void* p) {
    if (const auto error = check_capture(CaptureUse::Allocation)) return error;
    return fail(release(p, true));
}
cudaError_t cudaHostRegister(void* p, size_t size, unsigned int flags) {
    if (!p || !size) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemHostRegister_v2, p, size, flags));
}
cudaError_t cudaHostUnregister(void* p) {
    return fail(GPU(cuMemHostUnregister, p));
}
cudaError_t cudaHostGetDevicePointer(void** d, void* h, unsigned int) {
    if (!d || !h) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemHostGetDevicePointer_v2, d, h, 0));
}
cudaError_t cudaHostGetFlags(unsigned int* flags, void* h) {
    if (!flags) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemHostGetFlags, flags, h));
}
cudaError_t cudaMallocManaged(void** p, size_t size, unsigned int flags) {
    if (const auto error = check_capture(CaptureUse::Allocation)) return error;
    if (flags != cudaMemAttachGlobal && flags != cudaMemAttachHost) return fail(cudaErrorInvalidValue);
    return fail(allocate(p, size, Kind::Managed, flags));
}
cudaError_t cudaMallocPitch(void** p, size_t* pitch, size_t width, size_t height) {
    if (const auto error = check_capture(CaptureUse::Allocation)) return error;
    if (!p || !pitch) return fail(cudaErrorInvalidValue);
    if (width && height) return fail(GPU(cuMemAllocPitch_v2, p, pitch, width, height, 4));
    constexpr size_t unit = 512;
    *pitch = height ? (width + unit - 1) / unit * unit : 0;
    return fail(allocate(p, 0, Kind::Device));
}
cudaError_t cudaMalloc3D(struct cudaPitchedPtr* out, struct cudaExtent e) {
    if (!out) return fail(cudaErrorInvalidValue);
    size_t pitch = 0;
    void* p = nullptr;
    if (cudaError_t err = cudaMallocPitch(&p, &pitch, e.width, e.height * e.depth)) return err;
    *out = {p, pitch, e.width, e.height};
    return cudaSuccess;
}
static GraphMemory* graph_allocate(cudaGraph* g, size_t size, const cudaGraphNode* node);
static cudaError_t graph_free(const cudaGraphNode* node, void* p);
cudaError_t cudaMallocAsync(void** p, size_t size, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (p && !size) return *p = nullptr, cudaSuccess;
    const auto nothing = [](cudaStream_t) { return cudaSuccess; };
    if (cudaGraphNode* node = p ? captured(s, cudaGraphNodeTypeMemAlloc, nothing) : nullptr) {
        GraphMemory* m = graph_allocate(node->graph, size, node);
        if (!m) return fail(cudaErrorMemoryAllocation);
        node->given.alloc.bytesize = size, node->given.alloc.dptr = *p = m->p;
        return cudaSuccess;
    }
    return fail(GPU(cuMemAllocAsync, p, size, s));
}
cudaError_t cudaMallocFromPoolAsync(void** p, size_t size, cudaMemPool_t pool, cudaStream_t s) {
    if (pool && in_capture(s)) return cudaMallocAsync(p, size, s);
    if (!pool) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemAllocFromPoolAsync, p, size, pool, s));
}
cudaError_t cudaFreeAsync(void* p, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (!p) return cudaSuccess;
    if (cudaGraphNode* node = captured(s, cudaGraphNodeTypeMemFree, [](cudaStream_t) { return cudaSuccess; }))
        return node->given.free.dptr = p, fail(graph_free(node, p));
    if (free_graph_memory(p)) return cudaSuccess;
    return fail(GPU(cuMemFreeAsync, p, s));
}
cudaError_t cudaMemPoolCreate(cudaMemPool_t* pool, const struct cudaMemPoolProps* props) {
    if (!pool || !props) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemPoolCreate, pool, props));
}
cudaError_t cudaMemPoolDestroy(cudaMemPool_t pool) {
    return fail(GPU(cuMemPoolDestroy, pool));
}
cudaError_t cudaMemPoolTrimTo(cudaMemPool_t pool, size_t keep) {
    return fail(GPU(cuMemPoolTrimTo, pool, keep));
}
cudaError_t cudaMemPoolSetAttribute(cudaMemPool_t pool, enum cudaMemPoolAttr attr, void* value) {
    if (!pool || !value) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemPoolSetAttribute, pool, int(attr), value));
}
cudaError_t cudaMemPoolGetAttribute(cudaMemPool_t pool, enum cudaMemPoolAttr attr, void* value) {
    if (!pool || !value) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemPoolGetAttribute, pool, int(attr), value));
}
cudaError_t cudaMemGetInfo(size_t* avail, size_t* total) {
    size_t unwanted;
    if (!avail) avail = &unwanted;
    if (!total) total = &unwanted;
    return fail(GPU(cuMemGetInfo_v2, avail, total));
}
cudaError_t __ftl_cudaMemcpyBatchAsync(void* const* to, void* const* from, const size_t* sizes, size_t n,
                                       const cudaMemcpyAttributes* how, const size_t* first, size_t kinds,
                                       cudaStream_t s) {
    if (n && (!to || !from || !sizes || !how || !first || !kinds)) return fail(cudaErrorInvalidValue);
    if (in_capture(s)) return fail(cudaErrorStreamCaptureUnsupported);
    for (size_t i = 0, k = 0; i < n; ++i) {
        while (k + 1 < kinds && first[k + 1] <= i) ++k;
        std::vector<char> now;
        cudaPointerAttributes at{};
        if (how[k].srcAccessOrder == cudaMemcpySrcAccessOrderDuringApiCall
            && !cudaPointerGetAttributes(&at, from[i]) && at.type == cudaMemoryTypeHost)
            now.assign((const char*)from[i], (const char*)from[i] + sizes[i]);
        if (cudaError_t e = cudaMemcpyAsync(to[i], now.empty() ? from[i] : now.data(), sizes[i], cudaMemcpyDefault, s))
            return e;
    }
    return cudaSuccess;
}
cudaError_t cudaMemcpy(void* dst, const void* src, size_t n, enum cudaMemcpyKind kind) {
    return fail(copy(dst, src, n, kind));
}
static cudaMemcpy3DParms linear_copy(void* dst, const void* src, size_t count, enum cudaMemcpyKind kind) {
    cudaMemcpy3DParms p{};
    p.dstPtr = {dst, count, count, 1}, p.srcPtr = {const_cast<void*>(src), count, count, 1};
    p.extent = {count, 1, 1}, p.kind = kind;
    return p;
}
cudaError_t cudaMemcpyAsync(void* dst, const void* src, size_t n, enum cudaMemcpyKind kind, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (cudaGraphNode* node = captured(s, cudaGraphNodeTypeMemcpy, [=](cudaStream_t on) {
            return copy(dst, src, n, kind, &on);
        }))
        return node->given.memcpy.copyParams = linear_copy(dst, src, n, kind), cudaSuccess;
    return fail(copy(dst, src, n, kind, &s));
}
cudaError_t cudaMemcpyPeer(void* dst, int, const void* src, int, size_t n) {
    return fail(copy(dst, src, n, cudaMemcpyDefault));
}
cudaError_t cudaMemcpyPeerAsync(void* dst, int, const void* src, int, size_t n, cudaStream_t s) {
    return cudaMemcpyAsync(dst, src, n, cudaMemcpyDefault, s);
}
cudaError_t cudaMemcpy2D(void* dst, size_t dp, const void* src, size_t sp, size_t w, size_t h,
                         enum cudaMemcpyKind kind) {
    return fail(copy2d(dst, dp, src, sp, w, h, kind));
}
cudaError_t cudaMemcpy2DAsync(void* dst, size_t dp, const void* src, size_t sp, size_t w, size_t h,
                              enum cudaMemcpyKind kind, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (cudaGraphNode* node = captured(s, cudaGraphNodeTypeMemcpy, [=](cudaStream_t on) {
            return copy2d(dst, dp, src, sp, w, h, kind, &on);
        })) {
        cudaMemcpy3DParms& p = node->given.memcpy.copyParams;
        p.dstPtr = {dst, dp, w, h}, p.srcPtr = {const_cast<void*>(src), sp, w, h}, p.extent = {w, h, 1}, p.kind = kind;
        return cudaSuccess;
    }
    return fail(copy2d(dst, dp, src, sp, w, h, kind, &s));
}
static cudaError_t copy3d_params(const cudaMemcpy3DParms& p, const cudaStream_t* s) {
    return copy3d(p.srcArray, p.srcPtr, p.srcPos, p.dstArray, p.dstPtr, p.dstPos, p.extent, p.kind, s);
}
cudaError_t cudaMemcpy3D(const struct cudaMemcpy3DParms* p) {
    return fail(p ? copy3d_params(*p, nullptr) : cudaErrorInvalidValue);
}
cudaError_t cudaMemcpy3DAsync(const struct cudaMemcpy3DParms* p, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (!p) return fail(cudaErrorInvalidValue);
    if (cudaGraphNode* node = captured(s, cudaGraphNodeTypeMemcpy, [c = *p](cudaStream_t on) {
            return copy3d_params(c, &on);
        }))
        return node->given.memcpy.copyParams = *p, cudaSuccess;
    return fail(copy3d_params(*p, &s));
}
static cudaError_t copy_batch(size_t count, const void* copies, size_t* failed, unsigned long long flags,
                              cudaStream_t stream, bool driver) {
    if (failed) *failed = SIZE_MAX;
    if (!copies || !count || count > SIZE_MAX / sizeof(cudaMemcpy3DBatchOp)) return cudaErrorInvalidValue;
    if (in_capture(stream)) return cudaErrorStreamCaptureUnsupported;
    static_assert(sizeof(cudaMemcpy3DBatchOp) == sizeof(CUDA_MEMCPY3D_BATCH_OP));
    std::vector<cudaMemcpy3DBatchOp> batch(count);
    memcpy(batch.data(), copies, count * sizeof(batch[0]));
    for (auto& op : batch)
        for (auto* side : {&op.src, &op.dst})
            if (side->type == cudaMemcpyOperandTypeArray && side->op.array.array)
                side->op.array.array = static_cast<cudaArray_t>(side->op.array.array->real);
    auto submit = [&] { return DRIVER(cuMemcpy3DBatchAsync, count, batch.data(), failed, flags, stream); };
    return queued(driver ? in_driver(submit) : in_runtime(submit), &stream);
}
cudaError_t cudaMemcpy3DBatchAsync(size_t count, cudaMemcpy3DBatchOp* copies, size_t* failed, unsigned long long flags,
                                   cudaStream_t stream) {
    return fail(copy_batch(count, copies, failed, flags, stream, false));
}
cudaError_t cudaMemcpy3DPeer(const struct cudaMemcpy3DPeerParms* p) {
    if (!p) return fail(cudaErrorInvalidValue);
    return fail(copy3d(p->srcArray, p->srcPtr, p->srcPos, p->dstArray, p->dstPtr, p->dstPos, p->extent,
                       cudaMemcpyDefault));
}
cudaError_t cudaMemcpy3DPeerAsync(const struct cudaMemcpy3DPeerParms* p, cudaStream_t s) {
    if (!p) return fail(cudaErrorInvalidValue);
    const cudaMemcpy3DParms c{p->srcArray, p->srcPos, p->srcPtr, p->dstArray, p->dstPos, p->dstPtr, p->extent,
                              cudaMemcpyDefault};
    return cudaMemcpy3DAsync(&c, s);
}
static cudaError_t copy_symbol(const void* symbol, void* host, size_t n, size_t offset, bool to_symbol,
                               cudaMemcpyKind kind, const cudaStream_t* stream = nullptr) {
    Guard g(state().lock);
    void* p = nullptr;
    size_t size = 0;
    if (!state().devices) return cudaErrorNoDevice;
    if (!find_symbol(symbol, &p, &size)) return cudaErrorInvalidSymbol;
    if (offset > size || n > size - offset || !host) return cudaErrorInvalidValue;
    if (kind != cudaMemcpyDefault && kind != cudaMemcpyDeviceToDevice
        && kind != (to_symbol ? cudaMemcpyHostToDevice : cudaMemcpyDeviceToHost))
        return cudaErrorInvalidMemcpyDirection;
    void* at = (char*)p + offset;
    return to_symbol ? copy(at, host, n, kind, stream) : copy(host, at, n, kind, stream);
}
cudaError_t cudaMemcpyToSymbol(const void* symbol, const void* src, size_t n, size_t offset, enum cudaMemcpyKind kind) {
    return fail(copy_symbol(symbol, const_cast<void*>(src), n, offset, true, kind));
}
cudaError_t cudaMemcpyFromSymbol(void* dst, const void* symbol, size_t n, size_t offset, enum cudaMemcpyKind kind) {
    return fail(copy_symbol(symbol, dst, n, offset, false, kind));
}
cudaError_t cudaMemcpyToSymbolAsync(const void* symbol, const void* src, size_t n, size_t offset,
                                    enum cudaMemcpyKind kind, cudaStream_t s) {
    return fail(record_or_run(s, cudaGraphNodeTypeMemcpy, [=](cudaStream_t on) {
        return copy_symbol(symbol, const_cast<void*>(src), n, offset, true, kind, &on);
    }));
}
cudaError_t cudaMemcpyFromSymbolAsync(void* dst, const void* symbol, size_t n, size_t offset, enum cudaMemcpyKind kind,
                                      cudaStream_t s) {
    return fail(record_or_run(s, cudaGraphNodeTypeMemcpy, [=](cudaStream_t on) {
        return copy_symbol(symbol, dst, n, offset, false, kind, &on);
    }));
}
cudaError_t cudaGetSymbolAddress(void** p, const void* symbol) {
    Guard g(state().lock);
    size_t size = 0;
    if (!p) return fail(cudaErrorInvalidValue);
    if (!state().devices) return fail(cudaErrorNoDevice);
    return find_symbol(symbol, p, &size) ? cudaSuccess : fail(cudaErrorInvalidSymbol);
}
cudaError_t cudaGetSymbolSize(size_t* size, const void* symbol) {
    Guard g(state().lock);
    void* p = nullptr;
    if (!size) return fail(cudaErrorInvalidValue);
    if (!state().devices) return fail(cudaErrorNoDevice);
    return find_symbol(symbol, &p, size) ? cudaSuccess : fail(cudaErrorInvalidSymbol);
}
cudaError_t cudaMemset(void* p, int value, size_t n) { return fail(fill(p, value, n)); }
cudaError_t cudaMemsetAsync(void* p, int value, size_t n, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (captured(s, cudaGraphNodeTypeMemset, [=](cudaStream_t on) { return fill(p, value, n, &on); }))
        return cudaSuccess;
    return fail(fill(p, value, n, &s));
}
cudaError_t cudaMemset2D(void* p, size_t pitch, int value, size_t w, size_t h) {
    return fail(fill3d({p, pitch, w, h}, value, {w, h, 1}));
}
cudaError_t cudaMemset2DAsync(void* p, size_t pitch, int value, size_t w, size_t h, cudaStream_t s) {
    return cudaMemset3DAsync({p, pitch, w, h}, value, {w, h, 1}, s);
}
cudaError_t cudaMemset3D(struct cudaPitchedPtr p, int value, struct cudaExtent e) { return fail(fill3d(p, value, e)); }
cudaError_t cudaMemset3DAsync(struct cudaPitchedPtr p, int value, struct cudaExtent e, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Work, s)) return error;
    if (captured(s, cudaGraphNodeTypeMemset, [=](cudaStream_t on) { return fill3d(p, value, e, &on); }))
        return cudaSuccess;
    return fail(fill3d(p, value, e, &s));
}
static bool numa(const cudaMemLocation& l) {
    return l.type != cudaMemLocationTypeDevice && l.type != cudaMemLocationTypeHost;
}
cudaError_t cudaMemPrefetchAsync(const void* p, size_t n, struct cudaMemLocation l, unsigned int flags,
                                 cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Callback, s)) return error;
    if (flags) return fail(cudaErrorInvalidValue);
    if (numa(l)) return fail(GPU(cuMemPrefetchAsync_v2, p, n, __builtin_bit_cast(long, l), 0, s));
    return fail(GPU(cuMemPrefetchAsync, p, n, l.type == cudaMemLocationTypeDevice ? l.id : -1, s));
}
cudaError_t cudaMemAdvise(const void* p, size_t n, enum cudaMemoryAdvise advice, struct cudaMemLocation l) {
    if (numa(l)) return fail(GPU(cuMemAdvise_v2, p, n, int(advice), __builtin_bit_cast(long, l)));
    return fail(GPU(cuMemAdvise, p, n, int(advice), l.type == cudaMemLocationTypeDevice ? l.id : -1));
}
cudaError_t cudaMemRangeGetAttributes(void** data, size_t* sizes, enum cudaMemRangeAttribute* attributes, size_t count,
                                      const void* p, size_t n) {
    if (!data || !sizes || !attributes || !count) return fail(cudaErrorInvalidValue);
    for (size_t i = 0; i < count; ++i)
        if (cudaError_t e = cudaMemRangeGetAttribute(data[i], sizes[i], attributes[i], p, n)) return e;
    return cudaSuccess;
}
cudaError_t cudaMemRangeGetAttribute(void* data, size_t size, enum cudaMemRangeAttribute attribute, const void* p,
                                     size_t n) {
    if (!data || size < 4) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMemRangeGetAttribute, data, size, int(attribute), p, n));
}
cudaError_t __ftl_cuda_range(const void* p, void** base, size_t* size) {
    *base = nullptr, *size = 0;
    Guard g(state().lock);
    if (!p || !state().devices) return cudaSuccess;
    unsigned type = 0, managed = 0;
    if (in_driver([&] { return DRIVER(cuPointerGetAttribute, &type, int(CU_POINTER_ATTRIBUTE_MEMORY_TYPE), p); })
        || type != CU_MEMORYTYPE_DEVICE)
        return cudaSuccess;
    if (!in_driver([&] { return DRIVER(cuPointerGetAttribute, &managed, int(CU_POINTER_ATTRIBUTE_IS_MANAGED), p); })
        && managed & 0xff)
        return cudaSuccess;
    if (GPU(cuMemGetAddressRange_v2, base, size, p)) return *size = 0, cudaErrorInvalidValue;
    return cudaSuccess;
}
cudaError_t cudaPointerGetAttributes(struct cudaPointerAttributes* a, const void* p) {
    if (!a) return fail(cudaErrorInvalidValue);
    if (!state().devices) return fail(cudaErrorNoDevice);
    Guard g(state().lock);
    memset(a, 0, sizeof *a);
    a->device = -1;
    unsigned type = 0, managed = 0;
    void* host = nullptr;
    if (const cudaError_t e = GPU(cuPointerGetAttribute, &type, int(CU_POINTER_ATTRIBUTE_MEMORY_TYPE), p)) {
        if (e != cudaErrorInvalidValue) return fail(e);
        int pageable = 0;
        GPU(cuDeviceGetAttribute, &pageable, int(cudaDevAttrPageableMemoryAccess), current_device);
        if (pageable) a->devicePointer = a->hostPointer = const_cast<void*>(p);
        return cudaSuccess;
    }
    GPU(cuPointerGetAttribute, &managed, int(CU_POINTER_ATTRIBUTE_IS_MANAGED), p);
    GPU(cuPointerGetAttribute, &a->device, int(CU_POINTER_ATTRIBUTE_DEVICE_ORDINAL), p);
    GPU(cuPointerGetAttribute, &host, int(CU_POINTER_ATTRIBUTE_HOST_POINTER), p);
    a->type = managed & 0xff ? cudaMemoryTypeManaged : type == CU_MEMORYTYPE_HOST ? cudaMemoryTypeHost
        : cudaMemoryTypeDevice;
    a->devicePointer = const_cast<void*>(p), a->hostPointer = host;
    return cudaSuccess;
}

struct cudaChannelFormatDesc cudaCreateChannelDesc(int x, int y, int z, int w, enum cudaChannelFormatKind f) {
    return {x, y, z, w, f};
}
cudaError_t cudaMalloc3DArray(cudaArray_t* array, const struct cudaChannelFormatDesc* desc, struct cudaExtent e,
                              unsigned int flags) {
    if (!array || !desc || !e.width) return fail(cudaErrorInvalidValue);
    if (const auto error = validate_array_format(*desc)) return fail(error);
    if (!state().devices) return fail(cudaErrorNoDevice);
    return fail(new_array(array, *desc, e, flags));
}
cudaError_t cudaMallocArray(cudaArray_t* array, const struct cudaChannelFormatDesc* desc, size_t width, size_t height,
                            unsigned int flags) {
    return cudaMalloc3DArray(array, desc, {width, height, 0}, flags);
}
static void make_levels(cudaMipmappedArray* m, const cudaChannelFormatDesc& desc, cudaExtent e, unsigned levels,
                        unsigned flags) {
    auto half = [](size_t v) { return v > 1 ? v / 2 : v; };
    bool layers = (flags & (cudaArrayLayered | cudaArrayCubemap)) != 0;
    for (unsigned i = 0; i < levels; ++i) {
        CUarray real = nullptr;
        if (GPU(cuMipmappedArrayGetLevel, &real, m->real, i)) break;
        auto* a = new cudaArray;
        a->desc = desc, a->extent = e, a->flags = flags, a->elem = unsigned(desc.x + desc.y + desc.z + desc.w) / 8;
        a->pitch = e.width * a->elem, a->rows = e.height ? e.height : 1, a->slices = e.depth ? e.depth : 1;
        a->real = real;
        m->levels.push_back(a);
        if (e.width <= 1 && e.height <= 1 && (e.depth <= 1 || layers)) break;
        e.width = half(e.width), e.height = half(e.height);
        if (!layers) e.depth = half(e.depth);
    }
}
cudaError_t cudaMallocMipmappedArray(cudaMipmappedArray_t* out, const struct cudaChannelFormatDesc* desc,
                                     struct cudaExtent e, unsigned int levels, unsigned int flags) {
    if (!out || !desc || !e.width) return fail(cudaErrorInvalidValue);
    if (const auto error = validate_array_format(*desc)) return fail(error);
    if (!levels) levels = 1;
    auto* m = new cudaMipmappedArray;
    const CUDA_ARRAY3D_DESCRIPTOR d = driver_array(*desc, e, flags);
    if (cudaError_t err = GPU(cuMipmappedArrayCreate, &m->real, &d, levels)) return delete m, fail(err);
    make_levels(m, *desc, e, levels, flags);
    *out = m;
    return m->levels.empty() ? fail(cudaErrorMemoryAllocation) : cudaSuccess;
}
static cudaError_t mapped_array(cudaArray_t* array, CUarray handle) {
    CUDA_ARRAY3D_DESCRIPTOR descriptor{};
    if (const cudaError_t error = GPU(cuArray3DGetDescriptor_v2, &descriptor, handle)) return fail(error);
    static std::map<CUarray, cudaArray> mappings;
    Guard guard(state().lock);
    cudaArray& mapping = mappings[handle];
    mapping.real = handle;
    mapping.borrowed = true;
    mapping.desc = channel_desc(descriptor.Format, descriptor.NumChannels);
    mapping.extent = {descriptor.Width, descriptor.Height, descriptor.Depth};
    mapping.flags = descriptor.Flags;
    mapping.elem = unsigned(mapping.desc.x) / 8 * descriptor.NumChannels;
    mapping.pitch = descriptor.Width * mapping.elem;
    mapping.rows = std::max<size_t>(descriptor.Height, 1);
    mapping.slices = std::max<size_t>(descriptor.Depth, 1);
    *array = &mapping;
    return cudaSuccess;
}
cudaError_t cudaArrayGetPlane(cudaArray_t* plane, cudaArray_t array, unsigned int index) {
    if (!plane || !array) return fail(cudaErrorInvalidValue);
    CUarray handle = nullptr;
    if (const cudaError_t error = GPU(cuArrayGetPlane, &handle, array->real, index)) return fail(error);
    return mapped_array(plane, handle);
}
cudaError_t cudaGetMipmappedArrayLevel(cudaArray_t* level, cudaMipmappedArray_const_t m, unsigned int i) {
    if (!level || !m) return fail(cudaErrorInvalidValue);
    if (m->borrowed) {
        CUarray handle = nullptr;
        if (const cudaError_t error = GPU(cuMipmappedArrayGetLevel, &handle, m->real, i)) return fail(error);
        return mapped_array(level, handle);
    }
    if (i >= m->levels.size()) return fail(cudaErrorInvalidValue);
    *level = m->levels[i];
    return cudaSuccess;
}
cudaError_t cudaFreeArray(cudaArray_t a) {
    if (!a) return cudaSuccess;
    if (a->borrowed) return fail(cudaErrorInvalidValue);
    cudaError_t e = a->real ? GPU(cuArrayDestroy, a->real) : cudaSuccess;
    delete a;
    return fail(e);
}
cudaError_t cudaFreeMipmappedArray(cudaMipmappedArray_t m) {
    if (!m) return cudaSuccess;
    if (m->borrowed) return fail(cudaErrorInvalidValue);
    for (cudaArray* a : m->levels) {
        a->real = nullptr;
        cudaFreeArray(a);
    }
    if (m->real) GPU(cuMipmappedArrayDestroy, m->real);
    delete m;
    return cudaSuccess;
}
static_assert(sizeof(cudaArrayMemoryRequirements) == 32 && sizeof(cudaArraySparseProperties) == 48);
cudaError_t cudaArrayGetMemoryRequirements(struct cudaArrayMemoryRequirements* memory, cudaArray_t array, int device) {
    if (!memory || !array) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuArrayGetMemoryRequirements, memory, array->real, device));
}
cudaError_t cudaMipmappedArrayGetMemoryRequirements(struct cudaArrayMemoryRequirements* memory,
                                                    cudaMipmappedArray_t array, int device) {
    if (!memory || !array) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMipmappedArrayGetMemoryRequirements, memory, array->real, device));
}
cudaError_t cudaArrayGetSparseProperties(struct cudaArraySparseProperties* properties, cudaArray_t array) {
    if (!properties || !array) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuArrayGetSparseProperties, properties, array->real));
}
cudaError_t cudaMipmappedArrayGetSparseProperties(struct cudaArraySparseProperties* properties,
                                                  cudaMipmappedArray_t array) {
    if (!properties || !array) return fail(cudaErrorInvalidValue);
    return fail(GPU(cuMipmappedArrayGetSparseProperties, properties, array->real));
}
cudaError_t cudaArrayGetInfo(struct cudaChannelFormatDesc* desc, struct cudaExtent* extent, unsigned int* flags,
                             cudaArray_t a) {
    if (!a) return fail(cudaErrorInvalidResourceHandle);
    if (desc) *desc = a->desc;
    if (extent) *extent = a->extent;
    if (flags) *flags = a->flags;
    return cudaSuccess;
}
cudaError_t cudaGetChannelDesc(struct cudaChannelFormatDesc* desc, cudaArray_const_t a) {
    if (!desc || !a) return fail(cudaErrorInvalidValue);
    *desc = a->desc;
    return cudaSuccess;
}
cudaError_t cudaMemcpyToArray(cudaArray_t dst, size_t w, size_t h, const void* src, size_t n,
                              enum cudaMemcpyKind kind) {
    return fail(copy_array_run(dst, w, h, const_cast<void*>(src), n, true, kind));
}
cudaError_t cudaMemcpyFromArray(void* dst, cudaArray_const_t src, size_t w, size_t h, size_t n,
                                enum cudaMemcpyKind kind) {
    return fail(copy_array_run(const_cast<cudaArray*>(src), w, h, dst, n, false, kind));
}
cudaError_t cudaMemcpy2DToArray(cudaArray_t dst, size_t w, size_t h, const void* src, size_t pitch, size_t width,
                                size_t height, enum cudaMemcpyKind kind) {
    return fail(copy_array(dst, w, h, const_cast<void*>(src), pitch, width, height, true, kind));
}
cudaError_t cudaMemcpy2DFromArray(void* dst, size_t pitch, cudaArray_const_t src, size_t w, size_t h, size_t width,
                                  size_t height, enum cudaMemcpyKind kind) {
    return fail(copy_array(const_cast<cudaArray*>(src), w, h, dst, pitch, width, height, false, kind));
}
cudaError_t cudaMemcpy2DToArrayAsync(cudaArray_t dst, size_t w, size_t h, const void* src, size_t pitch, size_t width,
                                     size_t height, enum cudaMemcpyKind kind, cudaStream_t s) {
    return fail(record_or_run(s, cudaGraphNodeTypeMemcpy, [=](cudaStream_t on) {
        return copy_array(dst, w, h, const_cast<void*>(src), pitch, width, height, true, kind, &on);
    }));
}
cudaError_t cudaMemcpy2DFromArrayAsync(void* dst, size_t pitch, cudaArray_const_t src, size_t w, size_t h, size_t width,
                                       size_t height, enum cudaMemcpyKind kind, cudaStream_t s) {
    return fail(record_or_run(s, cudaGraphNodeTypeMemcpy, [=](cudaStream_t on) {
        return copy_array(const_cast<cudaArray*>(src), w, h, dst, pitch, width, height, false, kind, &on);
    }));
}
cudaError_t cudaMemcpy2DArrayToArray(cudaArray_t dst, size_t wd, size_t hd, cudaArray_const_t src, size_t ws, size_t hs,
                                     size_t width, size_t height, enum cudaMemcpyKind) {
    if (!src || !dst) return fail(cudaErrorInvalidResourceHandle);
    if (ws + width > src->pitch || hs + height > src->rows) return fail(cudaErrorInvalidValue);
    CUDA_MEMCPY2D c{};
    set_src(c, nullptr, src->real, cudaMemcpyDefault), set_dst(c, nullptr, dst->real, cudaMemcpyDefault);
    c.srcXInBytes = ws, c.srcY = hs, c.dstXInBytes = wd, c.dstY = hd, c.WidthInBytes = width, c.Height = height;
    return fail(gpu_copy2d(c, nullptr));
}
cudaError_t cudaMemcpyArrayToArray(cudaArray_t dst, size_t wd, size_t hd, cudaArray_const_t src, size_t ws, size_t hs,
                                   size_t n, enum cudaMemcpyKind) {
    std::vector<char> bytes(n);
    if (cudaError_t e = cudaMemcpyFromArray(bytes.data(), src, ws, hs, n, cudaMemcpyDeviceToHost)) return e;
    return cudaMemcpyToArray(dst, wd, hd, bytes.data(), n, cudaMemcpyHostToDevice);
}
static CUDA_TEXTURE_DESC gpu_sampler(const cudaTextureDesc& t) {
    CUDA_TEXTURE_DESC s{};
    for (int i = 0; i < 3; ++i) s.addressMode[i] = CUaddress_mode(t.addressMode[i]);
    s.filterMode = CUfilter_mode(t.filterMode), s.mipmapFilterMode = CUfilter_mode(t.mipmapFilterMode);
    s.maxAnisotropy = t.maxAnisotropy;
    s.flags = (t.readMode == cudaReadModeElementType ? CU_TRSF_READ_AS_INTEGER : 0u)
        | (t.normalizedCoords ? CU_TRSF_NORMALIZED_COORDINATES : 0u) | (t.sRGB ? CU_TRSF_SRGB : 0u)
        | (t.disableTrilinearOptimization ? 0x20u : 0u) | (t.seamlessCubemap ? 0x40u : 0u);
    s.mipmapLevelBias = t.mipmapLevelBias;
    s.minMipmapLevelClamp = t.minMipmapLevelClamp, s.maxMipmapLevelClamp = t.maxMipmapLevelClamp;
    for (int i = 0; i < 4; ++i) s.borderColor[i] = t.borderColor[i];
    return s;
}
static CUDA_RESOURCE_VIEW_DESC gpu_view(const cudaResourceViewDesc& v) {
    return {CUresourceViewFormat(v.format), v.width, v.height, v.depth,
            v.firstMipmapLevel, v.lastMipmapLevel, v.firstLayer, v.lastLayer, {}};
}
static cudaError_t make_gpu_texture(cudaTextureObject_t* object, const cudaResourceDesc& res,
                                    const cudaTextureDesc& tex, const cudaResourceViewDesc* view) {
    CUDA_RESOURCE_DESC r;
    if (cudaError_t e = gpu_resource(res, r)) return e;
    const CUDA_TEXTURE_DESC sampler = gpu_sampler(tex);
    const CUDA_RESOURCE_VIEW_DESC v = view ? gpu_view(*view) : CUDA_RESOURCE_VIEW_DESC{};
    if (cudaError_t e = GPU(cuTexObjectCreate, object, &r, &sampler, view ? &v : nullptr)) return e;
    Guard guard(state().lock);
    gpu()->textures[{context, *object}] = {res, tex};
    return cudaSuccess;
}
cudaError_t cudaCreateTextureObject(cudaTextureObject_t* object, const struct cudaResourceDesc* res,
                                    const struct cudaTextureDesc* tex, const struct cudaResourceViewDesc* view) {
    if (!object || !res || !tex) return fail(cudaErrorInvalidValue);
    if ((res->resType == cudaResourceTypeLinear && !channel_count(res->res.linear.desc))
        || (res->resType == cudaResourceTypePitch2D && !channel_count(res->res.pitch2D.desc)))
        return fail(cudaErrorInvalidChannelDescriptor);
    return fail(make_gpu_texture(object, *res, *tex, view));
}
cudaError_t cudaDestroyTextureObject(cudaTextureObject_t object) {
    if (!object) return cudaSuccess;
    return fail(in_runtime([&] {
        {
            Guard guard(state().lock);
            gpu()->textures.erase({context, object});
        }
        return DRIVER(cuTexObjectDestroy, object);
    }));
}
static cudaError_t texture_descriptors(cudaTextureObject_t object, cudaResourceDesc* res, cudaTextureDesc* tex) {
    if (!object || (!res && !tex)) return fail(cudaErrorInvalidValue);
    if (const cudaError_t e = in_runtime([] { return cudaSuccess; })) return fail(e);
    Guard guard(state().lock);
    const auto it = gpu()->textures.find({context, object});
    if (it == gpu()->textures.end()) return fail(cudaErrorInvalidValue);
    if (res) *res = it->second.first;
    if (tex) *tex = it->second.second;
    return cudaSuccess;
}
cudaError_t cudaGetTextureObjectResourceDesc(struct cudaResourceDesc* res, cudaTextureObject_t object) {
    return texture_descriptors(object, res, nullptr);
}
cudaError_t cudaGetTextureObjectTextureDesc(struct cudaTextureDesc* tex, cudaTextureObject_t object) {
    return texture_descriptors(object, nullptr, tex);
}
cudaError_t cudaGetTextureObjectResourceViewDesc(struct cudaResourceViewDesc* view, cudaTextureObject_t object) {
    if (!view || !object) return fail(cudaErrorInvalidValue);
    CUDA_RESOURCE_VIEW_DESC descriptor{};
    if (const cudaError_t error = GPU(cuTexObjectGetResourceViewDesc, &descriptor, object)) return fail(error);
    *view = {cudaResourceViewFormat(descriptor.format), descriptor.width, descriptor.height, descriptor.depth,
             descriptor.firstMipmapLevel, descriptor.lastMipmapLevel, descriptor.firstLayer, descriptor.lastLayer};
    return cudaSuccess;
}
cudaError_t cudaGetSurfaceObjectResourceDesc(struct cudaResourceDesc* resource, cudaSurfaceObject_t object) {
    if (!resource || !object) return fail(cudaErrorInvalidValue);
    Guard guard(state().lock);
    CUDA_RESOURCE_DESC descriptor{};
    if (const cudaError_t error = GPU(cuSurfObjectGetResourceDesc, &descriptor, object)) return fail(error);
    const auto binding = gpu()->surfaces.find({context, object});
    if (binding == gpu()->surfaces.end() || binding->second->real != descriptor.res.array.hArray)
        return fail(cudaErrorInvalidResourceHandle);
    *resource = {};
    resource->resType = cudaResourceTypeArray;
    resource->res.array.array = binding->second;
    return cudaSuccess;
}
cudaError_t cudaCreateSurfaceObject(cudaSurfaceObject_t* object, const struct cudaResourceDesc* res) {
    if (!object || !res) return fail(cudaErrorInvalidValue);
    if (res->resType != cudaResourceTypeArray || !res->res.array.array) return fail(cudaErrorInvalidResourceHandle);
    CUDA_RESOURCE_DESC r;
    if (cudaError_t e = gpu_resource(*res, r)) return fail(e);
    if (const cudaError_t error = GPU(cuSurfObjectCreate, object, &r)) return fail(error);
    Guard guard(state().lock);
    gpu()->surfaces[{context, *object}] = res->res.array.array;
    return cudaSuccess;
}
cudaError_t cudaDestroySurfaceObject(cudaSurfaceObject_t object) {
    if (!object) return cudaSuccess;
    return fail(in_runtime([&] {
        {
            Guard guard(state().lock);
            gpu()->surfaces.erase({context, object});
        }
        return DRIVER(cuSurfObjectDestroy, object);
    }));
}

cudaError_t cudaGraphicsUnregisterResource(cudaGraphicsResource_t r) {
    return fail(GPU(cuGraphicsUnregisterResource, r));
}
cudaError_t cudaGraphicsResourceSetMapFlags(cudaGraphicsResource_t r, unsigned int flags) {
    return fail(GPU(cuGraphicsResourceSetMapFlags_v2, r, flags));
}
cudaError_t cudaGraphicsMapResources(int n, cudaGraphicsResource_t* r, cudaStream_t s) {
    return fail(GPU(cuGraphicsMapResources, unsigned(n), r, s));
}
cudaError_t cudaGraphicsUnmapResources(int n, cudaGraphicsResource_t* r, cudaStream_t s) {
    return fail(GPU(cuGraphicsUnmapResources, unsigned(n), r, s));
}
cudaError_t cudaGraphicsResourceGetMappedPointer(void** p, size_t* size, cudaGraphicsResource_t r) {
    size_t n = 0;
    return fail(GPU(cuGraphicsResourceGetMappedPointer_v2, p, size ? size : &n, r));
}
cudaError_t cudaGraphicsResourceGetMappedMipmappedArray(cudaMipmappedArray_t* array, cudaGraphicsResource_t resource) {
    if (!array) return fail(cudaErrorInvalidValue);
    CUmipmappedArray handle = nullptr;
    if (const cudaError_t error = GPU(cuGraphicsResourceGetMappedMipmappedArray, &handle, resource)) return fail(error);
    Guard guard(state().lock);
    static std::map<CUmipmappedArray, cudaMipmappedArray> mappings;
    *array = &mappings[handle];
    (*array)->real = handle;
    (*array)->borrowed = true;
    return cudaSuccess;
}
cudaError_t cudaGraphicsSubResourceGetMappedArray(cudaArray_t* array, cudaGraphicsResource_t r, unsigned int index,
                                                  unsigned int level) {
    if (!array) return fail(cudaErrorInvalidValue);
    CUarray real = nullptr;
    if (cudaError_t e = GPU(cuGraphicsSubResourceGetMappedArray, &real, r, index, level)) return fail(e);
    return mapped_array(array, real);
}
cudaError_t cudaImportExternalMemory(cudaExternalMemory_t* m, const struct cudaExternalMemoryHandleDesc* d) {
    return fail(GPU(cuImportExternalMemory, m, d));
}
cudaError_t cudaDestroyExternalMemory(cudaExternalMemory_t m) { return fail(GPU(cuDestroyExternalMemory, m)); }
cudaError_t cudaExternalMemoryGetMappedBuffer(void** p, cudaExternalMemory_t m,
                                              const struct cudaExternalMemoryBufferDesc* d) {
    return fail(GPU(cuExternalMemoryGetMappedBuffer, p, m, d));
}
cudaError_t cudaExternalMemoryGetMappedMipmappedArray(cudaMipmappedArray_t* out, cudaExternalMemory_t memory,
                                                      const struct cudaExternalMemoryMipmappedArrayDesc* d) {
    if (!out || !d) return fail(cudaErrorInvalidValue);
    struct {
        unsigned long long offset;
        CUDA_ARRAY3D_DESCRIPTOR array;
        unsigned levels, reserved[16];
    } c{d->offset, driver_array(d->formatDesc, d->extent, d->flags), d->numLevels, {}};
    auto* m = new cudaMipmappedArray;
    if (cudaError_t e = GPU(cuExternalMemoryGetMappedMipmappedArray, &m->real, memory, &c)) return delete m, fail(e);
    make_levels(m, d->formatDesc, d->extent, d->numLevels, d->flags);
    *out = m;
    return cudaSuccess;
}
cudaError_t cudaLibraryLoadData(cudaLibrary_t* library, const void* code, enum cudaJitOption* options, void** values,
                                unsigned int count, enum cudaLibraryOption* libraryOptions, void** libraryValues,
                                unsigned int libraryCount) {
    return fail(GPU(cuLibraryLoadData, library, code, options, values, count, libraryOptions, libraryValues,
                    libraryCount));
}
cudaError_t cudaLibraryLoadFromFile(cudaLibrary_t* library, const char* path, enum cudaJitOption* options,
                                    void** values, unsigned int count, enum cudaLibraryOption* libraryOptions,
                                    void** libraryValues, unsigned int libraryCount) {
    return fail(GPU(cuLibraryLoadFromFile, library, path, options, values, count, libraryOptions, libraryValues,
                    libraryCount));
}
cudaError_t cudaLibraryUnload(cudaLibrary_t library) {
    if (const cudaError_t error = GPU(cuLibraryUnload, library)) return fail(error);
    Guard guard(state().lock);
    std::erase_if(gpu()->library_kernels, [&](const auto& entry) { return entry.second == library; });
    return cudaSuccess;
}
cudaError_t cudaLibraryGetKernel(cudaKernel_t* kernel, cudaLibrary_t library, const char* name) {
    if (const cudaError_t error = GPU(cuLibraryGetKernel, kernel, library, name)) return fail(error);
    Guard guard(state().lock);
    gpu()->library_kernels[*kernel] = library, gpu()->has_library_kernels = true, gpu()->prints = true;
    return cudaSuccess;
}
cudaError_t cudaLibraryGetKernelCount(unsigned int* count, cudaLibrary_t library) {
    return fail(GPU(cuLibraryGetKernelCount, count, library));
}
cudaError_t cudaLibraryEnumerateKernels(cudaKernel_t* kernels, unsigned int count, cudaLibrary_t library) {
    unsigned available;
    if (const cudaError_t error = cudaLibraryGetKernelCount(&available, library)) return error;
    if (const cudaError_t error = GPU(cuLibraryEnumerateKernels, kernels, count, library)) return fail(error);
    Guard guard(state().lock);
    for (unsigned i = 0; i < std::min(count, available); ++i) gpu()->library_kernels[kernels[i]] = library;
    gpu()->has_library_kernels = gpu()->prints = true;
    return cudaSuccess;
}
cudaError_t cudaLibraryGetGlobal(void** address, size_t* size, cudaLibrary_t library, const char* name) {
    return fail(GPU(cuLibraryGetGlobal, address, size, library, name));
}
cudaError_t cudaLibraryGetManaged(void** address, size_t* size, cudaLibrary_t library, const char* name) {
    return fail(GPU(cuLibraryGetManaged, address, size, library, name));
}
cudaError_t cudaLibraryGetUnifiedFunction(void** function, cudaLibrary_t library, const char* name) {
    return fail(GPU(cuLibraryGetUnifiedFunction, function, library, name));
}
cudaError_t cudaDeviceGetNvSciSyncAttributes(void* attributes, int device, int flags) {
    return fail(GPU(cuDeviceGetNvSciSyncAttributes, attributes, device, flags));
}
cudaError_t cudaImportExternalSemaphore(cudaExternalSemaphore_t* s, const struct cudaExternalSemaphoreHandleDesc* d) {
    return fail(GPU(cuImportExternalSemaphore, s, d));
}
cudaError_t cudaDestroyExternalSemaphore(cudaExternalSemaphore_t s) { return fail(GPU(cuDestroyExternalSemaphore, s)); }
cudaError_t cudaSignalExternalSemaphoresAsync_v2(const cudaExternalSemaphore_t* s,
                                                 const struct cudaExternalSemaphoreSignalParams* p, unsigned int n,
                                                 cudaStream_t stream) {
    return fail(GPU(cuSignalExternalSemaphoresAsync, s, p, n, stream));
}
cudaError_t cudaWaitExternalSemaphoresAsync_v2(const cudaExternalSemaphore_t* s,
                                               const struct cudaExternalSemaphoreWaitParams* p, unsigned int n,
                                               cudaStream_t stream) {
    return fail(GPU(cuWaitExternalSemaphoresAsync, s, p, n, stream));
}

static bool is(cudaGraphNode_t node, cudaGraphNodeType type, const void* p) { return node && p && node->type == type; }
static bool waits_for(const std::vector<cudaGraphNode*>& after, const cudaGraphNode* node) {
    std::vector<cudaGraphNode*> open = after;
    std::unordered_set<const cudaGraphNode*> seen;
    while (!open.empty()) {
        const cudaGraphNode* n = open.back();
        open.pop_back();
        if (n == node) return true;
        if (seen.insert(n).second) open.insert(open.end(), n->after.begin(), n->after.end());
    }
    return false;
}
static GraphMemory* graph_allocate(cudaGraph* g, size_t size, const cudaGraphNode* node = nullptr) {
    Guard guard(state().lock);
    for (auto& m : g->memory)
        if (node && m->freed_by && m->size >= size && waits_for(node->after, m->freed_by))
            return m->freed_by = nullptr, m.get();
    auto m = std::make_shared<GraphMemory>();
    if (allocate(&m->p, size, Kind::Device) || !m->p) return nullptr;
    m->size = size, m->of_node = node;
    g->memory.push_back(m);
    std::lock_guard entry(graph_memory_lock);
    graph_memory[m->p] = m.get();
    return m.get();
}
static cudaError_t graph_free(const cudaGraphNode* node, void* p) {
    Guard guard(state().lock);
    for (auto& m : node->graph->memory)
        if (m->p == p) return m->freed_by = node, cudaSuccess;
    if (!is_graph_memory(p)) return cudaErrorInvalidValue;
    node->graph->frees.push_back(p);
    return cudaSuccess;
}

cudaError_t cudaGraphCreate(cudaGraph_t* g, unsigned int flags) {
    if (!g || flags) return fail(cudaErrorInvalidValue);
    if (!state().devices) return fail(cudaErrorNoDevice);
    *g = new cudaGraph;
    return cudaSuccess;
}
cudaError_t cudaGraphDestroy(cudaGraph_t g) {
    if (!g) return fail(cudaErrorInvalidValue);
    delete g;
    return cudaSuccess;
}
static cudaError_t put_node(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                            cudaGraphNodeType type, Operation run) {
    if (!out || !g || (n && !after)) return fail(cudaErrorInvalidValue);
    *out = add_node(g, std::move(run), type, after, n);
    return cudaSuccess;
}
struct KernelNodeParams : cudaKernelNodeParams {
    std::vector<void*> each;
    Operation run;
    cudaError_t error;
    explicit KernelNodeParams(const cudaKernelNodeParams* p) : cudaKernelNodeParams(p ? *p : cudaKernelNodeParams{}) {
        error = !p || (kernelParams && extra) ? cudaErrorInvalidValue : kernelParams ? cudaSuccess : split();
        if (!error) error = prepare_launch(func, gridDim, blockDim, kernelParams, sharedMemBytes, nullptr, &run);
    }
    KernelNodeParams(const KernelNodeParams&) = delete;

  private:
    cudaError_t split() {
        Guard guard(state().lock);
        if (cudaError_t e = known_kernel(func)) return e;
        const std::vector<PtxParameter>& params = state().kernels[func];
        char* buffer = nullptr;
        for (void** x = extra; x && *x != CU_LAUNCH_PARAM_END; x += 2)
            if (x[0] == CU_LAUNCH_PARAM_BUFFER_POINTER) buffer = (char*)x[1];
        if (!buffer && !params.empty()) return cudaErrorInvalidValue;
        for (const auto& p : params) each.push_back(buffer + p.offset);
        kernelParams = each.data();
        return cudaSuccess;
    }
};
cudaError_t cudaGraphAddKernelNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                   const struct cudaKernelNodeParams* p) {
    const KernelNodeParams k(p);
    if (k.error) return fail(k.error);
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeKernel, k.run)) return e;
    remember_kernel(*out, k);
    return cudaSuccess;
}
static Operation memcpy_operation(const cudaMemcpy3DParms& p) {
    return [c = p](cudaStream_t s) { return copy3d_params(c, &s); };
}
cudaError_t cudaGraphAddMemcpyNode1D(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                     void* dst, const void* src, size_t count, enum cudaMemcpyKind kind) {
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeMemcpy, [=](cudaStream_t s) {
            return copy(dst, src, count, kind, &s);
        }))
        return e;
    (*out)->given.memcpy.copyParams = linear_copy(dst, src, count, kind);
    return cudaSuccess;
}
cudaError_t cudaGraphAddMemcpyNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                   const struct cudaMemcpy3DParms* p) {
    if (!p) return fail(cudaErrorInvalidValue);
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeMemcpy, memcpy_operation(*p))) return e;
    (*out)->given.memcpy.copyParams = *p;
    return cudaSuccess;
}
static cudaError_t set_elements(const cudaMemsetParams& p, cudaStream_t s) {
    if (p.elementSize == 1)
        return fill3d({p.dst, p.height > 1 ? p.pitch : p.width, p.width, p.height}, int(p.value),
                      {p.width, p.height, 1}, &s);
    if (p.elementSize != 2 && p.elementSize != 4) return cudaErrorInvalidValue;
    for (size_t y = 0; y < p.height; ++y) {
        char* row = (char*)p.dst + y * p.pitch;
        if (cudaError_t e = p.elementSize == 2 ? GPU(cuMemsetD16Async, row, (unsigned short)p.value, p.width, s)
                : GPU(cuMemsetD32Async, row, p.value, p.width, s))
            return e;
    }
    return cudaSuccess;
}
cudaError_t cudaGraphAddMemsetNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                   const struct cudaMemsetParams* p) {
    if (!p) return fail(cudaErrorInvalidValue);
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeMemset, [c = *p](cudaStream_t s) {
            return set_elements(c, s);
        }))
        return e;
    (*out)->given.memset = {p->dst, p->pitch, p->value, p->elementSize, p->width, p->height};
    return cudaSuccess;
}
cudaError_t cudaGraphAddHostNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                 const struct cudaHostNodeParams* p) {
    if (!p || !p->fn) return fail(cudaErrorInvalidValue);
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeHost, [c = *p](cudaStream_t s) {
            return cudaLaunchHostFunc(s, c.fn, c.userData);
        }))
        return e;
    (*out)->given.host = {p->fn, p->userData};
    return cudaSuccess;
}
cudaError_t cudaGraphAddEmptyNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n) {
    return put_node(out, g, after, n, cudaGraphNodeTypeEmpty, [](cudaStream_t) { return cudaSuccess; });
}
cudaError_t cudaGraphAddDependencies(cudaGraph_t g, const cudaGraphNode_t* from, const cudaGraphNode_t* to, size_t n) {
    if (!g || (n && (!from || !to))) return fail(cudaErrorInvalidValue);
    for (size_t i = 0; i < n; ++i) to[i]->after.push_back(from[i]);
    return cudaSuccess;
}
cudaError_t cudaGraphGetNodes(cudaGraph_t g, cudaGraphNode_t* nodes, size_t* n) {
    if (!g || !n) return fail(cudaErrorInvalidValue);
    if (nodes)
        for (size_t i = 0; i < *n; ++i) nodes[i] = i < g->nodes.size() ? g->nodes[i] : nullptr;
    if (!nodes || *n > g->nodes.size()) *n = g->nodes.size();
    return cudaSuccess;
}
cudaError_t cudaGraphNodeGetType(cudaGraphNode_t node, enum cudaGraphNodeType* type) {
    if (!node || !type) return fail(cudaErrorInvalidValue);
    *type = node->type;
    return cudaSuccess;
}
static Operation with_attributes(Operation run, const cudaGraphNode* node) {
    if (node->attributes.empty()) return run;
    std::vector<CUlaunchAttribute> list;
    for (const auto& [id, value] : node->attributes)
        list.push_back({CUlaunchAttributeID(id), {}, __builtin_bit_cast(decltype(CUlaunchAttribute::value), value)});
    return [run = std::move(run), list = std::move(list)](cudaStream_t s) {
        attributes = &list;
        const cudaError_t e = run(s);
        attributes = nullptr;
        return e;
    };
}
static bool collect(cudaGraph* graph, GraphKeeps& keeps, std::vector<GraphStep>& steps, std::vector<size_t>& before);
static cudaError_t run_steps(const std::vector<GraphStep>& steps, cudaStream_t s) {
    for (const GraphStep& step : steps)
        if (cudaError_t e = step.enabled ? step.run(s) : cudaSuccess) return e;
    return cudaSuccess;
}
static bool conditional_operation(const cudaGraphNode& node, GraphKeeps& keeps, GraphStep& step) {
    const auto bodies = std::make_shared<GraphStep::Bodies>(node.bodies.size());
    for (size_t i = 0; i < bodies->size(); ++i) {
        std::vector<size_t> before;
        if (!collect(node.bodies[i].get(), keeps, (*bodies)[i], before)) return false;
    }
    step.bodies = bodies;
    const auto type = node.given.conditional.type;
    const auto* handle = reinterpret_cast<const void*>(node.given.conditional.handle);
    step.run = [bodies, type, handle](cudaStream_t s) {
        for (;;) {
            unsigned v = 0;
            if (cudaError_t e = cudaStreamSynchronize(s)) return e;
            if (cudaError_t e = copy(&v, handle, sizeof v, cudaMemcpyDeviceToHost)) return e;
            const size_t pick = type == cudaGraphCondTypeSwitch ? v : v ? 0 : 1;
            if (pick >= bodies->size() || (type == cudaGraphCondTypeWhile && !v)) return cudaSuccess;
            if (cudaError_t e = run_steps((*bodies)[pick], s)) return e;
            if (type != cudaGraphCondTypeWhile) return cudaSuccess;
        }
    };
    return true;
}
static bool collect(cudaGraph* graph, GraphKeeps& keeps, std::vector<GraphStep>& steps, std::vector<size_t>& before) {
    std::map<const cudaGraphNode*, int> mark;
    std::map<const cudaGraphNode*, std::vector<size_t>> ends;
    std::unordered_set<const cudaGraphNode*> followed;
    std::function<bool(cudaGraphNode*)> visit = [&](cudaGraphNode* n) {
        int& m = mark[n];
        if (m) return m == 2;
        m = 1;
        std::vector<size_t> after = n->after.empty() ? before : std::vector<size_t>();
        for (cudaGraphNode* d : n->after) {
            if (!visit(d)) return false;
            followed.insert(d);
            after.insert(after.end(), ends[d].begin(), ends[d].end());
        }
        mark[n] = 2;
        if (n->child) {
            if (!collect(n->child.get(), keeps, steps, after)) return false;
            ends[n] = std::move(after);
            return true;
        }
        ends[n] = {steps.size()};
        steps.push_back({n, n->type, with_attributes(n->run, n), std::move(after)});
        if (n->type == cudaGraphNodeTypeConditional) return conditional_operation(*n, keeps, steps.back());
        return true;
    };
    keeps.add(*graph);
    if (!std::all_of(graph->nodes.begin(), graph->nodes.end(), visit)) return false;
    if (graph->nodes.empty()) return true;
    before.clear();
    for (cudaGraphNode* n : graph->nodes)
        if (!followed.contains(n)) before.insert(before.end(), ends[n].begin(), ends[n].end());
    return true;
}
static bool collect(cudaGraph* g, cudaGraphExec& x) {
    std::vector<size_t> before;
    return collect(g, x, x.steps, before);
}
static bool gives_work(const GraphStep& step) {
    return step.type <= cudaGraphNodeTypeMemset || step.type == cudaGraphNodeTypeGraph;
}
static bool only_orders(const GraphStep& step) {
    return step.type == cudaGraphNodeTypeEmpty || step.type == cudaGraphNodeTypeMemAlloc
        || step.type == cudaGraphNodeTypeMemFree;
}
static cudaError_t record_steps(std::vector<GraphStep>& steps, cudaStream_t s) {
    std::vector<std::vector<void*>> ends(steps.size());
    for (size_t i = 0; i < steps.size(); ++i) {
        GraphStep& step = steps[i];
        std::vector<void*>& nodes = ends[i];
        for (size_t k : step.after) nodes.insert(nodes.end(), ends[k].begin(), ends[k].end());
        std::sort(nodes.begin(), nodes.end());
        nodes.erase(std::unique(nodes.begin(), nodes.end()), nodes.end());
        if (!gives_work(step) || !step.enabled) continue;
        step.driver_node = nullptr;
        if (cudaError_t e = GPU(cuStreamUpdateCaptureDependencies, s, nodes.data(), nodes.size(),
                                int(cudaStreamSetCaptureDependencies)))
            return e;
        if (cudaError_t e = step.run(s)) return e;
        int status = 0;
        void *const *last = nullptr, *in = nullptr;
        unsigned long long id = 0;
        size_t n = 0;
        if (cudaError_t e = GPU(cuStreamGetCaptureInfo_v2, s, &status, &id, &in, &last, &n)) return e;
        nodes.assign(last, last + n);
        if (n == 1 && step.type == cudaGraphNodeTypeKernel) step.driver_node = nodes[0];
    }
    return cudaSuccess;
}
static void make_driver_graph(cudaGraphExec& x) {
    if (gpu()->managed || !x.conditions.empty()) return;
    for (const GraphStep& step : x.steps)
        if (!gives_work(step) && !only_orders(step)) return;
    Guard guard(state().lock);
    std::unique_lock alone(recording_lock, std::try_to_lock);
    if (!alone) {
        --x.launches;
        return;
    }
    cudaStream_t s = nullptr;
    if (GPU(cuStreamCreate, &s, int(CU_STREAM_NON_BLOCKING))) return;
    if (!GPU(cuStreamBeginCapture_v2, s, int(CU_STREAM_CAPTURE_MODE_RELAXED))) {
        const cudaError_t e = record_steps(x.steps, s);
        void *graph = nullptr, *made = nullptr;
        if (!GPU(cuStreamEndCapture, s, &graph) && graph) {
            x.recording.reset(graph);
            if (!e && !GPU(cuGraphInstantiateWithFlags, &made, graph, 0))
                x.driver.reset(made), x.driver_context = context;
        }
    }
    GPU(cuStreamDestroy_v2, s);
}
static cudaError_t mark_end(cudaGraphExec& x, cudaStream_t s) {
    x.stream = s;
    if (!x.ended || x.ended_context != context) {
        void* event = nullptr;
        if (cudaError_t e = GPU(cuEventCreate, &event, 2 )) return e;
        x.ended.reset(event), x.ended_context = context;
    }
    return GPU(cuEventRecord, x.ended.get(), s);
}
static void give_back(std::vector<std::shared_ptr<GraphReference>> objects, const cudaGraphExec& x) {
    if (objects.empty()) return;
    cudaStream_t s = nullptr;
    if (!x.ended || GPU(cuEventQuery, x.ended.get()) != cudaErrorNotReady
        || GPU(cuStreamCreate, &s, int(CU_STREAM_NON_BLOCKING)))
        return;
    if (!GPU(cuStreamWaitEvent, s, x.ended.get(), 0))
        enqueue_callback(s, nullptr, nullptr, nullptr, std::move(objects));
    GPU(cuStreamDestroy_v2, s);
}
static cudaGraph* clone_graph(const cudaGraph* g) {
    auto* c = new cudaGraph;
    c->add(*g);
    std::map<cudaGraphNode*, cudaGraphNode*> twin;
    for (cudaGraphNode* n : g->nodes) {
        cudaGraphNode* t = twin[n] = new cudaGraphNode(*n);
        t->original = n, t->graph = c;
        if (n->child) t->child.reset(clone_graph(n->child.get()));
        for (auto& body : t->bodies) body.reset(clone_graph(body.get()));
        if (!t->bodies.empty()) t->name_bodies();
        for (size_t i = 0; i < t->args.size(); ++i) t->arg_ptrs[i] = t->args[i].data();
        c->nodes.push_back(t);
    }
    for (cudaGraphNode* n : c->nodes)
        for (cudaGraphNode*& d : n->after) d = twin[d];
    return c;
}
cudaError_t cudaGraphAddChildGraphNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                       cudaGraph_t child) {
    if (!child) return fail(cudaErrorInvalidValue);
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeGraph, nullptr)) return e;
    (*out)->child.reset(clone_graph(child));
    return cudaSuccess;
}
cudaError_t cudaGraphChildGraphNodeGetGraph(cudaGraphNode_t node, cudaGraph_t* g) {
    if (!node || !g || !node->child) return fail(cudaErrorInvalidValue);
    *g = node->child.get();
    return cudaSuccess;
}
cudaError_t cudaGraphInstantiateWithFlags(cudaGraphExec_t* out, cudaGraph_t g, unsigned int flags) {
    return cudaGraphInstantiate(out, g, flags);
}
cudaError_t cudaGraphUpload(cudaGraphExec_t x, cudaStream_t) { return x ? cudaSuccess : fail(cudaErrorInvalidValue); }
cudaError_t cudaGraphClone(cudaGraph_t* out, cudaGraph_t g) {
    if (!out || !g) return fail(cudaErrorInvalidValue);
    *out = clone_graph(g);
    return cudaSuccess;
}
cudaError_t cudaGraphDebugDotPrint(cudaGraph_t g, const char* path, unsigned int) {
    FILE* f = g && path ? fopen(path, "w") : nullptr;
    if (!f) return fail(cudaErrorInvalidValue);
    fprintf(f, "digraph graph_0 {\n");
    for (cudaGraphNode* n : g->nodes) {
        fprintf(f, "  n%p [label=\"type %d\"];\n", (void*)n, int(n->type));
        for (cudaGraphNode* d : n->after) fprintf(f, "  n%p -> n%p;\n", (void*)d, (void*)n);
    }
    fprintf(f, "}\n");
    fclose(f);
    return cudaSuccess;
}
cudaError_t cudaGraphAddMemAllocNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                     struct cudaMemAllocNodeParams* p) {
    if (!g || !p || !p->bytesize) return fail(cudaErrorInvalidValue);
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeMemAlloc, [](cudaStream_t) { return cudaSuccess; }))
        return e;
    GraphMemory* m = graph_allocate(g, p->bytesize, *out);
    if (!m) return fail(cudaErrorMemoryAllocation);
    p->dptr = m->p;
    (*out)->given.alloc = *p;
    return cudaSuccess;
}
cudaError_t cudaGraphAddMemFreeNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                    void* p) {
    if (!g) return fail(cudaErrorInvalidValue);
    if (!is_graph_memory(p)) return fail(cudaErrorInvalidValue);
    if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeMemFree, [](cudaStream_t) { return cudaSuccess; }))
        return e;
    (*out)->given.free.dptr = p;
    return fail(graph_free(*out, p));
}
cudaError_t cudaGraphMemAllocNodeGetParams(cudaGraphNode_t node, struct cudaMemAllocNodeParams* p) {
    if (!is(node, cudaGraphNodeTypeMemAlloc, p)) return fail(cudaErrorInvalidValue);
    *p = node->given.alloc;
    return cudaSuccess;
}
cudaError_t cudaGraphMemFreeNodeGetParams(cudaGraphNode_t node, void* p) {
    if (!is(node, cudaGraphNodeTypeMemFree, p)) return fail(cudaErrorInvalidValue);
    *(void**)p = node->given.free.dptr;
    return cudaSuccess;
}
static cudaError_t add_event_node(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                  cudaGraphNodeType type, cudaEvent_t event) {
    if (!event) return fail(cudaErrorInvalidValue);
    if (cudaError_t e = put_node(out, g, after, n, type, event_operation(type, event))) return e;
    (*out)->given.eventRecord.event = event;
    return cudaSuccess;
}
static cudaError_t get_event(cudaGraphNode_t node, cudaGraphNodeType type, cudaEvent_t* event) {
    if (!is(node, type, event)) return fail(cudaErrorInvalidValue);
    *event = node->given.eventRecord.event;
    return cudaSuccess;
}
static cudaError_t set_event(cudaGraphNode_t node, cudaGraphNodeType type, cudaEvent_t event) {
    if (!is(node, type, event)) return fail(cudaErrorInvalidValue);
    node->run = event_operation(type, event), node->given.eventRecord.event = event;
    return cudaSuccess;
}
cudaError_t cudaGraphAddEventRecordNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                        cudaEvent_t event) {
    return add_event_node(out, g, after, n, cudaGraphNodeTypeEventRecord, event);
}
cudaError_t cudaGraphAddEventWaitNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                      cudaEvent_t event) {
    return add_event_node(out, g, after, n, cudaGraphNodeTypeWaitEvent, event);
}
cudaError_t cudaGraphEventRecordNodeGetEvent(cudaGraphNode_t node, cudaEvent_t* event) {
    return get_event(node, cudaGraphNodeTypeEventRecord, event);
}
cudaError_t cudaGraphEventWaitNodeGetEvent(cudaGraphNode_t node, cudaEvent_t* event) {
    return get_event(node, cudaGraphNodeTypeWaitEvent, event);
}
cudaError_t cudaGraphEventRecordNodeSetEvent(cudaGraphNode_t node, cudaEvent_t event) {
    return set_event(node, cudaGraphNodeTypeEventRecord, event);
}
cudaError_t cudaGraphEventWaitNodeSetEvent(cudaGraphNode_t node, cudaEvent_t event) {
    return set_event(node, cudaGraphNodeTypeWaitEvent, event);
}
static cudaError_t in_symbol(const void* symbol, size_t offset, size_t count, char** at) {
    size_t size = 0;
    if (cudaError_t e = cudaGetSymbolSize(&size, symbol)) return e;
    if (offset > size || count > size - offset) return fail(cudaErrorInvalidValue);
    const cudaError_t e = cudaGetSymbolAddress((void**)at, symbol);
    *at += offset;
    return e;
}
cudaError_t cudaGraphAddMemcpyNodeToSymbol(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after, size_t n,
                                           const void* symbol, const void* src, size_t count, size_t offset,
                                           enum cudaMemcpyKind kind) {
    char* at = nullptr;
    if (cudaError_t e = in_symbol(symbol, offset, count, &at)) return e;
    return cudaGraphAddMemcpyNode1D(out, g, after, n, at, src, count, kind);
}
cudaError_t cudaGraphAddMemcpyNodeFromSymbol(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after,
                                             size_t n, void* dst, const void* symbol, size_t count, size_t offset,
                                             enum cudaMemcpyKind kind) {
    char* at = nullptr;
    if (cudaError_t e = in_symbol(symbol, offset, count, &at)) return e;
    return cudaGraphAddMemcpyNode1D(out, g, after, n, dst, at, count, kind);
}
cudaError_t cudaGraphMemcpyNodeSetParamsToSymbol(cudaGraphNode_t node, const void* symbol, const void* src,
                                                 size_t count, size_t offset, enum cudaMemcpyKind kind) {
    char* at = nullptr;
    if (cudaError_t e = in_symbol(symbol, offset, count, &at)) return e;
    return cudaGraphMemcpyNodeSetParams1D(node, at, src, count, kind);
}
cudaError_t cudaGraphMemcpyNodeSetParamsFromSymbol(cudaGraphNode_t node, void* dst, const void* symbol, size_t count,
                                                   size_t offset, enum cudaMemcpyKind kind) {
    char* at = nullptr;
    if (cudaError_t e = in_symbol(symbol, offset, count, &at)) return e;
    return cudaGraphMemcpyNodeSetParams1D(node, dst, at, count, kind);
}
cudaError_t cudaGraphExecMemcpyNodeSetParamsToSymbol(cudaGraphExec_t x, cudaGraphNode_t node, const void* symbol,
                                                     const void* src, size_t count, size_t offset,
                                                     enum cudaMemcpyKind kind) {
    char* at = nullptr;
    if (cudaError_t e = in_symbol(symbol, offset, count, &at)) return e;
    return cudaGraphExecMemcpyNodeSetParams1D(x, node, at, src, count, kind);
}
cudaError_t cudaGraphExecMemcpyNodeSetParamsFromSymbol(cudaGraphExec_t x, cudaGraphNode_t node, void* dst,
                                                       const void* symbol, size_t count, size_t offset,
                                                       enum cudaMemcpyKind kind) {
    char* at = nullptr;
    if (cudaError_t e = in_symbol(symbol, offset, count, &at)) return e;
    return cudaGraphExecMemcpyNodeSetParams1D(x, node, dst, at, count, kind);
}
cudaError_t cudaUserObjectCreate(cudaUserObject_t* object, void* p, cudaHostFn_t destroy, unsigned int references,
                                 unsigned int flags) {
    if (!object || !destroy || !references || flags != cudaUserObjectNoDestructorSync)
        return fail(cudaErrorInvalidValue);
    *object = new cudaUserObject{p, destroy, references};
    return cudaSuccess;
}
cudaError_t cudaUserObjectRetain(cudaUserObject_t object, unsigned int count) {
    if (!object || !count) return fail(cudaErrorInvalidValue);
    object->references += count;
    return cudaSuccess;
}
cudaError_t cudaUserObjectRelease(cudaUserObject_t object, unsigned int count) {
    if (!object || !count) return fail(cudaErrorInvalidValue);
    object->release(count);
    return cudaSuccess;
}
cudaError_t cudaGraphRetainUserObject(cudaGraph_t g, cudaUserObject_t object, unsigned int count, unsigned int flags) {
    if (!g || !object || !count || flags & ~unsigned(cudaGraphUserObjectMove)) return fail(cudaErrorInvalidValue);
    if (!(flags & cudaGraphUserObjectMove)) object->references += count;
    for (unsigned i = 0; i < count; ++i) g->objects.emplace_back(new GraphReference{object});
    return cudaSuccess;
}
cudaError_t cudaGraphReleaseUserObject(cudaGraph_t g, cudaUserObject_t object, unsigned int count) {
    if (!g || !object || !count) return fail(cudaErrorInvalidValue);
    std::erase_if(g->objects, [&](const auto& r) { return r->object == object && count && count--; });
    return count ? fail(cudaErrorInvalidValue) : cudaSuccess;
}
cudaError_t cudaGraphConditionalHandleCreate(cudaGraphConditionalHandle* h, cudaGraph_t g, unsigned int value,
                                             unsigned int flags) {
    if (!h || !g || flags > 1) return fail(cudaErrorInvalidValue);
    GraphMemory* m = graph_allocate(g, sizeof(unsigned));
    if (!m) return fail(cudaErrorMemoryAllocation);
    *h = (cudaGraphConditionalHandle)m->p;
    g->conditions.push_back({*h, value, (flags & cudaGraphCondAssignDefault) != 0});
    return fail(gpu_copy(m->p, &value, sizeof value, cudaMemcpyHostToDevice, nullptr));
}
static cudaKernelNodeParams plain(const cudaKernelNodeParamsV2& k) {
    return {k.func, k.gridDim, k.blockDim, k.sharedMemBytes, k.kernelParams, k.extra};
}
static cudaMemsetParams plain(const cudaMemsetParamsV2& m) {
    return {m.dst, m.pitch, m.value, m.elementSize, m.width, m.height};
}
static cudaHostNodeParams plain(const cudaHostNodeParamsV2& h) { return {h.fn, h.userData}; }
cudaError_t cudaGraphAddNode(cudaGraphNode_t* out, cudaGraph_t g, const cudaGraphNode_t* after,
                             const cudaGraphEdgeData*, size_t n, struct cudaGraphNodeParams* p) {
    if (!p || !g) return fail(cudaErrorInvalidValue);
    switch (p->type) {
    case cudaGraphNodeTypeKernel: {
        const cudaKernelNodeParams old = plain(p->kernel);
        return cudaGraphAddKernelNode(out, g, after, n, &old);
    }
    case cudaGraphNodeTypeMemcpy: return cudaGraphAddMemcpyNode(out, g, after, n, &p->memcpy.copyParams);
    case cudaGraphNodeTypeMemset: {
        const cudaMemsetParams old = plain(p->memset);
        return cudaGraphAddMemsetNode(out, g, after, n, &old);
    }
    case cudaGraphNodeTypeHost: {
        const cudaHostNodeParams old = plain(p->host);
        return cudaGraphAddHostNode(out, g, after, n, &old);
    }
    case cudaGraphNodeTypeGraph: return cudaGraphAddChildGraphNode(out, g, after, n, p->graph.graph);
    case cudaGraphNodeTypeEmpty: return cudaGraphAddEmptyNode(out, g, after, n);
    case cudaGraphNodeTypeMemAlloc: return cudaGraphAddMemAllocNode(out, g, after, n, &p->alloc);
    case cudaGraphNodeTypeMemFree: return cudaGraphAddMemFreeNode(out, g, after, n, p->free.dptr);
    case cudaGraphNodeTypeEventRecord: return cudaGraphAddEventRecordNode(out, g, after, n, p->eventRecord.event);
    case cudaGraphNodeTypeWaitEvent: return cudaGraphAddEventWaitNode(out, g, after, n, p->eventWait.event);
    case cudaGraphNodeTypeConditional: {
        cudaConditionalNodeParams& c = p->conditional;
        const auto type = c.type;
        if (!c.size || !c.handle
            || (type != cudaGraphCondTypeSwitch && c.size > (type == cudaGraphCondTypeIf ? 2u : 1u)))
            return fail(cudaErrorInvalidValue);
        if (cudaError_t e = put_node(out, g, after, n, cudaGraphNodeTypeConditional, nullptr)) return e;
        (*out)->given = *p;
        for (unsigned i = 0; i < c.size; ++i) (*out)->bodies.push_back(std::make_shared<cudaGraph>());
        (*out)->name_bodies();
        c.phGraph_out = (*out)->body_list.data();
        return cudaSuccess;
    }
    default: return fail(cudaErrorNotSupported);
    }
}
cudaError_t cudaDeviceGetGraphMemAttribute(int device, enum cudaGraphMemAttributeType type, void* value) {
    if (!value || unsigned(type) > 3 || !device_ok(device)) return fail(cudaErrorInvalidValue);
    size_t n = 0;
    std::lock_guard guard(graph_memory_lock);
    for (auto& [p, m] : graph_memory) n += m->size;
    static size_t high = 0;
    if (n > high) high = n;
    *(size_t*)value = type & 1 ? high : n;
    return cudaSuccess;
}
cudaError_t cudaDeviceSetGraphMemAttribute(int device, enum cudaGraphMemAttributeType type, void*) {
    return unsigned(type) <= 3 && device_ok(device) ? cudaSuccess : fail(cudaErrorInvalidValue);
}
cudaError_t cudaDeviceGraphMemTrim(int device) {
    return device_ok(device) ? cudaSuccess : fail(cudaErrorInvalidDevice);
}
cudaError_t cudaGraphInstantiate(cudaGraphExec_t* out, cudaGraph_t g, unsigned int flags) {
    if (!out || !g) return fail(cudaErrorInvalidValue);
    auto* x = new cudaGraphExec;
    x->flags = flags;
    if (!collect(g, *x)) return delete x, fail(cudaErrorInvalidValue);
    *out = x;
    return cudaSuccess;
}
cudaError_t cudaGraphInstantiateWithParams(cudaGraphExec_t* out, cudaGraph_t g, cudaGraphInstantiateParams* p) {
    if (!p) return fail(cudaErrorInvalidValue);
    const cudaError_t e = cudaGraphInstantiate(out, g, (unsigned)p->flags);
    p->errNode_out = nullptr, p->result_out = e ? cudaGraphInstantiateInvalidStructure : cudaGraphInstantiateSuccess;
    return e;
}
cudaError_t cudaGraphExecGetFlags(cudaGraphExec_t x, unsigned int* flags) {
    if (!x || !flags) return fail(cudaErrorInvalidValue);
    *flags = x->flags;
    return cudaSuccess;
}
static cudaGraphExecUpdateResult match_step(const GraphStep& original, GraphStep& replacement) {
    if (original.type != replacement.type) return cudaGraphExecUpdateErrorNodeTypeChanged;
    replacement.node = original.node;
    replacement.enabled = original.enabled;
    if (!original.bodies) return cudaGraphExecUpdateSuccess;
    if (original.bodies->size() != replacement.bodies->size()) return cudaGraphExecUpdateErrorTopologyChanged;
    for (size_t i = 0; i < original.bodies->size(); ++i) {
        const auto& body = (*original.bodies)[i];
        auto& next = (*replacement.bodies)[i];
        if (body.size() != next.size()) return cudaGraphExecUpdateErrorTopologyChanged;
        for (size_t j = 0; j < body.size(); ++j)
            if (const auto error = match_step(body[j], next[j])) return error;
    }
    return cudaGraphExecUpdateSuccess;
}
cudaError_t cudaGraphExecUpdate(cudaGraphExec_t x, cudaGraph_t g, cudaGraphExecUpdateResultInfo* info) {
    if (!x || !g) return fail(cudaErrorInvalidValue);
    cudaGraphExec next;
    cudaGraphExecUpdateResult result = cudaGraphExecUpdateSuccess;
    if (!collect(g, next) || next.steps.size() != x->steps.size()) result = cudaGraphExecUpdateErrorTopologyChanged;
    for (size_t i = 0; !result && i < x->steps.size(); ++i) result = match_step(x->steps[i], next.steps[i]);
    if (info) *info = {result, nullptr, nullptr};
    if (result) return fail(cudaErrorGraphExecUpdateFailure);
    give_back(std::move(x->objects), *x);
    (GraphKeeps&)*x = std::move(next);
    x->steps = std::move(next.steps);
    x->changed();
    return cudaSuccess;
}
static GraphStep* step_of(std::vector<GraphStep>& steps, const cudaGraphNode* node) {
    for (GraphStep& step : steps) {
        if (step.node == node) return &step;
        if (!step.bodies) continue;
        for (auto& body : *step.bodies)
            if (GraphStep* found = step_of(body, node)) return found;
    }
    return nullptr;
}
static GraphStep* step_of(cudaGraphExec_t executable, const cudaGraphNode* node) {
    return executable ? step_of(executable->steps, node) : nullptr;
}
static cudaError_t set_step(cudaGraphExec_t x, cudaGraphNode_t node, cudaGraphNodeType type, Operation run) {
    GraphStep* step = step_of(x, node);
    if (!step || step->type != type) return fail(cudaErrorInvalidValue);
    step->run = std::move(run);
    x->changed();
    return cudaSuccess;
}
static bool set_driver_kernel(cudaGraphExec& x, const GraphStep& step, const cudaKernelNodeParams& p) {
    if (!x.driver) return true;
    if (x.driver_context != context || !step.driver_node || !step.enabled) return false;
    Guard guard(state().lock);
    CUDA_KERNEL_NODE_PARAMS k{};
    const dim3 grid = p.gridDim, block = p.blockDim;
    k.gridDimX = grid.x;
    k.gridDimY = grid.y;
    k.gridDimZ = grid.z;
    k.blockDimX = block.x;
    k.blockDimY = block.y;
    k.blockDimZ = block.z;
    k.sharedMemBytes = p.sharedMemBytes, k.kernelParams = p.kernelParams;
    return !gpu_function(p.func, (void**)&k.func)
        && !GPU(cuGraphExecKernelNodeSetParams_v2, x.driver.get(), step.driver_node, &k);
}
cudaError_t cudaGraphExecKernelNodeSetParams(cudaGraphExec_t x, cudaGraphNode_t node,
                                             const struct cudaKernelNodeParams* p) {
    const KernelNodeParams k(p);
    if (k.error) return fail(k.error);
    if (GraphStep* step = step_of(x, node);
        step && step->type == cudaGraphNodeTypeKernel && node->attributes.empty() && set_driver_kernel(*x, *step, k))
        return step->run = k.run, cudaSuccess;
    return node ? set_step(x, node, cudaGraphNodeTypeKernel, with_attributes(k.run, node))
        : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphExecChildGraphNodeSetParams(cudaGraphExec_t x, cudaGraphNode_t node, cudaGraph_t child) {
    cudaGraphExec was, next;
    if (!x || !node || !node->child || !child || !collect(node->child.get(), was) || !collect(child, next)
        || was.steps.size() != next.steps.size())
        return fail(cudaErrorInvalidValue);
    std::vector<GraphStep*> targets;
    for (size_t i = 0; i < was.steps.size(); ++i) {
        GraphStep* target = step_of(x, was.steps[i].node);
        if (!target || match_step(*target, next.steps[i])) return fail(cudaErrorInvalidValue);
        targets.push_back(target);
    }
    for (size_t i = 0; i < targets.size(); ++i) {
        targets[i]->run = std::move(next.steps[i].run);
        targets[i]->bodies = std::move(next.steps[i].bodies);
    }
    x->changed();
    x->add(next);
    return cudaSuccess;
}
cudaError_t cudaGraphNodeSetEnabled(cudaGraphExec_t x, cudaGraphNode_t node, unsigned int enabled) {
    GraphStep* step = step_of(x, node);
    if (!step || step->type > cudaGraphNodeTypeMemset) return fail(cudaErrorInvalidValue);
    step->enabled = enabled != 0;
    x->changed();
    return cudaSuccess;
}
cudaError_t cudaGraphNodeGetEnabled(cudaGraphExec_t x, cudaGraphNode_t node, unsigned int* enabled) {
    const GraphStep* step = step_of(x, node);
    if (!step || step->type > cudaGraphNodeTypeMemset || !enabled) return fail(cudaErrorInvalidValue);
    *enabled = step->enabled;
    return cudaSuccess;
}
cudaError_t cudaGraphKernelNodeSetParams(cudaGraphNode_t node, const struct cudaKernelNodeParams* p) {
    if (!node) return fail(cudaErrorInvalidValue);
    const KernelNodeParams k(p);
    if (k.error) return fail(k.error);
    node->run = k.run;
    remember_kernel(node, k);
    return cudaSuccess;
}
cudaError_t cudaGraphKernelNodeGetParams(cudaGraphNode_t node, struct cudaKernelNodeParams* p) {
    if (!is(node, cudaGraphNodeTypeKernel, p) || !node->given.kernel.func) return fail(cudaErrorInvalidValue);
    const cudaKernelNodeParamsV2& k = node->given.kernel;
    *p = {k.func, k.gridDim, k.blockDim, k.sharedMemBytes, node->arg_ptrs.data(), nullptr};
    return cudaSuccess;
}
cudaError_t cudaGraphMemcpyNodeGetParams(cudaGraphNode_t node, struct cudaMemcpy3DParms* p) {
    if (!is(node, cudaGraphNodeTypeMemcpy, p) || !node->given.memcpy.copyParams.extent.width)
        return fail(cudaErrorInvalidValue);
    *p = node->given.memcpy.copyParams;
    return cudaSuccess;
}
cudaError_t cudaGraphMemcpyNodeSetParams(cudaGraphNode_t node, const struct cudaMemcpy3DParms* p) {
    if (!is(node, cudaGraphNodeTypeMemcpy, p)) return fail(cudaErrorInvalidValue);
    node->run = memcpy_operation(*p), node->given.memcpy.copyParams = *p;
    return cudaSuccess;
}
cudaError_t cudaGraphMemcpyNodeSetParams1D(cudaGraphNode_t node, void* dst, const void* src, size_t count,
                                           enum cudaMemcpyKind kind) {
    const cudaMemcpy3DParms p = linear_copy(dst, src, count, kind);
    if (!is(node, cudaGraphNodeTypeMemcpy, &p)) return fail(cudaErrorInvalidValue);
    node->run = [=](cudaStream_t s) { return copy(dst, src, count, kind, &s); }, node->given.memcpy.copyParams = p;
    return cudaSuccess;
}
cudaError_t cudaGraphExecMemcpyNodeSetParams(cudaGraphExec_t x, cudaGraphNode_t node, struct cudaMemcpy3DParms* p) {
    return p ? set_step(x, node, cudaGraphNodeTypeMemcpy, memcpy_operation(*p)) : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphExecMemcpyNodeSetParams1D(cudaGraphExec_t x, cudaGraphNode_t node, void* dst, const void* src,
                                               size_t count, enum cudaMemcpyKind kind) {
    return set_step(x, node, cudaGraphNodeTypeMemcpy, [=](cudaStream_t s) { return copy(dst, src, count, kind, &s); });
}
cudaError_t cudaGraphMemsetNodeGetParams(cudaGraphNode_t node, struct cudaMemsetParams* p) {
    if (!is(node, cudaGraphNodeTypeMemset, p) || !node->given.memset.elementSize) return fail(cudaErrorInvalidValue);
    *p = plain(node->given.memset);
    return cudaSuccess;
}
cudaError_t cudaGraphMemsetNodeSetParams(cudaGraphNode_t node, const struct cudaMemsetParams* p) {
    if (!is(node, cudaGraphNodeTypeMemset, p)) return fail(cudaErrorInvalidValue);
    node->run = [c = *p](cudaStream_t s) { return set_elements(c, s); };
    node->given.memset = {p->dst, p->pitch, p->value, p->elementSize, p->width, p->height};
    return cudaSuccess;
}
cudaError_t cudaGraphExecMemsetNodeSetParams(cudaGraphExec_t x, cudaGraphNode_t node,
                                             const struct cudaMemsetParams* p) {
    return p ? set_step(x, node, cudaGraphNodeTypeMemset, [c = *p](cudaStream_t s) {
        return set_elements(c, s);
    }) : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphHostNodeGetParams(cudaGraphNode_t node, struct cudaHostNodeParams* p) {
    if (!is(node, cudaGraphNodeTypeHost, p) || !node->given.host.fn) return fail(cudaErrorInvalidValue);
    *p = plain(node->given.host);
    return cudaSuccess;
}
cudaError_t cudaGraphHostNodeSetParams(cudaGraphNode_t node, const struct cudaHostNodeParams* p) {
    if (!is(node, cudaGraphNodeTypeHost, p) || !p->fn) return fail(cudaErrorInvalidValue);
    node->run = [c = *p](cudaStream_t s) { return cudaLaunchHostFunc(s, c.fn, c.userData); };
    node->given.host = {p->fn, p->userData};
    return cudaSuccess;
}
cudaError_t cudaGraphExecHostNodeSetParams(cudaGraphExec_t x, cudaGraphNode_t node,
                                           const struct cudaHostNodeParams* p) {
    if (!p || !p->fn) return fail(cudaErrorInvalidValue);
    return set_step(x, node, cudaGraphNodeTypeHost, [c = *p](cudaStream_t s) {
        return cudaLaunchHostFunc(s, c.fn, c.userData);
    });
}
cudaError_t cudaGraphExecEventRecordNodeSetEvent(cudaGraphExec_t x, cudaGraphNode_t node, cudaEvent_t event) {
    return event
        ? set_step(x, node, cudaGraphNodeTypeEventRecord, event_operation(cudaGraphNodeTypeEventRecord, event))
        : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphExecEventWaitNodeSetEvent(cudaGraphExec_t x, cudaGraphNode_t node, cudaEvent_t event) {
    return event ? set_step(x, node, cudaGraphNodeTypeWaitEvent, event_operation(cudaGraphNodeTypeWaitEvent, event))
        : fail(cudaErrorInvalidValue);
}
static cudaError_t set_params(cudaGraphExec_t x, cudaGraphNode_t node, struct cudaGraphNodeParams* p) {
    if (!is(node, p ? p->type : cudaGraphNodeTypeEmpty, p)) return fail(cudaErrorInvalidValue);
    switch (p->type) {
    case cudaGraphNodeTypeKernel: {
        const cudaKernelNodeParams k = plain(p->kernel);
        return x ? cudaGraphExecKernelNodeSetParams(x, node, &k) : cudaGraphKernelNodeSetParams(node, &k);
    }
    case cudaGraphNodeTypeMemcpy:
        return x ? cudaGraphExecMemcpyNodeSetParams(x, node, &p->memcpy.copyParams)
            : cudaGraphMemcpyNodeSetParams(node, &p->memcpy.copyParams);
    case cudaGraphNodeTypeMemset: {
        const cudaMemsetParams m = plain(p->memset);
        return x ? cudaGraphExecMemsetNodeSetParams(x, node, &m) : cudaGraphMemsetNodeSetParams(node, &m);
    }
    case cudaGraphNodeTypeHost: {
        const cudaHostNodeParams h = plain(p->host);
        return x ? cudaGraphExecHostNodeSetParams(x, node, &h) : cudaGraphHostNodeSetParams(node, &h);
    }
    case cudaGraphNodeTypeEventRecord:
        return x ? cudaGraphExecEventRecordNodeSetEvent(x, node, p->eventRecord.event)
            : cudaGraphEventRecordNodeSetEvent(node, p->eventRecord.event);
    case cudaGraphNodeTypeWaitEvent:
        return x ? cudaGraphExecEventWaitNodeSetEvent(x, node, p->eventWait.event)
            : cudaGraphEventWaitNodeSetEvent(node, p->eventWait.event);
    case cudaGraphNodeTypeGraph:
        return x ? cudaGraphExecChildGraphNodeSetParams(x, node, p->graph.graph) : fail(cudaErrorNotSupported);
    default: return fail(cudaErrorNotSupported);
    }
}
cudaError_t cudaGraphNodeSetParams(cudaGraphNode_t node, struct cudaGraphNodeParams* p) {
    return set_params(nullptr, node, p);
}
cudaError_t cudaGraphExecNodeSetParams(cudaGraphExec_t x, cudaGraphNode_t node, struct cudaGraphNodeParams* p) {
    return x ? set_params(x, node, p) : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphKernelNodeSetAttribute(cudaGraphNode_t node, enum cudaLaunchAttributeID a,
                                            const cudaLaunchAttributeValue* v) {
    if (!is(node, cudaGraphNodeTypeKernel, v)) return fail(cudaErrorInvalidValue);
    node->attributes[a] = *v;
    return cudaSuccess;
}
cudaError_t cudaGraphKernelNodeGetAttribute(cudaGraphNode_t node, enum cudaLaunchAttributeID a,
                                            cudaLaunchAttributeValue* v) {
    if (!is(node, cudaGraphNodeTypeKernel, v)) return fail(cudaErrorInvalidValue);
    const auto it = node->attributes.find(a);
    *v = it == node->attributes.end() ? cudaLaunchAttributeValue{} : it->second;
    return cudaSuccess;
}
cudaError_t cudaGraphKernelNodeCopyAttributes(cudaGraphNode_t to, cudaGraphNode_t from) {
    if (!is(to, cudaGraphNodeTypeKernel, from) || from->type != cudaGraphNodeTypeKernel)
        return fail(cudaErrorInvalidValue);
    to->attributes = from->attributes;
    return cudaSuccess;
}
static cudaError_t give_nodes(const std::vector<cudaGraphNode*>& from, cudaGraphNode_t* out, size_t* n) {
    if (!n) return fail(cudaErrorInvalidValue);
    if (out)
        for (size_t i = 0; i < *n; ++i) out[i] = i < from.size() ? from[i] : nullptr;
    if (!out || *n > from.size()) *n = from.size();
    return cudaSuccess;
}
static std::vector<cudaGraphNode*> dependents(cudaGraph_t g, cudaGraphNode_t of) {
    std::vector<cudaGraphNode*> r;
    for (cudaGraphNode* n : g->nodes)
        if (of ? std::find(n->after.begin(), n->after.end(), of) != n->after.end() : n->after.empty()) r.push_back(n);
    return r;
}
static cudaGraph_t graph_of(cudaGraphNode_t node) { return node ? node->graph : nullptr; }
cudaError_t cudaGraphGetRootNodes(cudaGraph_t g, cudaGraphNode_t* out, size_t* n) {
    return g ? give_nodes(dependents(g, nullptr), out, n) : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphNodeGetDependencies(cudaGraphNode_t node, cudaGraphNode_t* out, size_t* n) {
    return node ? give_nodes(node->after, out, n) : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphNodeGetDependentNodes(cudaGraphNode_t node, cudaGraphNode_t* out, size_t* n) {
    return graph_of(node) ? give_nodes(dependents(graph_of(node), node), out, n) : fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphGetEdges(cudaGraph_t g, cudaGraphNode_t* from, cudaGraphNode_t* to, size_t* n) {
    if (!g || !n || !from != !to) return fail(cudaErrorInvalidValue);
    std::vector<cudaGraphNode*> a, b;
    for (cudaGraphNode* x : g->nodes)
        for (cudaGraphNode* d : x->after) a.push_back(d), b.push_back(x);
    size_t m = *n;
    give_nodes(a, from, n);
    return give_nodes(b, to, &m);
}
cudaError_t cudaGraphRemoveDependencies(cudaGraph_t g, const cudaGraphNode_t* from, const cudaGraphNode_t* to,
                                        size_t n) {
    if (!g || (n && (!from || !to))) return fail(cudaErrorInvalidValue);
    for (size_t i = 0; i < n; ++i) {
        auto at = std::find(to[i]->after.begin(), to[i]->after.end(), from[i]);
        if (at == to[i]->after.end()) return fail(cudaErrorInvalidValue);
        to[i]->after.erase(at);
    }
    return cudaSuccess;
}
cudaError_t cudaGraphNodeFindInClone(cudaGraphNode_t* out, cudaGraphNode_t original, cudaGraph_t clone) {
    if (!out || !original || !clone) return fail(cudaErrorInvalidValue);
    for (cudaGraphNode* n : clone->nodes)
        if (n->original == original) return *out = n, cudaSuccess;
    return fail(cudaErrorInvalidValue);
}
cudaError_t cudaGraphDestroyNode(cudaGraphNode_t node) {
    cudaGraph_t g = graph_of(node);
    if (!g || node->type == cudaGraphNodeTypeMemAlloc || node->type == cudaGraphNodeTypeMemFree)
        return fail(cudaErrorInvalidValue);
    for (cudaGraphNode* n : g->nodes)
        n->after.erase(std::remove(n->after.begin(), n->after.end(), node), n->after.end());
    g->nodes.erase(std::remove(g->nodes.begin(), g->nodes.end(), node), g->nodes.end());
    delete node;
    return cudaSuccess;
}
cudaError_t cudaGraphLaunch(cudaGraphExec_t x, cudaStream_t s) {
    if (const auto error = check_capture(CaptureUse::Callback, s)) return error;
    if (!x) return fail(cudaErrorInvalidValue);
    std::lock_guard guard(x->launching);
    if (++x->launches == 4) make_driver_graph(*x);
    const bool by_steps = !x->driver || x->driver_context != context;
    if (x->ended && (by_steps || x->stepped))
        if (cudaError_t e = GPU(cuStreamWaitEvent, s, x->ended.get(), 0)) return fail(e);
    for (GraphCondition& c : x->conditions)
        if (c.assign)
            if (cudaError_t e = copy((void*)c.handle, &c.value, sizeof c.value, cudaMemcpyHostToDevice, &s))
                return fail(e);
    if (!by_steps && gpu()->prints) flush_program();
    const GivesWork work;
    x->stepped = by_steps;
    for (const auto& m : x->memory)
        if (m->of_node && !m->freed_by) m->left = true;
    const cudaError_t e = by_steps ? run_steps(x->steps, s) : GPU(cuGraphLaunch, x->driver.get(), s);
    const cudaError_t end = mark_end(*x, s);
    if (!e)
        for (void* p : x->frees) release(p, false);
    return fail(e ? e : end);
}
cudaError_t cudaGraphExecDestroy(cudaGraphExec_t x) {
    if (!x) return fail(cudaErrorInvalidValue);
    give_back(std::move(x->objects), *x);
    delete x;
    return cudaSuccess;
}
cudaError_t cudaThreadExchangeStreamCaptureMode(cudaStreamCaptureMode* mode) {
    if (!mode || unsigned(*mode) > cudaStreamCaptureModeRelaxed) return fail(cudaErrorInvalidValue);
    std::swap(*mode, capture_mode);
    return cudaSuccess;
}
static cudaError_t begin_capture(cudaStream_t s, cudaStreamCaptureMode mode, cudaGraph_t graph,
                                 const cudaGraphNode_t* after, size_t count) {
    if (!stream_of(s) || s == cudaStreamLegacy || unsigned(mode) > cudaStreamCaptureModeRelaxed)
        return fail(cudaErrorInvalidValue);
    Guard guard(state().lock);
    if (captures.contains(s)) return fail(cudaErrorIllegalState);
    unsigned flags;
    if (const auto error = cudaStreamGetFlags(s, &flags)) return error;
    auto& capture = captures[s];
    capture = {graph ? graph : new cudaGraph, {}, mode, std::this_thread::get_id(), current_device,
               !(flags & cudaStreamNonBlocking), graph != nullptr};
    capture.join(after, count);
    capturing = true;
    return cudaSuccess;
}
cudaError_t cudaStreamBeginCapture(cudaStream_t s, enum cudaStreamCaptureMode mode) {
    return begin_capture(s, mode, nullptr, nullptr, 0);
}
static bool nodes_of(const cudaGraph* g, const cudaGraphNode_t* nodes, size_t n) {
    return !n || (nodes && std::all_of(nodes, nodes + n, [&](const cudaGraphNode* x) { return x && x->graph == g; }));
}
cudaError_t cudaStreamBeginCaptureToGraph(cudaStream_t s, cudaGraph_t g, const cudaGraphNode_t* after,
                                          const cudaGraphEdgeData*, size_t n, enum cudaStreamCaptureMode mode) {
    if (!g || !nodes_of(g, after, n)) return fail(cudaErrorInvalidValue);
    return begin_capture(s, mode, g, after, n);
}
cudaError_t cudaStreamGetCaptureInfo_v3(cudaStream_t s, enum cudaStreamCaptureStatus* status, unsigned long long* id,
                                        cudaGraph_t* g, const cudaGraphNode_t** after, const cudaGraphEdgeData** edges,
                                        size_t* n) {
    Guard guard(state().lock);
    auto it = captures.find(s);
    Capture* now = it == captures.end() ? nullptr : &it->second;
    if (!status) return fail(cudaErrorInvalidValue);
    if (const auto error = check_capture(CaptureUse::Inspect, s)) return error;
    if (now && now->graph->invalidated) return *status = cudaStreamCaptureStatusInvalidated, cudaSuccess;
    *status = now ? cudaStreamCaptureStatusActive : cudaStreamCaptureStatusNone;
    if (id) *id = (unsigned long long)(now ? now->graph : nullptr);
    if (g) *g = now ? now->graph : nullptr;
    if (edges) *edges = nullptr;
    if (after) *after = now ? now->after.data() : nullptr;
    if (n) *n = now ? now->after.size() : 0;
    return cudaSuccess;
}
cudaError_t cudaStreamUpdateCaptureDependencies(cudaStream_t s, cudaGraphNode_t* after, const cudaGraphEdgeData*,
                                                size_t n, unsigned int flags) {
    Guard guard(state().lock);
    auto it = captures.find(s);
    if (it == captures.end()) return fail(cudaErrorIllegalState);
    Capture& c = it->second;
    if (flags > cudaStreamSetCaptureDependencies || !nodes_of(c.graph, after, n)) return fail(cudaErrorInvalidValue);
    const std::vector<cudaGraphNode*> nodes(after, after + n);
    if (flags == cudaStreamSetCaptureDependencies) c.after.clear();
    c.join(nodes.data(), n);
    return cudaSuccess;
}
cudaError_t cudaStreamEndCapture(cudaStream_t s, cudaGraph_t* g) {
    Guard guard(state().lock);
    auto it = captures.find(s);
    if (it == captures.end()) return fail(cudaErrorIllegalState);
    cudaGraph* done = it->second.graph;
    const bool borrowed = it->second.borrowed;
    std::erase_if(captures, [&](const auto& c) { return c.second.graph == done; });
    std::erase_if(capture_events, [&](const auto& c) { return c.second.graph == done; });
    capturing = !captures.empty();
    if (done->invalidated) {
        if (g) *g = nullptr;
        if (borrowed) done->invalidated = false;
        else delete done;
        return fail(cudaErrorStreamCaptureInvalidated);
    }
    if (g) *g = done;
    return cudaSuccess;
}
cudaError_t cudaStreamIsCapturing(cudaStream_t s, enum cudaStreamCaptureStatus* status) {
    return cudaStreamGetCaptureInfo_v3(s, status, nullptr, nullptr, nullptr, nullptr, nullptr);
}

bool __ftl_cuda_library_begin() {
    if (!capturing.load(std::memory_order_acquire)) return false;
    Guard guard(state().lock);
    for (const auto& [on, capture] : captures) {
        const cudaStream_t s = on.handle ? on.handle : cudaStreamPerThread;
        if (capture.owner == std::this_thread::get_id() && capture.device == current_device
            && !GPU(cuStreamBeginCapture_v2, s, int(CU_STREAM_CAPTURE_MODE_RELAXED)))
            library_streams.push_back(s);
    }
    return !library_streams.empty();
}
void __ftl_cuda_library_end() {
    for (cudaStream_t s : library_streams) {
        void* graph = nullptr;
        size_t nodes = 0;
        cudaError_t e = GPU(cuStreamEndCapture, s, &graph);
        if (graph) {
            const auto work = std::make_shared<LibraryWork>(graph);
            if (!e) e = GPU(cuGraphGetNodes, graph, nullptr, &nodes);
            if (!e && nodes) e = GPU(cuGraphInstantiateWithFlags, &work->exec, graph, 0);
            if (work->exec) captured(s, cudaGraphNodeTypeGraph, [work](cudaStream_t on) { return work->run(on); });
        }
        if (e) {
            Guard guard(state().lock);
            if (const auto it = captures.find(s); it != captures.end()) it->second.graph->invalidated = true;
        }
    }
    library_streams.clear();
}

}

GraphMemory::~GraphMemory() {
    if (!p) return;
    {
        std::lock_guard guard(graph_memory_lock);
        graph_memory.erase(p);
    }
    if (!left) release(p, false);
}

#define cu(...) __ftl_driver_call{}.translate(__VA_ARGS__)

extern "C" void __ftl_cuda_fresh() {
    last_error = cudaSuccess, current_device = 0, context = nullptr, cooperative = false;
    bind_context(), used_contexts.clear(), configs.clear(), thread_streams.clear();
    capture_mode = cudaStreamCaptureModeGlobal;
}
extern "C" void __ftl_cuda_finish() {
    if (__ftl_cuda_work.given != __ftl_cuda_work.waited_for && gpu()->prints
        && (context || gpu()->primary[current_device]))
        cudaDeviceSynchronize();
}

extern "C" {

CUresult cuInit(unsigned int flags) {
    return FORWARD(cuInit, flags);
}
CUresult cuDriverGetVersion(int* v) { return cu(cudaDriverGetVersion(v)); }
CUresult cuGetErrorString(CUresult e, const char** s) {
    if (!s) return CUDA_ERROR_INVALID_VALUE;
    *s = cudaGetErrorString(cudaError_t(int(e)));
    return CUDA_SUCCESS;
}
CUresult cuGetErrorName(CUresult e, const char** s) {
    if (!s) return CUDA_ERROR_INVALID_VALUE;
    if (gpu()->error_name) return CUresult(int(hostdl::invoke(gpu()->error_name, int(e), s)));
    *s = e == CUDA_ERROR_NO_DEVICE ? "CUDA_ERROR_NO_DEVICE" : "unrecognized error code";
    return CUDA_SUCCESS;
}
CUresult cuDeviceGet(CUdevice* d, int ordinal) {
    return FORWARD(cuDeviceGet, d, ordinal);
}
CUresult cuDeviceGetCount(int* n) {
    return FORWARD(cuDeviceGetCount, n);
}
CUresult cuDeviceGetName(char* name, int len, CUdevice d) {
    return FORWARD(cuDeviceGetName, name, len, d);
}
CUresult cuDeviceTotalMem(size_t* n, CUdevice d) {
    return FORWARD(cuDeviceTotalMem_v2, n, d);
}
CUresult cuDeviceGetAttribute(int* v, CUdevice_attribute a, CUdevice d) {
    return FORWARD(cuDeviceGetAttribute, v, int(a), d);
}
CUresult cuDeviceComputeCapability(int* major, int* minor, CUdevice d) {
    return FORWARD(cuDeviceComputeCapability, major, minor, d);
}
template <class F> static CUresult change_context(F f) {
    return CUresult(int(in_driver([&] {
        cudaError_t e = f();
        void* now = nullptr;
        DRIVER(cuCtxGetCurrent, &now);
        if (now) DRIVER(cuCtxGetDevice, &current_device);
        see_context(now);
        context = bound = now, resets_seen = gpu()->resets;
        if (unsigned version; now && DRIVER(cuCtxGetApiVersion, now, &version)) context = bound = nullptr;
        return e;
    })));
}
CUresult cuCtxCreate(CUcontext* c, unsigned int flags, CUdevice d) {
    return change_context([&] { return DRIVER(cuCtxCreate_v2, c, flags, d); });
}
CUresult cuCtxDestroy(CUcontext c) {
    const CUresult e = change_context([&] { return DRIVER(cuCtxDestroy_v2, c); });
    Guard guard(state().lock);
    if (e == CUDA_SUCCESS) forget_context(c);
    return e;
}
CUresult cuCtxPushCurrent(CUcontext c) {
    return change_context([&] { return DRIVER(cuCtxPushCurrent_v2, c); });
}
CUresult cuCtxPopCurrent(CUcontext* c) {
    return change_context([&] { return DRIVER(cuCtxPopCurrent_v2, c); });
}
CUresult cuCtxSetCurrent(CUcontext c) {
    return change_context([&] { return DRIVER(cuCtxSetCurrent, c); });
}
CUresult cuCtxGetCurrent(CUcontext* c) {
    return FORWARD(cuCtxGetCurrent, c);
}
CUresult cuCtxGetId(CUcontext c, unsigned long long* id) {
    return FORWARD(cuCtxGetId, c, id);
}
CUresult cuCtxGetDevice(CUdevice* d) {
    return FORWARD(cuCtxGetDevice, d);
}
CUresult cuStreamGetCtx(CUstream s, CUcontext* c) {
    return FORWARD(cuStreamGetCtx, s, c);
}
CUresult cuCtxSynchronize(void) {
    return cu(cudaDeviceSynchronize());
}
CUresult cuDevicePrimaryCtxRetain(CUcontext* c, CUdevice d) {
    return FORWARD(cuDevicePrimaryCtxRetain, c, d);
}
CUresult cuDevicePrimaryCtxGetState(CUdevice d, unsigned int* flags, int* active) {
    return FORWARD(cuDevicePrimaryCtxGetState, d, flags, active);
}
CUresult cuDevicePrimaryCtxSetFlags(CUdevice d, unsigned int flags) {
    return device_ok(d) ? cu(set_device_flags(d, flags)) : CUDA_ERROR_INVALID_DEVICE;
}
CUresult cuDevicePrimaryCtxReset(CUdevice d) { return device_ok(d) ? cu(reset_device(d)) : CUDA_ERROR_INVALID_DEVICE; }
CUresult cuDevicePrimaryCtxRelease(CUdevice d) {
    return FORWARD(cuDevicePrimaryCtxRelease_v2, d);
}

CUresult cuModuleLoadDataEx(CUmodule* out, const void* image, unsigned int n, CUjit_option* options, void** values) {
    if (!out || !image) return CUDA_ERROR_INVALID_VALUE;
    gpu()->prints = true;
    return FORWARD(cuModuleLoadDataEx, out, image, n, options, values);
}
CUresult cuModuleLoadData(CUmodule* out, const void* image) {
    return cuModuleLoadDataEx(out, image, 0, nullptr, nullptr);
}
CUresult cuModuleLoad(CUmodule* out, const char* path) {
    FILE* f = path ? fopen(path, "rb") : nullptr;
    if (!f) return CUDA_ERROR_FILE_NOT_FOUND;
    fclose(f);
    gpu()->prints = true;
    return FORWARD(cuModuleLoad, out, path);
}
CUresult cuModuleUnload(CUmodule m) {
    return FORWARD(cuModuleUnload, m);
}
CUresult cuModuleGetFunction(CUfunction* out, CUmodule m, const char* name) {
    return FORWARD(cuModuleGetFunction, out, m, name);
}
CUresult cuModuleGetFunctionCount(unsigned int* count, CUmodule m) {
    return FORWARD(cuModuleGetFunctionCount, count, m);
}
CUresult cuModuleEnumerateFunctions(CUfunction* functions, unsigned int n, CUmodule m) {
    return FORWARD(cuModuleEnumerateFunctions, functions, n, m);
}
cudaError_t cudaGetFuncBySymbol(cudaFunction_t* out, const void* symbol) {
    if (!out || !symbol) return fail(cudaErrorInvalidValue);
    return fail(gpu_function(symbol, (void**)out));
}
cudaError_t cudaKernelSetAttributeForDevice(cudaKernel_t kernel, enum cudaFuncAttribute attribute, int value,
                                            int device) {
    if (!device_ok(device)) return fail(cudaErrorInvalidDevice);
    if (library_kernel(kernel)) {
        const int id = attribute == cudaFuncAttributeSharedMemoryMode ? int(CU_FUNC_ATTRIBUTE_SHARED_MEMORY_MODE)
            : int(attribute);
        return fail(GPU(cuKernelSetAttribute, id, value, kernel, device));
    }
    const auto* entry = kernel_symbol(kernel);
    if (!entry || entry != static_cast<const void*>(kernel)) return fail(cudaErrorInvalidDeviceFunction);
    if (device == current_device) return cudaFuncSetAttribute(entry->host, attribute, value);

    void* primary = nullptr;
    if (const cudaError_t error = retain_primary(device, &primary)) return fail(error);
    void* const previous = context;
    context = primary;
    const cudaError_t error = cudaFuncSetAttribute(entry->host, attribute, value);
    context = previous;
    const cudaError_t restored = bind_context();
    return error ? error : fail(restored);
}
cudaError_t cudaGetKernel(cudaKernel_t* kernel, const void* symbol) {
    if (!kernel) return fail(cudaErrorInvalidValue);
    const auto* entry = kernel_symbol(symbol);
    if (!entry || entry->host != symbol) return fail(cudaErrorInvalidDeviceFunction);
    Guard guard(state().lock);
    if (const cudaError_t error = load_module()) return fail(error);
    cudaFunction_t function;
    if (const cudaError_t error = cudaGetFuncBySymbol(&function, symbol)) return error;
    state().kernels[entry] = state().kernels.at(symbol);
    *kernel = reinterpret_cast<cudaKernel_t>(const_cast<__ftl_cuda_symbol*>(entry));
    return cudaSuccess;
}
CUresult cuKernelGetFunction(CUfunction* function, CUkernel kernel) {
    if (!function || !kernel) return CUDA_ERROR_INVALID_VALUE;
    if (library_kernel(kernel)) return cu(GPU(cuKernelGetFunction, function, kernel));
    if (kernel_symbol(kernel)) return cu(cudaGetFuncBySymbol(function, kernel));
    *function = reinterpret_cast<CUfunction>(kernel);
    return CUDA_SUCCESS;
}
CUresult cuKernelGetName(const char** name, CUkernel kernel) {
    if (!name) return CUDA_ERROR_INVALID_VALUE;
    if (library_kernel(kernel)) return cu(GPU(cuKernelGetName, name, kernel));
    CUfunction function;
    if (const CUresult error = cuKernelGetFunction(&function, kernel)) return error;
    return FORWARD(cuFuncGetName, name, function);
}
cudaError_t cudaFuncGetName(const char** name, const void* symbol) {
    if (!name) return fail(cudaErrorInvalidValue);
    if (!symbol) return fail(cudaErrorInvalidDeviceFunction);
    cudaFunction_t function;
    if (const cudaError_t error = cudaGetFuncBySymbol(&function, symbol)) return error;
    return fail(GPU(cuFuncGetName, name, function));
}
cudaError_t cudaFuncGetParamInfo(const void* symbol, size_t index, size_t* offset, size_t* size) {
    if (!offset) return fail(cudaErrorInvalidValue);
    if (!symbol) return fail(cudaErrorInvalidDeviceFunction);
    cudaFunction_t function;
    if (const cudaError_t error = cudaGetFuncBySymbol(&function, symbol)) return error;
    return fail(GPU(cuFuncGetParamInfo, function, index, offset, size));
}
CUresult cuModuleGetGlobal(CUdeviceptr* p, size_t* bytes, CUmodule m, const char* name) {
    return FORWARD(cuModuleGetGlobal_v2, p, bytes, m, name);
}
CUresult cuFuncGetAttribute(int* v, CUfunction_attribute a, CUfunction f) {
    return FORWARD(cuFuncGetAttribute, v, int(a), f);
}
CUresult cuOccupancyMaxPotentialClusterSize(int* n, CUfunction f, const CUlaunchConfig* c) {
    return FORWARD(cuOccupancyMaxPotentialClusterSize, n, f, c);
}
CUresult cuOccupancyMaxActiveClusters(int* n, CUfunction f, const CUlaunchConfig* c) {
    return FORWARD(cuOccupancyMaxActiveClusters, n, f, c);
}
CUresult cuFuncSetAttribute(CUfunction f, CUfunction_attribute a, int value) {
    {
        Guard g(state().lock);
        gpu()->attributes.erase({f, int(a)});
    }
    return FORWARD(cuFuncSetAttribute, f, int(a), value);
}
#define RECORD(STREAM, TYPE, CALL) \
    if (const auto error = cu(check_capture(CaptureUse::Work, STREAM))) return error; \
    if (captured(STREAM, TYPE, [=](CUstream on) { return cudaError_t(int(CALL)); })) return CUDA_SUCCESS
template <class Launch> static CUresult driver_launch(CUfunction f, void** args, void** extra, Launch again,
                                                      Operation& run) {
    if (!f) return CUDA_ERROR_INVALID_HANDLE;
    std::vector<std::pair<size_t, size_t>> params;
    size_t offset = 0, size = 0;
    cudaError_t e;
    while (!(e = GPU(cuFuncGetParamInfo, f, params.size(), &offset, &size))) params.emplace_back(offset, size);
    if (e != cudaErrorInvalidValue) return cu(e);
    const char* buffer = nullptr;
    for (; !args && extra && *extra != CU_LAUNCH_PARAM_END; extra += 2)
        if (extra[0] == CU_LAUNCH_PARAM_BUFFER_POINTER) buffer = (const char*)extra[1];
    if (!args && !buffer && !params.empty()) return CUDA_ERROR_INVALID_VALUE;
    std::vector<std::vector<uint64_t>> values;
    for (size_t i = 0; i < params.size(); ++i) {
        const auto [offset, size] = params[i];
        if (args && !args[i]) return CUDA_ERROR_INVALID_VALUE;
        memcpy(values.emplace_back((size + 7) / 8).data(), args ? args[i] : buffer + offset, size);
    }
    run = [=](CUstream on) {
        std::vector<void*> each;
        for (const auto& v : values) each.push_back(const_cast<uint64_t*>(v.data()));
        return cudaError_t(int(again(each.data(), on)));
    };
    return CUDA_SUCCESS;
}
template <class Launch> static CUresult record_launch(CUfunction f, CUstream stream, void** args, void** extra,
                                                      Launch again) {
    Operation run;
    if (CUresult e = driver_launch(f, args, extra, again, run)) return e;
    captured(stream, cudaGraphNodeTypeKernel, run);
    return CUDA_SUCCESS;
}
static CUresult add_kernel_node(CUgraphNode* node, CUgraph graph, const CUgraphNode* after, size_t n,
                                const CUgraphNodeParams& p) {
    const auto k = p.kernel;
    CUfunction f = k.func;
    if (!f && k.kern)
        if (CUresult e = cuKernelGetFunction(&f, k.kern)) return e;
    if (!f) return CUDA_ERROR_INVALID_HANDLE;
    if ((k.kernelParams && k.extra)
        || !good_shape({k.gridDimX, k.gridDimY, k.gridDimZ}, {k.blockDimX, k.blockDimY, k.blockDimZ}, 1024))
        return CUDA_ERROR_INVALID_VALUE;
    Operation run;
    auto launch = [=](void** args, CUstream stream) {
        return cuLaunchKernel(f, k.gridDimX, k.gridDimY, k.gridDimZ, k.blockDimX, k.blockDimY, k.blockDimZ,
                              k.sharedMemBytes, stream, args, nullptr);
    };
    if (CUresult e = driver_launch(f, k.kernelParams, k.extra, launch, run)) return e;
    return cu(put_node(node, graph, after, n, cudaGraphNodeTypeKernel, std::move(run)));
}
static CUresult add_copy_node(CUgraphNode* node, CUgraph graph, const CUgraphNode* after, size_t n,
                              const CUgraphNodeParams& p) {
    const auto c = p.memcpy.copyParams;
    auto valid = [](CUmemorytype type, const void* host, CUdeviceptr device, CUarray array) {
        if (type == CU_MEMORYTYPE_HOST) return host != nullptr;
        if (type == CU_MEMORYTYPE_ARRAY) return array != nullptr;
        return (type == CU_MEMORYTYPE_DEVICE || type == CU_MEMORYTYPE_UNIFIED) && device != 0;
    };
    if (p.memcpy.flags || p.memcpy.reserved || !c.WidthInBytes || !c.Height || !c.Depth
        || !valid(c.srcMemoryType, c.srcHost, c.srcDevice, c.srcArray)
        || !valid(c.dstMemoryType, c.dstHost, c.dstDevice, c.dstArray))
        return CUDA_ERROR_INVALID_VALUE;
    return cu(put_node(node, graph, after, n, cudaGraphNodeTypeMemcpy, [c](CUstream s) {
        return cudaError_t(int(cuMemcpy3DAsync(&c, s)));
    }));
}
CUresult cuGraphAddNode_v2(CUgraphNode* node, CUgraph graph, const CUgraphNode* after, const CUgraphEdgeData* edges,
                           size_t n, CUgraphNodeParams* p) {
    if (!p || !node || !graph || !nodes_of(graph, after, n)) return CUDA_ERROR_INVALID_VALUE;
    if (p->type == CU_GRAPH_NODE_TYPE_KERNEL) return add_kernel_node(node, graph, after, n, *p);
    if (p->type == CU_GRAPH_NODE_TYPE_MEMCPY) return add_copy_node(node, graph, after, n, *p);
    if (p->type == CU_GRAPH_NODE_TYPE_MEM_ALLOC) {
        const auto& pool = p->alloc.poolProps;
        if (pool.allocType != CU_MEM_ALLOCATION_TYPE_PINNED || pool.location.type != CU_MEM_LOCATION_TYPE_DEVICE
            || !device_ok(pool.location.id) || (p->alloc.accessDescCount && !p->alloc.accessDescs))
            return CUDA_ERROR_INVALID_VALUE;
        if (pool.handleTypes != CU_MEM_HANDLE_TYPE_NONE) return CUDA_ERROR_NOT_SUPPORTED;
    }
    return cu(cudaGraphAddNode(node, graph, after, (const cudaGraphEdgeData*)edges, n, (cudaGraphNodeParams*)p));
}
CUresult cuLaunchKernel(CUfunction f, unsigned int gx, unsigned int gy, unsigned int gz, unsigned int bx,
                        unsigned int by, unsigned int bz, unsigned int shared, CUstream stream, void** args,
                        void** extra) {
    if (!f) return CUDA_ERROR_INVALID_HANDLE;
    if (const auto error = cu(check_capture(CaptureUse::Work, stream))) return error;
    if (in_capture(stream))
        return record_launch(f, stream, args, extra, [=](void** a, CUstream on) {
            return cuLaunchKernel(f, gx, gy, gz, bx, by, bz, shared, on, a, nullptr);
        });
    flush_program();
    const GivesWork work;
    return FORWARD(cuLaunchKernel, f, gx, gy, gz, bx, by, bz, shared, stream, args, extra);
}
CUresult cuFuncSetCacheConfig(CUfunction f, CUfunc_cache) { return f ? CUDA_SUCCESS : CUDA_ERROR_INVALID_HANDLE; }
CUresult cuLaunchHostFunc(CUstream s, CUhostFn fn, void* data) { return cu(cudaLaunchHostFunc(s, fn, data)); }

CUresult cuMemAlloc(CUdeviceptr* p, size_t n) {
    return n ? cu(cudaMalloc((void**)p, n)) : CUDA_ERROR_INVALID_VALUE;
}
CUresult cuTensorMapReplaceAddress(CUtensorMap* map, void* address) {
    return FORWARD(cuTensorMapReplaceAddress, map, address);
}
CUresult cuTensorMapEncodeTiled(CUtensorMap* map, CUtensorMapDataType type, cuuint32_t rank, void* address,
                                const cuuint64_t* dim, const cuuint64_t* strides, const cuuint32_t* box,
                                const cuuint32_t* element_strides, CUtensorMapInterleave interleave,
                                CUtensorMapSwizzle swizzle, CUtensorMapL2promotion l2, CUtensorMapFloatOOBfill oob) {
    return FORWARD(cuTensorMapEncodeTiled, map, type, rank, address, dim, strides, box, element_strides, interleave,
                   swizzle, l2, oob);
}
CUresult cuTensorMapEncodeIm2col(CUtensorMap* map, CUtensorMapDataType type, cuuint32_t rank, void* address,
                                 const cuuint64_t* dim, const cuuint64_t* strides, const int* lower, const int* upper,
                                 cuuint32_t channels, cuuint32_t pixels, const cuuint32_t* element_strides,
                                 CUtensorMapInterleave interleave, CUtensorMapSwizzle swizzle,
                                 CUtensorMapL2promotion l2, CUtensorMapFloatOOBfill oob) {
    return FORWARD(cuTensorMapEncodeIm2col, map, type, rank, address, dim, strides, lower, upper, channels, pixels,
                   element_strides, interleave, swizzle, l2, oob);
}
CUresult cuTensorMapEncodeIm2colWide(CUtensorMap* map, CUtensorMapDataType type, cuuint32_t rank, void* address,
                                     const cuuint64_t* dim, const cuuint64_t* strides, int lower, int upper,
                                     cuuint32_t channels, cuuint32_t pixels, const cuuint32_t* element_strides,
                                     CUtensorMapInterleave interleave, CUtensorMapIm2ColWideMode mode,
                                     CUtensorMapSwizzle swizzle, CUtensorMapL2promotion l2,
                                     CUtensorMapFloatOOBfill oob) {
    return FORWARD(cuTensorMapEncodeIm2colWide, map, type, rank, address, dim, strides, lower, upper, channels, pixels,
                   element_strides, interleave, mode, swizzle, l2, oob);
}
CUresult cuMemAllocPitch(CUdeviceptr* p, size_t* pitch, size_t w, size_t h, unsigned int elem) {
    return FORWARD(cuMemAllocPitch_v2, p, pitch, w, h, elem);
}
CUresult cuMemFree(CUdeviceptr p) { return cu(cudaFree((void*)p)); }
CUresult cuMemAllocHost(void** p, size_t n) { return cu(cudaHostAlloc(p, n, 0)); }
CUresult cuMemHostAlloc(void** p, size_t n, unsigned int flags) { return cu(cudaHostAlloc(p, n, flags)); }
CUresult cuMemHostGetDevicePointer(CUdeviceptr* d, void* p, unsigned int flags) {
    return FORWARD(cuMemHostGetDevicePointer_v2, d, p, flags);
}
CUresult cuMemFreeHost(void* p) { return cu(cudaFreeHost(p)); }
CUresult cuMemAllocManaged(CUdeviceptr* p, size_t n, unsigned int flags) {
    return cu(cudaMallocManaged((void**)p, n, flags));
}
CUresult cuMemGetInfo(size_t* a, size_t* b) {
    return FORWARD(cuMemGetInfo_v2, a, b);
}
CUresult cuMemcpy(CUdeviceptr d, CUdeviceptr s, size_t n) {
    return cu(cudaMemcpy((void*)d, (void*)s, n, cudaMemcpyDefault));
}
CUresult cuMemcpyHtoD(CUdeviceptr d, const void* s, size_t n) {
    return cu(cudaMemcpy((void*)d, s, n, cudaMemcpyHostToDevice));
}
CUresult cuMemcpyDtoH(void* d, CUdeviceptr s, size_t n) {
    return cu(cudaMemcpy(d, (void*)s, n, cudaMemcpyDeviceToHost));
}
CUresult cuMemcpyDtoD(CUdeviceptr d, CUdeviceptr s, size_t n) {
    return cu(cudaMemcpy((void*)d, (void*)s, n, cudaMemcpyDeviceToDevice));
}
CUresult cuMemcpyHtoDAsync(CUdeviceptr d, const void* s, size_t n, CUstream stream) {
    RECORD(stream, cudaGraphNodeTypeMemcpy, cuMemcpyHtoDAsync(d, s, n, on));
    const GivesWork work;
    return FORWARD(cuMemcpyHtoDAsync_v2, d, s, n, stream);
}
CUresult cuMemcpyDtoHAsync(void* d, CUdeviceptr s, size_t n, CUstream stream) {
    RECORD(stream, cudaGraphNodeTypeMemcpy, cuMemcpyDtoHAsync(d, s, n, on));
    const GivesWork work;
    return FORWARD(cuMemcpyDtoHAsync_v2, d, s, n, stream);
}
CUresult cuMemcpyDtoDAsync(CUdeviceptr d, CUdeviceptr s, size_t n, CUstream stream) {
    RECORD(stream, cudaGraphNodeTypeMemcpy, cuMemcpyDtoDAsync(d, s, n, on));
    const GivesWork work;
    return FORWARD(cuMemcpyDtoDAsync_v2, d, s, n, stream);
}
CUresult cuMemsetD8(CUdeviceptr d, unsigned char v, size_t n) { return cu(cudaMemset((void*)d, v, n)); }
CUresult cuMemsetD16(CUdeviceptr d, unsigned short v, size_t n) {
    if (const auto error = cu(check_capture(CaptureUse::Work))) return error;
    const GivesWork work;
    return FORWARD(cuMemsetD16_v2, d, v, n);
}
CUresult cuMemsetD32(CUdeviceptr d, unsigned int v, size_t n) {
    if (const auto error = cu(check_capture(CaptureUse::Work))) return error;
    const GivesWork work;
    return FORWARD(cuMemsetD32_v2, d, v, n);
}
CUresult cuMemsetD8Async(CUdeviceptr d, unsigned char v, size_t n, CUstream stream) {
    RECORD(stream, cudaGraphNodeTypeMemset, cuMemsetD8Async(d, v, n, on));
    const GivesWork work;
    return FORWARD(cuMemsetD8Async, d, v, n, stream);
}
CUresult cuMemsetD32Async(CUdeviceptr d, unsigned int v, size_t n, CUstream stream) {
    RECORD(stream, cudaGraphNodeTypeMemset, cuMemsetD32Async(d, v, n, on));
    const GivesWork work;
    return FORWARD(cuMemsetD32Async, d, v, n, stream);
}
CUresult cuStreamCreate(CUstream* s, unsigned int flags) { return cu(cudaStreamCreateWithFlags(s, flags)); }
CUresult cuStreamDestroy(CUstream s) { return cu(cudaStreamDestroy(s)); }
CUresult cuStreamSynchronize(CUstream s) { return cu(cudaStreamSynchronize(s)); }
CUresult cuStreamQuery(CUstream s) { return cu(cudaStreamQuery(s)); }
CUresult cuStreamWaitEvent(CUstream s, CUevent e, unsigned int flags) { return cu(cudaStreamWaitEvent(s, e, flags)); }
CUresult cuEventCreate(CUevent* e, unsigned int flags) { return cu(cudaEventCreateWithFlags(e, flags)); }
CUresult cuEventRecord(CUevent e, CUstream s) { return cu(cudaEventRecord(e, s)); }
CUresult cuEventQuery(CUevent e) { return cu(cudaEventQuery(e)); }
CUresult cuEventSynchronize(CUevent e) { return cu(cudaEventSynchronize(e)); }
CUresult cuEventElapsedTime(float* ms, CUevent a, CUevent b) { return cu(cudaEventElapsedTime(ms, a, b)); }
CUresult cuEventDestroy(CUevent e) { return cu(cudaEventDestroy(e)); }

CUresult cuIpcGetMemHandle(CUipcMemHandle* h, CUdeviceptr p) {
    return cu(cudaIpcGetMemHandle((cudaIpcMemHandle_t*)h, (void*)p));
}
CUresult cuIpcOpenMemHandle(CUdeviceptr* p, CUipcMemHandle h, unsigned int flags) {
    return cu(cudaIpcOpenMemHandle((void**)p, __builtin_bit_cast(cudaIpcMemHandle_t, h), flags));
}
CUresult cuIpcCloseMemHandle(CUdeviceptr p) { return cu(cudaIpcCloseMemHandle((void*)p)); }
CUresult cuIpcGetEventHandle(CUipcEventHandle* h, CUevent e) {
    return cu(cudaIpcGetEventHandle((cudaIpcEventHandle_t*)h, e));
}
CUresult cuIpcOpenEventHandle(CUevent* e, CUipcEventHandle h) {
    return cu(cudaIpcOpenEventHandle(e, __builtin_bit_cast(cudaIpcEventHandle_t, h)));
}

CUresult cuDeviceGetUuid(CUuuid* u, CUdevice d) {
    return FORWARD(cuDeviceGetUuid_v2, u, d);
}
CUresult cuDeviceCanAccessPeer(int* v, CUdevice a, CUdevice b) { return cu(cudaDeviceCanAccessPeer(v, a, b)); }
CUresult cuCtxEnablePeerAccess(CUcontext c, unsigned int flags) {
    return FORWARD(cuCtxEnablePeerAccess, c, flags);
}
CUresult cuCtxDisablePeerAccess(CUcontext c) {
    return FORWARD(cuCtxDisablePeerAccess, c);
}
CUresult cuLaunchKernelEx(const CUlaunchConfig* c, CUfunction f, void** args, void** extra) {
    if (!c || (c->numAttrs && !c->attrs)) return CUDA_ERROR_INVALID_VALUE;
    if (const auto error = cu(check_capture(CaptureUse::Work, c->hStream))) return error;
    if (in_capture(c->hStream)) {
        const std::vector attributes(c->attrs, c->attrs + c->numAttrs);
        return record_launch(f, c->hStream, args, extra, [c = *c, f, attributes](void** a, CUstream on) {
            CUlaunchConfig now = c;
            now.hStream = on, now.attrs = const_cast<CUlaunchAttribute*>(attributes.data());
            return cuLaunchKernelEx(&now, f, a, nullptr);
        });
    }
    flush_program();
    CUlaunchConfig d = *c;
    d.hStream = stream_of(d.hStream);
    const GivesWork work;
    return FORWARD(cuLaunchKernelEx, &d, f, args, extra);
}
CUresult cuLaunchCooperativeKernel(CUfunction f, unsigned int gx, unsigned int gy, unsigned int gz, unsigned int bx,
                                   unsigned int by, unsigned int bz, unsigned int shared, CUstream s, void** args) {
    if (const auto error = cu(check_capture(CaptureUse::Work, s))) return error;
    if (in_capture(s))
        return record_launch(f, s, args, nullptr, [=](void** a, CUstream on) {
            return cuLaunchCooperativeKernel(f, gx, gy, gz, bx, by, bz, shared, on, a);
        });
    const GivesWork work;
    return FORWARD(cuLaunchCooperativeKernel, f, gx, gy, gz, bx, by, bz, shared, s, args);
}
CUresult cuOccupancyMaxActiveBlocksPerMultiprocessor(int* n, CUfunction f, int size, size_t shared) {
    return FORWARD(cuOccupancyMaxActiveBlocksPerMultiprocessor, n, f, size, shared);
}
CUresult cuOccupancyMaxPotentialBlockSize(int* grid, int* block, CUfunction f, CUoccupancyB2DSize to_size,
                                          size_t shared, int limit) {
    int most = 0;
    if (!f || limit < 0) return CUDA_ERROR_INVALID_VALUE;
    if (CUresult e = cuFuncGetAttribute(&most, CU_FUNC_ATTRIBUTE_MAX_THREADS_PER_BLOCK, f)) return e;
    return cu(best_block(grid, block, to_size, shared, limit, most, [&](int* n, int size, size_t bytes) {
        return cudaError_t(int(cuOccupancyMaxActiveBlocksPerMultiprocessor(n, f, size, bytes)));
    }));
}

CUresult cuLinkCreate(unsigned int n, CUjit_option* o, void** v, CUlinkState* s) {
    return FORWARD(cuLinkCreate_v2, n, o, v, s);
}
CUresult cuLinkAddData(CUlinkState s, CUjitInputType type, void* data, size_t size, const char* name, unsigned int n,
                       CUjit_option* o, void** v) {
    return FORWARD(cuLinkAddData_v2, s, int(type), data, size, name, n, o, v);
}
CUresult cuLinkAddFile(CUlinkState s, CUjitInputType type, const char* path, unsigned int n, CUjit_option* o,
                       void** v) {
    return FORWARD(cuLinkAddFile_v2, s, int(type), path, n, o, v);
}
CUresult cuLinkComplete(CUlinkState s, void** image, size_t* size) {
    return FORWARD(cuLinkComplete, s, image, size);
}
CUresult cuLinkDestroy(CUlinkState s) {
    return FORWARD(cuLinkDestroy, s);
}

CUresult cuMemHostRegister(void* p, size_t n, unsigned int flags) {
    return FORWARD(cuMemHostRegister_v2, p, n, flags);
}
CUresult cuMemHostUnregister(void* p) {
    return FORWARD(cuMemHostUnregister, p);
}

CUresult cuArray3DCreate(CUarray* a, const CUDA_ARRAY3D_DESCRIPTOR* d) {
    return FORWARD(cuArray3DCreate_v2, a, d);
}
CUresult cuArrayCreate(CUarray* a, const CUDA_ARRAY_DESCRIPTOR* d) {
    if (!a || !d) return CUDA_ERROR_INVALID_VALUE;
    CUDA_ARRAY3D_DESCRIPTOR e{d->Width, d->Height, 0, d->Format, d->NumChannels, 0};
    return cuArray3DCreate(a, &e);
}
CUresult cuArrayDestroy(CUarray a) {
    return FORWARD(cuArrayDestroy, a);
}
CUresult cuArray3DGetDescriptor(CUDA_ARRAY3D_DESCRIPTOR* d, CUarray array) {
    return FORWARD(cuArray3DGetDescriptor_v2, d, array);
}
CUresult cuMipmappedArrayCreate(CUmipmappedArray* a, const CUDA_ARRAY3D_DESCRIPTOR* d, unsigned int levels) {
    return FORWARD(cuMipmappedArrayCreate, a, d, levels);
}
CUresult cuMipmappedArrayGetLevel(CUarray* level, CUmipmappedArray a, unsigned int i) {
    return FORWARD(cuMipmappedArrayGetLevel, level, a, i);
}
CUresult cuMipmappedArrayDestroy(CUmipmappedArray a) {
    return FORWARD(cuMipmappedArrayDestroy, a);
}
CUresult cuGraphicsUnregisterResource(CUgraphicsResource r) {
    return cu(cudaGraphicsUnregisterResource((cudaGraphicsResource_t)r));
}
CUresult cuGraphicsResourceSetMapFlags(CUgraphicsResource r, unsigned int flags) {
    return cu(cudaGraphicsResourceSetMapFlags((cudaGraphicsResource_t)r, flags));
}
CUresult cuGraphicsMapResources(unsigned int n, CUgraphicsResource* r, CUstream s) {
    return cu(cudaGraphicsMapResources(int(n), (cudaGraphicsResource_t*)r, s));
}
CUresult cuGraphicsUnmapResources(unsigned int n, CUgraphicsResource* r, CUstream s) {
    return cu(cudaGraphicsUnmapResources(int(n), (cudaGraphicsResource_t*)r, s));
}
CUresult cuGraphicsResourceGetMappedPointer(CUdeviceptr* p, size_t* size, CUgraphicsResource r) {
    return cu(cudaGraphicsResourceGetMappedPointer((void**)p, size, (cudaGraphicsResource_t)r));
}
CUresult cuGraphicsSubResourceGetMappedArray(CUarray* a, CUgraphicsResource r, unsigned int index, unsigned int level) {
    return FORWARD(cuGraphicsSubResourceGetMappedArray, a, r, index, level);
}
CUresult cuMemGetAddressRange(CUdeviceptr* base, size_t* size, CUdeviceptr p) {
    size_t n = 0;
    CUdeviceptr b = 0;
    return FORWARD(cuMemGetAddressRange_v2, base ? base : &b, size ? size : &n, p);
}
CUresult cuPointerGetAttribute(void* data, CUpointer_attribute attribute, CUdeviceptr p) {
    return FORWARD(cuPointerGetAttribute, data, attribute, p);
}
CUresult cuPointerGetAttributes(unsigned int n, CUpointer_attribute* attributes, void** data, CUdeviceptr p) {
    return FORWARD(cuPointerGetAttributes, n, attributes, data, p);
}
CUresult cuMemcpy3D(const CUDA_MEMCPY3D* c) {
    if (const auto error = cu(check_capture(CaptureUse::Work))) return error;
    return FORWARD(cuMemcpy3D_v2, c);
}
CUresult cuMemcpy3DAsync(const CUDA_MEMCPY3D* c, CUstream s) {
    if (const auto error = cu(check_capture(CaptureUse::Work, s))) return error;
    if (c && captured(s, cudaGraphNodeTypeMemcpy, [c = *c](CUstream on) {
            return cudaError_t(int(cuMemcpy3DAsync(&c, on)));
        }))
        return CUDA_SUCCESS;
    const GivesWork work;
    return FORWARD(cuMemcpy3DAsync_v2, c, s);
}
CUresult cuMemcpy3DBatchAsync(size_t count, CUDA_MEMCPY3D_BATCH_OP* copies, size_t* failed, unsigned long long flags,
                              CUstream stream) {
    return cu(copy_batch(count, copies, failed, flags, stream, true));
}
CUresult cuMemcpy2DUnaligned(const CUDA_MEMCPY2D* c) {
    if (const auto error = cu(check_capture(CaptureUse::Work))) return error;
    return FORWARD(cuMemcpy2DUnaligned_v2, c);
}
CUresult cuMemcpy2D(const CUDA_MEMCPY2D* c) {
    if (const auto error = cu(check_capture(CaptureUse::Work))) return error;
    return FORWARD(cuMemcpy2D_v2, c);
}
CUresult cuMemcpy2DAsync(const CUDA_MEMCPY2D* c, CUstream s) {
    if (const auto error = cu(check_capture(CaptureUse::Work, s))) return error;
    if (c && captured(s, cudaGraphNodeTypeMemcpy, [c = *c](CUstream on) {
            return cudaError_t(int(cuMemcpy2DAsync(&c, on)));
        }))
        return CUDA_SUCCESS;
    const GivesWork work;
    return FORWARD(cuMemcpy2DAsync_v2, c, s);
}
CUresult cuTexObjectCreate(CUtexObject* out, const CUDA_RESOURCE_DESC* r, const CUDA_TEXTURE_DESC* t,
                           const CUDA_RESOURCE_VIEW_DESC* v) {
    return FORWARD(cuTexObjectCreate, out, r, t, v);
}
CUresult cuTexObjectDestroy(CUtexObject o) {
    return FORWARD(cuTexObjectDestroy, o);
}
CUresult cuSurfObjectCreate(CUsurfObject* out, const CUDA_RESOURCE_DESC* r) {
    return FORWARD(cuSurfObjectCreate, out, r);
}
CUresult cuSurfObjectDestroy(CUsurfObject o) {
    return FORWARD(cuSurfObjectDestroy, o);
}

CUresult cuMemGetAllocationGranularity(size_t* n, const CUmemAllocationProp* p,
                                       CUmemAllocationGranularity_flags option) {
    return FORWARD(cuMemGetAllocationGranularity, n, p, int(option));
}
CUresult cuMemAddressReserve(CUdeviceptr* p, size_t size, size_t align, CUdeviceptr addr, unsigned long long flags) {
    return FORWARD(cuMemAddressReserve, p, size, align, addr, flags);
}
CUresult cuMemAddressFree(CUdeviceptr p, size_t size) {
    return FORWARD(cuMemAddressFree, p, size);
}
CUresult cuMemCreate(CUmemGenericAllocationHandle* h, size_t size, const CUmemAllocationProp* p,
                     unsigned long long flags) {
    return FORWARD(cuMemCreate, h, size, p, flags);
}
CUresult cuMemRelease(CUmemGenericAllocationHandle h) {
    return FORWARD(cuMemRelease, h);
}
CUresult cuMemMap(CUdeviceptr p, size_t size, size_t offset, CUmemGenericAllocationHandle h, unsigned long long flags) {
    return FORWARD(cuMemMap, p, size, offset, h, flags);
}
CUresult cuMemUnmap(CUdeviceptr p, size_t size) {
    return FORWARD(cuMemUnmap, p, size);
}
CUresult cuMemSetAccess(CUdeviceptr p, size_t size, const CUmemAccessDesc* d, size_t n) {
    return FORWARD(cuMemSetAccess, p, size, d, n);
}
CUresult cuMemExportToShareableHandle(void* out, CUmemGenericAllocationHandle h, CUmemAllocationHandleType type,
                                      unsigned long long flags) {
    return FORWARD(cuMemExportToShareableHandle, out, h, int(type), flags);
}
CUresult cuMemImportFromShareableHandle(CUmemGenericAllocationHandle* h, void* os, CUmemAllocationHandleType type) {
    return FORWARD(cuMemImportFromShareableHandle, h, os, int(type));
}
CUresult cuMemGetAllocationPropertiesFromHandle(CUmemAllocationProp* p, CUmemGenericAllocationHandle h) {
    return FORWARD(cuMemGetAllocationPropertiesFromHandle, p, h);
}

}
#include "nvrtc_impl.h"
#undef cu
