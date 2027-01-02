// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/cfg.h"
#include "ir/ir.h"

namespace Ftl::IR {

enum TbaaClass : u8 { TbaaAny, TbaaI16, TbaaI32, TbaaI64, TbaaF32, TbaaF64, TbaaPtr, TbaaHdr, TbaaClasses };
[[nodiscard]] inline u32 tbaa_bit(u8 t) { return 1u << t; }
[[nodiscard]] inline bool tbaa_disjoint_classes(u8 a, u8 b) { return a && b && a != b; }
[[nodiscard]] inline bool tbaa_disjoint(const Inst* a, const Inst* b) { return tbaa_disjoint_classes(a->tbaa, b->tbaa); }

void compute_no_capture(Module& m);
void compute_write_summaries(Module& m, Vec<Function*>* hoist_candidates = nullptr);

class AliasInfo {
   public:
    AliasInfo(const Module& m, Function& f, bool lazy_args = false);
    ~AliasInfo() { give_back(cls_, escapes_, places_, class_stride_, roots_, arg_based_, local_, combos_); }

    static constexpr i32 unknown_class = 0;
    [[nodiscard]] i32 class_of(const Inst* addr) const {
        return usize(addr->id) < cls_.size() ? cls_[addr->id] : unknown_class;
    }
    [[nodiscard]] bool escapes(i32 c) const { return c == unknown_class || escapes_[c]; }
    [[nodiscard]] bool addressable(i32 c) const { return c == unknown_class || escapes_[c] == 1; }
    static constexpr i64 unknown_offset = INT64_MIN;
    [[nodiscard]] static constexpr i64 encode_offset(i64 off) { return off ^ unknown_offset; }
    [[nodiscard]] i64 offset_of(const Inst* addr) const {
        if (class_of(addr) == unknown_class || places_[addr->id].stride) return unknown_offset;
        return encode_offset(places_[addr->id].off);
    }
    [[nodiscard]] i64 stride_of(const Inst* addr, i64* c) const {
        if (class_of(addr) == unknown_class) return 0;
        i64 s = places_[addr->id].stride;
        if (s <= 0 || class_stride_[cls_[addr->id]] != s) return 0;
        *c = encode_offset(places_[addr->id].off);
        return s;
    }
    [[nodiscard]] i32 num_classes() const { return i32(escapes_.size()); }
    [[nodiscard]] bool arg_based(const Inst* addr) const {
        if (!args_done_) compute_arg_based();
        return usize(addr->id) < arg_based_.size() && arg_based_[addr->id];
    }
    [[nodiscard]] bool is_local_class(i32 c) const { return c != unknown_class && local_[c] == 1; }
    [[nodiscard]] bool is_result_class(i32 c) const { return c != unknown_class && local_[c] == 2; }
#if FTLC_CUDA
    [[nodiscard]] bool frozen(i32 c) const {
        return static_cast<usize>(c) < frozen_.size() && frozen_[static_cast<usize>(c)];
    }
#endif
    [[nodiscard]] static u64 class_bit(i32 c) { return u64{1} << (1 + (c - 1) % 62); }
    static constexpr u64 vec_buffer_bit = u64{1} << 63;
    [[nodiscard]] u64 roots_of(const Inst* addr) const {
        if (!roots_done_) compute_roots();
        u64 m = usize(addr->id) < roots_.size() ? roots_[addr->id] : 1;
        return m ? m : 1;
    }
    [[nodiscard]] bool disjoint_roots(const Inst* a, const Inst* b) const {
        u64 ma = roots_of(a), mb = roots_of(b);
        return !((ma | mb) & 1) && !(ma & mb);
    }
    [[nodiscard]] bool disjoint(const Inst* a, const Inst* b) const {
        i32 ca = class_of(a), cb = class_of(b);
        if (ca != unknown_class && cb != unknown_class) return ca != cb;
        auto passed = [&](const Inst* x) { return base_offset(x).base->op == Op::Arg || arg_based(x); };
        if (target_has_neon && ((is_local_class(ca) && passed(b)) || (is_local_class(cb) && passed(a)))) return true;
        return disjoint_roots(a, b);
    }
    [[nodiscard]] const Inst* buffer_owner(const Inst* a) const {
        for (int k = 0; k < 8; ++k) {
            if (a->op == Op::Load) {
                if (a->tbaa != TbaaHdr) return nullptr;
                return base_offset(a->ops[0]).base;
            }
            if (a->op != Op::Add || a->ty != Ty::I64) return nullptr;
            if (!roots_done_) compute_roots();
            auto raw = [&](const Inst* x) { return usize(x->id) < roots_.size() ? roots_[x->id] : 1; };
            bool p0 = raw(a->ops[0]) != 0, p1 = raw(a->ops[1]) != 0;
            if (p0 && p1) {
                auto scaled = [](const Inst* x) {
                    return (x->op == Op::Shl || x->op == Op::Mul) && x->ops[1]->is_const();
                };
                p0 = !scaled(a->ops[0]), p1 = !scaled(a->ops[1]);
            }
            if (p0 == p1) return nullptr;
            a = a->ops[p0 ? 0 : 1];
        }
        return nullptr;
    }
    [[nodiscard]] bool owner_disjoint(const Inst* a, const Inst* b) const {
        auto base = [](const Inst* x) { return base_offset(x).base; };
        const Inst* ob = buffer_owner(b);
        if (ob && base(a) == ob) return true;
        const Inst* oa = buffer_owner(a);
        return oa && base(b) == oa;
    }
    template <class F>
    void for_each_passed_class(const Inst* call, F&& fn) const {
        for (const Inst* o : call->ops) {
            i32 c = class_of(o);
            if (c != unknown_class && !escapes_[c]) fn(c);
        }
    }

   private:
    Vec<i32> cls_;
    Vec<u8> escapes_;
    struct Place {
        i64 off, stride;
    };
    struct Places : Vec<Place> {
        void clear() {}
    };
    Places places_;
    Vec<i64> class_stride_;
    mutable Vec<u8> arg_based_;
    Vec<u8> local_;
#if FTLC_CUDA
    Vec<u8> frozen_;
    void find_unchanged(const Module& m);
    void find_frozen();
    void hide_shared(const Module& m);
#endif
    void compute_roots() const;
    void compute_arg_based() const;
    mutable Vec<Inst*> combos_;
    mutable Vec<u8> eager_args_;
    Function* f_ = nullptr;
    mutable Vec<u64> roots_;
    mutable bool roots_done_ = false, args_done_ = false;
    bool lazy_args_ = false;
};

struct IndexPart {
    Inst* root;
    i64 scale;
};
bool shared_index_form(const AliasInfo& ai, Inst* addr, i32 c, IndexPart* v, i64* off);

struct MemoryWrites {
    bool unknown = false;
    bool calls = false;
    bool named = false;
    bool many_owners = false;
    u32 typed_unknown = 0;
    u32 escaping_types = 0;
    u32 escaping_global_types = 0;
    u32 store_types = 0;
    Vec<u8> written;
    u64 root_writes = 0;
    u64 class_bits = 0;
    struct Precise {
        i32 cls;
        bool strided;
        i64 lo, hi;
    };
    mutable Vec<Precise> precise;
    mutable usize precise_sorted = 0;
    Vec<const Inst*> owners;
    Shared<MemoryWrites> rest;

    explicit MemoryWrites(const AliasInfo& ai) : written(usize(ai.num_classes()), 0) {}
    void add(const AliasInfo& ai, const Inst* i);
    void add_one(const AliasInfo& ai, const Inst* i);
    [[nodiscard]] bool clobbers_load(const AliasInfo& ai, const Inst* load) const;
};

}
