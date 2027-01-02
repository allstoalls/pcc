// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <atomic>
#include <condition_variable>
#include <csetjmp>
#include <mutex>
#include <numeric>

#include "containers.h"

namespace Ftl {

void set_jobs(int n);
int jobs();
constexpr u64 work_ns = 40;
constexpr usize small_loop_jobs = 8;
constexpr u64 parallel_quantum = u64{4000000};
constexpr u64 thread_cutoff = u64{50000000}, small_program_work = u64{200000};
u64 min_parallel_work();
void state_program(u64 work);
bool small_unit_rule(u64 work);
struct LoopStats {
    u64 loops = 0, threaded = 0, work = 0, took = 0;
};
extern bool loop_stats_on;
LoopStats loop_stats();
u64 loop_clock();
void note_loop(u64 work, usize threads, u64 start);

using CpuMask = std::array<u64, 16>;
inline CpuMask cpu_list(StringView l) {
    CpuMask g{};
    usize i = 0;
    auto num = [&] {
        u32 n = 0;
        for (; i < l.size() && l[i] >= '0' && l[i] <= '9'; ++i) n = n * 10 + u32(l[i] - '0');
        return n;
    };
    while (i < l.size() && l[i] != '\n') {
        u32 a = num(), b = i < l.size() && l[i] == '-' ? (++i, num()) : a;
        for (u32 c = a; c <= b && c < 1024; ++c) g[c / 64] |= u64{1} << (c % 64);
        if (i < l.size() && l[i] != '\n' && l[i++] != ',') return {};
    }
    return g;
}
inline CpuMask cache_group(const CpuMask& allowed, int cpu, StringView l3, int jobs) {
    CpuMask g = cpu_list(l3);
    bool inside = true;
    for (usize w = 0; w < g.size(); ++w) inside &= (allowed[w] & ~g[w]) == 0, g[w] &= allowed[w];
    if (jobs <= 1 || inside || cpu < 0 || cpu >= 1024 || !(g[cpu / 64] >> (cpu % 64) & 1)) return {};
    return g;
}
void front_end_cache_group(bool on);

void run_on_workers(usize extra, const Function<void()>& job);
[[nodiscard]] bool in_parallel_job();

struct SrcLoc;
extern thread_local jmp_buf* worker_fatal_jmp;
[[noreturn]] void worker_fatal(const SrcLoc* loc, const char* msg);
void report_worker_fatal();

void prefault(void* p, usize bytes);
class SmallPages {
   public:
    explicit SmallPages(bool on);
    ~SmallPages();
    SmallPages(const SmallPages&) = delete;
    SmallPages& operator=(const SmallPages&) = delete;
    void keep(void* p, usize bytes) const;

   private:
    bool on_;
};
inline Vec<u32> iota_order(usize n) {
    Vec<u32> order(n);
    std::iota(order.begin(), order.end(), 0u);
    return order;
}

inline usize thread_count(usize items, u64 work) {
    usize t = std::min(usize(Ftl::jobs()), items);
    if (small_unit_rule(work))
        return std::max<usize>(std::min<usize>(t, std::max<u64>(small_loop_jobs, work / parallel_quantum)), 1);
    u64 min_work = min_parallel_work();
    if (work < min_work) return 1;
    if (min_work) t = std::min<usize>(t, usize(work / (min_work / 2 + work_ns)));
    return std::max<usize>(t, 1);
}

void parallel_for_erased(const Vec<u32>& order, u64 work, void (*fn)(void*, u32), void* ctx);
void parallel_team_erased(usize threads, u64 work, void (*fn)(void*), void* ctx);
template <class F>
void parallel_team(usize threads, u64 work, F&& fn) {
    auto call = [](void* c) { (*static_cast<std::remove_reference_t<F>*>(c))(); };
    parallel_team_erased(threads, work, call, const_cast<void*>(static_cast<const void*>(&fn)));
}
template <class F>
void parallel_for(const Vec<u32>& order, u64 work, F&& fn) {
    auto call = [](void* c, u32 i) { (*static_cast<std::remove_reference_t<F>*>(c))(i); };
    parallel_for_erased(order, work, call, const_cast<void*>(static_cast<const void*>(&fn)));
}

void parallel_graph_erased(const Vec<u32>& order, const Vec<Vec<u32>>& before, const Vec<u64>& rank, u64 work,
                           void (*fn)(void*, u32), void* ctx);
template <class F>
void parallel_graph(const Vec<u32>& order, const Vec<Vec<u32>>& before, const Vec<u64>& rank, u64 work, F&& fn) {
    auto call = [](void* c, u32 i) { (*static_cast<std::remove_reference_t<F>*>(c))(i); };
    parallel_graph_erased(order, before, rank, work, call, const_cast<void*>(static_cast<const void*>(&fn)));
}

template <class F>
void parallel_runs(usize n, usize run, u64 work, F&& fn) {
    parallel_for(iota_order((n + run - 1) / run), work, [&](u32 r) {
        fn(usize{r}, r * run, std::min(n, (r + 1) * run));
    });
}

struct DeferredTask {
    Function<void()> fn;
    std::atomic<u8> state{0};
};
class TaskQueue {
   public:
    DeferredTask* defer(Function<void()> fn);
    void wait(DeferredTask* t);
    [[nodiscard]] bool threaded() const { return threads_; }

    explicit TaskQueue(bool threads, usize items)
        : pending_(items),
          blocks_(threads ? new std::unique_ptr<DeferredTask[]>[max_blocks] : nullptr),
          threads_(threads) {}
    void item_done();
    void help();

   private:
    bool take();
    void run(DeferredTask& t);
    static constexpr usize block = 256, max_blocks = 4096;
    std::atomic<usize> pending_;
    std::atomic<usize> published_{0}, next_{0};
    std::atomic<usize> sleeping_{0}, waiting_{0}, spinning_{0};
    std::condition_variable queued_, done_;
    std::unique_ptr<std::unique_ptr<DeferredTask[]>[]> blocks_;
    std::mutex mu_;
    bool threads_;
};

template <class F>
void parallel_for_with_tasks(const Vec<u32>& order, u64 work, usize tasks, F&& fn) {
    usize n = order.size(), t = thread_count(n + tasks, work);
    u64 start = loop_stats_on ? loop_clock() : 0;
    bool threads = t > 1 && n > 0;
    TaskQueue helpers(threads, n);
    if (!threads) {
        for (usize k = 0; k < n; ++k) fn(order[k], helpers);
    } else {
        std::atomic<usize> next{0};
        run_on_workers(t - 1, [&] {
            for (usize k; (k = next.fetch_add(1, std::memory_order_relaxed)) < n;) {
                catch_worker_fatal([&] { fn(order[k], helpers); });
                helpers.item_done();
            }
            helpers.help();
        });
        report_worker_fatal();
    }
    if (loop_stats_on) note_loop(work, threads ? t : 1, start);
}

Vec<u32> by_cost(Vec<u64>& c, u64& total);
template <class Cost>
Vec<u32> largest_first(usize n, Cost&& cost, u64& total, bool threads = false) {
    Vec<u64> c(n);
    constexpr usize stripe = 256;
    if (threads && n >= 4 * stripe) {
        Vec<u32> stripes = iota_order((n + stripe - 1) / stripe);
        parallel_for(stripes, n * 8 * work_ns, [&](u32 k) {
            for (usize i = usize{k} * stripe, e = std::min(n, i + stripe); i < e; ++i) c[i] = cost(i);
        });
    } else {
        for (usize i = 0; i < n; ++i) c[i] = cost(i);
    }
    return by_cost(c, total);
}

}
