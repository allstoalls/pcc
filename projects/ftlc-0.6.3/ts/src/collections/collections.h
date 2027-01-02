// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Collections {
template <class K, class V> struct OrderedMap {
    HashMap<K, V> mp{};
    void set(K key, V value) { mp.ref(key) = value; }
    Tup2<V, bool> get(K key) { return mp.find(key); }
    V get_or_zero(K key) { return mp[key]; }
    bool has(K key) { return mp.has(key); }
    void delete_(K key) { mp.del(key); }
    static HashMap<K, V> entries(OrderedMap* m) { return m ? m->mp : HashMap<K, V>(); }
    static Iter::Seq<K> keys(OrderedMap* m) { return Maps::keys(entries(m)); }
    static Iter::Seq<V> values(OrderedMap* m) { return Maps::values(entries(m)); }
    static int size(OrderedMap* m) { return m ? len(m->mp) : 0; }
    static OrderedMap* clone(OrderedMap* m) { return m ? ::create(OrderedMap{Maps::clone(m->mp)}) : nullptr; }
};

template <class K, class V> HashMap<K, V> each(OrderedMap<K, V>* map) { return OrderedMap<K, V>::entries(map); }
template <class T> struct Set {
    HashMap<T, Unit> m{};
    static bool has(Set* s, T key) { return s && s->m.has(key); }
    bool has(const T& key) const { return m.has(key); }
    void add(T key) { m.ref(key); }
    void delete_(T key) { m.del(key); }
    static int len(Set* s) { return s ? ::len(s->m) : 0; }
    static HashMap<T, Unit> keys(Set* s) { return s ? s->m : HashMap<T, Unit>(); }
    static void clear(Set* s) {
        if (s) ::clear(s->m);
    }
    bool add_if_absent(T key) {
        int before = ::len(m);
        m.ref(key);
        return ::len(m) > before;
    }
    void release() { m.release(); }
};

template <class T> Set<T>* new_set_with_size_hint(int hint) { return create(Set<T>{.m = make_map<T, Unit>(hint)}); }
template <class T> Set<T>* new_set_from_items(Slice<T> items) {
    auto s = create<Set<T>>();
    for (auto item : items) s->add(item);
    return s;
}

template <class T> struct OrderedSet {
    Set<T> m{};
    void add(T value) { m.add(value); }
    Iter::Seq<T> values() { return Maps::keys(m.m); }
    int size() { return len(m.m); }
};

template <class T> struct SyncSet {
    SyncMap<T, Unit> m{};
    void add(T key) { add_if_absent(key); }
    bool add_if_absent(T key) { return !m.load_or_store(key, Unit{}).b; }
    void range(Func<bool(T)> fn) {
        m.range([&](T key, Unit) { return fn(key); });
    }
};

template <class K, class V> struct MultiMap {
    HashMap<K, Slice<V>> m{};
    void add(K key, V value) { m.ref(key).push(value); }
    Iter::Seq<Slice<V>> values() { return Maps::values(m); }
};

template <class K, class V> struct CopyOnWriteMap {
    HashMap<K, V> m{};
    bool owned{};
    Tup2<V, bool> get(K k) { return m.find(k); }
    void set(K k, V v) {
        if (!owned) m = Maps::clone(m);
        owned = true;
        m.ref(k) = v;
    }
    Func<void()> enter_scope() {
        auto saved = *this;
        owned = false;
        return own([=, this] { *this = saved; });
    }
};

template <class K> struct CopyOnWriteSet {
    CopyOnWriteMap<K, Unit> m{};
    bool has(K k) { return m.get(k).b; }
    void add(K k) { m.set(k, Unit{}); }
    Func<void()> enter_scope() { return m.enter_scope(); }
};

}
