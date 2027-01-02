// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool contract_halves(Function& f) {
    if (!Cuda::function_rules.contract) return false;
#define FTL_HALF(OP) \
    "ptx:{ .reg .b16 a, b; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; " \
    OP " a, a, b; mov.b32 %0, {a, 0}; }"
#define FTL_PAIR(OP) \
    "ptx:{ .reg .b32 a, b; mov.b32 a, %1; mov.b32 b, %2; " OP " %0, a, b; }"
#define FTL_BF16(K, V, OPERANDS) \
    "ptx:{ .reg .b16 a, b, " K "; mov.b16 " K ", " V "; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; " \
    "fma.rn.bf16 a, " OPERANDS "; mov.b32 %0, {a, 0}; }"
#define FTL_BF16_PAIR(K, V, OPERANDS) \
    "ptx:{ .reg .b16 k; .reg .b32 a, b, " K "; mov.b16 k, " V "; mov.b32 " K ", {k, k}; " \
    "mov.b32 a, %1; mov.b32 b, %2; fma.rn.bf16x2 %0, " OPERANDS "; }"
    static constexpr const char* sums[][2] = {
        {FTL_HALF("add.rn.f16"), FTL_HALF("sub.rn.f16")},
        {FTL_PAIR("add.rn.f16x2"), FTL_PAIR("sub.rn.f16x2")},
        {FTL_HALF("add.rn.bf16"), FTL_HALF("sub.rn.bf16")},
        {FTL_PAIR("add.rn.bf16x2"), FTL_PAIR("sub.rn.bf16x2")},
        {FTL_BF16("one", "0x3f80", "a, one, b"), FTL_BF16("minus", "0xbf80", "b, minus, a")},
        {FTL_BF16_PAIR("one", "0x3f80", "a, one, b"), FTL_BF16_PAIR("minus", "0xbf80", "b, minus, a")}};
    static constexpr const char* products[] = {
        FTL_HALF("mul.rn.f16"),
        FTL_PAIR("mul.rn.f16x2"),
        FTL_HALF("mul.rn.bf16"),
        FTL_PAIR("mul.rn.bf16x2"),
        FTL_BF16("zero", "0x8000", "a, b, zero"),
        FTL_BF16_PAIR("zero", "0x8000", "a, b, zero")};
#undef FTL_BF16_PAIR
#undef FTL_BF16
#undef FTL_PAIR
#undef FTL_HALF
#define FTL_FUSED(T, NEGATED) \
    "ptx:{ .reg .b16 a, b, c; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; mov.b32 {c, _}, %3; " NEGATED \
    "fma.rn." T " a, a, b, c; mov.b32 %0, {a, 0}; }"
#define FTL_FUSED_PAIR(T, NEGATED) \
    "ptx:{ .reg .b32 a, b, c; mov.b32 a, %1; mov.b32 b, %2; mov.b32 c, %3; " NEGATED "fma.rn." T " %0, a, b, c; }"
#define FTL_FORMS(FUSED, T) {FUSED(T, ""), FUSED(T, "neg." T " c, c; "), FUSED(T, "neg." T " a, a; ")}
    static constexpr const char* fused_forms[][3] = {
        FTL_FORMS(FTL_FUSED, "f16"),
        FTL_FORMS(FTL_FUSED_PAIR, "f16x2"),
        FTL_FORMS(FTL_FUSED, "bf16"),
        FTL_FORMS(FTL_FUSED_PAIR, "bf16x2"),
        FTL_FORMS(FTL_FUSED, "bf16"),
        FTL_FORMS(FTL_FUSED_PAIR, "bf16x2")};
#undef FTL_FORMS
#undef FTL_FUSED_PAIR
#undef FTL_FUSED
    auto is = [](const Inst* i, StringView operation) {
        return i->op == Op::Call && i->callee && i->callee->ptx && i->ops.size() == 2 && i->callee->ptx == operation;
    };
    struct Sum {
        Inst* i;
        usize kind, minus;
    };
    Vec<Sum> all;
    for (Inst* i : insts_of(f))
        for (usize p = 0; p < std::size(fused_forms); ++p)
            for (usize s = 0; s < 2; ++s)
                if (is(i, sums[p][s])) all.push_back({i, p, s});
    if (all.empty()) return false;
    auto product = [&](const Sum& s, usize k) {
        Inst* m = s.i->ops[k];
        return is(m, products[s.kind]) && m->block == s.i->block ? m : nullptr;
    };
    Vec<u32> kept;
    count_operand_uses(f, kept);
    for (const Sum& s : all)
        for (usize k = 0; k < 2; ++k)
            if (const Inst* m = product(s, k)) --kept[usize(m->id)];
    auto vanishes = [&](const Inst* m) { return m && !kept[usize(m->id)]; };
    for (const Sum& s : all)
        if (vanishes(product(s, 0)) && vanishes(product(s, 1))) kept[usize(s.i->ops[1]->id)] = 1;
    Function* made[std::size(fused_forms)][3] = {};
    bool any = false;
    for (const Sum& s : all)
        for (usize k = 0; k < 2; ++k) {
            const Inst* m = product(s, k);
            if (!vanishes(m)) continue;
            const usize form = !s.minus ? 0 : 1 + k;
            Function*& fused = made[s.kind][form];
            if (!fused) {
                fused = arena().make<Function>();
                *fused = *s.i->callee;
                fused->name = "__ftl_hfma";
                fused->ptx = fused_forms[s.kind][form];
            }
            set_operands(s.i, {m->ops[0], m->ops[1], s.i->ops[1 - k]});
            s.i->callee = fused, any = true;
            break;
        }
    return any;
}

class ByteProducts {
   public:
    explicit ByteProducts(Function& f) : f_(f) {}
    bool run();

   private:
    struct Lane {
        Inst* word = nullptr;
        Inst* load = nullptr;
        const Inst* base = nullptr;
        i64 at = 0;
        i64 k = 0;
        bool sign = false;
        bool same_word(const Lane& o) const {
            return word == o.word && base == o.base && at == o.at && sign == o.sign
                && (word || load->block == o.load->block);
        }
    };
    struct Term {
        Inst* value;
        Lane a, b;
        bool constant = false, taken = false;
        i64 by = 1;
    };

    Function& f_;
    Vec<u32> uses_;
    UnorderedSet<const Inst*> inner_;
    Function* functions_[2][2] = {};
    Vec<Term> terms_;
    Vec<Inst*> rest_;

    bool once(const Inst* i) const { return usize(i->id) < uses_.size() && uses_[usize(i->id)] == 1; }
    Vec<Inst*> find_sums();
    static bool lane(Inst* i, Lane& l);
    static bool product(Inst* v, Term& t);
    void find_terms(Inst* root);
    bool find_byte(Lane& l) const;
    static bool loads_together(const Lane& x, const Lane& y);
    Vec<Term*> group_from(usize first, bool& negative);
    Inst* word_of(const Vec<Term*>& group, bool second);
    Inst* second_factor(Inst* root, const Vec<Term*>& group);
    Function* multiply_add(bool first_sign, bool second_sign);
    bool join(Inst* root);
};

Vec<Inst*> ByteProducts::find_sums() {
    Vec<Inst*> roots;
    for (Block* b : f_.blocks)
        for (Inst* i : std::views::reverse(b->insts)) {
            if (i->op != Op::Add || i->ty != Ty::I32) continue;
            if (!inner_.contains(i)) roots.push_back(i);
            for (const Inst* o : i->ops)
                if (o->op == Op::Add && o->ty == Ty::I32 && o->block == b && once(o)) inner_.insert(o);
        }
    return roots;
}

bool ByteProducts::lane(Inst* i, Lane& l) {
    if (i->ty != Ty::I32) return false;
    if (i->op == Op::Load && i->mem == Ty::I8) {
        const auto [base, off] = base_offset(i->ops[0]);
        l = {.load = i, .base = base, .at = off, .k = -1, .sign = i->mem_signed};
        return true;
    }
    const bool byte = i->op == Op::ZExt8 || i->op == Op::SExt8 || (i->op == Op::And && i->ops[1]->is_const(255));
    Inst* x = byte ? i->ops[0] : i;
    if (x->ty != Ty::I32) return false;
    const bool shift = (x->op == Op::Shr || x->op == Op::Sar) && x->ops[1]->is_const();
    const i64 n = shift ? x->ops[1]->imm : 0;
    if (byte ? shift && n != 8 && n != 16 && n != 24 : n != 24) return false;
    l = {.word = shift ? x->ops[0] : x, .k = n / 8, .sign = byte ? i->op == Op::SExt8 : x->op == Op::Sar};
    return !l.word->is_const();
}

bool ByteProducts::product(Inst* v, Term& t) {
    const Inst* c = v->ops.size() == 2 && v->ops[1]->is_const() ? v->ops[1] : nullptr;
    t.constant = v->op != Op::Mul || c;
    if (v->op == Op::Mul && v->ty == Ty::I32) {
        if (!lane(v->ops[0], t.a)) return false;
        if (!c) return lane(v->ops[1], t.b);
        t.by = c->imm;
        return c->imm >= -128 && c->imm <= 255;
    }
    if (v->op != Op::Shl || !c) return lane(v, t.a);
    if (c->imm <= 0 || c->imm >= 8) return false;
    t.by = i64{1} << c->imm;
    return lane(v->ops[0], t.a);
}

void ByteProducts::find_terms(Inst* root) {
    constexpr usize most = 64;
    terms_.clear(), rest_.clear();
    Vec<Inst*> work = {root};
    while (!work.empty())
        for (const Inst* i = take_back(work); Inst* o : i->ops) {
            Term t{o};
            if (inner_.contains(o)) work.push_back(o);
            else if (terms_.size() < most && !o->is_const() && once(o) && product(o, t)) terms_.push_back(t);
            else rest_.push_back(o);
        }
}

bool ByteProducts::find_byte(Lane& l) const {
    if (!l.load) return true;
    for (const Term& t : terms_)
        for (const Lane* o : {&t.a, &t.b})
            if (o->load && o->base == l.base && o->load->align() >= 4) {
                const i64 off = base_offset(l.load->ops[0]).off;
                l.k = (off - base_offset(o->load->ops[0]).off) & 3;
                l.at = off - l.k;
                return true;
            }
    return false;
}

bool ByteProducts::loads_together(const Lane& x, const Lane& y) {
    if (x.word || x.load == y.load) return true;
    const Block* b = x.load->block;
    usize from = b->index_of(x.load), to = b->index_of(y.load);
    if (from > to) swap(from, to);
    if (to - from > 64) return false;
    for (usize k = from + 1; k < to; ++k)
        if (writes(b->insts[k])) return false;
    return true;
}

Vec<ByteProducts::Term*> ByteProducts::group_from(usize first, bool& negative) {
    Term& t = terms_[first];
    Vec<Term*> group = {&t};
    u32 lanes = 1u << t.a.k;
    bool plus = t.by >= 0, small = t.by < 128;
    for (usize y = first + 1; y < terms_.size(); ++y) {
        Term& u = terms_[y];
        if (u.taken || u.constant != t.constant || lanes >> u.a.k & 1) continue;
        if (!t.constant && !(u.a.same_word(t.a) && u.b.same_word(t.b)) && u.a.same_word(t.b) && u.b.same_word(t.a))
            swap(u.a, u.b);
        if (!u.a.same_word(t.a) || !loads_together(u.a, t.a)) continue;
        const bool fits = t.constant ? (plus && u.by >= 0) || (small && u.by < 128)
            : u.b.same_word(t.b) && loads_together(u.b, t.b);
        if (!fits) continue;
        plus &= u.by >= 0, small &= u.by < 128;
        lanes |= 1u << u.a.k;
        group.push_back(&u);
    }
    negative = !plus;
    return group;
}

Inst* ByteProducts::word_of(const Vec<Term*>& group, bool second) {
    auto get = [&](Term* t) -> Lane& { return second ? t->b : t->a; };
    if (Lane& l = get(group[0]); l.word) return l.word;
    Block* b = get(group[0]).load->block;
    const Lane* first = &get(group[0]);
    for (Term* t : group)
        if (b->index_of(get(t).load) < b->index_of(first->load)) first = &get(t);
    IRBuilder ib = IRBuilder(f_).before(first->load);
    Inst* whole = ib.load(Ty::I32, Ty::I32, ib.offset(first->load->ops[0], -first->k));
    whole->set_align(4);
    for (Term* t : group) {
        const Lane l = get(t);
        if (!l.load) continue;
        Inst* byte = l.k ? ib.make(Op::Shr, Ty::I32, {whole, ib.constant(Ty::I32, l.k * 8)}) : whole;
        set_form(l.load, l.sign ? Op::SExt8 : Op::ZExt8, {byte});
        forget_access(l.load);
        for (Term& u : terms_)
            for (Lane* o : {&u.a, &u.b})
                if (o->load == l.load) o->word = whole, o->load = nullptr, o->base = nullptr, o->at = 0;
    }
    return whole;
}

Inst* ByteProducts::second_factor(Inst* root, const Vec<Term*>& group) {
    if (group[0]->constant) {
        u32 by = 0;
        for (const Term* g : group) by |= (u32(g->by) & 255) << (g->a.k * 8);
        return IRBuilder(f_).before(root).constant(Ty::I32, i32(by));
    }
    Inst* word = word_of(group, true);
    if (group.size() == 4) return word;
    u32 mask = 0;
    for (const Term* g : group) mask |= 255u << (g->a.k * 8);
    IRBuilder ib = IRBuilder(f_).before(root);
    return ib.make(Op::And, Ty::I32, {word, ib.constant(Ty::I32, i32(mask))});
}

Function* ByteProducts::multiply_add(bool first_sign, bool second_sign) {
    static constexpr const char* texts[2][2] = {
        {"ptx:dp4a.u32.u32 %0, %1, %2, %3;", "ptx:dp4a.u32.s32 %0, %1, %2, %3;"},
        {"ptx:dp4a.s32.u32 %0, %1, %2, %3;", "ptx:dp4a.s32.s32 %0, %1, %2, %3;"}};
    Function*& g = functions_[first_sign][second_sign];
    if (g) return g;
    g = device_function("__ftl_dp4a", texts[first_sign][second_sign], Ty::I32, {});
    g->attrs = FnAttr::Const, g->writes_other = false, g->written_params = 0;
    return g;
}

bool ByteProducts::join(Inst* root) {
    find_terms(root);
    if (terms_.size() < 2) return false;
    for (Term& t : terms_)
        if (!find_byte(t.a) || (!t.constant && (!find_byte(t.b) || t.a.k != t.b.k)))
            t.taken = true, rest_.push_back(t.value);
    Inst* sum = nullptr;
    for (usize k = 0; k < terms_.size(); ++k) {
        const Term& t = terms_[k];
        if (t.taken) continue;
        bool negative = false;
        const Vec<Term*> group = group_from(k, negative);
        if (group.size() < 2) {
            rest_.push_back(t.value);
            continue;
        }
        for (Term* g : group) g->taken = true;
        Inst *a = word_of(group, false), *b = second_factor(root, group);
        if (!sum) sum = rest_.empty() ? IRBuilder(f_).before(root).constant(Ty::I32, 0) : take_back(rest_);
        Inst* call = IRBuilder(f_).before(root).make(Op::Call, Ty::I32, {a, b, sum});
        call->callee = multiply_add(t.a.sign, t.constant ? negative : t.b.sign);
        sum = call;
    }
    if (!sum) return false;
    root->nsw = false;
    for (usize k = 0; k + 1 < rest_.size(); ++k)
        sum = IRBuilder(f_).before(root).make(Op::Add, Ty::I32, {sum, rest_[k]});
    if (rest_.empty()) set_form(root, Op::Copy, {sum});
    else set_form(root, Op::Add, {sum, rest_.back()});
    return true;
}

bool ByteProducts::run() {
    count_operand_uses(f_, uses_, 64);
    bool any = false;
    for (Inst* root : find_sums()) any |= join(root);
    return any;
}

static bool choose_loaded(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Load) continue;
            const auto [c, off] = base_offset(i->ops[0]);
            if (c->op != Op::Select) continue;
            Inst* from[2] = {};
            for (usize s = 0; s < 2; ++s) {
                const auto [base, more] = base_offset(c->ops[s + 1]);
                for (usize j = k; j-- > 0 && j + 48 > k && !from[s];) {
                    Inst* l = b->insts[j];
                    if (writes(l)) break;
                    if (l->op != Op::Load || l->mem != i->mem || l->ty != i->ty
                        || (l->mem_signed != i->mem_signed && ty_size(l->mem) < ty_size(l->ty)))
                        continue;
                    if (const auto [q, o] = base_offset(l->ops[0]); q == base && o == off + more) from[s] = l;
                }
            }
            if (!from[0] || !from[1]) continue;
            set_form(i, Op::Select, {c->ops[0], from[0], from[1]});
            forget_access(i);
            any = true;
        }
    return any;
}

static StringView text_of(const Inst* i) {
    return i->op == Op::Call && i->callee && i->callee->ptx ? StringView(i->callee->ptx) : StringView();
}

static usize lower_half_at(StringView text, usize k) {
    constexpr StringView before = ", _}, ", move = "mov.b32 ";
    const String name = "%" + std::to_string(k + 1);
    usize at = StringView::npos, seen = 0;
    for (usize p = text.find(name); p != StringView::npos; p = text.find(name, p + 1)) {
        const usize end = p + name.size();
        if (end >= text.size() || text[end] < '0' || text[end] > '9') at = p, ++seen;
    }
    if (seen != 1 || text.contains("%{") || !text.substr(0, at).ends_with(before)) return StringView::npos;
    const usize open = text.rfind('{', at);
    return open != StringView::npos && text.substr(0, open).ends_with(move) ? open : StringView::npos;
}

static bool load_taken_halves(Function& f) {
    UnorderedMap<const Inst*, bool> only_taken;
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k)
            if (const Inst* l = i->ops[k]; l->op == Op::Load && l->mem == Ty::I16 && l->ty == Ty::I32) {
                const bool taken = text_of(i).starts_with("ptx:") && lower_half_at(text_of(i), k) != StringView::npos;
                if (auto [at, fresh] = only_taken.emplace(l, taken); !fresh) at->second &= taken;
            }
    erase_if(only_taken, [](const auto& load) { return !load.second; });
    if (only_taken.empty()) return false;
    constexpr usize distance = 24;
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* one = b->insts[k];
            if (!only_taken.contains(one)) continue;
            const auto [base, off] = base_offset(one->ops[0]);
            for (usize j = k + 1; j < b->insts.size() && j < k + distance; ++j) {
                Inst* other = b->insts[j];
                if (writes(other)) break;
                if (!only_taken.contains(other)) continue;
                const auto [other_base, other_off] = base_offset(other->ops[0]);
                Inst *low = other_off > off ? one : other, *high = other_off > off ? other : one;
                if (other_base != base || std::abs(other_off - off) != 2 || low->align() < 4) continue;
                IRBuilder ib = IRBuilder(f).at_index(b, k);
                Inst* whole = ib.load(Ty::I32, Ty::I32, ib.offset(one->ops[0], one == low ? 0 : -2));
                whole->set_align(4);
                set_form(high, Op::Shr, {whole, ib.constant(Ty::I32, 16)});
                set_form(low, Op::Copy, {whole});
                for (Inst* half : {low, high}) forget_access(half), only_taken.erase(half);
                k = b->index_of(one), any = true;
                break;
            }
        }
    return any;
}

static bool shifted_by_half(const Inst* i, Op op) {
    return i->op == op && i->ty == Ty::I32 && i->ops[1]->is_const(16);
}

static bool pack_halves(Inst* i, Function*& pack) {
    if (i->op != Op::Or || i->ty != Ty::I32) return false;
    constexpr StringView narrow_result = ", 0}; }";
    for (usize k = 0; k < 2; ++k) {
        Inst *high = i->ops[k], *low = i->ops[1 - k];
        if (!shifted_by_half(high, Op::Shl) || low->is_const() || high->ops[0]->is_const() || known_umax(low) > 0xFFFF)
            continue;
        if (!text_of(high->ops[0]).ends_with(narrow_result) && !text_of(low).ends_with(narrow_result)) continue;
        if (!pack) {
            pack = arena().make<Function>(*(text_of(low).empty() ? high->ops[0] : low)->callee);
            pack->name = "__ftl_pack_halves";
            pack->ptx = "ptx:{ .reg .b16 a, b; mov.b32 {a, _}, %1; mov.b32 {b, _}, %2; mov.b32 %0, {a, b}; }";
        }
        set_form(i, Op::Call, {low, high->ops[0]});
        i->callee = pack;
        return true;
    }
    return false;
}

static Inst* without_upper_half(Inst* v) {
    auto clears = [](const Inst* x) {
        return x->op == Op::Copy || x->op == Op::ZExt16 || x->op == Op::SExt16
            || (x->op == Op::And && x->ops[1]->is_const() && (x->ops[1]->imm & 0xFFFF) == 0xFFFF);
    };
    while (v->ty == Ty::I32 && clears(v) && v->ops[0]->ty == Ty::I32) v = v->ops[0];
    return v;
}

static bool take_halves(Function& f) {
    Function* pack = nullptr;
    UnorderedMap<String, Function*> made;
    bool any = load_taken_halves(f);
    for (Inst* i : insts_of(f)) {
        any |= pack_halves(i, pack);
        if (!text_of(i).starts_with("ptx:")) continue;
        for (usize k = 0; k < i->ops.size(); ++k) {
            if (i->ops[k]->ty != Ty::I32) continue;
            const usize at = lower_half_at(text_of(i), k);
            if (at == StringView::npos) continue;
            Inst* v = without_upper_half(i->ops[k]);
            if (shifted_by_half(v, Op::Shr) || shifted_by_half(v, Op::Sar)) {
                String text(text_of(i));
                const usize end = text.find(", _}", at);
                text = text.substr(0, at + 1) + "_, " + text.substr(at + 1, end - at - 1) + text.substr(end + 3);
                Function*& upper = made[text];
                if (!upper) {
                    upper = arena().make<Function>(*i->callee);
                    upper->ptx = arena().make<String>(text)->c_str();
                }
                i->callee = upper, v = v->ops[0];
            }
            if (v != i->ops[k]) set_operand(i, k, v), any = true;
        }
    }
    return any;
}

static bool float_phis(Function& f) {
    Vec<char> in(usize(f.next_id), 0);
    auto at = [&](const Inst* i) -> char& { return in[usize(i->id)]; };
    auto number = [](Ty t) { return t == Ty::I32 ? Ty::F32 : Ty::F64; };
    auto bits = [&](const Inst* c, double& v) {
        if (c->ty == Ty::I32) v = std::bit_cast<float>(i32(c->imm));
        else v = std::bit_cast<double>(c->imm);
        return v - v == 0;
    };
    auto joins = [](const Inst* i, usize k) { return i->op == Op::Phi || (i->op == Op::Select && k > 0); };
    bool any = false;
    for (Inst* i : insts_of(f))
        if ((i->op == Op::Phi || i->op == Op::Select) && (i->ty == Ty::I32 || i->ty == Ty::I64)) at(i) = 1, any = true;
    if (!any) return false;
    double v;
    for (bool changed = true; changed;) {
        changed = false;
        auto drop = [&](const Inst* i) {
            if (at(i)) at(i) = 0, changed = true;
        };
        for (Inst* i : insts_of(f)) {
            if (at(i))
                for (usize k = 0; k < i->ops.size(); ++k) {
                    const Inst* o = i->ops[k];
                    if (joins(i, k) && !at(o) && !(o->op == Op::Bitcast && o->ops[0]->ty == number(i->ty))
                        && !(o->op == Op::Const && bits(o, v))) {
                        drop(i);
                        break;
                    }
                }
            for (usize k = 0; k < i->ops.size(); ++k) {
                const Inst* o = i->ops[k];
                if (!at(o) || (at(i) && joins(i, k))) continue;
                if (i->op == Op::Bitcast && i->ty == number(o->ty)) continue;
                if (i->op == Op::Store && k == 1 && i->mem == o->ty) continue;
                drop(o);
            }
        }
    }
    Vec<Inst*> found;
    any = false;
    for (Inst* i : insts_of(f))
        if (at(i)) {
            found.push_back(i);
            for (const Inst* o : i->ops) any |= o->op == Op::Bitcast;
        }
    if (!any) return false;
    for (Block* b : f.blocks)
        for (Inst* i : b->insts)
            if (i->op == Op::Store && at(i->ops[1])) i->mem = number(i->mem);
    Vec<Inst*> casts;
    for (Inst* i : insts_of(f))
        if (i->op == Op::Bitcast && at(i->ops[0])) casts.push_back(i);
    for (Inst* i : found) {
        const Ty to = number(i->ty);
        for (usize k = 0; k < i->ops.size(); ++k) {
            Inst* o = i->ops[k];
            if (!joins(i, k) || at(o)) continue;
            if (o->op == Op::Bitcast) {
                set_operand(i, k, o->ops[0]);
            } else if (o->op == Op::Const && bits(o, v)) {
                Inst* c = f.new_inst(Op::FConst, to);
                c->fimm = v;
                f.blocks[0]->insert_at(0, c);
                set_operand(i, k, c);
            }
        }
        i->ty = to;
    }
    UnorderedMap<const Inst*, Inst*> value;
    for (Inst* c : casts) value[c] = c->ops[0];
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k)
            if (auto w = value.find(i->ops[k]); w != value.end()) set_operand(i, k, w->second);
    return true;
}

static bool half_above(const Inst* high, const Inst* low) {
    auto place = [](const Inst* a) {
        i64 off = 0;
        for (; a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->is_const(); a = a->ops[0]) off += a->ops[1]->imm;
        return Pair<const Inst*, i64>{a, off};
    };
    const auto [h, h_off] = place(high->ops[0]);
    const auto [l, l_off] = place(low->ops[0]);
    return h == l && h_off == l_off + 2 && low->align() >= 4;
}

class WordCarrier {
   public:
    explicit WordCarrier(Function& f) : f_(f) {}
    bool run();

   private:
    using Halves = Pair<Inst*, Inst*>;
    struct Join {
        Halves of;
        Inst* word;
    };

    Function& f_;
    Vec<Join> made_;
    UnorderedMap<const Inst*, Inst*> lows_, highs_;
    Vec<Halves> open_;

    static Inst* word_of(const UnorderedMap<const Inst*, Inst*>& halves, const Inst* v) {
        const auto w = halves.find(v);
        return w == halves.end() ? nullptr : w->second;
    }
    Inst* low_of(const Inst* v) const {
        const bool cut = (v->op == Op::And && v->ops[1]->is_const(65535))
            || (v->op == Op::ZExt16 && v->ops[0]->ty == Ty::I32);
        return cut ? v->ops[0] : word_of(lows_, v);
    }
    Inst* high_of(const Inst* v) const {
        const bool cut = v->op == Op::Shr && v->ty == Ty::I32 && v->ops[1]->is_const(16);
        return cut ? v->ops[0] : word_of(highs_, v);
    }
    Inst* whole(const Halves& v) const {
        Inst* x = low_of(v.first);
        return x && x == high_of(v.second) ? x : nullptr;
    }
    static bool joins(const Halves& v) {
        return v.first->op == Op::Phi && v.second->op == Op::Phi && v.first->block == v.second->block;
    }
    static bool neighbours(const Halves& v) {
        const auto& [low, high] = v;
        return low->op == Op::Load && high->op == Op::Load && low->mem == Ty::I16 && high->mem == Ty::I16
            && low->block == high->block && half_above(high, low);
    }
    bool worth(const Halves& from, bool asked);
    void carry(const Halves& v, bool asked);
    Inst* join_before(const Halves& v, Block* pred);
    Vec<Pair<Inst*, Halves>> find_joins() const;
    void carry_split_words();
};

bool WordCarrier::worth(const Halves& from, bool asked) {
    constexpr usize most = 32;
    open_.assign(1, from);
    bool any = false;
    for (usize k = 0; k < open_.size(); ++k)
        for (usize e = 0; e < open_[k].first->ops.size(); ++e) {
            const Halves v{open_[k].first->ops[e], open_[k].second->ops[e]};
            const auto& [low, high] = v;
            if (whole(v)) {
                any = true;
            } else if (joins(v)) {
                if (contains(open_, v)) continue;
                const bool taken = lows_.contains(low) || highs_.contains(high)
                    || any_of(open_, [&](const Halves& o) { return o.first == low || o.second == high; });
                if (taken || open_.size() == most) return false;
                open_.push_back(v);
            } else {
                const bool wide = known_umax(low) > 65535 || known_umax(high) > 65535;
                const bool cheap = asked || (low->is_const() && high->is_const()) || neighbours(v);
                if (wide || !cheap) return false;
            }
        }
    return any;
}

Inst* WordCarrier::join_before(const Halves& v, Block* pred) {
    const auto& [low, high] = v;
    Inst* sixteen = IRBuilder(f_).entry_const(Ty::I32, 16);
    const Block* home = low->block;
    const bool loaded = neighbours(v);
    IRBuilder ib = loaded ? IRBuilder(f_).at_index(low->block, max(home->index_of(low), home->index_of(high)) + 1)
                          : IRBuilder(f_).before(pred->terminator());
    Inst* word = ib.make(Op::Or, Ty::I32, {ib.make(Op::Shl, Ty::I32, {high, sixteen}), low});
    if (loaded) lows_[low] = highs_[high] = word;
    return word;
}

void WordCarrier::carry(const Halves& v, bool asked) {
    if (!joins(v) || lows_.contains(v.first) || highs_.contains(v.second) || !worth(v, asked)) return;
    for (const Halves& o : open_) {
        Inst* word = IRBuilder(f_).at_index(o.first->block, 0).make(Op::Phi, Ty::I32);
        made_.push_back({o, word});
        lows_[o.first] = highs_[o.second] = word;
    }
    for (const auto& [of, word] : Span<const Join>(made_).last(open_.size()))
        for (usize e = 0; e < of.first->ops.size(); ++e) {
            const Halves in{of.first->ops[e], of.second->ops[e]};
            Inst* x = whole(in);
            add_operand(word, x ? x : join_before(in, word->block->preds[e]));
        }
}

Vec<Pair<Inst*, WordCarrier::Halves>> WordCarrier::find_joins() const {
    const auto moved_up = [](const Inst* v) { return v->op == Op::Shl && v->ops[1]->is_const(16); };
    Vec<Pair<Inst*, Halves>> found;
    for (Inst* i : insts_of(f_)) {
        if (i->op != Op::Or || i->ty != Ty::I32) continue;
        const usize up = moved_up(i->ops[0]) ? 0 : 1;
        if (!moved_up(i->ops[up])) continue;
        Inst *low = i->ops[1 - up], *x = low_of(low);
        found.push_back({i, {x ? x : low, i->ops[up]->ops[0]}});
    }
    return found;
}

void WordCarrier::carry_split_words() {
    Vec<Halves> pairs;
    UnorderedMap<const Inst*, Inst*> upper;
    for (usize before = ~usize{0}; before != made_.size();) {
        before = made_.size();
        pairs.clear();
        for (const Block* b : f_.blocks)
            for (usize e = 0; e < b->preds.size(); ++e) {
                const auto phis = Span<Inst* const>(b->insts).first(b->count_leading(Op::Phi));
                upper.clear();
                for (Inst* p : phis)
                    if (const Inst* x = high_of(p->ops[e])) upper[x] = p;
                if (upper.empty()) continue;
                for (Inst* p : phis)
                    if (const Inst* x = low_of(p->ops[e]))
                        if (const auto h = upper.find(x); h != upper.end()) pairs.push_back({p, h->second});
            }
        for (const Halves& v : pairs) carry(v, false);
    }
}

bool WordCarrier::run() {
    const Vec<Pair<Inst*, Halves>> asking = find_joins();
    for (const auto& [i, v] : asking) carry(v, true);
    carry_split_words();
    if (made_.empty()) return false;
    for (const auto& [i, v] : asking)
        if (Inst* w = word_of(lows_, v.first); w && w == word_of(highs_, v.second)) set_form(i, Op::Copy, {w});
    Replacer rp(f_);
    for (const auto& [of, word] : made_) {
        IRBuilder ib = IRBuilder(f_).at_index(word->block, word->block->count_leading(Op::Phi));
        rp.set(of.first, ib.make(Op::And, Ty::I32, {word, IRBuilder(f_).entry_const(Ty::I32, 65535)}));
        rp.set(of.second, ib.make(Op::Shr, Ty::I32, {word, IRBuilder(f_).entry_const(Ty::I32, 16)}));
    }
    return rp.apply(f_);
}

class HalfJoiner {
   public:
    explicit HalfJoiner(Function& f) : f_(f) {}
    bool run();

   private:
    Function& f_;
    Vec<u32> uses_;
    UnorderedMap<const Inst*, Inst*> whole_of_;

    bool once(const Inst* v) {
        if (uses_.empty()) count_operand_uses(f_, uses_);
        return usize(v->id) < uses_.size() && uses_[usize(v->id)] == 1;
    }
    static bool with(const Inst* i, Op op, i64 c) {
        return i->op == op && i->ops[1]->is_const() && u32(i->ops[1]->imm) == u32(c);
    }
    static bool lower_half(const Inst* i) {
        return (i->op == Op::ZExt16 && i->ops[0]->ty == Ty::I32) || with(i, Op::And, 65535);
    }
    static bool loads_half(const Inst* i, const Block* b) {
        return i->op == Op::Load && i->mem == Ty::I16 && i->block == b;
    }
    static bool quiet(const Block* b, usize from, usize to) {
        for (usize k = min(from, to) + 1; k < max(from, to); ++k)
            if (writes(b->insts[k])) return false;
        return true;
    }
    bool join_reads(Block* b, usize& k);
    bool join_writes(Block* b, usize& k);
};

bool HalfJoiner::join_reads(Block* b, usize& k) {
    const Inst* i = b->insts[k];
    if (i->op != Op::Or || i->ty != Ty::I32) return false;
    for (usize s = 0; s < 2; ++s) {
        const Inst *up = i->ops[s], *low = i->ops[1 - s];
        if (with(up, Op::And, -65536) && lower_half(low) && up->ops[0] == low->ops[0]) {
            whole_of_[i] = up->ops[0];
            return true;
        }
        if (!with(up, Op::Shl, 16) || !loads_half(low, b) || low->mem_signed) continue;
        const Inst* high = up->ops[0];
        if (!loads_half(high, b) || !half_above(high, low) || !once(high) || !once(low)) continue;
        const usize at = b->index_of(low);
        if (!quiet(b, at, b->index_of(high))) continue;
        whole_of_[i] = IRBuilder(f_).at_index(b, at).load(Ty::I32, Ty::I32, low->ops[0]);
        ++k;
        return true;
    }
    return false;
}

bool HalfJoiner::join_writes(Block* b, usize& k) {
    Inst* i = b->insts[k];
    if (i->op != Op::Store || i->mem != Ty::I16) return false;
    usize j = k;
    while (j-- > 0 && b->insts[j]->op != Op::Store)
        if (const Inst* o = b->insts[j]; o->op == Op::Load || o->op == Op::Call || writes(o)) return false;
    if (j == SIZE_MAX || b->insts[j]->mem != Ty::I16) return false;
    for (usize s = 0; s < 2; ++s) {
        const Inst *high = s ? b->insts[j] : i, *low = s ? i : b->insts[j];
        if (!with(high->ops[1], Op::Shr, 16) || !lower_half(low->ops[1])
            || high->ops[1]->ops[0] != low->ops[1]->ops[0] || !half_above(high, low))
            continue;
        Inst *word = low->ops[1]->ops[0], *to = low->ops[0];
        i->mem = Ty::I32;
        set_operands(i, {to, word});
        i->set_align(4);
        b->insts.erase(b->insts.begin() + isize(j));
        --k;
        return true;
    }
    return false;
}

bool HalfJoiner::run() {
    bool any = false;
    for (Block* b : f_.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) any |= join_reads(b, k) || join_writes(b, k);
    if (whole_of_.empty()) return any;
    for (Inst* i : insts_of(f_))
        for (usize k = 0; k < i->ops.size(); ++k) {
            Inst* v = i->ops[k];
            for (auto w = whole_of_.find(v); w != whole_of_.end(); w = whole_of_.find(v)) v = w->second;
            if (v != i->ops[k]) set_operand(i, k, v);
        }
    return any;
}

static void store_low_bits(Function& f) {
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Store || (i->mem != Ty::I8 && i->mem != Ty::I16)) continue;
        const i64 low = i->mem == Ty::I8 ? 0xff : 0xffff;
        const i32 bits = i->mem == Ty::I8 ? 8 : 16;
        for (;;) {
            Inst* v = i->ops[1];
            if (v->ty != Ty::I32) break;
            const bool part = v->op == Op::And && v->ops[1]->is_const() && (v->ops[1]->imm & low) == low;
            const bool widened = v->op == Op::ZExt8 || v->op == Op::SExt8 ? low == 0xff
                : v->op == Op::ZExt16 || v->op == Op::SExt16;
            const Inst* s = v->ops.size() == 2 ? v->ops[0] : nullptr;
            const bool shifts = (v->op == Op::Shr || v->op == Op::Sar) && v->ops[1]->is_const() && s->op == Op::Shl
                && s->ops[1]->is_const(v->ops[1]->imm) && v->ops[1]->imm <= 32 - bits;
            if (part) set_operand(i, 1, v->ops[0]);
            else if (shifts) set_operand(i, 1, s->ops[0]);
            else if (widened && v->ops[0]->ty == Ty::I32) set_operand(i, 1, v->ops[0]);
            else break;
        }
    }
}

}
