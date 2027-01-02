// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

#include <cmath>

namespace Ftl::Ptx {

struct Number {
    bool known = false;
    i64 i = 0;
    f64 f = 0;
};

static Number real(Ty ty, f64 r) {
    if (ty == Ty::F32) r = f64(f32(r));
    const bool flushed = Cuda::function_rules.ftz && ty != Ty::F64 && r != 0 && !std::isnormal(f32(r));
    return {!std::isnan(r) && !flushed, 0, r};
}
static f64 fused(Ty ty, const Number (&x)[3]) {
    return ty == Ty::F32 ? f64(std::fma(f32(x[0].f), f32(x[1].f), f32(x[2].f))) : std::fma(x[0].f, x[1].f, x[2].f);
}

static bool is_instruction(StringView text, usize operands, StringView op, usize count) {
    static constexpr StringView form[] = {" %0, %1;", " %0, %1, %2;", " %0, %1, %2, %3;"};
    return operands == count && text.starts_with(op) && text.substr(op.size()) == form[count - 1];
}

template <class Is>
static Number compute_integer_instruction(Ty ty, const Number (&x)[3], const Is& is) {
    const u64 v = u64(x[0].i);
    const u32 lo = u32(x[0].i), hi = u32(x[1].i), by = u32(x[2].i);
    const u64 pair = u64{hi} << 32 | lo;
    const auto number = [&](auto r) -> Number { return {true, wrap_to(ty, i64(r)), 0}; };
    const auto reversed = [&](int bits) {
        u64 r = 0;
        for (int k = 0; k < bits; ++k) r = r << 1 | (v >> k & 1);
        return r;
    };
    if (is("popc.b32", 1)) return number(std::popcount(lo));
    if (is("popc.b64", 1)) return number(std::popcount(v));
    if (is("clz.b32", 1)) return number(std::countl_zero(lo));
    if (is("clz.b64", 1)) return number(std::countl_zero(v));
    if (is("brev.b32", 1)) return number(reversed(32));
    if (is("brev.b64", 1)) return number(reversed(64));
    if (is("mul.hi.s32", 2)) return number(i64{i32(lo)} * i32(hi) >> 32);
    if (is("mul.hi.u32", 2)) return number(u64{lo} * hi >> 32);
    if (is("shf.l.wrap.b32", 3)) return number(pair << (by & 31) >> 32);
    if (is("shf.r.wrap.b32", 3)) return number(pair >> (by & 31));
    if (is("shf.l.clamp.b32", 3)) return number(pair << min(by, 32u) >> 32);
    if (is("shf.r.clamp.b32", 3)) return number(pair >> min(by, 32u));
    return {};
}

template <class Is>
static Number compute_float_instruction(Ty ty, const Number (&x)[3], const Is& is) {
    const f64 a = x[0].f, b = x[1].f;
    if (is("abs.f32", 1) || is("abs.f64", 1)) return real(ty, std::fabs(a));
    if (is("sqrt.rn.f32", 1) || is("sqrt.rn.f64", 1)) return a < 0 ? Number{} : real(ty, std::sqrt(a));
    if (is("rcp.rn.f32", 1)) return a == 0 ? Number{} : real(ty, 1 / a);
    if (is("cvt.rni.f32.f32", 1) || is("cvt.rni.f64.f64", 1)) return real(ty, std::nearbyint(a));
    if (is("cvt.rzi.f32.f32", 1) || is("cvt.rzi.f64.f64", 1)) return real(ty, std::trunc(a));
    if (is("fma.rn.f32", 3)) return real(ty, fused(Ty::F32, x));
    if (is("fma.rn.f64", 3)) return real(ty, fused(Ty::F64, x));
    if (is("min.f32", 2) || is("min.f64", 2)) return a == b ? Number{} : real(ty, a < b ? a : b);
    if (is("max.f32", 2) || is("max.f64", 2)) return a == b ? Number{} : real(ty, a > b ? a : b);
    return {};
}

static Number compute_instruction(const Inst* i, const Number (&x)[3]) {
    if (!i->callee || !i->callee->ptx) return {};
    StringView text = i->callee->ptx;
    if (text.starts_with("ptx:")) text.remove_prefix(4);
    String plain;
    if (const usize at = text.find("%{z}"); at != text.npos) plain = text, text = plain.erase(at, 4);
    const auto is = [&](StringView op, usize count) { return is_instruction(text, i->ops.size(), op, count); };
    return integer(i->ty) ? compute_integer_instruction(i->ty, x, is) : compute_float_instruction(i->ty, x, is);
}

static f64 rounded(const Inst* i, f64 a) {
    if (i->imm & 4 || !(i->imm & 3)) return std::nearbyint(a);
    return (i->imm & 3) == 1 ? std::floor(a) : (i->imm & 3) == 2 ? std::ceil(a) : std::trunc(a);
}

static Number reinterpreted(const Inst* i, const Number& x) {
    const bool whole = integer(i->ty);
    if (whole == integer(i->ops[0]->ty)) return {};
    if (whole) return {true, i->ty == Ty::I32 ? i64(std::bit_cast<i32>(f32(x.f))) : std::bit_cast<i64>(x.f), 0};
    return real(i->ty, i->ty == Ty::F32 ? f64(std::bit_cast<f32>(u32(x.i))) : std::bit_cast<f64>(x.i));
}

static Number compute_operation(const Inst* i, const Number (&x)[3]) {
    const f64 a = x[0].f, b = x[1].f;
    const bool wide = i->ops[0]->ty == Ty::I64;
    const auto from_integer = [&](auto n) -> Number { return {true, 0, i->ty == Ty::F32 ? f64(f32(n)) : f64(n)}; };
    switch (i->op) {
        case Op::FAdd: return real(i->ty, a + b);
        case Op::FSub: return real(i->ty, a - b);
        case Op::FMul: return real(i->ty, a * b);
        case Op::FDiv: return b == 0 ? Number{} : real(i->ty, a / b);
        case Op::FNeg: return real(i->ty, -a);
        case Op::FAbs: return real(i->ty, std::fabs(a));
        case Op::FSqrt: return a < 0 ? Number{} : real(i->ty, std::sqrt(a));
        case Op::FFma: return real(i->ty, fused(i->ty, x));
        case Op::FMin: return real(i->ty, a < b ? a : b);
        case Op::FMax: return real(i->ty, a > b ? a : b);
        case Op::FCopySign: return real(i->ty, std::copysign(a, b));
        case Op::FExt:
        case Op::FTrunc: return real(i->ty, a);
        case Op::FRound: return real(i->ty, rounded(i, a));
        case Op::FEq: return {true, a == b, 0};
        case Op::FNe: return {true, a != b, 0};
        case Op::FLt: return {true, a < b, 0};
        case Op::FLe: return {true, a <= b, 0};
        case Op::FGt: return {true, a > b, 0};
        case Op::FGe: return {true, a >= b, 0};
        case Op::SIToF: return from_integer(x[0].i);
        case Op::UIToF: return from_integer(wide ? u64(x[0].i) : u64{u32(x[0].i)});
        case Op::FToSI: return std::fabs(a) < 2147483647.0 ? Number{true, i64(a), 0} : Number{};
        case Op::Bitcast: return reinterpreted(i, x[0]);
        case Op::SExt:
        case Op::ZExt:
        case Op::Trunc:
        case Op::SExt8:
        case Op::ZExt8:
        case Op::SExt16:
        case Op::ZExt16:
        case Op::Neg:
        case Op::Not: return {true, wrap_to(i->ty, fold_int_unary(i->op, x[0].i)), 0};
        default: break;
    }
    i64 r = 0;
    if (i->ops.size() != 2 || !integer(i->ty) || !integer(i->ops[0]->ty)) return {};
    if (!fold_int_binary(i->op, x[0].i, x[1].i, wide, r)) return {};
    return {true, wrap_to(i->ty, r), 0};
}

static Number literal(const Inst* v) {
    if (v->op == Op::Const) return {true, v->imm, 0};
    if (v->op == Op::FConst) return {!std::isnan(v->fimm), 0, v->fimm};
    return {};
}

template <class Get>
static Number compute(const Inst* i, const Get& get) {
    if (i->op == Op::Const || i->op == Op::FConst) return literal(i);
    if (i->ops.empty() || i->ops.size() > 3) return {};
    if (!integer(i->ty) && i->ty != Ty::F32 && i->ty != Ty::F64) return {};
    Number x[3];
    for (usize k = 0; k < i->ops.size(); ++k) {
        x[k] = get(i->ops[k]);
        const bool may_be_unknown = i->op == Op::Select && k > 0;
        if (!x[k].known && !may_be_unknown) return {};
    }
    if (i->op == Op::Select) return x[0].i ? x[1] : x[2];
    if (i->op == Op::Copy) return x[0];
    return i->op == Op::Call ? compute_instruction(i, x) : compute_operation(i, x);
}

static bool counters_that_return(Function& f) {
    Replacer rp(f);
    for (Block* b : f.blocks)
        for (Inst* phi : b->insts) {
            if (phi->op != Op::Phi) break;
            if (!integer(phi->ty)) continue;
            const auto first = find_if(phi->ops, [](const Inst* v) { return v->is_const(); });
            if (first == phi->ops.end()) continue;
            const Number c{true, (*first)->imm, 0};
            Vec<Pair<const Inst*, Number>> seen{{phi, c}};
            const auto value = [&](auto& self, const Inst* v) -> Number {
                if (const auto s = find(seen, v, &Pair<const Inst*, Number>::first); s != seen.end()) return s->second;
                if (v->op == Op::Phi || seen.size() == 64) return {};
                const Number n = compute(v, [&](const Inst* o) { return self(self, o); });
                seen.push_back({v, n});
                return n;
            };
            const bool returns = std::ranges::all_of(phi->ops, [&](const Inst* v) {
                const Number n = value(value, v);
                return n.known && n.i == c.i;
            });
            if (returns) rp.set(phi, IRBuilder(f).entry_const(phi->ty, c.i)), kill(phi);
        }
    return rp.apply(f, true);
}

static bool is_literal(const Inst* v) { return v->is_const() || v->op == Op::FConst; }

static bool fold_form(Function& f, Inst* i) {
    Inst* x = i->ops[0];
    Inst* y = i->ops.size() > 1 ? i->ops[1] : nullptr;
    const auto before = [&] { return IRBuilder(f).before(i); };
    if ((i->op == Op::FLt || i->op == Op::FGt) && x == y) {
        become_const(i, 0);
        return true;
    }
    if (i->op == Op::Sub && integer(i->ty) && !x->is_const()) {
        if (y->op != Op::And || y->ops[0] != x || !y->ops[1]->is_const()) return false;
        Inst* c = before().constant(i->ty, wrap_to(i->ty, ~y->ops[1]->imm));
        i->nsw = false, set_form(i, Op::And, {x, c});
        return true;
    }
    if (i->op == Op::Xor && y->is_const() && x->op == Op::Xor && x->ops[1]->is_const()) {
        const i64 c = wrap_to(i->ty, y->imm ^ x->ops[1]->imm);
        if (c) set_operands(i, {x->ops[0], before().constant(i->ty, c)});
        else set_form(i, Op::Copy, {x->ops[0]});
        return true;
    }
    if (i->op == Op::Call && i->callee && i->callee->ptx && !y && x->op == Op::FMul && x->ops[0] == x->ops[1]
        && StringView(i->callee->ptx) == "ptx:abs.f64 %0, %1;") {
        i->callee = nullptr, set_form(i, Op::Copy, {x});
        return true;
    }
    if (i->op == Op::FDiv && i->ty == Ty::F32 && y->op == Op::FConst && x->op != Op::FConst) {
        int e = 0;
        if (std::fabs(std::frexp(y->fimm, &e)) != 0.5 || e < -100 || e > 100) return false;
        Inst* c = before().make(Op::FConst, Ty::F32);
        c->fimm = 1 / y->fimm;
        set_form(i, Op::FMul, {x, c});
        return true;
    }
    return false;
}

static bool fold_constants(Function& f) {
    bool any = counters_that_return(f);
    for (Inst* i : listed_insts_of(f)) {
        if (i->ops.empty() || i->op == Op::Phi) continue;
        if (i->op == Op::Call ? !i->callee || !i->callee->ptx : has_side_effects(i->op)) continue;
        if (fold_form(f, i)) {
            any = true;
            continue;
        }
        if (!std::ranges::all_of(i->ops, is_literal)) continue;
        const Number n = compute(i, literal);
        if (!n.known) continue;
        i->callee = nullptr;
        if (integer(i->ty)) become_const(i, n.i);
        else become_fconst(i, n.f);
        any = true;
    }
    return any;
}

class CounterFollower {
   public:
    explicit CounterFollower(Function& f) : f_(f) {}
    bool run() {
        constexpr i64 largest = 4096;
        for (Inst* i : insts_of(f_))
            if (i->op == Op::Alloca && i->imm > 0 && i->imm <= largest) {
                slots_.try_emplace(i, Slot{i64(bytes_.size()), i->imm});
                bytes_.resize(bytes_.size() + usize(i->imm), unknown);
            }
        if (slots_.empty()) return false;
        const Vec<const Inst*> unplaced = find_unplaced();
        if (unplaced.empty()) return false;
        compute_rpo(f_), compute_dominators(f_);
        for (Block* b : f_.blocks) note_writes(b);
        walk();
        placed_ = any_of(unplaced, [&](const Inst* a) { return place(a).slot != nullptr; });
        return any_;
    }
    bool placed() const { return placed_; }

   private:
    struct Slot {
        i64 begin, size;
        bool open = false;
    };
    struct Place {
        const Slot* slot = nullptr;
        i64 at = 0;
    };
    struct Range {
        i64 from, to;
    };
    static constexpr i16 unknown = -1;
    Function& f_;
    UnorderedMap<const Inst*, Slot> slots_;
    UnorderedMap<const Inst*, Slot*> sums_;
    Vec<i16> bytes_;
    Vec<Pair<i64, i16>> undo_;
    Vec<Vec<Range>> writes_;
    Vec<u32> seen_;
    u32 search_ = 0;
    bool any_ = false, placed_ = false;

    Vec<const Inst*> find_unplaced() {
        Vec<const Inst*> unplaced;
        for (const Inst* i : insts_of(f_))
            for (usize k = 0; k < i->ops.size(); ++k) {
                Slot* s = slot(i->ops[k]);
                if (!s || i->op == Op::Add) continue;
                if (k || (i->op != Op::Load && i->op != Op::Store)) s->open = true;
                else if (!place(i->ops[0]).slot) unplaced.push_back(i->ops[0]);
            }
        return unplaced;
    }

    Slot* slot(const Inst* a) {
        if (a->op == Op::Alloca) {
            const auto s = slots_.find(a);
            return s == slots_.end() ? nullptr : &s->second;
        }
        if (a->op != Op::Add || a->ty != ptr_ty) return nullptr;
        if (const auto s = sums_.find(a); s != sums_.end()) return s->second;
        Slot* s = slot(a->ops[0]);
        return sums_[a] = s ? s : slot(a->ops[1]);
    }
    Place place(const Inst* a) {
        i64 at = 0;
        for (; a->op == Op::Add; a = a->ops[a->ops[0]->is_const()]) {
            const Inst* c = a->ops[!a->ops[0]->is_const()];
            if (!c->is_const()) return {};
            at += c->imm;
        }
        const auto s = slots_.find(a);
        return s == slots_.end() ? Place{} : Place{&s->second, at};
    }

    void set(i64 at, i16 v) {
        i16& b = bytes_[usize(at)];
        if (b != v) undo_.push_back({at, b}), b = v;
    }
    void forget(const Slot& s) {
        for (i64 k = 0; k < s.size; ++k) set(s.begin + k, unknown);
    }
    void forget_open() {
        for (const auto& [a, s] : slots_)
            if (s.open) forget(s);
    }
    void write(const Inst* address, i64 size, const Inst* value) {
        const Place p = place(address);
        if (!p.slot) {
            if (const Slot* s = slot(address)) forget(*s);
            else forget_open();
            return;
        }
        const bool constant = value && value->is_const() && size <= 8;
        for (i64 k = max(i64{0}, -p.at); k < size && p.at + k < p.slot->size; ++k)
            set(p.slot->begin + p.at + k, constant ? i16(u64(value->imm) >> (8 * k) & 255) : unknown);
    }
    void read(Inst* i) {
        const Place p = place(i->ops[0]);
        const i64 size = ty_size(i->mem);
        if (!p.slot || !integer(i->ty) || !integer(i->mem) || size > 8) return;
        if (p.at < 0 || p.at + size > p.slot->size) return;
        u64 v = 0;
        for (i64 k = 0; k < size; ++k) {
            const i16 b = bytes_[usize(p.slot->begin + p.at + k)];
            if (b == unknown) return;
            v |= u64(b) << (8 * k);
        }
        const int unused = int(64 - 8 * size);
        become_const(i, wrap_to(i->ty, i->mem_signed ? i64(v << unused) >> unused : i64(v))), any_ = true;
    }

    void note_writes(const Block* b) {
        Vec<Range>& w = writes_.emplace_back();
        bool open = false;
        for (const Inst* i : b->insts) {
            if (!has_side_effects(i->op)) continue;
            const bool store = i->op == Op::Store;
            const Slot* s = store || i->op == Op::MemCopy ? slot(i->ops[0]) : nullptr;
            if (!s) {
                open |= !pure_call(i);
                continue;
            }
            const Place p = place(i->ops[0]);
            const i64 size = store ? ty_size(i->mem) : i->imm, end = s->begin + s->size;
            if (p.slot && size > 0) w.push_back({s->begin + max(i64{0}, p.at), min(end, s->begin + p.at + size)});
            else w.push_back({s->begin, end});
        }
        if (!open) return;
        for (const auto& [a, s] : slots_)
            if (s.open) w.push_back({s.begin, s.begin + s.size});
    }
    void forget_between(const Block* dominator, const Block* join) {
        ++search_;
        Vec<const Block*> todo{join};
        while (!todo.empty()) {
            const Block* b = take_back(todo);
            for (const Block* p : b->preds) {
                if (p == dominator || exchange(seen_[usize(p->rpo)], search_) == search_) continue;
                for (const auto& [from, to] : writes_[usize(p->rpo)])
                    for (i64 k = from; k < to; ++k) set(k, unknown);
                todo.push_back(p);
            }
        }
    }

    void walk() {
        struct Frame {
            Block* b;
            usize undo, next;
        };
        seen_.assign(f_.blocks.size(), 0);
        Vec<Frame> path{{f_.blocks[0], 0, 0}};
        visit(f_.blocks[0]);
        while (!path.empty()) {
            Frame& p = path.back();
            if (Block* c = p.b->next_dom_child(p.next)) {
                const Block* d = p.b;
                path.push_back({c, undo_.size(), 0});
                if (c->preds.size() != 1) forget_between(d, c);
                visit(c);
                continue;
            }
            for (; undo_.size() > p.undo; undo_.pop_back()) bytes_[usize(undo_.back().first)] = undo_.back().second;
            path.pop_back();
        }
    }
    void visit(Block* b) {
        for (Inst* i : b->insts) {
            if (i->op == Op::Load) read(i);
            else if (i->op == Op::Store) write(i->ops[0], ty_size(i->mem), i->ops[1]);
            else if (i->op == Op::MemCopy && place(i->ops[0]).slot && i->imm > 0) write(i->ops[0], i->imm, nullptr);
            else if (i->op == Op::MemCopy && slot(i->ops[0])) forget(*slot(i->ops[0]));
            else if (has_side_effects(i->op) && !pure_call(i)) forget_open();
            else if (!has_side_effects(i->op)) fold(i);
        }
    }
    void fold(Inst* i) {
        if (!integer(i->ty) || i->ops.empty() || i->op == Op::Phi) return;
        if (!std::ranges::all_of(i->ops, [](const Inst* o) { return o->is_const(); })) return;
        if (const Number n = compute(i, literal); n.known) become_const(i, n.i), any_ = true;
    }
};

struct LoopBlocks {
    Block* head;
    Vec<u8> inside;
    usize size;
    bool has(const Block* b) const { return inside[b->id] != 0; }
};

static Vec<LoopBlocks> loops_of(Function& f) {
    number_blocks(f), compute_rpo(f), compute_dominators(f);
    Vec<LoopBlocks> loops;
    Vec<Block*> latches, outside, body;
    for (Block* h : f.blocks) {
        loop_entries(h, latches, outside);
        if (h->rpo < 0 || latches.empty()) continue;
        Vec<u8> inside(f.blocks.size(), 0);
        loop_body(h, latches, body, inside);
        loops.push_back({h, std::move(inside), body.size()});
    }
    return loops;
}

struct SingleEntryLoop {
    Block *head, *entry = nullptr;
    Vec<Block*> body;
    Vec<u8> inside;

    explicit SingleEntryLoop(Block* h) : head(h) {
        if (h->rpo < 0 || h->preds.size() < 2) return;
        Vec<Block*> outside;
        loop_entries(h, latches_, outside);
        if (!latches_.empty() && outside.size() == 1 && std::ranges::count(outside[0]->succs, h) == 1)
            entry = outside[0];
    }
    explicit operator bool() const { return entry != nullptr; }
    void find_body(const Function& f) {
        inside.assign(f.blocks.size() + 1, 0);
        loop_body(head, latches_, body, inside);
    }
    bool makes(const Inst* v) const { return v->block && inside[v->block->id] && !is_literal(v); }

    void bypass(Function& f, Block* to) {
        entry->succs.replace(head, to);
        to->preds.push_back(entry);
        remove_pred(head, entry);
        f.cfg_changed();
        simplify_cfg(f);
    }

   private:
    Vec<Block*> latches_;
};

class ConstantLoop {
   public:
    ConstantLoop(Function& f, Block* h) : f_(f), loop_(h) {}
    bool replace() {
        if (!loop_ || !begins_with_constants()) return false;
        loop_.find_body(f_);
        if (!run() || std::ranges::count(out_->preds, from_) != 1) return false;
        edge_ = pred_index(out_, from_);
        if (!std::ranges::all_of(f_.blocks, [&](const Block* b) { return loop_.inside[b->id] || find_readers(b); }))
            return false;
        if (loop_.entry->succs.size() != 1) loop_.entry = split_edge(f_, loop_.entry, loop_.head);
        for (Inst* i : readers_) map_operands(i, [&](Inst* x) { return behind(x); });
        for (Inst* p : out_->phis()) add_operand(p, behind(p->ops[edge_]));
        loop_.bypass(f_, out_), number_blocks(f_);
        return true;
    }

   private:
    static constexpr usize max_steps = 4096;
    Function& f_;
    SingleEntryLoop loop_;
    UnorderedMap<const Inst*, Number> now_;
    UnorderedMap<const Inst*, Inst*> made_;
    Vec<Inst*> readers_;
    Block *out_ = nullptr, *from_ = nullptr;
    usize edge_ = 0, steps_ = 0;

    bool begins_with_constants() const {
        const usize first = pred_index(loop_.head, loop_.entry);
        for (const Inst* p : loop_.head->phis())
            if (!is_literal(p->ops[first])) return false;
        return true;
    }
    Number get(const Inst* v) const {
        if (is_literal(v)) return literal(v);
        const auto it = now_.find(v);
        return it == now_.end() ? Number{} : it->second;
    }

    bool run() {
        out_ = loop_.head, from_ = loop_.entry;
        while (loop_.inside[out_->id]) {
            if (!run_block(out_)) return false;
            const Inst* t = out_->terminator();
            from_ = out_;
            if (++steps_ > max_steps || !t) return false;
            if (t->op == Op::Br) {
                out_ = out_->succs[0];
                continue;
            }
            const Number c = t->op == Op::CondBr ? get(t->ops[0]) : Number{};
            if (!c.known) return false;
            out_ = out_->succs[c.i ? 0 : 1];
        }
        return true;
    }
    bool run_block(const Block* b) {
        if (std::ranges::count(b->preds, from_) != 1) return false;
        const usize edge = pred_index(b, from_);
        Vec<Pair<const Inst*, Number>> next;
        for (const Inst* p : b->phis()) next.push_back({p, get(p->ops[edge])});
        for (const auto& [p, n] : next) now_[p] = n;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Phi || is_terminator(i->op)) continue;
            const bool pure = is_pure(i->op)
                || (i->op == Op::Call && i->callee && i->callee->ptx && (i->callee->attrs & FnAttr::Const));
            if (++steps_ > max_steps || !pure) return false;
            now_[i] = compute(i, [&](const Inst* o) { return get(o); });
        }
        return true;
    }

    bool find_readers(const Block* b) {
        const bool earlier = b->rpo >= 0 && b->rpo < loop_.head->rpo;
        for (Inst* i : b->insts) {
            const bool meets = i->op == Op::Phi && b == out_;
            if (earlier && i->op != Op::Phi) break;
            bool reads = false;
            for (usize k = 0; k < i->ops.size(); ++k) {
                if (!loop_.makes(i->ops[k])) continue;
                const bool on_other_way = meets && k != edge_ && loop_.inside[b->preds[k]->id];
                if (!on_other_way && !get(i->ops[k]).known) return false;
                reads = true;
            }
            if (reads && !meets) readers_.push_back(i);
        }
        return true;
    }
    Inst* behind(Inst* v) {
        if (!loop_.makes(v)) return v;
        Inst*& c = made_[v];
        if (c) return c;
        const Number n = get(v);
        c = IRBuilder(f_).before_terminator(loop_.entry).make(integer(v->ty) ? Op::Const : Op::FConst, v->ty);
        if (integer(v->ty)) set_imm(c, n.i);
        else c->fimm = n.f;
        return c;
    }
};

static bool run_constant_loops(Function& f) {
    bool any = false;
    for (usize at = 0; at < f.blocks.size();) {
        const bool replaced = ConstantLoop(f, f.blocks[at]).replace();
        at = replaced ? 0 : at + 1;
        any |= replaced;
    }
    return any;
}

static Block* exit_of_idle_loop(const SingleEntryLoop& loop) {
    Block* out = nullptr;
    for (const Block* b : loop.body) {
        const bool idle = std::ranges::all_of(b->insts, [](const Inst* i) {
            return i->op == Op::Phi || is_terminator(i->op) || is_pure(i->op) || i->op == Op::Load || pure_call(i);
        });
        if (!idle) return nullptr;
        for (Block* s : b->succs) {
            if (loop.inside[s->id]) continue;
            if (out && out != s) return nullptr;
            out = s;
        }
    }
    return out;
}

static bool leaves_one_value(const SingleEntryLoop& loop, const Block* out, usize& from) {
    from = out->preds.size();
    for (usize k = 0; k < out->preds.size(); ++k) {
        if (!loop.inside[out->preds[k]->id]) continue;
        if (from == out->preds.size()) from = k;
        for (const Inst* p : out->phis())
            if (!same_value(p->ops[k], p->ops[from])) return false;
    }
    return true;
}

static bool drop_idle_loops(Function& f) {
    bool any = false;
    for (usize at = 0; at < f.blocks.size(); ++at) {
        SingleEntryLoop loop(f.blocks[at]);
        if (!loop) continue;
        loop.find_body(f);
        Block* out = exit_of_idle_loop(loop);
        usize from = 0;
        if (!out || !leaves_one_value(loop, out, from)) continue;
        const bool read = any_of(f.blocks, [&](const Block* b) {
            return !loop.inside[b->id] && any_of(b->insts, [&](const Inst* i) {
                return any_of(i->ops, [&](const Inst* o) { return loop.makes(o); });
            });
        });
        if (read) continue;
        if (loop.entry->succs.size() != 1) loop.entry = split_edge(f, loop.entry, loop.head);
        for (Inst* p : out->phis()) {
            Inst* x = p->ops[from];
            if (x->block && loop.inside[x->block->id]) {
                Inst* c = IRBuilder(f).before_terminator(loop.entry).make(x->op, x->ty);
                if (x->is_const()) set_imm(c, x->imm);
                else c->fimm = x->fimm;
                x = c;
            }
            add_operand(p, x);
        }
        loop.bypass(f, out);
        eliminate_dead_code(f);
        number_blocks(f);
        any = true, at = usize(-1);
    }
    return any;
}

}
