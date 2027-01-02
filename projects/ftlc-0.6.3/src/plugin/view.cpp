// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"
#include "plugin/plugin.h"

namespace Ftl {
namespace {

struct ViewMaker {
    Parser& p;
    Plugin::Program& prog;
    UnorderedMap<const Type*, const Plugin::Type*> types;
    UnorderedMap<const void*, Plugin::Decl*> decls;
    bool bases_too = false;
    bool internal = false;

    Plugin::Pos pos(SrcLoc at) {
        Plugin::Pos r;
        if (!at.line) return r;
        r.loc_line = at.line;
        r.col = at.col;
        const char* file = nullptr;
        u32 line = 0;
        if (diag_line_file(at.line, &file, &line)) {
            r.file = file ? StringView(file) : StringView();
            r.line = line;
        } else {
            r.line = at.line;
        }
        return r;
    }
    StringView name(u32 sym) { return interner().name(sym); }
    usize token_at(SrcLoc at) {
        const Vec<Token>& t = p.toks_;
        if (!at.line) return t.size();
        usize lo = p.user_start_, hi = max(lo, min(p.prog_end_, t.size()));
        while (lo < hi) {
            usize mid = lo + (hi - lo) / 2;
            if (t[mid].line < at.line) lo = mid + 1;
            else hi = mid;
        }
        for (usize k = lo; k < t.size() && t[k].line == at.line; ++k)
            if (t[k].col == at.col) return k;
        for (usize k = 0; k < t.size(); ++k)
            if (t[k].line == at.line && t[k].col == at.col) return k;
        return t.size();
    }
    Plugin::Decl* decl(Plugin::Decl::Kind k) {
        prog.decl_store.push_back(std::make_unique<Plugin::Decl>());
        Plugin::Decl* d = prog.decl_store.back().get();
        d->kind = k;
        d->is_internal = internal;
        return d;
    }
    String text(usize from, usize to) {
        if (from >= to || to > p.toks_.size()) return {};
        return diag_source_text(p.toks_[from].loc(), p.toks_[to - 1].loc());
    }
    usize expr_end(usize k) {
        for (int d = 0; k < p.toks_.size() && p.toks_[k].kind != Tok::Eof; ++k) {
            Tok x = p.toks_[k].kind;
            if (d == 0 && (x == Tok::Comma || x == Tok::Semi || closes(x))) break;
            if (usize ae = p.template_args_end(k)) k = ae - 1;
            else d += nesting(x);
        }
        return k;
    }

    const Plugin::Type* type(const Type* t) {
        if (!t) return nullptr;
        if (auto it = types.find(t); it != types.end()) return it->second;
        prog.type_store.push_back(std::make_unique<Plugin::Type>());
        Plugin::Type* v = prog.type_store.back().get();
        types[t] = v;
        using K = Plugin::Type::Kind;
        Type* u = Types::unqual(const_cast<Type*>(t));
        v->name = Types::display(t);
        v->qualified = p.shown_type(u);
        if (u->is_enum) v->name = (t->cv & Type::cv_const ? "const " : "") + v->qualified;
        v->is_const = t->cv & Type::cv_const;
        v->is_volatile = t->cv & Type::cv_volatile;
        v->size = t->size;
        v->align = t->size ? t->align : 0;
        switch (t->vkind()) {
            case TypeKind::Void: v->kind = K::Void; break;
            case TypeKind::Bool: v->kind = K::Bool; break;
            case TypeKind::Char:
            case TypeKind::UChar: v->kind = t->is_enum ? K::Enum : K::Char; break;
            case TypeKind::Short:
            case TypeKind::UShort:
            case TypeKind::Int:
            case TypeKind::UInt:
            case TypeKind::Long:
            case TypeKind::ULong: v->kind = t->is_enum ? K::Enum : t->chr ? K::Char : K::Int; break;
            case TypeKind::Float:
            case TypeKind::Double: v->kind = K::Float; break;
            case TypeKind::Ptr:
                v->kind = t->nullp ? K::Nullptr : K::Pointer;
                if (!t->nullp) v->base = type(Types::pointee(const_cast<Type*>(t)));
                break;
            case TypeKind::Ref:
                if (t->copy_in) return types[t] = type(t->base);
                v->kind = K::Reference;
                v->is_rvalue = t->rref;
                v->base = type(Types::pointee(const_cast<Type*>(t)));
                v->size = v->align = 0;
                break;
            case TypeKind::Array:
                v->kind = K::Array;
                v->base = type(t->base);
                v->count = t->count;
                break;
            case TypeKind::Func:
                v->kind = K::Function;
                v->base = type(t->base);
                for (Type* q : t->params) v->params.push_back(type(q));
                v->size = v->align = 0;
                break;
            case TypeKind::String: v->kind = K::Class; break;
            case TypeKind::Struct: {
                v->kind = K::Class;
                const StructDef* sd = t->sd;
                if (sd && sd->tmpl) {
                    if (t->is_vector()) p.vector_bindings(const_cast<Type*>(t));
                    String pre = p.ns_prefix(sd->tmpl->ns);
                    if (pre.empty() && sd->tmpl->runtime && !name(sd->tmpl->name).starts_with("__")) pre = "std::";
                    v->template_name = intern_text(pre + String(name(sd->tmpl->name)));
                    for (const auto& [sym, a] : sd->bindings) {
                        (void)sym;
                        Plugin::TemplateArg ta;
                        if (a.ty) ta.type = type(a.ty);
                        else ta.value.kind = Plugin::Value::Kind::Int, ta.value.i = a.value;
                        v->args.push_back(std::move(ta));
                    }
                }
                break;
            }
            default: v->kind = K::Other; break;
        }
        if (t->is_enum) {
            v->is_unsigned = t->is_unsigned();
            for (Type* b : {Types::bool_type, Types::char_type, Types::uchar_type, Types::short_type, Types::ushort_type,
                            Types::int_type, Types::uint_type, Types::long_type, Types::ulong_type})
                if (b->kind == t->kind && !v->base) v->base = type(b);
        }
        else if (t->is_integer()) v->is_unsigned = t->is_unsigned();
        return v;
    }
    Vec<Plugin::Value> attr_args(const LexResult::PluginAttr& pa, bool& ok);
    void link_enums() {
        Vec<Pair<Type*, Plugin::Type*>> todo;
        for (auto& [t, v] : types)
            if (v->kind == Plugin::Type::Kind::Enum && !v->decl) todo.push_back({const_cast<Type*>(t), const_cast<Plugin::Type*>(v)});
        for (auto [t, v] : todo) {
            Type* u = Types::unqual(t);
            if (!p.enum_scope(u)) continue;
            auto it = decls.find(u);
            if (it == decls.end()) {
                String q = p.shown_type(u);
                usize c = q.rfind("::");
                enum_decl(u, {}, interner().intern(c == String::npos ? q : q.substr(c + 2)));
                it = decls.find(u);
            }
            v->decl = it->second;
        }
    }
    StringView intern_text(const String& s) { return interner().name(interner().intern(s)); }

    Plugin::Decl* class_decl(Type* t, SrcLoc at) {
        StructDef* sd = t->sd;
        Plugin::Decl* d = decl(Plugin::Decl::Kind::Class);
        decls[t] = d;
        d->name = name(sd->name);
        d->qualified = Types::display(t);
        d->pos = pos(at);
        d->type = type(t);
        const_cast<Plugin::Type*>(d->type)->decl = d;
        d->is_union = sd->is_union;
        d->is_struct = !sd->is_union && !sd->declared_as_class;
        for (const BaseSpec& b : sd->bases) {
            d->bases.push_back(type(b.ty));
            StructDef* bd = b.ty->sd;
            if (bases_too && bd && bd->complete && bd->body_begin >= p.user_start_ && !decls.contains(b.ty))
                class_decl(b.ty, name_at(b.ty, bd->name));
        }
        auto attrs_at = p.field_attrs_.find(t);
        const auto* own_attrs = attrs_at != p.field_attrs_.end() ? &attrs_at->second : nullptr;
        usize from = sd->body_begin;
        for (const Field& f : sd->fields) {
            if (!f.name) continue;
            Plugin::Field v;
            v.name = name(f.name);
            v.in_union = f.in_union;
            v.type = type(f.is_const || f.is_volatile
                              ? Types::qual(f.ty, u8((f.is_const ? Type::cv_const : 0)
                                                                  | (f.is_volatile ? Type::cv_volatile : 0)))
                              : f.ty);
            v.offset = f.offset;
            v.bit_width = f.bit_width, v.bit_offset = f.bit_offset;
            for (usize k = from; k + 1 < sd->body_end && k + 1 < p.toks_.size(); ++k) {
                const Token& x = p.toks_[k];
                const Token& b = p.toks_[k - 1];
                bool anon_body = x.kind == Tok::LBrace
                    && (b.kind == Tok::KwStruct || (b.kind == Tok::Ident && b.sym == S_union));
                if (opens(x.kind) && !anon_body) {
                    for (int d = 1; d > 0 && k + 2 < sd->body_end;) d += nesting(p.toks_[++k].kind);
                    continue;
                }
                if (x.kind != Tok::Ident || x.sym != f.name) continue;
                Tok n = p.toks_[k + 1].kind;
                if (n != Tok::Semi && n != Tok::Assign && n != Tok::LBrace && n != Tok::Comma && n != Tok::LBrack
                    && n != Tok::Colon)
                    continue;
                v.pos = pos(x.loc());
                usize j = k + 1;
                while (p.toks_[j].kind == Tok::LBrack) j = p.closer(j) + 1;
                for (Tok y; n == Tok::Colon && j < sd->body_end && (y = p.toks_[j].kind) != Tok::Assign
                            && y != Tok::LBrace && y != Tok::Semi && y != Tok::Comma;
                     ++j)
                    if (usize ae = p.template_args_end(j)) j = ae - 1;
                    else if (y == Tok::LParen) j = p.closer(j);
                n = p.toks_[j].kind;
                bool init = n == Tok::Assign || n == Tok::LBrace;
                from = init ? expr_end(j + (n == Tok::Assign)) : j;
                if (init) v.init = text(j + (n == Tok::Assign), from);
                break;
            }
            if (own_attrs)
                if (auto own = own_attrs->find(f.name); own != own_attrs->end())
                    for (u32 ai : own->second) {
                        const Parser::ViewAttr& a = p.view_attrs_[ai];
                        Plugin::Attr at = a.attr;
                        for (usize k = 0; k < at.args.size() && k < a.arg_types.size(); ++k) at.args[k].type = type(a.arg_types[k]);
                        v.attrs.push_back(std::move(at));
                    }
            d->fields.push_back(std::move(v));
        }
        for (Func* f : sd->methods) {
            if (!f->loc.line || f->runtime || f->implicit) continue;
            Plugin::Decl* m = func_decl(f);
            m->parent = d;
            d->members.push_back(m);
        }
        for (const auto& [sym, var] : sd->statics) {
            Plugin::Decl* m = var_decl(var, sym);
            m->qualified = d->qualified + "::" + String(name(sym));
            m->is_static = true;
            m->parent = d;
            d->members.push_back(m);
        }
        for (const auto& [sym, nt] : sd->nested) {
            SrcLoc nat = declared_in(sd, sym);
            if (!nt || !nat.line) continue;
            Plugin::Decl* m = nullptr;
            if (auto it = decls.find(nt); it != decls.end()) m = it->second;
            else if (nt->is_struct() && nt->sd && nt->sd->name == sym && nt->sd->outer == t && nt->sd->complete
                     && !nt->sd->tmpl && !nt->sd->is_closure)
                m = class_decl(nt, nat);
            else if (nt->is_enum && p.enum_scope(nt) && nt->cv == 0) m = member_enum(nt, nat, sym, t);
            if (!m || m->parent) continue;
            m->parent = d;
            d->members.push_back(m);
        }
        return d;
    }
    SrcLoc declared_in(const StructDef* sd, u32 sym) {
        for (usize k = sd->body_begin + 1; k < sd->body_end && k < p.toks_.size(); ++k)
            if (p.toks_[k].kind == Tok::Ident && p.toks_[k].sym == sym
                && (p.toks_[k - 1].kind == Tok::KwStruct || p.toks_[k - 1].kind == Tok::KwClass
                    || p.toks_[k - 1].kind == Tok::KwEnum
                    || (p.toks_[k - 1].kind == Tok::Ident && p.toks_[k - 1].sym == S_union)))
                return p.toks_[k].loc();
        return {};
    }
    SrcLoc name_at(const Type* t, u32 sym) {
        for (usize k = t->sd->body_begin; k-- > 0 && k + 8 > t->sd->body_begin;)
            if (p.toks_[k].kind == Tok::Ident && p.toks_[k].sym == sym) return p.toks_[k].loc();
        return {};
    }
    Plugin::Decl* enum_decl(Type* t, SrcLoc at, u32 sym) {
        Plugin::Decl* d = decl(Plugin::Decl::Kind::Enum);
        decls[t] = d;
        d->name = name(sym);
        d->qualified = p.shown_type(t);
        d->pos = pos(at);
        d->type = type(t);
        const_cast<Plugin::Type*>(d->type)->decl = d;
        d->is_scoped = p.scoped_enum(t);
        if (auto* sc = p.enum_scope(t))
            for (const auto& [e, v] : *sc) {
                Plugin::Enumerator en;
                en.name = name(e);
                en.value = v;
                d->enumerators.push_back(en);
            }
        if (usize k = token_at(at); k < p.toks_.size()) {
            usize e = 0;
            for (usize j = k; j < p.toks_.size() && p.toks_[j].kind != Tok::RBrace && p.toks_[j].kind != Tok::Eof; ++j)
                if (p.toks_[j].kind == Tok::LBrace && e) j = p.closer(j);
                else if (p.toks_[j].kind == Tok::Ident && e < d->enumerators.size()
                    && name(p.toks_[j].sym) == d->enumerators[e].name)
                    d->enumerators[e++].pos = pos(p.toks_[j].loc());
        }
        return d;
    }
    Plugin::Decl* member_enum(Type* t, SrcLoc at, u32 sym, Type* cls) {
        Plugin::Decl* d = enum_decl(t, at, sym);
        d->qualified = Types::display(cls) + "::" + String(d->name);
        auto* v = const_cast<Plugin::Type*>(d->type);
        v->qualified = d->qualified;
        v->name = (v->is_const ? "const " : "") + d->qualified;
        return d;
    }
    Plugin::Decl* func_decl(Func* f) {
        Plugin::Decl* d = decl(Plugin::Decl::Kind::Function);
        decls[f] = d;
        u32 sym = f->method ? f->method : f->name;
        d->name = name(sym);
        if (usize c = d->name.rfind("::"); c != StringView::npos) d->name.remove_prefix(c + 2);
        if (d->name == "~" && f->cls) d->name = intern_text("~" + String(name(f->cls->sd->name)));
        d->qualified = (f->cls ? Types::display(f->cls) + "::" : p.ns_prefix(f->ns)) + String(d->name);
        d->pos = pos(f->loc);
        d->type = f->ty ? type(f->ty->base) : nullptr;
        d->is_constexpr = f->constexpr_kind >= 2;
        d->is_noexcept = f->is_noexcept;
        d->is_static = f->is_static;
        d->is_inline = f->declared_inline || f->in_class;
        d->is_method = f->cls != nullptr;
        d->is_ctor = f->is_ctor;
        d->is_dtor = !d->name.empty() && d->name[0] == '~';
        d->is_virtual = f->is_virtual;
        d->is_const_method = f->const_method;
        d->has_body = f->body || f->lazy;
        for (usize k = f->hidden; k < f->ty->params.size(); ++k) {
            const Var* v = k < f->params.size() ? f->params[k]
                : !f->lazy ? nullptr : f->lazy->params.size() == f->ty->params.size() ? f->lazy->params[k]
                : k - f->hidden < f->lazy->params.size() ? f->lazy->params[k - f->hidden] : nullptr;
            Type* pt = f->ty->params[k];
            Plugin::Param q;
            q.name = v && v->name ? name(v->name) : StringView();
            q.type = type(v ? v->ty : pt->kind == TypeKind::Ref && pt->copy_in ? pt->base : pt);
            usize di = k - f->hidden;
            if (di < f->defaults.size() && f->defaults[di]) q.default_arg = text(f->defaults[di], expr_end(f->defaults[di]));
            d->params.push_back(std::move(q));
        }
        return d;
    }
    Plugin::Decl* var_decl(const Var* v, u32 sym) {
        Plugin::Decl* d = decl(Plugin::Decl::Kind::Variable);
        decls[v] = d;
        d->name = name(sym);
        d->qualified = String(d->name);
        d->pos = pos(v->loc);
        d->type = type(v->ty);
        d->is_constexpr = v->const_agg || v->const_init;
        return d;
    }
};

static void spell_unnamed(String& s) {
    for (usize from = 0;;) {
        usize e, a = Types::unnamed_ns(s, from, e), b = s.find("{anonymous}", from);
        if (b < a) a = b, e = b + 11;
        if (a == String::npos) break;
        if (s.compare(e, 2, "::") == 0) e += 2;
        s.erase(a, e - a);
        from = a;
    }
}
static void spell_unnamed(Plugin::Program& view) {
    for (Unique<Plugin::Decl>& d : view.decl_store) spell_unnamed(d->qualified);
    for (Unique<Plugin::Type>& t : view.type_store) spell_unnamed(t->name), spell_unnamed(t->qualified);
}

Vec<Plugin::Value> ViewMaker::attr_args(const LexResult::PluginAttr& pa, bool& ok) {
    ViewMaker& vm = *this;
    Vec<Plugin::Value> out;
    const Vec<Token>& a = pa.args;
    for (usize k = 0; k < a.size();) {
        usize e = k;
        for (int d = 0; e < a.size(); ++e) {
            if (d == 0 && a[e].kind == Tok::Comma) break;
            d += nesting(a[e].kind);
        }
        Plugin::Value v;
        v.pos = vm.pos(a[k].loc());
        bool strings = true;
        for (usize j = k; j < e; ++j) strings &= a[j].kind == Tok::StrLit;
        if (strings) {
            v.kind = Plugin::Value::Kind::String;
            for (usize j = k; j < e; ++j) v.s += p.lx_.strings[a[j].str];
        } else if (e == k + 1 && (a[k].kind == Tok::KwTrue || a[k].kind == Tok::KwFalse)) {
            v.kind = Plugin::Value::Kind::Bool;
            v.i = a[k].kind == Tok::KwTrue;
        } else {
            if (p.toks_.size() + (e - k) + 1 > p.toks_.capacity()) {
                error(a[k].loc(), "the arguments of plugin attribute `{}::{}` are too large", pa.plugin->name,
                      String(interner().name(pa.name)));
                ok = false;
                return out;
            }
            usize start = p.toks_.size(), resume = p.pos_;
            p.toks_.append(a.begin() + k, a.begin() + e);
            Token end = a[e - 1];
            end.kind = Tok::Eof;
            p.toks_.push_back(end);
            link_brackets(&p.toks_[start], p.toks_.size() - start);
            p.pos_ = start;
            i64 iv = 0;
            Type* ty = nullptr;
            bool flt = false;
            bool got = p.softly([&] {
                Expr* x = p.conditional();
                if (!p.is(Tok::Eof)) return false;
                ty = x->ty;
                if (x->ty && x->ty->is_float()) return flt = true, p.const_eval_float(x, &v.f);
                return p.constant_int(x, &iv);
            });
            p.pos_ = resume;
            p.drop_synthetic(start, e - k + 1);
            if (!got) {
                error(a[k].loc(), "the argument of plugin attribute `{}::{}` is not a constant expression",
                      pa.plugin->name, String(interner().name(pa.name)));
                ok = false;
                return out;
            }
            v.kind = flt ? Plugin::Value::Kind::Float
                : ty && ty->kind == TypeKind::Bool ? Plugin::Value::Kind::Bool : Plugin::Value::Kind::Int;
            v.i = iv;
            v.type = vm.type(ty);
        }
        out.push_back(std::move(v));
        k = e < a.size() ? e + 1 : e;
    }
    return out;
}

void Parser::run_derive() {
    next();
    const LexResult::PluginAttr& pa = lx_.plugin_attrs[next().ival];
    const Plugin::Plugin* pl = pa.plugin;
    String attr_name(interner().name(pa.name));
    bool is_derive = false;
    for (const char* dn : pl->derives) is_derive |= dn && attr_name == dn;
    if (!is_derive && !view_on_ && pa.outer.empty()) return;
    if (is_derive && !pl->derive) {
        error(pa.at, "plugin `{}` has no derive hook for `{}::{}`", pl->name, pl->name, attr_name);
        return;
    }
    Plugin::Program view;
    ViewMaker vm{*this, view, {}, {}, true};
    Type* outer = nullptr;
    auto named = [&](u32 sym) -> Type* {
        if (!outer) return typedef_named(sym);
        Type* t = nullptr;
        for (const auto& [n, nt] : outer->sd->nested)
            if (n == sym) t = nt;
        return t;
    };
    for (u32 c : pa.outer)
        if (outer = named(c); !outer || !outer->sd) break;
    Plugin::Decl* d = nullptr;
    void* entity = nullptr;
    bool deleted = false;
    u32 member = 0;
    auto past_mark = [&](const Func* g) {
        u32 n = ~0u;
        for (SrcLoc l : {g->loc, g->def_loc})
            if (l.line == pa.target_at.line && l.col >= pa.target_at.col) n = min(n, l.col - pa.target_at.col);
        return n;
    };
    Func *fn = nullptr, *only = nullptr;
    u32 overloads = 0;
    auto consider = [&](Func* g) {
        ++overloads, only = g;
        if (past_mark(g) < (fn ? past_mark(fn) : ~0u)) fn = g;
    };
    using K = Plugin::Decl::Kind;
    auto kind = static_cast<K>(pa.kind);
    if (!pa.outer.empty() && (!outer || !outer->sd)) {
    } else if (kind == K::Class || kind == K::Enum) {
        Type* t = named(pa.target);
        if (t && kind == K::Class && t->is_class() && t->sd && t->sd->complete) d = vm.class_decl(t, pa.target_at);
        else if (t && kind == K::Enum && t->is_enum)
            d = outer ? vm.member_enum(t, pa.target_at, pa.target, outer) : vm.enum_decl(t, pa.target_at, pa.target);
        entity = t;
    } else if (outer) {
        for (Func* g : outer->sd->methods)
            if (pa.dtor ? g->method == S_dtor : g->method == pa.target) consider(g);
        if (!fn && overloads == 1) fn = only;
        if (fn) d = vm.func_decl(fn), d->pos = vm.pos(pa.target_at), entity = fn;
        for (const auto& [sym, var] : outer->sd->statics)
            if (sym == pa.target && !d) {
                d = vm.var_decl(var, sym);
                d->qualified = Types::display(outer) + "::" + String(d->name);
                d->is_static = true;
                entity = var;
            }
        for (const Field& f : outer->sd->fields)
            if (f.name == pa.target && !d) {
                d = vm.decl(K::Variable);
                d->name = interner().name(f.name);
                d->qualified = Types::display(outer) + "::" + String(d->name);
                d->pos = vm.pos(pa.target_at);
                d->type = vm.type(f.ty);
                entity = outer, member = f.name;
            }
        if (d && is_derive) d->parent = vm.class_decl(outer, {});
    } else if (const Entry* e = lookup(pa.target)) {
        if (e->kind == EntryKind::Func) {
            for (Func* g = static_cast<Func*>(e->p); g; g = g->next_overload) consider(g);
            if (!fn && overloads == 1) fn = only;
            deleted = deleted_specs_.contains(fn);
            if (fn && !deleted) d = vm.func_decl(fn), entity = fn;
        } else if (e->kind == EntryKind::Var) {
            entity = e->p;
            d = vm.var_decl(static_cast<Var*>(e->p), pa.target);
            d->qualified = ns_prefix(cur_ns_) + String(d->name);
        }
    }
    if (pa.deleted || (!d && (deleted || deleted_fns_.contains(pa.target)))) {
        error(pa.at, "plugin attribute `{}::{}` on `{}`, a deleted function", pl->name, attr_name,
              String(interner().name(pa.target)));
        return;
    }
    if (!d) {
        error(pa.at, "plugin attribute `{}::{}`: the declaration of `{}` was not found", pl->name, attr_name,
              String(interner().name(pa.target)));
        return;
    }
    if (d->pos.loc_line == 0) d->pos = vm.pos(pa.target_at);
    bool ok = true;
    Plugin::Attr attr;
    attr.ns = pl->name;
    attr.name = interner().name(pa.name);
    attr.pos = vm.pos(pa.at);
    attr.args = vm.attr_args(pa, ok);
    if (!ok) return;
    if (view_on_ || member) {
        ViewAttr va{entity, member, attr, {}};
        for (Plugin::Value& v : va.attr.args) {
            const Type* t = nullptr;
            for (const auto& [pt, vt] : vm.types)
                if (vt == v.type && v.type) t = pt;
            va.arg_types.push_back(t);
            v.type = nullptr;
        }
        if (member) field_attrs_[entity][member].push_back(u32(view_attrs_.size()));
        view_attrs_.push_back(std::move(va));
    }
    if (!is_derive) return;
    spell_unnamed(view);
    d->attrs.push_back(attr);
    view.decls.push_back(d);
    vm.link_enums();
    Plugin::Out out;
    out.plugin = pl;
    diag_add_expansion(SrcLoc{pa.at.line, pa.at.col - 1}, pa.at, "derive", pl->name, pa.at);
    pl->derive(Plugin::DeriveIn{*d, d->attrs.back()}, out);
    if (Plugin::report(pl, out.messages, pa.at, "derive")) return;
    Vec<Token> tk;
    Vec<Pair<usize, SrcLoc>> placed;
    Vec<SrcLoc> noted;
    auto same = [](SrcLoc a, SrcLoc b) { return a.line == b.line && a.col == b.col; };
    for (const Plugin::Out::Piece& pc : out.pieces) {
        if (pc.kind == Plugin::Out::Kind::Code) {
            SrcLoc at = pc.pos ? SrcLoc{pc.pos.loc_line, pc.pos.col} : pa.at;
            if (pc.pos && none_of(noted, [&](SrcLoc n) { return same(n, at); })) {
                diag_add_expansion(SrcLoc{at.line, at.col - 1}, at, "derive", pl->name, pa.at);
                noted.push_back(at);
            }
            if (placed.empty() || !same(placed.back().second, at)) placed.push_back({tk.size(), at});
            Vec<Token> part;
            Vec<String> strs;
            lex_plugin_support(pc.text, part, strs);
            u32 base = u32(lx_.strings.size());
            for (String& s : strs) lx_.strings.push_back(std::move(s));
            for (Token x : part) {
                if ((x.kind == Tok::StrLit && !(x.suffix & SufUnterminated)) || x.kind == Tok::PPNumber) x.str += base;
                tk.push_back(x);
            }
        } else if (pc.kind == Plugin::Out::Kind::String) {
            if (placed.empty() || !same(placed.back().second, pa.at)) placed.push_back({tk.size(), pa.at});
            Token x{};
            x.kind = Tok::StrLit;
            x.str = u32(lx_.strings.size());
            lx_.strings.push_back(pc.text);
            tk.push_back(x);
        }
    }
    if (lex_options.plugin_trace) {
        String x;
        for (const Plugin::Out::Piece& pc : out.pieces)
            x += pc.kind == Plugin::Out::Kind::String ? " \"" + pc.text + "\" " : pc.text;
        std::fprintf(stderr, "%s:%u: plugin %s: derive %s on %s -> %s\n", diag_where(pa.at).c_str(), pa.at.col, pl->name,
                     attr_name.c_str(), d->qualified.c_str(), x.c_str());
    }
    if (tk.empty()) return;
    if (lx_.lib_load)
        for (const Token& x : tk)
            if (x.kind == Tok::Ident && library_left_out(lx_.lib_load, x.sym)) demand_records(x.sym);
    for (usize i = 0, p = 0; i < tk.size(); ++i) {
        Token& x = tk[i];
        while (p + 1 < placed.size() && placed[p + 1].first <= i) ++p;
        SrcLoc at = placed.empty() ? pa.at : placed[p].second;
        x.line = at.line;
        x.col = at.col;
        x.line_start = false;
        x.spelling = 0;
    }
    grow_tokens(tk.size() + 1);
    usize start = append_tokens(tk, tk.back()), resume = pos_;
    pos_ = start;
    if (d->is(K::Class)) derive_access_.push_back({start, toks_.size(), static_cast<Type*>(entity)->sd});
    while (!is(Tok::Eof)) top_level();
    pos_ = resume;
}

void Parser::note_decl(u32 sym, EntryKind kind, void* p, SrcLoc loc) {
    if (pos_ < user_start_ || collecting_ || in_support_ || in_runtime() || depth() != 0 || class_body_depth_ != 0 || in_template_code()
        || kind == EntryKind::EnumConst || kind == EntryKind::Template || !p)
        return;
    if (!loc.line && kind == EntryKind::Type)
        for (usize k = pos_; k-- > user_start_ && k + 100000 > pos_;)
            if (toks_[k].kind == Tok::Ident && toks_[k].sym == sym && k > 0
                && (toks_[k - 1].kind == Tok::KwEnum || toks_[k - 1].kind == Tok::KwClass
                    || toks_[k - 1].kind == Tok::KwStruct)) {
                loc = toks_[k].loc();
                break;
            }
    bool internal = decl_internal_;
    for (u32 ns = cur_ns_; ns && !internal; ns = nss_[ns].parent) internal = nss_[ns].sym == 0;
    view_decls_.push_back({kind, internal, sym, cur_ns_, p, loc});
}

usize Parser::note_call(Func* callee, StringView name, Type* object, const Vec<Expr*>& args, SrcLoc loc) {
    if (collecting_ || in_support_ || (fn_ && fn_->runtime) || pos_ < user_start_ || !loc.line || diag_quiet()
        || in_pattern_ || (fn_ && fn_ == trailing_fn_) || in_runtime())
        return ~usize{0};
    bool ns_init = depth() == 0 && class_body_depth_ == 0;
    if (!ns_init && !fn_) return ~usize{0};
    ViewCall c{ns_init ? nullptr : fn_, callee, String(name), object, {}, loc, cur_ns_};
    for (Expr* a : args) c.args.push_back(a ? a->ty : nullptr);
    view_calls_.push_back(std::move(c));
    return view_calls_.size() - 1;
}

Expr* Parser::call_overload_set_noted(const Entry* e, Vec<Expr*>& args, Vec<TArg>* explicit_args, SrcLoc loc) {
    usize r = e && e->kind == EntryKind::Func       ? note_call(static_cast<Func*>(e->p), {}, nullptr, args, loc)
            : e && e->kind == EntryKind::Template ? note_call(nullptr, {}, nullptr, args, loc)
                                                  : ~usize{0};
    return noted_call(r, call_overload_set_impl(e, args, explicit_args, loc));
}
Expr* Parser::user_operator_noted(StringView op, Vec<Expr*> operands, SrcLoc loc, bool exact) {
    usize r = note_operator_call(op, operands, loc);
    return noted_call(r, user_operator_impl(op, std::move(operands), loc, exact));
}
Expr* Parser::method_call_noted(Expr* obj, u32 name, Vec<Expr*>& args, SrcLoc loc, bool user_site) {
    usize r = obj ? note_call(nullptr, interner().name(name), obj->ty, args, loc) : ~usize{0};
    return noted_call(r, method_call_impl(obj, name, args, loc, user_site));
}
Expr* Parser::construct_noted(Type* cls, Expr* obj, Vec<Expr*>& args, SrcLoc loc, InitKind k) {
    usize rec = note_call(nullptr, {}, nullptr, args, loc);
    Expr* e = construct_impl(cls, obj, args, loc, k);
    if (rec >= view_calls_.size()) return e;
    const Expr* c = e;
    while (c && c->kind == ExprKind::Comma) c = c->b;
    if (c && c->kind == ExprKind::Call && c->fn && c->fn->is_ctor && !c->fn->implicit) view_calls_[rec].callee = c->fn;
    else view_calls_[rec].dropped = true;
    return e;
}

usize Parser::note_operator_call(StringView op, const Vec<Expr*>& operands, SrcLoc loc) {
    if ((op == "operator[]" || op == "operator()" || op == "operator=" || op == "operator->") && !operands.empty()
        && operands[0])
        return note_call(nullptr, op, operands[0]->ty, Vec<Expr*>(operands.begin() + 1, operands.end()), loc);
    return note_call(nullptr, op, nullptr, operands, loc);
}

void Parser::note_operator(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    auto lib = [](const Expr* e) {
        if (!e || !e->ty) return false;
        const Type* t = e->ty->kind == TypeKind::Ref ? e->ty->base : e->ty;
        return t->is_string() || t->is_vector();
    };
    if (!lib(l) && !lib(r)) return;
    static const char* const names[] = {"+", "-", "*", "/", "%", "<<", ">>", "&", "|", "^",
                                        "==", "!=", "<", "<=", ">", ">=", "&&", "||"};
    usize k = usize(op) - usize(ExprKind::Add);
    if (op < ExprKind::Add || op > ExprKind::LogOr) return;
    note_call(nullptr, String("operator") + names[k], nullptr, {l, r}, loc);
}

Unique<Plugin::Program> Parser::build_view() {
    using K = Plugin::Decl::Kind;
    auto prog = std::make_unique<Plugin::Program>();
    ViewMaker vm{*this, *prog, {}, {}};
    Plugin::Decl* global = vm.decl(K::Namespace);
    prog->global = global;
    UnorderedMap<u32, Plugin::Decl*> nss{{0, global}};
    auto ns_decl = [&](auto& self, u32 ns) -> Plugin::Decl* {
        if (auto it = nss.find(ns); it != nss.end()) return it->second;
        Plugin::Decl* parent = self(self, nss_[ns].parent);
        Plugin::Decl* d = vm.decl(K::Namespace);
        d->name = nss_[ns].sym ? interner().name(nss_[ns].sym) : StringView();
        d->pos = vm.pos(nss_[ns].loc);
        if (d->name.starts_with('(')) d->name = {};
        d->qualified = ns_prefix(ns);
        if (d->qualified.ends_with("::")) d->qualified.resize(d->qualified.size() - 2);
        d->parent = parent;
        parent->members.push_back(d);
        prog->decls.push_back(d);
        nss[ns] = d;
        return d;
    };
    auto members = [&](auto& self, const Plugin::Decl* d) -> void {
        for (const Plugin::Decl* m : d->members) {
            prog->decls.push_back(m);
            if (m->is(K::Class)) self(self, m);
        }
    };
    auto add = [&](Plugin::Decl* d, Plugin::Decl* parent) {
        d->parent = parent;
        parent->members.push_back(d);
        prog->decls.push_back(d);
        if (d->is(K::Class)) members(members, d);
    };
    for (const ViewDecl& v : view_decls_) {
        if (vm.decls.contains(v.p)) continue;
        Plugin::Decl* parent = ns_decl(ns_decl, v.ns);
        if (v.kind == EntryKind::Type) {
            Type* t = static_cast<Type*>(v.p);
            if (t->is_enum && enum_scope(t)) {
                add(vm.enum_decl(t, v.loc, v.sym), parent);
            } else if (t->is_class() && t->sd && t->sd->name == v.sym && t->sd->complete && !t->sd->tmpl
                       && !t->sd->is_closure && !t->sd->outer) {
                SrcLoc at = vm.name_at(t, v.sym);
                if (!at.line) at = t->sd->body_begin ? toks_[t->sd->body_begin - 1].loc() : v.loc;
                vm.internal = v.internal;
                add(vm.class_decl(t, at), parent);
                vm.internal = false;
            } else {
                Plugin::Decl* d = vm.decl(K::Alias);
                d->name = interner().name(v.sym);
                d->qualified = ns_prefix(v.ns) + String(d->name);
                d->pos = vm.pos(v.loc);
                d->type = vm.type(t);
                add(d, parent);
            }
        } else if (v.kind == EntryKind::Func) {
            Func* f = static_cast<Func*>(v.p);
            if (f->runtime || f->tmpl_inst || !f->loc.line) continue;
            Plugin::Decl* d = vm.func_decl(f);
            d->is_internal = v.internal;
            add(d, parent);
        } else if (v.kind == EntryKind::Var) {
            Var* var = static_cast<Var*>(v.p);
            Plugin::Decl* d = vm.var_decl(var, v.sym);
            d->qualified = ns_prefix(v.ns) + String(d->name);
            d->is_internal = v.internal;
            add(d, parent);
        }
    }
    for (const ViewAttr& a : view_attrs_) {
        auto it = vm.decls.find(a.entity);
        if (it == vm.decls.end()) continue;
        Plugin::Attr attr = a.attr;
        for (usize k = 0; k < attr.args.size() && k < a.arg_types.size(); ++k) attr.args[k].type = vm.type(a.arg_types[k]);
        if (!a.member) it->second->attrs.push_back(std::move(attr));
    }
    vm.link_enums();
    auto home = [&](const ViewCall& c) -> Plugin::Decl* {
        if (!c.in) return ns_decl(ns_decl, c.ns);
        auto it = vm.decls.find(c.in);
        const Func* f = c.in;
        for (; it == vm.decls.end() && f->cls && f->cls->sd && f->cls->sd->is_closure && f->used_from;)
            f = f->used_from, it = vm.decls.find(f);
        if (it != vm.decls.end()) return it->second;
        if (f->runtime || !f->loc.line || !(f->tmpl_inst || (f->cls && f->cls->sd && f->cls->sd->tmpl && !f->cls->sd->is_closure)))
            return nullptr;
        Func* g = const_cast<Func*>(f);
        Plugin::Decl* d = vm.func_decl(g);
        add(d, ns_decl(ns_decl, g->cls && g->cls->sd ? g->cls->sd->ns : g->ns));
        return d;
    };
    Vec<Plugin::Decl*> homes;
    for (const ViewCall& c : view_calls_) homes.push_back(c.dropped ? nullptr : home(c));
    StringView call_line;
    u32 call_line_no = 0;
    for (usize ci = 0; ci < view_calls_.size(); ++ci) {
        const ViewCall& c = view_calls_[ci];
        if (!homes[ci]) continue;
        Plugin::Decl* in = homes[ci];
        Plugin::CallSite cs;
        SrcLoc at = c.loc;
        if (at.line != call_line_no) {
            call_line_no = at.line;
            if (!diag_source_line(at.line, &call_line)) call_line = {};
        }
        if (StringView ln = call_line; at.col && at.col <= ln.size() && ln[at.col - 1] == '(') {
            ln = ln.substr(0, at.col);
            usize j = ln.size() - 1;
            while (j > 0 && ln[j - 1] == ' ') --j;
            usize e = j;
            while (j > 0 && is_ident_char(ln[j - 1])) --j;
            if (j < e && !(ln[j] >= '0' && ln[j] <= '9')) at.col = u32(j + 1);
        }
        cs.pos = vm.pos(at);
        if (c.callee) {
            auto ct = vm.decls.find(c.callee);
            cs.callee = ct != vm.decls.end() ? ct->second : nullptr;
            StringView n = interner().name(c.callee->method ? c.callee->method : c.callee->name);
            cs.name = c.callee->cls ? Types::display(c.callee->cls) + "::" + String(n)
                                    : (n.find("::") == StringView::npos ? ns_prefix(c.callee->ns) : String()) + String(n);
        } else {
            cs.name = c.object ? shown_type(Types::unqual(c.object->kind == TypeKind::Ref ? c.object->base : c.object))
                    + "::" + c.name : c.name;
        }
        if (c.object) cs.args.push_back(vm.type(Types::unqual(c.object)));
        for (Type* t : c.args) cs.args.push_back(vm.type(t));
        in->calls.push_back(std::move(cs));
    }
    auto same_pos = [](const Plugin::CallSite& x, const Plugin::CallSite& y) {
        return x.pos.loc_line == y.pos.loc_line && x.pos.col == y.pos.col;
    };
    for (Unique<Plugin::Decl>& d : prog->decl_store) {
        Vec<Plugin::CallSite>& cs = d->calls;
        stable_sort(cs, [](const Plugin::CallSite& x, const Plugin::CallSite& y) {
            return x.pos.loc_line != y.pos.loc_line ? x.pos.loc_line < y.pos.loc_line : x.pos.col < y.pos.col;
        });
        usize w = 0;
        for (usize k = 0; k < cs.size(); ++k) {
            bool dup = false;
            for (usize j = w; j-- > 0 && same_pos(cs[j], cs[k]);) dup |= cs[j].name == cs[k].name;
            if (dup) continue;
            if (w != k) cs[w] = std::move(cs[k]);
            ++w;
        }
        cs.resize(w);
    }
    for (auto& [t, v] : vm.types)
        if (auto it = vm.decls.find(Types::unqual(const_cast<Type*>(t))); it != vm.decls.end() && !v->decl)
            const_cast<Plugin::Type*>(v)->decl = it->second;
    return prog;
}

}
}
