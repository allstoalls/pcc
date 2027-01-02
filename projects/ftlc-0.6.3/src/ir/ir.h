// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <bit>

#include "support/common.h"
#if FTLC_CUDA
#include "support/hash.h"
#include "cuda/cuda.h"
#include "ir/machine.h"
#endif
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
    X(FAdd) X(FSub) X(FMul) X(FDiv) X(FNeg) X(FSqrt) X(FFma) X(FMin) X(FMax) X(FRound) X(FAbs) X(FCopySign) X(FMinNum) X(FMaxNum) \
    X(FEq) X(FNe) X(FLt) X(FLe) X(FGt) X(FGe)                                                     \
    X(SExt) X(ZExt) X(Trunc) X(SExt8) X(ZExt8) X(SExt16) X(ZExt16) X(SIToF) X(UIToF) X(FToSI)     \
    X(FRound32) X(FExt) X(FTrunc) X(Bitcast)                                                      \
    X(Select) X(Call) X(Syscall) X(Phi) X(MemCopy) X(Splat) X(VSad) X(VPack) X(VLane) X(VOp) X(VToInt) X(VMem) \
    X(VConst) X(GOp) X(Ovf) X(CallHi) X(AddC) X(SubB) X(Carry)                                                                  \
    X(Br) X(CondBr) X(Switch) X(Ret) X(Unreachable)

enum class Op : u8 {
#define X(n) n,
    FTL_IR_OPS(X)
#undef X
};

const char* op_name(Op op);
constexpr i64 ovf_add = 0, ovf_sub = 1, ovf_mul = 2, ovf_unsigned = 4;
constexpr i64 carry_looped = 1, carry_seed = 2;
constexpr Op ovf_arith(i64 imm) { return (imm & 3) == ovf_add ? Op::Add : (imm & 3) == ovf_sub ? Op::Sub : Op::Mul; }

enum class VToIntKind : u8 {MoveMaskB, MoveMaskPs, MoveMaskPd, Low64, Low32, LowF32, LowF64, CvtSs32, CvtSs64,
    CvtSd32, CvtSd64, Extract, PTestZ, PTestC, PTestNzc, SumLanes32, SumLanes32To64};
constexpr i64 vtest_ps = 32, vtest_pd = 64, vtest_lane_mask = vtest_ps | vtest_pd;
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
    ~EdgeListT() {
        if (p_ != in_) std::free(p_);
    }
    EdgeList& operator=(const EdgeListT& o) {
        if (this != &o) assign(o.p_, o.n_);
        return *this;
    }
    EdgeList& operator=(const EdgeListT<!Succs>& o) { return assign(o.begin(), o.size()); }
    EdgeList& operator=(const BlockList& l) { return assign(l.begin(), l.size()); }
    EdgeList& operator=(InitList<Block*> l) { return assign(l.begin(), l.size()); }

    [[nodiscard]] BlockList list() const {
        BlockList l;
        l.assign(begin(), end());
        return l;
    }
    operator BlockList() const { return list(); }
    [[nodiscard]] Block* const* begin() const { return p_; }
    [[nodiscard]] Block* const* end() const { return p_ + n_; }
    [[nodiscard]] Block* const* data() const { return p_; }
    [[nodiscard]] usize size() const { return n_; }
    [[nodiscard]] bool empty() const { return n_ == 0; }
    [[nodiscard]] Block* operator[](usize k) const { return p_[k]; }
    [[nodiscard]] Block* back() const { return p_[n_ - 1]; }

    void set(usize k, Block* b) {
        p_[k] = b;
        cut();
    }
    void push_back(Block* b) {
        if (n_ == room()) [[unlikely]]
            grow(n_ + 1);
        p_[n_++] = b;
        bump();
    }
    void pop_back() {
        --n_;
        cut();
    }
    void clear() {
        n_ = 0;
        cut();
    }
    void replace(const Block* from, Block* to) {
        std::replace(p_, p_ + n_, const_cast<Block*>(from), to);
        cut();
    }
    void replace_first(const Block* from, Block* to) {
        if (Block** p = std::find(p_, p_ + n_, from); p != p_ + n_) *p = to;
        cut();
    }
    void erase(Block* const* pos) {
        std::copy(pos + 1, end(), p_ + (pos - p_));
        --n_;
        cut();
    }

   private:
    [[nodiscard]] u32 room() const { return n_ <= 2 ? 2 : std::bit_ceil(n_); }
    [[gnu::noinline]] void grow(u32 k) {
        Block** p = static_cast<Block**>(std::malloc(std::bit_ceil(k) * sizeof(Block*)));
        if (!p) std::abort();
        std::copy(p_, p_ + n_, p);
        if (p_ != in_) std::free(p_);
        p_ = p;
    }
    EdgeList& assign(Block* const* v, usize k) {
        if (k > room()) [[unlikely]]
            grow(u32(k));
        std::copy(v, v + k, p_);
        n_ = u32(k);
        cut();
        return *this;
    }
    inline Function* fn() const;
    inline void bump();
    inline void cut();
    Block** p_ = in_;
    Block* in_[2];
    u32 n_ = 0;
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
#if FTLC_CUDA
    bool whole : 1 = false;
    bool step : 1 = false;
    bool fresh : 1 = false;
    bool streamed : 1 = false;
    bool pointer : 1 = false;
#endif
    bool musttail : 1 = false;
#if FTLC_CUDA
#else
    bool spare : 1 = false;
    bool fresh = false;
    bool lifetime = false;
#endif
#if FTLC_CUDA
    bool lifetime = false;
#endif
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
#if FTLC_CUDA
        inbounds = extent = whole = step = false;
#else
        inbounds = extent = false;
#endif
        touch(this);
    }
    void drop_ub_flags() {
        if (extent) imm = 0;
#if FTLC_CUDA
        nsw = inbounds = extent = whole = step = false;
#else
        nsw = inbounds = extent = false;
#endif
        touch(this);
    }
#if FTLC_CUDA
    void leave_branch(bool device) {
        const bool exact = nsw && device, sum = whole && device;
        drop_ub_flags();
        nsw = exact, whole = sum;
    }
#endif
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
    [[no_unique_address]] EdgeListT<true> succs;
    i32 id = 0;
    bool cold = false;
    bool dispatch : 1 = false;
    bool hint_cold : 1 = false;
    bool vector_loop : 1 = false;
    bool in_handler : 1 = false;
    bool short_tail : 1 = false;
    bool lane_rest : 1 = false;
    bool likely_case : 1 = false;
    i16 loop_depth = 0;
    i32 rpo = -1;
    [[no_unique_address]] EdgeListT<false> preds;
    u32 last_kid = 0;
    Function* fn = nullptr;
    Block* idom = nullptr;
    u64 count = 0;
    i32 dom_pre = -1, dom_post = -1;
#ifdef FTL_CHECKED
    u64 insts_hash = 0;
#endif
    struct DomChildren;
    [[nodiscard]] inline DomChildren dom_children() const;
    [[nodiscard]] inline Block* next_dom_child(usize& at) const;
    inline void add_dom_child(Block* c);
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
static_assert(offsetof(Block, rpo) + sizeof(Block::rpo) <= 64, "Block: the walks' fields in line 0");
#ifndef FTL_CHECKED
static_assert(sizeof(void*) != 8 || sizeof(Block) == 128, "Block: two cache lines");
#endif

struct DomKid {
    Block* b;
    u32 next;
};
struct BlockFreq {
    f32 freq, loop_freq, branch_w;
};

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
    ThinVec<u32> escaped;
    ThinVec<u32> taken_in;
    ThinVec<PlainPair<Block*, Inst*>> loads;
    bool operator==(const GlobalUses&) const = default;
};

enum class TailMiss : u8 {
    None, Unoptimized, PointerAtO0, StackArgs, LocalAddress, LocalInMemory, Setjmp, WorkAfter, Other
};
struct MustTail {
    u64 at;
    const Inst* call;
    TailMiss why;
};
extern bool musttail_marked;
[[nodiscard]] ThinVec<MustTail>* musttail_of(const Function& f, bool make = false);
[[nodiscard]] inline bool has_musttail(const Function& f) {
    return std::atomic_ref<bool>(musttail_marked).load(std::memory_order_relaxed) && musttail_of(f);
}
[[nodiscard]] inline bool returns_twice(const String& n) {
    return n == "setjmp" || n == "sigsetjmp" || n == "_setjmp" || n == "__sigsetjmp" || n == "vfork";
}
inline void missed_tail(ThinVec<MustTail>& list, const Inst* c, TailMiss why) {
    for (MustTail& x : list)
        if (x.call == c && x.why == TailMiss::None) x.why = why;
}

#if FTLC_CUDA
struct KernelInfo;
#endif
struct Function {
    String name;
#if !FTLC_CUDA
    GlobalUses global_uses;
#endif
#if FTLC_CUDA
    KernelInfo* kernel = nullptr;
    const char* ptx = nullptr;
    GlobalUses global_uses;
#endif
    Vec<Function*> lowered_callees;
    ThinVec<Inst*> calls;
    ThinVec<const Function*> codegen_after;
#if FTLC_CUDA
#endif
#if FTLC_CUDA
    ThinVec<u8> no_capture;
#else
    ThinVec<u8> no_capture;
#endif
    void* code = nullptr;
    void* memo = nullptr;
    i64 text_pos = -1, table_pos = -1;
#if !FTLC_CUDA
#endif
    u64 written_params = ~u64{0};
    u64 target_isa = 0;
    u64 low_isa = 0;
    bool writes_other = true;
    i8 allocator = -1;
    bool reachable = false;
    bool avx512_target = false;
    u32 decl_line = 0;
    ThinVec<u8> restrict_params;
    ThinVec<u32> deref_params;
    u64 asm_impossible_at = 0;
    ThinVec<Ty> params;
    Vec<Block*> blocks;
    Vec<DomKid> dom_kids;
    Vec<BlockFreq> block_freq;
    ThinVec<SwitchTable> switches;
    ThinVec<SwitchCase> switch_cases;
    ThinVec<f32> switch_weights;
    u32 cfg_epoch = 0;
    void cfg_changed() { ++cfg_epoch; }
    u32 ir_epoch = 0;
#ifdef FTL_CHECKED
    Vec<u32> inst_stamps;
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
    bool may_hang = true;
#if FTLC_CUDA
#endif
    u32 inline_id = ~0u;
    bool o0_vector = false;
    bool calls_setjmp = false;
    bool never_entered = false;
    bool weak_inline : 1 = false;
    bool no_popcnt : 1 = false;
#if FTLC_CUDA
    bool of_program : 1 = false;
#else
#endif
    bool exc_entry_clear = false;
    bool keeps_exc_flag = false;
#if FTLC_CUDA
#endif
    bool exc_always = false;
    bool loops = false;
    i8 dispatch_arg = -1;
#if FTLC_CUDA
    bool constant_p : 1 = false;
    bool naked_asm : 1 = false;
#else
    bool constant_p = false;
    bool naked_asm = false;
#endif
    u8 lowered_scan = 0;
    u8 wide_insts = 0;
#if !FTLC_CUDA
#endif
    bool cross_valid = false;
#if FTLC_CUDA
    bool float_selects : 1 = true;
    bool reg_ret : 1 = false;
    Cuda::FloatRules rules = Cuda::rules;
    u8 rules_of_files = 255;
#else
    bool float_selects = true;
    bool reg_ret = false;
#endif
    ThinVec<Inst*> cross_users;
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
    ThinVec<ArgPiece> arg_pieces;
    ThinVec<Function*> fnptr_table;
    Vec<Vec<u8>> local_consts;
    ThinVec<i32> local_const_globals;
    ThinVec<u32> lines;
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
#ifndef FTL_CHECKED
#if FTLC_CUDA
static_assert(sizeof(void*) != 8 || sizeof(Function) == 512 + sizeof(String), "Function: 536 bytes (ftlc)");
#else
static_assert(sizeof(void*) != 8 || sizeof(Function) == 496 + sizeof(String), "Function: 520 bytes (ftlc)");
#endif
#endif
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
#if FTLC_CUDA
inline Array<u64, 2> bits_of_sums() {
    Inst a{}, b{};
    b.whole = b.step = true;
    u64 x[2] = {}, y[2] = {};
    std::memcpy(x, &a, 12), std::memcpy(y, &b, 12);
    return {x[0] ^ y[0], x[1] ^ y[1]};
}
#endif
[[nodiscard]] inline u64 content_hash(const Inst* i) {
#if FTLC_CUDA
    static const Array<u64, 2> said = bits_of_sums();
#endif
    u64 h = operands_hash(i), w;
    auto mix = [&h](u64 v) { h = (h ^ v) * 0x100000001b3ull + (h >> 29); };
#if FTLC_CUDA
    std::memcpy(&w, i, 8), mix(w & ~said[0]);
#else
    std::memcpy(&w, i, 8), mix(w);
#endif
    u32 w4;
#if FTLC_CUDA
    std::memcpy(&w4, reinterpret_cast<const u8*>(i) + 8, 4), mix(w4 & ~static_cast<u32>(said[1]));
#else
    std::memcpy(&w4, reinterpret_cast<const u8*>(i) + 8, 4), mix(w4);
#endif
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
[[gnu::always_inline]] inline void Function::stamp([[maybe_unused]] const Inst* i) {
#ifdef FTL_CHECKED
    usize id = usize(i->id);
    if (id >= inst_stamps.size())
        inst_stamps.resize(max(id + 1, usize(next_id)) * 3 / 2 + 16);
    inst_stamps[id] = ++ir_epoch;
    if (id >= inst_hashes.size()) inst_hashes.resize(inst_stamps.size()), op_hashes.resize(inst_stamps.size());
    inst_hashes[id] = content_hash(i), op_hashes[id] = operands_hash(i);
#endif
}
inline void touch(Inst* i) {
    if constexpr (!edit_stamps) return;
    if (Block* b = i->block) b->fn->stamp(i);
}
struct Block::DomChildren {
    struct It {
        const DomKid* kids;
        u32 at, last;
        Block* operator*() const { return kids[at].b; }
        void operator++() { at = at == last ? 0 : kids[at].next; }
        bool operator!=(std::default_sentinel_t) const { return at != 0; }
    };
    const DomKid* kids;
    u32 last;
    It begin() const { return {kids, last ? kids[last].next : 0, last}; }
    std::default_sentinel_t end() const { return {}; }
};
inline Block::DomChildren Block::dom_children() const { return {fn->dom_kids.data(), last_kid}; }
inline Block* Block::next_dom_child(usize& at) const {
    if (at == last_kid) return nullptr;
    const DomKid* kids = fn->dom_kids.data();
    at = kids[at ? at : last_kid].next;
    return kids[at].b;
}
inline void Block::add_dom_child(Block* c) {
    Vec<DomKid>& kids = fn->dom_kids;
    if (kids.empty()) kids.push_back({nullptr, 0});
    u32 k = u32(kids.size());
    kids.push_back({c, last_kid ? kids[last_kid].next : k});
    if (last_kid) kids[last_kid].next = k;
    last_kid = k;
}
[[nodiscard]] inline const BlockFreq& freq_of(const Function& f, const Block* b) {
#ifdef FTL_CHECKED
    if (f.block_freq.size() != f.blocks.size() || usize(b->id) >= f.block_freq.size()) [[unlikely]]
        fatal("internal: {}: block frequencies of {} blocks read for b{} of {}", f.name, f.block_freq.size(), b->id,
              f.blocks.size());
#endif
    return f.block_freq[b->id];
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
[[nodiscard]] inline bool never_reached(const Block* b) {
    return b->insts.size() == 1 && b->insts[0]->op == Op::Unreachable;
}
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
#if FTLC_CUDA
    StringView lent{};
#endif
    u32 size = 0, align = 8;
    bool zero = true;
    bool tls = false;
    bool lazy_guard = false;
    bool readonly = false;
#if FTLC_CUDA
    bool external = false;
    bool last = false;
    Cuda::Space space = Cuda::Space::None;
    String device_name;
    Cuda::FileOf of{};
#endif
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

#if FTLC_CUDA
#include "cuda/ir/kernel.h"
struct Module : CudaModule {
#else
struct Module {
#endif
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
    bool profiled = false;
    bool switch_hints = false;
    bool coroutines = false;
    bool gnu_vectors = false;
    bool reactor = false;
    bool strip = false;
    u64 max_memory = 0;
    UnorderedMap<const Function*, Pair<String, String>> host_imports;
    Vec<Pair<Function*, String>> host_exports;
    Vec<Pair<Function*, Function*>> callbacks;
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
