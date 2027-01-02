// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "arch/wasm/wasm.h"
#include "arch/wasm/eh.h"
#include "arch/wasm/structure.h"
#include "arch/wasm/locals.h"

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::Backend {

using namespace IR;
using namespace Wasm;

namespace {
thread_local const char* codegen_fn = "?";

[[nodiscard]] ValType val_type(Ty t) {
    switch (t) {
        case Ty::I32: return ValType::I32;
        case Ty::I64:
        case Ty::None: return ValType::I64;
        case Ty::F32: return ValType::F32;
        case Ty::F64: return ValType::F64;
        case Ty::V128:
        case Ty::V2F64: return ValType::V128;
        default: fatal("wasm: a 256- or 512-bit vector value in {}: wasm's vectors are 128 bits", codegen_fn);
    }
}
[[nodiscard]] bool is_float(ValType t) { return t == ValType::F32 || t == ValType::F64; }
[[nodiscard]] bool is_wide(ValType t) { return t == ValType::I64 || t == ValType::F64; }
[[nodiscard]] u32 bulk_memory(const Function* f) {
    if (!f->is_runtime || f->user_body || f->params.size() != 3) return 0;
    return f->name == "memset" ? Opc::MemoryFill : f->name == "memcpy" || f->name == "memmove" ? Opc::MemoryCopy : 0;
}

class FuncGen {
   public:
    FuncGen(Function& f, const Module& m, FuncCode& out) : f_(f), mod_(m), out_(out), c_(out.body) {}

    void run() {
        out_.sig = sig_of(f_);
        assign_locals();
        Ftl::Wasm::Structured s = f_.calls_setjmp ? Ftl::Wasm::structure_setjmp(f_)
                                                  : Ftl::Wasm::structure(f_, early_.empty() ? nullptr : &early_);
        if (s.states) state_ = new_local(ValType::I32);
        if (has_musttail(f_)) [[unlikely]] note_musttail(*musttail_of(f_));
        prologue();
        if (f_.calls_setjmp) longjmp_catcher(s);
        else
            for (usize k = 0; k < s.events.size(); ++k) event(s, k);
        c_.push_back(Opc::End);
        Vec<u8> body;
        Vec<Pair<u32, ValType>> runs;
        for (usize k = out_.sig.params.size(); k < local_types_.size(); ++k)
            if (!runs.empty() && runs.back().second == local_types_[k]) ++runs.back().first;
            else runs.push_back({1, local_types_[k]});
        put_uleb(body, runs.size());
        for (auto [count, t] : runs) {
            put_uleb(body, count);
            body.push_back(u8(t));
        }
        for (Fix& x : out_.fixes) x.at += u32(body.size());
        body.insert(body.end(), c_.begin(), c_.end());
        c_ = std::move(body);
    }

   private:
    Function& f_;
    const Module& mod_;
    FuncCode& out_;
    Vec<u8>& c_;
    Vec<i32> local_;
    Vec<ValType> local_types_;
    Vec<u64> alloca_off_;
    Vec<const Inst*> call_hi_;
    const Inst* tail_ = nullptr;
    usize last_set_at_ = 0, last_set_end_ = 0;
    u64 frame_ = 0;
    u32 align_ = 16;
    i32 fp_ = -1, saved_sp_ = -1, state_ = -1;
    i32 last_set_ = -1;
    i8 frame_escapes_ = -1;
    struct Pending {
        const Inst* v;
        usize at;
    };
    Vec<Pending> pending_;
    Vec<Pending> taken_;
    Vec<u8> stackable_;
    Vec<u8> folded_;
    static constexpr u8 address_fold = 1, deferred = 2;
    Vec<u8> early_;
    struct Address {
        const Inst* base;
        const Inst* fixed = nullptr;
        u64 offset = 0;
    };

    static bool remat(const Inst* i) {
        return i->op == Op::Const || i->op == Op::FConst || i->op == Op::GlobalAddr || i->op == Op::StrAddr
            || i->op == Op::Alloca;
    }
    i32 new_local(ValType t) {
        local_types_.push_back(t);
        return i32(local_types_.size() - 1);
    }
    Vec<i32> pool_[5];
    u32 depth_[5] = {};
    i32 scratch(ValType t) {
        usize k = 0x7F - u8(t);
        if (depth_[k] == pool_[k].size()) pool_[k].push_back(new_local(t));
        return pool_[k][depth_[k]++];
    }

    void assign_locals() {
        for (Ty t : f_.params) local_types_.push_back(val_type(t));
        local_.assign(usize(f_.next_id), -1);
        alloca_off_.assign(usize(f_.next_id), 0);
        if (f_.has_call_hi) call_hi_.assign(usize(f_.next_id), nullptr);
        Vec<i32> cls(usize(f_.next_id), -1);
        static const char* mode = std::getenv("FTLC_WASM_LOCALS");
        static const bool each = mode && std::strcmp(mode, "each") == 0;
        const bool each_value = each || f_.calls_setjmp;
        if (lex_options.optimize && !each_value) find_folded(), find_deferred();
        u64 off = 0;
        for (Inst* i : insts_of(f_)) {
            if (i->dead) continue;
            if (i->op == Op::CallHi) call_hi_[i->ops[0]->id] = i;
            if (i->op == Op::Alloca) {
                u64 al = max<u64>(i->align(), 8);
                align_ = max<u32>(align_, u32(al));
                off = (off + al - 1) & ~(al - 1);
                alloca_off_[i->id] = off;
                off += max<u64>(u64(i->imm), 1);
                continue;
            }
            if (i->op == Op::Arg) {
                if (usize(i->imm) >= f_.params.size())
                    fatal("internal: wasm: Arg beyond the parameters in {}", codegen_fn);
                local_[i->id] = i32(i->imm);
                continue;
            }
            if (i->ty == Ty::None || remat(i) || is_folded(i)) continue;
            cls[i->id] = i32(val_type(i->ty));
        }
        static const bool stack = !mode || std::strcmp(mode, "nostack") != 0;
        constexpr usize max_unshared = 30000;
        usize values = usize(count_if(cls, [](i32 c) { return c >= 0; }));
        if ((lex_options.optimize && !each_value) || (values > max_unshared && !each)) {
            Vec<i32> types;
            Vec<i32> shared = Ftl::Wasm::share_locals(
                f_, cls, folded_, i32(local_types_.size()), types,
                lex_options.optimize && !f_.calls_setjmp ? &early_ : nullptr
            );
            for (i32 t : types) local_types_.push_back(static_cast<ValType>(t));
            if (stack && lex_options.optimize && !f_.calls_setjmp) find_stackable(cls);
            for (usize k = 0; k < cls.size(); ++k)
                if (cls[k] >= 0) local_[k] = shared[k];
        } else {
            for (usize k = 0; k < cls.size(); ++k)
                if (cls[k] >= 0) local_[k] = new_local(static_cast<ValType>(cls[k]));
        }
        frame_ = (off + 15) & ~u64{15};
        if (!frame_ && f_.calls_setjmp) frame_ = 16;
        if (frame_) {
            fp_ = new_local(addr_type);
            saved_sp_ = new_local(addr_type);
        }
    }

    void find_stackable(const Vec<i32>& cls) {
        Vec<u32> uses(usize(f_.next_id), 0);
        Vec<const Block*> user_block(usize(f_.next_id), nullptr);
        auto* fg = this;
        auto read = [&](this auto& self, const Inst* i, const Block* b) -> void {
            for (const Inst* o : i->ops) {
                if (fg->is_folded(o)) {
                    self(o, b);
                    continue;
                }
                ++uses[o->id];
                user_block[o->id] = i->op == Op::Phi ? nullptr : b;
            }
        };
        for (const Block* b : f_.blocks)
            for (const Inst* i : b->insts)
                if (!i->dead && !is_folded(i)) read(i, b);
        stackable_.assign(usize(f_.next_id), 0);
        for (const Block* b : f_.blocks)
            for (const Inst* i : b->insts)
                stackable_[i->id] = cls[i->id] >= 0 && i->op != Op::Phi && uses[i->id] == 1 && user_block[i->id] == b;
    }
    bool is_folded(const Inst* v) const { return !folded_.empty() && folded_[v->id]; }
    bool is_deferred(const Inst* v) const { return !folded_.empty() && folded_[v->id] == deferred; }
    bool fixed_address(const Inst* v) const { return v->op == Op::StrAddr || v->op == Op::GlobalAddr; }
    const Inst* fold_base(const Inst* a) const {
        if (a->op != Op::Add || val_type(a->ty) != ValType::I64) return nullptr;
        const Inst *x = a->ops[0], *y = a->ops[1];
        if (y->op == Op::Const && y->imm >= 0 && y->imm < 65536) return x;
        if (fixed_address(x) && !fixed_address(y) && small_index(y, wide ? 4 : 2)) return y;
        if (fixed_address(y) && !fixed_address(x) && small_index(x, wide ? 4 : 2)) return x;
        return nullptr;
    }
    static constexpr bool wide = addr_type == ValType::I64;
    static bool small_index(const Inst* v, int depth, const Inst* counter = nullptr) {
        if (v == counter) return true;
        if (depth == 0) return false;
        switch (v->op) {
            case Op::Phi:
                return wide && !counter
                    && std::ranges::all_of(v->ops, [&](const Inst* o) { return small_index(o, depth - 1, v); });
            case Op::Add:
                return v->ops[1]->op == Op::Const && v->ops[1]->imm >= 0 && v->ops[1]->imm < 65536
                    && small_index(v->ops[0], depth - 1, counter);
            case Op::ZExt: return wide;
            case Op::ZExt8:
            case Op::ZExt16: return true;
            case Op::Const: return v->imm >= 0 && v->imm < (i64{1} << (wide ? 40 : 16));
            case Op::Load: return !v->mem_signed && v->mem != Ty::None && ty_size(v->mem) <= (wide ? 4u : 2u);
            case Op::And: return small_index(v->ops[0], depth - 1) || small_index(v->ops[1], depth - 1);
            case Op::Shl:
                return v->ops[1]->op == Op::Const && v->ops[1]->imm >= 0 && v->ops[1]->imm <= 8
                    && small_index(v->ops[0], depth - 1);
            case Op::Mul:
                return v->ops[1]->op == Op::Const && v->ops[1]->imm >= 0 && v->ops[1]->imm < 256
                    && small_index(v->ops[0], depth - 1);
            default: return false;
        }
    }
    void find_folded() {
        usize n = usize(f_.next_id);
        folded_.assign(n, 0);
        bool any = false;
        for (Inst* i : insts_of(f_))
            if (!i->dead && fold_base(i)) folded_[i->id] = 1, any = true;
        if (!any) {
            folded_.clear();
            return;
        }
        for (bool changed = true; changed;) {
            changed = false;
            for (const Block* b : f_.blocks)
                for (const Inst* i : b->insts)
                    for (usize k = 0; k < i->ops.size(); ++k) {
                        const Inst* o = i->ops[k];
                        if (!folded_[o->id] || i->dead) continue;
                        bool access = (i->op == Op::Load && k == 0) || (i->op == Op::Store && k == 0 && i->ops[1] != o);
                        bool chain = folded_[i->id] && fold_base(i) == o && !(fixed_part(i) && address(o).fixed);
                        if (!access && !chain) folded_[o->id] = 0, changed = true;
                    }
        }
    }
    static bool deferrable(const Inst* i) {
        return i->ty != Ty::None && (is_pure(i->op) || i->op == Op::Load || i->op == Op::Copy);
    }
    void find_deferred() {
        usize n = usize(f_.next_id);
        Vec<u32> uses(n, 0), pos(n, 0);
        Vec<const Inst*> user(n, nullptr);
        for (const Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                const Inst* i = b->insts[k];
                pos[i->id] = u32(k);
                if (!i->dead)
                    for (const Inst* o : i->ops) ++uses[o->id], user[o->id] = i;
            }
        if (folded_.empty()) folded_.assign(n, 0);
        Vec<usize> at;
        for (const Block* b : f_.blocks) {
            const Vec<Inst*>& insts = b->insts;
            at.resize(insts.size());
            for (usize k = insts.size(); k-- > 0;) {
                const Inst* i = insts[k];
                at[k] = folded_[i->id] == address_fold ? SIZE_MAX : k;
                const Inst* u = user[i->id];
                if (i->dead || uses[i->id] != 1 || u->block != b || u->op == Op::Phi || is_terminator(u->op)
                    || u->op == Op::Syscall)
                    continue;
                usize to = at[pos[u->id]];
                if (folded_[i->id] == address_fold) at[k] = to;
                if (folded_[i->id] || !deferrable(i) || to == SIZE_MAX) continue;
                if (i->op == Op::Load
                    && std::any_of(
                        insts.begin() + k + 1, insts.begin() + to,
                        [](const Inst* x) { return !x->dead && has_side_effects(x->op); }
                    ))
                    continue;
                folded_[i->id] = deferred, at[k] = to;
            }
        }
    }
    const Inst* fixed_part(const Inst* a) const {
        const Inst* other = a->ops[0] == fold_base(a) ? a->ops[1] : a->ops[0];
        return fixed_address(other) ? other : nullptr;
    }
    Address address(const Inst* a) const {
        Address r{a};
        for (; is_folded(r.base) && !is_deferred(r.base); r.base = fold_base(r.base)) {
            const Inst* base = fold_base(r.base);
            const Inst* other = r.base->ops[0] == base ? r.base->ops[1] : r.base->ops[0];
            if (fixed_address(other)) r.fixed = other;
            else r.offset += u64(other->imm);
        }
        return r;
    }
    Address push_address(const Inst* addr) {
        Address a = address(addr);
        if (a.base->op == Op::Alloca) lget(fp_), a.offset += alloca_off_[a.base->id];
        else get(a.base, addr_type);
        return a;
    }
    void access(u32 o, u32 bytes, const Address& a) {
        if (!a.fixed) return mem_op(o, bytes, a.offset);
        op(o);
        uleb(u32(std::countr_zero(bytes)));
        out_.fixes.push_back(
            {u32(c_.size()), Fix::Addr, a.fixed->op == Op::StrAddr, i32(a.fixed->imm),
             i64(a.offset), nullptr}
        );
        c_.resize(c_.size() + fixed_width, 0);
    }
    void insert_code(usize at, u8 opcode, i32 local) {
        Vec<u8> code{opcode};
        put_uleb(code, u64(local));
        c_.insert(c_.begin() + at, code.begin(), code.end());
        for (usize k = out_.fixes.size(); k-- > 0 && out_.fixes[k].at >= at;)
            out_.fixes[k].at += u32(code.size());
        for (Vec<Pending>* list : {&pending_, &taken_})
            for (Pending& p : *list)
                if (p.at > at) p.at += code.size();
    }
    void flush() {
        for (usize k = pending_.size(); k-- > 0;) insert_code(pending_[k].at, Opc::LocalSet, local_[pending_[k].v->id]);
        pending_.clear();
    }

    void op(u32 o) {
        if (o < Opc::Simd) return c_.push_back(u8(o));
        c_.push_back(Opc::SimdPrefix);
        uleb(o - Opc::Simd);
    }
    void op_fc(u32 sub) {
        c_.push_back(Opc::Prefix);
        put_uleb(c_, sub);
    }
    void uleb(u64 v) { put_uleb(c_, v); }
    void i32c(i32 v) {
        op(Opc::I32Const);
        put_sleb(c_, v);
    }
    void i64c(i64 v) {
        op(Opc::I64Const);
        put_sleb(c_, v);
    }
    void fconst(f64 x, bool single) {
        op(single ? Opc::F32Const : Opc::F64Const);
        u64 bits = fp_bits(x, single);
        for (u32 k = 0; k < (single ? 4u : 8u); ++k) c_.push_back(u8(bits >> (8 * k)));
    }
    void int_const(ValType t, i64 v) { t == ValType::I64 ? i64c(v) : i32c(i32(v)); }
    void zero(ValType t) {
        if (is_float(t)) return fconst(0, t == ValType::F32);
        int_const(t, 0);
    }
    void addr_const(i64 v) { int_const(addr_type, v); }
    void lget(i32 l) {
        auto after = [&](const Vec<Pending>& v) {
            return any_of(v, [&](const Pending& p) { return p.at == c_.size(); });
        };
        if (c_.size() == last_set_end_ && l == last_set_ && !after(pending_) && !after(taken_)) {
            c_[last_set_at_] = Opc::LocalTee;
            last_set_end_ = SIZE_MAX;
            return;
        }
        op(Opc::LocalGet);
        uleb(u64(l));
    }
    void lset(i32 l) {
        last_set_at_ = c_.size(), last_set_ = l;
        op(Opc::LocalSet);
        uleb(u64(l));
        last_set_end_ = c_.size();
    }
    void ltee(i32 l) {
        op(Opc::LocalTee);
        uleb(u64(l));
    }
    void gget(u32 g) {
        op(Opc::GlobalGet);
        uleb(g);
    }
    void gset(u32 g) {
        op(Opc::GlobalSet);
        uleb(g);
    }
    void mem_op(u32 o, u32 bytes, u64 offset = 0, u32 memory = 0) {
        op(o);
        u32 al = u32(std::countr_zero(bytes));
        if (memory) {
            uleb(al | 0x40);
            uleb(memory);
        } else {
            uleb(al);
        }
        uleb(offset);
    }
    void fixed_addr(Fix::Kind kind, i32 index, bool is_string, ValType t = addr_type) {
        op(t == ValType::I64 ? Opc::I64Const : Opc::I32Const);
        out_.fixes.push_back({u32(c_.size()), kind, is_string, index, 0, nullptr});
        c_.resize(c_.size() + fixed_width, 0);
    }
    void int_op(u8 i32_form, ValType t, u8 delta = Opc::I64Arith) {
        op(t == ValType::I64 ? i32_form + delta : i32_form);
    }
    void f_op(u8 f32_form, ValType t, u8 delta = Opc::F64Arith) {
        op(t == ValType::F64 ? f32_form + delta : f32_form);
    }

    void convert(ValType from, ValType to) {
        if (from == to) return;
        if (!is_float(from) && !is_float(to)) return op(to == ValType::I64 ? Opc::I64ExtendI32U : Opc::I32WrapI64);
        if (is_float(from) && is_float(to)) return op(to == ValType::F64 ? Opc::F64PromoteF32 : Opc::F32DemoteF64);
        if (is_float(from)) {
            op(from == ValType::F64 ? Opc::I64ReinterpretF64 : Opc::I32ReinterpretF32);
            return convert(from == ValType::F64 ? ValType::I64 : ValType::I32, to);
        }
        ValType bits = to == ValType::F64 ? ValType::I64 : ValType::I32;
        convert(from, bits);
        op(to == ValType::F64 ? Opc::F64ReinterpretI64 : Opc::F32ReinterpretI32);
    }

    ValType type_of(const Inst* v) const { return val_type(v->ty); }
    void get(const Inst* v) { get(v, type_of(v)); }
    void get(const Inst* v, ValType want) {
        ValType have = type_of(v);
        switch (v->op) {
            case Op::Const:
                if (want == ValType::I32) return i32c(i32(v->imm));
                if (want == ValType::I64) return i64c(v->imm);
                if (want == ValType::V128 && v->imm == 0) {
                    op(Opc::V128Const);
                    c_.insert(c_.end(), 16, 0);
                    return;
                }
                i64c(v->imm);
                return convert(ValType::I64, want);
            case Op::FConst: {
                bool single = have == ValType::F32 || want == ValType::F32;
                fconst(v->fimm, single);
                return convert(single ? ValType::F32 : ValType::F64, want);
            }
            case Op::Alloca:
                lget(fp_);
                if (alloca_off_[v->id]) {
                    addr_const(i64(alloca_off_[v->id]));
                    int_op(Opc::I32Add, addr_type);
                }
                return convert(addr_type, want);
            case Op::StrAddr:
            case Op::GlobalAddr: {
                ValType t = want == ValType::I64 ? want : addr_type;
                fixed_addr(Fix::Addr, i32(v->imm), v->op == Op::StrAddr, t);
                return convert(t, want);
            }
            default: break;
        }
        if (is_deferred(v)) {
            emit(const_cast<Inst*>(v));
            return convert(have, want);
        }
        if (!pending_.empty()) {
            if (pending_.back().v == v && pending_.back().at == c_.size()) {
                taken_.push_back(pending_.back());
                pending_.pop_back();
                return convert(have, want);
            }
            if (any_of(pending_, [&](const Pending& p) { return p.v == v; })) flush();
        }
        for (const Pending& p : taken_)
            if (p.v == v) {
                insert_code(p.at, Opc::LocalTee, local_[v->id]);
                erase_if(taken_, [&](const Pending& q) { return q.v == v; });
                break;
            }
        if (local_[v->id] < 0)
            fatal("internal: wasm: operand %%%d (%s) has no local in %s", v->id, op_name(v->op), codegen_fn);
        lget(local_[v->id]);
        convert(have, want);
    }
    bool on_top(const Inst* v) const {
        return !pending_.empty() && pending_.back().v == v && pending_.back().at == c_.size();
    }
    void get_cond(const Inst* v) {
        if (type_of(v) == ValType::I64) {
            get(v);
            op(Opc::I32Eqz + Opc::I64Cmp);
            op(Opc::I32Eqz);
            return;
        }
        get(v, ValType::I32);
    }
    bool has_local(const Inst* i) const { return i->ty != Ty::None && local_[i->id] >= 0; }
    void finish(const Inst* i, ValType have) {
        if (is_deferred(i)) return convert(have, type_of(i));
        if (!has_local(i)) return op(Opc::Drop);
        convert(have, type_of(i));
        if (!stackable_.empty() && stackable_[i->id]) return pending_.push_back({i, c_.size()});
        lset(local_[i->id]);
    }

    void longjmp_catcher(const Ftl::Wasm::Structured& s) {
        i32 caught = new_local(addr_type);
        i32c(0);
        lset(state_);
        op(Opc::Loop);
        op(Opc::EmptyType);
        op(Opc::Block);
        c_.push_back(u8(addr_type));
        op(Eh::TryTable);
        op(Opc::EmptyType);
        uleb(1);
        op(Eh::Catch);
        uleb(Eh::jmp_tag);
        uleb(0);
        usize first = s.events.empty() || s.events[0].ev != Ftl::Wasm::Ev::SetState ? 0 : 1;
        for (usize k = first; k < s.events.size(); ++k) event(s, k);
        op(Opc::End);
        op(Opc::Unreachable);
        op(Opc::End);
        lset(caught);
        lget(caught);
        addr_mem_op(false, Eh::jb_frame);
        lget(fp_);
        int_op(Opc::I32Ne, addr_type, Opc::I64Cmp);
        lget(caught);
        mem_op(Opc::I32Load, 4, Eh::jb_function);
        i32c(function_id());
        op(Opc::I32Ne);
        op(Opc::I32Or);
        op(Opc::If);
        op(Opc::EmptyType);
        lget(caught);
        op(Eh::Throw);
        uleb(Eh::jmp_tag);
        op(Opc::End);
        lget(caught);
        addr_mem_op(false, Eh::jb_sp);
        gset(global_stack_pointer);
        lget(caught);
        mem_op(Opc::I32Load, 4, Eh::jb_state);
        lset(state_);
        for (const auto& [call, state] : s.resume) {
            if (local_[call->id] < 0) continue;
            lget(state_);
            i32c(i32(state));
            op(Opc::I32Eq);
            op(Opc::If);
            op(Opc::EmptyType);
            lget(caught);
            mem_op(Opc::I32Load, 4, Eh::jb_value);
            lset(local_[call->id]);
            op(Opc::End);
        }
        op(Opc::Br);
        uleb(0);
        op(Opc::End);
        op(Opc::Unreachable);
    }

    void addr_mem_op(bool store, u64 offset) {
        mem_op(store ? (wide ? Opc::I64Store : Opc::I32Store) : (wide ? Opc::I64Load : Opc::I32Load), wide ? 8 : 4, offset);
    }
    void record_setjmp(const Ftl::Wasm::Structured& s, const Inst* call) {
        auto r = find_if(s.resume, [&](const auto& p) { return p.first == call; });
        get(call->ops[0], addr_type);
        lget(fp_);
        addr_mem_op(true, Eh::jb_frame);
        get(call->ops[0], addr_type);
        i32c(i32(r->second));
        mem_op(Opc::I32Store, 4, Eh::jb_state);
        get(call->ops[0], addr_type);
        gget(global_stack_pointer);
        addr_mem_op(true, Eh::jb_sp);
        get(call->ops[0], addr_type);
        i32c(function_id());
        mem_op(Opc::I32Store, 4, Eh::jb_function);
    }
    i32 function_id() const {
        u32 h = 2166136261u;
        for (char ch : f_.name) h = (h ^ u8(ch)) * 16777619u;
        return i32(h);
    }

    void prologue() {
        if (!frame_) return;
        gget(global_stack_pointer);
        ltee(saved_sp_);
        addr_const(i64(frame_));
        int_op(Opc::I32Sub, addr_type);
        if (align_ > 16) {
            addr_const(-i64(align_));
            int_op(Opc::I32And, addr_type);
        }
        ltee(fp_);
        addr_const(i64(stack_floor));
        int_op(Opc::I32LtU, addr_type, Opc::I64Cmp);
        op(Opc::If);
        op(Opc::EmptyType);
        op(Opc::Unreachable);
        op(Opc::End);
        lget(fp_);
        gset(global_stack_pointer);
    }
    void epilogue() {
        if (!frame_) return;
        lget(saved_sp_);
        gset(global_stack_pointer);
    }

    void copies(const Block* pred, const Block* succ) {
        usize k = pred_index(succ, pred);
        if (k == SIZE_MAX) fatal("internal: wasm: an edge without its predecessor in {}", codegen_fn);
        SmallVec<i32, 8> dst;
        for (const Inst* p : succ->phis()) {
            if (p->dead || local_[p->id] < 0) continue;
            get(p->ops[k], type_of(p));
            dst.push_back(local_[p->id]);
        }
        for (usize j = dst.size(); j-- > 0;) lset(dst[j]);
    }

    void event(const Ftl::Wasm::Structured& s, usize at) {
        using Ftl::Wasm::Ev;
        const Ftl::Wasm::Event& e = s.events[at];
        usize n = at + 1;
        if (n < s.events.size() && s.events[n].ev == Ev::Copies && s.events[n].negate) ++n;
        const Ftl::Wasm::Event* next = n < s.events.size() ? &s.events[n] : nullptr;
        switch (e.ev) {
            case Ev::Block:
            case Ev::Loop:
                op(e.ev == Ev::Block ? Opc::Block : Opc::Loop);
                op(Opc::EmptyType);
                return;
            case Ev::If:
            case Ev::BrIf:
                get_cond(f_.blocks[e.ev == Ev::If ? e.a : e.b]->terminator()->ops[0]);
                if (e.negate) op(Opc::I32Eqz);
                if (e.ev == Ev::BrIf) {
                    op(Opc::BrIf);
                    uleb(e.a);
                    return;
                }
                op(Opc::If);
                op(Opc::EmptyType);
                return;
            case Ev::Else: op(Opc::Else); return;
            case Ev::End: op(Opc::End); return;
            case Ev::Code: {
                if (e.b) {
                    u32 piece = 0, pieces = 1;
                    for (const Inst* i : f_.blocks[e.a]->insts) pieces += Ftl::Wasm::is_setjmp_call(i);
                    for (Inst* i : f_.blocks[e.a]->insts) {
                        if (piece == e.b - 1 && !i->dead && i->op != Op::Phi && !is_terminator(i->op)) inst(i);
                        if (!Ftl::Wasm::is_setjmp_call(i)) continue;
                        if (piece++ == e.b - 1) record_setjmp(s, i);
                    }
                    if (e.b < pieces) return flush();
                }
                tail_ = e.b ? nullptr : tail_call(f_.blocks[e.a]);
                for (Inst* i : f_.blocks[e.a]->insts)
                    if (!e.b && !i->dead && i->op != Op::Phi && !is_terminator(i->op) && !is_folded(i)) inst(i);
                const Inst* t = f_.blocks[e.a]->terminator();
                bool reads = next && !t->ops.empty()
                    && ((next->ev == Ev::If && next->a == e.a) || (next->ev == Ev::BrIf && next->b == e.a)
                        || (next->ev == Ev::Return && next->a == e.a));
                const Inst* top = reads && on_top(t->ops[0]) ? take_back(pending_).v : nullptr;
                flush();
                if (top) pending_.push_back({top, c_.size()});
                return;
            }
            case Ev::Copies: {
                const Block* b = f_.blocks[e.a];
                usize before = c_.size();
                copies(b, b->succs[e.b]);
                for (Pending& p : pending_)
                    if (p.at == before) p.at = c_.size();
                return;
            }
            case Ev::Br:
                op(Opc::Br);
                uleb(e.a);
                return;
            case Ev::BrTable:
                if (e.a != Ftl::Wasm::state_local) return switch_table(s, e);
                lget(state_);
                op(Opc::BrTable);
                uleb(s.states - 1);
                for (u32 k = 0; k < s.states; ++k) uleb(s.table[e.b + k]);
                return;
            case Ev::SetState:
                i32c(i32(e.a));
                lset(state_);
                return;
            case Ev::Return:
                if (!tail_ || tail_->block != f_.blocks[e.a]) ret(f_.blocks[e.a]->terminator());
                return;
            case Ev::Unreachable: op(Opc::Unreachable); return;
        }
    }

    static bool fits_u32(const Inst* v) {
        SmallVec<const Inst*, 8> seen;
        bool phi_failed = false;
        auto fits = [&](this auto& self, const Inst* x) -> bool {
            if (x->ty != Ty::I64) return x->ty == Ty::I32;
            switch (x->op) {
                case Op::ZExt:
                case Op::ZExt8:
                case Op::ZExt16: return true;
                case Op::Const: return u64(x->imm) >> 32 == 0;
                case Op::Load: return !x->mem_signed && x->mem != Ty::None && ty_size(x->mem) <= 4;
                case Op::And: return self(x->ops[0]) || self(x->ops[1]);
                case Op::Phi:
                    if (contains(seen, x)) return true;
                    if (seen.size() >= 16) return false;
                    seen.push_back(x);
                    if (std::ranges::all_of(x->ops, self)) return true;
                    phi_failed = true;
                    return false;
                default: return false;
            }
        };
        return fits(v) && !phi_failed;
    }
    void switch_table(const Ftl::Wasm::Structured& s, const Ftl::Wasm::Event& e) {
        const Inst* t = f_.blocks[e.a]->terminator();
        auto [first, last] = switch_cases(f_, t);
        u64 lo = first->lo, span = last[-1].hi - lo + 1;
        bool wide = type_of(t->ops[0]) == ValType::I64 && !(last[-1].hi >> 32 == 0 && fits_u32(t->ops[0]));
        ValType vt = wide ? ValType::I64 : ValType::I32;
        get(t->ops[0], vt);
        if (lo) {
            int_const(vt, i64(lo));
            int_op(Opc::I32Sub, vt);
        }
        if (vt == ValType::I64) {
            i32 x = scratch(ValType::I64);
            ltee(x);
            op(Opc::I32WrapI64);
            i32c(i32(span));
            lget(x);
            i64c(i64(span));
            int_op(Opc::I32LtU, ValType::I64, Opc::I64Cmp);
            op(Opc::Select);
        }
        op(Opc::BrTable);
        uleb(span);
        for (const SwitchCase* c = first; c != last; ++c)
            for (u64 v = c == first ? c->lo : c[-1].hi + 1;; ++v) {
                uleb(s.table[e.b + (v < c->lo ? 0 : c->succ)]);
                if (v == c->hi) break;
            }
        uleb(s.table[e.b]);
    }
    void ret(const Inst* i) {
        if (i->ops.size() != out_.sig.results.size())
            fatal("internal: wasm: a return of %zu values in %s (%zu results)", i->ops.size(), codegen_fn,
                  out_.sig.results.size());
        for (usize k = 0; k < i->ops.size(); ++k) get(i->ops[k], out_.sig.results[k]);
        epilogue();
        op(Opc::Return);
    }

    void int_binary(Inst* i) {
        ValType t = type_of(i);
        get(i->ops[0], t);
        get(i->ops[1], t);
        u8 o = 0;
        switch (i->op) {
            case Op::Add:  o = Opc::I32Add;  break;  case Op::Sub:  o = Opc::I32Sub;  break;
            case Op::Mul:  o = Opc::I32Mul;  break;  case Op::SDiv: o = Opc::I32DivS; break;
            case Op::UDiv: o = Opc::I32DivU; break;  case Op::SRem: o = Opc::I32RemS; break;
            case Op::URem: o = Opc::I32RemU; break;  case Op::And:  o = Opc::I32And;  break;
            case Op::Or:   o = Opc::I32Or;   break;  case Op::Xor:  o = Opc::I32Xor;  break;
            case Op::Shl:  o = Opc::I32Shl;  break;  case Op::Shr:  o = Opc::I32ShrU; break;
            case Op::Sar:  o = Opc::I32ShrS; break;  case Op::Rotl: o = Opc::I32Rotl; break;
            default: fatal("internal: wasm: int_binary");
        }
        int_op(o, t);
        finish(i, t);
    }
    void compare(Inst* i) {
        if (is_int_compare(i->op)) {
            static constexpr u8 forms[] = {Opc::I32Eq, Opc::I32Ne, Opc::I32LtS, Opc::I32LeS, Opc::I32GtS,
                                           Opc::I32GeS, Opc::I32LtU, Opc::I32LeU, Opc::I32GtU, Opc::I32GeU};
            ValType t = type_of(i->ops[0]);
            if (t != ValType::I32 && t != ValType::I64) t = ValType::I64;
            get(i->ops[0], t);
            get(i->ops[1], t);
            int_op(forms[int(i->op) - int(Op::Eq)], t, Opc::I64Cmp);
        } else {
            static constexpr u8 forms[] = {Opc::F32Eq, Opc::F32Ne, Opc::F32Lt, Opc::F32Le, Opc::F32Gt, Opc::F32Ge};
            ValType t = type_of(i->ops[0]);
            get(i->ops[0], t);
            get(i->ops[1], t);
            f_op(forms[int(i->op) - int(Op::FEq)], t, Opc::F64Cmp);
        }
        finish(i, ValType::I32);
    }

    void vector(Inst* i) {
        static constexpr u32 forms[2][5] = {
            {Opc::F64x2Add, Opc::F64x2Sub, Opc::F64x2Mul, Opc::F64x2Div, Opc::F64x2Sqrt},
            {Opc::F32x4Add, Opc::F32x4Sub, Opc::F32x4Mul, Opc::F32x4Div, Opc::F32x4Sqrt}};
        bool f32 = i->ty == Ty::V128 && i->mem == Ty::F32, lanes = f32 || i->ty == Ty::V2F64;
        if (i->is_const(0) || (i->op == Op::Splat && i->ops[0]->is_const(0))) {
            op(Opc::V128Const);
            c_.insert(c_.end(), 16, 0);
        } else if (i->op == Op::VConst && ty_size(i->ty) == 16) {
            op(Opc::V128Const);
            const u8* bytes = vconst_bytes(mod_, f_, i);
            c_.insert(c_.end(), bytes, bytes + 16);
        } else if (i->op == Op::Splat && lanes && i->imm == 0 && i->ops[0]->ty == (f32 ? Ty::F32 : Ty::F64)) {
            get(i->ops[0], f32 ? ValType::F32 : ValType::F64);
            op(f32 ? Opc::F32x4Splat : Opc::F64x2Splat);
        } else if (i->op == Op::Copy || i->op == Op::Bitcast) {
            get(i->ops[0], ValType::V128);
        } else if (lanes && i->op >= Op::FAdd && i->op <= Op::FDiv) {
            get(i->ops[0], ValType::V128);
            get(i->ops[1], ValType::V128);
            op(forms[f32][int(i->op) - int(Op::FAdd)]);
        } else if (lanes && i->op == Op::FSqrt) {
            get(i->ops[0], ValType::V128);
            op(forms[f32][4]);
        } else {
            fatal("internal: wasm: vector operation '{}' in {}: no simd128 form (ir/passes.h target_vector_op)",
                  op_name(i->op), codegen_fn);
        }
        finish(i, ValType::V128);
    }
    static u8 int_load(ValType t, u32 size, bool sign) {
        if (t == ValType::I32)
            return size == 1   ? (sign ? Opc::I32Load8S : Opc::I32Load8U)
                 : size == 2 ? (sign ? Opc::I32Load16S : Opc::I32Load16U)
                             : Opc::I32Load;
        return size == 1   ? (sign ? Opc::I64Load8S : Opc::I64Load8U)
             : size == 2 ? (sign ? Opc::I64Load16S : Opc::I64Load16U)
             : size == 4 ? (sign ? Opc::I64Load32S : Opc::I64Load32U)
                         : Opc::I64Load;
    }
    static u8 int_store(ValType t, u32 size) {
        if (t == ValType::I32) return size == 1 ? Opc::I32Store8 : size == 2 ? Opc::I32Store16 : Opc::I32Store;
        return size == 1 ? Opc::I64Store8 : size == 2 ? Opc::I64Store16 : size == 4 ? Opc::I64Store32 : Opc::I64Store;
    }
    void load(Inst* i) {
        Ty mem = i->mem == Ty::None ? i->ty : i->mem;
        Address a = push_address(i->ops[0]);
        if (is_vec_ty(mem)) return access(Opc::V128Load, 16, a), finish(i, ValType::V128);
        u32 size = ty_size(mem);
        if (mem == Ty::F32 || mem == Ty::F64) {
            access(mem == Ty::F32 ? Opc::F32Load : Opc::F64Load, size, a);
            return finish(i, val_type(mem));
        }
        ValType t = size == 8 || is_wide(type_of(i)) ? ValType::I64 : ValType::I32;
        access(int_load(t, size, i->mem_signed), size, a);
        finish(i, t);
    }
    void store(Inst* i) {
        Inst* v = i->ops[1];
        Ty mem = i->mem == Ty::None ? v->ty : i->mem;
        Address a = push_address(i->ops[0]);
        if (is_vec_ty(mem)) return get(v, ValType::V128), access(Opc::V128Store, 16, a);
        u32 size = ty_size(mem);
        if (mem == Ty::F32 || mem == Ty::F64) {
            get(v, val_type(mem));
            return access(mem == Ty::F32 ? Opc::F32Store : Opc::F64Store, size, a);
        }
        bool wide = size == 8 || type_of(v) == ValType::I64;
        ValType t = wide ? ValType::I64 : ValType::I32;
        get(v, t);
        access(int_store(t, size), size, a);
    }

    void fix(Fix::Kind kind, Function* g) {
        out_.fixes.push_back({u32(c_.size()), kind, false, -1, 0, g});
        c_.resize(c_.size() + fixed_width, 0);
    }
    static bool table_call(const Function* g) {
        return !g->fnptr_table.empty() && g->dispatch_arg >= 0 && usize(g->dispatch_arg) < g->params.size()
            && g->params[g->dispatch_arg] == ptr_ty;
    }

    const Inst* tail_call(const Block* b) {
        const Inst* c = nullptr;
        return tail_miss(b, c) == TailMiss::None ? c : nullptr;
    }
    TailMiss tail_miss(const Block* b, const Inst*& c) {
        const Vec<Inst*>& in = b->insts;
        c = in.size() >= 2 && in.back()->op == Op::Ret ? in[in.size() - 2] : nullptr;
        if (!c || c->op != Op::Call) return TailMiss::WorkAfter;
        if (!c->callee) return TailMiss::Other;
        const Function* g = c->callee;
        if (!lex_options.optimize && (!c->musttail || (g->dispatch_arg >= 0 && g->fnptr_table.empty())))
            return TailMiss::PointerAtO0;
        const Inst* r = in.back();
        if (f_.calls_setjmp || IR::returns_twice(g->name)) return TailMiss::Setjmp;
        if (r->ops.size() > 1 || (r->ops.size() == 1 && r->ops[0] != c)) return TailMiss::WorkAfter;
        if ((g->undefined && target_host_function(g->name) && host_import(g->name).first.empty()) || bulk_memory(g)
            || (g->is_runtime && g->name == "__ftl_fnptr_raw") || g->params.size() != c->ops.size()
            || !(sig_of(*g).results == out_.sig.results))
            return TailMiss::Other;
        if (frame_escapes_ < 0) {
            Vec<u8> slot(usize(f_.next_id), 0);
            for (bool more = true; more;) {
                more = false;
                for (const Inst* i : insts_of(f_))
                    if (!slot[i->id] && !i->dead
                        && (i->op == Op::Alloca
                            || (i->op == Op::Add && i->ops[0] != i->ops[1]
                                && (slot[i->ops[0]->id] || slot[i->ops[1]->id]))))
                        slot[i->id] = 1, more = true;
            }
            frame_escapes_ = 0;
            for (const Inst* i : insts_of(f_))
                for (usize k = 0; k < i->ops.size() && !i->dead; ++k)
                    if (slot[i->ops[k]->id] && !(slot[i->id] && i->op == Op::Add)
                        && !((i->op == Op::Load || i->op == Op::Store) && k == 0))
                        frame_escapes_ = 1;
        }
        return frame_escapes_ ? TailMiss::LocalAddress : TailMiss::None;
    }
    void note_musttail(ThinVec<MustTail>& list) {
        for (const Inst* c : insts_of(f_)) {
            if (c->op != Op::Call || !c->musttail || c->dead) continue;
            const Inst* t = nullptr;
            TailMiss why = tail_miss(c->block, t);
            if (t != c || why != TailMiss::None) missed_tail(list, c, t != c ? TailMiss::WorkAfter : why);
        }
    }
    static constexpr u64 max_moves = 64;
    i32 moves(const Inst* dst, const Inst* src, u64 fill, u64 n) {
        i32 d = scratch(addr_type), s = src ? scratch(addr_type) : -1;
        get(dst, addr_type);
        lset(d);
        if (src) get(src, addr_type), lset(s);
        for (u64 at = 0; at < n;) {
            u32 w = n - at >= 8 ? 8 : n - at >= 4 ? 4 : n - at >= 2 ? 2 : 1;
            ValType t = w == 8 ? ValType::I64 : ValType::I32;
            lget(d);
            if (s >= 0) lget(s), mem_op(int_load(t, w, false), w, at);
            else int_const(t, i64(fill * 0x0101010101010101ULL));
            mem_op(int_store(t, w), w, at);
            at += w;
        }
        return d;
    }
    void bulk_op(u32 bulk) {
        op_fc(bulk);
        uleb(0);
        if (bulk == Opc::MemoryCopy) uleb(0);
    }
    void bulk_call(Inst* i, u32 bulk) {
        const Inst* n = i->ops[2];
        bool copy = bulk == Opc::MemoryCopy;
        if (n->op == Op::Const && u64(n->imm) <= max_moves && i->callee->name != "memmove"
            && (copy || i->ops[1]->op == Op::Const)) {
            i32 d = moves(i->ops[0], copy ? i->ops[1] : nullptr, copy ? 0 : u8(i->ops[1]->imm),
                          u64(n->imm));
            if (!has_local(i)) return;
            lget(d);
            return finish(i, addr_type);
        }
        bool used = has_local(i);
        i32 dst = used ? scratch(addr_type) : -1;
        get(i->ops[0], addr_type);
        if (used) ltee(dst);
        get(i->ops[1], bulk == Opc::MemoryFill ? ValType::I32 : addr_type);
        get(i->ops[2], addr_type);
        bulk_op(bulk);
        if (!used) return;
        lget(dst);
        finish(i, addr_type);
    }
    void call(Inst* i) {
        Function* g = i->callee;
        if (!g) fatal("internal: wasm: call without a callee in {}", codegen_fn);
        if (g->undefined && target_host_function(g->name) && host_import(g->name).first.empty()) return intrinsic(i);
        if (g->is_runtime && g->name == "__ftl_fnptr_raw") return fnptr_raw(i);
        if (u32 bulk = bulk_memory(g); bulk && i->ops.size() == 3) return bulk_call(i, bulk);
        for (usize k = 0; k < g->params.size(); ++k) {
            ValType t = val_type(g->params[k]);
            if (k < i->ops.size()) get(i->ops[k], t);
            else zero(t);
        }
        if (table_call(g)) {
            Inst* id = i->ops[g->dispatch_arg];
            get(id, ValType::I32);
            if (!g->fnptr_unchecked) {
                i32c(0);
                get(id, addr_type);
                addr_const(i64(g->fnptr_table.size()));
                int_op(Opc::I32LtU, addr_type, Opc::I64Cmp);
                op(Opc::Select);
            }
            op(Opc::I32Const);
            fix(Fix::TableBase, g);
            op(Opc::I32Add);
            if (i == tail_) epilogue();
            op(i == tail_ ? Opc::ReturnCallIndirect : Opc::CallIndirect);
            fix(Fix::Type, g);
            uleb(0);
        } else {
            if (i == tail_) epilogue();
            op(i == tail_ ? Opc::ReturnCall : Opc::Call);
            fix(Fix::Func, g);
        }
        if (i == tail_) return;
        Sig s = sig_of(*g);
        if (s.results.empty()) {
            if (has_local(i)) {
                i64c(0);
                finish(i, ValType::I64);
            }
            return;
        }
        if (s.results.size() == 2) {
            const Inst* hi = f_.has_call_hi ? call_hi_[i->id] : nullptr;
            if (hi && local_[hi->id] >= 0) {
                convert(s.results[1], type_of(hi));
                lset(local_[hi->id]);
            } else {
                op(Opc::Drop);
            }
        } else if (s.results.size() > 2) {
            fatal("internal: wasm: a call of '%s' with %zu results in %s", g->name.c_str(), s.results.size(),
                  codegen_fn);
        }
        finish(i, s.results[0]);
    }
    void fnptr_raw(Inst* i) {
        get(i->ops[0], addr_type);
        addr_const(65536);
        int_op(Opc::I32GeU, addr_type, Opc::I64Cmp);
        op(Opc::If);
        op(Opc::EmptyType);
        op(Opc::Unreachable);
        op(Opc::End);
        if (has_local(i)) {
            zero(type_of(i));
            finish(i, type_of(i));
        }
    }
    void intrinsic(Inst* i) {
        StringView n = i->callee->name;
        if (n == "__ftl_wasm_memory_size") {
            op(Opc::MemorySize);
            uleb(0);
            return finish(i, addr_type);
        }
        if (n == "__ftl_wasm_memory_grow" && i->ops.size() == 1) {
            get(i->ops[0], addr_type);
            op(Opc::MemoryGrow);
            uleb(0);
            return finish(i, addr_type);
        }
        if (n == "__ftl_wasm_heap_base") {
            fixed_addr(Fix::HeapBase, -1, false);
            return finish(i, addr_type);
        }
        if (n == "__ftl_wasm_trap") return op(Opc::Unreachable);
        if (n == "__ftl_wasm_longjmp" && i->ops.size() == 2) {
            get(i->ops[0], addr_type);
            get(i->ops[1], ValType::I32);
            mem_op(Opc::I32Store, 4, Eh::jb_value);
            get(i->ops[0], addr_type);
            op(Eh::Throw);
            return uleb(Eh::jmp_tag);
        }
        fatal("internal: wasm: unknown intrinsic '{}' (in {})", i->callee->name, codegen_fn);
    }

    void asm_op(Inst* i) {
        AsmOp k = asm_kind(i);
        i64 arg = asm_arg(i);
        switch (k) {
            case AsmOp::Trap: return op(Opc::Unreachable);
            case AsmOp::Pause:
            case AsmOp::Mfence:
            case AsmOp::Barrier:
                if (has_local(i)) {
                    i64c(0);
                    finish(i, ValType::I64);
                }
                return;
            case AsmOp::FrameAddr:
                gget(global_stack_pointer);
                return finish(i, addr_type);
            case AsmOp::ThreadPtr:
                gget(global_thread_pointer);
                return finish(i, addr_type);
            case AsmOp::ReturnAddr:
                addr_const(0);
                return finish(i, addr_type);
            case AsmOp::AtomicLoad:
            case AsmOp::AtomicStore:
            case AsmOp::AtomicXchg:
            case AsmOp::AtomicXadd:
            case AsmOp::AtomicCas:
            case AsmOp::AtomicAnd:
            case AsmOp::AtomicOr:
            case AsmOp::AtomicXor:
            case AsmOp::AtomicNand: return atomic(i, k, u32(arg));
            case AsmOp::AtomicCas16: return cas16(i);
            default: fatal("wasm: unsupported asm operation %d in %s", int(k), codegen_fn);
        }
    }
    void atomic(Inst* i, AsmOp k, u32 size) {
        if (size != 1 && size != 2 && size != 4 && size != 8) size = 8;
        constexpr ValType L = ValType::I64;
        i32 addr = scratch(addr_type), old = scratch(L);
        get(i->ops[1], addr_type);
        ltee(addr);
        mem_op(int_load(L, size, false), size);
        lset(old);
        auto store_value = [&](auto value) {
            lget(addr);
            value();
            mem_op(int_store(L, size), size);
        };
        auto operand = [&] { get(i->ops[2], L); };
        switch (k) {
            case AsmOp::AtomicLoad: break;
            case AsmOp::AtomicStore:
            case AsmOp::AtomicXchg: store_value(operand); break;
            case AsmOp::AtomicXadd:
            case AsmOp::AtomicAnd:
            case AsmOp::AtomicOr:
            case AsmOp::AtomicXor:
            case AsmOp::AtomicNand: {
                u8 o = k == AsmOp::AtomicXadd ? Opc::I32Add
                    : k == AsmOp::AtomicOr    ? Opc::I32Or
                    : k == AsmOp::AtomicXor   ? Opc::I32Xor
                                              : Opc::I32And;
                store_value([&] {
                    lget(old);
                    operand();
                    int_op(o, L);
                    if (k != AsmOp::AtomicNand) return;
                    i64c(-1);
                    int_op(Opc::I32Xor, L);
                });
                break;
            }
            case AsmOp::AtomicCas: {
                lget(old);
                get(i->ops[0], L);
                if (size < 8) {
                    i64c(i64((u64{1} << (8 * size)) - 1));
                    int_op(Opc::I32And, L);
                }
                int_op(Opc::I32Eq, L, Opc::I64Cmp);
                op(Opc::If);
                op(Opc::EmptyType);
                store_value(operand);
                op(Opc::End);
                break;
            }
            default: break;
        }
        if (k == AsmOp::AtomicStore) {
            if (has_local(i)) {
                lget(old);
                finish(i, L);
            }
            return;
        }
        lget(old);
        finish(i, L);
    }

    void cas16(Inst* i) {
        constexpr ValType L = ValType::I64;
        i32 p = scratch(addr_type), e = scratch(addr_type), lo = scratch(L), hi = scratch(L);
        get(i->ops[1], addr_type);
        lset(p);
        get(i->ops[2], addr_type);
        lset(e);
        lget(p);
        mem_op(Opc::I64Load, 8);
        lset(lo);
        lget(p);
        mem_op(Opc::I64Load, 8, 8);
        lset(hi);
        lget(lo);
        lget(e);
        mem_op(Opc::I64Load, 8);
        int_op(Opc::I32Eq, L, Opc::I64Cmp);
        lget(hi);
        lget(e);
        mem_op(Opc::I64Load, 8, 8);
        int_op(Opc::I32Eq, L, Opc::I64Cmp);
        op(Opc::I32And);
        op(Opc::If);
        op(u8(ValType::I32));
        for (u32 half : {0u, 8u}) {
            lget(p);
            get(i->ops[3], addr_type);
            mem_op(Opc::I64Load, 8, half);
            mem_op(Opc::I64Store, 8, half);
        }
        i32c(1);
        op(Opc::Else);
        lget(e);
        lget(lo);
        mem_op(Opc::I64Store, 8);
        lget(e);
        lget(hi);
        mem_op(Opc::I64Store, 8, 8);
        i32c(0);
        op(Opc::End);
        finish(i, ValType::I32);
    }

    void float_to_int(Inst* i) {
        ValType from = type_of(i->ops[0]), to = type_of(i);
        if (to != ValType::I32) to = ValType::I64;
        bool wide = to == ValType::I64;
        i32 x = scratch(from);
        auto constant = [&](f64 v) { fconst(v, from == ValType::F32); };
        auto guarded = [&](auto out_of_range) {
            ltee(x);
            f_op(Opc::F32Abs, from);
            constant(wide ? 0x1p63 : 0x1p31);
            f_op(Opc::F32Lt, from, Opc::F64Cmp);
            op(Opc::If);
            op(u8(to));
            lget(x);
            op(Opc::I32TruncF32S + (wide ? 6 : 0) + (from == ValType::F64 ? 2 : 0));
            op(Opc::Else);
            out_of_range();
            op(Opc::End);
        };
        get(i->ops[0], from);
        guarded([&] {
            if (i->imm == fp_to_u64) {
                lget(x);
                constant(0x1p63);
                f_op(Opc::F32Sub, from);
                guarded([&] { i64c(0); });
            }
            int_const(to, wide ? INT64_MIN : INT32_MIN);
            if (i->imm == fp_to_u64) int_op(Opc::I32Or, to);
        });
        finish(i, to);
    }

    void bswap(Inst* i) {
        ValType t = type_of(i) == ValType::I64 ? ValType::I64 : ValType::I32;
        u32 n = t == ValType::I64 ? 8 : 4;
        i32 x = scratch(t);
        get(i->ops[0], t);
        lset(x);
        auto c = [&](u64 v) { int_const(t, i64(v)); };
        auto term = [&](u32 k) {
            u32 to = n - 1 - k, shift = 8 * (to > k ? to - k : k - to);
            lget(x);
            if (to > k) {
                if (to != n - 1) c(u64{0xff} << (8 * k)), int_op(Opc::I32And, t);
                c(shift), int_op(Opc::I32Shl, t);
            } else {
                c(shift), int_op(Opc::I32ShrU, t);
                if (k != n - 1) c(u64{0xff} << (8 * to)), int_op(Opc::I32And, t);
            }
        };
        auto* fg = this;
        auto tree = [&](this auto& self, u32 lo, u32 count) -> void {
            if (count == 1) return term(lo);
            self(lo, count / 2);
            self(lo + count / 2, count / 2);
            fg->int_op(Opc::I32Or, t);
        };
        tree(0, n);
        finish(i, t);
    }

    static bool reads(const Inst* v, const Inst* x, int depth) {
        return v == x || (depth > 0 && any_of(v->ops, [&](const Inst* o) { return reads(o, x, depth - 1); }));
    }
    bool conditional_update(Inst* i, ValType t) {
        if (is_float(t)) return false;
        for (usize arm : {1, 2}) {
            const Inst *a = i->ops[arm], *old = i->ops[3 - arm];
            if (!is_deferred(a) || type_of(a) != t || old->is_const()) continue;
            u8 o = a->op == Op::Add ? Opc::I32Add
                : a->op == Op::Sub  ? Opc::I32Sub
                : a->op == Op::Xor  ? Opc::I32Xor
                : a->op == Op::Or   ? Opc::I32Or
                                    : u8{0};
            if (!o) continue;
            const Inst* x = a->ops[0] == old ? a->ops[1] : a->ops[1] == old && a->op != Op::Sub ? a->ops[0] : nullptr;
            if (!x || x == old || x->is_const() || reads(i->ops[0], old, 2)) continue;
            get(old, t);
            if (arm == 1) get(x, t);
            int_const(t, 0);
            if (arm == 2) get(x, t);
            get_cond(i->ops[0]);
            op(Opc::Select);
            int_op(o, t);
            finish(i, t);
            return true;
        }
        return false;
    }

    void inst(Inst* i) {
        taken_.clear();
        for (u32& d : depth_) d = 0;
        emit(i);
    }
    void emit(Inst* i) {
        u32 at[5];
        std::copy(std::begin(depth_), std::end(depth_), at);
        emit_one(i);
        std::copy(at, at + 5, depth_);
    }
    void emit_one(Inst* i) {
        if (is_compare(i->op)) return compare(i);
        if (is_vec_ty(i->ty) && i->op != Op::Load && i->op != Op::Phi) return vector(i);
        switch (i->op) {
            case Op::Const:
            case Op::FConst:
            case Op::GlobalAddr:
            case Op::StrAddr:
            case Op::Alloca:
            case Op::Arg:
            case Op::CallHi: return;
            case Op::Add: case Op::Sub: case Op::Mul: case Op::SDiv: case Op::UDiv: case Op::SRem: case Op::URem:
            case Op::And: case Op::Or:  case Op::Xor: case Op::Shl:  case Op::Sar:  case Op::Shr:  case Op::Rotl:
                return int_binary(i);
            case Op::Load: return load(i);
            case Op::Store: return store(i);
            case Op::Neg: {
                ValType t = type_of(i);
                int_const(t, 0);
                get(i->ops[0], t);
                int_op(Opc::I32Sub, t);
                return finish(i, t);
            }
            case Op::Not: {
                ValType t = type_of(i);
                get(i->ops[0], t);
                int_const(t, -1);
                int_op(Opc::I32Xor, t);
                return finish(i, t);
            }
            case Op::Clz:
            case Op::Ctz:
            case Op::Popcnt: {
                ValType t = type_of(i->ops[0]) == ValType::I64 ? ValType::I64 : ValType::I32;
                get(i->ops[0], t);
                int_op(i->op == Op::Clz ? Opc::I32Clz : i->op == Op::Ctz ? Opc::I32Ctz : Opc::I32Popcnt, t);
                return finish(i, t);
            }
            case Op::Bswap: return bswap(i);
            case Op::FAdd:
            case Op::FSub:
            case Op::FMul:
            case Op::FDiv: {
                ValType t = type_of(i);
                get(i->ops[0], t);
                get(i->ops[1], t);
                f_op(i->op == Op::FAdd   ? Opc::F32Add
                     : i->op == Op::FSub ? Opc::F32Sub
                     : i->op == Op::FMul ? Opc::F32Mul
                                         : Opc::F32Div,
                     t);
                return finish(i, t);
            }
            case Op::FNeg:
            case Op::FSqrt:
            case Op::FAbs:
            case Op::FRound: {
                ValType t = type_of(i);
                get(i->ops[0], t);
                u8 o = i->op == Op::FNeg ? Opc::F32Neg : i->op == Op::FSqrt ? Opc::F32Sqrt : Opc::F32Abs;
                if (i->op == Op::FRound) {
                    static constexpr u8 modes[] = {Opc::F32Nearest, Opc::F32Floor, Opc::F32Ceil, Opc::F32Trunc};
                    o = i->imm & 4 ? Opc::F32Nearest : modes[i->imm & 3];
                }
                f_op(o, t);
                return finish(i, t);
            }
            case Op::FCopySign: {
                ValType t = type_of(i);
                get(i->ops[0], t);
                get(i->ops[1], t);
                f_op(Opc::F32Copysign, t);
                return finish(i, t);
            }
            case Op::SExt:
                get(i->ops[0], ValType::I32);
                op(Opc::I64ExtendI32S);
                return finish(i, ValType::I64);
            case Op::ZExt:
                get(i->ops[0], ValType::I32);
                op(Opc::I64ExtendI32U);
                return finish(i, ValType::I64);
            case Op::Trunc:
                get(i->ops[0], ValType::I32);
                return finish(i, ValType::I32);
            case Op::SExt8:
            case Op::SExt16:
            case Op::ZExt8:
            case Op::ZExt16: {
                ValType t = type_of(i);
                get(i->ops[0], t);
                if (i->op == Op::SExt8) int_op(Opc::I32Extend8S, t, Opc::I64Extend8S - Opc::I32Extend8S);
                else if (i->op == Op::SExt16) int_op(Opc::I32Extend16S, t, Opc::I64Extend8S - Opc::I32Extend8S);
                else {
                    i32 mask = i->op == Op::ZExt8 ? 0xff : 0xffff;
                    int_const(t, mask);
                    int_op(Opc::I32And, t);
                }
                return finish(i, t);
            }
            case Op::SIToF:
            case Op::UIToF: {
                ValType from = type_of(i->ops[0]) == ValType::I64 ? ValType::I64 : ValType::I32, to = type_of(i);
                get(i->ops[0], from);
                u8 o = (to == ValType::F64 ? Opc::F64ConvertI32S : Opc::F32ConvertI32S) + (i->op == Op::UIToF ? 1 : 0)
                    + (from == ValType::I64 ? 2 : 0);
                op(o);
                return finish(i, to);
            }
            case Op::FToSI: return float_to_int(i);
            case Op::FRound32:
                get(i->ops[0], ValType::F32);
                return finish(i, ValType::F32);
            case Op::FExt:
            case Op::FTrunc:
            case Op::Bitcast:
            case Op::Copy:
                get(i->ops[0]);
                return finish(i, type_of(i->ops[0]));
            case Op::Select: {
                ValType t = type_of(i);
                if (conditional_update(i, t)) return;
                get(i->ops[1], t);
                get(i->ops[2], t);
                get_cond(i->ops[0]);
                op(Opc::Select);
                return finish(i, t);
            }
            case Op::Call: return call(i);
            case Op::Syscall:
                if (asm_kind(i) == AsmOp::Syscall)
                    fatal("a system call in {}: WebAssembly has none", codegen_fn);
                return asm_op(i);
            case Op::MemCopy:
                if (u64(i->imm) <= max_moves) {
                    moves(i->ops[0], i->ops[1], 0, u64(i->imm));
                    return;
                }
                get(i->ops[0], addr_type);
                get(i->ops[1], addr_type);
                addr_const(i->imm);
                return bulk_op(Opc::MemoryCopy);
            case Op::VMem:
                if (is_prefetch(i)) return;
                [[fallthrough]];
            default: fatal("internal: wasm: cannot generate code for '{}' (in {})", op_name(i->op), codegen_fn);
        }
    }
};

bool emit_handwritten(Function* f, FuncCode& out) {
    u32 bulk = bulk_memory(f);
    if (!bulk) return false;
    bool fill = bulk == Opc::MemoryFill;
    out.sig = sig_of(*f);
    Vec<u8>& c = out.body;
    c.push_back(0);
    for (u32 k = 0; k < 3; ++k) {
        c.push_back(Opc::LocalGet), c.push_back(u8(k));
        if (k == 1 && fill && f->params[1] == Ty::I64) c.push_back(Opc::I32WrapI64);
        else if (addr_type == ValType::I32 && f->params[k] == Ty::I64) c.push_back(Opc::I32WrapI64);
    }
    c.push_back(Opc::Prefix);
    put_uleb(c, fill ? Opc::MemoryFill : Opc::MemoryCopy);
    c.push_back(0);
    if (!fill) c.push_back(0);
    c.push_back(Opc::LocalGet);
    c.push_back(0);
    c.push_back(Opc::End);
    return true;
}

void generate(Function* f, const Module& m, FuncCode& out) {
    codegen_fn = f->name.c_str();
    if (emit_handwritten(f, out)) return;
    if (f->naked_asm) fatal("wasm: file-scope asm defines '{}': no assembler for this target", f->name);
    FuncGen(*f, m, out).run();
}

}

namespace Wasm {
Sig sig_of(const Function& f) {
    Sig s;
    for (Ty t : f.params) s.params.push_back(val_type(t));
    if (f.reg_ret && f.sret_size == 0 && !f.undefined) {
        Ty wty[4];
        bool pair[4];
        int n = IR::reg_words(f.ret_pieces, wty, pair, IR::most_ret_words);
        for (int k = 0; k < n; ++k) s.results.push_back(val_type(wty[k]));
        return s;
    }
    if (f.ret_ty != Ty::None) s.results.push_back(val_type(f.ret_ty));
    return s;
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

Executable::Executable(const CodegenOptions& opts) : opts_(opts), s_(new ExecutableState) {}
Executable::~Executable() { delete s_; }

void Executable::begin(IR::Module& m) {
    m_ = &m;
    s_->tcb = add_tcb_global(m);
    FuncCode& e = s_->entry;
    Vec<u8>& c = e.body;
    c.push_back(0);
    auto call = [&](Function* g) {
        c.push_back(Opc::Call);
        e.fixes.push_back({u32(c.size()), Fix::Func, false, -1, 0, g});
        c.resize(c.size() + fixed_width, 0);
    };
    if (!target_start_hook.empty())
        if (Function* init = find_function(m, String(target_start_hook).c_str())) call(init);
    if (m.reactor) {
        if (Function* init = find_function(m, "__ftl_global_init")) call(init);
        c.push_back(Opc::End);
        return;
    }
    const bool jumps = find_function(m, "longjmp");
    if (jumps) {
        c.push_back(Opc::Block);
        c.push_back(u8(addr_type));
        c.push_back(Eh::TryTable);
        c.push_back(Opc::EmptyType);
        c.push_back(1);
        c.push_back(Eh::Catch);
        c.push_back(Eh::jmp_tag);
        c.push_back(0);
    }
    Function* main_fn = m.main;
    if (main_fn) {
        //@names-reported
        static const char* const args[] = {"__ftl_argc", "__ftl_argv", "environ"};
        //@end
        for (usize k = 0; k < main_fn->params.size() && k < 3; ++k) {
            ValType t = val_type(main_fn->params[k]);
            i32 g = -1;
            for (usize j = 0; j < m.globals.size(); ++j)
                if (m.globals[j].name == args[k]) g = i32(j);
            if (g < 0) {
                c.push_back(t == ValType::I32 ? Opc::I32Const : Opc::I64Const);
                c.push_back(0);
                continue;
            }
            c.push_back(addr_type == ValType::I64 ? Opc::I64Const : Opc::I32Const);
            e.fixes.push_back({u32(c.size()), Fix::Addr, false, g, 0, nullptr});
            c.resize(c.size() + fixed_width, 0);
            bool narrow = t == ValType::I64 && target_ptr_size == 4;
            c.push_back(t == ValType::I32 ? Opc::I32Load : narrow ? Opc::I64Load32U : Opc::I64Load);
            c.push_back(t == ValType::I32 || narrow ? 2 : 3);
            c.push_back(0);
        }
        call(main_fn);
    }
    Function* exit_fn = find_function(m, "__ftl_exit");
    if (main_fn && main_fn->ret_ty != Ty::None) {
        if (main_fn->ret_ty == Ty::I64) c.push_back(Opc::I32WrapI64);
        if (exit_fn) call(exit_fn);
        else c.push_back(Opc::Drop);
    } else if (exit_fn) {
        c.push_back(Opc::I32Const);
        c.push_back(0);
        call(exit_fn);
    }
    if (jumps) {
        c.push_back(Opc::End);
        c.push_back(Opc::Return);
        c.push_back(Opc::End);
        c.push_back(Opc::Drop);
        c.push_back(Opc::Unreachable);
    }
    c.push_back(Opc::End);
}

FuncMemo* func_memo = nullptr;
void FuncMemo::init() {}
bool Executable::memo(IR::Function&, int) { return false; }

void Executable::take(IR::Function& f) {
    auto* code = new FuncCode;
    f.code = code;
    generate(&f, *m_, *code);
}

Executable::CodeFacts Executable::code_facts(const IR::Function& f) {
    return {u32(static_cast<const FuncCode*>(f.code)->body.size()), 0, 0};
}

void Executable::write(const char* path) {
    IR::Module& m = *m_;
    Image img;
    img.tcb = s_->tcb;
    img.funcs.push_back({nullptr, &s_->entry});
    Vec<Unique<FuncCode>> owned;
    for (Function* f : m.funcs) {
        auto* fc = static_cast<FuncCode*>(f->code);
        f->code = nullptr;
        if (!fc) continue;
        owned.emplace_back(fc);
        for (Fix& x : fc->fixes)
            if ((x.kind == Fix::Addr || x.kind == Fix::TlsOff) && x.index < 0 && !x.is_string)
                x.index = f->local_const_globals[-1 - x.index];
        img.funcs.push_back({f, fc});
    }
    write_module(path, img, m);
}

}
