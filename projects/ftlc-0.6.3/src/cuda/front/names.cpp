// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/front/cuda.h"
#include "front/parser_impl.h"

namespace Ftl {

String Parser::mangle_function(Func* f, bool types) {
    if (interner().name(f->name) == "main") return "4main";
    String scope = f->cls ? mangle_plain(f->cls) : mangle_scope(f->ns);
    if (f->cls && scope.starts_with('N')) scope = scope.substr(1, scope.size() - 2);
    TemplateDef* td = f->inst_of;
    auto given = Cuda::instance_args.find(f);
    if (td && given == Cuda::instance_args.end()) return "?";
    String n(interner().name(td ? td->name : f->cls && f->method ? f->method : f->name));
    n = n.substr(0, n.find('<'));
    if (usize c = n.rfind("::"); c != String::npos) n = n.substr(c + 2);
    if (n.starts_with("operator")) return "?";
    n = std::to_string(n.size()) + n;
    const Type* sig = f->ty;
    usize first = f->hidden;
    if (td) {
        n += "I";
        for (const TArg& a : given->second) n += mangle_targ(a);
        n += "E";
        if (types && (!(sig = open_signature(td)) || sig->kind != TypeKind::Func)) return "?";
        first = 0;
    }
    String r = scope.empty() ? n : String(f->const_method ? "NK" : "N") + scope + n + "E";
    if (!types) return r;
    if (td) r += mangle_plain(sig->base);
    for (usize i = first; i < sig->params.size(); ++i) {
        Type* p = sig->params[i];
        while (p->kind == TypeKind::Ref && p->copy_in) p = p->base;
        if (p->kind == TypeKind::TParam && p->pack) r += "Dp";
        r += mangle_plain(p->cv ? p->unq : p);
    }
    return r + (sig->variadic ? "z" : first >= sig->params.size() ? "v" : "");
}

Type* Parser::open_signature(TemplateDef* td) {
    auto [it, fresh] = Cuda::patterns.try_emplace(td, nullptr);
    if (!fresh) return it->second;
    auto* own = arena().make<TemplateDef>(static_cast<const TemplateDecl&>(*td));
    own->pattern = nullptr;
    bool sv_mode = std::exchange(tree_mode_, true), sv_lossy = std::exchange(tree_lossy_, false);
    bool ok = softly([&] { return build_pattern(own), true; });
    ok &= !tree_lossy_;
    tree_mode_ = sv_mode, tree_lossy_ = sv_lossy;
    return Cuda::patterns[td] = ok ? own->pattern : nullptr;
}

String Parser::mangle_closure(Type* t) {
    StructDef* sd = t->sd;
    Func* f = sd->closure_of;
    auto of = [&](StructDef* c) {
        String r;
        if (auto g = generic_lambdas_.find(c); g != generic_lambdas_.end()) {
            TemplateDef* open = nullptr;
            if (!softly([&] { return (open = lambda_sig_of(g->second)) != nullptr; })) return String("T_");
            for (Type* p : open->pattern->params) {
                if (p->kind == TypeKind::TParam && p->pack) r += "Dp";
                r += mangle_plain(p->cv ? p->unq : p);
            }
            return open->pattern->params.empty() ? "v" : r;
        }
        for (Func* m : c->methods)
            if (interner().name(m->method) == "operator()") {
                for (usize i = m->hidden; i < m->ty->params.size(); ++i) r += mangle_plain(m->ty->params[i]);
                return r + (m->hidden >= m->ty->params.size() ? "v" : "");
            }
        return String("T_");
    };
    if (!f) return "?";
    String sig = of(sd);
    usize k = 0;
    for (StructDef* c : Cuda::closures[f]) {
        if (c == sd || c->name == sd->name) break;
        k += of(c) == sig;
    }
    String in = mangle_function(f);
    return in.contains('?') ? "?" : "Z" + in + "EUl" + sig + "E" + (k ? std::to_string(k - 1) : "") + "_";
}

static bool symbol_ok(StringView n) { return std::ranges::all_of(n, is_ident_char); }

String Parser::cuda_symbol(Func* f) {
    if (f->extern_c) return String(interner().name(f->name));
    String plain = mangle_function(f);
    if (f->inst_of && plain.contains('?')) plain = mangle_function(f, false);
    if (plain.contains('?')) return {};
    ItaniumSubst s{plain, {}, false};
    usize i = 0;
    usize e = plain[0] == 'N' ? s.skip(0) : s.name_end(0);
    if (!s.bad && plain[0] != 'N' && e < plain.size() && plain[e] == 'I') e = s.skip_args(e);
    String r = s.bad ? String() : s.name(i, e, true);
    while (!s.bad && i < plain.size()) r += s.type(i);
    return s.bad || !symbol_ok(r) ? String() : "_Z" + r;
}

String Parser::cuda_symbol(const Var* v, Func* in, u32 name) {
    String n(interner().name(name ? name : v->name));
    if (usize c = n.rfind("::"); c != String::npos) n = n.substr(c + 2);
    n = std::to_string(n.size()) + n;
    String plain = in ? mangle_function(in) : mangle_scope(cur_ns_);
    if (plain.contains('?')) return {};
    if (!in) return symbol_ok(plain) ? "_ZN" + plain + n + "E" : String();
    plain = "Z" + plain + "E" + n;
    ItaniumSubst s{plain, {}, false};
    usize i = 0;
    String r = s.type(i);
    return s.bad || i != plain.size() || !symbol_ok(r) ? String() : "_Z" + r;
}

StringView Parser::cuda_name(const Var* v) {
    auto it = Cuda::variable_symbols.find(v);
    if (it != Cuda::variable_symbols.end() && !it->second.empty()) return it->second;
    return interner().name(v->name);
}

void Parser::template_key_to(const TemplateDef* t, String& k) {
    k += "tt:";
    if (Cuda::on() && t->owner) type_key_to(t->owner, k), k += "::";
    else if (Cuda::on()) k += ns_prefix(t->ns);
    k += interner().name(t->name);
    append_key_id(k, t);
}

Func* Parser::member_function(const TArg& a) {
    if (!Cuda::on() || !a.vty || a.vph) return nullptr;
    if (!a.vty->is_ptr() || !a.vty->mem_of || a.vty->base->kind != TypeKind::Func) return nullptr;
    Func* f = func_of_id(a.value);
    return f && f->cls ? f : nullptr;
}

void Parser::member_key_to(const Func* f, String& k) {
    k += interner().name(f->method);
    if (auto it = Cuda::instance_args.find(f); it != Cuda::instance_args.end()) {
        k += '<';
        targs_key_to(it->second, k);
        k += '>';
    }
    append_key_id(k, f);
}

void Parser::functions_key_to(Type* t, usize at, Vec<u8>& data, String& k) {
    if (t->kind == TypeKind::Array)
        for (i64 i = 0; i < t->count; ++i)
            functions_key_to(t->base, at + static_cast<usize>(i * t->base->size), data, k);
    else if (t->is_class()) {
        for (const BaseSpec& b : t->sd->bases) functions_key_to(b.ty, at + b.offset, data, k);
        for (const Field& f : t->sd->fields) functions_key_to(f.ty, at + f.offset, data, k);
    } else if (i64 id = 0; t->is_ptr() && t->base->kind == TypeKind::Func && at + sizeof id <= data.size()) {
        std::memcpy(&id, &data[at], sizeof id);
        Func* f = func_of_id(id);
        if (!f) return;
        std::memset(&data[at], 0, sizeof id);
        TArg a;
        a.set_fn(f);
        targ_key_rare(a, k);
        append_key_id(k, f);
        k += std::to_string(at) + ",";
    }
}

String Parser::cuda_lambda_id(SrcLoc loc) {
    String where = diag_where(loc) + ":" + std::to_string(loc.col);
    const usize end = where.find(':');
    if (const Cuda::EmbeddedFile* f = Cuda::embedded_file(StringView(where).substr(0, end)))
        where.replace(0, end, f->name);
    if (fn_) where += ":" + String(interner().name(fn_->name));
    char id[40];
    std::snprintf(id, sizeof id, "%llx", static_cast<unsigned long long>(fnv1a(where)));
    String s = id;
    if (int k = cuda_lambdas_[s]++) s += "_" + std::to_string(k);
    ++lambda_counter_;
    return s;
}

i64 Parser::program_number(Func* f) {
    const u64 hash = fnv1a(Cuda::own_names + std::to_string(func_by_id_.size()));
    i64 number = i64(1) << 30 | i64(hash >> 34);
    while (func_of_number_.contains(number)) ++number;
    func_of_number_[number] = f;
    return number;
}

}
