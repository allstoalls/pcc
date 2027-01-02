// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Ftl {
namespace {

struct OrderedParam {
    const Type* t;
    bool ref = false, rref = false;
    u8 cv = 0;
    bool pack = false;
};

struct PartialOrder {
    static OrderedParam param(Type* t) {
        OrderedParam r{t};
        if (t->kind == TypeKind::Dep && !t->tmpl && t->count == Parser::pattern_pack_marker && !t->params.empty()) {
            r.pack = true;
            t = t->params[0];
        } else {
            r.pack = Parser::find_pack(t) != nullptr;
        }
        if (t->kind == TypeKind::Ref) {
            if (!t->copy_in) r.ref = true, r.rref = t->rref;
            r.cv = u8(t->pcv | t->base->cv);
            t = t->base;
        }
        r.t = Types::unqual(t);
        return r;
    }

    static void ref_tiebreak(const OrderedParam& x, const OrderedParam& y, bool& a_ge, bool& b_ge) {
        if (!x.ref || !y.ref || x.pack != y.pack) return;
        if (!x.rref && y.rref) b_ge = false;
        else if (x.rref && !y.rref) a_ge = false;
        else if ((x.cv & ~y.cv) && !(y.cv & ~x.cv)) b_ge = false;
        else if ((y.cv & ~x.cv) && !(x.cv & ~y.cv)) a_ge = false;
    }

    static bool deduces(Parser& ps, ListRef<Type*> pl, ListRef<Type*> al, const TemplateDef* td) {
        Deduction d(ps, 0);
        d.ordering = true;
        if (!d.list(pl, Deduction::elems_of(al))) return false;
        Vec<usize> used;
        bool nondeduced = false;
        for (const Type* p : pl) uses(p, used, 0), nondeduced |= has_nondeduced(p, 0);
        if (nondeduced && td)
            for (usize i = 0; i < td->params.size(); ++i)
                if (!td->params[i].is_pack && !td->params[i].dflt_pos && !contains(used, i))
                    used.push_back(i);
        return std::ranges::all_of(used, [&](usize i) { return i < d.bound.size() && d.bound[i]; });
    }
    static bool has_nondeduced(const Type* t, int depth) {
        if (!t || depth > 32) return false;
        if (t->unq && t->unq != t) return has_nondeduced(t->unq, depth + 1);
        if (t->kind == TypeKind::Dep && !t->tmpl && t->count != Parser::pattern_pack_marker) return true;
        if (t->kind == TypeKind::Struct) return false;
        for (const Type* p : t->params)
            if (has_nondeduced(p, depth + 1)) return true;
        return has_nondeduced(t->mem_of, depth + 1) || has_nondeduced(t->base, depth + 1);
    }
    static void uses(const Type* t, Vec<usize>& out, int depth) {
        if (!t || depth > 32) return;
        auto add = [&](usize i) {
            if (!contains(out, i)) out.push_back(i);
        };
        if (t->unq && t->unq != t) return uses(t->unq, out, depth + 1);
        if (t->kind == TypeKind::TParam && t->count >= 0) return add(usize(t->count));
        if (Deduction::is_value(t) && t->vph == 1) return add(value_param_index(t->count));
        if (t->kind == TypeKind::Array && is_value_param(t->count)) add(value_param_index(t->count));
        if (t->tmpl && t->tmpl->ttp_index >= 0) add(usize(t->tmpl->ttp_index));
        if (t->kind == TypeKind::Struct) return;
        for (const Type* p : t->params) uses(p, out, depth + 1);
        uses(t->mem_of, out, depth + 1);
        uses(t->base, out, depth + 1);
    }
};

int Parser::more_specialized(const Func* a, const Func* b, usize drop_a, usize drop_b, usize args_a, usize args_b) {
    auto tmpl_of = [&](const Func* f) -> TemplateDef* {
        if (f->inst_of) return f->inst_of;
        if (f->cls && f->cls->is_struct())
            if (auto g = generic_lambdas_.find(f->cls->sd); g != generic_lambdas_.end()) return lambda_sig_of(g->second);
        return nullptr;
    };
    TemplateDef *ta = tmpl_of(a), *tb = tmpl_of(b);
    auto static_member = [](const Func* f) { return f->is_static && f->cls && !f->xobj; };
    if (!ta || !tb || (has_this(a) != has_this(b) && !static_member(a) && !static_member(b))) return 0;
    if (conversion_fn(a) && conversion_fn(b)) return conversion_more_specialized(ta, tb);
    if (a->ty->params.size() < a->hidden + drop_a || b->ty->params.size() < b->hidden + drop_b) return 0;
    usize na = a->ty->params.size() - a->hidden - drop_a, nb = b->ty->params.size() - b->hidden - drop_b;
    if (args_a >= drop_a && args_b >= drop_b) na = min(na, args_a - drop_a), nb = min(nb, args_b - drop_b);
    return more_specialized(ta, tb, na, nb, drop_a, drop_b);
}
int Parser::conversion_more_specialized(TemplateDef* ta, TemplateDef* tb) {
    if (ta == tb || !ta->pattern || !tb->pattern) return 0;
    OrderedParam pa = PartialOrder::param(ta->pattern->base), pb = PartialOrder::param(tb->pattern->base);
    Vec<Type*> ra{const_cast<Type*>(pa.t)}, rb{const_cast<Type*>(pb.t)};
    bool a_ge = PartialOrder::deduces(*this, rb, ra, tb), b_ge = PartialOrder::deduces(*this, ra, rb, ta);
    if (a_ge && b_ge) PartialOrder::ref_tiebreak(pa, pb, a_ge, b_ge);
    return a_ge == b_ge ? 0 : a_ge ? 1 : -1;
}

int Parser::more_specialized(TemplateDef* ta, TemplateDef* tb, usize na, usize nb, usize drop_a, usize drop_b) {
    Type* pa = ta->pattern;
    Type* pb = tb->pattern;
    if (ta == tb || !pa || !pb || pa->kind != TypeKind::Func || pb->kind != TypeKind::Func) return 0;
    if (pa->params.size() < drop_a || pb->params.size() < drop_b) return 0;
    auto trailing_pack = [](const Type* p, usize drop) -> isize {
        return p->params.size() > drop && Deduction::expansion(p->params.back()) ? isize(p->params.size() - drop) - 1
                                                                                    : -1;
    };
    isize ka = trailing_pack(pa, drop_a), kb = trailing_pack(pb, drop_b);
    usize n = (ka >= 0) == (kb >= 0) ? min(na, nb) : ka >= 0 ? na : nb;
    Vec<OrderedParam> la, lb;
    auto used = [&](const Type* p, isize k, usize drop, Vec<OrderedParam>& out) {
        usize m = k >= 0 ? (n > usize(k) ? usize(k) + 1 : n) : min(n, p->params.size() - drop);
        for (usize i = 0; i < m && i + drop < p->params.size(); ++i)
            out.push_back(PartialOrder::param(p->params[i + drop]));
    };
    used(pa, ka, drop_a, la);
    used(pb, kb, drop_b, lb);
    auto at_least = [&](const Vec<OrderedParam>& x, const Vec<OrderedParam>& y, const TemplateDef* ty_td) {
        Vec<Type*> px, py;
        auto ty = [&](const OrderedParam& q) {
            Type* t = const_cast<Type*>(q.t);
            if (!q.pack || find_pack(t)) return t;
            Type* m = dep_type();
            m->count = pattern_pack_marker;
            m->params.push_back(t);
            return m;
        };
        for (const OrderedParam& q : y) px.push_back(ty(q));
        for (const OrderedParam& q : x) py.push_back(ty(q));
        return PartialOrder::deduces(*this, px, py, ty_td);
    };
    bool a_ge = at_least(la, lb, tb), b_ge = at_least(lb, la, ta);
    if (a_ge && b_ge)
        for (usize i = 0; i < la.size() && i < lb.size(); ++i) PartialOrder::ref_tiebreak(la[i], lb[i], a_ge, b_ge);
    if (a_ge != b_ge) return a_ge ? 1 : -1;
    if (!a_ge) return 0;
    bool a_extra = kb >= 0 && la.size() <= usize(kb) && ka < 0, b_extra = ka >= 0 && lb.size() <= usize(ka) && kb < 0;
    if (a_extra != b_extra) return a_extra ? 1 : -1;
    return 0;
}

bool Parser::same_pattern(const TemplateDef* x, const TemplateDef* y, bool params_only) {
    const Type *px = x->pattern, *py = y->pattern;
    if (!px || !py || px->kind != TypeKind::Func || py->kind != TypeKind::Func || px->params.size() != py->params.size()
        || px->variadic != py->variadic
        || x->params.size() != y->params.size()
        || (!params_only && (x->ns != y->ns || x->owner != y->owner || (px->base && py->base && !Deduction::same(px->base, py->base)))))
        return false;
    auto head_type = [&](const TParamDef& p, Vec<const Token*>& out) {
        for (usize k = p.type_pos, d = 0; k && !closes(toks_[k].kind) && toks_[k].kind != Tok::Eof; k = top_next(k)) {
            Tok tk = toks_[k].kind;
            if (!d && (tk == Tok::Comma || tk == Tok::Assign || tk == Tok::Ellipsis || tk == Tok::Gt || tk == Tok::Shr
                       || (tk == Tok::Ident && toks_[k].sym == p.sym)))
                break;
            d += angle_nesting(tk), out.push_back(&toks_[k]);
        }
    };
    auto resolved = [&](const TemplateDef* t, const TParamDef& p, const Vec<const Token*>& ts, Type** out) {
        for (const Token* tk : ts)
            if (tk->kind == Tok::Ident && tparam_index(t, tk->sym) != SIZE_MAX) return false;
        if (Type* it = nttp_int_type(const_cast<TemplateDef*>(t), &p)) return *out = it, true;
        usize sv_pos = exchange(pos_, p.type_pos);
        u32 sv_ns = exchange(cur_ns_, t->ns);
        Type* r = nullptr;
        softly([&] { return (r = type_name()) != nullptr; });
        pos_ = sv_pos, cur_ns_ = sv_ns, *out = r ? Types::unqual(r) : nullptr;
        return true;
    };
    auto heads = [&] {
        for (usize i = 0; i < x->params.size(); ++i)
            if (Vec<const Token*> a, b; !x->params[i].is_type && !x->params[i].is_template && !y->params[i].is_type
                && (head_type(x->params[i], a), head_type(y->params[i], b), !same_spelling(a, b, x, y))) {
                Type *ta = nullptr, *tb = nullptr;
                bool fixed = resolved(x, x->params[i], a, &ta) && resolved(y, y->params[i], b, &tb);
                if (!fixed || (ta && tb && !same_type(ta, tb))) return false;
            }
        return true;
    };
    if (!params_only) {
        auto it = same_head_memo_.find({x, y});
        bool same = it != same_head_memo_.end() ? it->second : (same_head_memo_[{x, y}] = heads());
        if (!same) return false;
    }
    return Deduction::same_params(px, py);
}

bool Parser::hides_template(TemplateDef* x, TemplateDef* y) {
    if (!same_pattern(x, y, true)) return false;
    for (usize i = 0; i < x->params.size(); ++i)
        if (x->params[i].is_type != y->params[i].is_type || x->params[i].is_template != y->params[i].is_template)
            return false;
    if (!x->constraints() && !y->constraints()) return true;
    auto instance = [](const TemplateDef* t) { return t->owner && t->owner->is_struct() && t->owner->sd->tmpl; };
    if (x->constraints() && y->constraints() && (instance(x) || instance(y))) return true;
    bool eq = false;
    return subsumption_order(x, y, &eq) == 2 || eq;
}

#if FTLC_CUDA
bool Parser::hides_conversion(TemplateDef* x, TemplateDef* y) {
    return x->pattern && y->pattern && x->params.size() == y->params.size() && x->pattern->base && y->pattern->base
        && Deduction::same(x->pattern->base, y->pattern->base) && hides_template(x, y);
}

#endif
int Parser::partial_spec_order(TemplateDef* td, TemplateDef* x, TemplateDef* y) {
    const Vec<TArg>* px = partial_pattern(td, x, td->params.size());
    const Vec<TArg>* py = partial_pattern(td, y, td->params.size());
    auto types = [&](const Vec<TArg>& p, Vec<Type*>& out) {
        for (const TArg& t : p) {
            if (t.ty && t.ty->kind == TypeKind::TParam && t.ty->pack && t.ty->count == Type::unknown_count) {
                for (Type* e : t.ty->params) out.push_back(e);
                continue;
            }
            if (t.ty) out.push_back(t.ty);
            else if (t.tt()) out.push_back(tt_marker(t.tt()));
            else out.push_back(ntv_type(t.value, nullptr, t.vph));
        }
    };
    auto with_defaults = [&](Type* t) {
        TemplateDef* d = t->kind == TypeKind::Dep ? t->tmpl : nullptr;
        if (!d || d->ttp_index >= 0 || d->is_alias || t->params.size() >= d->params.size()) return t;
        Vec<TArg> args;
        for (Type* q : t->params) {
            if (!q || (q->kind == TypeKind::Void && !Deduction::is_value(q)) || is_arg_pack(q)) return t;
            args.push_back(Deduction::is_value(q) ? Deduction::elem_targ(q) : TArg{q});
        }
        for (usize i = args.size(); i < d->params.size(); ++i)
            if (d->params[i].is_pack || !d->params[i].dflt_pos) return t;
        Override in_pat(in_pattern_, true);
        args = template_args(d, std::move(args));
        Type* r = instantiate_class(d, std::move(args));
        return r && r->kind == TypeKind::Dep && r->tmpl == d && r->params.size() == d->params.size() ? r : t;
    };
    Vec<Type*> tx, ty;
    types(*px, tx);
    types(*py, ty);
    for (usize i = 0; i < tx.size() && i < ty.size(); ++i)
        if (tx[i]->kind == TypeKind::Dep && ty[i]->kind == TypeKind::Dep && tx[i]->tmpl && tx[i]->tmpl == ty[i]->tmpl
            && tx[i]->params.size() != ty[i]->params.size())
            tx[i] = with_defaults(tx[i]), ty[i] = with_defaults(ty[i]);
    bool x_ge = PartialOrder::deduces(*this, ty, tx, nullptr), y_ge = PartialOrder::deduces(*this, tx, ty, nullptr);
    if (x_ge != y_ge) return x_ge ? 1 : -1;
    if (!x_ge) return 0;
    auto autos = [&](const TemplateDef* s) {
        return count_if(s->params, [&](const TParamDef& p) {
            return !p.is_type && p.type_pos && toks_[p.type_pos].kind == Tok::KwAuto;
        });
    };
    if (auto ax = autos(x), ay = autos(y); ax != ay) return ax < ay ? 1 : -1;
    int o = x->constraints() || y->constraints() ? subsumption_order(x, y) : 0;
    return o == 2 ? 0 : o;
}

bool Parser::via_using(const StructDef* sd, u32 name, const Type* base) const {
    bool named = false;
    for (const auto& [n, t] : sd->using_from)
        if (n == name && t->is_class()) {
            if (t->sd == base->sd) return true;
            named |= any_of(sd->bases, [&](const BaseSpec& b) { return b.ty->is_class() && b.ty->sd == t->sd; });
        }
    return !named;
}

void Parser::using_member_templates(Type* cls, u32 name, Vec<TemplateDef*>& tds) {
    if (!contains(cls->sd->using_members, name)) return;
    usize own = tds.size();
    for (const BaseSpec& b : cls->sd->bases) {
        if (!b.ty->is_class() || !via_using(cls->sd, name, b.ty)) continue;
        lazy_named(b.ty->sd, name);
        Vec<TemplateDef*> base;
        for (TemplateDef* m : b.ty->sd->member_templates)
            if (m->name == name && !m->is_class && !m->is_ctor) base.push_back(m);
        using_member_templates(b.ty, name, base);
        for (TemplateDef* m : base)
            if (std::none_of(tds.begin(), tds.begin() + own,
                             [&](TemplateDef* d) { return hides_template(d, m); })
                && !contains(tds, m))
                tds.push_back(m);
    }
}

}
}
