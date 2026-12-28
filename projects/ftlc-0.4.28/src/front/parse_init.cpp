// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

Expr* Parser::wide_string_elements(Type* ty, Expr* init) {
    if (!init || ty->kind != TypeKind::Array) return init;
    if (init->kind == ExprKind::InitList && init->args().size() == 1 && ty->base->is_integer() && ty->base->size > 1)
        if (Expr* w = as_wide_string_var(init->args()[0])) init = w;
    if (init->kind != ExprKind::Var || !as_wide_string_var(init)) return init;
    if (cxx() ? ty->base->chr != init->var->ty->base->chr : Types::unqual(ty->base)->kind != init->var->ty->base->kind)
        fatal(init->loc, "cannot initialize array of '{}' from a string literal with type array of '{}'",
              Types::display(ty->base), Types::display(init->var->ty->base));
    Expr* l = mk(ExprKind::InitList, void_type, init->loc);
    const auto& d = init->var->data;
    usize w = init->var->ty->kind == TypeKind::Array && init->var->ty->base->size == 2 ? 2 : 4;
    for (usize k = 0; k + w <= d.size(); k += w) {
        u32 v = 0;
        for (usize b = 0; b < w; ++b) v |= u32(u8(d[k + b])) << (8 * b);
        l->args().push_back(int_lit(i64(v), int_type, init->loc));
    }
    if (cxx() && ty->count >= 0 && l->args().size() > usize(ty->count))
        fatal(init->loc, "initializer-string for '{}' is too long", Types::display(ty));
    while (ty->count >= 0 && l->args().size() > usize(ty->count)) l->args().pop_back();
    return l;
}

Expr* Parser::as_wide_string_var(Expr* e) const {
    if (e && e->kind == ExprKind::AddrOf) e = e->a;
    if (!e || e->kind != ExprKind::Var || !e->var->global || e->var->ty->kind != TypeKind::Array
        || !interner().name(e->var->name).starts_with("__ftl_wstr"))
        return nullptr;
    return e;
}

void Parser::complete_static_array(Var* g, Expr*& init) {
    Type* t = complete_array(g->ty, init);
    if (t != g->ty && (t->size > g->ty->size || (g->ty->count < 0 && t->count >= 0))) {
        g->ty = t;
        g->data.resize(t->size, 0);
    }
}

void Parser::embed_elements(Type* ty, Expr*& init) {
    if (ty->kind != TypeKind::Array || !init || init->kind != ExprKind::InitList || init->args().size() != 1
        || is_byte_kind(ty->base))
        return;
    Expr* a = init->args()[0];
    if (a->kind != ExprKind::Str || a->ty->count != i64(lx_.strings[a->ival].size())) return;
    const String& bytes = lx_.strings[a->ival];
    Vec<Expr*> elems;
    elems.reserve(bytes.size());
    for (char c : bytes) elems.push_back(int_lit(u8(c), int_type, a->loc));
    init->args() = std::move(elems);
}

Type* Parser::complete_array(Type* ty, Expr*& init) {
    if (ty->kind != TypeKind::Array) return ty;
    init = wide_string_elements(ty, init);
    embed_elements(ty, init);
    if (ty->count < 0 && init) {
        i64 n = init->kind == ExprKind::InitList
            ? (init->args().size() == 1 && init->args()[0]->kind == ExprKind::Str && is_byte_kind(ty->base)
                   ? init->args()[0]->ty->count
                   : init_count(ty, init))
            : init->kind == ExprKind::Str ? init->ty->count
                                          : -1;
        if (n < 0) fatal(init->loc, "cannot infer array size");
        return array(ty->base, n);
    }
    return ty;
}

void Parser::drop_string_allocator(const Type* ty, Vec<Expr*>& args) {
    if (!ty || !ty->is_string() || args.empty()) return;
    const Type* a = Types::unqual(args.back()->ty->kind == TypeKind::Ref ? args.back()->ty->base : args.back()->ty);
    if (lib_tmpl(a, "allocator"))
        args.pop_back();
}

Expr* Parser::owning_ctor(Var* v, Vec<Expr*>& args, SrcLoc loc) {
    if (v->ty->is_vector()) return vector_init(v, args, nullptr, loc);
    drop_string_allocator(v->ty, args);
    if (args.size() >= 2) return string_ctor_n(var_ref(v, loc), args, loc);
    if (args.empty()) return nullptr;
    check_owning_init(v->ty, args[0], OwnInit::Direct);
    args[0] = direct_string_arg(v->ty, args[0]);
    return assign(var_ref(v, loc), args[0]);
}

Expr* Parser::string_ctor_n(Expr* target, Vec<Expr*>& args, SrcLoc loc, bool checked) {
    if (!checked && args.size() >= 2 && args[0]->ty->is_string() && args[1]->ty->is_integer()
        && !args[1]->ty->is_ptr()) {
        Expr* pre;
        Vec<Expr*> a = args;
        a[0] = str_bind(args[0], &pre);
        Var* pv = new_temp(ulong_type, loc);
        Expr* set = assign(var_ref(pv, loc), cast(rvalue(args[1]), ulong_type));
        a[1] = var_ref(pv, loc);
        Expr* chk = lib_call(
            HookId::lib_str_range, {var_ref(pv, loc), cast(str_size(a[0]), ulong_type), str_literal("basic_string", loc)}, loc
        );
        pre = comma(pre, comma(set, cast(chk, void_type)));
        return comma(pre, string_ctor_n(target, a, loc, true));
    }
    if (args.size() >= 3 && args[0]->ty->is_string() && args[1]->ty->is_arith()
        && args[2]->ty->is_arith())
        return rt_call(
            HookId::rt_str_substr,
            {addr_of(target), addr_of(materialize(args[0])), cast(rvalue(args[1]), long_type),
             cast(rvalue(args[2]), long_type)},
            loc
        );
    if (args.size() >= 3 && args[0]->ty->is_struct() && !is_str_view(args[0]->ty) && !string_like_base(args[0]->ty)
        && args[1]->ty->is_arith() && args[2]->ty->is_arith()) {
        Func* m = sv_like_conversion(args[0], false);
        Expr* c = m ? conversion_call(m, args[0], loc) : string_conversion(args[0], true, loc);
        if (!c) return soft_error(loc, "no matching constructor: the argument converts to neither a string nor a string view");
        Vec<Expr*> a = args;
        a[0] = c;
        return string_ctor_n(target, a, loc, checked);
    }
    Type* a0 = args[0]->ty->kind == TypeKind::Array ? ptr(args[0]->ty->base) : args[0]->ty;
    if (args.size() >= 3 && (args[0]->ty->is_class() || (a0->is_ptr() && a0->base->kind == TypeKind::Char))
        && args[1]->ty->is_arith() && args[2]->ty->is_arith())
        return lib_call(HookId::lib_range_assign, {target, args[0], args[1], args[2]}, loc);
    if (args.size() > 3 || (args.size() == 3 && args[2]->kind != ExprKind::InitList && !args[2]->ty->is_class()))
        return soft_error(loc, "no matching constructor of 'std::string' for these arguments");
    return string_ctor2(target, args[0], args[1], loc);
}

Expr* Parser::string_ctor2(Expr* target, Expr* a, Expr* b, SrcLoc loc, const char* what) {
    Type* at = a->ty->kind == TypeKind::Array ? ptr(a->ty->base) : a->ty->nullp ? char_ptr_type : a->ty;
    if (at->is_ptr() && at->base->kind == TypeKind::Char && b->ty->is_arith())
        return rt_call(
            HookId::rt_str_set,
            {addr_of(target), cast(a->ty->kind == TypeKind::Array ? decay(a) : rvalue(a), at),
             str_len_checked(cast(b, long_type), nullptr, what, loc)},
            loc
        );
    if (a->ty->is_struct() && same_type(a->ty, b->ty) && a->ty->sd->tmpl
        && interner().name(a->ty->sd->tmpl->name) == "__ftl_rev" && a->ty->sd->fields.size() == 1
        && a->ty->sd->fields[0].ty->is_ptr() && a->ty->sd->fields[0].ty->base->kind == TypeKind::Char) {
        Var* f = new_temp(a->ty, loc);
        Var* l = new_temp(a->ty, loc);
        Expr* pre = comma(
            bin(ExprKind::Assign, a->ty, var_ref(f, loc), materialize(a)),
            bin(ExprKind::Assign, b->ty, var_ref(l, loc), materialize(b))
        );
        Expr *fp = member(var_ref(f, loc), 0, char_ptr_type), *lp = member(var_ref(l, loc), 0, char_ptr_type);
        Var* n = new_temp(long_type, loc);
        Expr* cnt = assign(var_ref(n, loc), binary(ExprKind::Sub, fp, lp, loc));
        Expr* set = rt_call(
            HookId::rt_str_set, {addr_of(target), member(var_ref(l, loc), 0, char_ptr_type), var_ref(n, loc)}, loc
        );
        Expr* tpre;
        Expr* tb = str_bind(target, &tpre);
        Expr* rev = rt_call(HookId::rt_reverse, {str_data(tb), var_ref(n, loc), int_lit(1, long_type)}, loc);
        if (tpre) rev = comma(tpre, rev);
        return comma(comma(comma(pre, cnt), set), rev);
    }
    if (a->ty->is_string() && b->ty->is_arith())
        return rt_call(
            HookId::rt_str_substr,
            {addr_of(target), addr_of(materialize(a)), cast(rvalue(b), long_type), int_lit(-1, long_type)}, loc
        );
    if (a->ty->is_class() && !is_str_view(a->ty) && !string_like_base(a->ty) && b->ty->is_arith() && cxx()) {
        Type* tys[3] = {string_type, ptr(Types::qual(char_type, Type::cv_const)), ulong_type};
        Func* to[3] = {};
        int rank[3], best = 3;
        Type* bt = Types::unqual(b->ty);
        for (int i = 0; i < 3; ++i) {
            if (bool amb; (to[i] = best_conversion(a, tys[i], false, &amb)) && amb) to[i] = nullptr;
            rank[i] = !to[i] ? 2 : !same_type(bt, i < 2 ? ulong_type : char_type);
            best = min(best, rank[i]);
        }
        int n0 = (rank[0] == best) + (rank[1] == best);
        if (best < 2 && n0 > 1)
            return soft_error(loc, "ambiguous constructor: the argument converts to a string and to a const char*");
        if (best < 2 && n0 && rank[0] == best) return string_ctor2(target, conversion_call(to[0], a, loc), b, loc, what);
        if (best < 2 && n0) return string_ctor2(target, cast(conversion_call(to[1], a, loc), tys[1]), b, loc, what);
    }
    if (a->ty->is_class() && (b->ty->is_arith() || b->ty->is_class()) && !same_type(a->ty, b->ty))
        if (Expr* c = user_conversion(a, ulong_type, false)) a = c;
    if (b->ty->is_class() && a->ty->is_arith())
        if (Expr* c = user_conversion(b, char_type, false)) b = c;
    if (!a->ty->is_arith()) {
        Type *pa = rvalue(a)->ty, *pb = rvalue(b)->ty;
        if (pa->is_ptr() && pb->is_ptr() && !same_type(pa, pb) && same_type(Types::unqual(pa->base), Types::unqual(pb->base))) {
            Type* cp = ptr(Types::qual(Types::unqual(pa->base), Type::cv_const));
            a = cast(rvalue(a), cp), b = cast(rvalue(b), cp);
        }
        return lib_call(HookId::lib_range_assign, {target, a, b}, loc);
    }
    Expr* n = str_len_checked(cast(a, long_type), nullptr, "basic_string::_M_create", loc);
    return rt_call(HookId::rt_str_fill, {addr_of(target), guarded_count(n, 1, loc), cast(b, int_type)}, loc);
}

Expr* Parser::initializer() {
    if (!is(Tok::LBrace)) {
        Tok k = peek().kind, after = peek(1).kind;
        bool literal = k == Tok::IntLit || k == Tok::FloatLit || k == Tok::CharLit;
        if (literal && (after == Tok::Comma || after == Tok::RBrace)) return number_literal();
        return assignment();
    }
    next();
    Expr* list = mk(ExprKind::InitList, void_type, peek().loc());
    while (!accept(Tok::RBrace)) {
        if (!expand_pack(list->args())) list->args().push_back(designated_element());
        if (!accept(Tok::Comma)) {
            expect(Tok::RBrace);
            break;
        }
    }
    return list;
}

Expr* Parser::designated_element() {
    bool field = is(Tok::Dot) && peek(1).kind == Tok::Ident;
    bool idx = !cxx() && is(Tok::LBrack);
    bool gnu = is(Tok::Ident) && peek(1).kind == Tok::Colon;
    if (!field && !idx && !gnu) return initializer();
    SrcLoc loc = peek().loc();
    Expr* d = mk(ExprKind::Desig, field || gnu ? void_type : long_type, loc);
    if (gnu) {
        d->ival = next().sym;
        next();
        d->a = initializer();
        return d;
    }
    if (field) {
        next();
        d->ival = next().sym;
    } else {
        next();
        d->ival = const_int(conditional());
        if (d->ival < 0) fatal(loc, "array index in initializer exceeds array bounds");
        if (accept(Tok::Ellipsis)) {
            d->b = int_lit(const_int(conditional()), long_type, loc);
            if (d->b->ival < d->ival) fatal(loc, "empty index range in initializer");
        }
        expect(Tok::RBrack);
    }
    if (is(Tok::Dot) || is(Tok::LBrack)) d->a = designated_element();
    else if ((cxx() && field && is(Tok::LBrace)) || (idx && !is(Tok::Assign))) {
        bool brace = cxx() && field && is(Tok::LBrace);
        d->a = initializer();
        if (brace && d->a->kind == ExprKind::InitList) d->a->bit_offset = 1;
    } else {
        expect(Tok::Assign);
        d->a = initializer();
    }
    return d;
}

usize Parser::field_index(Type* ty, u32 sym, SrcLoc loc) {
    if (const Field* f = own_field(ty->sd, sym)) return usize(f - ty->sd->fields.data());
    fatal(
        loc, "no member named '{}' in initializer", interner().name(sym));
}

void Parser::set_slot(Expr* r, usize i, Expr* v) {
    auto& a = r->args();
    if (a.size() == i) return a.push_back(v);
    if (a.size() < i) a.resize(i + 1, nullptr);
    a[i] = v;
}

usize Parser::after_union_member(Type* ty, usize cur) {
    if (cur == 0 || !ty->is_class() || cur > ty->sd->fields.size()) return cur;
    return next_slot(ty->sd, cur - 1);
}

static bool shares_storage(const StructDef* sd, usize i, usize j) {
    const Vec<Field>& fs = sd->fields;
    const Type* g = fs[i].top_anon;
    if (!g || g != fs[j].top_anon) return sd->is_union;
    usize s = min(i, j);
    while (s > 0 && fs[s - 1].top_anon == g) --s;
    return max(i, j) - s < g->sd->fields.size() ? shares_storage(g->sd, i - s, j - s) : g->sd->is_union;
}

usize Parser::next_slot(const StructDef* sd, usize prev) {
    const Vec<Field>& fs = sd->fields;
    const Type* gt = fs[prev].top_anon;
    if (!gt) return sd->is_union ? fs.size() : prev + 1;
    const StructDef* g = gt->sd;
    usize s = prev;
    while (s > 0 && fs[s - 1].top_anon == gt) --s;
    usize in = prev - s < g->fields.size() ? next_slot(g, prev - s) : g->fields.size();
    if (in < g->fields.size()) return s + in;
    return sd->is_union ? fs.size() : s + g->fields.size();
}

static Type* anon_at(const StructDef* sd, usize i) {
    const Vec<Field>& fs = sd->fields;
    Type* g = i < fs.size() ? fs[i].top_anon : nullptr;
    if (!g) return nullptr;
    usize s = i;
    while (s > 0 && fs[s - 1].top_anon == g) --s;
    return s == i ? g : anon_at(g->sd, i - s);
}

void Parser::fill_aggregate(Type* ty, Expr* r, Vec<Expr*>& L, usize& li, bool braced, usize start, bool paren) {
    usize cur = start;
    bool order_warned = false;
    usize n = ty->kind != TypeKind::Array ? ty->sd->fields.size() : ty->count < 0 ? SIZE_MAX : usize(ty->count);
    if (cxx() && braced && li == 0 && !L.empty())
        for (Expr* e : L)
            if ((e->kind == ExprKind::Desig) != (L[0]->kind == ExprKind::Desig))
                fatal(e->loc, "either all initializer clauses should be designated or none of them should be");
    while (li < L.size()) {
        cur = after_union_member(ty, cur);
        Expr* e = L[li];
        if (e->kind == ExprKind::Desig) {
            if (!braced && cur > 0) return;
            if (!braced && cur == 0 && li > 0) return;
            if (cxx() && li > 0 && ty->is_class() && !ty->sd->pos_init.line) {
                ty->sd->pos_init = e->loc;
                ty->sd->desig_init = true;
            }
            usize at = li;
            apply_desig(ty, r, e, cxx() ? nullptr : &L, &li);
            if (li == at) ++li;
            if (!cxx()) desig_continue(ty, r, e, L, li);
            usize slot = desig_slot(ty, e);
            if (cxx() && sfinae_ && braced && slot < cur && ty->is_struct() && !ty->sd->is_union && !in_runtime())
                sfinae_fail_ = true;
            else if (cxx() && braced && slot < cur && !order_warned && ty->is_struct() && !ty->sd->is_union
                     && !in_runtime() && slot < ty->sd->fields.size() && ty->sd->fields[slot].name) {
                order_warned = true;
                String cls = Types::display(ty);
                warning(Warn::ReorderInitList, e->loc,
                        "designator order for field '{}::{}' does not match declaration order in '{}'", cls,
                        interner().name(ty->sd->fields[slot].name), cls);
            }
            cur = slot + 1;
            continue;
        }
        if (cur >= n) {
            if (braced) fatal(e->loc, "too many initializers");
            return;
        }
        if (ty->is_class() && !ty->sd->pos_init.line) ty->sd->pos_init = e->loc;
        if (Type* gt = ty->is_class() && e->kind == ExprKind::InitList && !wide_constant(e) ? anon_at(ty->sd, cur) : nullptr) {
            Expr* sub = mk(ExprKind::InitList, gt, e->loc);
            usize si = 0;
            fill_aggregate(gt, sub, e->args(), si, true);
            for (usize j = 0; j < sub->args().size(); ++j)
                if (sub->args()[j]) set_slot(r, cur + j, sub->args()[j]);
            cur += gt->sd->fields.size();
            ++li;
            continue;
        }
        Type* st = slot_type(ty, cur);
        if (ctor_slot(st)) {
            set_slot(r, cur++, e);
            ++li;
            continue;
        }
        if (st->kind == TypeKind::Array && st->base->is_integer() && st->base->size > 1)
            if (Expr* w = as_wide_string_var(e)) {
                set_slot(r, cur++, check_init(st, wide_string_elements(st, w)));
                ++li;
                continue;
            }
        if (!paren && elides(st, e)) {
            Expr* old = cur < r->args().size() ? r->args()[cur] : nullptr;
            Expr* sub = old && old->kind == ExprKind::InitList ? old : mk(ExprKind::InitList, st, e->loc);
            usize before = li;
            fill_aggregate(st, sub, L, li, false);
            if (li == before && cxx() && st->is_class())
                fatal(e->loc, "initializer for empty class '{}' must be '{{}}'", Types::display(st));
            if (li == before) fatal(e->loc, "too many initializers");
            set_slot(r, cur++, finish_slots(st, sub));
            continue;
        }
        if ((st->is_arith() || is_i128(st)) && !paren) brace_narrowing(e, st);
        set_slot(r, cur++, elem_init(st, e, paren));
        ++li;
    }
}

Expr* Parser::elem_init(Type* st, Expr* e, bool paren) {
    if (!cxx() || !e->ty->is_struct() || !e->ty->sd || !st->is_class() || e->ty->sd == st->sd || is_base_of(st, e->ty, nullptr))
        return check_init(st, e);
    usize calls = exc_calls_.size();
    Expr* by_fn = user_conversion(e, st, false);
    if (Expr* t = comma_last(e); t->kind == ExprKind::Var && t->var->is_temp)
        if (auto it = find(temps_, t->var); it != temps_.end())
            for (usize k = calls; k < exc_calls_.size(); ++k)
                exc_calls_[k].temps = min(exc_calls_[k].temps, usize(it - temps_.begin()) + 1);
    if (paren && !by_fn && st->sd->user_class && e->ty->is_class() && e->ty->sd->user_class && !sfinae_fails())
        cannot_convert(e->loc, e->ty, st);
    return by_fn ? by_fn : check_init(st, e);
}

usize Parser::desig_slot(Type* ty, const Expr* d) {
    return is_field_desig(d) ? field_index(ty, u32(d->ival), d->loc)
                             : usize(d->b ? d->b->ival : d->ival);
}

void Parser::desig_continue(Type* ty, Expr* r, Expr* d, Vec<Expr*>& L, usize& li) {
    if (d->a->kind != ExprKind::Desig) return;
    usize k = desig_slot(ty, d);
    Type* st = slot_type(ty, k);
    Expr* sub = r->args()[k];
    desig_continue(st, sub, d->a, L, li);
    fill_aggregate(st, sub, L, li, false, desig_slot(st, d->a) + 1);
}

bool Parser::converts_by_function(Expr* e, Type* to) {
    bool amb = false;
    return best_conversion(e, to, false, &amb, true) || amb;
}

bool Parser::ctor_slot(Type* st) {
    return cxx() && st->is_class() && !is_cplx(st) && !is_i128(st)
        && (has_user_ctor(st) || is_function_wrapper(st) || is_init_list(st));
}

bool Parser::elides(Type* st, Expr* e) {
    return is_c_aggregate(st) && !is_rt_scalar(st) && (e->kind != ExprKind::InitList || wide_constant(e))
        && !(e->kind == ExprKind::Str && st->kind == TypeKind::Array && st->base->is_integer())
        && !(
            e->ty->is_class() && st->is_class()
            && ((!cxx() && c_types_compatible(e->ty, st)) || e->ty->sd == st->sd || is_base_of(st, e->ty, nullptr))
        )
        && !(cxx() && e->ty->is_struct() && e->ty->sd && st->is_class() && e->ty->sd != st->sd
             && converts_by_function(e, st));
}

void Parser::apply_desig(Type* ty, Expr* r, Expr* d, Vec<Expr*>* L, usize* li) {
    if (d->b && !is_field_desig(d)) {
        Expr one = *d;
        one.b = nullptr;
        Expr* v = d->a;
        while (v->kind == ExprKind::Desig) v = v->a;
        Expr* pre = nullptr;
        if (fn_ && v->kind != ExprKind::InitList && (value_temp(v->ty) || !cxx()) && has_effects(v)) {
            Var* t = new_temp(v->ty, v->loc);
            pre = assign(var_ref(t, v->loc), rvalue(v));
            v = var_ref(t, v->loc);
        }
        auto with = [&](auto& self, Expr* e, Expr* leaf) -> Expr* {
            if (e->kind != ExprKind::Desig) return leaf;
            Expr* c = mk(ExprKind::Desig, e->ty, e->loc);
            *c = *e;
            c->a = self(self, e->a, leaf);
            return c;
        };
        for (i64 k = d->ival; k <= d->b->ival; ++k) {
            one.ival = k;
            if (pre) one.a = with(with, d->a, k == d->ival ? comma(pre, v) : v);
            apply_desig(ty, r, &one);
        }
        return;
    }
    if (ty->kind != TypeKind::Array && !ty->is_class()) fatal(d->loc, "designator in a scalar initializer");
    usize i;
    if (is_field_desig(d)) {
        if (!ty->is_class()) fatal(d->loc, "field designator in an array initializer");
        i = field_index(ty, u32(d->ival), d->loc);
    } else {
        if (ty->kind != TypeKind::Array) fatal(d->loc, "array designator in a struct initializer");
        i = usize(d->ival);
        if (ty->count >= 0 && d->ival >= ty->count)
            fatal(d->loc, "array index in initializer exceeds array bounds");
    }
    if (!cxx() && ty->is_class() && (ty->sd->is_union || ty->sd->fields[i].in_union)) {
        for (usize j = 0; j < r->args().size(); ++j)
            if (j != i && shares_storage(ty->sd, i, j)) r->args()[j] = nullptr;
    }
    Type* st = slot_type(ty, i);
    if (d->a->kind == ExprKind::Desig) {
        Expr* old = i < r->args().size() ? r->args()[i] : nullptr;
        bool keep = old && old->kind == ExprKind::InitList && old->ty != void_type;
        Expr* sub = keep ? old : mk(ExprKind::InitList, st, d->loc);
        if (old && old->kind == ExprKind::Str && st->kind == TypeKind::Array && st->base->size == 1) {
            const String& bytes = lx_.strings[old->ival];
            usize n = st->count >= 0 ? min(bytes.size(), usize(st->count)) : bytes.size() + 1;
            for (usize k = 0; k < n; ++k)
                set_slot(sub, k, check_init(st->base, int_lit(k < bytes.size() ? u8(bytes[k]) : 0, int_type, old->loc)));
        }
        apply_desig(st, sub, d->a, L, li);
        set_slot(r, i, sub);
        return;
    }
    if (L && elides(st, d->a)
        && !(st->kind == TypeKind::Array && st->base->is_integer() && as_wide_string_var(d->a))) {
        Expr* top = (*L)[*li];
        (*L)[*li] = d->a;
        usize before = *li;
        Expr* old = !cxx() && i < r->args().size() ? r->args()[i] : nullptr;
        bool keep = old && old->kind == ExprKind::InitList && old->ty != void_type;
        Expr* sub = keep ? old : mk(ExprKind::InitList, st, d->loc);
        fill_aggregate(st, sub, *L, *li, false);
        (*L)[before] = top;
        if (*li == before) fatal(d->a->loc, "too many initializers");
        set_slot(r, i, finish_slots(st, sub));
        return;
    }
    if (st->is_arith() || is_i128(st)) brace_narrowing(d->a, st);
    set_slot(r, i, ctor_slot(st) ? d->a : elem_init(st, d->a));
}

Expr* Parser::finish_slots(Type* ty, Expr* r) {
    for (auto& a : r->args()) {
        if (!a) a = mk(ExprKind::InitList, void_type, r->loc);
        else if (a->kind == ExprKind::InitList && a->ty != void_type && is_c_aggregate(a->ty))
            finish_slots(a->ty, a);
    }
    r->ty = ty;
    return r;
}

i64 Parser::init_count(Type* ty, Expr* list) {
    if (cxx() && ty->base->is_struct() && ty->base->sd && (is_init_list(ty->base) || has_user_ctor(ty->base)))
        return i64(list->args().size());
    if (cxx() && ty->base->is_struct() && ty->base->sd && !ty->base->sd->bases.empty()) {
        i64 n = 0;
        for (usize i = 0, first = 0; i < list->args().size(); ++n, first = i)
            if (elided_init(ty->base, list, i), i == first) break;
        return n;
    }
    usize li = 0;
    Type* probe = array(ty->base, 1 << 30);
    Expr* r = mk(ExprKind::InitList, probe, list->loc);
    fill_aggregate(probe, r, list->args(), li, true);
    count_probe_ = {list, r};
    count_probe_static_ = static_init_;
    return i64(r->args().size());
}

bool Parser::converts_to_number_only(Type* cls) {
    if (!has_conversions(cls) || has_member_templates_in(cls) || lib_base_type(cls)) return false;
    Vec<Func*> fs, hiders;
    conversion_functions(cls, fs, hiders);
    return !fs.empty() && std::ranges::all_of(fs, [](Func* m) {
        Type* r = unref(m->ty->base);
        return !r->is_ptr() && (r->is_integer() || r->is_float());
    });
}

[[gnu::noinline]] void Parser::check_owning_init(Type* ty, Expr* e, OwnInit how, Type* ref) {
    Type* f = e->ty;
    if (f == ty || !cxx() || e->kind == ExprKind::InitList) return;
    bool ok;
    if (ty->is_string()) {
        if (f->is_string()) return;
        if (f->kind == TypeKind::Ptr || f->kind == TypeKind::Array) {
            const Type* b = Types::unqual(f->base);
            ok = f->nullp || (b->kind == TypeKind::Char && !b->alt && !b->chr);
        } else {
            ok = f->is_struct() && !f->is_vector() && (!f->sd->str_view || how == OwnInit::Direct);
            if (ok && f->is_class() && !f->sd->str_view && converts_to_number_only(f))
                return void(soft_error(e->loc, "no matching constructor: the argument converts to a char, not to a string"));
        }
    } else {
        ok = f->is_vector() ? same_type(Types::unqual(f), Types::unqual(ty)) : f->is_class();
    }
    if (ok || in_template_code()) return;
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, f}, {DiagEntity::Type, ty}});
    if (how == OwnInit::Ref)
        fatal(e->loc, "invalid initialization of reference of type '{}' from expression of type '{}'",
              Types::display(ref), Types::display(Types::unqual(f)));
    if (how == OwnInit::Param) cannot_convert(e->loc, f, ty);
    if (conv_ctx_.e == e) conversion_error(e, ty);
    fatal(e->loc, "cannot convert '{}' to '{}' in initialization", Types::display(f), Types::display(ty));
}

[[gnu::noinline]] void Parser::check_minmax_deduction(StringView name, const Vec<Expr*>& a, SrcLoc loc) {
    auto decl = [](const Expr* e) { return Types::unqual(e->ty->bf_of ? e->ty->bf_of : e->ty); };
    Type* x = decl(a[0]);
    Type* y = decl(a[1]);
    if (x == y || same_type(x, y) || a[1]->kind == ExprKind::InitList || in_template_code()) return;
    String xs = Types::display(x), ys = Types::display(y);
    Type* common = x->is_arith() && y->is_arith() ? arith_conv(x, y) : nullptr;
    diag_label("'T' deduced as '{}' from argument 1 but as '{}' from argument 2", xs, ys);
    if (common)
        diag_help("convert an argument, or name the type: 'std::{}<{}>(...)'", name,
                  Types::display(common));
    fatal(loc, "no matching function for call to '{}({}, {})'", name, xs,
          ys);
}

[[gnu::noinline]] void Parser::check_scalar_ref(Expr* e, Type* to) {
    Type* f = e->ty;
    Type* b = to->base;
    if (f->is_struct()) {
        if (is_i128(f) || is_sf(f) || is_cplx(f) || is_i128(b) || is_sf(b) || (f->is_class() && has_conversions(f))
            || in_template_code())
            return;
        diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, f}, {DiagEntity::Type, to}});
        fatal(e->loc, "invalid initialization of reference of type '{}' from expression of type '{}'",
              Types::display(to), Types::display(Types::unqual(f)));
    }
    if (to->rref || ((to->pcv | b->cv) & Type::cv_const) || !f->is_arith() || same_type(Types::unqual(f), Types::unqual(b))
        || in_template_code())
        return;
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, f}, {DiagEntity::Type, to}});
    fatal(e->loc, "cannot bind non-const lvalue reference of type '{}' to an rvalue of type '{}'",
          Types::display(to), Types::display(f));
}

void Parser::c_constexpr_exact_check(Type* ty, Expr* init) {
    if (ty->bitw || ty->size > 8) return;
    Type* from = Types::unqual(init->ty);
    if (from->is_float()) fatal(init->loc, "the 'constexpr' integer initializer is not an integer constant expression");
    if (!from->is_integer() || from->bitw || from->size > 8) return;
    ConstVal c = const_value(init, ConstVal::Ice);
    if (c.kind != ConstVal::Int) return;
    u32 bits = ty->kind == TypeKind::Bool ? 1 : ty->size * 8;
    bool huge = from->is_unsigned() && from->size == 8 && c.i < 0;
    bool fits = huge ? ty->is_unsigned() && bits == 64
        : ty->is_unsigned() || ty->kind == TypeKind::Bool
        ? c.i >= 0 && (bits == 64 || c.i < (i64{1} << bits))
        : bits == 64 || (c.i >= -(i64{1} << (bits - 1)) && c.i < (i64{1} << (bits - 1)));
    if (!fits) fatal(init->loc, "the 'constexpr' initializer's value is not representable in '{}'", Types::display(ty));
}

Expr* Parser::check_init(Type* ty, Expr* init, InitKind k) {
    if (!cxx() && fold_wide() && init->kind == ExprKind::Var) {
        Vec<u64> l;
        f64 re, im;
        SfBits b;
        if ((is_i128(ty) || ty->bitw > 64) && bigint_const_limbs(init, ty, &l)) init = limb_list(l, ty, init->loc);
        else if (is_cplx(init->ty) && cplx_const(init, &re, &im)) init = cplx_lit(re, im, Types::unqual(init->ty), init->loc);
        else if (is_sf(init->ty) && sf_const_bits(init, &b)) init = sf_const(init->ty, b, init->loc);
    }
    if (comma_func_ref(init)) [[unlikely]]
        return comma(init->a, check_init(ty, init->b, k));
    if (c_constexpr_init_ && !cxx() && ty->is_integer() && init->kind != ExprKind::InitList) [[unlikely]]
        c_constexpr_exact_check(ty, init);
    if (wide_constant(init) && init->ty != ty && (ty->is_arith() || is_rt_scalar(ty))) return cast(init, ty);
    complete_grown(ty);
    auto filled = [&] {
        Expr* r = mk(ExprKind::InitList, ty, init->loc);
        usize li = 0;
        fill_aggregate(ty, r, init->args(), li, true, 0, init->lv_comma);
        return finish_slots(ty, r);
    };
    if (ty->kind == TypeKind::Array) {
        if (ty->base->is_integer() && ty->base->size > 1) init = wide_string_elements(ty, init);
        embed_elements(ty, init);
        Expr* str = init->kind == ExprKind::Str ? init
            : init->kind == ExprKind::InitList && init->ty != ty && init->args().size() == 1
                && init->args()[0]->kind == ExprKind::Str ? init->args()[0] : nullptr;
        if (str && is_byte_kind(ty->base)) {
            usize len = lx_.strings[str->ival].size();
            if (cxx() && ty->count >= 0 && str->ty->count > i64(len) && len + 1 > usize(ty->count))
                fatal(str->loc, "initializer-string for '{}' is too long", Types::display(ty));
            if (const Type* b = ty->base; cxx() && b->chr != str->ty->base->chr
                && (b->chr || (b->alt && diag_cxx_std() >= 2020) || str->ty->base->chr != 1))
                fatal(str->loc, "cannot initialize array of '{}' from a string literal with type array of '{}'",
                      Types::display(b), Types::display(str->ty->base));
            return str;
        }
        if (init->kind != ExprKind::InitList) fatal(init->loc, "array initializer must be a brace list");
        if (init->ty == ty) return init;
        if (Expr* r = count_probe_.second; count_probe_.first == init && !init->lv_comma
            && count_probe_static_ == static_init_ && r->ty->base == ty->base && i64(r->args().size()) == ty->count) {
            count_probe_ = {};
            return finish_slots(ty, r);
        }
        return filled();
    }
    if (ty->is_class()) {
        if (is_i128(ty) && (init->kind != ExprKind::InitList || (is_i128(init->ty) && init->ty != ty)))
            return to_i128(init, ty);
        if (is_sf(ty) && init->kind != ExprKind::InitList) return to_sf(init, ty);
        if (is_sf(ty) && !same_sf(init->ty, ty) && init->args().size() == 1)
            return init->lv_comma ? void() : brace_narrowing(init->args()[0], ty), to_sf(init->args()[0], ty);
        if (is_sf(ty) && !same_sf(init->ty, ty) && init->args().empty()) return sf_const(ty, {}, init->loc);
        if (is_cplx(ty) && init->kind != ExprKind::InitList) return to_cplx(init, ty);
        if (is_cplx(ty) && init->args().size() == 1) return to_cplx(init->args()[0], ty);
        if (is_i128(ty) && init->args().size() == 1)
            return init->lv_comma ? void() : brace_narrowing(init->args()[0], ty), to_i128(init->args()[0], ty);
        if (init->kind != ExprKind::InitList)
            return init->ty->is_class() ? init : (fatal(init->loc, "bad struct initializer"), init);
        if (init->ty == ty) return init;
        if (cxx() && init->args().size() == 1 && !init->lv_comma)
            if (Expr* x = init->args()[0]; x->kind != ExprKind::InitList && x->kind != ExprKind::Desig
                && x->ty->is_class() && (x->ty->sd == ty->sd || is_base_of(ty, x->ty, nullptr)))
                return x;
        return filled();
    }
    if (ty->is_owning()) {
        check_owning_init(ty, init, k == InitKind::Direct ? OwnInit::Direct : OwnInit::Copy);
        if (k == InitKind::Direct) init = direct_string_arg(ty, init);
    }
    if (ty->is_vector()) return init;
    if (init->kind == ExprKind::InitList && !wide_constant(init)) {
        if (init->args().empty() && ty->is_scalar()) return cast(int_lit(0, int_type, init->loc), ty);
        if (init->args().empty() && ty->is_string()) return nullptr;
        if (ty->is_string() && char_list(init)) return string_from_list(init, init->loc);
        if (init->args().size() == 2 && ty->is_string()) {
            Var* t = owned_temp(string_type, init->loc);
            return comma(
                string_ctor2(var_ref(t, init->loc), init->args()[0], init->args()[1], init->loc), var_ref(t, init->loc)
            );
        }
        if (init->args().size() >= 3 && ty->is_string()) {
            Var* t = owned_temp(string_type, init->loc);
            return comma(string_ctor_n(var_ref(t, init->loc), init->args(), init->loc), var_ref(t, init->loc));
        }
        if (init->args().size() != 1) fatal(init->loc, "scalar initializer must have one element");
        init = init->args()[0];
        if (init->kind == ExprKind::Desig && ty->is_scalar()) fatal(init->loc, "designator in a scalar initializer");
        if (init->kind == ExprKind::InitList && init->ty == void_type && ty->is_scalar() && !in_runtime())
            fatal(init->loc, "too many braces around a scalar initializer of type '{}'", Types::display(ty));
        if (ty->is_enum) check_enum_conv(init, ty);
        if (ty->is_string() && (k == InitKind::Copy || k == InitKind::CopyList) && view_template_arg(init) != init
            && !sfinae_fails())
            fatal(init->loc, "converting to 'std::string' from an initializer list would use an explicit constructor");
        if (ty->is_string() && (k == InitKind::Copy || k == InitKind::CopyList))
            check_owning_init(ty, init, OwnInit::Copy);
        else init = direct_string_arg(ty, init);
        brace_narrowing(init, ty);
    } else {
        if (ty->is_enum) check_enum_conv(init, ty);
        else if (init->ty->is_enum && ty->is_arith()) check_scoped_from(init, ty);
    }
    if (ty->is_string()) return init;
    if (ty->kind == TypeKind::Ptr && cxx()) check_qual_drop(init, ty);
    if (k == InitKind::Direct || k == InitKind::List) [[unlikely]]
        if (ty->kind == TypeKind::Bool && init->ty->kind == TypeKind::Ptr && init->ty->nullp) return cast(init, ty);
    check_implicit_conv(init, ty);
    return cast(init, ty);
}

static void copy_image(Var* g, u32 off, const Var* src, usize size, u32 from = 0) {
    if (size) std::memcpy(g->data.data() + off, src->data.data() + from, size);
    for (Var::Reloc r : src->relocs)
        if (r.offset >= from && r.offset < from + size) {
            r.offset += off - from;
            g->relocs.push_back(r);
        }
}

void Parser::write_const(Var* g, Type* ty, Expr* e, u32 off) {
    if (SfBits b; is_sf(ty) && e->kind != ExprKind::InitList && sf_const_bits(e, &b)) {
        Override fn(fn_, nullptr);
        e = sf_const(ty, b, e->loc);
    }
    bool no_layout_yet = u64(off) + ty->size > g->data.size();
    if (no_layout_yet) fatal(e->loc, "initializer of a variable whose type is incomplete");
    if (e->kind == ExprKind::InitList) {
        if (ty->is_class() && ty->size == 0 && !e->args().empty())
            fatal(e->loc, "initializer of a variable whose type is incomplete");
        if (ty->kind == TypeKind::Array && ty->size == 0 && !e->args().empty())
            fatal(e->loc, "initialization of a flexible array member in a nested object");
        for (usize i = 0; i < e->args().size(); ++i) {
            if (ty->is_class() && ty->sd->fields[i].bit_width) {
                const Field& f = ty->sd->fields[i];
                Expr* a = e->args()[i];
                if (a->kind == ExprKind::InitList) continue;
                ConstVal c = const_value(a);
                if (c.kind != ConstVal::Int) fatal(a->loc, "global initializer is not a compile-time constant");
                i64 iv = c.i;
                u64 mask = f.bit_width >= 64 ? ~0ULL : ((1ULL << f.bit_width) - 1);
                u64 unit = 0;
                usize n = min<usize>((f.bit_offset + f.bit_width + 7) / 8, 8);
                std::memcpy(&unit, g->data.data() + off + f.offset, n);
                unit = (unit & ~(mask << f.bit_offset)) | ((u64(iv) & mask) << f.bit_offset);
                std::memcpy(g->data.data() + off + f.offset, &unit, n);
                continue;
            }
            u32 o = ty->kind == TypeKind::Array ? off + u32(i) * ty->base->size
                                                : off + ty->sd->fields[i].offset;
            Type* ft = ty->kind == TypeKind::Array ? ty->base : ty->sd->fields[i].ty;
            Expr* a = e->args()[i];
            if (ft->kind == TypeKind::Array && ft->size == 0 && ty == g->ty && off == 0
                && i + 1 == ty->sd->fields.size()
                && (a->kind == ExprKind::InitList || (a->kind == ExprKind::Str && ft->base->size == 1))) {
                usize n = a->kind == ExprKind::InitList ? a->args().size() : lx_.strings[a->ival].size() + 1;
                ft = array(ft->base, i64(n));
                if (g->data.size() < o + ft->size) g->data.resize(o + ft->size, 0);
            }
            write_const(g, ft, a, o);
        }
        return;
    }
    if (e->kind == ExprKind::Str && ty->kind == TypeKind::Array) {
        const String& s = lx_.strings[e->ival];
        std::memcpy(g->data.data() + off, s.data(), min<usize>(s.size(), ty->size));
        return;
    }
    if (ty->is_aggregate()) {
        u32 from = 0;
        const Expr* s = e;
        for (; !cxx() && s->kind == ExprKind::Member && !s->bit_width; s = s->a) from += u32(s->ival);
        if (s->kind == ExprKind::Var && s->var != g && s->var->global && s->var->const_agg
            && s->var->data.size() >= from + ty->size && same_type(e->ty, ty)) {
            copy_image(g, off, s->var, ty->size, from);
            return;
        }
    }
    if (ty->is_ptr()) {
        Expr* w = e;
        while (w->kind == ExprKind::Cast && w->ty->is_ptr()) w = w->a;
        if (w->kind == ExprKind::Var)
            for (auto& [wf, wg] : prog_.weak_addrs)
                if (wg == w->var) {
                    std::memcpy(g->data.data() + off, wg->data.data(), target_ptr_size);
                    prog_.weak_inits.push_back({g, off, wf});
                    return;
                }
    }
    if (write_scalar(g, ty, e, off)) return;
    Var* cl = e->kind == ExprKind::Var && !cxx() ? e->var : nullptr;
    if (cl && cl->global && cl->has_init && same_type(Types::unqual(cl->ty), Types::unqual(ty))
        && interner().name(cl->name).starts_with("__ftl_clit")) {
        copy_image(g, off, cl, ty->size);
        return;
    }
    fatal(e->loc, "global initializer is not a compile-time constant");
}

bool Parser::write_scalar(Var* g, Type* ty, Expr* e, u32 off) {
    u8* at = g->data.data() + off;
    if (e->kind == ExprKind::Int && !ty->is_float()) return std::memcpy(at, &e->ival, ty->size), true;
    if (e->kind == ExprKind::Float) return write_float_const(at, ty->is_float() ? ty : e->ty, e->fval), true;
    ConstVal c = const_value(e);
    switch (c.kind) {
        case ConstVal::None: return false;
        case ConstVal::Sym: {
            if (ty->size < target_ptr_size || (ty->is_ptr() ? ty->size != target_ptr_size : !ty->is_integer() || ty->size > 8))
                return false;
            Var::Reloc r{off, c.var ? -1 : i32(c.str)};
            r.target = c.var;
            r.addend = c.i;
            g->relocs.push_back(r);
            return true;
        }
        case ConstVal::Float:
            if (ty->is_float()) {
                write_float_const(at, ty, c.f);
            } else {
                i64 v = ty->kind == TypeKind::Bool ? c.f != 0 : wrap_int(fp_to_int(c.f, ty->size, ty->is_unsigned()), ty);
                std::memcpy(at, &v, ty->size);
            }
            return true;
        case ConstVal::Int:
            if (ty->is_float()) {
                write_float_const(at, ty, int_to_fp(c.i, e->ty->is_unsigned(), ty->size == 4));
            } else {
                i64 v = wrap_int(c.i, ty);
                std::memcpy(at, &v, ty->size);
            }
            return true;
    }
    return false;
}

void Parser::write_float_const(u8* at, Type* ty, f64 d) {
    if (ty->size == 4) {
        f32 f = f32_value(d);
        std::memcpy(at, &f, 4);
    } else {
        std::memcpy(at, &d, 8);
    }
}

bool Parser::const_false(Expr* e) {
    if (e->kind == ExprKind::LogAnd) return const_false(e->a) || (const_false(e->b) && const_true(e->a));
    ConstVal c = const_value(e, ConstVal::Ice);
    return (c.kind == ConstVal::Int && c.i == 0) || (c.kind == ConstVal::Float && c.f == 0);
}

bool Parser::const_true(Expr* e) {
    ConstVal c = const_value(e, ConstVal::Ice);
    return (c.kind == ConstVal::Int && c.i != 0) || (c.kind == ConstVal::Float && c.f != 0) || c.kind == ConstVal::Sym;
}

bool Parser::has_label(const Stmt* s) {
    if (!s) return false;
    if (s->kind == StmtKind::Label || s->kind == StmtKind::Case) return true;
    if (has_label(s->body) || has_label(s->else_stmt()) || (s->kind == StmtKind::For && has_label(s->init)))
        return true;
    return any_of(s->list(), [&](const Stmt* x) { return has_label(x); });
}

}
}
