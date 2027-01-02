// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
namespace Debug {
inline void assert(bool v) {
    if (UNLIKELY(!v)) panic(Str("assertion failed"));
}

COLD [[noreturn]] inline void fail(Str s) { panic(s); }
[[noreturn]] inline void fail_bad_syntax_kind(Any, Slice<Any> = nullptr) { panic(Str("unexpected node")); }
template <class T> [[noreturn]] void assert_never(T, Slice<Any> = nullptr) { panic(Str("illegal value")); }

}
namespace Collections {
template <class K, class V> struct SyncMap {
    static constexpr u32 shards = 32;
    struct Entry {
        K k;
        V v;
        u64 h;
        int at;
    };
    struct Table {
        u32 mask;
        std::atomic<Entry*>* slots;
    };
    struct alignas(64) Shard {
        std::atomic<Table*> table{nullptr};
        alignas(64) Sync_::Mutex mu;
        Slice<Entry*> entries;
        struct Place {
            std::atomic<Entry*>& slot;
            Entry* found;
        };
        Place place(Table* t, const K& k, u64 h) {
            for (u32 i = u32(h);; ++i) {
                auto& slot = t->slots[i & t->mask];
                auto e = slot.load(std::memory_order_acquire);
                if (!e || e->h == h && e->k == k) return {slot, e};
            }
        }
        Entry* find(const K& k, u64 h) {
            auto t = table.load(std::memory_order_acquire);
            return t ? place(t, k, h).found : nullptr;
        }
        void grow() {
            u32 n = max(len(entries) * 4, 8);
            auto t =
                create(Table{.mask = n - 1, .slots = static_cast<std::atomic<Entry*>*>(alloc(n * sizeof(Entry*)))});
            for (auto e : entries) place(t, e->k, e->h).slot.store(e, std::memory_order_relaxed);
            table.store(t, std::memory_order_release);
        }
        void set(const K& k, const V& v, u64 h) {
            if (auto old = find(k, h)) {
                auto e = entries[old->at] = create(Entry{k, v, h, old->at});
                place(table, k, h).slot.store(e, std::memory_order_release);
                return;
            }
            auto t = table.load(std::memory_order_relaxed);
            if (!t || u32(len(entries)) * 2 > t->mask) grow();
            auto e = create(Entry{k, v, h, len(entries)});
            entries.push(e);
            place(table, k, h).slot.store(e, std::memory_order_release);
        }
    };
    Shard* s = nullptr;
    Sync_::Once once;
    Shard& at(u64 h) {
        once.run([&] { s = new Shard[shards]; });
        return s[h >> 40 & (shards - 1)];
    }
    Tup2<V, bool> load(const K& k) {
        u64 h = hash_of(k);
        if (auto e = at(h).find(k, h)) return {e->v, true};
        return {V(), false};
    }
    void store(const K& k, const V& v) {
        u64 h = hash_of(k);
        auto& shard = at(h);
        shard.mu.lock();
        shard.set(k, v, h);
        shard.mu.unlock();
    }
    Tup2<V, bool> load_or_store(const K& k, const V& v) {
        u64 h = hash_of(k);
        auto& shard = at(h);
        if (auto e = shard.find(k, h)) return {e->v, true};
        shard.mu.lock();
        auto e = shard.find(k, h);
        if (!e) shard.set(k, v, h);
        shard.mu.unlock();
        if (e) return {e->v, true};
        return {v, false};
    }
    void range(Func<bool(K, V)> f) {
        if (s)
            for (u32 i = 0; i < shards; ++i)
                for (auto e : s[i].entries)
                    if (!f(e->k, e->v)) return;
    }
    int size() {
        int n = 0;
        if (s)
            for (u32 i = 0; i < shards; ++i) n += len(s[i].entries);
        return n;
    }
    Iter::Seq<K> keys() {
        return own([this](Func<bool(K)> y) { range([&](K k, V) { return y(k); }); });
    }
};

}
struct BigThread {
    pthread_t t{};
    Func<void()> fn;
    bool start(Func<void()> f);
    void join() { pthread_join(t, nullptr); }
};

template <class F> int on_big_stack(F f) {
#if defined(__wasm__)
    return f();
#else
    int r = 0;
    BigThread t;
    if (!t.start([&] { r = f(); })) fail("cannot start a thread: there is a limit on threads or memory");
    t.join();
    return r;
#endif
}
