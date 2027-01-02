// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/front/cuda.h"
#include "front/parser_impl.h"

namespace Ftl {

static bool ptx_writes(const String& text, StringView operand) {
    for (usize at = 0; (at = text.find(operand, at)) != String::npos; at += operand.size()) {
        const usize begin = text.find_last_of(";{}\n", at) + 1;
        const usize end = text.find_first_not_of(" \t", at + operand.size());
        if (end == String::npos || text[end] != ',') continue;
        StringView before = StringView(text).substr(begin, at - begin);
        while (!before.empty() && (before.back() == ' ' || before.back() == '\t')) before.remove_suffix(1);
        const usize space = before.find_last_of(" \t:");
        const StringView name = space == String::npos ? before : before.substr(space + 1);
        const bool no_result = name.starts_with("bar") || name.starts_with("br") || name.starts_with("st");
        if (!name.empty() && std::isalpha(u8(name[0])) && !no_result) return true;
    }
    return false;
}

template <class Operand>
static void make_written_inputs_results(String& text, Vec<Operand>& outs, Vec<Operand>& ins, auto variable_of) {
    const usize results = outs.size();
    Vec<usize> number(results + ins.size());
    for (usize k = 0; k < results; ++k) number[k] = k;
    Vec<Operand> rest;
    Vec<usize> kept;
    for (usize k = results; k < number.size(); ++k) {
        Operand& o = ins[k - results];
        const bool written = ptx_writes(text, "%" + std::to_string(k))
            || (!o.name.empty() && ptx_writes(text, "%[" + o.name + "]"));
        const bool in_register = !o.con.empty() && StringView("rlfd").contains(o.con[0]);
        Expr* v = in_register && written ? variable_of(o.e) : nullptr;
        if (v) number[k] = outs.size(), outs.push_back({"+" + o.con, v, o.name});
        else kept.push_back(k), rest.push_back(o);
    }
    if (outs.size() == results) return;
    for (usize k = 0; k < kept.size(); ++k) number[kept[k]] = outs.size() + k;
    ins = std::move(rest);
    String renumbered;
    for (usize i = 0; i < text.size(); ++i) {
        renumbered += text[i];
        if (text[i] != '%' || i + 1 >= text.size()) continue;
        if (text[i + 1] == '%' || StringView("SRW").contains(text[i + 1])) renumbered += text[++i];
        usize n = 0, from = i + 1;
        while (i + 1 < text.size() && std::isdigit(u8(text[i + 1]))) n = n * 10 + usize(text[++i] - '0');
        if (i >= from) renumbered += n < number.size() ? std::to_string(number[n]) : text.substr(from, i + 1 - from);
    }
    text = std::move(renumbered);
}

Stmt* Parser::device_asm(String& tmpl, Vec<AsmOperand>& outs, Vec<AsmOperand>& ins, SrcLoc loc) {
    if (Cuda::device())
        make_written_inputs_results(tmpl, outs, ins, [&](Expr* e) -> Expr* {
            Var* v = e->kind == ExprKind::Var || folded_var(e) ? e->var : nullptr;
            if (!v || v->global || v->nttp || !v->ty->is_scalar()) return nullptr;
            v->const_init = false;
            return use_var(v, loc);
        });
    if (tmpl.find_first_not_of(" \t\n") == String::npos) {
        auto in_register = [](const AsmOperand& o) { return o.con.find_first_of("mgoVX") == String::npos; };
        if (!Cuda::device() || (outs.empty() && ins.empty())) return nullptr;
        if (!std::ranges::all_of(outs, in_register) || !std::ranges::all_of(ins, in_register)) return nullptr;
    }
    if (!Cuda::device()) {
        if (!fn_ || Cuda::side_of(fn_) != Cuda::DeviceSide) return nullptr;
        for (const AsmOperand& o : outs) {
            const Expr* to = o.e;
            while (to->kind != ExprKind::Var && to->a) to = to->a;
            if (to->kind == ExprKind::Var)
                std::erase_if(uninit_cands_, [&](const UninitCand& c) { return to->var == c.v; });
        }
        return mk_stmt(StmtKind::Block, loc);
    }
    auto is_wide = [](const AsmOperand& o) { return o.con.contains('q'); };
    auto is_narrow = [](const AsmOperand& o) { return o.con.find_first_of("hcq") != String::npos; };
    auto type_of = [&](const AsmOperand& o) -> Type* {
        for (char c : o.con) {
            if (c == 'r') return uint_type;
            if (c == 'l') return ulong_type;
            if (c == 'f') return float_type;
            if (c == 'd') return double_type;
            if (c == 'h' || c == 'c') return uint_type;
            if (c == 'q') return ulong_type;
        }
        Type* t = Types::unqual(o.e->ty);
        if (t->is_float()) return t->kind == TypeKind::Float ? float_type : double_type;
        return t->size > 4 ? ulong_type : uint_type;
    };
    auto as_type = [&](Expr* e, Type* t) {
        e = rvalue(decay(e));
        return cast(e, t);
    };
    Vec<Type*> ps;
    Vec<Expr*> args;
    String kinds, ties, narrow, widen;
    auto res = [](usize k) { return k ? "%{r" + std::to_string(k) + "}" : String("%{0}"); };
    auto local = [](usize k) { return "__h$$_" + std::to_string(k); };
    auto arg = [](usize k) { return "%{" + std::to_string(k) + "}"; };
    auto shrink = [&](usize to) {
        ties += "{ .reg .b32 t; mov.b32 t, " + arg(args.size()) + "; cvt.u16.u32 " + local(to) + ", t; } ";
    };
    auto letter = [&](Type* t) { return t == uint_type ? 'i' : t == ulong_type ? 'l' : t == float_type ? 'f' : 'd'; };
    Vec<int> in_arg;
    Vec<usize> upper(outs.size());
    usize results = outs.size();
    Expr* before = nullptr;
    auto wide_arg = [&](Expr* e, usize to) {
        Var* v = new_temp(int128_type(true), loc);
        Expr* set = assign(var_ref(v, loc), cast(rvalue(e), v->ty));
        before = before ? comma(before, set) : set;
        Expr* high = binary(ExprKind::Shr, var_ref(v, loc), int_lit(64, int_type, loc), loc);
        ps.push_back(ulong_type), args.push_back(cast(var_ref(v, loc), ulong_type));
        ps.push_back(ulong_type), args.push_back(cast(high, ulong_type));
        ties += "mov.b128 " + local(to) + ", {" + arg(args.size() - 1) + ", " + arg(args.size()) + "}; ";
    };
    for (usize k = 0; k < outs.size(); ++k) {
        kinds += letter(type_of(outs[k]));
        if (is_wide(outs[k])) {
            upper[k] = results++;
            narrow += ".reg .b128 " + local(k) + "; ";
            widen += " mov.b128 {" + res(k) + ", " + res(upper[k]) + "}, " + local(k) + ";";
        } else if (is_narrow(outs[k])) {
            narrow += ".reg .b16 " + local(k) + "; ";
            widen += " cvt.u32.u16 " + res(k) + ", " + local(k) + ";";
        }
    }
    kinds += String(results - outs.size(), 'l');
    auto tie = [&](usize out) {
        if (is_narrow(outs[out])) return shrink(out);
        char k = kinds[out];
        const char* move = k == 'i' ? "mov.b32 " : k == 'l' ? "mov.b64 " : k == 'f' ? "mov.f32 " : "mov.f64 ";
        ties += move + res(out) + ", " + arg(args.size()) + "; ";
    };
    for (const AsmOperand& o : ins) {
        bool same = o.con.size() == 1 && o.con[0] >= '0' && o.con[0] <= '9';
        Type* t = type_of(same ? outs[static_cast<usize>(o.con[0] - '0')] : o);
        if (is_wide(same ? outs[static_cast<usize>(o.con[0] - '0')] : o)) {
            usize to = same ? static_cast<usize>(o.con[0] - '0') : outs.size() + static_cast<usize>(&o - ins.data());
            if (!same) narrow += ".reg .b128 " + local(to) + "; ";
            wide_arg(o.e, to), in_arg.push_back(0);
            continue;
        }
        ps.push_back(t), args.push_back(as_type(o.e, t));
        in_arg.push_back(static_cast<int>(args.size()));
        if (same) tie(static_cast<usize>(o.con[0] - '0'));
        else if (usize k = outs.size() + static_cast<usize>(&o - ins.data()); is_narrow(o)) {
            narrow += ".reg .b16 " + local(k) + "; ";
            shrink(k);
        }
    }
    for (usize k = 0; k < outs.size(); ++k)
        if (outs[k].con.contains('+')) {
            Type* t = type_of(outs[k]);
            if (is_wide(outs[k])) {
                wide_arg(outs[k].e, k);
                continue;
            }
            ps.push_back(t), args.push_back(as_type(outs[k].e, t));
            tie(k);
        }
    auto place = [&](usize n, bool plain = false) {
        if (n - outs.size() >= ins.size() && n >= outs.size())
            fatal(loc, "the asm template names operand %zu, which does not exist", n);
        const AsmOperand& o = n < outs.size() ? outs[n] : ins[n - outs.size()];
        if (o.con.size() == 1 && o.con[0] >= '0' && o.con[0] <= '9') n = static_cast<usize>(o.con[0] - '0');
        if (is_narrow(n < outs.size() ? outs[n] : o)) return local(n);
        if (n < outs.size()) return res(n);
        const bool constant = o.con.contains('n') || o.con.contains('i');
        const bool only_constant = o.con.find_first_not_of("ni") == String::npos;
        const char* open = plain || (constant && !only_constant) ? "%{" : constant ? "%{C" : "%{G";
        return open + std::to_string(in_arg[n - outs.size()]) + "}";
    };
    auto digit_at = [&](usize i) { return i < tmpl.size() && tmpl[i] >= '0' && tmpl[i] <= '9'; };
    auto read_number = [&](usize& i) {
        usize n = static_cast<usize>(tmpl[i] - '0');
        while (digit_at(i + 1)) n = n * 10 + static_cast<usize>(tmpl[++i] - '0');
        return n;
    };
    String text = "ptx:" + (narrow.empty() ? String() : "{ " + narrow) + ties;
    for (usize i = 0; i < tmpl.size(); ++i) {
        char c = tmpl[i];
        if (c != '%' || i + 1 >= tmpl.size()) {
            text += c;
            continue;
        }
        char n = tmpl[i + 1];
        const bool form = n == 'S' || n == 'R' || n == 'W';
        if (n == '%') text += '%', ++i;
        else if (digit_at(i + 1)) {
            text += place(read_number(++i));
        } else if (n == '[' || (form && i + 2 < tmpl.size() && tmpl[i + 2] == '[')) {
            if (n != '[') ++i;
            usize e = tmpl.find(']', i);
            StringView name = StringView(tmpl).substr(i + 2, e - i - 2);
            usize v = 0;
            for (; v < outs.size() + ins.size(); ++v)
                if ((v < outs.size() ? outs[v] : ins[v - outs.size()]).name == name) break;
            text += place(v, n != '['), i = e;
            if (n != '[') text.insert(text.rfind('{') + 1, 1, n);
        } else if (form && digit_at(i + 2)) {
            text += place(read_number(i += 2), true);
            text.insert(text.rfind('{') + 1, 1, n);
        } else text += c;
    }
    if (!narrow.empty()) {
        while (!text.empty() && (text.back() == ' ' || text.back() == '\n' || text.back() == '\t')) text.pop_back();
        text += (text.ends_with(';') || text.ends_with('}') ? "" : ";") + widen + " }";
    }
    Type* ret = outs.empty() ? void_type : type_of(outs[0]);
    Func* f = class_id_func("__ftl_device_asm" + std::to_string(static_counter_++), ret, ps);
    f->ptx_label = interner().intern("ptx" + (kinds.size() > 1 ? "." + kinds.substr(1) : String()) + text.substr(3));
    Expr* c = call(f, std::move(args), loc);
    if (outs.empty()) return expr_stmt(before ? comma(before, c) : c, loc);
    Var* first = new_temp(ret, loc);
    Expr* seq = assign(var_ref(first, loc), c);
    if (before) seq = comma(before, seq);
    Vec<Var*> got{first};
    for (usize k = 1; k < results; ++k) {
        Type* t = k < outs.size() ? type_of(outs[k]) : ulong_type;
        Func* r = class_id_func("__ftl_device_res" + std::to_string(static_counter_++), t, {ret});
        r->ptx_label = interner().intern("ptx-res" + std::to_string(k) + ":");
        r->attrs |= FnAttr::Const;
        Var* v = new_temp(t, loc);
        seq = comma(seq, assign(var_ref(v, loc), call(r, {var_ref(first, loc)}, loc)));
        got.push_back(v);
    }
    for (usize k = 0; k < outs.size(); ++k) {
        Expr* v = var_ref(got[k], loc);
        if (is_wide(outs[k])) {
            Type* u = int128_type(true);
            Expr* hi = binary(ExprKind::Shl, cast(var_ref(got[upper[k]], loc), u), int_lit(64, int_type, loc), loc);
            v = binary(ExprKind::BitOr, hi, cast(v, u), loc);
        }
        seq = comma(seq, assign(outs[k].e, cast(v, Types::unqual(outs[k].e->ty))));
    }
    return expr_stmt(cast(seq, void_type), loc);
}

}
