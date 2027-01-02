// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

String Parser::frame_desc(const Func* f, String* with) {
    with->clear();
    TemplateDef* td = f->inst_of;
    if (!td || f->runtime) return frame_name(f);
    if (!td->pattern || td->params.empty() || td->params.size() > 16) return frame_name(f);
    for (const TParamDef& p : td->params)
        if (!p.is_type || p.is_pack || p.is_template) return frame_name(f);
    const auto& pp = td->pattern->params;
    const auto& fp = f->ty->params;
    bool ok = td->pattern->kind == TypeKind::Func && f->ty->kind == TypeKind::Func && fp.size() >= pp.size();
    Vec<TArg> out;
    if (ok) ok = deduce_instance_args(td, f->ty, out);
    for (usize i = 0; ok && i < out.size(); ++i) ok = out[i].ty;
    if (!ok) return frame_name(f);
    String r = f->cls ? Types::display(f->cls) + "::" : String();
    r += interner().name(td->name);
    r += '<';
    for (usize i = 0; i < td->params.size(); ++i) {
        StringView n = interner().name(td->params[i].sym);
        if (i) r += ", ", *with += ", ";
        r += n;
        *with += String(n) + " = " + Types::display(out[i].ty);
    }
    r += '>';
    *with = " with " + *with;
    return r;
}

String Parser::member_ptr_text(const TArg& a) const {
    Type* vt = a.vty ? Types::unqual(a.vty) : nullptr;
    if (a.ty || !vt || !vt->mem_of || !vt->mem_of->is_struct() || a.vph || a.value <= 0) return {};
    String m;
    if (vt->base && vt->base->kind == TypeKind::Func) {
        if (const Func* fn = func_of_id(a.value)) m = interner().name(fn->method ? fn->method : fn->name);
    } else {
        for (const Field& fd : vt->mem_of->sd->fields)
            if (fd.offset + 1 == u64(a.value) && fd.name && !fd.bit_width && m.empty()
                && same_type(Types::unqual(fd.ty), Types::unqual(vt->base)))
                m = interner().name(fd.name);
    }
    return m.empty() ? m : "&" + Types::gxx_display(vt->mem_of) + "::" + m;
}

String Parser::class_value_text(const Var* o, Type* t, u64 off) const {
    t = Types::unqual(t);
    for (const Var::Reloc& rl : o->relocs())
        if (rl.offset == off && rl.target && (t->is_ptr() || t->kind == TypeKind::Ref) && rl.addend >= 0) {
            Type *want = Types::unqual(t->base), *in = Types::unqual(rl.target->ty);
            String path = object_shown_name(rl.target);
            for (u64 at = u64(rl.addend); !(at == 0 && same_type(in, want)) && in->is_struct() && in->sd;) {
                const Field* hit = nullptr;
                for (const Field& fd : in->sd->fields)
                    if (!hit && fd.name && !fd.bit_width && fd.offset <= at && at < fd.offset + fd.ty->size) hit = &fd;
                if (!hit) break;
                path += "." + Types::gxx_display(in) + "::" + String(interner().name(hit->name));
                at -= hit->offset, in = Types::unqual(hit->ty);
            }
            if (t->is_ptr()) return "(& " + path + ")";
            return rl.addend || path.find('.') != String::npos ? path : "((" + Types::gxx_display(t) + ")(& " + path + "))";
        }
    if (t->is_struct() && t->sd) {
        String s = Types::gxx_display(t) + "{", sep;
        for (const Field& fd : t->sd->fields)
            if (!fd.bit_width) s += sep + class_value_text(o, fd.ty, off + fd.offset), sep = ", ";
        return s + "}";
    }
    if (t->kind == TypeKind::Array && t->base->size && t->count >= 0) {
        bool text = t->base->kind == TypeKind::Char && !t->base->alt && t->count > 0;
        String s = text ? "\"" : Types::gxx_display(t) + "{", sep;
        for (i64 i = 0; i < t->count && text; ++i)
            if (u64 k = off + u64(i); k < o->data().size() && o->data()[k]) s += char(o->data()[k]);
        if (text) return s + "\"";
        for (i64 i = 0; i < t->count; ++i) s += sep + class_value_text(o, t->base, off + u64(i) * t->base->size), sep = ", ";
        return s + "}";
    }
    if (t->is_ptr()) return "0";
    TArg a{nullptr, 0};
    a.vty = t;
    if (t->is_float()) {
        Var v{};
        v.ty = t;
        for (u64 k = off; k < off + t->size; ++k) v.data().push_back(k < o->data().size() ? o->data()[k] : u8(0));
        a.set_obj(&v);
        return targ_value_text(a, t, 0, nullptr);
    }
    u64 bits = 0;
    for (u64 k = 0; k < t->size && k < 8; ++k)
        if (off + k < o->data().size()) bits |= u64(o->data()[off + k]) << (8 * k);
    a.value = i64(bits);
    if (t->size < 8 && !t->is_unsigned() && t != Types::bool_type) a.value = i64(bits << (64 - 8 * t->size)) >> (64 - 8 * t->size);
    return targ_value_text(a, t, 0, nullptr);
}

String Parser::object_shown_name(const Var* v) const {
    auto it = vtmpl_names_.find(v);
    return it != vtmpl_names_.end() ? it->second : String(interner().name(v->name));
}

String Parser::targ_value_text(const TArg& a, Type* vt, usize tp, String* type) const {
    bool is_auto = tp && toks_[tp].kind == Tok::KwAuto;
    if (!vt && a.obj() && !a.ref && a.obj()->ty && a.obj()->ty->is_struct()) vt = Types::unqual(a.obj()->ty);
    String ty = is_auto ? "auto" : vt ? Types::gxx_display(vt) : "int", val = std::to_string(a.value);
    auto subobject_text = [&]() -> String {
        if (a.ref || !a.obj() || a.obj()->crelocs().size() != 1 || !a.obj()->crelocs()[0].target) return {};
        const Var::Reloc& rl = a.obj()->crelocs()[0];
        Type* pt = vt && vt->is_ptr() ? vt : a.obj()->ty && a.obj()->ty->is_ptr() ? a.obj()->ty : nullptr;
        if (!pt || rl.addend < 0) return {};
        Type *want = Types::unqual(pt->base), *t = Types::unqual(rl.target->ty);
        if (same_type(t, want)) return {};
        String path = object_shown_name(rl.target);
        u64 off = u64(rl.addend);
        while (t->is_struct() && t->sd) {
            const Field* hit = nullptr;
            for (const Field& fd : t->sd->fields)
                if (fd.name && !fd.bit_width && fd.offset <= off && off < fd.offset + fd.ty->size) {
                    hit = &fd;
                    break;
                }
            if (!hit) return {};
            path += "." + Types::gxx_display(t) + "::" + String(interner().name(hit->name));
            off -= hit->offset, t = Types::unqual(hit->ty);
            if (off == 0 && same_type(t, want)) return "(& " + path + ")";
        }
        return {};
    };
    if (vt && vt->is_enum && !a.vph && !a.obj() && !a.fn()) {
        if (tp && toks_[tp].kind == Tok::Ident && toks_[tp + 1].kind != Tok::ColonColon)
            ty = interner().name(toks_[tp].sym);
        String en = enum_name(vt);
        val.clear();
        if (auto* sc = enum_scope(vt); !en.empty() && sc)
            for (auto& [es, ev] : *sc)
                if (ev == a.value) {
                    usize q = en.rfind("::");
                    String outer = scoped_enum(vt) ? en + "::" : q == String::npos ? "" : en.substr(0, q + 2);
                    val = outer + String(interner().name(es));
                    break;
                }
        if (val.empty()) val = "(" + (en.empty() ? Types::gxx_display(vt) : en) + ")" + std::to_string(a.value);
        Types::gxx_anon(val, "<unnamed>");
    } else if (Type* ft = a.obj() && a.obj()->crelocs().empty() ? Types::unqual(a.obj()->ty) : nullptr;
               ft && (ft->kind == TypeKind::Float || (ft->kind == TypeKind::Double && !ft->alt))
               && a.obj()->cdata().size() >= ft->size) {
        double d;
        bool fl = ft->kind == TypeKind::Float;
        if (fl) {
            float f;
            std::memcpy(&f, a.obj()->cdata().data(), 4);
            d = f;
        } else {
            std::memcpy(&d, a.obj()->cdata().data(), 8);
        }
        u64 bits = 0;
        std::memcpy(&bits, a.obj()->cdata().data(), fl ? 4 : 8);
        val = std::signbit(d) ? "-" : d != d || std::isinf(d) ? "+" : "";
        if (d != d) val += bits >> (fl ? 22 : 51) & 1 ? "QNaN" : "SNaN";
        else if (std::isinf(d)) val += "Inf";
        else if (d == 0) val += "0.0";
        else {
            char buf[48];
            std::snprintf(buf, sizeof buf, "%.*e", fl ? 8 : 16, d);
            String s = buf, mant = s.substr(0, s.find('e')), ex = s.substr(s.find('e') + 1);
            while (mant.size() > 3 && mant.back() == '0' && mant[mant.size() - 2] != '.') mant.pop_back();
            val = mant + "e" + (ex[0] == '-' ? "-" : "+") + std::to_string(std::abs(std::atoi(ex.c_str())));
        }
        val += fl ? "f" : "";
        if (!is_auto) ty = Types::gxx_display(ft);
    } else if (a.obj() && !a.ref && vt && vt->is_class() && vt->sd && vt->sd->complete) {
        val = class_value_text(a.obj(), vt, 0);
    } else if (a.fn()) {
        val = interner().name(a.fn()->name);
    } else if (String sub = subobject_text(); !sub.empty()) {
        val = sub;
    } else if (!a.ref && a.obj() && a.obj()->crelocs().size() == 1 && a.obj()->crelocs()[0].target && !a.obj()->crelocs()[0].addend) {
        val = "(& " + object_shown_name(a.obj()->crelocs()[0].target) + ")";
    } else if (vt && vt->nullp) {
        val = "nullptr";
    } else if (String m = member_ptr_text(a); !m.empty()) {
        val = m;
    } else if (a.vph) {
    } else if (vt == Types::bool_type || (!vt && tp && toks_[tp].kind == Tok::KwBool)) {
        val = a.value ? "true" : "false";
    } else if (vt == Types::char_type) {
        char c = char(a.value), oct[16];
        std::snprintf(oct, sizeof oct, "\\%03o", u32(a.value));
        bool esc = c == '\'' || c == '\\' || c == '"';
        val = c >= ' ' && c <= '~' ? String(esc ? "'\\" : "'") + c + "'" : "'" + String(oct) + "'";
    } else if (vt && vt->is_unsigned()) {
        val = std::to_string(u64(a.value));
    }
    if (type) *type = ty;
    return val;
}

String Parser::pretty_name(const Func* f) const {
    static const char* const written[] = {"", "auto", "decltype(auto)", "auto&", "auto&&"};
    String auto_ret = f ? written[written_auto(f)] : "";
    String plain = Types::pretty_function(f, f && f->cls && f->cls->sd->is_closure ? f->cls->sd->closure_of : nullptr, {}, auto_ret);
#if FTLC_CUDA
    for (usize at = 0; (at = plain.find("std ::", at)) != String::npos;) plain.erase(at + 3, 1);
#endif
    if (!f || !f->lazy || (f->cls && f->cls->sd->is_closure)) return plain;
    const StructDef* csd = f->cls && f->cls->sd->tmpl ? f->cls->sd : nullptr;
    ThinVec<PlainPair<u32, TArg>> binds;
    for (auto& b : f->lazy->bindings)
        if (!csd || none_of(csd->bindings, [&](auto& c) { return c.first == b.first; }))
            binds.push_back(b);
    if (csd) binds.insert(binds.end(), csd->bindings.begin(), csd->bindings.end());
    if (binds.empty()) return plain;
    auto contracts = contracts_.find(f);
    usize r = f->lazy->pos;
    if (contracts != contracts_.end()) {
        usize k = contracts->second.at;
        while (contract_token(k)) k = closer(k + 1) + 1;
        if (k == r) r = contracts->second.at - 1;
    }
    while (r > 0 && toks_[r].kind != Tok::RParen && toks_[r].kind != Tok::Semi && toks_[r].kind != Tok::RBrace) --r;
    if (toks_[r].kind != Tok::RParen) return plain;
    usize o = r;
    for (int d = 0; o > 0; --o) {
        d += toks_[o].kind == Tok::RParen ? 1 : toks_[o].kind == Tok::LParen ? -1 : 0;
        if (!d) break;
    }
    if (o < 2 || toks_[o - 1].kind != Tok::Ident) return plain;
    String un(interner().name(toks_[o - 1].sym));
    if (un.starts_with("operator") || plain.find(un) == String::npos) return plain;
    bool ok = true, dependent = false, odd = false;
    auto angle_open = [&](usize k) {
        for (int d = 0; k > 0; --k) {
            d += toks_[k].kind == Tok::Gt ? 1 : toks_[k].kind == Tok::Lt ? -1 : 0;
            if (!d) break;
        }
        return k;
    };
    auto spell = [&](usize from, usize to) {
        String s;
        bool word = false;
        dependent = odd = false;
        for (usize k = from; k < to; ++k) {
            const Token& t = toks_[k];
            const char* w = nullptr;
            StringView id;
            switch (t.kind) {
                case Tok::Ident:
                    id = interner().name(t.sym);
                    if (any_of(binds, [&](const auto& b) { return b.first == t.sym; })) dependent = true;
                    break;
                case Tok::KwConst: w = "const"; break;
                case Tok::KwInt: w = "int"; break;
                case Tok::KwChar: w = "char"; break;
                case Tok::KwBool: w = "bool"; break;
                case Tok::KwVoid: w = "void"; break;
                case Tok::KwDouble: w = "double"; break;
                case Tok::KwFloat: w = "float"; break;
                case Tok::KwTypename: w = "typename"; break;
                case Tok::ColonColon: s += "::"; break;
                case Tok::Star: s += "*"; break;
                case Tok::Amp: s += "&"; break;
                case Tok::AmpAmp: s += "&&"; break;
                case Tok::Lt: s += "<"; break;
                case Tok::Gt: s += ">"; break;
                case Tok::Comma: s += ", "; break;
                case Tok::Ellipsis: s += " ..."; break;
                default: odd = true; break;
            }
            if (w) id = w;
            if (!id.empty()) s += (word ? " " : "") + String(id);
            word = !id.empty();
        }
        ok = ok && !(odd && dependent);
        return s;
    };
    Vec<String> named;
    auto typedefs = [&](usize from, usize to) {
        for (usize k = from; k < to; ++k) {
            if (toks_[k].kind != Tok::Ident && toks_[k].kind != Tok::ColonColon) continue;
            Override at(const_cast<Parser*>(this)->pos_, k);
            usize e = 0;
            int ns = qual_chain(0, &e);
            const Token& t = toks_[k += e];
            if (k >= to || t.kind != Tok::Ident || toks_[k + 1].kind == Tok::ColonColon) continue;
            if (toks_[k + 1].kind == Tok::Lt) {
                if (usize close = angle_end(k + 1)) k = close - 1;
                continue;
            }
            const Entry* n = ns == qual_none ? lookup(t.sym) : lookup_q(ns, t.sym);
            if (!n || n->kind != EntryKind::Type || n->depth != 0 ) continue;
            Type* ty = static_cast<Type*>(n->p);
            if (class_head_name(ty, t.sym) && !(ty->is_struct() && ty->sd->str_view)) continue;
            String to_type = Types::gxx_display(ty), scope = e ? ns_prefix(n->ns) : String();
            if (n->rt && scope.empty() && e) scope = "std::";
            if (to_type == "std::string") to_type = "std::__cxx11::basic_string<char>";
            else if (to_type == "std::string_view") to_type = "std::basic_string_view<char>";
            String d = scope + String(interner().name(t.sym)) + " = " + to_type;
            if (!std::ranges::contains(named, d)) named.push_back(d);
        }
    };
    String sig = "(";
    Vec<String> typename_binds;
    Vec<Pair<usize, usize>> param_ranges;
    usize np = 0, visible = f->ty->params.size() - f->hidden;
    for (usize k = o + 1; k < r && ok;) {
        usize e = k, eq = 0;
        for (int d = 0; e < r; ++e) {
            Tok t = toks_[e].kind;
            if (!d && t == Tok::Comma) break;
            if (!d && t == Tok::Assign && !eq) eq = e;
            d += opens(t) || t == Tok::Lt ? 1 : closes(t) || t == Tok::Gt ? -1 : 0;
        }
        usize end = eq ? eq : e;
        if (end > k + 1 && toks_[end - 1].kind == Tok::Ident) {
            Tok b = toks_[end - 2].kind;
            if (b != Tok::ColonColon && b != Tok::KwConst && b != Tok::KwTypename) --end;
        }
        String p = spell(k, end);
        param_ranges.push_back({k, end});
        if (!dependent && np < visible) p = Types::gxx_display(f->ty->params[f->hidden + np]);
        if (dependent && np < visible && p.starts_with("typename ") && p.find(' ', 9) == String::npos)
            typename_binds.push_back(p + " = " + Types::gxx_display(f->ty->params[f->hidden + np]));
        if (!dependent && np >= visible) ok = false;
        sig += (np++ ? ", " : "") + p;
        k = e + 1;
    }
    usize s = o - 1;
    while (s > 1 && toks_[s - 1].kind == Tok::ColonColon) {
        s -= toks_[s - 2].kind == Tok::Gt ? s - angle_open(s - 2) : 1;
        if (s > 0 && toks_[s - 1].kind == Tok::Ident) --s;
    }
    bool dtor = s > 0 && toks_[s - 1].kind == Tok::Tilde;
    usize rs = s;
    for (; rs > 1; --rs) {
        Tok t = toks_[rs - 1].kind;
        if (t == Tok::Gt) {
            usize lt = angle_open(rs - 1);
            if (lt == 0 || toks_[lt - 1].kind == Tok::KwTemplate) break;
            rs = lt + 1;
        } else if (t != Tok::Ident && t != Tok::ColonColon && t != Tok::Star && t != Tok::Amp && t != Tok::AmpAmp
                   && t != Tok::KwConst && t != Tok::KwInt && t != Tok::KwChar && t != Tok::KwBool && t != Tok::KwVoid
                   && t != Tok::KwDouble && t != Tok::KwFloat && t != Tok::KwTypename) {
            break;
        }
    }
    String ret = auto_ret.empty() ? spell(rs, s) : auto_ret;
    if (!ok) return plain;
    if (!dependent && !f->is_ctor && !dtor) {
        String fn(interner().name(f->name));
        Types::gxx_anon(fn);
        usize sp = plain.find(fn + "(");
        if (sp == String::npos || sp < 1) return plain;
        usize q = sp;
        for (int d = 0; q > 0; --q) {
            char c = plain[q - 1];
            d += c == '>' ? 1 : c == '<' ? -1 : 0;
            if (c == ' ' && d == 0) break;
        }
        if (q < 2) return plain;
        ret = plain.substr(0, q - 1);
        for (const char* kw : {"static ", "virtual ", "constexpr "})
            if (ret.starts_with(kw)) ret = ret.substr(std::strlen(kw));
        if (ret == "constexpr" || ret == "static" || ret == "virtual") return plain;
    }
    String name(interner().name(f->name));
    String with;
    const TemplateDef* ftd = f->inst_of;
    const TemplateDef* tds[] = {ftd, csd ? csd->tmpl : nullptr};
    auto bind = [&](u32 sym, const TArg& a) {
        with += with.empty() ? "" : "; ";
        Type* vt = a.vty ? Types::unqual(a.vty) : nullptr;
        usize tp = 0;
        for (const TemplateDef* td : tds)
            if (td)
                for (const TParamDef& p : td->params)
                    if (p.sym == sym && p.type_pos) tp = p.type_pos;
        if (!a.ty) {
            String tn;
            for (auto& [s, b] : binds)
                if (tp && toks_[tp].kind == Tok::Ident && s == toks_[tp].sym && b.ty)
                    tn = interner().name(s), vt = vt ? vt : Types::unqual(b.ty);
            String type, val = targ_value_text(a, vt, tp, &type);
            with += (tn.empty() ? type : tn) + " " + String(interner().name(sym)) + " = " + val;
            return;
        }
        if (a.ty->kind == TypeKind::TParam && a.ty->pack && (tp || a.ty->ntv)) {
            String type = tp && toks_[tp].kind == Tok::KwAuto ? "auto" : "int", vals;
            for (const Type* e : a.ty->params) {
                TArg x{nullptr, e->count, e->nt_obj()};
                x.set_tt(e->tmpl), x.vph = e->vph, x.vty = e->base, x.set_fn(e->nt_fn());
                vals += (vals.empty() ? "" : ", ") + targ_value_text(x, x.vty ? Types::unqual(x.vty) : nullptr, tp, &type);
            }
            with += type + " ..." + String(interner().name(sym)) + " = {" + vals + "}";
            return;
        }
        with += String(interner().name(sym)) + " = ";
        if (a.ty->kind == TypeKind::TParam && a.ty->pack) {
            with += "{";
            for (usize i = 0; i < a.ty->params.size(); ++i) with += (i ? ", " : "") + Types::gxx_display(a.ty->params[i]);
            with += "}";
        } else {
            with += Types::gxx_display(a.ty);
        }
    };
    for (auto& [sym, a] : binds) bind(sym, a);
    for (const String& b : typename_binds) with += "; " + b;
    if (auto_ret.empty()) typedefs(rs, s);
    for (auto [from, to] : param_ranges) typedefs(from, to);
    for (const String& b : named) with += "; " + b;
    if (csd) {
        name = name.substr(0, name.find('<')) + "<";
        for (usize i = 0; i < csd->bindings.size(); ++i)
            name += (i ? ", " : "") + String(interner().name(csd->bindings[i].first));
        name += ">::" + String(dtor ? "~" : "") + un;
    } else if (usize lt = name.find('<'); lt != String::npos) {
        name = name.substr(0, lt);
    }
    String pf = Types::pretty_function(f, nullptr, name + sig + ")", ret) + " [with " + with + "]";
    Types::gxx_anon(pf);
    return pf;
}

String Parser::display_canonical(const Type* t) {
    Override sv(alias_ok_, false);
    return Types::display(t);
}

bool Parser::alias_shown_here() const {
    if (!alias_ok_ || !spelled_alias_.ty || pos_ >= toks_.size() || spelled_alias_.from >= toks_.size() || in_runtime())
        return false;
    u32 line = toks_[spelled_alias_.from].line;
    return toks_[pos_].line == line || (pos_ > 0 && toks_[pos_ - 1].line == line);
}

String Parser::display_struct(const Type* t) {
    const StructDef* sd = t->sd;
    if (alias_shown_here()) {
        if (spelled_alias_.ty == t) {
            String a = spelled_alias();
            if (!a.empty() && a != display_canonical(t)) return a;
        }
        return display_struct_text(t);
    }
    if (auto it = shown_structs_.find(sd); it != shown_structs_.end() && it->second.name == sd->name && it->second.ns == sd->ns) {
        if (verify_memos() && display_struct_text(t) != it->second.text) [[unlikely]]
            fatal(peek().loc(), "internal: stale class display memo");
        return it->second.text;
    }
    bool outer_scoped = shown_scoped_;
    shown_scoped_ = false;
    String r = display_struct_text(t);
    if (!shown_scoped_ && sd->complete) shown_structs_[sd] = {r, sd->name, sd->ns};
    shown_scoped_ = shown_scoped_ || outer_scoped || !sd->complete;
    return r;
}

String Parser::display_struct_text(const Type* t) {
    const StructDef* sd = t->sd;
    Type* ut = const_cast<Type*>(t);
    Type* elem;
    i64 lanes;
    if (is_sf(t)) return sf_name(t);
    if (is_i128(ut) && !ut->bitw) return i128_unsigned(ut) ? "__int128 unsigned" : "__int128";
    if (is_cplx(ut)) return (cxx() ? "__complex__ " : "complex ") + Types::display(cplx_part(ut));
    if (sd->complete && (is_gnu_vector(ut) || is_cxx_gvec(ut)) && vec_shape(ut, elem, lanes))
        return "__vector(" + std::to_string(lanes) + ") " + Types::display(elem);
    if (!cxx()) return (sd->is_union ? "union " : "struct ") + String(interner().name(sd->name));
    if (fn_wrapper_types_.contains(const_cast<StructDef*>(sd)))
        return (move_only_wrappers_.contains(const_cast<StructDef*>(sd)) ? "std::move_only_function<" : "std::function<")
            + Types::display(t->base) + ">";
    if (sd->str_view) return "std::string_view";
    if (sd->is_closure) return "(lambda)";
    const TemplateDef* td = sd->tmpl ? sd->tmpl : sd->spec_of;
    StringView n = interner().name(td ? td->name : sd->linkage_name ? sd->linkage_name : sd->name);
    if (!td) {
        usize lt = n.find('<');
        if (lt != StringView::npos) n = n.substr(0, lt);
    }
    String r;
    if (sd->outer && sd->outer->sd) {
        r = Types::display(sd->outer) + "::";
    } else {
        for (u32 ns = sd->ns; ns; ns = nss_[ns].parent) {
            StringView sn = nss_[ns].sym ? interner().name(nss_[ns].sym) : StringView();
            if (nss_[ns].inl && sn.starts_with("__")) continue;
            r = String(sn.empty() || sn.starts_with("(tu") ? "{anonymous}" : sn) + "::" + r;
        }
        if (r.empty() && !n.starts_with("__")) {
            if (td ? td->runtime : !sd->ns && [&] {
                    shown_scoped_ = true;
                    const Entry* e = lookup(sd->name);
                    return e && e->kind == EntryKind::Type && (e->rt || (e->in_std && e->p == t));
                }())
                r = "std::";
        } else if (!r.empty() && !r.starts_with("std::") && !r.starts_with("ftl::") &&
                   (td ? td->runtime : sd->complete && !sd->user_class)) {
            r.insert(0, "std::");
        }
    }
    r += n;
    if (!td) return r;
    const ThinVec<PlainPair<u32, TArg>>& args = sd->tmpl && sd->primary_args.empty() ? sd->bindings : sd->primary_args;
    Vec<String> parts;
    Vec<const TArg*> targs;
    for (auto& [sym, a] : args) {
        if (a.ty && a.ty->kind == TypeKind::TParam && a.ty->pack
            && a.ty->count == Type::unknown_count) {
            usize tp = 0;
            for (const TParamDef& p : td->params) tp = p.sym == sym ? p.type_pos : tp;
            bool uns = tp && toks_[tp].kind == Tok::KwUnsigned;
            for (Type* e : a.ty->params)
                parts.push_back(!e->ntv ? Types::display(e)
                                : uns   ? std::to_string(u64(e->count))
                                        : std::to_string(e->count)),
                    targs.push_back(nullptr);
            continue;
        }
        if (a.ty) parts.push_back(Types::display(a.ty));
        else if (a.tt()) parts.push_back(String(interner().name(a.tt()->name)));
        else {
            usize tp = 0;
            for (const TParamDef& p : td->params) tp = p.sym == sym ? p.type_pos : tp;
            parts.push_back(targ_value_text(a, a.vty ? Types::unqual(a.vty) : nullptr, tp, nullptr));
        }
        targs.push_back(&a);
    }
    if (td->runtime) {
        auto is_default = [&](usize i) {
            const TArg* a = targs[i];
            if (!a || !a->ty) return false;
            if (a->ty->kind == TypeKind::Void) return i > 0;
            if (a->ty->kind != TypeKind::Struct || !a->ty->sd->tmpl || !a->ty->sd->tmpl->runtime) return false;
            StringView dn = interner().name(a->ty->sd->tmpl->name);
            return i > 0
                && (dn == "less" || dn == "hash" || dn == "equal_to" || dn == "allocator" || dn == "char_traits"
                    || dn == "default_delete");
        };
        while (parts.size() > 1 && is_default(parts.size() - 1)) parts.pop_back(), targs.pop_back();
        static constexpr Pair<StringView, const char*> iters[] = {{"__ftl_deque_iter", "std::deque<"},
            {"__ftl_list_iter", "std::list<"}, {"__ftl_flist_iter", "std::forward_list<"},
            {"__ftl_umap_iter", "std::unordered_map<"}};
        for (auto [internal, shown] : iters)
            if (n == internal && parts.size() >= 2) {
                bool map = shown[5] == 'u';
                return shown + parts[0] + (map ? ", " + parts[1] : String()) + ">::"
                    + (parts.back() == "true" ? "const_iterator" : "iterator");
            }
        if (n == "__ftl_contig_iter" && parts.size() == 1 && targs[0] && targs[0]->ty)
            return contig_iter_name(Types::display(Types::unqual(targs[0]->ty)),
                                    Types::obj_cv(targs[0]->ty) & Type::cv_const);
        if (n == "__ftl_vec_members" && parts.size() == 1) return "std::vector<" + parts[0] + ">";
        if (n == "__ftl_str_members" && parts.size() == 1 && parts[0] == "char") return "std::string";
    }
    r += '<';
    for (usize i = 0; i < parts.size(); ++i) r += (i ? ", " : "") + parts[i];
    return r + '>';
}

}
