// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include <cstring>

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {

namespace {
struct VKey {
    i64 imm;
    i32 a, b, c;
    Op op;
    Ty ty;
    bool operator==(const VKey& o) const {
        return op == o.op && ty == o.ty && imm == o.imm && a == o.a && b == o.b && c == o.c;
    }
};
struct VKeyHash {
    [[gnu::always_inline]] usize operator()(const VKey& k) const {
        u64 h = u64(k.op) * 0x9E3779B97F4A7C15ull ^ u64(k.ty) << 8;
        h ^= u64(k.imm) * 0xC2B2AE3D27D4EB4Full;
        h ^= (u64(u32(k.a)) << 1) * 0x165667B19E3779F9ull;
        h ^= (u64(u32(k.b)) << 2) * 0x27D4EB2F165667C5ull;
        h ^= u64(u32(k.c)) * 0x94D049BB133111EBull;
        return usize(h ^ (h >> 31));
    }
};
}

static bool canonicalize_constants(Function& f, Replacer* into) {
    usize clean_to = 1;
    {
        bool canonical = true;
        for (; clean_to < f.blocks.size() && canonical; ++clean_to)
            for (Inst* i : f.blocks[clean_to]->insts)
                if (i->op == Op::Const || i->op == Op::FConst || i->dead) {
                    canonical = false;
                    break;
                }
        if (!canonical) --clean_to;
        if (canonical) {
            const auto& v = f.blocks[0]->insts;
            usize k = 0;
            while (k < v.size() && (v[k]->op == Op::Const || v[k]->op == Op::FConst) && !v[k]->dead) ++k;
            for (usize j = k; j < v.size() && canonical; ++j)
                canonical = v[j]->op != Op::Const && v[j]->op != Op::FConst && !v[j]->dead;
            if (canonical && k > 1) {
                Scratch<Vec<Pair<u64, u64>>> keys;
                for (usize j = 0; j < k; ++j)
                    keys.push_back({u64(v[j]->op == Op::FConst) << 8 | u64(v[j]->ty),
                                    u64(v[j]->imm)});
                sort(keys);
                canonical = std::adjacent_find(keys.begin(), keys.end()) == keys.end();
            }
            if (canonical) return false;
        }
    }
    Replacer own(f);
    Replacer& rep = into ? *into : own;
    bool merged = false;
    struct Slot {
        u64 bits;
        Inst* first;
        u32 stamp, kind;
    };
    struct Table {
        Slot* slots = nullptr;
        usize cap = 0;
        u32 stamp = 0;
    };
    thread_local Table t;
    if (!t.cap || ++t.stamp == 0) {
        std::free(t.slots);
        t.cap = t.cap ? t.cap : 256;
        t.slots = static_cast<Slot*>(std::calloc(t.cap, sizeof(Slot)));
        t.stamp = 1;
    }
    auto slot_of = [](const Slot* slots, usize mask, u32 stamp, u64 bits, u32 kind) {
        u64 h = (bits ^ bits >> 32 ^ u64(kind) << 52) * 0x9E3779B97F4A7C15ull;
        usize s = usize(h ^ h >> 29) & mask;
        while (slots[s].stamp == stamp && (slots[s].bits != bits || slots[s].kind != kind)) s = (s + 1) & mask;
        return s;
    };
    usize used = 0;
    Scratch<Vec<Inst*>> pool;
    for (usize bi = 0; bi < f.blocks.size(); bi = bi ? bi + 1 : clean_to) {
        Block* b = f.blocks[bi];
        const auto& v = b->insts;
        bool any = false;
        for (Inst* i : v) {
            any |= i->dead;
            if (i->op != Op::Const && i->op != Op::FConst) continue;
            any = true;
            u64 bits = u64(i->imm);
            u32 kind = u32(i->op == Op::FConst) << 8 | u32(i->ty);
            usize s = slot_of(t.slots, t.cap - 1, t.stamp, bits, kind);
            if (t.slots[s].stamp == t.stamp) {
                rep.set(i, t.slots[s].first), merged = true;
            } else {
                t.slots[s] = {bits, i, t.stamp, kind};
                pool.push_back(i);
                if (++used * 2 > t.cap) {
                    Slot* old = t.slots;
                    usize n = t.cap;
                    t.cap *= 2;
                    t.slots = static_cast<Slot*>(std::calloc(t.cap, sizeof(Slot)));
                    for (usize k = 0; k < n; ++k)
                        if (old[k].stamp == t.stamp)
                            t.slots[slot_of(t.slots, t.cap - 1, t.stamp, old[k].bits, old[k].kind)] = old[k];
                    std::free(old);
                }
            }
            kill(i);
        }
        if (any) b->erase_if([](Inst* i) { return i->dead; });
    }
    Block* e = f.blocks[0];
    for (Inst* c : pool) {
        revive(c);
        c->block = e;
    }
    e->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), pool.begin(), pool.end()); });
    if (!into) rep.apply(f);
    return merged;
}

void canonicalize_constants(Function& f) { canonicalize_constants(f, nullptr); }

namespace {
class ScopedValueTable {
   public:
    ScopedValueTable(const ScopedValueTable&) = delete;
    ScopedValueTable& operator=(const ScopedValueTable&) = delete;
    ~ScopedValueTable() {
        rollback(0);
        Spare& sp = spare();
        if (sp.cap > cap_) {
            std::free(keys_);
            std::free(vals_);
        } else {
            std::free(sp.keys);
            std::free(sp.vals);
            sp = {keys_, vals_, cap_};
        }
    }
    explicit ScopedValueTable(usize expected) {
        usize cap = 16;
        while (cap < expected * 2) cap <<= 1;
        Spare& sp = spare();
        if (sp.cap >= cap) {
            keys_ = sp.keys, vals_ = sp.vals, cap_ = sp.cap;
            sp = {};
        } else {
            keys_ = static_cast<VKey*>(std::malloc(cap * sizeof(VKey)));
            vals_ = static_cast<Inst**>(std::calloc(cap, sizeof(Inst*)));
            cap_ = cap;
        }
        log_.reserve(cap / 2);
        mask_ = cap - 1;
    }
    [[gnu::always_inline]] Inst* find(const VKey& k) const {
        usize s;
        return find_slot(k, s);
    }
    [[gnu::always_inline]] Inst* find_slot(const VKey& k, usize& slot) const {
        for (usize s = VKeyHash{}(k)&mask_;; s = (s + 1) & mask_) {
            if (!vals_[s]) {
                slot = s;
                return nullptr;
            }
            if (keys_[s] == k) return vals_[s];
        }
    }
    [[gnu::always_inline]] void insert_at(usize s, const VKey& k, Inst* v) {
        if (log_.size() * 2 + 2 > mask_ + 1) return;
        keys_[s] = k;
        vals_[s] = v;
        log_.push_back(s);
    }
    void replace(const VKey& k, Inst* v) {
        usize s = VKeyHash{}(k)&mask_;
        while (!(keys_[s] == k)) s = (s + 1) & mask_;
        vals_[s] = v;
    }
    [[gnu::always_inline]] Inst* find_or_insert(const VKey& k, Inst* v) {
        usize slot;
        Inst* hit = find_slot(k, slot);
        if (!hit) insert_at(slot, k, v);
        return hit;
    }
    usize mark() const { return log_.size(); }
    void rollback(usize m) {
        while (log_.size() > m) {
            vals_[log_.back()] = nullptr;
            log_.pop_back();
        }
    }

   private:
    struct Spare {
        VKey* keys = nullptr;
        Inst** vals = nullptr;
        usize cap = 0;
    };
    static Spare& spare() {
        thread_local Spare s;
        return s;
    }
    VKey* keys_ = nullptr;
    Inst** vals_ = nullptr;
    Vec<usize> log_;
    usize mask_, cap_;
};
}

namespace {
class CellVersions {
   public:
    CellVersions(const CellVersions&) = delete;
    CellVersions& operator=(const CellVersions&) = delete;
    explicit CellVersions(usize max_cells) {
        usize cap = 16;
        while (cap < max_cells * 2) cap <<= 1;
        Spare& sp = spare();
        if (sp.cap >= cap) {
            slots_ = sp.slots, cap_ = sp.cap, stamp_ = sp.stamp + 1;
            sp = {};
            if (stamp_ == 0) {
                std::memset(static_cast<void*>(slots_), 0, cap_ * sizeof(Slot));
                stamp_ = 1;
            }
        } else {
            slots_ = static_cast<Slot*>(std::calloc(cap, sizeof(Slot)));
            cap_ = cap, stamp_ = 1;
        }
        mask_ = cap - 1;
    }
    ~CellVersions() {
        Spare& sp = spare();
        if (sp.cap > cap_) {
            std::free(slots_);
        } else {
            std::free(sp.slots);
            sp = {slots_, cap_, stamp_};
        }
    }
    [[gnu::always_inline]] i32 find(u64 k) const {
        for (usize s = hash(k);; s = (s + 1) & mask_) {
            if (slots_[s].stamp != stamp_) return 0;
            if (slots_[s].key == k) return slots_[s].val;
        }
    }
    i32& operator[](u64 k) {
        for (usize s = hash(k);; s = (s + 1) & mask_) {
            Slot& x = slots_[s];
            if (x.stamp != stamp_) {
                x = {k, 0, stamp_};
                return x.val;
            }
            if (x.key == k) return x.val;
        }
    }

   private:
    struct Slot {
        u64 key;
        i32 val;
        u32 stamp;
    };
    struct Spare {
        Slot* slots = nullptr;
        usize cap = 0;
        u32 stamp = 0;
    };
    static Spare& spare() {
        thread_local Spare s;
        return s;
    }
    [[gnu::always_inline]] usize hash(u64 k) const {
        u64 h = k * 0x9E3779B97F4A7C15ull;
        return usize(h ^ h >> 32) & mask_;
    }
    Slot* slots_;
    usize cap_, mask_;
    u32 stamp_;
};
}

static i64 low_bits(u64 x, u32 bits, bool sgn) {
    u64 low = x & ((1ULL << bits) - 1);
    return i64(sgn && (low >> (bits - 1)) ? low | ~((1ULL << bits) - 1) : low);
}

static constexpr int sign_extending_tag = 16;
void local_value_numbering(const Module& m, Function& f) {
#ifdef FTL_CHECKED
    verify_dominance(f);
#endif
    Replacer rep(f);
    bool merged = canonicalize_constants(f, &rep);
    compute_rpo(f);
    compute_dominators(f);
    AliasInfo ai(m, f, true);
    usize nkeys = 16 + function_size(f);
    i32 next = 1;
    struct ClassVersions {
        i32 ver, any_write, for_k, for_t, epoch, base, scale;
    };
    Scratch<Vec<ClassVersions>> versions;
    versions.assign(usize(ai.num_classes()), {});
    i32 join_epoch = 0;
    i32 named_epoch = 0;
    constexpr u8 untyped = TbaaClasses;
    struct TypedVersions {
        i32 epoch[TbaaClasses + 1], v0[TbaaClasses + 1];
    };
    TypedVersions tv{};
    i32 nbv[TbaaClasses + 1]{}, bcount[TbaaClasses]{};
    Vec<Pair<i32*, i32>> ver_undo;
    ver_undo.reserve(nkeys);
    auto bump = [&](i32& v) {
        ver_undo.push_back({&v, v});
        v = next++;
    };
    auto bump_typed_raw = [&](i32* arr, u8 t) {
        if (t == TbaaAny) {
            bump(arr[untyped]);
        } else {
            bump(arr[t]);
            bump(arr[TbaaAny]);
        }
    };
    bool have_based = false;
    auto bump_typed = [&](i32* arr, u8 t) {
        bump_typed_raw(arr, t);
        if (have_based && (arr == tv.epoch || arr == tv.v0)) bump_typed_raw(nbv, t);
    };
    auto typed_ver = [](const i32* arr, u8 t) { return max(arr[t], arr[untyped]); };
    bool region_named = false;
    bool region_clean = false;
    bool region_heap = false;
    i8 hdr_loads = -1;
    auto heap_only = [&](Inst* addr) {
        if (hdr_loads < 0) {
            hdr_loads = 0;
            for (const Inst* i : insts_of(f))
                if (i->op == Op::Load && i->tbaa == TbaaHdr && !f.stack_vectors && (hdr_loads = 1)) break;
        }
        if (!hdr_loads && verify_memos() && ai.roots_of(addr) == AliasInfo::vec_buffer_bit) [[unlikely]]
            fatal("internal: local_value_numbering: a buffer root without a header load");
        return hdr_loads && ai.roots_of(addr) == AliasInfo::vec_buffer_bit;
    };
    struct BlockWrites {
        Vec<i32> classes;
        Vec<Inst*> stores;
        i32 seen_by = 0;
        u16 types = 0;
        u8 mem = 0;
    };
    BlockMap<BlockWrites> writes_of(f);
    struct BasedWrite {
        Inst* base;
        i64 off, w;
        u8 tb;
        i32 block;
    };
    Vec<BasedWrite> based_writes;
    Vec<u32> based_at;
    constexpr u32 based_classes = 1u << TbaaI16 | 1u << TbaaI32 | 1u << TbaaI64 | 1u << TbaaPtr | 1u << TbaaHdr;
    auto based_form = [&](Inst* addr, u8 tb, BaseOffset<Inst>& bo) {
        if (!(based_classes >> tb & 1) || ai.class_of(addr) != AliasInfo::unknown_class) return false;
        bo = base_offset(addr);
        return bo.off > -(i64{1} << 32) && bo.off < (i64{1} << 32);
    };
    bool typed = false;
    auto load_form = [](Ty mem, bool sgn) { return 1u << (u32(mem) * 2 + (ty_size(mem) < 4 && sgn)); };
    u32 i32_load_forms = 0;
    auto addr_root = [](Inst* a, u64 off = 0) {
        if (a->op == Op::Add && a->ops[1]->op == Op::Const) off += u64(a->ops[1]->imm), a = a->ops[0];
        return usize((u64(a->id) * 0x9E3779B97F4A7C15ull + off) >> 54);
    };
    u64 narrow_loaded[16] = {};
    auto narrow_at = [&](Inst* a, u64 off = 0) {
        usize r = addr_root(a, off);
        return narrow_loaded[r >> 6] >> (r & 63) & 1;
    };
    constexpr usize max_narrowed = 5;
    usize max_cells = 0;
    Block* sb = nullptr;
    auto local = [&](i32 c) {
        writes_of[sb].mem |= 2;
        auto& v = writes_of[sb].classes;
        if (!contains(v, c)) v.push_back(c);
    };
    bool pack_loads = false;
    for (Block* blk : f.blocks) {
        sb = blk;
        bool any_typed = false;
        for (Inst* i : sb->insts) {
            any_typed |= i->tbaa != TbaaAny;
            if (i->op == Op::Load) {
                pack_loads |= i->mem == Ty::V128;
                if (i->ty == Ty::I32) {
                    i32_load_forms |= load_form(i->mem, i->mem_signed);
                    if (ty_size(i->mem) < 4) {
                        usize r = addr_root(rep.resolve(i->ops[0]));
                        narrow_loaded[r >> 6] |= 1ULL << (r & 63);
                    }
                }
            }
            bool writes = i->op == Op::Call ? !pure_call(i) && !readonly_call(i)
                                            : i->op == Op::Syscall || (i->op == Op::VMem && !is_prefetch(i));
            if (writes && grows_call(i)) writes_of[sb].mem |= 4, writes_of[sb].types |= 1u << TbaaHdr;
            else if (writes) writes_of[sb].mem |= 5;
            if (writes && i->op == Op::Call) ai.for_each_passed_class(i, local);
            if (i->op == Op::Store || i->op == Op::MemCopy) {
                if (i->op == Op::Store) nkeys += i->ops[1]->is_const() ? 3 + max_narrowed : 2;
                max_cells += 9;
                i32 c = ai.class_of(i->ops[0]);
                if (!ai.addressable(c) && ai.escapes(c)) writes_of[sb].mem |= 4;
                BaseOffset<Inst> bo;
                if (!ai.escapes(c)) {
                    if (i->op == Op::Store && ty_size(i->mem) <= 32 && ai.offset_of(i->ops[0]) != AliasInfo::unknown_offset)
                        writes_of[sb].stores.push_back(i);
                    else local(c);
                } else if (i->op == Op::Store && ty_size(i->mem) <= 32
                           && based_form(rep.resolve(i->ops[0]), i->tbaa, bo))
                    based_writes.push_back({bo.base, bo.off, i64(ty_size(i->mem)), i->tbaa, sb->id});
                else if (i->op == Op::Store && i->tbaa != TbaaAny)
                    writes_of[sb].types |= u16(1u << i->tbaa);
                else if (i->op == Op::Store && c == AliasInfo::unknown_class && heap_only(i->ops[0]))
                    writes_of[sb].mem |= 8;
                else writes_of[sb].mem |= 1;
            }
        }
        typed |= any_typed;
    }
    have_based = !based_writes.empty();
    Vec<i32> base_ix, own;
    if (have_based) {
        based_at.assign(f.blocks.size() + 1, 0);
        for (const BasedWrite& bw : based_writes)
            ++based_at[usize(bw.block) + 1];
        for (usize b = 0; b < f.blocks.size(); ++b) based_at[b + 1] += based_at[b];
        base_ix.assign(usize(f.next_id), -1);
        i32 nb = 0;
        for (const BasedWrite& bw : based_writes)
            if (base_ix[bw.base->id] < 0) base_ix[bw.base->id] = nb++;
        own.assign(usize(nb) * TbaaClasses, 0);
        max_cells += based_writes.size() * 9;
    }
    auto own_of = [&](Inst* b, u8 tb) -> i32* {
        usize id = usize(b->id);
        return id < base_ix.size() && base_ix[id] >= 0 ? &own[usize(base_ix[id]) * TbaaClasses + tb]
                                                       : nullptr;
    };
    ScopedValueTable table(nkeys);
    Vec<i32> region_local;
    Vec<Inst*> region_stores;
    u16 region_types = 0;
    Vec<u32> region_based;
    usize region_nbased = 0;
    Scratch<Vec<Block*>> work;
    auto join_writes = [&](Block* j) -> u8 {
        region_local.clear();
        region_stores.clear();
        region_types = 0;
        region_based.clear();
        region_nbased = 0;
        region_named = true;
        region_clean = false;
        Block* d = j->idom;
        if (!d || d == j) return 3;
        work.clear();
        for (Block* p : j->preds) work.push_back(p);
        usize visited = 0;
        u8 w = 0;
        while (!work.empty()) {
            Block* x = take_back(work);
            if (x == d) continue;
            BlockWrites& bw = writes_of[x];
            if (bw.seen_by == j->id + 1) continue;
            if (++visited > 32) {
                region_local.clear();
                region_stores.clear();
                return 3;
            }
            w |= bw.mem;
            region_types |= bw.types;
            if (u32 n = have_based ? based_at[x->id + 1] - based_at[x->id] : 0) {
                if ((region_nbased += n) <= 16) {
                    region_based.push_back(u32(x->id));
                } else {
                    for (u32 k = based_at[x->id]; k < based_at[x->id + 1]; ++k)
                        region_types |= u16(1u << based_writes[k].tb);
                }
            }
            for (i32 c : bw.classes)
                if (!contains(region_local, c))
                    region_local.push_back(c);
            region_stores.insert(region_stores.end(), bw.stores.begin(), bw.stores.end());
            bw.seen_by = j->id + 1;
            for (Block* p : x->preds) work.push_back(p);
        }
        region_clean = !w && !region_types && !region_nbased && region_stores.empty() && region_local.empty();
        region_named = w & 4;
        region_heap = w & 8;
        if (region_stores.size() > 16) {
            for (const Inst* st : region_stores)
                if (i32 c = ai.class_of(st->ops[0]); !contains(region_local, c))
                    region_local.push_back(c);
            region_stores.clear();
        }
        return w & 3;
    };
    CellVersions cells(max_cells);
    auto cell_key = [](i32 c, i64 cell) {
        return u64(u32(c)) << 32 | u32(cell);
    };
    auto cell_ver = [&](i32 c, i64 cell) { return cells.find(cell_key(c, cell)); };
    auto field_key = [](i32 c, i64 cell) {
        return (u64(u32(c)) << 32 | u32(cell)) ^ (1ull << 63);
    };
    auto field_ver = [&](i32 c, i64 cell) { return cells.find(field_key(c, cell)); };
    auto vcell_key = [](i32 c, IndexPart v, i64 cell) {
        return (1ull << 62) ^ (u64(u32(c)) << 40)
            ^ (u64(u32(v.root->id)) << 14) ^ (u64(v.scale) << 20)
            ^ (u64(cell) & 0x3FFF);
    };
    auto vcell_ver = [&](i32 c, IndexPart v, i64 cell) { return cells.find(vcell_key(c, v, cell)); };
    auto v_form = [&](Inst* addr, i32 c, IndexPart* v, i64* off) { return shared_index_form(ai, addr, c, v, off); };
    auto bcell_key = [](u8 tb, Inst* b, i64 cell) {
        return (3ull << 62) ^ (u64(tb) << 57) ^ (u64(u32(b->id)) << 25)
            ^ (u64(cell) & 0x1FFFFFF);
    };
    auto count = [&](i32& v) {
        ver_undo.push_back({&v, v});
        ++v;
    };
    auto based_write = [&](Inst* b, i64 off, i64 w, u8 tb) {
        i32* o = own_of(b, tb);
        if (!o) {
            bump_typed(tv.epoch, tb);
            bump_typed(tv.v0, tb);
            return;
        }
        bump_typed_raw(tv.epoch, tb);
        bump_typed_raw(tv.v0, tb);
        for (i64 cell = off >> 2; cell <= last_cell(off, w); ++cell) bump(cells[bcell_key(tb, b, cell)]);
        count(bcount[tb]);
        count(*o);
    };
    auto strided = [&](Inst* addr, i64* fc) -> i64 {
        i64 st = ai.stride_of(addr, fc);
        IndexPart v;
        i64 o;
        if (st != 0 && st <= 8 && v_form(addr, ai.class_of(addr), &v, &o)) return 0;
        return st;
    };
    auto bump_vepoch = [&](i32 c) {
        bump(versions[c].epoch);
        if (versions[c].base) {
            ver_undo.push_back({&versions[c].base, versions[c].base});
            versions[c].base = 0;
        }
    };
    auto bump_class = [&](i32 c) {
        bump(versions[c].any_write);
        bump(versions[c].ver);
        bump(versions[c].for_k);
        bump(versions[c].for_t);
        bump_vepoch(c);
    };
    enum : u8 { UnknownClassForm, KForm, TForm, UForm };
    struct KeySite {
        Inst* addr;
        Inst* bbase;
        i64 boff, bw;
        i32 c;
        u8 form;
        bool width_failed;
        i64 pos, last;
    };
    KeySite site_tmp{};
    auto two_cells = [](i64 o, i64 w) { return last_cell(o, w) - (o >> 2) <= 1; };
    auto based_site = [&](KeySite& site) {
        if (site.bw > 8) return false;
        BaseOffset<Inst> bo = base_offset(site.addr);
        if (bo.off <= -(i64{1} << 32) || bo.off >= (i64{1} << 32) || !two_cells(bo.off, site.bw))
            return false;
        site.bbase = bo.base, site.boff = bo.off;
        return true;
    };
    auto based_parts = [&](u8 tb, const KeySite& site, i64& shared, i64& vc, i32& lo, i32& hi) {
        i32* o = own_of(site.bbase, tb);
        lo = hi = 0;
        if (o) {
            i64 a = site.boff >> 2, b = (site.boff + site.bw - 1) >> 2;
            lo = cells.find(bcell_key(tb, site.bbase, a));
            hi = b == a ? lo : cells.find(bcell_key(tb, site.bbase, b));
        }
        shared = typed_ver(nbv, tb);
        vc = bcount[tb] - (o ? *o : 0);
    };
    auto load_key = [&](Inst* addr, Ty mem, bool mem_signed, Ty ty, u8 tb, KeySite& site) {
        i32 c = ai.class_of(addr);
        i64 tag = i64(mem)
            | (ty_size(mem) < ty_size(ty) && (ty == Ty::I32 || ty == Ty::I64) && mem_signed ? sign_extending_tag : 0);
        i64 shared = !ai.escapes(c) ? join_epoch : ai.addressable(c) ? typed_ver(tv.epoch, tb) : named_epoch;
        i64 off = ai.offset_of(addr), w = ty_size(mem), fc = 0, st = 0;
        i64 vc;
        i32 lo, hi;
        site.c = c;
        site.addr = addr, site.bbase = nullptr, site.bw = w;
#if FTLC_CUDA
        if (ai.frozen(c)) [[unlikely]] {
            site.form = UForm, site.width_failed = true;
            return VKey{tag | 128 | 64, addr->id, 0, 0, Op::Load, ty};
        }
#endif
        site.width_failed = c != AliasInfo::unknown_class && off != AliasInfo::unknown_offset;
        if (c == AliasInfo::unknown_class) {
            lo = hi = typed_ver(tv.v0, tb);
            vc = 0;
            site.form = UnknownClassForm;
            if (have_based && (based_classes >> tb & 1) && based_site(site)) {
                based_parts(tb, site, shared, vc, lo, hi);
                tag |= 32 | 64;
                site.width_failed = true;
            }
        } else if (off != AliasInfo::unknown_offset && two_cells(off, w)) {
            lo = cell_ver(c, off >> 2);
            i64 last = last_cell(off, w);
            hi = last == off >> 2 ? lo : cell_ver(c, last);
            vc = versions[c].for_k;
            tag |= 32;
            site.width_failed = false;
            site.form = KForm, site.pos = off, site.last = last_cell(off, w);
        } else if ((st = strided(addr, &fc)) != 0 && two_cells(((fc % st) + st) % st, w)) {
            i64 m = ((fc % st) + st) % st;
            lo = field_ver(c, m >> 2);
            hi = (m + w - 1) >> 2 == m >> 2 ? lo : field_ver(c, (m + w - 1) >> 2);
            vc = versions[c].for_t;
            tag |= 64;
            site.form = TForm, site.pos = m, site.last = (m + w - 1) >> 2;
        } else if (IndexPart v; w <= 8 && v_form(addr, c, &v, &fc) && two_cells(fc, w)) {
            lo = vcell_ver(c, v, fc >> 2);
            hi = (fc + w - 1) >> 2 == fc >> 2 ? lo : vcell_ver(c, v, (fc + w - 1) >> 2);
            vc = versions[c].epoch;
            if (versions[c].base != 0 && (versions[c].base != v.root->id + 1 || versions[c].scale != v.scale))
                lo = hi = versions[c].ver;
            tag |= 128;
            site.form = UForm;
            site.width_failed = true;
        } else {
            lo = hi = versions[c].any_write;
            vc = versions[c].ver;
            site.form = UForm;
        }
        return VKey{tag | (shared & 0xFFFFFFF) << 8 | (vc & 0xFFFFFFF) << 36, addr->id, lo, hi, Op::Load, ty};
    };
    auto retyped_key = [&](VKey k, KeySite& site, u8 tb) {
        if (have_based && site.c == AliasInfo::unknown_class && (based_classes >> tb & 1)
            && (site.bbase || based_site(site))) {
            i64 shared, vc;
            based_parts(tb, site, shared, vc, k.b, k.c);
            k.imm = (k.imm & 31) | 32 | 64 | (shared & 0xFFFFFFF) << 8 | (vc & 0xFFFFFFF) << 36;
            return k;
        }
        if (site.c == AliasInfo::unknown_class) k.b = k.c = typed_ver(tv.v0, tb);
        if (ai.escapes(site.c) && ai.addressable(site.c))
            k.imm = (k.imm & ~(i64{0xFFFFFFF} << 8)) | (i64(typed_ver(tv.epoch, tb)) & 0xFFFFFFF) << 8;
        return k;
    };
    auto narrowed_key = [&](VKey k, const KeySite& site, Inst* addr, Ty w, bool sgn) {
        if (site.width_failed) return load_key(addr, w, sgn, Ty::I32, TbaaAny, site_tmp);
        k.ty = Ty::I32;
        k.imm = (k.imm & ~i64{0xFF}) | i64(w) | (ty_size(w) < 4 && sgn ? sign_extending_tag : 0)
            | (site.form == KForm ? 32 : site.form == TForm ? 64 : 0);
        if (site.form == KForm || site.form == TForm) {
            i64 last = last_cell(site.pos, ty_size(w));
            k.c = last == site.pos >> 2 ? k.b
                : last == site.last     ? k.c
                : site.form == KForm   ? cell_ver(site.c, last)
                                        : field_ver(site.c, last);
        }
        return k;
    };
    auto part_key = [](VKey k, i32 c, i64 off) {
        k.a = -1 - i32((u64(c) << 16 ^ u64(off)) & 0x3FFFFFFF);
        return k;
    };
    auto known_value = [&](auto& self, Inst* x, int depth, i64& v) -> bool {
        x = rep.resolve(x);
        if (x->op == Op::Const) return v = x->imm, true;
        if (depth == 0 || (x->ty != Ty::I32 && x->ty != Ty::I64) || x->ops.empty()
            || !self(self, x->ops[0], depth - 1, v))
            return false;
        i64 b = 0;
        u64 u = u64(v);
        bool from32 = x->ops[0]->ty == Ty::I32, by = x->ops.size() == 2 && self(self, x->ops[1], 0, b);
        if (x->op == Op::ZExt && from32) v = u32(u);
        else if (x->op == Op::SExt && from32) v = i32(u);
        else if (x->op == Op::Add && by) v = i64(u + u64(b));
        else if (x->op == Op::Shl && by && b >= 0 && b < 32) v = i64(u << b);
        else return false;
        if (x->ty == Ty::I32) v = i32(v);
        return true;
    };
    auto clobber = [&](Inst* addr, i64 width, u8 tb) {
        i32 c = ai.class_of(addr);
        if (BaseOffset<Inst> bo; have_based && width > 0 && width <= 32 && based_form(addr, tb, bo)) {
            based_write(bo.base, bo.off, width, tb);
            return;
        }
        if (c == AliasInfo::unknown_class) {
            if (!heap_only(addr)) bump_typed(tv.epoch, tb);
            bump_typed(tv.v0, tb);
            return;
        }
        bump(versions[c].any_write);
        i64 off = ai.offset_of(addr), fc = 0, st = 0;
        if (i64 o0, x; off == AliasInfo::unknown_offset && addr->op == Op::Add && addr->ops.size() == 2
            && ai.class_of(addr->ops[0]) == c && (o0 = ai.offset_of(addr->ops[0])) != AliasInfo::unknown_offset
            && known_value(known_value, addr->ops[1], 16, x) && x > -(i64{1} << 32) && x < (i64{1} << 32))
            off = o0 + x;
        IndexPart v{};
        if (off != AliasInfo::unknown_offset && width > 0 && width <= 32) {
            for (i64 cell = off >> 2; cell <= last_cell(off, width); ++cell) bump(cells[cell_key(c, cell)]);
            bump(versions[c].for_t);
            bump_vepoch(c);
        } else if (width > 0 && width <= 8 && (st = strided(addr, &fc)) != 0) {
            i64 m = ((fc % st) + st) % st;
            for (i64 cell = m >> 2; cell <= (m + width - 1) >> 2; ++cell) bump(cells[field_key(c, cell)]);
            bump(versions[c].for_k);
            bump_vepoch(c);
        } else if (width > 0 && width <= 8 && v_form(addr, c, &v, &fc)) {
            if (versions[c].base != v.root->id + 1 || versions[c].scale != v.scale) {
                bump(versions[c].epoch);
                ver_undo.push_back({&versions[c].base, versions[c].base});
                ver_undo.push_back({&versions[c].scale, versions[c].scale});
                versions[c].base = v.root->id + 1;
                versions[c].scale = i32(v.scale);
            }
            for (i64 cell = fc >> 2; cell <= (fc + width - 1) >> 2; ++cell) bump(cells[vcell_key(c, v, cell)]);
            bump(versions[c].ver);
            bump(versions[c].for_k);
            bump(versions[c].for_t);
        } else {
            bump(versions[c].ver);
            bump(versions[c].for_k);
            bump(versions[c].for_t);
            bump_vepoch(c);
        }
        if (ai.addressable(c)) bump_typed(tv.v0, tb);
    };
    bool changed = false;
    Vec<Inst*> new_consts;
    Vec<Pair<Inst*, Inst*>> new_exts;
    auto narrow_stored = [&](Inst* st, bool sgn) __attribute__((noinline)) -> Inst* {
        Inst* x = st->ops[1];
        bool byte = st->mem == Ty::I8;
        if (x->is_const()) {
            Inst* c = f.new_inst(Op::Const, Ty::I32);
            c->imm = low_bits(u64(x->imm), byte ? 8 : 16, sgn);
            c->block = f.blocks[0];
            new_consts.push_back(c);
            return c;
        }
        bool load = x->op == Op::Load && x->ty == Ty::I32, l8 = load && x->mem == Ty::I8, l16 = load && x->mem == Ty::I16;
        bool zx8 = x->op == Op::ZExt8 || (l8 && !x->mem_signed), sx8 = x->op == Op::SExt8 || (l8 && x->mem_signed);
        bool zx16 = x->op == Op::ZExt16 || (l16 && !x->mem_signed), sx16 = x->op == Op::SExt16 || (l16 && x->mem_signed);
        if (is_compare(x->op) || (byte ? (sgn ? sx8 : zx8) : (sgn ? sx8 || sx16 || zx8 : zx8 || zx16))) return x;
        Op op = byte ? (sgn ? Op::SExt8 : Op::ZExt8) : (sgn ? Op::SExt16 : Op::ZExt16);
        if (!new_exts.empty() && new_exts.back().second == st && new_exts.back().first->op == op)
            return new_exts.back().first;
        VKey k{0, x->id, -1, -1, op, Ty::I32};
        usize slot;
        if (Inst* hit = table.find_slot(k, slot)) return hit;
        Inst* e = f.new_inst(op, Ty::I32);
        e->ops.push_back(x);
        e->block = st->block;
        new_exts.push_back({e, st});
        table.insert_at(slot, k, e);
        return e;
    };
    auto narrow_keys = [&](Inst* i) __attribute__((noinline)) {
        Ty m = i->mem;
        Inst* x = i->ops[1];
        auto same_field = [&](Inst* o) {
            if (o->op == Op::ZExt8 || o->op == Op::SExt8 || o->op == Op::ZExt16 || o->op == Op::SExt16) o = o->ops[0];
            return o->op == Op::Load && o->ops[0] == i->ops[0] && o->mem == m;
        };
        if (x->ty != Ty::I32 && !x->is_const()) return;
        if ((x->op == Op::Add || x->op == Op::Sub || x->op == Op::And || x->op == Op::Or || x->op == Op::Xor)
            && (same_field(x->ops[0]) || same_field(x->ops[1])))
            return;
        u8 cls[2] = {TbaaAny, i->tbaa};
        if (i->tbaa == TbaaAny && typed && m == Ty::I16) cls[1] = TbaaI16;
        KeySite ks{};
        VKey k0{};
        bool have = false;
        for (bool sgn : {false, true}) {
            if (!(i32_load_forms & load_form(m, sgn))) continue;
            if (!have) k0 = load_key(i->ops[0], m, false, Ty::I32, TbaaAny, ks), have = true;
            VKey ke = k0;
            if (sgn) ke.imm |= sign_extending_tag;
            for (usize n = 0; n < 2; ++n) {
                if (n && cls[n] == TbaaAny) continue;
                VKey k = n ? retyped_key(ke, ks, cls[n]) : ke;
                table.find_or_insert(k, i);
            }
        }
    };
    auto forward_store = [&](Inst* st, Ty m, Ty vt, Inst* v, KeySite& site) __attribute__((always_inline)) {
        VKey k0 = load_key(st->ops[0], m, false, vt, TbaaAny, site);
        u8 cls[4] = {TbaaAny, st->tbaa, TbaaAny, TbaaAny};
        if (st->tbaa == TbaaAny && typed) {
            cls[1] = m == Ty::I32 ? TbaaI32 : m == Ty::I64 ? TbaaI64 : m == Ty::F64 ? TbaaF64 : m == Ty::F32 ? TbaaF32 : TbaaAny;
            if (m == Ty::I64) cls[2] = TbaaPtr, cls[3] = TbaaHdr;
        }
        for (usize n = 0; n < 4; ++n)
            if (!n || cls[n] != TbaaAny) table.find_or_insert(n ? retyped_key(k0, site, cls[n]) : k0, v);
        return k0;
    };
    pack_loads &= target_has_vec128_int;
    UnorderedMap<i64, Inst*> lane_addr;
    auto lane_key = [](i32 c, i64 off, bool f32) { return (i64(c) << 40) + off * 2 + (f32 ? 1 : 0); };
    Vec<Pair<Inst*, Inst*>> new_packs;
    auto note_lane = [&](Inst* st) __attribute__((noinline)) {
        Ty m = st->mem;
        if (!((m == Ty::F64 || m == Ty::F32) && (st->ops[1]->ty == m || (m == Ty::F32 && is_float_exact(st->ops[1], 0)))))
            return;
        i32 c = ai.class_of(st->ops[0]);
        i64 off = ai.offset_of(st->ops[0]);
        if (c == AliasInfo::unknown_class || off == AliasInfo::unknown_offset || off < 0 || off > (i64{1} << 36)) return;
        lane_addr[lane_key(c, off, m == Ty::F32)] = st->ops[0];
    };
    auto pack_load = [&](Inst* ld) __attribute__((noinline)) -> Inst* {
        i32 c = ai.class_of(ld->ops[0]);
        i64 off = ai.offset_of(ld->ops[0]);
        if (c == AliasInfo::unknown_class || off == AliasInfo::unknown_offset || off < 0 || off > (i64{1} << 36))
            return nullptr;
        for (Ty m : {Ty::F64, Ty::F32}) {
            usize n = m == Ty::F64 ? 2 : 4;
            i64 w = m == Ty::F64 ? 8 : 4;
            Inst* v[4] = {};
            bool stored = false;
            for (usize k = 0; k < n; ++k) {
                auto it = lane_addr.find(lane_key(c, off + i64(k) * w, m == Ty::F32));
                if (it == lane_addr.end()) break;
                KeySite site{};
                Inst* x = table.find(load_key(it->second, m, false, m, TbaaAny, site));
                if (!x && m == Ty::F32) x = table.find(load_key(it->second, m, false, Ty::F64, TbaaAny, site));
                if (!x || !x->block || (x->ty != m && !(m == Ty::F32 && x->ty == Ty::F64))) break;
                stored |= x->op != Op::Load;
                v[k] = x;
            }
            if (!v[n - 1] || !stored) continue;
            Block* b = ld->block;
            auto lane = [&](Inst* x) {
                if (x->ty != m) {
                    Inst* tr = f.new_inst(Op::FTrunc, m);
                    tr->ops.push_back(x);
                    tr->block = b;
                    new_packs.push_back({tr, ld});
                    x = tr;
                }
                Inst* sp = f.new_inst(Op::Splat, Ty::V128);
                sp->ops.push_back(x);
                sp->mem = m;
                sp->imm = splat_low_any;
                sp->block = b;
                new_packs.push_back({sp, ld});
                return sp;
            };
            auto unpack = [&](Inst* x, Inst* y, i64 enc) {
                Inst* u = f.new_inst(Op::VOp, Ty::V128);
                u->ops.assign({x, y});
                u->imm = enc;
                u->block = b;
                new_packs.push_back({u, ld});
                return u;
            };
            Inst* s[4] = {};
            for (usize k = 0; k < n; ++k) s[k] = lane(v[k]);
            if (n == 2) return unpack(s[0], s[1], 0x14);
            Inst* lo = unpack(s[0], s[1], x86_vop_unpcklps);
            Inst* hi = unpack(s[2], s[3], x86_vop_unpcklps);
            return unpack(lo, hi, 0x14);
        }
        return nullptr;
    };
    struct RunStore {
        TypedVersions v;
        i64 lo, w;
    };
    Inst* run_base = nullptr;
    TypedVersions run_start{};
    Vec<RunStore> run;
    auto key_at = [&](Inst* l, const TypedVersions& at) {
        u8 tb = l->tbaa, u = untyped;
        i32 e = tv.epoch[tb], eu = tv.epoch[u], v = tv.v0[tb], vu = tv.v0[u];
        tv.epoch[tb] = at.epoch[tb], tv.epoch[u] = at.epoch[u], tv.v0[tb] = at.v0[tb], tv.v0[u] = at.v0[u];
        VKey k = load_key(l->ops[0], l->mem, l->mem_signed, l->ty, tb, site_tmp);
        tv.epoch[tb] = e, tv.epoch[u] = eu, tv.v0[tb] = v, tv.v0[u] = vu;
        return k;
    };
    auto run_lookup = [&](Inst* l) -> Inst* {
        if (!run_base || ai.class_of(l->ops[0]) != AliasInfo::unknown_class) return nullptr;
        BaseOffset<Inst> at = base_offset(l->ops[0], true, 1);
        if (at.base != run_base) return nullptr;
        i64 lo = at.off;
        i64 w = ty_size(l->mem);
        for (usize k = run.size(); k-- > 0;)
            if (!ends_by(lo, w, run[k].lo) && !ends_by(run[k].lo, run[k].w, lo)) return table.find(key_at(l, run[k].v));
        return table.find(key_at(l, run_start));
    };
    struct Frame {
        Block* b;
        usize child;
        usize table_mark, ver_mark, ro_mark;
        i32 end_ver;
    };
    Scratch<Vec<Frame>> st;
    st.reserve(f.blocks.size());
    i32 call_ver = 0;
    Vec<Pair<i32, Inst*>> ro_calls;
    usize visited = 0;
    auto op_id = [](const Inst* i, usize n) { return n < i->ops.size() ? i->ops[n]->id : -1; };
    auto visit = [&](Block* b) {
        Frame fr{b, 0, table.mark(), ver_undo.size(), ro_calls.size(), 0};
        ++visited;
        run_base = nullptr;
        call_ver = b->preds.size() == 1 && !st.empty() && b->preds[0] == st.back().b ? st.back().end_ver : next++;
        if (b->preds.size() != 1) {
            u8 w = join_writes(b);
            if (region_clean && !st.empty() && b->idom == st.back().b) call_ver = st.back().end_ver;
            if (region_named) bump(named_epoch);
            if (w & 1) {
                bump_typed(tv.epoch, TbaaAny);
            } else {
                if (region_heap) bump_typed(tv.v0, TbaaAny);
                for (u32 r = region_types & ~1u; r; r &= r - 1)
                    bump_typed(tv.epoch, u8(std::countr_zero(r)));
                for (u32 x : region_based)
                    for (u32 k = based_at[x]; k < based_at[x + 1]; ++k)
                        based_write(based_writes[k].base, based_writes[k].off, based_writes[k].w, based_writes[k].tb);
            }
            if (w == 3 && region_local.empty()) {
                bump(join_epoch);
            } else {
                for (i32 c : region_local) bump_class(c);
                for (Inst* st : region_stores) clobber(st->ops[0], i64(ty_size(st->mem)), st->tbaa);
            }
        }
        for (Inst* i : b->insts) {
            rep.resolve_ops(i);
            switch (i->op) {
                case Op::Load: {
                    VKey k = load_key(i->ops[0], i->mem, i->mem_signed, i->ty, i->tbaa, site_tmp);
                    usize slot;
                    Inst* hit = table.find_slot(k, slot);
                    if (!hit && i->ty == Ty::I32 && site_tmp.form == KForm
                        && (i->mem == Ty::I32 ? (site_tmp.pos & 3) == 0 : i->mem == Ty::I8 && (site_tmp.pos & 3) == 3)) {
                        VKey pk = part_key(k, site_tmp.c, site_tmp.pos);
                        hit = table.find(pk);
                        if (hit && hit->ty == Ty::I64) {
                            u64 top = u64(hit->imm) >> 56;
                            hit = f.new_inst(Op::Const, Ty::I32);
                            hit->imm = i->mem_signed ? i64(i8(top)) : i64(top);
                            table.replace(pk, hit);
                        }
                    }
                    if (!hit) {
                        hit = run_lookup(i);
                        if (hit && hit->op == Op::Load) hit = nullptr;
                    }
                    if (hit) {
                        if (hit->op == Op::Store) {
                            hit = narrow_stored(hit, i->mem_signed);
                        } else if (!hit->block) {
                            hit->block = f.blocks[0];
                            new_consts.push_back(hit);
                        }
                        rep.set(i, hit);
                        kill(i);
                        changed = true;
                    } else if (Inst* v = pack_loads && i->mem == Ty::V128 && i->ty == Ty::V128 ? pack_load(i) : nullptr) {
                        rep.set(i, v);
                        kill(i);
                        changed = true;
                    } else {
                        table.insert_at(slot, k, i);
                    }
                    continue;
                }
                case Op::Store: {
                    call_ver = next++;
                    Inst* bits = nullptr;
                    if (Inst* v = i->ops[1]; i->mem == Ty::I64 && v->op == Op::Bitcast && v->ops[0]->ty == Ty::F64)
                        bits = v, i->mem = Ty::F64, set_operand(i, 1, v->ops[0]), changed = true;
                    BaseOffset<Inst> sat = ai.class_of(i->ops[0]) == AliasInfo::unknown_class
                        ? base_offset(i->ops[0], true, 1)
                        : BaseOffset<Inst>{nullptr, 0};
                    Inst* sbase = sat.base;
                    i64 soff = sat.off;
                    if (sbase != run_base || run.size() >= 16) run_base = nullptr;
                    if (sbase && !run_base) {
                        run_base = sbase;
                        run_start = tv;
                        run.clear();
                    }
#if FTLC_CUDA
                    Inst* from = i->ops[1];
                    if (machine.any_alignment || from->op != Op::Load || from->mem != i->mem) from = nullptr;
                    auto copy_key = [&] {
                        return load_key(from->ops[0], from->mem, from->mem_signed, from->ty, from->tbaa, site_tmp);
                    };
                    if (from && table.find(copy_key()) != from) from = nullptr;
#endif
                    clobber(i->ops[0], ty_size(i->mem), i->tbaa);
#if FTLC_CUDA
                    if (from)
                        if (usize slot; !table.find_slot(copy_key(), slot)) table.insert_at(slot, copy_key(), from);
#endif
                    if (run_base) run.push_back({tv, soff, ty_size(i->mem)});
                    Ty m = i->mem;
                    VKey base{};
                    KeySite site{};
                    if ((m == Ty::I32 && i->ops[1]->ty == Ty::I32) || m == Ty::I64 || m == Ty::F64 || is_ivec_ty(m)
                        || (m == Ty::F32 && (i->ops[1]->ty == Ty::F32 || is_float_exact(i->ops[1], 0)))) {
                        base = forward_store(i, m, i->ops[1]->ty, i->ops[1], site);
                        if (bits) {
                            KeySite isite{};
                            forward_store(i, Ty::I64, Ty::I64, bits, isite);
                        }
                    }
                    if ((m == Ty::I8 || m == Ty::I16) && narrow_at(i->ops[0])) narrow_keys(i);
                    if ((m == Ty::I32 || m == Ty::I64) && i->ops[1]->is_const())
                        for (Ty w : {Ty::I8, Ty::I16, Ty::I32}) {
                            if (ty_size(w) >= ty_size(m)) break;
                            for (bool sgn : {false, true}) {
                                if (!(i32_load_forms & load_form(w, sgn))) continue;
                                VKey k = narrowed_key(base, site, i->ops[0], w, sgn);
                                usize slot;
                                if (table.find_slot(k, slot)) continue;
                                Inst* c = f.new_inst(Op::Const, Ty::I32);
                                u64 x = u64(i->ops[1]->imm);
                                c->imm = i32(low_bits(x, 8 * ty_size(w), sgn));
                                table.insert_at(slot, k, c);
                            }
                        }
                    if (m == Ty::I64 && i->ops[1]->is_const() && site.form == KForm && (site.pos & 3) == 0
                        && (i32_load_forms & load_form(Ty::I32, false))) {
                        VKey k = part_key(narrowed_key(base, site, i->ops[0], Ty::I32, false), site.c, site.pos + 4);
                        k.b = k.c = base.c;
                        if (usize slot; !table.find_slot(k, slot)) {
                            Inst* c = f.new_inst(Op::Const, Ty::I32);
                            c->imm = i64(i32(u64(i->ops[1]->imm) >> 32));
                            table.insert_at(slot, k, c);
                        }
                    }
                    if (m == Ty::I64 && i->ops[1]->is_const() && site.form == KForm && (site.pos & 3) == 0 && narrow_at(i->ops[0], 7))
                        for (bool sgn : {false, true}) {
                            if (!(i32_load_forms & load_form(Ty::I8, sgn))) continue;
                            VKey k = part_key(narrowed_key(base, site, i->ops[0], Ty::I8, sgn), site.c, site.pos + 7);
                            k.b = k.c = base.c;
                            if (usize slot; !table.find_slot(k, slot))
                                table.insert_at(slot, k, i->ops[1]);
                        }
                    if (pack_loads) note_lane(i);
                    continue;
                }
                case Op::MemCopy:
                    call_ver = next++;
                    run_base = nullptr;
                    clobber(i->ops[0], i->imm, TbaaAny);
                    continue;
                case Op::Call:
                    if (pure_call(i) || readonly_call(i)) {
                        Inst* hit = nullptr;
                        bool any_ver = (i->callee->attrs & FnAttr::Const) != 0;
                        for (auto [v, c] : ro_calls)
                            if ((v == call_ver || any_ver) && c->callee == i->callee && c->ty == i->ty
                                && equal(c->ops, i->ops, same_value))
                                hit = c;
                        if (hit) rep.set(i, hit), kill(i), changed = true;
                        else if (ro_calls.size() < 64) ro_calls.push_back({call_ver, i});
                        continue;
                    }
                    [[fallthrough]];
                case Op::Syscall:
                case Op::VMem:
                    if (is_prefetch(i)) continue;
                    call_ver = next++;
                    run_base = nullptr;
                    bump_typed(tv.epoch, grows_call(i) ? u8{TbaaHdr} : u8{TbaaAny});
                    bump_typed(tv.v0, grows_call(i) ? u8{TbaaHdr} : u8{TbaaAny});
                    bump(named_epoch);
                    if (i->op == Op::Call)
                        ai.for_each_passed_class(i, bump_class);
                    continue;
                default: break;
            }
            bool div = is_div(i->op);
            if ((!is_pure(i->op) && !div) || i->op == Op::Const || i->op == Op::FConst || i->ops.size() > 3) continue;
            if (rounds_by_mode(i)) continue;
            VKey k{is_ivec_ty(i->ty) ? i->imm ^ i64(i->mem) << 56 : i->imm,
                   op_id(i, 0), op_id(i, 1), op_id(i, 2), i->op, i->ty};
            if ((is_commutative(i->op) || is_int_compare(i->op)) && k.a > k.b) {
                swap(k.a, k.b);
                if (is_int_compare(i->op)) k.op = mirrored_compare(i->op);
            }
            if (Inst* hit = table.find_or_insert(k, i)) {
                if (!i->nsw) hit->nsw = false, touch(hit);
#if FTLC_CUDA
                hit->whole = hit->whole && (i->whole || i->nsw), hit->step = hit->step && i->step;
#endif
                if (i->int_addr && !hit->int_addr) hit->int_addr = true, touch(hit);
                rep.set(i, hit), kill(i), changed = true;
            }
        }
        for (auto s = b->succs.begin(); s != b->succs.end(); ++s) {
            Block* sblk = *s;
            if (sblk->insts.empty() || sblk->insts[0]->op != Op::Phi || std::find(b->succs.begin(), s, sblk) != s)
                continue;
            for (usize k = 0; k < sblk->preds.size(); ++k)
                if (sblk->preds[k] == b)
                    for (Inst* phi : sblk->phis())
                        if (Inst* r = rep.resolve(phi->ops[k]); r != phi->ops[k]) phi->ops[k] = r, touch(phi);
        }
        fr.end_ver = call_ver;
        st.push_back(fr);
    };
    visit(f.blocks[0]);
    while (!st.empty()) {
        Frame& fr = st.back();
        if (Block* c = fr.b->next_dom_child(fr.child)) {
            visit(c);
            continue;
        }
        table.rollback(fr.table_mark);
        while (ro_calls.size() > fr.ro_mark) ro_calls.pop_back();
        while (ver_undo.size() > fr.ver_mark) {
            *ver_undo.back().first = ver_undo.back().second;
            ver_undo.pop_back();
        }
        st.pop_back();
    }
    f.blocks[0]->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), new_consts.begin(), new_consts.end()); });
    for (auto [e, st] : new_exts) {
        const auto& v = st->block->insts;
        st->block->insert_at(usize(std::find(v.begin(), v.end(), st) - v.begin()) + 1, e);
    }
    for (auto [e, ld] : new_packs) {
        const auto& v = ld->block->insts;
        ld->block->insert_at(usize(std::find(v.begin(), v.end(), ld) - v.begin()), e);
    }
    if (changed || merged) {
        if (visited == f.blocks.size()) drop_dead(f);
        else rep.apply(f, true);
    }
}

bool merge_duplicate_phis(Function& f) {
    Vec<Block*> blocks;
    for (Block* b : f.blocks)
        if (b->insts.size() > 1 && b->insts[1]->op == Op::Phi) blocks.push_back(b);
    if (blocks.empty()) return false;
    Replacer repl(f);
    bool any = false;
    for (bool again = true; again;) {
        again = false;
        for (Block* b : blocks) {
            usize n = b->count_leading(Op::Phi);
            for (usize i = 1; i < n; ++i) {
                Inst* p = b->insts[i];
                if (p->dead) continue;
                for (usize j = 0; j < i; ++j) {
                    Inst* q = b->insts[j];
                    if (q->dead || q->ty != p->ty) continue;
                    bool same = true;
                    for (usize k = 0; k < p->ops.size() && same; ++k)
                        same = repl.resolve(p->ops[k]) == repl.resolve(q->ops[k]);
                    if (!same) continue;
                    repl.set(p, q);
                    kill(p);
                    any = again = true;
                    break;
                }
            }
        }
    }
    if (any) repl.apply(f, true);
    return any;
}

static bool rootless_value(Inst* x, Vec<Inst*>& seen) {
    if (x->ty != Ty::I64 || contains(seen, x)) return true;
    if (seen.size() >= 32) return false;
    seen.push_back(x);
    static constexpr Op index[] = {Op::Const, Op::SExt, Op::ZExt, Op::Clz, Op::Ctz, Op::Popcnt};
    static constexpr Op mixed[] = {Op::Mul,  Op::Shl,  Op::Shr, Op::Sar,  Op::MulHS, Op::MulHU, Op::SDiv,
                                   Op::UDiv, Op::SRem, Op::URem, Op::Neg, Op::Not,   Op::Rotl,  Op::Bswap,
                                   Op::Add,  Op::Sub,  Op::And, Op::Or,   Op::Xor,   Op::Phi,   Op::Copy, Op::GOp};
    if (contains(index, x->op)) return true;
    if (contains(mixed, x->op)) return std::ranges::all_of(x->ops, [&](Inst* o) { return rootless_value(o, seen); });
    return x->op == Op::Select && rootless_value(x->ops[1], seen) && rootless_value(x->ops[2], seen);
}
static bool same_object(const Inst* a, const Inst* b) {
    return a == b || (a->op == b->op && a->op != Op::Alloca && a->imm == b->imm && a->imm >= 0);
}
using PhiObjects = Vec<std::pair<const Inst*, const Inst*>>;
static const Inst* object_of(Inst* x, PhiObjects& phis, int& budget) {
    if (--budget < 0) return nullptr;
    switch (x->op) {
        case Op::Alloca:
        case Op::GlobalAddr:
        case Op::StrAddr: return x;
        case Op::Add:
        case Op::Sub: {
            if (x->ty != Ty::I64 || (x->int_addr && !x->ops[1]->is_const())) return nullptr;
            const Inst* o1 = object_of(x->ops[1], phis, budget);
            if (budget < 0) return nullptr;
            if (x->op == Op::Sub) return o1 ? nullptr : object_of(x->ops[0], phis, budget);
            const Inst* o0 = object_of(x->ops[0], phis, budget);
            return o0 && !o1 ? o0 : o1 && !o0 ? o1 : nullptr;
        }
        case Op::Phi: {
            if (x->ty != Ty::I64) return nullptr;
            for (auto& [p, o] : phis)
                if (p == x) return o == x ? nullptr : o;
            if (phis.size() >= 16) return nullptr;
            usize at = phis.size();
            phis.push_back({x, x});
            const Inst* obj = nullptr;
            for (Inst* o : x->ops) {
                bool step = (o->op == Op::Add && (o->ops[0] == x || o->ops[1] == x))
                    || (o->op == Op::Sub && o->ops[0] == x);
                if (o == x || step) continue;
                const Inst* oo = object_of(o, phis, budget);
                if (!oo || (obj && !same_object(obj, oo))) {
                    obj = nullptr;
                    break;
                }
                obj = oo;
            }
            phis[at].second = obj;
            return obj;
        }
        default: return nullptr;
    }
}
static bool interchangeable(Inst* a, Inst* b) {
    Vec<Inst*> seen;
    if (rootless_value(a, seen)) {
        seen.clear();
        if (rootless_value(b, seen)) return true;
    }
    PhiObjects phis;
    int budget = 64;
    const Inst* oa = object_of(a, phis, budget);
    budget = 64;
    const Inst* ob = oa ? object_of(b, phis, budget) : nullptr;
    return ob && same_object(oa, ob);
}

void propagate_equalities(Function& f) {
    compute_rpo(f);
    compute_dominators(f);
    i64 budget = i64(4 * function_size(f) + 1000);
    Vec<Block*> work;
    for (Block* p : f.blocks) {
        Inst* t = p->terminator();
        if (!t || t->op != Op::CondBr || p->succs.size() != 2 || p->succs[0] == p->succs[1]) continue;
        Inst* c = t->ops[0];
        if ((c->op != Op::Eq && c->op != Op::Ne) || c->ops.size() != 2) continue;
        Block* s = p->succs[c->op == Op::Eq ? 0 : 1];
        if (s->preds.size() != 1) continue;
        Inst* a = c->ops[0];
        Inst* b = c->ops[1];
        if (a->ty != b->ty || (a->ty != Ty::I32 && a->ty != Ty::I64) || a == b) continue;
        Inst *from, *to;
        if (b->is_const() || a->is_const()) continue;
        if (a->block != b->block && dominates(a->block, b->block)) from = b, to = a;
        else if (a->block != b->block && dominates(b->block, a->block)) from = a, to = b;
        else if (a->op == Op::Arg && b->op == Op::Arg && a->block == b->block) {
            auto& v = a->block->insts;
            auto ia = std::find(v.begin(), v.end(), a), ib = std::find(v.begin(), v.end(), b);
            if (ia == v.end() || ib == v.end()) continue;
            if (ia < ib) from = b, to = a;
            else from = a, to = b;
        } else continue;
        if (a->ty == Ty::I64 && !interchangeable(a, b)) continue;
        work.assign(1, s);
        while (!work.empty() && budget > 0) {
            Block* x = take_back(work);
            budget -= i64(x->insts.size()) + 1;
            for (Inst* i : x->insts) {
                if (i->op == Op::Phi) {
                    for (usize k = 0; k < i->ops.size(); ++k)
                        if (i->ops[k] == from && dominates(s, x->preds[k])) set_operand(i, k, to);
                    continue;
                }
                replace_operand(i, from, to);
            }
            for (Block* y : x->succs)
                if (!dominates(s, y))
                    for (Inst* i : y->phis())
                        for (usize k = 0; k < i->ops.size(); ++k)
                            if (y->preds[k] == x && i->ops[k] == from) set_operand(i, k, to);
            for (Block* d : x->dom_children()) work.push_back(d);
        }
    }
}

}
