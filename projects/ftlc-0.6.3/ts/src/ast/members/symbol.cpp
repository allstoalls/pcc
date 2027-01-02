// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

Str key_at(int i) { return raw(i)->data->name; }

Symbol* symbol_at(int i) {
    auto symbol = raw(i);
    return UNLIKELY(symbol->flags_ == SymbolFlagsNameProxy) ? symbol->data->parent.get() : symbol;
}

int search(Str key) {
    if (!index_room) {
        u32 same = bytes_equal(tags_end() - 16, tag(key.h));
        int i = __builtin_clz(same | 1) - 16;
        return !same || i >= n ? -1 : raw(i)->name_hash() == key.h ? confirm(key, i) : compare(key, i);
    }
    if (UNLIKELY(wide)) return search_wide(key);
    auto at = index.get();
    auto end = tags_end();
    u32 mask = (u32(1) << (index_room - 1)) - 1;
    for (u32 slot = key.h;; ++slot) {
        u32 i = at[slot & mask];
        if (!i) return -1;
        if (*(end - i) == tag(key.h) && raw(int(i - 1))->name_hash() == key.h) return confirm(key, int(i - 1));
    }
}

INLINE int confirm(Str key, int i) {
    return symbols[i]->data->name.a->chars() == key.p ? i : compare(key, i);
}

COLD int compare(Str key, int i) {
    if (key_at(i) == key) return i;
    for (i = 0; i < n; ++i)
        if (key_at(i) == key) return i;
    return -1;
}

COLD int search_wide(Str key) {
    u32 mask = slots() - 1;
    for (u32 slot = key.h & mask;; slot = (slot + 1) & mask)
        if (int i = indexed(slot) - 1; i < 0 || key_at(i) == key) return i;
}

INLINE Symbol* get(Str key) {
    auto i = find(this, key);
    return i >= 0 ? symbol_at(i) : nullptr;
}

Tup2<Symbol*, bool> lookup(Str key) {
    if (auto i = find(this, key); i >= 0) return {symbol_at(i), true};
    return {nullptr, false};
}

COLD INLINE void reserve(int want) {
    if (want * per_symbol > 1 << room) grow(want);
}

COLD void grow(int want) {
    int log = room ? room : 4;
    while (want * per_symbol > 1 << log) log++;
    auto old = symbols;
    auto old_tags = room ? tags_end() - n : nullptr;
    int old_room = room;
    symbols = static_cast<P<Symbol>*>(alloc_block(usize(1) << log));
    room = u8(log);
    if (!old_room) return;
    memcpy(static_cast<void*>(symbols + 0), static_cast<const void*>(old + 0), sizeof(P<Symbol>) * usize(n));
    memcpy(tags_end() - n, old_tags, usize(n));
    free_block(old, usize(1) << old_room);
}

bool set_or_add(Str key, Symbol* symbol, bool replace) {
    key = key.hashed();
    if (filter & bit(key.h))
        if (auto i = search(key); i >= 0) {
            if (replace) symbols[i] = under_name(key, symbol);
            return replace;
        }
    add(key, symbol);
    return true;
}

void add(Str key, Symbol* symbol) {
    key = key.hashed();
    reserve(n + 1);
    symbols[n] = under_name(key, symbol);
    tags_end()[-++n] = tag(key.h);
    filter |= bit(key.h);
    if (index_room ? u32(n) * 4 > slots() * 3 || !wide && n > index_max : n > linear_max) build_index();
    else if (index_room) insert_index(key.h, n - 1);
}

INLINE void append(Symbol* symbol) {
    u32 h = symbol->name_hash();
    symbols[n] = symbol;
    tags_end()[-++n] = tag(h);
    filter |= bit(h);
}

void insert_index(u32 h, int i) {
    u32 mask = slots() - 1, slot = h & mask;
    if (UNLIKELY(wide)) {
        auto at = reinterpret_cast<u32*>(index.get());
        while (at[slot]) slot = (slot + 1) & mask;
        at[slot] = u32(i + 1);
        return;
    }
    auto at = index.get();
    while (at[slot]) slot = (slot + 1) & mask;
    at[slot] = u16(i + 1);
}

void build_index(int expected = 0) {
    int log = 6, most = max(n, expected);
    bool wider = most > index_max;
    while (3 << (log - 1) < most * 4) log++;
    if (wider) log++;
    if (log != index_room || wider != wide) {
        if (index_room) free_block(index, usize(1) << index_room);
        index_room = u8(log);
        wide = wider;
        index = static_cast<u16*>(alloc_zero(usize(1) << log));
    } else memset(static_cast<void*>(index), 0, usize(1) << log);
    if (wide) {
        for (int i = 0; i < n; ++i) insert_index(key_at(i).hash32(), i);
        return;
    }
    u32 mask = slots() - 1;
    auto at = index.get();
    auto all = symbols.get();
    for (int i = 0, count = n; i < count; ++i) {
        u32 slot = all[i]->name_hash() & mask;
        while (at[slot]) slot = (slot + 1) & mask;
        at[slot] = u16(i + 1);
    }
}

void delete_(Str key) {
    auto d = find(this, key);
    if (d < 0) return;
    memmove(static_cast<void*>(symbols + d), static_cast<const void*>(symbols + d + 1),
            sizeof(P<Symbol>) * usize(n - 1 - d));
    memmove(tags_end() - n + 1, tags_end() - n, usize(n - 1 - d));
    --n;
    if (index_room) build_index();
}

static SymbolMap* clone(SymbolMap* m) {
    if (!m) return nullptr;
    auto clone = create<SymbolMap>();
    if (!m->n) return clone;
    clone->reserve(m->n);
    clone->n = m->n;
    clone->filter = m->filter;
    memcpy(static_cast<void*>(clone->symbols + 0), static_cast<const void*>(m->symbols + 0),
           sizeof(P<Symbol>) * usize(m->n));
    memcpy(clone->tags_end() - m->n, m->tags_end() - m->n, usize(m->n));
    if (m->n > linear_max) clone->build_index();
    return clone;
}

static void clear(SymbolMap* m) {
    if (!m) return;
    m->n = 0;
    m->filter = 0;
    if (m->index_room) memset(static_cast<void*>(m->index), 0, usize(1) << m->index_room);
}
