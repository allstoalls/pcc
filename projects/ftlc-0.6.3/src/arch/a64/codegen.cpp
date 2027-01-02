// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "backend/backend.h"

#include "arch/a64/a64_asm.h"
#include "arch/a64/neon_form.h"
#include "backend/funcalloc.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "support/parallel.h"

#include "arch/a64/neon_shifts.h"

namespace Ftl::Backend {

using namespace IR;
using namespace A64;

namespace {
thread_local const char* codegen_fn = "?";

constexpr u32 X0 = 0, X8 = 8, T0 = 9, T1 = 10;
constexpr u32 S0 = 15, S1 = 16, S2 = 17;
constexpr u32 FS0 = 29, FS1 = 30, FS2 = 31;
constexpr i32 V = 32;
constexpr u32 X18 = 18;
i32 lse_global = -1;
u64 tls_bound = ~u64{0};

struct DataFix {
    u32 at;
    i32 index;
    i64 addend;
    bool is_string;
    RelocKind kind;
};
bool pie_output = target_os_macos;
constexpr u64 adr_reach = (u64{1} << 20) - 4096;
struct DataSpan {
    Vec<u32> strings, globals;
    u64 pool = 0;
    explicit DataSpan(const Module& m) {
        u64 at = 0x10040;
        auto put = [&](Vec<u32>& to, usize i, u64 size) { at += size, to[i] = u32(min(at, adr_reach)); };
        strings.assign(m.strings.size(), 0), globals.assign(m.globals.size(), u32(adr_reach));
        for (usize i = 0; i < m.strings.size(); ++i) put(strings, i, m.strings[i].size() + 1);
        Vec<u8> ro(m.globals.size(), 0);
        for (usize i = 0; i < m.globals.size(); ++i) ro[i] = m.globals[i].readonly && !m.globals[i].zero && !m.globals[i].tls;
        for (i32 g : m.const_pool) ro[g] = 1;
        for (int part = 0; part < 4; ++part) {
            for (usize i = 0; i < m.globals.size(); ++i) {
                const IR::Global& g = m.globals[i];
                if ((g.tls ? 2 : ro[i] ? 0 : g.zero ? 3 : 1) != part || (g.zero && !g.tls && g.size >= 1u << 20)) continue;
                put(globals, i, (g.tls ? 2 : 1) * (u64{g.size} + g.align));
            }
            if (part == 0) pool = min(at + 0x4000, adr_reach);
            at += part == 0 ? 0x10040 : 0x2040;
        }
    }
    u64 after_text(i32 index, bool is_string) const {
        if (!is_string && index < 0) return pool;
        const Vec<u32>& at = is_string ? strings : globals;
        return usize(index) < at.size() ? at[usize(index)] : adr_reach;
    }
};
Unique<DataSpan> data_span;
UnorderedMap<const Function*, u64> text_after;
thread_local u64 code_after = adr_reach;
bool near_data(i32 index, bool is_string) {
    return !pie_output && data_span && code_after + data_span->after_text(index, is_string) < adr_reach;
}
void mov_addr(A64Asm& a, Vec<DataFix>& fixes, u32 r, i32 index, bool is_string, bool tls) {
    if (!tls && near_data(index, is_string)) {
        fixes.push_back({u32(a.pos()), index, 0, is_string, RelocKind::A64Adr21});
        return a.ins(adr(r, 0));
    }
    if (pie_output && !tls) {
        fixes.push_back({u32(a.pos()), index, 0, is_string, RelocKind::A64AdrPage21});
        a.ins(0x90000000u | r);
        fixes.push_back({u32(a.pos()), index, 0, is_string, RelocKind::A64Lo12});
        return a.ins(add_imm(1, r, r, 0));
    }
    fixes.push_back({u32(a.pos()), index, 0, is_string, tls ? RelocKind::A64MovTpOff32 : RelocKind::A64MovAbs32});
    a.ins(movz(1, r, 0));
    a.ins(movk(1, r, 0, 1));
}
struct CallFix {
    u32 at;
    Function* target;
};
struct FuncCode {
    A64Asm a;
    Vec<DataFix> data;
    Vec<CallFix> calls;
    Vec<Pair<u32, u32>> code_words;
    RegMask clobbers = 0;
    bool tables = false;
    usize pool = SIZE_MAX;
};
bool generated_before(const Function& f, const Function* g) {
    return g->code && std::ranges::binary_search(f.codegen_after, g, std::less<const Function*>{});
}

bool is_fp(Ty t) { return t == Ty::F64 || t == Ty::F32; }
bool in_v(Ty t) { return is_fp(t) || is_vec_ty(t); }
u32 sf_of(Ty t) { return t == Ty::I32 || t == Ty::I16 || t == Ty::I8 ? 0 : 1; }
u32 dbl_of(Ty t) { return t == Ty::F64 ? 1 : 0; }
u32 log2_size(Ty t) { return u32(std::countr_zero(ty_size(t))); }
i32 next_arg(bool fp, u32 (&n)[3]) { return n[fp] < 8 ? i32(n[fp]++) : -1 - i32(n[2]++); }

enum class LinkReg : u8 { Reserved, CallerSaved, Preserved };
const RegisterFile& a64_register_file(LinkReg lr, bool fp_free) {
    static const auto make = [](LinkReg link, bool frame_reg) {
        RegisterFile f;
        f.order[RegisterFile::Int] = {9, 10, 11, 12, 13, 14, 8, 7, 6, 5, 4, 3, 2, 1, 0};
        if (link == LinkReg::CallerSaved) f.order[RegisterFile::Int].push_back(LR);
        for (i8 r = 19; r <= 28 + frame_reg; ++r) f.order[RegisterFile::Int].push_back(r);
        if (link == LinkReg::Preserved) f.order[RegisterFile::Int].push_back(LR);
        for (i8 r = 16; r <= 28; ++r) f.order[RegisterFile::Float].push_back(i8(V + r));
        for (i8 r = 7; r >= 0; --r) f.order[RegisterFile::Float].push_back(i8(V + r));
        for (i8 r = 8; r <= 15; ++r) f.order[RegisterFile::Float].push_back(i8(V + r));
        f.vector = ~RegMask{0} << V;
        f.caller_saved = ((RegMask{1} << 19) - 1) | (link == LinkReg::Preserved ? 0 : RegMask{1} << LR);
        for (i32 r = 0; r < 32; ++r)
            if (r < 8 || r > 15) f.caller_saved |= RegMask{1} << (V + r);
        for (u8 c = 0; c < RegisterFile::NumClasses; ++c) {
            for (i8 r : f.order[c]) f.all.push_back(r), f.masks[c] |= RegMask{1} << r;
            f.all_mask |= f.masks[c];
        }
        return f;
    };
    static const RegisterFile files[2][3] = {
        {make(LinkReg::Reserved, false), make(LinkReg::CallerSaved, false), make(LinkReg::Preserved, false)},
        {make(LinkReg::Reserved, true), make(LinkReg::CallerSaved, true), make(LinkReg::Preserved, true)}};
    return files[fp_free][u8(lr)];
}

enum class Fold : u8 { None, Remat, Fused, Address, Index, Operand, Page, Low };
bool reads_operands(Fold k) { return k != Fold::None && k != Fold::Remat; }

bool add_imm_ok(i64 v) { return (v >= 0 && v < 4096) || (v >= 0 && v < (1 << 24) && (v & 0xFFF) == 0); }

class FuncGen : public FuncAlloc<FuncGen> {
    friend class FuncAlloc<FuncGen>;

   public:
    FuncGen(Function& f, const Module& m, FuncCode& out, bool optimized, bool keep_fp, bool long_branches, bool short_tests)
        : FuncAlloc(f, false), mod_(m), out_(out), a_(out.a), optimized_(optimized), long_(long_branches), tests_(short_tests),
          bare_(optimized && !keep_fp) {}

    bool out_of_range = false;

    void run() {
        compact_ids(f_);
        prepare();
        opt_ = optimized_ && f_.blocks.size() > 1 && !lone_switch();
        frame_facts();
        if (has_musttail(f_)) [[unlikely]] note_musttail(*musttail_of(f_));
        rf_ = &a64_register_file(!optimized_ || lr_temp_          ? LinkReg::Reserved
                                 : has_call_ || needs_record() ? LinkReg::CallerSaved
                                 : bare_                       ? LinkReg::Preserved
                                                               : LinkReg::Reserved,
                                 bare_);
        analyze();
        allocate();
        if (opt_) promote_spilled_uses();
        if (opt_ && !long_) hold_table_bases();
        layout_frame();
        shrink_wrap();
        emit();
    }

   private:
    struct Fix {
        usize at;
        i32 block;
        u32 word;
        u8 bits;
    };
    const Module& mod_;
    FuncCode& out_;
    A64Asm& a_;
    bool optimized_, long_, tests_;
    bool bare_;
    Vec<Fold> skip_;
    usize at_ = 0;
    Vec<bool> post_, page_only_;
    Vec<bool> ccmp_;
    Vec<bool> chain_;
    struct Insert {
        const Inst* base = nullptr;
        const Inst* from = nullptr;
        u8 shift = 0, width = 0;
        bool swap16 = false;
    };
    Vec<Insert> inserts_;
    Vec<u32> insert_of_;
    Vec<Fix> fixes_;
    Vec<usize> block_pos_;
    Vec<i64> alloca_off_;
    i64 spill_off_ = 0, slot_ = 8;
    u64 upper_ = 0, lower_ = 0;
    u32 align_ = 16;
    bool frame_ = false, record_ = true;
    bool may_tail_ = false;
    bool facts_ = false, has_call_ = false, needs_fp_ = false, lr_temp_ = false;
    u32 stack_params_ = 0;
    Vec<const Inst*> incoming_;
    Inst* tail_ret_ = nullptr;
    Vec<usize> before_;
    struct SavedPair {
        bool fp;
        u32 a, b;
        i32 at;
    };
    static constexpr u32 no_pair = 32;
    Vec<SavedPair> saved_;

    bool folded(usize id) const { return skip_[id] != Fold::None; }
    template <class F>
    void for_each_use(Inst* i, F&& fn) {
        for_each_use_by(i, [&](Inst*, Inst* o) { fn(o); });
    }
    template <class F>
    void for_each_use_by(Inst* i, F&& fn) {
        if (i->op == Op::CallHi) return;
        for (Inst* o : i->ops) {
            Fold s = skip_[o->id];
            if (s == Fold::None) fn(i, o);
            else if (reads_operands(s)) for_each_use_by(o, fn);
        }
    }
    static bool calls(const Inst* i) {
        return i->op == Op::Call || (i->op == Op::Syscall && !in_place_asm(i));
    }
    RegMask call_clobbers(const Inst* i) {
        if (!optimized_ || f_.calls_setjmp || i->op != Op::Call || !generated_before(f_, i->callee)) return rf_->caller_saved;
        RegMask m = static_cast<const FuncCode*>(i->callee->code)->clobbers, args = 0;
        u32 n[3] = {};
        for (const Inst* o : i->ops)
            if (i32 r = next_arg(in_v(o->ty), n); r >= 0) {
                RegMask reg = RegMask{1} << (in_v(o->ty) ? V + r : r);
                if (!(m & reg)) args |= reg, kept_args_.push_back({u32(call_positions_.size() - 1), o->id, reg});
            }
        m |= args;
        return m & rf_->caller_saved;
    }
    static bool in_place_asm(const Inst* i) {
        if (i->op != Op::Syscall) return false;
        switch (asm_kind(i)) {
            case AsmOp::Pause:
            case AsmOp::Isb:
            case AsmOp::Nop:
            case AsmOp::Mfence:
            case AsmOp::Barrier:
            case AsmOp::AtomicLoad:
            case AsmOp::AtomicStore:
            case AsmOp::AtomicXchg:
            case AsmOp::AtomicXadd:
            case AsmOp::AtomicCas:
            case AsmOp::AtomicAnd:
            case AsmOp::AtomicOr:
            case AsmOp::AtomicXor: return true;
            default: return false;
        }
    }
    static bool fixed_reg_op(Op op) { return op == Op::Call || op == Op::Syscall; }
    RegMask allowed_regs(Ty t, const RegMask* cls) const {
        if (is_vec_ty(t)) return cls[RegisterFile::Float] & ~(RegMask{0xFF} << (V + 8));
        return is_fp(t) ? cls[RegisterFile::Float] : cls[RegisterFile::Int];
    }
    static bool cheap_remat(const Inst* o) {
        if (o->op != Op::Const) return false;
        u32 sf = o->ty == Ty::I64 && u64(o->imm) >> 32;
        u64 v = sf ? u64(o->imm) : u32(o->imm);
        int zero = 0, ones = 0, halves = sf ? 4 : 2;
        for (int k = 0; k < halves; ++k) zero += (v >> 16 * k & 0xFFFF) == 0, ones += (v >> 16 * k & 0xFFFF) == 0xFFFF;
        return zero >= halves - 1 || ones >= halves - 1 || bitmask_imm(v, sf) >= 0;
    }
    struct BusyRegisters {
        Vec<RegMask> all, tail;
        Vec<i32> end;
    };
    BusyRegisters busy_registers() const {
        usize nb = f_.blocks.size();
        BusyRegisters out{Vec<RegMask>(nb, 0), Vec<RegMask>(nb, 0), Vec<i32>(nb, 0)};
        auto& [busy, tail, end_at] = out;
        for (Block* b : f_.blocks) {
            i32 from = block_from_[b->id], to = block_to_[b->id];
            end_at[b->id] = b->terminator() ? pos_[b->terminator()->id] : from;
            busy[b->id] = scratch_in(from, to) | (call_in(from, to) ? rf_->caller_saved : 0), tail[b->id] = scratch_in(end_at[b->id], to);
        }
        for (i32 r : rf_->all)
            for (const LiveRange& x : occ_[r])
                for (usize k = usize(std::ranges::upper_bound(block_from_, x.from) - block_from_.begin()) - 1; k < nb && block_from_[k] < x.to; ++k)
                    if (x.to > x.from) busy[k] |= RegMask{1} << r, tail[k] |= x.to > end_at[k] ? RegMask{1} << r : 0;
        return out;
    }
    bool takes_imm(const Inst* u, const Inst* c) const { return !opt_ || imm_use(u, c); }
    void def_hints(Inst* i, LiveInterval& iv, Block* b, usize k) {
        if ((i->op == Op::Copy || i->op == Op::Trunc || i->op == Op::ZExt) && !folded(i->ops[0]->id)) {
            LiveInterval& from = intervals_[i->ops[0]->id];
            iv.add_hint(i->ops[0]->id);
            if (from.fixed_hint < 0 && in_v(i->ty) == in_v(i->ops[0]->ty)) from.fixed_hint = iv.fixed_hint;
        }
        if (usize(i->id) < insert_of_.size() && inserts_[insert_of_[i->id]].width) iv.add_hint(inserts_[insert_of_[i->id]].base->id);
        if (i->op == Op::Add && i->ty == Ty::I64 && i->ops[1]->op == Op::Const && !folded(i->ops[0]->id)) {
            while (++k < b->insts.size() && folded(b->insts[k]->id)) {}
            if (k < b->insts.size())
                if (const Inst* u = b->insts[k]; (u->op == Op::Load || u->op == Op::Store) && u->ops[0] == i) iv.add_hint(i->ops[0]->id);
        }
        if (calls(i)) iv.fixed_hint = i8(in_v(i->ty) ? V : 0);
        if ((i->op == Op::VToInt || i->op == Op::Splat) && in_v(i->ty) && in_v(i->ops[0]->ty) && !folded(i->ops[0]->id))
            iv.add_hint(i->ops[0]->id);
        if (is_vec_ty(i->ty)) {
            const Inst *acc = nullptr, *late[2] = {};
            if (i->op == Op::FFma) acc = i->ops[2], late[0] = i->ops[0], late[1] = i->ops[1];
            if (i->op == Op::VOp) {
                auto kind = neon_form(i->imm).kind;
                if (kind == NeonForm::Accumulate || kind == NeonForm::Insert) acc = i->ops[0];
                if (kind == NeonForm::Accumulate || kind == NeonForm::ShiftNarrow || kind == NeonForm::Pack || kind == NeonForm::NarrowFloats)
                    late[0] = i->ops[1], late[1] = i->ops.back();
            }
            for (usize n = 0; n < 2 && (i->op == Op::Add || i->op == Op::Sub); ++n)
                if (const Inst* y = i->ops[n]; skip_[y->id] == Fold::Operand) acc = i->ops[1 - n], late[0] = y->ops[0], late[1] = y->ops.back();
            if (i->op == Op::Or && skip_[i->ops[0]->id] == Fold::Operand && !i->ops[1]->ops.empty()) late[0] = i->ops[0]->ops[0], late[1] = i->ops[1]->ops[0];
            if (acc && !folded(acc->id)) iv.add_hint(acc->id);
            for (const Inst*& o : late)
                if (o && skip_[o->id] == Fold::Operand) o = o->ops[0];
            if (late[0] && late[0] != acc && !folded(late[0]->id)) iv.avoid = late[0]->id;
            if (late[1] && late[1] != acc && !folded(late[1]->id)) iv.avoid2 = late[1]->id;
        }
        if (i->op == Op::CallHi) iv.fixed_hint = i8(result_reg(i->ops[0], i));
    }
    void operand_hints(Inst* i) {
        auto hint = [&](Inst* o, i32 r) {
            if (!folded(o->id) && intervals_[o->id].fixed_hint < 0) intervals_[o->id].fixed_hint = i8(r);
        };
        if (i->op == Op::Ret)
            for (usize k = 0; k < i->ops.size() && k < 2; ++k) hint(i->ops[k], result_reg(i->ops[0], k ? i->ops[1] : nullptr));
        if (i->op == Op::Call) {
            u32 n[3] = {};
            for (Inst* o : i->ops)
                if (i32 r = next_arg(in_v(o->ty), n); r >= 0) hint(o, in_v(o->ty) ? V + r : r);
        }
    }
    void arg_hints() {
        Vec<i32> reg(f_.params.size(), -1);
        u32 n[3] = {};
        for (usize k = 0; k < f_.params.size(); ++k)
            if (i32 r = next_arg(in_v(f_.params[k]), n); r >= 0) reg[k] = in_v(f_.params[k]) ? V + r : r;
        for (Inst* i : f_.blocks[0]->insts)
            if (i->op == Op::Arg && usize(i->imm) < reg.size() && reg[i->imm] >= 0)
                intervals_[i->id].fixed_hint = i8(reg[i->imm]);
    }
    f32 spill_cost(i32 v) {
        Inst* d = inst_of_[v];
        f32 c = d && d->block && d->op != Op::Phi ? 0.5f * block_freq(d->block) : 0;
        for_each_reader(v, [&](const Block* b, const Inst*) { c += block_freq(b); });
        return c;
    }
    template <class F>
    void for_each_reader(i32 v, F&& fn, int depth = 0) {
        for (Inst* u : uses_[v]) {
            if (!u->block || u->op == Op::Phi) continue;
            if (reads_operands(skip_[u->id]) && depth < 8) for_each_reader(u->id, fn, depth + 1);
            else fn(u->block, u);
        }
    }
    template <class F>
    void split_uses(i32 v, F&& add) {
        const Inst* d = inst_of_[v];
        for_each_reader(v, [&](const Block* b, const Inst* u) {
            if (d && d->op == Op::Const && imm_use(u, d)) return;
            add(b);
        });
    }
    bool lone_switch() const {
        return any_of(f_.blocks, [](const Block* b) {
            return b->succs.size() == 1 && b->terminator() && b->terminator()->op == Op::Switch;
        });
    }
    static bool is_xmm_ty(Ty t) { return in_v(t); }
    static bool reads_slot_operand(const Inst*, const Inst*) { return false; }
    const Block* edge_owner(const Block* p, const Block* s) const { return p->succs.size() != 1 || frame_join(p) ? s : p; }
    static bool table_target(i32) { return false; }
    static bool is_table_root(const Block*) { return false; }
    static bool table_touch(const Block*) { return false; }
    static constexpr bool follow_outer_part = true;
    static constexpr bool frameless_outside = !target_os_macos;
    static constexpr bool freq_weights = true;
    static bool rematerializable(const Inst* i) {
        return i->op == Op::Const || i->op == Op::FConst || i->op == Op::GlobalAddr || i->op == Op::StrAddr;
    }
    enum RematKind : u8 { RematValue = 1, RematChild = 2 };
    Vec<u8> woven_;
    bool overlaps(const LiveRanges& a, const LiveRanges& b) const {
        for (usize i = 0, j = 0; i < a.size() && j < b.size();) {
            if (a[i].from < b[j].to && b[j].from < a[i].to) return true;
            if (a[i].to < b[j].to) ++i;
            else ++j;
        }
        return false;
    }
    Vec<const Inst*> rowed_;
    bool give_row(std::span<const Inst* const> row, i32 from, i32 to) {
        const Inst* x[4];
        LiveRanges r[4];
        i32 n = 0;
        i32 anchor = -1;
        for (const Inst* v : row) {
            i32 l = loc_[v->id];
            if (skip_[v->id] != Fold::None || !is_vec_ty(v->ty) || l < V || (l >= V + 8 && l < V + 16) || intervals_[v->id].saved
                || std::find(x, x + n, v) != x + n)
                return false;
            if (contains(rowed_, v)) {
                if (anchor >= 0 && anchor != l - n) return false;
                anchor = l - n;
            }
            r[n] = intervals_[v->id].ranges;
            r[n].push_back({from, to}), normalize_ranges(r[n]);
            for (const Inst* f : fixed_insts_)
                if (any_of(r[n], [&](const LiveRange& w) { return w.from <= pos_[f->id] && pos_[f->id] < w.to; })) return false;
            x[n++] = v;
        }
        auto open = [&](i32 l, const LiveRanges& w) {
            for (usize v = 0; v < intervals_.size(); ++v)
                if (loc_[v] == l && std::ranges::none_of(row, [&](const Inst* m) { return usize(m->id) == v; }) && overlaps(intervals_[v].ranges, w))
                    return false;
            return true;
        };
        for (i32 k = -1; k < 13; ++k) {
            i32 l = k >= 0 ? V + 16 + k : anchor >= 0 ? anchor : loc_[x[0]->id];
            if ((anchor >= 0 && k >= 0) || l < V || (l < V + 16 && l + n > V + 8) || l + n > V + i32(FS0)) continue;
            bool ok = true;
            for (i32 q = 0; q < n; ++q) ok = ok && open(l + q, r[q]);
            if (!ok) continue;
            for (i32 q = 0; q < n; ++q) loc_[x[q]->id] = l + q, intervals_[x[q]->id].ranges = std::move(r[q]), rowed_.push_back(x[q]);
            return true;
        }
        return false;
    }
    void weave_accesses() {
        rowed_.clear();
        woven_.assign(usize(f_.next_id), 0);
        if (!opt_ || any_split_) return;
        for (Block* b : f_.blocks) {
            if (!b->loop_depth || any_of(b->insts, [&](const Inst* i) { return t_calls(i); })) continue;
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (i->dead || i->op != Op::VMem) continue;
                usize n = usize(i->imm >> 8 & 7);
                Vec<const Inst*> row;
                if (i->ops.size() > 2) {
                    for (usize q = 1; q < i->ops.size(); ++q) row.push_back(i->ops[q]);
                    if (give_row(row, pos_[i->id], pos_[i->id] + 1)) woven_[i->id] = 2;
                    continue;
                }
                if (i->ops.size() != 2 || !is_vec_ty(i->ty) || (i->imm & 15)) continue;
                for (usize q = k; q < b->insts.size() && row.size() < n; ++q) {
                    const Inst* v = b->insts[q];
                    if (v->op == Op::Const || v->dead) continue;
                    if (v->op != Op::VMem || v->ops.size() != 2 || v->ops[0] != i->ops[0] || v->imm != i->imm + i64(row.size())) break;
                    row.push_back(v);
                }
                if (row.size() != n) continue;
                bool all = std::ranges::none_of(row, [&](const Inst* v) { return uses_[v->id].empty(); });
                if (all && give_row(row, pos_[i->id], pos_[row.back()->id] + 1))
                    for (const Inst* v : row) woven_[v->id] = v == i ? 2 : 1;
            }
        }
    }
    bool t_calls(const Inst* i) const { return i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy; }
    void vector_fields(const Inst* i) {
        bool row = !woven_.empty() && woven_[i->id] == 2, load = i->ops.size() == 2;
        u32 n = u32(i->imm >> 8 & 7), lane = u32(i->imm >> 4 & 3), field = u32(i->imm & 15), base = Rn(i->ops[0], S1);
        u32 word = (load ? 0x4C400000u : 0x4C000000u) | (n == 4 ? 0 : n == 3 ? 0x4000u : 0x8000u) | lane << 10 | base << 5;
        if (row) {
            const Vec<Inst*>& v = i->block->insts;
            usize at = usize(std::ranges::find(v, i) - v.begin());
            while (at + 1 < v.size() && woven_[v[at + 1]->id] == 1) ++at;
            if (const Inst* add = step_after(i->ops[0], v[at]); add && add->ops[1]->imm == 16 * i64(n)) post_[add->id] = true, word |= 0x009F0000u;
            return a_.ins(word | u32(loc_[(load ? i : i->ops[1])->id] - V));
        }
        if (load && !live(i)) return;
        auto zip = [&](u32 opc, u32 d, u32 x, u32 y) { a_.ins(vpermute(lane, opc, d, x, y)); };
        auto quad = [&](u32 opc, u32 rt, i64 off) { a_.ins(ldst_uimm(4, opc, true, rt, base, u32(off))); };
        if (n == 2) {
            u32 x = load ? FS0 : F(i->ops[1], FS0), y = load ? FS1 : F(i->ops[2], FS1), d = load ? D(i, FS2) : FS2;
            if (load) return quad(1, x, 0), quad(1, y, 16), zip(field ? 5 : 1, d, x, y), done(i, d);
            return zip(3, d, x, y), quad(0, d, 0), zip(7, d, x, y), quad(0, d, 16);
        }
        if (load && n == 4) {
            u32 d = D(i, FS0), first = field & 1 ? 5 : 1, second = field & 2 ? 5 : 1;
            quad(1, FS0, 0), quad(1, FS1, 16), zip(first, FS0, FS0, FS1);
            quad(1, FS1, 32), quad(1, FS2, 48), zip(first, FS1, FS1, FS2);
            zip(second, d, FS0, FS1);
            return done(i, d);
        }
        if (load) {
            a_.ins(word | FS0);
            u32 d = D(i, FS0);
            if (d != FS0 + field) a_.ins(vmov(d, FS0 + field));
            return done(i, d);
        }
        if (n == 4) {
            for (u32 high = 0; high < 2; ++high) {
                u32 opc = high ? 7 : 3, a = F(i->ops[1], FS0);
                zip(opc, FS0, a, F(i->ops[3], FS1));
                u32 b = F(i->ops[2], FS1);
                zip(opc, FS1, b, F(i->ops[4], FS2));
                zip(3, FS2, FS0, FS1), quad(0, FS2, 32 * high);
                zip(7, FS2, FS0, FS1), quad(0, FS2, 32 * high + 16);
            }
            return;
        }
        for (u32 k = 0; k < 3; ++k)
            if (u32 r = F(i->ops[k + 1], FS0 + k); r != FS0 + k) a_.ins(vmov(FS0 + k, r));
        a_.ins(word | FS0);
    }
    const Inst* step_after(const Inst* p, const Inst* last) const {
        i32 l = loc_[p->id];
        if (!optimized_ || skip_[p->id] != Fold::None || l < 0 || l >= V || intervals_[p->id].saved || (!home_loc_.empty() && home_loc_[p->id] != l)
            || uses_[p->id].size() > 24)
            return nullptr;
        const Inst* add = nullptr;
        auto before = [&](const Inst* y) { return y->block == last->block && y->op != Op::Phi && pos_[y->id] <= pos_[last->id]; };
        for (const Inst* x : uses_[p->id]) {
            if ((mem_user(x, p) || x->op == Op::VMem) && before(x)) continue;
            if (skip_[x->id] == Fold::Address && x->ops[0] == p && std::ranges::all_of(uses_[x->id], before)) continue;
            if (add || x->op != Op::Add || x->ty != Ty::I64 || skip_[x->id] != Fold::None || x->ops[0] != p || x->ops[1]->op != Op::Const
                || x->block != last->block || pos_[x->id] <= pos_[last->id] || loc_[x->id] != l || post_[x->id])
                return nullptr;
            add = x;
        }
        return add;
    }
    void finish_allocation() {
        weave_accesses();
        for (i32 l : loc_)
            if (l >= 0) used_mask_ |= RegMask{1} << l;
        remat_.assign(usize(f_.next_id), 0);
        for (Inst* i : insts_of(f_))
            if (rematerializable(i) && skip_[i->id] == Fold::None && is_slot(loc_[i->id]))
                skip_[i->id] = Fold::Remat, remat_[i->id] = RematValue;
        if (!opt_) return;
        if (any_split_)
            for (const auto& list : region_children_)
                for (auto& [v, c] : list) {
                    usize u = usize(v);
                    const Inst* i = inst_of_[u];
                    if (!remat_[u] && is_slot(loc_[c]) && loc_[u] >= 0 && skip_[u] == Fold::None && i
                        && rematerializable(i))
                        remat_[u] = RematChild;
                }
        assign_call_saves();
        find_def_slots();
    }
    void assign_call_saves() {
        call_saves_.clear();
        first_save_slot_ = n_spills_;
        if (call_positions_.empty()) return;
        const Vec<i32>& c = call_positions_;
        for (usize v = 0; v < intervals_.size(); ++v) {
            const LiveInterval& iv = intervals_[v];
            if (!iv.saved || loc_[v] < 0) continue;
            if (call_saves_.empty()) call_saves_.assign(c.size(), {});
            i32 slot = n_spills_++;
            usize root = v;
            while (intervals_[root].parent >= 0) root = usize(intervals_[root].parent);
            Inst* k = inst_of_[root];
            save_vals_.push_back(k);
            if (k && !rematerializable(k)) k = nullptr;
            Vec<i32> stored_in;
            for (const LiveRange& r : iv.ranges)
                for (auto it = std::lower_bound(c.begin(), c.end(), r.from); it != c.end() && *it < r.to; ++it) {
                    usize j = usize(it - c.begin());
                    if (!(call_masks_[j] >> loc_[v] & 1)) continue;
                    call_saves_[j].push_back({k, slot, i8(loc_[v])});
                    if (iv.parent >= 0 || k) continue;
                    i32 bj = call_block_[j];
                    bool stored = any_of(stored_in, [&](i32 q) {
                        return dom(f_.blocks[q], f_.blocks[bj]);
                    });
                    call_saves_[j].back().dom_saved = stored;
                    if (!stored && stored_in.size() < 8) stored_in.push_back(bj);
                }
        }
    }
    const Vec<CallSave>* saves_at(const Inst* i) const {
        if (call_saves_.empty()) return nullptr;
        auto it = std::ranges::lower_bound(call_positions_, pos_[i->id]);
        return &call_saves_[it - call_positions_.begin()];
    }
    void save_before_call(const Inst* i) {
        if (const Vec<CallSave>* s = saves_at(i))
            for (const CallSave& cs : *s)
                if (!cs.konst && (!cs.dom_saved || wrap_)) move(-1 - cs.slot, cs.reg, saved_val(cs));
    }
    void restore_after_call(const Inst* i) {
        if (const Vec<CallSave>* s = saves_at(i))
            for (const CallSave& cs : *s) move(cs.reg, cs.konst ? no_loc : -1 - cs.slot, cs.konst ? cs.konst : saved_val(cs));
    }
    const Inst* saved_val(const CallSave& cs) const { return save_vals_[cs.slot - first_save_slot_]; }
    Vec<const Inst*> save_vals_;

    bool tail_call(const Inst* c) const {
        if (c->op != Op::Call || !may_tail_ || !c->block) return false;
        const Vec<Inst*>& v = c->block->insts;
        usize k = v.size();
        while (k > 0 && v[k - 1]->dead) --k;
        if (k < 2 || v[k - 1]->op != Op::Ret) return false;
        const Inst* r = v[--k];
        while (k > 0 && v[k - 1]->dead) --k;
        if (!k || v[k - 1] != c || !(r->ops.empty() || (r->ops.size() == 1 && r->ops[0] == c))) return false;
        if (target_os_macos && c->callee && c->callee->undefined && c->ty == Ty::I32) return false;
        u32 n[3] = {};
        for (const Inst* o : c->ops) next_arg(in_v(o->ty), n);
        return n[2] == 0 || (optimized_ && !target_os_macos && !needs_fp_ && n[2] <= stack_params_ && c->callee && !c->callee->undefined);
    }
    bool passes_on(const Inst* arg, i32 slot) const {
        return !uses_[arg->id].empty() && std::ranges::all_of(uses_[arg->id], [&](const Inst* c) {
            if (!tail_call(c)) return false;
            u32 n[3] = {};
            return std::ranges::all_of(c->ops, [&](const Inst* o) { return next_arg(in_v(o->ty), n) == -1 - slot || o != arg; });
        });
    }
    void note_musttail(ThinVec<MustTail>& list) {
        for (const Inst* c : insts_of(f_)) {
            if (c->op != Op::Call || !c->musttail || c->dead || tail_call(c)) continue;
            u32 n[3] = {};
            for (const Inst* o : c->ops) next_arg(in_v(o->ty), n);
            const Inst* r = c->block->terminator();
            missed_tail(list, c, f_.calls_setjmp ? TailMiss::Setjmp : !may_tail_ && !optimized_ ? TailMiss::Unoptimized
                : !may_tail_ ? TailMiss::LocalInMemory : n[2] ? TailMiss::StackArgs
                : r && r->op == Op::Ret && r->ops.size() > 1 ? TailMiss::Other : TailMiss::WorkAfter);
        }
    }
    void frame_facts() {
        if (facts_) return;
        facts_ = true;
        bool alloca = false;
        for (Inst* i : insts_of(f_)) {
            if (i->dead) continue;
            auto tls = [&](const Inst* g) { return tls_global(g) && (target_os_macos || tls_bound >> 24); };
            if (is_asm(i, AsmOp::ReturnAddr) || is_asm(i, AsmOp::FrameAddr)) needs_fp_ = true;
            if (tls(i) || any_of(i->ops, tls)) lr_temp_ = true;
            if (i->op == Op::Alloca) align_ = max(align_, i->align()), alloca = true;
        }
        may_tail_ = !alloca && !f_.calls_setjmp;
        u32 n[3] = {};
        for (Ty t : f_.params) next_arg(in_v(t), n);
        stack_params_ = n[2];
        for (Inst* i : insts_of(f_))
            if (!i->dead && i->op == Op::Call && !tail_call(i)) has_call_ = true;
        if (needs_fp_ || align_ > 16) bare_ = false;
    }
    bool needs_record() const { return !bare_ && (needs_fp_ || lr_temp_ || align_ > 16); }
    bool stack_params() { return frame_facts(), stack_params_ != 0; }
    bool frame_can_move() { return frame_facts(), has_call_ && wrappable(); }
    bool wrappable() const { return opt_ && !stack_params_ && !needs_fp_ && !lr_temp_ && !f_.calls_setjmp; }
    bool reads_frame(const Inst* i) const {
        return any_of(i->ops, [&](const Inst* o) {
            return o->op == Op::Alloca || (o != i && reads_operands(skip_[o->id]) && reads_frame(o));
        });
    }
    Vec<u8> blocks_needing_frame(bool locations) {
        frame_facts();
        usize nb = f_.blocks.size();
        Vec<u8> need(nb, 0);
        for (Block* b : f_.blocks) {
            need[b->id] = any_of(b->insts, [&](const Inst* i) {
                if (i->dead) return false;
                if (i->op == Op::Call) return !tail_call(i);
                if (i->op == Op::Phi) return false;
                return (skip_[i->id] == Fold::None && (i->op == Op::Alloca || reads_frame(i)));
            });
            for (Block* s : b->succs) {
                usize k = pred_index(s, b);
                for (const Inst* phi : s->phis())
                    if (phi->ops[k]->op == Op::Alloca) need[b->id] = need[s->id] = 1;
            }
        }
        if (!locations) return need;
        auto frame_loc = [&](i32 l) { return l != no_loc && (l < 0 || l == i32(LR) || rf_->preserved(l)); };
        auto slotless = [&](usize v) {
            if (v < remat_.size()) return remat_[v] == RematValue;
            i32 p = intervals_[v].parent;
            while (usize(p) >= remat_.size() && p >= 0) p = intervals_[p].parent;
            return p >= 0 && remat_[p] != 0;
        };
        Vec<i32> depth(nb + 1, 0);
        for (usize v = 0; v < intervals_.size(); ++v) {
            if (!frame_loc(loc_[v]) || (loc_[v] < 0 && !remat_.empty() && slotless(v))) continue;
            for (const LiveRange& r : intervals_[v].ranges) {
                usize first = usize(std::ranges::upper_bound(block_from_, r.from) - block_from_.begin());
                first = first ? first - 1 : 0;
                usize past = usize(std::ranges::lower_bound(block_from_, r.to) - block_from_.begin());
                if (first < past) ++depth[first], --depth[past];
            }
        }
        for (i32 k = 0, run = 0; k < i32(nb); ++k)
            if ((run += depth[k]) > 0) need[k] = 1;
        for (usize k = 0; k < call_saves_.size(); ++k)
            for (const CallSave& cs : call_saves_[k])
                if (!cs.konst) need[call_block_[k]] = 1;
        Vec<PMove> moves;
        for (Block* b : f_.blocks)
            for (Block* s : b->succs) {
                moves.clear();
                split_moves(b, s, moves);
                for (const Inst* phi : s->phis()) {
                    if (frame_loc(loc_[phi->id])) need[b->id] = 1;
                    if (b->succs.size() != 1) need[s->id] = 1;
                }
                if (!moves.empty()) need[edge_owner(b, s)->id] = 1;
            }
        for (usize b = 0; b < block_segs_.size(); ++b)
            if (!block_segs_[b].empty() || !pre_loads_[b].empty()) need[b] = 1;
        for (usize b = 0; b < entry_loads_.size(); ++b)
            if (!entry_loads_[b].empty()) need[b] = 1;
        return need;
    }
    Vec<u8> wrap_roots_, framed_blocks_, restore_at_;
    bool wrap_ = false, framed_ = false;
    void shrink_wrap() {
        framed_ = frame_;
        if (!frame_ || !wrappable()) return;
        Vec<u8> in;
        Vec<Block*> roots;
        bool def_slots = exchange(any_def_slot_, false);
        if (!wrap_regions(blocks_needing_frame(true), in, roots)) return void(any_def_slot_ = def_slots);
        wrap_ = true, framed_blocks_ = std::move(in);
        wrap_roots_.assign(f_.blocks.size(), 0), restore_at_.assign(f_.blocks.size(), 0);
        for (const Block* r : roots) wrap_roots_[r->id] = 1;
        for (auto [x, y] : exits_) restore_at_[edge_owner(x, y)->id] = 1;
    }

    static void strip_atomic(Inst* i) {
        i64 arg = asm_arg(i);
        AsmOp k = asm_kind(i);
        if (arg & asm_stripped || k < AsmOp::AtomicLoad || k > AsmOp::AtomicXor) return;
        usize n = k == AsmOp::AtomicLoad ? 2 : 3;
        i64 order = asm_acquire | asm_release | asm_full;
        if (i->ops.size() > n) {
            const Inst* o = i->ops[n];
            i64 s = o->op == Op::Const ? o->imm & 7 : 5, fail = o->op == Op::Const ? o->imm >> 3 & 7 : 5;
            auto acquires = [](i64 x) { return x != 0 && x != 3; };
            order = (acquires(s) || acquires(fail) ? asm_acquire : 0) | (s >= 3 || fail == 5 ? asm_release : 0);
            i->ops.pop_back();
        }
        if (k == AsmOp::AtomicLoad && !(order & asm_acquire)) arg |= asm_plain_access;
        if (k == AsmOp::AtomicStore && !(order & asm_release)) arg |= asm_plain_access;
        if (k != AsmOp::AtomicCas) i->ops.erase(i->ops.begin());
        i->imm = asm_imm(k, arg | order | asm_stripped);
    }
    void prepare() {
        for (Inst* i : insts_of(f_))
            if (i->op == Op::Syscall && !i->dead) strip_atomic(i);
        expand_ovf(f_);
        if (optimized_) form_switches(f_);
        remove_unreachable(f_);
        if (any_of(f_.blocks, [](const Block* b) { return !b->insts.empty() && b->insts[0]->op == Op::Phi; })) {
            remove_trivial_phis(f_);
            split_critical_edges(f_);
        }
        if (optimized_) {
            number_layout(true);
        } else {
            number_blocks(f_);
            f_.cfg_changed();
        }
        place_call_hi_insts(f_);
        if (optimized_) {
            compute_block_freq(f_);
            sink_to_exits();
            walk_pointers();
            count_to_zero();
            gather_pairs();
            simplify_steps();
            sink_compared_extensions();
            rebase_steps();
            sink_steps();
            place_constants();
            add_frame_joins();
        }
    }
    void number_layout(bool partition_rare = false) {
        Vec<Block*> layout = f_.blocks;
        compute_rpo(f_);
        compute_dominators(f_);
        number_dominators(f_);
        compute_loop_depth(f_);
        f_.blocks = std::move(layout);
        if (partition_rare) {
            auto rare = [](const Block* b) {
                return b->cold || (b->hint_cold && b->loop_depth > 0) || (!b->insts.empty() && b->insts.back()->op == Op::Unreachable);
            };
            std::stable_partition(f_.blocks.begin() + 1, f_.blocks.end(), [&](const Block* b) {
                return !rare(b) && !(b->insts.size() == 1 && b->preds.size() == 1 && b->insts[0]->op == Op::Br && rare(b->preds[0]));
            });
        }
        number_blocks(f_);
        f_.cfg_changed();
    }
    void add_frame_joins() {
        frame_facts();
        if (target_os_macos || f_.blocks.size() < 3 || !has_call_ || stack_params_ || needs_fp_ || lr_temp_ || f_.calls_setjmp || lone_switch()) return;
        Vec<u8> need(f_.blocks.size(), 0), in;
        for (Block* b : f_.blocks)
            need[b->id] = any_of(b->insts, [&](const Inst* i) {
                return !i->dead && (i->op == Op::Call ? !tail_call(i) : i->op == Op::Alloca || reads_alloca(i));
            });
        if (need[0]) return;
        need_block_freq();
        Vec<Block*> roots;
        if (!wrap_regions(need, in, roots)) return;
        erase_if(roots, [&](const Block* w) { return freq_of(f_, w).freq >= frame_share; });
        for (Block* w : roots) {
            if (w->preds.size() < 2
                || !std::ranges::all_of(w->preds, [](const Block* p) { return p->succs.size() == 1; }))
                continue;
            Block* e = f_.new_block();
            f_.blocks.pop_back();
            f_.blocks.insert(std::ranges::find(f_.blocks, w), e);
            Vec<Inst*> phis;
            for (Inst* phi : w->phis()) phis.push_back(phi);
            w->edit_insts([&](Vec<Inst*>& v) { v.erase(v.begin(), v.begin() + i64(phis.size())); });
            IRBuilder(f_, e).make(Op::Br, Ty::None);
            for (usize k = 0; k < phis.size(); ++k) e->insert_at(k, phis[k]);
            e->count = w->count;
            for (Block* p : w->preds) p->succs.replace(w, e), e->preds.push_back(p);
            e->succs = {w};
            w->preds = {e};
            frame_joins_.push_back(e);
        }
        if (!frame_joins_.empty()) number_layout(), compute_block_freq(f_);
    }
    static bool reads_alloca(const Inst* i) {
        return any_of(i->ops, [](const Inst* o) { return o->op == Op::Alloca; });
    }

    static i64 access_bytes(const Inst* i) {
        return i->op == Op::Store && is_vec_ty(i->ops[1]->ty) ? 16 : i64{1} << access_log2(i);
    }
    static Pair<const Inst*, i64> split_address(const Inst* a) {
        if (a->op == Op::Add && a->ops[1]->op == Op::Const) return {a->ops[0], a->ops[1]->imm};
        return {a, 0};
    }
    static bool split_apart(const Inst* a, const Inst* b) {
        auto [x, ox] = split_address(a->ops[0]);
        auto [y, oy] = split_address(b->ops[0]);
        if (x == y) return ox + access_bytes(a) <= oy || oy + access_bytes(b) <= ox;
        return x->op == Op::Alloca && y->op == Op::Alloca;
    }
    bool uses_fresh_ = false;
    void refresh_uses() {
        if (!uses_fresh_) uses_.build(f_), uses_fresh_ = true;
    }
    void gather_pairs() {
        constexpr usize reach = 12;
        auto pairs = [&](const Inst* i, const Inst* j) {
            const Inst* x = i->op == Op::Load ? i : i->ops[1];
            const Inst* y = j->op == Op::Load ? j : j->ops[1];
            i64 w = access_bytes(i);
            if (w < 4 || access_bytes(j) != w || in_v(x->ty) != in_v(y->ty) || (is_fp(x->ty) && (i->mem != Ty::None && i->mem != x->ty))) return false;
            if (i->op == Op::Load && w == 4 && !in_v(x->ty) && (i->mem_signed && x->ty == Ty::I64) != (j->mem_signed && y->ty == Ty::I64)) return false;
            auto [bi, oi] = split_address(i->ops[0]);
            auto [bj, oj] = split_address(j->ops[0]);
            return bi == bj && max(oi, oj) - min(oi, oj) == w && (bi->op == Op::Alloca || pair_reach(min(oi, oj), w));
        };
        auto mixed_update = [&](const Vec<Inst*>& v, usize k, usize q) {
            auto a = split_address(v[k]->ops[0]), b = split_address(v[q]->ops[0]);
            bool wa = false, wb = false;
            for (usize t = k + 1; t < v.size() && t <= q + reach; ++t) {
                if (v[t]->op != Op::Store || v[t]->dead) continue;
                auto addr = split_address(v[t]->ops[0]);
                wa |= addr == a;
                wb |= addr == b;
            }
            return wa != wb;
        };
        Vec<u8> taken;
        for (Block* b : f_.blocks) {
            Vec<Inst*>& v = b->insts;
            if (std::ranges::count_if(v, [](const Inst* i) { return i->op == Op::Load || i->op == Op::Store; }) < 2) continue;
            taken.assign(v.size(), 0);
            bool moved = false;
            for (usize k = 0; k + 1 < v.size(); ++k) {
                Inst* i = v[k];
                if (taken[k] || i->dead || (i->op != Op::Load && i->op != Op::Store)) continue;
                bool load = i->op == Op::Load;
                for (usize q = k + 1, n = 0; q < v.size() && n < reach; ++q) {
                    Inst* j = v[q];
                    if (j->dead) continue;
                    n += j->op != Op::Const && !(j->op == Op::Add && j->ops[1]->op == Op::Const);
                    bool mem = j->op == Op::Load || j->op == Op::Store;
                    if (!mem && !is_pure(j->op)) break;
                    if (j->op == i->op && !taken[q] && pairs(i, j)) {
                        bool ok = true;
                        for (usize z = k + 1; load && z < q; ++z) ok = ok && (v[z]->op != Op::Store || split_apart(j, v[z]));
                        if (!ok) break;
                        if (load && n > 1 && b->loop_depth && mixed_update(v, k, q)) continue;
                        taken[k] = taken[q] = 1;
                        if (n <= 1) break;
                        moved = true;
                        if (!load) {
                            std::rotate(v.begin() + k, v.begin() + k + 1, v.begin() + q);
                            std::rotate(taken.begin() + k, taken.begin() + k + 1, taken.begin() + q);
                            --k;
                            break;
                        }
                        Inst* a = j->ops[0];
                        if (usize at = usize(std::ranges::find(v.begin() + k + 1, v.begin() + q, a) - v.begin()); at < q) {
                            if (std::ranges::find(v.begin() + k + 1, v.begin() + q, a->ops[1]) != v.begin() + q) {
                                Inst* c = f_.new_inst(Op::Const, Ty::I64);
                                c->imm = a->ops[1]->imm, c->block = b;
                                v.insert(v.begin() + k + 1, c), taken.insert(taken.begin() + k + 1, 0);
                                ++at, ++q;
                                set_operand(a, 1, c);
                                ++k;
                            }
                            std::rotate(v.begin() + k + 1, v.begin() + at, v.begin() + at + 1);
                            std::rotate(taken.begin() + k + 1, taken.begin() + at, taken.begin() + at + 1);
                            ++k;
                        }
                        std::rotate(v.begin() + k + 1, v.begin() + q, v.begin() + q + 1);
                        std::rotate(taken.begin() + k + 1, taken.begin() + q, taken.begin() + q + 1);
                        break;
                    }
                    if (!load && mem && !split_apart(i, j)) break;
                }
            }
            if (moved) b->edit_insts([](Vec<Inst*>&) {}), uses_fresh_ = false;
        }
    }

    struct Linear {
        Inst* iv = nullptr;
        Inst* times = nullptr;
        i64 scale = 0, off = 0;
        Vec<Pair<Inst*, i64>> terms;
        bool ok = false;
        bool same_line(const Linear& o) const {
            return iv == o.iv && times == o.times && scale == o.scale && terms == o.terms;
        }
        void add_term(Inst* v, i64 k) {
            auto it = std::ranges::lower_bound(terms, v->id, {}, [](const auto& t) { return t.first->id; });
            if (it != terms.end() && it->first == v) it->second = i64(u64(it->second) + u64(k));
            else it = terms.insert(it, {v, k});
            if (!it->second) terms.erase(it);
        }
        void add(const Linear& o, i64 k) {
            if (o.iv) {
                if (iv && (iv != o.iv || times != o.times)) return void(ok = false);
                iv = o.iv, times = o.times, scale = i64(u64(scale) + u64(o.scale) * u64(k));
                if (!scale) iv = times = nullptr;
            }
            off = i64(u64(off) + u64(o.off) * u64(k));
            for (auto [v, m] : o.terms) add_term(v, i64(u64(m) * u64(k)));
            ok = ok && terms.size() <= 4;
        }
    };
    void walk_pointers() {
        if (none_of(f_.blocks, [](const Block* b) { return b->loop_depth > 0; })) return;
        Vec<Block*> headers;
        Vec<Vec<Block*>> bodies;
        find_loops(headers, bodies);
        bool any = false;
        Vec<u8> in(f_.blocks.size(), 0);
        for (usize k = 0; k < headers.size(); ++k) {
            refresh_uses();
            for (Block* x : bodies[k]) in[x->id] = 1;
            if (std::ranges::all_of(bodies[k], [&](const Block* x) { return x->loop_depth == headers[k]->loop_depth; })
                && walk_loop_pointers(headers[k], bodies[k], in)) {
                eliminate_dead_code(f_);
                uses_fresh_ = false;
                any = true;
            }
            for (Block* x : bodies[k]) in[x->id] = 0;
        }
        if (any) f_.cross_valid = false;
    }
    bool walk_loop_pointers(Block* h, const Vec<Block*>& body, const Vec<u8>& in) {
        if (h->preds.size() != 2 || h->insts[0]->op != Op::Phi) return false;
        usize back = in[h->preds[1]->id] ? 1 : 0;
        Block* pre = h->preds[1 - back];
        Block* latch = h->preds[back];
        if (in[pre->id] || pre->succs.size() != 1 || !in[latch->id]) return false;
        for (Block* b : body)
            if (any_of(b->insts, [](const Inst* i) { return calls(i) || i->op == Op::Syscall; })) return false;
        auto inside = [&](const Inst* v) { return v->block && in[v->block->id]; };
        UnorderedMap<Inst*, Linear> known;
        struct Step {
            Inst* phi;
            Inst* next;
            i64 by;
            Inst* by_value;
        };
        Vec<Step> ivs;
        for (Inst* phi : h->phis()) {
            Inst* n = phi->ops[back];
            if (phi->ty != Ty::I64 || (n->op != Op::Add && n->op != Op::Sub) || n->ops[0] != phi || !inside(n)) continue;
            Inst* s = n->ops[1];
            if (s->op == Op::Const) ivs.push_back({phi, n, n->op == Op::Add ? s->imm : i64(0 - u64(s->imm)), nullptr});
            else if (n->op == Op::Add && !inside(s)) ivs.push_back({phi, n, 1, s});
        }
        if (ivs.empty()) return false;
        auto linear = [&](auto&& self, Inst* v, int depth) -> Linear {
            if (auto it = known.find(v); it != known.end()) return it->second;
            Inst* key = v;
            Linear r;
            r.ok = true;
            auto of = [&](usize k) { return self(self, v->ops[k], depth + 1); };
            if (v->op == Op::Const) {
                r.off = v->imm;
            } else if (!inside(v)) {
                if (v->op == Op::Add && v->ops[1]->op == Op::Const) r.off = v->ops[1]->imm, v = v->ops[0];
                r.add_term(v, 1);
            } else if (any_of(ivs, [&](const Step& s) { return s.phi == v; })) {
                r.iv = v, r.scale = 1;
            } else if (v->ty != Ty::I64 || depth > 8) {
                r.ok = false;
            } else if (v->op == Op::Add || v->op == Op::Sub) {
                r = of(0);
                Linear y = of(1);
                if (r.ok && y.ok) r.add(y, v->op == Op::Add ? 1 : -1);
                else r.ok = false;
            } else if ((v->op == Op::Shl || v->op == Op::Mul) && v->ops[1]->op == Op::Const) {
                Linear x = of(0);
                r.ok = x.ok;
                if (x.ok) r.add(x, v->op == Op::Mul ? v->ops[1]->imm : i64(u64{1} << (v->ops[1]->imm & 63)));
            } else if (v->op == Op::Mul) {
                usize varies = inside(v->ops[0]) ? 0 : 1;
                Linear x = of(varies);
                Inst* by = v->ops[1 - varies];
                if (inside(by) || !x.ok || !x.iv || x.times || !x.terms.empty()) r.ok = false;
                else r.iv = x.iv, r.scale = x.scale, r.times = by, r.add_term(by, x.off);
            } else {
                r.ok = false;
            }
            known[key] = r;
            return r;
        };
        struct Use {
            Inst* user;
            i64 off;
        };
        struct Line {
            Linear at;
            Vec<Use> uses;
        };
        Vec<Line> lines;
        auto scaled = [&](const Line& l, const Inst* u, i64 off) {
            return std::ranges::all_of(l.uses, [&](const Use& o) {
                i64 w = min(access_bytes(u), access_bytes(o.user)), d = off - o.off;
                return d % max(access_bytes(u), access_bytes(o.user)) == 0 && std::abs(d) < 4096 * w;
            });
        };
        for (Block* b : body)
            for (Inst* u : b->insts) {
                if (u->dead || (u->op != Op::Load && u->op != Op::Store && u->op != Op::VMem) || is_prefetch(u) || !inside(u->ops[0]) || u->ops[0]->op == Op::Phi) continue;
                Linear a = linear(linear, u->ops[0], 0);
                if (!a.ok || !a.iv || (u->op == Op::Store && u->ops[1] == u->ops[0])) continue;
                Line* l = nullptr;
                for (Line& x : lines)
                    if (x.at.same_line(a) && (std::abs(x.at.off - a.off) < 248 || scaled(x, u, a.off))) l = &x;
                if (!l) lines.push_back({a, {}}), l = &lines.back();
                l->uses.push_back({u, a.off});
            }
        auto folds = [&](const Inst* a) {
            if (a->op != Op::Add) return false;
            const Inst* y = a->ops[1];
            return std::ranges::all_of(uses_[a->id], [&](const Inst* u) {
                if (!mem_user(u, a)) return false;
                if (y->op == Op::Const) return y->imm >= -256 && y->imm < (i64{4096} << access_log2(u));
                return y->op != Op::Shl || uses_[y->id].size() == 1 || (y->ops[1]->op == Op::Const && y->ops[1]->imm == access_log2(u));
            }) && (y->op != Op::Shl || y->ops[1]->op != Op::Const || !inside(y)
                   || std::ranges::all_of(uses_[a->id], [&](const Inst* u) { return y->ops[1]->imm == access_log2(u); }));
        };
        Block* bump = latch;
        while (bump->insts.size() == 1 && bump->preds.size() == 1 && bump != h) bump = bump->preds[0];
        auto pays = [&] {
            if (lines.empty() || lines.size() > 6) return false;
            UnorderedMap<Inst*, i32> left;
            Vec<Inst*> gone;
            auto drop = [&](auto&& self, Inst* v) -> void {
                if (!inside(v) || v->op == Op::Load) return;
                auto [it, fresh] = left.insert({v, i32(uses_[v->id].size())});
                if (--it->second > 0 || v->op == Op::Phi) return;
                gone.push_back(v);
                for (Inst* o : v->ops) self(self, o);
            };
            for (const Line& l : lines)
                for (const Use& u : l.uses)
                    for (usize k = 0; k < (u.user->op == Op::VMem && u.user->ops.size() == 2 ? 2 : 1); ++k) drop(drop, u.user->ops[k]);
            f32 now = 0;
            for (const Inst* v : gone) {
                auto users = uses_[v->id];
                bool merges = (v->op == Op::Shl || v->op == Op::Mul)
                    && ((users.size() == 1 && users[0]->op == Op::Add && (v->op == Op::Mul || v->ops[1]->op == Op::Const))
                        || (v->op == Op::Shl && std::ranges::all_of(users, [&](const Inst* u) { return folds(u); })));
                if (v->op == Op::Mul || (!merges && !folds(v))) now += block_freq(v->block);
            }
            for (const Step& s : ivs)
                if (auto it = left.find(s.phi), n = left.find(s.next);
                    it != left.end() && it->second == 1 && (n != left.end() ? n->second : i32(uses_[s.next->id].size())) == 1)
                    now += block_freq(s.next->block);
            auto writes_back = [&](const Line& l) {
                const Step& s = *find_if(ivs, [&](const Step& x) { return x.phi == l.at.iv; });
                i64 by = i64(u64(s.by) * u64(l.at.scale));
                return body.size() <= 2 && l.uses.size() == 1 && !l.at.times && !s.by_value && by >= -256 && by < 256 && l.uses[0].user->block == bump;
            };
            f32 gain = now - f32(lines.size() - usize(std::ranges::count_if(lines, writes_back))) * block_freq(latch), setup = 0;
            for (const Line& l : lines) setup += f32(1 + l.at.terms.size() + (l.at.times ? 2 : 0));
            return gain >= 0.9f * block_freq(latch) && gain >= 0.25f * setup * block_freq(pre);
        };
        if (!pays()) {
            erase_if(lines, [&](const Line& l) {
                return std::ranges::all_of(l.uses, [&](const Use& u) { return folds(u.user->ops[0]); });
            });
            if (!pays()) return false;
        }
        Vec<Inst*> made;
        auto before = [&](Block* b, Op op, Inst* x, Inst* y) {
            auto same = [](const Inst* v, const Inst* w) { return v == w || (v->op == Op::Const && w->op == Op::Const && v->imm == w->imm); };
            for (Inst* m : made)
                if (b == pre && m->op == op && same(m->ops[0], x) && same(m->ops[1], y)) return m;
            Inst* i = f_.new_inst(op, Ty::I64);
            i->ops.push_back(x), i->ops.push_back(y);
            b->insert_before_terminator(i);
            if (b == pre) made.push_back(i);
            return i;
        };
        auto constant = [&](i64 v) {
            Inst* c = f_.new_inst(Op::Const, Ty::I64);
            c->imm = v;
            pre->insert_before_terminator(c);
            return c;
        };
        auto times = [&](Inst* v, i64 k) {
            if (v->op == Op::Const) return constant(i64(u64(v->imm) * u64(k)));
            if (k == 1) return v;
            if (k > 0 && std::has_single_bit(u64(k))) return before(pre, Op::Shl, v, constant(std::countr_zero(u64(k))));
            if (k < 0 && std::has_single_bit(0 - u64(k))) {
                Inst* x = k == -1 ? v : before(pre, Op::Shl, v, constant(std::countr_zero(u64(k))));
                return before(pre, Op::Sub, constant(0), x);
            }
            return before(pre, Op::Mul, v, constant(k));
        };
        auto sum = [&](Inst* x, Inst* y) {
            if (!x || x->is_const(0)) return y;
            if (y->is_const(0)) return x;
            return before(pre, Op::Add, x, y);
        };
        for (Line& l : lines) {
            const Step& s = *find_if(ivs, [&](const Step& x) { return x.phi == l.at.iv; });
            i64 low = l.uses.back().off;
            for (const Use& u : l.uses)
                if (u.off - low >= 248 || u.off - low <= -248 || body.size() > 2 || l.uses.back().user->op == Op::Store) low = min(low, u.off);
            auto joined = [&] {
                if (l.uses.size() < 2) return false;
                const Use &a = l.uses[l.uses.size() - 2], &z = l.uses.back();
                const Inst *x = a.user, *y = z.user;
                if (x->op != y->op || x->block != y->block || access_bytes(x) != access_bytes(y) || access_bytes(x) < 4
                    || std::abs(a.off - z.off) != access_bytes(x))
                    return false;
                const Vec<Inst*>& v = x->block->insts;
                auto from = std::ranges::find(v, x) + 1, to = std::ranges::find(v, y);
                return to - from <= 11 && std::all_of(from, to, [&](const Inst* i) { return i->op == Op::Load ? x->op == Op::Load : is_pure(i->op); });
            };
            if (joined() && !l.at.times && !s.by_value && pair_reach(i64(u64(s.by) * u64(l.at.scale)), access_bytes(l.uses.back().user))) {
                i64 last = min(l.uses[l.uses.size() - 2].off, l.uses.back().off);
                if (std::ranges::all_of(l.uses, [&](const Use& u) { return std::abs(u.off - last) < 256; })) low = last;
            }
            Inst* start = nullptr;
            const Inst* whole = nullptr;
            for (auto [v, k] : l.at.terms)
                if (k == 1 && !start) start = v, whole = v;
            for (auto [v, k] : l.at.terms)
                if (v != whole) start = sum(start, times(v, k));
            Inst* first = times(s.phi->ops[1 - back], l.at.scale);
            if (l.at.times && !first->is_const(0)) first = before(pre, Op::Mul, first, l.at.times);
            i64 begin = low;
            if (first->op == Op::Const) begin = i64(u64(begin) + u64(first->imm));
            else start = sum(start, first);
            if (!start) start = constant(0);
            if (begin) start = before(pre, Op::Add, start, constant(begin));
            i64 by = i64(u64(s.by) * u64(l.at.scale));
            Inst* step = s.by_value ? times(s.by_value, by) : l.at.times ? times(l.at.times, by) : constant(by);
            if (s.by_value && l.at.times) step = before(pre, Op::Mul, step, l.at.times);
            Inst* p = f_.new_inst(Op::Phi, Ty::I64);
            Inst* n = before(bump, Op::Add, p, step);
            for (usize k = 0; k < 2; ++k) p->ops.push_back(k == back ? n : start);
            h->insert_at(0, p);
            Inst* a = p;
            for (const Use& u : l.uses) {
                bool same = &u != l.uses.data() && (&u)[-1].off == u.off && (&u)[-1].user->op == Op::VMem && (&u)[-1].user->block == u.user->block;
                if (u.off == low) a = p;
                else if (!same) {
                    a = f_.new_inst(Op::Add, Ty::I64);
                    a->ops.push_back(p), a->ops.push_back(constant(u.off - low));
                    Vec<Inst*>& v = u.user->block->insts;
                    u.user->block->insert_at(usize(std::ranges::find(v, u.user) - v.begin()), a);
                }
                set_operand(u.user, 0, a);
                if (u.user->op == Op::VMem && u.user->ops.size() == 2) set_operand(u.user, 1, a);
            }
        }
        eliminate_dead_code(f_);
        uses_.build(f_);
        for (const Step& s : ivs)
            if (uses_[s.phi->id].size() == 1 && uses_[s.phi->id][0] == s.next && uses_[s.next->id].size() == 1) {
                Block* nb = s.next->block;
                nb->edit_insts([&](Vec<Inst*>& v) { erase_if(v, [&](const Inst* i) { return i == s.next; }); });
                h->edit_insts([&](Vec<Inst*>& v) { erase_if(v, [&](const Inst* i) { return i == s.phi; }); });
            }
        return true;
    }

    struct Span {
        i64 lo = 1, hi = 0;
        bool known() const { return lo <= hi; }
    };
    UnorderedMap<const Inst*, Span> bounded_;
    Span span_of(const Inst* v, int depth = 0) const {
        constexpr i64 most = i64{1} << 60;
        auto capped = [](i64 lo, i64 hi) { return lo >= -most && hi <= most ? Span{lo, hi} : Span{}; };
        auto bits = [](Ty t, bool sign) {
            i64 n = i64{1} << (8 * ty_size(t) - (sign ? 1 : 0));
            return sign ? Span{-n, n - 1} : Span{0, n - 1};
        };
        if (v->op == Op::Const) return v->ty == Ty::I32 ? Span{i32(v->imm), i32(v->imm)} : capped(v->imm, v->imm);
        if (v->op == Op::Phi)
            if (auto it = bounded_.find(v); it != bounded_.end()) return it->second;
        if (v->ty == Ty::I32) return bits(Ty::I32, true);
        if (v->ty != Ty::I64 || depth > 5) return {};
        if (v->op == Op::SExt || v->op == Op::ZExt) return v->ops[0]->ty == Ty::I32 ? bits(Ty::I32, v->op == Op::SExt) : Span{};
        if (v->op == Op::Load) return v->mem == Ty::I8 || v->mem == Ty::I16 || v->mem == Ty::I32 ? bits(v->mem, v->mem_signed) : Span{};
        if (v->op == Op::And && v->ops[1]->op == Op::Const && v->ops[1]->imm >= 0) return capped(0, v->ops[1]->imm);
        if (v->op != Op::Add && v->op != Op::Sub) return {};
        Span x = span_of(v->ops[0], depth + 1), y = span_of(v->ops[1], depth + 1);
        if (!x.known() || !y.known()) return {};
        return v->op == Op::Add ? capped(x.lo + y.lo, x.hi + y.hi) : capped(x.lo - y.hi, x.hi - y.lo);
    }
    void count_to_zero() {
        if (none_of(f_.blocks, [](const Block* b) { return b->loop_depth > 0; })) return;
        refresh_uses();
        Vec<Block*> headers;
        Vec<Vec<Block*>> bodies;
        find_loops(headers, bodies);
        Vec<u8> in(f_.blocks.size(), 0);
        bool any = false;
        bounded_.clear();
        for (int pass = 0; pass < 2; ++pass)
            for (usize k = 0; k < headers.size(); ++k) {
                for (Block* x : bodies[k]) in[x->id] = 1;
                bound_counters(headers[k], in);
                for (Block* x : bodies[k]) in[x->id] = 0;
            }
        for (usize k = 0; k < headers.size(); ++k) {
            for (Block* x : bodies[k]) in[x->id] = 1;
            if (count_loop_to_zero(headers[k], in)) uses_.build(f_), any = true;
            for (Block* x : bodies[k]) in[x->id] = 0;
        }
        if (any) eliminate_dead_code(f_), uses_fresh_ = false, f_.cross_valid = false;
    }
    static Op turned(Op op) {
        static constexpr Op m[] = {Op::Eq, Op::Ne, Op::Sgt, Op::Sge, Op::Slt, Op::Sle, Op::Ugt, Op::Uge, Op::Ult, Op::Ule};
        return m[int(op) - int(Op::Eq)];
    }
    static Op opposite(Op op) {
        static constexpr Op m[] = {Op::Ne, Op::Eq, Op::Sge, Op::Sgt, Op::Sle, Op::Slt, Op::Uge, Op::Ugt, Op::Ule, Op::Ult};
        return m[int(op) - int(Op::Eq)];
    }
    struct LoopTest {
        usize back = 0;
        Block *pre = nullptr, *test = nullptr, *out = nullptr;
        Inst* compare = nullptr;
        bool stays = false;
    };
    static bool loop_test(Block* h, const Vec<u8>& in, LoopTest& t) {
        if (h->preds.size() != 2 || h->insts[0]->op != Op::Phi) return false;
        t.back = in[h->preds[1]->id] ? 1 : 0;
        t.pre = h->preds[1 - t.back];
        Block* to = h;
        Block* test = h->preds[t.back];
        if (in[t.pre->id] || t.pre->succs.size() != 1 || !in[test->id]) return false;
        while (test->insts.size() == 1 && test->preds.size() == 1 && test != h) to = test, test = test->preds[0];
        Inst* branch = test->insts.back();
        if (branch->op != Op::CondBr || test->succs.size() != 2 || test->succs[0] == test->succs[1]) return false;
        t.stays = test->succs[0] == to;
        t.test = test, t.out = test->succs[t.stays ? 1 : 0], t.compare = branch->ops[0];
        return test->succs[t.stays ? 0 : 1] == to && !in[t.out->id] && is_int_compare(t.compare->op) && t.compare->block == test;
    }
    void bound_counters(Block* h, const Vec<u8>& in) {
        LoopTest t;
        if (!loop_test(h, in, t)) return;
        const Inst* c = t.compare;
        for (Inst* phi : h->phis()) {
            const Inst* n = phi->ops[t.back];
            if ((phi->ty != Ty::I64 && phi->ty != Ty::I32) || n->op != Op::Add || n->ty != phi->ty || n->ops[0] != phi || n->ops[1]->op != Op::Const
                || !n->block || !in[n->block->id] || (c->ops[0] != n && c->ops[1] != n))
                continue;
            const Inst* end = c->ops[c->ops[0] == n ? 1 : 0];
            if (end == n || end->ty != phi->ty || (end->op != Op::Const && end->block && in[end->block->id])) continue;
            i64 by = phi->ty == Ty::I64 ? n->ops[1]->imm : i32(n->ops[1]->imm);
            Op runs = c->ops[0] == n ? c->op : turned(c->op);
            if (!t.stays) runs = opposite(runs);
            Span a = span_of(phi->ops[1 - t.back]), b = span_of(end);
            if (!a.known() || !b.known() || !by || std::abs(by) > 4096) continue;
            bool edge = runs == Op::Sle || runs == Op::Sge;
            if (by > 0 ? runs != Op::Slt && runs != Op::Sle : runs != Op::Sgt && runs != Op::Sge) continue;
            Span s = by > 0 ? Span{a.lo, max(a.hi, b.hi - !edge)} : Span{min(a.lo, b.lo + !edge), a.hi};
            if (phi->ty == Ty::I32 && (s.hi + max(by, i64{0}) > INT32_MAX || s.lo + min(by, i64{0}) < INT32_MIN)) continue;
            bounded_[phi] = s;
        }
    }
    bool count_loop_to_zero(Block* h, const Vec<u8>& in) {
        LoopTest t;
        if (!loop_test(h, in, t) || uses_[t.compare->id].size() != 1) return false;
        auto [back, pre, test, out, c, stays] = t;
        for (Inst* phi : h->phis()) {
            Inst* n = phi->ops[back];
            if ((phi->ty != Ty::I64 && phi->ty != Ty::I32) || n->op != Op::Add || n->ty != phi->ty || n->ops[0] != phi || n->ops[1]->op != Op::Const
                || !n->block || !in[n->block->id] || uses_[phi->id].size() != 1 || (c->ops[0] != n && c->ops[1] != n))
                continue;
            Inst* end = c->ops[c->ops[0] == n ? 1 : 0];
            Inst* start = phi->ops[1 - back];
            bool constant = end->op == Op::Const;
            if (end == n || end->is_const(0) || end->ty != phi->ty || (!constant && end->block && in[end->block->id])) return false;
            bool wide = phi->ty == Ty::I64;
            i64 by = wide ? n->ops[1]->imm : i32(n->ops[1]->imm), over = 0;
            Vec<Pair<Inst*, usize>> after;
            for (Inst* u : uses_[n->id])
                for (usize k = 0; k < u->ops.size(); ++k)
                    if (u->ops[k] == n && u != c && u != phi) {
                        const Block* at = u->op == Op::Phi ? u->block->preds[k] : u->block;
                        if (!wide || in[at->id] || out->preds.size() != 1 || !dom(out, at)) return false;
                        after.push_back({u, k});
                    }
            Op op = c->op;
            bool bounded = false;
            if (op != Op::Eq && op != Op::Ne) {
                if (c->ops[0] != n) op = turned(op);
                Op runs = stays ? op : opposite(op);
                Span a = span_of(start), b = span_of(end);
                if (!a.known() || !b.known() || !by || std::abs(by) > 4096) return false;
                if (runs >= Op::Ult && runs <= Op::Uge) {
                    if (a.lo < 0 || b.lo < 0 || by < 0) return false;
                    op = Op(int(op) - int(Op::Ult) + int(Op::Slt)), runs = Op(int(runs) - int(Op::Ult) + int(Op::Slt));
                }
                if (by > 0 ? runs != Op::Slt && runs != Op::Sle : runs != Op::Sgt && runs != Op::Sge) return false;
                bool edge = runs == Op::Sle || runs == Op::Sge;
                i64 last = by > 0 ? max(a.hi, b.hi - !edge) + by : min(a.lo, b.lo + !edge) + by;
                if (!wide && (last > INT32_MAX || last < INT32_MIN)) return false;
                if (!wide && (b.hi - a.lo > INT32_MAX || a.hi - b.lo > INT32_MAX || last - b.lo > INT32_MAX || b.hi - last > INT32_MAX)) return false;
                if (constant && op == Op::Sle) op = Op::Slt, over = 1;
                else if (constant && op == Op::Sgt) op = Op::Sge, over = 1;
                bounded = true;
            }
            bool fixed = constant && start->op == Op::Const;
            f32 cost = (fixed ? 0 : 1) * block_freq(pre) + (after.empty() ? 0 : 1) * block_freq(out);
            if (block_freq(test) < 2 * cost) return false;
            auto make = [&](IRBuilder ib, Op o, Inst* x, Inst* y) { return ib.make(o, phi->ty, {x, y}); };
            auto number = [&](IRBuilder ib, i64 v) { return ib.constant(phi->ty, wide ? v : i64(i32(v))); };
            i64 shift = constant ? i64(u64(end->imm) + u64(over)) : 0;
            Inst* from = fixed ? number(IRBuilder(f_).before_terminator(pre), i64(u64(start->imm) - u64(shift)))
                : constant
                ? make(IRBuilder(f_).before_terminator(pre), Op::Add, start, number(IRBuilder(f_).before_terminator(pre), i64(0 - u64(shift))))
                : start->is_const(0) ? IRBuilder(f_).before_terminator(pre).make(Op::Neg, phi->ty, {end})
                                     : make(IRBuilder(f_).before_terminator(pre), Op::Sub, start, end);
            Inst* zero = number(IRBuilder(f_).before(c), 0);
            bounded_.erase(phi);
            set_operand(phi, 1 - back, from);
            set_operands(c, {n, zero});
            c->set_op(op);
            n->nsw = bounded;
            if (!after.empty()) {
                Inst* total = constant ? number(IRBuilder(f_).after_phis(out), shift) : end;
                Inst* was = f_.new_inst(Op::Add, phi->ty);
                was->ops.push_back(n), was->ops.push_back(total);
                out->insert_at(constant ? out->index_of(total) + 1 : out->count_leading(Op::Phi), was);
                for (auto [u, k] : after) set_operand(u, k, was);
            }
            return true;
        }
        return false;
    }

    void sink_to_exits() {
        if (f_.blocks.size() < 3 || !any_of(f_.blocks, [](const Block* b) { return b->loop_depth > 0; })) return;
        refresh_uses();
        struct Site {
            Inst* user;
            usize k;
            Block* home;
        };
        Vec<Site> cold;
        Vec<Pair<Block*, Inst*>> made;
        Vec<Pair<Block*, Inst*>> placed;
        for (Block* b : f_.blocks) {
            if (!b->loop_depth) continue;
            for (Inst* i : b->insts) {
                bool one = i->ops.size() == 1 || (i->ops.size() == 2 && i->ops[1]->op == Op::Const);
                if (i->dead || !one || i->ops[0]->op == Op::Const || !is_int_alu(i->op) || is_int_compare(i->op)) continue;
                cold.clear();
                bool ok = true;
                for (Inst* u : uses_[i->id])
                    for (usize k = 0; k < u->ops.size() && ok; ++k) {
                        if (u->ops[k] != i) continue;
                        Block* home = u->op == Op::Phi ? u->block->preds[k] : u->block;
                        if (home->loop_depth < b->loop_depth) cold.push_back({u, k, home});
                        else ok = i->op == Op::Add && i->ty == Ty::I64 && i->ops[1]->op == Op::Const && mem_user(u, i)
                                && i->ops[1]->imm >= -256 && i->ops[1]->imm < (i64{4096} << access_log2(u));
                    }
                if (!ok || cold.empty()) continue;
                made.clear();
                for (const Site& s : cold)
                    if (none_of(made, [&](const auto& m) { return m.first == s.home; })) {
                        Inst* c = f_.new_inst(i->op, i->ty);
                        c->imm = i->imm, c->mem = i->mem;
                        for (Inst* o : i->ops) c->ops.push_back(o);
                        made.push_back({s.home, c});
                    }
                if (made.size() > 4) continue;
                for (const Site& s : cold)
                    set_operand(s.user, s.k, find_if(made, [&](const auto& m) { return m.first == s.home; })->second);
                placed.insert(placed.end(), made.begin(), made.end());
            }
        }
        for (auto [home, c] : placed) {
            usize at = 0;
            while (at + 1 < home->insts.size() && (home->insts[at]->op == Op::Phi || !contains(home->insts[at]->ops, c))) ++at;
            home->insert_at(at, c);
        }
        if (placed.empty()) return;
        uses_fresh_ = false;
        eliminate_dead_code(f_);
        f_.cross_valid = false;
    }

    struct Reached {
        Vec<i32> seen;
        Vec<Block*> work;
        i32 round = 0;
        explicit Reached(const Function& f) : seen(f.blocks.size(), 0) {}
        bool from(Block* b, const Block* stop) {
            ++round, work.assign(1, b);
            for (usize n = 0; !work.empty(); ++n) {
                if (n == 64) return false;
                for (Block* t : take_back(work)->succs)
                    if (t != stop && t != b && seen[t->id] != round) seen[t->id] = round, work.push_back(t);
            }
            return true;
        }
        bool has(const Block* b) const { return seen[b->id] == round; }
    };
    void rebase_steps() {
        if (none_of(f_.blocks, [](const Block* b) { return b->loop_depth > 0; })) return;
        refresh_uses();
        bool edited = false;
        Vec<i32> at;
        const Block* placed = nullptr;
        Reached reached(f_);
        auto address_step = [&](const Inst* a, const Inst* p) {
            return a->op == Op::Add && a->ty == Ty::I64 && a->ops[0] == p && a->ops[1]->op == Op::Const
                && std::ranges::all_of(uses_[a->id], [&](const Inst* u) { return mem_user(u, a); });
        };
        for (Block* b : f_.blocks) {
            if (!b->loop_depth) continue;
            struct Edit {
                Inst *user, *x;
                i64 off;
            };
            Vec<Edit> edits;
            for (Inst* x : b->insts) {
                Inst* p = x->op == Op::Add && x->ty == Ty::I64 && x->ops[1]->op == Op::Const ? x->ops[0] : nullptr;
                if (x->dead || !p || p->op != Op::Phi || uses_[p->id].size() < 2 || address_step(x, p)
                    || none_of(uses_[x->id], [&](const Inst* u) { return u->op == Op::Phi; }))
                    continue;
                if (placed != b) {
                    if (at.empty()) at.assign(usize(f_.next_id), 0);
                    placed = b;
                    for (usize k = 0; k < b->insts.size(); ++k) at[b->insts[k]->id] = i32(k);
                }
                i64 c = x->ops[1]->imm, off = 0;
                usize first = edits.size();
                bool ok = reached.from(b, p->block);
                auto past = [&](const Block* q) { return reached.has(q); };
                for (Inst* u : uses_[p->id]) {
                    if (u == x) continue;
                    if (u->op == Op::Phi) {
                        for (usize k = 0; k < u->ops.size(); ++k)
                            if (u->ops[k] == p) ok = ok && u->block->preds[k] != b && !past(u->block->preds[k]);
                    } else if (address_step(u, p)) {
                        bool fits = !__builtin_sub_overflow(u->ops[1]->imm, c, &off) && off >= -256 && off < 4096;
                        for (Inst* m : uses_[u->id])
                            if (m->block != b) ok = ok && !past(m->block);
                            else if (at[m->id] > at[x->id]) ok = ok && fits, edits.push_back({m, x, off});
                    } else if (u->block != b) {
                        ok = ok && !past(u->block);
                    } else if (at[u->id] > at[x->id]) {
                        ok = ok && mem_user(u, p) && c >= -256 && c <= 256;
                        edits.push_back({u, x, -c});
                    }
                }
                if (!ok) edits.resize(first);
            }
            for (const Edit& e : edits) {
                IRBuilder ib = IRBuilder(f_).before(e.user);
                Inst* a = e.x;
                if (e.off) {
                    Inst* k = ib.constant(Ty::I64, e.off);
                    a = ib.make(Op::Add, Ty::I64, {e.x, k});
                }
                set_operand(e.user, 0, a);
            }
            edited |= !edits.empty();
        }
        if (edited) eliminate_dead_code(f_), uses_fresh_ = false;
    }
    void sink_steps() {
        constexpr usize reach = 12;
        refresh_uses();
        for (Block* b : f_.blocks) {
            Vec<Inst*>& v = b->insts;
            bool moved = false;
            for (usize k = 0; k + 2 < v.size(); ++k) {
                Inst* i = v[k];
                if (i->dead || i->op != Op::Add || i->ty != Ty::I64 || i->ops[1]->op != Op::Const || !i->ops[1]->imm || i->ops[1]->imm < -256
                    || i->ops[1]->imm > 255 || std::ranges::all_of(uses_[i->id], [&](const Inst* u) { return mem_user(u, i); }))
                    continue;
                usize q = k + 1;
                while (q < v.size() && q - k < reach && !contains(v[q]->ops, i)) ++q;
                if (q == k + 1 || q >= v.size() || !contains(v[q]->ops, i) || !mem_user(v[q], i)) continue;
                std::rotate(v.begin() + i64(k), v.begin() + i64(k) + 1, v.begin() + i64(q));
                moved = true, --k;
            }
            if (moved) b->edit_insts([](Vec<Inst*>&) {}), uses_fresh_ = false;
        }
    }
    void sink_compared_extensions() {
        refresh_uses();
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* e = b->insts[k];
                if (e->dead || usize(e->id) + 1 >= uses_.start.size() || e->op < Op::SExt8 || extend_of(e) < 0 || (e->ty != Ty::I32 && e->ty != Ty::I64)) continue;
                Inst* c = nullptr;
                Vec<Pair<Block*, Inst*>> homes;
                bool ok = uses_[e->id].size() > 1 && uses_[e->id].size() < 6;
                auto home = [](const Inst* u, usize n) { return u->op == Op::Phi ? u->block->preds[n] : u->block; };
                for (Inst* u : uses_[e->id]) {
                    if (u->block == b && is_int_compare(u->op) && !c && u->ops[u->ops[0] == e]->op != Op::Const && u->ops[0] != u->ops[1]) {
                        c = u;
                        continue;
                    }
                    for (usize n = 0; ok && n < u->ops.size(); ++n) {
                        if (u->ops[n] != e) continue;
                        Block* h = home(u, n);
                        ok = h != b && dom(b, h) && h->loop_depth <= b->loop_depth;
                        if (ok && none_of(homes, [&](const auto& x) { return x.first == h; })) homes.push_back({h, nullptr});
                    }
                }
                if (!ok || !c || homes.size() > 3 || uses_[c->id].size() != 1 || uses_[c->id][0]->op != Op::CondBr) continue;
                auto clone = [&](Block* to, usize at) {
                    Inst* n = f_.new_inst(e->op, e->ty);
                    n->ops.push_back(e->ops[0]);
                    to->insert_at(at, n);
                    return n;
                };
                for (auto& [h, n] : homes) n = clone(h, h->count_leading(Op::Phi));
                for (Inst* u : uses_[e->id])
                    for (usize n = 0; n < u->ops.size(); ++n)
                        if (u != c && u->ops[n] == e)
                            for (auto& [h, x] : homes)
                                if (h == home(u, n)) set_operand(u, n, x);
                set_operand(c, c->ops[1] == e, clone(b, b->index_of(c)));
                b->erase_at(k--);
                uses_fresh_ = false;
            }
    }
    static bool before(const Block* b, const Inst* i, usize k) {
        for (usize n = 0; n < k; ++n)
            if (b->insts[n] == i) return true;
        return false;
    }
    void simplify_steps() {
        bool any = false;
        for (Inst* i : insts_of(f_)) {
            if (i->dead || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
            if (i->op == Op::Sub && i->ops[0]->is_const(0)) set_form(i, Op::Neg, {i->ops[1]}), uses_fresh_ = false;
            any |= i->op == Op::Select || (i->op == Op::Add && (i->ops[0]->op == Op::Phi || i->ops[0]->op == Op::Add));
        }
        if (!any) return;
        refresh_uses();
        Reached reached(f_);
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (i->dead || usize(i->id) + 1 >= uses_.start.size()) continue;
                if (i->op == Op::Select) {
                    Inst* c = i->ops[0];
                    const Inst* n = i->ops[1];
                    if (n->op == Op::Neg && n->ops[0] == i->ops[2] && c->op == Op::Sgt && c->ops[0] == n && c->ops[1]->is_const(0)
                        && uses_[c->id].size() == 1 && uses_[n->id].size() == 2) {
                        set_operand(c, 0, i->ops[2]);
                        c->set_op(Op::Slt), uses_fresh_ = false;
                    }
                    continue;
                }
                Inst* p = i->op == Op::Add && i->ops[1]->op == Op::Const ? i->ops[0] : nullptr;
                if (p && p->op == Op::Add && p->ty == i->ty && p->ops[1]->op != Op::Const && uses_[p->id].size() == 1) {
                    Inst* sum = nullptr;
                    usize side = 0;
                    for (usize n = 0; n < 2 && !sum; ++n)
                        if (usize(p->ops[n]->id) + 1 < uses_.start.size() && uses_[p->ops[n]->id].size() <= 64)
                            for (Inst* u : uses_[p->ops[n]->id])
                                if (u->op == Op::Add && u->ty == i->ty && u->ops[0] == p->ops[n] && u->ops[1]->op == Op::Const && u->ops[1]->imm == i->ops[1]->imm
                                    && u->block && !uses_[u->id].empty() && none_of(uses_[u->id], [&](const Inst* m) { return mem_user(m, u); })
                                    && (u->block == b ? before(b, u, k) : dom(u->block, b)))
                                    sum = u, side = n;
                    if (sum) {
                        set_operands(i, {p->ops[1 - side], sum}), uses_fresh_ = false;
                        i->nsw = false;
                        continue;
                    }
                }
                if (!p || p->op != Op::Phi || uses_[p->id].size() < 2 || uses_[p->id].size() > 4) continue;
                Inst* x = nullptr;
                for (Inst* u : uses_[p->id])
                    if (u != i && u->op == Op::Add) x = u;
                i64 step = 0;
                if (!x || x->op != Op::Add || x->ty != i->ty || x->ops[0] != p || x->ops[1]->op != Op::Const || x->block == b
                    || !x->block || uses_[x->id].size() < 2 || !dom(x->block, b)
                    || __builtin_sub_overflow(i->ops[1]->imm, x->ops[1]->imm, &step) || (!add_imm_ok(step) && !add_imm_ok(-step)))
                    continue;
                if (uses_[p->id].size() > 2) {
                    if (!reached.from(x->block, p->block)) continue;
                    auto past = [&](const Block* q) { return q == x->block || reached.has(q); };
                    if (!std::ranges::all_of(uses_[p->id], [&](const Inst* u) {
                            if (u == x || u == i) return true;
                            if (u->op != Op::Phi) return !past(u->block);
                            for (usize n = 0; n < u->ops.size(); ++n)
                                if (u->ops[n] == p && past(u->block->preds[n])) return false;
                            return true;
                        }))
                        continue;
                }
                Inst* s = IRBuilder(f_).at_index(b, k++).constant(i->ty, step);
                set_operands(i, {x, s}), uses_fresh_ = false;
                i->nsw = false;
            }
    }
    void place_constants() {
        auto wanted = [](const Inst* c) {
            return c->op == Op::Const || c->op == Op::FConst || c->op == Op::GlobalAddr || c->op == Op::StrAddr;
        };
        if (f_.blocks.size() < 2) return;
        refresh_uses();
        usize nb = f_.blocks.size();
        struct Node {
            f32 below = 0;
            bool direct = false, on = false;
            i32 depth = 0, first = INT32_MAX;
            Inst* rep = nullptr;
        };
        Vec<Node> node(nb);
        Vec<Block*> work(1, f_.blocks[0]);
        while (!work.empty()) {
            Block* x = take_back(work);
            for (Block* c : x->dom_children()) node[c->id].depth = node[x->id].depth + 1, work.push_back(c);
        }
        Vec<i32> at(usize(f_.next_id), 0);
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) at[b->insts[k]->id] = i32(k);
        struct New {
            Block* b;
            i32 at;
            Inst* c;
        };
        Vec<New> made;
        Vec<Block*> path;
        Vec<Pair<Inst*, usize>> sites;
        Vec<Inst*> cs;
        for (Inst* c : insts_of(f_))
            if (wanted(c) && !c->dead) cs.push_back(c);
        for (Inst* c : cs) {
            sites.clear(), path.clear();
            const Inst* last = nullptr;
            for (Inst* u : uses_[c->id]) {
                if (u == last || (c->op == Op::Const && imm_use(u, c))
                    || (c->op == Op::FConst && c->fimm == 0 && is_fcompare(u->op) && u->ops[1] == c && u->ops[0] != c))
                    continue;
                last = u;
                for (usize k = 0; k < u->ops.size(); ++k)
                    if (u->ops[k] == c) sites.push_back({u, k});
            }
            if (sites.empty()) continue;
            auto home = [](const Pair<Inst*, usize>& s) {
                return s.first->op == Op::Phi ? s.first->block->preds[s.second] : s.first->block;
            };
            Block* top = home(sites[0]);
            for (const auto& s : sites)
                for (Block* b = home(s); b != top;) {
                    if (node[b->id].depth >= node[top->id].depth) b = b->idom;
                    else top = top->idom;
                }
            while (top->idom && top->loop_depth > 0) top = top->idom;
            for (const auto& s : sites) {
                Block* b = home(s);
                node[b->id].direct = true;
                if (s.first->op != Op::Phi) node[b->id].first = std::min(node[b->id].first, at[s.first->id]);
                for (; !node[b->id].on; b = b->idom) {
                    node[b->id].on = true, path.push_back(b);
                    if (b == top) break;
                }
            }
            stable_sort(path, [&](const Block* x, const Block* y) {
                return node[x->id].depth > node[y->id].depth;
            });
            for (Block* b : path) {
                Node& n = node[b->id];
                if (n.direct || freq_of(f_, b).freq < n.below * 0.99f)
                    n.direct = true, n.below = freq_of(f_, b).freq;
                if (b != top) node[b->idom->id].below += n.below;
            }
            for (usize k = path.size(); k-- > 0;) {
                Block* b = path[k];
                Node& n = node[b->id];
                n.rep = b != top ? node[b->idom->id].rep : nullptr;
                if (n.rep || !n.direct) continue;
                Inst* d = f_.new_inst(c->op, c->ty);
                d->imm = c->imm, d->mem = c->mem;
                n.rep = d;
                usize p = std::min(b->insts.size() - 1, usize(n.first));
                while (p > 0 && b->insts[p - 1]->op == b->insts[p]->op
                       && (b->insts[p]->op == Op::Load || b->insts[p]->op == Op::Store))
                    --p;
                made.push_back({b, i32(p), d});
            }
            for (const auto& s : sites) set_operand(s.first, s.second, node[home(s)->id].rep);
            for (Block* b : path) node[b->id] = {0, false, false, node[b->id].depth, INT32_MAX, nullptr};
        }
        if (made.empty()) return;
        stable_sort(made, [](const New& x, const New& y) {
            return x.b->id != y.b->id ? x.b->id < y.b->id : x.at > y.at;
        });
        for (const New& n : made) n.b->insert_at(usize(n.at), n.c);
        eliminate_dead_code(f_);
        f_.cross_valid = false;
    }

    static int derived_arm(const Inst* s) {
        u64 x = u64(s->ops[1]->imm), y = u64(s->ops[2]->imm);
        if (s->ops[1]->op != Op::Const || s->ops[2]->op != Op::Const) return 0;
        return x == y + 1 ? 1 : y == x + 1 || y == ~x || y == 0 - x ? 2 : 0;
    }
    static bool compare_imm_ok(i64 v) { return v != INT64_MIN && (add_imm_ok(v) || add_imm_ok(-v)); }
    static i64 compare_bound(Op op, i64 v, bool wide) {
        if (compare_imm_ok(v)) return v;
        i64 top = wide ? INT64_MAX : INT32_MAX, bottom = wide ? INT64_MIN : INT32_MIN;
        if ((op == Op::Sgt || op == Op::Sle) && v != top) ++v;
        else if ((op == Op::Ugt || op == Op::Ule) && v != -1) ++v;
        else if ((op == Op::Sge || op == Op::Slt) && v != bottom) --v;
        else if ((op == Op::Uge || op == Op::Ult) && v != 0) --v;
        return v;
    }
    bool far_offset(const Inst* a, i64 off) const {
        auto users = uses_[a->id];
        return a->ty == Ty::I64 && off >= 4096 && !users.empty() && std::ranges::all_of(users, [&](const Inst* u) {
            if (!mem_user(u, a)) return false;
            u32 log2 = access_log2(u);
            return !(off & ((i64{1} << log2) - 1)) && (off >> log2) < 4096;
        });
    }
    bool imm_use(const Inst* u, const Inst* c) const {
        i64 v = c->imm;
        switch (u->op) {
            case Op::Phi:
            case Op::Call:
            case Op::Ret: return true;
            case Op::Ovf: return u->ops[1] == c && u->ops[0] != c && v != INT64_MIN && (add_imm_ok(v) || add_imm_ok(-v));
            case Op::Add:
                if (u->ops[1] == c && u->ops[0] != c && far_offset(u, v)) return true;
                [[fallthrough]];
            case Op::Sub:
                return (u->ops[1] == c || u->op == Op::Add) && v != INT64_MIN
                    && (add_imm_ok(v) || add_imm_ok(-v));
            case Op::And:
            case Op::Or:
            case Op::Xor: return bitmask_imm(u64(v), sf_of(u->ty)) >= 0 || v == 0;
            case Op::Mul: return u->ops[1] == c && adds_shifted(u);
            case Op::Shl:
            case Op::Shr:
            case Op::Sar:
            case Op::Rotl: return u->ops[1] == c && u->ops[0] != c;
            case Op::Store: return u->ops[1] == c && v == 0;
            case Op::Syscall: return in_place_asm(u) && v == 0;
            case Op::Splat: return splat_movi(u, 0) != 0;
            case Op::Select: {
                if (u->ops[0] == c || v == 0) return u->ops[0] != c;
                const Inst* o = u->ops[1 + (u->ops[1] == c)];
                if (o->op == Op::Const && o != c && o->imm)
                    if (int other = derived_arm(u); other && u->ops[usize(other)] == c) return true;
                return (v == 1 || v == -1) && (o->op != Op::Const || o->imm == 0);
            }
            default:
                if (!is_int_compare(u->op) || u->ops[0] == u->ops[1]) return false;
                if (compare_imm_ok(v)) return true;
                return u->ops[1] == c && compare_imm_ok(compare_bound(u->op, sf_of(c->ty) ? v : i64(i32(v)), sf_of(c->ty)));
        }
    }
    bool tls_global(const Inst* g) const { return g->op == Op::GlobalAddr && g->imm >= 0 && mod_.globals[g->imm].tls; }
    static bool cond_reader(const Inst* u, const Inst* i) {
        return u->op == Op::CondBr || (u->op == Op::Select && u->ops[0] == i && u->ops[1] != i && u->ops[2] != i);
    }
    static bool mem_user(const Inst* u, const Inst* a) {
        return (u->op == Op::Load || (u->op == Op::Store && u->ops[1] != a) || (plain_access(u) && (u->ops.size() == 1 || u->ops[1] != a)))
            && u->ops[0] == a;
    }
    static bool plain_access(const Inst* u) {
        return (is_asm(u, AsmOp::AtomicLoad) || is_asm(u, AsmOp::AtomicStore)) && (asm_arg(u) & asm_plain_access);
    }
    static u32 access_log2(const Inst* u) {
        if (u->op == Op::Syscall) return u32(std::countr_zero(u64(asm_arg(u) & 15)));
        Ty mem = u->mem != Ty::None ? u->mem : u->op == Op::Load ? u->ty : u->ops[1]->ty;
        return log2_size(mem);
    }
    static bool carry_test(const Inst* c) {
        auto sum = [](const Inst* x, const Inst* y) { return x->op == Op::Add && (x->ops[0] == y || x->ops[1] == y); };
        return (c->op == Op::Ult && sum(c->ops[0], c->ops[1])) || (c->op == Op::Ugt && sum(c->ops[1], c->ops[0]));
    }
    static bool compared_between(const Inst* c, const Inst* u) {
        const Vec<Inst*>& v = c->block->insts;
        for (usize k = usize(c->block->index_of(c)) + 1; k < v.size() && v[k] != u; ++k)
            if (!v[k]->dead && is_compare(v[k]->op)) return true;
        return false;
    }
    static bool steps(const Inst* v) {
        return v->op == Op::Neg || v->op == Op::Not || (v->op == Op::Add && v->ops[1]->is_const(1));
    }
    bool scales_operand(const Inst* s, const Block* b) const {
        if (s->op != Op::Shl || s->block != b || uses_[s->id].size() != 1 || skip_[s->id] != Fold::None || u64(s->ops[1]->imm) > 4) return false;
        const Inst* u = uses_[s->id][0];
        if (skip_[u->id] != Fold::None && skip_[u->id] != Fold::Fused) return false;
        return u->ops.size() == 2 && u->ops[0]->ty == s->ty && u->ops[0] != u->ops[1] && u->ops[u->ops[0] == s]->op != Op::Const
            && (u->op == Op::Add || (u->op == Op::Sub && u->ops[1] == s) || (is_int_compare(u->op) && !ccmp_[u->id]));
    }
    bool counted_by(const Inst* u, const Inst* i, const Block* b) const {
        const Inst* c = i;
        if (u->op == Op::ZExt && u->ty == Ty::I64 && uses_[u->id].size() == 1) i = u, u = uses_[u->id][0];
        return u->op == Op::Add && u->block == b && u->ops[0] != u->ops[1] && skip_[u->ops[u->ops[0] == i]->id] != Fold::Fused
            && !(carry_test(c) && compared_between(c, u));
    }
    void analyze() {
        usize n = usize(f_.next_id);
        skip_.assign(n, Fold::None);
        ccmp_.assign(n, false);
        post_.assign(n, false);
        chain_.assign(n, false);
        insert_of_.assign(n, 0);
        inserts_.assign(1, {});
        uses_.build(f_);
        alloca_off_.assign(n, 0);
        auto indexed = [&](const Inst* a) {
            return optimized_ && any_of(uses_[a->id], [&](const Inst* u) {
                return u->op == Op::Add && u->ty == Ty::I64 && u->ops[0] == a && u->ops[1] != a && u->ops[1]->op != Op::Const;
            });
        };
        auto made_in_place = [&](const Inst* i) {
            return (i->op == Op::Alloca && !indexed(i)) || !i->block
                || (!optimized_ && (i->op == Op::Const || i->op == Op::FConst || i->op == Op::GlobalAddr || i->op == Op::StrAddr));
        };
        auto fold_reader = [&](Inst* i, Fold k) {
            skip_[i->id] = k;
            for (const Inst* o : i->ops)
                if (o->block && o->block != i->block) f_.cross_valid = false;
            for (const Inst* u : uses_[i->id])
                if (u->block != i->block) f_.cross_valid = false;
        };
        bool floats = false;
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (i->dead) continue;
                if (is_vec_ty(i->ty)) slot_ = 16;
                floats |= is_fp(i->ty);
                auto users = uses_[i->id];
                for (Inst* o : i->ops)
                    if (made_in_place(o)) skip_[o->id] = Fold::Remat;
                if (made_in_place(i)
                    || (i->op == Op::Const && std::ranges::all_of(users, [&](Inst* u) { return imm_use(u, i); }))
                    || (i->op == Op::FConst && i->fimm == 0 && std::ranges::all_of(users, [&](Inst* u) {
                           return is_fcompare(u->op) && u->ops[1] == i && u->ops[0] != i;
                       })))
                    skip_[i->id] = Fold::Remat;
                else if ((is_compare(i->op) || i->op == Op::Ovf) && !is_vec_ty(i->ty) && !users.empty() && std::ranges::all_of(users, [&](Inst* u) {
                             return u->block == b
                                 && (cond_reader(u, i)
                                     || (users.size() == 1 && counted_by(u, i, b)));
                         })) {
                    if (users[0]->op == Op::ZExt) fold_reader(users[0], Fold::Fused);
                    fold_reader(i, Fold::Fused);
                }
            }
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                auto users = uses_[i->id];
                if (i->dead || skip_[i->id] != Fold::None || !chain(i) || users.empty() || (users.size() == 1 && chain(users[0])))
                    continue;
                bool read = std::ranges::all_of(users, [&](Inst* u) { return u->block == b && cond_reader(u, i); });
                Inst* u = users[0];
                if (read || (users.size() == 1 && skip_[u->id] == Fold::Fused && (u->op == Op::Eq || u->op == Op::Ne) && u->ops[0] == i
                             && u->ops[1]->is_const(0)))
                    mark_chain(i);
                else
                    mark_chain(i), skip_[i->id] = Fold::None, chain_[i->id] = true;
            }
        auto sole_use = [&](const Inst* v, const Block* b) {
            return v->block == b && uses_[v->id].size() == 1 && skip_[v->id] == Fold::None;
        };
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (i->dead || i->op != Op::Add || i->ty != Ty::I64) continue;
                auto users = uses_[i->id];
                Inst* base = i->ops[0];
                Inst* x = i->ops[1];
                bool anywhere = optimized_;
                if (anywhere) f_.cross_valid = false;
                if (users.empty() || !std::ranges::all_of(users, [&](Inst* u) { return (u->block == b || anywhere) && mem_user(u, i); })
                    || base == x || (skip_[base->id] != Fold::None && base->op != Op::Alloca))
                    continue;
                if (x->op == Op::Const) {
                    i64 k = x->imm;
                    if (skip_[x->id] == Fold::Remat
                        && std::ranges::all_of(users, [&](Inst* u) { return k >= -256 && k < (i64{4096} << access_log2(u)); }))
                        fold_reader(i, Fold::Address);
                    continue;
                }
                auto scales = [&](const Inst* s) {
                    return s->op == Op::Shl && s->ops[1]->op == Op::Const && s->ops[0] != s && std::ranges::all_of(uses_[s->id], [&](const Inst* a) {
                        return a->op == Op::Add && a->ty == Ty::I64 && a->ops[1] == s && a->ops[0] != s && !uses_[a->id].empty()
                            && skip_[a->ops[0]->id] == Fold::None
                            && std::ranges::all_of(uses_[a->id], [&](Inst* u) { return mem_user(u, a) && i64(access_log2(u)) == s->ops[1]->imm; });
                    });
                };
                if ((skip_[x->id] != Fold::None && !(skip_[x->id] == Fold::Index && scales(x))) || (base->op == Op::Alloca && skip_[base->id] != Fold::None)) continue;
                Inst* scaled = scales(x) && (anywhere || sole_use(x, b)) ? x : nullptr;
                Inst* index = scaled ? x->ops[0] : x;
                bool extended = (index->op == Op::SExt || index->op == Op::ZExt) && uses_[index->id].size() == 1
                    && skip_[index->id] == Fold::None && (anywhere || index->block == b);
                fold_reader(i, Fold::Address);
                if (scaled) fold_reader(scaled, Fold::Index);
                if (extended) fold_reader(index, Fold::Index);
            }
        for (Block* b : f_.blocks)
            for (Inst* g : b->insts) {
                if (g->dead || g->op != Op::GlobalAddr || g->imm < 0 || tls_global(g)
                    || skip_[g->id] != Fold::None || uses_[g->id].size() != 1)
                    continue;
                Inst* u = uses_[g->id][0];
                if (u->block == b && (mem_user(u, g) || (skip_[u->id] == Fold::Address && u->ops[0] == g && u->ops[1]->op == Op::Const)))
                    skip_[g->id] = Fold::Page;
            }
        page_only_.assign(n, false);
        if (optimized_)
            for (Inst* g : insts_of(f_))
                if (g->op == Op::GlobalAddr && !g->dead && g->imm >= 0 && !tls_global(g) && skip_[g->id] == Fold::None && !uses_[g->id].empty())
                    page_only_[g->id] = std::ranges::all_of(uses_[g->id], [&](const Inst* u) {
                        return mem_user(u, g) && access_bytes(u) <= mod_.globals[g->imm].align;
                    });
        if (optimized_)
            for (Inst* g : insts_of(f_))
                if (g->op == Op::GlobalAddr && !g->dead && g->imm >= 0 && !tls_global(g) && skip_[g->id] == Fold::None && !uses_[g->id].empty()
                    && std::ranges::all_of(uses_[g->id], [&](const Inst* u) { return literal_load(u, g); }))
                    skip_[g->id] = Fold::Remat, page_only_[g->id] = false;
        auto value_reader = [&](const Inst* u, const Inst* t) {
            return is_int_compare(u->op) || (u->op >= Op::Add && u->op <= Op::MulHU) || u->op == Op::SIToF || u->op == Op::UIToF
                || (u->op == Op::Select && !is_fp(u->ty) && u->ops[0] != t);
        };
        auto low_reader = [&](const Inst* u, const Inst* t) {
            if (u->op == Op::Store) return u->ops[1] == t && u->ops[0] != t && u->mem != Ty::None && !is_fp(u->mem) && ty_size(u->mem) <= 4;
            if (is_int_compare(u->op)) return true;
            if (u->op == Op::SExt || u->op == Op::SExt8 || u->op == Op::SExt16 || u->op == Op::ZExt8 || u->op == Op::ZExt16
                || u->op == Op::SIToF || u->op == Op::UIToF)
                return true;
            return u->ty == Ty::I32 && ((u->op >= Op::Add && u->op <= Op::Shr) || u->op == Op::Rotl || u->op == Op::Bswap || u->op == Op::Clz
                                     || u->op == Op::Ctz || u->op == Op::Neg || u->op == Op::Not || (u->op == Op::Select && u->ops[0] != t));
        };
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                auto users = uses_[i->id];
                bool low = i->op == Op::Trunc && i->ty == Ty::I32, wide = i->op == Op::ZExt && i->ty == Ty::I64 && i->ops[0]->ty == Ty::I32;
                if (i->dead || (!low && !wide) || skip_[i->id] != Fold::None || users.empty() || skip_[i->ops[0]->id] != Fold::None) continue;
                bool anywhere = optimized_ && i->ops[0]->op != Op::Phi;
                if (std::ranges::all_of(users, [&](const Inst* u) { return (u->block == b || anywhere) && (low ? low_reader(u, i) : value_reader(u, i)); }))
                    fold_reader(i, Fold::Low);
            }
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (i->dead || i->op != Op::Select || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
                Inst* x = i->ops[1];
                Inst* y = i->ops[2];
                auto arm = [&](const Inst* v) {
                    return (v->op == Op::Add || v->op == Op::Sub) && v->ty == i->ty && v != i->ops[0] && sole_use(v, b)
                        && std::ranges::all_of(v->ops, [&](const Inst* o) { return skip_[o->id] == Fold::None || skip_[o->id] == Fold::Remat; });
                };
                if (x != y && arm(x) && arm(y) && x->op != y->op && x->ops[0] == y->ops[0] && x->ops[1] == y->ops[1])
                    fold_reader(x, Fold::Operand), fold_reader(y, Fold::Operand);
                else if (x != y)
                    for (Inst* v : {y, x})
                        if (steps(v) && v->ty == i->ty && v != i->ops[0] && sole_use(v, b) && (v->ops.size() == 1 || skip_[v->ops[1]->id] == Fold::Remat)
                            && skip_[v->ops[0]->id] == Fold::None) {
                            fold_reader(v, Fold::Operand);
                            break;
                        }
            }
        auto plain = [&](const Inst* o) { return skip_[o->id] == Fold::None || skip_[o->id] == Fold::Remat || (skip_[o->id] == Fold::Low && skip_[o->ops[0]->id] != Fold::Operand); };
        if (optimized_)
            for (Block* b : f_.blocks)
                for (Inst* i : b->insts) {
                    if ((i->op == Op::ZExt16 || i->op == Op::SExt16) && !i->dead && skip_[i->id] == Fold::None) {
                        auto own = [&](const Inst* v) { return v->ty == Ty::I32 && sole_use(v, b); };
                        auto by8 = [](const Inst* v) { return v->ops[1]->is_const() && (v->ops[1]->imm & 31) == 8; };
                        Inst* o = i->ops[0];
                        if (o->op != Op::Or || !own(o) || chain_[o->id]) continue;
                        Inst* p = o->ops[o->ops[0]->op != Op::Shl];
                        Inst* q = o->ops[o->ops[0] == p];
                        if (p->op != Op::Shl || (q->op != Op::Shr && q->op != Op::Sar) || !own(p) || !own(q) || !by8(p) || !by8(q)
                            || p->ops[0] != q->ops[0] || !plain(p->ops[0]) || maybe_set(p->ops[0]) > 0xFFFF)
                            continue;
                        for (Inst* v : {o, p, q}) fold_reader(v, Fold::Operand);
                        Insert n;
                        n.base = p->ops[0], n.swap16 = true;
                        insert_of_[i->id] = u32(inserts_.size()), inserts_.push_back(n);
                        continue;
                    }
                    bool merges = i->op == Op::Or || i->op == Op::Add || i->op == Op::Xor;
                    if (i->dead || !merges || skip_[i->id] != Fold::None || chain_[i->id] || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
                    Vec<Inst*> folds;
                    Insert n;
                    if (!merge_bits(i, [&](const Inst* v) { return v->ty == i->ty && sole_use(v, b); }, plain, n, folds)) continue;
                    for (Inst* v : folds) fold_reader(v, Fold::Operand);
                    insert_of_[i->id] = u32(inserts_.size()), inserts_.push_back(n);
                }
        if (optimized_)
            for (Block* b : f_.blocks)
                for (Inst* i : b->insts) {
                    auto users = uses_[i->id];
                    if (i->dead || i->op != Op::Shl || i->ty != Ty::I64 || skip_[i->id] != Fold::None || users.size() < 2 || users.size() > 8
                        || i->ops[1]->op != Op::Const || u64(i->ops[1]->imm) - 1 > 3 || !plain(i->ops[0]))
                        continue;
                    i64 k = i->ops[1]->imm;
                    if (!std::ranges::all_of(users, [&](Inst* u) {
                            if (u->ty != Ty::I64 || u->ops.size() != 2 || u->ops[0] == u->ops[1] || insert_of_[u->id]) return false;
                            const Inst* o = u->ops[u->ops[0] == i];
                            if (u->op == Op::Add && skip_[u->id] == Fold::Address)
                                return u->ops[1] == i && skip_[o->id] == Fold::None
                                    && std::ranges::all_of(uses_[u->id], [&](Inst* m) { return mem_user(m, u) && i64(access_log2(m)) == k; });
                            return (u->op == Op::Add || (u->op == Op::Sub && u->ops[1] == i)) && skip_[u->id] == Fold::None && plain(o)
                                && o->op != Op::Const;
                        }))
                        continue;
                    fold_reader(i, Fold::Operand);
                }
        auto fold_scaled = [&](const Inst* i, const Block* b) {
            Inst* x = i->ops[0];
            if (i->op == Op::Shl && u64(i->ops[1]->imm) <= 4 && extend_of(x) >= 0 && sole_use(x, b) && plain(x->ops[0]))
                fold_reader(x, Fold::Operand);
        };
        const bool vectors = slot_ == 16;
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (!vectors || !optimized_) break;
                if (i->dead || i->op != Op::FAdd || i->ty != Ty::F64 || !adds_lanes(i)) continue;
                Inst* high = i->ops[!i->ops[1]->imm ? 0 : 1];
                if (sole_use(high, b) && skip_[high->ops[0]->id] == Fold::None) fold_reader(high, Fold::Operand);
            }
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (!vectors) break;
                auto users = uses_[i->id];
                if (i->dead || !optimized_ || skip_[i->id] != Fold::None || users.empty()) continue;
                bool lane = i->ops.size() == 1 && is_vec_ty(i->ops[0]->ty)
                    && ((i->op == Op::VLane && !i->imm)
                        || (i->op == Op::VToInt && (i->imm == i64(VToIntKind::LowF64) || i->imm == i64(VToIntKind::LowF32))));
                if (lane && skip_[i->ops[0]->id] == Fold::None && std::ranges::all_of(users, [&](const Inst* u) {
                        return u->block == b && is_fp(u->ty) && skip_[u->id] == Fold::None
                            && ((u->op >= Op::FAdd && u->op <= Op::FDiv) || u->op == Op::FSqrt || u->op == Op::FExt);
                    }))
                    fold_reader(i, Fold::Low);
                bool splat = i->op == Op::Splat && !i->imm && is_fp(i->ops[0]->ty) && skip_[i->ops[0]->id] == Fold::None
                    && (i->ty == Ty::V2F64 || (i->ty == Ty::V128 && i->mem == Ty::F32));
                if (i->op == Op::Splat && !i->imm && users.size() == 1 && users[0]->block == b && inserts_lane(users[0], i)
                    && skip_[i->ops[0]->id] == Fold::None) {
                    fold_reader(i, Fold::Operand);
                    continue;
                }
                if (splat && std::ranges::all_of(users, [&](const Inst* u) {
                        return u->block == b && u->op == Op::FMul && u->ty == i->ty && u->ops[0] != u->ops[1]
                            && skip_[u->ops[u->ops[0] == i]->id] == Fold::None;
                    }))
                    fold_reader(i, Fold::Operand);
            }
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts)
                if (!vectors) break;
                else if (!i->dead) fold_vector_extends(i, [&](Inst* e) { fold_reader(e, Fold::Operand); });
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts)
                if (!vectors) break;
                else if (!i->dead && i->ty == Ty::V128 && (i->op == Op::VOp || i->op == Op::VSad) && sole_use(i, b)) {
                    Inst* u = uses_[i->id][0];
                    if (folds_in_add(u, i) && (!is_even_mul(i) || long_operands(i)) && skip_[u->ops[u->ops[0] == i]->id] == Fold::None) fold_reader(i, Fold::Operand);
                }
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (i->dead || skip_[i->id] != Fold::None || chain_[i->id] || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
                if (i->op == Op::Neg && sole_use(i, b) && plain(i->ops[0]))
                    if (const Inst* u = uses_[i->id][0]; u->op == Op::Rotl && u->ops[1] == i && u->ops[0] != i) {
                        fold_reader(i, Fold::Operand);
                        continue;
                    }
                bool ror = i->op == Op::Rotl && i->ops[1]->op == Op::Const;
                bool shift = ror || ((i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) && i->ops[1]->op == Op::Const);
                bool ext = extend_of(i) >= 0 && (i->ty == Ty::I64 || (i->op != Op::SExt && i->op != Op::ZExt));
                if ((i->op != Op::Mul && i->op != Op::And && i->op != Op::Not && !shift && !ext) || !sole_use(i, b)
                    || (i->ops.size() == 2 && i->ops[0] == i->ops[1]))
                    continue;
                Inst* u = uses_[i->id][0];
                Inst* t = u;
                if (u->op == Op::Trunc && skip_[u->id] == Fold::Low && uses_[u->id].size() == 1) t = uses_[u->id][0];
                if (skip_[t->id] == Fold::None && bitfield(t, i) && !(extend_of(i) >= 0 && scales_operand(t, b)) && plain(i->ops[i->op == Op::And && i->ops[0]->op == Op::Const])) {
                    fold_reader(i, Fold::Operand);
                    continue;
                }
                if (i->op != Op::Mul && i->op != Op::And && !plain(i->ops[0])) continue;
                if (adds_shifted(i) || (adds_shifted(u) && i->op == Op::SExt)) continue;
                if (i->op == Op::And) {
                    Inst* z = i->ops[i->ops[0]->is_const(1)];
                    bool neg = (u->op == Op::Neg && skip_[u->id] == Fold::None) || (u->op == Op::Sub && u->ops[0]->is_const(0) && u->ops[1] == i);
                    bool bit = neg && (i->ops[0]->is_const(1) || i->ops[1]->is_const(1))
                        && (plain(z) || (skip_[z->id] == Fold::Operand && (z->op == Op::Shr || z->op == Op::Sar)));
                    if (bit || ((u->op == Op::Eq || u->op == Op::Ne) && u->ops[0] == i && u->ops[1]->is_const(0) && !ccmp_[u->id]
                                && plain(i->ops[0]) && plain(i->ops[1])))
                        fold_reader(i, Fold::Operand);
                    continue;
                }
                if (u->op == Op::Neg && u->ty == i->ty && skip_[u->id] == Fold::None && (i->op == Op::Mul || (shift && !ror))) {
                    fold_reader(i, Fold::Operand);
                    continue;
                }
                if (is_int_compare(u->op) && !ccmp_[u->id] && u->ops[0]->ty == i->ty && u->ops[0] != u->ops[1] && (ext || (shift && !ror))) {
                    if (const Inst* o = u->ops[u->ops[0] == i]; o->op == Op::Const || !plain(o)) continue;
                    fold_reader(i, Fold::Operand);
                    fold_scaled(i, b);
                    continue;
                }
                if (u->ty != i->ty || skip_[u->id] != Fold::None || u->ops.size() != 2 || u->ops[0] == u->ops[1]) continue;
                bool second = u->ops[1] == i;
                if (u->op == Op::Mul && i->op == Op::SExt && i->ty == Ty::I64) {
                    if (const Inst* o = u->ops[!second]; fits_word(o, true) && (plain(o) || o->op == Op::SExt)) fold_reader(i, Fold::Operand);
                    continue;
                }
                bool add_sub = u->op == Op::Add || (u->op == Op::Sub && second);
                bool logic = u->op == Op::And || u->op == Op::Or || u->op == Op::Xor;
                bool ok = i->op == Op::Mul ? add_sub && u->block->loop_depth <= b->loop_depth : ext ? add_sub : i->op == Op::Not || ror ? logic : add_sub || logic;
                Inst* other = u->ops[second ? 0 : 1];
                if (!ok || !plain(other)) continue;
                bool ubfx = u->op == Op::And && (i->op == Op::Shr || i->op == Op::Sar) && other->op == Op::Const && other->imm > 0
                    && std::has_single_bit(u64(other->imm) + 1);
                if (other->op == Op::Const && skip_[other->id] == Fold::Remat && !ubfx) continue;
                fold_reader(i, Fold::Operand);
                if (add_sub) fold_scaled(i, b);
            }
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts) {
                if (!floats) break;
                if (i->dead || !is_fp(i->ty) || !sole_use(i, b) || !std::ranges::all_of(i->ops, plain)) continue;
                const Inst* u = uses_[i->id][0];
                if (skip_[u->id] != Fold::None || u->ty != i->ty) continue;
                if ((i->op == Op::FMul && u->op == Op::FNeg) || (i->op == Op::FSub && u->op == Op::FAbs) || (i->op == Op::FNeg && u->op == Op::FFma))
                    fold_reader(i, Fold::Operand);
            }
        compute_positions();
        build_intervals(compute_live_out());
    }

    void layout_frame() {
        u64 out_area = 0;
        frame_facts();
        for (Inst* i : insts_of(f_)) {
            if (i->dead) continue;
            if (i->op == Op::Call && !tail_call(i)) {
                u32 n[3] = {};
                for (Inst* o : i->ops) next_arg(in_v(o->ty), n);
                out_area = max<u64>(out_area, 8 * n[2]);
            }
        }
        record_ = !bare_ && (has_call_ || needs_record());
        if (bare_ && (has_call_ || lr_temp_)) used_mask_ |= RegMask{1} << LR;
        for (bool fp : {false, true}) {
            Vec<u32> regs;
            for (u32 r = fp ? 8 : 19; r <= (fp ? 15u : bare_ ? LR : 28u); ++r)
                if (used_mask_ >> (fp ? V + r : r) & 1) regs.push_back(r);
            for (usize k = 0; k < regs.size(); k += 2)
                saved_.push_back({fp, regs[k], k + 1 < regs.size() ? regs[k + 1] : no_pair, 0});
        }
        std::ranges::stable_partition(saved_, [](const SavedPair& p) { return p.b != no_pair; });
        for (usize k = 0; k < saved_.size(); ++k) saved_[k].at = i32(16 * k);
        u64 saved = 16 * saved_.size();
        out_area = (out_area + 15) & ~u64{15};
        u64 rec = record_ ? 16 : 0;
        u64 base = align_ > 16 ? out_area : out_area + rec + saved, off = 0;
        for (Inst* i : insts_of(f_)) {
            if (i->dead || i->op != Op::Alloca) continue;
            u64 al = max<u64>(i->align(), 8);
            off = (off + al - 1) & ~(al - 1);
            alloca_off_[i->id] = i64(base + off);
            off += max<u64>(u64(i->imm), 1);
        }
        off = (off + slot_ - 1) & ~u64(slot_ - 1);
        spill_off_ = i64(base + off);
        u64 locals = (off + u64(slot_ * n_spills_) + 15) & ~u64{15};
        if (locals >= u64{1} << 31) fatal("stack frame of '{}' exceeds 2 GiB", codegen_fn);
        upper_ = rec + saved + (align_ > 16 ? 0 : locals);
        lower_ = out_area + (align_ > 16 ? locals + align_ : 0);
        frame_ = record_ || locals > 0 || saved > 0 || out_area > 0;
    }
    void sp_down(u64 n) {
        if (u64 pages = n >> 12; n > 4096) {
            a_.mov_imm(1, S1, pages);
            a_.ins(sub_imm(1, SP, SP, 1, 1));
            a_.ins(ldst_uimm(3, 0, false, ZR, SP, 0));
            a_.ins(subs_imm(1, S1, S1, 1));
            a_.ins(b_cond(NE, -12));
            n &= 0xFFF;
        }
        if (n == 4096) return a_.ins(sub_imm(1, SP, SP, 1, 1));
        if (n) a_.ins(sub_imm(1, SP, SP, u32(n)));
    }
    void add_off(u32 rd, u32 base, u64 off) {
        u32 lo = off & 0xFFF, hi = u32(off >> 12);
        if (off >= u64{1} << 24) {
            a_.mov_imm(1, S2, off);
            return a_.ins(add_ext(false, rd, base, S2, 3, 0));
        }
        if (hi) {
            a_.ins(add_imm(1, rd, base, hi, 1));
            base = rd;
        }
        if (lo || base != rd) a_.ins(add_imm(1, rd, base, lo));
    }
    void save_regs(bool load, u32 base, i32 at, usize from = 0) {
        for (usize k = from; k < saved_.size(); ++k)
            if (const SavedPair& p = saved_[k]; p.b != no_pair) a_.ins(ldstp(load, p.fp, 2, p.a, p.b, base, at + p.at));
            else a_.ins(ldst_uimm(3, load, p.fp, p.a, base, u32(at + p.at)));
    }
    bool saves_move_sp() const {
        return !lower_ && !saved_.empty() && upper_ <= (saved_[0].b != no_pair ? 504 : 255);
    }
    bool saves_near_sp() const { return lower_ + 16 * saved_.size() <= 504; }
    void prologue() {
        if (!frame_) return;
        if (!record_) {
            if (saves_move_sp()) {
                const SavedPair& p = saved_[0];
                a_.ins(p.b != no_pair ? ldstp(false, p.fp, 3, p.a, p.b, SP, -i32(upper_))
                                      : ldst_pre(3, 0, p.fp, p.a, SP, -i32(upper_)));
                return save_regs(false, SP, 0, 1);
            }
            if (saves_near_sp()) {
                sp_down(lower_ + upper_);
                return save_regs(false, SP, i32(lower_));
            }
            sp_down(upper_);
            save_regs(false, SP, 0);
            return sp_down(lower_);
        }
        if (upper_ <= 504) {
            a_.ins(ldstp(false, false, 3, FP, LR, SP, -i32(upper_)));
        } else {
            sp_down(upper_ - 16);
            a_.ins(ldstp(false, false, 3, FP, LR, SP, -16));
        }
        a_.ins(mov_sp(FP, SP));
        save_regs(false, FP, 16);
        sp_down(lower_);
        if (align_ > 16) {
            a_.ins(mov_sp(S1, SP));
            a_.ins(logic_imm(Logic::And, 1, S1, S1, u32(bitmask_imm(~(u64{align_} - 1), 1))));
            a_.ins(mov_sp(SP, S1));
        }
    }
    void epilogue(bool ret_too = true) {
        if (framed_ && !record_) {
            if (saves_move_sp()) {
                const SavedPair& p = saved_[0];
                save_regs(true, SP, 0, 1);
                a_.ins(p.b != no_pair ? ldstp(true, p.fp, 1, p.a, p.b, SP, i32(upper_))
                                      : ldst_post(3, 1, p.fp, p.a, SP, i32(upper_)));
            } else if (saves_near_sp()) {
                save_regs(true, SP, i32(lower_));
                add_off(SP, SP, lower_ + upper_);
            } else {
                add_off(SP, SP, lower_);
                save_regs(true, SP, 0);
                add_off(SP, SP, upper_);
            }
        } else if (framed_) {
            if (lower_) a_.ins(mov_sp(SP, FP));
            save_regs(true, FP, 16);
            if (upper_ <= 504) {
                a_.ins(ldstp(true, false, 1, FP, LR, SP, i32(upper_)));
            } else {
                a_.ins(ldstp(true, false, 1, FP, LR, SP, 16));
                add_off(SP, SP, upper_ - 16);
            }
        }
        if (ret_too) a_.ins(ret());
    }

    static i32 result_reg(const Inst* first, const Inst* second) {
        if (!second) return in_v(first->ty) ? V : 0;
        bool same = in_v(first->ty) == in_v(second->ty);
        return (in_v(second->ty) ? V : 0) + (same ? 1 : 0);
    }
    Inst* next_inst(const Inst* i) const {
        const Vec<Inst*>& v = i->block->insts;
        if (at_ >= v.size() || v[at_] != i) fatal("internal: a64: next_inst of an instruction not being emitted");
        auto at = v.begin() + at_ + 1;
        while (at != v.end() && (*at)->dead) ++at;
        return at == v.end() ? nullptr : *at;
    }
    static bool is_slot(i32 l) { return l < 0 && l != no_loc; }
    i64 slot_off(i32 l) const { return spill_off_ + slot_ * (-1 - l); }
    i32 loc_of(const Inst* v) const { return skip_[v->id] == Fold::Remat ? no_loc : loc_[v->id]; }

    struct Access {
        usize at = SIZE_MAX;
        u32 size = 0, opc = 0, rt = 0, base = 0;
        i32 step = 0;
        bool fp = false;
        i64 off = 0;
    } last_;
    static bool pair_reach(i64 off, i64 bytes) { return off % bytes == 0 && off >= -64 * bytes && off < 64 * bytes; }
    bool joins_last(const Access& m) {
        const Access& p = last_;
        i64 bytes = i64{1} << m.size, lo = min(p.off, m.off);
        if (p.at + 4 != a_.pos() || p.size != m.size || p.opc != m.opc || p.fp != m.fp || p.base != m.base || m.size < 2
            || max(p.off, m.off) != lo + bytes || !pair_reach(lo, bytes) || (m.opc && (p.rt == m.rt || (!m.fp && p.rt == m.base))))
            return false;
        if (p.step && (lo != p.off || !pair_reach(p.step, bytes) || (m.rt == m.base && !m.fp))) return false;
        u32 x = lo == p.off ? p.rt : m.rt, y = lo == p.off ? m.rt : p.rt;
        i32 off = p.step ? p.step : i32(lo);
        a_.set(p.at, m.size == 4   ? ldstp_q(m.opc, 2, x, y, m.base, off)
                     : m.size == 3 ? ldstp(m.opc, m.fp, 2, x, y, m.base, off)
                     : m.opc == 2  ? ldpsw(x, y, m.base, off)
                                   : ldstp_w(m.opc, m.fp, x, y, m.base, off));
        if (p.step) a_.set(p.at, a_.at(p.at) | 1u << 23);
        else if (!lo) note_pair(m.base, p.at);
        last_.at = SIZE_MAX;
        return true;
    }
    usize block_start_ = SIZE_MAX;
    struct Stepped {
        usize at = SIZE_MAX;
        const Inst* last = nullptr;
    } stepped_[32];
    const Inst* cur_ = nullptr;
    void note_pair(u32 base, usize at) {
        if (base < 31) stepped_[base] = {at, cur_};
    }
    bool steps_pair(const Inst* i) {
        cur_ = i;
        if (!optimized_ || i->op != Op::Add || i->ty != Ty::I64 || skip_[i->id] != Fold::None || i->ops[1]->op != Op::Const) return false;
        const Inst* p = i->ops[0];
        i32 l = loc_[p->id];
        if (l < 0 || l >= 31) return false;
        auto [at, last] = stepped_[l];
        if (at == SIZE_MAX || block_start_ == SIZE_MAX || at < block_start_ || last->block != i->block || step_after(p, last) != i
            || base_off(last->ops[0]).first != p)
            return false;
        u32 w = a_.at(at), kind = w >> 26 & 1, opc = w >> 30;
        i64 bytes = kind ? i64{4} << opc : opc == 2 ? 8 : 4, k = i->ops[1]->imm;
        if ((w & 0x3A000000) != 0x28000000 || (w >> 23 & 3) != 2 || (w >> 5 & 31) != u32(l) || (w >> 15 & 127) || !k || !pair_reach(k, bytes)
            || (!kind && ((w & 31) == u32(l) || (w >> 10 & 31) == u32(l))))
            return false;
        a_.set(at, (w & ~(3u << 23)) | 1u << 23 | (u32(k / bytes) & 127) << 15);
        stepped_[l] = {};
        return true;
    }
    bool steps_base(u32 size, u32 opc, bool fp, u32 rt, u32 base, i64 off) {
        if (!optimized_ || off || base == SP || (rt == base && !fp) || block_start_ == SIZE_MAX || a_.pos() < block_start_ + 4) return false;
        usize p = a_.pos() - 4;
        u32 w = a_.at(p), k = w >> 10 & 0xFFF;
        bool down = (w & 0xFFC00000) == 0xD1000000;
        if ((!down && (w & 0xFFC00000) != 0x91000000) || (w & 31) != base || (w >> 5 & 31) != base || !k || k > (down ? 256u : 255u)) return false;
        a_.set(p, ldst_pre(size, opc, fp, rt, base, down ? -i32(k) : i32(k)));
        last_ = {p, size, opc, rt, base, down ? -i32(k) : i32(k), fp, 0};
        return true;
    }
    void mem_access(u32 size, u32 opc, bool fp, u32 rt, u32 base, i64 off) {
        if (steps_base(size, opc, fp, rt, base, off)) return;
        u64 bytes = u64{1} << size;
        Access m{a_.pos(), size, opc, rt, base, 0, fp, off};
        if (joins_last(m)) return;
        if (off >= 0 && off % i64(bytes) == 0 && off / i64(bytes) < 4096) {
            last_ = m;
            a_.ins(ldst_uimm(size, opc, fp, rt, base, u32(off)));
        } else if (off >= -256 && off < 256) {
            last_ = m;
            a_.ins(ldst_unscaled(size, opc, fp, rt, base, i32(off)));
        } else {
            a_.mov_imm(1, S2, u64(off));
            a_.ins(ldst_reg(size, opc, fp, rt, base, S2));
        }
    }
    void data_addr(u32 r, i32 index, bool is_string) { mov_addr(a_, out_.data, r, index, is_string, false); }
    void thread_ptr(u32 r, u32 t) {
        auto slot = find(mod_.globals, "__ftl_tls_slot", &Global::name);
        if (slot == mod_.globals.end())
            fatal("internal: a64: a thread-local object without __ftl_tls_slot in {}", codegen_fn);
        i32 g = i32(slot - mod_.globals.begin());
        a_.ins(mrs_tpidrro(r));
        a_.ins(logic_imm(Logic::And, 1, r, r, u32(bitmask_imm(~u64{7}, 1)))
        );
        out_.data.push_back({u32(a_.pos()), g, 0, false, RelocKind::A64AdrPage21});
        a_.ins(0x90000000u | t);
        out_.data.push_back({u32(a_.pos()), g, 0, false, RelocKind::A64Lo12});
        a_.ins(ldst_uimm(3, 1, false, t, t, 0));
        a_.ins(ldst_reg(3, 1, false, r, r, t));
    }
    void remat(const Inst* v, u32 r) {
        if (page_only_[v->id]) {
            out_.data.push_back({u32(a_.pos()), i32(v->imm), 0, false, RelocKind::A64AdrPage21});
            return a_.ins(0x90000000u | r);
        }
        switch (v->op) {
            case Op::Alloca: return add_off(r, SP, u64(alloca_off_[v->id]));
            case Op::Const: return a_.mov_imm(sf_of(v->ty), r, u64(v->imm));
            case Op::FConst: return a_.mov_imm(1, r, fp_bits(v->fimm, v->ty == Ty::F32));
            case Op::StrAddr: return data_addr(r, i32(v->imm), true);
            case Op::GlobalAddr:
                if (tls_global(v)) {
                    u32 t = LR;
                    if constexpr (target_os_macos) {
                        thread_ptr(r, t);
                        mov_addr(a_, out_.data, t, i32(v->imm), false, true);
                        return a_.ins(add_ext(false, r, r, t, 6, 0));
                    }
                    if (!(tls_bound >> 24)) {
                        a_.ins(mrs_tpidr(r));
                        for (u32 high = tls_bound >> 12 != 0; high < 2; --high) {
                            out_.data.push_back({u32(a_.pos()), i32(v->imm), 0, false, RelocKind::A64TpSub12});
                            a_.ins(sub_imm(1, r, r, 0, high));
                        }
                        return;
                    }
                    mov_addr(a_, out_.data, r, i32(v->imm), false, true);
                    a_.ins(sxtw(r, r));
                    a_.ins(mrs_tpidr(t));
                    a_.ins(add_reg(1, r, r, t));
                    return;
                }
                return data_addr(r, i32(v->imm), false);
            default: fatal("internal: a64: {} is not made in place (in {})", op_name(v->op), codegen_fn);
        }
    }
    u32 R(const Inst* v, u32 scratch) {
        if (skip_[v->id] == Fold::Low) v = v->ops[0];
        if (v->op == Op::Const && v->imm == 0) return ZR;
        if (skip_[v->id] == Fold::Remat) {
            remat(v, scratch);
            return scratch;
        }
        i32 l = loc_[v->id];
        if (l >= V) {
            a_.ins(fmov_to_gpr(1, scratch, u32(l - V)));
            return scratch;
        }
        if (l >= 0) return u32(l);
        if (!is_slot(l)) fatal("internal: a64: %%%d (%s) has no location in %s", v->id, op_name(v->op), codegen_fn);
        mem_access(3, 1, false, scratch, SP, slot_off(l));
        return scratch;
    }
    u32 Rn(const Inst* v, u32 scratch) {
        u32 r = R(v, scratch);
        if (r != ZR) return r;
        a_.ins(movz(1, scratch, 0));
        return scratch;
    }
    u32 F(const Inst* v, u32 scratch) {
        if (skip_[v->id] == Fold::Low) v = v->ops[0];
        i32 l = loc_of(v);
        if (l >= V) return u32(l - V);
        if (is_slot(l)) {
            mem_access(is_vec_ty(v->ty) ? 4 : 3, 1, true, scratch, SP, slot_off(l));
            return scratch;
        }
        if (v->op == Op::FConst) fp_const(v, scratch);
        else a_.ins(fmov_from_gpr(1, scratch, R(v, S2)));
        return scratch;
    }
    u32 D(const Inst* i, u32 scratch) const {
        i32 l = loc_[i->id];
        if (l >= V) return u32(l - V);
        return l >= 0 ? u32(l) : scratch;
    }
    void done(const Inst* i, u32 r) {
        def_at_[i->id] = a_.pos() - 4;
        if (is_slot(loc_[i->id])) mem_access(is_vec_ty(i->ty) ? 4 : 3, 0, in_v(i->ty), r, SP, slot_off(loc_[i->id]));
    }
    bool live(const Inst* i) const { return loc_[i->id] != no_loc; }
    u32 made(const Inst* v, u32 scratch) {
        if (v->op == Op::Const && v->imm == 0) return ZR;
        remat(v, scratch);
        return scratch;
    }

    bool made_there(u32 dst, u32 src, const Inst* val) {
        usize def = usize(val->id) < def_at_.size() ? def_at_[val->id] : SIZE_MAX;
        if (!optimized_ || def == SIZE_MAX || def < block_start_ || def >= a_.pos() || a_.pos() - def > 48 || loc_[val->id] != i32(src)
            || (!home_loc_.empty() && home_loc_[val->id] != i32(src)) || uses_[val->id].size() != 1)
            return false;
        Op user = uses_[val->id][0]->op;
        if (user != Op::Call && user != Op::Ret && user != Op::Phi) return false;
        for (usize at = def + 4; at < a_.pos(); at += 4) {
            u32 w = a_.at(at);
            if (!w || (w & 0x1C000000) == 0x14000000) return false;
            for (u32 f : {0, 5, 10, 16})
                if ((w >> f & 31) == dst || (w >> f & 31) == src) return false;
        }
        u32 w = a_.at(def);
        bool imm = (w >> 26 & 7) == 4 && (w & 0x7F800000) != 0x72800000 && (w & 0x7F800000) != 0x33000000;
        bool reg = (w >> 25 & 7) == 5 && (w >> 21 & 0xFF) != 0xD2;
        bool load = (w & 0x3B400000) == 0x39400000 && !(w >> 26 & 1);
        if ((w & 31) != src || !(imm || reg || load)) return false;
        a_.set(def, (w & ~31u) | dst), last_.at = SIZE_MAX;
        return true;
    }
    bool holds_copy(u32 dst, u32 src) const {
        if (!optimized_) return false;
        for (usize at = a_.pos(), k = 0; at > block_start_ && k < 24; ++k) {
            u32 w = a_.at(at -= 4);
            if (w == mov_reg(1, src, dst)) return true;
            if (!w || (w & 0x1C000000) == 0x14000000) return false;
            for (u32 f : {0, 5, 10, 16})
                if ((w >> f & 31) == dst || (w >> f & 31) == src) return false;
        }
        return false;
    }
    void move(i32 dst, i32 src, const Inst* val) {
        if (dst == src || dst == no_loc) return;
        if (is_vec_ty(val->ty)) {
            if (dst >= V && src >= V) return a_.ins(vmov(u32(dst - V), u32(src - V)));
            u32 r = u32(dst >= V ? dst - V : src >= V ? src - V : FS2);
            if (src == no_loc) a_.ins(vmovi_zero(r));
            else if (src < V) mem_access(4, 1, true, r, SP, slot_off(src));
            if (dst < V) mem_access(4, 0, true, r, SP, slot_off(dst));
            return;
        }
        if (dst >= 0) {
            if (src == no_loc) {
                if (dst >= V && val->op == Op::FConst) fp_const(val, u32(dst - V));
                else if (dst >= V) a_.ins(fmov_from_gpr(1, u32(dst - V), made(val, S1)));
                else remat(val, u32(dst));
            } else if (is_slot(src)) {
                mem_access(3, 1, dst >= V, u32(dst >= V ? dst - V : dst), SP, slot_off(src));
            } else if (dst >= V && src >= V) {
                a_.ins(fp_unary(FpUnary::Mov, 1, u32(dst - V), u32(src - V)));
            } else if (dst >= V) {
                a_.ins(fmov_from_gpr(1, u32(dst - V), u32(src)));
            } else if (src >= V) {
                a_.ins(fmov_to_gpr(1, u32(dst), u32(src - V)));
            } else if (!holds_copy(u32(dst), u32(src)) && !made_there(u32(dst), u32(src), val)) {
                a_.ins(mov_reg(1, u32(dst), u32(src)));
            }
            return;
        }
        u32 r = S1;
        bool vr = false;
        if (src == no_loc) r = made(val, S1);
        else if (is_slot(src)) mem_access(3, 1, false, S1, SP, slot_off(src));
        else if (src >= V) r = u32(src - V), vr = true;
        else r = u32(src);
        mem_access(3, 0, vr, r, SP, slot_off(dst));
    }
    void parallel(Vec<PMove>& moves) {
        sequence_moves(
            moves, [&](const PMove& m) { move(m.dst, m.src, m.val); },
            [&](Vec<PMove>& ms) {
                i32 park = in_v(ms[0].val->ty) ? V + i32(FS1) : i32(S0);
                move(park, ms[0].src, ms[0].val);
                redirect(ms, ms[0].src, park);
            });
    }
    void edge_moves(Block* p, Block* s, bool from_p) {
        Vec<PMove> moves;
        plan_moves(p, s, moves);
        for (PMove& m : moves)
            if (from_p && (is_slot(m.src) || (m.src == no_loc && remat_[m.val->id])) && skip_[m.val->id] == Fold::None && loc_[m.val->id] >= 0)
                m.src = loc_[m.val->id];
        parallel(moves);
    }
    i32 loc_out(const Inst* v, Block* b) const {
        i32 l = any_split_ ? loc_at(v->id, b) : loc_[v->id];
        if (remat_[v->id]) return l >= 0 ? l : no_loc;
        return skip_[v->id] == Fold::Remat ? no_loc : l;
    }
    void plan_moves(Block* p, Block* s, Vec<PMove>& moves) {
        split_moves(p, s, moves);
        if (s->insts.empty() || s->insts[0]->op != Op::Phi) return;
        usize k = pred_index(s, p);
        if (k == SIZE_MAX) return;
        for (Inst* phi : s->phis()) {
            if (phi->dead) continue;
            i32 dst = any_split_ ? loc_at(phi->id, s) : loc_[phi->id], src = loc_out(phi->ops[k], p);
            if (dst != no_loc && src != dst) moves.push_back({dst, src, phi->ops[k]});
        }
    }

    void branch_to(Block* to, u32 word, u8 bits) {
        fixes_.push_back({a_.pos(), fwd_[to->id]->id, word, bits});
        a_.ins(word);
    }
    bool moves_at_entry(const Block* b) const {
        return b->preds.size() == 1 && (b->preds[0]->succs.size() > 1 || frame_join(b->preds[0]));
    }
    Vec<Block*> fwd_;
    Vec<u64> literals_[2];
    void find_forwarders() {
        usize nb = f_.blocks.size();
        auto empty = [&](Block* b) {
            if (b->id == 0 || b->insts.size() != 1 || b->insts[0]->op != Op::Br) return false;
            if (wrap_ && (wrap_roots_[b->id] || restore_at_[b->id])) return false;
            if (!pre_loads_.empty() && !pre_loads_[b->id].empty()) return false;
            if (find(tables_, b->id, &TableBase::pre) != tables_.end()) return false;
            if (!entry_loads_.empty() && !entry_loads_[b->id].empty()) return false;
            Vec<PMove> moves;
            if (!frame_join(b)) plan_moves(b, b->succs[0], moves);
            if (moves_at_entry(b)) split_moves(b->preds[0], b, moves);
            return moves.empty();
        };
        fwd_.assign(nb, nullptr);
        Vec<u8> kept(nb, 0);
        for (Block* b : f_.blocks) {
            Block* t = b;
            usize steps = 0;
            while (empty(t) && !kept[t->id] && steps++ <= nb) t = t->succs[0];
            if (steps > nb) t = b, kept[b->id] = 1;
            fwd_[b->id] = t;
        }
    }
    bool forwards(const Block* b) const { return fwd_[b->id] != b; }
    Block* next_block(const Block* b) const {
        for (usize k = usize(b->id) + 1; k < f_.blocks.size(); ++k)
            if (!forwards(f_.blocks[k])) return f_.blocks[k];
        return nullptr;
    }
    struct BlockCode {
        usize start = 0, end = 0, fix_from = 0, fix_to = 0, data_from = 0, data_to = 0, adr = 0, table = 0;
        Block* other = nullptr;
        bool framed = false, ok = false;
    };
    Vec<BlockCode> code_of_;
    BlockCode code_;
    bool copied_ = false;
    void record_code(Block* b) {
        const Inst* t = b->terminator();
        if (!opt_ || long_ || copied_ || !t || (t->op != Op::Br && t->op != Op::Switch)
            || (wrap_ && (wrap_roots_[b->id] || restore_at_[b->id]))
            || any_of(b->insts, [](const Inst* i) { return !i->dead && (i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy); }))
            return;
        code_.framed = framed_, code_.ok = true;
        if (t->op == Op::Br) {
            code_.other = fwd_[b->succs[0]->id];
            code_.end = a_.pos(), code_.fix_to = fixes_.size(), code_.data_to = out_.data.size();
            if (next_block(b) != code_.other) code_.end -= 4, --code_.fix_to;
        }
        code_of_[b->id] = code_;
    }
    static constexpr usize dispatch_budget = 64;
    usize dispatch_cost(const Block* b, int depth = 0) const {
        const BlockCode& c = code_of_[b->id];
        if (!c.ok || c.framed != framed_ || depth > 3) return SIZE_MAX;
        if (c.table) return c.end - c.start;
        usize rest = dispatch_cost(c.other, depth + 1);
        return rest == SIZE_MAX ? rest : rest + c.end - c.start;
    }
    void copy_dispatch(const Block* b) {
        for (;;) {
            const BlockCode c = code_of_[b->id];
            usize shift = a_.pos() - c.start;
            for (usize k = c.start; k < c.end; k += 4) a_.ins(a_.at(k));
            for (usize k = c.fix_from; k < c.fix_to; ++k) {
                Fix x = fixes_[k];
                x.at += shift;
                fixes_.push_back(x);
            }
            for (usize k = c.data_from; k < c.data_to; ++k) {
                DataFix x = out_.data[k];
                x.at += u32(shift);
                out_.data.push_back(x);
            }
            if (!c.table) {
                b = c.other;
                continue;
            }
            copied_ = true;
            if (!c.adr) return;
            usize at = a_.pos() - (c.table - c.adr);
            if (at - c.table >= usize{1} << 20) out_of_range = true;
            else a_.set(at, adr(S1, i64(c.table) - i64(at)));
            return;
        }
    }
    void jump(Block* from, Block* to) {
        Block* t = fwd_[to->id];
        if (next_block(from) == t) return;
        if (opt_ && !long_ && dispatch_cost(t) <= dispatch_budget) copy_dispatch(t);
        else branch_to(to, b(0), 26);
    }
    void cond_jump(Block* to, u32 word) {
        if (!long_) return branch_to(to, word, (word >> 25 & 0x3F) == 0x1B ? 14 : 19);
        a_.ins(word ^ ((word >> 24) == 0x54 ? 1u : 1u << 24) | 2u << 5);
        branch_to(to, b(0), 26);
    }
    struct Flags {
        const Inst* x = nullptr;
        const Inst* y = nullptr;
        i64 k = 0;
        bool signals = false;
        usize at = SIZE_MAX;
    };
    Flags flags_;
    Vec<Flags> flags_out_;
    Vec<usize> def_at_;
    const Inst* last_sub_ = nullptr;
    void leave_flags(const Block* b) { flags_out_[b->id] = a_.flags_kept(flags_.at) ? flags_ : Flags{}; }
    void enter_flags(const Block* b) {
        flags_ = {}, last_sub_ = nullptr;
        if (b->preds.size() != 1) return;
        const Block* p = b->preds[0];
        while (forwards(p) && p->preds.size() == 1) p = p->preds[0];
        flags_ = flags_out_[p->id];
        if (flags_.x) flags_.at = a_.pos();
    }
    bool same_flags(const Inst* x, const Inst* y, i64 k, bool signals = false) const {
        return flags_.x == x && flags_.y == y && flags_.k == k && flags_.signals >= signals && a_.flags_kept(flags_.at);
    }
    void set_flags(const Inst* x, const Inst* y, i64 k, bool signals = false) { flags_ = {x, y, k, signals, a_.pos()}; }
    u32 setting_flags(const Inst* v) const {
        usize p = def_at_[v->id];
        if (skip_[v->id] != Fold::None || p == SIZE_MAX || p < block_pos_[v->block->id] || !a_.flags_kept(p + 4, false)) return 0;
        u32 w = a_.at(p);
        bool add_sub = (w & 0x3F000000) == 0x11000000 || (w & 0x3F000000) == 0x0B000000;
        bool logic = (w & 0x7F800000) == 0x12000000 || (w & 0x7F000000) == 0x0A000000;
        return w >> 31 != sf_of(v->ty) ? 0 : add_sub ? w | 1u << 29 : logic ? w | 3u << 29 : 0;
    }
    Cond flags_from_def(const Block* b, Inst* x, Inst* y, Cond cc) {
        if (!optimized_ || (y->op == Op::Const && !compare_imm_ok(sf_of(x->ty) ? y->imm : i64(i32(y->imm))))) return AL;
        if (last_sub_ && last_sub_->block == b && last_sub_->ty == x->ty
            && ((last_sub_->ops[0] == x && last_sub_->ops[1] == y) || (last_sub_->ops[0] == y && last_sub_->ops[1] == x))) {
            if (u32 w = setting_flags(last_sub_); w && w >> 30 & 1) {
                a_.set(def_at_[last_sub_->id], w);
                flags_ = {last_sub_->ops[0], last_sub_->ops[1], 0, false, def_at_[last_sub_->id] + 4};
                return last_sub_->ops[0] == x ? cc : mirrored(cc);
            }
        }
        for (int k = 0; k < 2; ++k, swap(x, y), cc = mirrored(cc)) {
            if (x->op != Op::Add && x->op != Op::Sub && x->op != Op::And && x->op != Op::Neg) continue;
            if (!x->block || x->block != b) continue;
            Cond to = AL;
            i64 v = y->op != Op::Const ? 1 : sf_of(x->ty) ? y->imm : i64(i32(y->imm));
            if (x->op == Op::Add && (y == x->ops[0] || y == x->ops[1])) to = cc == LO ? HS : cc == HS ? LO : AL;
            else if (v == 0) {
                static constexpr Cond zero[] = {EQ, NE, AL, AL, AL, AL, AL, AL, NE, EQ, PL, MI, AL, AL};
                to = (x->op == Op::And || x->nsw) && (cc == GT || cc == LE) ? cc : zero[cc];
            }
            if (to == AL && v != -1) continue;
            u32 w = setting_flags(x);
            if (!w) continue;
            if (to == AL) {
                if ((cc != EQ && cc != NE) || (w & 0x7FFFFC00) != 0x71000400) continue;
                to = cc == NE ? HS : LO;
            }
            a_.set(def_at_[x->id], w);
            flags_ = {};
            return to;
        }
        return AL;
    }
    static Cond widened(Cond c) {
        static constexpr Cond m[] = {EQ, NE, HI, LS, AL, AL, AL, AL, HS, LO, GT, LE, GE, LT};
        return m[c];
    }
    static Cond mirrored(Cond c) {
        static constexpr Cond m[] = {EQ, NE, LS, HI, AL, AL, AL, AL, LO, HS, LE, GT, LT, GE};
        return m[c];
    }
    static Cond cond_of(Op op) {
        static constexpr Cond ints[] = {EQ, NE, LT, LE, GT, GE, LO, LS, HI, HS}, fps[] = {EQ, NE, MI, LS, GT, GE};
        if (is_int_compare(op)) return ints[int(op) - int(Op::Eq)];
        return fps[int(op) - int(Op::FEq)];
    }
    Cond compare(Inst* c) {
        if (c->op == Op::And || c->op == Op::Or) return chain_flags(c);
        if ((c->op == Op::Eq || c->op == Op::Ne) && c->ops[1]->is_const(0) && skip_[c->ops[0]->id] == Fold::Fused
            && (c->ops[0]->op == Op::And || c->ops[0]->op == Op::Or)) {
            Cond cc = chain_flags(c->ops[0]);
            return c->op == Op::Ne ? cc : invert(cc);
        }
        Inst* x = c->ops[0];
        Inst* y = c->ops[1];
        if (c->op == Op::Ovf) {
            flags_ = {};
            if (optimized_)
                for (const Inst* r : uses_[x->id])
                    if (r->op == ovf_arith(c->imm) && r->block == c->block && r->ty == x->ty && r->ops[0] == x && r->ops[1] == y)
                        if (u32 w = setting_flags(r)) return a_.set(def_at_[r->id], w), VS;
            u32 sf = sf_of(x->ty);
            bool add = (c->imm & 3) == ovf_add;
            if (i64 k = y->op != Op::Const ? INT64_MIN : sf ? y->imm : i64(i32(y->imm)); k != INT64_MIN && (add_imm_ok(k) || add_imm_ok(-k))) {
                u32 rx = Rn(x, S0);
                add ^= k < 0, k = k < 0 ? -k : k;
                u32 imm = u32(k >= 4096 ? k >> 12 : k);
                a_.ins((add ? cmn_imm(sf, rx, imm) : cmp_imm(sf, rx, imm)) | (k >= 4096 ? 1u << 22 : 0));
                return VS;
            }
            u32 rx = R(x, S0), ry = R(y, S1);
            a_.ins(cmp_reg(sf, rx, ry) ^ (add ? 1u << 30 : 0));
            return VS;
        }
        if (is_fcompare(c->op)) {
            u32 d = dbl_of(x->ty);
            bool zero = y->op == Op::FConst && y->fimm == 0;
            bool signals = c->op != Op::FEq && c->op != Op::FNe;
            if (same_flags(x, zero ? nullptr : y, 0, signals)) return cond_of(c->op);
            u32 b = zero ? 0 : F(y, FS1), a = F(x, FS0);
            u32 w = signals ? fcmpe(d, a, b) : fcmp(d, a, b);
            a_.ins(zero ? w | 8 : w);
            set_flags(x, zero ? nullptr : y, 0, signals);
            return cond_of(c->op);
        }
        if (skip_[x->id] == Fold::Operand && x->op == Op::And) {
            Inst* a = x->ops[0];
            Inst* b = x->ops[1];
            if (a->op == Op::Const) swap(a, b);
            u32 sf = sf_of(x->ty);
            i32 n = b->op == Op::Const ? bitmask_imm(u64(b->imm), sf) : -1;
            u32 ra = R(a, S0);
            a_.ins(n >= 0 ? logic_imm(Logic::Ands, sf, ZR, ra, u32(n)) : logic_reg(Logic::Ands, sf, ZR, ra, R(b, S1)));
            return cond_of(c->op);
        }
        Cond cc = cond_of(c->op);
        u32 sf = sf_of(x->ty);
        if ((x->op == Op::Const && y->op != Op::Const) || skip_[x->id] == Fold::Operand) swap(x, y), cc = cond_of(mirrored_compare(c->op));
        bool konst = y->op == Op::Const;
        i64 v = !konst ? 0 : sf ? y->imm : i64(i32(y->imm));
        if (konst && y == c->ops[1])
            if (i64 k = compare_bound(c->op, v, sf); k != v && compare_imm_ok(k)) v = k, cc = widened(cc);
        if (same_flags(x, konst ? nullptr : y, v)) return cc;
        if (!konst && same_flags(y, x, 0)) return mirrored(cc);
        if (Cond made = flags_from_def(c->block, x, y, cc); made != AL) return made;
        if (konst) {
            u32 rx = Rn(x, S0);
            if (add_imm_ok(v)) {
                a_.ins(v >= 4096 ? (cmp_imm(sf, rx, u32(v >> 12)) | 1u << 22) : cmp_imm(sf, rx, u32(v)));
                set_flags(x, nullptr, v);
                return cc;
            }
            if (v != INT64_MIN && add_imm_ok(-v)) {
                a_.ins(-v >= 4096 ? (cmn_imm(sf, rx, u32(-v >> 12)) | 1u << 22) : cmn_imm(sf, rx, u32(-v)));
                set_flags(x, nullptr, v);
                return cc;
            }
        }
        if (skip_[y->id] == Fold::Operand) {
            add_sub_operand(true, sf, ZR, x, y);
            a_.set(a_.pos() - 4, a_.at(a_.pos() - 4) | 1u << 29);
            set_flags(x, y, v);
            return cc;
        }
        u32 rx = R(x, S0), ry = R(y, S1);
        a_.ins(cmp_reg(sf, rx, ry));
        held_[0] = rx == S0 ? x : nullptr, held_[1] = ry == S1 ? y : nullptr, held_at_ = a_.pos();
        set_flags(x, konst ? nullptr : y, v);
        return cc;
    }
    bool alone(const Inst* a, const Inst* o) const {
        return o->block == a->block && uses_[o->id].size() == 1 && skip_[o->id] == Fold::None;
    }
    static Pair<Inst*, Inst*> links(const Inst* a) {
        Inst* l = a->ops[0];
        Inst* r = a->ops[1];
        auto rank = [](const Inst* c) {
            return is_int_compare(c->op) ? 2 : !is_fcompare(c->op) ? 0 : c->ops[1]->op == Op::FConst && c->ops[1]->fimm == 0 ? 1 : 2;
        };
        if (rank(l) > rank(r)) swap(l, r);
        return {l, r};
    }
    bool chain(const Inst* a, int depth = 0) const {
        if ((a->op != Op::And && a->op != Op::Or) || a->ty != Ty::I32 || a->ops[0] == a->ops[1] || depth > 16) return false;
        auto [l, r] = links(a);
        return alone(a, l) && alone(a, r) && is_compare(r->op) && (is_compare(l->op) || chain(l, depth + 1));
    }
    void mark_chain(Inst* a) {
        auto [l, r] = links(a);
        for (Inst* v : {a, l, r}) {
            skip_[v->id] = Fold::Fused, chain_[v->id] = false;
            for (const Inst* o : v->ops)
                if (o->block && o->block != a->block) f_.cross_valid = false;
        }
        ccmp_[r->id] = true;
        if (!is_compare(l->op)) mark_chain(l);
    }
    Cond chain_flags(Inst* a) {
        auto [l, r] = links(a);
        Cond first = is_compare(l->op) ? compare(l) : chain_flags(l);
        Inst* x = r->ops[0];
        Inst* y = r->ops[1];
        Cond cc = cond_of(r->op);
        Cond when = a->op == Op::And ? first : invert(first);
        if (is_fcompare(r->op)) {
            u32 rx = F(x, FS0), ry = FS1;
            if (y->op == Op::FConst && y->fimm == 0) a_.ins(fmov_from_gpr(1, FS1, ZR));
            else ry = F(y, FS1);
            a_.ins(fccmp(dbl_of(x->ty), rx, ry, nzcv_failing(a->op == Op::And ? cc : invert(cc)), when, r->op != Op::FEq && r->op != Op::FNe));
            return cc;
        }
        if (x->op == Op::Const && y->op != Op::Const) swap(x, y), cc = cond_of(mirrored_compare(r->op));
        u32 sf = sf_of(x->ty);
        u32 nzcv = nzcv_failing(a->op == Op::And ? cc : invert(cc));
        u32 rx = R(x, S0);
        i64 v = y->op != Op::Const ? 1000 : sf ? y->imm : i64(i32(y->imm));
        if (v >= 0 && v < 32) a_.ins(ccmp_imm(sf, rx, u32(v), nzcv, when));
        else if (v < 0 && v > -32) a_.ins(ccmn_imm(sf, rx, u32(-v), nzcv, when));
        else a_.ins(ccmp_reg(sf, rx, R(y, S1), nzcv, when));
        return cc;
    }
    Cond condition(Inst* c) {
        if (skip_[c->id] == Fold::Fused) return compare(c);
        a_.ins(cmp_imm(sf_of(c->ty), Rn(c, S0), 0));
        return NE;
    }
    struct TableBase {
        i32 block, pre, reg;
        usize at = 0, from = 0;
    };
    Vec<TableBase> tables_;
    void hold_table_bases() {
        Vec<Block*> hot;
        for (Block* b : f_.blocks)
            if (const Inst* t = b->terminator(); t && t->op == Op::Switch && b->loop_depth > 0 && loop_freq(b) > 0.2f) hot.push_back(b);
        if (hot.empty()) return;
        build_occupancy();
        auto [busy, tail, end_at] = busy_registers();
        if (!loops_found_) loop_headers_.clear(), loop_bodies_.clear(), find_loops(loop_headers_, loop_bodies_), loops_found_ = true;
        for (Block* b : hot) {
            i32 best = -1;
            RegMask free = 0;
            const Block* from = nullptr;
            for (usize li = 0; li < loop_headers_.size(); ++li) {
                const Vec<Block*>& body = loop_bodies_[li];
                if (!contains(body, b) || (best >= 0 && loop_bodies_[usize(best)].size() >= body.size())) continue;
                const Block* pre = nullptr;
                usize outside = 0;
                for (const Block* p : loop_headers_[li]->preds)
                    if (!contains(body, p)) pre = p, ++outside;
                if (outside != 1 || pre->succs.size() != 1 || pre->terminator()->op != Op::Br) continue;
                RegMask taken = tail[pre->id] | rf_->vector | RegMask{1} << LR | ~rf_->caller_saved | ~rf_->all_mask;
                for (const Block* x : body) taken |= busy[x->id];
                if (~taken) best = i32(li), free = ~taken, from = pre;
            }
            if (best < 0) continue;
            i32 r = 63 - std::countl_zero(free);
            tables_.push_back({b->id, from->id, r});
            RegMask bit = RegMask{1} << r;
            for (const Block* x : loop_bodies_[usize(best)]) busy[x->id] |= bit, tail[x->id] |= bit, occupy(r, block_from_[x->id], block_to_[x->id]);
            busy[from->id] |= bit, tail[from->id] |= bit, occupy(r, end_at[from->id], block_to_[from->id]);
        }
    }
    void load_table_bases(const Block* b) {
        for (TableBase& t : tables_)
            if (t.pre == b->id) t.from = a_.pos(), copied_ = true, a_.ins(adr(u32(t.reg), 0));
    }
    void jump_table(Inst* t) {
        Block* b = t->block;
        Inst* v = t->ops[0];
        u32 sf = sf_of(v->ty);
        JumpTargets jt = jump_targets(f_, t);
        u64 min = jt.min, range = jt.targets.size();
        u32 r = Rn(v, S0);
        i64 m = sf ? i64(min) : i64(i32(min));
        u32 idx = m == 0 ? r : S0;
        if (m == 0) {}
        else if (m > 0 && m < 4096) a_.ins(sub_imm(sf, S0, r, u32(m)));
        else if (m < 0 && m > -4096) a_.ins(add_imm(sf, S0, r, u32(-m)));
        else a_.mov_imm(sf, S1, min), a_.ins(sub_reg(sf, S0, r, S1));
        if (!f_.switches[t->imm].in_range && !(opt_ && never_reached(b->succs[0]))) {
            if (range - 1 < 4096) a_.ins(cmp_imm(sf, idx, u32(range - 1)));
            else a_.mov_imm(sf, S1, range - 1), a_.ins(cmp_reg(sf, idx, S1));
            cond_jump(b->succs[0], b_cond(HI, 0));
        }
        auto held = find(tables_, b->id, &TableBase::block);
        u32 base = held != tables_.end() ? u32(held->reg) : S1;
        if (base == S1) code_.adr = a_.pos(), a_.ins(adr(S1, pie_output ? 16 : 12));
        a_.ins(ldst_reg(2, pie_output ? 2 : 1, false, S2, base, idx, true, sf ? 3 : 2));
        if (pie_output) a_.ins(add_reg(1, S2, base, S2));
        a_.ins(br(S2)), out_.tables = true;
        usize table = code_.table = code_.end = a_.pos();
        if (base != S1) held->at = table;
        code_.fix_to = fixes_.size(), code_.data_to = out_.data.size();
        for (Block* x : jt.targets) {
            fixes_.push_back({a_.pos(), fwd_[x->id]->id, u32(table), 32});
            a_.ins(0);
        }
    }
    bool test_reaches(const Block* from, const Block* to) const {
        to = fwd_[to->id];
        if (to->id <= from->id) return a_.pos() + 64 - block_pos_[to->id] < 1u << 15;
        return tests_ && before_[usize(to->id)] - before_[usize(from->id)] < 3072;
    }
    bool latch_edge(const Block* from, const Block* e) const {
        if (!opt_ || e->id <= from->id || e->preds.size() != 1 || e->insts.size() != 1 || e->insts[0]->op != Op::Br || forwards(e)) return false;
        return fwd_[e->succs[0]->id]->id <= from->id
            && (!wrap_ || (framed_blocks_[e->id] == framed_blocks_[from->id] && !wrap_roots_[e->id] && !restore_at_[e->id]));
    }
    bool live_at_entry(i32 r, const Block* b) const {
        if (!block_segs_.empty() && any_of(block_segs_[b->id], [&](const auto& s) { return s.second == r; })) return true;
        i32 p = block_from_[b->id];
        for (usize v = 0; v < intervals_.size(); ++v) {
            i32 l = any_split_ && v < split_home_.size() && split_home_[v] != no_loc ? split_home_[v] : loc_[v];
            if (l == r && any_of(intervals_[v].ranges, [&](const LiveRange& x) { return x.from <= p && p < x.to; })) return true;
        }
        return false;
    }
    bool hoist_latch_moves(Block* from, Block* e, const Block* other, u32 word) {
        if (!latch_edge(from, e)) return false;
        if (!seg_at_.empty() && !seg_at_[from->insts.back()->id].empty()) return false;
        auto listed = [&](const auto& lists, const Block* b) { return !lists.empty() && !lists[b->id].empty(); };
        if (listed(entry_loads_, e) || listed(pre_loads_, e)) return false;
        if (listed(block_segs_, from) && any_of(block_segs_[from->id], [&](const auto& s) { return inst_of_[s.first]->block == e->succs[0]; })) return false;
        Vec<PMove> moves;
        split_moves(from, e, moves);
        if (!moves.empty()) return false;
        Vec<PMove> leaving;
        if (moves_at_entry(other)) split_moves(from, const_cast<Block*>(other), leaving);
        plan_moves(e, e->succs[0], moves);
        bool tests_reg = word >> 24 != 0x54;
        for (const PMove& m : moves)
            if (m.dst < 0 || is_slot(m.src) || (tests_reg && m.dst == i32(word & 31)) || live_at_entry(m.dst, other)
                || any_of(leaving, [&](const PMove& l) { return l.src == m.dst; }))
                return false;
        if (tests_reg && (word & 31) >= S0 && (word & 31) <= S2) return false;
        parallel(moves);
        fwd_[e->id] = fwd_[e->succs[0]->id];
        return true;
    }
    void cond_branch(Inst* i) {
        Block* blk = i->block;
        Block* t = blk->succs[0];
        Block* f = blk->succs[1];
        Inst* c = i->ops[0];
        u32 word, inverse;
        auto reaches = [&](const Block* to) { return test_reaches(blk, to) && (!latch_edge(blk, to) || test_reaches(blk, to->succs[0])); };
        bool near = long_ || (reaches(t) && reaches(f));
        Inst* zero_test = nullptr;
        Inst* sign_test = nullptr;
        if (skip_[c->id] == Fold::Fused && is_int_compare(c->op) && c->ops[1]->is_const(0)
            && skip_[c->ops[0]->id] != Fold::Operand && skip_[c->ops[0]->id] != Fold::Fused) {
            if (c->op == Op::Eq || c->op == Op::Ne || c->op == Op::Ule || c->op == Op::Ugt) zero_test = c->ops[0];
            else if ((c->op == Op::Slt || c->op == Op::Sge) && near
                     && (c->ops[0]->ty == Ty::I32 || c->ops[0]->ty == Ty::I64))
                sign_test = c->ops[0];
        }
        Inst* bit_test = skip_[c->id] == Fold::Fused && (c->op == Op::Eq || c->op == Op::Ne) && c->ops[1]->is_const(0)
                && skip_[c->ops[0]->id] == Fold::Operand && near
            ? c->ops[0] : nullptr;
        i32 bit = -1;
        bool clear = c->op == Op::Eq;
        if (skip_[c->id] == Fold::Fused && is_int_compare(c->op) && near && c->ops[1]->op == Op::Const && c->ops[1]->imm > 0) {
            bool below = c->op == Op::Slt || c->op == Op::Ult || c->op == Op::Sle || c->op == Op::Ule;
            bool strict = c->op == Op::Slt || c->op == Op::Ult || c->op == Op::Sge || c->op == Op::Uge;
            u64 k = u64(c->ops[1]->imm) + !strict;
            Inst* x = c->ops[0];
            bool is_signed = c->op >= Op::Slt && c->op <= Op::Sge;
            if ((below || (c->op != Op::Eq && c->op != Op::Ne)) && std::has_single_bit(k) && !(is_signed && k >> (sf_of(x->ty) ? 63 : 31))
                && skip_[x->id] == Fold::None && maybe_set(x) < 2 * k)
                bit = std::countr_zero(k), bit_test = x, clear = below;
        }
        if (bit_test && bit < 0) {
            Inst* a = bit_test->ops[0];
            Inst* m = bit_test->ops[1];
            if (a->op == Op::Const) swap(a, m);
            if (m->op == Op::Const && std::has_single_bit(u64(m->imm)) && (bit_test->ty == Ty::I64 || m->imm < (i64{1} << 31)))
                bit = std::countr_zero(u64(m->imm)), bit_test = a;
        }
        if (bit >= 0) {
            u32 r = R(bit_test, S0);
            word = clear ? tbz(r, u32(bit), 0) : tbz(r, u32(bit), 0) | 1u << 24;
            inverse = word ^ 1u << 24;
        } else if (zero_test) {
            u32 r = R(zero_test, S0), sf = sf_of(zero_test->ty);
            word = c->op == Op::Eq || c->op == Op::Ule ? cbz(sf, r, 0) : cbnz(sf, r, 0), inverse = word ^ 1u << 24;
        } else if (sign_test) {
            u32 r = R(sign_test, S0);
            word = tbz(r, sign_test->ty == Ty::I64 ? 63 : 31, 0) | (c->op == Op::Slt ? 1u << 24 : 0);
            inverse = word ^ 1u << 24;
        } else if (skip_[c->id] == Fold::Fused) {
            Cond cc = compare(c);
            word = b_cond(cc, 0), inverse = b_cond(invert(cc), 0);
        } else {
            u32 r = R(c, S0), sf = sf_of(c->ty);
            word = cbnz(sf, r, 0), inverse = cbz(sf, r, 0);
        }
        leave_flags(blk);
        bool first = f_.block_freq.size() == f_.blocks.size() && freq_of(f_, f).freq > freq_of(f_, t).freq;
        if (!hoist_latch_moves(blk, first ? f : t, first ? t : f, word)) hoist_latch_moves(blk, first ? t : f, first ? f : t, word);
        if (next_block(blk) == fwd_[t->id]) return cond_jump(f, inverse);
        cond_jump(t, word);
        jump(blk, f);
    }

    struct Addr {
        u32 base;
        u8 shift = 0;
        u8 extend = 3;
        bool near = false;
        i64 off = 0;
        i64 post = 0;
        i32 index = -1;
        i32 global = -1;
    };
    bool literal_load(const Inst* u, const Inst* g) const {
        return u->op == Op::Load && u->ops[0] == g && access_log2(u) >= 2 && mod_.globals[g->imm].align >= 4 && near_data(i32(g->imm), false);
    }
    bool paged(const Inst* g) const {
        return g->op == Op::GlobalAddr && g->imm >= 0 && !tls_global(g)
            && (skip_[g->id] == Fold::Remat || skip_[g->id] == Fold::Page);
    }
    Addr page(const Inst* g, i64 k) {
        if (near_data(i32(g->imm), false) && u64(k) <= mod_.globals[g->imm].size) return {.base = S1, .near = true, .off = k, .global = i32(g->imm)};
        out_.data.push_back({u32(a_.pos()), i32(g->imm), k, false, RelocKind::A64AdrPage21});
        a_.ins(0x90000000u | S1);
        Addr r{S1};
        r.global = i32(g->imm), r.off = k;
        return r;
    }
    Inst* post_add(const Inst* a, const Inst* reader) const {
        if (!optimized_ || skip_[a->id] != Fold::None || uses_[a->id].size() < 2 || uses_[a->id].size() > 16) return nullptr;
        Inst* u = nullptr;
        Inst* add = nullptr;
        for (Inst* x : uses_[a->id]) {
            if (mem_user(x, a)) {
                if (!u || pos_[x->id] > pos_[u->id]) u = x;
            } else if (x->op == Op::Add && skip_[x->id] == Fold::None && !add) {
                add = x;
            } else if (skip_[x->id] != Fold::Address || x->ops[1]->op != Op::Const) {
                return nullptr;
            }
        }
        if (!u || !add || u != reader || add->ops[0] != a || add->ops[1]->op != Op::Const || add->ty != Ty::I64 || add->block != u->block
            || pos_[add->id] <= pos_[u->id])
            return nullptr;
        for (Inst* x : uses_[a->id]) {
            auto before = [&](const Inst* y) { return y == u || (y->block == u->block && pos_[y->id] < pos_[u->id]); };
            if (x != add && !(mem_user(x, a) ? before(x) : std::ranges::all_of(uses_[x->id], before))) return nullptr;
        }
        i64 k = add->ops[1]->imm;
        i32 l = loc_[a->id];
        return k != 0 && !intervals_[a->id].saved && (home_loc_.empty() || home_loc_[a->id] == l) && k >= -256 && k < 256 && l >= 0 && l < V && loc_[add->id] == l ? add : nullptr;
    }
    Addr address(const Inst* reader) {
        Inst* a = reader->ops[0];
        if (Inst* add = post_add(a, reader)) {
            post_[add->id] = true;
            Addr r{u32(loc_[a->id])};
            r.post = add->ops[1]->imm;
            return r;
        }
        if (skip_[a->id] == Fold::Remat && a->op == Op::Alloca) return {.base = SP, .off = alloca_off_[a->id]};
        if (paged(a)) return page(a, 0);
        if (skip_[a->id] != Fold::Address) {
            Addr r{Rn(a, S1)};
            if (page_only_[a->id]) r.global = i32(a->imm);
            return r;
        }
        Inst* base = a->ops[0];
        Inst* x = a->ops[1];
        bool konst = x->op == Op::Const && skip_[x->id] == Fold::Remat;
        if (konst && paged(base)) return page(base, x->imm);
        Addr r = base->op == Op::Alloca && skip_[base->id] == Fold::Remat ? Addr{.base = SP, .off = alloca_off_[base->id]} : Addr{Rn(base, S1)};
        if (konst) {
            r.off += x->imm;
            return r;
        }
        if (skip_[x->id] != Fold::None && x->op == Op::Shl) r.shift = u32(x->ops[1]->imm), x = x->ops[0];
        if (skip_[x->id] == Fold::Index) r.extend = x->op == Op::SExt ? 6 : 2, x = x->ops[0];
        r.index = i32(R(x, S2));
        return r;
    }
    void access(u32 size, u32 opc, bool fp, u32 rt, const Addr& m) {
        if (m.near) {
            bool literal = (opc & 1 || (opc == 2 && size == 2 && !fp)) && size >= 2 && opc != 3 && mod_.globals[m.global].align >= 4 && !(m.off & 3);
            out_.data.push_back({u32(a_.pos()), m.global, m.off, false, literal ? RelocKind::A64Literal19 : RelocKind::A64Adr21});
            if (literal) return a_.ins((opc == 2 ? 0x98000000u : 0x18000000u | (size - 2) << 30 | u32{fp} << 26) | rt);
            a_.ins(adr(m.base, 0));
            return a_.ins(ldst_uimm(size, opc, fp, rt, m.base, 0));
        }
        if (m.global >= 0) {
            bool aligned = mod_.globals[m.global].align >= (1u << size) && !(m.off & ((i64{1} << size) - 1));
            out_.data.push_back({u32(a_.pos()), m.global, m.off, false, RelocKind::A64Lo12});
            if (!aligned) a_.ins(add_imm(1, m.base, m.base, 0));
            return a_.ins(ldst_uimm(size, opc, fp, rt, m.base, 0));
        }
        if (m.post) {
            if (rt == m.base && !fp) fatal("internal: a64: post-index into its base");
            return a_.ins((ldst_uimm(size, opc, fp, rt, m.base, 0) & ~(1u << 24)) | (u32(m.post) & 0x1FF) << 12 | 1u << 10);
        }
        if (m.index < 0) return mem_access(size, opc, fp, rt, m.base, m.off);
        a_.ins(ldst_reg(size, opc, fp, rt, m.base, u32(m.index), m.shift != 0, m.extend));
    }

    void bit_mask(Inst* i, Inst* a) {
        u32 sf = sf_of(i->ty);
        Inst* z = a->ops[a->ops[0]->is_const(1)];
        u32 k = 0;
        if (skip_[z->id] == Fold::Operand) k = u32(z->ops[1]->imm) & (sf ? 63 : 31), z = z->ops[0];
        u32 d = D(i, S0);
        a_.ins(sbfm(sf, d, R(z, S0), k, k));
        done(i, d);
    }
    static i32 extend_of(const Inst* v) {
        switch (v->op) {
            case Op::ZExt8: return 0;
            case Op::ZExt16: return 1;
            case Op::ZExt: return 2;
            case Op::SExt8: return 4;
            case Op::SExt16: return 5;
            case Op::SExt: return 6;
            default: return -1;
        }
    }
    void add_sub_operand(bool sub, u32 sf, u32 d, const Inst* x, const Inst* y) {
        const Inst* z = extend_of(y) >= 0 ? y : y->ops[0];
        if (skip_[z->id] == Fold::Operand && extend_of(z) >= 0) {
            u32 rx = Rn(x, S0), rz = R(z->ops[0], S1), k = z == y ? 0 : u32(y->ops[1]->imm);
            return a_.ins(add_ext(sub, d, rx, rz, u32(extend_of(z)), k, sf));
        }
        u32 rx = R(x, S0), rz = R(z, S1);
        auto [kind, amt] = shift_of(y);
        a_.ins(sub ? sub_reg(sf, d, rx, rz, kind, amt) : add_reg(sf, d, rx, rz, kind, amt));
    }
    static bool fits_word(const Inst* v, bool sign) {
        switch (v->op) {
            case Op::SExt: case Op::SExt8: case Op::SExt16: return sign;
            case Op::ZExt: return !sign;
            case Op::ZExt8: case Op::ZExt16: return true;
            case Op::Const: return sign ? v->imm == i64(i32(v->imm)) : v->imm == i64(u32(v->imm));
            case Op::Load: return v->mem != Ty::None && !is_fp(v->mem) && ty_size(v->mem) <= 4 && (v->mem_signed ? sign : !sign || ty_size(v->mem) < 4);
            case Op::And: return any_of(v->ops, [](const Inst* o) { return o->op == Op::Const && u64(o->imm) < 1u << 31; });
            case Op::Shr: return v->ops[1]->op == Op::Const && (v->ops[1]->imm & 63) > 32;
            default: return false;
        }
    }
    void multiply(const Inst* m, u32 sf, u32 d, bool sub, const Inst* c) {
        const Inst* x = m->ops[0];
        const Inst* y = m->ops[1];
        u32 a = R(skip_[x->id] == Fold::Operand ? x->ops[0] : x, S0), b = R(skip_[y->id] == Fold::Operand ? y->ops[0] : y, S1), ra = c ? R(c, S2) : ZR;
        u32 w = sub ? msub(sf, d, a, b, ra) : madd(sf, d, a, b, ra);
        if (sf && fits_word(x, true) && fits_word(y, true)) w |= 1u << 21;
        else if (sf && fits_word(x, false) && fits_word(y, false)) w |= 5u << 21;
        a_.ins(w);
    }
    static bool low_ones(const Inst* c, u32& n) {
        n = u32(std::countr_one(u64(c->imm)));
        return c->op == Op::Const && c->imm > 0 && std::has_single_bit(u64(c->imm) + 1);
    }
    const Inst* field_source(const Inst* u) const {
        const Inst* s = u->op == Op::And && u->ops[0]->op == Op::Const ? u->ops[1] : u->ops[0];
        return skip_[s->id] == Fold::Low && s->op == Op::Trunc ? s->ops[0] : s;
    }
    static u32 bitfield(const Inst* u, const Inst* i) {
        u32 sf = sf_of(i->ty), w = sf ? 64 : 32, n = 0, narrow = u->op == Op::ZExt8 || u->op == Op::SExt8 ? 8 : u->op == Op::ZExt16 || u->op == Op::SExt16 ? 16 : 0;
        bool shr = i->op == Op::Shr || i->op == Op::Sar;
        if (((shr || i->op == Op::Shl) && i->ops[1]->op != Op::Const) || (i->ty != Ty::I32 && i->ty != Ty::I64)) return 0;
        u32 k = shr || i->op == Op::Shl ? u32(i->ops[1]->imm) & (w - 1) : 0;
        if (narrow && shr) {
            if (k + narrow > w) return 0;
            bool sign = u->op == Op::SExt8 || u->op == Op::SExt16;
            if (sign && sf && !sf_of(u->ty)) return 0;
            return sign ? sbfm(1, 0, 0, k, k + narrow - 1) & ~((sf_of(u->ty) ^ 1) * 0x80400000u) : ubfm(sf, 0, 0, k, k + narrow - 1);
        }
        if (u->op == Op::SExt && i->op == Op::Sar && !sf) return sbfm(1, 0, 0, k, 31);
        if (u->op == Op::SExt && i->op == Op::Shl && !sf) return sbfm(1, 0, 0, (64 - k) & 63, 31 - k);
        if (u->op == Op::SExt && (i->op == Op::SExt8 || i->op == Op::SExt16) && !sf) return sbfm(1, 0, 0, 0, i->op == Op::SExt8 ? 7 : 15);
        if (u->op == Op::And && (shr || i->op == Op::Shl)) {
            const Inst* c = u->ops[u->ops[1]->op == Op::Const];
            if (c->op != Op::Const) return 0;
            if (shr) return low_ones(c, n) && k + n <= w ? ubfm(sf, 0, 0, k, k + n - 1) : 0;
            if (u->ty != i->ty) return 0;
            u64 m = (sf ? u64(c->imm) : u64(u32(c->imm))) >> k;
            return k && m && std::has_single_bit(m + 1) && u64(c->imm) << (64 - k) == 0 ? ubfm(sf, 0, 0, w - k, u32(std::countr_one(m)) - 1) : 0;
        }
        bool shifts = u->op == Op::Shl || u->op == Op::Shr || u->op == Op::Sar;
        if (!shifts || u->ty != i->ty || u->ops[1]->op != Op::Const || u->ops[0] != i) return 0;
        u32 s = u32(u->ops[1]->imm) & (w - 1);
        if (i->op == Op::Shl && u->op != Op::Shl)
            return u->op == Op::Sar ? sbfm(sf, 0, 0, (s - k) & (w - 1), w - 1 - k) : ubfm(sf, 0, 0, (s - k) & (w - 1), w - 1 - k);
        if (u->op != Op::Shl || !s) return 0;
        if (extend_of(i) >= 0) n = i->op == Op::ZExt || i->op == Op::SExt ? 32 : i->op == Op::ZExt8 || i->op == Op::SExt8 ? 8 : 16;
        else if (i->op != Op::And || (i->ops[0]->op == Op::Const && i->ops[1]->op == Op::Const) || !(low_ones(i->ops[1], n) || low_ones(i->ops[0], n))) return 0;
        n = std::min(n, w - s);
        return extend_of(i) >= 4 ? sbfm(sf, 0, 0, w - s, n - 1) : ubfm(sf, 0, 0, w - s, n - 1);
    }
    static u64 maybe_set(const Inst* v, int depth = 0) {
        u64 all = sf_of(v->ty) ? ~u64{0} : 0xFFFFFFFFu;
        auto in = [&](usize k) { return maybe_set(v->ops[k], depth + 1); };
        if (v->op == Op::Const) return u64(v->imm) & all;
        if (depth > 5) return all;
        u32 k = v->ops.size() == 2 && v->ops[1]->op == Op::Const ? u32(v->ops[1]->imm) & (sf_of(v->ty) ? 63 : 31) : 64;
        switch (v->op) {
            case Op::And: return in(0) & in(1);
            case Op::Or:
            case Op::Xor: return in(0) | in(1);
            case Op::Shr: return k < 64 ? in(0) >> k : all;
            case Op::ZExt: return in(0);
            case Op::ZExt8: return in(0) & 0xFF;
            case Op::ZExt16: return in(0) & 0xFFFF;
            case Op::Trunc: return in(0) & all;
            case Op::Select: {
                const Inst* c = v->ops[0];
                u64 x = in(1), y = in(2);
                bool least = ((c->op == Op::Ult || c->op == Op::Ule) && c->ops[0] == v->ops[1] && c->ops[1] == v->ops[2])
                    || ((c->op == Op::Ugt || c->op == Op::Uge) && c->ops[0] == v->ops[2] && c->ops[1] == v->ops[1]);
                if (!least) return x | y;
                u64 m = std::min(x, y);
                return m ? ~u64{0} >> std::countl_zero(m) & all : 0;
            }
            case Op::URem: return v->ops[1]->is_const() && v->ops[1]->imm > 0 ? ~u64{0} >> std::countl_zero(u64(v->ops[1]->imm)) & all : all;
            case Op::Shl: return k < 64 ? in(0) << k & all : all;
            case Op::Load:
                return v->mem != Ty::None && !v->mem_signed && !is_fp(v->mem) && ty_size(v->mem) < 8 ? all & ((u64{1} << 8 * ty_size(v->mem)) - 1) : all;
            case Op::Syscall:
                return is_asm(v, AsmOp::AtomicLoad) && (asm_arg(v) & 15) < 8 ? all & ((u64{1} << 8 * (asm_arg(v) & 15)) - 1) : all;
            default: return is_compare(v->op) || v->op == Op::Ovf ? 1 : all;
        }
    }
    template <class Own, class Plain>
    bool merge_bits(Inst* i, Own&& own, Plain&& plain, Insert& n, Vec<Inst*>& folds) const {
        u32 sf = sf_of(i->ty), w = sf ? 64 : 32;
        auto amount = [&](const Inst* s) { return s->ops[1]->op == Op::Const ? u32(s->ops[1]->imm) & (w - 1) : 0; };
        Inst *p = i->ops[0], *q = i->ops[1];
        if (p == q) return false;
        if (p->op == Op::Shr) swap(p, q);
        if (p->op == Op::Shl && q->op == Op::Shr && own(p) && own(q) && amount(p) && amount(p) + amount(q) == w && plain(p->ops[0]) && plain(q->ops[0])) {
            folds = {p, q};
            n = {p->ops[0], q->ops[0], u8(amount(q))};
            return true;
        }
        if (i->op != Op::Or) return false;
        u64 all = sf ? ~u64{0} : 0xFFFFFFFFu;
        for (int k = 0; k < 2; ++k, swap(p, q)) {
            if (p->op != Op::And || p->ops[1]->op != Op::Const || !own(p) || !own(q) || !plain(p->ops[0])) continue;
            u64 field = ~u64(p->ops[1]->imm) & all;
            if (!field) continue;
            u32 at = u32(std::countr_zero(field)), n1 = 64 - u32(std::countl_zero(field)) - at;
            if ((field >> at) != ~u64{0} >> (64 - n1)) continue;
            Inst* v = q;
            folds = {p, q};
            bool shifted = at == 0;
            if (v->op == Op::And && v->ops[1]->op == Op::Const && (u64(v->ops[1]->imm) & all) == field) {
                v = v->ops[0];
                if (at) {
                    if (v->op != Op::Shl || amount(v) != at || !own(v)) continue;
                    folds.push_back(v), v = v->ops[0], shifted = true;
                }
            } else {
                if (at) {
                    if (v->op != Op::Shl || amount(v) != at) continue;
                    v = v->ops[0], shifted = true;
                }
                if (at + n1 == w) {
                } else if (v->op == Op::And && v->ops[1]->op == Op::Const && (u64(v->ops[1]->imm) & all) == field >> at && (v == q || own(v))) {
                    if (v != q) folds.push_back(v);
                    v = v->ops[0];
                } else if (((v->op == Op::ZExt8 && n1 == 8) || (v->op == Op::ZExt16 && n1 == 16)) && (v == q || own(v)) && v->ops[0]->ty == i->ty) {
                    if (v != q) folds.push_back(v);
                    v = v->ops[0];
                } else continue;
            }
            if (!shifted || v == q || v == p || !plain(v)) continue;
            n = {p->ops[0], v, u8(at), u8(n1)};
            return true;
        }
        folds.clear();
        return false;
    }
    bool insert_bits(Inst* i) {
        const Insert& n = inserts_[insert_of_[i->id]];
        if (!n.base) return false;
        u32 sf = sf_of(i->ty), d = D(i, S0), rb = R(n.base, S0), rf = R(n.from, S1);
        if (n.width) {
            u32 to = d == rf ? S2 : d, w = sf ? 64 : 32;
            if (to != rb) a_.ins(mov_reg(sf, to, rb));
            a_.ins(bfm(sf, to, rf, (w - n.shift) % w, n.width - 1u));
            if (to != d) a_.ins(mov_reg(sf, d, to));
            return done(i, d), true;
        }
        a_.ins(extr(sf, d, rb, rf, n.shift));
        done(i, d);
        return true;
    }
    bool move_bits(Inst* u) {
        const Inst* i = field_source(u);
        if (skip_[i->id] != Fold::Operand) return false;
        u32 w = bitfield(u, i);
        if (!w) return false;
        u32 d = D(u, S0);
        a_.ins(w | R(i->ops[i->op == Op::And && i->ops[0]->op == Op::Const], S0) << 5 | d);
        done(u, d);
        return true;
    }
    static u32 step_shift(const Inst* m) {
        const Inst* c = m->ops[1];
        if (m->op != Op::Mul || c->op != Op::Const || m->ops[0]->op == Op::Const || (c->imm < 3 && c->imm > -3)) return 0;
        u64 step = c->imm < 0 ? 1 - u64(c->imm) : u64(c->imm) - 1;
        return std::has_single_bit(step) ? u32(std::countr_zero(step)) : 0;
    }
    bool adds_shifted(const Inst* m) const {
        if (!step_shift(m)) return false;
        if (!m->block || !m->block->loop_depth || uses_[m->id].size() != 1) return true;
        const Inst* u = uses_[m->id][0];
        return u->ty != m->ty || !(u->op == Op::Add || (u->op == Op::Sub && u->ops[1] == m)) || u->ops[0] == u->ops[1];
    }
    static Pair<u32, u32> shift_of(const Inst* s) {
        u32 mask = sf_of(s->ty) ? 63 : 31, amt = u32(s->ops[1]->imm) & mask;
        if (s->op == Op::Rotl) return {3, (0 - amt) & mask};
        return {s->op == Op::Shl ? 0 : s->op == Op::Shr ? 1 : 2, amt};
    }
    void int_binary(Inst* i) {
        if (i->op == Op::Sub && i->ops[0]->is_const(0) && skip_[i->ops[1]->id] == Fold::Operand && i->ops[1]->op == Op::And)
            return bit_mask(i, i->ops[1]);
        if (insert_bits(i)) return;
        if ((i->op == Op::And || i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) && move_bits(i)) return;
        u32 sf = sf_of(i->ty);
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        if (is_commutative(i->op) && x->op == Op::Const && y->op != Op::Const) swap(x, y);
        if (is_commutative(i->op) && i->op != Op::Mul && (skip_[x->id] == Fold::Operand || skip_[x->id] == Fold::Fused)) swap(x, y);
        u32 d = D(i, S0);
        if (skip_[y->id] == Fold::Fused) {
            Cond cc = compare(y->op == Op::ZExt ? y->ops[0] : y);
            u32 rx = R(x, S2);
            a_.ins(csinc(sf, d, rx, rx, invert(cc)));
            return done(i, d);
        }
        if (skip_[y->id] == Fold::Operand && y->op == Op::Mul) {
            multiply(y, sf, d, i->op == Op::Sub, x);
            return done(i, d);
        }
        if (skip_[y->id] == Fold::Operand && i->op != Op::Mul && i->op != Op::Rotl) {
            if (i->op == Op::Add || i->op == Op::Sub) {
                add_sub_operand(i->op == Op::Sub, sf, d, x, y);
                return done(i, d);
            }
            u32 rx = R(x, S0), rz = R(y->ops[0], S1);
            auto [kind, amt] = y->op == Op::Not ? Pair<u32, u32>{0, 0} : shift_of(y);
            Logic lop = i->op == Op::And ? Logic::And : i->op == Op::Or ? Logic::Orr : Logic::Eor;
            a_.ins(logic_reg(lop, sf, d, rx, rz, y->op == Op::Not, kind, amt));
            return done(i, d);
        }
        if (y->op == Op::Const) {
            i64 v = sf ? y->imm : i64(i32(y->imm));
            u32 w = sf ? 64 : 32;
            switch (i->op) {
                case Op::Add:
                case Op::Sub: {
                    if (v == INT64_MIN) break;
                    if (i->op == Op::Sub) v = -v;
                    if (!add_imm_ok(v) && !add_imm_ok(-v)) break;
                    u32 rx = Rn(x, S0);
                    bool neg = !add_imm_ok(v);
                    u64 a = u64(neg ? -v : v);
                    bool hi = a >= 4096;
                    u32 imm = u32(hi ? a >> 12 : a);
                    a_.ins(neg ? sub_imm(sf, d, rx, imm, hi) : add_imm(sf, d, rx, imm, hi));
                    return done(i, d);
                }
                case Op::And:
                case Op::Or:
                case Op::Xor: {
                    i32 n = bitmask_imm(u64(v), sf);
                    if (n < 0) break;
                    Logic op = i->op == Op::And ? Logic::And : i->op == Op::Or ? Logic::Orr : Logic::Eor;
                    a_.ins(logic_imm(op, sf, d, R(x, S0), u32(n)));
                    return done(i, d);
                }
                case Op::Shl:
                case Op::Shr:
                case Op::Sar:
                case Op::Rotl: {
                    u32 s = u32(v) & (w - 1);
                    u32 rx = R(x, S0);
                    a_.ins(i->op == Op::Shl   ? lsl_imm(sf, d, rx, s)
                           : i->op == Op::Shr ? lsr_imm(sf, d, rx, s)
                           : i->op == Op::Sar ? asr_imm(sf, d, rx, s)
                                              : ror_imm(sf, d, rx, (w - s) & (w - 1)));
                    return done(i, d);
                }
                default: break;
            }
        }
        if (i->op == Op::Mul) {
            if (u32 n = step_shift(i); n && skip_[i->ops[0]->id] != Fold::Operand) {
                u32 r = R(i->ops[0], S0);
                a_.ins(i->ops[1]->imm < 0 ? sub_reg(sf, d, r, r, 0, n) : add_reg(sf, d, r, r, 0, n));
                return done(i, d);
            }
            multiply(i, sf, d, false, nullptr);
            return done(i, d);
        }
        if (i->op == Op::Rotl && y->op == Op::Neg && skip_[y->id] == Fold::Operand) {
            u32 rx = R(x, S0);
            a_.ins(rorv(sf, d, rx, R(y->ops[0], S1)));
            return done(i, d);
        }
        u32 rx = R(x, S0), ry = R(y, S1);
        u32 w = 0;
        switch (i->op) {
            case Op::Add: w = add_reg(sf, d, rx, ry); break;
            case Op::Sub: w = sub_reg(sf, d, rx, ry); break;
            case Op::SDiv: w = sdiv(sf, d, rx, ry); break;
            case Op::UDiv: w = udiv(sf, d, rx, ry); break;
            case Op::SRem:
            case Op::URem:
                a_.ins(i->op == Op::SRem ? sdiv(sf, S2, rx, ry) : udiv(sf, S2, rx, ry));
                w = msub(sf, d, S2, ry, rx);
                break;
            case Op::And: w = logic_reg(Logic::And, sf, d, rx, ry); break;
            case Op::Or: w = logic_reg(Logic::Orr, sf, d, rx, ry); break;
            case Op::Xor: w = logic_reg(Logic::Eor, sf, d, rx, ry); break;
            case Op::Shl: w = lslv(sf, d, rx, ry); break;
            case Op::Shr: w = lsrv(sf, d, rx, ry); break;
            case Op::Sar: w = asrv(sf, d, rx, ry); break;
            case Op::Rotl:
                a_.ins(sub_reg(sf, S2, ZR, ry));
                w = rorv(sf, d, rx, S2);
                break;
            case Op::MulHS: w = smulh(d, rx, ry); break;
            case Op::MulHU: w = umulh(d, rx, ry); break;
            default: fatal("internal: a64: int_binary");
        }
        a_.ins(w);
        done(i, d);
    }

    Pair<const Inst*, i64> base_off(const Inst* a) const {
        if (skip_[a->id] == Fold::Address && a->ops[1]->op == Op::Const && skip_[a->ops[1]->id] == Fold::Remat
            && skip_[a->ops[0]->id] != Fold::Page)
            return {a->ops[0], a->ops[1]->imm};
        if (skip_[a->id] == Fold::None || (skip_[a->id] == Fold::Remat && a->op == Op::Alloca)) return {a, 0};
        return {nullptr, 0};
    }
    Inst* next_emitted(const Inst* i) const {
        const Vec<Inst*>& v = i->block->insts;
        if (at_ >= v.size() || v[at_] != i) fatal("internal: a64: next_emitted of an instruction not being emitted");
        for (usize k = at_ + 1; k < v.size(); ++k) {
            Inst* j = v[k];
            if (j->dead) continue;
            if (!seg_at_.empty() && !seg_at_[j->id].empty()) return nullptr;
            if (skip_[j->id] == Fold::None) return j;
        }
        return nullptr;
    }
    Inst* paired_ = nullptr;
    bool pair(Inst* i) {
        Inst* j = next_emitted(i);
        if (!j || j->op != i->op) return false;
        bool load = i->op == Op::Load;
        Inst* vi = load ? i : i->ops[1];
        Inst* vj = load ? j : j->ops[1];
        auto width = [&](const Inst* a, const Inst* v) -> i64 {
            Ty mem = a->mem == Ty::None ? v->ty : a->mem;
            if (mem != v->ty || (load && !live(a))) return 0;
            return mem == Ty::I64 || mem == Ty::F64 ? 8 : mem == Ty::I32 || mem == Ty::F32 ? 4 : 0;
        };
        i64 w = width(i, vi);
        if (!w || width(j, vj) != w || is_fp(vi->ty) != is_fp(vj->ty)) return false;
        auto [bi, oi] = base_off(i->ops[0]);
        auto [bj, oj] = base_off(j->ops[0]);
        if (!bi || bi != bj || (oj != oi + w && oj != oi - w) || bj == i) return false;
        i32 ri = load ? loc_[i->id] : loc_of(vi), rj = load ? loc_[j->id] : loc_of(vj);
        bool zi = !load && vi->is_const(0), zj = !load && vj->is_const(0);
        if ((!zi && ri < 0) || (!zj && rj < 0) || (load && ri == rj)) return false;
        bool down = oj < oi;
        u32 base;
        i64 off = down ? oj : oi;
        if (bi->op == Op::Alloca && skip_[bi->id] == Fold::Remat) base = SP, off += alloca_off_[bi->id];
        else if (i32 l = loc_of(bi); l >= 0 && l < V) base = u32(l);
        else return false;
        if (off % w || off < -64 * w || off > 62 * w || (load && (ri == i32(base) || rj == i32(base))))
            return false;
        bool fp = is_fp(vi->ty);
        auto reg = [&](i32 r, bool zero) { return zero ? ZR : u32(r >= V ? r - V : r); };
        u32 first = reg(ri, zi), second = reg(rj, zj);
        if (down) swap(first, second);
        if (!off && base != SP) note_pair(base, a_.pos()), stepped_[base].last = j;
        a_.ins(w == 8 ? ldstp(load, fp, 2, first, second, base, i32(off))
                      : ldstp_w(load, fp, first, second, base, i32(off)));
        paired_ = j;
        return true;
    }
    void load(Inst* i) {
        Ty mem = i->mem == Ty::None ? i->ty : i->mem;
        Addr m = address(i);
        if (is_fp(mem)) {
            if (is_fp(i->ty)) {
                u32 d = D(i, FS0);
                access(log2_size(mem), 1, true, d, m);
                if (i->ty != mem) a_.ins(mem == Ty::F32 ? fcvt_d_s(d, d) : fcvt_s_d(d, d));
                return done(i, d);
            }
            u32 d = D(i, S0);
            access(log2_size(mem), 1, false, d, m);
            return done(i, d);
        }
        u32 size = log2_size(mem);
        if (in_v(i->ty)) {
            u32 d = D(i, FS0);
            access(size, 1, true, d, m);
            return done(i, d);
        }
        u32 opc = 1;
        if (i->mem_signed && size < 3) opc = i->ty == Ty::I64 ? 2 : (size < 2 ? 3 : 1);
        u32 d = D(i, S0);
        access(size, opc, false, d, m);
        done(i, d);
    }
    void store(Inst* i) {
        Inst* v = i->ops[1];
        Ty mem = i->mem == Ty::None ? v->ty : i->mem;
        if (is_vec_ty(v->ty)) {
            u32 r = F(v, FS0);
            return access(4, 0, true, r, address(i));
        }
        if (is_fp(mem) && v->op == Op::FConst && (skip_[v->id] == Fold::Remat || v->ty != mem)) {
            u64 bits = fp_bits(v->fimm, mem == Ty::F32);
            if (bits) a_.mov_imm(1, S0, bits);
            access(log2_size(mem), 0, false, bits ? S0 : ZR, address(i));
            return;
        }
        if (is_fp(mem) && is_fp(v->ty)) {
            u32 r = F(v, FS0);
            if (v->ty != mem) {
                a_.ins(mem == Ty::F32 ? fcvt_s_d(FS0, r) : fcvt_d_s(FS0, r));
                r = FS0;
            }
            access(log2_size(mem), 0, true, r, address(i));
            return;
        }
        if (is_fp(v->ty) && loc_of(v) >= V) {
            access(log2_size(mem), 0, true, u32(loc_of(v) - V), address(i));
            return;
        }

        u32 r = R(v, S0);
        access(log2_size(mem), 0, false, r, address(i));
    }
    void mem_copy(Inst* i) {
        i64 n = i->imm;
        u32 dst, src;
        if (n >= 192) {
            move(S1, loc_of(i->ops[0]), i->ops[0]);
            move(S2, loc_of(i->ops[1]), i->ops[1]);
            a_.mov_imm(1, S0, u64(n / 32));
            usize loop = a_.pos();
            a_.ins(ldstp_q(true, 1, FS0, FS1, S2, 32));
            a_.ins(ldstp_q(false, 1, FS0, FS1, S1, 32));
            a_.ins(subs_imm(1, S0, S0, 1));
            a_.ins(b_cond(NE, i64(loop) - i64(a_.pos())));
            n %= 32;
            dst = S1, src = S2;
        } else {
            dst = Rn(i->ops[0], S1), src = Rn(i->ops[1], S2);
        }
        i64 o = 0;
        for (; o + 32 <= n; o += 32) {
            a_.ins(ldstp_q(true, 2, FS0, FS1, src, i32(o)));
            a_.ins(ldstp_q(false, 2, FS0, FS1, dst, i32(o)));
        }
        if (o + 16 <= n) {
            a_.ins(ldst_uimm(4, 1, true, FS0, src, u32(o)));
            a_.ins(ldst_uimm(4, 0, true, FS0, dst, u32(o)));
            o += 16;
        }
        for (u32 size = 3;; --size) {
            i64 w = i64{1} << size;
            for (; o + w <= n; o += w) {
                mem_access(size, 1, false, S0, src, o);
                mem_access(size, 0, false, S0, dst, o);
            }
            if (size == 0) break;
        }
    }

    void call(Inst* i) {
        if (!i->callee) fatal("internal: a64: call without a callee in {}", codegen_fn);
        save_before_call(i);
        bool tail = tail_call(i);
        Vec<PMove> moves;
        u32 n[3] = {};
        for (Inst* o : i->ops) {
            bool fp = in_v(o->ty);
            i32 r = next_arg(fp, n);
            if (r >= 0) {
                moves.push_back({fp ? V + r : r, loc_of(o), o});
                continue;
            }
            if (tail && incoming_[-1 - r] == o) continue;
            auto [base, off] = tail ? param_slot(-1 - r) : Pair<u32, i64>{SP, 8 * (-1 - r)};
            i32 l = loc_of(o);
            if (l >= V) mem_access(3, 0, true, u32(l - V), base, off);
            else mem_access(3, 0, false, R(o, S0), base, off);
        }
        parallel(moves);
        Inst* r = next_inst(i);
        bool host_int = target_os_macos && i->callee->undefined && i->ty == Ty::I32;
        if (tail) {
            epilogue(false);
            out_.calls.push_back({u32(a_.pos()), i->callee});
            a_.ins(b(0));
            tail_ret_ = r;
            return;
        }
        out_.calls.push_back({u32(a_.pos()), i->callee});
        a_.ins(bl(0));
        if (host_int) a_.ins(mov_reg(0, X0, X0));
        Inst* hi = next_inst(i);
        if (!hi || hi->op != Op::CallHi || hi->ops[0] != i || !live(hi)) hi = nullptr;
        Vec<PMove> results;
        if (i->ty != Ty::None && live(i)) results.push_back({loc_[i->id], result_reg(i, nullptr), i});
        if (hi) results.push_back({loc_[hi->id], result_reg(i, hi), hi});
        parallel(results);
        restore_after_call(i);
    }

    void clear_cache() {
        u32 ctr = S0, line = S1, p = S2;
        a_.ins(cmp_reg(1, 0, 1));
        usize skip = a_.pos();
        a_.ins(0);
        a_.ins(mrs_ctr(ctr));
        for (bool data : {true, false}) {
            a_.ins(ubfm(1, line, ctr, data ? 16 : 0, data ? 19 : 3));
            a_.ins(movz(1, p, 4));
            a_.ins(lslv(1, line, p, line));
            a_.ins(sub_imm(1, p, line, 1));
            a_.ins(logic_reg(Logic::And, 1, p, 0, p, true));
            usize loop = a_.pos();
            a_.ins(data ? dc_cvau(p) : ic_ivau(p));
            a_.ins(add_reg(1, p, p, line));
            a_.ins(cmp_reg(1, p, 1));
            a_.ins(b_cond(LO, i64(loop) - i64(a_.pos())));
            a_.ins(dsb_ish());
        }
        a_.ins(isb());
        a_.set(skip, b_cond(HS, i64(a_.pos()) - i64(skip)));
    }
    static constexpr i64 asm_acquire = 1 << 8, asm_release = 1 << 9, asm_full = 1 << 10, asm_stripped = 1 << 12;
    struct SlowAtomic {
        usize at, back;
        i64 order;
        u32 size, p, v, e, d;
        AsmOp k;
    };
    Vec<SlowAtomic> slow_;
    bool lse_held_ = false;
    void lse_test(u32 r) {
        out_.data.push_back({u32(a_.pos()), lse_global, 0, false, RelocKind::A64AdrPage21});
        a_.ins(0x90000000u | r);
        out_.data.push_back({u32(a_.pos()), lse_global, 0, false, RelocKind::A64Lo12});
        a_.ins(ldst_uimm(0, 1, false, r, r, 0));
    }
    void slow_atomic(const SlowAtomic& s) {
        i64 away = i64(a_.pos()) - i64(s.at);
        a_.set(s.at, long_ ? b(away) : cbz(0, s.e == X18 ? S0 : X18, away));
        if (!long_ && away >= i64{1} << 20) out_of_range = true;
        bool cas = s.k == AsmOp::AtomicCas, xchg = s.k == AsmOp::AtomicXchg;
        u32 st = X18, n = s.v, saved = ZR;
        if (!cas && !xchg) {
            n = s.p != S1 && s.v != S1 ? S1 : s.p != S2 && s.v != S2 ? S2 : ZR;
            if (n == ZR) n = saved = T0;
        } else if (s.e == X18) {
            st = s.p != S1 && s.v != S1 ? S1 : s.p != S2 && s.v != S2 ? S2 : ZR;
            if (st == ZR) st = saved = T0;
        }
        if (saved != ZR) a_.ins(ldst_pre(3, 0, false, saved, SP, -16));
        usize loop = a_.pos(), miss = 0;
        a_.ins(ldaxr(s.size, S0, s.p) & ~(s.order & asm_acquire ? 0 : 1u << 15));
        if (cas) {
            a_.ins(s.size < 2 ? add_ext(true, ZR, S0, s.e, s.size, 0) & ~(1u << 31) | 1u << 29 : cmp_reg(s.size == 3, S0, s.e));
            miss = a_.pos();
            a_.ins(b_cond(NE, 0));
        }
        switch (s.k) {
            case AsmOp::AtomicXadd: a_.ins(add_reg(1, n, S0, s.v)); break;
            case AsmOp::AtomicAnd: a_.ins(logic_reg(Logic::And, 1, n, S0, s.v)); break;
            case AsmOp::AtomicOr: a_.ins(logic_reg(Logic::Orr, 1, n, S0, s.v)); break;
            case AsmOp::AtomicXor: a_.ins(logic_reg(Logic::Eor, 1, n, S0, s.v)); break;
            default: break;
        }
        a_.ins(stlxr(s.size, st, n, s.p) & ~(s.order & asm_release ? 0 : 1u << 15));
        a_.ins(cbnz(0, st, i64(loop) - i64(a_.pos())));
        if (cas) a_.set(miss, b_cond(NE, i64(a_.pos()) - i64(miss)));
        if (cas && st == X18) a_.ins(movz(0, X18, 0));
        if (s.order & asm_full) a_.ins(dmb_ish());
        if (saved != ZR) a_.ins(ldst_post(3, 1, false, saved, SP, 16));
        if (s.d != S0) a_.ins(mov_reg(1, s.d, S0));
        a_.ins(b(i64(s.back) - i64(a_.pos())));
    }
    void in_place(Inst* i) {
        AsmOp k = asm_kind(i);
        switch (k) {
            case AsmOp::Pause: return a_.ins(yield());
            case AsmOp::Isb: return a_.ins(isb());
            case AsmOp::Nop: return a_.ins(nop());
            case AsmOp::Mfence: return a_.ins(asm_arg(i) ? dmb_ishld() : dmb_ish());
            case AsmOp::Barrier: return;
            default: break;
        }
        i64 arg = asm_arg(i);
        u32 size = u32(std::countr_zero(u64(arg & 15)));
        bool plain = arg & asm_plain_access;
        if (k == AsmOp::AtomicLoad) {
            bool fp = plain && is_fp(i->ty) && live(i);
            u32 d = !live(i) || (is_fp(i->ty) && !fp) ? S0 : D(i, fp ? FS0 : S0);
            if (plain) last_.at = SIZE_MAX, access(size, 1, fp, d, address(i)), last_.at = SIZE_MAX;
            else a_.ins(ldar(size, d, Rn(i->ops[0], S1)));
            return atomic_result(i, d, fp);
        }
        const Inst* val = i->ops.back();
        if (k == AsmOp::AtomicStore) {
            bool fp = plain && is_fp(val->ty) && loc_of(val) >= V;
            u32 v = fp ? F(val, FS0) : R(val, S0);
            if (plain) return last_.at = SIZE_MAX, access(size, 0, fp, v, address(i)), void(last_.at = SIZE_MAX);
            return a_.ins(stlr(size, v, Rn(i->ops[0], S1)));
        }
        u32 p = Rn(i->ops[k == AsmOp::AtomicCas], S1), v = R(val, S2);
        u32 d = live(i) && !is_fp(i->ty) ? D(i, S0) : S0, e = ZR;
        if (k == AsmOp::AtomicCas) {
            if (d == p || d == v) d = S0;
            e = R(i->ops[0], !a64_lse ? X18 : d);
        }
        SlowAtomic slow = {0, 0, arg, size, p, v, e, d, k};
        u32 weaker = (arg & asm_acquire ? 0 : 1u << 23) | (arg & asm_release ? 0 : 1u << 22);
        if (!a64_lse) {
            u32 t = e == X18 ? S0 : X18;
            if (t != X18 || !lse_held_) lse_test(t);
            lse_held_ = t == X18;
            if (long_) a_.ins(cbnz(0, t, 8));
            slow.at = a_.pos();
            a_.ins(long_ ? b(0) : cbz(0, t, 0));
        }
        switch (k) {
            case AsmOp::AtomicXchg: a_.ins(swpal(size, v, d, p) & ~weaker); break;
            case AsmOp::AtomicXadd: a_.ins(ldopal(LdOp::Add, size, v, d, p) & ~weaker); break;
            case AsmOp::AtomicOr: a_.ins(ldopal(LdOp::Set, size, v, d, p) & ~weaker); break;
            case AsmOp::AtomicXor: a_.ins(ldopal(LdOp::Eor, size, v, d, p) & ~weaker); break;
            case AsmOp::AtomicAnd:
                a_.ins(mvn(1, S0, v));
                a_.ins(ldopal(LdOp::Clr, size, S0, d, p) & ~weaker);
                break;
            case AsmOp::AtomicCas:
                if (e != d) a_.ins(mov_reg(1, d, e));
                a_.ins(casal(size, d, v, p) & ~((weaker >> 23) << 22 | (weaker >> 22 & 1) << 15));
                break;
            default: fatal("internal: a64: in_place in {}", codegen_fn);
        }
        if (!a64_lse) slow.back = a_.pos(), slow_.push_back(slow);
        atomic_result(i, d, false);
    }
    void atomic_result(Inst* i, u32 d, bool fp) {
        if (!live(i)) return;
        i32 l = loc_[i->id];
        if (fp) {
            if (l != i32(d) + V) move(l, i32(d) + V, i);
        } else if (l != i32(d)) {
            move(l, i32(d), i);
        }
    }

    void asm_op(Inst* i) {
        AsmOp k = asm_kind(i);
        i64 arg = asm_arg(i);
        usize n = i->ops.size();
        Vec<PMove> moves;
        Vec<u32> fp_regs;
        for (usize j = 0; j < n && j < 7; ++j) {
            i32 r = k == AsmOp::Syscall ? (j == 0 ? i32(X8) : i32(j - 1)) : i32(j);
            if (is_fp(i->ops[j]->ty)) fp_regs.push_back(u32(r)), r += V;
            moves.push_back({r, loc_of(i->ops[j]), i->ops[j]});
        }
        parallel(moves);
        for (u32 r : fp_regs) a_.ins(fmov_to_gpr(1, r, r));
        if (k == AsmOp::Syscall) {
            if constexpr (target_os_macos)
                fatal("internal: a64: a system-call instruction on macOS (in {})", codegen_fn);
            a_.ins(svc0());
            return asm_result(i);
        }
        u32 size = arg == 1 ? 0 : arg == 2 ? 1 : arg == 4 ? 2 : 3;
        switch (k) {
            case AsmOp::Trap: a_.ins(brk0() | 1000u << 5); break;
            case AsmOp::A64Word: a_.ins(u32(asm_arg(i))); break;
            case AsmOp::ClearCache: clear_cache(); break;
            case AsmOp::FrameAddr: a_.ins(mov_sp(X0, FP)); break;
            case AsmOp::ThreadPtr: target_os_macos ? thread_ptr(X0, S1) : a_.ins(mrs_tpidr(X0)); break;
            case AsmOp::ReturnAddr: a_.ins(ldst_uimm(3, 1, false, X0, FP, 8)); break;
            case AsmOp::AtomicNand: {
                usize loop = a_.pos();
                a_.ins(ldaxr(size, X0, 1));
                a_.ins(logic_reg(Logic::And, 1, T0, X0, 2));
                a_.ins(mvn(1, T0, T0));
                a_.ins(stlxr(size, T1, T0, 1));
                a_.ins(cbnz(0, T1, i64(loop) - i64(a_.pos())));
                a_.ins(dmb_ish());
                break;
            }
            case AsmOp::AtomicCas16:
                a_.ins(ldstp(true, false, 2, 4, 5, 2, 0));
                a_.ins(ldstp(true, false, 2, 6, 7, 3, 0));
                a_.ins(mov_reg(1, T0, 4));
                a_.ins(mov_reg(1, T1, 5));
                if (!a64_lse) {
                    lse_test(S0);
                    a_.ins(cbz(0, S0, 12));
                    a_.ins(caspal(4, 6, 1));
                    a_.ins(b(11 * 4));
                    a_.ins(ldaxp(4, 5, 1));
                    a_.ins(cmp_reg(1, 4, T0));
                    a_.ins(ccmp_reg(1, 5, T1, 0, EQ));
                    a_.ins(b_cond(NE, 16));
                    a_.ins(stlxp(S1, 6, 7, 1));
                    a_.ins(cbnz(0, S1, -5 * 4));
                    a_.ins(b(12));
                    a_.ins(stlxp(S1, 4, 5, 1));
                    a_.ins(cbnz(0, S1, -8 * 4));
                    a_.ins(dmb_ish());
                } else {
                    a_.ins(caspal(4, 6, 1));
                }
                a_.ins(logic_reg(Logic::Eor, 1, T0, T0, 4));
                a_.ins(logic_reg(Logic::Eor, 1, T1, T1, 5));
                a_.ins(logic_reg(Logic::Orr, 1, T0, T0, T1));
                a_.ins(ldstp(false, false, 2, 4, 5, 2, 0));
                a_.ins(cmp_imm(1, T0, 0));
                a_.ins(cset(0, X0, EQ));
                break;
            case AsmOp::Fenv:
                if ((arg & 7) > 3) fatal("a64: unsupported fenv operation %d in %s", int(arg & 7), codegen_fn);
                if (arg & 1) {
                    a_.ins(ldst_uimm(2, 1, false, T0, 1, 0));
                    a_.ins(arg & 2 ? msr_fpcr(T0) : msr_fpsr(T0));
                } else {
                    a_.ins(arg & 2 ? mrs_fpcr(T0) : mrs_fpsr(T0));
                    a_.ins(ldst_uimm(2, 0, false, T0, 1, 0));
                }
                a_.ins(movz(1, X0, 0));
                break;
            default:
                fatal("a64: unsupported asm operation %d in %s", int(k), codegen_fn);
        }
        asm_result(i);
    }
    void asm_result(Inst* i) {
        if (i->ty == Ty::None || !live(i)) return;
        if (is_fp(i->ty)) a_.ins(fmov_from_gpr(1, 0, X0));
        if (i->ty == Ty::I32 && asm_kind(i) == AsmOp::Syscall) a_.ins(mov_reg(0, X0, X0));
        move(loc_[i->id], is_fp(i->ty) ? V : 0, i);
    }

    const Inst* flags_of_ = nullptr;
    Cond flags_cc_ = AL;
    usize flags_at_ = SIZE_MAX;
    void select(Inst* i) {
        Inst* c = i->ops[0];
        if (skip_[c->id] == Fold::Fused && is_int_compare(c->op) && uses_[c->id].size() == 1 && !is_fp(i->ty) && c->ops[1]->is_const(0)
            && c->ops[0]->ty == i->ty && skip_[c->ops[0]->id] == Fold::None && (c->op == Op::Slt || c->op == Op::Sge)
            && i->ops[1 + (c->op == Op::Sge)]->is_const(0) && skip_[i->ops[1 + (c->op == Op::Slt)]->id] == Fold::None) {
            u32 sf = sf_of(i->ty), d = D(i, S0), rx = R(i->ops[1 + (c->op == Op::Slt)], S0);
            a_.ins(logic_reg(Logic::And, sf, d, rx, R(c->ops[0], S1), true, 2, sf ? 63 : 31));
            return done(i, d);
        }
        bool reuse = skip_[c->id] == Fold::Fused && c == flags_of_ && a_.pos() == flags_at_;
        Cond cc = reuse ? flags_cc_ : condition(c);
        select_on(i, cc);
        flags_of_ = c, flags_cc_ = cc, flags_at_ = a_.pos();
    }
    const Inst* held_[2] = {};
    usize held_at_ = SIZE_MAX;
    void select_on(Inst* i, Cond cc) {
        if (is_fp(i->ty)) {
            u32 d = D(i, FS0);
            u32 x = F(i->ops[1], FS1);
            a_.ins(fcsel(dbl_of(i->ty), d, x, F(i->ops[2], FS2), cc));
            return done(i, d);
        }
        u32 d = D(i, S0);
        Inst* x = i->ops[1];
        Inst* y = i->ops[2];
        if (skip_[x->id] == Fold::Operand && skip_[y->id] == Fold::Operand) {
            u32 sf = sf_of(i->ty), ra = R(x->ops[0], S1), rb = R(x->ops[1], S2);
            a_.ins(csneg(sf, S2, rb, rb, cc));
            a_.ins(x->op == Op::Add ? add_reg(sf, d, ra, S2) : sub_reg(sf, d, ra, S2));
            return done(i, d);
        }
        u32 sf = sf_of(i->ty);
        for (bool other : {false, true}) {
            Inst *a = other ? y : x, *b = other ? x : y;
            Cond on = other ? invert(cc) : cc;
            if (skip_[b->id] == Fold::Operand) {
                u32 ra = R(a, S1), rb = R(b->ops[0], S2);
                a_.ins(b->op == Op::Add ? csinc(sf, d, ra, rb, on) : b->op == Op::Not ? csinv(sf, d, ra, rb, on) : csneg(sf, d, ra, rb, on));
                return done(i, d);
            }
            if (b->op == Op::Const && skip_[a->id] != Fold::Operand && (a->op != Op::Const || a->imm == 0) && (b->imm == 1 || b->imm == -1)) {
                u32 ra = R(a, S1);
                a_.ins(b->imm == 1 ? csinc(sf, d, ra, ZR, on) : csinv(sf, d, ra, ZR, on));
                return done(i, d);
            }
        }
        if (int other = derived_arm(i)) {
            u32 k = R(i->ops[usize(3 - other)], S1);
            Cond on = other == 1 ? invert(cc) : cc;
            u64 a = u64(x->imm), b = u64(y->imm);
            a_.ins(other == 1 || b == a + 1 ? csinc(sf, d, k, k, on) : b == ~a ? csinv(sf, d, k, k, on) : csneg(sf, d, k, k, on));
            return done(i, d);
        }
        auto held = [&](const Inst* v) { return held_at_ != a_.pos() ? ZR : v == held_[0] ? S0 : v == held_[1] ? S1 : ZR; };
        u32 hx = held(x), hy = held(y);
        u32 rx = hx != ZR ? hx : R(x, hy != ZR ? S2 : S1);
        a_.ins(csel(sf, d, rx, hy != ZR ? hy : R(y, S2), cc));
        done(i, d);
    }

    void inst(Inst* i) {
        if (calls(i)) lse_held_ = false;
        if (i == paired_ || post_[i->id]) return;
        if (!woven_.empty() && woven_[i->id] == 1) return;
        if (i->op == Op::VMem && i->ops.size() > 1) return vector_fields(i);
        if (steps_pair(i)) return;
        if (is_vec_ty(i->ty) && i->op != Op::Load && i->op != Op::Phi && i->op != Op::Arg && i->op != Op::Call && i->op != Op::CallHi) {
            if (live(i)) vector(i);
            return;
        }
        if (is_compare(i->op) || i->op == Op::Ovf || chain_[i->id]) {
            if (!live(i)) return;
            if (i->op == Op::Slt && i->ops[1]->is_const(0) && skip_[i->ops[0]->id] == Fold::None && !is_fp(i->ops[0]->ty)) {
                u32 d = D(i, S0), r = R(i->ops[0], S0);
                a_.ins(lsr_imm(sf_of(i->ops[0]->ty), d, r, sf_of(i->ops[0]->ty) ? 63 : 31));
                return done(i, d);
            }
            Cond cc = compare(i);
            u32 d = D(i, S0);
            a_.ins(cset(0, d, cc));
            return done(i, d);
        }
        switch (i->op) {
            case Op::Arg:
            case Op::Phi: return;
            case Op::Alloca:
            case Op::Const:
            case Op::FConst:
            case Op::GlobalAddr:
            case Op::StrAddr: return value(i);
            case Op::Add:  case Op::Sub:  case Op::Mul:   case Op::SDiv:
            case Op::UDiv: case Op::SRem: case Op::URem:  case Op::And:
            case Op::Or:   case Op::Xor:  case Op::Shl:   case Op::Shr:
            case Op::Sar:  case Op::Rotl: case Op::MulHS: case Op::MulHU:
                if (live(i)) int_binary(i);
                if (i->op == Op::Sub) last_sub_ = i;
                return;
            case Op::Load:
                if (live(i) && !pair(i)) load(i);
                return;
            case Op::Store:
                if (!pair(i)) store(i);
                return;
            case Op::Call: call(i); return;
            case Op::Syscall:
                if (in_place_asm(i)) return in_place(i);
                save_before_call(i);
                asm_op(i);
                return restore_after_call(i);
            case Op::MemCopy: return mem_copy(i);
            case Op::Select:
                if (live(i)) select(i);
                return;
            case Op::Br:
                if (!pre_loads_.empty()) load_promoted(pre_loads_[i->block->id]);
                load_table_bases(i->block);
                if (!frame_join(i->block)) edge_moves(i->block, i->block->succs[0], true);
                if (wrap_ && framed_ && restore_at_[i->block->id]) epilogue(false);
                leave_flags(i->block);
                return jump(i->block, i->block->succs[0]);
            case Op::CallHi: return;
            case Op::CondBr: return cond_branch(i);
            case Op::Switch: return jump_table(i);
            case Op::Ret:
                if (i == tail_ret_) return;
                if (i->ops.size() == 2) {
                    Vec<PMove> moves = {{result_reg(i->ops[0], nullptr), loc_of(i->ops[0]), i->ops[0]},
                                        {result_reg(i->ops[0], i->ops[1]), loc_of(i->ops[1]), i->ops[1]}};
                    parallel(moves);
                } else if (!i->ops.empty()) {
                    move(result_reg(i->ops[0], nullptr), loc_of(i->ops[0]), i->ops[0]);
                }
                return epilogue();
            case Op::Unreachable: a_.ins(brk0()); return;
            case Op::VMem:
                if (is_prefetch(i)) {
                    static constexpr u32 level[] = {1, 4, 2, 0};
                    return a_.ins(prfm((i->imm & 4) << 2 | level[i->imm & 3], Rn(i->ops[0], S0)));
                }
                break;
            default:
                if (live(i)) unary(i);
                return;
        }
        fatal("internal: a64: cannot generate code for '{}' (in {})", op_name(i->op), codegen_fn);
    }
    static u32 splat_movi(const Inst* i, u32 rd) {
        const Inst* c = i->ops[0];
        if (c->op != Op::Const) return 0;
        u64 v = u64(c->imm);
        if (i->imm) return v ? 0 : vmovi_zero(rd);
        switch (i->mem == Ty::None ? c->ty : i->mem) {
            case Ty::I8: v = (v & 255) * 0x0101010101010101u; break;
            case Ty::I16: v = (v & 0xFFFF) * 0x0001000100010001u; break;
            case Ty::I32: v = (v & 0xFFFFFFFFu) * 0x0000000100000001u; break;
            case Ty::I64: break;
            default: return v ? 0 : vmovi_zero(rd);
        }
        return vmovi_for(v, rd);
    }
    static bool lane_mask(const Inst* m, int depth = 0) {
        if (m->op == Op::Eq || m->op == Op::Sgt || (m->op == Op::VOp && neon_is_compare(m->imm))) return true;
        if (depth > 4) return false;
        if (m->op == Op::Splat) return m->ops[0]->is_const(-1) || m->ops[0]->is_const(0);
        return (m->op == Op::And || m->op == Op::Or || m->op == Op::Xor) && lane_mask(m->ops[0], depth + 1)
            && lane_mask(m->ops[1], depth + 1);
    }
    i64 lane_splat(const Inst* c, u32 lane) const {
        u8 b[16];
        u32 w = 1u << lane;
        if (c->op == Op::VConst) std::memcpy(b, vconst_bytes(mod_, f_, c), 16);
        else if (c->op == Op::Splat && !c->imm && c->ops[0]->op == Op::Const && c->mem >= Ty::I8 && c->mem <= Ty::I64)
            for (u32 k = 0, n = ty_size(c->mem); k < 16; ++k) b[k] = u8(u64(c->ops[0]->imm) >> (8 * (k % n)));
        else return -1;
        u64 v = 0;
        std::memcpy(&v, b, w);
        for (u32 k = 0; k < 16; k += w)
            if (std::memcmp(b, b + k, w)) return -1;
        return v < 8 * w ? i64(v) : -1;
    }
    void vec_splat(Inst* i, u32 d) {
        Inst* x = i->ops[0];
        if (u32 w = splat_movi(i, d)) return a_.ins(w);
        Ty lane = i->mem == Ty::None ? x->ty : i->mem;
        u32 size = log2_size(lane);
        if (is_fp(x->ty)) {
            if (u32 r = F(x, FS1); i->imm == splat_low_zero) a_.ins(fp_unary(FpUnary::Mov, size == 3, d, r));
            else if (!i->imm) a_.ins(vdup_lane(size, d, r, 0));
            else if (r != d) a_.ins(vmov(d, r));
            return;
        }
        u32 r = R(x, S0);
        a_.ins(i->imm ? fmov_from_gpr(size == 3, d, r) : vdup_gpr(size, d, r));
    }
    static int halfwords(u64 v) {
        int zeros = 0, ones = 0;
        for (int k = 0; k < 4; ++k) zeros += (v >> 16 * k & 0xFFFF) == 0, ones += (v >> 16 * k & 0xFFFF) == 0xFFFF;
        return bitmask_imm(v, 1) >= 0 ? 1 : 4 - max(zeros, ones);
    }
    void vec_const(const Inst* i, u32 d) {
        u64 half[2];
        std::memcpy(half, vconst_bytes(mod_, f_, i), 16);
        if (u32 w = half[0] == half[1] ? vmovi_for(half[0], d) : 0) return a_.ins(w);
        if (i->imm >= 0 && halfwords(half[0]) + (half[0] == half[1] ? 0 : halfwords(half[1])) > 2) {
            data_addr(S0, i32(i->imm), false);
            return a_.ins(ldst_uimm(4, 1, true, d, S0, 0));
        }
        a_.mov_imm(1, S0, half[0]);
        if (half[0] == half[1]) return a_.ins(vdup_gpr(3, d, S0));
        a_.ins(fmov_from_gpr(1, d, S0));
        if (half[1]) a_.mov_imm(1, S1, half[1]);
        a_.ins(vins_d1(d, half[1] ? S1 : ZR));
    }
    void vec_shuffle(u32 d, u32 x, u32 y, u32 imm) {
        u32 pick[4];
        for (u32 k = 0; k < 4; ++k) pick[k] = imm >> (2 * k) & 3;
        if (x == y) {
            if (imm == 0xE4) return d == x ? void() : a_.ins(vmov(d, x));
            if (imm % 0x55 == 0) return a_.ins(vdup_lane(2, d, x, imm & 3));
            if (imm == 0x39 || imm == 0x4E || imm == 0x93) return a_.ins(vext(d, x, x, 4 * (imm & 3)));
            if (imm == 0xB1) return a_.ins(vrev64(2, d, x));
            if (imm == 0x1B) return a_.ins(vrev64(2, d, x)), a_.ins(vext(d, d, d, 8));
            if (imm == 0x50 || imm == 0xFA) return a_.ins(vpermute(2, imm == 0x50 ? 3 : 7, d, x, x));
            if (imm == 0xA0 || imm == 0xF5) return a_.ins(vpermute(2, imm == 0xA0 ? 2 : 6, d, x, x));
        }
        if (imm == 0x88 || imm == 0xDD) return a_.ins(vpermute(2, imm == 0x88 ? 1 : 5, d, x, y));
        if (imm == 0x44 || imm == 0xEE) return a_.ins(vpermute(3, imm == 0x44 ? 3 : 7, d, x, y));
        a_.ins(vdup_lane(2, FS2, x, pick[0]));
        for (u32 k = 1; k < 4; ++k)
            if (k > 1 ? x != y || pick[k] != pick[0] : pick[k] != pick[0]) a_.ins(vins_lane(2, FS2, k, k < 2 ? x : y, pick[k]));
        a_.ins(vmov(d, FS2));
    }
    void vec_blend(Inst* i, u32 d, u32 lane) {
        Inst* mk = i->ops[2];
        u32 y = F(i->ops[0], FS0), x = F(i->ops[1], FS1), m = F(mk, FS2);
        if (!lane_mask(mk)) a_.ins(vsign(lane, FS2, m)), m = FS2;
        if (d == y) return a_.ins(vbit(d, x, m));
        if (d == x) return a_.ins(vbif(d, y, m));
        if (d != m) a_.ins(vmov(d, m));
        a_.ins(vbsl(d, x, y));
    }
    static bool inserts_lane(const Inst* u, const Inst* s) {
        if (u->op != Op::VOp || neon_form(u->imm).kind != NeonForm::Insert || u->ops[1] != s || u->ops[0] == s || s->op != Op::Splat
            || s->imm || s->ops[0]->op == Op::Const || s->ops[0]->op == Op::FConst)
            return false;
        u32 mask = u32(u->imm >> vop_imm_shift) & 255, n = u32(std::popcount(mask));
        return std::has_single_bit(n) && n <= 4 && (mask >> std::countr_zero(mask)) == (1u << n) - 1 && std::countr_zero(mask) % n == 0
            && 2 * n <= ty_size(s->mem);
    }
    void vec_insert(Inst* i, u32 d) {
        u32 mask = u32(i->imm >> vop_imm_shift) & 255;
        Inst* s = i->ops[1];
        bool lane = skip_[s->id] == Fold::Operand, gpr = lane && !is_fp(s->ops[0]->ty);
        u32 x = F(i->ops[0], FS0), y = gpr ? R(s->ops[0], S0) : F(lane ? s->ops[0] : s, FS1), r = !gpr && d == y ? FS2 : d;
        if (!lane && d == y && d != x) y = x, r = x = d, mask ^= 255;
        if (r != x) a_.ins(vmov(r, x));
        for (u32 at = 0; at < 8;) {
            if (!(mask >> at & 1)) {
                ++at;
                continue;
            }
            u32 size = at % 4 == 0 && (mask >> at & 15) == 15 ? 3 : at % 2 == 0 && (mask >> at & 3) == 3 ? 2 : 1, to = at >> (size - 1);
            a_.ins(gpr ? vins_gpr(size, r, to, y) : vins_lane(size, r, to, y, lane ? 0 : to));
            at += 1u << (size - 1);
        }
        if (r != d) a_.ins(vmov(d, r));
    }
    void vec_shift(u32 lane, bool left, bool uns, u32 d, u32 x, u64 n) {
        u32 bits = 8u << lane;
        if (n == 0) return d == x ? void() : a_.ins(vmov(d, x));
        if (n >= bits && (left || uns)) return a_.ins(vmovi_zero(d));
        a_.ins(left ? vshl(lane, d, x, u32(n)) : vshr(uns, lane, d, x, u32(std::min<u64>(n, bits))));
    }
    template <class Emit>
    void vec_accumulate(u32 d, u32 acc, u32 x, u32 y, Emit emit) {
        u32 r = d == acc || (d != x && d != y) ? d : FS0;
        if (r == FS0 && d != FS0 && (x == FS0 || y == FS0)) r = FS2;
        if (r != acc) a_.ins(vmov(r, acc));
        emit(r);
        if (r != d) a_.ins(vmov(d, r));
    }
    static bool is_lane_mul(const Inst* m, Ty lane) {
        return m->op == Op::VOp && m->ty == Ty::V128 && (lane == Ty::I16 || lane == Ty::I32)
            && (m->imm & ~vop_vex) == x86_vop_pmull(lane == Ty::I16, false);
    }
    static NeonForm one_extend(const Inst* e) {
        NeonForm f = e->op == Op::VOp && e->ty == Ty::V128 ? neon_form(e->imm) : NeonForm{};
        return f.kind == NeonForm::Extend && f.to == f.lane + 1 ? f : NeonForm{};
    }
    static bool is_even_mul(const Inst* u) { return u->op == Op::VOp && u->ty == Ty::V128 && neon_form(u->imm).kind == NeonForm::MulEven; }
    static bool same_extends(const Inst* u) {
        NeonForm a = one_extend(u->ops[0]), b = one_extend(u->ops[1]);
        bool mul = is_even_mul(u);
        return a.kind != NeonForm::None && a.kind == b.kind && a.lane == b.lane && a.high == b.high && (mul || a.uns == b.uns)
            && a.to == (mul ? 3 : log2_size(u->mem));
    }
    static bool is_rotate(const Inst* u) {
        if (u->op != Op::Or || u->ty != Ty::V128) return false;
        const Inst *l = u->ops[0], *r = u->ops[1];
        if (l->op == Op::Shr) std::swap(l, r);
        return l->op == Op::Shl && r->op == Op::Shr && l->mem == u->mem && r->mem == u->mem && l->ops[1]->is_const()
            && r->ops[1]->is_const() && l->ops[1]->imm > 0 && r->ops[1]->imm > 0
            && l->ops[1]->imm + r->ops[1]->imm == i64(8 * ty_size(u->mem));
    }
    bool long_operands(const Inst* u) const {
        return u->ops.size() == 2 && skip_[u->ops[0]->id] == Fold::Operand && skip_[u->ops[1]->id] == Fold::Operand
            && one_extend(u->ops[0]).kind != NeonForm::None && one_extend(u->ops[1]).kind != NeonForm::None;
    }
    void long_op(const Inst* u, u32 opc, u32 d, u32 x, u32 y) {
        NeonForm f = one_extend(u->ops[1]);
        a_.ins(vlong(f.high, is_even_mul(u) ? neon_form(u->imm).uns : f.uns, f.lane, opc, d, x, y));
    }
    static bool narrows_shift(const Inst* u) {
        if (u->op != Op::VOp || u->ops.size() != 1) return false;
        NeonForm f = neon_form(u->imm);
        const Inst* x = u->ops[0];
        return f.kind == NeonForm::Narrow && f.lane == f.to + 1 && (x->op == Op::Shr || x->op == Op::Sar) && x->ty == Ty::V128
            && log2_size(x->mem) == f.lane && x->ops[1]->op == Op::Const && x->ops[1]->imm > 0 && x->ops[1]->imm <= 8 << f.to;
    }
    static bool is_complement(const Inst* x) {
        const Inst* k = x->op == Op::Xor && x->ty == Ty::V128 ? x->ops[1] : nullptr;
        return k && k->op == Op::Splat && !k->imm && k->ops[0]->op == Op::Const && k->ops[0]->imm == -1;
    }
    template <class Fold1>
    void fold_vector_extends(Inst* u, const Fold1& fold) {
        if (u->op == Op::FAbs && is_vec_ty(u->ty)) {
            Inst* x = u->ops[0];
            if (x->op == Op::FSub && x->block == u->block && skip_[x->id] == Fold::None && uses_[x->id].size() == 1
                && skip_[x->ops[0]->id] == Fold::None && skip_[x->ops[1]->id] == Fold::None)
                fold(x);
            return;
        }
        if (u->ty != Ty::V128 || u->ops.empty() || u->ops.size() > 2) return;
        auto only = [&](const Inst* e) {
            return e->block == u->block && skip_[e->id] == Fold::None
                && std::ranges::all_of(uses_[e->id], [&](const Inst* x) { return x == u; });
        };
        if (narrows_shift(u) && only(u->ops[0])) return fold(u->ops[0]);
        if (u->ops.size() != 2) return;
        if (u->op == Op::And || u->op == Op::Or)
            for (int k : {1, 0})
                if (is_complement(u->ops[k]) && u->ops[1 - k] != u->ops[k] && only(u->ops[k]) && skip_[u->ops[1 - k]->id] == Fold::None) return fold(u->ops[k]);
        if (is_rotate(u) && only(u->ops[0]) && only(u->ops[1])) return fold(u->ops[0]), fold(u->ops[1]);
        bool add = u->op == Op::Add || u->op == Op::Sub, mul = is_even_mul(u) || is_lane_mul(u, u->mem);
        if (!add && !mul) return;
        Inst *x = u->ops[0], *y = u->ops[1];
        if (same_extends(u) && only(x) && only(y)) {
            fold(x);
            if (y != x) fold(y);
            return;
        }
        if (!add || x == y) return;
        for (int k = 1; k >= int(u->op == Op::Sub); --k)
            if (NeonForm f = one_extend(u->ops[k]); f.kind != NeonForm::None && f.to == log2_size(u->mem) && only(u->ops[k]))
                return fold(u->ops[k]);
        if (u->op == Op::Sub && is_lane_mul(y, u->mem) && y->mem == u->mem && only(y) && skip_[x->id] == Fold::None
            && (long_operands(y) || (skip_[y->ops[0]->id] == Fold::None && skip_[y->ops[1]->id] == Fold::None)))
            return fold(y);
    }
    static bool adds_lanes(const Inst* i) {
        const Inst *a = i->ops[0], *b = i->ops[1];
        return a->op == Op::VLane && b->op == Op::VLane && a->ops[0] == b->ops[0] && a->ops[0]->ty == Ty::V2F64 && a->imm + b->imm == 1;
    }
    static bool is_bit_count(const Inst* m, Ty lane) {
        return m->op == Op::VOp && lane != Ty::I8 && neon_form(m->imm).kind == NeonForm::CountBits && neon_form(m->imm).lane == log2_size(lane);
    }
    static bool folds_in_add(const Inst* u, const Inst* m) {
        return u->op == Op::Add && u->ty == Ty::V128 && u->ops[0] != u->ops[1]
            && ((m->op == Op::VSad && u->mem == Ty::I64) || is_bit_count(m, u->mem) || is_lane_mul(m, u->mem) || (is_even_mul(m) && same_extends(m)));
    }
    void vec_op(Inst* i, u32 d) {
        NeonForm f = neon_form(i->imm);
        u32 imm = u32(i->imm >> vop_imm_shift) & 255;
        if (f.kind == NeonForm::Blend) return vec_blend(i, d, f.lane);
        if (f.kind == NeonForm::Insert) return vec_insert(i, d);
        if (f.kind == NeonForm::MulEven) {
            u32 r[2] = {FS1, FS2};
            if (long_operands(i)) return long_op(i, 12, d, F(i->ops[0]->ops[0], FS1), F(i->ops[1]->ops[0], FS2));
            for (usize k = 0; k < 2; ++k) a_.ins(vxtn(2, r[k], F(i->ops[k], r[k])));
            return a_.ins(vmull(false, f.uns, 2, d, r[0], r[1]));
        }
        if (long_operands(i)) return long_op(i, 12, d, F(i->ops[0]->ops[0], FS1), F(i->ops[1]->ops[0], FS2));
        if (f.kind == NeonForm::Narrow && skip_[i->ops[0]->id] == Fold::Operand)
            return a_.ins(vshift(false, 0, 16, (16u << f.to) - u32(i->ops[0]->ops[1]->imm), d, F(i->ops[0]->ops[0], FS0)));
        u32 x = F(i->ops[0], FS0), y = i->ops.size() > 1 ? i->ops[1] == i->ops[0] ? x : F(i->ops[1], FS1) : x;
        switch (f.kind) {
            case NeonForm::Bin: return a_.ins(vreg3(f.word, d, x, y));
            case NeonForm::Accumulate:
                if (f.to) return vec_accumulate(d, x, y, y, [&](u32 r) { a_.ins(f.word | y << 5 | r); });
                else {
                    u32 z = F(i->ops[2], FS2);
                    return vec_accumulate(d, x, y, z, [&](u32 r) { a_.ins(vreg3(f.word, r, y, z)); });
                }
            case NeonForm::Flip: return a_.ins(vreg3(f.word, d, y, x));
            case NeonForm::Shr:
            case NeonForm::Sar:
            case NeonForm::Shl: return vec_shift(f.lane, f.kind == NeonForm::Shl, f.uns, d, x, imm);
            case NeonForm::ShiftVar:
                if (i64 n = lane_splat(i->ops[1], f.lane); n >= 0) return vec_shift(f.lane, true, true, d, x, u64(n));
                return a_.ins(vsame(1, f.lane, 8, d, x, y));
            case NeonForm::ShiftNeg:
                if (i64 n = lane_splat(i->ops[1], f.lane); n >= 0) return vec_shift(f.lane, false, f.uns, d, x, u64(n));
                a_.ins(vneg(f.lane, FS2, y));
                return a_.ins(vsame(f.uns, f.lane, 8, d, x, FS2));
            case NeonForm::MulHigh:
                a_.ins(vmull(true, f.uns, f.lane, FS2, x, y));
                a_.ins(vmull(false, f.uns, f.lane, d, x, y));
                return a_.ins(vpermute(f.lane, 5, d, d, FS2));
            case NeonForm::Madd:
                a_.ins(vmull(false, false, 1, FS2, x, y));
                a_.ins(vmull(true, false, 1, d, x, y));
                return a_.ins(vsame(0, 2, 23, d, FS2, d));
            case NeonForm::ShiftNarrow: {
                const Inst* u = uses_[i->id].size() == 1 ? uses_[i->id][0] : nullptr;
                bool low = u && u->op == Op::VToInt && u->imm == i64(VToIntKind::Low64);
                u32 r = d == y && !low ? FS2 : d, by = (16u << f.lane) - u32(i->imm >> vop_imm_shift & 255);
                a_.ins(0x0F008400u | f.uns << 11 | by << 16 | x << 5 | r);
                if (!low) a_.ins(0x4F008400u | f.uns << 11 | by << 16 | y << 5 | r);
                return r == d ? void() : a_.ins(vmov(d, r));
            }
            case NeonForm::Pack: {
                u32 r = d == y ? FS2 : d, opc = f.uns ? 18 : 20;
                a_.ins(vmisc(false, f.uns, f.lane, opc, r, x));
                if (uses_[i->id].size() != 1 || uses_[i->id][0]->op != Op::VToInt || uses_[i->id][0]->imm != i64(VToIntKind::LowF64))
                    a_.ins(vmisc(true, f.uns, f.lane, opc, r, y));
                return r == d ? void() : a_.ins(vmov(d, r));
            }
            case NeonForm::Abs: return a_.ins(vabs(f.lane, d, x));
            case NeonForm::Extend:
                for (u32 k = f.lane; k < f.to; ++k) a_.ins(vxtl(f.uns, k, d, k == f.lane ? x : d, f.high));
                return;
            case NeonForm::Narrow:
                for (u32 k = f.lane; k > f.to; --k) a_.ins(vxtn(k - 1, d, k == f.lane ? x : d));
                return;
            case NeonForm::Bytes:
                if (const Inst* c = i->ops[1]; c->op == Op::VConst) {
                    const u8* sel = vconst_bytes(mod_, f_, c);
                    if (std::all_of(sel, sel + 16, [](u8 b) { return b < 16 || b >= 128; })) return a_.ins(vtbl(d, x, y));
                }
                a_.ins(vmovi(0, 14, 0x8F, FS2));
                a_.ins(vlogic(0, 0, FS2, FS2, y));
                return a_.ins(vtbl(d, x, FS2));
            case NeonForm::Align:
                if (imm >= 32) return a_.ins(vmovi_zero(d));
                if (imm < 16) return a_.ins(vext(d, y, x, imm));
                [[fallthrough]];
            case NeonForm::RightBytes:
                imm = f.kind == NeonForm::Align ? imm - 16 : std::min(imm, 16u);
                if (imm == 16) return a_.ins(vmovi_zero(d));
                a_.ins(vmovi_zero(FS2));
                return a_.ins(vext(d, x, FS2, imm));
            case NeonForm::LeftBytes:
                if (imm >= 16) return a_.ins(vmovi_zero(d));
                a_.ins(vmovi_zero(FS2));
                return imm ? a_.ins(vext(d, FS2, x, 16 - imm)) : a_.ins(vmov(d, x));
            case NeonForm::DupLane: return a_.ins(vdup_lane(f.lane, d, x, imm));
            case NeonForm::Reverse: return a_.ins(vmisc(true, f.to == 2, f.lane, 0, d, x));
            case NeonForm::SwapBytes:
                return a_.ins(f.lane == 3 ? vrev64(0, d, x) : vmisc(true, f.lane == 2, 0, f.lane == 2 ? 0 : 1, d, x));
            case NeonForm::CountBits:
                a_.ins(vmisc(true, 0, 0, 5, d, x));
                for (u32 k = 0; k < f.lane; ++k) a_.ins(vaddlp(k, d, d));
                return;
            case NeonForm::PairSums: return a_.ins(vmisc(true, f.uns, f.lane, 2, d, x));
            case NeonForm::NarrowFloats: {
                u32 r = d == y ? FS2 : d;
                a_.ins(0x0E616800u | x << 5 | r);
                a_.ins(0x4E616800u | y << 5 | r);
                return r == d ? void() : a_.ins(vmov(d, r));
            }
            case NeonForm::Across: return a_.ins(f.word | x << 5 | d);
            case NeonForm::FromInt: return a_.ins(vfmisc(vscvtf | u32{f.uns} << 29, f.lane == 3, d, x));
            case NeonForm::ToInt: {
                a_.ins(vmovi_for(0x4F0000004F000000, FS2));
                a_.ins(vf3(vfcmgt, 0, FS2, FS2, x));
                a_.ins(vfmisc(vfcvtzs, 0, d, x));
                a_.ins(vmovi_for(0x8000000080000000, FS1));
                return a_.ins(vbif(d, FS1, FS2));
            }
            case NeonForm::Shuffle:
            case NeonForm::ShuffleTwo: return vec_shuffle(d, x, y, imm);
            case NeonForm::MulEven:
            case NeonForm::Blend:
            case NeonForm::Insert:
            case NeonForm::None: break;
        }
        fatal("internal: a64: vector encoding {} in {}: no NEON form (ir/neon_vops.h)", i->imm, codegen_fn);
    }
    void vec_int(Inst* i, u32 d) {
        u32 lane = log2_size(i->mem);
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        if (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) {
            bool left = i->op == Op::Shl, uns = i->op != Op::Sar;
            u32 rx = F(x, FS0);
            if (y->op == Op::Const) return vec_shift(lane, left, uns, d, rx, u64(y->imm));
            u32 n = R(y, S0);
            if (!left) a_.ins(sub_reg(0, S0, ZR, n)), n = S0;
            a_.ins(vdup_gpr(lane, FS1, n));
            return a_.ins(vsame(uns, lane, 8, d, rx, FS1));
        }
        if ((i->op == Op::And || i->op == Op::Or)
            && ((skip_[x->id] == Fold::Operand && is_complement(x)) || (skip_[y->id] == Fold::Operand && is_complement(y)))) {
            if (skip_[x->id] == Fold::Operand) swap(x, y);
            return a_.ins(vlogic(0, i->op == Op::And ? 1 : 3, d, F(x, FS0), F(y->ops[0], FS1)));
        }
        if (i->op == Op::Or && skip_[x->id] == Fold::Operand) {
            if (x->op == Op::Shr) swap(x, y);
            u32 a = F(x->ops[0], FS0), b = F(y->ops[0], FS1), r = d == b ? FS2 : d;
            a_.ins(vshl(lane, r, a, u32(x->ops[1]->imm)));
            a_.ins(vsri(lane, r, b, u32(y->ops[1]->imm)));
            return r == d ? void() : a_.ins(vmov(d, r));
        }
        if ((i->op == Op::Add || i->op == Op::Sub) && long_operands(i))
            return long_op(i, i->op == Op::Add ? 0 : 2, d, F(x->ops[0], FS0), F(y->ops[0], FS1));
        if ((i->op == Op::Add || i->op == Op::Sub) && (skip_[x->id] == Fold::Operand || skip_[y->id] == Fold::Operand)) {
            if (skip_[x->id] == Fold::Operand) swap(x, y);
            if (NeonForm f = one_extend(y); f.kind != NeonForm::None)
                return a_.ins(vlong(f.high, f.uns, f.lane, i->op == Op::Add ? 1 : 3, d, F(x, FS0), F(y->ops[0], FS1)));
            if (long_operands(y)) {
                u32 acc = F(x, FS0), p = F(y->ops[0]->ops[0], FS1), q = F(y->ops[1]->ops[0], FS2);
                return vec_accumulate(d, acc, p, q, [&](u32 r) { long_op(y, i->op == Op::Add ? 8 : 10, r, p, q); });
            }
            if (is_bit_count(y, i->mem)) {
                u32 acc = F(x, FS0);
                a_.ins(vmisc(true, 0, 0, 5, FS2, F(y->ops[0], FS1)));
                for (u32 k = 0; k + 1 < lane; ++k) a_.ins(vaddlp(k, FS2, FS2));
                return vec_accumulate(d, acc, FS2, FS2, [&](u32 r) { a_.ins(vadalp(lane - 1, r, FS2)); });
            }
            u32 acc = F(x, FS0), p = F(y->ops[0], FS1), q = y->ops[0] == y->ops[1] ? p : F(y->ops[1], FS2);
            if (y->op == Op::VOp)
                return vec_accumulate(d, acc, p, q, [&](u32 r) { a_.ins(vsame(i->op == Op::Sub, lane, neon_mla, r, p, q)); });
            a_.ins(vsame(1, 0, neon_abs_diff, FS2, p, q));
            a_.ins(vaddlp(0, FS2, FS2)), a_.ins(vaddlp(1, FS2, FS2));
            return vec_accumulate(d, acc, FS2, FS2, [&](u32 r) { a_.ins(vadalp(2, r, FS2)); });
        }
        u32 rx = F(x, FS0), ry = x == y ? rx : F(y, FS1);
        switch (i->op) {
            case Op::Add: return a_.ins(vsame(0, lane, 16, d, rx, ry));
            case Op::Sub: return a_.ins(vsame(1, lane, 16, d, rx, ry));
            case Op::Eq: return a_.ins(vsame(1, lane, 17, d, rx, ry));
            case Op::Sgt: return a_.ins(vsame(0, lane, 6, d, rx, ry));
            case Op::And: return a_.ins(vlogic(0, 0, d, rx, ry));
            case Op::Or: return a_.ins(vlogic(0, 2, d, rx, ry));
            case Op::Xor: return a_.ins(vlogic(1, 0, d, rx, ry));
            case Op::VSad:
                a_.ins(vsame(1, 0, 14, d, rx, ry));
                for (u32 k = 0; k < 3; ++k) a_.ins(vaddlp(k, d, d));
                return;
            default: break;
        }
        fatal("internal: a64: integer vector operation '{}' in {}: no NEON form", op_name(i->op), codegen_fn);
    }
    void vector(Inst* i) {
        static constexpr VOp3 ops[] = {VOp3::FAdd, VOp3::FSub, VOp3::FMul, VOp3::FDiv};
        bool f32 = i->ty == Ty::V128 && i->mem == Ty::F32, lanes = f32 || i->ty == Ty::V2F64;
        u32 d = D(i, FS0), dbl = !f32;
        Inst* x = i->ops.empty() ? nullptr : i->ops[0];
        if (i->is_const(0)) {
            if (skip_[i->id] != Fold::None) return;
            a_.ins(vmovi_zero(d));
        } else if (i->op == Op::Splat) {
            vec_splat(i, d);
        } else if (i->op == Op::VConst && ty_size(i->ty) == 16) {
            vec_const(i, d);
        } else if (i->op == Op::VOp && ty_size(i->ty) == 16) {
            vec_op(i, d);
        } else if (i->op == Op::VPack) {
            u32 a = F(x, FS0);
            a_.ins(vpermute(3, 3, d, a, F(i->ops[1], FS1)));
        } else if (i->op == Op::Copy || i->op == Op::Bitcast) {
            if (u32 r = F(x, FS0); r != d) a_.ins(vmov(d, r));
        } else if (lanes && i->op == Op::FMul && (skip_[x->id] == Fold::Operand || skip_[i->ops[1]->id] == Fold::Operand)) {
            Inst* y = i->ops[1];
            if (skip_[x->id] == Fold::Operand) swap(x, y);
            u32 a = F(x, FS0);
            a_.ins(vfmul_lane0(dbl, d, a, F(y->ops[0], FS1)));
        } else if (lanes && i->op >= Op::FAdd && i->op <= Op::FDiv) {
            u32 a = F(x, FS0), b = F(i->ops[1], FS1);
            a_.ins(vop3(ops[int(i->op) - int(Op::FAdd)], dbl, d, a, b));
        } else if (lanes && i->op == Op::FSqrt) {
            a_.ins(vfsqrt(dbl, d, F(x, FS0)));
        } else if (lanes && i->op == Op::FAbs && skip_[x->id] == Fold::Operand) {
            a_.ins(0x6EA0D400u | dbl << 22 | F(x->ops[1], FS1) << 16 | F(x->ops[0], FS0) << 5 | d);
        } else if (lanes && (i->op == Op::FNeg || i->op == Op::FAbs)) {
            a_.ins(vfmisc(i->op == Op::FNeg ? vfneg : vfabs, dbl, d, F(x, FS0)));
        } else if (lanes && (i->op == Op::FMinNum || i->op == Op::FMaxNum)) {
            u32 a = F(x, FS0), b = F(i->ops[1], FS1);
            a_.ins((i->op == Op::FMinNum ? 0x4EA0C400u : 0x4E20C400u) | dbl << 22 | b << 16 | a << 5 | d);
        } else if (lanes && i->op == Op::FRound) {
            static constexpr u32 modes[] = {0x4E218800, 0x4E219800, 0x4EA18800, 0x4EA19800};
            u32 op = i->imm & 16 ? 0x6E218800u : i->imm & 4 ? i->imm & 8 ? 0x6EA19800u : 0x6E219800u : modes[i->imm & 3];
            a_.ins(op | dbl << 22 | F(x, FS0) << 5 | d);
        } else if (lanes && (i->op == Op::FMin || i->op == Op::FMax)) {
            u32 a = F(x, FS0), b = F(i->ops[1], FS1);
            u32 q = d == a || d == b ? FS2 : d;
            a_.ins(i->op == Op::FMin ? vf3(vfcmgt, dbl, q, b, a) : vf3(vfcmgt, dbl, q, a, b));
            a_.ins(d == b ? vbit(d, a, q) : d == a ? vbif(d, b, q) : vbsl(q, a, b));
        } else if (lanes && i->op == Op::FFma) {
            u32 a = F(x, FS1), b = F(i->ops[1], FS2), acc = F(i->ops[2], FS0);
            vec_accumulate(d, acc, a, b, [&](u32 r) { a_.ins(vf3(vfmla, dbl, r, a, b)); });
        } else if (i->ty == Ty::V128 && i->ops.size() == 2 && i->mem >= Ty::I8 && i->mem <= Ty::I64) {
            vec_int(i, d);
        } else {
            fatal("internal: a64: vector operation '{}' in {}: no NEON form (ir/passes.h target_vector_op)",
                  op_name(i->op), codegen_fn);
        }
        done(i, d);
    }
    void vec_to_int(Inst* i) {
        u32 x = F(i->ops[0], FS0), lane = u32(i->imm >> 8) & 255, bytes = u32(i->imm >> 16);
        auto k = static_cast<VToIntKind>(i->imm & 255);
        if (k == VToIntKind::LowF32 || k == VToIntKind::LowF64) {
            u32 d = D(i, FS0);
            if (d != x) a_.ins(fp_unary(FpUnary::Mov, k == VToIntKind::LowF64, d, x));
            return done(i, d);
        }
        u32 d = D(i, S0);
        if (k == VToIntKind::Low32) a_.ins(fmov_to_gpr(0, d, x));
        else if (k == VToIntKind::Low64) a_.ins(fmov_to_gpr(1, d, x));
        else if (k == VToIntKind::SumLanes32) a_.ins(0x4EB1B800u | x << 5 | FS0), a_.ins(fmov_to_gpr(0, d, FS0));
        else if (k == VToIntKind::SumLanes32To64) a_.ins(0x6EB03800u | x << 5 | FS0), a_.ins(fmov_to_gpr(1, d, FS0));
        else if (k == VToIntKind::Extract) a_.ins(vumov(u32(std::countr_zero(bytes)), d, x, lane));
        else fatal("internal: a64: vector to integer kind {} in {}: no NEON form", i->imm & 255, codegen_fn);
        done(i, d);
    }
    void fp_const(const Inst* v, u32 d) {
        bool dbl = v->ty != Ty::F32;
        u64 bits = fp_bits(v->fimm, !dbl);
        if (!bits) return a_.ins(fmov_from_gpr(1, d, ZR));
        if (i32 k = fp_imm8(bits, dbl); k >= 0) return a_.ins(fmov_imm(dbl, d, u32(k)));
        usize at = a_.pos();
        a_.mov_imm(dbl, S1, bits);
        if (!optimized_ || long_ || a_.pos() == at + 4) return a_.ins(fmov_from_gpr(dbl, d, S1));
        a_.code.resize(at / 4);
        Vec<u64>& pool = literals_[dbl];
        usize k = usize(std::find(pool.end() - min<i64>(i64(pool.size()), 256), pool.end(), bits) - pool.begin());
        if (k == pool.size()) pool.push_back(bits);
        fixes_.push_back({at, i32(k), (dbl ? 0x5C000000u : 0x1C000000u) | d, u8(dbl ? 64 : 65)});
        a_.ins(0);
    }
    void value(Inst* i) {
        if (skip_[i->id] != Fold::None || !live(i)) return;
        if (i->op == Op::FConst) {
            u32 d = D(i, FS0);
            fp_const(i, d);
            return done(i, d);
        }
        u32 d = D(i, S0);
        remat(i, d);
        done(i, d);
    }
    void multiply_add(const Inst* out, const Inst* m, bool negated) {
        const Inst* v[3] = {m->ops[0], m->ops[1], m->ops[2]};
        bool minus[3] = {};
        for (int k = 0; k < 3; ++k)
            if (skip_[v[k]->id] == Fold::Operand) v[k] = v[k]->ops[0], minus[k] = true;
        u32 a = F(v[0], FS0), b = F(v[1], FS1), c = F(v[2], FS2), d = D(out, FS0);
        bool product = minus[0] != minus[1];
        a_.ins(fmadd_form(minus[2], product != minus[2], fmadd(dbl_of(out->ty), d, a, b, c)));
        done(out, d);
    }
    void unary(Inst* i) {
        Inst* x = i->ops.empty() ? nullptr : i->ops[0];
        u32 sf = sf_of(i->ty);
        switch (i->op) {
            case Op::Bswap:
            case Op::Clz:
            case Op::Ctz:
            case Op::Neg:
            case Op::Not: {
                if (i->op == Op::Neg && skip_[x->id] == Fold::Operand && x->op == Op::And) return bit_mask(i, x);
                u32 d = D(i, S0);
                if (i->op == Op::Neg && skip_[x->id] == Fold::Operand) {
                    if (x->op == Op::Mul) {
                        multiply(x, sf, d, true, nullptr);
                    } else {
                        auto [kind, amt] = shift_of(x);
                        a_.ins(sub_reg(sf, d, ZR, R(x->ops[0], S0), kind, amt));
                    }
                    return done(i, d);
                }
                u32 r = R(x, S0);
                switch (i->op) {
                    case Op::Bswap: a_.ins(rev(sf, d, r)); break;
                    case Op::Clz: a_.ins(clz(sf, d, r)); break;
                    case Op::Ctz:
                        a_.ins(rbit(sf, d, r));
                        a_.ins(clz(sf, d, d));
                        break;
                    case Op::Neg: a_.ins(sub_reg(sf, d, ZR, r)); break;
                    default: a_.ins(mvn(sf, d, r)); break;
                }
                return done(i, d);
            }
            case Op::VToInt: return vec_to_int(i);
            case Op::VLane: {
                u32 d = D(i, FS0), r = F(x, FS0);
                if (i->imm) a_.ins(vdup_lane(3, d, r, 1));
                else if (d != r) a_.ins(fp_unary(FpUnary::Mov, 1, d, r));
                return done(i, d);
            }
            case Op::Popcnt: {
                u32 r = R(x, S0), d = D(i, S0);
                a_.ins(fmov_from_gpr(sf_of(x->ty), FS0, r));
                a_.ins(cnt8b(FS0, FS0));
                a_.ins(addv8b(FS0, FS0));
                a_.ins(fmov_to_gpr(0, d, FS0));
                return done(i, d);
            }
            case Op::FAdd:
            case Op::FSub:
            case Op::FMul:
            case Op::FDiv: {
                if (i->op == Op::FAdd && i->ty == Ty::F64 && adds_lanes(i) && (skip_[x->id] == Fold::Operand || skip_[i->ops[1]->id] == Fold::Operand)) {
                    u32 d = D(i, FS0);
                    a_.ins(0x7E70D800u | F(x->ops[0], FS0) << 5 | d);
                    return done(i, d);
                }
                u32 d = D(i, FS0), a = F(x, FS0), b = F(i->ops[1], FS1);
                FBin op = i->op == Op::FAdd ? FBin::Add : i->op == Op::FSub ? FBin::Sub : i->op == Op::FMul ? FBin::Mul : FBin::Div;
                a_.ins(fbin(op, dbl_of(i->ty), d, a, b));
                return done(i, d);
            }
            case Op::FMinNum:
            case Op::FMaxNum: {
                u32 d = D(i, FS0), a = F(x, FS0), b = F(i->ops[1], FS1);
                a_.ins((i->op == Op::FMinNum ? 0x1E207800u : 0x1E206800u) | dbl_of(i->ty) << 22 | b << 16 | a << 5 | d);
                return done(i, d);
            }
            case Op::FMin:
            case Op::FMax: {
                u32 d = D(i, FS0), a = F(x, FS0), b = F(i->ops[1], FS1);
                a_.ins(fcmpe(dbl_of(i->ty), a, b));
                a_.ins(fcsel(dbl_of(i->ty), d, a, b, i->op == Op::FMin ? MI : GT));
                return done(i, d);
            }
            case Op::FFma: {
                return multiply_add(i, i, false);
            }
            case Op::FNeg:
            case Op::FSqrt:
            case Op::FAbs:
            case Op::FRound: {
                FpUnary op = FpUnary::Neg;
                if (i->op == Op::FSqrt) op = FpUnary::Sqrt;
                else if (i->op == Op::FAbs) op = FpUnary::Abs;
                else if (i->op == Op::FRound) {
                    static constexpr FpUnary modes[] = {FpUnary::RintN, FpUnary::RintM, FpUnary::RintP,
                                                        FpUnary::RintZ};
                    if (i->imm & 16) op = FpUnary::RintA;
                    else if (i->imm & 4) op = (i->imm & 8) ? FpUnary::RintI : FpUnary::RintX;
                    else op = modes[i->imm & 3];
                }
                u32 d = D(i, FS0);
                if (skip_[x->id] == Fold::Operand) {
                    u32 a = F(x->ops[0], FS0), b = F(x->ops[1], FS1);
                    a_.ins(x->op == Op::FMul ? fbin(FBin::Mul, dbl_of(i->ty), d, a, b) | 0x8000 : fabd(dbl_of(i->ty), d, a, b));
                    return done(i, d);
                }
                a_.ins(fp_unary(op, dbl_of(i->ty), d, F(x, FS0)));
                return done(i, d);
            }
            case Op::FCopySign: {
                u32 s = dbl_of(i->ty), d = D(i, FS0), y = F(i->ops[1], FS1);
                a_.ins(s ? vushr_d(FS1, y, 63) : vushr_2s(FS1, y, 31));
                if (u32 r = F(x, FS0); r != d) a_.ins(fp_unary(FpUnary::Mov, 1, d, r));
                a_.ins(s ? vsli_d(d, FS1, 63) : vsli_2s(d, FS1, 31));
                return done(i, d);
            }
            case Op::SExt: {
                if (move_bits(i)) return;
                u32 d = D(i, S0);
                a_.ins(sxtw(d, R(x, S0)));
                return done(i, d);
            }
            case Op::ZExt: {
                u32 d = D(i, S0), r = R(x, S0);
                if (d != r) a_.ins(mov_reg(1, d, r));
                return done(i, d);
            }
            case Op::Trunc: {
                u32 d = D(i, S0);
                u32 r = R(x, S0);
                if (d != r || maybe_set(x) >> 32) a_.ins(mov_reg(0, d, r));
                return done(i, d);
            }
            case Op::SExt8:
            case Op::SExt16:
            case Op::ZExt8:
            case Op::ZExt16: {
                if (const Insert& n = inserts_[insert_of_[i->id]]; n.swap16) {
                    u32 d = D(i, S0), r = R(n.base, S0);
                    if (i->op == Op::ZExt16) {
                        a_.ins(rev16(0, d, r));
                    } else {
                        a_.ins(rev(0, d, r));
                        a_.ins(sf ? sbfm(1, d, d, 16, 31) : asr_imm(0, d, d, 16));
                    }
                    return done(i, d);
                }
                if (move_bits(i)) return;
                u32 d = D(i, S0), r = R(x, S0);
                if (i->op == Op::SExt8) a_.ins(sxtb(sf, d, r));
                else if (i->op == Op::SExt16) a_.ins(sxth(sf, d, r));
                else if (i->op == Op::ZExt8) a_.ins(uxtb(d, r));
                else a_.ins(uxth(d, r));
                return done(i, d);
            }
            case Op::SIToF:
            case Op::UIToF: {
                u32 d = D(i, FS0), r = R(x, S0);
                u32 w = i->op == Op::SIToF ? scvtf(sf_of(x->ty), dbl_of(i->ty), d, r) : ucvtf(sf_of(x->ty), dbl_of(i->ty), d, r);
                a_.ins(i->imm ? (w ^ 1u << 21) | (64 - u32(i->imm)) << 10 : w);
                return done(i, d);
            }
            case Op::FToSI: {
                u32 r = F(x, FS0), d = D(i, S0), dbl = dbl_of(x->ty);
                a_.ins(i->imm == fp_to_u64_saturated ? fcvtzu(sf, dbl, d, r) : fcvtzs(sf, dbl, d, r));
                if (i->imm) return done(i, d);
                u64 limit = dbl ? (sf ? 0x43E0000000000000ULL : 0x41E0000000000000ULL) : (sf ? 0x5F000000ULL : 0x4F000000ULL);
                a_.mov_imm(1, S1, limit);
                a_.ins(fmov_from_gpr(dbl, FS1, S1));
                a_.ins(fcmp(dbl, r, FS1));
                a_.mov_imm(sf, S1, sf ? u64{1} << 63 : u64{1} << 31);
                a_.ins(csel(sf, d, d, S1, MI));
                return done(i, d);
            }
            case Op::FExt:
            case Op::FTrunc:
            case Op::FRound32: {
                u32 d = D(i, FS0), r = F(x, FS0);
                if (i->op == Op::FExt) a_.ins(x->ty == Ty::F32 ? fcvt_d_s(d, r) : fp_unary(FpUnary::Mov, 1, d, r));
                else if (i->op == Op::FTrunc)
                    a_.ins(x->ty == Ty::F64 ? fcvt_s_d(d, r) : fp_unary(FpUnary::Mov, 1, d, r));
                else a_.ins(fcvt_s_d(d, r)), a_.ins(fcvt_d_s(d, d));
                return done(i, d);
            }
            case Op::Bitcast:
            case Op::Copy:
                if (is_fp(i->ty)) {
                    u32 d = D(i, FS0);
                    if (!is_fp(x->ty)) a_.ins(fmov_from_gpr(1, d, R(x, S0)));
                    else if (u32 r = F(x, FS0); d != r) a_.ins(fp_unary(FpUnary::Mov, 1, d, r));
                    return done(i, d);
                } else {
                    u32 d = D(i, S0), wide = x->ty != Ty::F32;
                    if (i32 l = loc_of(x); l >= V) a_.ins(fmov_to_gpr(wide, d, u32(l - V)));
                    else if (u32 r = R(x, S0); d != r || !wide) a_.ins(mov_reg(wide, d, r));
                    return done(i, d);
                }
            default: fatal("internal: a64: cannot generate code for '{}' (in {})", op_name(i->op), codegen_fn);
        }
    }

    Pair<u32, i64> param_slot(i32 k) const { return {record_ ? FP : SP, i64(upper_ + (record_ ? 0 : lower_)) + 8 * k}; }
    void entry_moves() {
        Vec<Inst*> args(f_.params.size(), nullptr);
        for (Inst* i : f_.blocks[0]->insts)
            if (i->op == Op::Arg && !i->dead && usize(i->imm) < args.size() && live(i)) args[i->imm] = i;
        Vec<PMove> moves;
        Vec<Pair<Inst*, i32>> stack;
        incoming_.assign(stack_params_, nullptr);
        u32 n[3] = {};
        for (usize k = 0; k < f_.params.size(); ++k) {
            bool fp = in_v(f_.params[k]);
            i32 r = next_arg(fp, n);
            if (!args[k]) continue;
            if (r >= 0) moves.push_back({loc_[args[k]->id], fp ? V + r : r, args[k]});
            else if (incoming_[-1 - r] = args[k]; !passes_on(args[k], -1 - r)) stack.push_back({args[k], -1 - r});
        }
        parallel(moves);
        for (auto [arg, k] : stack) {
            i32 l = loc_[arg->id];
            u32 r = l >= V ? u32(l - V) : l >= 0 ? u32(l) : S0;
            auto [base, off] = param_slot(k);
            mem_access(3, 1, l >= V, r, base, off);
            if (l < 0) mem_access(3, 0, false, S0, SP, slot_off(l));
        }
    }

    template <class F>
    void for_each_child(const Block* b, F&& fn) {
        if (!any_split_) return;
        for (i32 sl : block_regions_[b->id])
            for (auto& [v, c] : region_children_[sl]) fn(usize(v), loc_[c]);
    }
    void load_promoted(const Vec<Pair<i32, i8>>& loads) {
        for (auto& [v, r] : loads) move(r, home_loc_[v], inst_of_[v]);
    }
    void store_def_slot(const Inst* i) {
        if (i32 s = def_slot_[i->id], l = loc_[i->id]; s != no_loc && l >= 0) move(s, l, i);
    }
    void segments_before(const Inst* i) {
        for (const SegEvent& e : seg_at_[i->id]) {
            if (e.kind == SegEvent::End) continue;
            usize v = usize(e.v);
            slot_of_[v] = loc_[v];
            if (e.kind == SegEvent::Load || i->op == Op::CallHi) move(e.reg, slot_of_[v], inst_of_[v]);
            loc_[v] = e.reg;
        }
    }
    void segments_after(const Inst* i) {
        for (const SegEvent& e : seg_at_[i->id])
            if (usize v = usize(e.v); e.kind == SegEvent::Def) {
                if (i->op != Op::CallHi) move(home_loc_[v], e.reg, inst_of_[v]);
            } else if (e.kind == SegEvent::End) loc_[v] = slot_of_[v];
    }

    void emit() {
        if (!wrap_) prologue();
        entry_moves();
        find_forwarders();
        before_.assign(1, 0);
        for (const Block* b : f_.blocks) before_.push_back(before_.back() + b->insts.size() + 2);
        block_pos_.assign(f_.blocks.size(), 0);
        flags_out_.assign(f_.blocks.size(), {});
        def_at_.assign(usize(f_.next_id), SIZE_MAX);
        code_of_.assign(f_.blocks.size(), {});
        for (Block* b : f_.blocks) {
            if (forwards(b)) continue;
            lse_held_ = false;
            block_pos_[b->id] = block_start_ = a_.pos();
            enter_flags(b);
            last_.at = SIZE_MAX;
            code_ = {}, copied_ = false;
            code_.start = a_.pos(), code_.fix_from = fixes_.size(), code_.data_from = out_.data.size();
            if (wrap_) {
                framed_ = framed_blocks_[b->id];
                if (wrap_roots_[b->id]) prologue();
                if (!framed_ && restore_at_[b->id]) framed_ = true, epilogue(false), framed_ = false;
            }
            for_each_child(b, [&](usize v, i32 l) {
                loc_[v] = l;
                if (remat_[v]) skip_[v] = l < 0 ? Fold::Remat : Fold::None;
            });
            if (moves_at_entry(b)) edge_moves(b->preds[0], b, false);
            if (!block_segs_.empty())
                for (auto& [v, r] : block_segs_[b->id]) loop_slot_[v] = loc_[v], loc_[v] = r;
            if (!entry_loads_.empty()) load_promoted(entry_loads_[b->id]);
            if (any_def_slot_)
                for (const Inst* i : b->insts)
                    if (i->op == Op::Arg || i->op == Op::Phi) store_def_slot(i);
            for (at_ = 0; at_ < b->insts.size(); ++at_) {
                Inst* i = b->insts[at_];
                if (i->dead) continue;
                bool segs = !seg_at_.empty() && !seg_at_[i->id].empty();
                if (segs) segments_before(i);
                inst(i);
                if (any_def_slot_ && i->op != Op::Arg && i->op != Op::Phi) store_def_slot(i);
                if (segs) segments_after(i);
            }
            record_code(b);
            if (!block_segs_.empty())
                for (auto& [v, r] : block_segs_[b->id]) loc_[v] = loop_slot_[v];
            for_each_child(b, [&](usize v, i32) {
                loc_[v] = split_home_[v];
                if (remat_[v]) skip_[v] = remat_[v] == RematValue ? Fold::Remat : Fold::None;
            });
        }
        for (const TableBase& t : tables_)
            if (i64 off = t.at ? i64(t.at) - i64(t.from) : 0; off < i64{1} << 20 && off >= -(i64{1} << 20)) a_.set(t.from, adr(u32(t.reg), off));
            else out_of_range = true;
        for (const SlowAtomic& s : slow_) slow_atomic(s);
        if (!literals_[1].empty() && a_.pos() % 8) a_.ins(nop());
        usize pool = out_.pool = a_.pos();
        for (u64 v : literals_[1]) a_.ins(u32(v)), a_.ins(u32(v >> 32));
        for (u64 v : literals_[0]) a_.ins(u32(v));
        for (const Fix& x : fixes_) {
            i64 off = x.bits < 64 ? i64(block_pos_[x.block]) - i64(x.at)
                : i64(pool) + (x.bits == 64 ? 8 * x.block : 8 * i64(literals_[1].size()) + 4 * x.block) - i64(x.at);
            if (x.bits == 32 && !pie_output) out_.code_words.push_back({u32(x.at), u32(block_pos_[x.block])});
            else if (x.bits == 32) a_.set(x.at, u32(block_pos_[x.block] - x.word));
            else if (x.bits == 26) a_.set(x.at, x.word | b(off));
            else if (x.bits >= 64 && off < i64{1} << 20) a_.set(x.at, x.word | u32(off >> 2) << 5);
            else if (x.bits < 32 && off >= -(i64{2} << x.bits) && off < (i64{2} << x.bits)) a_.set(x.at, x.word | (u32(off >> 2) & ((1u << x.bits) - 1)) << 5);
            else out_of_range = true;
        }
    }
};

void emit_call(FuncCode& out, Function* g) {
    if (!g) {
        out.a.ins(brk0());
        return;
    }
    out.calls.push_back({u32(out.a.pos()), g});
    out.a.ins(bl(0));
}

void emit_setjmp_body(A64Asm& a) {
    for (u32 k = 0; k < 10; k += 2) a.ins(ldstp(false, false, 2, 19 + k, 20 + k, 0, i32(8 * k)));
    a.ins(ldstp(false, false, 2, FP, LR, 0, 80));
    a.ins(mov_sp(T0, SP));
    a.ins(ldst_uimm(3, 0, false, T0, 0, 96));
    for (u32 k = 0; k < 8; k += 2) a.ins(ldstp(false, true, 2, 8 + k, 9 + k, 0, i32(104 + 8 * k)));
    a.ins(movz(0, X0, 0));
    a.ins(ret());
}

struct FwdBranch {
    A64Asm* a = nullptr;
    usize at = 0;
    u32 word = 0;
    bool narrow = false;
    void bind() const {
        i64 off = i64(a->pos()) - i64(at);
        a->set(at, word | (u32(off >> 2) & (narrow ? 0x3FFFu : 0x7FFFFu)) << 5);
    }
};
FwdBranch fwd_branch(A64Asm& a, u32 word, bool narrow = false) {
    usize at = a.pos();
    a.ins(word);
    return {&a, at, word, narrow};
}
void loop_while_above_64(A64Asm& a, usize loop) {
    a.ins(subs_imm(1, 2, 2, 64));
    a.ins(b_cond(HI, i64(loop) - i64(a.pos())));
}

void emit_block_copy(A64Asm& a, bool overlap) {
    auto ld = [&](u32 q, u32 base, i32 off) { a.ins(ldstp_q(true, 2, q, q + 1, base, off)); };
    auto st = [&](u32 q, u32 base, i32 off) { a.ins(ldstp_q(false, 2, q, q + 1, base, off)); };
    auto ends = [&](u32 size) {
        bool fp = size == 4;
        u32 r = fp ? 16 : 4;
        a.ins(sub_imm(1, 3, 2, 1u << size));
        a.ins(ldst_uimm(size, 1, fp, r, 1, 0));
        a.ins(ldst_reg(size, 1, fp, r + 1, 1, 3));
        a.ins(ldst_uimm(size, 0, fp, r, 0, 0));
        a.ins(ldst_reg(size, 0, fp, r + 1, 0, 3));
        a.ins(ret());
    };
    a.ins(cmp_imm(1, 2, 16));
    FwdBranch to16 = fwd_branch(a, b_cond(HS, 0));
    FwdBranch to8 = fwd_branch(a, tbnz(2, 3, 0), true);
    FwdBranch to4 = fwd_branch(a, tbnz(2, 2, 0), true);
    FwdBranch none = fwd_branch(a, cbz(1, 2, 0));
    a.ins(ldst_uimm(0, 1, false, 4, 1, 0));
    FwdBranch one = fwd_branch(a, tbz(2, 1, 0), true);
    a.ins(sub_imm(1, 3, 2, 2));
    a.ins(ldst_reg(1, 1, false, 5, 1, 3));
    a.ins(ldst_reg(1, 0, false, 5, 0, 3));
    one.bind();
    a.ins(ldst_uimm(0, 0, false, 4, 0, 0));
    none.bind();
    a.ins(ret());
    to4.bind();
    ends(2);
    to8.bind();
    ends(3);
    to16.bind();
    a.ins(cmp_imm(1, 2, 32));
    FwdBranch to32 = fwd_branch(a, b_cond(HI, 0));
    ends(4);

    to32.bind();
    a.ins(add_reg(1, 4, 1, 2));
    a.ins(add_reg(1, 5, 0, 2));
    a.ins(cmp_imm(1, 2, 128));
    FwdBranch to_long = fwd_branch(a, b_cond(HI, 0));
    ld(16, 1, 0);
    ld(18, 4, -32);
    a.ins(cmp_imm(1, 2, 64));
    FwdBranch two = fwd_branch(a, b_cond(LS, 0));
    ld(20, 1, 32);
    ld(22, 4, -64);
    st(20, 0, 32);
    st(22, 5, -64);
    two.bind();
    st(16, 0, 0);
    st(18, 5, -32);
    a.ins(ret());

    to_long.bind();
    u32 low4 = u32(bitmask_imm(15, 1));
    FwdBranch back;
    if (overlap) {
        a.ins(sub_reg(1, 3, 0, 1));
        a.ins(cmp_reg(1, 3, 2));
        back = fwd_branch(a, b_cond(LO, 0));
    }
    a.ins(ldst_uimm(4, 1, true, 24, 1, 0));
    a.ins(logic_imm(Logic::And, 1, 3, 0, low4));
    a.ins(sub_reg(1, 1, 1, 3));
    a.ins(add_reg(1, 2, 2, 3));
    ld(20, 1, 16);
    a.ins(ldstp_q(true, 3, 22, 23, 1, 48));
    a.ins(sub_reg(1, 3, 0, 3));
    a.ins(ldst_uimm(4, 0, true, 24, 0, 0));
    a.ins(sub_imm(1, 3, 3, 16));
    a.ins(subs_imm(1, 2, 2, 144));
    FwdBranch tail = fwd_branch(a, b_cond(LS, 0));
    usize loop = a.pos();
    st(20, 3, 32);
    ld(20, 1, 32);
    a.ins(ldstp_q(false, 3, 22, 23, 3, 64));
    a.ins(ldstp_q(true, 3, 22, 23, 1, 64));
    loop_while_above_64(a, loop);
    tail.bind();
    ld(16, 4, -64);
    ld(18, 4, -32);
    st(20, 3, 32);
    st(22, 3, 64);
    st(16, 5, -64);
    st(18, 5, -32);
    a.ins(ret());
    if (!overlap) return;

    back.bind();
    a.ins(ldst_unscaled(4, 1, true, 24, 4, -16));
    a.ins(logic_imm(Logic::And, 1, 3, 5, low4));
    a.ins(sub_reg(1, 4, 4, 3));
    a.ins(sub_reg(1, 2, 2, 3));
    ld(20, 4, -32);
    a.ins(ldstp_q(true, 3, 22, 23, 4, -64));
    a.ins(sub_reg(1, 3, 5, 3));
    a.ins(ldst_unscaled(4, 0, true, 24, 5, -16));
    a.ins(subs_imm(1, 2, 2, 128));
    FwdBranch head = fwd_branch(a, b_cond(LS, 0));
    loop = a.pos();
    st(20, 3, -32);
    ld(20, 4, -32);
    a.ins(ldstp_q(false, 3, 22, 23, 3, -64));
    a.ins(ldstp_q(true, 3, 22, 23, 4, -64));
    loop_while_above_64(a, loop);
    head.bind();
    ld(16, 1, 32);
    ld(18, 1, 0);
    st(20, 3, -32);
    st(22, 3, -64);
    st(16, 0, 32);
    st(18, 0, 0);
    a.ins(ret());
}

void emit_memset(A64Asm& a) {
    constexpr u32 v = 16;
    auto pair = [&](u32 base, i32 off) { a.ins(ldstp_q(false, 2, v, v, base, off)); };
    auto ends = [&](u32 size) {
        a.ins(sub_imm(1, 3, 2, 1u << size));
        a.ins(ldst_uimm(size, 0, true, v, 0, 0));
        a.ins(ldst_reg(size, 0, true, v, 0, 3));
        a.ins(ret());
    };
    a.ins(vdup_byte(v, 1));
    a.ins(cmp_imm(1, 2, 16));
    FwdBranch to16 = fwd_branch(a, b_cond(HS, 0));
    FwdBranch to8 = fwd_branch(a, tbnz(2, 3, 0), true);
    FwdBranch to4 = fwd_branch(a, tbnz(2, 2, 0), true);
    FwdBranch none = fwd_branch(a, cbz(1, 2, 0));
    a.ins(ldst_uimm(0, 0, false, 1, 0, 0));
    FwdBranch one = fwd_branch(a, tbz(2, 1, 0), true);
    a.ins(sub_imm(1, 3, 2, 2));
    a.ins(ldst_reg(1, 0, true, v, 0, 3));
    none.bind();
    one.bind();
    a.ins(ret());
    to4.bind();
    ends(2);
    to8.bind();
    ends(3);
    to16.bind();
    a.ins(cmp_imm(1, 2, 32));
    FwdBranch to32 = fwd_branch(a, b_cond(HI, 0));
    ends(4);
    to32.bind();
    a.ins(add_reg(1, 5, 0, 2));
    a.ins(cmp_imm(1, 2, 128));
    FwdBranch to_long = fwd_branch(a, b_cond(HI, 0));
    a.ins(cmp_imm(1, 2, 64));
    FwdBranch two = fwd_branch(a, b_cond(LS, 0));
    pair(0, 32);
    pair(5, -64);
    two.bind();
    pair(0, 0);
    pair(5, -32);
    a.ins(ret());
    to_long.bind();
    a.ins(ldst_uimm(4, 0, true, v, 0, 0));
    a.ins(logic_imm(Logic::And, 1, 3, 0, u32(bitmask_imm(15, 1))));
    a.ins(add_reg(1, 2, 2, 3));
    a.ins(sub_reg(1, 3, 0, 3));
    a.ins(sub_imm(1, 3, 3, 16));
    a.ins(sub_imm(1, 2, 2, 80));
    usize loop = a.pos();
    pair(3, 32);
    a.ins(ldstp_q(false, 3, v, v, 3, 64));
    loop_while_above_64(a, loop);
    pair(5, -64);
    pair(5, -32);
    a.ins(ret());
}

bool emit_handwritten(Function* f, const Module& m, FuncCode& out) {
    if (!f->is_runtime || f->user_body) return false;
    A64Asm& a = out.a;
    const String& n = f->name;
    if (n == "setjmp") {
        a.ins(ldst_uimm(3, 0, false, ZR, 0, 176));
        emit_setjmp_body(a);
        return true;
    }
    if (n == "sigsetjmp") {
        a.ins(sxtw(T0, 1));
        a.ins(ldst_uimm(3, 0, false, T0, 0, 176));
        usize at = a.pos();
        a.ins(cbz(0, 1, 0));
        if constexpr (target_os_macos) {
            a.ins(ldstp(false, false, 3, X0, LR, SP, -16));
            emit_call(out, find_function(m, "__ftl_host_sigmask"));
            a.ins(ldstp(true, false, 1, X0, LR, SP, 16));
            a.set(at, cbz(0, 1, i64(a.pos()) - i64(at)));
            emit_setjmp_body(a);
            return true;
        }
        a.ins(mov_reg(1, T1, 0));
        a.ins(movz(1, 0, 0));
        a.ins(movz(1, 1, 0));
        a.ins(add_imm(1, 2, T1, 184));
        a.ins(movz(1, 3, 8));
        a.ins(movz(1, X8, 135));
        a.ins(svc0());
        a.ins(mov_reg(1, 0, T1));
        a.set(at, cbz(0, 1, i64(a.pos()) - i64(at)));
        emit_setjmp_body(a);
        return true;
    }
    if (n == "longjmp") {
        for (u32 k = 0; k < 10; k += 2) a.ins(ldstp(true, false, 2, 19 + k, 20 + k, 0, i32(8 * k)));
        a.ins(ldstp(true, false, 2, FP, LR, 0, 80));
        a.ins(ldst_uimm(3, 1, false, T0, 0, 96));
        a.ins(mov_sp(SP, T0));
        for (u32 k = 0; k < 8; k += 2) a.ins(ldstp(true, true, 2, 8 + k, 9 + k, 0, i32(104 + 8 * k)));
        a.ins(cmp_imm(0, 1, 0));
        a.ins(csinc(0, X0, 1, ZR, NE));
        a.ins(ret());
        return true;
    }
    if (n == "__ftl_host_entry") {
        bool threads = find_function(m, "__ftl_clone") != nullptr;
        if (!find_function(m, "__ftl_host_signal")
            || (threads && (!find_function(m, "__ftl_host_thread") || !find_function(m, "__ftl_thread_main"))))
            fatal("internal: a64: the optimizer dropped a function __ftl_host_entry calls");
        a.ins(cmp_imm(1, X0, 0));
        a.ins(adr(X0, 4 * 4));
        a.ins(adr(1, 8 * 4));
        a.ins(csel(1, X0, X0, 1, EQ));
        a.ins(ret());
        a.ins(ldstp(false, false, 3, FP, LR, SP, -16));
        a.ins(mov_sp(FP, SP));
        emit_call(out, find_function(m, "__ftl_host_signal"));
        a.ins(ldstp(true, false, 1, FP, LR, SP, 16));
        a.ins(ret());
        a.ins(ldstp(false, false, 3, FP, LR, SP, -16));
        a.ins(mov_sp(FP, SP));
        a.ins(mov_reg(1, 19, X0));
        emit_call(out, find_function(m, "__ftl_host_thread"));
        a.ins(mov_reg(1, X0, 19));
        emit_call(out, find_function(m, "__ftl_thread_main"));
        a.ins(brk0());
        return true;
    }
    if (n == "__ftl_sig_tramp" && !target_os_macos) {
        a.ins(mov_reg(1, T0, X0));
        a.ins(adr(X0, 4 * 4));
        usize at = a.pos();
        a.ins(cbz(1, T0, 0));
        a.ins(add_imm(1, X0, X0, 5 * 4));
        a.set(at, cbz(1, T0, i64(a.pos()) - i64(at)));
        a.ins(ret());
        a.ins(ldstp(false, false, 3, FP, LR, SP, -16));
        a.ins(mov_sp(FP, SP));
        emit_call(out, find_function(m, "__ftl_sig_dispatch"));
        a.ins(ldstp(true, false, 1, FP, LR, SP, 16));
        a.ins(ret());
        a.ins(movz(1, X8, 139));
        a.ins(svc0());
        a.ins(brk0());
        return true;
    }
    if (f->params.size() == 3 && (n == "memcpy" || n == "memset" || n == "memmove")) {
        if (n == "memset") emit_memset(a);
        else emit_block_copy(a, n == "memmove");
        return true;
    }
    if (n == "__ftl_vdso_call") {
        a.ins(br(2));
        return true;
    }
    if (n == "__ftl_fnptr_raw") {
        for (u32 w : {0xF140401Fu, 0x54000103u, 0xAA0003F0u, 0xAA0103E0u, 0xAA0203E1u, 0xAA0303E2u, 0xAA0403E3u,
                      0xAA0503E4u, 0xD61F0200u, 0xD2800000u, 0x2F00E400u, 0xD65F03C0u})
            a.ins(w);
        return true;
    }
    if (n == "__ftl_fnptr_raw_wide") {
        for (u32 w : {0xF140401Fu, 0x54000323u, 0xA9BF7BFDu, 0x910003FDu, 0xD10103FFu, 0xAA0003F0u, 0xA941ABA9u, 0xA9002BE9u,
                      0xA942ABA9u, 0xA9012BE9u, 0xA943ABA9u, 0xA9022BE9u, 0xF94027A9u, 0xF9001BE9u, 0xAA0103E0u, 0xAA0203E1u,
                      0xAA0303E2u, 0xAA0403E3u, 0xAA0503E4u, 0xAA0603E5u, 0xAA0703E6u, 0xF9400BA7u, 0xD63F0200u, 0x910003BFu,
                      0xA8C17BFDu, 0xD65F03C0u, 0xD2800000u, 0x2F00E400u, 0xD65F03C0u})
            a.ins(w);
        return true;
    }
    if (n == "__ftl_glibc_bridge_call") {
        a.ins(br(4));
        return true;
    }
    if (n == "__ftl_glibc_bridge_entry") {
        a.ins(0x10000040u);
        a.ins(ret());
        a.ins(ldstp(false, false, 3, FP, LR, SP, -16));
        a.ins(mov_sp(FP, SP));
        if (Function* g = find_function(m, "__ftl_glibc_bridge_thread_main")) emit_call(out, g);
        a.ins(ldstp(true, false, 1, FP, LR, SP, 16));
        a.ins(ret());
        return true;
    }
    if (n == "__ftl_glibc_bridge_main_entry") {
        a.ins(0x10000040u);
        a.ins(ret());
        a.ins(ldstp(false, false, 3, FP, LR, SP, -16));
        a.ins(mov_sp(FP, SP));
        if (m.main) emit_call(out, m.main);
        a.ins(ldstp(true, false, 1, FP, LR, SP, 16));
        a.ins(ret());
        return true;
    }
    if (n == "__ftl_glibc_bridge_start_main") {
        for (u32 w : {0xAA0303F0u, 0xAA1F03E3u, 0xAA1F03E4u, 0xAA1F03E5u, 0x910003E6u, 0xD61F0200u}) a.ins(w);
        return true;
    }
    if (!target_os_macos && (n == "__ftl_clone" || n == "__ftl_spawn_clone")) {
        a.ins(mov_reg(1, T0, 5));
        a.ins(mov_reg(1, T1, 3));
        a.ins(mov_reg(1, 3, 4));
        a.ins(mov_reg(1, 4, T1));
        a.ins(movz(1, X8, 220));
        a.ins(svc0());
        usize at = a.pos();
        a.ins(cbz(1, X0, 0));
        a.ins(ret());
        a.set(at, cbz(1, X0, i64(a.pos()) - i64(at)));
        a.ins(movz(1, FP, 0));
        a.ins(mov_reg(1, X0, T0));
        emit_call(out, find_function(m, n == "__ftl_clone" ? "__ftl_thread_main" : "__ftl_spawn_child"));
        a.ins(brk0());
        return true;
    }
    return false;
}

void generate(Function* f, const Module& m, FuncCode& out, bool optimized, bool keep_fp) {
    codegen_fn = f->name.c_str();
    if (auto at = text_after.find(f); at != text_after.end()) code_after = at->second;
    else code_after = adr_reach;
    if (emit_handwritten(f, m, out)) return;
    if (f->naked_asm)
        for (const Inst* i : insts_of(*f))
            if (is_asm(i, AsmOp::NakedBlob)) {
                const auto& bytes = m.strings[asm_arg(i)];
                if (bytes.size() % 4) fatal("a64: the assembly in {} is not whole instructions", codegen_fn);
                out.a.code.resize(bytes.size() / 4);
                if (!bytes.empty()) std::memcpy(out.a.code.data(), bytes.data(), bytes.size());
                return;
            }
    for (int attempt = 0; attempt < 3; ++attempt) {
        FuncGen g(*f, m, out, optimized, keep_fp, attempt == 2, attempt == 0);
        g.run();
        if (!g.out_of_range) return;
        out.a.code.clear(), out.data.clear(), out.calls.clear(), out.code_words.clear();
    }
    fatal("internal: a64: branches of {} do not reach", codegen_fn);
}

}

#if defined(__GNUC__) && !defined(__clang__) && !defined(__FTLC__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsubobject-linkage"
#endif
struct ExecutableState {
    FuncCode entry;
    i32 tcb = -1;
};
#if defined(__GNUC__) && !defined(__clang__) && !defined(__FTLC__)
#pragma GCC diagnostic pop
#endif

Executable::Executable(const CodegenOptions& opts) : opts_(opts), s_(new ExecutableState) { bottom_up = opts.optimize && !target_os_macos; }
Executable::~Executable() { delete s_; }

static void emit_relocate(FuncCode& out, const StartFixups& need, u32 align) {
    A64Asm& a = out.a;
    auto mark = [&](u32 r, ImageMark k) {
        out.data.push_back({u32(a.pos()), i32(k), 0, false, RelocKind::ImageMark});
        a.ins(0x90000000u | r);
        a.ins(add_imm(1, r, r, 0));
    };
    mark(9, ImageMark::Base);
    if (align > 4096) {
        const u32 words = u32(pie_align_message.size() + 3) / 4;
        a.ins(0xF2400000u | u32(std::countr_zero(align) - 1) << 10 | 9u << 5 | 31u);
        a.ins(0x54000000u | (9 + words) << 5);
        const u32 mov_x2_size = 0xD2800002u | u32(pie_align_message.size()) << 5;
        for (u32 w : {
            0xD2800040u, 0x100000E1u, mov_x2_size, 0xD2800808u,
            0xD4000001u, 0xD2800020u, 0xD2800BC8u, 0xD4000001u
        }) a.ins(w);
        for (u32 k = 0; k < words; ++k) {
            u32 w = 0;
            for (u32 j = 0; j < 4 && 4 * k + j < pie_align_message.size(); ++j) w |= u32(u8(pie_align_message[4 * k + j])) << 8 * j;
            a.ins(w);
        }
    }
    if (need.words) {
        mark(10, ImageMark::Relr), mark(11, ImageMark::RelrEnd);
        for (u32 w : {
            0x14000012u, 0xF840854Cu, 0x370000CCu, 0x8B0C012Du,
            0xF94001AEu, 0x8B0901CEu, 0xF80085AEu, 0x1400000Bu,
            0xAA0D03EFu, 0xD341FD8Cu, 0xB40000ECu, 0x3600008Cu,
            0xF94001EEu, 0x8B0901CEu, 0xF90001EEu, 0x910021EFu,
            0x17FFFFF9u, 0x9107E1ADu, 0xEB0B015Fu, 0x54FFFDC3u
        }) a.ins(w);
    }
    if (need.odd) {
        mark(10, ImageMark::Rela), mark(11, ImageMark::RelaEnd);
        for (u32 w : {
            0x14000005u, 0xF841854Cu, 0xF86C692Eu, 0x8B0901CEu,
            0xF82C692Eu, 0xEB0B015Fu, 0x54FFFF63u
        }) a.ins(w);
    }
    if (!need.relro) return;
    mark(0, ImageMark::Relro), mark(1, ImageMark::RelroEnd);
    for (u32 w : {
        0xAA0103E5u, 0xAA0003E4u, 0xD2800022u, 0xD2801C48u,
        0xD2820003u, 0xCB0303E6u, 0x8A060080u, 0xCB0000A1u,
        0xD4000001u, 0xB4000080u, 0xD37EF463u, 0x3697FF43u
    }) a.ins(w);
    a.ins(brk0());
}

void Executable::begin(IR::Module& m) {
    m_ = &m;
    A64Asm& a = s_->entry.a;
    pie_output = target_os_macos || opts_.pie;
    Function* exit_fn = find_function(m, "__ftl_exit");
    s_->tcb = add_tcb_global(m);
    tls_bound = 64;
    for (const IR::Global& g : m.globals)
        if (g.tls) tls_bound += u64{g.size} + g.align;
    if (glibc_bridge) tls_bound = ~u64{0};
    if (!a64_lse) {
        IR::Global lse;
        lse.name = "__ftl_lse", lse.size = 4, lse.align = 4;
        lse_global = i32(m.globals.size());
        m.globals.push_back(std::move(lse));
    }
    data_span.reset(new DataSpan(m));
    text_after.clear();
    u64 below = 0;
    for (usize k = m.funcs.size(); k-- > 0;) {
        for (const Block* b : m.funcs[k]->blocks) below += 5 * b->insts.size() / 2;
        text_after[m.funcs[k]] = below;
    }
    if constexpr (target_os_macos) {
        for (u32 k = 0; k < 3; ++k) a.ins(mov_reg(1, 19 + k, k));
    } else if (!glibc_bridge) {
        mov_addr(a, s_->entry.data, T0, s_->tcb, false, false);
        if (opts_.pie) a.ins(ldst_uimm(3, 0, false, T0, T0, 0));
        a.ins(msr_tpidr(T0));
    }
    if (glibc_bridge) a.ins(mov_reg(1, 21, 0));
    a.ins(movz(1, FP, 0));
    a.ins(movz(1, LR, 0));
    if constexpr (!target_os_macos) {
        a.ins(ldst_uimm(3, 1, false, X0, SP, 0));
        a.ins(add_imm(1, 1, SP, 8));
        a.ins(add_reg(1, 2, 1, X0, 0, 3));
        a.ins(add_imm(1, 2, 2, 8));
    }
    for (usize g = 0; g < m.globals.size(); ++g)
        if (m.globals[g].name == "environ" || m.globals[g].name == "__ftl_envp") {
            mov_addr(a, s_->entry.data, T0, i32(g), false, false);
            a.ins(ldst_uimm(3, 0, false, 2, T0, 0));
        }
    if constexpr (target_os_macos) {
        mov_addr(a, s_->entry.data, X0, s_->tcb, false, false);
        for (u32 k = 0; k < 2; ++k) a.ins(mov_reg(1, 1 + k, 19 + k));
        emit_call(s_->entry, find_function(m, String(target_start_hook).c_str()));
        for (u32 k = 0; k < 3; ++k) a.ins(mov_reg(1, k, 19 + k));
    }
    if (!a64_lse) {
        a.ins(mov_reg(1, 3, 2));
        a.ins(ldst_post(3, 1, false, 4, 3, 8));
        a.ins(cbnz(1, 4, -4));
        a.ins(ldstp(true, false, 1, 4, 5, 3, 16));
        a.ins(cbz(1, 4, 7 * 4));
        a.ins(cmp_imm(1, 4, 16));
        a.ins(b_cond(NE, -3 * 4));
        a.ins(ubfm(0, 5, 5, 8, 8));
        mov_addr(a, s_->entry.data, T0, lse_global, false, false);
        a.ins(ldst_uimm(2, 0, false, 5, T0, 0));
    }
    if (Function* f = find_function(m, "__ftl_glibc_bridge_start"); f && glibc_bridge) {
        a.ins(mov_reg(1, 2, 21));
        emit_call(s_->entry, f);
    } else emit_call(s_->entry, m.main);
    if (exit_fn) emit_call(s_->entry, exit_fn);
    a.ins(brk0());
}

FuncMemo* func_memo = nullptr;
void FuncMemo::init() {}
bool Executable::memo(IR::Function&, int) { return false; }

static constexpr RegMask all_clobbers = ~RegMask{0};
static RegMask written_regs(const FuncCode& c) {
    RegMask m = RegMask{7} << 16 | RegMask{1} << LR;
    auto x = [&](u32 r) { m |= r < 31 ? RegMask{1} << r : 0; };
    auto v = [&](u32 r) { m |= RegMask{1} << (V + r); };
    usize call = 0;
    for (usize k = 0; k < min(c.a.code.size(), c.pool / 4); ++k) {
        u32 w = c.a.code[k], d = w & 31, n = w >> 5 & 31, t2 = w >> 10 & 31;
        while (call < c.calls.size() && c.calls[call].at < 4 * k) ++call;
        bool fp = w >> 26 & 1;
        switch (w >> 25 & 15) {
            case 8: case 9: x(d); break;
            case 10: case 11:
                if (w >> 26 == 0x25) {
                    if (call == c.calls.size() || c.calls[call].at != 4 * k) return all_clobbers;
                    x(LR);
                } else if (w >> 25 == 0x6B) {
                    if ((w >> 21 & 15) == 1 || ((w >> 21 & 15) != 2 && !c.tables)) return all_clobbers;
                } else if (w >> 24 == 0xD4) {
                    if ((w & 0xFFE0001F) == 0xD4000001) x(0);
                } else if (w >> 22 == 0x354 && (w >> 21 & 1)) {
                    x(d);
                }
                break;
            case 5: case 13:
                if ((w & 0x1FE00000) != 0x1A400000) x(d);
                break;
            case 7: case 15:
                if ((w & 0xFF20FC00) == 0x1E202000 || (w & 0xFF200C00) == 0x1E200400) break;
                v(d);
                if ((w & 0x5F20FC00) == 0x1E200000 || (w & 0x5F200000) == 0x1E000000 || (w & 0xBFE0EC00) == 0x0E002C00) x(d);
                break;
            case 4: case 6: case 12: case 14: {
                u32 kind = w >> 28 & 3, opc = w >> 22 & 3;
                bool imm = w >> 24 & 1;
                if (kind == 0 && fp) {
                    for (u32 q = 0; q < 4; ++q) v((d + q) & 31);
                    if (w >> 23 & 1) x(n);
                } else if (kind == 0) {
                    x(d), x(t2), x(w >> 16 & 31);
                } else if (kind == 1) {
                    fp ? v(d) : x(d);
                    if (imm) x(n);
                } else if (kind == 2) {
                    if (opc & 1) fp ? (v(d), v(t2)) : (x(d), x(t2));
                    if (w >> 23 & 1) x(n);
                } else {
                    if (fp ? opc & 1 : opc != 0) fp ? v(d) : x(d);
                    if (imm || (t2 & 3) == 2) break;
                    if (t2 & 1) x(n);
                    if (w >> 21 & 1) x(d), x(w >> 16 & 31);
                }
                break;
            }
            default:
                if (w) return all_clobbers;
        }
    }
    return m;
}
static RegMask clobbers(const IR::Function& f, const FuncCode& c) {
    if (f.undefined || f.calls_setjmp || f.naked_asm || c.a.code.empty() || f.name.find("setjmp") != String::npos)
        return all_clobbers;
    RegMask m = written_regs(c);
    for (const CallFix& k : c.calls) {
        if (k.target == &f) continue;
        if (!generated_before(f, k.target)) return all_clobbers;
        m |= static_cast<const FuncCode*>(k.target->code)->clobbers;
    }
    return m;
}

void Executable::take(IR::Function& f) {
    auto* code = new FuncCode;
    f.code = code;
    generate(&f, *m_, *code, opts_.optimize, target_os_macos || opts_.debug || opts_.frame_pointer);
    code->clobbers = bottom_up ? clobbers(f, *code) : all_clobbers;
}

Executable::CodeFacts Executable::code_facts(const IR::Function& f) {
    return {u32(static_cast<const FuncCode*>(f.code)->a.pos()), 0, 0};
}

static u32 split_loops(const Vec<u32>& code, u64 addr) {
    constexpr u64 page = 4096, short_loop = 128;
    const u64 end = addr + code.size() * 4;
    u32 n = 0;
    for (u64 edge = (addr / page + 1) * page; edge < end; edge += page)
        for (u64 at = edge; at < edge + short_loop && at < end; at += 4) {
            u32 w = code[usize(at - addr) / 4];
            i32 words = 0;
            if (w >> 26 == 0x05) words = i32(w << 6) >> 6;
            else if ((w & 0xff000010) == 0x54000000 || (w & 0x7e000000) == 0x34000000) words = i32(w << 8) >> 13;
            else if ((w & 0x7e000000) == 0x36000000) words = i32(w << 13) >> 18;
            u64 to = at + u64(i64{words} * 4);
            if (words < 0 && to >= addr && to < edge && at + 4 - to <= short_loop) ++n;
        }
    return n;
}

void Executable::write(const char* path) {
    IR::Module& m = *m_;
    LinkImage link;
    link.tcb = s_->tcb;
    link.debug = opts_.debug, link.input = opts_.input, link.cxx = opts_.cxx;
    link.symbols = opts_.symbols;
    link.pie = opts_.pie;
    Vec<u32> text = std::move(s_->entry.a.code);
    auto add = [&](usize base, const Vec<DataFix>& data, const Vec<CallFix>& calls, const IR::Function* f) {
        for (const DataFix& d : data) {
            i32 index = d.index < 0 && !d.is_string ? f->local_const_globals[-1 - d.index] : d.index;
            link.relocs.push_back({u32(base + d.at), d.kind,
                                   d.is_string, index, d.addend});
        }
        for (const CallFix& c : calls)
            link.relocs.push_back({u32(base + c.at), RelocKind::A64Call26, false, -1, 0, c.target});
    };
    add(0, s_->entry.data, s_->entry.calls, nullptr);
    for (const Function* f : m.funcs)
        if (const auto* fc = static_cast<const FuncCode*>(f->code); fc && !fc->a.code.empty()) link.code_align = max(link.code_align, f->align);
    usize start = text_start(link);
    for (usize k = 0; k < m.funcs.size(); ++k) {
        Unique<FuncCode> owned(static_cast<FuncCode*>(m.funcs[k]->code));
        m.funcs[k]->code = nullptr;
        FuncCode& fc = *owned;
        if (fc.a.code.empty()) continue;
        u32 al = max<u32>(16, m.funcs[k]->align);
        usize base = (text.size() * 4 + al - 1) & ~usize(al - 1);
        if (u32 least = opts_.optimize ? split_loops(fc.a.code, start + base) : 0)
            for (usize to = base + al; least && to <= base + 256; to += al)
                if (u32 n = split_loops(fc.a.code, start + to); n < least) least = n, base = to;
        while (text.size() * 4 < base) text.push_back(nop());
        m.funcs[k]->text_pos = i64(base);
        text.insert(text.end(), fc.a.code.begin(), fc.a.code.end());
        add(base, fc.data, fc.calls, m.funcs[k]);
        for (auto [at, to] : fc.code_words)
            link.relocs.push_back({u32(base + at), RelocKind::Abs32Code, false, -1, i64(base + to)});
    }
    for (const auto& [address, f] : m.callbacks) {
        address->text_pos = i64(text.size() * 4);
        for (u32 w : {0x10000040u, 0xD65F03C0u}) text.push_back(w);
        link.relocs.push_back({u32(text.size() * 4), RelocKind::A64Call26, false, -1, 0, f});
        text.push_back(b(0));
    }
    if (!target_os_macos && opts_.pie) {
        StartFixups need = start_fixups(link, m);
        u32 align = need.image_align(4096);
        if (need.relocates() || align > 4096) {
            FuncCode stub;
            emit_relocate(stub, need, align);
            link.entry = u32(text.size() * 4);
            stub.a.ins(b(-i64(text.size() * 4 + stub.a.pos())));
            text.insert(text.end(), stub.a.code.begin(), stub.a.code.end());
            add(link.entry, stub.data, stub.calls, nullptr);
        }
    }
    DataSpan span(m);
    for (bool again = true; again;) {
        again = false;
        for (usize k = 0, n = link.relocs.size(), end = text.size() * 4; k < n; ++k)
            if (Reloc& r = link.relocs[k]; (r.kind == RelocKind::A64Adr21 || r.kind == RelocKind::A64Literal19)
                && end + 4096 - r.at + span.after_text(r.index, r.is_string) >= adr_reach + 4096) {
                u32 at = u32(text.size() * 4), w = text[r.at / 4], rd = r.kind == RelocKind::A64Adr21 ? w & 31 : S1;
                text.insert(text.end(), {movz(1, rd, 0), movk(1, rd, 0, 1)});
                if (r.kind == RelocKind::A64Literal19) {
                    bool fp = w >> 26 & 1;
                    u32 size = 2 + (w >> 30), opc = w >> 30 == 2 && !fp ? 2 : 1;
                    text.push_back(ldst_uimm(opc == 2 ? 2 : size, opc, fp, w & 31, S1, 0));
                }
                text.push_back(b(i64(r.at) + 4 - i64(text.size()) * 4));
                text[r.at / 4] = b(i64(at) - i64(r.at));
                r.at = at, r.kind = RelocKind::A64MovAbs32, again = true;
            }
    }
    link.code = reinterpret_cast<u8*>(text.data()), link.code_size = text.size() * 4;
    write_executable(path, link, m);
}

}
