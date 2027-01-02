// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <atomic>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <thread>
#include <time.h>
#include <utility>
#include <vector>

#define __FTL_OPENMP__ 1
#include "include/__ftl_omp.h"
#include <omp.h>

extern "C" void __ftl_mutex_lock(int*);
extern "C" int __ftl_mutex_trylock(int*);
extern "C" void __ftl_mutex_unlock(int*);

using Member = __ftl_omp_member;
using Loop = __ftl_omp_loop;
extern "C" thread_local Member __ftl_omp_me = {};

namespace {
enum Kind { Whole = -1, Static, Dynamic, Guided, Runtime, Auto };
constexpr int size_bits = 12, most_threads = (1 << size_bits) - 1;

const char* const kind_names[] = {"static", "dynamic", "guided", "", "auto"};
struct Settings {
    std::vector<int> threads;
    int limit = most_threads, levels = 1, dynamic = 0, kind = Dynamic;
    int procs = (int)std::max(1u, std::thread::hardware_concurrency());
    int spins = 4000;
    long chunk = 0, stack = 0;

    static bool on(const char* name) {
        const char* v = getenv(name);
        return v && (!strcasecmp(v, "true") || !strcmp(v, "1"));
    }
    Settings() {
        if (const char* v = getenv("OMP_NUM_THREADS"))
            for (char* end; int n = (int)strtol(v, &end, 10); v = end + 1) {
                if (n < 1) break;
                threads.push_back(std::min(n, most_threads));
                if (*end != ',') break;
            }
        if (threads.empty()) threads.push_back(std::min(procs, most_threads));
        if (const char* v = getenv("OMP_THREAD_LIMIT"); v && atoi(v) > 0) limit = std::min(atoi(v), most_threads);
        if (threads.size() > 1 || on("OMP_NESTED")) levels = __INT_MAX__;
        if (const char* v = getenv("OMP_MAX_ACTIVE_LEVELS"); v && *v) levels = std::max(0, atoi(v));
        dynamic = on("OMP_DYNAMIC");
        if (const char* v = getenv("OMP_WAIT_POLICY"))
            spins = !strcasecmp(v, "active") ? __INT_MAX__ : !strcasecmp(v, "passive") ? 0 : spins;
        if (const char* v = getenv("OMP_STACKSIZE")) {
            char* unit;
            stack = strtol(v, &unit, 10);
            while (*unit == ' ') ++unit;
            const char u = (char)(*unit | 32);
            stack *= u == 'b' ? 1 : u == 'm' ? 1l << 20 : u == 'g' ? 1l << 30 : 1l << 10;
        }
        if (const char* v = getenv("OMP_SCHEDULE")) {
            if (const char* colon = strchr(v, ':')) v = colon + 1;
            for (int k = Static; k <= Auto; ++k)
                if (const size_t n = strlen(kind_names[k]); n && !strncasecmp(v, kind_names[k], n)) kind = k;
            if (const char* comma = strchr(v, ',')) chunk = atol(comma + 1);
        }
    }
};
const Settings& settings() {
    static const Settings s;
    return s;
}

struct Shared {
    alignas(64) std::atomic<unsigned> state = 0;
    std::atomic<int> left = 0;
    alignas(64) std::atomic<long> next = 0;
    alignas(64) std::atomic<long> turn = 0;
};
constexpr unsigned loops_at_once = 8;

struct Pool;
}

struct __ftl_omp_team {
    int size = 1, level = 0, active = 0;
    Member before = {};
    Pool* pool = nullptr;
    int lock = 0;
};

namespace {
struct Pool {
    __ftl_omp_team team;
    void (*body)(void*) = nullptr;
    void* closure = nullptr;
    int workers = 0;
    bool busy = false;
    Pool* inner = nullptr;
    std::atomic<int> alive = 0;
    alignas(64) std::atomic<unsigned> call = 0;
    alignas(64) std::atomic<int> running = 0;
    alignas(64) std::atomic<int> arrived = 0;
    alignas(64) std::atomic<unsigned> round = 0;
    std::atomic<unsigned> singles = 0;
    std::atomic<void*> sent = nullptr;
    Shared loops[loops_at_once];
    int spins = 0;
};
struct Owner {
    Pool* pool = nullptr;
    ~Owner() {
        while (pool) {
            Pool& p = *std::exchange(pool, pool->inner);
            if (!p.workers) delete &p;
            else p.call = ((p.call.load() >> size_bits) + 1) << size_bits, p.call.notify_all();
        }
    }
};
thread_local Owner owner;

template <class T> void wait_while(std::atomic<T>& word, T old, int spins) {
    for (int k = 0; k < spins; ++k) {
        if (word.load(std::memory_order_acquire) != old) return;
        __builtin_ia32_pause();
    }
    word.wait(old, std::memory_order_acquire);
}

struct Start {
    Pool* pool;
    int id;
    unsigned seen;
};
void* work(void* p) {
    const Start start = *(Start*)p;
    delete (Start*)p;
    Pool& pool = *start.pool;
    for (unsigned seen = start.seen;;) {
        wait_while(pool.call, seen, pool.spins);
        seen = pool.call.load(std::memory_order_acquire);
        const int size = (int)(seen & most_threads);
        if (!size) break;
        if (start.id >= size) continue;
        const Member& m = pool.team.before;
        __ftl_omp_me = {.team = &pool.team, .id = start.id, .size = size, .threads = m.threads, .levels = m.levels,
                        .dynamic = m.dynamic, .kind = m.kind, .chunk = m.chunk};
        pool.body(pool.closure);
        if (pool.running.fetch_sub(1, std::memory_order_acq_rel) == 1) pool.running.notify_one();
    }
    if (pool.alive.fetch_sub(1) == 1) delete &pool;
    return nullptr;
}

Pool& pool_for(int size) {
    static const int forks = pthread_atfork(nullptr, nullptr, [] { owner.pool = nullptr; });
    (void)forks;
    Pool** at = &owner.pool;
    while (*at && (*at)->busy) at = &(*at)->inner;
    if (!*at) *at = new Pool;
    Pool& pool = **at;
    pthread_attr_t attributes;
    pthread_attr_init(&attributes);
    pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
    if (settings().stack) pthread_attr_setstacksize(&attributes, (size_t)std::max(settings().stack, 65536l));
    while (pool.workers < size - 1) {
        auto* start = new Start{&pool, pool.workers + 1, pool.call.load()};
        ++pool.alive;
        if (pthread_t thread; pthread_create(&thread, &attributes, work, start) != 0) {
            --pool.alive;
            delete start;
            break;
        }
        ++pool.workers;
    }
    pthread_attr_destroy(&attributes);
    return pool;
}

int next_level() { return __ftl_omp_me.team ? __ftl_omp_me.team->level + 1 : 1; }
int threads_wanted() {
    if (__ftl_omp_me.threads) return __ftl_omp_me.threads;
    const auto& t = settings().threads;
    return t[std::min((size_t)next_level(), t.size()) - 1];
}
int levels_allowed() { return __ftl_omp_me.levels ? __ftl_omp_me.levels - 1 : settings().levels; }

void run_schedule(Loop* l, int kind, long chunk) {
    if (kind == Runtime) {
        kind = __ftl_omp_me.kind ? __ftl_omp_me.kind - 1 : settings().kind;
        chunk = __ftl_omp_me.kind ? __ftl_omp_me.chunk : settings().chunk;
    }
    l->kind = kind == Auto ? (int)Static : kind;
    l->chunk = l->kind == Static ? std::max(0l, chunk) : std::max(1l, chunk);
}
}

extern "C" {
void __ftl_omp_fork(int threads, int condition, void (*body)(void*), void* closure) {
    const Member before = __ftl_omp_me;
    const int active = before.team ? before.team->active : 0;
    int size = !condition || active >= levels_allowed() ? 1 : threads > 0 ? threads : threads_wanted();
    size = std::min(size, settings().limit);
    if ((before.dynamic ? before.dynamic - 1 : settings().dynamic) != 0) size = std::min(size, settings().procs);
    Pool* pool = size > 1 ? &pool_for(size) : nullptr;
    if (pool) size = std::min(size, pool->workers + 1);
    if (size == 1) pool = nullptr;
    __ftl_omp_team one, &team = pool ? pool->team : one;
    team.size = size;
    team.level = next_level();
    team.active = active + (size > 1);
    team.before = before;
    team.pool = pool;
    if (pool) {
        pool->body = body, pool->closure = closure, pool->busy = true;
        pool->singles.store(0, std::memory_order_relaxed);
        for (Shared& s : pool->loops) s.state.store(0, std::memory_order_relaxed);
        pool->spins = pool->workers < settings().procs || settings().spins == __INT_MAX__ ? settings().spins : 0;
        pool->running.store(size - 1, std::memory_order_relaxed);
        pool->call.store(((pool->call.load(std::memory_order_relaxed) >> size_bits) + 1) << size_bits | (unsigned)size);
        pool->call.notify_all();
    }
    __ftl_omp_me = {.team = &team, .id = 0, .size = size, .threads = before.threads, .levels = before.levels,
                    .dynamic = before.dynamic, .kind = before.kind, .chunk = before.chunk};
    body(closure);
    if (pool) {
        for (int n; (n = pool->running.load(std::memory_order_acquire)) != 0;)
            wait_while(pool->running, n, pool->spins);
        pool->busy = false;
    }
    __ftl_omp_me = before;
}

void __ftl_omp_barrier() {
    if (__ftl_omp_me.size < 2) return;
    Pool& pool = *__ftl_omp_me.team->pool;
    const unsigned round = pool.round.load(std::memory_order_relaxed);
    if (pool.arrived.fetch_add(1, std::memory_order_acq_rel) + 1 < __ftl_omp_me.size)
        return wait_while(pool.round, round, pool.spins);
    pool.arrived.store(0, std::memory_order_relaxed);
    pool.round.store(round + 1, std::memory_order_release);
    pool.round.notify_all();
}

int __ftl_omp_single() {
    if (__ftl_omp_me.size < 2) return 1;
    unsigned met = __ftl_omp_me.singles++;
    return __ftl_omp_me.team->pool->singles.compare_exchange_strong(met, met + 1);
}
void* __ftl_omp_broadcast(void* p) {
    if (__ftl_omp_me.size < 2) return p;
    Pool& pool = *__ftl_omp_me.team->pool;
    if (p) pool.sent = p;
    __ftl_omp_barrier();
    return pool.sent;
}

void __ftl_omp_loop_schedule(Loop* l, int kind, long chunk, int ordered) {
    *l = {};
    run_schedule(l, kind, chunk);
    l->ordered = ordered;
    if (__ftl_omp_me.size < 2) l->kind = Whole;
}
void __ftl_omp_loop_start(Loop* l, long count) {
    l->count = count;
    if (l->ordered) l->around = __ftl_omp_me.loop, __ftl_omp_me.loop = l;
    if (l->kind == Whole || (l->kind == Static && !l->ordered)) return;
    const unsigned met = __ftl_omp_me.loops++, ready = met / loops_at_once * 3;
    Pool& pool = *__ftl_omp_me.team->pool;
    Shared& s = pool.loops[met % loops_at_once];
    for (;;) {
        unsigned now = s.state.load(std::memory_order_acquire);
        if (now == ready + 2) break;
        if (now != ready) {
            wait_while(s.state, now, pool.spins);
        } else if (s.state.compare_exchange_strong(now, ready + 1)) {
            s.next.store(0, std::memory_order_relaxed);
            s.turn.store(0, std::memory_order_relaxed);
            s.left.store(0, std::memory_order_relaxed);
            s.state.store(ready + 2, std::memory_order_release);
            s.state.notify_all();
            break;
        }
    }
    l->shared = &s;
}
int __ftl_omp_loop_next(Loop* l) {
    const long size = __ftl_omp_me.size, id = __ftl_omp_me.id;
    const bool first = !l->started;
    l->started = 1;
    auto* shared = (Shared*)l->shared;
    if (l->kind == Whole) {
        if (!first) return 0;
        l->end = l->count;
    } else if (l->kind == Static && !l->chunk) {
        if (!first) return 0;
        const long each = l->count / size, more = l->count % size;
        l->begin = id * each + std::min(id, more), l->end = l->begin + each + (id < more);
    } else if (l->kind == Static) {
        l->begin = first ? id * l->chunk : l->begin + size * l->chunk;
        l->end = std::min(l->count, l->begin + l->chunk);
    } else if (l->kind == Dynamic) {
        l->begin = shared->next.fetch_add(l->chunk, std::memory_order_relaxed);
        l->end = std::min(l->count, l->begin + l->chunk);
    } else {
        l->begin = shared->next.load(std::memory_order_relaxed);
        do {
            const long left = l->count - l->begin;
            if (left <= 0) return 0;
            l->end = l->begin + std::min(left, std::max(l->chunk, (left + size - 1) / size));
        } while (!shared->next.compare_exchange_weak(l->begin, l->end, std::memory_order_relaxed));
    }
    if (l->begin >= l->end) return 0;
    if (l->end == l->count) l->last = 1;
    return 1;
}
void __ftl_omp_loop_end(Loop* l) {
    if (l->ordered) __ftl_omp_me.loop = l->around;
    auto* shared = (Shared*)l->shared;
    if (!shared || shared->left.fetch_add(1, std::memory_order_acq_rel) + 1 < __ftl_omp_me.size) return;
    shared->state.fetch_add(1, std::memory_order_release);
    shared->state.notify_all();
}

void __ftl_omp_iteration(Loop* l, long k) { l->ordered_at = k; }
void __ftl_omp_ordered() {
    const Loop* l = __ftl_omp_me.loop;
    if (!l || !l->shared) return;
    auto& turn = ((Shared*)l->shared)->turn;
    for (long now; (now = turn.load(std::memory_order_acquire)) != l->ordered_at;)
        wait_while(turn, now, __ftl_omp_me.team->pool->spins);
}
void __ftl_omp_iteration_end(Loop* l) {
    if (!l->shared) return;
    __ftl_omp_ordered();
    auto& turn = ((Shared*)l->shared)->turn;
    turn.store(l->ordered_at + 1, std::memory_order_release);
    turn.notify_all();
}

void __ftl_omp_lock(int* lock) { __ftl_mutex_lock(lock); }
void __ftl_omp_unlock(int* lock) { __ftl_mutex_unlock(lock); }
void __ftl_omp_team_lock() {
    if (__ftl_omp_me.size > 1) __ftl_mutex_lock(&__ftl_omp_me.team->lock);
}
void __ftl_omp_team_unlock() {
    if (__ftl_omp_me.size > 1) __ftl_mutex_unlock(&__ftl_omp_me.team->lock);
}
int* __ftl_omp_critical(const char* name) {
    struct Named {
        const char* name;
        Named* next;
        int lock;
    };
    static std::atomic<Named*> all = nullptr;
    static int adding = 0;
    auto find = [&]() -> int* {
        for (Named* n = all.load(std::memory_order_acquire); n; n = n->next)
            if (!strcmp(n->name, name)) return &n->lock;
        return nullptr;
    };
    if (int* lock = find()) return lock;
    __ftl_mutex_lock(&adding);
    int* lock = find();
    if (!lock) {
        auto* n = new Named{name, all.load(), 0};
        all.store(n, std::memory_order_release);
        lock = &n->lock;
    }
    __ftl_mutex_unlock(&adding);
    return lock;
}
void* __ftl_omp_allocate(unsigned long size) { return malloc(size); }
void __ftl_omp_release(void* p) { free(p); }

int omp_get_thread_num() { return __ftl_omp_me.id; }
int omp_get_num_threads() { return std::max(1, __ftl_omp_me.size); }
int omp_get_max_threads() { return threads_wanted(); }
void omp_set_num_threads(int n) {
    if (n > 0) __ftl_omp_me.threads = std::min(n, most_threads);
}
int omp_get_num_procs() { return settings().procs; }
int omp_get_thread_limit() { return settings().limit; }
int omp_in_parallel() { return omp_get_active_level() > 0; }
int omp_get_dynamic() { return __ftl_omp_me.dynamic ? __ftl_omp_me.dynamic - 1 : settings().dynamic; }
void omp_set_dynamic(int on) { __ftl_omp_me.dynamic = 1 + (on != 0); }
int omp_get_max_active_levels() { return levels_allowed(); }
void omp_set_max_active_levels(int n) {
    if (n >= 0) __ftl_omp_me.levels = std::min(n, __INT_MAX__ - 1) + 1;
}
int omp_get_supported_active_levels() { return __INT_MAX__ - 1; }
int omp_get_nested() { return omp_get_max_active_levels() > 1; }
void omp_set_nested(int on) { omp_set_max_active_levels(on ? __INT_MAX__ - 1 : 1); }
int omp_get_level() { return next_level() - 1; }
int omp_get_active_level() { return __ftl_omp_me.team ? __ftl_omp_me.team->active : 0; }
static const Member* ancestor(int level) {
    const Member* m = &__ftl_omp_me;
    int at = omp_get_level();
    if (level < 0 || level > at) return nullptr;
    for (; at > level; --at) m = &m->team->before;
    return m;
}
int omp_get_ancestor_thread_num(int level) {
    const Member* m = ancestor(level);
    return m ? m->id : -1;
}
int omp_get_team_size(int level) {
    const Member* m = ancestor(level);
    return m ? std::max(1, m->size) : -1;
}
void omp_set_schedule(omp_sched_t kind, int chunk) {
    const int k = (int)(kind & 7);
    if (k < omp_sched_static || k > omp_sched_auto) return;
    __ftl_omp_me.kind = 1 + (k == omp_sched_auto ? (int)Auto : k - 1), __ftl_omp_me.chunk = chunk;
}
void omp_get_schedule(omp_sched_t* kind, int* chunk) {
    const int k = __ftl_omp_me.kind ? __ftl_omp_me.kind - 1 : settings().kind;
    *kind = k == Auto ? omp_sched_auto : (omp_sched_t)(k + 1);
    *chunk = (int)(__ftl_omp_me.kind ? __ftl_omp_me.chunk : settings().chunk);
}
int omp_get_cancellation() { return 0; }
int omp_in_final() { return 0; }
omp_proc_bind_t omp_get_proc_bind() { return omp_proc_bind_false; }
int omp_get_num_places() { return 0; }
int omp_get_num_teams() { return 1; }
int omp_get_team_num() { return 0; }
int omp_get_max_task_priority() { return 0; }
int omp_get_num_devices() { return 0; }
int omp_get_default_device() { return 0; }
void omp_set_default_device(int) {}
int omp_get_initial_device() { return 0; }
int omp_is_initial_device() { return 1; }
double omp_get_wtime() {
    timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}
double omp_get_wtick() { return 1e-9; }

void omp_init_lock(omp_lock_t* l) { l->__lock = 0; }
void omp_init_lock_with_hint(omp_lock_t* l, omp_sync_hint_t) { l->__lock = 0; }
void omp_destroy_lock(omp_lock_t*) {}
void omp_set_lock(omp_lock_t* l) { __ftl_mutex_lock(&l->__lock); }
void omp_unset_lock(omp_lock_t* l) { __ftl_mutex_unlock(&l->__lock); }
int omp_test_lock(omp_lock_t* l) { return __ftl_mutex_trylock(&l->__lock); }
void omp_init_nest_lock(omp_nest_lock_t* l) { *l = {}; }
void omp_init_nest_lock_with_hint(omp_nest_lock_t* l, omp_sync_hint_t) { *l = {}; }
void omp_destroy_nest_lock(omp_nest_lock_t*) {}
int omp_test_nest_lock(omp_nest_lock_t* l) {
    if (__atomic_load_n(&l->__owner, __ATOMIC_RELAXED) != &__ftl_omp_me) {
        if (!__ftl_mutex_trylock(&l->__lock)) return 0;
        __atomic_store_n(&l->__owner, &__ftl_omp_me, __ATOMIC_RELAXED);
    }
    return ++l->__depth;
}
void omp_set_nest_lock(omp_nest_lock_t* l) {
    if (__atomic_load_n(&l->__owner, __ATOMIC_RELAXED) != &__ftl_omp_me) {
        __ftl_mutex_lock(&l->__lock);
        __atomic_store_n(&l->__owner, &__ftl_omp_me, __ATOMIC_RELAXED);
    }
    ++l->__depth;
}
void omp_unset_nest_lock(omp_nest_lock_t* l) {
    if (--l->__depth) return;
    __atomic_store_n(&l->__owner, nullptr, __ATOMIC_RELAXED);
    __ftl_mutex_unlock(&l->__lock);
}
}
