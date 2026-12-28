// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <bit>

#include "support/common.h"
#include "arch/x64/isa_bits.h"

namespace Ftl::IR {

enum class Ty : u8 { None, I8, I16, I32, I64, F64, V2F64, F32, V128, V256, V512 };

constexpr Ty ptr_ty = Ty::I64;
constexpr Ty ptr_mem_ty = target_ptr_size == 4 ? Ty::I32 : Ty::I64;

[[nodiscard]] inline u32 ty_size(Ty t) {
    static constexpr u8 size[] = {0, 1, 2, 4, 8, 8, 16, 4, 16, 32, 64};
    static_assert(sizeof size == usize(Ty::V512) + 1);
    return size[u8(t)];
}

#define FTL_IR_OPS(X)                                                                             \
    X(Const) X(FConst) X(Arg) X(Alloca) X(GlobalAddr) X(StrAddr)                                  \
    X(Load) X(Store) X(Copy)                                                                      \
    X(Add) X(Sub) X(Mul) X(SDiv) X(UDiv) X(SRem) X(URem) X(And) X(Or) X(Xor) X(Shl) X(Sar) X(Shr) \
    X(MulHS) X(MulHU) X(Rotl) X(Bswap) X(Clz) X(Ctz) X(Popcnt)                                     \
    X(Neg) X(Not)                                                                                 \
    X(Eq) X(Ne) X(Slt) X(Sle) X(Sgt) X(Sge) X(Ult) X(Ule) X(Ugt) X(Uge)                           \
    X(FAdd) X(FSub) X(FMul) X(FDiv) X(FNeg) X(FSqrt) X(FFma) X(FMin) X(FMax) X(FRound) X(FAbs) X(FCopySign) \
    X(FEq) X(FNe) X(FLt) X(FLe) X(FGt) X(FGe)                                                     \
    X(SExt) X(ZExt) X(Trunc) X(SExt8) X(ZExt8) X(SExt16) X(ZExt16) X(SIToF) X(UIToF) X(FToSI)     \
    X(FRound32) X(FExt) X(FTrunc) X(Bitcast)                                                      \
    X(Select) X(Call) X(Syscall) X(Phi) X(MemCopy) X(Splat) X(VSad) X(VPack) X(VLane) X(VOp) X(VToInt) X(VMem) \
    X(VConst) X(GOp) X(Ovf) X(CallHi)                                                                  \
    X(Br) X(CondBr) X(Switch) X(Ret) X(Unreachable)

enum class Op : u8 {
#define X(n) n,
    FTL_IR_OPS(X)
#undef X
};

const char* op_name(Op op);
constexpr i64 ovf_add = 0, ovf_sub = 1, ovf_mul = 2, ovf_unsigned = 4;
constexpr Op ovf_arith(i64 imm) { return (imm & 3) == ovf_add ? Op::Add : (imm & 3) == ovf_sub ? Op::Sub : Op::Mul; }

enum class VToIntKind : u8 {MoveMaskB, MoveMaskPs, MoveMaskPd, Low64, Low32, LowF32, LowF64, CvtSs32, CvtSs64,
    CvtSd32, CvtSd64, Extract, PTestZ, PTestC, PTestNzc};
enum class GOpKind : u8 { Crc32, Pdep, Pext, Bzhi, Bextr, Lzcnt };
constexpr i64 splat_low_zero = 1, splat_low_any = 2;
[[nodiscard]] inline bool is_vec_ty(Ty t) { return t == Ty::V2F64 || t == Ty::V128 || t == Ty::V256 || t == Ty::V512; }
[[nodiscard]] inline bool is_ivec_ty(Ty t) { return t >= Ty::V128; }

[[nodiscard]] inline bool is_int_compare(Op op) { return op >= Op::Eq && op <= Op::Uge; }
[[nodiscard]] inline bool is_fcompare(Op op) { return op >= Op::FEq && op <= Op::FGe; }
[[nodiscard, gnu::always_inline]] inline bool is_compare(Op op) { return is_int_compare(op) || is_fcompare(op); }
[[nodiscard]] inline bool is_div(Op op) { return op >= Op::SDiv && op <= Op::URem; }
[[nodiscard]] inline bool is_terminator(Op op) { return op >= Op::Br; }
constexpr u64 op_bit_lo(Op o) { return u32(o) < 64 ? u64{1} << u32(o) : 0; }
constexpr u64 op_bit_hi(Op o) { return u32(o) >= 64 ? u64{1} << (u32(o) - 64) : 0; }
[[nodiscard]] inline bool op_in(Op op, u64 lo, u64 hi) {
    u32 k = u32(op);
    return (k < 64 ? lo : hi) >> (k & 63) & 1;
}
static_assert(u32(Op::Unreachable) < 128, "op_in: two 64-bit words");
[[nodiscard]] inline bool is_int_alu(Op op) {
#define FTL_ALU(b) \
    (b(Op::Add) | b(Op::Sub) | b(Op::And) | b(Op::Or) | b(Op::Xor) | b(Op::Shl) | b(Op::Shr) | b(Op::Sar) \
     | b(Op::Neg) | b(Op::Not) | b(Op::SExt) | b(Op::ZExt) | b(Op::Trunc) | b(Op::SExt8) | b(Op::ZExt8) \
     | b(Op::SExt16) | b(Op::ZExt16))
    return is_int_compare(op) || op_in(op, FTL_ALU(op_bit_lo), FTL_ALU(op_bit_hi));
#undef FTL_ALU
}
[[nodiscard]] inline bool is_commutative(Op op) {
#define FTL_COMM(b) \
    (b(Op::Add) | b(Op::Mul) | b(Op::And) | b(Op::Or) | b(Op::Xor) | b(Op::Eq) | b(Op::Ne) | b(Op::FAdd) \
     | b(Op::FMul) | b(Op::FEq) | b(Op::FNe))
    return op_in(op, FTL_COMM(op_bit_lo), FTL_COMM(op_bit_hi));
#undef FTL_COMM
}
[[nodiscard]] inline bool has_side_effects(Op op) {
#define FTL_SIDE(b) \
    (b(Op::Store) | b(Op::Call) | b(Op::Syscall) | b(Op::MemCopy) | b(Op::VMem) | b(Op::Br) \
     | b(Op::CondBr) | b(Op::Switch) | b(Op::Ret) | b(Op::Unreachable))
    return op_in(op, FTL_SIDE(op_bit_lo), FTL_SIDE(op_bit_hi));
#undef FTL_SIDE
}

struct Block;
struct Function;
using OpList = SmallVec<struct Inst*, 2>;
using BlockList = SmallVec<Block*, 2>;

template <bool Succs> class EdgeListT {
    using EdgeList = EdgeListT;

   public:
    EdgeListT() = default;
    EdgeListT(const EdgeListT&) = delete;
    EdgeList& operator=(const EdgeListT& o) {
        if (this != &o) v_ = o.v_, cut();
        return *this;
    }
    EdgeList& operator=(const EdgeListT<!Succs>& o) {
        v_ = o.list(), cut();
        return *this;
    }
    EdgeList& operator=(const BlockList& l) {
        v_ = l;
        cut();
        return *this;
    }
    EdgeList& operator=(InitList<Block*> l) {
        v_ = l;
        cut();
        return *this;
    }

    [[nodiscard]] const BlockList& list() const { return v_; }
    operator const BlockList&() const { return v_; }
    [[nodiscard]] Block* const* begin() const { return v_.begin(); }
    [[nodiscard]] Block* const* end() const { return v_.end(); }
    [[nodiscard]] Block* const* data() const { return v_.data(); }
    [[nodiscard]] usize size() const { return v_.size(); }
    [[nodiscard]] bool empty() const { return v_.empty(); }
    [[nodiscard]] Block* operator[](usize k) const { return v_[k]; }
    [[nodiscard]] Block* back() const { return v_.back(); }

    void set(usize k, Block* b) {
        v_[k] = b;
        cut();
    }
    void push_back(Block* b) {
        v_.push_back(b);
        bump();
    }
    void pop_back() {
        v_.pop_back();
        cut();
    }
    void clear() {
        v_.clear();
        cut();
    }
    void replace(const Block* from, Block* to) {
        std::ranges::replace(v_, from, to);
        cut();
    }
    void replace_first(const Block* from, Block* to) {
        if (auto* p = find(v_, from); p != v_.end()) *p = to;
        cut();
    }
    void reserve(usize k) { v_.reserve(k); }
    void erase(Block* const* pos) {
        v_.erase(pos);
        cut();
    }

   private:
    inline Function* fn() const;
    inline void bump();
    inline void cut();
    BlockList v_;
};

inline void touch(Inst* i);

struct alignas(64) Inst {
    Op op;
    Ty ty = Ty::None;
    Ty mem = Ty::None;
    bool mem_signed = false;
    bool dead = false;
    bool nsw = false;
    bool inbounds : 1 = false;
    bool unpredictable : 1 = false;
    bool extent : 1 = false;
    bool crossing : 1 = false;
    bool int_addr : 1 = false;
    bool call_copy : 1 = false;
    bool spare : 2 = false;
    bool fresh = false;
    bool lifetime = false;
    u8 tbaa = 0;
    bool boolean = false;
    u8 align_log = 0;
    i32 id = -1;
    Block* block = nullptr;
    union {
        i64 imm = 0;
        f64 fimm;
        Function* callee;
    };
    OpList ops;

    [[nodiscard]] bool is_const() const { return op == Op::Const; }
    [[nodiscard]] bool is_const(i64 k) const { return op == Op::Const && imm == k; }
    void set_op(Op o, bool keep_nsw = false) {
        op = o;
        nsw = nsw && keep_nsw;
        if (extent) imm = 0;
        inbounds = extent = false;
        touch(this);
    }
    void drop_ub_flags() {
        if (extent) imm = 0;
        nsw = inbounds = extent = false;
        touch(this);
    }
    [[nodiscard]] u32 align() const { return 1u << align_log; }
    void set_align(u64 a) {
        align_log = u8(a > 1 ? std::bit_width(a) - 1 : 0);
        touch(this);
    }
};
static_assert(sizeof(Inst) == 64, "Inst: one cache line");

[[nodiscard]] inline bool is_prefetch(const Inst* i) { return i->op == Op::VMem && i->ops.size() == 1; }
[[nodiscard]] inline AsmOp asm_kind(const Inst* i) { return asm_imm_kind(i->imm); }
[[nodiscard]] inline i64 asm_arg(const Inst* i) { return asm_imm_arg(i->imm); }
inline constexpr u32 asm_plain_access = 16;
[[nodiscard]] inline bool is_asm(const Inst* i, AsmOp k) { return i->op == Op::Syscall && asm_kind(i) == k; }

struct alignas(64) Block {
    Vec<Inst*> insts;
    i32 id = 0;
    bool cold = false;
    bool dispatch = false;
    bool hint_cold = false;
    bool vector_loop = false;
    EdgeListT<true> succs;
    Function* fn = nullptr;
    EdgeListT<false> preds;
#ifdef FTL_CHECKED
    u64 insts_hash = 0;
#endif
    u64 count = 0;
    i32 rpo = -1;
    i32 loop_depth = 0;
    f32 freq = 0, loop_freq = 0, branch_w = 0;
    Block* idom = nullptr;
    BlockList dom_children;
    i32 dom_pre = -1, dom_post = -1;
    bool in_handler = false;
    [[nodiscard]] bool dom_holds(const Block* b) const {
        return dom_pre >= 0 && b->dom_pre >= dom_pre && b->dom_post <= dom_post;
    }

    [[nodiscard]] Inst* terminator() const { return insts.empty() ? nullptr : insts.back(); }
    void insert_at(usize at, Inst* i) {
        i->block = this;
        insts.insert(insts.begin() + at, i);
        placed(i);
    }
    void insert_before_terminator(Inst* i) { insert_at(insts.size() - 1, i); }
    void append(Inst* i) {
        i->block = this;
        insts.push_back(i);
        placed(i);
    }
    template <class It>
    void insert_range(usize at, It first, It last) {
        insts.insert(insts.begin() + at, first, last);
        for (; first != last; ++first) (*first)->block = this, stamped(*first);
        edited();
    }
    void replace_at(usize at, Inst* i) {
        i->block = this;
        insts[at] = i;
        placed(i);
    }
    Inst* take_last() {
        Inst* i = insts.back();
        insts.pop_back();
        edited();
        return i;
    }
    void erase_at(usize at) {
        insts.erase(insts.begin() + at);
        edited();
    }
    void erase_range(usize at, usize n) {
        insts.erase(insts.begin() + at, insts.begin() + (at + n));
        edited();
    }
    usize erase_inst(const Inst* i) {
        usize n = std::erase(insts, i);
        if (n) edited();
        return n;
    }
    template <class Pred>
    [[gnu::always_inline]] usize erase_if(Pred pred) {
        Inst** v = insts.data();
        usize size = insts.size(), k = 0;
        while (k < size && !pred(v[k])) ++k;
        if (k == size) return 0;
        usize w = k;
        for (++k; k < size; ++k) {
            Inst* x = v[k];
            bool keep = !pred(x);
            v[w] = x, w += keep;
        }
        usize n = size - w;
        insts.erase(insts.begin() + w, insts.end());
        edited();
        return n;
    }
    void truncate(usize n) {
        insts.resize(n);
        edited();
    }
    void set_insts(Vec<Inst*> v) {
        insts = std::move(v);
        edited();
    }
    template <class Edit>
    void edit_insts(Edit edit) {
        edit(insts);
        edited();
    }
    inline void edited();
    inline void placed(Inst* i);
    inline void stamped(const Inst* i) const;
    struct PhiRange {
        const Vec<Inst*>& v;
        struct It {
            const Vec<Inst*>& v;
            usize k;
            Inst* operator*() const { return v[k]; }
            void operator++() { ++k; }
            bool operator!=(std::default_sentinel_t) const { return k < v.size() && v[k]->op == Op::Phi; }
        };
        It begin() const { return {v, 0}; }
        std::default_sentinel_t end() const { return {}; }
    };
    [[nodiscard]] PhiRange phis() const { return {insts}; }
    [[nodiscard]] usize index_of(const Inst* i) const {
        return usize(find(insts, i) - insts.begin());
    }
    [[nodiscard]] usize index_near(const Inst* i, usize hint) const {
        usize n = insts.size();
        for (usize d = 0; hint + d < n || d <= hint; ++d) {
            if (hint + d < n && insts[hint + d] == i) return hint + d;
            if (d && d <= hint && hint - d < n && insts[hint - d] == i) return hint - d;
        }
        return n;
    }
    [[nodiscard]] usize count_leading(Op op) const {
        usize k = 0;
        while (k < insts.size() && insts[k]->op == op) ++k;
        return k;
    }
};
static_assert(offsetof(Block, succs) + sizeof(Block::succs) <= 64, "Block: the walks' fields in line 0");

struct BodyFreeLists {
    Inst* insts = nullptr;
    Block* blocks = nullptr;
};
extern thread_local BodyFreeLists body_free_lists;

struct DebugType {
    enum Kind : u8 { Base, Pointer, Reference, Struct, Union, Array, Opaque } kind = Base;
    u8 encoding = 0;
    bool lib_string = false;
    u32 size = 0;
    i32 elem = -1;
    i64 count = 0;
    String name;
    struct Member {
        String name;
        i32 type;
        u32 offset;
        u8 bit_width, bit_offset;
        bool base;
    };
    Vec<Member> members;
};
constexpr u32 body_line_flag = 0x80000000u;
struct DebugVar {
    String name;
    const Inst* slot;
    const void* src_type;
    i32 type;
    i32 round, at;
    bool param, indirect;
};

struct SwitchCase {
    u64 lo, hi;
    u32 succ;
};
struct SwitchTable {
    u32 begin, end;
    bool in_range = false;
    u32 weights = ~0u;
};

struct GlobalUses {
    Vec<u32> escaped;
    Vec<u32> taken_in;
    Vec<Pair<Block*, Inst*>> loads;
    bool operator==(const GlobalUses&) const = default;
};

struct Function {
    String name;
    GlobalUses global_uses;
    Vec<Function*> lowered_callees;
    Vec<u8> no_capture;
    void* code = nullptr;
    void* memo = nullptr;
    i64 text_pos = -1, table_pos = -1;
    u64 written_params = ~u64{0};
    u64 target_isa = 0;
    u64 low_isa = 0;
    bool writes_other = true;
    i8 allocator = -1;
    bool reachable = false;
    bool avx512_target = false;
    u32 decl_line = 0;
    Vec<u8> restrict_params;
    Vec<u32> deref_params;
    u64 asm_impossible_at = 0;
    Vec<Ty> params;
    Vec<Block*> blocks;
    Vec<SwitchTable> switches;
    Vec<SwitchCase> switch_cases;
    Vec<f32> switch_weights;
    u32 cfg_epoch = 0;
    void cfg_changed() { ++cfg_epoch; }
    u32 ir_epoch = 0;
    Vec<u32> inst_stamps;
#ifdef FTL_CHECKED
    Vec<u64> inst_hashes, op_hashes;
#endif
    void stamp(const Inst* i);
    u32 rpo_epoch = ~0u, dom_epoch = ~0u, loop_epoch = ~0u;
    u32 dom_trees = 0, numbered_tree = ~0u;
    u32 succ_cuts = 0, reach_cuts = ~0u, reach_blocks = 0;
    u32 reach_epoch = ~0u;
    i32 next_id = 0;
    u32 align = 0;
    u16 attrs = 0;
    u16 dispatch_targets = 0;
    Ty ret_ty = Ty::None;
    bool is_runtime = false;
    bool c_runtime = false;
    bool fnptr_thunk = false;
    bool fnptr_unchecked = false;
    bool undefined = false;
    bool undefined_called = false;
    bool may_rem = false;
    bool may_div = false;
    bool grows = false;
    bool vec_alloc = false;
    bool calls_vec_alloc = false;
    bool user_body = false;
    bool stack_vectors = false;
    bool declared_inline = false;
    bool in_class = false;
    bool tmpl_inst = false;
    bool always_inline = false;
    bool raises_isa = false;
    bool byte_loop = false;
    u32 inline_id = ~0u;
    bool o0_vector = false;
    bool calls_setjmp = false;
    bool never_entered = false;
    bool weak_inline = false;
    bool exc_entry_clear = false;
    bool keeps_exc_flag = false;
    bool exc_always = false;
    bool loops = false;
    i8 dispatch_arg = -1;
    bool constant_p = false;
    bool naked_asm = false;
    u8 lowered_scan = 0;
    bool cross_valid = false;
    bool float_selects = true;
    bool reg_ret = false;
    bool no_popcnt = false;
    Vec<Inst*> cross_users;
    struct RetPiece {
        u8 offset;
        Ty mem;
        bool sign;
    };
    u32 sret_size = 0;
    u32 late_size = 0;
    u8 ret_align = 1;
    bool has_call_hi = false;
    bool ret_bool = false;
    bool profiled = false;
    i32 byval_plan = -1;
#ifdef FTL_CHECKED
    i32 edits_checked_ids = 0;
#endif
    SmallVec<RetPiece, 2> ret_pieces;
    struct ArgPiece {
        u8 param;
        u8 align;
        RetPiece p;
    };
    Vec<ArgPiece> arg_pieces;
    Vec<Function*> fnptr_table;
    Vec<Vec<u8>> local_consts;
    Vec<i32> local_const_globals;
    Vec<u32> lines;
    Vec<DebugVar> debug_vars;

    Inst* new_inst(Op op, Ty ty) {
        BodyFreeLists& fl = body_free_lists;
        void* p = fl.insts;
        if (p) fl.insts = *static_cast<Inst**>(p);
        else p = arena().alloc(sizeof(Inst), alignof(Inst));
        Inst* i = new (p) Inst;
        i->op = op;
        i->ty = ty;
        i->id = next_id++;
        may_rem |= op == Op::SRem || op == Op::URem;
        return i;
    }
    [[gnu::always_inline]] Inst* new_lowered_inst(Op op, Ty ty) {
        Inst* i = new (arena().alloc(sizeof(Inst), alignof(Inst))) Inst;
        i->op = op;
        i->ty = ty;
        i->id = next_id++;
        return i;
    }
    Block* new_block() {
        BodyFreeLists& fl = body_free_lists;
        void* p = fl.blocks;
        if (p) fl.blocks = *static_cast<Block**>(p);
        else p = arena().alloc(sizeof(Block), alignof(Block));
        Block* b = new (p) Block();
        b->fn = this;
        b->id = i32(blocks.size());
        blocks.push_back(b);
        cfg_changed();
        return b;
    }
};
[[nodiscard, gnu::always_inline]] inline usize id_count(const Function& f, const Inst*) { return usize(f.next_id); }
[[nodiscard, gnu::always_inline]] inline usize id_count(const Function& f, const Block*) { return f.blocks.size(); }
template <class N, class T> struct ById : Vec<T> {
    ById() = default;
    [[gnu::always_inline]] explicit ById(const Function& f) : Vec<T>(id_count(f, static_cast<const N*>(nullptr))) {}
    [[gnu::always_inline]] ById(const Function& f, const T& v) : Vec<T>(id_count(f, static_cast<const N*>(nullptr)), v) {}
    [[gnu::always_inline]] explicit ById(usize n) : Vec<T>(n) {}
    [[gnu::always_inline]] ById(usize n, const T& v) : Vec<T>(n, v) {}
    [[nodiscard, gnu::always_inline]] T& operator[](const N* n) { return Vec<T>::operator[](usize(n->id)); }
    [[nodiscard, gnu::always_inline]] const T& operator[](const N* n) const { return Vec<T>::operator[](usize(n->id)); }
    template <class I>
        requires std::is_integral_v<I>
    [[nodiscard, gnu::always_inline]] T& operator[](I k) { return Vec<T>::operator[](usize(k)); }
    template <class I>
        requires std::is_integral_v<I>
    [[nodiscard, gnu::always_inline]] const T& operator[](I k) const { return Vec<T>::operator[](usize(k)); }
    [[nodiscard, gnu::always_inline]] bool has(const N* n) const { return usize(n->id) < this->size(); }
};
template <class T> using InstMap = ById<Inst, T>;
template <class T> using BlockMap = ById<Block, T>;

#ifdef FTL_CHECKED
[[nodiscard]] inline u64 operands_hash(const Inst* i) {
    u64 h = 0x9e3779b97f4a7c15ull;
    for (const Inst* o : i->ops) h = (h ^ reinterpret_cast<uintptr_t>(o)) * 0x100000001b3ull + (h >> 29);
    return h | 1;
}
[[nodiscard]] inline u64 content_hash(const Inst* i) {
    u64 h = operands_hash(i), w;
    auto mix = [&h](u64 v) { h = (h ^ v) * 0x100000001b3ull + (h >> 29); };
    std::memcpy(&w, i, 8), mix(w);
    u32 w4;
    std::memcpy(&w4, reinterpret_cast<const u8*>(i) + 8, 4), mix(w4);
    mix(u64(i->imm));
    return h | 1;
}
[[nodiscard]] inline u64 insts_hash(const Block* b) {
    u64 h = 0x84222325cbf29ce4ull;
    for (const Inst* i : b->insts) h = (h ^ reinterpret_cast<uintptr_t>(i)) * 0x100000001b3ull;
    return h | 1;
}
#endif
#ifdef FTL_CHECKED
constexpr bool edit_stamps = true;
#else
constexpr bool edit_stamps = false;
#endif
[[gnu::noinline]] inline void grow_stamps(Function& f, usize id) {
    f.inst_stamps.resize(max(id + 1, usize(f.next_id)) * 3 / 2 + 16);
}
[[gnu::always_inline]] inline void Function::stamp(const Inst* i) {
    if constexpr (!edit_stamps) return;
    usize id = usize(i->id);
    if (id >= inst_stamps.size()) [[unlikely]]
        grow_stamps(*this, id);
    inst_stamps[id] = ++ir_epoch;
#ifdef FTL_CHECKED
    if (id >= inst_hashes.size()) inst_hashes.resize(inst_stamps.size()), op_hashes.resize(inst_stamps.size());
    inst_hashes[id] = content_hash(i), op_hashes[id] = operands_hash(i);
#endif
}
inline void touch(Inst* i) {
    if constexpr (!edit_stamps) return;
    if (Block* b = i->block) b->fn->stamp(i);
}
template <bool Succs> inline Function* EdgeListT<Succs>::fn() const {
    constexpr usize at = Succs ? offsetof(Block, succs) : offsetof(Block, preds);
    return reinterpret_cast<const Block*>(reinterpret_cast<const char*>(this) - at)->fn;
}
template <bool Succs> inline void EdgeListT<Succs>::bump() { ++fn()->cfg_epoch; }
template <bool Succs> inline void EdgeListT<Succs>::cut() {
    Function* f = fn();
    ++f->cfg_epoch;
    if constexpr (Succs) ++f->succ_cuts;
}
inline void Block::edited() {
    if constexpr (!edit_stamps) return;
    ++fn->ir_epoch;
#ifdef FTL_CHECKED
    insts_hash = IR::insts_hash(this);
#endif
}
inline void Block::stamped(const Inst* i) const { fn->stamp(i); }
inline void Block::placed([[maybe_unused]] Inst* i) {
#ifdef FTL_CHECKED
    fn->stamp(i);
#endif
    edited();
}

inline void set_operand(Inst* i, usize k, Inst* v) {
    i->ops[k] = v;
    touch(i);
}
inline void add_operand(Inst* i, Inst* v) {
    i->ops.push_back(v);
    touch(i);
}
inline void set_operands(Inst* i, InitList<Inst*> l) {
    i->ops.assign(l.begin(), l.end());
    touch(i);
}
inline void set_operands(Inst* i, const OpList& l) {
    i->ops = l;
    touch(i);
}
template <class It>
inline void set_operands(Inst* i, It first, It last) {
    i->ops.assign(first, last);
    touch(i);
}
inline void swap_operands(Inst* i) {
    swap(i->ops[0], i->ops[1]);
    touch(i);
}
inline void erase_operand(Inst* i, usize k) {
    i->ops.erase(i->ops.begin() + k);
    touch(i);
}
inline void truncate_operands(Inst* i, usize n) {
    i->ops.resize(n);
    touch(i);
}
inline bool replace_operand(Inst* i, const Inst* from, Inst* to) {
    bool any = false;
    for (Inst*& o : i->ops)
        if (o == from) o = to, any = true;
    if (any) touch(i);
    return any;
}
template <class Map>
inline bool map_operands(Inst* i, Map map) {
    bool any = false;
    for (Inst*& o : i->ops)
        if (Inst* r = map(o); r != o) o = r, any = true;
    if (any) touch(i);
    return any;
}
template <class Edit>
inline void edit_ops(Inst* i, Edit edit) {
    edit(i->ops);
    touch(i);
}
inline void set_opcode(Inst* i, Op o) {
    i->op = o;
    touch(i);
}
inline void set_ty(Inst* i, Ty t) {
    i->ty = t;
    touch(i);
}
inline void set_imm(Inst* i, i64 v) {
    i->imm = v;
    touch(i);
}
inline void kill(Inst* i) {
    i->dead = true;
    touch(i);
}
inline void revive(Inst* i) {
    i->dead = false;
    touch(i);
}

struct InstsOf {
    struct It {
        Block* const* b;
        Block* const* end;
        Inst* const* i = nullptr;
        Inst* const* stop = nullptr;
        Inst* operator*() const { return *i; }
        void operator++() { ++i; }
        [[gnu::always_inline]] bool operator!=(std::default_sentinel_t) {
            for (; i == stop; ++b) {
                if (b == end) return false;
                i = (*b)->insts.data(), stop = i + (*b)->insts.size();
            }
            return true;
        }
    };
    const Function& f;
    It begin() const { return {f.blocks.data(), f.blocks.data() + f.blocks.size()}; }
    std::default_sentinel_t end() const { return {}; }
};
inline InstsOf insts_of(const Function& f) { return {f}; }
template <class Pred>
[[nodiscard]] bool any_inst(const Function& f, Pred pred) {
    for (const Inst* i : insts_of(f))
        if (pred(i)) return true;
    return false;
}

struct Global {
    String name;
    Vec<u8> data;
    u32 size = 0, align = 8;
    bool zero = true;
    bool tls = false;
    bool lazy_guard = false;
    bool readonly = false;
    struct Reloc {
        u32 offset;
        i32 string_index;
        i32 global_index = -1;
        i64 addend = 0;
    };
    Vec<Reloc> relocs;
};

struct FunctionSizes {
    const Function* const* list = nullptr;
    usize n = 0;
    Vec<u64> sizes;
};

struct AsmFix {
    Function* fn;
    i64 addend;
    u32 at;
    i32 global;
    char kind;
};

struct Module {
    Vec<Function*> funcs;
    Unique<UnorderedMap<const Function*, Vec<AsmFix>>> asm_fixes;
    Vec<Global> globals;
    Vec<String> strings;
    Vec<u8> written_globals;
    Vec<u8> address_taken_globals;
    FunctionSizes function_sizes;
    Vec<bool> string_used;
    Function* main = nullptr;
    i64 exc_flag = -1;
    bool lazy_guards = false;
    bool global_uses_ready = false;
    bool avx2 = false;
    bool zmm = false;
    bool popcnt = false;
    bool fma = false;
    bool avx512 = false;
    u64 isa = 0;
    bool null_checks = false;
    bool optimize_size = false;
    bool coroutines = false;
    bool gnu_vectors = false;
    bool reactor = false;
    u64 max_memory = 0;
    UnorderedMap<const Function*, Pair<String, String>> host_imports;
    Vec<Pair<Function*, String>> host_exports;
    i64 fn_ids = 0;
    Vec<i32> const_pool;
    UnorderedMap<u64, Vec<i32>> const_pool_index;
    Vec<DebugType> debug_types;
    Vec<Pair<i32, i32>> debug_globals;
};

i32 pool_constant(Module& m, const u8* bytes, u32 size);
i32 pool_constant(const Module& m, Function& f, const u8* bytes, u32 size);
const u8* vconst_bytes(const Module& m, const Function& f, const Inst* i);
void resolve_local_constants(Module& m);

[[nodiscard]] inline u64 isa_of(u64 program, const Function& f) {
    return f.raises_isa && f.target_isa ? f.target_isa : program;
}
[[nodiscard]] inline bool fma_of(u64 program, const Function& f) {
    return (isa_of(program, f) & (Fma | Avx512)) && !(f.low_isa && !(f.low_isa & (Fma | Avx512)));
}

[[nodiscard]] inline Pair<const SwitchCase*, const SwitchCase*> switch_cases(const Function& f, const Inst* t) {
    const SwitchTable& s = f.switches[t->imm];
    return {f.switch_cases.data() + s.begin, f.switch_cases.data() + s.end};
}
struct JumpTargets {
    u64 min;
    bool wraps;
    Vec<Block*> targets;
};
[[nodiscard]] inline JumpTargets jump_targets(const Function& f, const Inst* t) {
    auto [first, last] = switch_cases(f, t);
    const SwitchCase* start = first;
    for (const SwitchCase* c = first + 1; c != last; ++c)
        if (c->lo != c[-1].hi + 1) start = c;
    u64 wmask = t->ops[0]->ty == Ty::I64 ? ~u64{0} : 0xffffffffu, range = 0;
    for (const SwitchCase* c = first; c != last; ++c) range += c->hi - c->lo + 1;
    const auto& succs = t->block->succs;
    JumpTargets jt{start->lo, start != first, Vec<Block*>(range, succs[0])};
    for (const SwitchCase* c = first; c != last; ++c)
        for (u64 x = c->lo;; ++x) {
            jt.targets[(x - jt.min) & wmask] = succs[c->succ];
            if (x == c->hi) break;
        }
    return jt;
}

[[nodiscard]] inline Function* find_function(const Module& m, const char* name) {
    Function* found = nullptr;
    for (Function* f : m.funcs)
        if (f->name == name) {
            if (found) fatal("internal: two functions named {}", name);
            found = f;
            if constexpr (!edit_stamps) break;
        }
    return found;
}
void print(const Module& m, FILE* out);
void print(const Function& f, FILE* out);
void verify(const Function& f);
void verify_dominance(const Function& f, const char* after = nullptr);
[[nodiscard]] bool verify_enabled();
[[nodiscard]] inline bool verify_memos() { return verify_memo_on; }
void check_edits(Function& f, const char* where);

}
