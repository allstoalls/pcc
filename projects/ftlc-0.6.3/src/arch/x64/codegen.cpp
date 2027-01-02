// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "backend/backend.h"

#include "arch/x64/x64_asm.h"
#include "backend/funcalloc.h"
#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"
#include "support/parallel.h"

#include <fcntl.h>
#include <unistd.h>

namespace Ftl::Backend {

using namespace IR;
using namespace X64;

namespace {
thread_local const char* codegen_fn = "?";

struct SymReloc {
    u32 at;
    i32 index;
    i64 addend;
    bool is_string;
    bool tls = false;
    bool pool = false;
    bool local = false;
    bool code = false;
    bool rel = false;
    bool image = false;
};
struct CallFix {
    usize at;
    Function* target;
    bool table = false;
};

struct PoolReq {
    enum Kind : u8 { F64, F32, SignMask64, SignMask32, AbsMask64, AbsMask32 } kind;
    u64 bits;
};

struct FuncCode {
    Asm a;
    usize entry = 0;
    bool line_aligned = false;
    bool ran = false, never = false;
    u64 code_hash = 0;
    Vec<SymReloc> abs;
    Vec<CallFix> calls;
    Vec<Reloc> asm_calls;
    Vec<PoolReq> pool;
    Unique<FuncDebug> dbg;
    FuncCodeCache::Code cached;
    u32 frame_bytes = 0, spill_slots = 0;

    i32 pool_index(PoolReq r) {
        for (usize k = 0; k < pool.size(); ++k)
            if (pool[k].kind == r.kind && pool[k].bits == r.bits) return i32(k);
        pool.push_back(r);
        return i32(pool.size() - 1);
    }
};

struct Image {
    Asm a;
    LinkImage link;
    IR::Module* mod = nullptr;
    bool optimize = false;
    UnorderedMap<u64, i32> f64_pool, f32_pool;
    i32 masks_[4] = {-1, -1, -1, -1};
    i32 add_pool_global(Vec<u8> data, u32 align) {
        IR::Global g;
        g.name = ".LC";
        g.size = u32(data.size());
        g.data = std::move(data);
        g.align = align;
        g.zero = false, g.readonly = true;
        mod->globals.push_back(std::move(g));
        return i32(mod->globals.size()) - 1;
    }

    i32 pool_mask(PoolReq::Kind kind) {
        i32& idx = masks_[kind - PoolReq::SignMask64];
        if (idx >= 0) return idx;
        bool abs = kind >= PoolReq::AbsMask64;
        int top = kind & 1 ? 3 : 7;
        Vec<u8> d(16, 0);
        for (int k = 0; k <= top; ++k) d[k] = k < top ? (abs ? 0xFF : 0) : abs ? 0x7F : 0x80;
        return idx = add_pool_global(std::move(d), 16);
    }

    i32 pool_bits(u64 bits, bool single) {
        auto& pool = single ? f32_pool : f64_pool;
        auto it = pool.find(bits);
        if (it != pool.end()) return it->second;
        Vec<u8> d(8);
        std::memcpy(d.data(), &bits, 8);
        i32 idx = add_pool_global(std::move(d), 8);
        pool.emplace(bits, idx);
        return idx;
    }

    i32 pool_global(PoolReq r) {
        return r.kind <= PoolReq::F32 ? pool_bits(r.bits, r.kind == PoolReq::F32) : pool_mask(r.kind);
    }

    struct CodeTwin {
        Function* f;
        usize at;
        u32 words_at, words_n;
    };
    UnorderedMap<u64, CodeTwin> folds;
    Vec<u64> fold_words_;
    usize fold_from_ = 0;
    u64 fold_hash_ = 0;
    Function* fold_into(Function* f, const FuncCode& fc, const Vec<i32>& pooled) {
        fold_words_.resize(fold_from_);
        if (link.debug || link.symbols || !f->fnptr_table.empty() || f->align > 16 || !fc.asm_calls.empty())
            return nullptr;
        u64 h = 0;
        auto put = [&](u64 v) {
            fold_words_.push_back(v);
            h = std::rotl((h ^ v) * 0x9e3779b97f4a7c15ull, 29);
        };
        put(fc.code_hash), put(fc.a.code.size()), put(fc.entry), put(fc.line_aligned);
        for (SymReloc r : fc.abs) {
            if (r.pool) r.index = pooled[r.index];
            if (r.local) r.index = f->local_const_globals[r.index];
            if (r.is_string) r.index = first_string(r.index);
            put(r.at), put(u64(r.index)), put(u64(r.addend));
            put(u64(r.is_string) | u64(r.tls) << 1 | u64(r.pool || r.local) << 2 | u64(r.code) << 3 | u64(r.rel) << 4);
        }
        for (const CallFix& c : fc.calls) {
            auto it = folded.find(c.target);
            put(c.at), put(c.target == f ? 0 : reinterpret_cast<u64>(it == folded.end() ? c.target : it->second));
            put(c.table);
        }
        fold_hash_ = h;
        auto it = folds.find(h);
        if (it == folds.end()) return nullptr;
        const CodeTwin& m = it->second;
        usize n = fc.a.code.size(), words = fold_words_.size() - fold_from_;
        if (m.words_n != words
            || std::memcmp(fold_words_.data() + m.words_at, fold_words_.data() + fold_from_, words * 8) != 0
            || (n && std::memcmp(a.code.data() + m.at, fc.a.code.data(), n) != 0)) {
            fold_words_.resize(fold_from_);
            return nullptr;
        }
        fold_words_.resize(fold_from_);
        folded.emplace(f, m.f);
        return m.f;
    }
    UnorderedMap<const Function*, Function*> folded;
    UnorderedMap<StringView, i32> string_firsts;
    Vec<i32> first_of_;
    i32 first_string(i32 i) {
        auto k = usize(i);
        if (first_of_.size() <= k) first_of_.resize(mod->strings.size(), -1);
        i32& m = first_of_[k];
        if (m < 0) m = string_firsts.emplace(StringView(mod->strings[k]), i).first->second;
        return m;
    }

    void append(Function* f, FuncCode& fc) {
        Vec<i32> pooled;
        for (PoolReq r : fc.pool) pooled.push_back(pool_global(r));
        if (Function* same = fold_into(f, fc, pooled)) {
            f->text_pos = same->text_pos;
            return;
        }
        if (!f->fnptr_table.empty()) append_table(f);
        const usize entry_align = fc.line_aligned ? 64 : optimize && !fc.never ? 16 : 1;
        while (a.pos() & (entry_align - 1)) a.byte(0x90);
        if (fc.line_aligned) link.code_align = max<u32>(link.code_align, 64);
        if (f->align > 16) {
            while ((a.pos() + fc.entry) % f->align) a.byte(0x90);
            link.code_align = max(link.code_align, f->align);
        }
        usize base = a.pos();
        f->text_pos = i64(base + fc.entry);
        a.code.resize(base + fc.a.code.size());
        if (!fc.a.code.empty()) std::memcpy(a.code.data() + base, fc.a.code.data(), fc.a.code.size());
        if (usize words = fold_words_.size() - fold_from_) {
            folds.emplace(fold_hash_, CodeTwin{f, base, u32(fold_from_), u32(words)});
            fold_from_ = fold_words_.size();
        }
        for (SymReloc r : fc.abs) {
            r.at += base;
            if (r.code) {
                r.addend += i64(base);
                if (r.rel) {
                    a.patch32(r.at, u32(r.addend - i64(r.at) - 4));
                    continue;
                }
            }
            if (r.pool) r.index = pooled[r.index], r.pool = false;
            if (r.local) r.index = f->local_const_globals[r.index], r.local = false;
            add_abs(r);
        }
        for (CallFix c : fc.calls) add_call(c.at + base, c.target, c.table);
        for (Reloc r : fc.asm_calls) r.at += u32(base), link.relocs.push_back(r);
        if (link.debug) [[unlikely]] {
            FuncDebug d = fc.dbg ? std::move(*fc.dbg) : FuncDebug();
            d.func = f;
            d.start = u32(base), d.entry = u32(base + fc.entry);
            d.end = u32(base + fc.a.code.size());
            for (auto& l : d.lines) l.first += u32(base);
            for (CfiRow& r : d.cfi) r.at += u32(base);
            link.funcs.push_back(std::move(d));
        }
    }

    void add_abs(const SymReloc& r) {
        if (r.image) [[unlikely]]
            return add_image(r);
        RelocKind k = r.code ? RelocKind::Abs32Code
                    : r.tls  ? RelocKind::TpOff32
                    : r.rel  ? RelocKind::Rel32
                             : RelocKind::Abs32;
        link.relocs.push_back({r.at, k, r.is_string, r.index, r.addend});
    }
    [[gnu::noinline]] void add_image(const SymReloc& r) {
        link.relocs.push_back({r.at, r.index < 0 ? RelocKind::ImageMark : RelocKind::ImageOff32, r.is_string,
                               max(r.index, 0), r.addend});
    }
    void add_call(usize at, Function* target, bool table = false) {
        link.relocs.push_back(
            {static_cast<u32>(at), !table ? RelocKind::CallRel32 : link.pie ? RelocKind::TableRel32 : RelocKind::TableAbs32,
             false, -1, 0, target}
        );
    }
    void append_table(Function* f) {
        while (a.pos() % 8) a.byte(0xCC);
        f->table_pos = i64(a.pos());
        for (Function* g : f->fnptr_table) {
            link.relocs.push_back({u32(a.pos()), link.pie ? RelocKind::FuncTable64 : RelocKind::FuncAbs32, false, -1, f->table_pos, g});
            a.u32le(0), a.u32le(0);
        }
    }
};

constexpr i32 park_xmm_tmp = -128;
constexpr i32 park_xs = -96;
constexpr i32 park_vconst = -64;
constexpr i32 park_xmm0 = -64;
constexpr i32 park_edge_gpr = -32;
constexpr i32 park_gpr1 = -24, park_gpr2 = -16, park_gpr = -8;
#if defined(FTL_OS_WINDOWS)
constexpr Mem teb_slot(i32 k) { return Mem{NoReg, NoReg, 0, 0x1480 + 8 * k}; }
constexpr i32 teb_canary = 46, teb_tcb = 47, teb_parks = 48;
Mem red_zone(i32 off) { return Mem{NoReg, NoReg, 0, teb_slot(teb_parks).disp + 128 + off}; }
#else
Mem red_zone(i32 off) { return Mem{RSP, NoReg, 1, off}; }
#endif
constexpr Reg XTmp = XMM14;
constexpr Reg XS = static_cast<Reg>(62);
constexpr Reg GTmp = RSP;
constexpr Reg STmp = static_cast<Reg>(63);

void build_x64_register_file(RegisterFile& rf, bool rbp_allocatable, bool xmm15_allocatable) {
    if (rbp_allocatable)
        rf.order[RegisterFile::Int] = {RSI, RDI, R8, R9, R10, RCX, RDX, RAX, R11, RBX, R12, R13, R14, R15, RBP};
    else rf.order[RegisterFile::Int] = {RSI, RDI, R8, R9, R10, RCX, RDX, RAX, R11, RBX, R12, R13, R14, R15};
    i32 xend = xmm15_allocatable ? XMM15 + 1 : XMM15;
    rf.order[RegisterFile::Float].resize(usize(xend - XMM0));
    for (i32 r = XMM0; r < xend; ++r)
        rf.order[RegisterFile::Float][r - XMM0] = i8(r);
    rf.order[RegisterFile::Wide].resize(15);
    for (i32 r = ZMM16 + 1; r < ZMM16 + 16; ++r)
        rf.order[RegisterFile::Wide][r - ZMM16 - 1] = i8(r);
    rf.vector = 0;
    for (i32 r = XMM0; r < ZMM16 + 16; ++r) rf.vector |= RegMask{1} << r;
    rf.caller_saved = rf.vector;
    for (Reg r : {RAX, RCX, RDX, RSI, RDI, R8, R9, R10, R11}) rf.caller_saved |= RegMask{1} << r;
    rf.all.clear(), rf.all_mask = 0;
    for (u8 c = 0; c < RegisterFile::NumClasses; ++c) {
        rf.masks[c] = 0;
        for (i8 r : rf.order[c]) rf.all.push_back(r), rf.masks[c] |= RegMask{1} << r;
        rf.all_mask |= rf.masks[c];
    }
}
const RegisterFile& x64_register_file(bool fp_allocatable, bool xmm15_allocatable) {
    thread_local RegisterFile files[4];
    RegisterFile& rf = files[fp_allocatable * 2 + xmm15_allocatable];
    if (rf.order[RegisterFile::Int].empty()) build_x64_register_file(rf, fp_allocatable, xmm15_allocatable);
    return rf;
}

constexpr CallConv sysv{
    {RDI, RSI, RDX, RCX, R8, R9},
    {XMM0, XMM1, XMM2, XMM3, XMM4, XMM5, XMM6, XMM7},
    6,
    8,
    128
};
static_assert(-park_xmm_tmp == sysv.red_zone);

[[gnu::always_inline]] inline Reg next_arg_reg(bool fp, int& gi, int& fi) {
    if (fp) return fi < sysv.n_float_args ? static_cast<Reg>(sysv.float_args[fi++]) : NoReg;
    return gi < sysv.n_int_args ? static_cast<Reg>(sysv.int_args[gi++]) : NoReg;
}

struct Fold {
    enum Kind : u8 {
        None = 0,         Remat = 1,        Address = 2,      Fused = 3,        ScaledIndex = 4,
        TestImm = 5,      BtShift = 6,      LoadOperand = 7,  MulHiExt = 8,     Rmw = 9,
        MaskTest = 12,    LeaAdd = 13,      FmaNeg = 14,      AndnNot = 15,     BlsOperand = 16,
        SplitCond = 17,   BtTest = 18,      ShiftCount = 19,  LowBits = 20,     ByteSplat = 21,
        Rol16Ext = 22,    TestCond = 23,    LeaScaled = 24,   ByteSwap16 = 25,  BzhiMask = 26,
        BsrXor = 27,      TestReg = 28,     PTestFlags = 29,  Anchored = 30,
        CarryFlag = 31,
    };
    static bool reads_operands(Kind k) { return k >= Address && k != CarryFlag; }
};

static u64 prefetchw_bit(const Module& m, const Function& f) {
    return (f.low_isa ? f.low_isa : isa_of(m.isa, f)) & Prfchw;
}

struct MemRef {
    Mem m;
    i32 sym = -1;
    bool is_string = false;
    bool pool = false;
    bool tls = false;
    bool local = false;
    bool anchored = false;
};

#ifdef FTL_CHECKED
#define FTL_CK(...) __VA_ARGS__
#else
#define FTL_CK(...)
#endif
class FuncGen : public FuncAlloc<FuncGen> {
    friend class FuncAlloc<FuncGen>;
#ifdef FTL_CHECKED
#include "arch/x64/codegen_check.h"
#endif

   public:
    FuncGen(Function& f, const Module& m, FuncCode& out, const CodegenOptions& o)
        : FuncAlloc(f, o.optimize), mod_(m), out_(out), a_(out.a), avx_(own(f, o.isa & Avx, Avx)), avx2_(own(f, m.avx2, Avx2)),
          bmi_(own(f, o.isa & Bmi, Bmi)), bmi2_(own(f, o.isa & Bmi2, Bmi2)), lzcnt_(own(f, o.isa & Lzcnt, Lzcnt)), keep_fp_(o.frame_pointer),
          dbg_(o.debug), pie_(o.pie), ssp_level_(o.stack_protector), ssp_fail_(o.stack_chk_fail) {
        region_avoid_ = RegMask{1} << R11;
        spares([](auto&... c) { borrow_bundle(c...); });
    }
    ~FuncGen() {
        spares([](auto&... c) { give_back_bundle(c...); });
        if (spare_intervals().empty()) swap(spare_intervals(), intervals_);
    }
    template <class F>
    void spares(F&& f) {
        f(skip_, order_, carry_fused_, flag_pass_, loc_, pos_, block_from_, block_to_, live_idx_, live_val_,
          call_positions_, call_insts_, scratch_points_, alloc_scratch_,
          spill_off_, alloca_off_, seg_at_, slot_of_, block_segs_, pre_loads_, loop_slot_, home_loc_,
          uses_.start, uses_.list, block_pos_, jump_fix_, jump_target_, flags_from_prev_, live_in_,
          child_at_p_, child_at_s_, split_home_, inst_of_, split_stamp_, outer_of_, pre_split_, call_freq_, call_block_, call_saves_, save_stamp_, pos_fix_, placed_, code_of_, jt_of_,
          table_block_, framed_blocks_, restore_at_, frame_required_by_block_, occ_, spill_at_, def_slot_,
          call_moves_, pm_rr_, pm_rest_, saved_regs_, remat_);
    }

    void run() {
        if (dbg_) [[unlikely]] out_.dbg = std::make_unique<FuncDebug>();
        for (int gi = 0, fi = 0; Ty t : f_.params) param_reg_.push_back(next_arg_reg(sse_arg(t), gi, fi));
        compact_ids(f_);
        prepare();
        analyze();
        allocate();
        if (opt_) promote_spilled_uses();
        if (has_musttail(f_)) [[unlikely]] note_musttail(*musttail_of(f_));
        if constexpr (edit_stamps) check_edits(f_, "the code generator");
        ssp_ = wants_canary();
        layout_frame();
        shrink_wrap();
        if (dbg_) [[unlikely]] cfi_saves();
        a_.vex_mode = vex();
        emit();
        a_.vex_mode = false;
        out_.frame_bytes = frame_size_, out_.spill_slots = u32(first_save_slot_);
    }

   private:
    const Module& mod_;
    FuncCode& out_;
    static constexpr int fs_prefix = 0x64;
#if defined(FTL_OS_WINDOWS)
    static constexpr int tcb_prefix = -1;
    static constexpr Mem tcb_canary = teb_slot(teb_canary), tcb_self = teb_slot(teb_tcb);
#else
    static constexpr int tcb_prefix = fs_prefix;
    static constexpr Mem tcb_canary{NoReg, NoReg, 1, 0x28}, tcb_self{};
#endif
    Unique<AliasInfo> ai_;
    Asm& a_;
    static bool own(const Function& f, bool program, u64 bit) { return isa_of(program ? bit : 0, f) & bit; }
    bool avx_, avx2_;
    bool ai_tried_ = false;
    bool bmi_, bmi2_, lzcnt_, keep_fp_;
    bool dbg_;
    bool pie_;
    Vec<Reg> param_reg_;
    int ssp_level_;
    Function* ssp_fail_;
    bool ssp_ = false;
    i32 canary_off_ = 0;
    bool wants_canary() const {
        if (!ssp_level_ || !ssp_fail_ || f_.name == "__ftl_ssp_init") return false;
#if defined(FTL_OS_WINDOWS)
        if (f_.is_runtime
            && (f_.name == target_start_hook || f_.name == "__ftl_win_set_tcb" || f_.name == "__ftl_host_thread"
                || f_.name == "__ftl_host_attach"))
            return false;
#endif
        if (ssp_level_ == 3) return true;
        for (const Inst* i : f_.blocks[0]->insts)
            if (i->op == Op::Alloca && (ssp_level_ == 2 || (i->imm >= 8 && i->align() <= 1))) return true;
        return false;
    }
    u8 zext_bool_next_ = 0;

    Vec<Fold::Kind> skip_;
    Vec<Pair<u32, u32>> order_;
    bool ordered_ = false;
    enum CarryFuse : u8 { CarryCompare = 1, CarryAdd = 2 };
    Vec<u8> carry_fused_;
    Vec<u8> flag_pass_;
    bool flags_pass_ = false;
    void hold_flags(bool on) { keep_flags_ = a_.keep_flags = on; }
    enum FlagPass : u8 { FlagKeep = 1, FlagUse = 2 };
    bool carry_in(const Block* b) const {
        return flags_pass_ && !b->preds.empty() && flag_pass_[b->preds[0]->insts.back()->id];
    }
    const Inst* zext_bools_[4] = {};
    bool zext_bool(const Inst* c) const {
        return contains(zext_bools_, c);
    }
    Vec<i32> spill_off_;
    Vec<i32> alloca_off_;
    Vec<Reg> saved_regs_;
    bool omit_fp_ = false, has_calls_ = false, has_vec_ = false, has_ymm_ = false, has_zmm_ = false;
    bool ivec_insts_ = false;
    [[nodiscard]] i32 xmm_slot_bytes() const { return has_zmm_ ? 64 : has_ymm_ ? 32 : has_vec_ ? 16 : 8; }
    bool has_tls_ = false;
    mutable i8 allocas_escape_ = -1;
    i32 rsp_delta_ = 0;
    u32 frame_size_ = 0;
    static bool chain_op(const Inst* v) {
        switch (v->op) {
            case Op::Add: case Op::Sub: case Op::Mul: case Op::And: case Op::Or: case Op::Xor: case Op::Shl:
            case Op::Sar: case Op::Shr: case Op::Rotl: case Op::ZExt: case Op::SExt: case Op::Trunc: case Op::Phi:
                return true;
            default: return false;
        }
    }
    bool on_recurrence(const Inst* i) const {
        if (i->block->loop_depth == 0) return false;
        const Inst* seen[64];
        usize n = 0, k = 0;
        seen[n++] = i;
        while (k < n) {
            for (const Inst* u : uses_[seen[k++]->id]) {
                if (u == i) return true;
                if (!chain_op(u) || u->block->loop_depth == 0 || std::find(seen, seen + n, u) != seen + n) continue;
                if (n == 64) return false;
                seen[n++] = u;
            }
        }
        return false;
    }
    bool r11_unused() const { return !((used_mask_ | promoted_) >> R11 & 1); }
    Inst* k1_val_ = nullptr;
    Vec<u8> k1_only_;
    Vec<i64> kpinned_;
    int kmask_ = 1;
    bool zf_dec_ = false;
    Inst* zf_val_ = nullptr;
    usize zf_end_ = SIZE_MAX;
    Inst* of_val_ = nullptr;
    usize of_end_ = SIZE_MAX;
    Vec<u8> ovf_src_;
    void of_from(Inst* i) { of_val_ = i, of_end_ = a_.here(); }
    bool zf_holds() const { return a_.flags_held(zf_end_); }
    void zf_from(Inst* i, bool dec = false) { zf_val_ = i, zf_end_ = a_.here(), zf_dec_ = dec; }
    bool keep_flags_ = false;
    Cond last_select_cond_ = CE;
    Vec<usize> block_pos_;
    Vec<Pair<usize, Block*>> jump_fix_;
    Vec<Block*> jump_target_;
    Vec<u8> flags_from_prev_;

    void split_call_exits() {
        Vec<Block*> order;
        for (usize bi = 0, nb = f_.blocks.size(); bi < nb; ++bi) {
            Block* b = f_.blocks[bi];
            order.push_back(b);
            if (b->succs.size() < 2
                || none_of(b->insts, [](const Inst* i) { return i->op == Op::Call; }))
                continue;
            for (usize k = 0; k < b->succs.size(); ++k) {
                Block* s = b->succs[k];
                if (s->preds.size() < 2 || s->insts.size() != 1 || s->insts[0]->op != Op::Ret) continue;
                order.push_back(split_edge(f_, b, k));
                f_.blocks.pop_back();
            }
        }
        if (order.size() == f_.blocks.size()) return;
        f_.blocks = std::move(order);
        number_blocks(f_);
    }
    void lower_float_selects() {
        bool vex = avx_;
        Vec<Inst*> conds;
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (i->op != Op::Select || (i->ty != Ty::F32 && i->ty != Ty::F64)) continue;
                f_.cross_valid = false;
                bool f64 = i->ty == Ty::F64;
                Inst* c = i->ops[0];
                Inst* tv = i->ops[1];
                Inst* fv = i->ops[2];
                auto add = [&](Op op, Ty ty, InitList<Inst*> ops, i64 imm = 0) {
                    Inst* v = f_.new_inst(op, ty);
                    for (Inst* o : ops) v->ops.push_back(o);
                    v->imm = imm;
                    v->block = b;
                    b->insert_at(k++, v);
                    return v;
                };
                Inst* mask;
                auto zero = [](const Inst* v) { return v->op == Op::FConst && std::bit_cast<u64>(v->fimm) == 0; };
                if (blend_condition(c, i->ty)) {
                    Inst* x = c->ops[0];
                    Inst* y = c->ops[1];
                    if (c->op == Op::FGt || c->op == Op::FGe) swap(x, y);
                    int pred = c->op == Op::FEq ? 0 : c->op == Op::FNe ? 4 : c->op == Op::FLt || c->op == Op::FGt ? 1 : 2;
                    if ((tv->op == Op::FConst && fv->op != Op::FConst) || (zero(tv) && !zero(fv))) {
                        swap(tv, fv);
                        pred ^= 4;
                    }
                    mask = add(Op::VOp, x->ty, {x, y}, x86_vop_cmp_scalar(x->ty == Ty::F64, pred));
                    conds.push_back(c);
                } else {
                    Ty it = f64 ? Ty::I64 : Ty::I32;
                    Inst* c0 = add(Op::Const, c->ty, {});
                    Inst* nz = add(Op::Ne, Ty::I32, {c, c0});
                    Inst* w = f64 ? add(Op::ZExt, Ty::I64, {nz}) : nz;
                    Inst* k0 = add(Op::Const, it, {});
                    mask = add(Op::Bitcast, i->ty, {add(Op::Sub, it, {k0, w})});
                }
                if (zero(fv)) {
                    i->op = Op::VOp;
                    i->imm = x86_vop_logic_xmm(f64, 0);
                    set_operands(i, {mask, tv});
                } else if (zero(tv)) {
                    i->op = Op::VOp;
                    i->imm = x86_vop_logic_xmm(f64, 1);
                    set_operands(i, {mask, fv});
                } else if (vex) {
                    i->op = Op::VOp;
                    i->imm = x86_vop_blendv_xmm(f64);
                    set_operands(i, {fv, tv, mask});
                } else {
                    Inst* t = add(Op::VOp, i->ty, {mask, tv}, x86_vop_logic_xmm(f64, 0));
                    Inst* e = add(Op::VOp, i->ty, {mask, fv}, x86_vop_logic_xmm(f64, 1));
                    i->op = Op::VOp;
                    i->imm = x86_vop_logic_xmm(f64, 2);
                    set_operands(i, {t, e});
                }
            }
        if (conds.empty()) return;
        Vec<u8> read(usize(f_.next_id), 0);
        for (Inst* i : insts_of(f_))
            for (Inst* o : i->ops) read[o->id] = 1;
        for (Inst* c : conds)
            if (!read[c->id] && c->block) {
                c->block->erase_inst(c);
                c->block = nullptr;
            }
    }
    void prepare() {
#ifdef FTL_CHECKED
        if (!f_.float_selects)
            for (const Inst* i : insts_of(f_))
                if (i->op == Op::Select && (i->ty == Ty::F32 || i->ty == Ty::F64))
                    fatal("internal: x64: a float Select the -O0 fixup walk did not see in {}", f_.name);
#endif
        if (f_.float_selects) lower_float_selects();
        if (opt_) form_switches(f_);
        if (opt_ && f_.profiled && tighten_switches(mod_, f_)) eliminate_dead_code(f_);
        if (opt_ && (f_.profiled || mod_.switch_hints)) peel_hot_cases(f_);
        remove_unreachable(f_);
        if (any_of(f_.blocks, [](const Block* b) {
                return !b->insts.empty() && b->insts[0]->op == Op::Phi;
            })) {
            remove_trivial_phis(f_);
            split_critical_edges(f_);
        } else if (opt_) {
            repair_counts(f_);
            split_call_exits();
        }
        if (opt_) {
            Vec<Block*> layout = f_.blocks;
            compute_rpo(f_);
            compute_dominators(f_);
            number_dominators(f_);
            compute_loop_depth(f_);
            f_.blocks = std::move(layout);
            f_.cfg_changed();
            bool g_rebase = false, g_count = false, g_or = false, g_xor = false, g_widen = false, g_fabs = false;
            bool g_cold_call = false, g_mulh = false, g_carry = false, g_field = false;
            unsigned g_div = 0;
            for (Block* b : f_.blocks)
                for (const Inst* i : b->insts) switch (i->op) {
                    case Op::Add:
                        g_rebase |= i->ty == Ty::I64 && i->ops[1]->op == Op::Const && i->ops[0]->op == Op::Phi
                                    && i->ops[0]->block->loop_depth > 0;
                        break;
                    case Op::Sub:
                        g_count |= b->loop_depth > 0 && i->ty == Ty::I64 && !i->ops[1]->is_const();
                        g_xor |= i->ops[1]->op == Op::And;
                        break;
                    case Op::Or: g_or |= i->ops[0]->op == Op::Shl || i->ops[1]->op == Op::Shl; break;
                    case Op::Xor: g_xor |= i->ops[0]->op == Op::And || i->ops[1]->op == Op::And; break;
                    case Op::SExt: case Op::Shl: case Op::Mul:
                        g_widen |= i->ty == Ty::I64 && !i->ops.empty() && i->ops[0]->op == Op::Shl;
                        g_field |= i->op == Op::Shl && i->ops[1]->is_const()
                                   && (i->ops[0]->op == Op::And || i->ops[0]->op == Op::ZExt);
                        loop_mul_const_ |= i->op == Op::Mul && b->loop_depth > 0 && i->ops[1]->op == Op::Const;
                        break;
                    case Op::Ult: case Op::Ugt: case Op::Ovf: g_carry = true; break;
                    case Op::Shr:
                        g_carry |= i->ty == Ty::I64 && (i->ops[0]->op == Op::Add || i->ops[0]->op == Op::Sub)
                                   && (i->ops[1]->is_const(32) || i->ops[1]->is_const(63));
                        break;
                    case Op::FAbs: g_fabs |= b->loop_depth > 0; break;
                    case Op::MulHU: case Op::MulHS: g_mulh |= i->ty == Ty::I64; break;
                    case Op::Call:
                        g_cold_call |= (b->hint_cold && b->loop_depth > 0) || (i->callee && (i->callee->attrs & FnAttr::Cold));
                        break;
                    case Op::UDiv: case Op::URem: case Op::SDiv: case Op::SRem:
                        if (!i->ops[1]->is_const())
                            g_div |= 1u << (i->op == Op::UDiv ? 0 : i->op == Op::URem ? 1 : i->op == Op::SDiv ? 2 : 3);
                        break;
                    default: break;
                }
            if (g_rebase) rebase_on_increment(f_);
            if (g_count) count_from_start(f_);
            if (g_or) disjoint_ors_as_adds(f_);
            if (bmi_ && g_xor) xors_of_ands_as_andn(f_);
            if (g_widen) widen_scaled_int_indexes(f_);
            if (g_field) scale_fields_in_place(f_);
            if (avx_ && g_fabs) {
                Inst* masks[2] = {nullptr, nullptr};
                for (Block* b : f_.blocks)
                    if (b->loop_depth > 0)
                        for (Inst* i : b->insts)
                            if (i->op == Op::FAbs && i->ops.size() == 1 && (i->ty == Ty::F64 || i->ty == Ty::F32)) {
                                Inst*& k = masks[i->ty == Ty::F32];
                                if (!k) {
                                    k = f_.new_inst(Op::FConst, Ty::F64);
                                    k->fimm = std::bit_cast<f64>(i->ty == Ty::F32 ? u64{0x7fffffff7fffffff} : u64{0x7fffffffffffffff});
                                    f_.blocks[0]->insert_at(0, k);
                                }
                                add_operand(i, k);
                            }
            }
            if (g_carry) form_carries(f_);
            if ((g_div & 3) == 3 || (g_div & 12) == 12) pair_divisions(f_);
            if (g_mulh)
                for (Block* b : f_.blocks)
                    for (usize k = 0; k < b->insts.size(); ++k) {
                        Inst* h = b->insts[k];
                        if ((h->op != Op::MulHU && h->op != Op::MulHS) || h->ty != Ty::I64) continue;
                        for (usize j = k + 1; j < b->insts.size() && j <= k + 12; ++j) {
                            Inst* m = b->insts[j];
                            if (m->op != Op::Mul || m->ty != Ty::I64 || m->ops.size() != 2
                                || !((m->ops[0] == h->ops[0] && m->ops[1] == h->ops[1])
                                     || (m->ops[0] == h->ops[1] && m->ops[1] == h->ops[0])))
                                continue;
                            if (j > k + 1) b->erase_at(j), b->insert_at(k + 1, m);
                            break;
                        }
                    }
            for (Block* b : f_.blocks)
                if (b->loop_depth > 0 && !b->cold && extreme_update(b) && !(measured_share(f_, b->preds[0], b) > 0.1f))
                    b->cold = true;
            auto cold_self = [&](Block* b) {
                bool loop_call = b->hint_cold && b->loop_depth > 0;
                return b->cold || (!b->insts.empty() && b->insts.back()->op == Op::Unreachable) || (g_cold_call && any_of(b->insts, [&](const Inst* i) {
                           return i->op == Op::Call && (loop_call || (i->callee && (i->callee->attrs & FnAttr::Cold)));
                       }));
            };
            auto cold = [&](Block* b) {
                return cold_self(b)
                    || (b->insts.size() == 1 && b->preds.size() == 1 && b->insts[0]->op == Op::Br && cold_self(b->preds[0]));
            };
            auto placement = [&](Block* b) {
                if (cold(b)) return 3;
                Inst* t = b->terminator();
                bool exit = t && t->op == Op::Ret && b->loop_depth == 0 && b->preds.size() == 1
                    && b->preds[0]->succs.size() == 2 && !(measured_share(f_, b->preds[0], b) > 0.5f);
                return exit ? 1 + b->hint_cold : 0;
            };
            Vec<Pair<int, Block*>> order;
            for (usize k = 1; k < f_.blocks.size(); ++k) order.push_back({placement(f_.blocks[k]), f_.blocks[k]});
            stable_sort(order, [](const auto& x, const auto& y) { return x.first < y.first; });
            for (usize k = 1; k < f_.blocks.size(); ++k) f_.blocks[k] = order[k - 1].second;
            if (f_.profiled && f_.blocks[0]->count) order_by_profile();
            else rotate_joined_latches();
        }
        IR::number_blocks(f_);
        f_.cfg_changed();
        if (opt_ && IR::verify_memos()) [[unlikely]] number_dominators(f_);
    }
    void order_by_profile() {
        Vec<Block*>& bs = f_.blocks;
        usize n = bs.size();
        if (n < 3) return;
        compute_block_freq(f_);
        const f64 unit = f64(bs[0]->count) / max(freq_of(f_, bs[0]).freq, 1.0f / 64);
        Vec<f64> w(n, 0);
        for (Block* b : bs) w[b->id] = b->count || b->cold ? f64(b->count) : f64(freq_of(f_, b).freq) * unit;
        struct Edge {
            f64 w;
            u32 from, to;
            u8 rank;
        };
        Vec<Edge> es;
        for (Block* b : bs) {
            const Inst* t = b->terminator();
            if (!t || (t->op != Op::Br && t->op != Op::CondBr)) continue;
            for (Block* s : b->succs) {
                f32 m = measured_share(f_, b, s);
                f64 e = b->succs.size() == 1 ? w[b->id]
                    : m >= 0                 ? w[b->id] * f64(m)
                    : s->preds.size() == 1   ? w[s->id]
                                             : min(w[b->id], w[s->id]);
                if ((e > 0 || (!w[b->id] && !w[s->id])) && s != bs[0] && s != b)
                    es.push_back({e, u32(b->id), u32(s->id), u8(b->succs.size() > 1)});
            }
        }
        stable_sort(es, [](const Edge& x, const Edge& y) { return x.w > y.w || (x.w == y.w && x.rank < y.rank); });
        constexpr u32 none = ~0u;
        Vec<u32> head(n), next(n, none), tail(n);
        Vec<u8> joined(n, 0);
        Vec<f64> best = w;
        for (u32 k = 0; k < n; ++k) head[k] = tail[k] = k;
        const u32 entry = u32(bs[0]->id);
        for (const Edge& e : es) {
            u32 a = head[e.from], b = e.to;
            if (next[e.from] != none || joined[b] || a == b) continue;
            next[e.from] = b, joined[b] = 1, tail[a] = tail[b], head[tail[b]] = a, best[a] = max(best[a], best[b]);
        }
        Vec<Block*> by_id(n), out;
        for (Block* b : bs) by_id[b->id] = b;
        out.reserve(n);
        auto place = [&](u32 c) {
            for (u32 x = c; x != none; x = next[x]) out.push_back(by_id[x]);
        };
        Vec<u32> rest;
        for (Block* b : bs)
            if (!joined[b->id] && u32(b->id) != entry) rest.push_back(u32(b->id));
        stable_sort(rest, [&](u32 x, u32 y) { return best[x] > best[y]; });
        place(entry);
        for (u32 c : rest) place(c);
        bs = std::move(out);
    }
    bool long_counted(const Inst* t, const Block* h) const {
        const Inst* c = t->ops[0];
        if (!is_compare(c->op) || c->ops.size() != 2 || !c->ops[1]->is_const()) return false;
        const Inst* v = c->ops[0];
        if (v->op != Op::Add || !v->ops[1]->is_const() || v->ops[1]->imm == 0) return false;
        const Inst* p = v->ops[0];
        if (p->op != Op::Phi || p->block != h) return false;
        for (usize k = 0; k < p->ops.size(); ++k)
            if (!dom(h, h->preds[k])) {
                if (!p->ops[k]->is_const()) return false;
                i64 d = 0, step = v->ops[1]->imm;
                if (__builtin_sub_overflow(c->ops[1]->imm, p->ops[k]->imm, &d) || (step == -1 && d == INT64_MIN))
                    return false;
                return d / step >= 16;
            }
        return false;
    }
    void rotate_joined_latches() {
        Vec<Block*>& bs = f_.blocks;
        for (usize k = 2; k < bs.size(); ++k) {
            Block* l = bs[k];
            Inst* t = l->terminator();
            if (!t || t->op != Op::CondBr || l->preds.size() < 2 || l->insts.size() > 8
                || l->loop_depth == 0)
                continue;
            Block* h = nullptr;
            for (Block* s : l->succs) {
                Block* x = s->insts.size() == 1 && s->preds.size() == 1 && s->insts[0]->op == Op::Br ? s->succs[0] : s;
                if (x != l && dom(x, l)) h = x;
            }
            if (!h || h == bs[0] || !long_counted(t, h)) continue;
            bool inside = std::all_of(l->preds.begin(), l->preds.end(), [&](Block* p) { return dom(h, p); });
            usize pos = usize(std::find(bs.begin(), bs.end(), h) - bs.begin());
            if (!inside || pos == 0 || pos >= k) continue;
            if (l->insts[0]->op == Op::Phi && any_of(bs, [&](const Block* b) { return b->loop_depth > l->loop_depth && dom(h, b); })) continue;
            bs.erase(bs.begin() + k);
            bs.insert(bs.begin() + pos, l);
        }
    }

    bool is_tls_addr(Inst* i) const {
        return i->op == Op::GlobalAddr && i->imm >= 0 && mod_.globals[i->imm].tls;
    }
    static bool is_materializable(Op op) {
#define FTL_MATERIAL(b) (b(Op::Const) | b(Op::FConst) | b(Op::Alloca) | b(Op::GlobalAddr) | b(Op::StrAddr))
        return op_in(op, FTL_MATERIAL(op_bit_lo), FTL_MATERIAL(op_bit_hi));
#undef FTL_MATERIAL
    }

    bool loop_mul_const_ = false;
    bool uses_fresh_ = false;
    void build_uses() {
        if (!exchange(uses_fresh_, false)) return uses_.build(f_);
        if (UseLists u; IR::verify_memos() && (u.build(f_), u.start != uses_.start || u.list != uses_.list))
            fatal("internal: use lists reused after an edit");
    }
    u64 seen_lo_ = 0, seen_hi_ = 0;
    bool seen(Op op) const { return op_in(op, seen_lo_, seen_hi_); }
    struct FrameScan {
        i64 copy_saved = 0, exits = 0;
        u64 ops[2] = {0, 0};
        u32 tys = 0;
        bool stack_args = false, ymm = false, zmm = false, tls = false, frame_addr = false;
    };
    [[gnu::always_inline]] void frame_note(FrameScan& s, const Inst* i) const {
#define FTL_FRAME_OPS(b) (b(Op::VOp) | b(Op::GlobalAddr) | b(Op::MemCopy) | b(Op::Call) | b(Op::Ret) | b(Op::Syscall))
        Op op = i->op;
        s.ops[u32(op) >> 6] |= u64{1} << (u32(op) & 63);
        static_assert(u32(Ty::V512) < 32, "FrameScan::tys: one bit per Ty");
        s.tys |= 1u << u32(i->ty);
        if (!op_in(op, FTL_FRAME_OPS(op_bit_lo), FTL_FRAME_OPS(op_bit_hi))) return;
#undef FTL_FRAME_OPS
        if (op == Op::VOp) {
            s.ymm |= (i->imm & vop_l256) != 0;
            s.zmm |= (i->imm & vop_evex) != 0;
        } else if (op == Op::GlobalAddr) {
            s.tls |= i->imm >= 0 && mod_.globals[i->imm].tls;
        } else if (op == Op::MemCopy) {
            s.copy_saved += 2 * (i->imm / 16 - i->imm / 32 - i->imm % 32 / 16);
        } else if (op == Op::Syscall) {
            s.frame_addr |= asm_kind(i) == AsmOp::FrameAddr;
        } else {
            ++s.exits;
            if (op == Op::Call && has_stack_args(i)) s.stack_args = true;
        }
    }
    void decide_frame(const FrameScan& s) {
        bool ymm = s.ymm, zmm = s.zmm;
        seen_lo_ = s.ops[0], seen_hi_ = s.ops[1];
        auto has_ty = [&](Ty t) { return (s.tys >> u32(t) & 1) != 0; };
        zmm |= has_ty(Ty::V512);
        ymm |= zmm || has_ty(Ty::V256);
        bool vec = ymm || has_ty(Ty::V2F64) || has_ty(Ty::V128);
        ivec_insts_ = has_ty(Ty::V128) || has_ty(Ty::V256) || has_ty(Ty::V512) || seen(Op::VOp);
        bool calls = seen(Op::Call);
        if (opt_ && avx_ && s.copy_saved > s.exits) ymm = vec = true;
        has_vec_ |= vec;
        has_ymm_ |= ymm;
        has_zmm_ |= zmm;
        has_tls_ |= s.tls;
        has_calls_ |= calls;
        omit_fp_ = opt_ && !s.stack_args && !s.frame_addr && !keep_fp_;
        xmm15_alloc_ = !has_zmm_;
        rf_ = &x64_register_file(omit_fp_, xmm15_alloc_);
    }

    void split_lea_multiplies() {
        auto split = [](i64 c, i64& k, i64& s) {
            for (i64 kk : {3, 5, 9})
                for (i64 ss : {2, 4, 8})
                    if (kk * ss == c) {
                        k = kk, s = ss;
                        return true;
                    }
            return false;
        };
        if (!loop_mul_const_) return;
        i64 k, s;
        build_uses();
        Vec<Inst*> todo;
        for (Block* b : f_.blocks) {
            if (b->loop_depth == 0) continue;
            for (Inst* i : b->insts) {
                if (i->op != Op::Mul || (i->ty != Ty::I32 && i->ty != Ty::I64) || i->ops[1]->op != Op::Const
                    || !split(i->ops[1]->imm, k, s) || i->ops[0]->is_const() || uses_[i->id].size() != 1)
                    continue;
                const Inst* u = uses_[i->id][0];
                if (u->op != Op::Add || u->block != b || u->ty != i->ty || u->ops[0] == u->ops[1] || !on_recurrence(i))
                    continue;
                todo.push_back(i);
            }
        }
        uses_fresh_ = todo.empty();
        for (Inst* i : todo) {
            split(i->ops[1]->imm, k, s);
            IRBuilder ib = IRBuilder(f_).before(i);
            Inst* t = ib.make(Op::Mul, i->ty, {i->ops[0], ib.constant(i->ty, k)});
            set_operands(i, {t, ib.constant(i->ty, s)});
        }
    }

    void analyze() {
        place_call_hi_insts(f_);
        if (opt_) split_lea_multiplies();
        if (opt_) sink_wide_consts();
        if (opt_ && pie_) share_symbol_bases();
        usize n = usize(f_.next_id);
        skip_.assign(n, Fold::None);
        carry_fused_.assign(n, 0);
        for (const Inst*& z : zext_bools_) z = nullptr;
        build_uses();
        for (Block* b : f_.blocks) {
            usize e = b->insts.size();
            if (e < 3 || b->insts[e - 1]->op != Op::CondBr) continue;
            Inst* c = b->insts[e - 1]->ops[0];
            if (c->block != b || (!is_compare(c->op) && c->op != Op::Ovf) || uses_[c->id].size() != 1
                || b->insts[e - 2] == c)
                continue;
            b->edit_insts([&](Vec<Inst*>& v) {
                auto it = std::find(v.begin(), v.end(), c);
                std::rotate(it, it + 1, v.end() - 1);
            });
        }
        FrameScan frame;
        cand_tests_.clear(), cand_adds_.clear(), cand_stores_.clear();
        for (Block* b : f_.blocks) {
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                frame_note(frame, i);
                if (i->op == Op::CondBr || i->op == Op::Eq || i->op == Op::Ne) cand_tests_.push_back(i);
                else if (i->op == Op::Add) cand_adds_.push_back(i);
                else if (i->op == Op::Store) cand_stores_.push_back({b, k});
                if (is_materializable(i->op) && !is_tls_addr(i)
                    && !(opt_ && i->op == Op::FConst && needs_fp_register(i))
                    && !(opt_ && i->op == Op::Const && needs_gpr_register(i))) {
                    if (!shared_base(i)) [[likely]]
                        skip_[i->id] = Fold::Remat;
                    else if (!i->ops.empty())
                        skip_[i->id] = Fold::Anchored;
                } else if ((is_compare(i->op) || i->op == Op::Ovf) && uses_[i->id].size() == 1
                           && k + 1 < b->insts.size() && b->insts[k + 1]->op == Op::CondBr
                           && b->insts[k + 1]->ops[0] == i) {
                    skip_[i->id] = Fold::Fused;
                } else if (opt_ && is_carry_compare(i) && uses_[i->id].size() == 1 && carry_add_use(uses_[i->id][0])
                           && (!is_bit_test(i) || (uses_[i->ops[0]->id].size() == 1 && !skip_[i->ops[0]->id]))) {
                    skip_[i->id] = Fold::Fused;
                    carry_fused_[i->id] = CarryCompare;
                    mark_carry_add(uses_[i->id][0]);
                    for (Inst* u = uses_[i->id][0];
                         (u->op == Op::ZExt || u->op == Op::Trunc) && uses_[u->id].size() == 1; u = uses_[u->id][0])
                        skip_[u->id] = Fold::Fused;
                    if (is_bit_test(i)) skip_[i->ops[0]->id] = Fold::BtShift;
                } else if (is_compare(i->op) && i->op != Op::FEq && i->op != Op::FNe
                           && only_select_condition_uses(i)) {
                    skip_[i->id] = Fold::Fused;
                } else if (is_carry_arith(i->op) && i->ops.size() == 3) {
                    Inst* c = i->ops[2];
                    if ((c->op == Op::Ult || c->op == Op::Ugt) && c->block == b && uses_[c->id].size() == 1)
                        skip_[c->id] = Fold::Fused, carry_fused_[c->id] = CarryCompare;
                }
            }
        }
        decide_frame(frame);
        if (opt_)
            for (Block* b : f_.blocks) {
                Inst* br = b->terminator();
                if (br && br->op == Op::CondBr && split_condition(br->ops[0], b, nullptr))
                    mark_split_condition(br->ops[0], b);
            }
        flags_from_prev_.assign(n, 0);
        for (Block* b : f_.blocks) {
            if (!seen(Op::Select)) break;
            for (usize k = 1; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                Inst* prev = b->insts[k - 1];
                if (i->op == Op::Select && prev->op == Op::Select && i->ops[0] == prev->ops[0]
                    && skip_[i->ops[0]->id] == Fold::Fused)
                    flags_from_prev_[i->id] = 1;
                if (i->op != Op::Select || k < 2 || prev != i->ops[0] || skip_[prev->id] != Fold::Fused) continue;
                Inst* sum = b->insts[k - 2];
                if (sum->op != Op::Add || skip_[sum->id] || !carry_of(sum, prev)) continue;
                if (ovf_src_.empty()) ovf_src_.assign(n, 0);
                ovf_src_[sum->id] = 1;
            }
        }
        if (seen(Op::Eq) || seen(Op::Ne) || seen(Op::And)) {
            for (Inst* i : cand_tests_) {
                Block* b = i->block;
                if (Inst* c = i->op == Op::CondBr ? i->ops[0] : nullptr;
                    c && c->op == Op::And && c->block == b && !skip_[c->id] && uses_[c->id].size() == 1
                    && c->ops[1]->op == Op::Const && c->ops[1]->imm > 0 && c->ops[1]->imm <= UINT32_MAX
                    && !skip_[c->ops[0]->id] && !c->ops[0]->is_const())
                    skip_[c->id] = Fold::TestCond;
                bool bt_value = !skip_[i->id] && i->block == b && (i->op == Op::Eq || i->op == Op::Ne)
                    && is_zero_const(i->ops[1]) && is_bit_test(i->ops[0]) && i->ops[0]->block == b;
                if ((skip_[i->id] != Fold::Fused && !bt_value) || carry_fused_[i->id] || (i->op != Op::Eq && i->op != Op::Ne)
                    || !is_zero_const(i->ops[1]))
                    continue;
                Inst* x = i->ops[0];
                if (is_bit_test(x) && uses_[x->id].size() == 1 && !skip_[x->id] && uses_[x->ops[0]->id].size() == 1
                    && !skip_[x->ops[0]->id]) {
                    skip_[x->id] = Fold::BtTest;
                    skip_[x->ops[0]->id] = Fold::BtShift;
                } else if (x->op == Op::And && !skip_[x->id] && x->ops[1]->op == Op::Const
                    && ((x->ops[1]->imm >= 0 && x->ops[1]->imm <= UINT32_MAX) || x->ty == Ty::I32)
                    && std::all_of(uses_[x->id].begin(), uses_[x->id].end(), [&](const Inst* u) {
                           return (u->op == Op::Eq || u->op == Op::Ne) && skip_[u->id] == Fold::Fused && !carry_fused_[u->id]
                               && u->ops[0] == x && is_zero_const(u->ops[1]);
                       }))
                    skip_[x->id] = Fold::TestImm;
                else if (opt_ && x->op == Op::And && !skip_[x->id] && (x->ty == Ty::I32 || x->ty == Ty::I64)
                         && uses_[x->id].size() == 1 && x->block == i->block && !x->ops[0]->is_const()
                         && !x->ops[1]->is_const() && x->ops[0] != x->ops[1] && !skip_[x->ops[0]->id]
                         && !skip_[x->ops[1]->id] && test_reg_user(i) && !(bmi_ && bmi_and(x)))
                    skip_[x->id] = Fold::TestReg;
            }
        }
        if (avx2_ && has_vec_)
            for (Inst* i : insts_of(f_)) {
                if (i->op != Op::Splat || i->imm || i->mem != Ty::I32 || (i->ty != Ty::V128 && i->ty != Ty::V256))
                    continue;
                Inst* m = i->ops[0];
                if (m->op != Op::Mul || m->ty != Ty::I32 || skip_[m->id] || uses_[m->id].size() != 1
                    || m->ops[1]->op != Op::Const || u32(m->ops[1]->imm) != 0x01010101u
                    || m->ops[0]->op != Op::ZExt8)
                    continue;
                skip_[m->id] = Fold::ByteSplat;
                Inst* z = m->ops[0];
                if (uses_[z->id].size() == 1 && !skip_[z->id]) skip_[z->id] = Fold::ByteSplat;
            }
        for (Block* b : f_.blocks) {
            if (!seen(Op::VOp) && !seen(Op::VToInt)) break;
            for (usize k = 0; k + 2 < b->insts.size(); ++k) {
                Inst* v = b->insts[k];
                Inst* c = b->insts[k + 1];
                Inst* br = b->insts[k + 2];
                if (!skip_[v->id] && uses_[v->id].size() == 1 && (c->op == Op::Eq || c->op == Op::Ne)
                    && skip_[c->id] == Fold::Fused && !carry_fused_[c->id] && c->ops[0] == v
                    && is_zero_const(c->ops[1]) && br->op == Op::CondBr && br->ops[0] == c) {
                    if (v->op == Op::VOp && (v->imm & vop_kdst)) skip_[v->id] = Fold::MaskTest;
                    else if (is_ptest(v)) skip_[v->id] = Fold::PTestFlags;
                }
            }
        }
        if (seen(Op::VOp))
            for (Inst* v : insts_of(f_))
                if (v->op == Op::VOp && (v->imm == x86_vop_low128 || v->imm == x86_vop_high128) && !skip_[v->id]
                    && !skip_[v->ops[0]->id]
                    && !uses_[v->id].empty() && std::all_of(uses_[v->id].begin(), uses_[v->id].end(), [&](const Inst* u) {
                           return u->op == Op::Store && u->mem == Ty::V128 && u->ops[1] == v && u->ops[0] != v
                               && !skip_[u->id];
                       }))
                    skip_[v->id] = Fold::LowBits;
        if (opt_ && vex() && seen(Op::VLane))
            for (Inst* v : insts_of(f_))
                if (v->op == Op::VLane && v->ty == Ty::F64 && !v->imm && !skip_[v->id] && !skip_[v->ops[0]->id]
                    && !uses_[v->id].empty() && std::all_of(uses_[v->id].begin(), uses_[v->id].end(), [&](const Inst* u) {
                           return (u->op == Op::FAdd || u->op == Op::FSub || u->op == Op::FMul || u->op == Op::FDiv)
                               && u->block == v->block && !skip_[u->id];
                       }))
                    skip_[v->id] = Fold::LowBits;
        if (seen(Op::Ovf)) {
            if (ovf_src_.empty()) ovf_src_.assign(n, 0);
            for (Block* b : f_.blocks)
                for (usize k = 1; k < b->insts.size(); ++k) {
                    Inst* c = b->insts[k];
                    Inst* r = b->insts[k - 1];
                    if (c->op == Op::Ovf && !skip_[r->id] && same_arith(r, c)) ovf_src_[r->id] = 1;
                }
        }
        if (opt_ && (seen(Op::MulHU) || seen(Op::MulHS)))
            for (Inst* i : insts_of(f_)) {
                if ((i->op != Op::MulHU && i->op != Op::MulHS) || skip_[i->id]) continue;
                Inst* x = i->ops[0];
                if ((x->op == Op::ZExt || x->op == Op::SExt) && x->ty == Ty::I64 && !skip_[x->id]
                    && uses_[x->id].size() == 1 && i->ops[1] != x)
                    skip_[x->id] = Fold::MulHiExt;
            }
        if (seen(Op::Add)) {
            auto is_address = [](const Inst* v) {
                return v->op == Op::GlobalAddr || v->op == Op::StrAddr || v->op == Op::Alloca;
            };
            for (usize k = cand_adds_.size(); k-- > 0;) {
                Inst* i = cand_adds_[k];
                if (i->ty != Ty::I64 || skip_[i->id] || carry_fused_[i->id]
                    || uses_[i->id].empty() || !all_addr_uses(i))
                    continue;
                if (is_address(i->ops[1]) && !is_address(i->ops[0])) swap_operands(i);
                Inst* y = i->ops[1];
                bool const_disp = disp_const(y);
                if (!const_disp && !indexable(i)) continue;
                skip_[i->id] = Fold::Address;
                nested_sym_ |= sym_indexed(i);
                bool scaled = y->ops.size() == 2 && y->ops[1]->op == Op::Const
                    && ((y->op == Op::Shl && y->ops[1]->imm >= 0 && y->ops[1]->imm <= 3)
                        || (y->op == Op::Mul && (y->ops[1]->imm == 1 || y->ops[1]->imm == 2 || y->ops[1]->imm == 4
                                                 || y->ops[1]->imm == 8)));
                if (!const_disp && scaled && !skip_[y->id] && all_folded_index_uses(y))
                    skip_[y->id] = Fold::ScaledIndex;
                if (Inst* x = i->ops[0]; const_disp && opt_ && scaled_shift(x) && x->ty == Ty::I64 && !skip_[x->id]
                    && uses_[x->id].size() == 1 && !x->ops[0]->is_const()
                    && std::none_of(uses_[i->id].begin(), uses_[i->id].end(),
                                    [](const Inst* u) { return u->op == Op::Add; }))
                    skip_[x->id] = Fold::ScaledIndex;
            }
        }
        if (opt_ && seen(Op::Add))
            for (Inst* i : cand_adds_) {
                Block* b = i->block;
                if (skip_[i->id] || carry_fused_[i->id] || !is_imm32(i->ops[1])
                    || i->ops[1]->imm == INT32_MIN)
                    continue;
                Inst* t = i->ops[0];
                if (t->op != Op::Add || t->ty != i->ty || t->block != b || skip_[t->id] || carry_fused_[t->id]
                    || uses_[t->id].size() != 1 || t->ops[0]->is_const() || t->ops[1]->is_const()
                    || skip_[t->ops[0]->id] || skip_[t->ops[1]->id])
                    continue;
                skip_[t->id] = Fold::LeaAdd;
            }
        fold_read_modify_write();
        fold_loads();
        flags_pass_ = opt_ && (seen(Op::AddC) || seen(Op::SubB));
        if (flags_pass_) keep_carries_in_flags();
        if (opt_ && seen(Op::VOp)) find_k1_only(), pin_masks();
        if (opt_) fold_scaled_adds();
        if (nested_sym_) unscale_nested_indexes();
        if (opt_ && seen(Op::FFma))
            for (Block* b : f_.blocks)
                for (Inst* i : b->insts) {
                    if (i->op != Op::FFma || (i->ty != Ty::F64 && i->ty != Ty::F32) || skip_[i->id]
                        || i->ops[0] == i->ops[1])
                        continue;
                    for (int k = 0; k < 2; ++k) {
                        Inst* n = i->ops[k];
                        if (n->op == Op::FNeg && n->ty == i->ty && !skip_[n->id] && uses_[n->id].size() == 1
                            && i->ops[2] != n && !skip_[n->ops[0]->id]) {
                            skip_[n->id] = Fold::FmaNeg;
                            break;
                        }
                    }
                }
        if (opt_ && seen(Op::Clz))
            for (Inst* i : insts_of(f_)) {
                if (i->op != Op::Xor || skip_[i->id] || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
                Inst* n = i->ops[0];
                if (n->op == Op::Clz && n->ty == i->ty && n->imm != 1 && i->ops[1]->op == Op::Const
                    && i->ops[1]->imm == (i->ty == Ty::I64 ? 63 : 31) && uses_[n->id].size() == 1 && !skip_[n->id]
                    && !skip_[n->ops[0]->id])
                    skip_[n->id] = Fold::BsrXor;
            }
        if (opt_ && bmi_ && (seen(Op::And) || seen(Op::Xor)))
            for (Block* b : f_.blocks)
                for (Inst* i : b->insts) {
                    if (i->op == Op::Xor && !skip_[i->id] && (i->ty == Ty::I32 || i->ty == Ty::I64))
                        for (int k = 0; k < 2; ++k)
                            if (Inst *n = i->ops[k], *o = i->ops[1 - k];
                                n->op == Op::Add && n->ops[0] == o && n->ops[1]->op == Op::Const && n->ops[1]->imm == -1
                                && n->ty == i->ty && uses_[n->id].size() == 1 && !skip_[n->id] && !skip_[o->id]) {
                                skip_[n->id] = Fold::BlsOperand;
                                break;
                            }
                    if (i->op != Op::And || skip_[i->id] || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
                    for (int k = 0; k < 2; ++k) {
                        Inst* n = i->ops[k];
                        Inst* o = i->ops[1 - k];
                        if ((n->op != Op::Not && n->op != Op::Add && n->op != Op::Neg) || n == o || n->ty != i->ty
                            || skip_[n->id] || skip_[n->ops[0]->id])
                            continue;
                        if (uses_[n->id].size() != 1) {
                            bool ands = n->op == Op::Add;
                            for (Inst* u : uses_[n->id]) {
                                if (u->op != Op::And) {
                                    ands = false;
                                    break;
                                }
                                Inst* uo = u->ops[u->ops[0] == n];
                                ands &= u->ty == i->ty && uo != n && !skip_[u->id]
                                     && uo->op != Op::Not
                                     && !((uo->op == Op::Neg || uo->op == Op::Add)
                                          && (uo->ops[0] == n || uo->ops[0]->op == Op::Shl));
                            }
                            if (!ands) continue;
                        }
                        if (n->op == Op::Not) {
                            skip_[n->id] = Fold::AndnNot;
                            break;
                        }
                        if (n->ops[0] == o && uses_[n->id].size() == 1
                            && ((n->op == Op::Add && n->ops[1]->op == Op::Const && n->ops[1]->imm == -1)
                                               || n->op == Op::Neg)) {
                            skip_[n->id] = Fold::BlsOperand;
                            break;
                        }
                        if (Inst* s = n->ops[0]; bmi2_ && n->op == Op::Add && n->ops[1]->op == Op::Const
                            && n->ops[1]->imm == -1 && s->op == Op::Shl && s->ty == i->ty && s->ops[0]->op == Op::Const
                            && s->ops[0]->imm == 1 && !s->ops[1]->is_const() && uses_[s->id].size() == 1
                            && skip_[s->ops[1]->id] != Fold::LoadOperand && !masked_count(s->ops[1])) {
                            skip_[n->id] = skip_[s->id] = Fold::BzhiMask;
                            break;
                        }
                    }
                }
        fold_tls_addresses();
        compute_positions();
        if (opt_) find_jump_tables();
        compute_scratch_points();
        vec_loads_.clear();
        build_intervals(compute_live_out());
        if (!vec_loads_.empty()) discount_reloadable_loads();
        if (shared_from_ < shared_to_)
            for (Inst* i : insts_of(f_))
                if (shared_base(i) && i->ops.empty() && !is_anchor(i)) intervals_[i->id].weight *= 0.4f;
    }

    i32 shared_from_ = INT32_MAX, shared_to_ = 0;
    bool shared_base(const Inst* i) const {
        return i->id >= shared_from_ && i->id < shared_to_ && (i->op == Op::GlobalAddr || i->op == Op::StrAddr);
    }
    bool is_anchor(const Inst* i) const { return shared_base(i) && i->mem_signed; }
    bool plain_symbol(Inst* i) const { return i->op == Op::StrAddr || (i->op == Op::GlobalAddr && !is_tls_addr(i)); }
    bool only_address(Inst* i, int depth = 0) const {
        for (Inst* u : uses_[i->id]) {
            bool addr = u->ops[0] == i && ((u->op == Op::Load) || (u->op == Op::Store && u->ops[1] != i)
                                           || (u->op == Op::VMem && vmem_address(u, i))
                                           || (u->op == Op::Add && depth < 4 && disp_const(u->ops[1]) && only_address(u, depth + 1)));
            if (!addr) return false;
        }
        return true;
    }
    void share_symbol_bases() {
        shared_from_ = shared_to_ = f_.next_id;
        struct Use {
            Block* at;
            Inst* add;
            Inst* sym;
            Inst* disp;
            u8 op;
            bool value;
        };
        Vec<Use> uses;
        UnorderedMap<Block*, Block*> coldest;
        Vec<Block*> path;
        auto coldest_above = [&](Block* b) {
            Block* at = nullptr;
            for (Block* x = b; !at; x = x->idom) {
                if (auto it = coldest.find(x); it != coldest.end()) at = it->second;
                else if (path.push_back(x); x == f_.blocks[0]) at = x;
            }
            for (; !path.empty(); path.pop_back()) {
                if (block_freq(at) >= block_freq(path.back())) at = path.back();
                coldest[path.back()] = at;
            }
            return at;
        };
        for (Block* b : f_.blocks) {
            Block* at = b->loop_depth == 0 ? b : nullptr;
            usize here = uses.size();
            for (Inst* i : b->insts) {
                bool value = is_int_compare(i->op) || i->op == Op::Store;
                if (!value && (i->op != Op::Add || i->ty != Ty::I64)) continue;
                for (u8 s = i->op == Op::Store; s < 2; ++s) {
                    Inst* g = i->ops[s];
                    Inst* disp = nullptr;
                    if (value && !plain_symbol(g)) continue;
                    if (i->ops[1 - s]->is_const() || plain_symbol(i->ops[1 - s])) continue;
                    if (g->op == Op::Add && disp_const(g->ops[1]) && plain_symbol(g->ops[0])) disp = g->ops[1], g = g->ops[0];
                    if (!plain_symbol(g)) continue;
                    if (!at) need_block_freq(), at = coldest_above(b);
                    if (at == b ? !value : block_freq(at) * 2 <= block_freq(b)) uses.push_back({at, i, g, disp, s, value});
                    break;
                }
            }
            if (at == b && uses.size() < here + 3) uses.resize(here);
        }
        if (uses.empty()) return;
        build_uses();
        struct Base {
            Block* at;
            Inst* def;
        };
        Vec<Base> bases;
        UnorderedMap<Block*, Vec<Inst*>> bases_in;
        auto base_at = [&](Block* at, const Inst* sym) {
            Vec<Inst*>& known = bases_in[at];
            for (Inst* x : known)
                if (sym ? !x->mem_signed && x->op == sym->op && x->imm == sym->imm : x->mem_signed) return x;
            Inst* d = f_.new_inst(sym ? sym->op : Op::GlobalAddr, Ty::I64);
            if (sym) d->imm = sym->imm;
            else {
                while (mod_.globals[d->imm].tls) ++d->imm;
                d->mem_signed = true;
            }
            bases.push_back({at, d}), known.push_back(d);
            return d;
        };
        constexpr usize own_bases = 1;
        UnorderedMap<Block*, Vec<Pair<Op, i64>>> symbols;
        for (const Use& u : uses) {
            if (u.value) continue;
            auto& s = symbols[u.at];
            if (Pair<Op, i64> k{u.sym->op, u.sym->imm}; s.size() <= own_bases && !contains(s, k)) s.push_back(k);
        }
        Vec<Pair<Inst*, Inst*>> before;
        auto insert = [&](Inst* at, Inst* x) { x->block = at->block, before.push_back({at, x}); };
        auto flush = [&] {
            if (before.empty()) return;
            Block* b = before[0].first->block;
            Vec<Inst*> merged;
            merged.reserve(b->insts.size() + before.size());
            usize k = 0;
            for (Inst* i : b->insts) {
                for (; k < before.size() && before[k].first == i; ++k) merged.push_back(before[k].second);
                merged.push_back(i);
            }
            b->set_insts(std::move(merged));
            before.clear();
        };
        for (const Use& u : uses) {
            Block* b = u.add->block;
            if (!before.empty() && before[0].first->block != b) flush();
            Inst* base;
            bool anchored = !u.value && symbols[u.at].size() > own_bases && only_address(u.add);
            if (!anchored && u.at == b) continue;
            if (anchored) {
                Inst* anchor = base_at(u.at, nullptr);
                base = f_.new_inst(u.sym->op, Ty::I64);
                base->imm = u.sym->imm;
                base->ops = {anchor};
                insert(u.add, base);
            } else {
                base = base_at(u.at, u.sym);
            }
            if (u.disp) {
                Inst* d = f_.new_inst(Op::Add, Ty::I64);
                d->ops = {base, u.disp};
                insert(u.add, d);
                base = d;
            }
            set_operand(u.add, u.op, base);
        }
        flush();
        shared_to_ = f_.next_id;
        for (const Base& x : bases) {
            usize at = x.at->insts.size() - 1;
            if (at && contains(x.at->insts[at]->ops, x.at->insts[at - 1])) --at;
            for (usize k = 0; x.def->mem_signed && k < at; ++k)
                if (Inst* u = x.at->insts[k]; !u->ops.empty() && u->ops[0] == x.def) at = k;
            x.at->insert_at(at, x.def);
        }
        uses_fresh_ = false;
    }

    bool bmi_and(const Inst* i) const {
        for (int k = 0; k < 2; ++k) {
            const Inst* n = i->ops[k];
            if (uses_[n->id].size() != 1) continue;
            if (n->op == Op::Not) return !skip_[n->ops[0]->id];
            bool less_one = n->op == Op::Add && n->ops[1]->is_const(-1);
            if ((less_one || n->op == Op::Neg) && n->ops[0] == i->ops[1 - k]) return true;
        }
        return false;
    }

    void sink_wide_consts() {
        Block* entry = f_.blocks[0];
        bool any = false;
        for (Inst* c : entry->insts) any |= c->op == Op::Const && !fits_i32(c->imm);
        if (!any) return;
        build_uses();
        need_block_freq();
        auto best_above = [&](Block* x) {
            Block* best = x;
            for (; x != entry; x = x->idom)
                if (block_freq(x->idom) < block_freq(best)) best = x->idom;
            return best;
        };
        struct Site {
            Inst* user;
            i32 op;
        };
        struct Group {
            Block* at;
            Vec<Site> sites;
        };
        Vec<Group> groups;
        Vec<Pair<Block*, Inst*>> place;
        for (usize k = 0; k < entry->insts.size(); ++k) {
            Inst* c = entry->insts[k];
            if (c->op != Op::Const || fits_i32(c->imm) || uses_[c->id].empty() || !needs_gpr_register(c)) continue;
            groups.clear();
            bool stay = false;
            auto add = [&](Block* b, Site s) {
                Block* at = best_above(b);
                stay |= at == entry;
                for (Group& g : groups)
                    if (g.at == at) return g.sites.push_back(s);
                groups.push_back({at, {s}});
            };
            Inst* last = nullptr;
            for (Inst* u : uses_[c->id]) {
                if (u == last) continue;
                last = u;
                if (!u->block) stay = true;
                else if (u->op != Op::Phi) add(u->block, {u, -1});
                else
                    for (usize j = 0; j < u->ops.size(); ++j)
                        if (u->ops[j] == c) add(u->block->preds[j], {u, i32(j)});
                if (stay) break;
            }
            if (stay) continue;
            auto merge_to = [&](usize x, usize y) -> Block* {
                Block *a = groups[x].at, *b = groups[y].at;
                if (dom(a, b)) return a;
                if (dom(b, a)) return b;
                Block* d = best_above(nca(a, b));
                return block_freq(d) < block_freq(a) + block_freq(b) ? d : nullptr;
            };
            for (usize i = 0, j = 1; i + 1 < groups.size();) {
                Block* to = merge_to(i, j);
                if (!to) {
                    if (++j == groups.size()) ++i, j = i + 1;
                    continue;
                }
                groups[i].at = to;
                groups[i].sites.insert(groups[i].sites.end(), groups[j].sites.begin(), groups[j].sites.end());
                groups.erase(groups.begin() + j);
                usize p = 0;
                while (p < i && !merge_to(p, i)) ++p;
                if (p < i) j = i, i = p;
                else j = i + 1;
            }
            if (groups[0].at == entry) continue;
            entry->erase_at(k--);
            place.push_back({groups[0].at, c});
            for (usize g = 1; g < groups.size(); ++g) {
                Inst* d = f_.new_inst(Op::Const, c->ty);
                d->imm = c->imm;
                place.push_back({groups[g].at, d});
                for (Site s : groups[g].sites)
                    for (usize j = 0; j < s.user->ops.size(); ++j)
                        if (s.user->ops[j] == c && (s.op < 0 || i32(j) == s.op)) set_operand(s.user, j, d);
            }
        }
        uses_fresh_ = place.empty();
        for (auto [b, c] : place) {
            b->insert_at(b->count_leading(Op::Phi), c);
        }
    }

    bool ymm_load_operand(const Inst* u, const Inst* l) const {
        if (!opt_ || !avx2_ || l->ty != Ty::V256 || l->mem != Ty::V256 || u->op != Op::VOp
            || u->ty != Ty::V256 || skip_[u->id] || u->ops.empty() || u->ops.back() != l)
            return false;
        constexpr i64 y = vop_l256 | vop_d256 | vop_x256 | vop_y256;
        constexpr i64 abs = y | vop_unary | (1 << vop_map_shift);
        if (u->imm >= (abs | 0x1C) && u->imm <= (abs | 0x1E)) return u->ops.size() == 1;
        constexpr i64 sh = y | vop_unary | vop_has_imm | 0x70;
        constexpr i64 imm3a = y | vop_has_imm | (2 << vop_map_shift);
        switch (u->imm & ~(i64{0xFF} << vop_imm_shift)) {
            case sh: case sh | (1 << vop_prefix_shift): case sh | (2 << vop_prefix_shift):
            case imm3a | vop_unary | vop_w:
                return u->ops.size() == 1;
            case imm3a | 0x02: case imm3a | 0x0E: case imm3a | 0x0F:
                return u->ops.size() == 2 && skip_[u->ops[0]->id] != Fold::LoadOperand;
            default: return false;
        }
    }
    void fold_loads() {
        for (Block* b : f_.blocks) {
            ordered_ = b->insts.size() > 128;
            if (ordered_) {
                order_.resize(skip_.size());
                u32 at = 0, writes = 0;
                for (const Inst* i : b->insts) {
                    order_[i->id] = {at++, writes};
                    writes += writes_memory(i);
                }
            }
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* l = b->insts[k];
                if (l->op != Op::Load || skip_[l->id] || uses_[l->id].empty()) continue;
                if (l->ty == Ty::V128 && broadcast128(uses_[l->id][0], l) && uses_[l->id][0]->block == b
                    && no_write_between(b, k, uses_[l->id][0])) {
                    skip_[l->id] = Fold::LoadOperand;
                    continue;
                }
                if (l->ty == Ty::V256 && l->mem == l->ty && vex() && read_by_doubling_moves(l, b, k)) {
                    skip_[l->id] = Fold::LoadOperand;
                    continue;
                }
                if (uses_[l->id].size() != 1) continue;
                if (l->ty == Ty::V128 || l->ty == Ty::V256 || l->ty == Ty::V512) {
                    Inst* u = uses_[l->id][0];
                    if (u->block == b
                        && (vop_mem_operand(u, l) || vec_mem_operand(u, l) || (u->op == Op::VOp && fma_mem_operand(u, l))
                            || pmovx_load(u, l)
                            || (k + 1 < b->insts.size() && b->insts[k + 1] == u && ymm_load_operand(u, l)))
                        && no_write_between(b, k, u))
                        skip_[l->id] = Fold::LoadOperand;
                    continue;
                }
                if (l->ty == Ty::V2F64) {
                    Inst* u = uses_[l->id][0];
                    bool arith = u->op == Op::FAdd || u->op == Op::FSub || u->op == Op::FMul || u->op == Op::FDiv;
                    if (!vex() || !arith || u->block != b || u->ty != Ty::V2F64 || skip_[u->id]
                        || u->ops[0] == u->ops[1])
                        continue;
                    if (u->ops[0] == l && (u->op == Op::FAdd || u->op == Op::FMul)) swap_operands(u);
                    if (u->ops[1] == l && skip_[u->ops[0]->id] != Fold::LoadOperand && no_write_between(b, k, u)) skip_[l->id] = Fold::LoadOperand;
                    continue;
                }
                bool fp = (l->ty == Ty::F64 && l->mem == Ty::F64) || (l->ty == Ty::F32 && l->mem == Ty::F32);
                bool byte = (l->mem == Ty::I8 || l->mem == Ty::I16) && (l->ty == Ty::I32 || l->ty == Ty::I64);
                if (!((l->ty == Ty::I64 && l->mem == Ty::I64) || (l->ty == Ty::I32 && l->mem == Ty::I32) || fp
                      || byte))
                    continue;
                Inst* u = uses_[l->id][0];
                if (u->block != b) continue;
                if (!fp && test_mem_ok(u, l, b, k)) {
                    skip_[l->id] = Fold::LoadOperand;
                    continue;
                }
                bool ok = false;
                Inst* at = is_compare(u->op) && uses_[u->id].size() == 1 ? uses_[u->id][0] : nullptr;
                bool cmp_user = at
                    && (at->op == Op::CondBr
                        || (at->op == Op::Select && at->ops[0] == u && at->block == b && !skip_[at->ops[1]->id]
                            && !skip_[at->ops[2]->id] && no_write_between(b, k, at)));
                bool cmp_here = opt_ && is_compare(u->op) && u->op < Op::FEq && !skip_[u->id] && !carry_fused_[u->id]
                    && !(u->op == Op::Slt && is_zero_const(u->ops[1]));
                if (byte) {
                    PhiPath seen;
                    if (!l->mem_signed && u->op >= Op::Slt && u->op <= Op::Sge
                        && zero_above(u->ops[0] == l ? u->ops[1] : u->ops[0], 31, seen))
                        set_opcode(u, static_cast<Op>(int(u->op) + 4));
                    ok = is_compare(u->op) && u->op < Op::FEq
                        && ((skip_[u->id] == Fold::Fused && !carry_fused_[u->id] && cmp_user) || cmp_here)
                        && byte_compare_ok(u, l);
                    if (!ok && carry_fused_[u->id] && zero_test(u) && u->ops[0] == l)
                        for (ok = true; u->op != Op::Add;) u = uses_[u->id][0];
                } else if (u->ty == Ty::V256 || u->ty == Ty::V128) {
                    ok = u->op == Op::Splat && (u->ty == Ty::V256 || u->imm == splat_low_zero) && u->mem == l->mem
                        && !fp && (u->imm == 0 || u->imm == splat_low_zero);
                    ok |= fp && u->op == Op::Splat && vex() && !u->imm && u->mem == l->mem && u->ty != Ty::V512;
                } else if (fp) {
                    if (u->op >= Op::FEq && u->op <= Op::FGe && skip_[u->id] == Fold::Fused && u->ops[0] != u->ops[1]
                        && uses_[u->id].size() == 1 && uses_[u->id][0]->op == Op::CondBr) {
                        if ((u->op == Op::FEq || u->op == Op::FNe) && u->ops[0] == l) swap_operands(u);
                        Inst* other = u->op == Op::FLt || u->op == Op::FLe ? u->ops[1] : u->ops[0];
                        ok = other != l && skip_[other->id] != Fold::LoadOperand;
                    } else if (u->op == Op::FFma && l->ty == u->ty && !skip_[u->id]) {
                        Inst* other = u->ops[0] == l ? u->ops[1] : u->ops[1] == l ? u->ops[0] : nullptr;
                        ok = std::ranges::count(u->ops, l) == 1 && (!other || skip_[other->id] != Fold::LoadOperand);
                    } else if (opt_ && (u->op == Op::FAdd || u->op == Op::FSub || u->op == Op::FMul || u->op == Op::FDiv)
                        && u->ty == l->ty && !skip_[u->id] && u->ops[0] != u->ops[1]) {
                        if (u->ops[1] == l) ok = skip_[u->ops[0]->id] != Fold::LoadOperand;
                        else if (u->ops[0] == l && (u->op == Op::FAdd || u->op == Op::FMul)
                                 && !(u->ops[1]->op == Op::FConst && skip_[u->ops[1]->id] == Fold::Remat)
                                 && skip_[u->ops[1]->id] != Fold::LoadOperand) {
                            swap_operands(u);
                            ok = true;
                        }
                    }
                } else if (opt_ && u->op == Op::Select && u->ty == l->ty && u->ops[0] != l && u->ops[1] != u->ops[2]
                           && !skip_[(u->ops[1] == l ? u->ops[2] : u->ops[1])->id]
                           && none_of(u->ops[0]->ops, [&](const Inst* o) {
                                  return o->op == Op::Load && uses_[o->id].size() == 1;
                              })) {
                    ok = true;
                } else if (opt_ && is_div(u->op) && u->ops[0] == l && u->ops[1] != l && u->ty == l->ty
                           && !skip_[u->id]) {
                    ok = true;
                } else if (u->op == Op::And && skip_[u->id] == Fold::TestReg && u->ty == l->ty) {
                    Inst* other = u->ops[0] == l ? u->ops[1] : u->ops[0];
                    const Inst* c = uses_[u->id][0];
                    usize left = uses_[c->id].size(), j = k + 1;
                    for (; j < b->insts.size() && left; ++j) {
                        if (contains(uses_[c->id], b->insts[j])) --left;
                        else if (writes_memory(b->insts[j])) break;
                    }
                    ok = skip_[other->id] != Fold::LoadOperand && !left;
                    if (ok) u = b->insts[j - 1];
                } else if (opt_ && (u->op == Op::Add || u->op == Op::Sub || u->op == Op::And || u->op == Op::Or
                            || u->op == Op::Xor || u->op == Op::Mul)
                           && !skip_[u->id] && u->ty == l->ty && u->ops[0] != u->ops[1] && carry_fused_[u->id] != CarryAdd) {
                    if (u->ops[1] == l && skip_[u->ops[0]->id] != Fold::Fused) ok = true;
                    else if (u->ops[0] == l && is_commutative(u->op) && skip_[u->ops[1]->id] != Fold::Fused
                             && !u->ops[1]->is_const()) {
                        swap_operands(u);
                        ok = true;
                    } else if (u->ops[0] == l && u->op == Op::Mul && is_imm32(u->ops[1]) && u->ops[1]->imm != 3
                               && u->ops[1]->imm != 5 && u->ops[1]->imm != 9) {
                        ok = true;
                    } else if (u->ops[0] == l && u->op == Op::And && zext_mask_bytes(u)) {
                        ok = true;
                    }
                } else if (is_carry_arith(u->op) && u->ty == l->ty && u->ops[0] != u->ops[1]
                           && (u->ops.size() < 3 || u->ops[2] != l)) {
                    if (u->op == Op::AddC && u->ops[0] == l && !skip_[u->ops[1]->id]) swap_operands(u);
                    ok = u->ops[1] == l && skip_[u->ops[0]->id] != Fold::LoadOperand;
                } else if ((is_compare(u->op) && u->op < Op::FEq && skip_[u->id] == Fold::Fused && !carry_fused_[u->id]
                            && cmp_user)
                           || cmp_here) {
                    ok = (u->ops[1] == l && !u->ops[0]->is_const() && skip_[u->ops[0]->id] != Fold::TestImm)
                        || (u->ops[0] == l && is_imm32(u->ops[1]));
                    if (!ok && u->ops[0] == l && u->ops[1] != l && !u->ops[1]->is_const()
                        && skip_[u->ops[1]->id] != Fold::TestImm && skip_[u->ops[1]->id] != Fold::LoadOperand) {
                        swap_operands(u);
                        set_opcode(u, swap_cmp(u->op));
                        ok = true;
                    }
                }
                if (ok && no_write_between(b, k, u)) {
                    skip_[l->id] = Fold::LoadOperand;
                    Inst* w = u->op == Op::Splat && uses_[u->id].size() == 1 ? uses_[u->id][0] : nullptr;
                    if (w && pmovx_of(w, u) && w->block == b && no_write_between(b, k, w)) skip_[u->id] = Fold::LoadOperand;
                }
            }
        }
    }
    bool test_reg_user(const Inst* c) const {
        if (skip_[c->id] != Fold::Fused || carry_fused_[c->id]) return false;
        return std::all_of(uses_[c->id].begin(), uses_[c->id].end(), [&](const Inst* u) {
            return (u->op == Op::Select || u->op == Op::CondBr) && u->block == c->block;
        });
    }
    static u64 test_mask(const Inst* a) {
        u64 m = u64(a->ops[1]->imm);
        return a->ty == Ty::I32 ? m & 0xffffffff : m;
    }
    static bool one_byte_mask(u64 m) { return m >> (__builtin_ctzll(m) / 8 * 8) <= 0xff; }
    bool test_mem_ok(Inst* u, Inst* l, Block* b, usize k) const {
        if (u->op != Op::And || u->ops[0] != l || uses_[u->id].size() != 1) return false;
        Inst* c = uses_[u->id][0];
        if (skip_[u->id] == Fold::TestCond) {
            if (c != b->insts.back()) return false;
        } else if (skip_[u->id] != Fold::TestImm || c->block != b || uses_[c->id].size() != 1
                   || uses_[c->id][0] != b->insts.back()) {
            return false;
        }
        u64 m = test_mask(u);
        u32 bits = 8 * ty_size(l->mem);
        if (!m || (bits < 64 && m >> bits) || m > 0xffffffff || (bits == 16 && !one_byte_mask(m))) return false;
        return no_write_between(b, k, b->insts.back());
    }
    static bool writes_memory(const Inst* i) {
        return i->op == Op::Store || i->op == Op::Call || (i->op == Op::Syscall && !plain_load(i)) || i->op == Op::MemCopy
            || (i->op == Op::VMem && !is_prefetch(i));
    }
    [[gnu::always_inline]] static bool calls(const Inst* i) {
        return i->op == Op::Call || (i->op == Op::Syscall && !is_inline_atomic_op(i) && asm_kind(i) != AsmOp::Rdtsc);
    }
    bool pmovx_of(const Inst* w, const Inst* x) const {
        i64 enc = w->imm;
        auto o = u8(enc);
        static constexpr u32 ratio[8] = {2, 4, 8, 2, 4, 2, 1, 1};
        return w->op == Op::VOp && w->ops.size() == 1 && w->ops[0] == x && !skip_[w->id] && x->imm == splat_low_zero
            && (x->mem == Ty::I64 || x->mem == Ty::I32) && ((enc >> vop_map_shift) & 3) == 1
            && !((enc >> vop_prefix_shift) & 3) && (enc & vop_unary)
            && !(enc & (vop_has_imm | vop_ext_form | vop_rev | vop_evex | vop_sse_only | vop_w))
            && ((o >= 0x20 && o <= 0x25) || (o >= 0x30 && o <= 0x35)) && (vex() || (enc & vop_l256))
            && (enc & vop_l256 ? 32u : 16u) / ratio[o & 7] <= ty_size(x->mem);
    }
    bool pmovx_load(const Inst* w, const Inst* l) const {
        i64 enc = w->imm;
        auto o = u8(enc);
        return w->op == Op::VOp && w->ops.size() == 1 && w->ops[0] == l && !skip_[w->id] && l->ty == Ty::V128
            && l->mem == Ty::V128 && ((enc >> vop_map_shift) & 3) == 1 && !((enc >> vop_prefix_shift) & 3)
            && (enc & vop_unary) && (enc & vop_l256)
            && !(enc & (vop_has_imm | vop_ext_form | vop_rev | vop_evex | vop_sse_only | vop_w))
            && (o == 0x20 || o == 0x23 || o == 0x25 || o == 0x30 || o == 0x33 || o == 0x35);
    }
    bool read_by_doubling_moves(const Inst* l, Block* b, usize k) const {
        return std::all_of(uses_[l->id].begin(), uses_[l->id].end(),
                           [&](Inst* u) { return doubles_lanes(u) && u->block == b && no_write_between(b, k, u); });
    }
    bool no_write_between(Block* b, usize k, Inst* u) const {
        if (!ordered_) {
            usize j = k + 1;
            for (; j < b->insts.size() && b->insts[j] != u; ++j)
                if (writes_memory(b->insts[j])) return false;
            return j < b->insts.size();
        }
        auto [at, writes] = order_[u->id];
        const Inst* l = b->insts[k];
        return at > k && at < b->insts.size() && b->insts[at] == u
            && writes == order_[l->id].second + (writes_memory(l) ? 1u : 0u);
    }
    static bool no_write_since(const Block* b, const Inst* l, usize k) {
        for (usize j = k; j-- > 0;) {
            if (b->insts[j] == l) return true;
            if (writes_memory(b->insts[j])) return false;
        }
        return false;
    }
    bool vec_mem_operand(Inst* u, Inst* l) {
        if (l->mem != l->ty || u->ty != l->ty || u->ops.size() != 2 || u->ops[0] == u->ops[1] || skip_[u->id])
            return false;
        if (!vex() && u->ty != Ty::V256) return false;
        Ty lane = u->mem;
        bool comm = false;
        switch (u->op) {
            case Op::Add:
            case Op::And:
            case Op::Or:
            case Op::Xor:
            case Op::Eq: comm = true; [[fallthrough]];
            case Op::Sub:
            case Op::Sgt:
                if (lane != Ty::I8 && lane != Ty::I16 && lane != Ty::I32 && lane != Ty::I64) return false;
                break;
            case Op::FAdd:
            case Op::FMul: comm = true; [[fallthrough]];
            case Op::FSub:
            case Op::FDiv:
                if (lane != Ty::F32 && !(lane == Ty::F64 && u->ty == Ty::V256)) return false;
                break;
            default: return false;
        }
        Inst* other = u->ops[0] == l ? u->ops[1] : u->ops[0];
        if (skip_[other->id] == Fold::LoadOperand) return false;
        if (u->ops[1] == l) return true;
        if (!comm) return false;
        swap_operands(u);
        return true;
    }
    static u8 sse_fp_opcode(Op op) {
        switch (op) {
            case Op::FAdd: return 0x58;
            case Op::FSub: return 0x5C;
            case Op::FMul: return 0x59;
            case Op::FDiv: return 0x5E;
            case Op::FMin: return 0x5D;
            case Op::FMax: return 0x5F;
            default: fatal("internal: unsupported float vector op {}", op_name(op));
        }
    }
    void vex_xy(int map, int pp, u8 op, Reg d, Reg rx, Inst* y, bool l) {
        if (skip_[y->id] == Fold::LoadOperand) {
            at_addr(y->ops[0], STmp, [&](const Mem& m) { a_.vex_rm(map, pp, op, d, rx, m, l); });
        } else {
            a_.vex_rr(map, pp, op, d, rx, get_xmm(y, XS), l);
        }
    }
    bool broadcast128(const Inst* u, const Inst* l) const {
        if (u->op != Op::VOp || u->ops.size() != 2 || u->ops[0] != l || u->ops[1] != l || skip_[u->id]
            || l->mem != l->ty || !vex())
            return false;
        i64 enc = u->imm & ~(vop_vex | 0x10 | 0x20);
        if (enc != (0x08 | (2 << vop_map_shift) | vop_has_imm | vop_l256 | (1 << vop_imm_shift) | vop_d256)) return false;
        return std::all_of(uses_[l->id].begin(), uses_[l->id].end(), [&](const Inst* v) { return v == u; });
    }
    static bool doubles_lanes(const Inst* u) {
        constexpr i64 y = vop_unary | vop_l256 | vop_d256 | vop_x256 | vop_vex;
        i64 enc = u->imm;
        return u->op == Op::VOp
            && (enc == (0x12 | i64{2} << vop_prefix_shift | y) || enc == (0x16 | i64{2} << vop_prefix_shift | y)
                || enc == (0x12 | i64{1} << vop_prefix_shift | y));
    }
    static bool shuffle_mem(i64 enc, Ty ty) {
        if (enc
            & (vop_ext_form | vop_unary | vop_rev | vop_is4 | vop_xmm0 | vop_sse_only | vop_evex | vop_kmask | vop_kdst
               | vop_ksrc | vop_dst_src))
            return false;
        bool y = enc & vop_l256;
        if (!(enc & vop_has_imm))
            return y && ty == Ty::V256 && !((enc >> vop_prefix_shift) & 3)
                && ((enc >> vop_map_shift & 3) == 1 ? u8(enc) == 0x00 || u8(enc) == 0x36
                                                     : u8(enc) == 0x6C || u8(enc) == 0x6D);
        if ((enc >> vop_map_shift & 3) == 0) return u8(enc) == 0xC6 && ty == (y ? Ty::V256 : Ty::V128);
        if ((enc >> vop_map_shift & 3) != 2 || (enc >> vop_prefix_shift) & 3) return false;
        if (u8(enc) == 0x38 || u8(enc) == 0x18) return ty == Ty::V128;
        if (u8(enc) == 0x46 || u8(enc) == 0x06) return ty == Ty::V256;
        return (u8(enc) == 0x02 || u8(enc) == 0x0E || u8(enc) == 0x0F) && ty == (y ? Ty::V256 : Ty::V128);
    }
    bool vop_mem_operand(Inst* u, Inst* l) {
        if (u->op == Op::VToInt)
            return opt_ && vex() && is_ptest(u) && u->ops.size() == 2 && u->ops[1] == l
                && u->ops[0] != l && l->mem == l->ty && u->ops[0]->ty == l->ty
                && (l->ty == Ty::V128 || l->ty == Ty::V256)
                && (!skip_[u->id] || skip_[u->id] == Fold::PTestFlags);
        if (u->op != Op::VOp || u->ops.size() < 2 || l->mem != l->ty || skip_[u->id]) return false;
        i64 enc = u->imm;
        if (vex() && u->ops.size() == 2 && u->ops[0] != u->ops[1] && u->ops[1] == l && shuffle_mem(enc, l->ty))
            return skip_[u->ops[0]->id] != Fold::LoadOperand;
        if (evex_full_mem(short_compare(enc)))
            return u->ops[1] == l && std::ranges::count(u->ops, l) == 1 && skip_[u->ops[0]->id] != Fold::LoadOperand;
        if (u->ops.size() != 2 || u->ops[0] == u->ops[1]) return false;
        if (enc & (vop_has_imm | vop_ext_form | vop_unary | vop_rev | vop_vex | vop_is4 | vop_xmm0 | vop_sse_only
                   | vop_evex | vop_kmask | vop_kdst | vop_ksrc | vop_dst_src))
            return false;
        if (!vex() && !(enc & vop_l256)) return false;
        Inst* other = u->ops[0] == l ? u->ops[1] : u->ops[0];
        if (skip_[other->id] == Fold::LoadOperand) return false;
        if (u->ops[1] == l) return true;
        static const u8 comm[] = {0x74, 0x75, 0x76, 0xDB, 0xEB, 0xEF, 0xDA, 0xDE, 0xEA, 0xEE, 0xFC, 0xFD, 0xFE, 0xD4,
                                  0xD5, 0xE4, 0xE5, 0xF4, 0xF5, 0xE0, 0xE3, 0xEC, 0xED, 0xDC, 0xDD};
        bool c = false;
        if (!((enc >> vop_map_shift) & 3) && (((enc >> vop_prefix_shift) & 3) == 3 || !((enc >> vop_prefix_shift) & 3)))
            for (u8 o : {0x58, 0x59, 0x54, 0x56, 0x57}) c |= u8(enc) == o;
        if (!c && ((enc >> vop_map_shift) & 15)) return false;
        for (u8 o : comm) c |= u8(enc) == o;
        if (!c) return false;
        swap_operands(u);
        return true;
    }
    bool byte_compare_ok(const Inst* c, const Inst* l) const {
        const Inst* o = c->ops[0] == l ? c->ops[1] : c->ops[0];
        if (o == l || c->ops[0]->ty != c->ops[1]->ty) return false;
        bool eq = c->op == Op::Eq || c->op == Op::Ne;
        bool sgn = c->op == Op::Slt || c->op == Op::Sle || c->op == Op::Sgt || c->op == Op::Sge;
        bool word = l->mem == Ty::I16;
        if (o->op == Op::Const) {
            if (l->mem_signed ? o->imm < -128 || o->imm > 127 : o->imm < 0 || o->imm > (word ? 127 : 255))
                return false;
            return eq || sgn == l->mem_signed;
        }
        if (skip_[o->id]) return false;
        if (o->op == Op::Load && o->mem == l->mem && o->mem_signed == l->mem_signed) return eq || sgn == l->mem_signed;
        if (!eq) return false;
        if (l->mem_signed) return o->op == (word ? Op::SExt16 : Op::SExt8);
        PhiPath seen;
        return zero_above(o, word ? 16 : 8, seen);
    }
    struct PhiPath {
        const Inst* phi[6];
        int n = 0;
    };
    static bool zero_above(const Inst* v, u32 bits, PhiPath& seen) {
        switch (v->op) {
            case Op::Const: return u64(v->imm) >> bits == 0;
            case Op::Load: return !v->mem_signed && ty_size(v->mem) * 8 <= bits;
            case Op::ZExt8: return true;
            case Op::ZExt16: return bits >= 16;
            case Op::ZExt:
            case Op::Trunc: return zero_above(v->ops[0], bits, seen);
            case Op::And: {
                if (v->ops[1]->op == Op::Const && u64(v->ops[1]->imm) >> bits == 0) return true;
                int n = seen.n;
                if (zero_above(v->ops[0], bits, seen)) return true;
                seen.n = n;
                return zero_above(v->ops[1], bits, seen);
            }
            case Op::Phi: {
                if (std::find(seen.phi, seen.phi + seen.n, v) != seen.phi + seen.n) return true;
                if (seen.n == 6) return false;
                seen.phi[seen.n++] = v;
                for (const Inst* o : v->ops)
                    if (!zero_above(o, bits, seen)) return false;
                return true;
            }
            default: return false;
        }
    }
    Vec<const Inst*> rmw_flag_cmps_;
    void fold_read_modify_write() {
        rmw_flag_cmps_.clear();
        for (const auto& [sb, sk] : cand_stores_) {
            Block* b = sb;
            usize k = sk;
            Inst* s = b->insts[k];
            if (s->mem == Ty::I8 || s->mem == Ty::I16) {
                fold_narrow_read_modify_write(b, k);
                continue;
            }
            if (s->mem != Ty::I32 && s->mem != Ty::I64) continue;
            Inst* u = s->ops[1];
            if (u->block != b || skip_[u->id] || carry_fused_[u->id] || u->ty != s->mem || !is_alu(u->op))
                continue;
            Inst* flag_cmp = nullptr;
            if (uses_[u->id].size() == 2 && k + 3 == b->insts.size()) {
                Inst* c = b->insts[k + 1];
                Inst* br = b->insts[k + 2];
                if (skip_[c->id] == Fold::Fused && !carry_fused_[c->id] && br->op == Op::CondBr && br->ops[0] == c
                    && (c->op == Op::Slt || c->op == Op::Sge || c->op == Op::Eq || c->op == Op::Ne)
                    && c->ops[0] == u && c->ops[1]->op == Op::Const && c->ops[1]->imm == 0
                    && (uses_[u->id][0] == c || uses_[u->id][1] == c))
                    flag_cmp = c;
            }
            if (uses_[u->id].size() != (flag_cmp ? 2u : 1u)) continue;
            auto is_load = [&](Inst* l) {
                return l->op == Op::Load && l->block == b && l->ops[0] == s->ops[0] && l->mem == s->mem
                    && l->ty == s->mem && !skip_[l->id] && uses_[l->id].size() == 1;
            };
            if (!is_load(u->ops[0]) && is_commutative(u->op) && is_load(u->ops[1]))
                swap_operands(u);
            Inst* l = u->ops[0];
            Inst* x = u->ops[1];
            if (!is_load(l) || x == l || (x->is_const() ? !is_imm32(x) : skip_[x->id] != Fold::None)) continue;
            if (!no_write_since(b, l, k)) continue;
            skip_[l->id] = Fold::Rmw;
            skip_[u->id] = Fold::Rmw;
            if (flag_cmp) rmw_flag_cmps_.push_back(flag_cmp);
        }
    }
    static bool narrow_ext(const Inst* e, Ty mem) {
        return e->op == Op::ZExt16 || e->op == Op::SExt16
            || ((e->op == Op::ZExt8 || e->op == Op::SExt8) && mem == Ty::I8);
    }
    void fold_narrow_read_modify_write(Block* b, usize k) {
        Inst* s = b->insts[k];
        Inst* e = s->ops[1];
        Inst* u = e;
        if (narrow_ext(e, s->mem) && !skip_[e->id] && uses_[e->id].size() == 1) u = e->ops[0];
        if (u->block != b || skip_[u->id] || carry_fused_[u->id] || u->ty != Ty::I32 || !is_alu(u->op)
            || uses_[u->id].size() != 1)
            return;
        auto is_load = [&](Inst* l) {
            return l->op == Op::Load && l->block == b && l->ops[0] == s->ops[0] && l->mem == s->mem && l->ty == Ty::I32
                && !skip_[l->id] && uses_[l->id].size() == 1;
        };
        if (!is_load(u->ops[0]) && is_commutative(u->op) && is_load(u->ops[1])) swap_operands(u);
        Inst* l = u->ops[0];
        Inst* x = u->ops[1];
        if (!is_load(l) || x == l) return;
        if (x->is_const() ? s->mem == Ty::I16 && !fits8(x->imm) : skip_[x->id] != Fold::None) return;
        if (!no_write_since(b, l, k)) return;
        skip_[l->id] = skip_[u->id] = Fold::Rmw;
        if (e != u) skip_[e->id] = Fold::Rmw;
    }
    void fold_tls_addresses() {
        if (!has_tls_ || target_os_windows) return;
        auto only_accesses = [&](auto& self, Inst* a) -> bool {
            for (Inst* u : uses_[a->id]) {
                if (u->ops[0] != a || (u->ops.size() > 1 && u->ops[1] == a)) return false;
                if (u->op == Op::Load || u->op == Op::Store) continue;
                if (u->op == Op::Add && skip_[u->id] == Fold::Address
                    && (!u->ops[1]->is_const() || std::abs(u->ops[1]->imm) < 1 << 24) && self(self, u))
                    continue;
                return false;
            }
            return true;
        };
        for (Inst* i : insts_of(f_))
            if (is_tls_addr(i) && !skip_[i->id] && !uses_[i->id].empty() && only_accesses(only_accesses, i))
                skip_[i->id] = Fold::Remat;
    }
    bool folded_load_uses(Inst* l, Reg r) {
        bool hit = false;
        for_each_use(l, [&](Inst* o) { hit |= held_in(o, r); });
        return hit;
    }
    bool folded_load(Inst* v, MemRef& out) {
        if (skip_[v->id] != Fold::LoadOperand) return false;
        out = mem_of(v->ops[0], GTmp);
        return true;
    }

    static bool has_stack_args(const Inst* call) {
        if (call->ops.size() <= 6) return false;
        int gi = 0, fi = 0;
        for (const Inst* o : call->ops) ++(sse_arg(o->ty) ? fi : gi);
        return gi > 6 || fi > 8;
    }
    void compute_scratch_points() {
        scratch_points_.clear();
        alloc_scratch_.clear();
        const u32 rax = 1u << RAX, rcx = 1u << RCX, rdx = 1u << RDX, r11 = 1u << R11;
        int int_params = 0;
        for (Ty t : f_.params) int_params += !sse_arg(t);
        for (Inst* i : fixed_insts_) {
            if (i->op == Op::Arg) {
                if (int_params < 5) continue;
                scratch_points_.push_back({pos_[i->id], r11});
                alloc_scratch_.push_back({pos_[i->id], -1, r11, 0});
                continue;
            }
            if (skip_[i->id] || is_inline_atomic_op(i)) continue;
            u32 m = 0;
            Pair<i32, RegMask> exempt{-1, 0};
            switch (i->op) {
                case Op::Shl:
                case Op::Shr:
                case Op::Sar:
                case Op::Rotl:
                    if (!(i->ops[1]->op == Op::Const && fits_i32(i->ops[1]->imm)) && !bmi2_shift(i)) {
                        m |= rcx;
                        if (!skip_[i->ops[1]->id] && i->ops[1] != i->ops[0]) exempt = {i->ops[1]->id, rcx};
                    }
                    break;
                case Op::SDiv:
                case Op::UDiv:
                case Op::SRem:
                case Op::URem:
                case Op::MulHS:
                case Op::MulHU:
                    m |= rdx | (skip_[i->ops[1]->id] || i->ops[1]->is_const() ? rcx : 0);
                    if (!uses_[i->id].empty())
                        exempt = {i->id, i->op == Op::SDiv || i->op == Op::UDiv ? rax : rdx};
                    break;
                case Op::Select:
                    if (skip_[i->ops[1]->id] && skip_[i->ops[1]->id] != Fold::LoadOperand) m |= rcx;
                    if (skip_[i->ops[2]->id] && skip_[i->ops[2]->id] != Fold::LoadOperand) m |= rdx;
                    break;
                case Op::Call:
                case Op::Syscall:
                case Op::MemCopy: m |= rcx | rdx | (owns_r11(i) ? r11 : 0); break;
                case Op::Switch: m |= r11; break;
                case Op::VOp:
                    if (i->imm & vop_strcmp) {
                        u32 r = i->ty == Ty::V128 ? 1u << XMM0 : rcx;
                        m |= r | (i->ops.size() == 4 ? rax | rdx : 0);
                        if (!uses_[i->id].empty() && !(i->imm >> vop_str_cc_shift & 31)) exempt = {i->id, r};
                    }
                    break;
                default: break;
            }
            if (owns_rax(i)) m |= rax;
            if (m) {
                scratch_points_.push_back({pos_[i->id], m});
                u32 am = i->op != Op::Call ? m : has_stack_args(i) ? rax | r11 : 0;
                if (am) {
                    alloc_scratch_.push_back({pos_[i->id], exempt.first, am, exempt.second});
                }
                if (Inst* hi = i->op == Op::Call && f_.has_call_hi ? call_hi(i) : nullptr) {
                    u32 r = 1u << second_ret_reg(i, hi);
                    alloc_scratch_.push_back({pos_[i->id] + 1, -1, r, 0});
                    alloc_scratch_.push_back({pos_[hi->id], hi->id, r, r});
                    scratch_points_.push_back({pos_[i->id] + 1, r});
                    scratch_points_.push_back({pos_[hi->id], r});
                }
            }
        }
    }

    static bool fixed_reg_op(Op op) {
#define FTL_FIXED_OPS(b)                                                                                          \
    (b(Op::Arg) | b(Op::Shl) | b(Op::Shr) | b(Op::Sar) | b(Op::Rotl) | b(Op::SDiv) | b(Op::UDiv) | b(Op::SRem)     \
     | b(Op::URem) | b(Op::MulHS) | b(Op::MulHU) | b(Op::Select) | b(Op::Call) | b(Op::Syscall) | b(Op::MemCopy) \
     | b(Op::Switch) | b(Op::VOp))
        return op_in(op, FTL_FIXED_OPS(op_bit_lo), FTL_FIXED_OPS(op_bit_hi));
#undef FTL_FIXED_OPS
    }
    static bool is_two_address(Op op) {
#define FTL_TWO(b) \
    (b(Op::Add) | b(Op::Sub) | b(Op::Mul) | b(Op::And) | b(Op::Or) | b(Op::Xor) | b(Op::Shl) | b(Op::Sar) \
     | b(Op::Shr) | b(Op::Neg) | b(Op::Not) | b(Op::FAdd) | b(Op::FSub) | b(Op::FMul) | b(Op::FDiv) | b(Op::FMin) \
     | b(Op::FMax) | b(Op::Bswap) | b(Op::FNeg) | b(Op::FAbs) | b(Op::VLane) | b(Op::Copy) | b(Op::SExt) \
     | b(Op::ZExt) | b(Op::Trunc) | b(Op::AddC) | b(Op::SubB))
        return op_in(op, FTL_TWO(op_bit_lo), FTL_TWO(op_bit_hi));
#undef FTL_TWO
    }

    void fma_hints(const Inst* i, LiveInterval& iv) const {
        i64 enc = i->imm;
        auto avoid = [&](usize a, usize nv) {
            if (a < nv && !skip_[i->ops[a]->id]) iv.avoid = i->ops[a]->id;
            if (a + 1 < nv && !skip_[i->ops[a + 1]->id]) iv.avoid2 = i->ops[a + 1]->id;
        };
        bool ds = enc & vop_dst_src;
        if ((enc & (vop_evex | vop_kmask | vop_kzero | vop_kdst)) == (vop_evex | vop_kmask)) {
            if (Inst* p = i->ops.back(); !skip_[p->id]) iv.add_hint(p->id, true);
            avoid(ds, i->ops.size() - 2);
        } else if ((enc & (vop_evex | vop_dst_src | vop_kdst)) == (vop_evex | vop_dst_src)) {
            if (!skip_[i->ops[0]->id]) iv.add_hint(i->ops[0]->id, true);
            if (!evex_fma_opcode(enc)) avoid(1, i->ops.size() - ((enc & vop_kmask) != 0));
            else
                for (usize k : {1, 2})
                    if (!skip_[i->ops[k]->id]) iv.add_hint(i->ops[k]->id);
        }
        if (i->ops.size() != 3 || !(i->imm & vop_dst_src) || (i->imm & vop_evex) || !fma3_opcode(i->imm)) return;
        for (int k : {2, 0, 1})
            if (!skip_[i->ops[k]->id]) iv.add_hint(i->ops[k]->id);
    }
    [[gnu::noinline]] void compare_avoids(const Inst* c, LiveInterval& iv) const {
        if (c->op == Op::Select) {
            if (!is_int_compare(c->ops[0]->op) || skip_[c->ops[0]->id] != Fold::Fused
                || c->ops[1]->op != Op::Const || c->ops[2]->op != Op::Const)
                return;
            c = c->ops[0];
        }
        auto reg_value = [&](const Inst* o) -> i32 {
            if (skip_[o->id] == Fold::TestImm || skip_[o->id] == Fold::ShiftCount || skip_[o->id] == Fold::LowBits)
                o = o->ops[0];
            return skip_[o->id] ? -1 : o->id;
        };
        iv.avoid = reg_value(c->ops[0]);
        iv.avoid2 = reg_value(c->ops[1]);
        iv.avoid_soft = true;
    }
    static bool cheap_remat(const Inst* o) {
        return o->op == Op::Const || o->op == Op::FConst;
    }
    static bool takes_imm(const Inst* u, const Inst* c) {
        if (c->op == Op::Const && !fits_i32(c->imm)) return u->block && u->block->loop_depth == 0;
        if (u->op == Op::Select) return u->ops[1] != c && u->ops[2] != c;
        if (u->op == Op::Shl || u->op == Op::Shr || u->op == Op::Sar) return u->ops[0] != c;
        return true;
    }
    RegMask allowed_regs(Ty t, const RegMask* cls) const {
        return t == Ty::V512 ? cls[RegisterFile::Float] | cls[RegisterFile::Wide]
             : is_xmm_ty(t)  ? cls[RegisterFile::Float]
                             : cls[RegisterFile::Int];
    }
    void def_hints(Inst* i, LiveInterval& iv, Block* b, usize k) {
        if (is_two_address(i->op) && !skip_[i->ops[0]->id]) {
            iv.add_hint(i->ops[0]->id);
            LiveInterval& o = intervals_[i->ops[0]->id];
            Inst* y = i->ops.size() == 2 ? i->ops[1] : nullptr;
            if (iv.fixed_hint >= 0 && o.fixed_hint < 0 && uses_[i->ops[0]->id].size() == 1) {
                o.fixed_hint = iv.fixed_hint;
            } else if (iv.fixed_hint >= 0 && y && y != i->ops[0] && is_commutative(i->op) && !skip_[y->id]
                       && uses_[y->id].size() == 1 && intervals_[y->id].fixed_hint < 0) {
                intervals_[y->id].fixed_hint = iv.fixed_hint;
                iv.add_hint(y->id);
            }
            if (y && is_alu(i->op) && (is_imm32(y) || !skip_[y->id])) iv.in_place = i->ops[0]->id;
            if (i->op == Op::Trunc) iv.alias = i->ops[0]->id;
            if (i->op == Op::Mul && i->ty == Ty::I64 && k > 0 && y) {
                const Inst* h = b->insts[k - 1];
                if ((h->op == Op::MulHU || h->op == Op::MulHS) && !skip_[h->id]
                    && ((h->ops[0] == i->ops[0] && h->ops[1] == y)
                        || (h->ops[0] == y && h->ops[1] == i->ops[0])))
                    iv.fixed_hint = RAX, iv.fixed_first = true;
            }
            if (iv.fixed_hint >= 0 && y && (i->ty == Ty::I64 || i->ty == Ty::I32)
                && ((i->op == Op::Add && (is_imm32(y) || !skip_[y->id]))
                    || (i->op == Op::Sub && is_imm32(y) && y->imm != INT32_MIN) || (i->op == Op::Mul && is_imm32(y))
                    || (i->op == Op::Shl && is_imm32(y) && y->imm >= 1 && y->imm <= 3) || bmi2_shift(i)
                    || (i->op == Op::And
                        && (zext_mask_bytes(i) || skip_[y->id] == Fold::AndnNot || skip_[y->id] == Fold::BlsOperand
                            || skip_[y->id] == Fold::BzhiMask))))
                iv.fixed_first = true;
        }
        if ((i->op == Op::Sub || i->op == Op::FSub || i->op == Op::FDiv || i->op == Op::Shl
             || i->op == Op::Shr || i->op == Op::Sar)
            && i->ops.size() == 2 && !skip_[i->ops[1]->id] && i->ops[0] != i->ops[1])
            iv.avoid = i->ops[1]->id;
        if (i->op == Op::SubB && !skip_[i->ops[1]->id] && i->ops[0] != i->ops[1]) {
            iv.avoid = i->ops[1]->id;
        } else if (is_carry_arith(i->op) && b->insts[k + 1]->op == Op::Carry) {
            for (const Inst* u : uses_[b->insts[k + 1]->id])
                if (u->op == Op::Phi && !skip_[u->id]) iv.avoid = u->id, iv.avoid_soft = true;
        }
        if (opt_ && (is_int_compare(i->op) || i->op == Op::Select)) compare_avoids(i, iv);
        if (i->op == Op::VOp) fma_hints(i, iv);
        if (i->op == Op::VMem && i->ops.size() == 4 && i->ty != Ty::None && !skip_[i->ops[2]->id])
            iv.avoid = i->ops[2]->id;
        if (opt_ && i->op == Op::Load && reloadable_ty(i->ty) && i->mem == i->ty)
            vec_loads_.push_back({b, k});
        if (i->op == Op::Select)
            for (int k : {2, 1})
                if (Inst* o = i->ops[k]; !skip_[o->id])
                    iv.add_hint(o->id, o->op == Op::Phi && contains(o->ops, i));
        if (calls(i)) iv.fixed_hint = sse_arg(i->ty) ? XMM0 : RAX;
    }
    void operand_hints(Inst* i) {
        if (i->op == Op::Ret) {
            if (!i->ops.empty() && !skip_[i->ops[0]->id]) {
                LiveInterval& o = intervals_[i->ops[0]->id];
                if (o.fixed_hint < 0) o.fixed_hint = sse_arg(i->ops[0]->ty) ? XMM0 : RAX;
            }
            if (i->ops.size() == 2 && !skip_[i->ops[1]->id]) {
                LiveInterval& o = intervals_[i->ops[1]->id];
                if (o.fixed_hint < 0) o.fixed_hint = second_ret_reg(i->ops[0], i->ops[1]);
            }
        }
        if (i->op == Op::Call) {
            int gi = 0, fi = 0;
            for (Inst* o : i->ops) {
                i32 r = next_arg_reg(sse_arg(o->ty), gi, fi);
                if (r >= 0 && !skip_[o->id] && intervals_[o->id].fixed_hint < 0)
                    intervals_[o->id].fixed_hint = i8(r);
            }
        }
    }
    void arg_hints() {
        for (Inst* i : f_.blocks[0]->insts)
            if (i->op == Op::Arg) {
                i32 r = param_reg_[i->imm];
                if (r >= 0) intervals_[i->id].fixed_hint = i8(r);
            }
    }

    bool needs_fp_register(Inst* c) {
        if (c->fimm == 0.0) return false;
        auto calls = [](const Block* b) {
            return any_of(b->insts, [](const Inst* i) { return i->op == Op::Call; });
        };
        for (Inst* u : uses_[c->id]) {
            auto hot = [&] { return u->block && u->block->loop_depth > 0 && !calls(u->block); };
            if (u->ty == Ty::F64 && (u->op == Op::FAdd || u->op == Op::FSub || u->op == Op::FMul || u->op == Op::FDiv)
                && hot())
                return true;
            if (u->ops.size() == 2
                && (u->op == Op::FAdd || u->op == Op::FMul || ((u->op == Op::FSub || u->op == Op::FDiv) && u->ops[0] == c))
                && hot()) {
                Inst* o = u->ops[u->ops[0] == c ? 1 : 0];
                if (o->op == Op::Load && o->block == u->block && uses_[o->id].size() == 1) return true;
            }
            if (u->op == Op::FAbs && u->ops.size() == 2 && u->ops[1] == c && hot()) return true;
            if (!is_compare(u->op) || u->op < Op::FEq) continue;
            bool swapped = u->op == Op::FLt || u->op == Op::FLe;
            if (u->ops[swapped ? 1 : 0] == c) return true;
        }
        return false;
    }
    bool needs_gpr_register(Inst* c) {
        if (!fits_i32(c->imm)) {
            const Block* seen[8];
            usize n = 0;
            for (Inst* u : uses_[c->id]) {
                if (!u->block || u->op == Op::Store || u->op == Op::Phi) continue;
                for (usize k = 0; k < n; ++k)
                    if (seen[k] == u->block) return true;
                if (n < 8) seen[n++] = u->block;
            }
        }
        for (Inst* u : uses_[c->id]) {
            if (!u->block || u->block->loop_depth == 0) continue;
            if (u->op == Op::Select && (u->ops[1] == c || u->ops[2] == c)) return true;
            if ((u->op == Op::Shl || u->op == Op::Shr || u->op == Op::Sar) && u->ops[0] == c && !u->ops[1]->is_const())
                return true;
            if (!fits_i32(c->imm) && u->op != Op::Store && u->op != Op::Phi) return true;
        }
        return false;
    }
    bool split_condition(Inst* c, Block* b, const Inst* parent) {
        if (parent ? c->op != parent->op : c->op != Op::And && c->op != Op::Or) return false;
        if (c->block != b || skip_[c->id] || uses_[c->id].size() != 1 || c->ty != Ty::I32) return false;
        for (Inst* o : c->ops)
            if (!is_compare(o->op) && !split_condition(o, b, c)) return false;
        return true;
    }
    void mark_split_condition(Inst* c, Block* b) {
        skip_[c->id] = Fold::SplitCond;
        for (Inst* o : c->ops)
            if (o->op == c->op) mark_split_condition(o, b);
            else if (o->block == b && o->op < Op::FEq && uses_[o->id].size() == 1 && !skip_[o->id]) skip_[o->id] = Fold::Fused;
    }
    static bool is_zero_const(Inst* v) { return v->op == Op::Const && v->imm == 0; }
    bool only_select_condition_uses(Inst* i) {
        if (uses_[i->id].empty()) return false;
        for (Inst* u : uses_[i->id])
            if (u->op != Op::Select || u->ops[0] != i || u->ops[1] == i || u->ops[2] == i) return false;
        return true;
    }

    bool indexable(Inst* add) {
        Inst* x = add->ops[0];
        return !(skip_[x->id] == Fold::Address && !disp_const(x->ops[1]));
    }
    bool sym_indexed(const Inst* i) const {
        return i->op == Op::Add && is_sym_imm(i->ops[0]) && !disp_const(i->ops[1]) && i->ops[1] != i->ops[0];
    }
    void unscale_nested_indexes() {
        for (Inst* i : insts_of(f_))
            if (i->op == Op::Add && skip_[i->id] == Fold::Address && !disp_const(i->ops[1])
                && skip_[i->ops[1]->id] == Fold::ScaledIndex && skip_[i->ops[0]->id] == Fold::Address
                && sym_indexed(i->ops[0]) && skip_[i->ops[0]->ops[1]->id] == Fold::ScaledIndex)
                skip_[i->ops[0]->ops[1]->id] = Fold::None;
    }
    static bool disp_const(const Inst* y) { return y->op == Op::Const && fits_i32(y->imm); }
    bool sym_disp(const MemRef& r, i64 k) const {
        usize n = r.pool || r.tls ? 0 : r.local ? f_.local_consts[r.sym].size()
            : r.is_string ? mod_.strings[r.sym].size() + 1 : mod_.globals[r.sym].size;
        return n ? k >= 0 && u64(k) <= n : k > -(1 << 24) && k < (1 << 24);
    }
    [[gnu::noinline]] static bool vmem_address(const Inst* u, const Inst* i) {
        return u->ops[0] == i && (u->ops.size() == 1 || (u->ops.size() < 4 && u->ops[1] != i && u->ops.back() != i));
    }
    bool all_addr_uses(Inst* i) {
        for (Inst* u : uses_[i->id]) {
            if (u->op == Op::Load && u->ops[0] == i) continue;
            if (u->op == Op::Store && u->ops[0] == i && u->ops[1] != i) continue;
            if (u->op == Op::Add && u->ty == Ty::I64 && u->ops[0] == i && u->ops[1] != i
                && (disp_const(u->ops[1]) || (disp_const(i->ops[1]) && i->ops[0]->op != Op::Add) || sym_indexed(i)))
                continue;
            if (is_inline_atomic_op(u) && u->ops[1] == i && std::count(u->ops.begin(), u->ops.end(), i) == 1) continue;
            if (u->op != Op::VMem || !vmem_address(u, i)) return false;
        }
        for (Inst* u : uses_[i->id])
            if (u->op == Op::Add && skip_[u->id] != Fold::Address) return false;
        return true;
    }
    bool scaled_shift(const Inst* y) const {
        return y->ops.size() == 2 && y->ops[1]->op == Op::Const && (y->ty == Ty::I64 || y->ty == Ty::I32)
            && ((y->op == Op::Shl && y->ops[1]->imm >= 1 && y->ops[1]->imm <= 3)
                || (y->op == Op::Mul && (y->ops[1]->imm == 2 || y->ops[1]->imm == 4 || y->ops[1]->imm == 8)));
    }
    bool lea_add_use(const Inst* u, const Inst* y) const {
        if (u->op != Op::Add || u->ty != y->ty || (skip_[u->id] && skip_[u->id] != Fold::LeaAdd) || carry_fused_[u->id]
            || u->ops[0] == u->ops[1])
            return false;
        const Inst* x = u->ops[0] == y ? u->ops[1] : u->ops[0];
        if (x->op == Op::Const && u->ops[1] == x && (u->ty == Ty::I32 || fits_i32(x->imm)) && uses_[y->id].size() == 1
            && y->block == u->block)
            return false;
        return skip_[x->id] == Fold::None || (skip_[x->id] == Fold::Remat && x->op != Op::FConst);
    }
    void fold_scaled_adds() {
#define FTL_SCALED(b)                                                                                              \
    (b(Op::Add) | b(Op::And) | b(Op::SExt) | b(Op::ZExt) | b(Op::Trunc) | b(Op::Bswap) | b(Op::ZExt8) | b(Op::SExt8) \
     | b(Op::ZExt16) | b(Op::SExt16) | b(Op::Shl) | b(Op::Mul) | b(Op::Neg))
        for (Block* b : f_.blocks)
            for (Inst* y : b->insts) {
                if (!op_in(y->op, FTL_SCALED(op_bit_lo), FTL_SCALED(op_bit_hi))) continue;
                if (y->op == Op::Add) {
                    scaled_disp_add(y, b);
                    continue;
                }
                if (y->op == Op::Neg) {
                    auto rotates = [&](const Inst* u) { return u->op == Op::Rotl && u->ops[1] == y && u->ops[0] != y && !skip_[u->id]; };
                    if (!skip_[y->id] && !skip_[y->ops[0]->id] && !uses_[y->id].empty()
                        && std::all_of(uses_[y->id].begin(), uses_[y->id].end(), rotates))
                        skip_[y->id] = Fold::ShiftCount;
                    continue;
                }
                if (y->op == Op::And && (y->ty == Ty::I32 || y->ty == Ty::I64) && y->ops[1]->is_const() && !skip_[y->id]
                    && !skip_[y->ops[0]->id] && !uses_[y->id].empty()) {
                    u64 c = u64(y->ops[1]->imm);
                    auto ext = [&](const Inst* u) {
                        return (((u->op == Op::SExt || u->op == Op::ZExt) && u->ty == Ty::I64)
                                || (u->op == Op::Trunc && y->ty == Ty::I64))
                            && !skip_[u->id] && counts_only(u, c);
                    };
                    if (std::all_of(uses_[y->id].begin(), uses_[y->id].end(),
                                    [&](const Inst* u) { return count_of(u, y, c) || ext(u); })) {
                        for (Inst* u : uses_[y->id])
                            if (u->op == Op::SExt || u->op == Op::ZExt || u->op == Op::Trunc) skip_[u->id] = Fold::ShiftCount;
                        skip_[y->id] = Fold::ShiftCount;
                        continue;
                    }
                }
                if ((y->op == Op::SExt || y->op == Op::ZExt) && y->ty == Ty::I64 && y->ops[0]->ty == Ty::I32
                    && !skip_[y->id] && !skip_[y->ops[0]->id] && !uses_[y->id].empty()) {
                    if (counts_only(y, ~0ull)) skip_[y->id] = Fold::ShiftCount;
                    else if (y->op == Op::ZExt && zero_upper(y->ops[0])
                             && std::all_of(uses_[y->id].begin(), uses_[y->id].end(), [&](const Inst* u) {
                                    if (skip_[u->id] == Fold::ScaledIndex && u->ops[0] == y)
                                        return all_folded_index_uses(u);
                                    if (reads_wide_in_place(u, y)) return true;
                                    return u->op == Op::Add && skip_[u->id] == Fold::Address && u->ops[1] == y
                                        && u->ops[0] != y;
                                }))
                        skip_[y->id] = Fold::LowBits;
                    continue;
                }
                if (y->op == Op::Trunc && y->ty == Ty::I32 && y->ops[0]->ty == Ty::I64 && !skip_[y->id]
                    && !skip_[y->ops[0]->id] && !uses_[y->id].empty()
                    && std::all_of(uses_[y->id].begin(), uses_[y->id].end(), [&](const Inst* u) {
                           return (is_int_compare(u->op) && !carry_fused_[u->id]
                                   && u->ops[0] != u->ops[1])
                               || (u->op == Op::Store && u->ops[1] == y && u->ops[0] != y && ty_size(u->mem) <= 4
                                   && !is_fp(u->mem))
                               || u->op == Op::ZExt;
                       })) {
                    skip_[y->id] = Fold::LowBits;
                    continue;
                }
                if (PhiPath seen; y->op == Op::Bswap && y->ty == Ty::I32 && !skip_[y->id] && !skip_[y->ops[0]->id]
                    && uses_[y->id].size() == 1 && uses_[y->id][0]->op == Op::Shr && uses_[y->id][0]->ops[0] == y
                    && !skip_[uses_[y->id][0]->id] && uses_[y->id][0]->ops[1]->is_const()
                    && uses_[y->id][0]->ops[1]->imm == 16 && zero_upper(y->ops[0])
                    && zero_above(y->ops[0], 16, seen)) {
                    skip_[y->id] = Fold::Rol16Ext;
                    continue;
                }
                if (Inst* o = y->op == Op::ZExt16 && !skip_[y->id] ? y->ops[0] : nullptr;
                    o && o->op == Op::Or && !skip_[o->id] && uses_[o->id].size() == 1 && o->ops[0] != o->ops[1]) {
                    Inst* l = o->ops[0]->op == Op::Shl ? o->ops[0] : o->ops[1];
                    Inst* r = l == o->ops[0] ? o->ops[1] : o->ops[0];
                    auto by8 = [&](const Inst* s) {
                        return !skip_[s->id] && uses_[s->id].size() == 1 && s->ops[1]->op == Op::Const
                            && s->ops[1]->imm == 8 && s->ty == o->ty;
                    };
                    PhiPath seen;
                    if (l->op == Op::Shl && (r->op == Op::Shr || r->op == Op::Sar) && by8(l) && by8(r)
                        && l->ops[0] == r->ops[0] && !skip_[l->ops[0]->id] && zero_upper(l->ops[0])
                        && zero_above(l->ops[0], 16, seen)) {
                        skip_[o->id] = skip_[l->id] = skip_[r->id] = Fold::ByteSwap16;
                        continue;
                    }
                }
                bool byte = y->op == Op::ZExt8 || y->op == Op::SExt8;
                if ((byte || y->op == Op::ZExt16 || y->op == Op::SExt16) && !skip_[y->id] && !skip_[y->ops[0]->id]
                    && !uses_[y->id].empty()
                    && std::all_of(uses_[y->id].begin(), uses_[y->id].end(), [&](const Inst* u) {
                           if (u->op == Op::Store)
                               return u->ops[1] == y && u->ops[0] != y && (u->mem == Ty::I8 || u->mem == Ty::I16)
                                   && narrow_ext(y, u->mem);
                           const Inst* k = u->ops.size() == 2 && u->ops[0] == y ? u->ops[1] : u->ops[0];
                           if ((u->op == Op::Eq || u->op == Op::Ne) && skip_[u->id] == Fold::Fused && k != y
                               && k->op == Op::Load && skip_[k->id] == Fold::LoadOperand
                               && k->mem == (byte ? Ty::I8 : Ty::I16))
                               return true;
                           if (!byte || !is_int_compare(u->op) || carry_fused_[u->id] || u->ops[0] == u->ops[1]
                               || k->op != Op::Const)
                               return false;
                           return y->op == Op::SExt8 ? k->imm >= -128 && k->imm <= 127
                                                     : (u->op == Op::Eq || u->op == Op::Ne || u->op == Op::Ult
                                                        || u->op == Op::Ule || u->op == Op::Ugt || u->op == Op::Uge)
                                   && k->imm >= 0 && k->imm <= 255;
                       })) {
                    skip_[y->id] = Fold::LowBits;
                    continue;
                }
                if (skip_[y->id] || !scaled_shift(y) || uses_[y->id].empty() || skip_[y->ops[0]->id]) continue;
                bool any_reg = false, ok = true;
                for (Inst* u : uses_[y->id]) {
                    if (u->op == Op::Add && skip_[u->id] == Fold::Address && u->ops[1] == y && u->ops[0] != y) continue;
                    if (!lea_add_use(u, y)) {
                        ok = false;
                        break;
                    }
                    any_reg = true;
                }
                if (!ok || !any_reg) continue;
                for (Inst* u : uses_[y->id])
                    if ((!skip_[u->id] || skip_[u->id] == Fold::LeaAdd) && u->ops[0] == y) swap_operands(u);
                skip_[y->id] = Fold::ScaledIndex;
            }
#undef FTL_SCALED
    }
    bool reads_wide_in_place(const Inst* u, const Inst* y) const {
        if (uses_[y->ops[0]->id].size() < 2 || skip_[u->id] || carry_fused_[u->id] || u->ops.size() != 2
            || u->ops[0] == u->ops[1])
            return false;
        if (is_int_compare(u->op)) return true;
        return (u->op == Op::Add || ((u->op == Op::Sub || u->op == Op::And || u->op == Op::Or || u->op == Op::Xor)
                                     && u->ops[1] == y && !u->ops[0]->is_const()))
            && u->ty == Ty::I64;
    }
    static i32 lea_scale(const Inst* m) {
        if (m->op == Op::Shl) return m->ops[1]->imm >= 1 && m->ops[1]->imm <= 3 ? 1 << m->ops[1]->imm : 0;
        i64 k = m->ops[1]->imm;
        return k == 2 || k == 3 || k == 4 || k == 5 || k == 8 || k == 9 ? i32(k) : 0;
    }
    static int zext_mask_bytes(const Inst* a) {
        if (a->op != Op::And || a->ops[1]->op != Op::Const || (a->ty != Ty::I32 && a->ty != Ty::I64)
            || a->ops[0]->is_const())
            return 0;
        u64 m = u64(a->ops[1]->imm);
        if (a->ty == Ty::I32) m &= 0xffffffff;
        return m == 0xff ? 1 : m == 0xffff ? 2 : m == 0xffffffff && a->ty == Ty::I64 ? 4 : 0;
    }
    void scaled_disp_add(Inst* i, const Block* b) {
        if (i->ops[1]->op != Op::Const || (i->ty != Ty::I32 && i->ty != Ty::I64) || skip_[i->id] || carry_fused_[i->id]
            || (i->ty == Ty::I64 && !fits_i32(i->ops[1]->imm)))
            return;
        Inst* m = i->ops[0];
        if ((m->op != Op::Mul && m->op != Op::Shl) || m->ty != i->ty || m->block != b || skip_[m->id]
            || carry_fused_[m->id] || uses_[m->id].size() != 1 || m->ops[1]->op != Op::Const || m->ops[0]->is_const()
            || skip_[m->ops[0]->id] || !lea_scale(m))
            return;
        skip_[m->id] = Fold::LeaScaled;
    }
    static Mem scaled_disp_mem(const Inst* m, Reg rx, i64 disp) {
        i32 s = lea_scale(m);
        i32 d = i32(u32(disp));
        if (s == 2 || s == 3 || s == 5 || s == 9) return Mem{rx, rx, u8(s == 2 ? 1 : s - 1), d};
        return Mem{NoReg, rx, u8(s), d};
    }
    u8 lea_index(Inst*& b) const {
        if (skip_[b->id] != Fold::ScaledIndex) return 1;
        u8 sc = u8(b->op == Op::Mul ? b->ops[1]->imm : 1 << b->ops[1]->imm);
        b = b->ops[0];
        return sc;
    }
    bool all_folded_index_uses(const Inst* y) {
        for (Inst* u : uses_[y->id])
            if (u->op != Op::Add || skip_[u->id] != Fold::Address || u->ops[1] != y || u->ops[0] == y) return false;
        return true;
    }

    bool folded(usize id) const { return skip_[id] != Fold::None; }
    template <class F>
    void for_each_use(Inst* i, F&& fn) {
        for_each_use_by(i, [&](Inst*, Inst* o) { fn(o); });
    }
    template <class F>
    void for_each_use_by(Inst* i, F&& fn) {
        const Inst* flags = i->op == Op::Select && flags_from_prev_[i->id] ? i->ops[0] : nullptr;
        for (Inst* o : i->ops) {
            if (o == flags) continue;
            Fold::Kind s = skip_[o->id];
            if (s == Fold::None) fn(i, o);
            else if (Fold::reads_operands(s)) for_each_use_by(o, fn);
        }
    }
    f32 spill_cost(i32 v) {
        Inst* d = inst_of_[v];
        f32 c = d && d->block && d->op != Op::Phi ? 0.5f * block_freq(d->block) : 0;
        for (Inst* u : uses_[v]) {
            if (!u->block || u->op == Op::Phi) continue;
            bool read_in_place = u->ops.size() == 2 && !is_xmm_ty(u->ty) && u->ops[1] == d && u->ops[0] != d
                       && ((u->op >= Op::Add && u->op <= Op::Xor && !is_div(u->op))
                           || is_int_compare(u->op));
            c += (read_in_place ? 0.5f : 1.0f) * block_freq(u->block);
        }
        return c;
    }
    bool table_target(i32 id) const { return !table_block_.empty() && table_block_[id]; }
    bool table_touch(const Block* b) const { return table_target(b->id) || is_table_root(b); }
    const Block* edge_owner(const Block* p, const Block* s) const {
        return p->succs.size() != 1 || is_table_root(p) ? s : p;
    }
    bool moves_at_entry(const Block* b) const { return b->preds.size() == 1 && edge_owner(b->preds[0], b) == b; }
    void finish_allocation() {
        remat_spilled_consts();
        if (opt_) remat_spilled_loads();
        for (i32 l : loc_)
            if (l >= 0) used_mask_ |= RegMask{1} << l;
        assign_call_saves();
        find_def_slots();
    }
    void store_def_slot(Inst* v) {
        i32 s = def_slot_[v->id], l = loc_[v->id];
        if (s == no_loc || l < 0) return;
        emit_loc_move({s, l, v});
    }

    static bool shared_slots(const Inst* x, const Inst* y) { return x != y && x->call_copy && y->call_copy; }
    bool static_addr(Inst* a, Inst*& base, i64& off) const {
        off = 0;
        while (a->op == Op::Add && skip_[a->id] == Fold::Address && disp_const(a->ops[1])) off += a->ops[1]->imm, a = a->ops[0];
        base = a;
        return a->op == Op::Alloca || (a->op == Op::GlobalAddr && skip_[a->id] && !is_tls_addr(a));
    }
    static bool reloadable_ty(Ty t) { return t == Ty::V128 || t == Ty::V256 || t == Ty::V2F64; }
    bool addr_live_at(Inst* a, i32 p, const Vec<u8>* split) const {
        auto leaf = [&](Inst* v) {
            if (skip_[v->id]) return v->is_const() && skip_[v->id] == Fold::Remat;
            usize u = usize(v->id);
            if (split && (split[0][u] || loc_[u] == no_loc)) return false;
            return ranges_cover(intervals_[u].ranges, p);
        };
        if (a->op == Op::Alloca || ((a->op == Op::GlobalAddr || a->op == Op::StrAddr) && skip_[a->id])) return true;
        if (skip_[a->id] != Fold::Address) return leaf(a);
        Inst* y = a->ops[1];
        if (!addr_live_at(a->ops[0], p, split)) return false;
        if (disp_const(y)) return true;
        return skip_[y->id] == Fold::ScaledIndex ? leaf(y->ops[0]) : leaf(y);
    }
    Block* writers_in_ = nullptr;
    Vec<Inst*> writers_;
    bool reloadable_load(Block* b, usize k, bool static_place, i64 off, Inst* base, const Vec<u8>* split) {
        Inst* l = b->insts[k];
        bool ok = !uses_[l->id].empty();
        for (Inst* u : uses_[l->id])
            ok &= u->block == b && u->op != Op::Phi && !skip_[u->id] && !bmi2_shift(u);
        if (!static_place)
            for (Inst* u : uses_[l->id]) ok = ok && reload_user_ok(u, l);
        if (!ok) return false;
        i64 size = ty_size(l->mem);
        Inst* last = uses_[l->id][0];
        for (Inst* u : uses_[l->id])
            if (pos_[u->id] > pos_[last->id]) last = u;
        auto keeps = [&](Inst* x) {
            if (x->op == Op::Store) {
                Inst* sb;
                i64 so;
                if (!static_place || !static_addr(x->ops[0], sb, so)) return false;
                if (sb == base || (sb->op == Op::GlobalAddr && base->op == Op::GlobalAddr && sb->imm == base->imm))
                    return so + i64(ty_size(x->mem)) <= off || off + size <= so;
                return !shared_slots(sb, base);
            }
            return calls_miss(x, l);
        };
        if (writers_in_ != b) {
            writers_in_ = b, writers_.clear();
            for (Inst* x : b->insts)
                if (writes_memory(x)) writers_.push_back(x);
        }
        auto it = std::ranges::upper_bound(writers_, pos_[l->id], {}, [&](Inst* x) { return pos_[x->id]; });
        for (; it != writers_.end() && pos_[(*it)->id] < pos_[last->id]; ++it)
            if (!keeps(*it)) return false;
        return static_place || addr_live_at(l->ops[0], pos_[last->id], split);
    }
    void remat_spilled_loads() {
        if (n_spills_ == 0) return;
        writers_in_ = nullptr;
        usize n = usize(f_.next_id);
        Vec<u8> split(n, 0);
        for (usize c = n; c < intervals_.size(); ++c) {
            i32 r = intervals_[c].parent;
            while (r >= f_.next_id) r = intervals_[r].parent;
            split[r] = 1;
        }
        Vec<u8> parts(n, 0);
        if (any_split_)
            for (const auto& list : region_children_)
                for (auto& [v, c] : list) parts[v] = 1;
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* l = b->insts[k];
                if (l->op != Op::Load || skip_[l->id] || loc_[l->id] >= 0 || loc_[l->id] == no_loc
                    || (reloadable_ty(l->ty) ? split : parts)[l->id])
                    continue;
                if (l->mem != l->ty
                    || !(l->ty == Ty::I64 || l->ty == Ty::I32 || l->ty == Ty::F64 || l->ty == Ty::F32 || reloadable_ty(l->ty)))
                    continue;
                Inst* base;
                i64 off;
                bool st = static_addr(l->ops[0], base, off);
                if (any_of(uses_[l->id], [&](const Inst* u) {
                        return u->op == Op::Select
                            || (is_div(u->op) || u->op == Op::MulHS || u->op == Op::MulHU)
                                   && u->ops[1] == l;
                    }))
                    continue;
                bool here = std::all_of(uses_[l->id].begin(), uses_[l->id].end(), [&](const Inst* u) { return u->block == b; });
                if ((st || reloadable_ty(l->ty)) && here ? reloadable_load(b, k, st, off, base, &split)
                                                         : !reloadable_ty(l->ty) && reloadable_far(b, k, st))
                    skip_[l->id] = Fold::LoadOperand;
            }
    }
    static Inst* addr_root(Inst* a, i64& off) {
        off = 0;
        while (a->op == Op::Add && a->ops[1]->op == Op::Const) off += a->ops[1]->imm, a = a->ops[0];
        return a;
    }
    i32 child_in(i32 v, Block* b) const {
        if (any_split_)
            for (usize k = block_regions_[b->id].size(); k-- > 0;)
                for (auto& [pv, c] : region_children_[block_regions_[b->id][k]])
                    if (pv == v) return c;
        return v;
    }
    bool addr_in_regs_at(Inst* a, Block* b, i32 p, i64 disp = 0, bool indexed = false) const {
        auto leaf = [&](Inst* v) {
            if (skip_[v->id]) return false;
            usize u = usize(child_in(v->id, b));
            if (loc_[u] < 0) return false;
            return ranges_cover(intervals_[u].ranges, p);
        };
        if (skip_[a->id] != Fold::Address) return fits_i32(disp) && leaf(a);
        Inst* y = a->ops[1];
        if (disp_const(y)) return addr_in_regs_at(a->ops[0], b, p, disp + y->imm, indexed);
        if (indexed || !addr_in_regs_at(a->ops[0], b, p, disp, true)) return false;
        return skip_[y->id] == Fold::ScaledIndex ? leaf(y->ops[0]) : leaf(y);
    }
    bool calls_miss(const Inst* x, const Inst* l) {
        const AliasInfo* ai = x->op == Op::Call && !reloadable_ty(l->ty) ? alias() : nullptr;
        if (!ai) return false;
        i32 c = ai->class_of(l->ops[0]);
        if (ai->escapes(c)) return false;
        if (i64 o; addr_root(l->ops[0], o)->call_copy) return false;
        bool passed = false;
        ai->for_each_passed_class(x, [&](i32 pc) { passed |= pc == c; });
        return !passed;
    }
    const AliasInfo* alias() {
        if (ai_tried_) return ai_.get();
        ai_tried_ = true;
        for (Block* b : f_.blocks)
            if (b->dom_pre < 0) return nullptr;
        Vec<Block*> order = f_.blocks;
        sort(order, [&](Block* a, Block* b) { return a->dom_pre < b->dom_pre; });
        swap(f_.blocks, order);
        ai_ = std::make_unique<AliasInfo>(mod_, f_);
        swap(f_.blocks, order);
        return ai_.get();
    }
    bool store_misses(const Inst* x, Inst* l) {
        i64 xo, lo;
        Inst* xb = addr_root(x->ops[0], xo);
        Inst* lb = addr_root(l->ops[0], lo);
        auto object = [](const Inst* v) { return v->op == Op::Alloca || v->op == Op::GlobalAddr; };
        bool same = xb == lb || (xb->op == Op::GlobalAddr && lb->op == Op::GlobalAddr && xb->imm == lb->imm);
        if (same) return xo + i64(ty_size(x->mem)) <= lo || lo + i64(ty_size(l->mem)) <= xo;
        if (shared_slots(xb, lb)) return false;
        if (object(xb) && object(lb)) return true;
        const AliasInfo* ai = alias();
        if (!ai) return false;
        i32 cx = ai->class_of(x->ops[0]), cl = ai->class_of(l->ops[0]);
        return cx != cl && cl != AliasInfo::unknown_class && (cx != AliasInfo::unknown_class || !ai->escapes(cl));
    }
    Vec<u8> reach_fwd_, reach_use_;
    bool reloadable_far(Block* lb, usize k, bool st) {
        Inst* l = lb->insts[k];
        Vec<Inst*>& reads = far_reads_;
        reads.clear();
        for (Inst* u : uses_[l->id])
            if (skip_[u->id] == Fold::LowBits && u->op == Op::Trunc && !uses_[u->id].empty())
                reads.insert(reads.end(), uses_[u->id].begin(), uses_[u->id].end());
            else reads.push_back(u);
        if (reads.empty()) return false;
        for (Inst* u : reads) {
            Inst* at = u;
            if (skip_[u->id] == Fold::Fused && u->op != Op::Ovf && u != u->block->insts.back()) {
                Inst* br = *(std::ranges::find(u->block->insts, u) + 1);
                if (br->op == Op::CondBr && br->ops[0] == u) at = br;
            }
            if (u->op == Op::Phi || (skip_[u->id] && at == u) || bmi2_shift(u)
                || (!st && !addr_in_regs_at(l->ops[0], u->block, pos_[at->id])))
                return false;
        }
        usize nb = f_.blocks.size();
        if (reach_use_.size() < nb) reach_fwd_.assign(nb, 0), reach_use_.assign(nb, 0);
        Vec<Block*>& back = reach_back_;
        Vec<Block*>& work = reach_work_;
        back.clear();
        for (Inst* u : reads)
            if (!reach_use_[u->block->id]) reach_use_[u->block->id] = 1, back.push_back(u->block);
        for (usize w = 0; w < back.size(); ++w)
            if (back[w] != lb)
                for (Block* p : back[w]->preds)
                    if (!(reach_use_[p->id] & 2)) {
                        if (!reach_use_[p->id]) back.push_back(p);
                        reach_use_[p->id] |= 2;
                    }
        work.clear();
        work.push_back(lb);
        reach_fwd_[lb->id] = 1;
        for (usize w = 0; w < work.size(); ++w)
            for (Block* s : work[w]->succs)
                if (!reach_fwd_[s->id] && reach_use_[s->id]) reach_fwd_[s->id] = 1, work.push_back(s);
        bool ok = reloadable_path(l, lb, k, work);
        for (Block* b : back) reach_use_[b->id] = 0;
        for (Block* b : work) reach_fwd_[b->id] = 0;
        return ok;
    }
    Vec<Block*> reach_back_, reach_work_;
    Vec<Inst*> cand_tests_, cand_adds_;
    Vec<Pair<Block*, usize>> cand_stores_;
    Vec<Inst*> far_reads_;
    bool reloadable_path(Inst* l, Block* lb, usize k, const Vec<Block*>& work) {
        for (Block* b : work) {
            if (!reach_use_[b->id]) continue;
            usize from = b == lb ? k + 1 : 0, to = b->insts.size();
            if (!(reach_use_[b->id] & 2)) {
                i32 last = 0;
                for (Inst* u : far_reads_)
                    if (u->block == b) last = max(last, pos_[u->id]);
                while (to > from && pos_[b->insts[to - 1]->id] >= last) --to;
            }
            for (usize j = from; j < to; ++j) {
                Inst* x = b->insts[j];
                if (x->op == Op::Store ? !store_misses(x, l) : writes_memory(x) && !calls_miss(x, l)) return false;
            }
        }
        return true;
    }
    Vec<Pair<Block*, usize>> vec_loads_;
    void discount_reloadable_loads() {
        for (auto [b, k] : vec_loads_) {
            Inst* l = b->insts[k];
            Inst* base;
            i64 off;
            if (!static_addr(l->ops[0], base, off) && reloadable_load(b, k, false, off, base, nullptr))
                intervals_[l->id].weight *= 0.25f;
        }
    }
    enum RematKind : u8 { RematValue = 1, RematLoopChild = 2 };
    bool remat_wide_const(Inst* c) {
        if (!c->block || !freq_ready_ || uses_[c->id].size() > 2) return false;
        f32 uses = 0;
        for (Inst* u : uses_[c->id]) {
            if (!u->block || u->op == Op::Phi) return false;
            uses += block_freq(u->block);
        }
        return uses < 2 * block_freq(c->block);
    }
    void remat_spilled_consts() {
        remat_.assign(usize(f_.next_id), 0);
        if (!opt_) return;
        for (usize v = 0; v < remat_.size() && n_spills_ > 0; ++v) {
            Inst* i = inst_of_[v];
            if (!i || (i->op != Op::FConst && i->op != Op::VConst && i->op != Op::Const && !shared_base(i)) || skip_[v] || loc_[v] >= 0
                || loc_[v] == no_loc)
                continue;
            if (i->op == Op::Const && !fits_i32(i->imm) && !remat_wide_const(i)) continue;
            if (i->op == Op::VConst
                && any_of(uses_[v], [](Inst* u) { return u->op == Op::Phi; }))
                continue;
            skip_[v] = Fold::Remat;
            remat_[v] = RematValue;
        }
        if (!any_split_) return;
        for (const auto& list : region_children_)
            for (auto& [v, c] : list) {
                usize u = usize(v);
                Inst* i = inst_of_[u];
                if (remat_[u] || loc_[c] >= 0 || loc_[u] < 0 || skip_[u] || !i
                    || (i->op != Op::FConst && i->op != Op::VConst && !(i->op == Op::Const && fits_i32(i->imm)) && !shared_base(i)))
                    continue;
                if (i->op == Op::VConst
                    && any_of(uses_[u], [](Inst* x) { return x->op == Op::Phi; }))
                    continue;
                remat_[u] = RematLoopChild;
            }
    }

    void assign_call_saves() {
        call_saves_.clear();
        first_save_slot_ = n_spills_;
        if (!opt_ || call_positions_.empty()) return;
        const Vec<i32>& c = call_positions_;
        const Vec<Block*>& by_id = f_.blocks;
        for (usize v = 0; v < intervals_.size(); ++v) {
            const LiveInterval& iv = intervals_[v];
            if (!iv.saved || loc_[v] < 0) continue;
            if (call_saves_.empty()) call_saves_.assign(c.size(), {});
            i32 slot = n_spills_++;
            usize root = v;
            while (intervals_[root].parent >= 0) root = usize(intervals_[root].parent);
            Inst* x = root < inst_of_.size() ? inst_of_[root] : nullptr;
            Inst* k = x;
            if (k && !(k->op == Op::FConst && k->ty == Ty::F64)
                && !(k->op == Op::Const && !is_xmm(static_cast<Reg>(loc_[v]))) && !shared_base(k))
                k = nullptr;
            bool no_folded_uses = x && usize(x->id) + 1 < uses_.start.size();
            if (no_folded_uses)
                for (Inst* u : uses_[x->id]) no_folded_uses &= skip_[u->id] == Fold::None;
            usize prev = SIZE_MAX;
            i32 stored_in[8];
            int n_stored = 0;
            for (const LiveRange& r : iv.ranges)
                for (auto it = std::lower_bound(c.begin(), c.end(), r.from); it != c.end() && *it < r.to; ++it) {
                    usize j = usize(it - c.begin());
                    if (prev != SIZE_MAX && prev + 1 == j && no_folded_uses && call_block_[prev] == call_block_[j]
                        && none_of(uses_[x->id], [&](Inst* u) {
                               return pos_[u->id] > c[prev] && pos_[u->id] <= c[j];
                           }))
                        call_saves_[prev].back().no_reload = true;
                    call_saves_[j].push_back({k, slot, i8(loc_[v])});
                    prev = j;
                    if (iv.parent >= 0 || k) continue;
                    i32 bj = call_block_[j];
                    bool under = false, have = false;
                    for (int q = 0; q < n_stored; ++q) {
                        have |= stored_in[q] == bj;
                        under |= stored_in[q] != bj && dom(by_id[stored_in[q]], by_id[bj]);
                    }
                    call_saves_[j].back().dom_saved = under;
                    if (!have && !under && n_stored < 8) stored_in[n_stored++] = bj;
                }
        }
        save_stamp_.assign(usize(n_spills_ - first_save_slot_), 0);
    }

    const Vec<CallSave>* saves_at(Inst* i) const {
        if (call_saves_.empty()) return nullptr;
        auto it = std::lower_bound(call_positions_.begin(), call_positions_.end(), pos_[i->id]);
        if (it == call_positions_.end() || *it != pos_[i->id]) return nullptr;
        const Vec<CallSave>& s = call_saves_[it - call_positions_.begin()];
        return s.empty() ? nullptr : &s;
    }
    static Reg second_ret_reg(const Inst* first, const Inst* second) {
        bool fp = is_fp(first->ty);
        return is_fp(second->ty) ? (fp ? XMM1 : XMM0) : fp ? RAX : RDX;
    }
    Inst* call_hi(Inst* c) const {
        if (!c->callee || !c->callee->reg_ret) return nullptr;
        for (Inst* u : uses_[c->id])
            if (u->op == Op::CallHi) return u;
        return nullptr;
    }

    void save_before_call(Inst* i) {
        if (const Vec<CallSave>* s = saves_at(i))
            for (const CallSave& cs : *s) {
                if (cs.konst || (cs.dom_saved && !wrap_)) continue;
                u32& st = save_stamp_[cs.slot - first_save_slot_];
                if (st == block_stamp_) continue;
                st = block_stamp_;
                reg_store(spill_mem(-1 - cs.slot), static_cast<Reg>(cs.reg));
            }
    }
    void restore_after_call(Inst* i) {
        if (const Vec<CallSave>* s = saves_at(i))
            for (const CallSave& cs : *s) {
                Reg r = static_cast<Reg>(cs.reg);
                if (cs.no_reload) continue;
                if (cs.konst && cs.konst->op == Op::Const) a_.mov_ri(r, cs.konst->imm, cs.konst->ty != Ty::I32);
                else if (cs.konst && shared_base(cs.konst)) load_base(r, cs.konst);
                else if (cs.konst) with_mem(pool_ref(cs.konst), [&](const Mem& m) { a_.movsd_rm(r, m); });
                else reg_load(r, spill_mem(-1 - cs.slot));
            }
    }

    static bool reads_slot_operand(const Inst* i, const Inst* o) {
        if (i->ops.size() != 2 || i->ops[0] == i->ops[1] || is_xmm_ty(i->ops[0]->ty)) return false;
        if (is_int_compare(i->op)) return true;
        return i->ops[1] == o && i->op >= Op::Add && i->op <= Op::Xor && !is_div(i->op);
    }
    void segments_before(Inst* i) {
        for (const SegEvent& e : seg_at_[i->id]) {
            if (e.kind == SegEvent::End) continue;
            slot_of_[e.v] = loc_[e.v];
            if (e.kind == SegEvent::Load) reg_load(static_cast<Reg>(e.reg), spill_mem(slot_of_[e.v]));
            loc_[e.v] = e.reg;
        }
    }
    void segments_after(Inst* i) {
        for (const SegEvent& e : seg_at_[i->id]) {
            if (e.kind == SegEvent::Def) reg_store(spill_mem(home_loc_[e.v]), static_cast<Reg>(e.reg));
            else if (e.kind == SegEvent::End) loc_[e.v] = slot_of_[e.v];
        }
    }

    template <class Local> bool share_call_copies(Vec<Local>& locals) {
        Vec<i32> pos(usize(f_.next_id), 0);
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) pos[b->insts[k]->id] = i32(k);
        struct Span {
            Inst* a;
            Block* b;
            i32 first, last;
        };
        Vec<Span> spans;
        Vec<Inst*> addrs;
        for (const Local& l : locals) {
            if (!l.a->call_copy) continue;
            Span s{l.a, nullptr, INT32_MAX, -1};
            bool ok = true, write = false;
            addrs.assign(1, l.a);
            while (ok && !addrs.empty()) {
                Inst* p = addrs.back();
                addrs.pop_back();
                for (Inst* u : uses_[p->id]) {
                    if (u->op == Op::Add && u->ops.size() == 2 && u->ops[0] == p && u->ops[1]->is_const()) {
                        addrs.push_back(u);
                        continue;
                    }
                    bool w = (u->op == Op::Store || u->op == Op::MemCopy) && u->ops[0] == p && u->ops[1] != p;
                    if (!w && u->op != Op::Call && !(u->op == Op::Load && u->ops[0] == p)
                        && !(u->op == Op::MemCopy && u->ops[1] == p && u->ops[0] != p)) {
                        ok = false;
                        break;
                    }
                    if (s.b && s.b != u->block) {
                        ok = false;
                        break;
                    }
                    s.b = u->block;
                    if (pos[u->id] < s.first) s.first = pos[u->id], write = w;
                    s.last = max(s.last, pos[u->id]);
                }
            }
            if (ok && write) spans.push_back(s);
        }
        if (spans.size() < 2) return false;
        std::stable_sort(spans.begin(), spans.end(), [](const Span& x, const Span& y) {
            return x.b->id != y.b->id ? x.b->id < y.b->id : x.first < y.first;
        });
        struct Slot {
            Inst* first;
            Block* b;
            i32 last;
            i64 size, al;
        };
        Vec<Slot> slots;
        Vec<Pair<Inst*, usize>> slot_of;
        for (const Span& s : spans) {
            i64 size = max<i64>(s.a->imm, 1), al = max<i64>(s.a->align(), 1);
            usize best = slots.size();
            for (usize k = 0; k < slots.size(); ++k) {
                const Slot& t = slots[k];
                if (t.b == s.b && t.last >= s.first) continue;
                if (best == slots.size()) {
                    best = k;
                    continue;
                }
                i64 o = slots[best].size;
                if (bool fits = t.size >= size; fits != (o >= size) ? fits : fits ? t.size < o : t.size > o) best = k;
            }
            if (best == slots.size()) slots.push_back({s.a, s.b, s.last, size, al});
            Slot& t = slots[best];
            if (al > t.al) t.first = s.a;
            t.b = s.b, t.last = s.last, t.size = max(t.size, size), t.al = max(t.al, al);
            slot_of.push_back({s.a, best});
        }
        if (slots.size() == spans.size()) return false;
        for (auto [a, k] : slot_of) {
            if (Inst* f = slots[k].first; a != f) pos[a->id] = INT32_MIN, alloca_off_[a->id] = f->id + 1;
            else pos[a->id] = -1 - i32(k);
        }
        usize n = 0;
        for (Local& l : locals) {
            i32 p = pos[l.a->id];
            if (p == INT32_MIN) continue;
            if (p < 0) l.size = slots[usize(-1 - p)].size;
            locals[n++] = l;
        }
        locals.resize(n);
        return true;
    }

    void layout_frame() {
        for (i8 r : rf_->order[RegisterFile::Int])
            if (rf_->preserved(r) && (used_mask_ >> r & 1)) saved_regs_.push_back(static_cast<Reg>(r));
        i32 n8 = i32(saved_regs_.size()) * 8;
        i32 off = n8;
        if (ssp_) off += 8, canary_off_ = -off;
        alloca_off_.assign(usize(f_.next_id), 0);
        struct Local {
            Inst* a;
            i64 uses, size;
        };
        Vec<Local> locals;
        usize n_copies = 0;
        for (Inst* i : f_.blocks[0]->insts)
            if (i->op == Op::Alloca) locals.push_back({i, 0, max<i64>(i->imm, 1)}), n_copies += i->call_copy;
        bool shared = n_copies > 1 && !f_.calls_setjmp && share_call_copies(locals);
        if (locals.size() > 1) {
            auto uses = [&](const Inst* i) -> i64 {
                usize id = usize(i->id);
                return id + 1 < uses_.start.size() ? i64(uses_[id].size()) : 0;
            };
            for (Local& l : locals) {
                l.uses = uses(l.a);
                for (Inst* u : uses_[l.a->id])
                    if (u->op == Op::Add) l.uses += uses(u);
            }
            auto before = [&](const Local& x, const Local& y) {
                i64 lx = x.uses * y.size, ly = y.uses * x.size;
                return omit_fp_ ? lx < ly : lx > ly;
            };
            if (locals.size() <= 32) {
                for (usize k = 1; k < locals.size(); ++k)
                    for (usize j = k; j > 0 && before(locals[j], locals[j - 1]); --j) swap(locals[j], locals[j - 1]);
            } else {
                stable_sort(locals, before);
            }
            if (ssp_) std::stable_partition(locals.begin(), locals.end(), [](const Local& l) { return l.size > 8; });
        }
        for (const Local& l : locals) {
            i64 al = max<i64>(l.a->align(), 1), bytes = shared && l.a->call_copy ? l.size : l.a->imm;
            if (bytes > INT32_MAX - (i64{1} << 24) - al - off)
                fatal("stack frame of '{}' exceeds 2 GiB", f_.name);
            off = i32((off + bytes + al - 1) / al * al);
            alloca_off_[l.a->id] = -off;
        }
        if (shared) [[unlikely]]
            for (Inst* i : f_.blocks[0]->insts)
                if (i->op == Op::Alloca && alloca_off_[i->id] > 0) alloca_off_[i->id] = alloca_off_[alloca_off_[i->id] - 1];
        if (dbg_ && !f_.debug_vars.empty()) [[unlikely]] {
            out_.dbg->var_off.assign(f_.debug_vars.size(), no_var_off);
            Vec<Pair<const Inst*, u32>> by_slot;
            for (usize k = 0; k < f_.debug_vars.size(); ++k) by_slot.push_back({f_.debug_vars[k].slot, u32(k)});
            sort(by_slot, [](const auto& x, const auto& y) {
                return std::less<const Inst*>()(x.first, y.first);
            });
            for (const Local& l : locals) {
                auto it = std::lower_bound(by_slot.begin(), by_slot.end(), l.a, [](const auto& x, const Inst* a) {
                    return std::less<const Inst*>()(x.first, a);
                });
                for (; it != by_slot.end() && it->first == l.a; ++it) out_.dbg->var_off[it->second] = alloca_off_[l.a->id] - 16;
            }
        }
        i32 vec_bytes = xmm_slot_bytes();
        spill_off_.assign(usize(n_spills_), 0);
        if (n_spills_ > 0) {
            Vec<u8> wide(usize(n_spills_), 0);
            Vec<f32> weight(usize(n_spills_), 0.0F);
            for (usize v = 0; v < intervals_.size() && v < loc_.size(); ++v) {
                i32 l = loc_[v];
                if (l >= 0 || l == no_loc || -1 - l >= n_spills_) continue;
                RegMask a = intervals_[v].allowed;
                usize k = usize(-1 - l);
                weight[k] += intervals_[v].weight;
                if (a == 0 || (a >> XMM0) != 0) wide[k] = 1;
            }
            for (const Vec<CallSave>& saves : call_saves_)
                for (const CallSave& cs : saves) {
                    usize k = usize(cs.slot);
                    weight[k] += 2;
                    if (is_xmm(cs.reg)) wide[k] = 1;
                }
            Vec<i32> order;
            for (i32 k = 0; k < n_spills_; ++k) order.push_back(k);
            stable_sort(order, [&](i32 x, i32 y) {
                f32 wx = weight[x], wy = weight[y];
                return omit_fp_ ? wx < wy : wx > wy;
            });
            for (i32 k : order) {
                off += wide[k] ? vec_bytes : 8;
                off = (off + 7) & ~7;
                spill_off_[k] = -off;
            }
        }
        i32 body = off - n8;
        if (omit_fp_) {
            i32 frame = body > 0 ? ((body + 7) & ~7) + 8 : 0;
            if (has_calls_)
                while ((8 + n8 + frame) % 16) frame += 8;
            frame_size_ = u32(frame);
            rsp_delta_ = n8 + frame - 8;
            return;
        }
        i32 total = (n8 + body + 15) & ~15;
        frame_size_ = u32(total - n8);
    }

    static bool is_xmm_ty(Ty t) { return t == Ty::F64 || t == Ty::F32 || is_vec_ty(t); }
    static bool is_fp(Ty t) { return t == Ty::F64 || t == Ty::F32; }
    static bool sse_arg(Ty t) { return is_fp(t) || t == Ty::V128; }
    static u8 ss_sd(Ty t) { return t == Ty::F32 ? 0xF3 : 0xF2; }
    void load_promoted(const Vec<Pair<i32, i8>>& loads) {
        for (auto& [v, r] : loads) reg_load(static_cast<Reg>(r), spill_mem(home_loc_[v]));
    }
    void reg_load(Reg r, const Mem& m) {
        if (is_xmm(r)) xmm_load(r, m);
        else a_.mov_rm(r, m, true);
    }
    void reg_store(const Mem& m, Reg r) {
        if (is_xmm(r)) xmm_store(m, r);
        else a_.mov_mr(m, r, 8);
    }
    struct KeepStored {
        Asm& a;
        int written;
        bool live = a.code.size() == a.xstored_end;
        ~KeepStored() { if (live && written != a.xstored_reg) a.xstored_end = a.code.size(); }
    };
    bool in_stored_reg(const Mem& m) const { return a_.code.size() == a_.xstored_end && m == a_.xstored; }
    void xmm_load(Reg r, const Mem& m) {
        if (a_.code.size() == a_.xstored_end && m == a_.xstored) {
            if (r != a_.xstored_reg) xmm_copy(r, a_.xstored_reg);
            return;
        }
        KeepStored keep{a_, r};
        if (has_zmm_) a_.vmovdqu64_rm(r, m);
        else if (has_ymm_) a_.vmovdqu_rm(r, m, true);
        else if (has_vec_) a_.movups_rm(r, m);
        else a_.movsd_rm(r, m);
    }
    void xmm_store(const Mem& m, Reg r) {
        if (has_zmm_) a_.vmovdqu64_mr(m, r);
        else if (has_ymm_) a_.vmovdqu_mr(m, r, true);
        else if (has_vec_) a_.movups_mr(m, r);
        else a_.movsd_mr(m, r);
        if (m.base != NoReg) a_.xstored = m, a_.xstored_reg = r, a_.xstored_end = a_.code.size();
    }

    void xmm_copy(Reg d, Reg s) {
        if (has_zmm_ || d >= ZMM16 || s >= ZMM16) a_.vmovdqa64_rr(d, s);
        else if (has_ymm_) a_.vmovaps_rr(d, s, true);
        else a_.movaps_rr(d, s);
    }
    bool vex() const { return avx_ || has_ymm_; }
    void scalar_rr(u8 prefix, u8 op, Reg d, Reg s) {
        if (a_.vex_mode) {
            a_.vex_rr(1, Asm::vex_pp(prefix), op, d, s, s, false);
            return;
        }
        if (d != s) a_.xorpd(d, d);
        a_.sse_rr(prefix, op, d, s);
    }
    bool bmi2_shift(const Inst* i) const {
        return bmi2_ && (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar)
            && (i->ty == Ty::I32 || i->ty == Ty::I64) && !(i->ops[1]->op == Op::Const && fits_i32(i->ops[1]->imm))
            && skip_[i->ops[0]->id] != Fold::LoadOperand
            && skip_[i->ops[1]->id] != Fold::LoadOperand;
    }
    bool low_bits_read(const Inst* v, int bits) const {
        return !any_of(uses_[v->id], [&](const Inst* u) {
            Fold::Kind k = skip_[u->id];
            if (k && k != Fold::TestImm && k != Fold::ShiftCount && k != Fold::LowBits) return true;
            switch (u->op) {
                case Op::And: {
                    if (u->ops[1]->op != Op::Const || u->ops[0] != v) return true;
                    u64 m = u->ty == Ty::I64 ? u64(u->ops[1]->imm) : u32(u->ops[1]->imm);
                    return m >> bits != 0;
                }
                case Op::ZExt8: case Op::SExt8: return bits < 8;
                case Op::ZExt16: case Op::SExt16: return bits < 16;
                case Op::Trunc: return bits < 32;
                case Op::Store: return u->ops[0] == v || is_fp(u->mem) || int(ty_size(u->mem)) * 8 > bits;
                default: return true;
            }
        });
    }
    bool count_of(const Inst* u, const Inst* n, u64 low) const {
        u64 w = u->ty == Ty::I64 ? 63 : 31;
        return (u->op == Op::Shl || u->op == Op::Shr || u->op == Op::Sar) && u->ops[1] == n && u->ops[0] != n
            && (low & w) == w && (skip_[u->id] == Fold::BtShift || (!skip_[u->id] && bmi2_shift(u)));
    }
    bool masked_count(const Inst* c) const {
        if (skip_[c->id] == Fold::ShiftCount && c->op != Op::And) c = c->ops[0];
        return c->op == Op::And && skip_[c->id] == Fold::ShiftCount;
    }
    bool counts_only(const Inst* n, u64 low) const {
        return !uses_[n->id].empty() && std::all_of(uses_[n->id].begin(), uses_[n->id].end(), [&](const Inst* u) {
            return count_of(u, n, low);
        });
    }
    void leave_avx() {
        if (used_mask_ & rf_->mask(RegisterFile::Wide))
            for (i8 r : rf_->order[RegisterFile::Wide])
                if (used_mask_ >> r & 1) a_.evex_rr(1, 1, 0xEF, r, r, r, 0);
        if (has_ymm_ && (avx_ || f_.raises_isa)) a_.vzeroupper();
    }

    Mem frame_mem(i32 disp) const {
        return omit_fp_ ? Mem{RSP, NoReg, 1, disp + rsp_delta_} : Mem{RBP, NoReg, 1, disp};
    }

    Mem spill_mem(i32 l) const { return frame_mem(spill_off_[-1 - l]); }
    bool in_reg(Inst* v) const { return !skip_[v->id] && loc_[v->id] >= 0; }
    bool held_in(Inst* v, Reg r) const { return in_reg(v) && reg_of(v) == r; }
    bool x_copy_clobbers_y(Inst* x, Inst* y, Reg d) const { return held_in(y, d) && !held_in(x, d); }
    Reg reg_of(Inst* v) const { return static_cast<Reg>(loc_[v->id]); }
    bool is_imm32(Inst* v) const { return v->op == Op::Const && fits_i32(v->imm); }
    static constexpr i32 sym_placeholder = INT32_MAX;
    bool is_sym_imm(Inst* v) const {
        return (v->op == Op::GlobalAddr || v->op == Op::StrAddr) && skip_[v->id] == Fold::Remat && !pie_ && !(has_tls_ && is_tls_addr(v));
    }
    void sym_imm_reloc(Inst* v, i64 addend = 0) {
        bool local = v->op == Op::GlobalAddr && v->imm < 0;
        out_.abs.push_back({u32(a_.here() - 4), i32(local ? -1 - v->imm : v->imm), addend,
                            v->op == Op::StrAddr, false, false, local});
    }

    void divide_by_constant(Inst* i, i64 c, bool sign, bool w) {
        bool quot = i->op == Op::SDiv || i->op == Op::UDiv;
        u64 d = w ? u64(c) : u32(c);
        u64 m = 0;
        int sh = 0;
        i64 M = 0;
        if (sign && !w) {
            signed_magic(i32(c), 32, &M, &sh);
            a_.movsxd(RDX, RAX);
            a_.imul_rri(RDX, RDX, i32(M), true);
            a_.shift_i(Shift::Sar, RDX, 32, true);
            if (M < 0) a_.alu_rr(Alu::Add, RDX, RAX, false);
            if (sh) a_.shift_i(Shift::Sar, RDX, u8(sh), false);
            a_.mov_rr(RCX, RAX, false);
            a_.shift_i(Shift::Shr, RCX, 31, false);
            a_.alu_rr(Alu::Add, RDX, RCX, false);
        } else if (sign) {
            signed_magic(c, 64, &M, &sh);
            Reg t = scratch1();
            a_.mov_rr(t, RAX, true);
            a_.mov_ri(RCX, M, true);
            a_.unary(Unary::Imul, RCX, true);
            if (M < 0) a_.alu_rr(Alu::Add, RDX, t, true);
            if (sh) a_.shift_i(Shift::Sar, RDX, u8(sh), true);
            a_.mov_rr(RCX, t, true);
            a_.shift_i(Shift::Shr, RCX, 63, true);
            a_.alu_rr(Alu::Add, RDX, RCX, true);
            if (!quot) a_.mov_rr(RAX, t, true);
        } else if (!w && unsigned_magic32(u32(d), &m, &sh)) {
            a_.mov_rr(RDX, RAX, false);
            a_.mov_ri(RCX, i64(m), true);
            a_.imul_rr(RDX, RCX, true);
            a_.shift_i(Shift::Shr, RDX, u8(sh), true);
        } else {
            bool add = false;
            int pre = 0;
            unsigned_magic64(d, w ? 64 : 32, &m, &sh, &add, &pre);
            if (!w) a_.mov_rr(RAX, RAX, false);
            Reg t = add || !quot ? scratch1() : NoReg;
            if (t != NoReg) a_.mov_rr(t, RAX, true);
            if (pre) a_.shift_i(Shift::Shr, RAX, u8(pre), true);
            a_.mov_ri(RCX, i64(m), true);
            a_.unary(Unary::Mul, RCX, true);
            if (add) {
                a_.mov_rr(RAX, t, true);
                a_.alu_rr(Alu::Sub, RAX, RDX, true);
                a_.shift_i(Shift::Shr, RAX, 1, true);
                a_.alu_rr(Alu::Add, RDX, RAX, true);
            }
            if (sh) a_.shift_i(Shift::Shr, RDX, u8(sh), true);
            if (!quot) a_.mov_rr(RAX, t, true);
        }
        if (quot) return finish(i, RDX);
        a_.imul_rri(RDX, RDX, i32(c), w);
        a_.alu_rr(Alu::Sub, RAX, RDX, w);
        finish(i, RAX);
    }

    Reg sym_base(const MemRef& mr) {
        Reg t = base_tmp(mr.m);
        MemRef b = mr;
        b.m = Mem{NoReg, NoReg, 1, mr.m.disp};
        with_mem(b, [&](const Mem& m) { a_.lea(t, m); });
        return t;
    }
    template <class F>
    [[gnu::noinline]] void with_pie_mem(const MemRef& mr, F&& emit_fn) {
        if (mr.anchored && mr.m.index != NoReg) {
            a_.rip_rel = true, a_.last_abs_disp = a_.stored_end = SIZE_MAX;
            emit_fn(mr.m);
            a_.rip_rel = false, a_.stored_end = SIZE_MAX;
            return out_.abs.push_back({u32(a_.last_abs_disp), mr.sym, mr.m.disp, mr.is_string, false, false, mr.local, false,
                                       false, true});
        }
        if (mr.anchored) {
            MemRef r = mr;
            r.anchored = false, r.m.base = NoReg;
            return with_mem(r, emit_fn);
        }
        Mem m = mr.m;
        if (m.base != NoReg && m.index != NoReg) fatal("internal: a symbol with a base and an index in {}", codegen_fn);
        if (m.base != NoReg) m.index = m.base, m.scale = 1;
        m.base = sym_base(mr), m.disp = 0;
        a_.stored_end = SIZE_MAX;
        emit_fn(m);
        a_.stored_end = SIZE_MAX;
        release_base_tmp();
    }
    template <class F>
    void with_mem(const MemRef& mr, F&& emit_fn) {
        if (pie_ && mr.sym >= 0 && !mr.tls && (mr.m.base != NoReg || mr.m.index != NoReg)) [[unlikely]]
            return with_pie_mem(mr, emit_fn);
        a_.last_abs_disp = SIZE_MAX;
        if (mr.tls) a_.byte(fs_prefix);
        a_.rip_rel = mr.sym >= 0 && !mr.tls;
        if (mr.sym >= 0) a_.stored_end = SIZE_MAX;
        emit_fn(mr.m);
        if (mr.sym >= 0) a_.stored_end = SIZE_MAX;
        bool rel = a_.rip_rel && a_.last_abs_rip;
        a_.rip_rel = false;
        if (mr.sym >= 0) {
            if (a_.last_abs_disp == SIZE_MAX) fatal("internal: relocation site not found");
            i64 tail = rel ? i64(a_.code.size() - a_.last_abs_disp - 4) : 0;
            out_.abs.push_back({u32(a_.last_abs_disp), mr.sym, mr.m.disp - tail, mr.is_string, mr.tls,
                                mr.pool, mr.local, false, rel});
        }
    }
    template <class F>
    void at_addr(Inst* addr, Reg scratch, F&& emit_fn) {
        with_mem(mem_of(addr, scratch), emit_fn);
    }

    MemRef pool_mem(PoolReq::Kind k, u64 bits = 0) {
        MemRef r;
        r.sym = out_.pool_index({k, bits});
        r.pool = true;
        return r;
    }
    MemRef pool_ref(Inst* fc) {
        return pool_mem(fc->ty == Ty::F32 ? PoolReq::F32 : PoolReq::F64, fp_bits(fc->fimm, fc->ty == Ty::F32));
    }
    bool const_select(Inst* i, Inst* c, Inst* tv, Inst* fv, Reg d) {
        bool fused = skip_[c->id] == Fold::Fused && c->op < Op::FEq && uses_[c->id].size() == 1;
        if (!fused && (skip_[c->id] || !is_boolean(c))) return false;
        if (tv->op != Op::Const || fv->op != Op::Const || skip_[tv->id] != Fold::Remat || skip_[fv->id] != Fold::Remat) return false;
        i64 k1 = tv->imm, k0 = fv->imm;
        if (i->ty == Ty::I32) k1 = i32(k1), k0 = i32(k0);
        bool inv = k1 < k0;
        if (inv) swap(k1, k0);
        u64 diff = u64(k1) - u64(k0);
        if (diff == 0 || (diff & (diff - 1)) || !fits_i32(k0) || (k0 != 0 && diff > 8) || diff > (1ull << 30))
            return false;
        if (fused) {
            bool pre_zero = held_in(i, d) && xor_before_compare(c, d);
            if (pre_zero) a_.alu_rr(Alu::Xor, d, d, false);
            Cond cc = emit_compare(c);
            a_.setcc(inv ? invert(cc) : cc, d);
            if (!pre_zero) a_.movzx8(d, d);
        } else {
            move_to(d, c);
            if (inv) a_.alu_ri(Alu::Xor, d, 1, false);
        }
        int n = __builtin_ctzll(diff);
        bool w = i->ty != Ty::I32;
        if (k0 == 0) {
            if (n) a_.shift_i(Shift::Shl, d, u8(n), false);
        } else {
            Mem m = diff == 1 ? Mem{d, NoReg, 1, i32(k0)}
                              : Mem{NoReg, d, u8(diff), i32(k0)};
            a_.lea(d, m, w);
        }
        finish(i, d);
        return true;
    }
    bool fp_const_bits(Inst* v, Ty mem, i64& bits) const {
        if (v->op != Op::FConst || skip_[v->id] != Fold::Remat) return false;
        u64 b = fp_bits(v->fimm, mem == Ty::F32);
        if (mem == Ty::F32) {
            bits = i32(u32(b));
            return true;
        }
        bits = i64(b);
        return fits_i32(bits);
    }
    bool in_memory(Inst* v, MemRef& out) {
        if (folded_load(v, out)) return true;
        if (spilled(v)) {
            out.m = spill_mem(loc_[v->id]);
            out.sym = -1;
            return true;
        }
        if (v->op == Op::FConst && skip_[v->id] == Fold::Remat && v->fimm != 0.0) {
            out = pool_ref(v);
            return true;
        }
        return false;
    }

    void load_base(Reg r, Inst* v) {
        if (!is_anchor(v)) return with_mem(symbol_ref(v), [&](const Mem& m) { a_.lea(r, m); });
        a_.rip_rel = true;
        a_.lea(r, Mem{NoReg, NoReg, 1, 0});
        a_.rip_rel = false;
        out_.abs.push_back({u32(a_.last_abs_disp), -1, 0, false, false, false, false, false, true, true});
    }
    [[gnu::always_inline]] MemRef symbol_ref(Inst* addr) const {
        MemRef r;
        r.local = addr->op == Op::GlobalAddr && addr->imm < 0;
        r.sym = i32(r.local ? -1 - addr->imm : addr->imm);
        r.is_string = addr->op == Op::StrAddr;
        r.tls = has_tls_ && is_tls_addr(addr);
        if (pie_ && skip_[addr->id] == Fold::Anchored && in_reg(addr->ops[0]))
            r.m.base = reg_of(addr->ops[0]), r.anchored = true;
        return r;
    }
    MemRef mem_of(Inst* addr, Reg scratch) {
        MemRef r;
        switch (addr->op) {
            case Op::Alloca: r.m = frame_mem(alloca_off_[addr->id]); return r;
            case Op::GlobalAddr:
            case Op::StrAddr:
                if (skip_[addr->id]) return symbol_ref(addr);
                break;
            default: break;
        }
        if (skip_[addr->id] == Fold::Address) {
            Inst* y = addr->ops[1];
            Inst* x = addr->ops[0];
            if (!disp_const(y) && skip_[x->id] == Fold::Address && sym_indexed(x)) {
                MemRef b = mem_of(x->ops[0], scratch);
                Inst* xi = x->ops[1];
                Inst* yi = y;
                if (skip_[xi->id] == Fold::ScaledIndex) swap(xi, yi);
                u8 scale = lea_index(yi);
                b.m.base = in_reg(xi) ? reg_of(xi) : get_gpr(xi, scratch);
                b.m.index = in_reg(yi) ? reg_of(yi) : get_gpr(yi, fast_tmp_ != NoReg ? fast_gpr_ : gpr_tmp());
                b.m.scale = scale;
                return b;
            }
            if (disp_const(y) && skip_[x->id] == Fold::ScaledIndex) {
                u8 scale = lea_index(x);
                r.m = Mem{NoReg, in_reg(x) ? reg_of(x) : get_gpr(x, scratch), scale, i32(y->imm)};
                return r;
            }
            MemRef b = mem_of(addr->ops[0], scratch);
            if (disp_const(y)) {
                if (fits_i32(b.m.disp + y->imm) && (b.sym < 0 || sym_disp(b, b.m.disp + y->imm))) {
                    b.m.disp += i32(y->imm);
                    return b;
                }
                b.m = Mem{materialize_addr(b, scratch), NoReg, 1, i32(y->imm)};
                b.sym = -1, b.anchored = false;
                return b;
            }
            Inst* idx = y;
            u8 scale = lea_index(idx);
            if (skip_[idx->id] == Fold::LowBits) idx = idx->ops[0];
            b.m.index = in_reg(idx) ? reg_of(idx) : get_gpr(idx, fast_tmp_ != NoReg ? fast_gpr_ : gpr_tmp());
            b.m.scale = scale;
            return b;
        }
        r.m = Mem{get_gpr(addr, scratch), NoReg, 1, 0};
        return r;
    }

    Reg materialize_addr(const MemRef& b, Reg scratch) {
        scratch = resolve_tmp(scratch);
        with_mem(b, [&](const Mem& m) { a_.lea(scratch, m); });
        return scratch;
    }

    Reg get_gpr(Inst* v, Reg scratch) {
        if (in_reg(v)) return reg_of(v);
        if (skip_[v->id] == Fold::ShiftCount || skip_[v->id] == Fold::LowBits)
            return get_gpr(v->ops[0], scratch);
        scratch = resolve_tmp(scratch);
        move_to(scratch, v);
        return scratch;
    }
    Reg get_xmm(Inst* v, Reg scratch) {
#ifdef FTL_CHECKED
        if (in_reg(v) && !is_xmm(reg_of(v))) fatal("internal: %s %%%d: an xmm operand in a general register", f_.name.c_str(), v->id);
#endif
        if (in_reg(v)) return reg_of(v);
        if (skip_[v->id] == Fold::LowBits) return get_xmm(v->ops[0], scratch);
        if (scratch == XTmp) scratch = xmm_tmp();
        else if (scratch == XS) scratch = xs();
        move_to(scratch, v);
        return scratch;
    }

    void move_to(Reg r, Inst* v) {
        bool w = v->ty != Ty::I32;
        if (skip_[v->id] == Fold::ShiftCount || skip_[v->id] == Fold::LowBits) return move_to(r, v->ops[0]);
        if (is_xmm(r) && folds_to_gpr(v)) {
            Reg t = scratch1();
            move_to(t, v);
            a_.movq_xr(r, t);
            return;
        }
        switch (skip_[v->id]) {
            case Fold::Remat:
                switch (v->op) {
                    case Op::Const:
                        if (is_xmm(r)) {
                            Reg t = scratch1();
                            a_.mov_ri(t, v->imm, true);
                            a_.movq_xr(r, t);
                        } else if (v->imm == 0 && keep_flags_) {
                            a_.mov_r_i32(r, 0);
                        } else {
                            a_.mov_ri(r, v->imm, w);
                        }
                        return;
                    case Op::FConst: {
                        u64 bits = fp_bits(v->fimm, v->ty == Ty::F32);
                        if (bits == 0 && is_xmm(r)) {
                            a_.xorpd(r, r);
                        } else if (is_xmm(r)) {
                            MemRef mr = pool_ref(v);
                            with_mem(mr, [&](const Mem& m) { a_.movsd_rm(r, m); });
                        } else {
                            bits == 0 && keep_flags_ ? a_.mov_r_i32(r, 0) : a_.mov_ri(r, i64(bits), true);
                        }
                        return;
                    }
                    case Op::Alloca: a_.lea(r, frame_mem(alloca_off_[v->id])); return;
                    case Op::VConst: vconst_into(r, v); return;
                    case Op::GlobalAddr:
                    case Op::StrAddr: {
                        if (is_sym_imm(v)) {
                            a_.mov_r_i32(r, u32(sym_placeholder));
                            sym_imm_reloc(v);
                            return;
                        }
                        load_base(r, v);
                        return;
                    }
                    default: break;
                }
                break;
            case Fold::Anchored:
            case Fold::Address: {
                at_addr(v, r, [&](const Mem& m) { a_.lea(r, m); });
                return;
            }
            case Fold::LeaAdd: {
                Inst* b = v->ops[1];
                u8 sc = lea_index(b);
                Reg ra = get_gpr(v->ops[0], r);
                Reg rb = get_gpr(b, is_scratch1(ra) ? GTmp : STmp);
                a_.lea(r, Mem{ra, rb, sc, 0}, w);
                return;
            }
            case Fold::LeaScaled: {
                Mem m = scaled_disp_mem(v, get_gpr(v->ops[0], r), 0);
                a_.lea(r, m, w);
                return;
            }
            case Fold::Fused: fatal("internal: fused compare used as value (%%%d %s) in %s", v->id, op_name(v->op), codegen_fn);
            case Fold::MulHiExt: {
                Reg s = get_gpr(v->ops[0], r);
                if (v->op == Op::ZExt) a_.mov_rr(r, s, false);
                else a_.movsxd(r, s);
                return;
            }
            case Fold::LoadOperand: {
                if (is_xmm(r)) {
                    MemRef mr = mem_of(v->ops[0], STmp);
                    if (v->ty == Ty::V256 || (v->ty == Ty::V128 && vex())) {
                        with_mem(mr, [&](const Mem& m) { a_.vmovdqu_rm(r, m, v->ty == Ty::V256); });
                        return;
                    }
                    if (v->ty == Ty::V2F64 || v->ty == Ty::V128) {
                        with_mem(mr, [&](const Mem& m) { a_.movups_rm(r, m); });
                        return;
                    }
                    with_mem(mr, [&](const Mem& m) { a_.sse_rm(ss_sd(v->mem), 0x10, r, m); });
                    return;
                }
                Reg base_scratch = folded_load_uses(v, r) ? (is_scratch1(r) ? GTmp : STmp) : r;
                at_addr(v->ops[0], base_scratch, [&](const Mem& m) {
                    a_.load_ext(r, m, int(ty_size(v->mem)), v->mem_signed, w);
                });
                return;
            }
            default: break;
        }
        i32 l = loc_[v->id];
        if (l == no_loc) fatal("internal: value %d has no location (%s) in %s", v->id, op_name(v->op), codegen_fn);
        if (l >= 0) {
            Reg s = static_cast<Reg>(l);
            if (is_xmm(r) && is_xmm(s)) xmm_copy(r, s);
            else if (is_xmm(r)) a_.movq_xr(r, s);
            else if (is_xmm(s)) a_.movq_rx(r, s);
            else a_.mov_rr(r, s, true);
        } else {
            if (is_xmm(r)) xmm_load(r, spill_mem(l));
            else a_.mov_rm(r, spill_mem(l), w);
        }
    }

    bool folds_to_gpr(const Inst* v) const {
        switch (skip_[v->id]) {
            case Fold::Remat:
                return v->op == Op::Alloca || v->op == Op::GlobalAddr || v->op == Op::StrAddr;
            case Fold::Address:
            case Fold::LeaAdd:
            case Fold::LeaScaled:
            case Fold::MulHiExt: return true;
            default: return false;
        }
    }
    [[gnu::always_inline]] Reg dest(Inst* i, Reg scratch) { return in_reg(i) ? reg_of(i) : resolve_tmp(scratch); }
    Reg dest_or_dying(Inst* i, Inst* x) {
        if (in_reg(i) || !opt_ || loc_[i->id] == no_loc || tmp_xs_ != NoReg || skip_[x->id] || !in_reg(x))
            return dest(i, XS);
        build_occupancy();
        i32 p = pos_[i->id];
        return tmp_xs_ = reg_free_in(reg_of(x), p, p + 2) ? reg_of(x) : xs();
    }
    void dest_in_dying_operand(Inst* i, bool fixed = false) {
        if (!opt_ || loc_[i->id] == no_loc || tmp1_gpr_ != NoReg || i->ops.size() != 2) return;
        if (i->ty != Ty::I32 && i->ty != Ty::I64) return;
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        if (in_reg(i) && !held_in(y, reg_of(i))) return;
        if (x == y || skip_[x->id] || !in_reg(x) || is_xmm(reg_of(x))) return;
        if (!(is_imm32(y) || (!skip_[y->id] && (in_reg(y) || spilled(y))))) return;
        if (held_in(y, reg_of(x))) return;
        Reg r = reg_of(x);
        if ((!fixed && (r == RCX || r == RDX || r == RAX)) || (cur_inst_ && owns_r11(cur_inst_) && r == R11)) return;
        build_occupancy();
        i32 p = pos_[i->id];
        if (!reg_free_in(r, p, p + 2)) return;
        tmp1_gpr_ = r;
    }
    void finish(Inst* i, Reg computed) {
        i32 l = loc_[i->id];
        if (l == no_loc) return;
        if (l >= 0) {
            Reg d = static_cast<Reg>(l);
            if (d == computed) return;
            if (is_xmm(d)) xmm_copy(d, computed);
            else a_.mov_rr(d, computed, true);
        } else {
            if (is_xmm(computed)) xmm_store(spill_mem(l), computed);
            else a_.mov_mr(spill_mem(l), computed, 8);
        }
    }

    void emit() {
        out_.entry = a_.pos();
        Vec<usize> to_prologue = wrap_ ? Vec<usize>{} : emit_fast_exit();
        for (usize at : to_prologue) pos_fix_.push_back({at, a_.pos()});
        framed_ = !wrap_;
        FTL_CK(ck_setjmp_slots());
        if (!wrap_) prologue();
        block_pos_.assign(f_.blocks.size(), 0);
        placed_.assign(f_.blocks.size(), 0);
        compute_jump_targets();
        emit_args();
        Vec<Block*> emitted;
        for (Block* b : f_.blocks)
            if (jump_target_[b->id] == b) emitted.push_back(b);
        if (opt_) place_back_edge_moves(emitted);
        for (usize bi = 0; bi < emitted.size(); ++bi) {
            Block* b = emitted[bi];
            bool fallthrough_only = bi > 0 && b->preds.size() == 1 && b->preds[0] == emitted[bi - 1];
            block_pos_[b->id] = fallthrough_only ? a_.code.size() : a_.pos();
            placed_[b->id] = 1;
            if (dbg_) [[unlikely]]
                cfi_frame(wrap_ ? !wrap_roots_[b->id] && (framed_blocks_[b->id] || restore_at_[b->id]) : true);
            bool carry = carry_in(b);
            if (carry) hold_flags(true);
            if (wrap_) {
                framed_ = framed_blocks_[b->id] != 0;
                if (wrap_roots_[b->id]) prologue();
                if (!framed_ && restore_at_[b->id]) restore();
            }
            k1_val_ = nullptr;
            if (b == f_.blocks[0]) load_pinned_masks();
            zf_val_ = nullptr;
            of_val_ = nullptr;
            ++block_stamp_;
            Block* next = bi + 1 < emitted.size() ? emitted[bi + 1] : nullptr;
            BlockCode rec;
            rec.start = a_.pos();
            rec.jf_begin = u32(jump_fix_.size());
            rec.abs_begin = u32(out_.abs.size());
            rec.call_begin = u32(out_.calls.size());
            u32 term_jf = UINT32_MAX;
            dup_in_block_ = false;
            if (any_split_) {
                for (i32 sl : block_regions_[b->id])
                    for (auto& [v, c] : region_children_[sl]) {
                        loc_[v] = loc_[c];
                        if (remat_[v])
                            skip_[v] = loc_[c] < 0 ? Fold::Remat : Fold::None;
                    }
                if (moves_at_entry(b)) emit_edge_moves(b->preds[0], b);
            }
            bool loop_segs = !block_segs_.empty() && !block_segs_[b->id].empty();
            if (loop_segs)
                for (auto& [v, r] : block_segs_[b->id]) {
                    loop_slot_[v] = loc_[v];
                    loc_[v] = r;
                }
            if (!entry_loads_.empty()) load_promoted(entry_loads_[b->id]);
            if (any_def_slot_)
                for (Inst* i : b->insts) {
                    if (i->op == Op::Arg || i->op == Op::Phi) store_def_slot(i);
                    else if (b != f_.blocks[0]) break;
                }
            if (carry) hold_flags(false);
            const bool plain = !opt_ && !dbg_ && seg_at_.empty() && !any_def_slot_;
            for (Inst* i : b->insts) {
                if (skip_[i->id] || i->op == Op::Arg || i->op == Op::Phi) continue;
                if (plain && (i->op == Op::Load || i->op == Op::Store) && frame_access(i)) {
                    prev_inst_ = i;
                    continue;
                }
                bool br = i->op == Op::Br;
                bool pass = flags_pass_ && flag_pass_[i->id];
                if (pass) hold_flags(true);
                if (br) {
                    if (jumped(prev_inst_, b)) {
                        FTL_CK(ck_resolved_.push_back(ck_edge_key(b, b->succs[0])));
                        continue;
                    }
                    if (!pre_loads_.empty()) load_promoted(pre_loads_[b->id]);
                    emit_edge_moves(b, b->succs[0]);
                    if (wrap_ && framed_ && restore_at_[b->id]) restore(), framed_ = false;
                }
                bool term = i == b->insts.back();
                if (term) term_jf = u32(jump_fix_.size()), table_jmp_end_ = 0;
                in_terminator_ = term && opt_;
                if (dbg_) [[unlikely]] note_line(i);
                bool segs = !seg_at_.empty() && !seg_at_[i->id].empty();
                if (segs) in_terminator_ = false, segments_before(i);
                if (Block* t = br && wrap_ && !framed_ && restore_at_[b->id] ? jump_target_[b->succs[0]->id] : nullptr;
                    t && t != next && t->insts.size() == 1 && t->insts[0]->op == Op::Ret && !framed_blocks_[t->id]
                    && (!any_split_ || block_regions_[t->id] == block_regions_[b->id]))
                    inst(t->insts[0], next);
                else
                    inst(i, next);
                in_terminator_ = false;
                if (any_def_slot_ && def_slot_[i->id] != no_loc) store_def_slot(i);
                if (segs) segments_after(i);
                if (pass) hold_flags(false);
            }
            if (opt_) record_block_code(b, next, rec, term_jf);
            if (loop_segs)
                for (auto& [v, r] : block_segs_[b->id]) loc_[v] = loop_slot_[v];
            if (any_split_)
                for (i32 sl : block_regions_[b->id])
                    for (auto& [v, c] : region_children_[sl]) {
                        loc_[v] = split_home_[v];
                        if (u8 r = remat_[v])
                            skip_[v] = r == RematValue ? Fold::Remat : Fold::None;
                    }
        }
        FTL_CK(ck_edges());
        if (opt_) {
            relax_branches(emitted);
            return;
        }
        for (auto& [at, blk] : jump_fix_)
            a_.patch32(at, u32(i64(block_pos_[blk->id]) - i64(at + 4)));
        for (auto [at, to] : pos_fix_) a_.patch32(at, u32(i64(to) - i64(at + 4)));
        for (const TableFix& tf : table_fix_) {
            i64 to = i64(block_pos_[jump_target_[tf.target->id]->id]);
            if (pie_) a_.patch64(tf.at, u64(to - i64(tf.base)));
            else out_.abs.push_back({u32(tf.at), -1, to, false, false, false, false, true});
        }
    }

    Vec<Pair<usize, usize>> pos_fix_;
    Vec<Pair<usize, usize>> table_pads_;

    void relax_branches(const Vec<Block*>& emitted) {
        Vec<usize> label;
        label.reserve(pos_fix_.size() + emitted.size());
        Vec<u32> label_of(f_.blocks.size(), 0);
        for (auto& pf : pos_fix_) label.push_back(pf.second);
        for (Block* b : emitted) label_of[b->id] = u32(label.size()), label.push_back(block_pos_[b->id]);
        Vec<u32> pos_label(pos_fix_.size());
        for (usize k = 0; k < pos_label.size(); ++k) pos_label[k] = u32(k);
        if (!std::is_sorted(label.begin(), label.end())) {
            Vec<u32> order(label.size()), rank(label.size());
            for (usize k = 0; k < order.size(); ++k) order[k] = u32(k);
            stable_sort(order, [&](u32 x, u32 y) { return label[x] < label[y]; });
            Vec<usize> sorted(label.size());
            for (usize k = 0; k < order.size(); ++k) rank[order[k]] = u32(k), sorted[k] = label[order[k]];
            label = std::move(sorted);
            for (u32& l : pos_label) l = rank[l];
            for (Block* b : emitted) label_of[b->id] = rank[label_of[b->id]];
        }
        struct Event {
            usize at, end;
            u32 label;
            bool pad;
            bool loop_pad = false;
            bool is_long = false;
            u32 grow = 0;
            usize new_at = 0;
            i64 removed_after = 0;
        };
        Vec<Event> ev;
        ev.reserve(jump_fix_.size() + pos_fix_.size() + table_pads_.size());
        auto add_branch = [&](usize disp_at, u32 target) {
            usize at = disp_at - (a_.code[disp_at - 1] == 0xE9 ? 1 : 2);
            ev.push_back({at, disp_at + 4, target, false});
        };
        usize pads = 0;
        auto add_pads = [&](usize until) {
            for (; pads < table_pads_.size() && table_pads_[pads].first < until; ++pads)
                ev.push_back({table_pads_[pads].first, table_pads_[pads].second, 0, true});
        };
        for (usize k = 0; k < pos_fix_.size(); ++k) add_branch(pos_fix_[k].first, pos_label[k]);
        for (auto& [at, blk] : jump_fix_) add_pads(at), add_branch(at, label_of[jump_target_[blk->id]->id]);
        add_pads(SIZE_MAX);
        struct Loop {
            u32 head, end;
            bool hot = false;
        };
        Vec<Loop> loops;
        Vec<i32> at(f_.blocks.size(), -1);
        for (usize k = 0; k < emitted.size(); ++k) at[emitted[k]->id] = i32(k);
        const bool aligns = !mod_.optimize_size && !(f_.attrs & FnAttr::Cold);
        for (usize li = 0; li < emitted.size() && loops.size() < 16 && aligns; ++li)
            for (Block* s : emitted[li]->succs) {
                Block* h = jump_target_[s->id];
                i32 hi = at[h->id];
                if (hi < 0 || usize(hi) > li || h->loop_depth == 0) continue;
                bool inner = true;
                for (usize k = usize(hi); k <= li && inner; ++k)
                    inner = emitted[k]->loop_depth == h->loop_depth;
                if (f_.profiled && copied_dispatch(h)) break;
                if (!inner || (!loops.empty() && label_of[h->id] <= loops.back().head)) continue;
                loops.push_back({label_of[h->id], li + 1 < emitted.size() ? label_of[emitted[li + 1]->id] : UINT32_MAX,
                                 f_.profiled && h->count / 16 >= max<u64>(f_.blocks[0]->count, 1)});
                break;
            }
        for (usize k = 0; k < loops.size(); ++k)
            ev.push_back({label[loops[k].head], label[loops[k].head], u32(k), true, true});
        auto by_at = [](const Event& x, const Event& y) { return x.at < y.at || (x.at == y.at && x.loop_pad && !y.loop_pad); };
        if (!std::is_sorted(ev.begin(), ev.end(), by_at)) stable_sort(ev, by_at);
        usize n = ev.size(), nl = label.size(), new_size = 0;
        Vec<usize> new_label(nl);
        auto layout = [&] {
            i64 removed = 0;
            usize l = 0;
            for (Event& e : ev) {
                for (; l < nl && (label[l] < e.at || (label[l] == e.at && !e.loop_pad)); ++l)
                    new_label[l] = label[l] - usize(removed);
                e.new_at = e.at - usize(removed);
                if (e.loop_pad) removed -= e.grow;
                else if (e.pad) removed += i64(e.end - e.at) - i64((8 - e.new_at % 8) % 8);
                else if (!e.is_long) removed += i64(e.end - e.at) - 2;
                e.removed_after = removed;
            }
            for (; l < nl; ++l) new_label[l] = label[l] - usize(removed);
            new_size = usize(i64(a_.code.size()) - removed);
        };
        auto disp = [&](const Event& e) {
            usize end = e.new_at + (e.is_long ? e.end - e.at : 2);
            return i64(new_label[e.label]) - i64(end);
        };
        auto relax = [&] {
            for (bool changed = true; changed;) {
                layout();
                changed = false;
                for (Event& e : ev) {
                    if (e.pad || e.is_long) continue;
                    i64 d = disp(e);
                    if (!fits8(d)) e.is_long = true, changed = true;
                }
            }
        };
        relax();
        for (int round = 0; round < 4 && !loops.empty(); ++round) {
            bool moved = false;
            for (Event& e : ev) {
                if (!e.loop_pad) continue;
                const Loop& lp = loops[e.label];
                usize head = new_label[lp.head] - e.grow, end = lp.end == UINT32_MAX ? new_size : new_label[lp.end];
                usize o = head % 64, len = end - new_label[lp.head];
                if (len > 64 && !lp.hot) continue;
                out_.line_aligned = true;
                u32 grow = len > 64 ? u32((32 - o % 32) % 32) : o + len <= 64 ? 0 : u32(64 - o);
                if (grow == e.grow) continue;
                e.grow = grow, moved = true;
                relax();
            }
            if (!moved) break;
        }
        X64::CodeBuf buf;
        X64::CodeBuf& code = a_.code;
        usize size = code.size();
        if (any_of(ev, [](const Event& e) { return e.removed_after < 0; }))
            buf = code, code.resize(size + 8 * table_pads_.size() + 64 * loops.size());
        const u8* old = buf.empty() ? code.data() : buf.data();
        usize from = 0, to = 0;
        auto copy = [&](usize until) {
            if (until > from && to != from) std::memmove(code.data() + to, old + from, until - from);
            to += until - from;
        };
        for (const Event& e : ev) {
            copy(e.at);
            from = e.end;
            if (e.loop_pad) {
                static constexpr u8 nops[8][8] = {{0x90}, {0x66, 0x90}, {0x0F, 0x1F, 0x00}, {0x0F, 0x1F, 0x40, 0x00},
                    {0x0F, 0x1F, 0x44, 0x00, 0x00}, {0x66, 0x0F, 0x1F, 0x44, 0x00, 0x00},
                    {0x0F, 0x1F, 0x80, 0x00, 0x00, 0x00, 0x00}, {0x0F, 0x1F, 0x84, 0x00, 0x00, 0x00, 0x00, 0x00}};
                u32 p = e.grow;
                if (p >= 12) {
                    code[to++] = 0xEB, code[to++] = u8(p - 2);
                    for (p -= 2; p; --p) code[to++] = 0xCC;
                } else if (p > 0) {
                    u32 pre = p > 8 ? p - 8 : 0;
                    static constexpr u8 prefix[3][3] = {{0x66}, {0x66, 0x2E}, {0x66, 0x66, 0x2E}};
                    for (u32 b = 0; b < pre; ++b) code[to++] = prefix[pre - 1][b];
                    for (u32 b = 0; b < p - pre; ++b) code[to++] = nops[p - pre - 1][b];
                }
                continue;
            }
            if (e.pad) {
                for (usize p = (8 - e.new_at % 8) % 8; p; --p) code[to++] = 0xCC;
                continue;
            }
            u32 d = u32(disp(e));
            if (!e.is_long) {
                code[to] = e.end - e.at == 5 ? u8{0xEB} : u8(0x70 + (old[e.at + 1] & 15));
                code[to + 1] = u8(d);
                to += 2;
                continue;
            }
            for (usize b = e.at; b < e.end - 4; ++b) code[to++] = old[b];
            for (int b = 0; b < 4; ++b) code[to++] = u8(d >> (b * 8));
        }
        copy(size);
        code.resize(to);
        usize cursor = 0;
        auto map = [&](usize p) {
            if (cursor > 0 && ev[cursor - 1].end > p)
                cursor = usize(
                    std::partition_point(ev.begin(), ev.begin() + cursor,
                                         [&](const auto& e) { return e.end <= p; })
                    - ev.begin()
                );
            while (cursor < n && ev[cursor].end <= p) ++cursor;
            return cursor ? usize(i64(p) - ev[cursor - 1].removed_after) : p;
        };
        out_.entry = map(out_.entry);
        if (dbg_) [[unlikely]] {
            cursor = 0;
            for (auto& l : out_.dbg->lines) l.first = u32(map(l.first));
            cursor = 0;
            for (CfiRow& r : out_.dbg->cfi) r.at = u32(map(r.at));
            cursor = 0;
        }
        for (SymReloc& r : out_.abs) {
            r.at = map(r.at);
            if (r.code) r.addend = i64(map(usize(r.addend)));
        }
        for (CallFix& c : out_.calls) c.at = map(c.at);
        for (const TableFix& tf : table_fix_) {
            i64 to_pos = i64(new_label[label_of[jump_target_[tf.target->id]->id]]);
            if (pie_) a_.patch64(map(tf.at), u64(to_pos - i64(map(tf.base))));
            else out_.abs.push_back({u32(map(tf.at)), -1, to_pos, false, false, false, false, true});
        }
    }

    void place_back_edge_moves(Vec<Block*>& emitted) {
        Vec<i32> at(f_.blocks.size(), -1);
        for (usize k = 0; k < emitted.size(); ++k) at[emitted[k]->id] = i32(k);
        Vec<u8> moved(f_.blocks.size(), 0);
        for (usize k = 0; k < emitted.size(); ++k) {
            Block* s = emitted[k];
            if (s->insts.size() != 1 || s->insts[0]->op != Op::Br || s->preds.size() != 1
                || s->preds[0]->succs.size() != 2 || s->cold)
                continue;
            if (!pre_loads_.empty() && !pre_loads_[s->id].empty()) continue;
            Block* h = jump_target_[s->succs[0]->id];
            i32 hk = at[h->id];
            if (h->loop_depth == 0 || hk <= 0 || hk >= i32(k) || moved[h->id]) continue;
            if (!dom(h, s->preds[0])) continue;
            if (emitted[usize(hk) - 1] == s) continue;
            moved[h->id] = 1;
            emitted.erase(emitted.begin() + k);
            emitted.insert(emitted.begin() + hk, s);
            for (usize j = usize(hk); j <= k; ++j) at[emitted[j]->id] = i32(j);
        }
    }

    bool is_forwarder(Block* b) {
        if (b == f_.blocks[0] || (wrap_ && (wrap_roots_[b->id] || restore_at_[b->id])) || b->insts.empty()
            || b->insts.back()->op != Op::Br || b->succs[0] == b)
            return false;
        for (usize k = 0; k + 1 < b->insts.size(); ++k) {
            if (b->insts[k]->op != Op::Phi) return false;
            if (any_def_slot_ && def_slot_[b->insts[k]->id] != no_loc) return false;
        }
        if (!pre_loads_.empty() && !pre_loads_[b->id].empty()) return false;
        if (!entry_loads_.empty() && !entry_loads_[b->id].empty()) return false;
        planned_edge_moves(b, b->succs[0], fwd_moves_, false);
        if (fwd_moves_.empty() && moves_at_entry(b)) planned_edge_moves(b->preds[0], b, fwd_moves_, false);
        return fwd_moves_.empty();
    }
    void compute_jump_targets() {
        jump_target_.assign(f_.blocks.size(), nullptr);
        Vec<u8> fwd(f_.blocks.size());
        for (Block* b : f_.blocks) fwd[b->id] = is_forwarder(b);
        FTL_CK(for (Block* b : f_.blocks) if (fwd[b->id]) ck_forwarder(b));
        for (Block* b : f_.blocks) {
            Block* t = b;
            for (int hops = 0; hops < 64 && fwd[t->id]; ++hops) t = t->succs[0];
            if (fwd[t->id]) t = b;
            jump_target_[b->id] = t;
        }
    }

    usize planned_edge_moves(Block* p, Block* s, Vec<PMove>& moves, bool now) {
        moves.clear();
        if (any_split_ && block_regions_[p->id] != block_regions_[s->id]) split_moves(p, s, moves);
        usize n = moves.size();
        if (s->insts.empty() || s->insts[0]->op != Op::Phi) return n;
        usize k = pred_index(s, p);
        for (Inst* phi : s->phis()) {
            Inst* o = phi->ops[k];
            i32 d = loc_at(phi->id, s), l = now ? loc_[o->id] : loc_at(o->id, p);
            if (skip_[o->id] || (!now && any_split_ && remat_[o->id] && l < 0)) l = no_loc;
            if (d != no_loc && l != d) moves.push_back({d, l, o});
        }
        return n;
    }
    void emit_edge_moves(Block* p, Block* s) {
        planned_edge_moves(p, s, fwd_moves_, true);
        resolve_parallel(fwd_moves_, p, s);
    }

    void resolve_parallel(Vec<PMove>& moves, Block* pred, Block* succ) {
        FTL_CK(ck_edge(pred, succ, moves));
        if (moves.empty()) return;
        FTL_CK(ck_begin(), ck_want_ = moves);
        edge_from_ = pred, edge_to_ = succ;
        Reg park = NoReg, xpark = NoReg;
        auto set_busy = [&](const Vec<PMove>& pending) {
            edge_busy_ = (park != NoReg ? RegMask{1} << park : 0) | (xpark != NoReg ? RegMask{1} << xpark : 0);
            for (const PMove& m : pending)
                for (i32 l : {m.dst, m.src})
                    if (l >= 0) edge_busy_ |= RegMask{1} << l;
        };
        set_busy(moves);
        bool park_saved = false, xpark_saved = false;
        sequence_moves(moves, [&](const PMove& m) { FTL_CK(ck_pmove(m)); emit_loc_move(m); }, [&](Vec<PMove>& moves) {
            if (swap_pair(moves)) return;
            i32 s = moves[0].src;
            bool fp = is_xmm_ty(moves[0].val->ty);
            usize rr = 0;
            while (rr < moves.size()
                   && (moves[rr].src < 0 || moves[rr].dst < 0 || is_xmm_ty(moves[rr].val->ty)))
                ++rr;
            if (!fp && park == NoReg) {
                park = pick_gpr_tmp(R11, red_zone(park_edge_gpr), park_saved, true, rr < moves.size());
                if (park != NoReg) edge_busy_ |= RegMask{1} << park;
                FTL_CK(if (park_saved) ck_parked_[0] = ck_at(park));
            }
            if (!fp && park == NoReg) {
                auto fp_reads = [&](i32 l) {
                    return l < 0 && any_of(moves, [&](const PMove& m) {
                        return m.src == l && is_xmm_ty(m.val->ty);
                    });
                };
                usize k = rr < moves.size() ? rr : 0;
                while (k < moves.size()
                       && (moves[k].src == no_loc || is_xmm_ty(moves[k].val->ty)
                           || (moves[k].src < 0 && moves[k].dst < 0)
                           || fp_reads(std::min(moves[k].src, moves[k].dst))))
                    ++k;
                bool only_slot_moves_left = k == moves.size();
                if (only_slot_moves_left) {
                    k = 0;
                    while (k < moves.size()
                           && (moves[k].src == no_loc || is_xmm_ty(moves[k].val->ty) || moves[k].src >= 0
                               || moves[k].dst >= 0))
                        ++k;
                    if (k == moves.size()) fatal("internal: no temporary register");
                }
                i32 d = moves[k].dst, src = moves[k].src;
                Reg r = static_cast<Reg>(d >= 0 ? d : src);
                i32 o = d >= 0 ? src : d;
                if (!only_slot_moves_left && o >= 0) {
                    a_.xchg(r, static_cast<Reg>(o));
                } else {
                    bool x_saved = false, had = tmp1_gpr_ != NoReg;
                    Reg x = edge_xs(x_saved, xpark, park_xmm_tmp);
                    if (x == NoReg) set_busy(moves), x = edge_xs(x_saved, xpark, park_xmm_tmp);
                    if (x == NoReg) fatal("internal: no temporary register");
                    if (only_slot_moves_left) r = scratch1(), a_.mov_rm(r, loc_mem(src), true), o = d;
                    a_.movq_xr(x, r);
                    a_.mov_rm(r, loc_mem(o), true);
                    a_.movsd_mr(loc_mem(o), x);
                    if (only_slot_moves_left) {
                        a_.mov_mr(loc_mem(src), r, 8);
                        if (!had && gpr1_saved_) a_.mov_rm(r, gpr1_park(), true), gpr1_saved_ = false, tmp1_gpr_ = NoReg;
                    }
                    if (x_saved) xmm_load(x, tmp_park());
                }
                FTL_CK(ck_swap(d, src));
                moves.erase(moves.begin() + k);
                swap_sources(moves, src, d);
                return;
            }
            if (fp && xpark == NoReg) {
                xpark = edge_xs(xpark_saved);
                FTL_CK(if (xpark_saved) ck_parked_[1] = ck_at(xpark));
            }
            i32 tmp = !fp ? park : xpark != NoReg ? xpark : edge_park_loc;
            FTL_CK(ck_pmove({tmp, s, moves[0].val}));
            emit_loc_move({tmp, s, moves[0].val});
            redirect(moves, s, tmp);
        });
        if (park_saved) {
            a_.mov_rm(park, red_zone(park_edge_gpr), true);
            FTL_CK(ck_at(park) = ck_parked_[0]);
        }
        if (xpark_saved) {
            xmm_load(xpark, red_zone(park_xs));
            FTL_CK(ck_at(xpark) = ck_parked_[1]);
        }
        FTL_CK(ck_end_edge());
        release_tmps();
        edge_from_ = edge_to_ = nullptr;
    }
    static constexpr i32 edge_park_loc = no_loc + 1;
    Mem loc_mem(i32 l) const { return l == edge_park_loc ? red_zone(park_xs) : spill_mem(l); }
    bool swap_pair(Vec<PMove>& moves) {
        for (usize k = 0; k < moves.size(); ++k) {
            const PMove& a = moves[k];
            if (a.dst < 0 || a.src < 0 || is_xmm_ty(a.val->ty)) continue;
            for (usize j = k + 1; j < moves.size(); ++j) {
                const PMove& b = moves[j];
                if (b.dst != a.src || b.src != a.dst || is_xmm_ty(b.val->ty)) continue;
                i32 x = a.dst, y = a.src;
                a_.xchg(static_cast<Reg>(x), static_cast<Reg>(y));
                FTL_CK(ck_swap(x, y));
                moves.erase(moves.begin() + j);
                moves.erase(moves.begin() + k);
                swap_sources(moves, x, y);
                return true;
            }
        }
        return false;
    }

    void emit_loc_move(const PMove& m) {
        bool had = tmp1_gpr_ != NoReg;
        emit_loc_move_one(m);
        if (!had && tmp1_gpr_ != NoReg && gpr1_saved_) {
            a_.mov_rm(tmp1_gpr_, gpr1_park(), true);
            gpr1_saved_ = false;
            tmp1_gpr_ = NoReg;
        }
    }
    void emit_loc_move_one(const PMove& m) {
        bool fp = is_xmm_ty(m.val->ty);
        if (m.src == no_loc) {
            if (m.dst >= 0) {
                usize id = usize(m.val->id);
                Fold::Kind sk = skip_[id];
                if (id < remat_.size() && remat_[id]) skip_[id] = Fold::Remat;
                move_to(static_cast<Reg>(m.dst), m.val);
                skip_[id] = sk;
            } else if (!fp && m.val->op == Op::Const && fits_i32(m.val->imm)) {
                a_.mov_mi(spill_mem(m.dst), i32(m.val->imm), 8);
            } else if (fp) {
                u64 bits = fp_bits(m.val->fimm, m.val->ty == Ty::F32);
                Reg t = scratch1();
                a_.mov_ri(t, i64(bits), true);
                a_.mov_mr(spill_mem(m.dst), t, 8);
            } else {
                Reg t = scratch1();
                move_to(t, m.val);
                a_.mov_mr(spill_mem(m.dst), t, 8);
            }
            return;
        }
        if (m.dst >= 0 && m.src >= 0) {
            Reg d = static_cast<Reg>(m.dst), s = static_cast<Reg>(m.src);
            if (fp) xmm_copy(d, s);
            else a_.mov_rr(d, s, true);
        } else if (m.dst >= 0) {
            if (fp) xmm_load(static_cast<Reg>(m.dst), loc_mem(m.src));
            else a_.mov_rm(static_cast<Reg>(m.dst), loc_mem(m.src), true);
        } else if (m.src >= 0) {
            if (fp) xmm_store(loc_mem(m.dst), static_cast<Reg>(m.src));
            else a_.mov_mr(loc_mem(m.dst), static_cast<Reg>(m.src), 8);
        } else {
            i32 bytes = !fp ? 8 : xmm_slot_bytes();
            Mem sm = loc_mem(m.src), dm = loc_mem(m.dst);
            Reg t = scratch1();
            for (i32 k = 0; k < bytes; k += 8) {
                a_.mov_rm(t, sm, true);
                a_.mov_mr(dm, t, 8);
                sm.disp += 8, dm.disp += 8;
            }
        }
    }

    struct Move {
        Reg dst;
        Inst* src;
    };
    bool fence_bytes(AsmOp k) {
        u8 fence = k == AsmOp::Mfence ? 0xF0 : k == AsmOp::Lfence ? 0xE8 : k == AsmOp::Sfence ? 0xF8 : 0;
        if (fence) a_.byte(0x0F), a_.byte(0xAE), a_.byte(fence);
        else if (k == AsmOp::Pause) a_.byte(0xF3), a_.byte(0x90);
        return fence || k == AsmOp::Pause || k == AsmOp::Barrier;
    }
    void emit_asm_op(AsmOp k, int size) {
        auto bytes = [&](InitList<u8> b) {
            for (u8 x : b) a_.byte(x);
        };
        auto mem_op = [&](bool lock, u8 opcode0f, u8 opcode, int reg) {
            if (lock) a_.byte(0xF0);
            if (size == 2) a_.byte(0x66);
            if (size == 8) a_.byte(0x48);
            else if (size == 1 && reg >= 4) a_.byte(0x40);
            if (opcode0f) a_.byte(0x0F);
            a_.byte(u8(size == 1 ? opcode - 1 : opcode));
            a_.byte(u8(reg << 3 | 7));
        };
        auto combine = [&](Reg hi, Reg lo) {
            a_.shift_i(Shift::Shl, hi, 32, true);
            a_.alu_rr(Alu::Or, lo, hi, true);
            if (lo != RAX) a_.mov_rr(RAX, lo, true);
        };
        switch (k) {
            case AsmOp::Syscall:
                if constexpr (!target_os_linux)
                    fatal("the syscall instruction is not available on Windows (in {})", codegen_fn);
                a_.syscall();
                return;
            case AsmOp::Isb:
            case AsmOp::Nop:
            case AsmOp::A64Word:
            case AsmOp::ClearCache:
            case AsmOp::ConstantP:
            case AsmOp::AsmStmt:
            case AsmOp::AsmImpossible: fatal("internal: AsmOp %d reached code generation", int(k));
            case AsmOp::CpuidAB:
            case AsmOp::CpuidCD:
                a_.mov_rr(RCX, RDI, true);
                a_.mov_rr(R11, RBX, true);
                bytes({0x0F, 0xA2});
                if (k == AsmOp::CpuidAB) combine(RBX, RAX);
                else combine(RDX, RCX);
                a_.mov_rr(RBX, R11, true);
                return;
            case AsmOp::Xgetbv:
                a_.mov_rr(RCX, RAX, true);
                bytes({0x0F, 0x01, 0xD0});
                combine(RDX, RAX);
                return;
            case AsmOp::Rdtsc:
                bytes({0x0F, 0x31});
                combine(RDX, RAX);
                return;
            case AsmOp::Pause:
            case AsmOp::Mfence:
            case AsmOp::Lfence:
            case AsmOp::Sfence:
            case AsmOp::Barrier: fence_bytes(k); break;
            case AsmOp::Trap: a_.ud2(); return;
            case AsmOp::FrameAddr: a_.mov_rr(RAX, RBP, true); return;
            case AsmOp::Blob: {
                const String& s = mod_.strings[size & ~asm_blob_dual];
                usize from = 0, to = s.size();
                if (size & asm_blob_dual) {
                    usize n = u8(s[0]) | usize(u8(s[1])) << 8 | usize(u8(s[2])) << 16 | usize(u8(s[3])) << 24;
                    from = vex() ? 4 + n : 4, to = vex() ? s.size() : 4 + n;
                }
                for (usize k = from; k < to; ++k) a_.byte(u8(s[k]));
                return;
            }
            case AsmOp::NakedBlob: return;
            case AsmOp::AtomicLoad:
            case AsmOp::AtomicAnd:
            case AsmOp::AtomicOr:
            case AsmOp::AtomicNand:
            case AsmOp::AtomicXor: {
                if (size == 1) bytes({0x0F, 0xB6, 0x07});
                else if (size == 2) bytes({0x0F, 0xB7, 0x07});
                else mem_op(false, 0, 0x8B, 0);
                if (k == AsmOp::AtomicLoad) return;
                usize loop = a_.pos();
                bytes({0x48, 0x89, 0xC1});
                bytes({0x48, k == AsmOp::AtomicOr ? u8{0x09} : k == AsmOp::AtomicXor ? u8{0x31} : u8{0x21}, 0xF1});
                if (k == AsmOp::AtomicNand) bytes({0x48, 0xF7, 0xD1});
                mem_op(true, 1, 0xB1, 1);
                bytes({0x75, u8(i64(loop) - i64(a_.pos() + 2))});
                return;
            }
            case AsmOp::AtomicStore: mem_op(false, 0, 0x89, 6); break;
            case AsmOp::AtomicXchg:
                a_.mov_rr(RAX, RSI, true);
                mem_op(false, 0, 0x87, 0);
                return;
            case AsmOp::AtomicXadd:
                a_.mov_rr(RAX, RSI, true);
                mem_op(true, 1, 0xC1, 0);
                return;
            case AsmOp::AtomicCas: mem_op(true, 1, 0xB1, 6); return;
            case AsmOp::AtomicCas16:
                a_.mov_rr(R11, RBX, true);
                a_.mov_rr(R8, RDX, true);
                bytes({0x48, 0x8B, 0x06, 0x48, 0x8B, 0x56, 0x08});
                bytes({0x49, 0x8B, 0x18, 0x49, 0x8B, 0x48, 0x08});
                bytes({0xF0, 0x48, 0x0F, 0xC7, 0x0F});
                bytes({0x48, 0x89, 0x06, 0x48, 0x89, 0x56, 0x08});
                bytes({0x0F, 0x94, 0xC0, 0x0F, 0xB6, 0xC0});
                a_.mov_rr(RBX, R11, true);
                return;
            case AsmOp::ThreadPtr: a_.rm({0x8B}, RAX, tcb_self, true, false, tcb_prefix); return;
            case AsmOp::ReturnAddr: a_.mov_rm(RAX, frame_mem(8), true); return;
            case AsmOp::Fenv: {
                static constexpr u8 enc[8][3] = {{0x0F, 0xAE, 0x1F}, {0x0F, 0xAE, 0x17}, {0xD9, 0x3F, 0x90},
                    {0xD9, 0x2F, 0x90}, {0xDD, 0x3F, 0x90}, {0xDB, 0xE2, 0x90}, {0xD9, 0x37, 0x90},
                    {0xD9, 0x27, 0x90}};
                for (u8 x : enc[size & 7]) a_.byte(x);
                break;
            }
            case AsmOp::X87: {
                auto op = static_cast<X87Op>(size);
                switch (op) {
                    case X87Op::Add:
                    case X87Op::Sub:
                    case X87Op::Mul:
                    case X87Op::Div: {
                        static constexpr u8 popop[] = {0xC1, 0xE9, 0xC9, 0xF9};
                        bytes({0xDB, 0x2F, 0xDB, 0x2E, 0xDE, popop[size], 0xDB, 0x3A});
                        break;
                    }
                    case X87Op::Neg: bytes({0xDB, 0x2F, 0xD9, 0xE0, 0xDB, 0x3A}); break;
                    case X87Op::Sqrt: bytes({0xDB, 0x2F, 0xD9, 0xFA, 0xDB, 0x3A}); break;
                    case X87Op::Ln: bytes({0xD9, 0xED, 0xDB, 0x2F, 0xD9, 0xF1, 0xDB, 0x3A}); break;
                    case X87Op::Log1p: bytes({0xD9, 0xED, 0xDB, 0x2F, 0xD9, 0xF9, 0xDB, 0x3A}); break;
                    case X87Op::Sin: bytes({0xDB, 0x2F, 0xD9, 0xFE, 0xDB, 0x3A}); break;
                    case X87Op::Exp2m1: bytes({0xDB, 0x2F, 0xD9, 0xF0, 0xDB, 0x3A}); break;
                    case X87Op::Cos: bytes({0xDB, 0x2F, 0xD9, 0xFF, 0xDB, 0x3A}); break;
                    case X87Op::Tan:
                        bytes({0xDB, 0x2F, 0xD9, 0xF2, 0xDD, 0xD8, 0xDB, 0x3A});
                        break;
                    case X87Op::Atan2: bytes({0xDB, 0x2F, 0xDB, 0x2E, 0xD9, 0xF3, 0xDB, 0x3A}); break;
                    case X87Op::Fmod:
                        bytes({0xDB, 0x2E, 0xDB, 0x2F, 0xD9, 0xF8, 0xDF, 0xE0, 0xF6, 0xC4, 0x04, 0x75, 0xF7, 0xDD,
                               0xD9, 0xDB, 0x3A});
                        break;
                    case X87Op::Log2: bytes({0xD9, 0xE8, 0xDB, 0x2F, 0xD9, 0xF1, 0xDB, 0x3A}); break;
                    case X87Op::Log10: bytes({0xD9, 0xEC, 0xDB, 0x2F, 0xD9, 0xF1, 0xDB, 0x3A}); break;
                    case X87Op::Exp:
                    case X87Op::Exp2:
                    case X87Op::Pow:
                        if (op == X87Op::Exp) bytes({0xD9, 0xEA, 0xDB, 0x2F, 0xDE, 0xC9});
                        else if (op == X87Op::Exp2) bytes({0xDB, 0x2F});
                        else bytes({0xDB, 0x2E, 0xDB, 0x2F, 0xD9, 0xF1});
                        bytes({0xD9, 0xC0, 0xD9, 0xFC, 0xDC, 0xE9, 0xD9, 0xC9, 0xD9, 0xF0, 0xD9, 0xE8, 0xDE, 0xC1,
                               0xD9, 0xFD, 0xDD, 0xD9, 0xDB, 0x3A});
                        break;
                    case X87Op::Cmp:
                    case X87Op::CmpSig:
                        bytes({0x31, 0xC0, 0x31, 0xC9, 0xDB, 0x2E, 0xDB, 0x2F, 0x31, 0xD2, 0xDF,
                               u8(op == X87Op::CmpSig ? 0xF1 : 0xE9), 0xDD, 0xD8,
                               0x0F, 0x97, 0xC0, 0x0F, 0x92, 0xC1, 0x0F, 0x9A, 0xC2, 0x8D, 0x04, 0x48, 0x8D, 0x04,
                               0x90});
                        return;
                    case X87Op::FromI64: bytes({0xDF, 0x2F, 0xDB, 0x3A}); break;
                    case X87Op::FromF64: bytes({0xDD, 0x07, 0xDB, 0x3A}); break;
                    case X87Op::FromF32: bytes({0xD9, 0x07, 0xDB, 0x3A}); break;
                    case X87Op::ToF64: bytes({0xDB, 0x2F, 0xDD, 0x1A}); break;
                    case X87Op::ToF32: bytes({0xDB, 0x2F, 0xD9, 0x1A}); break;
                    case X87Op::ToI64: bytes({0xDB, 0x2F, 0xDD, 0x0A}); break;
                }
                if (op != X87Op::ToF64 && op != X87Op::ToF32 && op != X87Op::ToI64)
                    bytes({0x0F, 0xB7, 0x42, 0x08, 0x48, 0x89, 0x42, 0x08});
                break;
            }
        }
        a_.alu_rr(Alu::Xor, RAX, RAX, false);
    }

    struct RegMove {
        Reg dst, src;
        Inst* load = nullptr;
        RegMask mask = 0;
        bool reads(Reg l) const { return src == l || (mask >> l & 1); }
    };
    void reg_moves(Vec<RegMove>& rr, Reg gpr_tmp, RegMask xmm_held = 0, RegMask xmm_late = 0) {
        auto emit = [&](const RegMove& m) {
            FTL_CK(m.load ? ck_load(m.dst, m.load) : ck_move(m.dst, m.src));
            if (m.load) return move_to(m.dst, m.load);
            if (is_xmm(m.dst) && is_xmm(m.src)) xmm_copy(m.dst, m.src);
            else if (is_xmm(m.dst)) a_.movq_xr(m.dst, m.src);
            else a_.mov_rr(m.dst, m.src, true);
        };
        for (const RegMove& m : rr)
            if (is_xmm(m.dst)) xmm_held |= RegMask{1} << m.dst, xmm_late |= RegMask{1} << m.dst;
        sequence_moves(rr, emit, [&](Vec<RegMove>& rr) {
            if (auto l = find_if(rr, [](const RegMove& m) { return m.load; }); l != rr.end()) {
                Reg t = is_xmm(l->dst) ? cycle_xmm(rr, xmm_held, xmm_late) : gpr_tmp == NoReg ? try_scratch1() : NoReg;
                if (t == NoReg) t = scratch2();
                emit({t, NoReg, l->load});
                *l = {l->dst, t};
                if (!is_xmm(t)) gpr_tmp = RSP;
                return;
            }
            Reg d = rr[0].dst, s = rr[0].src;
            if (is_xmm(d)) {
                Reg t = cycle_xmm(rr, xmm_held, xmm_late);
                xmm_copy(t, s);
                FTL_CK(ck_move(t, s));
                redirect(rr, s, t);
            } else if (Reg t = gpr_tmp == RSP ? NoReg : gpr_tmp != NoReg ? gpr_tmp : try_scratch1(); t != NoReg) {
                a_.mov_rr(t, s, true);
                FTL_CK(ck_move(t, s));
                redirect(rr, s, t);
            } else {
                a_.xchg(d, s);
                FTL_CK(ck_swap(d, s));
                rr.erase(rr.begin());
                swap_sources(rr, s, d);
            }
        });
    }

    Vec<RegMove> pm_rr_{};
    Vec<PMove> fwd_moves_;
    Vec<Move> pm_rest_{};
    Vec<Move> call_moves_{};
    void parallel_move(const Vec<Move>& moves) {
        Vec<RegMove>& rr = pm_rr_;
        Vec<Move>& rest = pm_rest_;
        rr.clear();
        rest.clear();
        rr.reserve(moves.size());
        FTL_CK(ck_begin());
        RegMask dsts = 0;
        for (auto& m : moves) dsts |= RegMask{1} << m.dst;
        usize loads = 0;
        for (auto& m : moves)
            if (in_reg(m.src)) {
                if (reg_of(m.src) != m.dst) rr.push_back({m.dst, reg_of(m.src)});
            } else if (RegMask r = reads_of(m.src); r & dsts & ~(RegMask{1} << m.dst)) {
                rr.insert(rr.begin() + (loads++), {m.dst, NoReg, m.src, r});
            } else {
                rest.push_back(m);
            }
        reg_moves(rr, NoReg);
        for (auto& m : rest) {
            FTL_CK(ck_load(m.dst, m.src));
            move_to(m.dst, m.src);
        }
        FTL_CK(ck_end_moves(moves));
    }
    RegMask reads_of(Inst* v) {
        RegMask m = in_reg(v) ? RegMask{1} << reg_of(v) : 0;
        if (!in_reg(v) && Fold::reads_operands(skip_[v->id]))
            for_each_use(v, [&](Inst* o) { m |= in_reg(o) ? RegMask{1} << reg_of(o) : 0; });
        return m;
    }

    void emit_args() {
        Vec<Inst*> args;
        for (Inst* i : f_.blocks[0]->insts)
            if (i->op == Op::Arg) args.push_back(i);
        Vec<RegMove> rr;
        int gi = 0, fi = 0, si = 0;
        Vec<Pair<Inst*, Reg>> to_spill;
        Vec<Pair<Inst*, i32>> from_stack;
        for (i64 k = 0; k < i64(f_.params.size()); ++k) {
            bool fp = sse_arg(f_.params[k]);
            Reg src = next_arg_reg(fp, gi, fi);
            Inst* arg = nullptr;
            for (Inst* x : args)
                if (x->imm == k) arg = x;
            if (src == NoReg) {
                if (arg && loc_[arg->id] != no_loc) from_stack.push_back({arg, 16 + 8 * si});
                ++si;
                continue;
            }
            if (!arg || loc_[arg->id] == no_loc) continue;
            if (loc_[arg->id] >= 0) {
                if (loc_[arg->id] != src) rr.push_back({static_cast<Reg>(loc_[arg->id]), src});
            } else {
                to_spill.push_back({arg, src});
            }
        }
        for (auto& [arg, src] : to_spill) finish(arg, src);
        RegMask held = 0, xheld = 0, xlate = 0;
        for (int k = 0; k < gi; ++k) held |= RegMask{1} << sysv.int_args[k];
        for (Inst* x : args)
            if (loc_[x->id] >= 0) {
                held |= RegMask{1} << loc_[x->id];
                if (is_xmm(static_cast<Reg>(loc_[x->id]))) {
                    xheld |= RegMask{1} << loc_[x->id];
                    bool on_stack = false;
                    for (auto& [a, off] : from_stack) on_stack |= a == x;
                    if (!on_stack) xlate |= RegMask{1} << loc_[x->id];
                }
            }
        Reg es = NoReg;
        for (Reg r : {R11, R10, RAX, RCX, RDX, RSI, RDI, R8, R9})
            if (!(held >> r & 1)) {
                es = r;
                break;
            }
        if (es == NoReg) fatal("internal: no scratch register for the argument moves in {}", codegen_fn);
        reg_moves(rr, es, xheld, xlate);
        for (auto& [arg, off] : from_stack) {
            Reg d = dest(arg, es);
            if (is_xmm(d)) a_.movsd_rm(d, frame_mem(off));
            else a_.mov_rm(d, frame_mem(off), true);
            finish(arg, d);
        }
    }

    void jump_block(i32 cond, Block* target) {
        target = jump_target_[target->id];
        if (!opt_ && placed_[target->id]) {
            i64 d = i64(block_pos_[target->id]) - i64(a_.pos() + 2);
            if (d >= -128) {
                a_.byte(cond < 0 ? u8{0xEB} : u8(0x70 + cond));
                a_.byte(u8(d));
                return;
            }
        }
        jump_fix_.push_back({cond < 0 ? a_.jmp() : a_.jcc(static_cast<Cond>(cond)), target});
    }
    Vec<u8> placed_;

    void jump_to(Block* target, Block* next) {
        target = jump_target_[target->id];
        if (target == next) return;
        if (in_terminator_ && duplicate_dispatch(target)) return;
        jump_block(-1, target);
    }

    struct BlockCode {
        u32 start = 0, body_end = 0;
        u32 jf_begin = 0, jf_end = 0, abs_begin = 0, abs_end = 0, call_begin = 0, call_end = 0;
        i32 cond = -1;
        bool table = false;
        bool framed = true;
        bool ok = false;
        Block* taken = nullptr;
        Block* other = nullptr;
    };
    Vec<BlockCode> code_of_;
    bool in_terminator_ = false;
    bool dup_in_block_ = false;
    usize dup_at_ = 0;
    u32 dup_abs_ = 0, dup_calls_ = 0;
    Block* dup_of_ = nullptr;
    bool cmp_swapped_ = false;
    bool framed_ = true;
    u32 table_jmp_abs_ = 0;
    usize table_jmp_end_ = 0;

    void record_block_code(Block* b, Block* next, BlockCode& rec, u32 term_jf) {
        if (code_of_.empty()) code_of_.assign(f_.blocks.size(), BlockCode{});
        Inst* t = b->insts.empty() ? nullptr : b->insts.back();
        if (!t || term_jf == UINT32_MAX || (dup_in_block_ && (!f_.profiled || t->op != Op::Br))
            || (wrap_ && (wrap_roots_[b->id] || restore_at_[b->id])))
            return;
        usize end = a_.pos();
        u32 n = u32(jump_fix_.size()) - term_jf;
        rec.framed = !wrap_ || framed_blocks_[b->id];
        rec.abs_end = u32(out_.abs.size());
        rec.call_end = u32(out_.calls.size());
        auto is_jmp = [&](usize at) { return at + 4 <= end && a_.code[at - 1] == 0xE9; };
        auto is_jcc = [&](usize at) { return at >= 2 && a_.code[at - 2] == 0x0F && (a_.code[at - 1] & 0xF0) == 0x80; };
        if (t->op == Op::Switch) {
            if (!table_jmp_end_) return;
            rec.table = true;
            rec.body_end = table_jmp_end_;
            rec.jf_end = u32(jump_fix_.size());
            rec.abs_end = table_jmp_abs_;
        } else if (t->op == Op::Br) {
            if (dup_in_block_) {
                rec.other = dup_of_, rec.body_end = dup_at_, rec.abs_end = dup_abs_, rec.call_end = dup_calls_;
            } else if (n == 0 && next) {
                rec.other = next, rec.body_end = end;
            } else if (n == 1 && is_jmp(jump_fix_[term_jf].first) && jump_fix_[term_jf].first + 4 == end) {
                rec.other = jump_fix_[term_jf].second, rec.body_end = jump_fix_[term_jf].first - 1;
            } else {
                return;
            }
            rec.jf_end = term_jf;
        } else if (t->op == Op::CondBr) {
            if (n == 0 || n > 2) return;
            usize at = jump_fix_[term_jf].first;
            if (!is_jcc(at)) return;
            rec.cond = a_.code[at - 1] - 0x80;
            rec.taken = jump_fix_[term_jf].second;
            if (n == 1 && at + 4 == end && next) {
                rec.other = next;
            } else if (n == 2 && jump_fix_[term_jf + 1].first == at + 5 && is_jmp(at + 5) && at + 9 == end) {
                rec.other = jump_fix_[term_jf + 1].second;
            } else {
                return;
            }
            rec.body_end = at - 2;
            rec.jf_end = term_jf;
        } else {
            return;
        }
        rec.ok = true;
        code_of_[b->id] = rec;
    }
    i32 chain_cost(Block* b, int depth) const {
        if (code_of_.empty()) return -1;
        const BlockCode& c = code_of_[b->id];
        if (!c.ok || c.framed != framed_) return -1;
        i32 body = i32(c.body_end - c.start);
        if (c.table) return body;
        if (depth >= 3) return -1;
        bool via_other = false;
        i32 k = continuation(c, depth, &via_other);
        return k >= 0 ? body + (c.cond >= 0 ? 6 : 0) + k : -1;
    }
    i32 continuation(const BlockCode& c, int depth, bool* via_other) const {
        i32 ko = c.other ? chain_cost(c.other, depth + 1) : -1;
        i32 kt = c.cond >= 0 ? chain_cost(c.taken, depth + 1) : -1;
        *via_other = ko >= 0 && (kt < 0 || ko <= kt);
        return *via_other ? ko : kt;
    }
    void copy_chain(Block* b, int depth) {
        BlockCode c = code_of_[b->id];
        usize at = a_.pos();
        for (usize k = c.start; k < c.body_end; ++k) a_.byte(a_.code[k]);
        usize d = at - c.start;
        for (u32 k = c.jf_begin; k < c.jf_end; ++k) {
            auto jf = jump_fix_[k];
            jump_fix_.push_back({jf.first + d, jf.second});
        }
        for (u32 k = c.abs_begin; k < c.abs_end; ++k) {
            SymReloc r = out_.abs[k];
            r.at += d;
            out_.abs.push_back(r);
        }
        for (u32 k = c.call_begin; k < c.call_end; ++k) {
            CallFix cf = out_.calls[k];
            cf.at += d;
            out_.calls.push_back(cf);
        }
        if (c.table) return;
        bool via_other = false;
        continuation(c, depth, &via_other);
        if (via_other) {
            if (c.cond >= 0) jump_fix_.push_back({a_.jcc(static_cast<Cond>(c.cond)), c.taken});
            copy_chain(c.other, depth + 1);
            return;
        }
        jump_fix_.push_back({a_.jcc(invert(static_cast<Cond>(c.cond))), c.other});
        copy_chain(c.taken, depth + 1);
    }
    bool copied_dispatch(Block* target) const {
        const i32 budget = pie_ ? 56 : 48;
        i32 cost = chain_cost(target, 0);
        return cost >= 0 && cost <= budget;
    }
    bool duplicate_dispatch(Block* target) {
        if (!copied_dispatch(target)) return false;
        if (f_.profiled)
            dup_at_ = a_.pos(), dup_abs_ = u32(out_.abs.size()), dup_calls_ = u32(out_.calls.size()), dup_of_ = target;
        copy_chain(target, 0);
        dup_in_block_ = true;
        return true;
    }
    const Block* branch_from_ = nullptr;
    void branch(Cond c, Block* t, Block* f, Block* next) {
        Block* t0 = t;
        Block* f0 = f;
        t = jump_target_[t->id];
        f = jump_target_[f->id];
        if (t == next) {
            jump_block(invert(c), f);
        } else if (f != next && opt_ && branch_from_ && t != f
                   && edge_freq(branch_from_, f0) > edge_freq(branch_from_, t0)) {
            jump_block(invert(c), f);
            jump_to(t, next);
        } else {
            jump_block(c, t);
            jump_to(f, next);
        }
    }

    static Cond int_cond(Op op) {
        static constexpr Cond conds[] = {CE, CNE, CL, CLE, CG, CGE, CB, CBE, CA, CAE};
        if (!is_int_compare(op)) fatal("internal: x64: int_cond of {}, not an integer comparison, in {}", op_name(op), codegen_fn);
        return conds[int(op) - int(Op::Eq)];
    }
    static Op swap_cmp(Op op) {
        if (is_int_compare(op)) return mirrored_compare(op);
        return op >= Op::FLt && op <= Op::FGe ? static_cast<Op>(int(op) + (op < Op::FGt ? 2 : -2)) : op;
    }

    static bool same_arith(const Inst* r, const Inst* c) {
        i64 k = c->imm & 3;
        if (k > 2 || r->op != ovf_arith(k) || r->ty != c->ops[0]->ty || (k == ovf_mul && (c->imm & ovf_unsigned)))
            return false;
        return (r->ops[0] == c->ops[0] && r->ops[1] == c->ops[1])
            || (k != ovf_sub && r->ops[0] == c->ops[1] && r->ops[1] == c->ops[0]);
    }
    Cond emit_ovf(Inst* c) {
        u32 held = tmps_taken();
        Cond cc = emit_ovf_flags(c);
        if (tmps_taken() & ~held) release_tmps_taken(held);
        return cc;
    }
    Cond emit_ovf_flags(Inst* c) {
        Inst* x = c->ops[0];
        Inst* y = c->ops[1];
        bool w = x->ty == Ty::I64;
        i64 k = c->imm & 3;
        Cond cc = c->imm & ovf_unsigned ? CB : CO;
        if (of_val_ && a_.here() == of_end_ && same_arith(of_val_, c)) return cc;
        if (k == ovf_add && is_imm32(x)) swap(x, y);
        if (k == ovf_add && (c->imm & ovf_unsigned) && is_imm32(y) && y->imm > 0 && y->imm < INT32_MAX
            && !is_imm32(x)) {
            a_.alu_ri(Alu::Cmp, get_gpr(x, STmp), i32(-(y->imm + 1)), w);
            return CA;
        }
        if (k != ovf_mul && !(c->imm & ovf_unsigned) && !w && is_imm32(y) && y->imm != INT32_MIN && !is_imm32(x)) {
            i64 v = k == ovf_add ? y->imm : -y->imm;
            Reg rx = get_gpr(x, STmp);
            a_.alu_ri(Alu::Cmp, rx, i32(v > 0 ? INT32_MAX - v : INT32_MIN - v), false);
            return v > 0 ? CG : CL;
        }
        if (k == ovf_sub) {
            Reg rx = get_gpr(x, STmp);
            alu_operand(Alu::Cmp, rx, y, w);
            return cc;
        }
        if (is_imm32(x) && !is_imm32(y)) swap(x, y);
        Reg t = scratch1();
        if (held_in(y, t)) swap(x, y);
        if (k == ovf_mul && is_imm32(y)) {
            a_.imul_rri(t, get_gpr(x, t), i32(y->imm), w);
            return cc;
        }
        move_to(t, x);
        if (k != ovf_mul) alu_operand(Alu::Add, t, y, w);
        else if (spilled(y)) a_.imul_rm(t, spill_mem(loc_[y->id]), w);
        else a_.imul_rr(t, get_gpr(y, GTmp), w);
        return cc;
    }
    void alu_operand(Alu op, Reg r, Inst* y, bool w) {
        if (is_imm32(y)) a_.alu_ri(op, r, i32(y->imm), w);
        else if (spilled(y)) a_.alu_rm(op, r, spill_mem(loc_[y->id]), w);
        else a_.alu_rr(op, r, get_gpr(y, GTmp), w);
    }
    bool gpr_avoids(Inst* v, Reg d) const {
        if (skip_[v->id] == Fold::ShiftCount || skip_[v->id] == Fold::LowBits) return gpr_avoids(v->ops[0], d);
        return in_reg(v) && reg_of(v) != d;
    }
    bool addr_avoids(Inst* a, Reg d) const {
        auto frame_or_sym = [&](Inst* v) {
            return (v->op == Op::Alloca || v->op == Op::GlobalAddr || v->op == Op::StrAddr) && skip_[v->id] == Fold::Remat;
        };
        if (frame_or_sym(a)) return true;
        if (skip_[a->id] != Fold::Address) return gpr_avoids(a, d);
        Inst* b = a->ops[0];
        Inst* y = a->ops[1];
        if (disp_const(y))
            return (frame_or_sym(b) || gpr_avoids(b, d)) && y->imm > -(1 << 28) && y->imm < (1 << 28);
        Inst* idx = skip_[y->id] == Fold::ScaledIndex ? y->ops[0] : y;
        return (frame_or_sym(b) || gpr_avoids(b, d)) && in_reg(idx) && reg_of(idx) != d;
    }
    bool xor_before_compare(Inst* c, Reg d) const {
        if (c->ops.size() != 2 || is_xmm(d)) return false;
        Inst* x = c->ops[0];
        Inst* y = c->ops[1];
        if (zf_val_ && (x == zf_val_ || y == zf_val_) && zf_holds()) {
            Inst* k = x == zf_val_ ? y : x;
            if (k->is_const() && (k->imm == 0 || k->imm == -1)) return false;
        }
        if (add_carry(c) != CO || compare_held(c)) return false;
        if (c->op >= Op::FEq) {
            for (Inst* o : c->ops) {
                if (skip_[o->id] == Fold::LoadOperand) {
                    if (!addr_avoids(o->ops[0], d)) return false;
                } else if (!(o->op == Op::FConst && skip_[o->id] == Fold::Remat) && !in_reg(o) && !spilled(o)) {
                    return false;
                }
            }
            return true;
        }
        if (skip_[x->id] == Fold::TestImm) {
            Inst* v = x->ops[0];
            return skip_[v->id] == Fold::LoadOperand ? addr_avoids(v->ops[0], d) : gpr_avoids(v, d);
        }
        if (skip_[x->id] == Fold::BtTest) return false;
        auto imm = [&](Inst* o) { return is_imm32(o) && skip_[o->id] == Fold::Remat; };
        auto load = [&](Inst* o) { return skip_[o->id] == Fold::LoadOperand && addr_avoids(o->ops[0], d); };
        auto small_load = [&](Inst* o) { return load(o) && ty_size(o->mem) < 4; };
        if (imm(x) && imm(y)) return false;
        if (imm(x) || imm(y)) {
            Inst* o = imm(y) ? x : y;
            return gpr_avoids(o, d) || spilled(o) || load(o);
        }
        if (small_load(x) || small_load(y)) return gpr_avoids(small_load(x) ? y : x, d);
        return gpr_avoids(x, d) && (gpr_avoids(y, d) || spilled(y) || load(y));
    }
    Cond emit_compare(Inst* c) {
        u32 held = tmps_taken();
        Cond cc = emit_compare_flags(c);
        if (tmps_taken() & ~held) release_tmps_taken(held);
        return cc;
    }
    Cond emit_compare_flags(Inst* c) {
        Inst* x = c->ops[0];
        Inst* y = c->ops[1];
        Op op = c->op;
        if (keep_flags_ && x == zf_val_ && y->is_const(0) && (op == Op::Eq || op == Op::Ne)) return int_cond(op);
        if (op >= Op::FEq) {
            if (op == Op::FLt || op == Op::FLe) {
                swap(x, y);
                op = swap_cmp(op);
            }
            Reg rx = get_xmm(x, XS);
            MemRef ym;
            u8 pfx = x->ty == Ty::F32 ? 0 : 0x66;
            u8 opc = op == Op::FGt || op == Op::FGe ? 0x2F : 0x2E;
            if (in_memory(y, ym)) with_mem(ym, [&](const Mem& m) { a_.sse_rm(pfx, opc, rx, m); });
            else a_.sse_rr(pfx, opc, rx, get_xmm(y, XTmp));
            switch (op) {
                case Op::FGt: return CA;
                case Op::FGe: return CAE;
                case Op::FEq: return CE;
                default: return CNE;
            }
        }
        if (sub_end_ == a_.here() && sub_stamp_ == block_stamp_ && x->ty == sub_y_->ty) {
            auto same = [](const Inst* u, const Inst* v) {
                return v ? u == v || (u->is_const() && v->is_const() && u->imm == v->imm) : u->is_const(0);
            };
            bool fwd = same(x, sub_x_) && same(y, sub_y_), rev = same(y, sub_x_) && same(x, sub_y_);
            if (fwd || rev) {
                cmp_inst_ = c;
                cmp_swapped_ = !fwd;
                cmp_end_ = a_.here();
                cmp_stamp_ = block_stamp_;
                return int_cond(fwd ? op : swap_cmp(op));
            }
        }
        if (Cond cf = add_carry(c); cf != CO) return cf;
        if (compare_held(c)) {
            if (x != cmp_inst_->ops[0]) cmp_swapped_ = !cmp_swapped_;
            cmp_inst_ = c;
            return int_cond(cmp_swapped_ ? swap_cmp(op) : op);
        }
        bool w = x->ty == Ty::I64;
        if ((x->op == Op::Const || is_sym_imm(x)) && !(y->op == Op::Const || is_sym_imm(y))) {
            swap(x, y);
            op = swap_cmp(op);
        }
        if (is_sym_imm(y) && !is_sym_imm(x) && w) {
            if (MemRef xm; in_memory(x, xm))
                with_mem(xm, [&](const Mem& m) { a_.alu_mi(Alu::Cmp, m, sym_placeholder, true); });
            else a_.alu_ri(Alu::Cmp, get_gpr(x, STmp), sym_placeholder, true);
            sym_imm_reloc(y);
            return int_cond(op);
        }
        if (skip_[x->id] == Fold::LowBits && (x->op == Op::ZExt8 || x->op == Op::SExt8) && y->op == Op::Const) {
            Reg r = get_gpr(x->ops[0], STmp);
            if (y->imm == 0) {
                a_.rr({0x84}, r, r, false, true);
            } else {
                a_.rr({0x80}, 7, r, false, true);
                a_.byte(u8(y->imm));
            }
            return int_cond(op);
        }
        if (skip_[x->id] == Fold::BtTest) {
            emit_carry_compare(x);
            return op == Op::Eq ? CAE : CB;
        }
        if (MemRef xm; skip_[x->id] == Fold::TestImm && folded_load(x->ops[0], xm)) {
            emit_test_mem(xm, test_mask(x));
            return int_cond(op);
        }
        if (skip_[x->id] == Fold::TestImm) {
            Reg rv = get_gpr(x->ops[0], STmp);
            a_.test_ri(rv, i32(x->ops[1]->imm));
            return int_cond(op);
        }
        if (skip_[x->id] == Fold::TestReg) {
            bool w64 = x->ty == Ty::I64;
            int k = skip_[x->ops[0]->id] == Fold::LoadOperand ? 0 : 1;
            if (skip_[x->ops[k]->id] == Fold::LoadOperand) {
                Reg rw = get_gpr(x->ops[1 - k], STmp);
                MemRef vm;
                folded_load(x->ops[k], vm);
                with_mem(vm, [&](const Mem& m) { a_.rm({0x85}, rw, m, w64); });
                return int_cond(op);
            }
            Reg rv = get_gpr(x->ops[0], STmp);
            a_.test_rr(rv, get_gpr(x->ops[1], GTmp), w64);
            return int_cond(op);
        }
        if (skip_[y->id] == Fold::LoadOperand && ty_size(y->mem) < 4) {
            swap(x, y);
            op = swap_cmp(op);
        }
        if (skip_[x->id] == Fold::LoadOperand && ty_size(x->mem) < 4) {
            bool word = x->mem == Ty::I16, imm = y->is_const();
            Reg ry = imm ? NoReg : get_gpr(y, STmp);
            MemRef xm;
            folded_load(x, xm);
            with_mem(xm, [&](const Mem& m) {
                if (imm) a_.rm({u8(word ? 0x83 : 0x80)}, 7, m, false, false, word ? 0x66 : -1), a_.byte(u8(y->imm));
                else a_.rm({u8(word ? 0x39 : 0x38)}, ry, m, false, !word, word ? 0x66 : -1);
            });
            return int_cond(op);
        }
        if (MemRef xm; is_imm32(y) && in_memory(x, xm)) {
            with_mem(xm, [&](const Mem& m) { a_.alu_mi(Alu::Cmp, m, i32(y->imm), w); });
            return int_cond(op);
        }
        if ((op == Op::Eq || op == Op::Ne || op == Op::Ugt || op == Op::Ule) && is_zero_const(y) && x == zf_val_
            && zf_holds())
            return int_cond(op == Op::Ugt ? Op::Ne : op == Op::Ule ? Op::Eq : op);
        if (is_zero_const(y) && x == zf_val_ && zf_holds()) {
            if (op == Op::Slt || op == Op::Sge) return op == Op::Slt ? CS : CNS;
            if ((op == Op::Sgt || op == Op::Sle)
                && (x->op == Op::And || x->op == Op::Or || x->op == Op::Xor
                    || ((x->op == Op::Add || x->op == Op::Sub) && x->nsw)))
                return int_cond(op);
        }
        if ((op == Op::Eq || op == Op::Ne) && y->is_const(-1) && x == zf_val_ && zf_dec_ && zf_holds())
            return op == Op::Ne ? CB : CAE;
        Reg rx = get_gpr(x, STmp);
        if (is_imm32(y)) {
            a_.alu_ri(Alu::Cmp, rx, i32(y->imm), w);
        } else if (MemRef ym; in_memory(y, ym)) {
            with_mem(ym, [&](const Mem& m) { a_.alu_rm(Alu::Cmp, rx, m, w); });
        } else {
            a_.alu_rr(Alu::Cmp, rx, get_gpr(y, GTmp), w);
        }
        cmp_inst_ = c;
        cmp_swapped_ = x != c->ops[0];
        cmp_end_ = a_.here();
        cmp_stamp_ = block_stamp_;
        return int_cond(op);
    }
    Inst* cmp_inst_ = nullptr;
    usize cmp_end_ = SIZE_MAX;
    bool compare_held(const Inst* c) const {
        const Inst* p = cmp_inst_;
        return p && cmp_stamp_ == block_stamp_ && c->op < Op::FEq
            && ((c->ops[0] == p->ops[0] && c->ops[1] == p->ops[1]) || (c->ops[0] == p->ops[1] && c->ops[1] == p->ops[0]))
            && a_.flags_held(cmp_end_);
    }
    const Inst* sub_x_ = nullptr;
    const Inst* sub_y_ = nullptr;
    usize sub_end_ = SIZE_MAX;
    u32 sub_stamp_ = 0;
    u32 cmp_stamp_ = 0;
    void note_sub(const Inst* x, const Inst* y) {
        sub_x_ = x, sub_y_ = y, sub_end_ = a_.here(), sub_stamp_ = block_stamp_;
    }
    static bool carry_of(const Inst* s, const Inst* c) {
        if (c->ops.size() != 2) return false;
        bool lt = c->op == Op::Ult || c->op == Op::Uge, gt = c->op == Op::Ugt || c->op == Op::Ule;
        const Inst* o = c->ops[lt ? 1 : 0];
        return (lt || gt) && c->ops[lt ? 0 : 1] == s && o->ty == s->ty && (o == s->ops[0] || o == s->ops[1]);
    }
    Cond add_carry(const Inst* c) const {
        const Inst* s = of_val_;
        if (!s || of_end_ != a_.here() || s->op != Op::Add || !carry_of(s, c)) return CO;
        return c->op == Op::Ult || c->op == Op::Ugt ? CB : CAE;
    }
    Inst* flags_cmp_ = nullptr;
    const Block* flags_block_ = nullptr;
    usize flags_end_ = SIZE_MAX;
    bool flags_reusable(const Inst* c, const Block* b) const {
        const Inst* p = flags_cmp_;
        auto same = [](const Inst* u, const Inst* v) {
            return u == v || (u->op == Op::Const && v->op == Op::Const && u->imm == v->imm);
        };
        return p && a_.here() == flags_end_ && b->preds.size() == 1 && b->preds[0] == flags_block_ && c->op <= Op::Uge
            && c->op >= Op::Eq && c->ops[0]->ty == p->ops[0]->ty && same(c->ops[0], p->ops[0])
            && same(c->ops[1], p->ops[1]);
    }

    bool carry_add_use(Inst* u) {
        for (int k = 0; k < 2 && (u->op == Op::ZExt || u->op == Op::Trunc) && uses_[u->id].size() == 1; ++k)
            u = uses_[u->id][0];
        return u->op == Op::Add && (u->ty == Ty::I32 || u->ty == Ty::I64) && u->ops[0] != u->ops[1]
            && !carry_fused_[u->id];
    }
    void mark_carry_add(Inst* u) {
        for (int k = 0; k < 2 && (u->op == Op::ZExt || u->op == Op::Trunc) && uses_[u->id].size() == 1; ++k)
            u = uses_[u->id][0];
        carry_fused_[u->id] = CarryAdd;
    }
    static bool is_carry_compare(const Inst* c) {
        if (is_bit_test(c)) return true;
        if (c->op == Op::Ult || c->op == Op::Ugt) return true;
        if (c->op == Op::Uge || c->op == Op::Ule) return true;
        if ((c->op == Op::FGe || c->op == Op::FLe) && c->ops[0] != c->ops[1]) return true;
        return zero_test(c);
    }
    static bool zero_test(const Inst* c) {
        if (c->ops.size() != 2 || !c->ops[1]->is_const(0)) return false;
        const Inst* x = c->ops[0];
        bool unsigned_small = x->op == Op::Load && !x->mem_signed && ty_size(x->mem) < 4;
        bool sgn = unsigned_small && (c->op == Op::Sgt || c->op == Op::Sle);
        return c->op == Op::Eq || c->op == Op::Ne || c->op == Op::Ugt || c->op == Op::Ule || sgn;
    }
    bool emit_carry_compare(Inst* c) {
        if (is_bit_test(c)) {
            Inst* sh = c->ops[0];
            Reg m = get_gpr(sh->ops[0], STmp);
            Reg x = get_gpr(sh->ops[1], GTmp);
            a_.rr({0x0F, 0xA3}, x, m, true);
            return false;
        }
        if (c->op == Op::FGe || c->op == Op::FLe) {
            emit_compare(c);
            return true;
        }
        if (Cond cf = add_carry(c); cf != CO) return cf == CAE;
        Inst* a = c->ops[0];
        Inst* b = c->ops[1];
        bool w = a->ty == Ty::I64;
        if (zero_test(c)) {
            MemRef am;
            if (skip_[a->id] == Fold::LoadOperand && ty_size(a->mem) < 4 && folded_load(a, am)) {
                bool word = a->mem == Ty::I16;
                with_mem(am, [&](const Mem& m) {
                    a_.rm({u8(word ? 0x83 : 0x80)}, 7, m, false, false, word ? 0x66 : -1), a_.byte(1);
                });
            } else {
                a_.alu_ri(Alu::Cmp, get_gpr(a, STmp), 1, w);
            }
            return c->op == Op::Ne || c->op == Op::Ugt || c->op == Op::Sgt;
        }
        bool inverted = c->op == Op::Uge || c->op == Op::Ule;
        if (c->op == Op::Ugt || c->op == Op::Ule) swap(a, b);
        if (a->op == Op::Const && a->imm == 0) {
            a_.alu_ri(Alu::Cmp, get_gpr(b, STmp), 1, w);
            return !inverted;
        }
        alu_operand(Alu::Cmp, get_gpr(a, STmp), b, w);
        return inverted;
    }

    struct JumpTable {
        Inst* v;
        i64 min;
        u64 range;
        Block* dflt;
        Vec<Block*> targets;
        bool in_range = false;
    };
    Vec<i32> jt_of_;
    bool is_table_root(const Block* b) const { return !jt_of_.empty() && jt_of_[b->id] >= 0; }
    Vec<u8> table_block_;
    Vec<JumpTable> jump_tables_;
    void find_jump_tables() {
        if (f_.switches.empty()) return;
        jt_of_.assign(f_.blocks.size(), -1);
        table_block_.assign(f_.blocks.size(), 0);
        jump_tables_.clear();
        for (Block* b : f_.blocks) {
            Inst* t = b->terminator();
            if (!t || t->op != Op::Switch) continue;
            JumpTargets tt = jump_targets(f_, t);
            bool signed_min = tt.wraps && t->ops[0]->ty != Ty::I64;
            JumpTable jt{t->ops[0], signed_min ? i32(u32(tt.min)) : i64(tt.min),
                         tt.targets.size(), b->succs[0], std::move(tt.targets),
                         f_.switches[t->imm].in_range || (opt_ && never_reached(b->succs[0]))};
            jt_of_[b->id] = i32(jump_tables_.size());
            for (Block* x : b->succs) table_block_[x->id] = 1;
            jump_tables_.push_back(std::move(jt));
        }
    }
    bool shares_slot_rmw32(const Inst* v) const {
        return v->ty == Ty::I32 && is_alu(v->op) && !home_loc_.empty() && home_loc_[v->id] < 0
            && home_loc_[v->id] != no_loc && home_loc_[v->ops[0]->id] == home_loc_[v->id];
    }
    bool upper_read(const Inst* v) const {
        PhiPath path;
        int budget = 64;
        return upper_read(v, path, budget);
    }
    bool upper_read(const Inst* v, PhiPath& path, int& budget) const {
        return any_of(uses_[v->id], [&](const Inst* u) {
            auto f = skip_[u->id];
            if ((f == Fold::LowBits && u->op == Op::ZExt) || f == Fold::Rol16Ext || f == Fold::ByteSwap16) return true;
            if ((u->op != Op::Phi && u->op != Op::Select) || std::count(path.phi, path.phi + path.n, u)) return false;
            if (path.n == 6 || --budget < 0) return true;
            path.phi[path.n++] = u;
            bool r = upper_read(u, path, budget);
            --path.n;
            return r;
        });
    }
    static bool is_pow2_divisor(const Inst* y) { return y->imm > 1 && (y->imm & (y->imm - 1)) == 0; }
    bool zero_upper(Inst* v) const {
        PhiPath seen;
        return zero_upper(v, seen);
    }
    bool zero_upper(Inst* v, PhiPath& seen) const {
        if (v->op == Op::Phi && v->ty == Ty::I32 && skip_[v->id] == Fold::None) {
            for (int k = 0; k < seen.n; ++k)
                if (seen.phi[k] == v) return true;
            if (seen.n == 6) return false;
            seen.phi[seen.n++] = v;
            return std::all_of(v->ops.begin(), v->ops.end(), [&](Inst* o) {
                return (o->op == Op::Const && o->imm >= 0) || zero_upper(o, seen);
            });
        }
        if (v->op == Op::Select && v->ty == Ty::I32 && skip_[v->id] == Fold::None && seen.n < 6) {
            seen.phi[seen.n++] = v;
            auto ok = [&](Inst* o) { return (o->op == Op::Const && o->imm >= 0) || zero_upper(o, seen); };
            return ok(v->ops[1]) && ok(v->ops[2])
                && (!v->ops[1]->is_const() || !v->ops[2]->is_const() || is_compare(v->ops[0]->op));
        }
        return v->ty == Ty::I32 && skip_[v->id] == Fold::None && !shares_slot_rmw32(v)
            && (v->op == Op::Load || is_carry_arith(v->op) || v->op == Op::Carry || v->op == Op::And || v->op == Op::Or || v->op == Op::Xor || v->op == Op::Shr
                || v->op == Op::Add || v->op == Op::Sub || v->op == Op::Mul || v->op == Op::Shl
                || v->op == Op::Sar || (v->op == Op::Bitcast && is_xmm_ty(v->ops[0]->ty))
                || v->op == Op::VToInt || v->op == Op::ZExt8 || v->op == Op::ZExt16 || v->op == Op::SExt8
                || v->op == Op::SExt16
                || v->op == Op::Popcnt || (v->op == Op::Ctz && bmi_) || (v->op == Op::Clz && lzcnt_)
                || (is_div(v->op) && (!v->ops[1]->is_const() || is_pow2_divisor(v->ops[1])))
                || (is_compare(v->op) && !(opt_ && byte_bool_compare(v))));
    }

    void emit_jump_table(const JumpTable& jt) {
        bool w = jt.v->ty == Ty::I64;
        Reg x = get_gpr(jt.v, R11);
        Reg index_reg = !jt.min && x != R11 && (w || zero_upper(jt.v)) ? x : R11;
        if (jt.min && fits_i32(-jt.min)) {
            a_.lea(R11, Mem{static_cast<i8>(x), NoReg, 1, i32(-jt.min)}, w);
        } else {
            if (index_reg == R11) a_.mov_rr(R11, x, w);
            if (jt.min) a_.alu_ri(Alu::Sub, R11, i32(jt.min), w);
        }
        if (!jt.in_range) {
            a_.alu_ri(Alu::Cmp, index_reg, i32(jt.range - 1), w);
            jump_block(CA, jump_target_[jt.dflt->id]);
        }
        usize table_disp;
        if (pie_) {
            Reg t = index_reg != R11 ? R11 : base_tmp(Mem{R11, NoReg, 1, 0});
            a_.rip_rel = true;
            a_.lea(t, Mem{NoReg, NoReg, 1, 0});
            a_.rip_rel = false;
            table_disp = a_.last_abs_disp;
            a_.alu_rm(Alu::Add, t, Mem{t, index_reg, 8, 0}, true);
            if (base_saved_) a_.mov_rr(R11, exchange(t, R11), true);
            release_base_tmp();
            a_.rr({0xFF}, 4, t, false);
        } else {
            a_.rm({0xFF}, 4, Mem{NoReg, index_reg, 8, 0}, false);
            table_disp = a_.last_abs_disp;
        }
        table_jmp_end_ = a_.here();
        table_jmp_abs_ = u32(out_.abs.size()) + 1;
        usize pad = a_.pos();
        while (a_.pos() % 8) a_.byte(0xCC);
        usize table = a_.pos();
        table_pads_.push_back({pad, table});
        out_.abs.push_back(
            {static_cast<u32>(table_disp), -1, i64(table), false, false, false, false, true, pie_}
        );
        for (Block* t : jt.targets) {
            table_fix_.push_back({a_.pos(), table, jump_target_[t->id]});
            a_.u32le(0);
            a_.u32le(0);
        }
    }
    struct TableFix {
        usize at, base;
        Block* target;
    };
    Vec<TableFix> table_fix_;

    void cond_branch(Inst* br, Block* next) {
        branch_from_ = br->block;
        Block* t = br->block->succs[0];
        Block* f = br->block->succs[1];
        Inst* c = br->ops[0];
        if (c->op == Op::Ovf && skip_[c->id] == Fold::Fused) {
            branch(emit_ovf(c), t, f, next);
            return;
        }
        if (skip_[c->id] == Fold::Fused && skip_[c->ops[0]->id] == Fold::Rmw
            && contains(rmw_flag_cmps_, c)) {
            branch(c->op == Op::Slt ? CS : c->op == Op::Sge ? CNS : c->op == Op::Eq ? CE : CNE, t, f, next);
            return;
        }
        if (skip_[c->id] == Fold::Fused && skip_[c->ops[0]->id] == Fold::MaskTest) {
            mask_into_k1(c->ops[0]);
            a_.kortestq(1, 1);
            branch(c->op == Op::Eq ? CE : CNE, t, f, next);
            return;
        }
        if (skip_[c->id] == Fold::Fused && skip_[c->ops[0]->id] == Fold::PTestFlags) {
            u32 held = tmps_taken();
            Cond cc = emit_ptest(c->ops[0]);
            if (tmps_taken() & ~held) release_tmps_taken(held);
            branch(c->op == Op::Ne ? cc : invert(cc), t, f, next);
            return;
        }
        if (skip_[c->id] == Fold::Fused && flags_reusable(c, br->block)) {
            branch(int_cond(cmp_swapped_ ? swap_cmp(c->op) : c->op), t, f, next);
            flags_block_ = br->block;
            flags_end_ = a_.here();
            return;
        }
        if (skip_[c->id] == Fold::Fused) {
            Cond cc = emit_compare(c);
            if (cmp_inst_ == c && cmp_end_ == a_.here()) {
                branch(cc, t, f, next);
                flags_cmp_ = c;
                flags_block_ = br->block;
                flags_end_ = a_.here();
                return;
            }
            if ((c->op == Op::FEq || c->op == Op::FNe) && c->ops[0] == c->ops[1]) {
                branch(c->op == Op::FEq ? CNP : CP, t, f, next);
                return;
            }
            if (c->op == Op::FEq) {
                jump_block(CP, f);
                branch(CE, t, f, next);
                return;
            }
            if (c->op == Op::FNe) {
                jump_block(CP, t);
                branch(CNE, t, f, next);
                return;
            }
            branch(cc, t, f, next);
            return;
        }
        if (c->op == Op::Const) {
            jump_to(c->imm ? t : f, next);
            return;
        }
        while (skip_[c->id] == Fold::SplitCond) {
            bool is_and = c->op == Op::And;
            condition_jumps(c->ops[0], is_and, is_and ? f : t);
            c = c->ops[1];
        }
        if (skip_[c->id] == Fold::Fused) {
            branch(emit_compare(c), t, f, next);
            return;
        }
        if (skip_[c->id] == Fold::TestCond) {
            u64 m = test_mask(c);
            if (MemRef xm; folded_load(c->ops[0], xm)) {
                emit_test_mem(xm, m);
            } else {
                Reg rv = get_gpr(c->ops[0], STmp);
                a_.test_ri(rv, i32(m));
            }
            release_tmps();
            branch(CNE, t, f, next);
            return;
        }
        if (c == zf_val_ && zf_holds()) {
            branch(CNE, t, f, next);
            return;
        }
        Reg r = get_gpr(c, STmp);
        a_.test_rr(r, r, c->ty == Ty::I64);
        release_tmps();
        branch(CNE, t, f, next);
    }
    void emit_test_mem(MemRef xm, u64 m) {
        if (one_byte_mask(m)) {
            int k = __builtin_ctzll(m) / 8;
            xm.m.disp += k;
            with_mem(xm, [&](const Mem& mem) {
                a_.rm({0xF6}, 0, mem, false);
                a_.byte(u8(m >> (8 * k)));
            });
        } else {
            with_mem(xm, [&](const Mem& mem) {
                a_.rm({0xF7}, 0, mem, false);
                a_.u32le(u32(m));
            });
        }
    }
    void condition_jumps(Inst* c, bool on_false, Block* to) {
        if (skip_[c->id] == Fold::SplitCond) {
            for (Inst* o : c->ops) condition_jumps(o, on_false, to);
            return;
        }
        Cond cc;
        if (skip_[c->id] == Fold::Fused) {
            cc = emit_compare(c);
        } else {
            Reg r = get_gpr(c, STmp);
            a_.test_rr(r, r, c->ty == Ty::I64);
            release_tmps();
            cc = CNE;
        }
        jump_block(on_false ? invert(cc) : cc, jump_target_[to->id]);
    }

    void prologue() {
        if (!omit_fp_) {
            a_.push(RBP);
            if (dbg_) [[unlikely]] cfi(dw_rsp, 16, 1);
            a_.mov_rr(RBP, RSP, true);
            if (dbg_) [[unlikely]] cfi(dw_rbp, 16, 1);
        }
        for (usize k = 0; k < saved_regs_.size(); ++k) {
            a_.push(saved_regs_[k]);
            if (dbg_) [[unlikely]] cfi_saved(k + 1, 0);
        }
        grow_frame(i32(frame_size_));
        if (ssp_) {
            a_.rm({0x8B}, R11, tcb_canary, true, false, tcb_prefix);
            a_.mov_mr(frame_mem(canary_off_), R11, 8);
        }
        if (dbg_) [[unlikely]] cfi_frame(true);
    }
    void grow_frame(i32 n) {
        constexpr i32 page = 4096;
        auto probe = [&] {
            a_.alu_ri(Alu::Sub, RSP, page, true);
            a_.alu_mi(Alu::Or, Mem{RSP, NoReg, 1, 0}, 0, false);
        };
        if (n > 16 * page && (!wrap_ || r11_unused())) {
            a_.lea(R11, Mem{RSP, NoReg, 1, -(n & -page)});
            usize top = a_.pos();
            probe();
            a_.alu_rr(Alu::Cmp, RSP, R11, true);
            pos_fix_.push_back({a_.jcc(CNE), top});
            n &= page - 1;
        }
        for (; n > page; n -= page) probe();
        if (n) a_.alu_ri(Alu::Sub, RSP, n, true);
        if (target_os_windows && n > page - 16) a_.alu_mi(Alu::Cmp, Mem{RSP, NoReg, 1, 0}, 0, false);
    }
    void epilogue() {
        leave_avx();
        if (framed_) leave_frame();
        a_.ret();
        if (dbg_) [[unlikely]] cfi_frame(framed_);
    }
    void leave_frame() {
        if (ssp_) {
            a_.mov_rm(R11, frame_mem(canary_off_), true);
            a_.rm({0x33}, R11, tcb_canary, true, false, tcb_prefix);
            out_.calls.push_back({a_.jcc(CNE), ssp_fail_});
        }
        if (omit_fp_) {
            restore();
            return;
        }
        if (!saved_regs_.empty()) a_.lea(RSP, Mem{RBP, NoReg, 1, -i32(saved_regs_.size()) * 8});
        else a_.mov_rr(RSP, RBP, true);
        pop_saved();
        a_.pop(RBP);
        if (dbg_) [[unlikely]] cfi(dw_rsp, 8, 0);
    }
    static inline const ThinVec<Function*> no_table_;
    bool tail_call(const Inst* c) const {
        if ((!opt_ && !o0_tail(c)) || c->op != Op::Call || !c->callee || has_stack_args(c)) return false;
        const Vec<Inst*>& in = c->block->insts;
        usize n = in.size();
        const Inst* hi = n >= 3 && in[n - 2]->op == Op::CallHi && in[n - 2]->ops[0] == c ? in[n - 2] : nullptr;
        usize vals = hi ? 2 : 1;
        if (n < vals + 1 || in[n - 1 - vals] != c) return false;
        const Inst* r = in[n - 1];
        if (r->op == Op::Br) {
            const Block* m = c->block->succs[0];
            const Vec<Inst*>& mi = m->insts;
            if (mi.size() == 1 && mi[0]->op == Op::Ret && mi[0]->ops.empty()) return !hi && tail_frame_ok(c);
            if (mi.size() != vals + 1 || mi[vals]->op != Op::Ret || mi[vals]->ops.size() != vals) return false;
            usize p = pred_index(m, c->block);
            for (usize k = 0; k < vals; k++)
                if (mi[k]->op != Op::Phi || mi[vals]->ops[k] != mi[k] || mi[k]->ops[p] != (k ? hi : c)) return false;
            return tail_frame_ok(c);
        }
        if (r->op != Op::Ret || r->ops.size() > vals || (!r->ops.empty() && r->ops.size() != vals)) return false;
        if (!r->ops.empty() && (r->ops[0] != c || (hi && r->ops[1] != hi))) return false;
        return tail_frame_ok(c);
    }
    bool jumped(const Inst* prev, const Block* b) const {
        if (!prev || prev->block != b) return false;
        return tail_call(prev->op == Op::CallHi ? prev->ops[0] : prev);
    }
    bool tail_frame_ok(const Inst* c) const {
        const String& name = c->callee->name;
        if (f_.calls_setjmp || IR::returns_twice(name)) return false;
        return !allocas_escape();
    }
    [[gnu::noinline]] static bool o0_tail(const Inst* c) { return c->musttail && !o0_dispatch(c); }
    static bool o0_dispatch(const Inst* c) {
        return c->callee && c->callee->dispatch_arg >= 0 && c->callee->fnptr_table.empty();
    }
    [[gnu::noinline]] void note_musttail(ThinVec<MustTail>& list) {
        for (const Block* b : f_.blocks)
            for (const Inst* c : b->insts) {
                if (c->op != Op::Call || !c->musttail || c->dead || tail_call(c)) continue;
                const String* name = c->callee ? &c->callee->name : nullptr;
                missed_tail(list, c, !name ? TailMiss::Other : !opt_ && o0_dispatch(c) ? TailMiss::PointerAtO0
                    : has_stack_args(c) ? TailMiss::StackArgs
                    : f_.calls_setjmp || IR::returns_twice(*name) ? TailMiss::Setjmp
                    : !tail_frame_ok(c) ? TailMiss::LocalAddress : TailMiss::WorkAfter);
            }
    }
    bool allocas_escape() const {
        if (allocas_escape_ < 0) {
            allocas_escape_ = 0;
            Vec<Inst*> work;
            for (Inst* i : f_.blocks[0]->insts)
                if (i->op == Op::Alloca) work.push_back(i);
            while (!work.empty() && !allocas_escape_) {
                Inst* a = work.back();
                work.pop_back();
                for (Inst* u : uses_[a->id]) {
                    if (u->op == Op::Load || (u->op == Op::Store && u->ops[1] != a)) continue;
                    if (u->op == Op::MemCopy || (u->op == Op::VMem && vmem_address(u, a))) continue;
                    if (u->op == Op::Add && u->ops[0] != u->ops[1]) {
                        work.push_back(u);
                        continue;
                    }
                    allocas_escape_ = 1;
                    break;
                }
            }
        }
        return allocas_escape_;
    }

    Block* wrap_ = nullptr;
    Vec<u8> wrap_roots_;
    Vec<u8> framed_blocks_;
    Vec<u8> restore_at_;

    void shrink_wrap() {
        if (!opt_ || !omit_fp_ || ssp_ || (saved_regs_.empty() && !frame_size_)) return;
        Vec<u8> in;
        Vec<Block*> roots;
        const Vec<u8>& hard = frame_required();
        bool any_hard = contains(hard, 1);
        if (hard[0] || (any_hard && !wrap_regions(hard, in, roots)))
            return;
        Vec<u8> need;
        if (saved_regs_.empty() && !stack_params() && !any_hard) {
            need = blocks_needing_frame(true);
            if (!contains(need, 1)) {
                frame_size_ = 0;
                return;
            }
        }
        bool def_slots = any_def_slot_;
        any_def_slot_ = false;
        if (need.empty() || (def_slots && any_split_))
            need = blocks_needing_frame(true);
        if (!wrap_regions(need, in, roots)) {
            any_def_slot_ = def_slots;
            return;
        }
        if (any_of(roots, [&](const Block* r) { return carry_in(r); })) {
            any_def_slot_ = def_slots;
            return;
        }
        wrap_ = roots[0], framed_blocks_ = std::move(in);
        wrap_roots_.assign(f_.blocks.size(), 0);
        for (Block* r : roots) wrap_roots_[r->id] = 1;
        restore_at_.assign(f_.blocks.size(), 0);
        for (auto [x, y] : exits_) restore_at_[edge_owner(x, y)->id] = 1;
    }
    void restore() {
        if (frame_size_ && keep_flags_) a_.lea(RSP, Mem{RSP, NoReg, 1, i32(frame_size_)});
        else if (frame_size_) a_.alu_ri(Alu::Add, RSP, i32(frame_size_), true);
        if (dbg_) [[unlikely]] cfi_saved(saved_regs_.size(), 0);
        pop_saved();
    }
    void pop_saved() {
        for (usize k = saved_regs_.size(); k-- > 0;) {
            a_.pop(saved_regs_[k]);
            if (dbg_) [[unlikely]] cfi_saved(k, 0);
        }
    }

    static constexpr u8 dw_rbp = 6, dw_rsp = 7;
    static u8 dwarf_reg(Reg r) {
        constexpr u8 low[8] = {0, 2, 1, 3, 7, 6, 4, 5};
        return r < 8 ? low[r] : u8(r);
    }
    u32 last_line_ = 0;
    void note_line(const Inst* i) {
        u32 l = usize(i->id) < f_.lines.size() ? f_.lines[i->id] : 0;
        if (!l || l == last_line_) return;
        last_line_ = l;
        u32 at = u32(a_.here());
        if (!out_.dbg->lines.empty() && out_.dbg->lines.back().first == at) out_.dbg->lines.back().second = l;
        else out_.dbg->lines.push_back({at, l});
    }
    void cfi_saves() {
        out_.dbg->has_cfi = true;
        i16 off = -16;
        if (!omit_fp_) out_.dbg->saves.push_back({dw_rbp, off}), off = i16(off - 8);
        for (Reg r : saved_regs_) out_.dbg->saves.push_back({dwarf_reg(r), off}), off = i16(off - 8);
        if (f_.decl_line) out_.dbg->lines.push_back({0, f_.decl_line}), last_line_ = f_.decl_line;
    }
    void cfi(u8 reg, i32 off, usize saved) {
        CfiRow r{u32(a_.here()), off, reg, u8(saved)};
        Vec<CfiRow>& v = out_.dbg->cfi;
        if (!v.empty() && v.back().at == r.at) v.pop_back();
        CfiRow prev = v.empty() ? CfiRow{0, 8, dw_rsp, 0} : v.back();
        if (prev.cfa_reg != r.cfa_reg || prev.cfa_off != r.cfa_off || prev.saved != r.saved) v.push_back(r);
    }
    void cfi_saved(usize k, i32 extra) {
        if (!omit_fp_) cfi(dw_rbp, 16, k + 1);
        else cfi(dw_rsp, 8 + 8 * i32(k) + extra, k);
    }
    void cfi_frame(bool framed) {
        if (!framed) cfi(dw_rsp, 8, 0);
        else cfi_saved(saved_regs_.size(), i32(frame_size_));
    }
    Vec<u8> frame_required_by_block_;
    const Vec<u8>& frame_required() {
        usize nb = f_.blocks.size();
        if (frame_required_by_block_.empty()) {
            frame_required_by_block_.assign(nb, 0);
            bool allocas = any_of(f_.blocks[0]->insts, [](const Inst* i) { return i->op == Op::Alloca; });
            for (Block* b : f_.blocks) {
                for (Inst* i : b->insts)
                    if ((i->op == Op::Call && !tail_call(i)) || (i->op == Op::Syscall && !is_inline_atomic_op(i))
                        || (allocas && !skip_[i->id] && (i->op == Op::Alloca || reads_frame(i)))) {
                        frame_required_by_block_[b->id] = 1;
                        break;
                    }
                if (allocas)
                    for (Block* s : b->succs) {
                        usize k = pred_index(s, b);
                        for (Inst* phi : s->phis())
                            if (phi->ops[k]->op == Op::Alloca) frame_required_by_block_[b->id] = 1;
                    }
            }
        }
        return frame_required_by_block_;
    }
    Vec<u8> blocks_needing_frame(bool locations) {
        const Vec<u8>& hard = frame_required();
        if (!locations) return hard;
        usize nb = f_.blocks.size();
        Vec<u8> need = hard;
        auto frame_loc = [&](i32 l) { return l != no_loc && (l < 0 || rf_->preserved(l)); };
        Vec<i32> depth(nb + 1, 0);
        auto slotless = [&](usize v) {
            if (v < remat_.size()) return remat_[v] == RematValue;
            i32 p = intervals_[v].parent;
            return p >= 0 && usize(p) < remat_.size() && remat_[p] == RematLoopChild;
        };
        for (usize v = 0; v < intervals_.size(); ++v) {
            if (!frame_loc(loc_[v]) || (loc_[v] < 0 && slotless(v))) continue;
            auto first = block_from_.begin(), past = block_from_.begin();
            for (const LiveRange& r : intervals_[v].ranges) {
                first = lower_bound_from(first, block_from_.end(), r.from, [](i32 e, i32 p) { return e <= p; });
                past = lower_bound_from(past, block_from_.end(), r.to, std::less<i32>());
                ++depth[first - 1 - block_from_.begin()];
                --depth[past - block_from_.begin()];
            }
        }
        for (i32 k = 0, run = 0; k < i32(nb); ++k) {
            run += depth[k];
            if (run > 0) need[k] = 1;
        }
        for (Block* b : f_.blocks)
            for (Block* s : b->succs) {
                if (any_split_ && block_regions_[b->id] != block_regions_[s->id]) {
                    fwd_moves_.clear(), split_moves(b, s, fwd_moves_);
                    if (!fwd_moves_.empty()) need[edge_owner(b, s)->id] = 1;
                }
                for (Inst* phi : s->phis())
                    if (frame_loc(loc_[phi->id])) need[b->id] = 1;
            }
        return need;
    }
    static constexpr bool follow_outer_part = false, frameless_outside = false, freq_weights = false;
    bool stack_params() const { return contains(param_reg_, NoReg); }
    bool frame_can_move() const { return omit_fp_ && has_calls_; }

    bool fast_exit_op(Inst* i) {
        if (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) return i->ty != Ty::V128 && is_imm32(i->ops[1]);
#define FTL_FAST(b) \
    (b(Op::Mul) | b(Op::Copy) | b(Op::Const) | b(Op::FConst) | b(Op::Load) | b(Op::FAdd) | b(Op::FSub) | b(Op::FMul))
        if (is_int_alu(i->op) || op_in(i->op, FTL_FAST(op_bit_lo), FTL_FAST(op_bit_hi)))
            return i->ty == Ty::I32 || i->ty == Ty::I64 || i->ty == Ty::F64;
#undef FTL_FAST
        switch (i->op) {
            case Op::Alloca:
            case Op::StrAddr: return true;
            case Op::GlobalAddr: return !is_tls_addr(i);
            default: return false;
        }
    }
    bool reads_frame(Inst* i) {
        for (Inst* o : i->ops) {
            if (o->op == Op::Alloca) return true;
            if (o != i && Fold::reads_operands(skip_[o->id]) && reads_frame(o)) return true;
        }
        return false;
    }
    Vec<usize> emit_fast_exit() {
        Vec<usize> fix;
        if (!opt_ || (omit_fp_ && saved_regs_.empty())) return fix;
        usize nb = f_.blocks.size();
        struct Step {
            Inst* i;
            Block* pred;
        };
        Vec<Step> seq;
        Vec<u8> seen(nb, 0);
        Block* b = f_.blocks[0];
        Block* prev = nullptr;
        Inst* br = nullptr;
        for (int steps = 0; steps < 4 && !br; ++steps) {
            if (seen[b->id]) return fix;
            seen[b->id] = 1;
            for (Inst* i : b->insts) seq.push_back({i, prev});
            Inst* t = b->terminator();
            if (!t) return fix;
            if (t->op == Op::CondBr) br = t;
            else if (t->op == Op::Br) prev = b, b = b->succs[0];
            else return fix;
        }
        if (!br || br->block->loop_depth > 0) return fix;
        Inst* c = br->ops[0];
        if (c->op == Op::Const || c->op == Op::FEq || c->op == Op::FNe) return fix;
        if (Fold::Kind k = skip_[c->id];
            k != Fold::None && k != Fold::Fused && (k != Fold::TestCond || skip_[c->ops[0]->id] != Fold::None))
            return fix;
        usize path_len = seq.size();
        int ret_side = -1;
        for (int side = 0; side < 2 && ret_side < 0; ++side) {
            seq.resize(path_len);
            Vec<u8> seen2 = seen;
            Block* s = br->block->succs[side];
            Block* p = br->block;
            for (int steps = 0; steps < 3; ++steps) {
                if (seen2[s->id]) break;
                seen2[s->id] = 1;
                for (Inst* i : s->insts) seq.push_back({i, p});
                Inst* t = s->terminator();
                if (!t) break;
                if (t->op == Op::Ret) {
                    ret_side = side;
                    break;
                }
                if (t->op != Op::Br) break;
                p = s;
                s = s->succs[0];
            }
        }
        if (ret_side < 0) return fix;
        usize n = usize(f_.next_id);
        Vec<u8> needed(n, 0);
        bool ok = true;
        int count = 0, path_count = 0;
        auto mark = [&](Inst* o) { needed[o->id] = 1; };
        auto phi_operand = [&](const Step& st) {
            usize k = pred_index(st.i->block, st.pred);
            return k == SIZE_MAX ? nullptr : st.i->ops[k];
        };
        for (usize k = seq.size(); k-- > 0 && ok;) {
            Inst* i = seq[k].i;
            if (i->op == Op::Ret || i->op == Op::CondBr) {
                if (i == br && skip_[c->id] == Fold::Fused && reads_frame(c)) ok = false;
                if (!i->ops.empty() && i->op == Op::Ret
                    && ((skip_[i->ops[0]->id] == Fold::Remat && i->ops[0]->op == Op::Alloca) || i->ops.size() > 1))
                    ok = false;
                for_each_use(i, mark);
            } else if (i->op == Op::Phi) {
                if (!needed[i->id]) continue;
                Inst* o = phi_operand(seq[k]);
                if (!o || (skip_[o->id] == Fold::Remat && o->op == Op::Alloca) || (skip_[o->id] != Fold::None && skip_[o->id] != Fold::Remat))
                    ok = false;
                else if (skip_[o->id] == Fold::None) mark(o);
            } else if (i->op == Op::Br || i->op == Op::Arg) {
                continue;
            } else if (i->op == Op::Store && k >= path_len && !skip_[i->id]) {
                if (reads_frame(i) || is_vec_ty(i->mem)) ok = false;
                needed[i->id] = 1;
                ++count;
                for_each_use(i, mark);
            } else if (!fast_exit_op(i)) {
                ok = false;
            } else if (!skip_[i->id] && needed[i->id]) {
                if (reads_frame(i)) ok = false;
                ++count;
                if (k < path_len) ++path_count;
                for_each_use(i, mark);
            }
        }
        if (!ok || count > 8 || path_count > 4) return fix;
        RegMask taken = 0;
        for (Reg r : param_reg_)
            if (r != NoReg) taken |= RegMask{1} << r;
        auto pick = [&](bool xmm) -> i32 {
            for (i8 r : rf_->order[xmm ? RegisterFile::Float : RegisterFile::Int])
                if (!rf_->preserved(r) && r != RAX && r != R11 && !(taken >> r & 1))
                    return taken |= RegMask{1} << r, r;
            return -1;
        };
        Vec<Pair<Inst*, i32>> over;
        Vec<u8> defined(n, 0);
        Vec<Inst*> phi_const;
        auto avail = [&](Inst* o) {
            if (!defined[o->id]) ok = false;
        };
        for (usize k = 0; k < seq.size() && ok; ++k) {
            Inst* i = seq[k].i;
            if (i->op == Op::Arg) {
                if (!needed[i->id]) continue;
                i32 r = param_reg_[i->imm];
                if (r < 0) ok = false;
                over.push_back({i, r});
                defined[i->id] = 1;
            } else if (i->op == Op::Phi) {
                if (!needed[i->id]) continue;
                Inst* o = phi_operand(seq[k]);
                if (skip_[o->id] == Fold::None) {
                    avail(o);
                    i32 r = -1;
                    for (auto& [v, rr] : over)
                        if (v == o) r = rr;
                    if (r < 0) ok = false;
                    over.push_back({i, r});
                } else {
                    i32 r = pick(is_xmm_ty(i->ty));
                    if (r < 0) ok = false;
                    over.push_back({i, r});
                    phi_const.push_back(i);
                }
                defined[i->id] = 1;
            } else if (i->op == Op::Ret || i->op == Op::CondBr) {
                for_each_use(i, avail);
                if (i->op == Op::CondBr && i != br) ok = false;
            } else if (i->op == Op::Store && !skip_[i->id] && needed[i->id]) {
                for_each_use(i, avail);
            } else if (i->op != Op::Br && !skip_[i->id] && needed[i->id]) {
                for_each_use(i, avail);
                i32 r = pick(is_xmm_ty(i->ty));
                if (r < 0) ok = false;
                over.push_back({i, r});
                defined[i->id] = 1;
            }
        }
        if (!ok) return fix;
        i32 xtmp_r = pick(true);
        i32 xs_r = xmm15_alloc_ ? pick(true) : XMM15;
        i32 gtmp_r = pick(false), base_r = pie_ ? pick(false) : 0;
        if (xtmp_r < 0 || xs_r < 0 || gtmp_r < 0 || base_r < 0) return fix;
        fast_base_ = static_cast<Reg>(base_r);
        fast_tmp_ = static_cast<Reg>(xtmp_r);
        fast_gpr_ = static_cast<Reg>(gtmp_r);
        fast_xs_ = static_cast<Reg>(xs_r);
        Vec<i32> saved;
        for (auto& [v, r] : over) saved.push_back(loc_[v->id]), loc_[v->id] = r;
        for (const Step& st : seq) {
            Inst* i = st.i;
            if (i->op == Op::Phi) {
                if (needed[i->id] && contains(phi_const, i))
                    move_to(reg_of(i), phi_operand(st));
            } else if (i == br) {
                Cond cc;
                if (skip_[c->id] == Fold::Fused) {
                    cc = emit_compare(c);
                } else if (skip_[c->id] == Fold::TestCond) {
                    a_.test_ri(reg_of(c->ops[0]), i32(test_mask(c)));
                    cc = CNE;
                } else {
                    Reg r = reg_of(c);
                    a_.test_rr(r, r, c->ty == Ty::I64);
                    cc = CNE;
                }
                fix.push_back(a_.jcc(ret_side == 0 ? invert(cc) : cc));
            } else if (i->op == Op::Ret) {
                if (!i->ops.empty()) move_to(sse_arg(i->ops[0]->ty) ? XMM0 : RAX, i->ops[0]);
                leave_avx();
                a_.ret();
            } else if (i->op != Op::Br && i->op != Op::Arg && !skip_[i->id] && needed[i->id]) {
                inst(i, nullptr);
            }
        }
        for (usize k = 0; k < over.size(); ++k) loc_[over[k].first->id] = saved[k];
        fast_tmp_ = fast_xs_ = NoReg;
        for (const Inst*& z : zext_bools_) z = nullptr;
        return fix;
    }

    static bool is_alu(Op op) {
        return op == Op::Add || op == Op::Or || op == Op::And || op == Op::Sub || op == Op::Xor;
    }
    static Alu alu_of(Op op) {
        switch (op) {
            case Op::Add: return Alu::Add;
            case Op::Or: return Alu::Or;
            case Op::And: return Alu::And;
            case Op::Sub: return Alu::Sub;
            case Op::Xor: return Alu::Xor;
            default: fatal("internal: x64: alu_of {} in {}", op_name(op), codegen_fn);
        }
    }

    static bool is_carry_arith(Op op) { return op == Op::AddC || op == Op::SubB; }
    bool keeps_flags(const Inst* i) const {
        if (skip_[i->id]) return true;
        switch (i->op) {
            case Op::Const: case Op::GlobalAddr: return true;
            case Op::SExt: case Op::ZExt: case Op::Trunc: return !skip_[i->ops[0]->id];
            case Op::Load: return !is_vec_ty(i->ty) && !is_vec_ty(i->mem);
            case Op::Store: {
                Fold::Kind v = skip_[i->ops[1]->id];
                return !is_vec_ty(i->mem) && (v == Fold::None || v == Fold::Remat || v == Fold::LowBits);
            }
            default: return false;
        }
    }
    void keep_carries_in_flags() {
        flag_pass_.assign(skip_.size(), 0);
        for (Block* b : f_.blocks) {
            const Inst* open = nullptr;
            usize from = 0;
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (i->op == Op::Carry) {
                    open = k && b->insts[k - 1] == i->ops[0] ? i : nullptr, from = k;
                    flag_pass_[i->id] = FlagKeep;
                } else if (is_carry_arith(i->op)) {
                    if (open && i->ops.back() == open && i->ops.size() == 3) {
                        if (uses_[open->id].size() == 1) skip_[open->id] = Fold::CarryFlag;
                        for (; from < k; ++from) flag_pass_[b->insts[from]->id] = FlagKeep;
                        flag_pass_[i->id] = FlagUse;
                    } else if (!flag_pass_[i->id]) {
                        flag_pass_[i->id] = FlagKeep;
                    }
                    if (i->op == Op::AddC && i->imm == carry_seed) carry_around(b);
                    open = nullptr;
                } else if (open && !keeps_flags(i)) {
                    open = nullptr;
                }
            }
        }
    }
    void carry_around(const Block* p) {
        const Block* h = p->succs[0];
        auto pass = [&](const Inst* i) { flag_pass_[i->id] = FlagKeep; };
        usize first = 0, last = h->insts.size() - 1;
        for (; !is_carry_arith(h->insts[first]->op); ++first) pass(h->insts[first]);
        for (; !is_carry_arith(h->insts[last]->op); --last) pass(h->insts[last]);
        flag_pass_[h->insts[first]->id] = FlagUse;
        pass(p->insts.back()), pass(h->succs[0]->insts.back());
        for (const Inst* i : h->succs[1]->insts) {
            if (i->op != Op::Phi && i->op != Op::Const && i->op != Op::Carry) break;
            pass(i);
        }
    }
    void load_carry(const Inst* i) {
        Inst* c = i->ops.back();
        if (flag_pass_[i->id] == FlagUse) return;
        u32 held = tmps_taken();
        if (skip_[c->id] == Fold::Fused) {
            if (emit_carry_compare(c)) a_.byte(0xF5);
        } else if (c->is_const()) {
            a_.byte(c->imm & 1 ? 0xF9 : 0xF8);
        } else {
            if (spilled(c)) a_.rm({0x0F, 0xBA}, 4, spill_mem(loc_[c->id]), false);
            else a_.rr({0x0F, 0xBA}, 4, get_gpr(c, STmp), false);
            a_.byte(0);
        }
        if (tmps_taken() & ~held) release_tmps_taken(held);
    }
    void carry_arith(Inst* i) {
        bool sub = i->op == Op::SubB, in = i->ops.size() != 2 || i->imm == carry_looped, w = i->ty == Ty::I64;
        if (in) load_carry(i);
        if (i->imm == carry_seed) return;
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        Reg d = dest(i, STmp);
        if (!held_in(x, d) && (held_in(y, d) || (skip_[y->id] == Fold::LoadOperand && folded_load_uses(y, d)))) {
            if (!sub && held_in(y, d)) swap(x, y);
            else d = scratch1();
        }
        move_to(d, x);
        Alu op = sub ? (in ? Alu::Sbb : Alu::Sub) : in ? Alu::Adc : Alu::Add;
        if (MemRef ym; is_imm32(y)) a_.alu_ri(op, d, i32(y->imm), w);
        else if (in_memory(y, ym)) with_mem(ym, [&](const Mem& m) { a_.alu_rm(op, d, m, w); });
        else a_.alu_rr(op, d, get_gpr(y, GTmp), w);
        finish(i, d);
    }

    bool byte_bool_op(const Inst* u) const {
        if ((u->op != Op::And && u->op != Op::Or && u->op != Op::Xor) || u->ty != Ty::I32 || skip_[u->id]
            || carry_fused_[u->id] || u->ops[0] == u->ops[1])
            return false;
        for (const Inst* c : u->ops)
            if (!is_compare(c->op) || c->ty != Ty::I32 || uses_[c->id].size() != 1 || skip_[c->id]
                || carry_fused_[c->id])
                return false;
        return true;
    }
    bool byte_bool_compare(const Inst* c) const { return uses_[c->id].size() == 1 && byte_bool_op(uses_[c->id][0]); }
    bool byte_bool_zeroed(Inst* c) const {
        Inst* u = uses_[c->id][0];
        Inst* other = u->ops[0] == c ? u->ops[1] : u->ops[0];
        if (in_reg(u)) {
            if (held_in(c, reg_of(u))) return true;
            if (held_in(other, reg_of(u))) return false;
        }
        return u->ops[0] == c;
    }
    bool sym_operand(Inst* i, Reg d, Inst* s) {
        Inst* o = s == i->ops[1] ? i->ops[0] : i->ops[1];
        Fold::Kind of = skip_[o->id];
        bool flags = !ovf_src_.empty() && ovf_src_[i->id];
        MemRef b = mem_of(s, d);
        bool k = disp_const(o) && sym_disp(b, o->imm);
        if (i->op == Op::Add && !flags && (of == Fold::None || of == Fold::ScaledIndex || k)) {
            if (k && o->imm >= 0) {
                a_.mov_r_i32(d, u32(sym_placeholder));
                sym_imm_reloc(s, o->imm);
                finish(i, d);
                return true;
            }
            if (k) {
                b.m.disp = i32(o->imm);
            } else if (of == Fold::ScaledIndex) {
                Inst* ix = o;
                b.m.scale = lea_index(ix);
                b.m.index = get_gpr(ix, d);
            } else {
                b.m.base = get_gpr(o, d);
            }
            with_mem(b, [&](const Mem& m) { a_.lea(d, m, true); });
            finish(i, d);
            return true;
        }
        if (of == Fold::ScaledIndex) return false;
        move_to(d, o);
        Alu op = alu_of(i->op);
        a_.alu_ri(op, d, sym_placeholder, true);
        sym_imm_reloc(s);
        finish(i, d);
        zf_from(i);
        of_from(i);
        if (op == Alu::Sub) note_sub(i->ops[0], i->ops[1]);
        return true;
    }
    void int_binary(Inst* i) {
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        bool w = i->ty == Ty::I64;
        for (Inst** o : {&x, &y})
            if ((*o)->op == Op::ZExt && skip_[(*o)->id] == Fold::LowBits && in_reg((*o)->ops[0])) *o = (*o)->ops[0];
        if (keep_flags_ && i->op == Op::Add && is_imm32(y)) {
            Reg d = dest(i, STmp);
            if (y->imm == -1) {
                move_to(d, x);
                a_.rr({0xFF}, 1, d, w);
                finish(i, d);
                return zf_from(i);
            }
            a_.lea(d, Mem{get_gpr(x, d), NoReg, 1, i32(y->imm)}, w);
            return finish(i, d);
        }
        if (keep_flags_ && i->op == Op::Add) {
            Reg d = dest(i, STmp);
            u8 scale = lea_index(y);
            Reg ry = get_gpr(y, GTmp);
            a_.lea(d, Mem{get_gpr(x, STmp), ry, scale, 0}, w);
            return finish(i, d);
        }
        if (w && is_alu(i->op) && x != y && !skip_[x->id] && spilled(x) && loc_[i->id] == loc_[x->id]
            && (is_imm32(y) || (!skip_[y->id] && in_reg(y)))) {
            if (is_imm32(y)) a_.alu_mi(alu_of(i->op), spill_mem(loc_[x->id]), i32(y->imm), true);
            else a_.alu_mr(alu_of(i->op), spill_mem(loc_[x->id]), reg_of(y), true);
            return;
        }
        if (skip_[x->id] == Fold::BsrXor) {
            Reg d = dest(i, STmp);
            a_.bsr(d, get_gpr(x->ops[0], GTmp), w);
            return finish(i, d);
        }
        if (is_alu(i->op) || i->op == Op::Mul) dest_in_dying_operand(i);
        Reg d = dest(i, STmp);
        if (skip_[x->id] == Fold::LeaScaled) {
            Mem m = scaled_disp_mem(x, get_gpr(x->ops[0], d), y->imm);
            a_.lea(d, m, w);
            return finish(i, d);
        }
        if (int n = zext_mask_bytes(i); n && (skip_[x->id] == Fold::None || skip_[x->id] == Fold::LoadOperand)) {
            MemRef xm;
            if (folded_load(x, xm)) {
                with_mem(xm, [&](const Mem& m) { a_.load_ext(d, m, n, false, false); });
            } else {
                Reg s = get_gpr(x, d);
                if (n == 1) a_.movzx8(d, s);
                else if (n == 2) a_.movzx16(d, s);
                else a_.mov_rr(d, s, false);
            }
            return finish(i, d);
        }
        if (i->op == Op::And && (skip_[x->id] == Fold::AndnNot || skip_[y->id] == Fold::AndnNot)) {
            Inst* n = skip_[x->id] == Fold::AndnNot ? x : y;
            Inst* o = n == x ? y : x;
            if (in_reg(n->ops[0]) && skip_[o->id] == Fold::LoadOperand && o->mem == i->ty) {
                Reg rn = reg_of(n->ops[0]);
                at_addr(o->ops[0], STmp, [&](const Mem& m) { a_.vex_rm(2, 0, 0xF2, d, rn, m, false, w); });
                finish(i, d);
                return zf_from(i);
            }
            Reg ro = get_gpr(o, STmp);
            Reg rn = get_gpr(n->ops[0], GTmp);
            a_.vex_rr(2, 0, 0xF2, d, rn, ro, false, w);
            finish(i, d);
            return zf_from(i);
        }
        if ((i->op == Op::And || i->op == Op::Xor) && (skip_[x->id] == Fold::BlsOperand || skip_[y->id] == Fold::BlsOperand)) {
            Inst* n = skip_[x->id] == Fold::BlsOperand ? x : y;
            a_.vex_rr(2, 0, 0xF3, i->op == Op::Xor ? 2 : n->op == Op::Neg ? 3 : 1, d, get_gpr(n->ops[0], STmp), false, w);
            finish(i, d);
            if (i->op == Op::And) zf_from(i);
            return;
        }
        if (i->op == Op::And && (skip_[x->id] == Fold::BzhiMask || skip_[y->id] == Fold::BzhiMask)) {
            Inst* n = skip_[x->id] == Fold::BzhiMask ? x : y;
            Reg ro = get_gpr(n == x ? y : x, STmp);
            Reg rc = get_gpr(n->ops[0]->ops[1], GTmp);
            a_.vex_rr(2, 0, 0xF5, d, rc, ro, false, w);
            return finish(i, d);
        }
        if (i->op == Op::Add && (skip_[x->id] == Fold::Fused || skip_[y->id] == Fold::Fused)) {
            Inst* c = skip_[y->id] == Fold::Fused ? y : x;
            Inst* other = c == y ? x : y;
            while (c->op == Op::ZExt || c->op == Op::Trunc) c = c->ops[0];
            bool sbb = emit_carry_compare(c);
            keep_flags_ = true;
            move_to(d, other);
            keep_flags_ = false;
            a_.alu_ri(sbb ? Alu::Sbb : Alu::Adc, d, sbb ? -1 : 0, w);
            return finish(i, d);
        }
        if ((w || shares_slot_rmw32(i)) && i->op != Op::Mul && spilled(i) && spilled(x) && loc_[i->id] == loc_[x->id]
            && (is_imm32(y) || in_reg(y)) && (w || !upper_read(i))) {
            Alu op = alu_of(i->op);
            if (is_imm32(y)) a_.alu_mi(op, spill_mem(loc_[i->id]), i32(y->imm), w);
            else a_.alu_mr(op, spill_mem(loc_[i->id]), reg_of(y), w);
            zf_from(i, op == Alu::Add && is_imm32(y) && y->imm == -1);
            of_from(i);
            return;
        }
        bool negate = i->op == Op::Sub && x->op == Op::Const && x->imm == 0;
        if (x_copy_clobbers_y(x, y, d) && !negate) {
            if (is_commutative(i->op)) {
                swap(x, y);
            } else if (i->op == Op::Sub && (in_reg(x) || is_imm32(x) || spilled(x)) && try_scratch1(true) == NoReg) {
                a_.unary(Unary::Neg, d, w);
                if (is_imm32(x)) a_.alu_ri(Alu::Add, d, i32(x->imm), w);
                else if (spilled(x)) a_.alu_rm(Alu::Add, d, spill_mem(loc_[x->id]), w);
                else a_.alu_rr(Alu::Add, d, reg_of(x), w);
                return finish(i, d);
            } else {
                d = scratch1();
            }
        }
        if (skip_[y->id] == Fold::LoadOperand && folded_load_uses(y, d) && !held_in(x, d) && !negate) {
            if (is_commutative(i->op) && skip_[x->id] == Fold::LoadOperand && !folded_load_uses(x, d)) {
                swap(x, y);
            } else if (is_commutative(i->op) && in_reg(x)) {
                move_to(d, y);
                if (i->op == Op::Mul) a_.imul_rr(d, reg_of(x), w);
                else a_.alu_rr(alu_of(i->op), d, reg_of(x), w);
                finish(i, d);
                of_from(i);
                return;
            } else {
                d = scratch1();
            }
        }
        auto lea = [&](const Mem& m) {
            a_.lea(d, m, w);
            finish(i, d);
        };
        if ((i->op == Op::Add || i->op == Op::Sub) && w && x != y && (is_sym_imm(y) || (i->op == Op::Add && is_sym_imm(x)))
            && sym_operand(i, d, is_sym_imm(y) ? y : x))
            return;
        if (pie_ && i->op == Op::Add && w && disp_const(y) && skip_[x->id] == Fold::Remat && plain_symbol(x)
            && (ovf_src_.empty() || !ovf_src_[i->id])) {
            if (MemRef r = symbol_ref(x); sym_disp(r, y->imm)) {
                r.m.disp = i32(y->imm);
                with_mem(r, [&](const Mem& m) { a_.lea(d, m); });
                return finish(i, d);
            }
        }
        if (i->op == Op::Add && skip_[y->id] == Fold::ScaledIndex) {
            Inst* idx = y;
            u8 scale = lea_index(idx);
            Reg rb = get_gpr(idx, GTmp);
            Reg ra = get_gpr(x, rb == d ? STmp : d);
            return lea(Mem{ra, rb, scale, 0});
        }
        if (i->op == Op::Add && skip_[x->id] == Fold::LeaAdd) {
            Inst* a = x->ops[0];
            Inst* b = x->ops[1];
            u8 sc = lea_index(b);
            Reg ra = in_reg(a) ? reg_of(a) : held_in(b, d) ? scratch1() : d;
            if (!in_reg(a)) move_to(ra, a);
            Reg rb = in_reg(b) ? reg_of(b) : is_scratch1(ra) ? d : scratch1();
            if (!in_reg(b) && rb == ra) rb = scratch2();
            if (!in_reg(b)) move_to(rb, b);
            return lea(Mem{ra, rb, sc, i32(y->imm)});
        }
        bool flags = !ovf_src_.empty() && ovf_src_[i->id];
        if ((i->op == Op::Add || i->op == Op::Sub) && in_reg(x) && reg_of(x) != d && !flags) {
            if (is_imm32(y) && y->imm != INT32_MIN) {
                i32 disp = i32(i->op == Op::Add ? y->imm : -y->imm);
                return lea(Mem{reg_of(x), NoReg, 1, disp});
            }
            if (i->op == Op::Add && in_reg(y)) return lea(Mem{reg_of(x), reg_of(y), 1, 0});
        }
        if ((i->op == Op::Add || i->op == Op::Sub) && x->op == Op::Alloca && skip_[x->id] == Fold::Remat && is_imm32(y)
            && y->imm != INT32_MIN && !flags) {
            Mem m = frame_mem(alloca_off_[x->id]);
            if (!__builtin_add_overflow(m.disp, i32(i->op == Op::Add ? y->imm : -y->imm), &m.disp)) return lea(m);
        }
        if (i->op == Op::Mul && is_imm32(y) && (y->imm == 3 || y->imm == 5 || y->imm == 9) && !flags) {
            Reg rx = get_gpr(x, d);
            return lea(Mem{rx, rx, u8(y->imm - 1), 0});
        }
        if (i->op == Op::Mul && is_imm32(y) && y->imm > 6 && !flags && in_reg(x)) {
            u64 c = u64(y->imm);
            bool plus = c > 9 && ((c - 1) & (c - 2)) == 0, minus = ((c + 1) & c) == 0;
            if ((plus || minus) && on_recurrence(i)) {
                u8 k = u8(__builtin_ctzll(plus ? c - 1 : c + 1));
                Reg rx = reg_of(x);
                Reg t = rx == d ? try_scratch1() : rx;
                if (t != NoReg && (t != d || rx != d)) {
                    a_.mov_rr(rx == d ? t : d, rx, w);
                    a_.shift_i(Shift::Shl, d, k, w);
                    a_.alu_rr(plus ? Alu::Add : Alu::Sub, d, t, w);
                    return finish(i, d);
                }
            }
        }
        if (i->op == Op::Mul && is_imm32(y)) {
            MemRef xm;
            if (folded_load(x, xm))
                with_mem(xm, [&](const Mem& m) { a_.imul_rmi(d, m, i32(y->imm), w); });
            else a_.imul_rri(d, get_gpr(x, d), i32(y->imm), w);
            finish(i, d);
            of_from(i);
            return;
        }
        if (negate) {
            move_to(d, y);
            a_.unary(Unary::Neg, d, w);
            finish(i, d);
            of_from(i);
            note_sub(nullptr, y);
            return;
        }
        move_to(d, x);
        MemRef ym;
        if (i->op == Op::Mul) {
            if (in_memory(y, ym)) with_mem(ym, [&](const Mem& m) { a_.imul_rm(d, m, w); });
            else a_.imul_rr(d, get_gpr(y, GTmp), w);
            finish(i, d);
            of_from(i);
            return;
        } else {
            Alu op = alu_of(i->op);
            if (is_imm32(y)) a_.alu_ri(op, d, i32(y->imm), w);
            else if (in_memory(y, ym)) with_mem(ym, [&](const Mem& m) { a_.alu_rm(op, d, m, w); });
            else a_.alu_rr(op, d, get_gpr(y, GTmp), w);
            finish(i, d);
            zf_from(i, op == Alu::Add && is_imm32(y) && y->imm == -1);
            of_from(i);
            if (op == Alu::Sub) note_sub(x, y);
            return;
        }
    }

    static int vex_map(i64 enc) { return int((enc >> vop_map_shift) & 3) + 1; }
    static int vex_pp(i64 enc) {
        static const int pps[4] = {1, 3, 2, 0};
        return pps[(enc >> vop_prefix_shift) & 3];
    }
    u8 vex_op(i64 enc) const {
        u8 op = u8(enc);
        if (avx2_ || vex_map(enc) != 3 || !(enc & vop_l256)) return op;
        return op == 0x46 ? u8(0x06) : op == 0x38 || op == 0x39 ? u8(op - 0x20) : op;
    }
    void vex_encoded_mem(i64 enc, int reg, int vvvv, const Mem& m, int is4 = -1) {
        if (!(enc & vop_rev) && in_stored_reg(m)) return vex_encoded(enc, reg, vvvv, a_.xstored_reg, is4);
        KeepStored keep{a_, (enc & vop_rev) && m == a_.xstored ? int(a_.xstored_reg) : reg};
        a_.vex_rm(vex_map(enc), vex_pp(enc), vex_op(enc), reg, vvvv, m, enc & vop_l256, enc & vop_w);
        if (is4 >= 0) a_.byte(u8((is4 & 15) << 4));
        else if (enc & vop_has_imm) a_.byte(u8(enc >> vop_imm_shift));
    }
    void sse_encoded(i64 enc, int reg, int rm) {
        static const u8 prefixes[4] = {0x66, 0xF2, 0xF3, 0};
        u8 prefix = prefixes[(enc >> vop_prefix_shift) & 3];
        u8 op = u8(enc);
        switch ((enc >> vop_map_shift) & 3) {
            case 1: a_.rr({0x0F, 0x38, op}, reg, rm, false, false, prefix ? prefix : -1); break;
            case 2: a_.rr({0x0F, 0x3A, op}, reg, rm, false, false, prefix ? prefix : -1); break;
            default: a_.rr({0x0F, op}, reg, rm, false, false, prefix ? prefix : -1); break;
        }
        if (enc & vop_has_imm) a_.byte(u8(enc >> vop_imm_shift));
    }
    void vex_encoded(i64 enc, int reg, int vvvv, int rm, int is4 = -1) {
        KeepStored keep{a_, enc & vop_rev ? rm : enc & vop_ext_form ? vvvv : reg};
        a_.vex_rr(vex_map(enc), vex_pp(enc), vex_op(enc), reg, vvvv, rm, enc & vop_l256, enc & vop_w);
        if (is4 >= 0) a_.byte(u8((is4 & 15) << 4));
        else if (enc & vop_has_imm) a_.byte(u8(enc >> vop_imm_shift));
    }
    void evex_encoded(i64 enc, int reg, int vvvv, int rm, bool masked) {
        int map = vex_map(enc), pp = vex_pp(enc);
        int ll = enc & vop_l512 ? 2 : enc & vop_l256 ? 1 : 0;
        if (enc & vop_er) ll = int((enc >> vop_rc_shift) & 3);
        a_.evex_rr(map, pp, u8(enc), reg, vvvv, rm, ll, enc & vop_w, masked ? kmask_ : 0,
                   masked && (enc & vop_kzero), enc & vop_er);
        if (enc & vop_has_imm) a_.byte(u8(enc >> vop_imm_shift));
    }
    static Inst* mask_operand(const Inst* u) {
        if (u->op != Op::VOp || !(u->imm & vop_kmask)) return nullptr;
        return u->imm & (vop_kzero | vop_kdst) ? u->ops.back() : u->ops[u->ops.size() - 2];
    }
    void find_k1_only() {
        k1_only_.assign(usize(f_.next_id), 0);
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* d = b->insts[k];
                if (d->op != Op::VOp || !(d->imm & vop_kdst) || skip_[d->id] || uses_[d->id].empty()) continue;
                usize left = uses_[d->id].size();
                bool ok = true;
                for (usize j = k + 1; j < b->insts.size() && left && ok; ++j) {
                    Inst* u = b->insts[j];
                    usize n = usize(std::ranges::count(u->ops, d));
                    if (n) ok = n == 1 && mask_operand(u) == d, left -= n;
                    bool writes = u->op == Op::VMem || u->op == Op::Syscall || calls(u)
                                  || (u->op == Op::VOp && ((u->imm & vop_kdst) || ((u->imm & vop_kmask) && !n)));
                    if (left && writes) ok = false;
                }
                k1_only_[d->id] = ok && !left;
            }
    }
    static i64 blendm_of(i64 enc) {
        int op = int(enc & 0xFF), pre = int((enc >> vop_prefix_shift) & 3);
        if ((enc >> vop_map_shift) & 3 || !(enc & vop_unary) || (enc & vop_has_imm)) return 0;
        int b = op == 0x6F && pre == 2 ? 0x64 : op == 0x6F && pre == 1 ? 0x66 : op == 0x28 && (pre == 3 || !pre) ? 0x65 : 0;
        if (!b) return 0;
        return (enc & ~(i64{0xFF} | (i64{3} << vop_map_shift) | (i64{3} << vop_prefix_shift) | vop_unary)) | b
               | (i64{1} << vop_map_shift);
    }
    static bool evex_full_mem(i64 enc) {
        if (!(enc & vop_evex)
            || (enc & (vop_has_imm | vop_ext_form | vop_unary | vop_rev | vop_ksrc | vop_dst_src | vop_er)))
            return false;
        return enc & vop_l512 ? (enc & vop_y512) != 0 : (enc & vop_l256) && (enc & vop_y256);
    }
    static i64 short_compare(i64 enc) {
        int op = int(enc & 0xFF), imm = int((enc >> vop_imm_shift) & 0xFF);
        if (!(enc & vop_kdst) || !(enc & vop_has_imm) || ((enc >> vop_map_shift) & 3) != 2
            || ((enc >> vop_prefix_shift) & 3) || (op != 0x3F && op != 0x1F) || (imm != 0 && imm != 6))
            return enc;
        bool w = enc & vop_w, q = op == 0x1F && w;
        int k = (op == 0x1F) * 2 + w;
        static constexpr u8 eq[4] = {0x74, 0x75, 0x76, 0x29}, gt[4] = {0x64, 0x65, 0x66, 0x37};
        enc &= ~(i64{0xFF} | (i64{3} << vop_map_shift) | vop_has_imm | (i64{0xFF} << vop_imm_shift) | vop_w);
        return enc | (imm ? gt[k] : eq[k]) | (q ? (i64{1} << vop_map_shift) | vop_w : 0);
    }
    void evex_encoded_mem(i64 enc, int reg, int vvvv, const Mem& m) {
        int ll = enc & vop_l512 ? 2 : 1;
        bool masked = enc & vop_kmask;
        a_.evex_rm(vex_map(enc), vex_pp(enc), u8(enc), reg, vvvv, m, ll, enc & vop_w, 16 << ll,
                   masked ? kmask_ : 0, masked && (enc & vop_kzero));
    }
    bool evex_y_mem(Inst* i, Reg rx, i64 enc, int reg) {
        Inst* y = i->ops[1];
        if (!evex_full_mem(enc) || i->ops[0] == y) return false;
        MemRef mr;
        if (skip_[y->id] == Fold::LoadOperand) mr = mem_of(y->ops[0], STmp);
        else if (spilled(y)) mr.m = spill_mem(loc_[y->id]);
        else if (!pool_vconst(y, mr)) return false;
        with_mem(mr, [&](const Mem& m) { evex_encoded_mem(enc, reg, rx, m); });
        return true;
    }
    void pin_masks() {
        kpinned_.clear();
        if (!has_zmm_) return;
        i32 call_depth = 0;
        bool any_call = false;
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (calls(i) && i->op != Op::Call) return;
                if (calls(i)) call_depth = max<i32>(call_depth, b->loop_depth), any_call = true;
            }
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                bool vmem = i->op == Op::VMem && i->ops.size() >= 2 && i->ops.size() < 4 && !is_vec_ty(i->ops[1]->ty);
                Inst* m = vmem ? i->ops[1] : mask_operand(i);
                if (m && m->op == Op::Const && kpinned_.size() < 5 && (!any_call || b->loop_depth > call_depth)
                    && !contains(kpinned_, m->imm))
                    kpinned_.push_back(m->imm);
            }
    }
    void load_pinned_masks() {
        for (usize k = 0; k < kpinned_.size(); ++k) {
            a_.mov_ri(R11, kpinned_[k], true);
            a_.kmovq_kr(int(k + 3), R11);
        }
    }
    void load_k1(Inst* m) {
        kmask_ = 1;
        if (m->op == Op::Const)
            if (auto it = std::ranges::find(kpinned_, m->imm); it != kpinned_.end()) {
                kmask_ = int(it - kpinned_.begin()) + 3;
                return;
            }
        if (k1_val_ == m) return;
        a_.kmovq_kr(1, get_gpr(m, STmp));
        k1_val_ = m;
    }
    void mask_into_k1(Inst* i) {
        i64 enc = short_compare(i->imm);
        bool masked = enc & vop_kmask;
        if (masked) load_k1(i->ops.back());
        Reg rx = get_xmm(i->ops[0], XTmp);
        if (enc & (vop_ext_form | vop_unary)) evex_encoded(enc, 1, 0, rx, masked);
        else if (!evex_y_mem(i, rx, enc, 1)) evex_encoded(enc, 1, rx, get_xmm(i->ops[1], XS), masked);
        k1_val_ = i;
    }
    void vec_op_evex(Inst* i) {
        i64 enc = i->imm;
        bool masked = enc & vop_kmask;
        usize nv = i->ops.size() - (masked ? (enc & (vop_kzero | vop_kdst) ? 1 : 2) : 0);
        if (masked && !(enc & (vop_kzero | vop_kdst)) && zero_vconst(i->ops.back())) enc |= vop_kzero;
        if (enc & vop_kdst) {
            mask_into_k1(i);
            Reg d = dest(i, STmp);
            if (!k1_only_.empty() && k1_only_[i->id]) return;
            a_.kmovq_rk(d, 1);
            return finish(i, d);
        }
        if (masked) load_k1(i->ops[nv]);
        Reg d = dest(i, ZMM16);
        if (i64 be = masked && !(enc & vop_kzero) ? blendm_of(enc) : 0) {
            Reg rs = get_xmm(i->ops[nv + 1], XTmp), rx = get_xmm(i->ops[0], XS);
            evex_encoded(be, d, rs, rx, true);
            finish(i, d);
            if (d == ZMM16) a_.evex_rr(1, 1, 0xEF, ZMM16, ZMM16, ZMM16, 0);
            return;
        }
        auto operand = [&](usize k, Reg scratch) { return get_xmm(i->ops[k], scratch); };
        auto clobbers = [&](usize k) { return held_in(i->ops[k], d); };
        if (masked && !(enc & vop_kzero)) {
            for (usize k = 0; k < nv; ++k)
                if (clobbers(k) && i->ops[k] != i->ops[nv + 1]) d = ZMM16;
            move_to(d, i->ops[nv + 1]);
        }
        if (enc & vop_ksrc) {
            a_.kmovq_kr(2, get_gpr(i->ops[0], STmp));
            evex_encoded(enc, d, 0, 2, masked);
        } else if (enc & vop_dst_src) {
            if (!(masked && !(enc & vop_kzero)) && evex_fma_retied(i, enc, d, masked)) return finish(i, d);
            if (!held_in(i->ops[0], d) && (clobbers(1) || clobbers(2))) d = ZMM16;
            Reg ry = operand(1, XTmp), rz = operand(2, XS);
            move_to(d, i->ops[0]);
            evex_encoded(enc, d, ry, rz, masked);
        } else if (enc & vop_ext_form) {
            evex_encoded(enc, int((enc >> vop_ext_shift) & 7), d, operand(0, XTmp), masked);
        } else if (enc & vop_rev) {
            evex_encoded(enc, operand(0, XTmp), 0, d, masked);
        } else if (enc & vop_unary) {
            evex_encoded(enc, d, 0, operand(0, XTmp), masked);
        } else {
            Reg rx = operand(0, XTmp);
            if (!evex_y_mem(i, rx, enc, d)) evex_encoded(enc, d, rx, operand(1, XS), masked);
        }
        finish(i, d);
        if (d == ZMM16) a_.evex_rr(1, 1, 0xEF, ZMM16, ZMM16, ZMM16, 0);
    }
    static bool fma3_opcode(i64 enc) {
        u8 op = u8(enc);
        return vex_map(enc) == 2 && op >= 0xA6 && op <= 0xAF;
    }
    static bool evex_fma_opcode(i64 enc) {
        int op = u8(enc), lo = op & 0xF;
        return vex_map(enc) == 2 && op >= 0x96 && op <= 0xBF && lo >= 6 && (lo <= 8 || !(lo & 1));
    }
    bool evex_fma_retied(Inst* i, i64 enc, Reg d, bool masked) {
        if (!evex_fma_opcode(enc) || held_in(i->ops[0], d)) return false;
        int k = held_in(i->ops[1], d) ? 1 : held_in(i->ops[2], d) ? 2 : -1, hi = u8(enc) >> 4;
        if (k < 0) return false;
        int add = hi == 9 ? 1 : hi == 0xA ? 2 : 0;
        int a = k == add ? (k + 1) % 3 : 3 - add - k, b = k == add ? (k + 2) % 3 : add;
        i64 e = (enc & ~i64{0xFF}) | (u8(enc) & 0xF) | (k == add ? 0xB0 : 0xA0);
        evex_encoded(e, d, get_xmm(i->ops[a], XTmp), get_xmm(i->ops[b], XS),
                     masked);
        return true;
    }
    bool fma3_any_form(Inst* i, Reg d) {
        i64 enc = i->imm;
        u8 op = u8(enc);
        if (!fma3_opcode(enc)) return false;
        bool packed = op <= 0xA8 || !(op & 1);
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        Inst* z = i->ops[2];
        auto in_mem = [&](Inst* v) { return spilled(v) || skip_[v->id] == Fold::LoadOperand; };
        auto emit = [&](i64 e, Inst* m, Inst* other) {
            Reg rm = get_xmm(m, !is_xs(d) && (in_mem(other) || in_reg(other)) ? XS : XTmp);
            if (skip_[other->id] == Fold::LoadOperand) {
                at_addr(other->ops[0], STmp, [&](const Mem& mm) { vex_encoded_mem(e, d, rm, mm); });
            } else if (in_mem(other)) {
                vex_encoded_mem(e, d, rm, spill_mem(loc_[other->id]));
            } else {
                vex_encoded(e, d, rm, get_xmm(other, XS));
            }
            finish(i, d);
            return true;
        };
        bool y_mem = in_mem(y) && !in_mem(z);
        if (held_in(x, d)) return y_mem && emit(enc - 0x10, z, y);
        if (packed && held_in(z, d)) return in_mem(x) ? emit(enc + 0x10, y, x) : emit(enc + 0x10, x, y);
        if (packed && held_in(y, d)) return in_mem(x) && !in_mem(z) ? emit(enc - 0x10, z, x) : emit(enc, x, z);
        if (!y_mem || held_in(y, d) || held_in(z, d)) return false;
        move_to(d, x);
        return emit(enc - 0x10, z, y);
    }
    bool reload_user_ok(Inst* u, Inst* l) { return vop_mem_operand(u, l) || vec_mem_operand(u, l) || fma_mem_operand(u, l); }
    bool fma_mem_operand(Inst* u, Inst* l) const {
        if (u->op != Op::VOp || u->ops.size() != 3 || skip_[u->id] || l->mem != l->ty) return false;
        i64 enc = u->imm;
        if (!(enc & vop_dst_src) || (enc & (vop_evex | vop_sse_only)) || !fma3_opcode(enc)) return false;
        int n = 0;
        for (Inst* o : u->ops) n += o == l ? 1 : skip_[o->id] == Fold::LoadOperand ? 2 : 0;
        return n == 1;
    }
    void str_compare(Inst* i) {
        i64 enc = i->imm & ~(vop_strcmp | i64{31} << vop_str_cc_shift);
        int cc = int(i->imm >> vop_str_cc_shift & 31);
        Inst* y = i->ops[1];
        if (i->ops.size() == 4) {
            move_to(RAX, i->ops[2]);
            move_to(RDX, i->ops[3]);
        }
        Reg rx = get_xmm(i->ops[0], XTmp);
        if (vex() && spilled(y)) {
            vex_encoded_mem(enc, rx, 0, spill_mem(loc_[y->id]));
        } else {
            Reg ry = get_xmm(y, XS);
            if (vex()) vex_encoded(enc, rx, 0, ry);
            else sse_encoded(enc, rx, ry);
        }
        a_.xstored_end = SIZE_MAX;
        if (i->ty == Ty::V128) return finish(i, XMM0);
        if (!cc) return finish(i, RCX);
        Reg d = dest(i, STmp);
        a_.setcc(static_cast<Cond>(cc - 1), d);
        a_.movzx8(d, d);
        finish(i, d);
    }
    void vec_op(Inst* i) {
        i64 enc = i->imm;
        if (enc & vop_evex) {
            vec_op_evex(i);
            return;
        }
        if (enc & vop_strcmp) return str_compare(i);
        Reg d = dest(i, XS);
        Inst* x = i->ops[0];
        if (skip_[x->id] == Fold::LoadOperand && broadcast128(i, x)) {
            MemRef xm;
            folded_load(x, xm);
            u8 op = (enc & 0xFF) == 0x38 && avx2_ ? 0x5A : 0x1A;
            with_mem(xm, [&](const Mem& m) { a_.vex_rm(2, 1, op, d, 0, m, true); });
            return finish(i, d);
        }
        if (enc & vop_xmm0) {
            Inst* y = i->ops[1];
            Inst* z = i->ops[2];
            Reg s = xs();
            move_to(s, x);
            bool z0 = held_in(z, XMM0), yr = in_reg(y);
            Mem park = red_zone(park_xmm0);
            Reg t = xmm_tmp();
            Reg ry = yr ? reg_of(y) : t;
            if (!z0 && yr) {
                xmm_copy(t, XMM0);
                if (ry == XMM0) ry = t;
            } else if (!z0) {
                xmm_store(park, XMM0);
            }
            if (!yr) move_to(t, y);
            if (!z0) move_to(XMM0, z);
            sse_encoded(enc, s, ry);
            if (!z0 && yr) xmm_copy(XMM0, t);
            else if (!z0) xmm_load(XMM0, park);
            return finish(i, s);
        }
        if (!(enc & vop_sse_only) && (vex() || (enc & (vop_vex | vop_l256)))) {
            if (enc & vop_ext_form) {
                vex_encoded(enc, int((enc >> vop_ext_shift) & 7), d, get_xmm(x, XTmp));
            } else if (enc & vop_rev) {
                vex_encoded(enc, get_xmm(x, XTmp), 0, d);
            } else if (enc & vop_dst_src) {
                if (fma3_any_form(i, d)) return;
                Inst* y = i->ops[1];
                Inst* z = i->ops[2];
                bool x_in_d = held_in(x, d);
                if (!x_in_d && (held_in(y, d) || held_in(z, d))) d = xs();
                bool l = enc & vop_l256;
                Mem zm{};
                bool z_load = skip_[z->id] == Fold::LoadOperand;
                if (!in_reg(z) && !z_load) {
                    if (spilled(z)) {
                        zm = spill_mem(loc_[z->id]);
                    } else {
                        Reg t = xmm_tmp();
                        move_to(t, z);
                        zm = red_zone(park_vconst);
                        a_.vmovdqu_mr(zm, t, l);
                    }
                }
                Reg ry = get_xmm(y, XTmp);
                move_to(d, x);
                if (in_reg(z)) {
                    vex_encoded(enc, d, ry, reg_of(z));
                } else if (z_load) {
                    at_addr(z->ops[0], STmp, [&](const Mem& m) { vex_encoded_mem(enc, d, ry, m); });
                } else {
                    vex_encoded_mem(enc, d, ry, zm);
                }
            } else if (enc & vop_unary) {
                if (x->op == Op::Splat && skip_[x->id] == Fold::LoadOperand) {
                    at_addr(x->ops[0]->ops[0], STmp, [&](const Mem& m) { vex_encoded_mem(enc, d, 0, m); });
                } else if (x->op == Op::Load && skip_[x->id] == Fold::LoadOperand) {
                    at_addr(x->ops[0], STmp, [&](const Mem& m) { vex_encoded_mem(enc, d, 0, m); });
                } else if (Reg rx = get_xmm(x, XTmp); enc != x86_vop_low128 || rx != d) {
                    vex_encoded(enc, d, 0, rx);
                }
            } else if (enc & vop_is4) {
                Inst* y = i->ops[1];
                Inst* z = i->ops[2];
                Mem ym{};
                Reg ty = NoReg;
                if (spilled(y)) {
                    ym = spill_mem(loc_[y->id]);
                } else if (!in_reg(y) && y->op == Op::FConst && in_reg(z)) {
                    ty = xs();
                    move_to(ty, y);
                } else if (!in_reg(y)) {
                    Reg t = xmm_tmp();
                    move_to(t, y);
                    ym = red_zone(park_vconst);
                    a_.vmovdqu_mr(ym, t, enc & vop_l256);
                }
                Reg rx = get_xmm(x, XTmp), rz = get_xmm(z, XS);
                if (in_reg(y) || ty != NoReg) {
                    vex_encoded(enc, d, rx, ty != NoReg ? ty : reg_of(y), rz);
                } else {
                    vex_encoded_mem(enc, d, rx, ym, rz);
                }
            } else if (skip_[i->ops[1]->id] == Fold::LoadOperand) {
                Reg rx = get_xmm(x, XTmp);
                at_addr(i->ops[1]->ops[0], STmp, [&](const Mem& m) {
                    vex_encoded_mem(enc, d, rx, m);
                });
            } else if (i->ops.size() == 2 && (!(enc & vop_has_imm) || (enc & 0xFF) == 0xC2) && spilled(i->ops[1])
                       && i->ops[0] != i->ops[1]) {
                Reg rx = get_xmm(x, XTmp);
                vex_encoded_mem(enc, d, rx, spill_mem(loc_[i->ops[1]->id]));
            } else if (MemRef mr; i->ops.size() == 2 && !(enc & vop_has_imm) && i->ops[0] != i->ops[1]
                                  && pool_vconst(i->ops[1], mr)) {
                Reg rx = get_xmm(x, XTmp);
                with_mem(mr, [&](const Mem& m) {
                    vex_encoded_mem(enc, d, rx, m);
                });
            } else {
                Reg rx = get_xmm(x, XTmp), ry = get_xmm(i->ops[1], XS);
                vex_encoded(enc, d, rx, ry);
            }
            return finish(i, d);
        }
        if (enc & vop_ext_form) {
            move_to(d, x);
            sse_encoded(enc, int((enc >> vop_ext_shift) & 7), d);
        } else if (enc & vop_unary) {
            sse_encoded(enc, d, get_xmm(x, XTmp));
        } else {
            Inst* y = i->ops[1];
            if (x_copy_clobbers_y(x, y, d)) d = xs();
            Reg ry = get_xmm(y, XTmp);
            move_to(d, x);
            sse_encoded(enc, d, ry);
        }
        finish(i, d);
    }
    static bool is_ptest(const Inst* v) {
        i64 kind = v->imm & ~vtest_lane_mask;
        return v->op == Op::VToInt && kind >= i64(VToIntKind::PTestZ) && kind <= i64(VToIntKind::PTestNzc);
    }
    Cond emit_ptest(Inst* i) {
        Reg x = get_xmm(i->ops[0], XS);
        Inst* y = i->ops[1];
        bool l = i->ops[0]->ty == Ty::V256;
        i64 lane = i->imm & vtest_lane_mask;
        u8 opcode = lane == vtest_ps ? 0x0E : lane == vtest_pd ? 0x0F : 0x17;
        if (vex() && skip_[y->id] == Fold::LoadOperand)
            at_addr(y->ops[0], STmp, [&](const Mem& m) { a_.vex_rm(2, 1, opcode, x, 0, m, l); });
        else if (lane || l || vex()) a_.vex_rr(2, 1, opcode, x, 0, get_xmm(y, XTmp), l);
        else a_.rr({0x0F, 0x38, 0x17}, x, get_xmm(y, XTmp), false, false, 0x66);
        auto k = static_cast<VToIntKind>(i->imm & ~vtest_lane_mask);
        return k == VToIntKind::PTestZ ? CE : k == VToIntKind::PTestC ? CB : CA;
    }
    void vec_to_int(Inst* i) {
        if (is_fp(i->ty)) {
            Reg fd = dest(i, XS);
            move_to(fd, i->ops[0]);
            return finish(i, fd);
        }
        Reg d = dest(i, STmp);
        if (is_ptest(i)) {
            a_.setcc(emit_ptest(i), d);
            a_.movzx8(d, d);
            return finish(i, d);
        }
        Reg x = get_xmm(i->ops[0], XS);
        bool l = i->ops[0]->ty == Ty::V256;
        if (static_cast<VToIntKind>(i->imm & 255) == VToIntKind::Extract) {
            int bytes = int(i->imm >> 16);
            u8 op = bytes == 1 ? 0x14 : 0x16;
            if (bytes == 2 && vex()) a_.vex_rr(1, 1, 0xC5, d, 0, x, false);
            else if (bytes == 2) a_.rr({0x0F, 0xC5}, d, x, false, false, 0x66);
            else if (vex()) a_.vex_rr(3, 1, op, x, 0, d, false, bytes == 8);
            else a_.rr({0x0F, 0x3A, op}, x, d, bytes == 8, false, 0x66);
            a_.byte(u8(i->imm >> 8));
            return finish(i, d);
        }
        if (auto k = static_cast<VToIntKind>(i->imm); k >= VToIntKind::CvtSs32) {
            a_.sse_rr(k <= VToIntKind::CvtSs64 ? 0xF3 : 0xF2, 0x2D, d, x, i->ty == Ty::I64);
            return finish(i, d);
        }
        if (l || vex()) {
            switch (static_cast<VToIntKind>(i->imm)) {
                case VToIntKind::MoveMaskB: a_.vex_rr(1, 1, 0xD7, d, 0, x, l); break;
                case VToIntKind::MoveMaskPs: a_.vex_rr(1, 0, 0x50, d, 0, x, l); break;
                case VToIntKind::MoveMaskPd: a_.vex_rr(1, 1, 0x50, d, 0, x, l); break;
                case VToIntKind::Low64: a_.vex_rr(1, 1, 0x7E, x, 0, d, false, true); break;
                case VToIntKind::Low32: a_.vex_rr(1, 1, 0x7E, x, 0, d, false); break;
                default: fatal("internal: x64: vec_to_int kind %d in %s", int(i->imm), codegen_fn);
            }
            return finish(i, d);
        }
        switch (static_cast<VToIntKind>(i->imm)) {
            case VToIntKind::MoveMaskB: a_.rr({0x0F, 0xD7}, d, x, false, false, 0x66); break;
            case VToIntKind::MoveMaskPs: a_.rr({0x0F, 0x50}, d, x, false); break;
            case VToIntKind::MoveMaskPd: a_.rr({0x0F, 0x50}, d, x, false, false, 0x66); break;
            case VToIntKind::Low64: a_.movq_rx(d, x); break;
            case VToIntKind::Low32: a_.rr({0x0F, 0x7E}, x, d, false, false, 0x66); break;
            default: fatal("internal: x64: vec_to_int kind %d in %s", int(i->imm), codegen_fn);
        }
        finish(i, d);
    }

    void vec_const(Inst* i) {
        Reg d = dest(i, XS);
        vconst_into(d, i);
        finish(i, d);
    }
    MemRef vconst_ref(const Inst* v, bool& zero, bool& ones) const {
        bool local = v->imm < 0;
        const Vec<u8>& data = local ? f_.local_consts[-1 - v->imm]
                                    : mod_.globals[v->imm].data;
        zero = ones = true;
        for (u8 c : data) zero &= c == 0, ones &= c == 0xFF;
        MemRef mr;
        mr.sym = i32(local ? -1 - v->imm : v->imm);
        mr.local = local;
        return mr;
    }
    bool zero_vconst(const Inst* v) const {
        bool zero = false, ones;
        if (v->op == Op::VConst) vconst_ref(v, zero, ones);
        return zero;
    }
    bool pool_vconst(Inst* v, MemRef& out) const {
        if (v->op != Op::VConst || skip_[v->id] != Fold::Remat) return false;
        bool zero, ones;
        out = vconst_ref(v, zero, ones);
        return !zero && !ones;
    }
    void vconst_into(Reg d, Inst* i) {
        bool zero, ones;
        MemRef mr = vconst_ref(i, zero, ones);
        bool v = vex() || i->ty != Ty::V128;
        if (zero && d >= ZMM16) {
            a_.evex_rr(1, 1, 0xEF, d, d, d, 0);
        } else if (zero) {
            if (v) a_.vex_rr(1, 1, 0xEF, d, d, d, false);
            else a_.sse_rr(0x66, 0xEF, d, d);
        } else if (ones && (i->ty == Ty::V512 || d >= ZMM16)) {
            a_.evex_rr(3, 1, 0x25, d, d, d, i->ty == Ty::V512 ? 2 : i->ty == Ty::V256), a_.byte(0xFF);
        } else if (ones) {
            const bool l = i->ty == Ty::V256;
            if (v) a_.vex_rr(1, 1, 0x76, d, d, d, l && avx2_);
            else a_.sse_rr(0x66, 0x76, d, d);
            if (l && !avx2_) a_.vex_rr(3, 1, 0x18, d, d, d, true), a_.byte(1);
        } else {
            with_mem(mr, [&](const Mem& m) {
                if (i->ty == Ty::V512) a_.vmovdqu64_rm(d, m);
                else if (v) a_.vmovdqu_rm(d, m, i->ty == Ty::V256);
                else a_.movups_rm(d, m);
            });
        }
    }

    void vec_int(Inst* i) {
        if (i->op == Op::VOp) {
            vec_op(i);
            return;
        }
        if (i->op == Op::VConst) {
            vec_const(i);
            return;
        }
        Ty lane = i->mem;
        int li = lane == Ty::I8 ? 0 : lane == Ty::I16 ? 1 : lane == Ty::I32 ? 2 : 3;
        Reg d = dest(i, XS);
        bool l = i->ty == Ty::V256, v = l || vex();
        auto upper_copy = [&](Reg r) { a_.vex_rr(3, 1, 0x18, r, r, r, true), a_.byte(1); };
        auto op3 = [&](u8 op, Reg rd, Reg rx, Reg ry) {
            if (v) {
                a_.vex_rr(1, 1, op, rd, rx, ry, l);
            } else {
                xmm_copy(rd, rx);
                a_.sse_rr(0x66, op, rd, ry);
            }
        };
        if (i->op == Op::Splat && (i->imm || (lane == Ty::F64 && i->ty == Ty::V128))) {
            Inst* x = i->ops[0];
            if ((lane == Ty::I32 || lane == Ty::I64) && skip_[x->id] == Fold::LoadOperand) {
                at_addr(x->ops[0], STmp, [&](const Mem& m) {
                    a_.sse_rm(lane == Ty::I64 ? 0xF3 : 0x66, lane == Ty::I64 ? 0x7E : 0x6E, d, m);
                });
            } else if (lane == Ty::I32 || lane == Ty::I64) {
                a_.sse_rr(0x66, 0x6E, d, get_gpr(x, STmp), lane == Ty::I64);
            } else if (!i->imm && skip_[x->id] == Fold::LoadOperand) {
                at_addr(x->ops[0], STmp, [&](const Mem& m) { a_.vex_rm(1, 3, 0x12, d, 0, m, false); });
            } else if (!i->imm) {
                move_to(d, x);
                a_.sse_rr(0x66, 0x14, d, d);
            } else if (i->imm == splat_low_any) {
                move_to(d, x);
            } else if (lane == Ty::F64) {
                a_.sse_rr(0xF3, 0x7E, d, get_xmm(x, XTmp));
            } else if (v) {
                Reg rx = get_xmm(x, XTmp);
                a_.vex_rr(3, 1, 0x21, d, rx, rx, false);
                a_.byte(0x0E);
            } else {
                move_to(d, x);
                a_.sse_rr(0x66, 0x73, 7, d), a_.byte(12);
                a_.sse_rr(0x66, 0x73, 3, d), a_.byte(12);
            }
            return finish(i, d);
        }
        if (i->op == Op::Splat && (lane == Ty::F32 || lane == Ty::F64) && i->ty != Ty::V512) {
            Inst* x = i->ops[0];
            u64 bits = x->op == Op::FConst ? std::bit_cast<u64>(x->fimm) : 1;
            if (bits == 0 || skip_[x->id] == Fold::LoadOperand) {
                if (bits == 0) {
                    if (l) a_.vex_rr(1, 1, 0xEF, d, d, d, false);
                    else op3(0xEF, d, d, d);
                } else {
                    at_addr(x->ops[0], STmp, [&](const Mem& m) {
                        if (lane == Ty::F32) a_.vex_rm(2, 1, 0x18, d, 0, m, l);
                        else a_.vex_rm(2, 1, 0x19, d, 0, m, true);
                    });
                }
                return finish(i, d);
            }
        }
        if (lane == Ty::F32 || lane == Ty::F64) {
            int pp = lane == Ty::F64;
            bool z = lane == Ty::F64 && i->ty == Ty::V512;
            auto wide = [&](int map, int p, u8 op, int rx, Reg ry) {
                if (z) a_.evex_rr(map, 1, op, d, rx, ry, 2, true);
                else a_.vex_rr(map, p, op, d, rx, ry, true);
            };
            if (i->op == Op::Splat && l) {
                Inst* x = i->ops[0];
                u8 op = lane == Ty::F64 ? 0x19 : 0x18;
                if (spilled(x)) a_.vex_rm(2, 1, op, d, 0, spill_mem(loc_[x->id]), true);
                else {
                    Reg src = in_reg(x) ? reg_of(x) : d;
                    if (!in_reg(x)) move_to(d, x);
                    if (avx2_) wide(2, 1, op, 0, src);
                    else {
                        if (lane == Ty::F64) a_.vex_rr(1, 1, 0x14, d, src, src, false);
                        else a_.vex_rr(1, 0, 0xC6, d, src, src, false), a_.byte(0);
                        upper_copy(d);
                    }
                }
            } else if (i->op == Op::Splat) {
                if (z) wide(2, 1, 0x19, 0, get_xmm(i->ops[0], XTmp));
                else move_to(d, i->ops[0]), a_.sse_rr(0, 0xC6, d, d), a_.byte(0);
            } else if (i->op == Op::FSqrt) {
                Reg x = get_xmm(i->ops[0], XTmp);
                if (l || z) wide(1, pp, 0x51, 0, x);
                else a_.sse_rr(0, 0x51, d, x);
            } else if (u8 opc = sse_fp_opcode(i->op); z || v) {
                Reg rx = get_xmm(i->ops[0], XTmp);
                if (z) wide(1, 1, opc, rx, get_xmm(i->ops[1], XS));
                else vex_xy(1, pp, opc, d, rx, i->ops[1], l);
            } else {
                Inst* y = i->ops[1];
                if (x_copy_clobbers_y(i->ops[0], y, d)) d = xs();
                move_to(d, i->ops[0]);
                a_.sse_rr(0, opc, d, get_xmm(y, XTmp));
            }
            return finish(i, d);
        }
        if (i->op == Op::Splat && i->ops[0]->is_const() && (i->ops[0]->imm == 0 || i->ops[0]->imm == -1)) {
            if (l && !avx2_) {
                a_.vex_rr(1, 1, i->ops[0]->imm ? 0x76 : 0xEF, d, d, d, false);
                if (i->ops[0]->imm) upper_copy(d);
                return finish(i, d);
            }
            op3(i->ops[0]->imm ? 0x76 : 0xEF, d, d, d);
            return finish(i, d);
        }
        if (i->op == Op::Splat && l && skip_[i->ops[0]->id] == Fold::LoadOperand) {
            MemRef mr = mem_of(i->ops[0]->ops[0], STmp);
            u8 op = lane == Ty::I64 ? (avx2_ ? 0x59 : 0x19) : (avx2_ ? 0x58 : 0x18);
            with_mem(mr, [&](const Mem& m) { a_.vex_rm(2, 1, op, d, 0, m, true); });
            return finish(i, d);
        }
        if (i->op == Op::Splat && skip_[i->ops[0]->id] == Fold::ByteSplat) {
            Inst* z = i->ops[0]->ops[0];
            Inst* src = skip_[z->id] == Fold::ByteSplat ? z->ops[0] : z;
            a_.vex_rr(1, 1, 0x6E, d, 0, get_gpr(src, STmp), false);
            if (avx2_) {
                a_.vex_rr(2, 1, 0x78, d, 0, d, l);
            } else {
                a_.vex_rr(1, 1, 0x60, d, d, d, false);
                a_.vex_rr(1, 3, 0x70, d, 0, d, false), a_.byte(0);
                a_.vex_rr(1, 1, 0x70, d, 0, d, false), a_.byte(0);
                if (l) upper_copy(d);
            }
            return finish(i, d);
        }
        if (i->op == Op::Splat && v) {
            move_to(d, i->ops[0]);
            if (l && avx2_) a_.vex_rr(2, 1, lane == Ty::I64 ? 0x59 : 0x58, d, 0, d, true);
            else if (lane == Ty::I64) a_.vex_rr(1, 1, 0x6C, d, d, d, false);
            else a_.vex_rr(1, 1, 0x70, d, 0, d, false), a_.byte(0);
            if (l && !avx2_) upper_copy(d);
            return finish(i, d);
        }
        if (i->op == Op::Splat) {
            Inst* x = i->ops[0];
            move_to(d, x);
            if (lane == Ty::I64) a_.sse_rr(0x66, 0x6C, d, d);
            else a_.sse_rr(0x66, 0x70, d, d), a_.byte(0);
            return finish(i, d);
        }
        if (i->ty == Ty::V512 || (lane != Ty::I8 && lane != Ty::I16 && lane != Ty::I32 && lane != Ty::I64))
            fatal("internal: unsupported integer vector {} ({} lanes of {})", op_name(i->op), ty_name(lane), ty_name(i->ty));
        Inst* x = i->ops[0];
        if ((i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) && !i->ops[1]->is_const()) {
            static const u8 shl_opcodes[4] = {0, 0xF1, 0xF2, 0xF3}, shr_opcodes[4] = {0, 0xD1, 0xD2, 0xD3},
                            sar_opcodes[4] = {0, 0xE1, 0xE2, 0};
            Inst* k = i->ops[1];
            Reg kr = get_gpr(k, STmp), kx = xmm_tmp();
            a_.sse_rr(0x66, 0x6E, kx, kr, k->ty == Ty::I64);
            u8 op = i->op == Op::Shl ? shl_opcodes[li] : i->op == Op::Shr ? shr_opcodes[li] : sar_opcodes[li];
            if (!op) fatal("internal: no {} of {} lanes", op_name(i->op), ty_name(lane));
            op3(op, d, get_xmm(x, XS), kx);
            return finish(i, d);
        }
        if (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) {
            static const u8 opc[4] = {0, 0x71, 0x72, 0x73};
            int ext = i->op == Op::Shl ? 6 : i->op == Op::Shr ? 2 : 4;
            if (!opc[li] || (li == 3 && ext == 4)) fatal("internal: no {} of {} lanes", op_name(i->op), ty_name(lane));
            if (v) {
                a_.vex_rr(1, 1, opc[li], ext, d, get_xmm(x, XTmp), l);
            } else {
                move_to(d, x);
                a_.sse_rr(0x66, opc[li], ext, d);
            }
            a_.byte(u8(i->ops[1]->imm));
            return finish(i, d);
        }
        Inst* y = i->ops[1];
        bool comm = i->op != Op::Sub && i->op != Op::Sgt;
        if (x_copy_clobbers_y(x, y, d)) {
            if (comm) swap(x, y);
            else d = xs();
        }
        static const u8 add_opcodes[4] = {0xFC, 0xFD, 0xFE, 0xD4}, sub_opcodes[4] = {0xF8, 0xF9, 0xFA, 0xFB},
                        eq_opcodes[4] = {0x74, 0x75, 0x76, 0x29}, gt_opcodes[4] = {0x64, 0x65, 0x66, 0x37};
        u8 op = 0;
        int map = 1;
        switch (i->op) {
            case Op::Add: op = add_opcodes[li]; break;
            case Op::Sub: op = sub_opcodes[li]; break;
            case Op::Eq: op = eq_opcodes[li], map = li == 3 ? 2 : 1; break;
            case Op::Sgt: op = gt_opcodes[li], map = li == 3 ? 2 : 1; break;
            case Op::VSad: op = 0xF6; break;
            case Op::And: op = 0xDB; break;
            case Op::Or: op = 0xEB; break;
            case Op::Xor: op = 0xEF; break;
            default: fatal("internal: unsupported integer vector op {}", op_name(i->op));
        }
        if (v) {
            Reg rx = get_xmm(x, XTmp);
            vex_xy(map, 1, op, d, rx, y, l);
        } else if (map == 2) {
            move_to(d, x);
            a_.rr({0x0F, 0x38, op}, d, get_xmm(y, XTmp), false, false, 0x66);
        } else {
            move_to(d, x);
            a_.sse_rr(0x66, op, d, get_xmm(y, XTmp));
        }
        finish(i, d);
    }

    bool frame_access(Inst* i) {
        Inst* addr = i->ops[0];
        Mem m;
        if (addr->op == Op::Alloca) m = frame_mem(alloca_off_[addr->id]);
        else if (in_reg(addr)) m = Mem{reg_of(addr), NoReg, 1, 0};
        else return false;
        if (i->op == Op::Load) {
            if (i->ty > Ty::I64 || i->ty == Ty::None || !in_reg(i)) return false;
            a_.last_abs_disp = SIZE_MAX;
            bool w = i->ty == Ty::I64;
            if (int size = int(ty_size(i->mem)); size >= 4 && addr->op == Op::Alloca) {
                if (size == 4 && w && i->mem_signed) a_.frame_rm(0x63, reg_of(i), m, true);
                else a_.frame_rm(0x8B, reg_of(i), m, size == 8);
            } else {
                a_.load_ext(reg_of(i), m, size, i->mem_signed, w);
            }
            return true;
        }
        Inst* v = i->ops[1];
        if (i->mem > Ty::I64 || i->mem == Ty::None) return false;
        if (is_imm32(v)) {
            a_.last_abs_disp = SIZE_MAX;
            a_.mov_mi(m, i32(v->imm), int(ty_size(i->mem)));
            return true;
        }
        if (!in_reg(v) || v->op == Op::Const) return false;
        a_.last_abs_disp = SIZE_MAX;
        if (i->mem == Ty::I32 && addr->op == Op::Alloca) a_.frame_rm(0x89, reg_of(v), m, false);
        else a_.mov_mr(m, reg_of(v), int(ty_size(i->mem)));
        return true;
    }
    void inst(Inst* i, Block* next) {
        cur_inst_ = i;
        inst_body(i, next);
        release_tmps();
        cur_inst_ = nullptr;
        prev_inst_ = i;
    }

    Inst* cur_inst_ = nullptr;
    Inst* prev_inst_ = nullptr;
    Inst* mulh_low_in_rax_ = nullptr;
    usize mulh_low_end_ = SIZE_MAX;
    Inst* quot_rem_ = nullptr;
    usize quot_rem_end_ = SIZE_MAX;
    Reg tmp_xmm_ = NoReg;
    Reg fast_tmp_ = NoReg;
    bool tmp_saved_ = false;
    bool nested_sym_ = false;

    static Mem tmp_park() { return red_zone(park_xmm_tmp); }
    Reg quiet_xmm() const {
        for (i8 r : rf_->order[RegisterFile::Float])
            if (r >= XMM8 && r <= XMM13 && !(used_mask_ >> r & 1)) return static_cast<Reg>(r);
        return NoReg;
    }
    Reg park_xmm(RegMask busy, i32 park, bool& saved) {
        const Vec<i8>& fl = rf_->order[RegisterFile::Float];
        for (usize k = fl.size(); k-- > 0;)
            if (i8 r = fl[k]; !(busy >> r & 1)) {
                saved = true;
                xmm_store(red_zone(park), static_cast<Reg>(r));
                return static_cast<Reg>(r);
            }
        return NoReg;
    }
    Reg xmm_tmp() {
        if (tmp_xmm_ != NoReg) return tmp_xmm_;
        if (fast_tmp_ != NoReg) return tmp_xmm_ = fast_tmp_;
        if (!cur_inst_) fatal("internal: xmm temporary outside an instruction");
        build_occupancy();
        RegMask busy = busy_regs() | RegMask{1} << XMM0;
        if (tmp_xs_ != NoReg) busy |= RegMask{1} << tmp_xs_;
        if (!xmm15_alloc_) busy |= RegMask{1} << XMM15;
        i32 p = pos_[cur_inst_->id];
        const Vec<i8>& fl = rf_->order[RegisterFile::Float];
        for (usize k = fl.size(); k-- > 0;)
            if (i8 r = fl[k]; !(busy >> r & 1) && reg_free_in(r, p - 1, p + 1)) return tmp_xmm_ = static_cast<Reg>(r);
        if ((tmp_xmm_ = park_xmm(busy, park_xmm_tmp, tmp_saved_)) != NoReg) return tmp_xmm_;
        fatal("internal: no xmm temporary");
    }
    Reg tmp_xs_ = NoReg;
    Reg fast_xs_ = NoReg;
    Reg fast_gpr_ = NoReg;
    bool xs_saved_ = false;
    bool xmm15_alloc_ = false;
    bool is_xs(Reg r) const { return r != NoReg && r == tmp_xs_; }
    Reg xs() {
        if (tmp_xs_ != NoReg) return tmp_xs_;
        if (!xmm15_alloc_) return tmp_xs_ = XMM15;
        if (fast_xs_ != NoReg) return tmp_xs_ = fast_xs_;
        if (!cur_inst_) fatal("internal: xmm scratch outside an instruction");
        RegMask busy = busy_regs() | RegMask{1} << XMM0 | arg_regs(cur_inst_);
        if (tmp_xmm_ != NoReg) busy |= RegMask{1} << tmp_xmm_;
        bool call = cur_inst_->op == Op::Call;
        i32 p = pos_[cur_inst_->id];
        const Vec<i8>& fl = rf_->order[RegisterFile::Float];
        for (usize k = fl.size(); k-- > 0;) {
            i8 r = fl[k];
            if (busy >> r & 1) continue;
            if (call || (!opt_ && !(used_mask_ >> r & 1))) return tmp_xs_ = static_cast<Reg>(r);
            build_occupancy();
            if (reg_free_in(r, p - 1, p + 1)) return tmp_xs_ = static_cast<Reg>(r);
        }
        build_occupancy();
        if ((tmp_xs_ = park_xmm(busy, park_xs, xs_saved_)) != NoReg) return tmp_xs_;
        fatal("internal: no xmm scratch register");
    }
    Reg edge_xs(bool& saved, Reg avoid = NoReg, i32 park = park_xs) {
        if (!xmm15_alloc_ && avoid != XMM15) return XMM15;
        build_occupancy();
        i32 lo1 = block_to_[edge_from_->id] - 1, hi1 = block_to_[edge_from_->id];
        i32 lo2 = block_from_[edge_to_->id], hi2 = lo2 + 1;
        const Vec<i8>& fl = rf_->order[RegisterFile::Float];
        RegMask busy = edge_busy_ | (avoid != NoReg ? RegMask{1} << avoid : 0);
        for (usize k = fl.size(); k-- > 0;)
            if (i8 r = fl[k]; !(busy >> r & 1) && reg_free_in(r, lo1, hi1) && reg_free_in(r, lo2, hi2))
                return static_cast<Reg>(r);
        return park_xmm(busy, park, saved);
    }
    Reg cycle_xmm(const Vec<RegMove>& rr, RegMask held, RegMask late) {
        if (!xmm15_alloc_) return XMM15;
        RegMask moves = 0;
        for (const RegMove& m : rr) moves |= RegMask{1} << m.dst | (m.load ? 0 : RegMask{1} << m.src);
        RegMask busy = held | moves;
        if (cur_inst_) busy |= busy_regs();
        const Vec<i8>& fl = rf_->order[RegisterFile::Float];
        for (usize k = fl.size(); k-- > 0;)
            if (i8 r = fl[k]; !(busy >> r & 1)) return static_cast<Reg>(r);
        busy = moves | late;
        if (cur_inst_) {
            if (cur_inst_->op == Op::Call || cur_inst_->op == Op::Syscall) busy |= arg_regs(cur_inst_);
            else busy |= busy_regs();
            if (tmp_xmm_ != NoReg) busy |= RegMask{1} << tmp_xmm_;
            if (tmp_xs_ != NoReg) busy |= RegMask{1} << tmp_xs_;
        }
        for (usize k = fl.size(); k-- > 0;)
            if (i8 r = fl[k]; !(busy >> r & 1)) return static_cast<Reg>(r);
        fatal("internal: no xmm register for a move cycle in {}", codegen_fn);
    }
    Reg tmp_gpr_ = NoReg;
    bool gpr_saved_ = false;
    static Mem gpr_park() { return red_zone(park_gpr); }
    RegMask busy_regs() {
        RegMask busy = 0;
        auto mark = [&](Inst* o) {
            if (o->id < i32(loc_.size()) && loc_[o->id] >= 0) busy |= RegMask{1} << loc_[o->id];
        };
        mark(cur_inst_);
        for_each_use(cur_inst_, mark);
        for (Inst* o : cur_inst_->ops) {
            mark(o);
            if (Fold::reads_operands(skip_[o->id])) for_each_use(o, mark);
        }
        return busy;
    }
    Block* edge_from_ = nullptr;
    Block* edge_to_ = nullptr;
    RegMask edge_busy_ = 0;
    static constexpr Reg syscall_regs[] = {RAX, RDI, RSI, RDX, R10, R8, R9};
    static RegMask arg_regs(const Inst* c) {
        RegMask m = 0;
        if (c->op == Op::Call) {
            int gi = 0, fi = 0;
            for (const Inst* o : c->ops)
                if (Reg r = next_arg_reg(sse_arg(o->ty), gi, fi); r != NoReg) m |= RegMask{1} << r;
        } else if (c->op == Op::Syscall && !is_inline_atomic_op(c)) {
            for (usize k = 0; k < c->ops.size() && k < std::size(syscall_regs); ++k) m |= RegMask{1} << syscall_regs[k];
        }
        return m;
    }
    Reg pick_gpr_tmp(Reg first, Mem park, bool& saved, bool may_fail = false, bool no_park = false) {
#ifdef FTL_CHECKED
        if (fast_tmp_ != NoReg) fatal("internal: {}: a scratch picked on a fast exit (its registers are private)", f_.name);
#endif
        if (first == R11 && r11_unused() && tmp_gpr_ != R11 && tmp1_gpr_ != R11 && tmp2_gpr_ != R11
            && (cur_inst_ || !(edge_busy_ >> R11 & 1)))
            return R11;
        build_occupancy();
        RegMask busy;
        i32 lo1, hi1, lo2, hi2;
        if (cur_inst_) {
            busy = busy_regs() | RegMask{1} << RCX | RegMask{1} << RDX;
            if (owns_rax(cur_inst_)) busy |= RegMask{1} << RAX;
            busy |= arg_regs(cur_inst_);
            i32 p = pos_[cur_inst_->id];
            lo1 = lo2 = p - 1, hi1 = hi2 = p + 1;
        } else if (edge_to_) {
            busy = edge_busy_;
            lo1 = block_to_[edge_from_->id] - 1, hi1 = block_to_[edge_from_->id];
            lo2 = block_from_[edge_to_->id], hi2 = lo2 + 1;
        } else {
            fatal("internal: temporary outside an instruction");
        }
        busy |= tmp_mask();
        auto usable = [&](i8 r) {
            return !(busy >> r & 1) && (!rf_->preserved(r) || (framed_ && (used_mask_ >> r & 1)));
        };
        auto free_here = [&](i8 r) { return reg_free_in(r, lo1, hi1) && reg_free_in(r, lo2, hi2); };
        if (first != NoReg && usable(first) && free_here(first)) return first;
        for (i8 r : rf_->order[RegisterFile::Int])
            if (usable(r) && free_here(r)) return static_cast<Reg>(r);
        if (no_park) return NoReg;
        if (cur_inst_ && unparked_reg_ != NoReg && a_.unparked_end == a_.here() && usable(unparked_reg_)
            && park.disp == unparked_disp_) {
            saved = true;
            Reg r = unparked_reg_;
            this->park(park, r);
            return r;
        }
        for (i8 r : rf_->order[RegisterFile::Int])
            if (usable(r)) {
                saved = true;
                this->park(park, static_cast<Reg>(r));
                return static_cast<Reg>(r);
            }
        if (may_fail) return NoReg;
        if (edge_to_ && !cur_inst_) {
            RegMask tmps = tmp_mask();
            for (i8 r : rf_->order[RegisterFile::Int])
                if (!(tmps >> r & 1)) {
                    saved = true;
                    a_.mov_mr(park, static_cast<Reg>(r), 8);
                    return static_cast<Reg>(r);
                }
        }
        fatal("internal: no temporary register");
    }
    RegMask tmp_mask() const {
        RegMask m = base_held_;
        for (Reg t : {tmp_gpr_, tmp1_gpr_, tmp2_gpr_, base_tmp_})
            if (t != NoReg) m |= RegMask{1} << t;
        return m;
    }
    Reg gpr_tmp() {
        if (tmp_gpr_ == NoReg) tmp_gpr_ = pick_gpr_tmp(NoReg, gpr_park(), gpr_saved_);
        return tmp_gpr_;
    }
    Reg tmp1_gpr_ = NoReg;
    bool gpr1_saved_ = false;
    static Mem gpr1_park() { return red_zone(park_gpr1); }
    bool fixed_scratch1() const { return fast_tmp_ != NoReg || (cur_inst_ && owns_r11(cur_inst_)); }
    Reg scratch1() {
        if (tmp1_gpr_ != NoReg) return tmp1_gpr_;
        if ((cur_inst_ && r11_unused() && tmp_gpr_ != R11 && tmp2_gpr_ != R11) || fixed_scratch1())
            return tmp1_gpr_ = R11;
        return tmp1_gpr_ = pick_gpr_tmp(R11, gpr1_park(), gpr1_saved_);
    }
    Reg try_scratch1(bool no_park = false) {
        if (tmp1_gpr_ != NoReg || (cur_inst_ && r11_unused() && tmp_gpr_ != R11 && tmp2_gpr_ != R11)
            || fixed_scratch1())
            return scratch1();
        Reg t = pick_gpr_tmp(R11, gpr1_park(), gpr1_saved_, true, no_park);
        if (t != NoReg) tmp1_gpr_ = t;
        return t;
    }
    bool is_scratch1(Reg r) const { return r != NoReg && (r == tmp1_gpr_ || (r == R11 && fixed_scratch1())); }
    Reg tmp2_gpr_ = NoReg;
    bool gpr2_saved_ = false;
    static Mem gpr2_park() { return red_zone(park_gpr2); }
    Reg scratch2() {
        if (fast_tmp_ != NoReg || (cur_inst_ && owns_rax(cur_inst_))) return RAX;
        if (tmp2_gpr_ == NoReg) tmp2_gpr_ = pick_gpr_tmp(NoReg, gpr2_park(), gpr2_saved_);
        return tmp2_gpr_;
    }
    Reg base_tmp_ = NoReg, fast_base_ = NoReg;
    bool base_saved_ = false;
    Reg base_tmp(const Mem& avoid) {
        if (fast_tmp_ != NoReg) return fast_base_;
        RegMask held = 0;
        for (Reg r : {static_cast<Reg>(avoid.base), static_cast<Reg>(avoid.index)})
            if (r != NoReg) held |= RegMask{1} << r;
        if (cur_inst_ && owns_r11(cur_inst_)) held |= RegMask{1} << R11;
        if (cur_inst_ && cur_inst_->op == Op::MemCopy) held |= RegMask{1} << RSI | RegMask{1} << RDI;
        base_held_ = held;
        base_tmp_ = pick_gpr_tmp(NoReg, red_zone(park_edge_gpr), base_saved_);
        base_held_ = 0;
        return base_tmp_;
    }
    void release_base_tmp() {
        if (base_saved_) unpark(base_tmp_, red_zone(park_edge_gpr));
        base_saved_ = false, base_tmp_ = NoReg;
    }
    RegMask base_held_ = 0;
    Reg resolve_tmp(Reg r) { return r == STmp ? scratch1() : r == GTmp ? scratch2() : r == XS ? xs() : r; }
    static bool owns_rax(const Inst* i) {
#define FTL_RAX(b) \
    (b(Op::SDiv) | b(Op::UDiv) | b(Op::SRem) | b(Op::URem) | b(Op::MulHS) | b(Op::MulHU) | b(Op::Call) | b(Op::MemCopy))
        if (op_in(i->op, FTL_RAX(op_bit_lo), FTL_RAX(op_bit_hi))) return true;
        return i->op == Op::Syscall && !is_inline_atomic_op(i);
#undef FTL_RAX
    }
    static bool is_inline_atomic_op(const Inst* i) {
        if (i->op != Op::Syscall) return false;
        AsmOp k = asm_kind(i);
        return k == AsmOp::AtomicLoad || k == AsmOp::AtomicStore || k == AsmOp::AtomicXadd || k == AsmOp::AtomicXchg
            || (i->ops.empty() && ((k >= AsmOp::Pause && k <= AsmOp::Sfence) || k == AsmOp::Barrier));
    }
    static bool plain_load(const Inst* i) { return i->op == Op::Syscall && asm_kind(i) == AsmOp::AtomicLoad; }
    void plain_atomic_access(Inst* i) {
        bool lock_or = asm_kind(i) == AsmOp::Mfence && asm_arg(i);
        if (lock_or)
            for (int x : {0xF0, 0x48, 0x83, 0x0C, 0x24, 0x00}) a_.byte(u8(x));
        if (lock_or || fence_bytes(asm_kind(i))) {
            if (loc_[i->id] != no_loc) {
                Reg d = dest(i, STmp);
                a_.alu_rr(Alu::Xor, d, d, false);
                finish(i, d);
            }
            return;
        }
        int size = int(asm_arg(i));
        if (asm_kind(i) == AsmOp::AtomicLoad) {
            MemRef mr = mem_of(i->ops[1], GTmp);
            Reg d = dest(i, is_fp(i->ty) ? XS : STmp);
            with_mem(mr, [&](const Mem& m) {
                if (i->ty == Ty::F32) a_.sse_rm(0xF3, 0x10, d, m);
                else if (i->ty == Ty::F64) a_.movsd_rm(d, m);
                else a_.load_ext(d, m, size, false, true);
            });
            return finish(i, d);
        }
        Inst* v = i->ops[2];
        if (asm_kind(i) == AsmOp::AtomicXadd || asm_kind(i) == AsmOp::AtomicXchg) {
            bool xadd = asm_kind(i) == AsmOp::AtomicXadd;
            MemRef mr = mem_of(i->ops[1], GTmp);
            Reg d = dest(i, STmp);
            if (mr.m.base == d || mr.m.index == d) d = scratch1();
            move_to(d, v);
            int prefix = size == 2 ? 0x66 : -1;
            with_mem(mr, [&](const Mem& m) {
                if (xadd) {
                    a_.byte(0xF0);
                    a_.rm({0x0F, u8(size == 1 ? 0xC0 : 0xC1)}, d, m, size == 8, size == 1, prefix);
                } else {
                    a_.atomic_xchg(d, m, size);
                }
            });
            return finish(i, d);
        }
        if (is_fp(v->ty)) {
            Reg s = get_xmm(v, XS);
            at_addr(i->ops[1], GTmp, [&](const Mem& m) {
                if (v->ty == Ty::F32) a_.sse_rm(0xF3, 0x11, s, m);
                else a_.movsd_mr(m, s);
            });
        } else if (v->op == Op::Const && (size < 8 || fits_i32(v->imm))) {
            at_addr(i->ops[1], GTmp, [&](const Mem& m) { a_.mov_mi(m, i32(v->imm), size); });
        } else {
            Reg s = get_gpr(v, STmp);
            at_addr(i->ops[1], GTmp, [&](const Mem& m) { a_.mov_mr(m, s, size); });
        }
    }
    static bool owns_r11(const Inst* i) {
        return (i->op == Op::Syscall && !is_inline_atomic_op(i)) || i->op == Op::MemCopy || (i->op == Op::Call && has_stack_args(i));
    }
    static_assert(NoReg == -1);
    static u32 taken_bit(Reg r, u32 bit) { return (u32(u8(r)) >> 7 ^ 1) * bit; }
    u32 tmps_taken() const {
        return taken_bit(tmp_xmm_, 1) | taken_bit(tmp_gpr_, 2) | taken_bit(tmp1_gpr_, 4) | taken_bit(tmp2_gpr_, 8)
            | taken_bit(tmp_xs_, 16);
    }
    void release_tmps() {
        if (tmp1_gpr_ != NoReg && !gpr1_saved_) tmp1_gpr_ = NoReg;
        if ((tmp_xmm_ & tmp_gpr_ & tmp1_gpr_ & tmp2_gpr_ & tmp_xs_) >= 0) release_tmps_taken(0);
    }
    Reg unparked_reg_ = NoReg;
    i32 unparked_disp_ = 0;
    usize unparked_from_ = 0;
    void unpark(Reg r, const Mem& park) {
        usize from = a_.here();
        a_.mov_rm(r, park, true);
        a_.unparked_end = a_.here();
        unparked_from_ = from, unparked_reg_ = r, unparked_disp_ = park.disp;
    }
    void park(const Mem& slot, Reg r) {
        if (r == unparked_reg_ && slot.base == RSP && slot.disp == unparked_disp_ && a_.unparked_end == a_.here()) {
            a_.code.resize(unparked_from_), a_.moves_to = SIZE_MAX;
            a_.forget_last();
            return;
        }
        a_.mov_mr(slot, r, 8);
    }
    void release_tmps_taken(u32 keep) {
        if (!(keep & 1)) {
            if (tmp_saved_) xmm_load(tmp_xmm_, tmp_park());
            tmp_saved_ = false;
            tmp_xmm_ = NoReg;
        }
        if (!(keep & 16)) {
            if (xs_saved_) xmm_load(tmp_xs_, red_zone(park_xs));
            xs_saved_ = false;
            tmp_xs_ = NoReg;
        }
        if (!(keep & 2)) {
            if (gpr_saved_) unpark(tmp_gpr_, gpr_park());
            gpr_saved_ = false;
            tmp_gpr_ = NoReg;
        }
        if (!(keep & 4)) {
            if (gpr1_saved_) unpark(tmp1_gpr_, gpr1_park());
            gpr1_saved_ = false;
            tmp1_gpr_ = NoReg;
        }
        if (!(keep & 8)) {
            if (gpr2_saved_) unpark(tmp2_gpr_, gpr2_park());
            gpr2_saved_ = false;
            tmp2_gpr_ = NoReg;
        }
    }

    void dispatch(int call_or_jmp, Reg id, Function* callee) {
        if (!pie_) {
            a_.rm({0xFF}, call_or_jmp, Mem{NoReg, id, 8, 0}, false);
            return out_.calls.push_back({a_.last_abs_disp, callee, true});
        }
        a_.rip_rel = true;
        a_.lea(R11, Mem{NoReg, NoReg, 1, 0});
        a_.rip_rel = false;
        out_.calls.push_back({a_.last_abs_disp, callee, true});
        a_.alu_rm(Alu::Add, R11, Mem{R11, id, 8, 0}, true);
        a_.rr({0xFF}, call_or_jmp, R11, false);
    }

    void inst_body(Inst* i, Block* next) {
        bool w = i->ty == Ty::I64;
        if (calls(i)) k1_val_ = nullptr;
#ifdef FTL_CHECKED
        if (!ivec_insts_ && (is_ivec_ty(i->ty) || i->op == Op::VOp))
            fatal("internal: {}: an integer vector instruction decide_frame did not see", f_.name);
#endif
        if (ivec_insts_ && (is_ivec_ty(i->ty) || i->op == Op::VOp) && i->op != Op::Load && i->op != Op::Phi
            && i->op != Op::Copy && i->op != Op::VMem && i->op != Op::Call && i->op != Op::Arg) {
            vec_int(i);
            return;
        }
        if (is_compare(i->op)) {
            bool byte_bool = opt_ && byte_bool_compare(i);
            bool ext = !opt_ || !byte_bool;
            if (Inst* x = i->ops[0]; opt_ && !byte_bool && i->op == Op::Slt && is_zero_const(i->ops[1])
                && (x->ty == Ty::I32 || x->ty == Ty::I64) && (in_reg(x) || spilled(x))) {
                for (const Inst*& z : zext_bools_) z = z == i ? nullptr : z;
                Reg d = dest(i, STmp);
                move_to(d, x);
                a_.shift_i(Shift::Shr, d, x->ty == Ty::I64 ? 63 : 31, x->ty == Ty::I64);
                return finish(i, d);
            }
            if (opt_ && in_reg(i) && (!byte_bool || byte_bool_zeroed(i)) && xor_before_compare(i, reg_of(i))) {
                a_.alu_rr(Alu::Xor, reg_of(i), reg_of(i), false);
                ext = false;
                if (byte_bool) zext_bools_[zext_bool_next_++ & 3] = i;
            } else {
                for (const Inst*& z : zext_bools_) z = z == i ? nullptr : z;
            }
            Cond c = emit_compare(i);
            bool cmp_here = cmp_inst_ == i && cmp_end_ == a_.here();
            Reg d = dest(i, STmp);
            if ((i->op == Op::FEq || i->op == Op::FNe) && i->ops[0] == i->ops[1]) {
                a_.setcc(i->op == Op::FEq ? CNP : CP, d);
                if (ext) a_.movzx8(d, d);
                return finish(i, d);
            }
            a_.setcc(c, d);
            if (i->op == Op::FEq) {
                Reg t = scratch2();
                a_.setcc(CNP, t);
                a_.alu8_rr(0x20, d, t);
            } else if (i->op == Op::FNe) {
                Reg t = scratch2();
                a_.setcc(CP, t);
                a_.alu8_rr(0x08, d, t);
            }
            if (ext) a_.movzx8(d, d);
            finish(i, d);
            if (cmp_here && i->op < Op::FEq) cmp_end_ = a_.here();
            return;
        }
        switch (i->op) {
            case Op::StrAddr:
            case Op::GlobalAddr: {
                Reg d = dest(i, STmp);
                if (shared_base(i)) {
                    load_base(d, i);
                    return finish(i, d);
                }
                a_.rm({0x8B}, d, tcb_self, true, false, tcb_prefix);
                a_.rr({0x81}, 0, d, true);
                out_.abs.push_back({u32(a_.here()), i32(i->imm), 0, false, true});
                a_.u32le(0);
                return finish(i, d);
            }
            case Op::Mul:
                if (w && mulh_low_in_rax_ && mulh_low_end_ == a_.here() && mulh_low_in_rax_->block == i->block
                    && ((mulh_low_in_rax_->ops[0] == i->ops[0] && mulh_low_in_rax_->ops[1] == i->ops[1])
                        || (mulh_low_in_rax_->ops[0] == i->ops[1] && mulh_low_in_rax_->ops[1] == i->ops[0]))) {
                    Reg d = dest(i, STmp);
                    if (d != RAX) a_.mov_rr(d, RAX, true);
                    return finish(i, d);
                }
                int_binary(i);
                return;
            case Op::Add:
            case Op::Sub:
            case Op::And:
            case Op::Or:
            case Op::Xor:
                if (opt_ && byte_bool_op(i)) {
                    Inst* x = i->ops[0];
                    Inst* y = i->ops[1];
                    Reg d = dest(i, STmp);
                    if (held_in(y, d) || (zext_bool(y) && !zext_bool(x) && !held_in(x, d)))
                        swap(x, y);
                    move_to(d, x);
                    Reg s = get_gpr(y, GTmp);
                    a_.alu8_rr(i->op == Op::And ? 0x20 : i->op == Op::Or ? 0x08 : 0x30, d, s);
                    if (!zext_bool(x)) a_.movzx8(d, d);
                    return finish(i, d);
                }
                int_binary(i);
                return;
            case Op::Shl:
            case Op::Sar:
            case Op::Shr:
            case Op::Rotl: {
                Shift ext = i->op == Op::Shl ? Shift::Shl : i->op == Op::Shr ? Shift::Shr : i->op == Op::Rotl ? Shift::Rol : Shift::Sar;
                if (is_imm32(i->ops[1])) dest_in_dying_operand(i, true);
                Reg d = dest(i, STmp);
                if (skip_[i->ops[0]->id] == Fold::Rol16Ext) {
                    move_to(d, i->ops[0]->ops[0]);
                    a_.rr({0xC1}, 0, d, false, false, 0x66);
                    a_.byte(8);
                    return finish(i, d);
                }
                if (is_imm32(i->ops[1])) {
                    u8 n = u8(i->ops[1]->imm & (w ? 63 : 31));
                    Inst* x = i->ops[0];
                    if (i->op == Op::Shl && n >= 1 && n <= 3 && (keep_flags_ || (in_reg(x) && reg_of(x) != d))) {
                        Reg r = get_gpr(x, d);
                        Mem m = n == 1 ? Mem{r, r, 1, 0} : Mem{NoReg, r, u8(1 << n), 0};
                        a_.lea(d, m, w);
                        return finish(i, d);
                    }
                    if (i->op == Op::Rotl && n && bmi2_ && in_reg(x) && reg_of(x) != d) {
                        a_.vex_rr(3, 3, 0xF0, d, 0, reg_of(x), false, w);
                        a_.byte(u8((w ? 64 : 32) - n));
                        return finish(i, d);
                    }
                    if (i->op == Op::Shr && n && bmi2_ && in_reg(x) && reg_of(x) != d && low_bits_read(i, (w ? 64 : 32) - n)) {
                        a_.vex_rr(3, 3, 0xF0, d, 0, reg_of(x), false, w);
                        a_.byte(n);
                        return finish(i, d);
                    }
                    move_to(d, i->ops[0]);
                    a_.shift_i(ext, d, n, w);
                    if (n && i->op != Op::Rotl) {
                        finish(i, d);
                        zf_from(i);
                        return;
                    }
                } else if (bmi2_shift(i)) {
                    Reg x = get_gpr(i->ops[0], STmp), c = get_gpr(i->ops[1], GTmp);
                    a_.vex_rr(2, i->op == Op::Shl ? 1 : i->op == Op::Shr ? 3 : 2, 0xF7, d, c, x, false, w);
                } else {
                    if (i->ops[1]->op == Op::Neg && skip_[i->ops[1]->id] == Fold::ShiftCount) ext = Shift::Ror;
                    move_to(RCX, i->ops[1]);
                    move_to(d, i->ops[0]);
                    a_.shift_cl(ext, d, w);
                }
                return finish(i, d);
            }
            case Op::SDiv:
            case Op::UDiv:
            case Op::SRem:
            case Op::URem: {
                bool sign = i->op == Op::SDiv || i->op == Op::SRem;
                bool quot = i->op == Op::SDiv || i->op == Op::UDiv;
                if (quot_rem_ && quot_rem_end_ == a_.here() && quot_rem_->block == i->block && quot_rem_->ty == i->ty
                    && quot_rem_->ops[0] == i->ops[0] && quot_rem_->ops[1] == i->ops[1]
                    && (quot_rem_->op == Op::SDiv || quot_rem_->op == Op::SRem) == sign) {
                    finish(i, quot ? RAX : RDX);
                    quot_rem_ = nullptr;
                    return;
                }
                move_to(RAX, i->ops[0]);
                Inst* y = i->ops[1];
                if (is_imm32(y) && is_pow2_divisor(y)) {
                    int k = __builtin_ctzll(u64(y->imm)), bits = w ? 64 : 32;
                    if (!sign && i->op == Op::UDiv) {
                        a_.shift_i(Shift::Shr, RAX, u8(k), w);
                    } else if (!sign) {
                        a_.alu_ri(Alu::And, RAX, i32(y->imm - 1), w);
                    } else {
                        Reg t = scratch1();
                        a_.mov_rr(t, RAX, w);
                        a_.shift_i(Shift::Sar, t, u8(bits - 1), w);
                        a_.shift_i(Shift::Shr, t, u8(bits - k), w);
                        a_.alu_rr(Alu::Add, t, RAX, w);
                        if (i->op == Op::SDiv) {
                            a_.mov_rr(RAX, t, w);
                            a_.shift_i(Shift::Sar, RAX, u8(k), w);
                        } else {
                            a_.alu_ri(Alu::And, t, i32(-y->imm), w);
                            a_.alu_rr(Alu::Sub, RAX, t, w);
                        }
                    }
                    return finish(i, RAX);
                }
                if (is_imm32(y)
                    && (sign ? y->imm >= 3 : (w ? u64(y->imm) : u32(y->imm)) >= 3)) {
                    divide_by_constant(i, y->imm, sign, w);
                    return;
                }
                if (sign) a_.cqo(w);
                else a_.alu_rr(Alu::Xor, RDX, RDX, false);
                Unary ext = sign ? Unary::Idiv : Unary::Div;
                if (spilled(y)) a_.unary_m(ext, spill_mem(loc_[y->id]), w);
                else a_.unary(ext, get_gpr(y, RCX), w);
                finish(i, quot ? RAX : RDX);
                quot_rem_ = i, quot_rem_end_ = a_.here();
                return;
            }
            case Op::MulHS:
            case Op::MulHU: {
                move_to(RAX, i->ops[0]);
                Inst* y = i->ops[1];
                if (spilled(y)) a_.unary_m(i->op == Op::MulHS ? Unary::Imul : Unary::Mul, spill_mem(loc_[y->id]), true);
                else a_.unary(i->op == Op::MulHS ? Unary::Imul : Unary::Mul, get_gpr(y, RCX), true);
                finish(i, RDX);
                mulh_low_in_rax_ = i, mulh_low_end_ = a_.here();
                return;
            }
            case Op::Neg:
            case Op::Not: {
                Reg d = dest(i, STmp);
                move_to(d, i->ops[0]);
                a_.unary(i->op == Op::Neg ? Unary::Neg : Unary::Not, d, w);
                finish(i, d);
                if (i->op == Op::Neg) note_sub(nullptr, i->ops[0]);
                return;
            }
            case Op::Bswap: {
                Reg d = dest(i, STmp);
                move_to(d, i->ops[0]);
                a_.bswap(d, w);
                return finish(i, d);
            }
            case Op::Ovf: {
                Cond c = emit_ovf(i);
                Reg d = dest(i, STmp);
                a_.setcc(c, d);
                a_.movzx8(d, d);
                return finish(i, d);
            }
            case Op::AddC:
            case Op::SubB: return carry_arith(i);
            case Op::Carry: {
                Reg d = dest(i, STmp);
                a_.setcc(CB, d);
                a_.movzx8(d, d);
                return finish(i, d);
            }
            case Op::GOp: {
                auto kind = static_cast<GOpKind>(i->imm & 15);
                int bytes = int(i->imm >> 4);
                Inst* x = i->ops[0];
                Inst* y = i->ops[1];
                Reg d = dest(i, STmp);
                if (kind == GOpKind::Crc32) {
                    if (x_copy_clobbers_y(x, y, d)) d = scratch1();
                    Reg ry = get_gpr(y, GTmp);
                    move_to(d, x);
                    if (bytes == 2) a_.byte(0x66);
                    a_.rr(
                        {0x0F, 0x38, u8(bytes == 1 ? 0xF0 : 0xF1)}, d, ry, bytes == 8, bytes == 1, 0xF2
                    );
                } else if (kind == GOpKind::Lzcnt) {
                    a_.rr({0x0F, 0xBD}, d, get_gpr(x, GTmp), bytes == 8, false, 0xF3);
                } else {
                    Reg rx = get_gpr(x, STmp), ry = get_gpr(y, GTmp);
                    if (kind == GOpKind::Bzhi || kind == GOpKind::Bextr)
                        a_.vex_rr(2, 0, kind == GOpKind::Bzhi ? 0xF5 : 0xF7, d, ry, rx, false, bytes == 8);
                    else a_.vex_rr(2, kind == GOpKind::Pdep ? 3 : 2, 0xF5, d, rx, ry, false, bytes == 8);
                }
                return finish(i, d);
            }
            case Op::Popcnt: {
                Reg d = dest(i, STmp);
                a_.rr({0x0F, 0xB8}, d, get_gpr(i->ops[0], GTmp), w, false, 0xF3);
                return finish(i, d);
            }
            case Op::Clz:
            case Op::Ctz: {
                Reg d = dest(i, STmp);
                Reg s = get_gpr(i->ops[0], GTmp);
                if (i->op == Op::Clz ? lzcnt_ : bmi_) {
                    a_.rr({0x0F, u8(i->op == Op::Clz ? 0xBD : 0xBC)}, d, s, w, false, 0xF3);
                } else if (i->imm == 1) {
                    i64 bits = w ? 64 : 32;
                    Reg t = gpr_tmp();
                    a_.mov_ri(t, i->op == Op::Clz ? 2 * bits - 1 : bits, false);
                    if (i->op == Op::Clz) a_.bsr(d, s, w);
                    else a_.bsf(d, s, w);
                    a_.cmov(CE, d, t, w);
                    if (i->op == Op::Clz) a_.alu_ri(Alu::Xor, d, i32(bits - 1), w);
                } else if (i->op == Op::Clz) {
                    a_.bsr(d, s, w);
                    a_.alu_ri(Alu::Xor, d, w ? 63 : 31, w);
                } else {
                    a_.bsf(d, s, w);
                }
                return finish(i, d);
            }
            case Op::FAdd:
            case Op::FSub:
            case Op::FMul:
            case Op::FDiv:
            case Op::FMin:
            case Op::FMax: {
                auto low_lane = [&](Inst* v) {
                    return v->op == Op::VLane && skip_[v->id] == Fold::LowBits ? v->ops[0] : v;
                };
                Inst* x = low_lane(i->ops[0]);
                Inst* y = low_lane(i->ops[1]);
                Reg d = dest_or_dying(i, x);
                bool comm = i->op == Op::FAdd || i->op == Op::FMul;
                u8 opc = sse_fp_opcode(i->op);
                if (a_.vex_mode && (in_reg(x) ? reg_of(x) != d : in_reg(y))) {
                    int pp = i->ty == Ty::V2F64 ? 1 : Asm::vex_pp(ss_sd(i->ty));
                    MemRef bm;
                    bool mem = in_reg(x) ? in_memory(y, bm) : comm && in_memory(x, bm);
                    Reg ra = !in_reg(x) && mem ? reg_of(y) : get_xmm(x, held_in(y, d) ? XTmp : d);
                    if (mem) with_mem(bm, [&](const Mem& m) { a_.vex_rm(1, pp, opc, d, ra, m, false); });
                    else a_.vex_rr(1, pp, opc, d, ra, get_xmm(y, XTmp), false);
                    return finish(i, d);
                }
                if (x_copy_clobbers_y(x, y, d)) {
                    if (comm) swap(x, y);
                    else d = xs();
                }
                move_to(d, x);
                MemRef ym;
                u8 prefix = i->ty == Ty::V2F64 ? 0x66 : ss_sd(i->ty);
                if ((i->ty != Ty::V2F64 || a_.vex_mode) && in_memory(y, ym))
                    with_mem(ym, [&](const Mem& m) { a_.sse_rm(prefix, opc, d, m); });
                else a_.sse_rr(prefix, opc, d, get_xmm(y, XTmp));
                return finish(i, d);
            }
            case Op::Splat: {
                Reg d = dest(i, XS);
                if (a_.vex_mode && in_reg(i->ops[0])) {
                    Reg rx = reg_of(i->ops[0]);
                    a_.vex_rr(1, 1, 0x14, d, rx, rx, false);
                } else {
                    move_to(d, i->ops[0]);
                    a_.sse_rr(0x66, 0x14, d, d);
                }
                return finish(i, d);
            }
            case Op::VPack: {
                Inst* x = i->ops[0];
                Inst* y = i->ops[1];
                Reg d = dest(i, XS);
                if (a_.vex_mode && in_reg(x) && reg_of(x) != d) {
                    a_.vex_rr(1, 1, 0x14, d, reg_of(x), get_xmm(y, XTmp), false);
                    return finish(i, d);
                }
                if (x_copy_clobbers_y(x, y, d)) d = xs();
                move_to(d, x);
                a_.sse_rr(0x66, 0x14, d, get_xmm(y, XTmp));
                return finish(i, d);
            }
            case Op::VToInt: vec_to_int(i); return;
            case Op::VMem: {
                if (i->ops.size() == 1) {
                    MemRef mr = mem_of(i->ops[0], GTmp);
                    static const int hint[4] = {0, 3, 2, 1};
                    bool wr = (i->imm & 4) && prefetchw_bit(mod_, f_);
                    with_mem(mr, [&](const Mem& m) {
                        a_.rm({0x0F, u8(wr ? 0x0D : 0x18)}, wr ? 1 : hint[i->imm & 3], m, false);
                    });
                    return;
                }
                i64 enc = i->imm;
                if (is_vec_ty(i->ops[1]->ty)) {
                    bool ld = i->ty != Ty::None, l = (enc & vop_l256) != 0, vw = (enc & vop_w) != 0;
                    if (i->ops.size() == 4) {
                        Reg base = get_gpr(i->ops[0], GTmp), mk = xmm_tmp();
                        move_to(mk, i->ops[1]);
                        Reg x = get_xmm(i->ops[2], XS), r = dest(i, XS), q = NoReg;
                        if (r == x && in_reg(i->ops[2])) a_.vmovaps_rr(x = xs(), r, true);
                        else if (r == x) {
                            r = q = mk != XMM0 && x != XMM0 ? XMM0 : mk != XMM1 && x != XMM1 ? XMM1 : XMM2;
                            if (has_zmm_) xmm_copy(ZMM16, q);
                            else xmm_store(red_zone(park_vconst), q);
                        }
                        move_to(r, i->ops[3]);
                        Mem vm{base, x, u8(enc >> vop_imm_shift), 0};
                        a_.vex_rm(2, 1, u8(enc), r, mk, vm, l, vw);
                        finish(i, r);
                        if (q != NoReg && has_zmm_) xmm_copy(q, ZMM16), a_.evex_rr(1, 1, 0xEF, ZMM16, ZMM16, ZMM16, 0);
                        else if (q != NoReg) xmm_load(q, red_zone(park_vconst));
                        return;
                    }
                    Reg mk = get_xmm(i->ops[1], XTmp);
                    Reg r = ld ? dest(i, XS) : get_xmm(i->ops[2], XS);
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) {
                        a_.vex_rm(2, 1, u8(enc + (ld ? 0 : 2)), r, mk, m, l, vw);
                    });
                    if (ld) finish(i, r);
                    return;
                }
                int map = vex_map(enc), pp = vex_pp(enc);
                bool load = i->ty != Ty::None, cx = map == 2;
                int ll = enc & vop_l512 ? 2 : enc & vop_l256 ? 1 : 0;
                int n = cx ? ((enc & 0xFF) < 0x80 ? 1 : 4) << (enc & vop_w ? 1 : 0) : 16 << ll;
                if (i->ops.size() == 4) {
                    Reg base = get_gpr(i->ops[0], GTmp), x = get_xmm(i->ops[load ? 2 : 3], XTmp);
                    Reg r = load ? dest(i, ZMM16) : get_xmm(i->ops[2], XS);
                    if (load && r == x) r = ZMM16;
                    if (load && r == ZMM16) xmm_copy(r, get_xmm(i->ops[3], XS));
                    else if (load) move_to(r, i->ops[3]);
                    if (Inst* k = i->ops[1]; k->op == Op::Const && (k->imm & 0xFFFF) == 0xFFFF)
                        a_.vex_rr(1, 0, 0x46, 1, 0, 0, true, false);
                    else
                        a_.kmovq_kr(1, get_gpr(k, STmp));
                    Mem m{base, x, u8(enc >> vop_imm_shift), 0};
                    a_.evex_rm(2, 1, u8(enc), r, x >= ZMM16 ? ZMM16 : 0, m, ll, enc & vop_w, n, 1);
                    k1_val_ = nullptr;
                    if (!load) return;
                    finish(i, r);
                    if (r == ZMM16) a_.evex_rr(1, 1, 0xEF, ZMM16, ZMM16, ZMM16, 0);
                    return;
                }
                bool nomask = !load && !cx && (enc & vop_kzero);
                if (!nomask) load_k1(i->ops[1]);
                Reg r = load ? dest(i, XS) : get_xmm(i->ops[2], XS);
                at_addr(i->ops[0], GTmp, [&](const Mem& m) {
                    a_.evex_rm(
                        map, pp, u8(enc + (load || cx || nomask ? 0 : 0x10)), r, 0, m, ll, enc & vop_w, n,
                        nomask ? 0 : kmask_, load
                    );
                });
                if (load) finish(i, r);
                return;
            }
            case Op::VLane: {
                Reg d = dest(i, XS);
                if (i->imm && a_.vex_mode && in_reg(i->ops[0])) {
                    Reg rx = reg_of(i->ops[0]);
                    a_.vex_rr(1, 1, 0x15, d, rx, rx, false);
                } else {
                    move_to(d, i->ops[0]);
                    if (i->imm) a_.sse_rr(0x66, 0x15, d, d);
                }
                return finish(i, d);
            }
            case Op::FNeg:
            case Op::FAbs: {
                bool neg = i->op == Op::FNeg;
                Reg d = dest(i, XS);
                Reg x = NoReg;
                if (vex()) x = get_xmm(i->ops[0], XTmp);
                else move_to(d, i->ops[0]);
                if (x != NoReg && !neg && i->ops.size() == 2 && in_reg(i->ops[1])) {
                    a_.vex_rr(1, 1, 0x54, d, x, reg_of(i->ops[1]), false);
                    return finish(i, d);
                }
                bool single = i->ty == Ty::F32;
                MemRef mask = pool_mem(neg ? (single ? PoolReq::SignMask32 : PoolReq::SignMask64)
                                           : (single ? PoolReq::AbsMask32 : PoolReq::AbsMask64));
                u8 opc = neg ? 0x57 : 0x54;
                with_mem(mask, [&](const Mem& m) {
                    if (x != NoReg) a_.vex_rm(1, 1, opc, d, x, m, false);
                    else a_.sse_rm(0x66, opc, d, m);
                });
                return finish(i, d);
            }
            case Op::FCopySign: {
                Inst* a = i->ops[0];
                Reg t = xmm_tmp();
                move_to(t, i->ops[1]);
                auto mask_op = [&](Reg r, PoolReq::Kind k) {
                    with_mem(pool_mem(k), [&](const Mem& m) { a_.sse_rm(0x66, 0x54, r, m); });
                };
                bool single = i->ty == Ty::F32;
                mask_op(t, single ? PoolReq::SignMask32 : PoolReq::SignMask64);
                Reg s = xs();
                move_to(s, a);
                if (a->op != Op::FConst || std::signbit(a->fimm))
                    mask_op(s, single ? PoolReq::AbsMask32 : PoolReq::AbsMask64);
                a_.sse_rr(0x66, 0x56, s, t);
                return finish(i, s);
            }
            case Op::FSqrt: {
                Reg d = dest(i, XS);
                if (i->ty == Ty::V2F64) {
                    Reg x = get_xmm(i->ops[0], XTmp);
                    if (a_.vex_mode) a_.vex_rr(1, 1, 0x51, d, 0, x, false);
                    else a_.sse_rr(0x66, 0x51, d, x);
                    return finish(i, d);
                }
                scalar_rr(ss_sd(i->ty), 0x51, d, get_xmm(i->ops[0], XTmp));
                return finish(i, d);
            }
            case Op::FRound: {
                Reg d = dest(i, XS);
                Reg x = get_xmm(i->ops[0], XTmp);
                u8 opc = i->ty == Ty::F32 ? 0x0A : 0x0B;
                if (vex()) a_.vex_rr(3, 1, opc, d, x, x, false);
                else a_.rr({0x0F, 0x3A, opc}, d, x, false, false, 0x66);
                a_.byte(u8(i->imm));
                return finish(i, d);
            }
            case Op::FFma: {
                Inst* x = i->ops[0];
                Inst* y = i->ops[1];
                bool neg = false;
                bool sd = i->ty == Ty::F64;
                if (skip_[x->id] == Fold::FmaNeg) x = x->ops[0], neg = true;
                else if (skip_[y->id] == Fold::FmaNeg) y = y->ops[0], neg = true;
                auto in_mem = [&](Inst* v, MemRef& out) {
                    if (in_reg(v)) return false;
                    if (in_memory(v, out)) return true;
                    if (v->op != Op::FConst) return false;
                    out = pool_ref(v);
                    return true;
                };
                MemRef ym;
                if (!in_reg(x) && (in_reg(y) || !in_mem(y, ym))) swap(x, y);
                Reg d = dest(i, XS);
                Inst* z = i->ops[2];
                if (!is_xs(d) && x != y && (held_in(x, d) || held_in(y, d)) && !held_in(z, d)) {
                    Inst* other = held_in(x, d) ? y : x;
                    Reg orr = get_xmm(other, XTmp);
                    MemRef zm;
                    u8 op = neg ? 0xAD : 0xA9;
                    if (in_mem(z, zm)) with_mem(zm, [&](const Mem& m) { a_.fma_sd_rm(op, d, orr, m, sd); });
                    else a_.fma_sd_rr(op, d, orr, get_xmm(z, XS), sd);
                    return finish(i, d);
                }
                Reg acc = held_in(x, d) || held_in(y, d) ? xs() : d;
                move_to(acc, i->ops[2]);
                Reg xr = get_xmm(x, XTmp);
                u8 op = neg ? 0xBD : 0xB9;
                if (in_mem(y, ym)) with_mem(ym, [&](const Mem& m) { a_.fma_sd_rm(op, acc, xr, m, sd); });
                else if (in_reg(y) || in_reg(x)) a_.fma_sd_rr(op, acc, xr, get_xmm(y, XTmp), sd);
                else fatal("internal: fma operands");
                a_.movaps_rr(d, acc);
                return finish(i, d);
            }
            case Op::SIToF: {
                Reg d = dest(i, XS);
                Reg s = get_gpr(i->ops[0], STmp);
                if (Reg m = quiet_xmm(); m != NoReg && a_.vex_mode)
                    a_.vex_rr(1, a_.vex_pp(ss_sd(i->ty)), 0x2A, d, m, s, false, i->ops[0]->ty == Ty::I64);
                else {
                    a_.xorpd(d, d);
                    a_.sse_rr(ss_sd(i->ty), 0x2A, d, s, i->ops[0]->ty == Ty::I64);
                }
                return finish(i, d);
            }
            case Op::UIToF: {
                Reg d = dest(i, XS);
                Reg x = scratch1(), t = scratch2();
                move_to(x, i->ops[0]);
                a_.xorpd(d, d);
                a_.test_rr(x, x, true);
                usize neg = a_.jcc(CS);
                a_.sse_rr(ss_sd(i->ty), 0x2A, d, x, true);
                usize done = a_.jmp();
                a_.patch32(neg, u32(a_.pos() - (neg + 4)));
                a_.mov_rr(t, x, true);
                a_.shift_i(Shift::Shr, t, 1, true);
                a_.alu_ri(Alu::And, x, 1, true);
                a_.alu_rr(Alu::Or, t, x, true);
                a_.sse_rr(ss_sd(i->ty), 0x2A, d, t, true);
                a_.sse_rr(ss_sd(i->ty), 0x58, d, d);
                a_.patch32(done, u32(a_.pos() - (done + 4)));
                return finish(i, d);
            }
            case Op::FRound32: {
                Reg d = dest(i, XS);
                scalar_rr(0xF2, 0x5A, d, get_xmm(i->ops[0], XTmp));
                a_.sse_rr(0xF3, 0x5A, d, d);
                return finish(i, d);
            }
            case Op::FToSI: {
                Reg d = dest(i, STmp);
                a_.sse_rr(ss_sd(i->ops[0]->ty), 0x2C, d, get_xmm(i->ops[0], XS), i->ty == Ty::I64);
                return finish(i, d);
            }
            case Op::Bitcast: {
                if (is_xmm_ty(i->ty)) {
                    Reg d = dest(i, XS);
                    move_to(d, i->ops[0]);
                    return finish(i, d);
                }
                Reg d = dest(i, STmp);
                Reg s = get_xmm(i->ops[0], XS);
                if (i->ty == Ty::I32) a_.sse_rr(0x66, 0x7E, s, d);
                else a_.movq_rx(d, s);
                return finish(i, d);
            }
            case Op::FExt:
            case Op::FTrunc: {
                Reg d = dest(i, XS);
                MemRef sm;
                if (in_memory(i->ops[0], sm)) {
                    a_.xorpd(d, d);
                    with_mem(sm, [&](const Mem& m) { a_.sse_rm(ss_sd(i->ops[0]->ty), 0x5A, d, m); });
                } else scalar_rr(ss_sd(i->ops[0]->ty), 0x5A, d, get_xmm(i->ops[0], XTmp));
                return finish(i, d);
            }
            case Op::SExt:
            case Op::ZExt: {
                Reg d = dest(i, STmp);
                Inst* x = i->ops[0];
                if (spilled(x) && x->ty == Ty::I32)
                    a_.load_ext(d, spill_mem(loc_[x->id]), 4, i->op == Op::SExt, true);
                else if (i->op == Op::SExt) a_.movsxd(d, get_gpr(x, STmp));
                else if (Reg s = get_gpr(x, STmp); s != d || !zero_upper(x)) a_.mov_rr(d, s, false);
                return finish(i, d);
            }
            case Op::Trunc: {
                if (spilled(i) && spilled(i->ops[0]) && loc_[i->id] == loc_[i->ops[0]->id])
                    return;
                Reg d = dest(i, STmp);
                a_.mov_rr(d, get_gpr(i->ops[0], d), true);
                return finish(i, d);
            }
            case Op::SExt8:
            case Op::ZExt8:
            case Op::SExt16:
            case Op::ZExt16: {
                Reg d = dest(i, STmp);
                if (skip_[i->ops[0]->id] == Fold::ByteSwap16) {
                    move_to(d, i->ops[0]->ops[0]->ops[0]);
                    a_.rr({0xC1}, 0, d, false, false, 0x66);
                    a_.byte(8);
                    return finish(i, d);
                }
                bool w = i->ty == Ty::I64;
                if (spilled(i->ops[0])) {
                    bool sign = i->op == Op::SExt8 || i->op == Op::SExt16;
                    a_.load_ext(d, spill_mem(loc_[i->ops[0]->id]), i->op == Op::SExt8 || i->op == Op::ZExt8 ? 1 : 2, sign, w);
                    return finish(i, d);
                }
                Reg s = get_gpr(i->ops[0], STmp);
                if (i->op == Op::SExt8) a_.movsx8(d, s, w);
                else if (i->op == Op::ZExt8) a_.movzx8(d, s);
                else if (i->op == Op::SExt16) a_.movsx16(d, s, w);
                else a_.movzx16(d, s);
                return finish(i, d);
            }
            case Op::Load: {
                MemRef mr = mem_of(i->ops[0], GTmp);
                bool xmm = is_xmm_ty(i->ty);
                Reg d = dest(i, xmm ? XS : STmp);
                if (i->ty == Ty::F64 && i->mem == Ty::F32) a_.xorpd(d, d);
                with_mem(mr, [&](const Mem& m) {
                    if (!xmm) a_.load_ext(d, m, int(ty_size(i->mem)), i->mem_signed, w);
                    else if (i->ty == Ty::V512) a_.vmovdqu64_rm(d, m);
                    else if (i->ty == Ty::V256 || (i->ty == Ty::V128 && vex())) a_.vmovdqu_rm(d, m, i->ty == Ty::V256);
                    else if (i->ty == Ty::V2F64 || i->ty == Ty::V128) a_.movups_rm(d, m);
                    else if (i->ty == Ty::F32) a_.sse_rm(0xF3, 0x10, d, m);
                    else if (i->ty == Ty::F64 && i->mem == Ty::F32) a_.sse_rm(0xF3, 0x5A, d, m);
                    else a_.movsd_rm(d, m);
                });
                return finish(i, d);
            }
            case Op::Store: {
                Inst* v = i->ops[1];
                int size = int(ty_size(i->mem));
                if (skip_[v->id] == Fold::Rmw && size < 4) {
                    Inst* u = !is_alu(v->op) ? v->ops[0] : v;
                    Inst* x = u->ops[1];
                    Alu op = alu_of(u->op);
                    int pfx = size == 2 ? 0x66 : -1;
                    if (x->is_const()) {
                        at_addr(i->ops[0], GTmp, [&](const Mem& m) {
                            a_.rm({u8(size == 2 ? 0x83 : 0x80)}, int(op), m, false, false, pfx);
                            a_.byte(u8(x->imm));
                        });
                    } else {
                        Reg r = get_gpr(x, STmp);
                        at_addr(i->ops[0], GTmp, [&](const Mem& m) {
                            a_.rm({u8(int(op) * 8 + (size == 2 ? 1 : 0))}, r, m, false, size == 1, pfx);
                        });
                    }
                } else if (skip_[v->id] == Fold::Rmw) {
                    Inst* x = v->ops[1];
                    bool w = i->mem == Ty::I64;
                    Alu op = alu_of(v->op);
                    if (is_imm32(x)) {
                        at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.alu_mi(op, m, i32(x->imm), w); });
                    } else {
                        Reg r = get_gpr(x, STmp);
                        at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.alu_mr(op, m, r, w); });
                    }
                } else if (i->mem == Ty::V512) {
                    Reg s = get_xmm(v, XS);
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.vmovdqu64_mr(m, s); });
                } else if (i->mem == Ty::V256 || (i->mem == Ty::V128 && vex())) {
                    Reg s = get_xmm(v, XS);
                    if (skip_[v->id] == Fold::LowBits && v->op == Op::VOp && v->imm == x86_vop_high128) {
                        at_addr(i->ops[0], GTmp, [&](const Mem& m) { vex_encoded_mem(v->imm, s, 0, m); });
                        return;
                    }
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.vmovdqu_mr(m, s, i->mem == Ty::V256); });
                } else if (i->mem == Ty::V2F64 || i->mem == Ty::V128) {
                    Reg s = get_xmm(v, XS);
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.movups_mr(m, s); });
                } else if (i64 bits; (i->mem == Ty::F32 || i->mem == Ty::F64) && fp_const_bits(v, i->mem, bits)) {
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.mov_mi(m, i32(bits), size); });
                } else if (i->mem == Ty::F32 && v->ty == Ty::F32) {
                    Reg s = get_xmm(v, XS);
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.sse_rm(0xF3, 0x11, s, m); });
                } else if (i->mem == Ty::F32) {
                    Reg s = get_xmm(v, XS), c = xs();
                    scalar_rr(0xF2, 0x5A, c, s);
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.sse_rm(0xF3, 0x11, c, m); });
                } else if (i->mem == Ty::F64) {
                    Reg s = get_xmm(v, XS);
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.movsd_mr(m, s); });
                } else if (is_imm32(v)) {
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.mov_mi(m, i32(v->imm), size); });
                } else if (size == 8 && is_sym_imm(v)) {
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.mov_mi(m, sym_placeholder, 8); });
                    sym_imm_reloc(v);
                } else {
                    Reg s = get_gpr(v, STmp);
                    at_addr(i->ops[0], GTmp, [&](const Mem& m) { a_.mov_mr(m, s, size); });
                }
                return;
            }
            case Op::Const: {
                if (loc_[i->id] == no_loc) return;
                if (!in_reg(i) && loc_[i->id] < 0
                    && (i->ty == Ty::I64 ? fits_i32(i->imm) : i->imm >= 0 && i->imm <= INT32_MAX)) {
                    a_.mov_mi(spill_mem(loc_[i->id]), i32(i->imm), 8);
                    return;
                }
                Reg d = dest(i, STmp);
                a_.mov_ri(d, i->imm, i->ty != Ty::I32);
                return finish(i, d);
            }
            case Op::FConst: {
                if (loc_[i->id] == no_loc) return;
                Reg d = dest(i, XS);
                with_mem(pool_ref(i), [&](const Mem& m) { a_.movsd_rm(d, m); });
                return finish(i, d);
            }
            case Op::Copy: {
                if (loc_[i->id] == no_loc) return;
                Reg d = dest(i, is_xmm_ty(i->ty) ? XS : STmp);
                move_to(d, i->ops[0]);
                return finish(i, d);
            }
            case Op::MemCopy: {
                i64 n = i->imm, o = 0;
                Reg dr = RAX, sr = RCX;
                if (n > 512) move_to(RAX, i->ops[0]), move_to(RCX, i->ops[1]);
                else dr = get_gpr(i->ops[0], RAX), sr = get_gpr(i->ops[1], RCX);
                Reg c = n >= 16 ? xs() : NoReg;
                if (n > 512) {
                    bool y = has_ymm_ || has_zmm_;
                    i64 m = n / 128 * 128;
                    if (fits_i32(m)) {
                        a_.lea(RAX, Mem{RAX, NoReg, 1, i32(m)});
                        a_.lea(RCX, Mem{RCX, NoReg, 1, i32(m)});
                        a_.mov_ri(RDX, -m, true);
                    } else {
                        a_.mov_ri(RDX, m, true);
                        a_.alu_rr(Alu::Add, RAX, RDX, true);
                        a_.alu_rr(Alu::Add, RCX, RDX, true);
                        a_.unary(Unary::Neg, RDX, true);
                    }
                    usize top = a_.pos();
                    for (i32 d = 0; d < 128; d += y ? 32 : 16) {
                        Mem s{RCX, RDX, 1, d}, t{RAX, RDX, 1, d};
                        if (y) a_.vmovdqu_rm(c, s, true), a_.vmovdqu_mr(t, c, true);
                        else a_.movups_rm(c, s), a_.movups_mr(t, c);
                    }
                    a_.alu_ri(Alu::Add, RDX, 128, true);
                    usize back = a_.jcc(CNE);
                    a_.patch32(back, u32(i64(top) - i64(back + 4)));
                    n -= m;
                }
                if (has_ymm_ || has_zmm_)
                    for (; o + 32 <= n; o += 32) {
                        a_.vmovdqu_rm(c, Mem{sr, NoReg, 1, i32(o)}, true);
                        a_.vmovdqu_mr(Mem{dr, NoReg, 1, i32(o)}, c, true);
                    }
                for (; o + 16 <= n; o += 16) {
                    Mem s{sr, NoReg, 1, i32(o)}, d{dr, NoReg, 1, i32(o)};
                    if (has_ymm_ || has_zmm_) {
                        a_.vmovdqu_rm(c, s, false);
                        a_.vmovdqu_mr(d, c, false);
                    } else {
                        a_.movups_rm(c, s);
                        a_.movups_mr(d, c);
                    }
                }
                for (; o + 8 <= n; o += 8) {
                    a_.mov_rm(R11, Mem{sr, NoReg, 1, i32(o)}, true);
                    a_.mov_mr(Mem{dr, NoReg, 1, i32(o)}, R11, 8);
                }
                for (int w = 4; w; w /= 2)
                    if (o + w <= n) {
                        Mem s{sr, NoReg, 1, i32(o)};
                        if (w == 4) a_.mov_rm(R11, s, false);
                        else a_.load_ext(R11, s, w, false, false);
                        a_.mov_mr(Mem{dr, NoReg, 1, i32(o)}, R11, w);
                        o += w;
                    }
                return;
            }
            case Op::Call: {
                const ThinVec<Function*>& table = i->callee ? i->callee->fnptr_table : no_table_;
                bool bound = !table.empty() && !i->callee->fnptr_unchecked;
                Reg id = NoReg;
                for (int gi = 0, fi = 0, k = 0; !table.empty() && k <= i->callee->dispatch_arg; ++k)
                    id = next_arg_reg(sse_arg(i->ops[k]->ty), gi, fi);
                if (tail_call(i)) {
                    Vec<Move> moves;
                    int gi = 0, fi = 0;
                    for (Inst* o : i->ops) moves.push_back({next_arg_reg(sse_arg(o->ty), gi, fi), o});
                    parallel_move(moves);
                    release_tmps();
                    leave_avx();
                    if (framed_) leave_frame();
                    if (!table.empty()) {
                        if (bound) {
                            a_.alu_ri(Alu::Cmp, id, i32(table.size()), true);
                            out_.calls.push_back({a_.jcc(CAE), table[0]});
                        }
                        dispatch(4, id, i->callee);
                        if (dbg_) [[unlikely]] cfi_frame(framed_);
                        return;
                    }
                    out_.calls.push_back({a_.jmp(), i->callee});
                    if (dbg_) [[unlikely]] cfi_frame(framed_);
                    return;
                }
                save_before_call(i);
                Vec<Move> moves = std::move(call_moves_);
                moves.clear();
                moves.reserve(i->ops.size());
                Vec<Inst*> stack_args;
                int gi = 0, fi = 0;
                for (Inst* o : i->ops) {
                    if (Reg r = next_arg_reg(sse_arg(o->ty), gi, fi); r != NoReg) moves.push_back({r, o});
                    else stack_args.push_back(o);
                }
                i32 stack_bytes = i32(stack_args.size()) * 8;
                if (stack_args.size() % 2) {
                    a_.alu_ri(Alu::Sub, RSP, 8, true);
                    stack_bytes += 8;
                }
                for (usize k = stack_args.size(); k-- > 0;) {
                    Inst* o = stack_args[k];
                    if (in_reg(o) && !is_xmm(reg_of(o))) {
                        a_.push(reg_of(o));
                    } else if (spilled(o)) {
                        a_.push_m(spill_mem(loc_[o->id]));
                    } else if (!in_reg(o) && is_imm32(o)) {
                        a_.push_imm(i32(o->imm));
                    } else {
                        move_to(R11, o);
                        a_.push(R11);
                    }
                }
                parallel_move(moves);
                call_moves_ = std::move(moves);
                release_tmps();
                leave_avx();
                if (!table.empty()) {
                    if (bound) {
                        a_.alu_ri(Alu::Cmp, id, i32(table.size()), true);
                        a_.byte(0x72), a_.byte(7);
                        out_.calls.push_back({a_.call(), table[0]});
                        a_.byte(0xEB), a_.byte(0);
                    }
                    usize from = a_.here();
                    dispatch(2, id, i->callee);
                    if (bound) a_.code[from - 1] = u8(a_.here() - from);
                } else {
                    out_.calls.push_back({a_.call(), i->callee});
                }
                if (stack_bytes) a_.alu_ri(Alu::Add, RSP, stack_bytes, true);
                load_pinned_masks();
                if (i->ty != Ty::None) finish(i, sse_arg(i->ty) ? XMM0 : RAX);
                restore_after_call(i);
                return;
            }
            case Op::Syscall: {
                if (is_inline_atomic_op(i)) {
                    plain_atomic_access(i);
                    return;
                }
                Vec<Move> moves;
                moves.reserve(i->ops.size());
                for (usize k = 0; k < i->ops.size(); ++k) moves.push_back({syscall_regs[k], i->ops[k]});
                save_before_call(i);
                parallel_move(moves);
                emit_asm_op(asm_kind(i), int(asm_arg(i)));
                finish(i, RAX);
                restore_after_call(i);
                return;
            }
            case Op::Select: {
                Inst* c = i->ops[0];
                Inst* tv = i->ops[1];
                Inst* fv = i->ops[2];
                Reg d = dest(i, STmp);
                bool reuse = flags_from_prev_[i->id];
                if (!reuse && const_select(i, c, tv, fv, d)) return;
                auto no_flags = [&](Inst* v) { return in_reg(v) || v->op == Op::Const; };
                bool carry = !reuse && skip_[c->id] == Fold::Fused && no_flags(tv) && no_flags(fv) && add_carry(c) != CO;
                keep_flags_ = reuse || carry;
                auto remat_from_pool = [&](Inst* v) {
                    return usize(v->id) < remat_.size() && remat_[v->id] && skip_[v->id] == Fold::Remat;
                };
                auto loaded_arm = [&](Inst* v) { return skip_[v->id] == Fold::LoadOperand; };
                auto in_mem = [&](Inst* v) { return spilled(v) || loaded_arm(v); };
                Reg tr = in_reg(tv) ? reg_of(tv) : in_mem(tv) || remat_from_pool(tv) ? NoReg : (move_to(RCX, tv), RCX);
                bool fv_imm = remat_from_pool(fv) || (skip_[fv->id] == Fold::Remat && fv->op == Op::Const && tr != d);
                Reg fr = in_reg(fv) ? reg_of(fv) : in_mem(fv) || fv_imm ? NoReg : (move_to(RDX, fv), RDX);
                keep_flags_ = false;
                if (carry) of_end_ = a_.here();
                Cond cc;
                if (reuse) {
                    cc = last_select_cond_;
                } else if (skip_[c->id] == Fold::Fused) {
                    cc = emit_compare(c);
                } else {
                    Reg cr = get_gpr(c, GTmp);
                    a_.test_rr(cr, cr, c->ty == Ty::I64);
                    cc = CNE;
                }
                last_select_cond_ = cc;
                auto cmov_from = [&](Cond k, Inst* v, Reg r) {
                    if (r != NoReg) {
                        a_.cmov(k, d, r, i->ty != Ty::I32);
                    } else if (remat_from_pool(v)) {
                        u64 bits = v->ty == Ty::I32 ? u32(v->imm) : u64(v->imm);
                        with_mem(pool_mem(PoolReq::F64, bits), [&](const Mem& m) { a_.cmov_rm(k, d, m, true); });
                    } else if (MemRef mr; in_memory(v, mr)) {
                        with_mem(mr, [&](const Mem& m) { a_.cmov_rm(k, d, m, v->ty != Ty::I32); });
                    }
                };
                auto mov_mem = [&](Inst* v, MemRef mr = {}) {
                    if (in_memory(v, mr)) with_mem(mr, [&](const Mem& m) { a_.mov_rm(d, m, v->ty != Ty::I32); });
                };
                if (d == tr) {
                    if (fr != d) cmov_from(invert(cc), fv, fr);
                } else if (d == fr) {
                    cmov_from(cc, tv, tr);
                } else if (loaded_arm(tv)) {
                    mov_mem(tv);
                    cmov_from(invert(cc), fv, fr);
                } else {
                    if (fr != NoReg) a_.mov_rr(d, fr, true);
                    else if (fv_imm && fv->imm == 0) a_.mov_r_i32(d, 0);
                    else if (fv_imm) a_.mov_ri(d, fv->imm, fv->ty != Ty::I32);
                    else mov_mem(fv);
                    cmov_from(cc, tv, tr);
                }
                return finish(i, d);
            }
            case Op::Br: jump_to(i->block->succs[0], next); return;
            case Op::CondBr: cond_branch(i, next); return;
            case Op::Switch:
                branch_from_ = i->block;
                emit_jump_table(jump_tables_[jt_of_[i->block->id]]);
                return;
            case Op::Unreachable:
                if (prev_inst_ && prev_inst_->block == i->block && prev_inst_->op == Op::Syscall
                    && asm_imm_kind(prev_inst_->imm) == AsmOp::Trap)
                    return;
                if (prev_inst_ == nullptr || prev_inst_->op != Op::Call || prev_inst_->block != i->block
                    || !prev_inst_->callee || !IR::never_returns(prev_inst_->callee))
                    a_.ud2();
                return;
            case Op::Ret:
                if (jumped(prev_inst_, i->block)) return;
                if (i->ops.size() == 2)
                    parallel_move(
                        {{second_ret_reg(i->ops[0], i->ops[1]), i->ops[1]},
                         {is_fp(i->ops[0]->ty) ? XMM0 : RAX, i->ops[0]}}
                    );
                else if (!i->ops.empty()) move_to(sse_arg(i->ops[0]->ty) ? XMM0 : RAX, i->ops[0]);
                epilogue();
                return;
            case Op::CallHi:
                if (prev_inst_ != i->ops[0]) fatal("internal: a call's second result apart from the call");
                if (tail_call(i->ops[0])) return;
                return finish(i, second_ret_reg(i->ops[0], i));
            default: fatal("internal: cannot generate code for '{}'", op_name(i->op));
        }
    }
};

void emit_block_kernel(Asm& a, bool avx, bool is_set) {
    auto jcc8 = [&](u8 cc) {
        a.byte(u8(0x70 + cc));
        a.byte(0);
        return a.pos() - 1;
    };
    auto bind32 = [&](usize at) { a.patch32(at, u32(a.pos() - (at + 4))); };
    auto bind = [&](usize at) {
        if (a.pos() - (at + 1) > 127) fatal("internal: memory block op jump out of range");
        a.code[at] = u8(a.pos() - (at + 1));
    };
    struct Part {
        bool at_end;
        i32 disp;
    };
    auto moves = [&](int size, InitList<Part> parts) {
        const Reg tmp[] = {R8, RCX};
        usize k = 0;
        if (!is_set)
            for (Part p : parts) {
                Mem sm{RSI, p.at_end ? RDX : NoReg, 1, p.disp};
                if (size <= 2) a.load_ext(tmp[k], sm, size, false, false);
                else a.mov_rm(tmp[k], sm, size == 8);
                ++k;
            }
        k = 0;
        for (Part p : parts) {
            a.mov_mr(Mem{RDI, p.at_end ? RDX : NoReg, 1, p.disp}, is_set ? R8 : tmp[k], size);
            ++k;
        }
    };
    a.mov_rr(RAX, RDI, true);
    if (is_set) {
        a.movzx8(R8, RSI);
        a.mov_ri(RCX, 0x0101010101010101LL, true);
        a.imul_rr(R8, RCX, true);
    }
    a.alu_ri(Alu::Cmp, RDX, 16, true);
    usize to_small = avx ? a.jcc(CB) : jcc8(0x2);
    a.alu_ri(Alu::Cmp, RDX, !avx ? 2048 : is_set ? 262144 : 4096, true);
    usize to_rep = a.jcc(CAE), by_vectors = 0;
    if (is_set) {
        a.movq_xr(XMM0, R8);
        a.sse_rr(0x66, 0x6C, XMM0, XMM0);
    }
    if (avx) {
        a.alu_ri(Alu::Cmp, RDX, 32, true);
        usize to_wide = jcc8(0x3);
        if (!is_set) {
            a.movups_rm(XMM0, Mem{RSI, NoReg, 1, 0});
            a.movups_rm(XMM1, Mem{RSI, RDX, 1, -16});
        }
        a.movups_mr(Mem{RDI, NoReg, 1, 0}, XMM0);
        a.movups_mr(Mem{RDI, RDX, 1, -16}, is_set ? XMM0 : XMM1);
        a.ret();
        bind(to_wide);
        if (is_set) {
            a.vex_rr(3, 1, 0x18, XMM0, XMM0, XMM0, true);
            a.byte(1);
        }
        struct Y {
            Reg x;
            bool at_end;
            i32 disp;
        };
        auto ymoves = [&](InitList<Y> ys) {
            if (!is_set)
                for (Y y : ys) a.vmovdqu_rm(y.x, Mem{RSI, y.at_end ? RDX : NoReg, 1, y.disp}, true);
            for (Y y : ys) a.vmovdqu_mr(Mem{RDI, y.at_end ? RDX : NoReg, 1, y.disp}, is_set ? XMM0 : y.x, true);
        };
        a.alu_ri(Alu::Cmp, RDX, 64, true);
        usize to_over64 = jcc8(0x7);
        ymoves({{XMM0, false, 0}, {XMM1, true, -32}});
        a.vzeroupper();
        a.ret();
        bind(to_over64);
        a.alu_ri(Alu::Cmp, RDX, 128, true);
        usize to_over128 = jcc8(0x7);
        ymoves({{XMM0, false, 0}, {XMM1, false, 32}, {XMM2, true, -64}, {XMM3, true, -32}});
        a.vzeroupper();
        a.ret();
        bind(to_over128);
        if (is_set) {
            a.vmovdqu_mr(Mem{RDI, NoReg, 1, 0}, XMM0, true);
            a.lea(RDX, Mem{RDI, RDX, 1, -128});
            a.lea(RCX, Mem{RDI, NoReg, 1, 32});
            a.alu_ri(Alu::And, RCX, -32, true);
            a.alu_rr(Alu::Sub, RCX, RDX, true);
            usize to_tail = jcc8(0x9);
            a.alu_ri(Alu::Sub, RCX, -128, true);
            usize to_one = jcc8(0x9);
            usize loop = a.pos();
            for (int k = 0; k < 8; ++k) a.vmovdqu_mr(Mem{RDX, RCX, 1, -128 + 32 * k}, XMM0, true);
            a.alu_ri(Alu::Add, RCX, 256, true);
            usize back = jcc8(0x8);
            a.code[back] = u8(i64(loop) - i64(back + 1));
            a.alu_ri(Alu::Cmp, RCX, 128, true);
            usize to_tail2 = jcc8(0x3);
            bind(to_one);
            for (int k = 0; k < 4; ++k) a.vmovdqu_mr(Mem{RDX, RCX, 1, -128 + 32 * k}, XMM0, true);
            bind(to_tail);
            bind(to_tail2);
            for (int k = 0; k < 4; ++k) a.vmovdqu_mr(Mem{RDX, NoReg, 1, 32 * k}, XMM0, true);
            a.vzeroupper();
            a.ret();
        } else {
            by_vectors = a.pos();
            for (int k = 0; k < 4; ++k) a.vmovdqu_rm(static_cast<Reg>(XMM4 + k), Mem{RSI, RDX, 1, -128 + 32 * k}, true);
            a.lea(RCX, Mem{RDX, NoReg, 1, -128});
            a.alu_rr(Alu::Add, RSI, RCX, true);
            a.alu_rr(Alu::Add, RDI, RCX, true);
            a.unary(Unary::Neg, RCX, true);
            usize loop = a.pos();
            for (int k = 0; k < 4; ++k) a.vmovdqu_rm(static_cast<Reg>(XMM0 + k), Mem{RSI, RCX, 1, 32 * k}, true);
            for (int k = 0; k < 4; ++k) a.vmovdqu_mr(Mem{RDI, RCX, 1, 32 * k}, static_cast<Reg>(XMM0 + k), true);
            a.alu_ri(Alu::Sub, RCX, -128, true);
            usize back = jcc8(0x8);
            a.code[back] = u8(i64(loop) - i64(back + 1));
            for (int k = 0; k < 4; ++k) a.vmovdqu_mr(Mem{RDI, NoReg, 1, 32 * k}, static_cast<Reg>(XMM4 + k), true);
            a.vzeroupper();
            a.ret();
        }
    } else {
        by_vectors = a.pos();
        if (!is_set) a.movups_rm(XMM1, Mem{RSI, RDX, 1, -16});
        a.lea(RCX, Mem{RDX, NoReg, 1, -16});
        if (!is_set) a.alu_rr(Alu::Add, RSI, RCX, true);
        a.alu_rr(Alu::Add, RDI, RCX, true);
        a.unary(Unary::Neg, RCX, true);
        usize loop = a.pos();
        if (!is_set) a.movups_rm(XMM0, Mem{RSI, RCX, 1, 0});
        a.movups_mr(Mem{RDI, RCX, 1, 0}, XMM0);
        a.alu_ri(Alu::Add, RCX, 16, true);
        usize back = jcc8(0x8);
        a.code[back] = u8(i64(loop) - i64(back + 1));
        a.movups_mr(Mem{RDI, NoReg, 1, 0}, is_set ? XMM0 : XMM1);
        a.ret();
    }
    if (avx) bind32(to_small);
    else bind(to_small);
    a.alu_ri(Alu::Cmp, RDX, 8, true);
    usize to_lt8 = jcc8(0x2);
    moves(8, {{false, 0}, {true, -8}});
    a.ret();
    bind(to_lt8);
    a.alu_ri(Alu::Cmp, RDX, 4, true);
    usize to_lt4 = jcc8(0x2);
    moves(4, {{false, 0}, {true, -4}});
    a.ret();
    bind(to_lt4);
    a.alu_ri(Alu::Cmp, RDX, 2, true);
    usize to_lt2 = jcc8(0x2);
    moves(2, {{false, 0}, {true, -2}});
    a.ret();
    bind(to_lt2);
    a.test_rr(RDX, RDX, true);
    usize to_ret = jcc8(0x4);
    moves(1, {{false, 0}});
    bind(to_ret);
    a.ret();
    bind32(to_rep);
#if FTLC_CUDA
    if (avx && !is_set) {
        auto jump_back = [&](Cond c, usize to) {
            const usize at = a.jcc(c);
            a.patch32(at, u32(i64(to) - i64(a.pos())));
        };
        a.alu_ri(Alu::Cmp, RDX, 32 << 20, true);
        const usize to_near = a.jcc(CB);
        a.mov_rr(RCX, RSI, true);
        a.alu_rr(Alu::Sub, RCX, RDI, true);
        a.alu_rr(Alu::Cmp, RCX, RDX, true);
        const usize to_overlap = a.jcc(CB);
        for (int k = 0; k < 2; ++k) a.vmovdqu_rm(static_cast<Reg>(XMM0 + k), Mem{RSI, NoReg, 1, 32 * k}, true);
        for (int k = 0; k < 2; ++k) a.vmovdqu_mr(Mem{RDI, NoReg, 1, 32 * k}, static_cast<Reg>(XMM0 + k), true);
        a.mov_rr(RCX, RDI, true);
        a.unary(Unary::Neg, RCX, true);
        a.alu_ri(Alu::And, RCX, 63, true);
        a.alu_rr(Alu::Add, RSI, RCX, true);
        a.alu_rr(Alu::Add, RDI, RCX, true);
        a.alu_rr(Alu::Sub, RDX, RCX, true);
        constexpr i32 page = 4096;
        const usize pages = a.pos();
        a.mov_ri(RCX, page / 128, true);
        const usize lines = a.pos();
        for (i32 at : {0, page}) {
            for (i32 ahead : {256, 320}) a.rm({0x0F, 0x18}, 1, Mem{RSI, NoReg, 1, at + ahead}, false);
            for (int k = 0; k < 4; ++k) a.vmovdqu_rm(static_cast<Reg>(XMM0 + k), Mem{RSI, NoReg, 1, at + 32 * k}, true);
            for (int k = 0; k < 4; ++k) a.vmovntdq_mr(Mem{RDI, NoReg, 1, at + 32 * k}, static_cast<Reg>(XMM0 + k));
        }
        a.alu_ri(Alu::Sub, RSI, -128, true);
        a.alu_ri(Alu::Sub, RDI, -128, true);
        a.alu_ri(Alu::Sub, RCX, 1, true);
        jump_back(CNE, lines);
        a.alu_ri(Alu::Add, RSI, page, true);
        a.alu_ri(Alu::Add, RDI, page, true);
        a.alu_ri(Alu::Sub, RDX, 2 * page, true);
        a.alu_ri(Alu::Cmp, RDX, 2 * page, true);
        jump_back(CAE, pages);
        for (u8 b : {0x0F, 0xAE, 0xF8}) a.byte(b);
        a.vzeroupper();
        bind32(to_near);
        bind32(to_overlap);
    }
#endif
    if (!is_set) {
        a.mov_rr(RCX, RSI, true);
        a.alu_rr(Alu::Sub, RCX, RDI, true);
        a.alu_ri(Alu::Cmp, RCX, 64, true);
        usize near = a.jcc(CB);
        a.patch32(near, u32(by_vectors - (near + 4)));
    }
    a.mov_rr(RCX, RDX, true);
    if (is_set) {
        a.mov_rr(R11, RAX, true);
        a.mov_rr(RAX, R8, true);
    }
    a.byte(0xF3);
    a.byte(is_set ? 0xAA : 0xA4);
    if (is_set) a.mov_rr(RAX, R11, true);
    a.ret();
}

void emit_memmove_kernel(FuncCode& out, bool avx, Function* memcpy_fn) {
    Asm& a = out.a;
    const int w = 16;
    auto jump_memcpy = [&](u8 cc) {
        if (cc == 0xFF) {
            a.byte(0xE9);
        } else {
            a.byte(0x0F);
            a.byte(u8(0x80 + cc));
        }
        out.calls.push_back({a.pos(), memcpy_fn});
        a.u32le(0);
    };
    a.mov_rr(RCX, RDI, true);
    a.alu_rr(Alu::Sub, RCX, RSI, true);
    a.alu_rr(Alu::Cmp, RCX, RDX, true);
    jump_memcpy(0x3);
    a.alu_ri(Alu::Cmp, RDX, avx ? 129 : w, true);
    jump_memcpy(0x2);
    a.mov_rr(RAX, RDI, true);
    if (avx) {
        a.alu_ri(Alu::Cmp, RDX, 256, true);
        a.byte(0x73);
        usize to_long = a.pos();
        a.byte(0);
        for (int k = 0; k < 4; ++k) {
            a.vmovdqu_rm(static_cast<Reg>(XMM0 + k), Mem{RSI, NoReg, 1, 32 * k}, true);
            a.vmovdqu_rm(static_cast<Reg>(XMM4 + k), Mem{RSI, RDX, 1, -128 + 32 * k}, true);
        }
        for (int k = 0; k < 4; ++k) {
            a.vmovdqu_mr(Mem{RDI, NoReg, 1, 32 * k}, static_cast<Reg>(XMM0 + k), true);
            a.vmovdqu_mr(Mem{RDI, RDX, 1, -128 + 32 * k}, static_cast<Reg>(XMM4 + k), true);
        }
        a.vzeroupper();
        a.ret();
        a.code[to_long] = u8(a.pos() - (to_long + 1));
        for (int k = 0; k < 4; ++k) a.vmovdqu_rm(static_cast<Reg>(XMM4 + k), Mem{RSI, NoReg, 1, 32 * k}, true);
        a.vmovdqu_rm(XMM8, Mem{RSI, RDX, 1, -32}, true);
        a.lea(R8, Mem{RDI, RDX, 1, 0});
        a.alu_ri(Alu::And, R8, -32, true);
        a.alu_rr(Alu::Sub, R8, RDI, true);
        usize step = a.pos();
        for (int k = 0; k < 4; ++k) a.vmovdqu_rm(static_cast<Reg>(XMM0 + k), Mem{RSI, R8, 1, -128 + 32 * k}, true);
        for (int k = 0; k < 4; ++k) a.vmovdqu_mr(Mem{RDI, R8, 1, -128 + 32 * k}, static_cast<Reg>(XMM0 + k), true);
        a.alu_ri(Alu::Add, R8, -128, true);
        a.alu_ri(Alu::Cmp, R8, 128, true);
        a.byte(0x77);
        a.byte(u8(i64(step) - i64(a.pos() + 1)));
        a.vmovdqu_mr(Mem{RDI, RDX, 1, -32}, XMM8, true);
        for (int k = 0; k < 4; ++k) a.vmovdqu_mr(Mem{RDI, NoReg, 1, 32 * k}, static_cast<Reg>(XMM4 + k), true);
        a.vzeroupper();
        a.ret();
        return;
    }
    a.movups_rm(XMM1, Mem{RSI, NoReg, 1, 0});
    a.lea(RCX, Mem{RDX, NoReg, 1, -w});
    usize loop = a.pos();
    a.movups_rm(XMM0, Mem{RSI, RCX, 1, 0});
    a.movups_mr(Mem{RDI, RCX, 1, 0}, XMM0);
    a.alu_ri(Alu::Sub, RCX, w, true);
    a.byte(0x77);
    a.byte(u8(i64(loop) - i64(a.pos() + 1)));
    a.movups_mr(Mem{RDI, NoReg, 1, 0}, XMM1);
    a.ret();
}

#if defined(FTL_OS_WINDOWS)
#include "arch/x64/win64.h"
#endif

void generate(Function* f, const Module& m, const CodegenOptions& opts, FuncCode& out) {
    codegen_fn = f->name.c_str();
    if (f->is_runtime && (f->name == "setjmp" || f->name == "longjmp" || f->name == "sigsetjmp")) {
        static const u8 setjmp_code[] = {0x48, 0x89, 0x1F, 0x48, 0x89, 0x6F, 0x08, 0x4C, 0x89, 0x67, 0x10, 0x4C, 0x89,
            0x6F, 0x18, 0x4C, 0x89, 0x77, 0x20, 0x4C, 0x89, 0x7F, 0x28, 0x48, 0x8D, 0x54, 0x24, 0x08, 0x48, 0x89, 0x57,
            0x30, 0x48, 0x8B, 0x14, 0x24, 0x48, 0x89, 0x57, 0x38, 0x31, 0xC0, 0xC3};
        static const u8 longjmp_code[] = {0x89, 0xF0, 0x85, 0xC0, 0x75, 0x05, 0xB8, 0x01, 0x00, 0x00, 0x00, 0x48, 0x8B,
            0x1F, 0x48, 0x8B, 0x6F, 0x08, 0x4C, 0x8B, 0x67, 0x10, 0x4C, 0x8B, 0x6F, 0x18, 0x4C, 0x8B, 0x77, 0x20, 0x4C,
            0x8B, 0x7F, 0x28, 0x48, 0x8B, 0x67, 0x30, 0xFF, 0x67, 0x38};
        if (f->name == "sigsetjmp"
            && target_os_windows) {
            for (u8 b : {0x48, 0x63, 0xC6, 0x48, 0x89, 0x47, 0x40, 0x85, 0xF6, 0x74, 0x07, 0x57}) out.a.byte(b);
            out.calls.push_back({out.a.call(), find_function(m, "__ftl_host_sigmask")});
            out.a.byte(0x5F);
        } else if (f->name == "sigsetjmp") {
            for (u8 b : {0x49, 0x89, 0xF8, 0x48, 0x63, 0xC6, 0x48, 0x89, 0x47, 0x40, 0x85, 0xF6, 0x74,
                         0x18, 0x31, 0xFF, 0x31, 0xF6, 0x49, 0x8D, 0x50, 0x48, 0x41, 0xBA, 0x08, 0x00,
                         0x00, 0x00, 0xB8, 0x0E, 0x00, 0x00, 0x00, 0x0F, 0x05, 0x4C, 0x89, 0xC7})
                out.a.byte(b);
        } else if (f->name == "setjmp") {
            for (u8 b : {0x48, 0xC7, 0x47, 0x40, 0, 0, 0, 0}) out.a.byte(b);
        }
        if (f->name != "longjmp")
            for (u8 b : setjmp_code) out.a.byte(b);
        else
            for (u8 b : longjmp_code) out.a.byte(b);
        return;
    }
#if defined(FTL_OS_WINDOWS)
    if (f->is_runtime && f->name == "__ftl_host_entry") return host_entries(m, out, opts.isa & Avx);
    if (f->is_runtime && f->name == "__ftl_fnptr_raw") {
        static constexpr Ty args[] = {Ty::I64, Ty::I64, Ty::I64, Ty::I64, Ty::I64};
        for (u8 b : {0x48, 0x81, 0xFF, 0, 0, 1, 0, 0x73, 0x07,
                     0x31, 0xC0, 0x66, 0x0F, 0xEF, 0xC0, 0xC3})
            out.a.byte(b);
        host_call(out.a, args, Ty::I64, false);
        return;
    }
#endif
    if (f->is_runtime && f->name == "__ftl_sig_tramp" && !target_os_windows) {
        for (u8 b : {0x48, 0x8D, 0x05, 0x00, 0x00, 0x00, 0x00, 0x48, 0x85, 0xFF, 0x74, 0x05, 0x48,
                     0x83, 0xC0, 0x1D, 0xC3, 0x48, 0x83, 0xC0, 0x0F, 0xC3, 0x48, 0x83, 0xEC, 0x08})
            out.a.byte(b);
        if (Function* g = find_function(m, "__ftl_sig_dispatch")) out.calls.push_back({out.a.call(), g});
        for (u8 b : {0x48, 0x83, 0xC4, 0x08, 0xC3, 0xB8, 0x0F, 0x00, 0x00, 0x00, 0x0F, 0x05, 0x0F, 0x0B})
            out.a.byte(b);
        return;
    }
    if (f->naked_asm)
        for (const Inst* i : insts_of(*f))
            if (is_asm(i, AsmOp::NakedBlob)) {
                usize base = out.a.pos();
                for (char c : m.strings[asm_arg(i)]) out.a.byte(u8(c));
                auto it = m.asm_fixes ? m.asm_fixes->find(f) : decltype(m.asm_fixes->find(f)){};
                if (!m.asm_fixes || it == m.asm_fixes->end()) return;
                for (const AsmFix& x : it->second) {
                    u32 at = u32(base + x.at);
                    i64 add = x.kind == 'c' ? x.addend + i64(base) : x.addend;
                    if (x.fn) out.asm_calls.push_back({at, RelocKind::CallRel32Off, false, -1, add, x.fn});
                    else
                        out.abs.push_back({at, x.global, add, false, x.kind == 't', false, false, x.kind == 'c', x.kind == 'r'});
                }
                return;
            }
    if (f->is_runtime && f->name == "__ftl_fnptr_raw") {
        for (u8 b : {0x48, 0x81, 0xFF, 0x00, 0x00, 0x01, 0x00, 0x72, 0x17, 0x49, 0x89, 0xFB, 0x48,
                     0x89, 0xF7, 0x48, 0x89, 0xD6, 0x48, 0x89, 0xCA, 0x4C, 0x89, 0xC1, 0x4D, 0x89,
                     0xC8, 0xB0, 0x08, 0x41, 0xFF, 0xE3, 0x31, 0xC0, 0x31, 0xD2, 0x66, 0x0F, 0xEF, 0xC0, 0xC3})
            out.a.byte(b);
        return;
    }
    if (f->is_runtime && f->name == "__ftl_fnptr_raw_wide") {
        for (u8 b : {0x48, 0x81, 0xFF, 0x00, 0x00, 0x01, 0x00, 0x72, 0x3F, 0x55, 0x48, 0x89, 0xE5, 0x49, 0x89, 0xFB})
            out.a.byte(b);
        for (int k = 10; k >= 1; --k)
            for (int b : {0xFF, 0x75, 16 + 8 * k}) out.a.byte(u8(b));
        for (u8 b : {0x48, 0x89, 0xF7, 0x48, 0x89, 0xD6, 0x48, 0x89, 0xCA, 0x4C, 0x89, 0xC1, 0x4D, 0x89, 0xC8, 0x4C,
                     0x8B, 0x4D, 0x10, 0xB0, 0x08, 0x41, 0xFF, 0xD3, 0xC9, 0xC3, 0x31, 0xC0, 0x31, 0xD2, 0x66, 0x0F, 0xEF, 0xC0, 0xC3})
            out.a.byte(b);
        return;
    }
    if (f->is_runtime && f->name == "__ftl_glibc_bridge_call") {
        for (u8 b : {0x41, 0xFF, 0xE0}) out.a.byte(b);
        return;
    }
    if (f->is_runtime && f->name == "__ftl_glibc_bridge_entry") {
        for (u8 b : {0x48, 0x8D, 0x05, 0x01, 0x00, 0x00, 0x00, 0xC3, 0x48, 0x83, 0xEC, 0x08}) out.a.byte(b);
        if (Function* g = find_function(m, "__ftl_glibc_bridge_thread_main")) out.calls.push_back({out.a.call(), g});
        for (u8 b : {0x48, 0x83, 0xC4, 0x08, 0xC3}) out.a.byte(b);
        return;
    }
    if (f->is_runtime && f->name == "__ftl_glibc_bridge_main_entry") {
        for (u8 b : {0x48, 0x8D, 0x05, 0x01, 0x00, 0x00, 0x00, 0xC3, 0x48, 0x83, 0xEC, 0x08}) out.a.byte(b);
        if (m.main) out.calls.push_back({out.a.call(), m.main});
        for (u8 b : {0x48, 0x83, 0xC4, 0x08, 0xC3}) out.a.byte(b);
        return;
    }
    if (f->is_runtime && f->name == "__ftl_glibc_bridge_start_main") {
        for (u8 b : {0x48, 0x89, 0xC8, 0x31, 0xC9, 0x45, 0x31, 0xC0, 0x45, 0x31, 0xC9, 0x48, 0x83, 0xEC, 0x18, 0x48,
                     0x89, 0x24, 0x24, 0xFF, 0xD0, 0x0F, 0x0B})
            out.a.byte(b);
        return;
    }
    if (f->is_runtime && f->name == "__ftl_vdso_call") {
        out.a.byte(0xFF), out.a.byte(0xE2);
        return;
    }
    if (f->is_runtime && !target_os_windows && (f->name == "__ftl_clone" || f->name == "__ftl_spawn_clone")) {
        const char* child = f->name == "__ftl_clone" ? "__ftl_thread_main" : "__ftl_spawn_child";
        for (u8 b : {0x49, 0x89, 0xCA, 0xB8, 0x38, 0, 0, 0, 0x0F, 0x05, 0x48, 0x85, 0xC0, 0x75, 0x0C, 0x31, 0xED,
                     0x4C, 0x89, 0xCF})
            out.a.byte(b);
        if (Function* g = find_function(m, child)) out.calls.push_back({out.a.call(), g});
        for (u8 b : {0x0F, 0x0B, 0xC3}) out.a.byte(b);
        return;
    }
    if (f->is_runtime && !f->user_body && f->params.size() == 3 && (f->name == "memset" || f->name == "memcpy")) {
        out.a.vex_mode = opts.isa & Avx;
        emit_block_kernel(out.a, opts.isa & Avx, f->name == "memset");
        out.a.vex_mode = false;
        return;
    }
    if (f->is_runtime && !f->user_body && f->params.size() == 3 && f->name == "memmove") {
        Function* memcpy_fn = nullptr;
        for (Function* g : m.funcs)
            if (g->is_runtime && !g->user_body && g->name == "memcpy" && g->params.size() == 3) memcpy_fn = g;
        if (memcpy_fn) {
            out.a.vex_mode = opts.isa & Avx;
            emit_memmove_kernel(out, opts.isa & Avx, memcpy_fn);
            out.a.vex_mode = false;
            return;
        }
    }
    FuncGen(*f, m, out, opts).run();
}

}

#if defined(__GNUC__) && !defined(__clang__) && !defined(__FTLC__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsubobject-linkage"
#endif
struct ExecutableState {
    Image img;
    Vec<const Function*> memo_calls;
    Hash128 pool;
};
#if defined(__GNUC__) && !defined(__clang__) && !defined(__FTLC__)
#pragma GCC diagnostic pop
#endif

Executable::Executable(const CodegenOptions& opts) : opts_(opts), s_(new ExecutableState) {}
Executable::~Executable() { delete s_; }

void Executable::begin(IR::Module& m) {
    m_ = &m;
    s_->img.mod = &m;
    s_->img.optimize = opts_.optimize && !m.optimize_size;
    s_->img.link.tcb = add_tcb_global(m);
    s_->img.link.pie = opts_.pie;
    if (opts_.stack_protector) opts_.stack_chk_fail = find_function(m, "__stack_chk_fail");
    if (func_code_cache) {
        Hasher h;
        for (i32 g : m.const_pool) h.field({reinterpret_cast<const char*>(m.globals[g].data.data()), m.globals[g].data.size()});
        s_->pool = h.finish();
    }
    s_->memo_calls.clear();
    if (memo_on)
        for (const Function* g : m.funcs)
            if (g->is_runtime
                && (g->name == "memset" || g->name == "memmove" || g->name == "__ftl_sincosf2" || g->name == "__ftl_sincos2"
                    || g->name == "__ftl_fd_write"))
                s_->memo_calls.push_back(g);
}

struct CpuCheck {
    u8 code[320] = {};
    u32 size = 0, disp = 0;
    bool haswell = false;
};
constexpr StringView cpu_check_haswell = ": this program needs a CPU with AVX2 (Intel Haswell, 2013, or newer)\n";
constexpr StringView cpu_check_newer = ": this program needs a newer CPU\n";
constexpr CpuCheck cpu_check_code(u64 isa) {
    CpuCheck c;
    u32 need[10] = {};
    for (const IsaCpuid& b : isa_cpuid)
        if (isa & b.ext & ~(Sse2 | isa_unchecked)) need[b.word] |= u32{1} << b.bit;
    u32 xcr = isa & isa_zmm_state ? 0xE6 : isa & isa_ymm_state ? 6 : 0;
    bool any = false;
    for (u32 w : need) any = any || w;
    if (!any) return c;
    if (xcr) need[1] |= u32{1} << 27;
    auto byte = [&](u32 b) { c.code[c.size++] = u8(b); };
    auto u32le = [&](u32 v) {
        for (int i = 0; i < 4; ++i) byte(v >> (i * 8) & 0xFF);
    };
    auto patch32 = [&](u32 at, u32 v) {
        for (int i = 0; i < 4; ++i) c.code[at + i] = u8(v >> (i * 8));
    };
    u32 fails[24] = {}, n_fails = 0;
    bool far = false;
    auto jump = [&](u32 op) {
        if (far) byte(0x0F), byte(op + 0x10);
        else byte(op);
        fails[n_fails++] = c.size;
        if (far) u32le(0);
        else byte(0);
    };
    auto test = [&](u32 r, u32 mask) {
        if (!mask) return;
        byte(0xF7), byte(0xD0 | r);
        if (mask <= 0xFF) {
            if (r) byte(0xF6), byte(0xC0 | r);
            else byte(0xA8);
            byte(mask);
        } else {
            if (r) byte(0xF7), byte(0xC0 | r);
            else byte(0xA9);
            u32le(mask);
        }
        jump(0x75);
    };
    auto cpuid = [&](u32 leaf, i32 sub) {
        byte(0xB8), u32le(leaf);
        if (sub > 0) byte(0xB9), u32le(u32(sub));
        else if (sub == 0) byte(0x31), byte(0xC9);
        byte(0x0F), byte(0xA2);
    };
    for (;;) {
        if (need[0] | need[1]) cpuid(1, -1), test(2, need[0]), test(1, need[1]);
        if (xcr) {
            for (u32 b : {0x31, 0xC9, 0x0F, 0x01, 0xD0}) byte(b);
            test(0, xcr);
        }
        if ((need[2] | need[4] | need[5] | need[9] | need[8]) && !(need[1] >> 28 & 1)) {
            for (u32 b : {0x31, 0xC0, 0x0F, 0xA2, 0x83, 0xF8}) byte(b);
            byte(need[8] ? 0xD : 7);
            jump(0x72);
        }
        if (need[2] | need[4] | need[5]) cpuid(7, 0), test(3, need[2]), test(1, need[4]), test(2, need[5]);
        if (need[9]) cpuid(7, 1), test(0, need[9]);
        if (need[8]) cpuid(0xD, 1), test(0, need[8]);
        if (need[3] | need[6]) cpuid(0x80000001u, -1), test(1, need[3]), test(2, need[6]);
        if (need[7]) cpuid(0x80000008u, -1), test(3, need[7]);
        if (far || c.size - fails[0] - 1 < 128) break;
        c.size = n_fails = 0, far = true;
    }
    u32 over = fails[--n_fails];
    c.code[over - 1] ^= 1;
    for (u32 k = 0; k < n_fails; ++k)
        if (far) patch32(fails[k], c.size - fails[k] - 4);
        else c.code[fails[k]] = u8(c.size - fails[k] - 1);
    for (u32 b : {0x48, 0x8B, 0x74, 0x24, 0x08, 0x48, 0x85, 0xF6, 0x74, 0x19, 0x48, 0x89, 0xF7,
                  0x31, 0xC0, 0x48, 0x83, 0xC9, 0xFF, 0xF2, 0xAE, 0x48, 0xF7, 0xD1, 0x8D, 0x51,
                  0xFF, 0x6A, 0x02, 0x5F, 0x6A, 0x01, 0x58, 0x0F, 0x05, 0x48, 0x8D, 0x35})
        byte(b);
    c.disp = c.size;
    u32le(0);
    c.haswell = (isa & Avx2) && !(isa & ~isa_haswell);
    byte(0xBA), u32le(u32((c.haswell ? cpu_check_haswell : cpu_check_newer).size()));
    for (u32 b : {0x6A, 0x02, 0x5F, 0x6A, 0x01, 0x58, 0x0F, 0x05, 0x6A,
                  0x01, 0x5F, 0xB8, 0xE7, 0x00, 0x00, 0x00, 0x0F, 0x05})
        byte(b);
    if (far) patch32(over, c.size - over - 4);
    else c.code[over] = u8(c.size - over - 1);
    return c;
}
constexpr u8 cpu_check_default[] = {
    0xB8, 0x01, 0x00, 0x00, 0x00, 0x0F, 0xA2, 0xF7, 0xD1, 0xF7, 0xC1, 0x03, 0x12, 0xD8, 0x38, 0x75, 0x2C, 0x31,
    0xC9, 0x0F, 0x01, 0xD0, 0xF7, 0xD0, 0xA8, 0x06, 0x75, 0x21, 0xB8, 0x07, 0x00, 0x00, 0x00, 0x31, 0xC9, 0x0F,
    0xA2, 0xF7, 0xD3, 0xF7, 0xC3, 0x28, 0x01, 0x00, 0x00, 0x75, 0x0E, 0xB8, 0x01, 0x00, 0x00, 0x80, 0x0F, 0xA2,
    0xF7, 0xD1, 0xF6, 0xC1, 0x21, 0x74, 0x41, 0x48, 0x8B, 0x74, 0x24, 0x08, 0x48, 0x85, 0xF6, 0x74, 0x19, 0x48,
    0x89, 0xF7, 0x31, 0xC0, 0x48, 0x83, 0xC9, 0xFF, 0xF2, 0xAE, 0x48, 0xF7, 0xD1, 0x8D, 0x51, 0xFF, 0x6A, 0x02,
    0x5F, 0x6A, 0x01, 0x58, 0x0F, 0x05, 0x48, 0x8D, 0x35, 0x00, 0x00, 0x00, 0x00, 0xBA, 0x45, 0x00, 0x00, 0x00,
    0x6A, 0x02, 0x5F, 0x6A, 0x01, 0x58, 0x0F, 0x05, 0x6A, 0x01, 0x5F, 0xB8, 0xE7, 0x00, 0x00, 0x00, 0x0F, 0x05,
};
constexpr u32 cpu_check_default_disp = 99;
static_assert([] {
    CpuCheck c = cpu_check_code(isa_haswell);
    bool same = c.size == sizeof cpu_check_default && c.disp == cpu_check_default_disp && c.haswell;
    for (u32 k = 0; same && k < c.size; ++k) same = c.code[k] == cpu_check_default[k];
    return same;
}());

static usize emit_cpu_check(Asm& a, u64 isa, StringView& msg) {
    usize at = a.here();
    if (isa == isa_haswell) {
        std::memcpy(a.code.tail(sizeof cpu_check_default), cpu_check_default, sizeof cpu_check_default);
        a.code.commit(sizeof cpu_check_default);
        msg = cpu_check_haswell;
        return at + cpu_check_default_disp;
    }
    CpuCheck c = cpu_check_code(isa);
    if (!c.size) return SIZE_MAX;
    std::memcpy(a.code.tail(c.size), c.code, c.size), a.code.commit(c.size);
    msg = c.haswell ? cpu_check_haswell : cpu_check_newer;
    return at + c.disp;
}

static void emit_relocate(Image& img) {
    const StartFixups need = start_fixups(img.link, *img.mod);
    const u32 align = need.image_align();
    if (!need.relocates() && align <= os_info.max_page) return;
    img.link.entry = u32(img.a.pos());
    static_assert(pie_align_message.size() < 90);
    Asm& a = img.a;
    auto mark = [&](Reg r, ImageMark k) {
        a.rip_rel = true;
        a.lea(r, Mem{NoReg, NoReg, 1, 0});
        a.rip_rel = false;
        img.link.relocs.push_back({u32(a.last_abs_disp), RelocKind::ImageMark, false, i32(k)});
    };
    auto code = [&](InitList<u8> bytes) {
        for (u8 b : bytes) a.byte(b);
    };
    mark(R8, ImageMark::Base);
    if (align > os_info.max_page) {
        code({0x49, 0xF7, 0xC0});
        a.u32le(align - 1);
        a.byte(0x74), a.byte(u8(36 + pie_align_message.size()));
        const u8 mlen = u8(pie_align_message.size());
        code({
            0xBF, 0x02, 0x00, 0x00, 0x00, 0x48, 0x8D, 0x35, 0x18, 0x00, 0x00, 0x00,
            0xBA, mlen, 0x00, 0x00, 0x00, 0xB8, 0x01, 0x00, 0x00, 0x00, 0x0F, 0x05,
            0xBF, 0x01, 0x00, 0x00, 0x00, 0xB8, 0xE7, 0x00, 0x00, 0x00, 0x0F, 0x05
        });
        for (char c : pie_align_message) a.byte(u8(c));
    }
    if (need.words) {
        mark(RSI, ImageMark::Relr), mark(RDI, ImageMark::RelrEnd);
        code({
            0xEB, 0x35, 0x48, 0x8B, 0x06, 0x48, 0x83, 0xC6, 0x08, 0xA8, 0x01, 0x75,
            0x0D, 0x49, 0x8D, 0x0C, 0x00, 0x4C, 0x01, 0x01, 0x48, 0x83, 0xC1, 0x08,
            0xEB, 0x1D, 0x48, 0xD1, 0xE8, 0x74, 0x11, 0x48, 0x0F, 0xBC, 0xD0, 0x4C,
            0x01, 0x04, 0xD1, 0x48, 0x8D, 0x50, 0xFF, 0x48, 0x21, 0xD0, 0x75, 0xEF,
            0x48, 0x81, 0xC1, 0xF8, 0x01, 0x00, 0x00, 0x48, 0x39, 0xFE, 0x72, 0xC6
        });
    }
    if (need.odd) {
        mark(RSI, ImageMark::Rela), mark(RDI, ImageMark::RelaEnd);
        code({
            0xEB, 0x0B, 0x48, 0x8B, 0x06, 0x4D, 0x01, 0x04, 0x00,
            0x48, 0x83, 0xC6, 0x18, 0x48, 0x39, 0xFE, 0x72, 0xF0
        });
    }
    if (need.relro) {
        mark(RDI, ImageMark::Relro), mark(RSI, ImageMark::RelroEnd);
        code({
            0x48, 0x29, 0xFE, 0x6A, 0x01, 0x5A, 0x6A, 0x0A, 0x58,
            0x0F, 0x05, 0x85, 0xC0, 0x74, 0x02, 0x0F, 0x0B
        });
    }
    usize start = a.jmp();
    a.patch32(start, u32(0 - i64(start + 4)));
}

static void emit_start(Image& img, const Module& m, bool stack_protector) {
    Function* exit_fn = find_function(m, "__ftl_exit");
    if constexpr (target_os_windows) {
        for (u8 b : {0x48, 0x83, 0xEC, 0x28, 0xDB, 0xE3, 0xBF})
            img.a.byte(b);
        img.add_abs({u32(img.a.pos()), img.link.tcb, 0, false});
        img.a.u32le(0);
        img.add_call(img.a.call(), find_function(m, target_start_hook.data()));
        img.a.mov_rm(RDI, Mem{RAX, NoReg, 1, 0}, false);
        img.a.mov_rm(RSI, Mem{RAX, NoReg, 1, 8}, true);
        img.a.mov_rm(RDX, Mem{RAX, NoReg, 1, 16}, true);
        if (m.main) img.add_call(img.a.call(), m.main);
        img.a.mov_rr(RDI, RAX, false);
        img.add_call(img.a.call(), exit_fn);
        return img.a.ud2();
    }
    auto address = [&](Reg r, i32 g) {
        img.a.rip_rel = true;
        img.a.lea(r, Mem{NoReg, NoReg, 1, 0});
        img.a.rip_rel = false;
        img.add_abs({u32(img.a.last_abs_disp), g, 0, false, false, false, false, false, true});
    };
    if (glibc_bridge) {
        img.a.mov_rr(R12, RDX, true);
    } else if (img.a.mov_r_i32(RDI, 0x1002); img.link.pie) {
        address(RSI, img.link.tcb);
        img.a.mov_mr(Mem{RSI, NoReg, 1, 0}, RSI, 8);
    } else {
        img.a.byte(0xBE);
        img.add_abs({u32(img.a.pos()), img.link.tcb, 0, false});
        img.a.u32le(0);
    }
    if (!glibc_bridge) img.a.mov_r_i32(RAX, 158), img.a.syscall();
    constexpr StringView gate = "__ftl_cpu_gate";
    bool own_gate = false;
    for (Function* f : m.funcs)
        if (f->name.size() == gate.size() && f->name == gate && !f->is_runtime) {
            img.add_call(img.a.call(), f);
            own_gate = true;
            break;
        }
    StringView msg;
    usize msg_disp = own_gate ? SIZE_MAX : emit_cpu_check(img.a, m.isa & isa_haswell, msg);
    img.a.alu_rr(Alu::Xor, RBP, RBP, false);
    img.a.mov_rm(RDI, Mem{RSP, NoReg, 1, 0}, false);
    img.a.lea(RSI, Mem{RSP, NoReg, 1, 8});
    for (usize g = 0; g < m.globals.size(); ++g)
        if (m.globals[g].name == "environ" || m.globals[g].name == "__ftl_envp") {
            img.a.lea(RDX, Mem{RSP, RDI, 8, 16});
            if (img.link.pie) {
                address(RAX, i32(g));
                img.a.mov_mr(Mem{RAX, NoReg, 1, 0}, RDX, 8);
                continue;
            }
            img.a.last_abs_disp = SIZE_MAX;
            img.a.mov_mr(Mem{NoReg, NoReg, 1, 0}, RDX, 8);
            img.add_abs({u32(img.a.last_abs_disp), i32(g), 0, false});
        }
    if (stack_protector) {
        if (Function* f = find_function(m, "__ftl_ssp_init"); f && !glibc_bridge) img.add_call(img.a.call(), f);
        img.a.mov_rm(RDI, Mem{RSP, NoReg, 1, 0}, false);
        img.a.lea(RSI, Mem{RSP, NoReg, 1, 8});
    }
    img.a.lea(RDX, Mem{RSP, RDI, 8, 16});
    if (glibc_bridge) img.a.alu_ri(Alu::And, RSP, -16, true);
    if (Function* f = find_function(m, "__ftl_glibc_bridge_start"); f && glibc_bridge) {
        img.a.mov_rr(RDX, R12, true);
        img.add_call(img.a.call(), f);
    } else if (m.main) img.add_call(img.a.call(), m.main);
    img.a.mov_rr(RDI, RAX, false);
    img.add_call(img.a.call(), exit_fn);
    img.a.ud2();
    if (msg_disp != SIZE_MAX) {
        img.a.patch32(msg_disp, u32(img.a.here() - msg_disp - 4));
        std::memcpy(img.a.code.tail(msg.size()), msg.data(), msg.size()), img.a.code.commit(msg.size());
    }
}

namespace {

template <class T>
struct Ordinals {
    Vec<T> list;
    UnorderedMap<T, i32> at;
    static constexpr usize few = 16;
    [[nodiscard]] i32 find(T x) const {
        if (list.size() <= few) {
            for (usize k = 0; k < list.size(); ++k)
                if (list[k] == x) return i32(k);
            return -1;
        }
        auto it = at.find(x);
        return it == at.end() ? -1 : it->second;
    }
    i32 ordinal(T x) {
        i32 k = find(x);
        if (k >= 0) return k;
        list.push_back(x);
        if (list.size() == few + 1)
            for (usize j = 0; j < list.size(); ++j) at.emplace(list[j], i32(j));
        else if (list.size() > few + 1) at.emplace(x, i32(list.size() - 1));
        return i32(list.size() - 1);
    }
    [[nodiscard]] usize size() const { return list.size(); }
};

struct CodeRefs {
    Ordinals<i32> globals, strings;
    Ordinals<Function*> callees;
};

struct KeyWords {
    Vec<u64> w;
    KeyWords& add_u64(u64 v) {
        w.push_back(v);
        return *this;
    }
    KeyWords& field(StringView s) {
        w.push_back(s.size());
        usize at = w.size();
        w.resize(at + (s.size() + 7) / 8, 0);
        if (!s.empty()) std::memcpy(w.data() + at, s.data(), s.size());
        return *this;
    }
};

void key_u64(KeyWords& h, u64 v) { h.add_u64(v); }
template <class List>
void key_bytes(KeyWords& h, const List& v) {
    h.field(StringView(reinterpret_cast<const char*>(v.data()), v.size() * sizeof(v[0])));
}

void key_pieces(KeyWords& h, const Function& f) {
    h.add_u64(f.ret_pieces.size());
    for (const Function::RetPiece& r : f.ret_pieces)
        key_u64(h, u64(r.offset) | u64(u8(r.mem)) << 8 | u64(r.sign) << 16);
    h.add_u64(f.arg_pieces.size());
    for (const Function::ArgPiece& a : f.arg_pieces)
        key_u64(h, u64(a.param) | u64(a.align) << 8 | u64(a.p.offset) << 16 | u64(u8(a.p.mem)) << 24
                       | u64(a.p.sign) << 32);
}

u64 key_flags(const Function& f) {
    return u64(f.writes_other) | u64(f.raises_isa) << 1 | u64(f.avx512_target) << 2 | u64(f.is_runtime) << 3 | u64(f.grows) << 4
         | u64(f.declared_inline) << 5 | u64(f.in_class) << 6 | u64(f.always_inline) << 7 | u64(f.never_entered) << 8
         | u64(f.reg_ret) << 9 | u64(f.has_call_hi) << 10 | u64(f.weak_inline) << 11
         | u64(u8(f.allocator)) << 16 | u64(f.attrs) << 24 | u64(u8(f.dispatch_arg)) << 40
         | u64(f.ret_align) << 48 | u64(u8(f.ret_ty)) << 56;
}

void key_name(KeyWords& h, StringView name) {
    auto numbered = [&](usize k) {
        if (u8(name[k] - '0') > 9 || u8(name[k - 1] - '0') <= 9) return false;
        StringView s = name.substr(0, k);
        return s.ends_with('@') || s.ends_with("__lambda") || s.ends_with("(anonymous");
    };
    usize k = 1;
    while (k < name.size() && !numbered(k)) ++k;
    if (k >= name.size()) [[likely]] return void(h.field(name));
    String plain;
    usize from = 0;
    for (; k < name.size(); ++k) {
        if (!numbered(k)) continue;
        plain.append(name.substr(from, k - from));
        while (k < name.size() && u8(name[k] - '0') <= 9) ++k;
        from = k;
    }
    h.field(plain.append(name.substr(from)));
}

void key_signature(KeyWords& h, const Function& f) {
    key_name(h, f.name);
    key_bytes(h, f.no_capture);
    key_u64(h, f.written_params);
    key_u64(h, key_flags(f) | u64(f.reachable) << 12);
    key_bytes(h, f.restrict_params);
    key_bytes(h, f.params);
    key_pieces(h, f);
    key_u64(h, u64(f.byval_plan));
    h.add_u64(f.local_consts.size());
    for (const Vec<u8>& c : f.local_consts) key_bytes(h, c);
}

void key_string(KeyWords& h, const Module& m, i64 s) {
    if (s < 0 || u64(s) >= m.strings.size()) return key_u64(h, ~u64{0});
    h.field(m.strings[s]);
}

void key_global(KeyWords& h, const Module& m, i64 g, bool bytes, const CodeRefs* refs = nullptr) {
    if (g < 0 || u64(g) >= m.globals.size()) return key_u64(h, ~u64{0});
    const Global& x = m.globals[g];
    usize dot = refs ? x.name.find_last_not_of("0123456789") : 0;
    key_name(h, dot + 1 < x.name.size() && dot && dot != StringView::npos && x.name[dot] == '.' ? StringView(x.name).substr(0, dot) : StringView(x.name));
    if (bytes) key_bytes(h, x.data);
    key_u64(h, u64(x.size) | u64(x.align) << 32);
    key_u64(h, u64(x.zero) | u64(x.tls) << 1);
    if (bytes) {
        key_u64(h, x.relocs.size());
        for (const Global::Reloc& r : x.relocs) {
            key_u64(h, r.offset);
            if (!refs || (r.string_index < 0) == (r.global_index < 0))
                key_u64(h, u64(r.string_index)), key_u64(h, u64(r.global_index));
            else if (r.string_index >= 0)
                key_string(h, m, r.string_index), key_u64(h, u64(refs->strings.find(r.string_index)) << 2 | 1);
            else
                key_global(h, m, r.global_index, false, refs), key_u64(h, u64(refs->globals.find(r.global_index)) << 2 | 2);
            key_u64(h, u64(r.addend));
        }
    }
}

template <bool exact>
Hash128 code_key_t(const Function& f, const Module& m, const CodegenOptions& o, StringView salt, CodeRefs& refs,
                   bool portable) {
    static thread_local KeyWords h;
    h.w.clear();
    h.field("ftlc function code 7").field(salt);
    key_u64(h, (o.isa & (Avx | Bmi | Bmi2 | Lzcnt)) | prefetchw_bit(m, f));
    key_u64(h, u64(o.optimize) | u64(o.stack_protector) << 5 | u64(o.frame_pointer) << 9 | u64(o.pie) << 10);
    key_u64(h, u64(m.avx2) | u64(m.zmm) << 1 | u64(m.popcnt) << 2 | u64(m.fma) << 3 | u64(m.avx512) << 4
                   | u64(m.null_checks) << 5 | u64(m.optimize_size) << 6);
    if (f.raises_isa) key_u64(h, f.target_isa);
    key_signature(h, f);
    if constexpr (exact)
        key_u64(h, m.isa), key_u64(h, u64(f.user_body));
    if constexpr (exact)
        if (f.is_runtime && !f.user_body && f.params.size() == 3 && f.name == "memmove")
            key_u64(h, any_of(m.funcs, [](const Function* g) {
                        return g->is_runtime && !g->user_body && g->name == "memcpy" && g->params.size() == 3;
                    }));
    key_u64(h, u64(f.next_id));
    const bool doms = !portable || f.dom_epoch == f.cfg_epoch;
    if (portable)
        key_u64(h, u64(doms) | u64(f.rpo_epoch == f.cfg_epoch) << 1 | u64(f.loop_epoch == f.cfg_epoch) << 2
                       | u64(f.reach_epoch == f.cfg_epoch) << 3);
    h.add_u64(f.blocks.size());
    for (const Block* b : f.blocks) {
        key_u64(h, u64(b->id) | u64(b->cold) << 32 | u64(b->in_handler) << 33);
        if constexpr (exact)
            key_u64(h, u64(b->dispatch) | u64(b->hint_cold) << 1 | u64(b->vector_loop) << 2 | u64(b->likely_case) << 3),
                key_u64(h, b->count);
        key_u64(h, u64(b->rpo) | u64(u32(b->loop_depth)) << 32);
        key_u64(h, doms && b->idom ? u64(b->idom->id) : ~u64{0});
        h.add_u64(b->preds.size());
        for (const Block* p : b->preds) key_u64(h, u64(p->id));
        h.add_u64(b->succs.size());
        for (const Block* p : b->succs) key_u64(h, u64(p->id));
        h.add_u64(b->insts.size());
        for (const Inst* i : b->insts) {
            key_u64(h, u64(u8(i->op)) | u64(u8(i->ty)) << 8 | u64(u8(i->mem)) << 16
                           | u64(i->mem_signed) << 24 | u64(i->dead) << 25 | u64(i->nsw) << 26 | u64(i->fresh) << 27
                           | u64(i->lifetime) << 28 | u64(i->boolean) << 29 | u64(i->tbaa) << 32
                           | u64(i->align_log) << 40 | std::min<u64>(i->ops.size(), 0xffff) << 48);
            if (i->ops.size() >= 0xffff) key_u64(h, i->ops.size());
            if constexpr (exact)
                key_u64(h, u64(i->inbounds) | u64(i->unpredictable) << 1 | u64(i->extent) << 2 | u64(i->int_addr) << 3
                               | u64(i->call_copy) << 4);
            key_u64(h, u64(u32(i->id)) | u64(i->block ? i->block->id : -1) << 32);
            if (i->op == Op::Call) {
                if (!i->callee) key_u64(h, ~u64{0});
                else {
                    usize n = refs.callees.size();
                    auto k = usize(refs.callees.ordinal(i->callee));
                    key_u64(h, u64(k) | u64(i->callee == &f) << 40);
                    if (refs.callees.size() > n) {
                        const Function& c = *i->callee;
                        key_name(h, c.name);
                        key_u64(h, u64(c.attrs) | u64(c.reg_ret) << 16 | u64(c.is_runtime) << 17
                                       | u64(c.fnptr_table.size()) << 18
                                       | u64(c.fnptr_unchecked) << 63);
                        if constexpr (exact) key_u64(h, u64(u8(c.dispatch_arg)));
                    }
                }
            } else if (!portable
                       || !(i->op == Op::GlobalAddr || i->op == Op::StrAddr || (i->op == Op::VConst && i->imm >= 0))) {
                key_u64(h, u64(i->imm));
            }
            if ((i->op == Op::GlobalAddr || i->op == Op::VConst) && i->imm >= 0) {
                usize n = refs.globals.size();
                key_u64(h, u64(refs.globals.ordinal(i32(i->imm))));
                if (refs.globals.size() > n || i->op == Op::VConst) key_global(h, m, i->imm, i->op == Op::VConst, portable ? &refs : nullptr);
            } else if (i->op == Op::StrAddr) {
                usize n = refs.strings.size();
                key_u64(h, u64(refs.strings.ordinal(i32(i->imm))));
                if (refs.strings.size() > n) key_string(h, m, i->imm);
            } else if (is_asm(i, AsmOp::Blob) || is_asm(i, AsmOp::NakedBlob)) {
                key_string(h, m, asm_arg(i) & ~asm_blob_dual);
            }
            auto op_id = [](const Inst* x) { return x ? u64(u32(x->id)) : u64{0xffffffff}; };
            usize n = i->ops.size(), k = 0;
            for (; k + 1 < n; k += 2) key_u64(h, op_id(i->ops[k]) | op_id(i->ops[k + 1]) << 32);
            if (k < n) key_u64(h, op_id(i->ops[k]));
        }
    }
    for (usize i = 0, n = refs.callees.size(); i < n; ++i)
        if (const auto& t = refs.callees.list[i]->fnptr_table; !t.empty() && t[0]) key_u64(h, u64(refs.callees.ordinal(t[0])));
    if (o.stack_protector && o.stack_chk_fail) key_u64(h, u64(refs.callees.ordinal(o.stack_chk_fail)));
    h.add_u64(f.switches.size());
    for (const SwitchTable& t : f.switches)
        key_u64(h, u64(t.begin) | u64(t.end) << 32), key_u64(h, u64(t.weights) | u64(t.in_range) << 32);
    h.add_u64(f.switch_cases.size());
    for (const SwitchCase& c : f.switch_cases) key_u64(h, c.lo), key_u64(h, c.hi), key_u64(h, c.succ);
    key_bytes(h, f.switch_weights);
    return Hasher().add(StringView(reinterpret_cast<const char*>(h.w.data()), h.w.size() * 8)).finish();
}
Hash128 code_key(const Function& f, const Module& m, const CodegenOptions& o, StringView salt, CodeRefs& refs,
                 bool portable = false, bool exact = true) {
    return exact ? code_key_t<true>(f, m, o, salt, refs, portable) : code_key_t<false>(f, m, o, salt, refs, portable);
}

void code_put(String& out, u64 v) { out.append(reinterpret_cast<const char*>(&v), 8); }

String encode_code(const FuncCode& fc, CodeRefs& refs, const Vec<Vec<u8>>& local_consts, Hash128 pool = {}) {
    String out;
    code_put(out, fc.a.code.size());
    out.append(reinterpret_cast<const char*>(fc.a.code.data()), fc.a.code.size());
    code_put(out, fc.entry);
    code_put(out, fc.line_aligned);
    code_put(out, fc.abs.size());
    for (SymReloc r : fc.abs) {
        if (r.image) return {};
        if (!r.pool && !r.local && !r.code) {
            i32 k = (r.is_string ? refs.strings : refs.globals).find(r.index);
            if (k < 0) return {};
            r.index = k;
        }
        code_put(out, r.at);
        code_put(out, u64(i64(r.index)));
        code_put(out, u64(r.addend));
        code_put(out, u64(r.is_string) | u64(r.tls) << 1 | u64(r.pool) << 2 | u64(r.local) << 3 | u64(r.code) << 4
                          | u64(r.rel) << 5);
    }
    code_put(out, fc.calls.size());
    for (const CallFix& c : fc.calls) {
        i32 k = refs.callees.find(c.target);
        if (k < 0) return {};
        code_put(out, c.at);
        code_put(out, u64(k) | u64(c.table) << 32);
    }
    code_put(out, fc.pool.size());
    for (const PoolReq& p : fc.pool) code_put(out, p.kind), code_put(out, p.bits);
    code_put(out, local_consts.size());
    if (!local_consts.empty()) code_put(out, pool.lo), code_put(out, pool.hi);
    for (const Vec<u8>& c : local_consts)
        code_put(out, c.size()), out.append(reinterpret_cast<const char*>(c.data()), c.size());
    return out;
}

bool decode_code(StringView in, const CodeRefs& refs, FuncCode& fc, Vec<Vec<u8>>& local_consts, Hash128 pool = {}) {
    auto get = [&](u64& v) {
        if (in.size() < 8) return false;
        std::memcpy(&v, in.data(), 8);
        in.remove_prefix(8);
        return true;
    };
    u64 n = 0, v = 0;
    if (!get(n) || n > in.size()) return false;
    fc.a.code.resize(n);
    if (n) std::memcpy(fc.a.code.data(), in.data(), n);
    in.remove_prefix(n);
    if (!get(v)) return false;
    fc.entry = v;
    if (!get(v)) return false;
    fc.line_aligned = v != 0;
    if (!get(n)) return false;
    for (u64 k = 0; k < n; ++k) {
        u64 at, index, addend, bits;
        if (!get(at) || !get(index) || !get(addend) || !get(bits) || at + 4 > fc.a.code.size()) return false;
        SymReloc r{static_cast<u32>(at), i32(i64(index)), i64(addend),
                   (bits & 1) != 0, (bits & 2) != 0, (bits & 4) != 0, (bits & 8) != 0, (bits & 16) != 0, (bits & 32) != 0};
        if (!r.pool && !r.local && !r.code) {
            const Vec<i32>& list = (r.is_string ? refs.strings : refs.globals).list;
            if (r.index < 0 || usize(r.index) >= list.size()) return false;
            r.index = list[r.index];
        }
        fc.abs.push_back(r);
    }
    if (!get(n)) return false;
    for (u64 k = 0; k < n; ++k) {
        u64 at, c;
        if (!get(at) || !get(c) || u32(c) >= refs.callees.size() || at + 4 > fc.a.code.size()) return false;
        fc.calls.push_back({static_cast<usize>(at), refs.callees.list[u32(c)], (c >> 32) != 0});
    }
    if (!get(n)) return false;
    for (u64 k = 0; k < n; ++k) {
        u64 kind, bits;
        if (!get(kind) || !get(bits) || kind > PoolReq::AbsMask32) return false;
        fc.pool.push_back({static_cast<PoolReq::Kind>(kind), bits});
    }
    if (!get(n)) return false;
    if (Hash128 at; n && (!get(at.lo) || !get(at.hi) || at != pool)) return false;
    Vec<Vec<u8>> consts;
    for (u64 k = 0; k < n; ++k) {
        u64 size;
        if (!get(size) || size > in.size()) return false;
        consts.emplace_back(in.begin(), in.begin() + size);
        in.remove_prefix(size);
    }
    for (const SymReloc& r : fc.abs)
        if (r.local ? usize(r.index) >= consts.size() : r.pool && usize(r.index) >= fc.pool.size()) return false;
    if (!in.empty()) return false;
    local_consts = std::move(consts);
    return true;
}

}

namespace {
struct RtMemoEntry {
    u64 lo, hi;
    u32 at, size;
};
#ifdef FTLC_RTMEMO_IMAGE
#define FTLC_RTMEMO_INC "rtmemo.inc"
#include FTLC_RTMEMO_INC
#else
constexpr char rtmemo_digest[] = "";
constexpr RtMemoEntry rtmemo_entries[1] = {};
constexpr usize rtmemo_count = 0;
constexpr char rtmemo_bytes[] = "";
constexpr u64 rtmemo_names[1] = {};
constexpr usize rtmemo_name_count = 0;
#endif
#include "ftlc_src_digest.h"
#if FTLC_CUDA

const RtMemoEntry* rtmemo_entry(Hash128 k) {
    const RtMemoEntry* end = rtmemo_entries + rtmemo_count;
    const RtMemoEntry* e = std::lower_bound(rtmemo_entries, end, k, [](const RtMemoEntry& x, Hash128 k) {
        return x.hi != k.hi ? x.hi < k.hi : x.lo < k.lo;
    });
    return e != end && e->lo == k.lo && e->hi == k.hi ? e : nullptr;
#endif
}
#if FTLC_CUDA
}
#endif

FuncMemo* func_memo = nullptr;

void FuncMemo::init() {
    record.clear(), image = verify = false;
    disk.clear();
    if (const char* d = std::getenv("FTLC_OPTMEMO"); d && *d) disk = String(d) + "/" + String(FTLC_SRC_DIGEST).substr(0, 16) + "/";
    if (const char* r = std::getenv("FTLC_RTMEMO_RECORD"); r && *r) {
        record = r;
        write_file_atomically(record + "/digest", FTLC_SRC_DIGEST, true);
    }
    const char* v = std::getenv("FTLC_RTMEMO_VERIFY");
    verify = v && *v && std::strcmp(v, "0") != 0;
    image = rtmemo_count && std::strcmp(rtmemo_digest, FTLC_SRC_DIGEST) == 0;
}

static u64 memo_name(const Function& f, int level) { return Hasher().add(f.name).add_u64(u64(level)).finish().lo; }

struct MemoPending {
    u64 name;
    Hash128 key, key_mem;
    CodeRefs refs;
    StringView stored;
    Hash128 stored_key;
    String owned;
    String pack_key;
    bool from_pack = false;
    Vec<Function*> mem;
};

static CodeRefs memo_refs_mem(const MemoPending& p) {
    CodeRefs r = p.refs;
    for (Function* g : p.mem) r.callees.ordinal(g);
    return r;
}

static String read_memo_file(const String& path) {
    String out;
    int fd = ::open(path.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) return out;
    char buf[65536];
    for (isize n; (n = ::read(fd, buf, sizeof buf)) > 0;) out.append(buf, usize(n));
    ::close(fd);
    return out;
}

static void key_callee_facts(KeyWords& h, const Function& c) {
    key_name(h, c.name);
    key_u64(h, c.target_isa);
    key_bytes(h, c.no_capture);
    key_u64(h, c.written_params);
    key_u64(h, key_flags(c) | u64(c.exc_entry_clear) << 12 | u64(c.keeps_exc_flag) << 13 | u64(c.exc_always) << 14
                   | u64(c.loops) << 15);
    key_u64(h, u64(c.ret_bool) | u64(c.vec_alloc) << 1 | u64(c.calls_vec_alloc) << 2 | u64(c.user_body) << 3
                   | u64(c.undefined) << 4 | u64(c.tmpl_inst) << 5 | u64(c.naked_asm) << 6 | u64(c.fnptr_thunk) << 7
                   | u64(c.fnptr_unchecked) << 8 | u64(c.may_div) << 9 | u64(c.stack_vectors) << 10
                   | u64(c.calls_setjmp) << 11 | u64(c.may_hang) << 12 | u64(c.dispatch_targets) << 16 | u64(c.sret_size) << 32);
    key_bytes(h, c.restrict_params);
    key_bytes(h, c.deref_params);
    key_bytes(h, c.params);
    key_pieces(h, c);
    h.add_u64(c.fnptr_table.size());
    for (const Function* t : c.fnptr_table) key_name(h, t ? StringView(t->name) : StringView());
}

static void key_reached_globals(KeyWords& h, const Module& m, CodeRefs& refs) {
    const Vec<i32> named = refs.globals.list;
    Vec<i32> reached = named, strings;
    UnorderedMap<i32, usize> seen;
    for (i32 g : named) seen.try_emplace(g, seen.size());
    for (usize k = 0; k < reached.size(); ++k) {
        auto g = usize(reached[k]);
        const Global& x = m.globals[g];
        if (k >= named.size())
            key_global(h, m, reached[k], true, &refs), key_u64(h, u64(x.readonly) | u64(x.lazy_guard) << 1);
        if (!x.readonly && (g >= m.written_globals.size() || m.written_globals[g])) continue;
        for (const Global::Reloc& r : x.relocs)
            if (r.global_index >= 0) {
                auto [it, fresh] = seen.try_emplace(r.global_index, seen.size());
                key_u64(h, it->second);
                if (fresh) reached.push_back(r.global_index);
            } else if (r.string_index >= 0) strings.push_back(r.string_index);
    }
    for (i32 g : reached) refs.globals.ordinal(g);
    for (i32 s : strings) key_u64(h, u64(refs.strings.ordinal(s)));
}

static void key_reached_callees(KeyWords& h, CodeRefs& refs, const Vec<const Function*>& runtime) {
    for (usize k = 0, n = refs.callees.size(); k < n; ++k)
        for (Function* t : refs.callees.list[k]->fnptr_table)
            if (t) key_u64(h, u64(refs.callees.ordinal(t))), key_callee_facts(h, *t);
    for (const Function* g : runtime)
        key_u64(h, u64(refs.callees.ordinal(const_cast<Function*>(g)))), key_callee_facts(h, *g);
}

bool Executable::memo(IR::Function& f, int level) {
    FuncMemo* fm = func_memo;
    FuncCodeCache* cc = func_code_cache;
    if (level <= 0) cc = nullptr;
    bool disk = fm && !fm->disk.empty(), all = disk || cc;
    if (!fm || !(fm->image || !fm->record.empty() || all) || opts_.debug || opts_.symbols
        || (!f.c_runtime && (!all || has_musttail(f))) || f.profiled || !f.local_consts.empty() || f.naked_asm
        || (m_->asm_fixes && m_->asm_fixes->contains(&f)))
        return false;
    u64 name = memo_name(f, level);
    if (!all && fm->record.empty() && !std::binary_search(rtmemo_names, rtmemo_names + rtmemo_name_count, name)) return false;
    const Module& m = *m_;
    auto* p = new MemoPending;
    p->name = name;
    auto make_key = [&](bool exact) {
        p->refs = CodeRefs();
        Hash128 code = code_key(f, m, opts_, "", p->refs, true, exact);
        static thread_local KeyWords h;
        h.w.clear();
        h.field("ftlc function memo 1").add_u64(code.lo).add_u64(code.hi);
        key_u64(h, u64(level) | u64(sanitize.checks) << 8 | u64(sanitize.abort) << 40);
        key_u64(h, u64(sanitize.trap) | u64(signed_wrap) << 1 | u64(rounding_math) << 2 | u64(profiling) << 3
                       | u64(m.main == &f) << 5 | u64(f.reachable) << 6
                       | u64(sanitize.cxx20_shift) << 7 | u64(plain_char_signed) << 8 | u64(f.o0_vector) << 9);
        key_u64(h, u64(m.exc_flag >= 0));
        key_global(h, m, m.exc_flag, true, &p->refs);
        if (exact) {
            key_callee_facts(h, f);
            key_u64(h, u64(f.may_rem) | u64(f.constant_p) << 1 | u64(f.no_popcnt) << 2 | u64(f.float_selects) << 3
                           | u64(m.gnu_vectors) << 4 | u64(f.align) << 8);
            key_u64(h, f.low_isa);
        }
        bool trig = false, trig2 = false;
        for (Function* c : p->refs.callees.list) {
            if (c->undefined) return false;
            key_callee_facts(h, *c);
            trig |= c->is_runtime && (c->name == "sinf" || c->name == "cosf");
            trig2 |= c->is_runtime && (c->name == "sin" || c->name == "cos");
        }
        for (i32 g : p->refs.globals.list) {
            const Global& x = m.globals[g];
            auto at = [](const Vec<u8>& v, i32 k) {
                return usize(k) < v.size() ? u64(v[k]) : 2;
            };
            key_global(h, m, g, x.readonly || at(m.written_globals, g) != 1, &p->refs);
            key_u64(h, u64(x.readonly) | u64(x.lazy_guard) << 1 | at(m.written_globals, g) << 8
                           | at(m.address_taken_globals, g) << 16);
            for (const Global::Reloc& r : x.relocs)
                if (r.global_index >= 0)
                    key_global(h, m, r.global_index, false, &p->refs), key_u64(h, at(m.written_globals, r.global_index));
                else if (r.string_index >= 0) h.field(m.strings[r.string_index]);
        }
        if (exact) {
            key_reached_globals(h, m, p->refs);
            Vec<const Function*> runtime;
            for (const Function* g : s_->memo_calls)
                if (g->name == "__ftl_sincosf2" ? trig : g->name == "__ftl_sincos2" ? trig2 : true) runtime.push_back(g);
            key_reached_callees(h, p->refs, runtime);
        }
        usize at = 0;
        auto runtime_calls = [&](bool mem, Hasher with) {
            for (const Function* g : s_->memo_calls) {
                int t = g->name == "__ftl_sincosf2" ? trig : g->name == "__ftl_sincos2" ? trig2 : -1;
                if (exact ? !mem && t != 0 : level > 0 && (t >= 0 ? t && !mem : g->name != "__ftl_fd_write" && mem))
                    h.field(g->name).add_u64(u64(g->user_body) | u64(g->params.size()) << 1);
            }
            return with.add(StringView(reinterpret_cast<const char*>(h.w.data() + at), (h.w.size() - at) * 8)).finish();
        };
        p->key = runtime_calls(false, Hasher()), at = h.w.size();
        p->key_mem = !exact && level > 0 ? runtime_calls(true, Hasher().add_u64(p->key.lo).add_u64(p->key.hi)) : p->key;
        p->mem.clear();
        for (const Function* g : s_->memo_calls)
            if (!exact && level > 0 && (g->name == "memset" || g->name == "memmove")) p->mem.push_back(const_cast<Function*>(g));
        if (exact) p->stored_key = {};
        return true;
    };
    if (!make_key(!f.c_runtime)) return delete p, false;
    Vec<Vec<u8>> consts;
    for (Hash128 k : {p->key, p->key_mem}) {
#if FTLC_CUDA
        if (const RtMemoEntry* e = fm->image ? rtmemo_entry(k) : nullptr) {
#else
        const RtMemoEntry* end = rtmemo_entries + rtmemo_count;
        const RtMemoEntry* e = std::lower_bound(rtmemo_entries, end, k, [](const RtMemoEntry& x, Hash128 k) {
            return x.hi != k.hi ? x.hi < k.hi : x.lo < k.lo;
        });
        if (fm->image && e != end && e->lo == k.lo && e->hi == k.hi) {
#endif
            StringView bytes(rtmemo_bytes + e->at, e->size);
            auto* out = new FuncCode;
            CodeRefs mem = k == p->key_mem && !p->mem.empty() ? memo_refs_mem(*p) : CodeRefs();
            if (!decode_code(bytes, k == p->key_mem && !p->mem.empty() ? mem : p->refs, *out, consts, s_->pool)) {
                delete out;
            } else if (!fm->verify) {
                ++fm->hits;
                out->code_hash =
                    std::hash<StringView>{}({reinterpret_cast<const char*>(out->a.code.data()), out->a.code.size()});
                f.code = out, f.local_consts = std::move(consts);
                delete p;
                return true;
            } else {
                delete out;
                p->stored = bytes, p->stored_key = k;
                break;
            }
        }
        if (level <= 0 || p->key_mem == p->key) break;
    }
    if (all && f.c_runtime && !make_key(true)) return delete p, false;
    if (disk) {
        p->owned = read_memo_file(fm->disk + p->key.hex());
        auto* out = p->owned.empty() ? nullptr : new FuncCode;
        if (out && !decode_code(p->owned, p->refs, *out, consts, s_->pool)) {
            delete out;
        } else if (out && !fm->verify) {
            ++fm->hits;
            out->code_hash
                = std::hash<StringView>{}({reinterpret_cast<const char*>(out->a.code.data()), out->a.code.size()});
            f.code = out, f.local_consts = std::move(consts);
            delete p;
            return true;
        } else if (out) {
            delete out;
            p->stored = p->owned;
        }
    }
    if (cc && p->stored.empty()) {
        Hash128 k = Hasher().add(cc->salt).add_u64(p->key.lo).add_u64(p->key.hi).finish();
        p->pack_key.assign(16, '\0');
        std::memcpy(p->pack_key.data(), &k.lo, 8);
        std::memcpy(p->pack_key.data() + 8, &k.hi, 8);
        auto it = cc->old.find(p->pack_key);
        auto* out = it == cc->old.end() ? nullptr : new FuncCode;
        if (out && !decode_code(it->second, p->refs, *out, consts, s_->pool)) {
            delete out;
        } else if (out && !cc->verify) {
            ++cc->hits;
            out->code_hash
                = std::hash<StringView>{}({reinterpret_cast<const char*>(out->a.code.data()), out->a.code.size()});
            out->cached = {std::move(p->pack_key), {}, it->second};
            f.code = out, f.local_consts = std::move(consts);
            delete p;
            return true;
        } else if (out) {
            ++cc->hits;
            delete out;
            p->stored = it->second, p->from_pack = true;
        }
    }
    if (!all && fm->record.empty() && p->stored.empty()) return delete p, false;
    f.memo = p;
    return false;
}

static void memo_done(const Function& f, MemoPending& p, const FuncCode& out, Hash128 pool) {
    FuncMemo* fm = func_memo;
    if (f.asm_impossible_at) return;
    if (p.stored.empty() && fm->disk.empty() && fm->record.empty()) return;
    CodeRefs mem = f.byte_loop && !p.mem.empty() ? memo_refs_mem(p) : CodeRefs();
    String now = encode_code(out, f.byte_loop && !p.mem.empty() ? mem : p.refs, f.local_consts, pool);
    Hash128 key = f.byte_loop ? p.key_mem : p.key;
    if (!p.stored.empty()) {
        if (now != p.stored || (p.stored_key != Hash128{} && key != p.stored_key))
            fatal("{} of '{}' differs from its code generated now",
                  p.from_pack ? "FTLC_CACHE_VERIFY: the cached code" : "FTLC_RTMEMO_VERIFY: the memo's code",
                  f.name);
        if (!p.from_pack) ++fm->hits;
        return;
    }
    if (!fm->disk.empty()) write_file_atomically(fm->disk + p.key.hex(), now, true);
    if (!fm->record.empty() && f.local_consts.empty())
        write_file_atomically(fm->record + "/" + key.hex() + "." + hash128(now).hex(), now, true),
            write_file_atomically(fm->record + "/name-" + Hash128{p.name, 0}.hex().substr(16), key.hex(), true);
}

static void code_of(Function& f, const Module& m, const CodegenOptions& opts, FuncCode& out, Hash128 pool) {
    FuncCodeCache* c = func_code_cache;
    if (!c || opts.debug || (m.asm_fixes && m.asm_fixes->contains(&f)) || has_musttail(f))
        return generate(&f, m, opts, out);
    CodeRefs refs;
    Hash128 h = code_key(f, m, opts, c->salt, refs);
    String key(16, '\0');
    std::memcpy(key.data(), &h.lo, 8);
    std::memcpy(key.data() + 8, &h.hi, 8);
    auto it = c->old.find(key);
    if (it != c->old.end() && decode_code(it->second, refs, out, f.local_consts, pool)) {
        ++c->hits;
        if (c->verify) {
            FuncCode fresh;
            generate(&f, m, opts, fresh);
            String now = encode_code(fresh, refs, f.local_consts, pool), was = encode_code(out, refs, f.local_consts, pool);
            if (now != was) {
                usize at = 0;
                while (at < now.size() && at < was.size() && now[at] == was[at]) ++at;
                fatal("FTLC_CACHE_VERIFY: the cached code of '%s' differs from its code generated now (%zu and %zu "
                      "bytes of code, relocations and calls; the first difference at %zu)",
                      f.name.c_str(), was.size(), now.size(), at);
            }
        }
        out.cached = {std::move(key), {}, it->second};
        return;
    }
    out = FuncCode();
    ++c->misses;
    generate(&f, m, opts, out);
    out.cached = {std::move(key), encode_code(out, refs, f.local_consts, pool), {}};
}

void Executable::take(IR::Function& f) {
    auto* code = new FuncCode;
    FuncCode& out = *code;
    f.code = code;
    const bool ran = f.profiled && f.blocks[0]->count, never = f.profiled && !ran;
    auto* p = static_cast<MemoPending*>(f.memo);
    if (p && !p->pack_key.empty()) {
        ++func_code_cache->misses;
        generate(&f, *m_, opts_, out);
        out.cached = {std::move(p->pack_key), f.asm_impossible_at ? String() : encode_code(out, p->refs, f.local_consts, s_->pool), {}};
    } else {
        code_of(f, *m_, opts_, out, s_->pool);
    }
    out.ran = ran, out.never = never;
    if (ran) ran_.store(true, std::memory_order_relaxed);
    if (p) memo_done(f, *p, out, s_->pool), delete p, f.memo = nullptr;
    if (!opts_.debug && !opts_.symbols)
        out.code_hash = std::hash<StringView>{}({reinterpret_cast<const char*>(out.a.code.data()), out.a.code.size()});
}

bool Executable::take_copy(IR::Function& dup, const IR::Function& rep) {
    const auto* r = static_cast<const FuncCode*>(rep.code);
    if (!r || r->dbg) return false;
    auto* c = new FuncCode;
    c->a = r->a, c->entry = r->entry, c->line_aligned = r->line_aligned, c->code_hash = r->code_hash;
    c->abs = r->abs, c->calls = r->calls, c->pool = r->pool, c->frame_bytes = r->frame_bytes;
    c->spill_slots = r->spill_slots;
    dup.code = c;
    return true;
}

bool Executable::same_code(const IR::Function& a, const IR::Function& b) {
    const FuncCode &x = *static_cast<const FuncCode*>(a.code), &y = *static_cast<const FuncCode*>(b.code);
    auto abs = [](const SymReloc& r) {
        return std::tuple(r.at, r.index, r.addend, r.is_string, r.tls, r.pool, r.local, r.code, r.rel, r.image);
    };
    auto call = [](const CallFix& c) { return std::tuple(c.at, c.target, c.table); };
    auto pool = [](const PoolReq& p) { return std::pair(p.kind, p.bits); };
    auto bytes = [](const FuncCode& c) {
        return StringView(reinterpret_cast<const char*>(c.a.code.data()), c.a.code.size());
    };
    return bytes(x) == bytes(y) && x.entry == y.entry && x.line_aligned == y.line_aligned
        && x.code_hash == y.code_hash && x.frame_bytes == y.frame_bytes && x.spill_slots == y.spill_slots
        && std::ranges::equal(x.abs, y.abs, {}, abs, abs) && std::ranges::equal(x.calls, y.calls, {}, call, call)
        && std::ranges::equal(x.pool, y.pool, {}, pool, pool);
}

Executable::CodeFacts Executable::code_facts(const IR::Function& f) {
    const FuncCode& c = *static_cast<const FuncCode*>(f.code);
    return {u32(c.a.code.size()), c.frame_bytes, c.spill_slots};
}

void Executable::write(const char* path) {
    IR::Module& m = *m_;
    Image& img = s_->img;
    usize code = img.a.code.size() + 512, relocs = img.link.relocs.size() + 16;
    auto code_of = [](const Function* f) -> FuncCode& { return *static_cast<FuncCode*>(f->code); };
    for (const Function* f : m.funcs)
        code += code_of(f).a.code.size() + 15, relocs += code_of(f).abs.size() + code_of(f).calls.size();
    img.a.code.reserve(code);
    prefault(img.a.code.data() + img.a.code.size(), img.a.code.capacity() - img.a.code.size());
    img.link.relocs.reserve(relocs);
    emit_start(img, m, opts_.stack_protector != 0);
    img.link.debug = opts_.debug, img.link.input = opts_.input, img.link.cxx = opts_.cxx;
    img.link.symbols = opts_.symbols;
    if (opts_.debug) {
        FuncDebug d;
        d.end = u32(img.a.code.size());
        d.has_cfi = d.outermost = true;
        img.link.funcs.push_back(std::move(d));
    }
    Vec<Function*> order;
    if (ran_) {
        order = m.funcs;
        std::stable_partition(order.begin(), order.end(), [&](const Function* f) { return code_of(f).ran; });
    }
    for (Function* f : ran_ ? order : m.funcs) {
        img.append(f, code_of(f));
        if (func_code_cache) func_code_cache->fresh.push_back(std::move(code_of(f).cached));
        delete &code_of(f);
        f->code = nullptr;
    }
    for (const auto& [address, f] : m.callbacks) {
        while (img.a.pos() % 16) img.a.byte(0xCC);
        address->text_pos = i64(img.a.pos());
        for (u8 b : {0x48, 0x8D, 0x05, 0x01, 0x00, 0x00, 0x00, 0xC3}) img.a.byte(b);
#if defined(FTL_OS_WINDOWS)
        host_callback(img.a, f->params, f, nullptr, find_function(m, "__ftl_host_attach"), false,
                      [&](Function* g) { img.add_call(img.a.call(), g); });
#else
        img.add_call(img.a.jmp(), f);
#endif
    }
#if defined(FTL_OS_WINDOWS)
    append_host_thunks(img, m);
#endif
    if (img.link.pie) emit_relocate(img);
    img.link.code = img.a.code.data(), img.link.code_size = img.a.code.size();
    write_executable(path, img.link, m);
}

}
