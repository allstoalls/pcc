// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if FTLC_CUDA

#include "cuda/front/cuda.h"
#endif
#include "front/parser_impl.h"

namespace Ftl {

Stmt* Parser::mk_stmt(StmtKind k, SrcLoc loc) {
    static const Stmt blank{};
    Stmt* s = static_cast<Stmt*>(ast_alloc(sizeof(Stmt), alignof(Stmt)));
    std::memcpy(static_cast<void*>(s), static_cast<const void*>(&blank), sizeof(Stmt));
    s->kind = k;
    if (Stmt::has_list(k)) s->items = nullptr;
    else if (k == StmtKind::For) s->step = nullptr;
    s->loc = loc;
    return s;
}

Stmt* Parser::expr_stmt(Expr* e, SrcLoc loc) {
    Stmt* s = mk_stmt(StmtKind::Expr, loc);
    s->expr = e ? e : int_lit(0, int_type, loc);
    return s;
}

Expr* Parser::with_temps(usize mark, Expr* e) {
    Expr* t = flush_temps(mark);
    return t ? comma(cast(e, void_type), t) : e;
}

[[gnu::noinline]] static void empty_case_range(SrcLoc loc) {
    Diagnostic g;
    g.loc = loc;
    g.severity = DiagSeverity::Warning;
    g.message = "empty range specified";
    diag_report(std::move(g));
}
static void ascii_lower(String& s) {
    for (char& c : s) c = char(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c);
}
namespace {

Stmt* Parser::asm_bit_idiom(const String& t, const Vec<AsmOperand>& outs, const Vec<AsmOperand>& ins,
                            const Vec<String>& clobbers, SrcLoc loc) {
    for (const String& c : clobbers)
        if (c != "cc") return nullptr;
    Vec<StringView> w;
    for (usize k = 0; k < t.size();) {
        usize e = t.find_first_of(" ,", k);
        if (e == String::npos) e = t.size();
        if (e > k) w.push_back(StringView(t).substr(k, e - k));
        k = e + 1;
    }
    auto is_out = [&](const AsmOperand* o) { return o >= outs.data() && o < outs.data() + outs.size(); };
    auto operand = [&](StringView x) -> const AsmOperand* {
        const AsmOperand* o = nullptr;
        if (x.size() > 3 && x.starts_with("%[") && x.back() == ']') {
            StringView n = x.substr(2, x.size() - 3);
            for (const Vec<AsmOperand>* v : {&outs, &ins})
                for (const AsmOperand& a : *v) {
                    String lower = a.name;
                    ascii_lower(lower);
                    if (!o && lower == n) o = &a;
                }
        } else if (x.size() == 2 && x[0] == '%' && x[1] >= '0' && x[1] <= '9') {
            usize k = usize(x[1] - '0');
            o = k < outs.size() ? &outs[k] : k - outs.size() < ins.size() ? &ins[k - outs.size()] : nullptr;
        }
        if (!o) return nullptr;
        String c;
        for (char ch : o->con)
            if (ch != '=' && ch != '+' && ch != '&') c += ch;
        Type* ty = o->e->ty;
        if (c != "r" || !ty->is_integer() || (ty->size != 4 && ty->size != 8) || ty->atomic
            || (is_out(o) && (!(o->e->is_lvalue() && is_simple_lvalue(o->e)) || o->e->bit_width)))
            return nullptr;
        return o;
    };
    auto reads = [&](const AsmOperand* o) { return !is_out(o) || o->con.contains('+'); };
    Expr* seq = nullptr;
    auto value = [&](const AsmOperand* o, Type* ty) {
        Var* v = new_temp(ty, loc);
        seq = comma(seq, assign(var_ref(v, loc), cast(o->e, ty)));
        return v;
    };
    auto done = [&] { return expr_stmt(cast(seq, void_type), loc); };
    if (w.size() == 4 && (w[0] == "shrx" || w[0] == "shlx" || w[0] == "sarx" || w[0] == "shrxq" || w[0] == "shlxq"
                          || w[0] == "sarxq" || w[0] == "shrxl" || w[0] == "shlxl" || w[0] == "sarxl")) {
        const AsmOperand *cnt = operand(w[1]), *src = operand(w[2]), *dst = operand(w[3]);
        if (!cnt || !src || !dst || !is_out(dst) || !reads(cnt) || !reads(src)) return nullptr;
        bool wide = dst->e->ty->size == 8;
        bool sar = w[0].starts_with("sar");
        Type* ty = sar ? (wide ? long_type : int_type) : (wide ? ulong_type : uint_type);
        Var* c = value(cnt, ty);
        Var* x = value(src, ty);
        Expr* n = bin(ExprKind::BitAnd, ty, var_ref(c, loc), int_lit(wide ? 63 : 31, ty, loc));
        Expr* r = bin(w[0].starts_with("shl") ? ExprKind::Shl : ExprKind::Shr, ty, var_ref(x, loc), n);
        seq = comma(seq, assign(dst->e, cast(r, dst->e->ty)));
        return done();
    }
    if (w.size() == 6 && (w[0] == "bts" || w[0] == "btr" || w[0] == "btsq" || w[0] == "btrq") && w[3] == "sbb"
        && ((w[0][2] == 's' && w[4] == "$-1") || (w[0][2] == 'r' && w[4] == "$0"))) {
        const AsmOperand *bit = operand(w[1]), *word = operand(w[2]), *count = operand(w[5]);
        if (!bit || !word || !count || !is_out(word) || !is_out(count) || !reads(word) || !reads(count)
            || !reads(bit) || word == count)
            return nullptr;
        bool wide = word->e->ty->size == 8;
        Type* ty = wide ? ulong_type : uint_type;
        Type* cty = count->e->ty->size == 8 ? ulong_type : uint_type;
        Var* b = value(bit, ty);
        Var* x = value(word, ty);
        Var* k = value(count, cty);
        Expr* n = bin(ExprKind::BitAnd, ty, var_ref(b, loc), int_lit(wide ? 63 : 31, ty, loc));
        Var* old = new_temp(cty, loc);
        seq = comma(seq, assign(var_ref(old, loc),
                                cast(bin(ExprKind::BitAnd, ty, bin(ExprKind::Shr, ty, var_ref(x, loc), n),
                                         int_lit(1, ty, loc)),
                                     cty)));
        Expr* mask = bin(ExprKind::Shl, ty, int_lit(1, ty, loc), bin(ExprKind::BitAnd, ty, var_ref(b, loc),
                                                                      int_lit(wide ? 63 : 31, ty, loc)));
        bool set = w[0][2] == 's';
        Expr* nw = set ? bin(ExprKind::BitOr, ty, var_ref(x, loc), mask)
                       : bin(ExprKind::BitAnd, ty, var_ref(x, loc), bin(ExprKind::BitXor, ty, mask, int_lit(-1, ty, loc)));
        Expr* nc = set ? bin(ExprKind::Sub, cty, bin(ExprKind::Add, cty, var_ref(k, loc), int_lit(1, cty, loc)),
                             var_ref(old, loc))
                       : bin(ExprKind::Sub, cty, var_ref(k, loc), var_ref(old, loc));
        seq = comma(seq, assign(word->e, cast(nw, word->e->ty)));
        seq = comma(seq, assign(count->e, cast(nc, count->e->ty)));
        return done();
    }
    if (w.size() == 3) {
        StringView m = w[0];
        int width = 0;
        auto alu = [](StringView s) { return s == "and" || s == "or" || s == "xor" || s == "add" || s == "sub"; };
        if (!alu(m) && m.size() > 2 && (m.back() == 'l' || m.back() == 'q') && alu(m.substr(0, m.size() - 1)))
            width = m.back() == 'l' ? 4 : 8, m = m.substr(0, m.size() - 1);
        if (!alu(m)) return nullptr;
        ExprKind kind = m == "and" ? ExprKind::BitAnd : m == "or" ? ExprKind::BitOr : m == "xor" ? ExprKind::BitXor
                      : m == "add" ? ExprKind::Add : ExprKind::Sub;
        Vec<const AsmOperand*> plain;
        auto unmod = [&](StringView x) -> const AsmOperand* {
            if (x.size() > 2 && x[0] == '%' && (x[1] == 'k' || x[1] == 'q') && (x[2] == '[' || (x[2] >= '0' && x[2] <= '9'))) {
                int mw = x[1] == 'k' ? 4 : 8;
                if (width && width != mw) return nullptr;
                width = mw;
                return operand("%" + String(x.substr(2)));
            }
            const AsmOperand* o = operand(x);
            if (o) plain.push_back(o);
            return o;
        };
        const AsmOperand* dst = unmod(w[2]);
        if (!dst || !is_out(dst) || !reads(dst)) return nullptr;
        const AsmOperand* src = nullptr;
        i64 imm = 0;
        if (w[1].starts_with("$")) {
            String n(w[1].substr(1));
            char* end = nullptr;
            imm = std::strtoll(n.c_str(), &end, 0);
            if (n.empty() || *end || imm < INT32_MIN || imm > INT32_MAX) return nullptr;
        } else {
            src = unmod(w[1]);
            if (!src || !reads(src) || src == dst) return nullptr;
        }
        if (!width) width = int(dst->e->ty->size);
        for (const AsmOperand* o : plain)
            if (o->e->ty->size != u32(width)) return nullptr;
        if (u32(width) > dst->e->ty->size) return nullptr;
        auto cond = [&](const AsmOperand& o, bool& neg) -> StringView {
            StringView c = o.con;
            while (c.starts_with("=")) c.remove_prefix(1);
            if (!c.starts_with("@cc") || !o.e->is_lvalue() || !o.e->ty->is_integer() || o.e->bit_width) return {};
            c.remove_prefix(3);
            neg = c.size() > 1 && c[0] == 'n';
            if (neg) c.remove_prefix(1);
            if (c == "e" || c == "c") c = c == "e" ? "z" : "b";
            if (c == "ae" || c == "a" || c == "ge" || c == "g")
                neg = !neg, c = c == "ae" ? "b" : c == "a" ? "be" : c == "ge" ? "l" : "le";
            bool ok = c == "z" || c == "s" || c == "b"
                || (kind != ExprKind::Add && (c == "be" || c == "l" || c == "le"));
            return ok ? c : StringView{};
        };
        for (const AsmOperand& o : outs) {
            bool neg = false;
            if (&o != dst && cond(o, neg).empty()) return nullptr;
        }
        for (const AsmOperand& o : ins)
            if (&o != src) return nullptr;
        Type* ty = width == 8 ? ulong_type : uint_type;
        Type* sty = width == 8 ? long_type : int_type;
        Vec<Expr*> lv;
        for (const AsmOperand& o : outs) {
            lv.push_back(o.e);
            if (o.e->kind != ExprKind::Var) seq = comma(seq, pin_address(lv.back(), loc));
        }
        auto out_lv = [&](const AsmOperand& o) { return lv[&o - outs.data()]; };
        Var* a = new_temp(ty, loc);
        seq = comma(seq, assign(var_ref(a, loc), cast(out_lv(*dst), ty)));
        Var* bv = src ? value(src, ty) : nullptr;
        auto b = [&] { return bv ? var_ref(bv, loc) : int_lit(imm, ty, loc); };
        Var* r = new_temp(ty, loc);
        seq = comma(seq, assign(var_ref(r, loc), bin(kind, ty, var_ref(a, loc), b())));
        for (const AsmOperand& o : outs) {
            bool neg = false;
            StringView c = &o == dst ? StringView{} : cond(o, neg);
            if (c.empty()) continue;
            bool sign = c == "s" || c == "l" || c == "le";
            ExprKind k = c == "z" ? ExprKind::Eq : c == "be" || c == "le" ? ExprKind::Le : ExprKind::Lt;
            if (neg) k = k == ExprKind::Eq ? ExprKind::Ne : k == ExprKind::Le ? ExprKind::Gt : ExprKind::Ge;
            Expr* x = var_ref(r, loc);
            Expr* y = int_lit(0, ty, loc);
            if (kind == ExprKind::Sub && c != "z" && c != "s") x = var_ref(a, loc), y = b();
            if (kind == ExprKind::Add && c == "b") y = var_ref(a, loc);
            if (sign) x = cast(x, sty), y = cast(y, sty);
            seq = comma(seq, assign(out_lv(o), cast(bin(k, cmp_type(), x, y), o.e->ty)));
        }
        seq = comma(seq, assign(out_lv(*dst), cast(var_ref(r, loc), dst->e->ty)));
        return done();
    }
    return nullptr;
}

Stmt* Parser::not_constant(Stmt* s, SrcLoc loc) {
    Expr* mark = mk(ExprKind::Syscall, long_type, loc);
    mark->ival = asm_imm(AsmOp::AsmStmt);
    if (s->kind == StmtKind::Expr) {
        s->expr = cast(comma(mark, s->expr), void_type);
        return s;
    }
    Stmt* b = block_of({expr_stmt(cast(mark, void_type), loc)}, loc);
    if (s->kind != StmtKind::Empty) b->list().push_back(s);
    return b;
}

#if defined(FTL_ARCH_A64)
#include "arch/a64/parse_system.h"
#endif

Stmt* Parser::asm_impossible_stmt(SrcLoc loc) {
    Expr* e = mk(ExprKind::Syscall, long_type, loc);
    u64 at = u64(loc.line) << 24 | min<u32>(loc.col, 0xffffff);
    e->ival = asm_imm(AsmOp::AsmImpossible, i64(at));
    return expr_stmt(cast(e, void_type), loc);
}

Stmt* Parser::asm_stmt(SrcLoc loc) {
    expect(Tok::LParen);
    String tmpl;
    while (is(Tok::StrLit)) tmpl += lx_.strings[next().str];
    using Operand = AsmOperand;
    Vec<Operand> outs, ins;
    Vec<String> clobbers;
    Vec<u32> labels;
    int section = 0;
    auto operands = [&](Vec<Operand>& v) {
        while (is(Tok::StrLit) || is(Tok::LBrack)) {
            String name;
            if (accept(Tok::LBrack)) {
                name = interner().name(expect(Tok::Ident).sym);
                expect(Tok::RBrack);
            }
            String con = lx_.strings[expect(Tok::StrLit).str];
            expect(Tok::LParen);
            Expr* e = expression();
            expect(Tok::RParen);
            v.push_back({con, e, name});
#if FTLC_CUDA
            if (Cuda::on() && is(Tok::StrLit)) continue;
#endif
            if (!accept(Tok::Comma)) break;
            if (!is(Tok::StrLit) && !is(Tok::LBrack)) fatal(peek().loc(), "expected an asm operand after ','");
        }
    };
    while (!is(Tok::RParen)) {
        if (accept(Tok::ColonColon)) section += 2;
        else if (accept(Tok::Colon)) section += 1;
        else fatal(peek().loc(), "expected ':' or ')' in asm statement");
        if (section == 1) operands(outs);
        if (section == 2) operands(ins);
        if (section == 3)
            while (is(Tok::StrLit)) {
                clobbers.push_back(lx_.strings[next().str]);
                if (!accept(Tok::Comma)) break;
            }
        if (section >= 4)
            while (is(Tok::Ident)) {
                SrcLoc at = peek().loc();
                labels.push_back(label_sym(next().sym));
                body_label_uses_.push_back({labels.back(), at});
                if (!accept(Tok::Comma)) break;
            }
    }
    expect(Tok::RParen);
    expect(Tok::Semi);
    for (Operand& o : ins)
        for (usize b; (b = o.con.find('[')) != String::npos;) {
            usize e = o.con.find(']', b), k = 0;
            String name = e == String::npos ? String() : o.con.substr(b + 1, e - b - 1);
            while (k < outs.size() && outs[k].name != name) ++k;
            if (name.empty() || k == outs.size()) fatal(loc, "undefined named operand '{}'", name);
            o.con.replace(b, e - b + 1, std::to_string(k));
        }
    for (const Operand& o : ins)
        if (o.con.size() == 1 && o.con[0] >= '0' && o.con[0] <= '9' && usize(o.con[0] - '0') >= outs.size())
            fatal(loc, "matching constraint references invalid operand number");
    for (const Vec<Operand>* v : {&outs, &ins})
        for (const Operand& o : *v)
            if (o.e->kind == ExprKind::Member && o.e->bit_width && o.con.find_first_of("moV") != String::npos
                && o.con.find_first_not_of("=+&%,? moVin") == String::npos)
                fatal(o.e->loc, "cannot take the address of a bit-field");
    for (Operand& o : outs)
        if (cxx() && !o.e->is_lvalue() && designates_lvalue(o.e)) o.e = deref(addr_of(o.e), o.e->loc);
#if FTLC_CUDA
    if (Cuda::on() && !in_runtime()) [[unlikely]]
        if (Stmt* s = device_asm(tmpl, outs, ins, loc)) return s;
#endif
    String t;
    for (usize i = 0; i < tmpl.size(); ++i) {
        char ch = tmpl[i];
        if (ch == '#') {
            while (i + 1 < tmpl.size() && tmpl[i + 1] != '\n') ++i;
            continue;
        }
        if (ch == '/' && i + 1 < tmpl.size() && tmpl[i + 1] == '*') {
            usize e = tmpl.find("*/", i + 2);
            i = e == String::npos ? tmpl.size() : e + 1;
            if (!t.empty() && t.back() != ' ') t += ' ';
            continue;
        }
        bool sep = ch == ' ' || ch == '\t' || ch == '\n' || ch == ';';
        if (sep) {
            if (!t.empty() && t.back() != ' ' && t.back() != ',') t += ' ';
        } else {
            t += ch;
        }
    }
    while (!t.empty() && t.back() == ' ') t.pop_back();
    ascii_lower(t);
    bool known = target_is_x64 || t.empty();
    if constexpr (arch_info.arch == Arch::A64)
        if (Stmt* s = a64_system_asm(t, outs, ins, loc)) return s;
    if constexpr (arch_info.arch == Arch::A64)
        for (auto [a64, x64] : {Pair<StringView, StringView>{"brk", "ud2"}, {".inst 0xd4200000", "ud2"}, {"nop", "nop"},
                                {"yield", "pause"}, {"isb", "isb"}, {"isb sy", "isb"}, {"dmb ish", "mfence"},
                                {"dmb sy", "mfence"}, {"dmb ishld", "mfence"}, {"dmb ishst", "mfence"},
                                {"dmb ld", "mfence"}, {"dmb st", "mfence"}})
            if (t == a64) {
                t = x64, known = true;
                break;
            }
    if (!known) fatal(loc, "inline assembly for target {} is not supported by FTLC yet",
                      target_name());
    auto reg_of = [&](const Operand& op) -> String {
        const Operand* q = &op;
        if (op.con.size() == 1 && op.con[0] >= '0' && op.con[0] <= '9' && usize(op.con[0] - '0') < outs.size())
            q = &outs[op.con[0] - '0'];
        const Operand& o = *q;
        if (o.con.find('@') != String::npos) return "";
        for (char c : o.con) switch (c) {
                case 'A':
                    if (o.e->ty->size <= 8) return "rax";
                    break;
                case 'a': return "rax";
                case 'b': return "rbx";
                case 'c': return "rcx";
                case 'd': return "rdx";
                case 'S': return "rsi";
                case 'D': return "rdi";
                default: break;
            }
        Expr* e = o.e;
        if (e->kind == ExprKind::Var && e->var) {
            auto it = lx_.asm_regs.find(u64{e->var->name} << 32 | e->var->loc.line);
            if (it != lx_.asm_regs.end()) {
                String r = it->second;
                if (!r.empty() && r[0] == '%') r.erase(0, 1);
                ascii_lower(r);
                int num = 0, cls = 0;
                return att_register(r, num, cls) && cls <= 8 ? att_register_name(num, 8) : r;
            }
        }
        return "";
    };
    auto in_value = [&](StringView reg) -> Expr* {
        for (const Operand& o : ins)
            if (reg_of(o) == reg) return o.e;
        for (const Operand& o : outs)
            if (o.con.contains('+') && reg_of(o) == reg) return o.e;
        return nullptr;
    };
    auto op = [&](AsmOp kind, const Vec<Expr*>& args) {
        Expr* e = mk(ExprKind::Syscall, long_type, loc);
        e->ival = i64(kind);
        for (Expr* a : args) e->args().push_back(cast(decay(a), long_type));
        return e;
    };
    auto stmt_of = [&](Expr* e) { return expr_stmt(cast(e, void_type), loc); };
    auto operand_effects = [&](std::initializer_list<StringView> read) {
        Expr* seq = nullptr;
        auto effects = [](const Operand& o) { return has_effects(o.e); };
        if (!any_of(outs, effects) && !any_of(ins, effects)) return seq;
        for (Operand& o : outs) {
            Expr*& e = o.e->kind == ExprKind::Member && o.e->bit_width ? o.e->a : o.e;
            const Expr* base = e;
            while (base->kind == ExprKind::Member) base = base->a;
            if (base->kind != ExprKind::Var && (e->is_lvalue() || designates_lvalue(e))) seq = comma(seq, pin_address(e, loc));
        }
        for (Operand& o : ins) {
            if (o.e->kind == ExprKind::Var || o.e->kind == ExprKind::Int) continue;
            if (std::ranges::contains(read, reg_of(o))) {
                Var* v = new_temp(long_type, loc);
                seq = comma(seq, assign(var_ref(v, loc), cast(decay(o.e), long_type)));
                o.e = var_ref(v, loc);
            } else if (effects(o)) {
                bool of_void = o.e->kind == ExprKind::Cast && o.e->moved && o.e->ty->kind == TypeKind::Void;
                bool address = o.con == "m" && !o.e->bit_width && (o.e->is_lvalue() || (cxx() && designates_lvalue(o.e)));
                seq = comma(seq, cast(of_void ? o.e->a : address ? addr_of(o.e) : o.e, void_type));
            }
        }
        return seq;
    };
    auto store_outputs = [&](Expr* seq, const Vec<Pair<String, Pair<Var*, int>>>& parts) {
        for (const Operand& o : outs) {
            String r = reg_of(o);
            for (auto& [reg, part] : parts) {
                if (reg != r) continue;
                Expr* v = cast(var_ref(part.first, loc), ulong_type);
                if (part.second) v = bin(ExprKind::Shr, ulong_type, v, int_lit(part.second, int_type, loc));
                if (part.second || reg != "rax" || t != "syscall") v = cast(v, uint_type);
                seq = comma(seq, assign(o.e, cast(v, o.e->ty)));
            }
        }
        return seq;
    };
    auto unsupported = [&] { fatal(loc, "inline assembly template \"{}\" is not supported by FTLC yet",
                                   tmpl); };
    if (target_is_x64 && !labels.empty()) return asm_blob(tmpl, outs, ins, clobbers, labels, loc);
    if ((t == "mov %%rsp,%0" || t == "movq %%rsp,%0")
        && outs.size() == 1 && ins.empty() && outs[0].e->is_lvalue()) {
        Var* v = new_temp(long_type, loc);
        return stmt_of(assign(outs[0].e, cast(addr_of(var_ref(v, loc)), outs[0].e->ty)));
    }
    bool outs_named = std::ranges::all_of(outs, [&](const Operand& o) { return !reg_of(o).empty(); });
    if (t == "syscall" && outs_named) {
        static const char* const regs[] = {"rax", "rdi", "rsi", "rdx", "r10", "r8", "r9"};
        Expr* seq = operand_effects({"rax", "rdi", "rsi", "rdx", "r10", "r8", "r9"});
        Vec<Expr*> args;
        usize used = 0;
        for (usize i = 0; i < 7; ++i)
            if (in_value(regs[i])) used = i + 1;
        for (usize i = 0; i < used; ++i) {
            Expr* v = in_value(regs[i]);
            args.push_back(v ? v : int_lit(0, long_type, loc));
        }
        for (const Operand& o : ins) {
            if (!reg_of(o).empty()) continue;
            bool of_void = o.e->kind == ExprKind::Cast && o.e->moved && o.e->ty->kind == TypeKind::Void;
            bool object = of_void || o.e->is_lvalue() || (cxx() && designates_lvalue(o.e));
            if (o.con != "m" || !object || o.e->bit_width) unsupported();
        }
        Var* r = new_temp(long_type, loc);
        seq = comma(seq, assign(var_ref(r, loc), op(AsmOp::Syscall, args)));
        return stmt_of(store_outputs(seq, {{"rax", {r, 0}}}));
    }
    if (t == ".byte 0x0f,0x01,0xd0") t = "xgetbv";
    if ((t == "cpuid" || t == "xgetbv" || t == "rdtsc") && outs_named) {
        Expr* seq = t == "cpuid" ? operand_effects({"rax", "rcx"}) : t == "xgetbv" ? operand_effects({"rcx"}) : operand_effects({});
        auto input = [&](StringView reg) {
            Var* v = new_temp(long_type, loc);
            Expr* x = in_value(reg);
            seq = comma(seq, assign(var_ref(v, loc), x ? cast(x, long_type) : int_lit(0, long_type, loc)));
            return var_ref(v, loc);
        };
        auto result = [&](Expr* e) {
            Var* v = new_temp(long_type, loc);
            seq = comma(seq, assign(var_ref(v, loc), e));
            return v;
        };
        if (t == "cpuid") {
            Expr* a = input("rax");
            Expr* c = input("rcx");
            Var* ab = result(op(AsmOp::CpuidAB, {a, c}));
            Var* cd = result(op(AsmOp::CpuidCD, {a, c}));
            seq = store_outputs(seq, {{"rax", {ab, 0}}, {"rbx", {ab, 32}}, {"rcx", {cd, 0}}, {"rdx", {cd, 32}}});
        } else {
            Var* ad = t == "rdtsc" ? result(op(AsmOp::Rdtsc, {})) : result(op(AsmOp::Xgetbv, {input("rcx")}));
            seq = store_outputs(seq, {{"rax", {ad, 0}}, {"rdx", {ad, 32}}});
        }
        return stmt_of(seq);
    }
    if (Stmt* bits = asm_bit_idiom(t, outs, ins, clobbers, loc)) return bits;
    AsmOp simple = AsmOp::Barrier;
    if (!target_is_x64 && t == "ud2")
        simple = AsmOp::Trap;
    else if (arch_info.arch == Arch::A64 && (t == "isb" || t == "nop"))
        simple = t == "isb" ? AsmOp::Isb : AsmOp::Nop;
    else if (t == "pause" || t == "rep nop")
        simple = AsmOp::Pause;
    else if (t == "mfence" || t == "lock orl $0,(%rsp)" || t == "lock addl $0,(%rsp)" || t == "lock orq $0,(%rsp)"
             || t == "lock addq $0,(%rsp)")
        simple = AsmOp::Mfence;
    else if (t == "lfence")
        simple = AsmOp::Lfence;
    else if (t == "sfence")
        simple = AsmOp::Sfence;
    else if (t == "nop"
             || ((t.starts_with(".p2align") || t.starts_with(".balign") || t.starts_with(".align"))
                 && t.find(' ') == t.rfind(' ')))
        ;
    else if (!t.empty()) {
        String text;
        for (char ch : tmpl) text += section || !StringView("%{|}").contains(ch) ? String(1, ch) : String("%") + ch;
        return asm_blob(text, outs, ins, clobbers, labels, loc);
    }
    for (const Operand& o : ins) {
        if (o.con.empty() || o.con.find_first_not_of("in") != String::npos) continue;
        i64 v;
        if (constant_int(o.e, &v)) continue;
        if (o.con.find('i') != String::npos)
            if (ConstVal c = const_value(decay(o.e)); c.kind == ConstVal::Int || (c.kind == ConstVal::Sym && c.var)) continue;
        if (asm_impossible_now(o.e)) error(loc, "impossible constraint in 'asm'");
        return asm_impossible_stmt(loc);
    }
    Vec<Expr*> args;
    Expr* side = nullptr;
    bool memory = contains(clobbers, "memory");
    auto reg_only = [&](const Operand& o) {
        return simple == AsmOp::Barrier && !memory && o.con.find_first_of("mgoVX+") == String::npos;
    };
    Vec<Expr*> out_lv(outs.size(), nullptr);
    for (usize k = 0; k < outs.size(); ++k) {
        Expr* l = outs[k].e;
        if (l->is_lvalue() && has_effects(l)) l = bind_once(l, side, loc);
        out_lv[k] = l;
    }
    Expr* tied = nullptr;
    Vec<bool> tied_out(outs.size(), false);
    auto bits = [&](Expr* e) {
        if (!e->ty->is_float() || (e->ty->size != 4 && e->ty->size != 8)) return e;
        Var* v = new_temp(e->ty, loc);
        side = comma(side, assign(var_ref(v, loc), e));
        return pun(deref(cast(addr_of(var_ref(v, loc)), ptr(e->ty->size == 4 ? uint_type : ulong_type)), loc));
    };
    for (const Operand& o : ins) {
        Expr* e = decay(o.e);
        usize n = o.con.size() == 1 && o.con[0] >= '0' && o.con[0] <= '9' ? usize(o.con[0] - '0') : SIZE_MAX;
        if (n < outs.size() && out_lv[n]->is_lvalue() && e->ty->is_scalar() && out_lv[n]->ty->is_scalar()) {
            Var* v = new_temp(e->ty, loc);
            side = comma(side, assign(var_ref(v, loc), e));
            args.push_back(addr_of(var_ref(v, loc)));
            tied = comma(tied, assign(out_lv[n], cast(var_ref(v, loc), out_lv[n]->ty)));
            tied_out[n] = true;
            continue;
        }
        if (reg_only(o)) side = comma(side, cast(e, void_type));
        else if (e->ty->is_scalar()) args.push_back(bits(e));
        else if (e->is_lvalue()) args.push_back(addr_of(e));
        else side = comma(side, cast(e, void_type));
    }
    for (usize k = 0; k < outs.size(); ++k)
        if (out_lv[k]->is_lvalue() && !reg_only(outs[k]) && !tied_out[k]) args.push_back(addr_of(out_lv[k]));
    if (simple == AsmOp::Barrier && args.empty() && !memory) {
        Expr* all = comma(side, tied);
        return all ? stmt_of(all) : mk_stmt(StmtKind::Empty, loc);
    }
    if (args.size() > 6) args.resize(6);
    return stmt_of(comma(comma(side, op(simple, args)), tied));
}

void Parser::asm_directives(String& text, SrcLoc loc) {
    if (none_of(InitList<StringView>{".rept", ".irp", ".set", ".equ", ".macro", ".if"},
                             [&](StringView d) { return text.contains(d); }))
        return;
    if (String expanded, err = asm_expand(text, expanded); err.empty()) text = std::move(expanded);
    else fatal(loc, "invalid inline assembly: {}", err);
}

Mutex asm_invalid_mu;
Vec<Pair<u64, String>> asm_invalid_text;
[[gnu::noinline]] const char* asm_invalid_message(u64 at) {
    for (const auto& [where, text] : asm_invalid_text)
        if (where == at) return text.c_str();
    return "impossible constraint in 'asm'";
}
Stmt* Parser::asm_blob(
    const String& tmpl, Vec<AsmOperand>& outs, Vec<AsmOperand>& ins, const Vec<String>& clobbers, const Vec<u32>& labels,
    SrcLoc loc
) {
    struct Op {
        AsmOperand* o;
        bool out, in;
        char kind = 0;
        int reg = -1;
        int match = -1;
        i64 imm = 0;
        usize slot = 0;
        String cc{};
        bool abcd = false;
        bool any = false;
    };
    auto unsupported = [&](const String& why) {
        if (why.contains("'.intel_syntax'")) fatal_unsupported(loc, Unsupported::intel_syntax);
        fatal(loc, "cannot assemble this inline assembly: {}", why);
    };
    Vec<Op> ops;
    bool impossible = false, impossible_now = false;
    u32 used_gpr = 1u << 4, used_xmm = 0, used_k = 1;
    auto lower = [](String s) {
        ascii_lower(s);
        return s;
    };
    auto register_of = [&](String name, int& num, int& cls) {
        name = lower(std::move(name));
        if (!name.empty() && name[0] == '%') name.erase(0, 1);
        static constexpr const char* const high[] = {"ah", "ch", "dh", "bh"};
        for (int k = 0; k < 4; ++k)
            if (name == high[k]) return num = k, cls = 1, true;
        return att_register(name, num, cls);
    };
    auto use = [&](const String& name) {
        int num = 0, cls = 0;
        if (register_of(name, num, cls)) (cls >= 16 ? used_xmm : cls == 9 ? used_k : used_gpr) |= 1u << num;
    };
    for (const String& c : clobbers) use(c);
    for (usize p = 0; p + 2 < tmpl.size(); ++p)
        if (tmpl[p] == '%' && tmpl[p + 1] == '%') {
            usize e = p + 2;
            while (e < tmpl.size() && std::isalnum(u8(tmpl[e]))) ++e;
            use(tmpl.substr(p + 2, e - p - 2));
            p = e - 1;
        }
    auto classify = [&](AsmOperand& o, bool out) {
        Op x{&o, out, !out || o.con.contains('+')};
        if (out && o.con.find_first_of("=+") == String::npos) fatal(loc, "output operand constraint lacks '='");
        String c;
        for (char ch : o.con) {
            if (ch == ',') break;
            if (ch != '=' && ch != '+' && ch != '&' && ch != '%' && ch != ' ') c += ch;
        }
        if (c.starts_with("@cc")) {
            x.kind = 'f', x.cc = c.substr(3), x.in = false;
            return x;
        }
        if (!c.empty() && c.size() <= 2 && c.find_first_not_of("0123456789") == String::npos) {
            usize n = 0;
            for (char d : c) n = n * 10 + usize(d - '0');
            if (n >= ops.size() || (ops[n].kind != 'r' && ops[n].kind != 'x' && ops[n].kind != 'k')) unsupported("matching constraint \"" + o.con + "\"");
            x.kind = ops[n].kind, x.match = int(n);
            return x;
        }
        bool gpr = false, mem = false, imm = false, xmm = false;
        if (c == "t" || c == "u") fatal(loc, "FTLC does not support the x87 asm constraints 't' and 'u'");
        for (usize k = 0; k < c.size(); ++k) switch (c[k]) {
                case 'a': x.reg = 0; break;
                case 'c': x.reg = 1; break;
                case 'd': x.reg = 2; break;
                case 'b': x.reg = 3; break;
                case 'S': x.reg = 6; break;
                case 'D': x.reg = 7; break;
                case 'Q': x.abcd = c.find_first_of("rqRlg") == String::npos, gpr = true; break;
                case 'r': case 'q': case 'R': case 'l': case 'p': gpr = true; break;
                case 'g': gpr = imm = true; break;
                case 'm': case 'o': case 'V': mem = true; break;
                case 'x': case 'v': xmm = true; break;
                case 'k': x.kind = 'k'; break;
                case 'Y':
                    xmm = k + 1 >= c.size() || c[k + 1] != 'k';
                    if (++k < c.size() && c[k] == 'z') x.kind = 'x', x.reg = 0;
                    if (k < c.size() && c[k] == 'k') x.kind = 'k';
                    break;
                default: imm = true; break;
            }
        if (x.kind == 'k') return x;
        Type* ty = o.e->ty;
        auto in_range = [&](i64 v) {
            bool fits = false;
            for (char l : c)
                fits |= l == 'I' ? v >= 0 && v <= 31 : l == 'J' ? v >= 0 && v <= 63 : l == 'K' ? v >= -128 && v <= 127
                      : l == 'L' ? v == 0xff || v == 0xffff || v == 0xffffffff : l == 'M' ? v >= 0 && v <= 3
                      : l == 'N' ? v >= 0 && v <= 255 : l == 'O' ? v >= 0 && v <= 127
                      : l == 'i' || l == 'n' || l == 'e' ? v >= INT32_MIN && v <= INT32_MAX : false;
            return fits;
        };
        if (x.reg >= 0 && imm && !out && constant_int(o.e, &x.imm) && in_range(x.imm)) {
            x.kind = 'i', x.reg = -1;
        } else if (x.reg >= 0) {
            if (!x.kind) x.kind = 'r';
        } else if (auto rit = o.e->kind == ExprKind::Var && o.e->var
                       ? lx_.asm_regs.find(u64{o.e->var->name} << 32 | o.e->var->loc.line) : lx_.asm_regs.end();
                   rit != lx_.asm_regs.end() && (gpr || xmm)) {
            int cls = 0;
            if (!register_of(rit->second, x.reg, cls)) unsupported("register variable '" + rit->second + "'");
            x.kind = cls >= 16 ? 'x' : 'r';
        } else if (imm && !out && constant_int(o.e, &x.imm)
                   && (!gpr || in_range(x.imm) || (c.contains('g') && x.imm >= INT32_MIN && x.imm <= INT32_MAX))) {
            x.kind = 'i';
        } else if (imm && !out && !gpr && !xmm && !mem) {
            x.kind = 'i', impossible = true;
            if (asm_impossible_now(o.e) && !impossible_now) {
                impossible_now = true;
                error(loc, "impossible constraint in 'asm'");
            }
        } else if (gpr && (ty->is_integer() || ty->is_ptr() || ty->kind == TypeKind::Array)) {
            x.kind = 'r', x.any = mem || c.contains('g');
        } else if (xmm) {
            x.kind = 'x';
        } else if (mem) {
            x.kind = 'm';
        } else {
            unsupported("constraint \"" + o.con + "\" for an operand of type '" + Types::display(ty) + "'");
        }
        if (x.kind == 'r' && x.reg >= 0) used_gpr |= 1u << x.reg;
        if (x.kind == 'x' && x.reg >= 0) used_xmm |= 1u << x.reg;
        return x;
    };
    for (AsmOperand& o : outs) ops.push_back(classify(o, true));
    for (AsmOperand& o : ins) ops.push_back(classify(o, false));
    if (impossible) return asm_impossible_stmt(loc);
    auto take = [&](InitList<int> order, u32& used) {
        for (int r : order)
            if (!(used >> r & 1)) return used |= 1u << r, r;
        unsupported("too many register operands");
        return 0;
    };
    bool high = false;
    for (usize p = 0; p + 2 < tmpl.size(); ++p)
        high |= tmpl[p] == '%'
            && ((tmpl[p + 1] == 'h' && (std::isdigit(u8(tmpl[p + 2])) || tmpl[p + 2] == '['))
                || (tmpl[p + 1] == '%' && p + 3 < tmpl.size() && tmpl[p + 3] == 'h'
                    && StringView("abcd").contains(tmpl[p + 2])));
    for (bool abcd : {true, false})
        for (Op& x : ops)
            if ((abcd ? x.abcd : high) && x.kind == 'r' && x.reg < 0 && x.match < 0 && (used_gpr & 0xf) != 0xf)
                x.reg = take({0, 2, 1, 3}, used_gpr);
    int spare = (used_gpr >> 5 & 1 ? 13 : 14) - std::popcount(used_gpr & 0xffcf);
    for (const Op& x : ops) {
        spare -= (x.kind == 'r' || x.kind == 'm') && x.reg < 0 && x.match < 0;
        if (x.match >= 0) ops[x.match].any = false;
    }
    for (usize k = ops.size(); k-- > 0 && spare < 0;)
        if (ops[k].any && ops[k].reg < 0) ops[k].kind = 's', ++spare;
    usize nslots = 0;
    for (Op& x : ops) {
        if (x.kind == 'i') continue;
        if (x.match >= 0) x.reg = ops[x.match].reg;
        if ((x.kind == 'r' || x.kind == 'm') && x.reg < 0) x.reg = take({0, 7, 6, 2, 10, 8, 9, 1, 11, 3, 12, 13, 14, 15}, used_gpr);
        if (x.kind == 'x' && x.reg < 0) x.reg = take({0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15}, used_xmm);
        if (x.kind == 'k' && x.reg < 0) x.reg = take({1, 2, 3, 4, 5, 6, 7}, used_k);
        x.slot = nslots;
        u32 size = x.kind == 'x' ? x.o->e->ty->size : 8;
        if (x.kind == 'x' && size != 4 && size != 8 && size != 16 && size != 32 && size != 64) unsupported("a vector operand of " + std::to_string(size) + " bytes");
        nslots += (size + 7) / 8;
    }
    constexpr u32 callee_saved = 1u << 3 | 1u << 5 | 1u << 12 | 1u << 13 | 1u << 14 | 1u << 15;
    constexpr int arg_regs[] = {0, 7, 6, 2, 10, 8, 9};
    auto arg_pos = [&](int r) {
        for (int k = 0; k < 7; ++k)
            if (arg_regs[k] == r) return k;
        return -1;
    };
    bool direct = labels.empty() && !(used_gpr & callee_saved);
    const Op* direct_out = nullptr;
    for (const Op& x : ops) {
        if (x.kind == 'i') continue;
        direct &= x.kind == 'r' || x.kind == 'm';
        if ((x.kind == 'm' || x.in) && arg_pos(x.reg) < 0) direct = false;
        if (x.kind == 'r' && x.out) {
            if (direct_out) direct = false;
            direct_out = &x;
        }
    }
    if (direct) nslots = 0;
    usize goto_slot = nslots;
    if (!labels.empty()) ++nslots;
    u32 saved = used_gpr & callee_saved;
    int base = -1;
    if (nslots || saved) base = take({0, 7, 11, 10, 9, 8, 6, 1, 2, 3, 12, 13, 14, 15, 5}, used_gpr);
    saved = used_gpr & callee_saved;
    auto at = [&](usize slot, int reg) { return std::to_string(slot * 8) + "(%" + att_register_name(reg, 8) + ")"; };
    auto reg64 = [&](int r) { return "%" + att_register_name(r, 8); };
    String text;
    Vec<Pair<int, usize>> save_slots;
    for (int r = 0; r < 16; ++r)
        if (saved >> r & 1) save_slots.push_back({r, nslots++});
    for (auto [r, slot] : save_slots)
        if (r == base) text += "movq " + reg64(r) + ", " + at(slot, 0) + "\n";
    if (base > 0) text += "movq %rax, " + reg64(base) + "\n";
    for (auto [r, slot] : save_slots)
        if (r != base) text += "movq " + reg64(r) + ", " + at(slot, base) + "\n";
    auto xmm_move = [&](const Op& x, bool load) {
        u32 size = x.o->e->ty->size;
        String reg = (size == 64 ? "%zmm" : size == 32 ? "%ymm" : "%xmm") + std::to_string(x.reg), mem = at(x.slot, base);
        return String(size == 4 ? "\1movd " : size == 8 ? "\1movq " : size == 16 ? "\1movups " : "vmovups ")
            + (load ? mem + ", " + reg : reg + ", " + mem) + "\n";
    };
    for (const Op& x : ops) {
        if (direct) break;
        if (x.kind == 'm' || (x.kind == 'r' && x.in)) text += "movq " + at(x.slot, base) + ", " + reg64(x.reg) + "\n";
        if (x.kind == 'x' && x.in) text += xmm_move(x, true);
        if (x.kind == 'k' && x.in) text += "kmovq " + at(x.slot, base) + ", %k" + std::to_string(x.reg) + "\n";
    }
    bool no_high = false;
    auto print = [&](const Op& x, char mod) -> String {
        u32 size = x.o->e->ty->kind == TypeKind::Array ? 8 : x.o->e->ty->size;
        if (mod == 'z') return size == 1 ? "b" : size == 2 ? "w" : size == 4 ? "l" : "q";
        switch (x.kind) {
            case 'r': {
                if (mod == 'h') return no_high |= x.reg >= 4, String("%") + "acdb"[x.reg & 3] + "h";
                if (mod == 'a') return "(" + reg64(x.reg) + ")";
                int s = mod == 'b' ? 1 : mod == 'w' ? 2 : mod == 'k' ? 4 : mod == 'q' ? 8 : size <= 1 ? 1 : size == 2 ? 2 : size <= 4 ? 4 : 8;
                return "%" + att_register_name(x.reg, s);
            }
            case 'x':
                return (mod == 'g' || (!mod && size == 64) ? "%zmm" : mod == 't' || (mod != 'x' && size >= 32) ? "%ymm" : "%xmm")
                    + std::to_string(x.reg);
            case 'k': return "%k" + std::to_string(x.reg);
            case 'm': return (mod == 'H' ? "8(" : "(") + reg64(x.reg) + ")";
            case 's':
                if (mod == 'a' || mod == 'h' || mod == 'H') unsupported("too many register operands");
                return at(x.slot, base);
            case 'i':
                return (mod == 'c' || mod == 'P' || mod == 'a' || mod == 'n' ? "" : "$")
                    + std::to_string(mod == 'n' ? i64(0 - u64(x.imm)) : x.imm);
            default: unsupported("a flag output used in the template");
        }
        return "";
    };
    String unique = std::to_string(lx_.strings.size());
    Vec<usize> plus;
    for (usize k = 0; k < outs.size(); ++k)
        if (outs[k].con.contains('+')) plus.push_back(k);
    bool alt = false;
    for (usize p = 0; p < tmpl.size(); ++p) {
        char c = tmpl[p];
        if (c == '{' || (alt && c == '}')) {
            alt = c == '{';
            continue;
        }
        if (alt && c == '|') {
            p = tmpl.find('}', p) - 1;
            if (p + 1 == String::npos) unsupported("unterminated dialect alternative in \"" + tmpl + "\"");
            continue;
        }
        if (c != '%' || p + 1 >= tmpl.size()) {
            text += c;
            continue;
        }
        c = tmpl[++p];
        if (c == '%' || c == '{' || c == '|' || c == '}') {
            text += c;
            continue;
        }
        if (c == '=') {
            text += unique;
            continue;
        }
        char mod = 0;
        if (std::isalpha(u8(c)) && p + 1 < tmpl.size()
            && (std::isdigit(u8(tmpl[p + 1])) || tmpl[p + 1] == '['))
            mod = c, c = tmpl[++p];
        usize n = SIZE_MAX;
        if (c == '[') {
            usize e = tmpl.find(']', p);
            if (e == String::npos) unsupported("unterminated operand name");
            String name = tmpl.substr(p + 1, e - p - 1);
            for (usize k = 0; k < ops.size(); ++k)
                if (ops[k].o->name == name) n = k;
            for (usize k = 0; k < labels.size(); ++k)
                if (interner().name(labels[k]) == name) n = ops.size() + k;
            p = e;
        } else if (c >= '0' && c <= '9') {
            n = usize(c - '0');
            if (p + 1 < tmpl.size() && tmpl[p + 1] >= '0' && tmpl[p + 1] <= '9') n = n * 10 + usize(tmpl[++p] - '0');
        }
        if (c != '[' && n != SIZE_MAX && n >= ops.size())
            n = n < ops.size() + plus.size() ? plus[n - ops.size()] : n - plus.size();
        if (n >= ops.size() + labels.size()) unsupported("operand reference in \"" + tmpl + "\"");
        text += n < ops.size() ? print(ops[n], mod) : ".Lftl_goto" + std::to_string(n - ops.size());
    }
    text += "\n";
    if (!labels.empty()) {
        text += "movq $0, " + at(goto_slot, base) + "\njmp .Lftl_out\n";
        for (usize k = 0; k < labels.size(); ++k)
            text += ".Lftl_goto" + std::to_string(k) + ": movq $" + std::to_string(k + 1) + ", " + at(goto_slot, base) + "\njmp .Lftl_out\n";
        text += ".Lftl_out:\n";
    }
    if (direct && direct_out && direct_out->reg != 0) text += "movq " + reg64(direct_out->reg) + ", %rax\n";
    for (const Op& x : ops) {
        if (direct) break;
        if (x.kind == 'f') text += "set" + x.cc + " " + at(x.slot, base) + "\n";
        if (x.kind == 'r' && x.out) text += "movq " + reg64(x.reg) + ", " + at(x.slot, base) + "\n";
        if (x.kind == 'x' && x.out) text += xmm_move(x, false);
        if (x.kind == 'k' && x.out) text += "kmovq %k" + std::to_string(x.reg) + ", " + at(x.slot, base) + "\n";
    }
    for (auto [r, slot] : save_slots)
        if (r != base) text += "movq " + at(slot, base) + ", " + reg64(r) + "\n";
    for (auto [r, slot] : save_slots)
        if (r == base) text += "movq " + at(slot, base) + ", " + reg64(r) + "\n";
    bool dual = text.contains('\1');
    String invalid;
    auto assemble = [&](bool vex) {
        String t, code;
        for (char c : text)
            if (c != '\1') t += c;
            else if (vex) t += 'v';
        asm_directives(t, loc);
        if (String err = assemble_att(t, code); err.starts_with("invalid: "))
            invalid = "invalid inline assembly: " + err.substr(9) + " in \"" + tmpl + "\"";
        else if (!err.empty())
            unsupported(err + " in \"" + tmpl + "\"");
        return code;
    };
    String code = assemble(false);
    if (no_high) invalid = "invalid inline assembly: no register with a high byte is left in \"" + tmpl + "\"";
    if (dual && invalid.empty()) {
        u32 n = u32(code.size());
        code = String{char(n), char(n >> 8), char(n >> 16), char(n >> 24)} + code + assemble(true);
    }
    if (!invalid.empty()) {
        String msg = std::move(invalid);
        if (!fn_ || !(fn_->declared_inline || fn_->in_class || fn_->tmpl_inst || fn_->constexpr_kind != 0))
            fatal(loc, "{}", msg);
        Stmt* mark = asm_impossible_stmt(loc);
        for (const AsmOperand& o : outs)
            if (o.e->kind == ExprKind::Var) {
                Expr* p = mk(ExprKind::AddrOf, ptr(o.e->ty), loc);
                p->a = o.e;
                mark->expr = comma(mark->expr, cast(p, void_type));
            }
        Guard g(asm_invalid_mu);
        asm_invalid_text.push_back({u64(loc.line) << 24 | min<u32>(loc.col, 0xffffff), std::move(msg)});
        return mark;
    }
    auto out_value = [&](Expr* v, Type* t) { return cast(t->kind == TypeKind::Bool ? cast(v, uchar_type) : v, t); };
    lx_.strings.push_back(std::move(code));
    if (direct) {
        Expr* seq = nullptr;
        if (Expr* e = direct_out ? direct_out->o->e : nullptr; e && e->is_lvalue() && e->kind != ExprKind::Var)
            direct_out->o->e = e->bit_width ? bind_once(e, seq, loc) : (seq = pin_address(e, loc), e);
        Expr* args[7] = {};
        int used = 0;
        for (Op& x : ops) {
            Expr* e = x.o->e;
            if (x.kind == 'i' || (x.kind == 'r' && !x.in)) continue;
            if (x.kind == 'm' && !e->is_lvalue()) {
                Var* v = new_temp(e->ty, loc);
                seq = comma(seq, assign(var_ref(v, loc), e));
                e = var_ref(v, loc);
            }
            Var* t = new_temp(long_type, loc);
            seq = comma(seq, assign(var_ref(t, loc), cast(x.kind == 'm' ? addr_of(e) : decay(e), long_type)));
            int k = arg_pos(x.reg);
            args[k] = var_ref(t, loc);
            used = max(used, k + 1);
        }
        Expr* call = mk(ExprKind::Syscall, long_type, loc);
        call->ival = asm_imm(AsmOp::Blob, i64(lx_.strings.size() - 1) | (dual ? asm_blob_dual : 0));
        for (int k = 0; k < used; ++k) call->args().push_back(args[k] ? args[k] : int_lit(0, long_type, loc));
        if (direct_out) {
            if (!direct_out->o->e->is_lvalue()) fatal(loc, "an asm output operand must be an lvalue");
            call = assign(direct_out->o->e, out_value(call, direct_out->o->e->ty));
        }
        return expr_stmt(cast(comma(seq, call), void_type), loc);
    }
    Var* buf = nslots ? new_temp(array(long_type, i64(nslots)), loc) : nullptr;
    auto slot = [&](usize k) { return index(var_ref(buf, loc), int_lit(i64(k), long_type, loc), loc); };
    auto slot_as = [&](usize k, Type* t) { return deref(cast(addr_of(slot(k)), ptr(t)), loc); };
    Expr* seq = nullptr;
    for (Op& x : ops)
        if (x.out && x.kind != 'm' && x.o->e->is_lvalue() && x.o->e->kind != ExprKind::Var) {
            if (x.o->e->bit_width) x.o->e = bind_once(x.o->e, seq, loc);
            else seq = comma(seq, pin_address(x.o->e, loc));
        }
    for (Op& x : ops) {
        Expr* e = x.o->e;
        if (x.kind == 'm') {
            if (!e->is_lvalue()) {
                Var* v = new_temp(e->ty, loc);
                seq = comma(seq, assign(var_ref(v, loc), e));
                e = var_ref(v, loc);
            }
            seq = comma(seq, assign(slot(x.slot), cast(addr_of(e), long_type)));
        } else if ((x.kind == 'r' || x.kind == 's' || x.kind == 'k') && x.in) {
            seq = comma(seq, assign(slot(x.slot), cast(decay(e), long_type)));
        } else if (x.kind == 'x' && x.in) {
            seq = comma(seq, assign(slot_as(x.slot, e->ty), e));
        }
    }
    Expr* call = mk(ExprKind::Syscall, long_type, loc);
    call->ival = asm_imm(AsmOp::Blob, i64(lx_.strings.size() - 1) | (dual ? asm_blob_dual : 0));
    if (buf) call->args().push_back(cast(decay(var_ref(buf, loc)), long_type));
    seq = comma(seq, call);
    for (Op& x : ops)
        if (x.out && x.kind == 'f') seq = comma(seq, assign(x.o->e, cast(cast(slot(x.slot), uchar_type), x.o->e->ty)));
    for (Op& x : ops) {
        Expr* e = x.o->e;
        if (!x.out || x.kind == 'm' || x.kind == 'i') continue;
        if (!e->is_lvalue()) fatal(loc, "an asm output operand must be an lvalue");
        if (x.kind == 'r' || x.kind == 's' || x.kind == 'k') seq = comma(seq, assign(e, out_value(slot(x.slot), e->ty)));
        if (x.kind == 'x') seq = comma(seq, assign(e, slot_as(x.slot, e->ty)));
    }
    Stmt* s = expr_stmt(cast(seq, void_type), loc);
    if (labels.empty()) return s;
    Stmt* b = block_of({s}, loc);
    for (usize k = 0; k < labels.size(); ++k) {
        Stmt* test = mk_stmt(StmtKind::If, loc);
        test->expr = bin(ExprKind::Eq, cmp_type(), slot(goto_slot), int_lit(i64(k + 1), long_type, loc));
        test->body = mk_stmt(StmtKind::Goto, loc);
        test->body->label = labels[k];
        b->list().push_back(test);
    }
    return b;
}

#if FTLC_CUDA
void Parser::define_asm_functions(usize from) {
    for (usize k = from; k < asm_files_.size(); ++k) resolve_asm_symbols(asm_files_[k]);
#else
void Parser::define_asm_functions() {
    for (AsmFile& af : asm_files_) resolve_asm_symbols(af);
#endif
    UnorderedMap<const Func*, u32> symbol_of;
    for (const auto& [sym, f] : asm_symbol_funcs_)
        if (sym != f->name && asm_funcs_.contains(sym)) symbol_of.emplace(f, sym);
    for (Func* f : prog_.funcs) {
        auto it = asm_funcs_.find(f->name);
        if (auto s = symbol_of.find(f); it == asm_funcs_.end() && s != symbol_of.end()) it = asm_funcs_.find(s->second);
#if FTLC_CUDA
        if (it == asm_funcs_.end() || f->lazy || f->runtime || it->second.first < from) continue;
        if (f->body && !f->extern_c && c_function(f->name)) continue;
#else
        if (it == asm_funcs_.end() || f->lazy || f->runtime) continue;
#endif
        if (f->body) {
            if (f->attrs & FnAttr::Internal) continue;
            bool c_weak = weak_unit_.contains(f), asm_weak = asm_weak_.contains(it->first);
            StringView n = interner().name(f->name);
            if (!c_weak && !asm_weak)
                fatal(f->loc, "multiple definition of '{}' (file-scope asm defines it too)", n);
            if (!c_weak) continue;
        }
        const AsmFile& af = asm_files_[it->second.first];
        if (af.indirect)
            for (Type* p : f->ty->params)
                if (p->kind == TypeKind::Ptr && p->base->kind == TypeKind::Func) {
                    StringView n = interner().name(f->name);
                    warning(Warn::AsmFnPtr, f->loc,
                            "'{}' is defined by assembly that calls or jumps indirectly and is "
                            "given a function pointer: FTLC function pointers are ids, not code addresses",
                            n);
                    break;
                }
        lx_.strings.emplace_back("\xE9\0\0\0\0", 5);
        usize s = lx_.strings.size() - 1;
        prog_.asm_refs[i64(s)].push_back({af.host, nullptr, i64(it->second.second), 1, 'j'});
        f->body = asm_defined_body(f, s);
        if (af.indirect || any_of(prog_.asm_refs[i64(af.code)], [](const Program::AsmRef& r) { return r.fn != nullptr; }))
            asm_calls_out_.push_back(f);
    }
}

#if FTLC_CUDA
Func* Parser::c_function(u32 name) {
    if (!cxx()) return nullptr;
    for (Func* f : prog_.funcs)
        if (f->name == name && f->extern_c) return f;
    return nullptr;
}

#endif
void Parser::resolve_asm_symbols(AsmFile& af) {
    struct Target {
        Func* fn = nullptr;
        Var* var = nullptr;
        i64 off = 0;
        bool c_fn = false, missing = false;
    };
    SrcLoc where = af.loc;
    auto target = [&](const String& name) {
        Target t;
        u32 sym = interner().intern(name);
        need_decl(sym);
        if (auto d = af.data.find(name); d != af.data.end())
            t.var = d->second.first, t.off = i64(d->second.second);
        else if (auto c = asm_funcs_.find(sym); c != asm_funcs_.end())
            t.fn = asm_files_[c->second.first].host, t.off = i64(c->second.second);
        else if (const Entry* e = lookup(sym); e && e->kind == EntryKind::Var && static_cast<Var*>(e->p)->global)
            t.var = static_cast<Var*>(e->p);
#if FTLC_CUDA
        else if (e && e->kind == EntryKind::Func) {
            t.fn = static_cast<Func*>(e->p), t.c_fn = true;
            if (!t.fn->extern_c)
                if (Func* f = c_function(sym)) t.fn = f;
        }
#else
        else if (e && e->kind == EntryKind::Func) t.fn = static_cast<Func*>(e->p), t.c_fn = true;
#endif
        else if (auto a = asm_symbol_funcs_.find(sym); a != asm_symbol_funcs_.end())
            t.fn = a->second, t.c_fn = true;
        else if (Func* r = runtime_func(name)) t.fn = r, t.c_fn = true;
        else if (parse_setup.main_optional) t.missing = true, prog_.asm_undefs.push_back(sym);
        else fatal(where, "assembly: '{}' is not defined: include its header in one of the C files", name);
        void* p = t.var ? static_cast<void*>(t.var) : t.c_fn ? static_cast<void*>(t.fn) : nullptr;
        auto local = [&](const Vec<Pair<u32, void*>>& v) {
            return any_of(v, [&](auto& e) { return e.second == p; });
        };
        bool internal = (t.c_fn && (t.fn->attrs & FnAttr::Internal)) || local(tu_local_) || local(group_local_);
        if (af.own_labels && p && internal)
            fatal(where, "assembly: '{}' is static in its C file: assembly cannot reach it", name);
        if (t.c_fn) use(t.fn);
        return t;
    };
    auto check = [&](const Target& t, char kind, const String& name) {
        if (t.c_fn && kind != 'j')
            fatal(where, "assembly: the address of function '{}' (FTLC function pointers are not code addresses: "
                  "asm may call a C function, not take its address)", name);
        if (t.fn && kind != 'j' && kind != 'r')
            fatal(where, "assembly: FTLC does not support the absolute address of code label '{}' of another file "
                  "(FTLC places each function itself)", name);
        if (t.var && kind == 'j') fatal(where, "assembly: a jump or call to data '{}'", name);
        if (t.c_fn && t.fn->ty->variadic)
            fatal(where, "assembly: a call of variadic function '{}' (FTLC passes the extra arguments its own way, "
                  "not in SysV's registers)", name);
        auto scalar = [](const Type* p) {
            return p->kind <= TypeKind::Ptr || (p->kind == TypeKind::Ref && !p->copy_in);
        };
        if (t.c_fn && (!scalar(t.fn->ty->base) || !std::ranges::all_of(t.fn->ty->params, scalar)))
            fatal(where, "assembly: a call of '{}', which takes or returns a class, a structure or a 128-bit or x87 "
                  "value (FTLC passes those its own way, not as SysV does)", name);
        if (t.var && (kind == 't') != t.var->tls)
            fatal_printf(where, kind == 't' ? "assembly: '%s@tpoff' of an object that is not thread-local"
                                      : "assembly: thread-local '%s' is addressed by its offset only ('%s@tpoff')",
                  name.c_str(), name.c_str());
    };
    if (af.host) {
        Vec<Program::AsmRef>& refs = prog_.asm_refs[i64(af.code)];
        for (const AsmSymRef& r : af.ext) {
            if (r.kind == 'c') {
                refs.push_back({nullptr, nullptr, r.addend, r.at, 'c'});
                continue;
            }
            if (r.line < af.lines.size()) where = SrcLoc{af.lines[r.line], 1};
            Target t = target(r.name);
            if (t.missing) continue;
            check(t, r.kind, r.name);
            refs.push_back({t.fn, t.var, r.addend + t.off, r.at, r.kind});
        }
        af.host->body = asm_defined_body(af.host, af.code);
    }
    for (const AsmFile::DataRef& d : af.data_refs) {
        if (!d.in) continue;
        SrcLoc at{d.line, 1};
        where = at;
        if (!d.minus.empty()) {
            auto a = af.data.find(d.sym), b = af.data.find(d.minus);
            if (a == af.data.end() || b == af.data.end() || a->second.first != b->second.first)
                fatal(at, "assembly: '{}-{}' is not a difference of two labels of one data block", d.sym,
                      d.minus);
            i64 v = i64(a->second.second) - i64(b->second.second) + d.addend;
            for (int k = 0; k < d.width; ++k) d.in->data()[d.at + usize(k)] = u8(v >> (8 * k));
            continue;
        }
        Target t = target(d.sym);
        if (t.missing) continue;
        if (t.fn) fatal(at, "assembly: the address of code '{}' in data (FTLC function pointers are not code addresses)", d.sym);
        if (d.width != 8)
            fatal(at, "assembly: the address of '%s' needs 8 bytes (.quad), not %d", d.sym.c_str(), d.width);
        check(t, 'q', d.sym);
        d.in->relocs().push_back({u32(d.at), -1, t.var, t.off + d.addend});
    }
}

Stmt* Parser::asm_defined_body(Func* f, usize code) {
    Type* rt = f->ty->base;
    if (rt->is_vector()) fatal(f->loc, "a function defined by asm cannot return a vector");
    for (Type* p : f->ty->params)
#if FTLC_CUDA
        if (p->kind == TypeKind::Ref && p->copy_in && !converts_classes_)
#else
        if (p->kind == TypeKind::Ref && p->copy_in)
#endif
            fatal(f->loc, "a function defined by asm cannot take a class by value");
    Expr* call = mk(ExprKind::Syscall, long_type, f->loc);
    call->ival = asm_imm(AsmOp::NakedBlob, i64(code));
    Stmt* s = mk_stmt(rt->kind == TypeKind::Void ? StmtKind::Expr : StmtKind::Return, f->loc);
    s->expr = rt->is_aggregate() ? deref(cast(call, ptr(rt)), f->loc) : cast(call, rt);
    Stmt* b = block_of({s}, f->loc);
    f->attrs |= FnAttr::Naked;
    return b;
}

Stmt* Parser::naked_body(Func* f) {
    SrcLoc loc = peek().loc();
    expect(Tok::LBrace);
    String text;
    while (!accept(Tok::RBrace)) {
        if (!is_ident(S_asm) && !is_ident(S___asm__) && !is_ident(S___asm))
            fatal(peek().loc(), "the body of a naked function can contain only basic asm statements");
        next();
        while (is(Tok::KwVolatile) || is_ident(S___volatile__)) next();
        expect(Tok::LParen);
        while (is(Tok::StrLit)) text += lx_.strings[next().str];
        if (!is(Tok::RParen)) fatal(peek().loc(), "the asm of a naked function cannot have operands");
        next();
        expect(Tok::Semi);
        text += "\n";
    }
    if constexpr (!target_is_x64) fatal(loc, "naked functions for target {} are not supported by FTLC yet",
                                        target_name());
    String out;
    asm_directives(text, loc);
    if (String err = assemble_att(text, out); !err.empty())
        fatal(loc, "cannot assemble this asm in a naked function: {}", err);
    lx_.strings.push_back(std::move(out));
    return asm_defined_body(f, lx_.strings.size() - 1);
}

void Parser::temp_dtor(Var* t) {
    if (cxx() && elem_needs_dtor(t->ty)) temps_.push_back(t);
}

Expr* Parser::cond_temps(usize mark, Expr* c) {
    if (temps_.size() <= mark || c->ty->kind == TypeKind::Void) return c;
    Var* v = new_temp(c->ty, c->loc);
    Expr* set = assign(var_ref(v, c->loc), c);
    Expr* d = flush_temps(mark);
    return comma(comma(set, d), var_ref(v, c->loc));
}

Expr* Parser::if_flag(Var* flag, Expr* d, SrcLoc loc) {
    return cond_of({void_type, bin(ExprKind::Ne, cmp_type(), var_ref(flag, loc), int_lit(0, int_type)),
                    cast(d, void_type), cast(int_lit(0, int_type), void_type)}, loc);
}

Expr* Parser::temp_destroy(Var* t) {
    if (t->alias || t->in_return_slot || t->no_dtor) return nullptr;
    Expr* d = t->ty->kind == TypeKind::Array ? destroy_var(t)->expr : destroy_any(var_ref(t, t->loc));
    if (d && t->dtor_flag()) d = if_flag(t->dtor_flag(), d, t->loc);
    return d;
}

static u8 exc_no_dtor(const Var* t, const Func* fn) {
    if (t->no_dtor != Var::stolen) return t->no_dtor;
    return fn && std::find(fn->locals.rbegin(), fn->locals.rend(), t) != fn->locals.rend() ? 0 : 1;
}

Expr* Parser::flush_temps_slow(usize mark) {
    Expr* seq = nullptr;
    usize n_calls = exc_calls_.size();
    usize first = fn_exc_from(n_calls);
    for (usize i = temps_.size(); i-- > mark;) {
        usize before = exc_calls_.size();
        seq = comma(seq, temp_destroy(temps_[i]));
        for (usize k = before; k < exc_calls_.size() && i > mark; ++k) {
            if (exc_calls_[k].fn != fn_) continue;
            Expr* rest = nullptr;
            Override no_check(no_exc_check_, true);
            for (usize j = i; j-- > mark;) rest = comma(rest, temp_destroy(temps_[j]));
            if (rest) exc_calls_[k].call->b = comma(rest, exc_calls_[k].call->b);
        }
    }
    exc_calls_.resize(n_calls);
    if (fn_) fn_->exc_first = 0;
    Vec<Pair<bool, Expr*>> made;
    auto exc_temp = [&](usize i) {
        if (i - mark >= made.size()) made.resize(i - mark + 1);
        auto& [built, d] = made[i - mark];
        if (!built) {
            Var* t = temps_[i];
            Override owns(t->no_dtor, exc_no_dtor(t, fn_));
            built = true, d = temp_destroy(t);
        }
        return d;
    };
    for (usize k = first; k < exc_calls_.size(); ++k) {
        ExcCall r = exc_calls_[k];
        if (r.fn == fn_) {
            if (r.temps > mark || r.inner) {
                Override no_check(no_exc_check_, true);
                Expr* d = r.inner;
                usize end = min(r.temps, temps_.size()), split = std::clamp(r.outer, mark, end);
                for (usize i = end; i-- > split;) d = comma(d, exc_temp(i));
                Expr* after = nullptr;
                for (usize i = split; i-- > mark;) after = comma(after, exc_temp(i));
                for (usize e = il_elems_.size(); e-- > 0;) {
                    const IlElem& x = il_elems_[e];
                    auto at = [&](Var* v) {
                        for (usize i = mark; i < temps_.size(); ++i)
                            if (temps_[i] == v) return i;
                        return SIZE_MAX;
                    };
                    usize ti = at(x.temp), ai = at(x.arr);
                    bool after = ai != SIZE_MAX ? ai >= end : contains(il_extended_, x.arr);
                    if (ti < end && after && !x.arr->dtor_flag() && (k < x.calls_from || k >= x.calls_to))
                        d = comma(
                            d, destroy_any(index(var_ref(x.arr, x.arr->loc), int_lit(x.k, long_type), x.arr->loc))
                        );
                }
                if (d) r.call->b = comma(d, r.call->b);
                if (after && r.slot) *r.slot = *after;
            }
            exc_calls_[k].fn = nullptr;
        }
    }
    while (!exc_calls_.empty() && !exc_calls_.back().fn) exc_calls_.pop_back();
    if (mark == 0) {
        il_elems_.clear();
        il_nested_.clear();
        il_extended_.clear();
    }
    if (temps_.size() > mark) temps_.resize(mark);
    return seq;
}

Expr* Parser::flush_inner_temps(usize mark) {
    Expr* seq = nullptr;
    usize n_calls = exc_calls_.size();
    for (usize i = temps_.size(); i-- > mark;) seq = comma(seq, temp_destroy(temps_[i]));
    exc_calls_.resize(n_calls);
    for (usize k = fn_exc_from(exc_calls_.size()); k < exc_calls_.size(); ++k) {
        ExcCall& r = exc_calls_[k];
        if (r.fn != fn_ || r.temps <= mark) continue;
        Expr* d = nullptr;
        Override no_check(no_exc_check_, true);
        for (usize i = min(r.temps, temps_.size()); i-- > mark;) {
            Override owns(temps_[i]->no_dtor, exc_no_dtor(temps_[i], fn_));
            d = comma(d, temp_destroy(temps_[i]));
        }
        r.inner = comma(r.inner, d);
        r.temps = mark;
    }
    temps_.resize(mark);
    return seq;
}

Expr* Parser::arm_flags(Expr* sel, usize a0, usize a1, usize b0, usize b1) {
    if (!cxx() || !fn_ || (a1 <= a0 && b1 <= b0)) return sel;
    SrcLoc loc = sel->loc;
    Var* fa = new_temp(int_type, loc);
    Var* fb = new_temp(int_type, loc);
    Expr* seq = assign(var_ref(fa, loc), cast(bin(ExprKind::Ne, cmp_type(), sel, int_lit(0, int_type)), int_type));
    seq = comma(
        seq,
        assign(var_ref(fb, loc), cast(bin(ExprKind::Eq, cmp_type(), var_ref(fa, loc), int_lit(0, int_type)), int_type))
    );
    auto mark = [&](usize from, usize to, Var* f) {
        for (usize i = from; i < to && i < temps_.size(); ++i) {
            Var* t = temps_[i];
            if (!t->dtor_flag()) {
                t->rare.own().dtor_flag = f;
                continue;
            }
            Expr* keep = cond_of({int_type, bin(ExprKind::Ne, cmp_type(), var_ref(f, loc), int_lit(0, int_type)),
                var_ref(t->dtor_flag(), loc), int_lit(0, int_type)}, loc);
            seq = comma(seq, assign(var_ref(t->dtor_flag(), loc), keep));
        }
    };
    mark(a0, a1, fa);
    mark(b0, b1, fb);
    return comma(seq, bin(ExprKind::Ne, cmp_type(), var_ref(fa, loc), int_lit(0, int_type)));
}

void Parser::register_live(Var* v) {
    if (!cxx()) return;
    Type* t = v->ty->elem();
    if (elem_needs_dtor(t)) live_.push_back({v, depth()});
}

void Parser::extend_temp(Expr* x, usize tmark) {
    x = temp_root(x, tmark);
    if (!x || x->kind != ExprKind::Var) return;
    for (usize ti = temps_.size(); ti-- > tmark;)
        if (temps_[ti] == x->var) {
            for (usize k = fn_exc_from(exc_calls_.size()); k < exc_calls_.size(); ++k)
                if (ExcCall& r = exc_calls_[k]; r.fn == fn_ && r.temps > ti) {
                    --r.temps;
                    Override no_check(no_exc_check_, true);
                    if (Expr* d = temp_destroy(x->var)) r.call->b = comma(d, r.call->b);
                }
            temps_.erase(temps_.begin() + ti);
            register_live(x->var);
            return;
        }
}

Expr* Parser::temp_root(Expr* x, usize tmark) {
    bool member = false;
    auto array_of = [](Expr* e) -> Expr* {
        if (!e) return nullptr;
        if (e->ty->kind == TypeKind::Array) return e;
        if ((e->kind == ExprKind::Cast || e->kind == ExprKind::AddrOf) && e->a && e->a->ty->kind == TypeKind::Array) {
            e = e->a;
            while (e->kind == ExprKind::Comma && e->b->ty->kind == TypeKind::Array) e = e->b;
            return e;
        }
        return nullptr;
    };
    for (;;) {
        if (x && x->kind == ExprKind::Deref && x->a && x->a->kind == ExprKind::Add) {
            Expr* arr = array_of(x->a->a);
            if (!arr) arr = array_of(x->a->b);
            if (arr && (arr->kind == ExprKind::Member || arr->kind == ExprKind::Var
                        || (arr->kind == ExprKind::Deref && arr->a->kind == ExprKind::Add))) {
                x = arr, member = true;
                continue;
            }
        }
        if (x && x->kind == ExprKind::Deref && x->a && x->a->kind == ExprKind::Cond && x->a->b && x->a->c) {
            for (Expr* arm : {x->a->b, x->a->c})
                extend_temp(arm->ty->is_ptr() && (arm->kind == ExprKind::Add || arm->kind == ExprKind::Cond)
                                ? un(ExprKind::Deref, arm->ty->base, arm) : arm, tmark);
            return nullptr;
        }
        if (!member && x && x->kind == ExprKind::Comma && x->a->kind == ExprKind::Assign && x->a->a->kind == ExprKind::Var
            && x->b->kind == ExprKind::Deref && x->b->a->kind == ExprKind::Var && x->b->a->var == x->a->a->var) {
            x = x->a->b;
            continue;
        }
        if (x && x->kind == ExprKind::Deref && x->a && x->a->kind == ExprKind::Cast && x->a->a
            && x->a->a->kind == ExprKind::Add && x->a->a->a->kind == ExprKind::Cast) {
            Expr* o = x->a->a->a->a;
            while ((o->kind == ExprKind::Cast && o->a->ty->is_ptr()) || o->kind == ExprKind::Comma)
                o = o->kind == ExprKind::Comma ? o->b : o->a;
            if (o->kind == ExprKind::AddrOf) {
                x = o->a, member = true;
                continue;
            }
        }
        if (member && x && !qual_prvalue_.empty() && qual_prvalue_.contains(x)) {
            Expr* o = x->a;
            while ((o->kind == ExprKind::Cast && o->a->ty->is_ptr()) || o->kind == ExprKind::Comma
                   || (o->kind == ExprKind::Add && o->a->ty->is_ptr() && !o->b->ty->is_ptr()))
                o = o->kind == ExprKind::Comma ? o->b : o->a;
            if (o->kind == ExprKind::AddrOf) {
                x = o->a;
                continue;
            }
        }
        if (!member && x && x->kind == ExprKind::Add && x->ty->is_ptr() && x->b->kind == ExprKind::Int && x->a->ty->is_ptr()) {
            x = un(ExprKind::Deref, x->a->ty->base, x->a);
            continue;
        }
        if (!(x && (x->kind == ExprKind::Comma || (x->kind == ExprKind::Member && x->ty->kind != TypeKind::Ref)
                 || (!member && (x->kind == ExprKind::Deref || (x->kind == ExprKind::Cast && x->ty->is_ptr())) && x->a
                     && (x->a->kind == ExprKind::AddrOf || x->a->kind == ExprKind::Cast || x->a->kind == ExprKind::Comma
                         || (x->a->kind == ExprKind::Add && x->a->b->kind == ExprKind::Int
                             && (x->a->a->kind == ExprKind::AddrOf || x->a->a->kind == ExprKind::Comma))))
                 || (!member && x->kind == ExprKind::AddrOf))))
            break;
        member |= x->kind == ExprKind::Member;
        x = x->kind == ExprKind::Comma ? x->b : x->a;
    }
    return x;
}

Stmt* Parser::destroy_var(Var* v) {
    SrcLoc loc = v->loc;
    if (v->ty->is_owning()) return expr_stmt(destroy_any(var_ref(v, loc)), loc);
    if (v->ty->is_struct()) {
        Stmt* s = expr_stmt(destroy(var_ref(v, loc), false), loc);
        s->var = v;
        return s;
    }
    return expr_stmt(flat_array_call(v, true, loc), loc);
}
Expr* Parser::flat_array_call(Var* v, bool destroy, SrcLoc loc) {
    Type* t = v->ty;
    i64 n = 1;
    while (t->kind == TypeKind::Array) {
        n *= t->count;
        t = t->base;
    }
    Expr* first = cast(addr_of(var_ref(v, loc)), ptr(t));
    return call(array_helper(t, destroy), {first, int_lit(n, long_type)}, loc);
}
#if FTLC_CUDA
Expr* Parser::vla_elems_call(Var* v, bool destroy, SrcLoc loc, i64 from) {
#else
Expr* Parser::vla_elems_call(Var* v, bool destroy, SrcLoc loc) {
#endif
    Type* ty = vla_types_[v];
    Expr* n = binary(ExprKind::Div, cast(size_expr(ty), long_type), int_lit(ty->elem()->size, long_type), loc);
#if FTLC_CUDA
    Expr* first = cast(var_ref(v, loc), ptr(ty->elem()));
    if (from) {
        const i64 skip = from * (ty->base->size / ty->elem()->size);
        first = addr_of(index(first, int_lit(skip, long_type), loc));
        n = binary(ExprKind::Sub, n, int_lit(skip, long_type), loc);
    }
    return call(array_helper(ty->elem(), destroy), {first, n}, loc);
}
Expr* Parser::vla_storage(Type* ty, u32 align, SrcLoc loc) {
    for (Type* t = ty; t; t = t->kind == TypeKind::Array ? t->base : nullptr) align = max<u32>(align, t->align);
    Expr* bytes = cast(size_expr(ty), long_type);
    Expr* storage = align > 16 ? rt_call("__ftl_alloc_aligned", {int_lit(align, long_type, loc), bytes}, loc)
                               : rt_call(HookId::rt_alloc, {bytes}, loc);
    return cast(storage, ptr(ty->base));
}
Expr* Parser::vla_copy(Var* v, Expr* from, SrcLoc loc) {
    Type* ty = vla_types_[v];
    if (from->ty == void_type) return from;
    Type* elem = Types::unqual(ty->elem());
    const bool is_const = copy_takes_const(elem);
    if (cxx() && elem->is_class() && special_deleted(elem, true, false))
        fatal(loc, "an OpenMP region or task needs its own copy of an array, but '{}' cannot be copied",
              Types::display(elem));
    Expr* bytes = cast(size_expr(ty), long_type);
    if (!cxx() || trivial_copy_type(elem))
        return rt_call("memcpy", {cast(var_ref(v, loc), ptr(void_type)), cast(from, ptr(void_type)), bytes}, loc);
    Expr* n = binary(ExprKind::Div, bytes, int_lit(elem->size, long_type), loc);
    Type* source = ptr(is_const ? Types::qual(elem, Type::cv_const) : elem);
    return call(copy_array_helper(elem, true, false, is_const),
                {cast(var_ref(v, loc), ptr(elem)), cast(from, source), n}, loc);
#else
    return call(array_helper(ty->elem(), destroy), {cast(var_ref(v, loc), ptr(ty->elem())), n}, loc);
#endif
}

Stmt* Parser::destroy_live(const LiveObj& o) {
    if (!o.cleanup && o.v->dtor_flag() && o.v->is_temp) {
        Stmt* s = destroy_var(o.v);
        s->expr = if_flag(o.v->dtor_flag(), s->expr, o.v->loc);
        return s;
    }
    if (!o.cleanup) return destroy_var(o.v);
    if (!vla_types_.contains(o.v))
        return expr_stmt(call(o.v->cleanup(), {addr_of(var_ref(o.v, o.v->loc))}, o.v->loc), o.v->loc);
    Expr* c = nullptr;
    if (Func* f = o.v->cleanup(); f && !f->ty->params.empty())
        c = call(f, {cast(var_ref(o.v, o.v->loc), f->ty->params[0])}, o.v->loc);
    if (cxx() && elem_needs_dtor(vla_types_[o.v]->elem())) {
        Expr* d = vla_elems_call(o.v, true, o.v->loc);
        c = comma(c, o.v->dtor_flag() ? if_flag(o.v->dtor_flag(), d, o.v->loc) : d);
    }
    return expr_stmt(comma(c, rt_call("free", {cast(var_ref(o.v, o.v->loc), ptr(void_type))}, o.v->loc)), o.v->loc);
}

void Parser::emit_destroys(u32 above, bool pop, Vec<Stmt*>& out) {
    usize i = live_.size();
    usize end = i;
    while (i > live_floor_ && live_[i - 1].depth > above) --i;
    if (i == end) return;
    Vec<LiveObj> dying(live_.begin() + i, live_.end());
    for (usize k = dying.size(); k-- > 0;) {
        live_.resize(i + k);
#if FTLC_CUDA
        if (!dying[k].exc_only)
            out.push_back(outside_tries(tries_opened_after(i + k), [&] { return destroy_live(dying[k]); }));
#else
        if (!dying[k].exc_only) out.push_back(destroy_live(dying[k]));
#endif
    }
    if (!pop) live_.insert(live_.end(), dying.begin(), dying.end());
}

Var* Parser::add_local(u32 name, Type* ty, SrcLoc loc) {
    Var* v = self_decl_ && self_decl_->name == name && self_decl_fn_ == fn_ && self_decl_depth_ == depth()
        ? self_decl_
        : new_var(name, ty);
    v->loc = loc;
    if (!lx_.asm_regs.empty() && !in_runtime())
        if (auto it = lx_.asm_regs.find(u64{name} << 32 | loc.line); it != lx_.asm_regs.end()) {
            String r = it->second;
            ascii_lower(r);
            if (!r.empty() && r[0] == '%') r.erase(0, 1);
            int num = 0, cls = 0;
            bool apx = r.size() >= 3 && r[0] == 'r' && (r[1] == '1' || r[1] == '2' || r[1] == '3') && r[2] >= '0'
                && r[2] <= '9' && (r.size() == 3 || std::strchr("dwb", r[3]));
            if (!apx && r != "ah" && r != "bh" && r != "ch" && r != "dh" && !att_register(r, num, cls))
                error(loc, "invalid register name for '{}'", interner().name(name));
        }
    if (v != self_decl_) fn_->locals.push_back(v);
    if (ty->size > 4096 && !prog_.memset && !in_runtime()) prog_.memset = rt("memset");
    if (v == self_decl_) {
        self_decl_ = nullptr;
        v->ty = ty;
        return v;
    }
    declare(name, EntryKind::Var, v, 0, loc);
    return v;
}

bool Parser::lib_tuple_like(Type* t) const {
    const StructDef* sd = t->is_struct() ? t->sd : nullptr;
    return sd && sd->tmpl && sd->tmpl->runtime
        && (sd->field_pack || is_hook(sd->tmpl->name, HookId::lib_pair) || is_hook(sd->tmpl->name, HookId::lib_array));
}

bool Parser::tuple_like(Type* t, u8 cv) {
    t = Types::unqual(t);
    if (!t->is_struct() || lib_tuple_like(t)) return false;
    TemplateDef* td = named_template("tuple_size");
    if (!td) return false;
    if (auto c = cv ? td->class_inst.find(type_key(Types::qual(t, cv))) : td->class_inst.end();
        c != td->class_inst.end() && c->second->is_struct() && c->second->sd->complete)
        return true;
    auto it = td->class_inst.find(type_key(t));
#if FTLC_CUDA
#endif
    if (it != td->class_inst.end()) return it->second->is_struct() && it->second->sd->complete;
#if FTLC_CUDA
    return any_of(td->partials, [&](TemplateDef* ps) {
#else
    for (TemplateDef* ps : td->partials) {
#endif
        Vec<TArg> out;
#if FTLC_CUDA
        return !partial_hidden(ps) && match_partial(td, ps, {{t, 0}}, out);
    });
#else
        if (match_partial(td, ps, {{t, 0}}, out)) return true;
    }
    return false;
#endif
}

const Vec<u32>* Parser::static_binding(usize at) {
    if (sb_inner_) return sb_inner_ = false, nullptr;
    if (!cxx() || toks_[at].kind != Tok::LBrack) {
        auto it = sb_rewritten_.find(u32(at));
        return it != sb_rewritten_.end() ? &it->second : nullptr;
    }
    usize save = pos_;
    pos_ = at;
    Vec<u32> names = binding_names();
    usize end = pos_;
    pos_ = save;
    usize n = names.size();
    Token t = toks_[at];
    for (usize k = 0; k < end - at; ++k) {
        Token& d = toks_[at + k];
        u32 line = d.line, col = d.col;
        d = t;
        d.line = line, d.col = col;
        d.kind = k < n ? Tok::LParen : k == n ? Tok::Ident : Tok::RParen;
        d.ival = 0;
        if (k == n) d.sym = interner().intern("__sb." + std::to_string(at));
    }
    link_brackets(&toks_[at], end - at);
    return &(sb_rewritten_[u32(at)] = std::move(names));
}

void Parser::expand_binding_pack(Vec<u32>& names, i64 elems) {
    for (usize i = 0; i < names.size(); ++i) {
        String s(interner().name(names[i]));
        if (!s.ends_with("#-1")) continue;
        u32 sym = interner().intern(s.substr(0, s.size() - 3));
        Vec<u32> all(names.begin(), names.begin() + i);
        for (i64 k = 0, n = elems - i64(names.size() - 1); k < n; ++k) all.push_back(pack_elem_sym(sym, int(k)));
        all.insert(all.end(), names.begin() + i + 1, names.end());
        names = std::move(all);
        declare_pack(sym);
        return;
    }
}

void Parser::bind_names(Var* obj, const Vec<u32>& written, Vec<Stmt*>& out, SrcLoc loc, bool global) {
    Vec<u32> names = written;
    auto add_local = [&](u32 name, Type* ty, SrcLoc at) {
        if (!global) return Parser::add_local(name, ty, at);
        String gn(interner().name(name));
        if (depth()) gn += "." + std::to_string(static_counter_++);
        Var* g = new_global(gn, ty);
        g->tls = obj->tls;
        declare(name, EntryKind::Var, g, 0, at);
        return g;
    };
    Expr* o = var_ref(obj, loc);
    bool by_ref = obj->ty->kind == TypeKind::Ref;
    bool named_const = by_ref ? (obj->ty->pcv & Type::cv_const) : (obj->cv & Var::obj_const);
    u8 ecv = cxx() && (obj_const(o) || named_const) ? Type::cv_const : 0;
    if (o->ty->is_struct() && tuple_like(o->ty, ecv)) {
        auto has_member_get = [&](auto& self, const StructDef* sd) -> bool {
            return any_of(sd->member_templates, [&](TemplateDef* m) {
                const Token& first = toks_[m->pos];
                return (m->name == S_get) && !(first.kind == Tok::Ident && (first.sym == S_friend))
                    && !m->params.empty() && !m->params[0].is_type && !m->params[0].is_template;
            }) || any_of(sd->bases, [&](const BaseSpec& b) { return b.ty->sd && self(self, b.ty->sd); });
        };
        bool member_get = has_member_get(has_member_get, o->ty->sd);
        bool xv = cxx() && !in_runtime() && !(obj->ty->kind == TypeKind::Ref && !obj->ty->rref);
        int n = hidden_counter_++;
        u32 hid = interner().intern("__sb" + std::to_string(n));
        declare(hid, EntryKind::Var, obj, 0, loc);
        u32 adl_get = 0;
        const Entry* ge = member_get ? nullptr : lookup_in(o->ty->sd->ns, S_get);
        if (ge && (ge->kind == EntryKind::Func || ge->kind == EntryKind::Template)) {
            adl_get = interner().intern("__sbget" + std::to_string(n));
            declare(adl_get, ge->kind, ge->p, ge->value, loc);
        }
        for (usize i = 0; i < names.size(); ++i) {
            Vec<Token> tk;
            Token t = toks_[pos_ > 0 ? pos_ - 1 : 0];
            auto ident = [&](StringView n) {
                t.kind = Tok::Ident;
                t.sym = interner().intern(n);
                tk.push_back(t);
            };
            auto punct = [&](Tok k) {
                t.kind = k;
                t.ival = 0;
                tk.push_back(t);
            };
            auto e_tokens = [&] {
                if (!xv) return ident(interner().name(hid));
                ident("std"), punct(Tok::ColonColon), ident("move"), punct(Tok::LParen);
                ident(interner().name(hid)), punct(Tok::RParen);
            };
            if (member_get) {
                e_tokens();
                punct(Tok::Dot);
            }
            ident(adl_get ? interner().name(adl_get) : "get");
            punct(Tok::Lt);
            t.kind = Tok::IntLit;
            t.ival = i64(i);
            t.suffix = 0;
            tk.push_back(t);
            punct(Tok::Gt);
            punct(Tok::LParen);
            if (!member_get) e_tokens();
            punct(Tok::RParen);
            Expr* m = parse_synthetic(tk, false);
            Stmt* d = mk_stmt(StmtKind::Decl, loc);
            Type* ti = nullptr;
            if (TemplateDef* te = named_template("tuple_element")) {
                Type* inst = instantiate_class(te, {TArg{nullptr, i64(i)}, TArg{Types::qual(o->ty, ecv), 0}});
                if (inst && inst->is_struct()) {
                    complete_lazy(inst);
                    ti = inst->sd->nested_named(interner().intern("type"));
                }
            }
            Type* tv = ti && ti->kind == TypeKind::Ref ? ti->base : ti;
            if (ti && (ti->kind != TypeKind::Ref || tv->is_scalar())
                && !same_type(Types::unqual(tv), Types::unqual(m->ty))) {
                Var* r = add_local(names[i], ti == tv ? ti : Types::unqual(tv), loc);
                r->rare.own().sb_decl_ty = ti;
                d->var = r;
                d->expr = r->ty->is_class() ? init_object(r, m, loc) : assign(var_ref(r, loc), m);
                if (!global) register_live(r);
                else d->expr = register_static_dtor(r, d->expr, loc);
            } else if (ti && m->is_lvalue() && ref_binds_converted(tv, m)) {
                Var* r = add_local(names[i], ti, loc);
                r->rare.own().sb_decl_ty = ti;
                d->var = r;
                usize tmark = temps_.size();
                Expr* p = bind_reference(ti, m);
                Expr* t = comma_last(p);
                extend_temp(t->kind == ExprKind::AddrOf ? t->a : t, tmark);
                d->expr = bin(ExprKind::Assign, r->ty, var_node(r, r->ty, loc), p);
            } else if (m->is_lvalue()) {
                Var* r = add_local(names[i], Types::ref(tv && same_type(Types::unqual(tv), Types::unqual(m->ty)) ? tv : m->ty), loc);
                r->rare.own().sb_decl_ty = ti ? ti : m->ty;
                d->var = r;
                Expr* ve = var_node(r, r->ty, loc);
                d->expr = bin(ExprKind::Assign, r->ty, ve, addr_of(m));
            } else {
                Var* r = add_local(names[i], tv ? tv : m->ty, loc);
                if (ti) r->rare.own().sb_decl_ty = ti;
                d->var = r;
                d->expr = r->ty->is_class() ? init_object(r, m, loc) : assign(var_ref(r, loc), m);
                if (!global) register_live(r);
                else d->expr = register_static_dtor(r, d->expr, loc);
            }
            out.push_back(global ? expr_stmt(d->expr, loc) : d);
        }
        return;
    }
    auto named_fields = [](const Type* t) { return any_of(t->sd->fields, [](const Field& f) { return f.name != 0; }); };
    if (cxx() && o->ty->is_class() && !named_fields(o->ty)) {
        auto with_fields = [&](auto& self, const Type* t) -> Type* {
            for (const BaseSpec& b : t->sd->bases)
                if (Type* r = named_fields(b.ty) ? b.ty : self(self, b.ty)) return r;
            return nullptr;
        };
        if (Type* ft = with_fields(with_fields, o->ty)) {
            ft = qual(ft, o->ty->cv);
            o = un(ExprKind::Deref, ft, upcast(addr_of(o), ft, true));
        }
    }
    u8 acv = 0;
    const TemplateDef* otd = o->ty->is_struct() ? o->ty->sd->tmpl : nullptr;
    if (o->ty->is_struct() && o->ty->sd->fields.size() == 1 && o->ty->sd->fields[0].ty->kind == TypeKind::Array
        && (is_gnu_vector(o->ty) || is_cxx_gvec(o->ty)
            || (otd && otd->runtime && is_hook(otd->name, HookId::lib_array)))) {
        acv = o->ty->sd->fields[0].is_const ? Type::cv_const : 0;
        o = member(o, o->ty->sd->fields[0].offset, o->ty->sd->fields[0].ty);
    }
    if (o->ty->kind == TypeKind::Array) acv |= o->ty->base->cv;
    i64 elems = -1;
    if (o->ty->kind == TypeKind::Array) elems = o->ty->count;
    else if (o->ty->is_class())
        elems = count_if(o->ty->sd->fields, [](const Field& f) { return f.name != 0; });
    if (elems >= 0) expand_binding_pack(names, elems);
    auto poison_names = [&] { for (u32 n : names) poison_.push_back({n, diag_errors() + 1, poison_inst()}); };
    if (cxx() && elems >= 0 && i64(names.size()) != elems && !in_runtime()) {
        poison_names();
        fatal(loc, "%s%d name%s provided for structured binding; '%s' has %lld element%s",
              i64(names.size()) < elems ? "only " : "", int(names.size()),
              names.size() == 1 ? "" : "s", Types::display(o->ty).c_str(), static_cast<long long>(elems),
              elems == 1 ? "" : "s");
    }
    for (usize i = 0; i < names.size(); ++i) {
        Expr* m;
        if (o->ty->kind == TypeKind::Array) {
            m = index(o, int_lit(i64(i), long_type), loc);
        } else if (o->ty->is_class()) {
            if (w_ufield_ && i == 0) uf_all_read_.push_back(o->ty->sd);
            const Field& f = o->ty->sd->fields[i];
            if (f.bit_width || obj->global) {
                Var* b = new_var(names[i], f.ty);
                b->rare.own().bf_obj = obj;
                b->rare.own().bf = &f;
                u8 add = cxx() && !f.is_mutable && (obj_const(o) || named_const) ? Type::cv_const : 0;
                if (cxx() && (obj_vol(o) || (by_ref ? (obj->ty->pcv & Type::cv_volatile) : (obj->cv & Var::obj_vol))))
                    add |= Type::cv_volatile;
                if (add) b->rare.own().sb_decl_ty = Types::qual(f.ty, f.ty->cv | add);
                declare(names[i], EntryKind::Var, b, 0, loc);
                continue;
            }
            m = member(o, f);
            if (f.ty->kind == TypeKind::Ref) m = un(ExprKind::Deref, Types::pointee(f.ty), m);
        } else {
            poison_names();
            fatal(loc, "cannot decompose '{}'", Types::display(o->ty));
        }
        Var* r = add_local(names[i], ref_cv(m->ty, cxx() && obj_const(m) ? Type::cv_const : 0), loc);
        bool mut = o->ty->is_struct() && o->ty->sd->fields[i].is_mutable;
        bool ocv = cxx() && ((!mut && (obj_const(m) || named_const))
                             || (o->ty->is_struct() && o->ty->sd->fields[i].is_const));
        r->rare.own().sb_decl_ty = o->ty->is_struct() && o->ty->sd->fields[i].ty->kind == TypeKind::Ref
            ? o->ty->sd->fields[i].ty
            : Types::qual(m->ty, (ocv ? Type::cv_const : 0) | acv);
        Stmt* d = decl_stmt(r, loc);
        Expr* ve = var_node(r, r->ty, loc);
        d->expr = bin(ExprKind::Assign, r->ty, ve, addr_of(m));
        out.push_back(global ? expr_stmt(d->expr, loc) : d);
    }
}

u32 Parser::anon_union_name(const DeclSpec& ds) {
    if (!cxx() || !is(Tok::Semi) || ds.is_typedef || !ds.ty || !ds.ty->is_struct() || !ds.ty->sd->is_union
        || interner().name(ds.ty->sd->name) != "__anon_struct" || in_runtime())
        return 0;
    return interner().intern("__anon_union." + std::to_string(hidden_counter_++));
}

void Parser::bind_anon_union(Var* v, SrcLoc loc) {
    for (const Field& f : v->ty->sd->fields) {
        if (!f.name || interner().name(f.name).starts_with("__")) continue;
        Var* b = new_var(f.name, f.ty);
        b->rare.own().bf_obj = v;
        b->rare.own().bf = &f;
        declare(f.name, EntryKind::Var, b, 0, loc);
    }
}

Vec<u32> Parser::binding_names() {
    expect(Tok::LBrack);
    Vec<u32> names;
    do {
        bool pack = cxx() && accept(Tok::Ellipsis);
        u32 sym = expect(Tok::Ident).sym;
        names.push_back(pack ? pack_elem_sym(sym, -1) : sym);
    } while (accept(Tok::Comma));
    expect(Tok::RBrack);
    return names;
}

Expr* Parser::sb_array_copy(Var* hidden, Expr* init, bool copy_init, SrcLoc loc) {
    Type* et = init->ty->base;
    if (!et->is_struct() || !needs_construction(et) || !init->is_lvalue() || init->ty->count <= 0)
        return copy_array(var_ref(hidden, loc), init, loc, true);
    bool xv = init->xvalue || comma_last(init)->xvalue;
    Var* src = new_temp(ptr(et), loc);
    Expr* seq = assign(var_ref(src, loc), cast(addr_of(init), ptr(et)));
    for (i64 k = 0; k < init->ty->count; ++k) {
        Expr* el = index(var_ref(hidden, loc), int_lit(k, long_type), loc);
        Vec<Expr*> one{index(var_ref(src, loc), int_lit(k, long_type), loc)};
        one[0]->xvalue = xv;
        Expr* c = construct(et, el, one, loc, copy_init ? InitKind::Copy : InitKind::Direct);
        if (!c) return bin(ExprKind::Assign, init->ty, var_ref(hidden, loc), init);
        seq = comma(seq, c);
    }
    return seq;
}

Expr* Parser::freeze_vla_bounds(Type* ty, SrcLoc loc) {
    Expr* pre = nullptr;
    for (Type* t = ty; t->is_ptr() || t->kind == TypeKind::Array; t = t->base)
        if (t->kind == TypeKind::Array && t->vla() && t->vla()->kind != ExprKind::Int
            && !(t->vla()->kind == ExprKind::Var && t->vla()->var->is_temp)) {
            Var* b = new_temp(long_type, loc);
            pre = comma(pre, assign(var_ref(b, loc), cast(t->vla(), long_type)));
            t->set_vla(var_ref(b, loc));
        }
    return pre;
}

Var* Parser::outer_var(u32 sym, u32 ns, Type* ty, bool tls, bool is_const, SrcLoc loc, bool undef, bool hide) {
    Var* g = unit_hidden_vars_.empty() ? nullptr : unhide_var(sym, ns);
    if (!g) {
        g = arena().make<Var>();
        g->name = sym;
        g->ty = ty;
        g->loc = loc;
        g->global = true;
        g->tls = tls;
        g->is_const = is_const;
        g->undefined = undef;
        g->data().assign(ty->size, 0);
        prog_.globals.push_back(g);
    }
    if (hide) return unit_hidden_vars_[u64{ns} << 32 | sym] = g;
    if (sym >= table_.size()) table_.resize(sym + 64);
    auto& st = table_[sym];
    forget_lookup(sym);
    usize i = 0;
    while (i < st.size() && st[i].depth == 0) ++i;
    st.insert(st.begin() + i, {EntryKind::Var, 0, g, 0, in_runtime(), ns});
    scopes_[0].push_back(sym);
    return g;
}

Stmt* Parser::local_decl() {
    SrcLoc loc = peek().loc();
    bool cond = exchange(ref_cond_decl_, false);
    usize spec_from = pos_;
    decl_types_lazy_ = cxx() && is(Tok::KwTypedef) && !in_runtime();
    decl_ptr_lazy_ = cxx() && !in_runtime();
    DeclSpec ds = decl_spec();
    decl_types_lazy_ = decl_ptr_lazy_ = false;
    if (ds.is_constinit && !ds.const_kw) ds.is_constexpr = false;
    Override cx_init(c_constexpr_init_, !cxx() && ds.is_constexpr);
    note_spelled_alias(spec_from, ds.ty);
    if (cxx() && is(Tok::LParen) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::RParen
        && peek(3).kind == Tok::Semi && !in_runtime()) [[unlikely]]
        warn_raii_declaration(ds.ty, spec_from);
    if (cxx() && ds.is_auto && (ds.is_static || ds.is_tls)) {
        usize at = pos_ + (is(Tok::Amp) || is(Tok::AmpAmp) ? 1 : 0);
        if (const Vec<u32>* sb = static_binding(at)) {
            Vec<u32> names = *sb;
            pos_ = spec_from;
            sb_inner_ = true;
            Stmt* s = local_decl();
            const Entry* e = lookup(interner().intern("__sb." + std::to_string(at)));
            if (!e || e->kind != EntryKind::Var) fatal(loc, "invalid structured binding declaration");
            Stmt* group = block_of({s}, loc);
            Var* hv = static_cast<Var*>(e->p);
            if (!hv->global || !tuple_like(hv->ty)) {
                bind_names(hv, names, group->list(), loc);
                return group;
            }
            Var* done = new_global("__sb.once." + std::to_string(static_counter_++), int_type);
            done->tls = hv->tls;
            Stmt* once = mk_stmt(StmtKind::If, loc);
            once->expr = bin(ExprKind::Eq, int_type, var_ref(done, loc), int_lit(0, int_type, loc));
            once->body = block_of({expr_stmt(assign(var_ref(done, loc), int_lit(1, int_type, loc)), loc)}, loc);
            bind_names(hv, names, once->body->list(), loc, true);
            group->list().push_back(once);
            return group;
        }
    }
    Stmt* group = mk_stmt(StmtKind::Block, loc);
    u32 anon_u = anon_union_name(ds);
    if (!anon_u && accept(Tok::Semi)) return group;
    if (ds.is_auto && cxx()
        && (is(Tok::LBrack) || ((is(Tok::Amp) || is(Tok::AmpAmp)) && peek(1).kind == Tok::LBrack))) {
        bool rref_decl = is(Tok::AmpAmp);
        bool by_ref = accept(Tok::Amp) || accept(Tok::AmpAmp);
        Vec<u32> names = binding_names();
        usize tmark = temps_.size();
        Expr* init;
        bool copy_init = accept(Tok::Assign);
        if (copy_init) init = initializer();
        else {
            Vec<Expr*> args = is(Tok::LBrace) ? initializer()->args() : parse_args();
            if (args.size() != 1) fatal(loc, "a structured binding needs exactly one initializer, not {}", args.size());
            init = args[0];
        }
        Var* hidden;
        Stmt* d = mk_stmt(StmtKind::Decl, loc);
        u8 hcv = cxx() && (ds.const_kw || ((by_ref || init->ty->kind == TypeKind::Array) && obj_const(init))) ? Type::cv_const : 0;
        if (by_ref) {
            hidden = new_temp(ref_cv(init->ty, hcv), loc);
            if (rref_decl && cxx() && (!lvalue_like(init) || init->xvalue || comma_last(init)->xvalue)) hidden->ty->rref = true;
            Expr* ve = var_node(hidden, hidden->ty, loc);
            Expr* target = materialize(init);
            d->expr = bin(ExprKind::Assign, hidden->ty, ve, addr_of(target));
            extend_temp(target, tmark);
        } else {
            hidden = new_temp(Types::unqual(init->ty), loc);
            if (hcv) hidden->cv = Var::obj_const;
            Vec<Expr*> one{init};
            Expr* direct = !copy_init && init->ty->is_class() && (init->is_lvalue() || init->xvalue)
                    && has_user_ctor(hidden->ty)
                ? construct(hidden->ty, var_ref(hidden, loc), one, loc, InitKind::Direct)
                : nullptr;
            d->expr = direct                        ? direct
                : init->ty->is_class()              ? init_object(hidden, init, loc)
                : init->ty->kind == TypeKind::Array ? sb_array_copy(hidden, init, copy_init, loc)
                                                    : assign(var_ref(hidden, loc), init);
        }
        d->var = hidden;
        group->list().push_back(d);
        if (Expr* t = flush_temps(tmark)) group->list().push_back(expr_stmt(t, loc));
        if (!by_ref) register_live(hidden);
        bind_names(hidden, names, group->list(), loc);
        expect(Tok::Semi);
        return group;
    }
    Type* auto_first = nullptr;
    for (;;) {
        usize tmark = temps_.size();
        usize prv_mark = ref_bound_prv_.size();
        usize arr_rb = usize(-1);
        u32 name;
        SrcLoc dloc = peek().loc();
        Vec<Var*> fparams;
        bool c_const = !cxx() && c_declares_const(pos_, ds.is_const);
        bool ptr_const = false;
        for (usize k = 0; peek(k).kind == Tok::Star;) {
            ptr_const = false;
            for (++k; peek(k).kind == Tok::KwConst || peek(k).kind == Tok::KwVolatile; ++k)
                ptr_const |= peek(k).kind == Tok::KwConst;
        }
        usize dpos = pos_;
        Type* ty = declarator(ds, &name, nullptr);
        if (anon_u) name = anon_decl_name_ = anon_u, anon_u = 0;
        u8 dcv = decl_cv_;
        if (cxx() && ds.is_constexpr && !ds.is_constinit && !ds.is_auto && !in_runtime() && ty->kind != TypeKind::Ref
            && ty->kind != TypeKind::Func && !(ty->is_class() && ty->sd && ty->sd->is_closure))
            dcv |= Var::obj_const;
#if FTLC_CUDA
        if (Cuda::on()) check_shared_start(dpos, name, dloc);
#endif
        if (ds.is_typedef) {
            if (Expr* pre = freeze_vla_bounds(ty, dloc))
                group->list().push_back(expr_stmt(pre, dloc));
            if (cxx() && ds.align > ty->align && ty->kind != TypeKind::Void && ty->kind != TypeKind::Func)
                ty = aligned_type(ty, ds.align);
            declare(name, EntryKind::Type, typedef_type(ty), c_const ? Entry::c_const_typedef : 0, dloc);
        } else if (ty->kind == TypeKind::Func) {
            if (!cxx() && is(Tok::LBrace)) fatal_unsupported(dloc, Unsupported::nested_functions);
            if (cxx() && is(Tok::LBrace) && !in_runtime()) [[unlikely]]
                missing_brace(dloc);
            bool sv = force_global_;
            force_global_ = true;
            if (cxx() && !in_runtime()) pos_ = dpos, ty = declarator(ds, &name, &fparams);
            if (ty->kind != TypeKind::Func || !ty->base) [[unlikely]] fatal(dloc, "cannot parse this function declaration");
            add_sret_param(ty, fparams, ds.ty);
            Vec<BlockDefaults> outer;
            int scope = static_cast<int>(depth());
            auto local = [&](Func* f) {
                return any_of(block_defaults_, [&](const BlockDefaults& b) { return b.depth == scope && b.f == f; });
            };
            bool block = cxx() && !in_runtime();
            if (block) {
                if (const Entry* e = lookup_in(cur_ns_, name, false); e && e->kind == EntryKind::Func)
                    for (Func* f = static_cast<Func*>(e->p); f; f = f->next_overload)
                        if (!f->defaults.empty() && !local(f)) outer.push_back({scope, f, exchange(f->defaults, {})});
                u32 fname = ns_mangle(name);
                for (const BlockDefaults& b : block_defaults_)
                    if (b.depth < scope && !b.f->defaults.empty() && b.f->name == fname && !local(b.f) && !contains(outer, b.f, &BlockDefaults::f))
                        outer.push_back({scope, b.f, exchange(b.f->defaults, {})});
            }
            const Entry* ge = cxx() ? nullptr : lookup_in(0, name, false);
            Func* df = ge && ge->kind == EntryKind::Func && lookup(name) != ge ? static_cast<Func*>(ge->p) : nullptr;
            block_fn_decl_ = true;
            if (!df) df = declare_func(name, ty, dloc, fparams);
            block_fn_decl_ = false;
            if (last_contracts_) [[unlikely]]
                declare_contracts(df, last_contracts_, fparams, redeclares(df, dloc));
            declaration_attrs(df, ds.from);
            for (BlockDefaults& o : outer)
                if (o.f == df) block_defaults_.push_back(std::move(o));
                else o.f->defaults = std::move(o.outer);
            if (block && !local(df)) block_defaults_.push_back({scope, df, {}});
            force_global_ = sv;
            if (const Entry* e = lookup(name); (!cxx() || !in_runtime()) && (!e || e->depth != depth()))
                declare(name, EntryKind::Func, df, 1, dloc);
        } else if (ds.is_extern) {
            need_decl(name);
            u32 gname = name;
            if (!lx_.asm_labels.empty() && !in_runtime())
                if (auto it = lx_.asm_labels.find(u64{name} << 32 | dloc.line); it != lx_.asm_labels.end())
                    gname = it->second;
            Var* g = nullptr;
            if (gname < table_.size())
                for (usize i = table_[gname].size(); i-- > 0 && !g;)
                    if (table_[gname][i].depth == 0 && table_[gname][i].kind == EntryKind::Var
                        && (!cxx() || gname != name || table_[gname][i].ns == cur_ns_))
                        g = static_cast<Var*>(table_[gname][i].p);
            bool cst = cxx() ? decl_const(ty, ds) : c_const;
            if (!g) {
                usize known = prog_.globals.size();
                g = outer_var(gname, gname != name ? 0u : cur_ns_, ty, ds.is_tls, cst, dloc, false, gname == name);
                if (prog_.globals.size() > known && !in_runtime()) {
                    if (attrs_in(ds.from, pos_).fn & FnAttr::Weak || pragma_weak(name)) g->weak_undef = true;
                    else if (!(fn_ && fn_->declared_inline)) g->undefined = true;
                }
            }
            {
                Type *a = Types::unqual(g->ty), *b = Types::unqual(ty);
                if (a->kind == TypeKind::Array && b->kind == TypeKind::Array && (a->count < 0 || b->count < 0))
                    a = Types::unqual(a->base), b = Types::unqual(b->base);
                bool asm_data = !asm_blobs_.empty() && asm_blobs_.contains(g);
                bool c23_tag = !cxx() && !c_before_c23 && a->is_struct() && b->is_struct() && a->sd && b->sd
                    && a->sd->name && a->sd->name == b->sd->name;
                if (!in_runtime() && !asm_data
                    && (!(same_type(a, b) || c23_tag) || (cst != g->is_const && a->kind != TypeKind::Array))) {
                    auto shown = [](Type* t, bool c) { return String(c ? "const " : "") + Types::display(t); };
                    fatal(dloc, "conflicting types for '{}' ('{}', declared before as '{}')",
                          String(interner().name(name)), shown(ty, cst),
                          shown(g->ty, g->is_const));
                }
            }
            if (!asm_blobs_.empty()) retype_asm_data(g, ty);
            if (!cxx() && g->ty->kind == TypeKind::Array && g->ty->count < 0 && ty->kind == TypeKind::Array
                && ty->count >= 0)
                g->ty = ty, g->data().resize(max<usize>(g->cdata().size(), ty->size));
            if (const Entry* e = lookup(name); !e || e->p != g || e->depth != depth())
                declare(name, EntryKind::Var, g, 0, dloc);
        } else if (at_load()) {
            bool cnst = ds.is_const || ds.is_constexpr;
            if (Var* g = load_variable(name, ty, ds.is_auto, cnst, dloc)) {
                if (cnst || ds.is_static) {
                    declare(name, EntryKind::Var, g, 0, dloc);
                } else {
                    Var* v = add_local(name, g->ty, dloc);
                    Stmt* d = decl_stmt(v, dloc);
                    d->expr = rt_call("memcpy",
                                      {cast(addr_of(var_ref(v, dloc)), ptr(void_type)),
                                       cast(addr_of(var_ref(g, dloc)), ptr(void_type)),
                                       int_lit(i64(g->ty->size), long_type, dloc)},
                                      dloc);
                    group->list().push_back(d);
                }
            }
        } else if (ds.is_static && cxx()
                   && (static_needs_runtime_init(ty) || ty->kind == TypeKind::Ref
                       || (ds.is_auto && is(Tok::Assign) && toks_[pos_ + 1].kind == Tok::LBrace))) {
            check_abstract(ty, name, dloc);
            Override sv_npi(ce_no_ptr_int_, !ds.is_constexpr);
            group->list().push_back(static_local(name, ty, dloc, ds, dcv, auto_first));
        } else if (ds.is_static) {
            Pair<Var*, Var*>* fs = field_static();
            bool again = fs && fs->first;
            Var* g = again ? fs->first : arena().make<Var>();
            if (fs) fs->first = g, g->relocs().clear();
            String uname = String(interner().name(name)) + "." + std::to_string(static_counter_++);
            g->name = interner().intern(uname);
            g->ty = ty, g->loc = dloc;
            g->global = true;
            g->tls = ds.is_tls;
            g->is_const = cxx() ? decl_const(ty, ds) : c_const;
            Type* elem = ty->elem();
            g->const_image = elem->is_ptr() ? ptr_const : ds.is_const;
            bool early = !cxx() || !(ty->kind == TypeKind::Array && ty->count < 0);
            if (early) declare(name, EntryKind::Var, g, 0, dloc);
            static_init_ = true;
            usize init_at = pos_;
            Expr* init = accept(Tok::Assign) ? initializer() : nullptr;
            static_init_ = false;
            if (ds.is_auto && init) {
                Vec<Expr*> none;
                bool np = false;
                declared_type(ds, ty, dcv, init, none, np, auto_first, name, dloc, true, false);
            }
            ty = complete_array(ty, init);
            if (cxx()) check_abstract(ty, name, dloc);
            g->ty = ty;
            g->data().assign(ty->size, 0);
            if (init) {
                static_init_ = true;
                Expr* checked = check_init(ty, init);
                static_init_ = false;
                bool empty_closure = cxx() && ty->is_class() && ty->sd->is_closure && checked->kind == ExprKind::Comma
                    && checked->a->kind == ExprKind::Int && checked->b && checked->b->kind == ExprKind::Var
                    && checked->b->var->prvalue;
                if (!empty_closure) write_const(g, ty, checked, 0);
                g->has_init = true;
                g->ro_image = !empty_closure && const_object(ty, ds);
                i64 cv;
                if (cxx() && (ds.is_const || ds.is_constexpr) && !(ds.cv & Type::cv_volatile) && ty->is_integer()
                    && constant_int(checked, &cv)) {
                    g->is_const = true;
                    g->const_init = true;
                    g->const_value = cv;
                }
                if (cxx() && ds.is_constexpr) g->is_const = true;
            }
            if (!again) prog_.globals.push_back(g);
#if FTLC_CUDA
            if (Cuda::on() && !in_runtime() && Cuda::space_of(g) != Cuda::Space::None) [[unlikely]]
                Cuda::variable_symbols[g] = cuda_symbol(g, fn_, name);
#endif
            if (!early) declare(name, EntryKind::Var, g, 0, dloc);
#if FTLC_CUDA
            note_static(name, g);
#else
            fn_statics_.push_back({fn_, name, g});
#endif
            note_section(g, ds.from, init_at);
        } else {
            Expr* init = nullptr;
            Vec<Expr*> args;
            bool paren = false;
            if (self_decl_fn_ == fn_ && self_decl_depth_ == depth()) self_decl_ = nullptr;
            if (is_function_wrapper(ty) && is(Tok::Assign)) {
                next();
                Var* v = add_local(name, ty, dloc);
                Stmt* d = decl_stmt(v, dloc);
                d->expr = init_function(var_ref(v, dloc), wrapper_copy_source(ty, initializer(), dloc), dloc);
                group->list().push_back(d);
                register_live(v);
                if (Expr* t = flush_temps(tmark)) group->list().push_back(expr_stmt(t, dloc));
                if (accept(Tok::Comma)) continue;
                if (!cond || !(is(Tok::RParen) || is(Tok::Semi))) expect(Tok::Semi);
                return group;
            }
#if FTLC_CUDA
            const bool copy = is(Tok::Assign) && (peek().suffix & OpenMP::SufCopy);
            if (copy && !has_vla(ty)) {
                next();
                Var* v = add_local(name, ty, dloc);
                Stmt* d = decl_stmt(v, dloc);
                Expr* from = initializer();
                Expr* own = var_ref(v, dloc);
                own->ty = Types::unqual(ty);
                d->expr = from->ty == void_type
                    ? from
                    : capture_init(own, from, false, dloc, {.src_const = copy_takes_const(ty)});
                group->list().push_back(d);
                register_live(v);
                if (Expr* t = flush_temps(tmark)) group->list().push_back(expr_stmt(t, dloc));
                expect(Tok::Semi);
                return group;
            }
#endif
            if (has_vla(ty)) {
                Expr* pre = nullptr;
                for (Type* t = ty; t->kind == TypeKind::Array; t = t->base)
                    if (t->vla() && t->vla()->kind != ExprKind::Int
                        && !(t->vla()->kind == ExprKind::Var && t->vla()->var->is_temp)) {
                        Var* b = new_temp(long_type, dloc);
                        bool u = t->vla()->ty->is_unsigned();
                        pre = comma(pre, assign(var_ref(b, dloc), cast(t->vla(), long_type)));
                        if ((sanitize.checks & SanVlaBound) && !in_runtime()) [[unlikely]]
                            pre = comma(pre, ub_check_expr(bin(u ? ExprKind::Eq : ExprKind::Le, cmp_type(), var_ref(b, dloc),
                                                               int_lit(0, long_type, dloc)),
                                                           13, SanVlaBound, dloc, "", var_ref(b, dloc), u));
                        if ((sanitize.checks & SanVlaBound) && !in_runtime() && !u) [[unlikely]]
                            pre = comma(pre, assign(var_ref(b, dloc), fold_max0(var_ref(b, dloc), dloc)));
                        t->set_vla(var_ref(b, dloc));
                    }
#if !FTLC_CUDA
                Expr* bytes = size_expr(ty);
#endif
                Type* pt = ptr(ty->base);
                Var* v = add_local(name, pt, dloc);
                vla_types_[v] = ty;
                Stmt* d = decl_stmt(v, dloc);
#if FTLC_CUDA
                d->expr = comma(pre, assign(var_ref(v, dloc), vla_storage(ty, ds.align, dloc)));
                Expr* given = nullptr;
                i64 count = 0;
                Expr* copied = nullptr;
                if (copy) {
#else
                u32 al = ds.align;
                for (Type* t = ty; t; t = t->kind == TypeKind::Array ? t->base : nullptr)
                    al = max<u32>(al, t->align);
                Expr* n = cast(bytes, long_type);
                Expr* storage = al > 16 ? rt_call("__ftl_alloc_aligned", {int_lit(al, long_type, dloc), n}, dloc)
                                        : rt_call(HookId::rt_alloc, {n}, dloc);
                d->expr = comma(pre, assign(var_ref(v, dloc), cast(storage, pt)));
                if (accept(Tok::Assign)) {
                    expect(Tok::LBrace);
                    if (!is(Tok::RBrace))
                        fatal(peek().loc(), "a variable-length array can only be initialized with {}");
#endif
                    next();
#if FTLC_CUDA
                    copied = initializer();
                } else if (accept(Tok::Assign)) {
                    if (!is(Tok::LBrace) || (!cxx() && peek(1).kind != Tok::RBrace))
                        fatal(peek().loc(), "a variable-length array can only be initialized with {}",
                              cxx() ? "a list in braces" : "{}");
                    Expr* list = initializer();
                    if (count = list->args().empty() ? 0 : init_count(ty, list); count) {
                        Type* first = array(ty->base, count);
                        Expr* begin = deref(cast(var_ref(v, dloc), ptr(first)), dloc);
                        given = init_array(begin, first, elide_elements(first, list), dloc, true);
                    }
#endif
                    Expr* zero = rt_call("memset",
                                         {cast(var_ref(v, dloc), ptr(void_type)), int_lit(0, int_type, dloc),
                                          cast(size_expr(ty), long_type)},
                                         dloc);
                    d->expr = comma(d->expr, zero);
                }
#if FTLC_CUDA
                const bool built_copy = copied && (copied->ty == void_type || !trivial_copy_type(ty->elem()));
                bool build = cxx() && (needs_construction(ty->elem()) || built_copy);
#else
                bool build = cxx() && needs_construction(ty->elem());
#endif
                Var* built = build && !in_runtime() ? new_temp(int_type, dloc) : nullptr;
                if (built) d->expr = comma(assign(var_ref(built, dloc), int_lit(0, int_type, dloc)), d->expr);
#if FTLC_CUDA
                if (build && !built) d->expr = comma(d->expr, comma(given, vla_elems_call(v, false, dloc, count)));
                else if (!build) d->expr = comma(d->expr, copied ? vla_copy(v, copied, dloc) : given);
#else
                if (build && !built) d->expr = comma(d->expr, vla_elems_call(v, false, dloc));
#endif
                group->list().push_back(d);
                if (!in_runtime()) {
                    v->rare.own().cleanup = ds.cleanup;
                    v->rare.own().dtor_flag = built;
                    live_.push_back({v, depth(), false, true});
                }
#if FTLC_CUDA
                if (built) {
                    Expr* elements = copied ? vla_copy(v, copied, dloc)
                                            : comma(given, vla_elems_call(v, false, dloc, count));
                    Expr* done = assign(var_ref(built, dloc), int_lit(1, int_type, dloc));
                    group->list().push_back(expr_stmt(comma(elements, done), dloc));
                }
#else
                if (built)
                    group->list().push_back(expr_stmt(
                        comma(vla_elems_call(v, false, dloc), assign(var_ref(built, dloc), int_lit(1, int_type, dloc))),
                        dloc));
#endif
                if (accept(Tok::Comma)) continue;
                expect(Tok::Semi);
                return group;
            }
            if (ty->is_ptr() && (!cxx() || has_vla(ty->base)))
                if (Expr* pre = freeze_vla_bounds(ty, dloc)) group->list().push_back(expr_stmt(pre, dloc));
            Var* early = nullptr;
            bool sized_array = ty->kind == TypeKind::Array && ty->count >= 0 && (!cxx() || ty->base->is_scalar());
            if (!ds.is_auto && (ty->is_scalar() || (!cxx() && ty->is_struct()) || sized_array) && is(Tok::Assign))
                early = add_local(name, ty, dloc);
            else if (!cxx() && ty->kind == TypeKind::Array && ty->count < 0 && is(Tok::Assign) && name && fn_) {
                self_decl_ = new_var(name, ty);
                self_decl_->loc = dloc;
                self_decl_fn_ = fn_;
                self_decl_depth_ = depth();
                fn_->locals.push_back(self_decl_);
                declare(name, EntryKind::Var, self_decl_, 0, dloc);
            } else if (cxx() && !ds.is_auto && name && fn_
                       && (ty->is_struct() || ty->kind == TypeKind::Ref || ty->kind == TypeKind::Array)) {
                usize k = pos_;
                for (int dp = 0; toks_[k].kind != Tok::Eof; ++k) {
                    Tok tk = toks_[k].kind;
                    if (tk == Tok::LParen && toks_[k + 1].kind == Tok::LBrace) {
                        k = closer(k);
                        continue;
                    }
                    if (tk == Tok::LParen || tk == Tok::LBrack || tk == Tok::LBrace) ++dp;
                    else if ((tk == Tok::RParen || tk == Tok::RBrack || tk == Tok::RBrace) && --dp < 0) break;
                    else if (dp == 0 && (tk == Tok::Semi || tk == Tok::Comma)) break;
                    else if (tk == Tok::Ident && toks_[k].sym == name && toks_[k - 1].kind != Tok::Dot
                             && toks_[k - 1].kind != Tok::Arrow && toks_[k - 1].kind != Tok::ColonColon) {
                        self_decl_ = new_var(name, ty);
                        self_decl_->loc = dloc;
                        self_decl_fn_ = fn_;
                        self_decl_depth_ = depth();
                        fn_->locals.push_back(self_decl_);
                        declare(name, EntryKind::Var, self_decl_, 0, dloc);
                        break;
                    }
                }
            }
            bool init_parens = false;
            usize init_from = pos_ + 1, init_last = 0;
            if (accept(Tok::Assign)) {
                init_parens = paren_init(ds.decltype_auto);
                init = initializer();
                init_last = pos_ - 1;
                if (sanitize.checks) [[unlikely]]
                    ub_at_store(init, toks_[init_from - 2].kind == Tok::Ident ? toks_[init_from - 2].loc() : dloc);
            } else if (is(Tok::LParen) && ty->kind != TypeKind::Array) {
                args = parse_args();
                drop_string_allocator(ty, args);
                paren = true;
            } else if (is(Tok::LBrace) && cxx()) {
                init = initializer();
                if (init->kind == ExprKind::InitList && init->args().size() == 1 && ty->is_scalar()
                    && init->args()[0]->kind != ExprKind::InitList && init->args()[0]->ty->is_class() && !ds.is_auto)
                    init->args()[0] = explicit_cast(init->args()[0], ty);
                enum_direct_list(ty, init);
            } else if (is(Tok::LParen) && cxx()) {
                SrcLoc at = peek().loc();
                init = paren_list(parse_args(), at);
                paren_array_elems(ty, init);
            }
            finish_local({ds, ty, dcv, init, args, paren, spec_from, init_from, init_last, tmark, prv_mark, arr_rb, early, group,
                          auto_first, name, dloc, init_parens, c_const});
        }
        bool set_cv = dcv && cxx(), set_cleanup = ds.cleanup && !ds.is_static && !ds.is_extern;
        if ((set_cv || ds.align || set_cleanup) && !ds.is_typedef && ty->kind != TypeKind::Func)
            if (const Entry* e = lookup(name); e && e->kind == EntryKind::Var) {
                Var* v = static_cast<Var*>(e->p);
                if (set_cv) v->cv = dcv;
                if (ds.align) v->align = u16(max<u32>(v->align, ds.align));
                if (set_cleanup && !v->global && !v->cleanup()) {
                    v->rare.own().cleanup = ds.cleanup;
                    live_.push_back({v, depth(), false, true});
                }
            }
        for (usize k = arr_rb; k < ref_bound_.size(); ++k)
            extend_temp(ref_bound_[k], tmark), extend_prvalue_refs(ref_bound_[k], prv_mark, tmark);
        ref_bound_.resize(min(ref_bound_.size(), arr_rb));
        if (Expr* t = flush_temps(tmark)) group->list().push_back(expr_stmt(t, dloc));
        ref_bound_prv_.resize(min(ref_bound_prv_.size(), prv_mark));
        if (accept(Tok::Comma)) continue;
        if (cond && (is(Tok::RParen) || is(Tok::Semi))) return group;
        expect(Tok::Semi);
        return group;
    }
}

void Parser::same_deduced(Type*& first, Type* t, SrcLoc at, StringView what) {
    if (in_runtime()) return;
    t = Types::unqual(t);
    if (!first) first = t;
    else if (!same_type(first, t))
        fatal(at, "inconsistent deduction for '{}': '{}' and then '{}'", what,
              Types::display(first), Types::display(t));
}

void Parser::declared_type(const DeclSpec& ds, Type*& ty, u8& dcv, Expr*& init, Vec<Expr*>& args, bool& paren,
                           Type*& auto_first, u32 name, SrcLoc dloc, bool init_last, bool init_parens) {
    if (is_fn_ctad(ty)) ty = fn_ctad(init, args, dloc);
    if (is_ctad_placeholder(ty)) {
        u32 tname = ty->tmpl ? ty->tmpl->name : 0;
        if (init) ty = ctad_from_init(ty, init, dloc);
        else ty = ctad_deduce(ty, args, dloc, true), drop_string_allocator(ty, args);
        same_deduced(auto_first, ty, dloc, interner().name(tname));
    }
    if (ds.is_auto) {
        bool plain_auto = ty->kind == TypeKind::Void && !ds.decltype_auto && cxx();
        Expr* src = init ? init : (paren && args.size() == 1 ? args[0] : nullptr);
        if (src && src->kind == ExprKind::InitList && src->args().size() == 1 && !init_last) src = src->args()[0];
        if (!src && args.empty() && trailing_ret_ && ty->kind == TypeKind::Ptr && ty->base->kind == TypeKind::Func) return;
        if (!src) fatal(dloc, "'auto' requires an initializer");
        const Entry* il = src->kind == ExprKind::InitList && !src->args().empty() && src->args()[0]->ty
            ? lookup_q(-2, interner().intern("initializer_list"))
            : nullptr;
        if (il && il->kind == EntryKind::Template && (ty->kind != TypeKind::Ref || init_last)) {
            Type* et = Types::unqual(decayed_type(src->args()[0]));
            Type* lt = instantiate_class(static_cast<TemplateDef*>(il->p), {{et, 0}});
            if (ty->kind == TypeKind::Ref) {
                Type* r = Types::ref(lt);
                r->pcv = ty->pcv;
                r->rref = ty->rref;
                lt = r;
            }
            ty = lt;
            src = nullptr;
        }
        Type* deduced = nullptr;
        if (src) {
            bool decay = src->ty->kind == TypeKind::Array && src->kind != ExprKind::InitList
                && !(cxx() && ty->kind == TypeKind::Ref);
            Type* t = !decay ? src->ty : !cxx() && c_const_obj(src) ? const_ptr(src->ty->base) : ptr(src->ty->base);
            if (src->kind == ExprKind::Str && cxx() && t->is_ptr())
                t = ptr(Types::qual(src->ty->base, Type::cv_const));
            if (cxx() && ty->kind == TypeKind::Ref && src->ty->kind == TypeKind::Array && !in_runtime()
                && (src->kind == ExprKind::Str || (lvalue_like(src) && !src->xvalue)))
                t = src->kind == ExprKind::Str ? Types::qual(src->ty, Type::cv_const) : src->ty;
            if (src->kind == ExprKind::FuncRef) t = ptr(visible_func_type(src->fn));
            if (t->kind == TypeKind::Func) t = ptr(t);
            if (cxx() && ty->kind == TypeKind::Ref && t->kind == TypeKind::Ptr && t->base->kind == TypeKind::Func
                && (src->kind == ExprKind::FuncRef || src->ty->kind == TypeKind::Func))
                t = t->base;
            if (cxx() && t->kind == TypeKind::Ptr && !t->pcv && !t->nullp && !t->mem_of
                && t->base->kind != TypeKind::Func && (src->kind == ExprKind::AddrOf || src->kind == ExprKind::Var)
                && !in_runtime() && points_to_const(src))
                t = ptr(Types::qual(t->base, Type::cv_const));
            else if (cxx() && t->kind == TypeKind::Ptr && !t->pcv && ty->kind != TypeKind::Ref && !in_runtime()) {
                const Expr* d = src->kind == ExprKind::Add ? src->a : src;
                if ((src->kind == ExprKind::Call && points_to_const(src))
                    || (d->kind == ExprKind::Member && d->ival == 0 && d->a->ty->is_owning() && obj_const(d->a)))
                    dcv |= Var::pointee_const, t = ptr(Types::qual(t->base, Type::cv_const));
            }
            auto merge = [&](auto& self, const Type* d, Type* x) -> Type* {
                if (d->kind == TypeKind::Array && x->kind == TypeKind::Array) {
                    Type* b = self(self, d->base, x->base);
                    u8 add = d->base->cv & (Type::cv_const | Type::cv_volatile) & ~b->cv;
                    return b == x->base && !add ? x : array(Types::qual(b, b->cv | add), x->count);
                }
                if (d->kind != TypeKind::Ptr || x->kind != TypeKind::Ptr || d->mem_of || x->mem_of || x->nullp
                    || x->base->kind == TypeKind::Func)
                    return x;
                Type* b = self(self, d->base, x->base);
                u8 add = (d->base->cv | d->pcv) & (Type::cv_const | Type::cv_volatile) & ~(x->base->cv | x->pcv);
                return b == x->base && !add ? x : ptr(Types::qual(b, b->cv | x->pcv | add));
            };
            if (cxx() && ty->kind == TypeKind::Ptr && !in_runtime()) t = merge(merge, ty, t);
            if (t->kind == TypeKind::Void) diag_kind(DiagKind::IncompleteType), fatal(dloc, "variable has incomplete type 'void'");
            bool is_ref = ty->kind == TypeKind::Ref;
            auto xmember = [&] {
                const Expr* r = comma_last(src);
                if (r->kind != ExprKind::Member) return false;
                while (r->kind == ExprKind::Member) r = comma_last(r->a);
                return r->xvalue || (r->kind == ExprKind::Var && (r->var->prvalue || r->var->is_temp))
                    || (r->kind == ExprKind::Call && r->ty->is_class());
            };
            bool rref = is_ref && ty->rref && cxx() && !in_runtime() && src->kind != ExprKind::InitList
                && src->ty->kind != TypeKind::Func && src->ty->kind != TypeKind::Ref
                && comma_last(src)->kind != ExprKind::Str
                && (is_rvalue(src) || xmember());
            if (ds.decltype_auto && cxx() && !is_ref && src->kind != ExprKind::InitList
                && src->ty->kind != TypeKind::Func) {
                const Expr* last = comma_last(src);
                bool temp = last->kind == ExprKind::Var && (last->var->prvalue || last->var->is_temp);
                bool folded = src->kind == ExprKind::Int && src->var;
                bool named = !init_parens
                    && (src->kind == ExprKind::Var || src->kind == ExprKind::Member || folded);
                if (named && (src->kind == ExprKind::Var || folded) && toks_[pos_ - 1].kind == Tok::Ident && toks_[pos_ - 2].kind == Tok::Assign)
                    if (const Entry* r = lookup(toks_[pos_ - 1].sym); r && r->kind == EntryKind::Var && r->p == src->var
                        && (r->value == ref_nttp_mark || r->value == ref_nttp_const))
                        named = false, is_ref = true;
                if (!temp && !(named && xmember()) && (src->xvalue || last->xvalue)) is_ref = rref = true;
                else if (!temp && !is_rvalue(src) && !named) is_ref = true;
#if FTLC_CUDA
                const bool plain = src->kind == ExprKind::Deref && src->a->kind == ExprKind::Var && src->a->var->sb_decl_ty()
                    && !init_parens && toks_[pos_ - 1].kind == Tok::Ident && toks_[pos_ - 2].kind == Tok::Assign;
                if (Type* declared = plain ? src->a->var->sb_decl_ty() : nullptr; declared && declared->kind != TypeKind::Ref)
                    is_ref = rref = false, t = declared;
                else if (is_ref) t = src->ty;
#else
                if (is_ref) t = src->ty;
#endif
                else if (folded && named)
                    t = Types::qual(src->var->ty, src->var->is_const ? Type::cv_const : 0);
#if FTLC_CUDA
                else if (src->kind == ExprKind::Var && src->var->is_const)
                    t = Types::qual(t, Type::cv_const);
#endif
            }
            if (ds.decltype_auto && cxx() && !is_ref && src->kind == ExprKind::FuncRef && !init_parens) {
                StringView vn = interner().name(name);
                fatal(dloc, "initializer for 'decltype(auto) {}' has function type; did you forget the '()'?",
                      vn);
            }
            if (ds.decltype_auto && cxx() && !is_ref && src->ty->kind == TypeKind::Func
                && (src->kind == ExprKind::Deref || init_parens)) {
                const Expr* q = src->kind == ExprKind::Deref && !init_parens ? src->a : nullptr;
                is_ref = true;
                t = src->ty;
                rref = q && q->kind == ExprKind::Var && q->var->ty->kind == TypeKind::Ref && q->var->ty->rref;
            }
            bool proxy = cxx() && !is_ref && !ds.decltype_auto && vector_bool_element(src);
            is_ref |= proxy;
            deduced = t;
            const Type* d = ty->kind == TypeKind::Ref ? ty->base : ty;
            for (; (d->kind == TypeKind::Ptr && deduced->kind == TypeKind::Ptr)
                   || (d->kind == TypeKind::Array && deduced->kind == TypeKind::Array && cxx());
                 d = d->base) {
                if (d->kind == TypeKind::Array && d->count != deduced->count) break;
                deduced = deduced->base;
            }
            if ((d->kind == TypeKind::Array || (d->kind == TypeKind::Ptr && !is_dependent(deduced))) && cxx()
                && !in_runtime()) {
                String dt = Types::display(ty);
                if (dt.starts_with("void")) dt.replace(0, 4, "auto");
                fatal(dloc, "unable to deduce '{}' from '{}'", dt, Types::display(t));
            }
            u8 rcv = ref_cv(ty);
            if (is_ref && cxx() && obj_const(src)) rcv |= Type::cv_const;
            ty = is_ref ? Types::ref(t) : ds.decltype_auto ? t : Types::unqual(t);
            if (is_ref) ty->pcv |= rcv;
            if (ds.atomic_auto && !cxx()) ty = c_atomic_type(ty);
            if (proxy) ty->pcv = 0, dcv &= ~Var::obj_const;
            if (rref) ty->rref = true;
            auto lists = [&] {
                if (!cxx() || in_runtime() || !init || init == src || init->kind != ExprKind::InitList || !ty->is_struct()
                    || !ty->sd->user_class || src->kind == ExprKind::InitList)
                    return false;
                complete_lazy(ty);
                return any_of(ty->sd->methods, [&](Func* m) {
                    return m->is_ctor && m->ty->params.size() > m->hidden && is_init_list(unref(m->ty->params[m->hidden]));
                });
            };
            if (!lists()) init = src;
            if (paren) paren = false, args.clear();
        }
        if (cxx() && (deduced || (plain_auto && ty->kind != TypeKind::Ref)))
            same_deduced(auto_first, ds.decltype_auto || !deduced ? ty : deduced, dloc,
                         ds.decltype_auto ? "decltype(auto)" : "auto");
        if (deduced && (plain_auto || ds.decltype_auto))
            check_placeholder_constraint(ds, ty);
        if (cxx() && ds.is_constexpr && !ds.is_constinit && ty->kind != TypeKind::Ref && ty->kind != TypeKind::Func
            && !(ty->is_class() && ty->sd && ty->sd->is_closure) && !in_runtime())
            dcv |= Var::obj_const;
    }
}

u8 Parser::check_ref_rvalue(Type* ty, Expr* init, u8 dcv, bool scalar_only, SrcLoc dloc) {
    u8 rcv = (ty->pcv | ty->base->cv | (dcv & Var::obj_const ? Type::cv_const : 0)
              | (dcv & Var::obj_vol ? Type::cv_volatile : 0)) & (Type::cv_const | Type::cv_volatile);
    if (cxx() && !ty->rref && rcv != Type::cv_const && !in_runtime() && (!scalar_only || ty->base->is_scalar())
        && ty->base->kind != TypeKind::Func
        && (same_type(init->ty, ty->base) || is_base_of(ty->base, init->ty, nullptr)) && plain_rvalue(init))
        fatal(init->loc.line ? init->loc : dloc, "cannot bind {}lvalue reference of type '{}' to an rvalue of type '{}'",
              rcv & Type::cv_const ? "" : "non-const ", Types::display(ty), Types::display(init->ty));
    return rcv;
}

void Parser::finish_local(const LocalDeclarator& ld) {
    const DeclSpec& ds = ld.ds;
    u32 name = ld.name;
    SrcLoc dloc = ld.loc;
    Type*& ty = ld.ty;
    u8& dcv = ld.cv;
    Expr*& init = ld.init;
    Vec<Expr*>& args = ld.args;
    bool& paren = ld.paren;
    bool init_parens = ld.init_parens, c_const = ld.c_const;
    usize init_from = ld.init_from, init_last = ld.init_last, tmark = ld.tmark, prv_mark = ld.prv_mark;
    usize& arr_rb = ld.arr_rb;
    Var* early = ld.early;
    Stmt* group = ld.group;
    if (init && init->kind == ExprKind::InitList && toks_[init_from - 1].kind != Tok::LParen
        && ty->kind == TypeKind::Array)
        arr_rb = ref_bound_.size();
    if (ds.is_constexpr && !lx_.collect_uses.empty()) [[unlikely]]
        collect_in_constant(init_from - 1, pos_);
    if (paren && args.size() == 1 && cxx() && !ds.is_auto && ty->is_scalar() && args[0]->ty->is_class())
        args[0] = explicit_cast(args[0], ty);
    placeholder_declarator(ty, dloc);
    if (ds.is_auto || ty->kind == TypeKind::Dep)
        declared_type(ds, ty, dcv, init, args, paren, ld.auto_first, name, dloc, init_last != 0, init_parens);
    if (ty->is_struct() && ty->sd && !ty->sd->complete && !ty->sd->lazy
        && !in_runtime()) [[unlikely]]
        diag_kind(DiagKind::IncompleteType, {{DiagEntity::Type, ty}}),
            fatal(dloc, "variable has incomplete type '{}'", Types::display(ty));
    if (ty->kind == TypeKind::Array && ty->count == Type::unknown_count && !ty->vla() && !init && !paren
        && !in_runtime()) [[unlikely]] {
        StringView vn = interner().name(name);
        fatal(dloc, "array size missing in '{}'", vn);
    }
    if (cxx() && !init && !paren && (dcv & Var::obj_const) && ty->is_scalar() && !in_runtime()) [[unlikely]] {
        StringView vn = interner().name(name);
        fatal(dloc, "uninitialized 'const {}'", vn);
    }
    if (cxx() && !init && !paren && (ty->is_struct() || ty->kind == TypeKind::Array) && !in_runtime()
        && default_init_ill_formed(ty, (dcv & Var::obj_const) != 0)) [[unlikely]] {
        StringView vn = interner().name(name);
        if (dcv & Var::obj_const) fatal(dloc, "uninitialized 'const {}'", vn);
        fatal(dloc, "call to deleted default constructor of '{}'{}", Types::display(ty), deleted_special_reason(ty, SmCtor));
    }
    if (cxx() && !paren && (!init || (init->kind == ExprKind::InitList && init->args().empty())) && ty->is_class()
        && ty->sd && !in_runtime()
        && (deleted_default_ctors_.contains(ty->sd) || ty->sd->sm.del(SmCtor)
            || (!init && implicit_default_ctor_deleted(ty)))) [[unlikely]] {
        diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Type, ty}});
        fatal(dloc, "call to deleted default constructor of '{}'{}", Types::display(ty), deleted_special_reason(ty, SmCtor));
    }
    ty = complete_array(ty, init);
    if (cxx()) check_abstract(ty, name, dloc);
    if (wall_ && warn_on(Warn::IteratorInvalidation) && init && !paren && pos_ > init_from + 1)
        note_iterator_decl(ty, name, init_from);
    if (wall_ && warn_on(Warn::Dangling) && ty->is_struct() && !in_runtime())
        check_view_init(ty, init ? init : paren && args.size() == 1 ? args[0] : nullptr, name, init_from);
    Stmt* d = mk_stmt(StmtKind::Decl, dloc);
    auto declared = [&] {
        Var* v = add_local(name, ty, dloc);
        d->var = v;
        group->list().push_back(d);
        return v;
    };
    if (ty->kind == TypeKind::Ref) {
        bool il_ref = cxx() && is_init_list(Types::unqual(ty->base));
        if (il_ref) last_il_array_ = nullptr;
        if (paren && args.size() == 1) init = args[0];
        else if (paren && args.size() > 1) {
            init = paren_list(args, dloc);
        }
        if (!init) fatal(dloc, "reference must be initialized");
        if (cxx() && init->kind == ExprKind::InitList && init->args().size() == 1
            && init->args()[0]->kind != ExprKind::InitList) {
            Type *e = Types::unqual(init->args()[0]->ty), *b = Types::unqual(ty->base);
            bool lref = !ty->rref && !((ty->pcv | ty->base->cv) & Type::cv_const) && !(dcv & Var::obj_const);
            if ((same_type(e, b) && (!b->is_scalar() || lref)) || (b->is_class() && e->is_class() && is_base_of(b, e, nullptr)))
                init = init->args()[0];
        }
        ref_array_elems(ty, init);
        if (cxx() && !ty->rref && !(ty->pcv & Type::cv_const) && !(ty->base->cv & Type::cv_const) && !(dcv & Var::obj_const)
            && !in_runtime() && init->kind != ExprKind::InitList && same_type(init->ty, ty->base)
            && (lvalue_like(init) || (init->kind == ExprKind::Int && init->var)) && !init->xvalue && obj_const(init)
            && !(ty->base->kind == TypeKind::Array && (ty->base->base->cv & Type::cv_const)))
            fatal(
                init->loc.line ? init->loc : dloc, "binding reference of type '{}' to 'const {}' discards qualifiers",
                Types::display(ty), Types::display(Types::unqual(init->ty)));
        u8 rcv = check_ref_rvalue(ty, init, dcv, ds.is_auto, dloc);
        if (cxx() && ty->rref && !ds.is_auto && !in_runtime() && init->kind != ExprKind::InitList
            && ty->base->kind != TypeKind::Func && same_type(init->ty, ty->base) && lvalue_like(init)
            && !init->xvalue && !comma_last(init)->xvalue && !is_rvalue(init) && [&] {
                   const Expr* r = comma_last(init);
                   while ((r->kind == ExprKind::Member || r->kind == ExprKind::Deref || r->kind == ExprKind::Cast
                           || r->kind == ExprKind::AddrOf) && r->a && !r->xvalue)
                       r = comma_last(r->a);
                   return !(r->xvalue || (r->kind == ExprKind::Var && (r->var->prvalue || r->var->is_temp))
                            || (r->kind == ExprKind::Call && r->ty->is_class()));
               }()) [[unlikely]]
            fatal(init->loc.line ? init->loc : dloc,
                  "cannot bind rvalue reference of type '{}' to an lvalue of type '{}'", Types::display(ty),
                  Types::display(init->ty));
        check_ref_init(ty, init, rcv == Type::cv_const, dloc);
        Expr* target = init;
        Expr* p;
        if (ty->base->kind == TypeKind::Func) {
            if (init->kind == ExprKind::InitList && init->args().size() == 1) init = init->args()[0];
            p = addr_of(bind_fn_ref(init, ty));
            target = init;
        } else if ((init->kind == ExprKind::InitList && cxx() && ty->base->is_struct())
            || ref_binds_converted(ty->base, init)) {
            p = bind_reference(ty, init, paren);
            target = comma_last(p);
            if (target->kind == ExprKind::AddrOf) target = target->a;
        } else if (cxx() && init->kind == ExprKind::InitList && ty->base->kind == TypeKind::Array
                   && ty->base->count) {
            Type* at = bound_array(ty->base, init);
            if (ty->base->base->is_scalar()) {
                Type* rt = ty;
                if (at != ty->base) {
                    rt = Types::ref(at);
                    rt->pcv = ty->pcv;
                    rt->rref = ty->rref;
                }
                target = convert_arg(init, rt);
            } else {
                Var* t = new_temp(at, dloc);
                target = comma(class_array_init(var_ref(t, dloc), init, dloc), var_ref(t, dloc));
                register_live(t);
            }
            p = addr_of(target);
        } else if (Expr* rp = init->kind != ExprKind::InitList ? ref_user_conversion(init, ty, paren) : nullptr) {
            p = rp;
            target = comma_last(rp);
            if (target->kind == ExprKind::AddrOf) target = target->a;
        } else {
            if (cxx() && init->kind == ExprKind::InitList && ty->base->is_scalar() && init->args().size() <= 1)
                target = init = init->args().empty() ? int_lit(0, ty->base, dloc) : init->args()[0];
            if (cxx() && !ty->rref && init->kind != ExprKind::InitList)
                if (Expr* rc = ref_conversion(init, ty->base)) target = init = rc;
            if (!target->is_lvalue() && !(target->kind == ExprKind::Comma && target->b->is_lvalue())
                && !(designates_lvalue(target) && same_type(target->ty, ty->base)))
                target = materialize(target);
            p = ref_bind_addr(target, ty);
            if (ty->base->is_struct()) {
                if (p->ty->base->is_struct()) check_base_access(ty->base, p->ty->base, init->loc.line ? init->loc : dloc);
                p = upcast(p, ty->base);
            }
            else if (!same_type(p->ty->base, ty->base) && ty->base->is_scalar()
                     && !(similar_ptr(p->ty->base, ty->base) && qual_converts(p->ty->base, ty->base))) {
                Var* t = new_temp(ty->base, dloc);
                p = comma(assign(var_ref(t, dloc), init), addr_of(var_ref(t, dloc)));
            }
        }
        extend_temp(target, tmark);
        extend_prvalue_refs(target, prv_mark, tmark);
        if (il_ref && last_il_array_) extend_il_arrays({last_il_array_}, tmark), il_nested_.clear();
        Var* v = add_local(name, ty, dloc);
        d->var = v;
        Expr* ve = var_node(v, ty, dloc);
        d->expr = bin(ExprKind::Assign, ty, ve, p);
        if (ds.is_constexpr && cxx()) {
            if (const_eval_into(v, d->expr, v->data())) {
                v->const_agg = true;
                if (!v->global) constexpr_image_of_[v] = constant_object(ty, v->data(), v->relocs(), dloc);
            } else {
                constexpr_failed(name, dloc);
            }
        } else if (cxx() && !in_runtime() && target->kind == ExprKind::Var && target->var->global && !target->var->tls
                   && !target->var->is_temp && !target->xvalue && ty->base->kind != TypeKind::Func && !(ty->pcv & Type::cv_volatile)
                   && same_type(target->ty, ty->base)) {
            Vec<u8> image(ty->size, 0);
            Vec<Var::Reloc> relocs;
            if (const_eval_into(v, d->expr, image, &relocs) && relocs.size() == 1 && relocs[0].target)
                constexpr_image_of_[v] = constant_object(ty, image, relocs, dloc), ref_images_ = true;
        }
        group->list().push_back(d);
    } else if (cxx() && ty->is_class()) {
        Var* v = add_local(name, ty, dloc);
        d->var = v;
        if (paren && args.empty())
            paren = false, init = mk(ExprKind::InitList, void_type, dloc);
        Expr* a0 = paren && args.size() == 1 ? args[0] : nullptr;
        if (a0 && a0->kind == ExprKind::Comma && a0->b->kind == ExprKind::Var && a0->b->var->prvalue
            && a0->b->ty->is_struct() && a0->b->ty->sd == ty->sd) {
            d->expr = init_object(v, a0, dloc);
        } else if (paren) {
            last_ctor_ = nullptr;
            d->expr = construct(ty, var_ref(v, dloc), args, dloc);
            temp_ctor_access(ty, dloc);
            if (!d->expr && has_user_ctor(ty) && cxx() && !in_runtime() && ty->sd->user_class)
                fatal(dloc, "no matching constructor for initialization of '{}'", Types::display(ty));
            if (!d->expr) {
                Expr* list = paren_list(args, dloc);
                d->expr = aggregate_init(var_ref(v, dloc), list);
            }
        } else if (init) {
            last_il_array_ = nullptr;
            usize rb = ref_bound_.size();
            if (init->kind == ExprKind::InitList)
                if (Expr* p = same_class_prvalue(ty, init->args(), true)) init = p;
            if (init_last && init->kind != ExprKind::InitList)
                conv_ctx_ = {ConvCtx::Init, init, init_from, init_last, interner().name(name)};
            last_ctor_ = nullptr;
            d->expr = init_object(v, init, dloc, init_last ? InitKind::CopyList : InitKind::List);
            if (last_ctor_ && last_ctor_->cls && last_ctor_->cls->sd == ty->sd && init->kind == ExprKind::InitList)
                check_func_access(ty, last_ctor_, dloc);
            conv_ctx_ = {};
            for (usize k = rb; k < ref_bound_.size(); ++k)
                extend_temp(ref_bound_[k], tmark), extend_prvalue_refs(ref_bound_[k], prv_mark, tmark);
            ref_bound_.resize(rb);
            if (init->kind != ExprKind::InitList) extend_prvalue_refs(init, prv_mark, tmark);
            if (last_il_array_ && is_init_list(ty)) extend_il_arrays({last_il_array_}, tmark);
            il_nested_.clear();
        } else {
            Vec<Expr*> none;
            last_ctor_ = nullptr;
            d->expr = construct(ty, var_ref(v, dloc), none, dloc);
            temp_ctor_access(ty, dloc);
        }
        if (ds.is_constexpr && d->expr) {
            if (const_eval_into(v, d->expr, v->data())) {
                v->const_agg = true;
                v->is_const = true;
                if (!ty->sd->polymorphic && ty->sd->vbases.empty() && (!full_dtor(ty) || v->crelocs().empty())) {
                    Var* g = constexpr_image_of_[v] = constant_object(ty, v->data(), v->relocs(), dloc);
                    d->expr = bin(ExprKind::Assign, ty, var_ref(v, dloc), var_ref(g, dloc));
                }
            } else if (!full_dtor(ty)) {
                constexpr_failed(name, dloc);
            }
        }
        group->list().push_back(d);
        if (!(ds.is_constexpr && v->const_agg)) register_live(v);
    } else if (cxx() && ty->kind == TypeKind::Array && ty->base->kind == TypeKind::Array && !init && [&] {
                   Type* t = ty->elem();
                   return t->is_struct() && needs_construction(t);
               }()) {
        Var* v = declared();
        group->list().push_back(expr_stmt(flat_array_call(v, false, dloc), dloc));
        register_live(v);
    } else if (ty->kind == TypeKind::Array && ty->base->kind == TypeKind::Array
               && is_ctor_class_array(ty, init)) {
        Var* v = declared();
        group->list().push_back(expr_stmt(class_array_init(var_ref(v, dloc), init, dloc), dloc));
        register_live(v);
    } else if (cxx() && ty->kind == TypeKind::Array && ty->count > 0 && is_init_list(ty->base) && init
               && init->kind == ExprKind::InitList) {
        Var* v = declared();
        Type* et = ty->base;
        Expr* seq = i64(init->args().size()) < ty->count
            ? bin(ExprKind::Assign, ty, var_ref(v, dloc), mk(ExprKind::InitList, ty, dloc))
            : nullptr;
        Vec<Var*> arrays;
        usize live_mark = live_.size();
        for (usize k = 0; k < init->args().size(); ++k) {
            Expr* el = index(var_ref(v, dloc), int_lit(i64(k), long_type), dloc);
            Expr* a = init->args()[k];
            if (a->kind == ExprKind::InitList) {
                last_il_array_ = nullptr;
                seq = comma(seq, bin(ExprKind::Assign, et, el, make_init_list(et, a, dloc)));
                if (last_il_array_) {
                    arrays.push_back(last_il_array_);
                    Vec<Var*> made = with_nested_lists({last_il_array_});
                    std::rotate(made.begin(), made.begin() + 1, made.end());
                    for (Var* b : made)
                        if (std::find(temps_.rbegin(), temps_.rend(), b) != temps_.rend())
                            register_live(b);
                }
            } else {
                seq = comma(seq, copy_into(el, a, dloc, true));
            }
        }
        live_.resize(live_mark);
        extend_il_arrays(std::move(arrays), tmark);
        il_nested_.clear();
        if (seq) group->list().push_back(expr_stmt(seq, dloc));
    } else if (cxx() && ty->kind == TypeKind::Array && ty->base->is_class()
               && (needs_construction(ty->base)
                   || (init && init->kind == ExprKind::InitList && !needs_construction(ty->base)
                       && (ty->base->needs_zero_init() || !ty->base->sd->bases.empty() || any_of(ty->base->sd->fields,
                           [](const Field& f) { return f.ty->kind == TypeKind::Ref; })
                           || (elem_needs_dtor(ty->base) && i64(init->args().size()) == ty->count
                               && std::ranges::all_of(init->args(), [&](const Expr* a) {
                                      return a->kind == ExprKind::InitList || (a->ty->is_class() && a->ty->sd == ty->base->sd);
                                  })))))) {
        Var* v = declared();
        Type* et = ty->base;
        init = elide_elements(ty, init);
        usize given = init && init->kind == ExprKind::InitList ? init->args().size() : 0;
        Expr* seq = init && i64(given) < ty->count && !needs_construction(et)
            ? bin(ExprKind::Assign, ty, var_ref(v, dloc), mk(ExprKind::InitList, ty, dloc))
            : nullptr;
        usize elems_mark = live_.size();
        Vec<usize> starts = given ? elem_temp_starts(init->args()) : Vec<usize>{};
        for (usize k = 0; k < given; ++k) {
            if (k) track_constructed(seq, index(var_ref(v, dloc), int_lit(i64(k - 1), long_type), dloc), et, dloc);
            Expr* el = index(var_ref(v, dloc), int_lit(i64(k), long_type), dloc);
            Expr* a = init->args()[k];
            if (k && live_.size() > elems_mark)
                add_elem_cleanup(a, elems_mark);
            seq = comma(seq, build_before_later_temps(starts[k + 1], starts, [&] {
                return construct_element(et, el, a, dloc);
            }));
        }
        if (given && i64(given) < ty->count && needs_construction(et))
            track_constructed(seq, index(var_ref(v, dloc), int_lit(i64(given - 1), long_type), dloc), et, dloc);
        if (ds.is_constexpr && seq) {
            bool ok = i64(given) == ty->count && const_eval_into(v, seq, v->data());
            ok ? void(v->const_agg = true) : constexpr_failed(name, dloc);
            if (ok && v->crelocs().empty() && !et->sd->polymorphic && et->sd->vbases.empty())
                seq = bin(ExprKind::Assign, ty, var_ref(v, dloc), var_ref(constant_object(ty, v->data(), {}, dloc), dloc));
        }
        if (seq) group->list().push_back(expr_stmt(seq, dloc));
        if (i64(given) < ty->count && needs_construction(et)) {
            Expr* first = cast(
                addr_of(index(var_ref(v, dloc), int_lit(i64(given), long_type), dloc)), ptr(et)
            );
            i64 rest = ty->count - i64(given);
            if (init) no_explicit_default(et, dloc);
            group->list().push_back(expr_stmt(
                init ? value_construct_elems(et, first, rest, dloc)
                     : call(array_helper(et, false), {first, int_lit(rest, long_type)}, dloc),
                dloc
            ));
        }
        live_.resize(elems_mark);
        register_live(v);
    } else if (cxx() && ty->kind == TypeKind::Array && init && init->kind == ExprKind::InitList
               && ty->base->needs_zero_init()) {
        Var* v = declared();
        init = elide_elements(ty, init);
        Expr* seq = nullptr;
        usize elems_mark = live_.size();
        for (usize k = 0; k < init->args().size(); ++k) {
            if (ty->base->is_owning()) check_owning_init(ty->base, init->args()[k], OwnInit::Copy);
            if (k) track_constructed(seq, index(var_ref(v, dloc), int_lit(i64(k - 1), long_type), dloc), ty->base, dloc);
            add_elem_cleanup(init->args()[k], elems_mark);
            seq = comma(
                seq,
                assign(index(var_ref(v, dloc), int_lit(i64(k), long_type), dloc), init->args()[k])
            );
        }
        live_.resize(elems_mark);
        if (seq) group->list().push_back(expr_stmt(seq, dloc));
        register_live(v);
    } else if (ty->is_vector() && init && init->kind != ExprKind::InitList && same_type(init->ty, ty)
               && ctor_copied_vector(ty)) {
        check_elem_copy(init, true);
        Var* v = add_local(name, ty, dloc);
        d->var = v;
        d->expr = vec_construct_from(var_ref(v, dloc), init, dloc);
        group->list().push_back(d);
        register_live(v);
    } else if ((ty->is_vector() && paren)
               || (ty->is_string()
                   && ((paren && args.size() >= 2)
                       || (!paren && init && init->kind == ExprKind::InitList && init->args().size() == 2 &&
                           init->args()[0]->ty->is_ptr())))) {
        Var* v = add_local(name, ty, dloc);
        d->var = v;
        d->expr = paren ? owning_ctor(v, args, dloc)
                        : string_ctor2(var_ref(v, dloc), init->args()[0], init->args()[1], dloc);
        group->list().push_back(d);
        register_live(v);
    } else {
        if (paren && args.size() == 1) init = args[0];
        if (paren && args.empty() && ty->is_scalar())
            init = mk(ExprKind::InitList, void_type, dloc);
        if (ty->kind == TypeKind::Void) diag_kind(DiagKind::IncompleteType), fatal(dloc, "variable has incomplete type 'void'");
        if (ty->is_class() && !init) {
            declared();
        } else {
            if (cxx() && init && ty->is_vector()) check_elem_copy(init, true);
            if (init_last && init && init->kind != ExprKind::InitList && cxx())
                conv_ctx_ = {ConvCtx::Init, init, init_from, init_last, interner().name(name)};
            Expr* checked = init ? check_init(ty, init, paren ? InitKind::Direct : !init_last && init->kind == ExprKind::InitList ? InitKind::List : InitKind::Copy) : nullptr;
            conv_ctx_ = {};
            i64 cv;
            if (ds.is_const && ty->is_integer() && checked && checked->kind != ExprKind::Int) {
                bool sv = exchange(ce_no_ptr_int_, !ds.is_constexpr);
                bool ok = (ds.is_constexpr || !never_constant(checked, nullptr)) && const_eval(checked, &cv);
                ce_no_ptr_int_ = sv;
                if (ok) checked = int_lit(cv, ty, dloc);
                else if (ds.is_constexpr) constexpr_failed(name, dloc);
            }
            Var *v = early ? early : add_local(name, ty, dloc), *image = nullptr;
            if (ty->is_scalar() && warn_on(Warn::UnusedVariable)) note_unused_candidate(v, ld.spec_from);
            if (!init && w_uninit_ && ty->is_scalar() && !ds.is_static && !ds.is_extern && !in_runtime())
                [[unlikely]] uninit_cands_.push_back({fn_, v, pos_});
            if (cxx() ? ds.is_const && (!ty->elem()->is_ptr() || (ds.is_constexpr && ty->kind == TypeKind::Array))
                      : c_const)
                v->is_const = true;
            if (ds.is_const && !(ds.cv & Type::cv_volatile) && !ty->vol && ty->is_integer() && checked
                && checked->kind == ExprKind::Int) {
                v->const_init = true;
                v->const_value = checked->ival;
            } else if (Vec<u64> l; !cxx() && ds.is_constexpr && (is_i128(ty) || ty->bitw > 64) && init && bigint_const_limbs(init, ty, &l)) {
                v->data().assign(reinterpret_cast<u8*>(l.data()), reinterpret_cast<u8*>(l.data() + l.size()));
                v->const_agg = true;
            }
            if (ds.is_constexpr && checked && ty->is_float() && checked->kind != ExprKind::InitList) {
                f64 dv;
                if (const_eval_float(cast(checked, ty), &dv)) {
                    v->data().resize(ty->size > 8 && !x87_ld() ? ty->size : 8);
                    if (ty->size == 4) {
                        f32 fv = f32_value(dv);
                        std::memcpy(v->data().data(), &fv, 4);
                    } else {
                        std::memcpy(v->data().data(), &dv, 8);
                    }
                    v->const_agg = true;
                    checked = mk(ExprKind::Float, ty, dloc);
                    checked->fval = ty->size == 4 ? f32_as_f64(f32_value(dv)) : dv;
                    if (ty->size <= 8 || !x87_ld())
                        constexpr_image_of_[v] = constant_object(
                            ty, Vec<u8>(v->data().begin(), v->data().begin() + ty->size), {}, dloc
                        );
                } else {
                    constexpr_failed(name, dloc);
                }
            }
            if (ds.is_constexpr && checked && checked->kind != ExprKind::InitList
                && (ty->is_ptr() || (ty->is_float() && ty->size > 8 && x87_ld()))
                && const_eval_into(v, bin(ExprKind::Assign, ty, var_ref(v, dloc), checked), v->data()))
                image = constexpr_image_of_[v] = constant_object(ty, v->data(), v->relocs(), dloc);
            if (ds.is_constexpr && checked && ty->is_aggregate()) {
                if (const_eval_data(checked, ty, v->data())) {
                    v->const_agg = true;
                    auto numbers = [](auto& self, const Type* t) -> bool {
                        if (t->kind == TypeKind::Array) return self(self, t->base);
                        if (t->is_class() && t->sd && !t->sd->polymorphic) {
                            for (const Field& f : t->sd->fields)
                                if (!self(self, f.ty)) return false;
                            return t->sd->bases.empty();
                        }
                        return t->is_arith() && !t->mem_of;
                    };
                    if (numbers(numbers, ty)) image = constexpr_image_of_[v] = constant_object(ty, v->data(), {}, dloc);
                } else {
                    constexpr_failed(name, dloc);
                }
            }
            d->var = v;
            Var* pt = cxx() && checked && ty->is_owning() && checked->kind == ExprKind::Comma
                    && checked->b->kind == ExprKind::Var && !v->global
                ? checked->b->var
                : nullptr;
            if (pt && pt != v && pt->prvalue && !pt->alias && !pt->in_return_slot && !pt->no_dtor && !pt->global
                && same_type(pt->ty, ty) && std::find(temps_.begin() + tmark, temps_.end(), pt) != temps_.end()) {
                pt->alias = v;
                pt->no_dtor = true;
                d->expr = checked;
            } else if (checked && ty->is_vector()) d->expr = assign(var_ref(v, dloc), checked);
            else if (checked && checked->kind != ExprKind::InitList
                     && !(checked->kind == ExprKind::Str && ty->kind == TypeKind::Array))
                d->expr = assign(var_ref(v, dloc), checked);
            else
                d->expr = checked;
            if (image)
                d->expr = bin(ExprKind::Assign, ty, var_ref(v, dloc), var_ref(image, dloc));
            if (ds.is_constexpr && cxx() && ty->kind == TypeKind::Ptr && d->expr)
                const_eval_into(v, d->expr, v->data()) ? void(v->const_agg = true) : constexpr_failed(name, dloc);
            group->list().push_back(d);
            if (ty->is_owning() || ty->kind == TypeKind::Array) register_live(v);
        }
    }
}

Vec<Var*> Parser::scope_vars(usize from) {
    Vec<Var*> r;
    if (!cxx() || in_runtime()) return r;
    for (usize i = max<usize>(from, fn_depth_); i < scopes_.size(); ++i)
        for (u32 sym : scopes_[i])
            for (const Entry& e : table_[sym])
                if (e.kind == EntryKind::Var && e.depth == i && i > 0 && !static_cast<Var*>(e.p)->global
                    && !static_cast<Var*>(e.p)->is_temp
                    && !interner().name(sym).starts_with("__"))
                    r.push_back(static_cast<Var*>(e.p));
    return r;
}

bool Parser::bypass_ill_formed(Var* v, bool dtor) {
    if (Type* e = v->ty->elem(); v->ty->kind == TypeKind::Ref
        || (e->is_struct() && (dtor || trivially_destructible(e))
            && (!trivially_default_constructible(v->ty) || !trivially_destructible(e))))
        return true;
    if (auto it = bypass_scan_.find(v); it != bypass_scan_.end()) return it->second;
    return bypass_scan_[v] = [&] {
        usize k = SIZE_MAX;
        for (usize i = pos_; i-- > 0;) {
            const Token& t = toks_[i];
            if (k != SIZE_MAX && t.line < v->loc.line) break;
            if (t.kind == Tok::Ident && t.sym == v->name && t.line == v->loc.line && t.col >= v->loc.col) k = i;
        }
        if (k == SIZE_MAX) return false;
        if (toks_[k + 1].kind == Tok::LParen) return true;
        for (usize j = k + 1, d = 0; j < toks_.size(); ++j) {
            Tok kd = toks_[j].kind;
            if (kd == Tok::LParen || kd == Tok::LBrack) ++d;
            else if ((kd == Tok::RParen || kd == Tok::RBrack) && d > 0) --d;
            else if (d == 0 && (kd == Tok::Assign || kd == Tok::LBrace)) return true;
            else if (d == 0 && (kd == Tok::Semi || kd == Tok::Comma || kd == Tok::Colon)) return false;
        }
        return false;
    }();
}

void Parser::goto_destroys(GotoSite& g, const Vec<LiveObj>& at_label, ListRef<Var*> label_vars) {
    Vec<Stmt*> ds;
#if FTLC_CUDA
    Vec<LiveObj> live_here = exchange(live_, g.live);
    Vec<OpenTry> tries_here = exchange(open_tries_, g.tries);
    usize boundary_here = exchange(exc_boundary_, g.exc_boundary);
#endif
    const usize live_shared = usize(std::ranges::mismatch(g.live, at_label, [](const LiveObj& a, const LiveObj& b) {
        return a.v == b.v && a.cleanup == b.cleanup;
    }).in1 - g.live.begin());
    for (usize i = g.live.size(); i-- > live_shared;) {
        const LiveObj& o = g.live[i];
        if (o.exc_only) continue;
        bool kept = any_of(at_label, [&](const LiveObj& l) {
            return l.v == o.v && l.cleanup == o.cleanup;
        });
#if FTLC_CUDA
        live_.resize(i);
        if (!kept) ds.push_back(outside_tries(tries_opened_after(i), [&] { return destroy_live(o); }));
#else
        if (!kept) ds.push_back(destroy_live(o));
#endif
    }
#if FTLC_CUDA
    live_ = std::move(live_here), open_tries_ = std::move(tries_here), exc_boundary_ = boundary_here;
#endif
    auto crosses = [&](Var* l) {
        StringView n = interner().name(g.label), v = interner().name(l->name);
        fatal(g.block->loc, "jump to label '{}' crosses initialization of '{}'", n,
              v);
    };
    for (const LiveObj& l : std::span(at_label).subspan(live_shared))
        if (cxx() && !l.exc_only && !l.cleanup && !in_runtime()
            && !trivially_default_constructible(l.v->ty, false, false)
            && none_of(g.live, [&](const LiveObj& o) { return o.v == l.v; }))
            crosses(l.v);
    auto [lv, gv] = std::ranges::mismatch(label_vars, g.vars);
    const std::span<Var* const> g_tail(gv, g.vars.end());
    const bool big = g_tail.size() > 8;
    UnorderedSet<Var*> g_set;
    if (big && lv != label_vars.end()) g_set.insert(g_tail.begin(), g_tail.end());
    for (; lv != label_vars.end(); ++lv)
        if (!(big ? g_set.contains(*lv) : contains(g_tail, *lv)) && bypass_ill_formed(*lv, false)
            && !contains(g.vars, *lv))
            crosses(*lv);
    for (const LiveObj& l : at_label)
        if (l.cleanup && vla_types_.contains(l.v)
            && none_of(g.live, [&](const LiveObj& o) { return o.v == l.v; })) {
            StringView n = interner().name(g.label), v = interner().name(l.v->name);
            fatal(g.block->loc, "jump to label '{}' into the scope of the variable-length array '{}'",
                  n, v);
        }
    if (!ds.empty()) g.block->list().insert(g.block->list().begin(), ds.begin(), ds.end());
}

[[noreturn, gnu::cold]] void Parser::missing_brace(SrcLoc at) {
    auto indent = [&](usize k) {
        while (k > 0 && toks_[k - 1].line == toks_[k].line) --k;
        return toks_[k].col;
    };
    Vec<usize> open;
    usize bad = SIZE_MAX;
    for (usize k = 0; k < pos_; ++k)
        if (toks_[k].kind == Tok::LBrace) open.push_back(k);
        else if (toks_[k].kind == Tok::RBrace && !open.empty()) {
            usize o = take_back(open);
            if (bad == SIZE_MAX && toks_[k].line != toks_[o].line && indent(k) < indent(o)) bad = o;
            if (open.empty()) bad = SIZE_MAX;
        }
    if (!open.empty() && !diag_quiet())
        diag_note_at(toks_[bad != SIZE_MAX ? bad : open.back()].loc(), "probably not closed: this '{'");
    fatal(at, "function definition is not allowed here: is a '}' missing above?");
}

Stmt* Parser::block() {
    Stmt* b = mk_stmt(StmtKind::Block, peek().loc());
    b->is_default = true;
    expect(Tok::LBrace);
    push_scope();
    while (!accept(Tok::RBrace)) {
        if (is(Tok::Eof)) fatal(b->loc, "unterminated block");
        usize at = pos_;
        if (recoverable()) guarded_statement(b->list());
        else b->list().push_back(statement());
        if (w_unreach_) check_unreachable_after(at);
        if (w_perf_ && cont_depth_.empty()) check_endl_in_loop(at);
        if (w_costly_stmt_) check_costly_statement(at);
    }
    emit_destroys(depth() - 1, true, b->list());
    pop_scope();
    return b;
}

#if FTLC_CUDA
usize Parser::declarator_end(usize k, bool nested) const {
    bool points = false;
    for (;; ++k, points = true) {
        const Tok t = peek(k).kind;
        if (t == Tok::Star || t == Tok::Amp || t == Tok::AmpAmp || t == Tok::KwConst || t == Tok::KwVolatile) continue;
        const usize star = member_pointer_star(k);
        if (!star) break;
        k = star;
    }
    if (peek(k).kind == Tok::LParen) {
        k = declarator_end(k + 1, true);
        if (!k || peek(k).kind != Tok::RParen) return 0;
    } else if (peek(k).kind != Tok::Ident || peek(k).sym == S_this || (!points && is_type_start(k))) return 0;
    for (++k;;) {
        if (peek(k).kind == Tok::LBrack) {
            k = paren_close(k) + 1;
            continue;
        }
        if (peek(k).kind != Tok::LParen) return k;
        if (peek(k + 1).kind != Tok::RParen && peek(k + 1).kind != Tok::Ellipsis && !is_type_start(k + 1))
            return nested ? 0 : k;
        k = paren_close(k) + 1;
        auto exceptions = [&] {
            return peek(k).kind == Tok::KwNoexcept || (peek(k).kind == Tok::Ident && peek(k).sym == S_throw);
        };
        auto qualifier = [&] {
            const Tok t = peek(k).kind;
            return t == Tok::KwConst || t == Tok::KwVolatile || t == Tok::Amp || t == Tok::AmpAmp;
        };
        while (qualifier() || exceptions())
            k = exceptions() && peek(k + 1).kind == Tok::LParen ? paren_close(k + 1) + 1 : k + 1;
    }
}

bool Parser::declares_in_parens(usize k) const {
    k = declarator_end(k, false);
    if (!k) return false;
    if (peek(k).kind == Tok::LParen) k = paren_close(k) + 1;
    else if (peek(k).kind == Tok::Assign || peek(k).kind == Tok::LBrace || peek(k).kind == Tok::Colon) return true;
    return peek(k).kind == Tok::Semi || peek(k).kind == Tok::Comma;
}

#endif
bool Parser::starts_decl() {
    Tok first = peek().kind;
    if (first == Tok::Ident && (peek().sym == S_alignas || peek().sym == S__Alignas)
        && peek(1).kind == Tok::LParen && !lookup(peek().sym))
        return true;
    if (first == Tok::Ident) {
        Tok k1 = peek(1).kind;
        if (is_assign_or_incdec(k1)) return false;
        if (cxx() && (k1 == Tok::Dot || k1 == Tok::Arrow) && peek().sym >= S_known_end) return false;
    }
    if (!is_type_start(0) && !(cxx() && first == Tok::Ident && range_type_renamed() && is_type_start(0))) return false;
    bool spec = first == Tok::Ident && (name_class(peek().sym) & NameSpec);
    if (spec && (is_ident(S___ftl_cleanup) || is_ident(S___ftl_vector_size) || is_ident(S___ftl_gvec_size)
         || is_ident(S___ftl_mode))
        && peek(1).kind == Tok::LParen) return true;
    if (spec && (is_ident(S_typeof) || is_ident(S___typeof__) || is_ident(S___typeof) || is_ident(S_typeof_unqual)
        || is_ident(S_union)))
        return true;
    if (spec && !cxx() && (is_ident(S__BitInt) || is_ident(S__Atomic) || is_ident(S_alignas) || is_ident(S__Alignas)))
        return true;
    if (spec && cxx() && peek(1).kind == Tok::LParen
        && (is_ident(S_decltype) || is_ident(S___remove_cv) || is_ident(S___remove_reference) || is_ident(S___remove_cvref)
            || is_ident(S___remove_pointer) || is_ident(S___underlying_type))) {
        usize k = paren_close(1) + 1;
        for (bool named = false;;) {
            if (peek(k).kind == Tok::ColonColon && peek(k + 1).kind == Tok::Ident) {
                k += 2, named = true;
                continue;
            }
            if (!named || peek(k).kind != Tok::Lt) break;
            usize j = k;
            for (int d = 0; peek(j).kind != Tok::Eof && peek(j).kind != Tok::Semi;) {
                d += angle_nesting(peek(j++).kind);
                if (d <= 0) break;
            }
            if (peek(j).kind == Tok::LParen) return false;
            if (peek(j).kind != Tok::ColonColon) break;
            k = j;
        }
        Tok a = peek(k).kind;
        return a == Tok::Ident || a == Tok::Star || a == Tok::Amp || a == Tok::AmpAmp || a == Tok::KwConst
#if FTLC_CUDA
            || a == Tok::ColonColon || (a == Tok::Lt && k > paren_close(1) + 1)
            || (a == Tok::LParen && declares_in_parens(k));
#else
            || a == Tok::ColonColon || (a == Tok::Lt && k > paren_close(1) + 1);
#endif
    }
    if (cxx() && first == Tok::KwTypename) {
#if FTLC_CUDA
        usize k = is_ident(S_decltype, 1) && peek(2).kind == Tok::LParen ? paren_close(2) + 1 : 1;
#else
        usize k = 1;
#endif
        while (peek(k).kind == Tok::ColonColon || peek(k).kind == Tok::KwTemplate || peek(k).kind == Tok::Ident) {
            Tok t = peek(k++).kind;
            if (t == Tok::Ident && peek(k).kind == Tok::Lt)
                for (int d = 0; peek(k).kind != Tok::Eof && peek(k).kind != Tok::Semi;) {
                    d += angle_nesting(peek(k++).kind);
                    if (d <= 0) break;
                }
            if (t == Tok::Ident && peek(k).kind != Tok::ColonColon) break;
        }
#if FTLC_CUDA
        return peek(k).kind == Tok::LParen ? declares_in_parens(k) : peek(k).kind != Tok::LBrace;
#else
        return !(peek(k).kind == Tok::LBrace || (peek(k).kind == Tok::LParen && peek(k + 1).kind == Tok::RParen));
#endif
    }
    usize k = first == Tok::ColonColon ? 1 : 0;
    for (usize end; qual_chain(k, &end) != -1;) k += 2;
    if (peek(k).kind == Tok::Ident) {
        if (cxx() && (peek(k + 1).kind == Tok::Dot || peek(k + 1).kind == Tok::Arrow))
            return false;
        if (cxx() && cur_class_ && k == 0) {
            u32 off;
            if (find_field(cur_class_, peek(k).sym, &off) && !block_type_in_method(lookup(peek(k).sym))) return false;
        }
        ++k;
        if (peek(k).kind == Tok::Lt) {
            int d = 0;
            do {
                Tok t = peek(k).kind;
                if (t == Tok::LParen) k = paren_close(k);
                d += angle_nesting(t);
                if (t == Tok::Eof || t == Tok::Semi)
                    return true;
                ++k;
            } while (d > 0);
        }
        bool qualified = false;
        if (cxx() && k == 1 && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident && peek(3).kind == Tok::Lt)
            if (const Entry* ce = lookup(peek(0).sym); ce && ce->kind == EntryKind::Type) {
                for (Type* ct = static_cast<Type*>(ce->p); ct && ct->is_struct();
                     ct = ct->sd->bases.empty() ? nullptr : ct->sd->bases[0].ty) {
                    lazy_named(ct->sd, peek(2).sym);
                    for (TemplateDef* m : ct->sd->member_templates)
                        if (m->name == peek(2).sym && !m->is_class) return false;
                }
            }
        while (peek(k).kind == Tok::ColonColon && peek(k + 1).kind == Tok::Ident) {
            Tok after = peek(k + 2).kind;
            if (cxx() && peek(k + 1).sym == S_operator) return false;
            if (cxx() && after == Tok::LParen) {
                usize j = k + 3;
                bool member = false;
                while (peek(j).kind == Tok::Ident && peek(j + 1).kind == Tok::ColonColon) j += 2, member = true;
                if (member && peek(j).kind == Tok::Star) return true;
#if FTLC_CUDA
                if (!member && (peek(j).kind == Tok::Star || peek(j).kind == Tok::Amp) && declares_in_parens(k + 2)) {
#else
                if (!member && (peek(j).kind == Tok::Star || peek(j).kind == Tok::Amp) && peek(j + 1).kind == Tok::Ident
                    && peek(j + 2).kind == Tok::RParen
                    && (peek(j + 3).kind == Tok::LParen || peek(j + 3).kind == Tok::LBrack)) {
#endif
                    usize sv = pos_, paren = pos_ + k + 2;
                    bool type = false;
                    softly([&] {
                        Type* t = decl_spec().ty;
                        type = t && pos_ == paren;
                        return true;
                    });
                    pos_ = sv;
                    if (type) return true;
                }
            }
            if (after == Tok::LParen || after == Tok::Assign || after == Tok::Dot || after == Tok::Semi
                || after == Tok::PlusPlus || after == Tok::MinusMinus || after == Tok::LBrack || after == Tok::PlusEq
                || after == Tok::MinusEq || after == Tok::Arrow || after == Tok::Shl)
                return false;
            if (cxx() && after == Tok::Lt) {
                usize j = k + 3;
                for (int d = 1; d > 0 && peek(j).kind != Tok::Eof && peek(j).kind != Tok::Semi; ++j)
                    d += angle_nesting(peek(j).kind);
                if (peek(j).kind == Tok::LParen) return false;
                if (peek(j).kind == Tok::ColonColon && peek(j + 1).kind == Tok::Ident) {
                    k = j;
                    qualified = true;
                    continue;
                }
                Tok a = peek(j).kind;
                if (is_assign_or_incdec(a) || a == Tok::Dot || a == Tok::Arrow || a == Tok::LBrack) return false;
                if (a == Tok::LBrace) return false;
            }
            k += 2;
            qualified = true;
        }
        if (qualified && cxx()
            && (peek(k).kind == Tok::AmpAmp || peek(k).kind == Tok::Amp || peek(k).kind == Tok::Star)) {
            usize sv = pos_;
            bool value = false;
            softly([&] {
                decl_spec();
                value = is(Tok::ColonColon) && peek(1).kind == Tok::Ident;
                return true;
            });
            pos_ = sv;
            if (value) return false;
        }
        if (qualified && peek(k).kind != Tok::Ident && peek(k).kind != Tok::Star && peek(k).kind != Tok::Amp
            && peek(k).kind != Tok::AmpAmp && peek(k).kind != Tok::KwConst && peek(k).kind != Tok::ColonColon
#if FTLC_CUDA
            && peek(k).kind != Tok::LBrace && peek(k).kind != Tok::Lt && peek(k).kind != Tok::KwAuto
            && peek(k).kind != Tok::KwConstexpr && peek(k).kind != Tok::KwStatic && peek(k).kind != Tok::KwVolatile)
#else
            && peek(k).kind != Tok::LBrace && peek(k).kind != Tok::Lt && peek(k).kind != Tok::KwAuto)
#endif
            return false;
        if (qualified && (peek(k).kind == Tok::AmpAmp || peek(k).kind == Tok::Amp || peek(k).kind == Tok::Star)) {
            Tok a2 = peek(k + 2).kind;
            if (!(peek(k + 1).kind == Tok::Ident
                  && (a2 == Tok::Assign || a2 == Tok::LBrace || a2 == Tok::Semi || a2 == Tok::Comma || a2 == Tok::Colon
                      || a2 == Tok::LBrack || a2 == Tok::LParen))
                && !(peek(k).kind == Tok::Star
                     && (peek(k + 1).kind == Tok::Star || peek(k + 1).kind == Tok::KwConst
                         || ((peek(k + 1).kind == Tok::Amp || peek(k + 1).kind == Tok::AmpAmp)
                             && peek(k + 2).kind == Tok::Ident)))
                && !(peek(k + 1).kind == Tok::LParen
                    && (peek(k + 2).kind == Tok::Star || peek(k + 2).kind == Tok::Amp
                    || (peek(k + 2).kind == Tok::Ident && peek(k + 3).kind == Tok::ColonColon)) && [&] {
                       usize sv = pos_, end = pos_ + k;
                       bool type = false;
                       softly([&] { return (type = decl_spec().ty && pos_ == end), true; });
                       pos_ = sv;
                       return type;
                   }()))
                return false;
        }
        if (peek(k).kind == Tok::ColonColon) return false;
        if (peek(k).kind == Tok::LBrace) return false;
#if FTLC_CUDA
    } else if (peek(k).kind >= Tok::KwInt && peek(k).kind <= Tok::KwFloat) {
#else
    } else if (peek(k).kind >= Tok::KwInt && peek(k).kind <= Tok::KwDouble) {
#endif
        ++k;
        while (peek(k).kind == Tok::KwLong || peek(k).kind == Tok::KwInt || peek(k).kind == Tok::KwUnsigned
               || peek(k).kind == Tok::KwShort || peek(k).kind == Tok::KwChar || peek(k).kind == Tok::KwConst)
            ++k;
    } else {
        return true;
    }
#if FTLC_CUDA
#else
    if (peek(k).kind == Tok::LParen) {
        usize m = k + 1 + (peek(k + 1).kind == Tok::ColonColon);
        while (peek(m).kind == Tok::Ident) {
            usize j = m + 1;
            if (peek(j).kind == Tok::Lt && cxx()) {
                ++j;
                for (int d = 1; d > 0 && peek(j).kind != Tok::Eof && peek(j).kind != Tok::Semi && peek(j).kind != Tok::LBrace; ++j)
                    d += peek(j).kind == Tok::Lt ? 1 : peek(j).kind == Tok::Gt ? -1 : peek(j).kind == Tok::Shr ? -2 : 0;
            }
            if (peek(j).kind != Tok::ColonColon) break;
            m = j + 1;
        }
        if (m > k + 2 && peek(m - 1).kind == Tok::ColonColon && peek(m).kind == Tok::Star) return true;
    }
#endif
    if (peek(k).kind == Tok::LParen && cxx() && is_ident(S_decltype, k + 1) && peek(k + 2).kind == Tok::LParen) {
        usize j = closer(pos_ + k + 2) + 1;
        if (toks_[j].kind == Tok::ColonColon && toks_[j + 1].kind == Tok::Star) return true;
    }
#if FTLC_CUDA
#else
    usize in = k + 1;
    if (cxx())
        while (peek(in).kind == Tok::LParen) ++in;
    if (peek(k).kind == Tok::LParen && peek(in).kind != Tok::Star && peek(in).kind != Tok::Amp
        && !(peek(in).kind == Tok::AmpAmp && peek(in + 1).kind == Tok::Ident && peek(in + 2).kind == Tok::RParen)
        && cxx()) {
        usize c = paren_close(k);
        Tok after = peek(c + 1).kind;
#endif
#if FTLC_CUDA
    return peek(k).kind != Tok::LParen || !cxx() || declares_in_parens(k);
#else
        bool one_name = peek(in).kind == Tok::Ident && c == in + (in - k) && !is_type_start(in);
        bool decl = ((after == Tok::LBrack || after == Tok::Assign)
                     && (one_name || (peek(k + 1).kind == Tok::LParen && peek(k + 2).kind == Tok::Star)))
            || (one_name
                && (after == Tok::Semi || after == Tok::Comma || after == Tok::LParen || after == Tok::LBrace));
        if (!decl) return false;
        if (one_name && after == Tok::LParen) {
            Tok next = peek(paren_close(c + 1) + 1).kind;
            if (next != Tok::Semi && next != Tok::Comma) return false;
        }
    }
    if (peek(k).kind == Tok::LParen && cxx()) {
        usize j = paren_close(k);
        for (usize i = pos_ + k + 1; i < pos_ + j; i = top_next(i))
            if (toks_[i].kind == Tok::Comma) return false;
        Tok after = peek(j + 1).kind;
        if (after == Tok::Dot || after == Tok::Arrow) return false;
        if (peek(in).kind == Tok::Star || peek(in).kind == Tok::Amp) {
            if (is_ident(S_this, in + 1)) return false;
            switch (after) {
                case Tok::Shl: case Tok::Shr: case Tok::Plus: case Tok::Minus: case Tok::Star: case Tok::Slash:
                case Tok::Percent: case Tok::EqEq: case Tok::Ne: case Tok::Lt: case Tok::Gt: case Tok::Le: case Tok::Ge:
                case Tok::AmpAmp: case Tok::PipePipe: case Tok::Pipe: case Tok::Caret: case Tok::Question:
                case Tok::PlusPlus: case Tok::MinusMinus: return false;
                default: break;
            }
        }
    }
    return true;
#endif
}

const Vec<Pair<u32, i64>>* Parser::using_enum_scope(Type*& et) {
    SrcLoc loc = peek().loc();
    et = decl_spec().ty;
    if (!et->is_enum && !in_runtime() && !is_dependent(et))
        fatal(loc, "'using enum' of non-enumeration type '{}'", Types::display(et));
    return enum_scope(et);
}

Stmt* Parser::statement() {
    if (++nest_depth_ > max_nest_depth) [[unlikely]]
        nesting_exceeded();
    if (stack_low()) stack_overflow(nesting_loc());
    Stmt* s = statement_scoped();
    --nest_depth_;
    return s;
}

void Parser::c_block_edge(bool enter) {
    if (enter) scopes_.emplace_back();
    else if (!scopes_.back().empty() || (!block_tags_.empty() && block_tags_.back().depth >= depth())) pop_scope();
    else scopes_.pop_back();
}

Stmt* Parser::statement_scoped() {
    if (peek().kind == Tok::Ident && (peek().sym == sym_likely_mark_ || peek().sym == sym_unlikely_mark_)) {
        i8 l = peek().sym == sym_likely_mark_ ? 1 : -1;
        next();
        Stmt* s = statement();
        if (s->kind == StmtKind::Block && !s->clist().empty() && s->clist()[0]->kind == StmtKind::Case) {
            for (Stmt* c : s->clist())
                if (c->kind == StmtKind::Case) c->likely = l;
        } else {
            s->likely = l;
        }
        return s;
    }
    usize mark = temps_.size();
    usize saved_mark = stmt_temp_mark_;
    stmt_temp_mark_ = mark;
    Stmt* s = statement_inner();
    stmt_temp_mark_ = saved_mark;
    Var* keep = nullptr;
    if (stmt_expr_level_ == int(nest_depth_) && s->kind == StmtKind::Expr && s->expr
        && s->expr->ty->kind != TypeKind::Void && is(Tok::RBrace) && peek(1).kind == Tok::RParen)
        s = stmt_expr_tail(s, mark, &keep);
    Expr* d = temps_.size() > mark ? flush_temps(mark) : nullptr;
    if (keep) temps_.push_back(keep);
    return d ? block_of({s, expr_stmt(d, s->loc)}, s->loc) : s;
}

Stmt* Parser::stmt_expr_tail(Stmt* s, usize mark, Var** keep) {
    Expr* e = s->expr;
    SrcLoc loc = s->loc;
    if (cxx() && e->ty->is_struct()) {
        Expr* last = comma_last(e);
        Var* t = nullptr;
        Expr* init = e;
        if (last->kind == ExprKind::Var && last->var->is_temp
            && std::find(temps_.begin() + mark, temps_.end(), last->var) != temps_.end()) {
            t = last->var;
        } else if (!last->is_lvalue()) {
            init = materialize(e);
            Expr* l = comma_last(init);
            if (l->kind == ExprKind::Var && l->var->is_temp) t = l->var;
        } else {
            t = new_temp(Types::unqual(e->ty), loc);
            Expr* d = var_ref(t, loc);
            init = e->ty->is_class() ? copy_into(d, e, loc, true) : copy_owning(d, e, loc, true);
            temp_dtor(t);
        }
        if (!t) return s;
        auto it = std::find(temps_.begin() + mark, temps_.end(), t);
        if (it != temps_.end()) {
            temps_.erase(it);
            *keep = t;
        }
        s->expr = cast(init, void_type);
        t->prvalue = true;
        stmt_expr_value_ = var_ref(t, loc);
        return s;
    }
    if (temps_.size() <= mark) return s;
    e = rvalue(e);
    Var* t = new_temp(e->ty, loc);
    s->expr = assign(var_ref(t, loc), e);
    stmt_expr_value_ = var_ref(t, loc);
    return s;
}

bool Parser::continues_to(Stmt* s, u32 label) {
    if (!s) return false;
    auto in_expr = [&](auto& self, Expr* e) -> bool {
        if (!e) return false;
        bool any = continues_to(e->body_stmt(), label);
        any = self(self, e->a) || any;
        any = self(self, e->b) || any;
        any = self(self, e->third()) || any;
        for (Expr* x : e->cargs()) any = self(self, x) || any;
        return any;
    };
    switch (s->kind) {
        case StmtKind::Continue:
            s->kind = StmtKind::Goto;
            s->label = label;
            return true;
        case StmtKind::While:
        case StmtKind::DoWhile:
        case StmtKind::For: return false;
        default: {
            bool any = in_expr(in_expr, s->expr);
            any = continues_to(s->body, label) || any;
            any = continues_to(s->else_stmt(), label) || any;
            for (Stmt* c : s->clist()) any = continues_to(c, label) || any;
            return any;
        }
    }
}

Stmt* Parser::jump_stmt(StmtKind kind, SrcLoc loc) {
    Stmt* s = mk_stmt(kind, loc);
    Vec<u32>& depths = kind == StmtKind::Break ? break_depth_ : cont_depth_;
    if (depths.empty() && !in_runtime())
        error(loc, kind == StmtKind::Break ? "break statement not within loop or switch"
                                            : "continue statement not within a loop");
    if (depths.empty() || live_.empty()) return s;
    Stmt* b = mk_stmt(StmtKind::Block, loc);
    emit_destroys(depths.back(), false, b->list());
    if (b->list().empty()) return s;
    b->list().push_back(s);
    return b;
}

Parser::MoveSource Parser::move_source(Expr* e) {
    auto is_param = [&](Var* v) { return contains(fn_->params, v); };
    if (e->kind == ExprKind::Var && ((e->var->cv & Var::obj_vol) || (e->ty->cv & Type::cv_volatile)))
        return {};
    if (e->kind == ExprKind::Var && !e->var->global && !is_param(e->var)) return {MoveSource::Local, e->var};
    Var* pv = e->kind == ExprKind::Deref && e->a->kind == ExprKind::Var ? e->a->var : nullptr;
    if (!pv || pv->ty->kind != TypeKind::Ref) return {};
    if (pv->ty->copy_in && is_param(pv)) return {MoveSource::Param, pv};
    if (pv->ty->rref && !pv->global) return {MoveSource::RRef, pv};
    return {};
}

void Parser::mark_musttail_return(Expr* e, SrcLoc loc) {
    Expr* c = e;
    while (c && c->kind == ExprKind::Cast) c = c->a;
    if (c && c->kind == ExprKind::Comma && c->a->kind == ExprKind::Call && c->b->kind == ExprKind::Var)
        c = c->a;
    if (c && c->kind == ExprKind::Call) c->bit_offset = Expr::musttail_call;
    else if (!in_runtime())
        warning(Warn::Musttail, loc, "FTLC does not make this 'musttail' return a tail call: its value is not the "
                "result of a call");
}

Stmt* Parser::return_stmt(SrcLoc loc) {
    bool saved_ref = ref_return_ctx_;
    ref_return_ctx_ = cxx() && fn_ && fn_->ty->base && (fn_->ty->base->kind == TypeKind::Ref
        || ((fn_->ty->base == decltype_auto_ret_ || fn_->ty->base == auto_ref_ret_) && !in_runtime()));
    Override sv_ret(ret_at_, pos_);
    bool parens = false;
    if (fn_ && fn_->ty->base == decltype_auto_ret_ && is(Tok::LParen) && toks_[closer(pos_) + 1].kind == Tok::Semi) {
        parens = true;
        for (usize i = pos_ + 1, end = closer(pos_); i < end; ++i) {
            Tok k = toks_[i].kind;
            if (opens(k)) i = closer(i);
            else if (k == Tok::Ellipsis) parens = false;
        }
    }
    usize e_from = pos_;
    Expr* e = is(Tok::Semi) ? nullptr : is(Tok::LBrace) && cxx() ? initializer() : expression();
    ref_return_ctx_ = saved_ref;
#if FTLC_CUDA
    if (!e && Cuda::on() && !fn_->cls && !fn_->ns && fn_->ty->base == int_type && interner().name(fn_->name) == "main")
        e = int_lit(0, int_type, loc);
#endif
    if (toks_[e_from - 1].suffix & SufMustTail) [[unlikely]] mark_musttail_return(e, loc);
    if (no_odr_use_fn_ == fn_) {
        expect(Tok::Semi);
        return mk_stmt(StmtKind::Empty, loc);
    }
    Var* id_var = nullptr;
    if ((fn_->ty->base == decltype_auto_ret_ || fn_->ty->base == auto_ref_ret_) && toks_[e_from].kind == Tok::Ident
        && toks_[e_from + 1].kind == Tok::Semi)
        if (const Entry* en = lookup(toks_[e_from].sym); en && en->kind == EntryKind::Var) {
            if (en->value == ref_nttp_mark || en->value == ref_nttp_const) {
                parens = true;
                if (e && e->kind == ExprKind::Int && e->var) e = use_var(e->var, e->loc);
            }
            else id_var = static_cast<Var*>(en->p);
        }
    Stmt* r = finish_return(e, {loc, e_from, parens, id_var});
    expect(Tok::Semi);
    return r;
}

Stmt* Parser::finish_return(Expr* e, const ReturnSyntax& syntax) {
    auto [loc, e_from, parens, id_var] = syntax;
    Stmt* s = mk_stmt(StmtKind::Return, loc);
    Stmt* value_stmt = nullptr;
    Var* nrvo_cand = nullptr;
    Var* tmp = nullptr;
    if (e && e->kind == ExprKind::InitList && !ret_slot_ && fn_->ty->base != auto_ret_) {
        if (e->args().size() > 1 && cxx() && !in_runtime() && fn_->ty->base && fn_->ty->base->is_scalar())
            fatal(e->loc, "cannot convert '<brace-enclosed initializer list>' to '{}' in return",
                  Types::display(fn_->ty->base));
        Type* rt = fn_->ty->base && fn_->ty->base->is_scalar() ? fn_->ty->base : int_type;
        e = e->args().empty() ? cast(int_lit(0, int_type, e->loc), rt, true) : e->args()[0];
        if (cxx() && fn_->ty->base && fn_->ty->base->is_scalar() && e->kind != ExprKind::InitList)
            brace_narrowing(e, fn_->ty->base);
    }
    if (cxx() && fn_->ty->base == decltype_auto_ret_ && e && e->kind != ExprKind::InitList && !e->is_lvalue()
        && !comma_last(e)->xvalue
        && !(e->kind == ExprKind::Assign && e->ty->is_class()) && !(comma_last(e)->kind == ExprKind::Var && (comma_last(e)->var->prvalue || comma_last(e)->var->is_temp))
        && designates_lvalue(e) && !in_runtime())
        e = lvalue_node(e);
    if (fn_->ty->base == auto_ret_ || fn_->ty->base == auto_ref_ret_ || fn_->ty->base == decltype_auto_ret_) {
        fn_->ret_by_auto = fn_->ty->base == auto_ret_, fn_->written_auto = written_auto(fn_);
        deduce_return(e, parens, id_var);
    } else if (fn_->ret_by_auto && cxx() && !in_runtime() && e && e->kind != ExprKind::InitList) {
        Type* t = e->ty->kind == TypeKind::Ref ? e->ty->base : e->ty;
        if (t->kind == TypeKind::Array) t = ptr(t->base);
        if (t->kind == TypeKind::Func) t = ptr(t);
        Type *a = Types::unqual(fn_->ty->base), *b = Types::unqual(t);
        for (; a->kind == TypeKind::Ptr && b->kind == TypeKind::Ptr; a = Types::unqual(a->base)) b = Types::unqual(b->base);
        if (!is_dependent(t) && !same_type(a, b))
            fatal(loc, "inconsistent deduction for auto return type: '{}' and then '{}'",
                  Types::display(fn_->ty->base), Types::display(t));
    }
    Type* rt = fn_->ty->base;
    if (!in_runtime() && rt) [[likely]] {
        if (!e && rt->kind != TypeKind::Void && rt != auto_ret_ && rt != auto_ref_ret_ && rt != decltype_auto_ret_)
            fatal(loc, "return-statement with no value, in function returning '{}'", Types::display(rt));
        if (e && rt->kind == TypeKind::Void && e->ty && e->ty->kind != TypeKind::Void && e->kind != ExprKind::InitList)
            fatal(loc, "return-statement with a value, in function returning 'void'");
    }
    if (wall_ && e && warn_on(Warn::ReturnLocalAddr) && !in_runtime()) check_return_lifetime(e, rt, e_from);
    if (e && rt->is_owning() && cxx() && e->kind != ExprKind::InitList) {
        conv_ctx_ = {ConvCtx::Return, e, e_from, pos_ - 1, {}};
        check_owning_init(rt, e, OwnInit::Copy);
        conv_ctx_ = {};
    }
    if (e && e->kind != ExprKind::InitList && (is_sf(rt) || is_sf(e->ty)) && !same_sf(rt, e->ty)) {
        if (is_number(is_sf(rt) ? e->ty : rt)) e = cast_full(e, rt);
    }
#if FTLC_CUDA
    if (e && cxx() && e->kind != ExprKind::InitList && (is_i128(rt) || is_i128(e->ty))
        && !(e->ty->is_struct() && e->ty->sd == rt->sd)) {
#else
    if (e && cxx() && e->kind != ExprKind::InitList && is_i128(rt) != is_i128(e->ty)) {
#endif
        Type* o = is_i128(rt) ? e->ty : rt;
#if FTLC_CUDA
        if (is_i128(o) || o->is_arith() || o->kind == TypeKind::Bool || o->is_enum) e = cast_full(e, rt);
#else
        if (o->is_arith() || o->kind == TypeKind::Bool || o->is_enum) e = cast_full(e, rt);
#endif
    }
    if (e) {
        if (ret_slot_) {
            Expr* slot = un(ExprKind::Deref, rt, var_node(ret_slot_, ret_slot_->ty, loc));
            if (rt->is_class() && cxx()) {
                if (e->kind == ExprKind::InitList) {
                    last_ctor_ = nullptr;
                    value_stmt = expr_stmt(cast(list_init(rt, slot, e, loc, InitKind::CopyList), void_type), loc);
                    temp_ctor_access(rt, loc);
                    nrvo_ok_ = false;
                } else if (!(e->ty->is_struct() && (e->ty->sd == rt->sd || is_base_of(rt, e->ty, nullptr)))) {
                    MoveSource ms = move_source(e);
                    if ((ms.kind == MoveSource::Local && ms.v->ty->kind != TypeKind::Array
                         && !(ms.v->ty->cv & Type::cv_volatile))
                        || (ms.kind == MoveSource::Param && ms.v->ty->base->is_struct()) || ms.kind == MoveSource::RRef)
                        e = as_xvalue(e);
                    Vec<Expr*> one{e};
                    conv_ctx_ = {ConvCtx::Return, e, e_from, pos_ - 1, {}};
                    Expr* c = construct(rt, slot, one, loc, in_runtime() ? InitKind::Direct : InitKind::Copy);
                    if (!c && conv_ctx_.e == e) conversion_error(e, rt);
                    conv_ctx_ = {};
                    if (!c)
                        cannot_convert(loc, e->ty, rt);
                    value_stmt = expr_stmt(cast(c, void_type), loc);
                    nrvo_ok_ = false;
                } else if (e->kind == ExprKind::Comma && e->b->kind == ExprKind::Var && e->b->var->prvalue
                           && e->b->ty->is_struct() && e->b->ty->sd == rt->sd) {
                    e->b->var->in_return_slot = true;
                    value_stmt = expr_stmt(cast(e, void_type), loc);
                    nrvo_ok_ = false;
                } else {
                    MoveSource ms = move_source(e);
                    Var* v = ms.v;
                    bool local = ms.kind == MoveSource::Local && v->ty->is_struct() && v->ty->sd == rt->sd
                        && !e->xvalue;
                    if ((ms.kind == MoveSource::Local && v->ty->is_struct()) || ms.kind == MoveSource::Param
                        || ms.kind == MoveSource::RRef)
                        e->xvalue = true;
                    bool ci = !in_runtime() && rt->sd->member_templates.empty();
                    value_stmt = expr_stmt(cast(copy_into(slot, e, loc, true, ci ? InitKind::Copy : InitKind::Direct), void_type), loc);
                    if (local) {
                        if (!nrvo_var_) nrvo_var_ = v;
                        if (nrvo_var_ != v) nrvo_ok_ = false;
                        nrvo_cand = v;
                        nrvo_stmts_.push_back(value_stmt);
                    } else {
                        nrvo_ok_ = false;
                    }
                }
            } else {
                if (e->kind == ExprKind::InitList && rt->is_string() && e->args().size() <= 1)
                    e = e->args().empty() ? str_literal("", loc) : e->args()[0];
                else if (e->kind == ExprKind::InitList && rt->is_string()
                         && e->args().size() == 2)
                    e = check_init(string_type, e);
                Expr* val;
                MoveSource::Kind mk = move_source(e).kind;
                if (cxx() && e->ty->is_class() && mk != MoveSource::None) e->xvalue = true;
                if (cxx() && e->ty->is_owning() && same_type(e->ty, rt)
                    && mk != MoveSource::None && (mk != MoveSource::RRef || !obj_const(e))
                    && !(post_exit_ && post_exit_->fn == fn_ && obj_const(e))) {
                    val = bin(ExprKind::Assign, rt, slot, e);
                    for (u32 off = 0; off < 24; off += 8)
                        val = comma(val, assign(member(e, off, long_type), int_lit(0, long_type)));
                } else {
                    val = copy_owning(slot, e, loc, true);
                }
                value_stmt = expr_stmt(un(ExprKind::Cast, void_type, val), loc);
            }
        } else if (rt->kind == TypeKind::Void) {
            value_stmt = expr_stmt(un(ExprKind::Cast, void_type, e), loc);
        } else if (rt->kind == TypeKind::Ref) {
            check_ref_init(rt, e, true, loc);
            bool own = fn_->loc.line && !fn_->inst_of && !(fn_->cls && fn_->cls->sd->is_closure);
            if (own) check_ref_rvalue(rt, e, fn_->ret_cv, false, loc);
            if (cxx() && !rt->rref && !(rt->pcv & Type::cv_const) && !(rt->base->cv & Type::cv_const)
                && !(fn_->ret_cv & Var::obj_const) && !in_runtime() && own && same_type(e->ty, rt->base)
                && (lvalue_like(e) || (e->kind == ExprKind::Int && e->var)) && !e->xvalue && !(rt->base->kind == TypeKind::Array && (rt->base->base->cv & Type::cv_const))
                && obj_const(e))
                fatal(
                    e->loc.line ? e->loc : loc, "binding reference of type '{}' to 'const {}' discards qualifiers",
                    Types::display(rt), Types::display(Types::unqual(e->ty)));
            Expr* p = bind_reference(rt, e);
            if (p->kind == ExprKind::AddrOf && p->vec_elem && p->a->a->loc.line) [[unlikely]]
                p->loc = p->a->a->loc;
            s->expr = cast(p, ptr(rt->base));
        } else {
            if (cxx() && rt->kind == TypeKind::Ptr) check_qual_drop(e, rt);
            if (rt->is_enum) check_enum_conv(e, rt);
            else if (e->ty->is_enum && rt->is_arith()) check_scoped_from(e, rt);
            check_implicit_conv(e, rt);
            s->expr = cast(e, rt);
        }
    }
    Vec<Stmt*> cleanup;
    if (value_stmt && ret_slot_ && has_exc_ && cxx() && rt->is_class() && elem_needs_dtor(rt)) {
        usize i = live_.size();
        while (i > 0 && live_[i - 1].depth > fn_depth_) --i;
        Vec<LiveObj> dying(live_.begin() + i, live_.end());
        usize cand_at = SIZE_MAX;
        for (usize k = 0; k < dying.size(); ++k)
            if (nrvo_cand && dying[k].v == nrvo_cand && !dying[k].exc_only) cand_at = k;
        if (cand_at != SIZE_MAX && !nrvo_flag_) nrvo_flag_ = new_temp(int_type, loc);
        auto with_slot = [&](bool above_cand, auto&& emit) {
            usize at = min(max(i, exc_boundary_), live_.size());
            live_.insert(live_.begin() + at, LiveObj{ret_slot_, fn_depth_, true});
            if (above_cand) live_[at].unless = nrvo_flag_;
            emit();
            live_.erase(live_.begin() + at);
        };
        with_slot(cand_at != SIZE_MAX, [&] {
            if (Expr* t = flush_temps(stmt_temp_mark_)) cleanup.push_back(expr_stmt(t, loc));
        });
        for (usize k = dying.size(); k-- > 0;) {
            live_.resize(i + k);
            if (!dying[k].exc_only)
#if FTLC_CUDA
                cleanup.push_back(outside_tries(tries_opened_after(i + k), [&] {
                    Stmt* d = nullptr;
                    with_slot(cand_at != SIZE_MAX && k > cand_at, [&] { d = destroy_live(dying[k]); });
                    return d;
                }));
#else
                with_slot(cand_at != SIZE_MAX && k > cand_at, [&] { cleanup.push_back(destroy_live(dying[k])); });
#endif
        }
        live_.resize(i);
        live_.insert(live_.end(), dying.begin(), dying.end());
    } else {
        if (Expr* t = flush_temps(stmt_temp_mark_)) cleanup.push_back(expr_stmt(t, loc));
        Vec<LiveObj> inner;
        if (stmt_expr_level_ >= 0 && stmt_expr_fn_ == fn_ && cxx()) {
            emit_destroys(stmt_expr_depth_, false, cleanup);
#if !FTLC_CUDA
            for (usize i = min(stmt_temp_mark_, temps_.size()); i-- > stmt_expr_outer_mark_;)
                if (Expr* d = temp_destroy(temps_[i])) cleanup.push_back(expr_stmt(d, loc));
#endif
            usize i = live_.size();
            while (i > 0 && live_[i - 1].depth > stmt_expr_depth_) --i;
            inner.assign(live_.begin() + i, live_.end());
            live_.resize(i);
#if FTLC_CUDA
            const Vec<Var*> temps = temps_;
            for (usize k = min(stmt_temp_mark_, temps.size()); k-- > stmt_expr_outer_mark_;) {
                temps_.resize(k);
                Stmt* d = outside_tries(tries_opened_after(k, &OpenTry::temps),
                                        [&] { return expr_stmt(temp_destroy(temps[k]), loc); });
                if (d->expr) cleanup.push_back(d);
            }
            temps_ = temps;
#endif
        }
        emit_destroys(fn_depth_, false, cleanup);
        if (!inner.empty()) live_.insert(live_.end(), inner.begin(), inner.end());
    }
#if FTLC_CUDA
    if (dtor_fn_ && dtor_fn_ == fn_) {
        usize i = min(dtor_live_mark_, live_.size());
        while (i > 0 && live_[i - 1].depth > fn_depth_) --i;
        Vec<LiveObj> gone(live_.begin() + i, live_.end());
        live_.resize(i);
        Stmt* d = outside_tries(open_tries_.size(), [&] {
            return expr_stmt(destroy_members(fn_->cls, this_object(loc), loc), loc);
        });
        if (d->expr) cleanup.push_back(d);
        live_.insert(live_.end(), gone.begin(), gone.end());
    }
#else
    if (dtor_fn_ && dtor_fn_ == fn_)
        if (Expr* d = destroy_members(fn_->cls, this_object(loc), loc)) cleanup.push_back(expr_stmt(d, loc));
#endif
    if (nrvo_cand)
        for (Stmt* c : cleanup)
            if (!Stmt::has_list(c->kind) && c->var == nrvo_cand) nrvo_stmts_.push_back(c);
    if (post_exit_ && post_exit_->fn == fn_) [[unlikely]] return_to_post(s, value_stmt);
    if (!value_stmt && cleanup.empty()) return s;
    Stmt* b = mk_stmt(StmtKind::Block, loc);
    if (value_stmt) {
        b->list().push_back(value_stmt);
    } else if (s->expr && !cleanup.empty()) {
        tmp = new_temp(s->expr->ty, loc);
        b->list().push_back(expr_stmt(assign(var_ref(tmp, loc), s->expr), loc));
        s->expr = var_ref(tmp, loc);
    }
    b->list().insert(b->list().end(), cleanup.begin(), cleanup.end());
    b->list().push_back(s);
    return b;
}

Stmt* Parser::cond_decl_loop(Stmt* s, Stmt* init, Expr* c, u32 d0, SrcLoc loc) {
    Stmt* test = mk_stmt(StmtKind::If, loc);
    test->expr = un(ExprKind::LogNot, cmp_type(), c);
    test->body = jump_stmt(StmtKind::Break, loc);
    Stmt* body = cond_body();
    break_depth_.pop_back();
    cont_depth_.pop_back();
    Stmt* b = block_of({init, test, body}, loc);
    if (s->step) {
        u32 l = interner().intern("__ftl_for_cont." + std::to_string(for_cont_labels_++));
        if (continues_to(body, l)) {
            Stmt* lab = mk_stmt(StmtKind::Label, loc);
            lab->label = l;
            b->list().push_back(lab);
        }
        b->list().push_back(expr_stmt(s->step, loc));
        s->step = nullptr;
    }
    emit_destroys(d0, true, b->list());
    pop_scope();
    return b;
}

Stmt* Parser::list_expansion() {
    SrcLoc loc = next().loc();
    expect(Tok::KwFor);
    expect(Tok::LParen);
    DeclSpec ds = decl_spec();
    u32 name = 0;
    Type* declared = declarator(ds, &name, nullptr);
    if (!name || !ds.is_constexpr || ds.is_static || ds.is_extern || ds.is_typedef || ds.decltype_auto
        || (!ds.is_auto && !declared->is_integer()) || (ds.is_auto && declared != ds.ty))
        fatal(loc, "template for requires a constexpr integral variable here");
    expect(Tok::Colon);
    if (!is(Tok::LBrace)) fatal(peek().loc(), "only braced lists are supported in template for");
    Expr* list = initializer();
    expect(Tok::RParen);
    usize body = pos_;
    Stmt* result = mk_stmt(StmtKind::Block, loc);
    if (list->args().empty()) {
        skip_statement();
        return result;
    }
    break_depth_.push_back(depth());
    cont_depth_.push_back(depth());
    for (Expr* el : list->args()) {
        if (!el->ty->is_integer()) fatal(el->loc, "expected an integral constant in template for");
        Type* ty = ds.is_auto ? Types::unqual(el->ty) : declared;
        i64 value = const_int(cast(el, ty));
        pos_ = body;
        push_scope();
        Var* v = add_local(name, ty, loc);
        v->cv = Var::obj_const;
        v->is_const = v->const_init = true;
        v->const_value = value;
        Stmt* init = decl_stmt(v, loc);
        init->expr = assign(var_ref(v, loc), int_lit(value, ty, loc));
        Stmt* part = close_scope_after(block_of({init, cond_body()}, loc), loc);
        result->list().push_back(part);
        u32 l = interner().intern("__ftl_expand_cont." + std::to_string(for_cont_labels_++));
        if (continues_to(part, l)) {
            Stmt* lab = mk_stmt(StmtKind::Label, loc);
            lab->label = l;
            result->list().push_back(lab);
        }
    }
    break_depth_.pop_back();
    cont_depth_.pop_back();
    Stmt* loop = mk_stmt(StmtKind::DoWhile, loc);
    loop->body = result;
    loop->expr = int_lit(0, cmp_type(), loc);
    return loop;
}

Stmt* Parser::statement_inner() {
    const Token& t = peek();
    SrcLoc loc = t.loc();
#if FTLC_CUDA
    u8 unroll = unroll_next_ ? exchange(unroll_next_, u8{0}) : t.suffix;
    if (t.kind == Tok::Ident && t.sym == sym_unroll_) [[unlikely]] {
        next();
        if (in_pattern_) {
            skip_parens();
        } else {
            expect(Tok::LParen);
            unroll_next_ = static_cast<u8>(std::clamp<i64>(const_int(expression()), 0, 255));
            expect(Tok::RParen);
        }
        return statement_inner();
    }
#else
    u8 unroll = t.suffix;
#endif
    if (lex_options.cxx26 && t.kind == Tok::KwTemplate && peek(1).kind == Tok::KwFor)
        return list_expansion();
    if (t.kind == Tok::Ident && t.sym == sym_local_label_ && peek(1).kind == Tok::Ident) [[unlikely]] {
        next();
        do {
            Token n = expect(Tok::Ident);
            String own = String(interner().name(n.sym)) + "." + std::to_string(local_label_count_++);
            local_labels_.push_back({depth(), n.sym, interner().intern(own)});
        } while (accept(Tok::Comma));
        expect(Tok::Semi);
        return mk_stmt(StmtKind::Empty, loc);
    }
    struct CBlock {
        Parser* p;
        explicit CBlock(Parser* q) : p(q->cxx() || q->in_runtime() ? nullptr : q) {
            if (p) [[unlikely]]
                p->c_block_edge(true);
        }
        ~CBlock() {
            if (p) [[unlikely]]
                p->c_block_edge(false);
        }
    };
    switch (t.kind) {
        case Tok::LBrace: return block();
        case Tok::Semi: next(); return mk_stmt(StmtKind::Empty, loc);
        case Tok::KwIf: {
            next();
            CBlock cb(this);
            bool elif = exchange(dup_elif_, false);
            Stmt* s = mk_stmt(StmtKind::If, loc);
            auto finish = [&](Stmt* r) {
                if (!s->init) return r;
                Stmt* b = block_of({s->init, r}, loc);
                s->init = nullptr;
                emit_destroys(depth() - 1, true, b->list());
                pop_scope();
                return b;
            };
            if (accept(Tok::KwConstexpr)) {
                expect(Tok::LParen);
                Expr* c = fold(condition(condition_or_decl(s)));
                expect(Tok::RParen);
                auto branch = [&] { return s->init ? cond_body() : scoped_statement(); };
                i64 ci;
                if (c->kind != ExprKind::Int && const_eval(c, &ci))
                    c = int_lit(ci != 0, int_type, loc);
                if (c->kind == ExprKind::Int) {
                    auto discard = [&] { discarded_statement(s->init != nullptr); };
                    Stmt* taken = nullptr;
                    if (c->ival) {
                        taken = branch();
                        if (accept(Tok::KwElse)) discard();
                    } else {
                        discard();
                        taken = accept(Tok::KwElse) ? branch() : mk_stmt(StmtKind::Empty, loc);
                    }
                    return finish(taken);
                }
#if FTLC_CUDA
                if (!in_pattern_ && !in_runtime() && !is_dependent(c->ty) && !sfinae_) {
                    explain_const_failure();
                    fatal(loc, "the condition of 'if constexpr' is not a constant expression");
                }
#endif
                s->expr = c;
                s->body = branch();
                if (accept(Tok::KwElse)) s->els = branch();
                return finish(s);
            }
            if (cxx() && (is_ident(S_consteval) || (is(Tok::Bang) && is_ident(S_consteval, 1)))) {
                bool neg = accept(Tok::Bang);
                next();
                Expr* c = call(rt("__builtin_is_constant_evaluated"), {}, loc);
                s->expr = neg ? un(ExprKind::LogNot, int_type, c) : c;
                consteval_depth_ += !neg;
                s->body = scoped_statement();
                consteval_depth_ -= !neg;
                if (accept(Tok::KwElse)) {
                    consteval_depth_ += neg;
                    s->els = scoped_statement();
                    consteval_depth_ -= neg;
                }
                return s;
            }
            if (warn_on(Warn::Parentheses)) check_assign_in_condition();
            expect(Tok::LParen);
            usize cm = temps_.size();
            ld_used_seen_ = thr_used_seen_ = hard_off_seen_ = false;
            wr_seen_ = nullptr;
            usize dup_saved = dup_base_;
            if (w_dup_cond_ && !elif) dup_base_ = dup_chain_.size();
            usize c0 = pos_;
            s->expr = cond_temps(cm, condition(condition_or_decl(s)));
            if (w_dup_cond_) [[unlikely]] {
                if (s->init) dup_chain_.resize(dup_base_);
                else dup_cond_add(s->expr, c0, pos_);
            }
            bool ld_gate = ld_used_seen_ && fn_ && fn_->c_runtime;
            bool thr_gate = thr_used_seen_ && fn_ && fn_->c_runtime;
            Var* wr_gate = fn_ && fn_->c_runtime ? wr_seen_ : nullptr;
            bool hard_gate = hard_off_seen_ && fn_ && fn_->c_runtime;
            ld_used_seen_ = thr_used_seen_ = hard_off_seen_ = false;
            wr_seen_ = nullptr;
            if (ld_gate) ld_used_ifs_.push_back(s);
            if (thr_gate) thr_used_ifs_.push_back(s);
            if (wr_gate) wr_ifs_.push_back({s, wr_gate});
            expect(Tok::RParen);
            ld_gate_ += ld_gate;
            thr_gate_ += thr_gate;
            hard_off_gate_ += hard_gate;
            if (wr_gate) wr_gate_.push_back(wr_gate);
            usize b0 = pos_;
            int known = bounds_cond(s->expr);
            bounds_quiet_ += known == 0;
            s->body = s->init ? cond_body() : scoped_statement();
            bounds_quiet_ -= known == 0;
            usize b1 = pos_;
            ld_gate_ -= ld_gate;
            thr_gate_ -= thr_gate;
            hard_off_gate_ -= hard_gate;
            if (wr_gate) wr_gate_.pop_back();
            if (accept(Tok::KwElse)) {
                usize e0 = pos_;
                dup_elif_ = w_dup_cond_ && is(Tok::KwIf) && !s->init;
                bounds_quiet_ += known == 1;
                s->els = s->init ? cond_body() : scoped_statement();
                bounds_quiet_ -= known == 1;
                dup_elif_ = false;
                if (w_dup_br_ && toks_[e0].kind != Tok::KwIf) [[unlikely]]
                    warn_dup_branches(b0, b1, e0, pos_, false);
            }
            if (w_dup_cond_ && !elif) dup_chain_.resize(dup_base_), dup_base_ = dup_saved;
            if ((!cxx() || (fn_ && fn_->c_runtime)) && !s->init && const_false(s->expr) && !has_label(s->body))
                return s->els ? s->els : mk_stmt(StmtKind::Empty, loc);
            return finish(s);
        }
        case Tok::KwWhile: {
            next();
            CBlock cb(this);
            Stmt* s = mk_stmt(StmtKind::While, loc);
            s->unroll = unroll;
            if (warn_on(Warn::Parentheses)) check_assign_in_condition();
            expect(Tok::LParen);
            if (cxx() && starts_decl() && declares_condition()) {
                u32 d0 = depth();
                Stmt* holder = mk_stmt(StmtKind::If, loc);
                break_depth_.push_back(d0);
                cont_depth_.push_back(d0);
                usize cm = temps_.size();
                Expr* c = cond_temps(cm, condition(condition_or_decl(holder, true)));
                expect(Tok::RParen);
                s->body = cond_decl_loop(s, holder->init, c, d0, loc);
                s->expr = int_lit(1, int_type, loc);
                return s;
            }
            usize cm = temps_.size();
            s->expr = cond_temps(cm, condition(expression()));
            expect(Tok::RParen);
            break_depth_.push_back(depth());
            cont_depth_.push_back(depth());
            bool dead = bounds_cond(s->expr) == 0;
            bounds_quiet_ += dead;
            s->body = scoped_statement();
            bounds_quiet_ -= dead;
            break_depth_.pop_back();
            cont_depth_.pop_back();
            return s;
        }
        case Tok::KwDo: {
            next();
            CBlock cb(this);
            Stmt* s = mk_stmt(StmtKind::DoWhile, loc);
            s->unroll = unroll;
            break_depth_.push_back(depth());
            cont_depth_.push_back(depth());
            s->body = scoped_statement();
            break_depth_.pop_back();
            cont_depth_.pop_back();
            expect(Tok::KwWhile);
            if (warn_on(Warn::Parentheses)) check_assign_in_condition();
            expect(Tok::LParen);
            usize cm = temps_.size();
            s->expr = cond_temps(cm, condition(expression()));
            expect(Tok::RParen);
            expect(Tok::Semi);
            return s;
        }
        case Tok::KwFor: {
            next();
            Stmt* s = mk_stmt(StmtKind::For, loc);
            s->unroll = unroll;
            expect(Tok::LParen);
            push_scope();
            auto range_for_decl = [&]() -> Stmt* {
                usize save = pos_;
                DeclSpec ds = decl_spec();
                u32 name = 0;
                Type* ty = nullptr;
                bool binding = ds.is_auto
                               && (is(Tok::LBrack) || ((is(Tok::Amp) || is(Tok::AmpAmp)) && peek(1).kind == Tok::LBrack));
                if (binding) {
                    bool by_ref = accept(Tok::Amp) || accept(Tok::AmpAmp);
                    Vec<u32> names = binding_names();
                    if (!accept(Tok::Colon)) return pos_ = save, nullptr;
                    pending_bindings_ = std::move(names);
                    ty = by_ref ? Types::ref(void_type) : void_type;
                    name = interner().intern("__binding");
                } else {
                    ty = declarator(ds, &name, nullptr);
                    if (!accept(Tok::Colon)) return pos_ = save, nullptr;
                    if (!s->init) range_decl_at_ = save;
                }
                usize name_at = pos_ - 2;
                Stmt* b = nullptr;
                if (s->init) b = block_of({exchange(s->init, nullptr)}, loc);
                Stmt* r = range_for(s, ds, ty, name, loc);
                if (!b && !binding && w_perf_ && ty->kind != TypeKind::Ref) check_range_copy(name, name_at);
                if (b) b->list().push_back(r);
                return close_scope_after(b ? b : r, loc);
            };
            if (starts_decl())
                if (Stmt* r = range_for_decl()) return r;
            if (!accept(Tok::Semi)) {
                if (!cxx() && (is_ident(S_static_assert) || is_ident(S__Static_assert)) && peek(1).kind == Tok::LParen) {
                    static_assertion();
                } else if (starts_decl()) {
                    s->init = local_decl();
                } else if (cxx() && is(Tok::KwUsing)) {
                    s->init = statement();
                } else {
                    usize m = temps_.size();
                    s->init = expr_stmt(with_temps(m, expression()), loc);
                    expect(Tok::Semi);
                }
                if (starts_decl())
                    if (Stmt* r = range_for_decl()) return r;
            }
            Stmt* cond_decl = nullptr;
            u32 d0 = depth();
            if (!is(Tok::Semi)) {
                usize cm = temps_.size();
                if (cxx() && starts_decl() && declares_condition()) {
                    cond_decl = mk_stmt(StmtKind::If, loc);
                    Expr* c = cond_temps(cm, condition(condition_or_decl(cond_decl, true)));
                    cond_decl->expr = c;
                } else {
                    s->expr = cond_temps(cm, condition(expression()));
                }
            }
            expect(Tok::Semi);
            if (!is(Tok::RParen)) {
                usize m = temps_.size();
                s->step = with_temps(m, expression());
            }
            expect(Tok::RParen);
            break_depth_.push_back(d0);
            cont_depth_.push_back(cond_decl && s->step ? depth() : d0);
            if (cond_decl) {
                s->body = cond_decl_loop(s, cond_decl->init, cond_decl->expr, d0, loc);
                return close_scope_after(s, loc);
            }
            bool bounds = w_array_bounds_ && s->expr && s->step && s->init && !in_runtime();
            if (bounds) [[unlikely]]
                bounds_loop_begin(s);
            bool dead = s->expr && bounds_cond(s->expr) == 0;
            bounds_quiet_ += dead;
            s->body = cond_body();
            bounds_quiet_ -= dead;
            if (bounds) [[unlikely]]
                bounds_loop_end();
            break_depth_.pop_back();
            cont_depth_.pop_back();
            return close_scope_after(s, loc);
        }
        case Tok::KwReturn:
            next();
            if (w_perf_) check_return_move();
            return return_stmt(loc);
        case Tok::KwBreak:
            next();
            expect(Tok::Semi);
            return jump_stmt(StmtKind::Break, loc);
        case Tok::KwContinue:
            next();
            expect(Tok::Semi);
            return jump_stmt(StmtKind::Continue, loc);
        case Tok::KwSwitch: {
            next();
            CBlock cb(this);
            Stmt* s = mk_stmt(StmtKind::Switch, loc);
            expect(Tok::LParen);
            usize cfrom = pos_, cm = temps_.size();
            Stmt* holder = mk_stmt(StmtKind::If, loc);
            Expr* c = rvalue(condition_or_decl(holder));
            Vec<Func*> convs, hiders;
            if (cxx() && c->ty->is_struct()) conversion_functions(c->ty, convs, hiders);
            Type* to = nullptr;
            Func* first = nullptr;
            for (Func* m : convs) {
                Type* r = !m->ty ? nullptr : m->ty->base;
                if (r && r->kind == TypeKind::Ref) r = r->base;
                if (m->is_explicit || !r || !(r->is_integer() || r->is_enum)) continue;
                if (!to) to = Types::unqual(r), first = m;
                else if (Types::unqual(r) != to)
                    fatal(c->loc, "switch condition of type '{}' converts to both '{}' and '{}': ambiguous",
                          shown_type(c->ty), shown_type(to), shown_type(Types::unqual(r)));
            }
            if (to) {
                Func* best = unambiguous_conversion(c, to, false);
                c = rvalue(call_func(best ? best : first, {c}, loc));
            }
            Type* cty = Types::unqual(c->ty);
            if (!cty->is_integer() && !cty->is_enum && !is_i128(cty) && !in_pattern_ && !is_dependent(cty)
                && !in_runtime())
                fatal(c->loc, "switch condition has type '{}', not an integer or enumeration type",
                      shown_type(cty));
            Var* big_cond = is_i128(cty) ? new_temp(cty, loc) : nullptr;
            if (big_cond) bigint_switch_ty_[s] = cty;
            Expr* big_cond_init = big_cond ? cond_temps(cm, assign(var_ref(big_cond, loc), c)) : nullptr;
            Type* key_ty = big_cond && i128_unsigned(cty) ? Types::ulong_type : long_type;
            s->expr = big_cond ? cast(var_ref(big_cond, loc), key_ty) : cond_temps(cm, cast(c, promote(c->ty)));
            usize cto = pos_ > cfrom ? pos_ - 1 : cfrom;
            expect(Tok::RParen);
            switches_.push_back(s), switch_types_.push_back(cty);
            switch_depth_.push_back(depth());
            break_depth_.push_back(depth());
            usize fall_from = fall_labels_.size();
            s->body = holder->init ? cond_body() : scoped_statement();
            break_depth_.pop_back();
            switches_.pop_back(), switch_types_.pop_back();
            switch_depth_.pop_back();
            if (w_fallthrough_) [[unlikely]]
                lint_fallthrough(s, fall_from);
            bool label_index_keys = false;
            if (big_cond && s->items)
                for (Stmt* l : *s->items) label_index_keys |= wide_case_.contains(l);
            u64 flip = key_ty->is_unsigned() ? u64{1} << 63 : 0;
            i64 free_key = std::numeric_limits<i64>::min();
            bool has_free = true;
            if (big_cond && !label_index_keys) {
                Vec<Pair<i64, i64>> taken;
                if (s->items)
                    for (Stmt* l : *s->items)
                        if (!l->is_default)
                            taken.push_back({i64(u64(l->case_value) ^ flip), i64(u64(l->case_hi()) ^ flip)});
                sort(taken);
                for (auto [lo, hi] : taken)
                    if (lo <= free_key && hi >= free_key) {
                        if (hi == std::numeric_limits<i64>::max()) has_free = false;
                        else free_key = hi + 1;
                    }
                label_index_keys = !has_free;
            }
            if (label_index_keys) {
                Expr* key = int_lit(-1, long_type, loc);
                Vec<Stmt*> labels;
                if (s->items)
                    for (Stmt* l : *s->items)
                        if (!l->is_default) labels.push_back(l);
                for (usize i = labels.size(); i-- > 0;) {
                    Stmt* l = labels[i];
                    Expr* hit;
                    if (auto it = wide_case_.find(l); it != wide_case_.end())
                        hit = binary(ExprKind::Eq, var_ref(big_cond, loc), it->second, loc);
                    else if (l->case_hi() != l->case_value)
                        hit = binary(ExprKind::LogAnd,
                                     binary(ExprKind::Ge, var_ref(big_cond, loc), int_lit(l->case_value, key_ty, loc), loc),
                                     binary(ExprKind::Le, var_ref(big_cond, loc), int_lit(l->case_hi(), key_ty, loc), loc), loc);
                    else hit = binary(ExprKind::Eq, var_ref(big_cond, loc), int_lit(l->case_value, key_ty, loc), loc);
                    key = select(long_type, rvalue(hit), int_lit(i64(i), long_type, loc), key, loc);
                    l->case_value = i64(i);
                    l->expr = nullptr;
                }
                s->expr = comma(big_cond_init, key);
            } else if (big_cond) {
                i64 key = free_key;
                Expr* k = cast(var_ref(big_cond, loc), key_ty);
                Expr* fits = binary(ExprKind::Eq, var_ref(big_cond, loc), cast(cast(var_ref(big_cond, loc), key_ty), cty), loc);
                s->expr = comma(big_cond_init, select(key_ty, rvalue(fits), k, int_lit(i64(u64(key) ^ flip), key_ty, loc), loc));
            }
            if (s->items && !in_template_code()) {
                Stmt* first_default = nullptr;
                Type* sty = s->expr->ty;
                u64 flip = sty->is_unsigned() && sty->size == 8 ? u64{1} << 63 : 0;
                struct Seen {
                    i64 lo, hi;
                    usize at;
                    Stmt* c;
                };
                Vec<Seen> seen;
                for (Stmt* c : *s->items) {
                    if (!c->is_default)
                        seen.push_back({i64(u64(wrap_int(c->case_value, sty)) ^ flip),
                                        i64(u64(wrap_int(c->case_hi(), sty)) ^ flip), seen.size(), c});
                    else if (!first_default) first_default = c;
                    else {
                        diag_secondary(first_default->loc, 0, "this is the first default label");
                        error(c->loc, "multiple default labels in one switch");
                    }
                }
                stable_sort(seen, [](const Seen& a, const Seen& b) { return a.lo < b.lo; });
                for (usize k = 1, far = 0; k < seen.size(); ++k) {
                    if (seen[k].lo <= seen[far].hi) {
                        const Seen& first = seen[far].at < seen[k].at ? seen[far] : seen[k];
                        const Seen& dup = seen[far].at < seen[k].at ? seen[k] : seen[far];
                        bool range = dup.c->expr != nullptr;
                        diag_secondary(first.c->loc, 0, range ? "this is the first entry overlapping that value"
                                                              : "previously used here");
                        error(dup.c->loc, range ? "duplicate (or overlapping) case value" : "duplicate case value");
                    }
                    if (seen[k].hi > seen[far].hi) far = k;
                }
            }
            if ((cty->is_enum || (!cxx() && enum_scope(cty))) && (warn_on(Warn::Switch) || warn_on(Warn::SwitchEnum)) && !in_runtime()
                && !in_template_code())
                warn_switch(s, cty, cfrom, cto);
            if (holder->init) {
                Stmt* b = block_of({holder->init, s}, loc);
                emit_destroys(depth() - 1, true, b->list());
                pop_scope();
                return b;
            }
            return s;
        }
        case Tok::KwCase:
        case Tok::KwDefault: {
            if (switches_.empty()) fatal(loc, "case label outside switch");
            auto one_label = [&]() -> Stmt* {
                SrcLoc lloc = peek().loc();
                Stmt* s = mk_stmt(StmtKind::Case, lloc);
                usize label_at = pos_;
                auto label = [&] {
                    Override constant(static_init_, true);
                    Expr* e = conditional();
                    if (cxx() && e->ty->is_class())
                        if (Expr* c = user_conversion(e, switch_types_.back())) e = c;
                    return e;
                };
                auto case_range = [&] {
                    Type* sty = switches_.back()->expr->ty;
                    i64 lo = wrap_int(s->case_value, sty), hi = wrap_int(const_int(label()), sty);
                    s->case_value = lo;
                    if (sty->is_unsigned() ? u64(hi) < u64(lo) : hi < lo) {
                        if (!in_template_code()) empty_case_range(lloc);
                        expect(Tok::Colon);
                        return false;
                    }
                    if (hi != lo) s->expr = int_lit(hi, sty, lloc);
                    return true;
                };
                auto bsw = bigint_switch_ty_.find(switches_.back());
                bool is_case = next().kind == Tok::KwCase;
                if (is_case && bsw != bigint_switch_ty_.end()) {
                    bool was = static_init_;
                    static_init_ = true;
                    Expr* e = label();
                    i64 v;
                    if (is_i128(bsw->second) && !is_i128(e->ty) && constant_int(e, &v)) s->case_value = v;
                    else {
                        Expr* c = cast(e, bsw->second);
                        Vec<u8> bytes;
                        if (c->kind != ExprKind::InitList && const_eval_data(c, bsw->second, bytes)) {
                            Vec<u64> limbs(bi_limbs(bsw->second), 0);
                            std::memcpy(limbs.data(), bytes.data(), min<usize>(bytes.size(), 8 * limbs.size()));
                            c = limb_list(limbs, bsw->second, e->loc);
                        }
                        if (c->kind != ExprKind::InitList) fatal(e->loc, "expression is not an integer constant");
                        wide_case_[s] = c;
                        s->case_value = 0;
                    }
                    static_init_ = was;
                    if (is(Tok::Ellipsis) && wide_case_.contains(s))
                        fatal(peek().loc(), "FTLC does not support case ranges wider than 64 bits");
                    if (accept(Tok::Ellipsis) && !case_range()) return nullptr;
                } else if (is_case) {
                    s->case_value = const_int(label());
                    if (accept(Tok::Ellipsis) && !case_range()) return nullptr;
                } else {
                    s->is_default = true;
                }
                expect(Tok::Colon);
                for (Var* v : scope_vars(switch_depth_.back() + 1))
                    if (StringView n = interner().name(v->name); bypass_ill_formed(v, true))
                        fatal(lloc, "jump to case label crosses initialization of '{}'", n);
                if (!vla_types_.empty()) [[unlikely]]
                    for (const LiveObj& l : live_)
                        if (l.cleanup && l.depth > switch_depth_.back() && vla_types_.contains(l.v)) {
                            StringView n = interner().name(l.v->name);
                            fatal(lloc, "jump to case label into the scope of the variable-length array '{}'",
                                  n);
                        }
                if (w_fallthrough_) [[unlikely]]
                    fall_labels_.push_back({s, label_at, pos_ - 1});
                switches_.back()->list().push_back(s);
                return s;
            };
            Stmt* b = mk_stmt(StmtKind::Block, loc);
            do {
                if (Stmt* s = one_label()) b->list().push_back(s);
            } while (is(Tok::KwCase) || is(Tok::KwDefault));
            if (is(Tok::RBrace)) {
                if (b->list().empty()) return mk_stmt(StmtKind::Empty, loc);
                return b->list().size() == 1 ? b->list()[0] : b;
            }
            if (b->list().empty()) return statement();
            b->list().push_back(statement());
            return b;
        }
        case Tok::KwGoto: {
            next();
            Stmt* s = mk_stmt(StmtKind::Goto, loc);
            if (accept(Tok::Star))
                s->expr = rvalue(expression());
            else s->label = label_sym(expect(Tok::Ident).sym), body_label_uses_.push_back({u32(s->label), loc});
            expect(Tok::Semi);
            if (s->expr || (live_.empty() && !cxx() && in_runtime())) return s;
            Stmt* b = s;
            if (!live_.empty()) b = block_of({s}, loc);
#if FTLC_CUDA
            GotoSite g{fn_, u32(s->label), b, live_, scope_vars(), open_tries_, exc_boundary_};
#else
            GotoSite g{fn_, u32(s->label), b, live_, scope_vars()};
#endif
            UnorderedMap<u32, Vec<LiveObj>>& labels = label_live_[fn_];
            if (auto seen = labels.find(g.label); seen != labels.end()) goto_destroys(g, seen->second, label_vars_[fn_][g.label]);
            else pending_gotos_[fn_][g.label].push_back(std::move(g));
            return b;
        }
        case Tok::Ident:
            if (peek(1).kind == Tok::Colon && !(cxx() && peek(2).kind == Tok::Colon)) {
                Stmt* s = mk_stmt(StmtKind::Label, loc);
                s->label = label_sym(next().sym);
                next();
                body_labels_.push_back(u32(s->label));
                {
                    Vec<LiveObj> here = live_;
                    Vec<Var*> vars = scope_vars();
                    u32 l = u32(s->label);
                    UnorderedMap<u32, Vec<LiveObj>>& labels = label_live_[fn_];
                    if (!in_runtime() && labels.contains(l)) [[unlikely]] {
                        StringView n = interner().name(l);
                        fatal(loc, "duplicate label '{}'", n);
                    }
                    if (auto pg = pending_gotos_.find(fn_); pg != pending_gotos_.end())
                        if (auto gs = pg->second.find(l); gs != pg->second.end()) {
                            for (GotoSite& g : gs->second) goto_destroys(g, here, vars);
                            pg->second.erase(gs);
                        }
                    labels.try_emplace(l, std::move(here));
                    if (cxx()) label_vars_[fn_].try_emplace(l, std::move(vars));
                }
                return s;
            }
            break;
        default: break;
    }
    if (cxx() && is(Tok::KwNamespace) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Assign) {
        next();
        u32 n = next().sym;
        next();
        if (std_alias(n, true) || ranges_alias(n)) return mk_stmt(StmtKind::Empty, loc);
        int target = namespace_alias_target();
        if (target < 0) fatal(loc, "unknown namespace in alias");
        declare(n, EntryKind::Namespace, nullptr, target, loc);
        return mk_stmt(StmtKind::Empty, loc);
    }
    bool stmt_word = is(Tok::Ident) && (name_class(peek().sym) & NameStmt);
    if (stmt_word && (is_ident(S_static_assert) || is_ident(S__Static_assert)) && peek(1).kind == Tok::LParen) {
        static_assertion();
        return mk_stmt(StmtKind::Empty, loc);
    }
    if (stmt_word && is_ident(S_contract_assert) && contracts()) {
        if (peek(1).kind != Tok::LParen) fatal(peek(1).loc(), "expected '(' after 'contract_assert'");
        Stmt* s = contract_check(ContractKind::Assert, pos_);
        expect(Tok::Semi);
        return s;
    }
    if (stmt_word && (is_ident(S_asm) || is_ident(S___asm__) || is_ident(S___asm))) {
        usize k = 1;
        while (peek(k).kind == Tok::KwVolatile
               || (is_ident(S___volatile__, k))
               || peek(k).kind == Tok::KwInline || peek(k).kind == Tok::KwGoto)
            ++k;
        if (peek(k).kind == Tok::LParen && peek(k + 1).kind == Tok::StrLit) {
            pos_ += k;
            Stmt* s = asm_stmt(loc);
            return cxx() ? not_constant(s, loc) : s;
        }
    }
    if (stmt_word && exc_active_ && (has_exc_ || !in_runtime()) && is_ident(S_try) && peek(1).kind == Tok::LBrace) {
        next();
        return try_stmt(loc);
    }
    if (stmt_word && cxx() && !has_exc_ && in_runtime() && is_ident(S_try) && peek(1).kind == Tok::LBrace) {
        next();
        Stmt* body = block();
        while (is_ident(S_catch)) {
            next();
            skip_parens();
            skip_braces();
        }
        return body;
    }
    if (is(Tok::KwUsing) && peek(1).kind == Tok::KwEnum) {
        pos_ += 2;
        Type* et;
        if (auto* sc = using_enum_scope(et))
            for (auto& [sym, v] : *sc) declare(sym, EntryKind::EnumConst, et, v, loc);
        expect(Tok::Semi);
        return mk_stmt(StmtKind::Empty, loc);
    }
    if (is(Tok::KwUsing)) {
        next();
        if (peek().kind == Tok::Ident && peek(1).kind == Tok::Assign) {
            u32 name = next().sym;
            next();
            Type* ty = alias_type();
            declare(name, EntryKind::Type, ty, 0, loc);
            expect(Tok::Semi);
            return mk_stmt(StmtKind::Empty, loc);
        }
        if (accept(Tok::KwNamespace)) using_directive();
        else if (is(Tok::Ident) && peek(1).kind != Tok::ColonColon && peek(1).kind != Tok::Lt && !in_runtime())
            fatal(peek().loc(), "expected a qualified name ('ns::name') in the using-declaration");
        else using_declaration();
        return mk_stmt(StmtKind::Empty, loc);
    }
    if (starts_decl()) return local_decl();
    Stmt* s = mk_stmt(StmtKind::Expr, loc);
    usize e_from = pos_;
    s->expr = expression();
    if (cxx() && warn_on(Warn::UnusedRaii) && s->expr->ty && s->expr->ty->is_struct() && !in_runtime()
        && !in_template_code())
        warn_unused_raii(s->expr, e_from);
    bool tail = stmt_expr_level_ == int(nest_depth_) && peek(1).kind == Tok::RBrace && peek(2).kind == Tok::RParen;
    if (cxx() && !tail && (s->expr->kind == ExprKind::Deref || s->expr->kind == ExprKind::Cast)) [[unlikely]]
        discarded_volatile_call(s, e_from);
    if ((warn_on(Warn::UnusedResult) || (wall_ && warn_on(Warn::UncheckedResult))) && !in_runtime() && !tail)
        warn_discarded(s->expr, loc, e_from);
    expect(Tok::Semi);
    return s;
}

void Parser::discarded_volatile_call(Stmt* s, usize e_from) {
    auto bare_call = [&] {
        int d = 0;
        for (usize k = e_from; k < pos_; ++k) {
            Tok t = toks_[k].kind;
            d += t == Tok::LParen || t == Tok::LBrack ? 1 : t == Tok::RParen || t == Tok::RBrack ? -1 : 0;
            if (d == 0 && (t == Tok::Star || t == Tok::Amp || t == Tok::AmpAmp)) return false;
        }
        return true;
    };
    if (Expr* x = s->expr->kind == ExprKind::Cast && s->expr->ty->kind == TypeKind::Void ? s->expr->a : s->expr;
        x->kind == ExprKind::Deref && x->a->kind == ExprKind::Call && x->a->fn
        && x->a->fn->ty->base->kind == TypeKind::Ref && (x->ty->cv & Type::cv_volatile) && bare_call())
        s->expr = x->a;
}

namespace {
StringView std_family(const Type* t) {
    if (!t) return {};
    if (t->kind == TypeKind::Ref) t = t->base;
    if (t->cv) t = t->unq;
    if (t->is_vector()) return "vector";
    if (t->std_string) return "string";
    if (!t->is_struct() || !t->sd) return {};
    StringView n = interner().name(t->sd->name);
    if (n.starts_with("std::")) n.remove_prefix(5);
    if (usize lt = n.find('<'); lt != StringView::npos) n = n.substr(0, lt);
    return n;
}
bool in_list(StringView name, const char* list) {
    for (const char* p = list; *p;) {
        const char* e = std::strchr(p, ' ');
        usize len = e ? usize(e - p) : std::strlen(p);
        if (name == StringView(p, len)) return true;
        if (!e) break;
        p = e + 1;
    }
    return false;
}
bool std_member_nodiscard(StringView fam, StringView name) {
    static const char* const rev = "begin end cbegin cend rbegin rend crbegin crend";
    if (fam == "vector" || fam == "array")
        return in_list(name, rev) || in_list(name, "at back capacity data empty front max_size [] size");
    if (fam == "string" || fam == "basic_string" || fam == "wstring" || fam == "u8string" || fam == "u16string"
        || fam == "u32string" || fam == "string_view" || fam == "basic_string_view" || fam == "wstring_view"
        || fam == "u16string_view" || fam == "u32string_view")
        return in_list(name, rev)
            || in_list(name, "at back capacity c_str compare contains data empty ends_with find find_first_not_of "
                             "find_first_of find_last_not_of find_last_of front get_allocator length max_size [] "
                             "rfind size starts_with substr");
    if (fam == "deque") return in_list(name, rev) || in_list(name, "back empty front get_allocator max_size [] size");
    if (fam == "list") return in_list(name, rev) || in_list(name, "back empty front max_size size");
    if (fam == "forward_list")
        return in_list(name, "before_begin begin cbefore_begin cbegin cend empty end front max_size");
    if (fam == "span")
        return in_list(name, rev) || in_list(name, "at back data empty first front last [] size size_bytes subspan");
    if (fam == "queue" || fam == "priority_queue") return in_list(name, "back empty front size top");
    if (fam == "stack") return in_list(name, "empty size top");
    if (fam == "unique_lock") return in_list(name, "mutex owns_lock try_lock try_lock_for try_lock_until");
    if (fam == "expected") return in_list(name, "error has_value");
    return name == "empty";
}
bool std_free_nodiscard(StringView n, usize nargs) {
    if (n == "remove") return nargs >= 3;
    if (n == "move") return nargs == 1;
    return in_list(n, "adjacent_find all_of find any_of binary_search clamp count count_if equal_range find_end "
                      "find_first_of find_if find_if_not includes is_partitioned is_permutation is_sorted "
                      "is_sorted_until lower_bound max_element min_element minmax minmax_element none_of "
                      "partition_point remove_if search search_n unique upper_bound equal lexicographical_compare "
                      "lexicographical_compare_three_way max min mismatch is_heap is_heap_until")
        || in_list(n, "addressof forward move_if_noexcept as_const to_underlying bit_cast byteswap rotl rotr begin "
                      "cbegin cend crbegin crend data empty end rbegin rend size ssize launder back_inserter "
                      "front_inserter inserter make_move_iterator make_reverse_iterator to_string to_wstring "
                      "duration_cast time_point_cast is_eq is_neq is_lt is_lteq is_gt is_gteq async");
}
}

bool Parser::std_nodiscard(Func* fn, usize nargs) {
    auto kind = [fn]() -> u8 {
        if (fn->constexpr_kind != 0 || fn->implicit || !fn->runtime) return 1;
        StringView n = interner().name(fn->name);
        n = last_name(n);
        if (usize c = n.find('<'); c != StringView::npos) n = n.substr(0, c);
        if (fn->cls) {
            if (n == "operator[]") n = "[]";
            if (n == "allocate") {
                String c = Types::display(fn->cls);
                return StringView(c).starts_with("std::allocator") || StringView(c).starts_with("std::pmr::") ? 2 : 1;
            }
            return std_member_nodiscard(std_family(fn->cls), n) ? 2 : 1;
        }
        if (n == "remove") return 3;
        if (n == "move") return 4;
        return std_free_nodiscard(n, 0) ? 2 : 1;
    };
    if (!fn->lib_nodiscard) fn->lib_nodiscard = kind();
    u8 k = fn->lib_nodiscard;
    return k == 2 || (k == 3 && nargs >= 3) || (k == 4 && nargs == 1);
}

bool Parser::expanded_std_nodiscard(usize from) {
    if (pos_ < from + 4) return false;
    auto word = [&](usize i, StringView w) { return toks_[i].kind == Tok::Ident && interner().name(toks_[i].sym) == w; };
    auto postfix_chain = [&](usize to) {
        int depth = 0;
        for (usize i = from; i < to; ++i) {
            Tok k = toks_[i].kind;
            if (k == Tok::LParen || k == Tok::LBrack) ++depth;
            else if (k == Tok::RParen || k == Tok::RBrack) --depth;
            else if (depth == 0 && k != Tok::Ident && k != Tok::Dot && k != Tok::Arrow && k != Tok::ColonColon
                     && k != Tok::Lt && k != Tok::Gt && k != Tok::Shr && k != Tok::Comma && k != Tok::IntLit)
                return false;
        }
        return true;
    };
    Tok last = toks_[pos_ - 1].kind;
    if (last != Tok::RParen && last != Tok::RBrack) return false;
    usize open = opener(pos_ - 1, from);
    if (open == SIZE_MAX) return false;
    usize nargs = open + 1 < pos_ - 1;
    for (usize i = open + 1; i < pos_ - 1; i = top_next(i)) nargs += toks_[i].kind == Tok::Comma;
    auto object_family = [&](usize end) -> StringView {
        if (end != from + 1 || toks_[from].kind != Tok::Ident) return {};
        const Entry* e = lookup(toks_[from].sym);
        if (!e || e->kind != EntryKind::Var || !e->p) return {};
        const Type* t = static_cast<Var*>(e->p)->ty;
        if (t && t->kind == TypeKind::Ptr && toks_[end].kind == Tok::Arrow) t = t->base;
        return std_family(t);
    };
    if (last == Tok::RBrack) {
        StringView fam = object_family(open);
        return !fam.empty() && fam != "map" && fam != "unordered_map" && std_member_nodiscard(fam, "[]");
    }
    if (open >= from + 2 && toks_[open - 1].kind == Tok::Ident
        && (toks_[open - 2].kind == Tok::Dot || toks_[open - 2].kind == Tok::Arrow)) {
        StringView name = interner().name(toks_[open - 1].sym);
        if (name == "empty" && nargs == 0) return postfix_chain(open - 2);
        StringView fam = object_family(open - 2);
        return !fam.empty() && std_member_nodiscard(fam, name);
    }
    if (!word(from, "std") || toks_[from + 1].kind != Tok::ColonColon || toks_[from + 2].kind != Tok::Ident
        || last != Tok::RParen || !postfix_chain(pos_))
        return false;
    usize name_at = from + 2;
    if (toks_[from + 3].kind == Tok::Lt) {
        for (usize k = from + 3, d = 0; k < open; ++k) {
            if (toks_[k].kind == Tok::Lt) ++d;
            else if (toks_[k].kind == Tok::Gt && --d == 0 && k + 1 != open) return false;
        }
    } else if (open != from + 3) {
        return false;
    }
    return std_free_nodiscard(interner().name(toks_[name_at].sym), nargs);
}

void Parser::warn_discarded(Expr* e, SrcLoc loc, usize from) {
    bool unchecked = wall_ && warn_on(Warn::UncheckedResult);
    while (e->kind == ExprKind::Comma && e->a && e->b)
        e = e->b->kind == ExprKind::Var && e->a->kind == ExprKind::Call ? e->a : e->b;
    auto attach = [&] {
        if (diag_quiet()) return;
        if (pos_ > from)
            if (u32 n = diag_span_len(toks_[from].loc(), toks_[pos_ - 1].loc())) diag_span(toks_[from].loc(), n);
        diag_label("result discarded");
        diag_help("use it, or cast to '(void)' if dropping it is intended");
    };
    bool std_call = false;
    if (cxx() && warn_on(Warn::UnusedResult) && !(e->kind == ExprKind::Cast && e->ty && e->ty->kind == TypeKind::Void)
        && e->kind != ExprKind::Assign
        && ((std_call = e->kind == ExprKind::Call && e->fn && !interner().name(e->fn->name).starts_with("__ftl"))
                ? std_nodiscard(e->fn, e->args().size())
                : expanded_std_nodiscard(from))) {
        String call = pos_ > from ? diag_source_text(toks_[from].loc(), toks_[pos_ - 1].loc()) : String();
        usize open = pos_ > from ? opener(pos_ - 1, from) : SIZE_MAX;
        bool named = open != SIZE_MAX && open > from && toks_[open - 1].kind == Tok::Ident;
        String written = named ? String(interner().name(toks_[open - 1].sym)) : String();
        if (call.empty() || call.size() > 48 || !call.contains(written))
            call = std_call ? fn_display_name(e->fn) + "()" : named ? written + "()" : "the call";
        attach();
        warning(Warn::UnusedResult, loc, "ignoring return value of '{}', declared with attribute 'nodiscard'",
                call);
        return;
    }
    if (e->kind != ExprKind::Call || !e->fn || e->fn->runtime || !e->fn->ty || !e->fn->ty->base
        || e->fn->ty->base->kind == TypeKind::Void)
        return;
    if (unchecked && warn_unchecked(e->fn, from)) return;
    if (!warn_on(Warn::UnusedResult) || lx_.attrs.empty()) return;
    auto report = [&](const char* what, StringView n, const String* msg) {
        attach();
        if (msg)
            warning(Warn::UnusedResult, loc, "ignoring {} '{}', declared with attribute 'nodiscard': '{}'", what,
                    n, msg->c_str());
        else
            warning(Warn::UnusedResult, loc, "ignoring {} '{}', declared with attribute 'nodiscard'", what,
                    n);
    };
    if (e->fn->attrs & FnAttr::NoDiscard) {
        auto m = attr_msg_.find(e->fn);
        report("return value of", fn_display_name(e->fn), m == attr_msg_.end() ? nullptr : m->second);
        return;
    }
    Type* t = e->fn->ty->base;
    if (t->is_class() && t->sd && t->sd->nodiscard) {
        auto m = class_msg_.find(t->sd);
        report("returned value of type", interner().name(t->sd->name), m == class_msg_.end() ? nullptr : m->second);
    }
}

String Parser::fn_display_name(const Func* f) {
    StringView full = interner().name(f->name), fname = full;
    if (fname.ends_with('>') && fname.find("operator") == StringView::npos)
        for (usize k = fname.size(), d = 0; k-- > 0;) {
            if (fname[k] == '>') ++d;
            else if (fname[k] == '<' && --d == 0) {
                fname = fname.substr(0, k), full = fname;
                break;
            }
        }
    if (usize c = fname.rfind("::"); c != StringView::npos) fname = fname.substr(c + 2);
    return f->cls && full.rfind("::") != StringView::npos ? Types::display(f->cls) + "::" + String(fname) : String(full);
}

void Parser::warn_deprecated_call(Func* f, SrcLoc loc) {
    if (in_runtime() || !warn_on(Warn::Deprecated)) return;
    if (pos_ > 0 && pos_ <= toks_.size() && toks_[pos_ - 1].kind == Tok::RParen)
        for (usize k = pos_ - 1, d = 0; k-- > 0;) {
            if (toks_[k].kind == Tok::RParen) ++d;
            else if (toks_[k].kind == Tok::LParen && d-- == 0) {
                SrcLoc at = k > 0 ? toks_[k - 1].loc() : loc, paren = toks_[k].loc();
                bool same = paren.line == loc.line && paren.col == loc.col;
                bool member = k > 1 && (toks_[k - 2].kind == Tok::Dot || toks_[k - 2].kind == Tok::Arrow)
                    && toks_[k - 2].loc().line == loc.line && toks_[k - 2].loc().col == loc.col;
                if (k > 0 && toks_[k - 1].kind == Tok::Ident && (same || member)) loc = at;
                break;
            }
        }
    String n = fn_display_name(f);
    if (usize c = n.rfind("::"); c != String::npos) n = n.substr(c + 2);
    auto m = attr_msg_.find(f);
    if (m != attr_msg_.end())
        warning(Warn::Deprecated, loc, "'{}' is deprecated: {}", n, m->second->c_str());
    else
        warning(Warn::Deprecated, loc, "'{}' is deprecated", n);
}

bool Parser::declares_condition() const {
    for (usize k = pos_; k < toks_.size(); k = top_next(k)) {
        Tok t = toks_[k].kind;
        if (t == Tok::Assign || (t == Tok::LBrace && toks_[k - 1].kind == Tok::Ident)) return true;
        if (t == Tok::Eof || t == Tok::Semi || closes(t)) return false;
    }
    return false;
}

Expr* Parser::condition_or_decl(Stmt* s, bool decl_only) {
    if (!cxx()) return expression();
    bool has_semi = false, init = false;
    for (usize k = pos_; !decl_only; k = top_next(k)) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof || closes(t)) break;
        if (t == Tok::Semi) {
            has_semi = true;
            break;
        }
        init |= t == Tok::Assign || (t == Tok::LBrace && toks_[k - 1].kind == Tok::Ident);
    }
    bool decl = decl_only || ((has_semi || init) && starts_decl());
    if (!decl && !has_semi) return expression();
    push_scope();
    Stmt* first = nullptr;
    if (has_semi) {
        if (decl) {
            s->init = local_decl();
        } else if (is(Tok::KwUsing)) {
            s->init = statement();
        } else {
            SrcLoc loc = peek().loc();
            s->init = expr_stmt(expression(), loc);
            expect(Tok::Semi);
        }
        if (!starts_decl() || !declares_condition()) return expression();
        first = s->init;
    }
    SrcLoc loc = peek().loc();
    usize at = pos_;
    DeclSpec ds = decl_spec();
    u32 name;
    declarator(ds, &name, nullptr);
    pos_ = at;
    ref_cond_decl_ = true;
    Stmt* ld = local_decl();
    const Entry* e = lookup(name);
    if (!e || e->kind != EntryKind::Var) fatal(loc, "expected a declaration");
    if (first) s->init = block_of({first, ld}, loc);
    else s->init = ld;
    return var_ref(static_cast<Var*>(e->p), loc);
}

Stmt* Parser::close_scope_after(Stmt* r, SrcLoc loc) {
    Vec<Stmt*> after;
    emit_destroys(depth() - 1, true, after);
    pop_scope();
    if (after.empty()) return r;
    Stmt* b = block_of({r}, loc);
    b->list().insert(b->list().end(), after.begin(), after.end());
    return b;
}

Stmt* Parser::range_for(Stmt* s, DeclSpec& ds, Type* decl_ty, u32 name, SrcLoc loc) {
    if (!pending_bindings_.empty()) {
        range_bindings_.push_back({s, std::move(pending_bindings_)});
        pending_bindings_.clear();
    }
    Stmt* prefix = nullptr;
    Expr* range;
    usize tmark = temps_.size();
    if (is(Tok::LBrace)) {
        Expr* list = initializer();
        if (list->args().empty()) fatal(loc, "empty initializer list in range-for");
        auto elem_ty = [&](Expr* a) { return a->kind == ExprKind::InitList ? nullptr : Types::unqual(decayed_type(a)); };
        Type* common = cxx() && !ds.is_auto ? elem_ty(list->args()[0]) : nullptr;
        for (Expr* a : list->args())
            if (common && (!elem_ty(a) || !same_type(elem_ty(a), common))) common = nullptr;
        if (common && (!common->is_class() || is_dependent(common))) common = nullptr;
        bool deduced = ds.is_auto || is_ctad_placeholder(Types::unqual(unref(decl_ty)));
        Type* et = deduced ? decayed_type(list->args()[0]) : common ? common : unref(decl_ty);
        if (et->kind == TypeKind::Array) et = ptr(et->base);
        if (cxx() && !deduced && !common && et->is_class() && !is_dependent(et) && !in_runtime() && warn_on(Warn::RangeForListDecay))
            for (Expr* a : list->args())
                if (a->kind != ExprKind::InitList && a->ty->kind == TypeKind::Array
                    && implicit_seq(decay(a), et).kind == ConvSeq::Bad) {
                    warning(Warn::RangeForListDecay, a->loc,
                            "no conversion from '{}' to '{}': the braced list's elements decay to pointers",
                            Types::display(decayed_type(a)), Types::display(et));
                    break;
                }
        if ((cxx() || ds.is_auto) && !in_runtime()) {
            Type* first = nullptr;
            for (Expr* a : list->args()) {
                if (a->kind == ExprKind::InitList || is_dependent(a->ty)) continue;
                Type* at = decayed_type(a);
                if (!first) first = at;
                if (!same_type(Types::unqual(at), Types::unqual(first)))
                    fatal(a->loc, "unable to deduce 'std::initializer_list<auto>' from '{{...}}': '{}' and '{}'",
                          Types::display(first), Types::display(at));
            }
        }
        Var* arr = new_temp(array(et, i64(list->args().size())), loc);
        prefix = mk_stmt(StmtKind::Block, loc);
        if (et->is_class() && (needs_construction(et) || elem_needs_dtor(et))) {
            prefix->list().push_back(expr_stmt(class_array_init(var_ref(arr, loc), list, loc), loc));
        } else {
            for (usize i = 0; i < list->args().size(); ++i) {
                Expr* el = index(var_ref(arr, loc), int_lit(i64(i), long_type), loc);
                Expr* a = list->args()[i];
                Expr* m = et->is_class() && a->kind != ExprKind::InitList ? elide_into(el, a) : nullptr;
                prefix->list().push_back(expr_stmt(
                    m ? m
                        : et->is_class()
                        ? (a->kind == ExprKind::InitList ? aggregate_init(el, a) : copy_into(el, a, loc, true))
                        : assign(el, a),
                    loc
                ));
            }
        }
        extend_range_temps(tmark);
        register_live(arr);
        range = var_ref(arr, loc);
    } else {
        range_tmark_ = tmark;
        range = expression();
    }
    if (wall_ && warn_on(Warn::IteratorInvalidation) && toks_[pos_ - 1].kind == Tok::Ident && toks_[pos_ - 2].kind == Tok::Colon)
        note_vector_view(range, 0, pos_ - 1, pos_ + 1);
    expect(Tok::RParen);
    range_init_list_ = prefix != nullptr;
    Stmt* r = range_for_over(s, ds, decl_ty, name, loc, range);
    if (!prefix) return r;
    prefix->list().push_back(r);
    return prefix;
}

void Parser::extend_range_temps(usize tmark) {
    Vec<usize> ext;
    for (usize i = tmark; i < temps_.size(); ++i)
        if (Var* t = temps_[i]; !t->no_dtor && !t->alias && !t->in_return_slot) register_live(t), ext.push_back(i);
    for (usize k = fn_exc_from(exc_calls_.size()); k < exc_calls_.size(); ++k)
        if (ExcCall& r = exc_calls_[k]; r.fn == fn_ && r.temps > tmark) {
            Override no_check(no_exc_check_, true);
            for (usize i : ext)
                if (r.temps > i)
                    if (Expr* d = temp_destroy(temps_[i])) r.call->b = comma(d, r.call->b);
            r.temps = tmark;
        }
    if (tmark < temps_.size()) temps_.resize(tmark);
}

Stmt* Parser::range_for_over(Stmt* s, DeclSpec& ds, Type* decl_ty, u32 name, SrcLoc loc, Expr* range) {
    bool init_list = exchange(range_init_list_, false);
    usize tmark = exchange(range_tmark_, ~usize(0));
    Type* rt = range->ty;
    if (rt->is_struct() && lib_base_type(rt) && !class_declares(rt, interner().intern("begin"))) {
        range = lib_subobject(range);
        rt = range->ty;
    }
    u32 sym_begin = interner().intern("begin"), sym_end = interner().intern("end");
    Vec<Func*> free_begin, free_end;
    auto find_free = [&](Expr* obj, bool ordinary) {
        Vec<Expr*> a1{obj};
        for (auto [sym, out] : {std::pair{sym_begin, &free_begin}, std::pair{sym_end, &free_end}}) {
            const Entry* x = ordinary ? lookup(sym) : nullptr;
            if (x && x->kind != EntryKind::Func) x = nullptr;
            if (x)
                for (Func* f = static_cast<Func*>(x->p); f; f = f->next_overload) out->push_back(f);
            adl_cands(sym, a1, x, nullptr, *out);
        }
    };
    bool by_ptr = cxx() && (rt->is_ptr() || rt->is_enum) && (find_free(range, false), !free_begin.empty() && !free_end.empty());
    if (rt->is_class() || by_ptr) {
        Var* rv;
        Expr* init;
        if (by_ptr) {
            rv = new_temp(rt, loc);
            init = assign(var_ref(rv, loc), range);
        } else if (range->is_lvalue()) {
            bool const_range = obj_const(range);
            rv = new_temp(const_range ? pointee_const_ptr(rt) : ptr(rt), loc);
            if (const_range) rv->cv = Var::pointee_const;
            init = assign(var_ref(rv, loc), addr_of(range));
        } else {
            Var* holder = new_temp(rt, loc);
            rv = new_temp(ptr(rt), loc);
            init = comma(init_object(holder, range, loc), assign(var_ref(rv, loc), addr_of(var_ref(holder, loc))));
            extend_range_temps(tmark);
            register_live(holder);
        }
        extend_range_temps(tmark);
        Vec<Expr*> none;
        auto obj = [&] { return by_ptr ? var_ref(rv, loc) : deref(var_ref(rv, loc), loc); };
        auto has_member = [&](u32 sym) {
            Vec<Func*> members;
            collect_methods(rt, sym, members);
            return !members.empty() || !member_templates_named(rt->sd, sym).empty();
        };
        if (!by_ptr && (!has_member(sym_begin) || !has_member(sym_end))) find_free(obj(), true);
        auto bound = [&](u32 sym, Vec<Func*>& cands) {
            Vec<Expr*> a1{obj()};
            if (cands.empty()) return method_call(a1[0], sym, none, loc);
            return call_func(pick_overload(cands, a1, loc, "function", sym), a1, loc);
        };
        auto init_iter = [&](Var* v, Expr* x) {
            return v->ty->is_class() && cxx() ? init_object(v, x, loc) : assign(var_ref(v, loc), x);
        };
        Expr* b = bound(sym_begin, free_begin);
        Var* it = new_temp(Types::unqual(b->ty), loc);
        init = comma(init, init_iter(it, b));
        register_live(it);
        Expr* e = bound(sym_end, free_end);
        Var* end = new_temp(Types::unqual(e->ty), loc);
        s->init = expr_stmt(comma(init, init_iter(end, e)), loc);
        register_live(end);
        s->expr = condition(binary(ExprKind::Ne, var_ref(it, loc), var_ref(end, loc), loc));
        s->step = incdec(var_ref(it, loc), true, false, loc);
        Expr* el = deref(var_ref(it, loc), loc);
        bool elem_const = obj_const(el) || (el->kind == ExprKind::Call && el->fn && (el->fn->ret_cv & ~Var::obj_vol));
        return range_for_body(s, ds, decl_ty, name, el, elem_const, loc);
    }
    extend_range_temps(tmark);
    Type* elem;
    Expr* data;
    Expr* count;
    if (rt->kind == TypeKind::Array) {
        elem = rt->base;
        data = decay(range);
#if FTLC_CUDA
        count = rt->vla() ? cast(vla_bound(rt), long_type) : int_lit(rt->count, long_type);
#else
        count = rt->vla() ? cast(rt->vla(), long_type) : int_lit(rt->count, long_type);
#endif
    } else if (Type* vt = vla_type_of(range)) {
        elem = vt->base;
        data = rvalue(range);
#if FTLC_CUDA
        count = vt->vla() ? cast(vla_bound(vt), long_type) : int_lit(vt->count, long_type);
#else
        count = vt->vla() ? cast(vt->vla(), long_type) : int_lit(vt->count, long_type);
#endif
    } else if (rt->is_owning()) {
        Expr* pre;
        if (!range->is_lvalue()) extend_temp(range = materialize(range), 0);
        Expr* r = bind_owning(range, &pre);
        elem = owning_element(rt);
        data = owning_data(r);
        count = owning_size(r);
        if (pre) data = comma(pre, data);
    } else {
        fatal_printf(loc, rt->is_class() ? "range-for over '%s' is not supported by FTLC yet"
                                  : "invalid range expression of type '%s': it has no begin() and end()",
              Types::display(rt).c_str());
    }
    Var* pv = new_temp(ptr(elem), loc);
    Var* nv = new_temp(long_type, loc);
    Var* iv = new_temp(long_type, loc);
    s->init = expr_stmt(comma(comma(assign(var_ref(pv, loc), data), assign(var_ref(nv, loc), count)),
                              assign(var_ref(iv, loc), int_lit(0, long_type))),
                        loc);
    s->expr = binary(ExprKind::Lt, var_ref(iv, loc), var_ref(nv, loc), loc);
    s->step = incdec(var_ref(iv, loc), true, false, loc);
    bool elem_const = obj_const(range) || (rt->kind == TypeKind::Array && (rt->base->cv & Type::cv_const))
        || init_list;
    if (cxx() && ds.is_auto && decl_ty->kind != TypeKind::Ref && rt->is_vector() && elem->kind == TypeKind::Bool && !elem_const)
        decl_ty = Types::ref(decl_ty);
    return range_for_body(s, ds, decl_ty, name, index(var_ref(pv, loc), var_ref(iv, loc), loc), elem_const, loc);
}

Stmt* Parser::range_for_body(Stmt* s, DeclSpec& ds, Type* decl_ty, u32 name, Expr* el, bool elem_const, SrcLoc loc) {
    bool is_ref = decl_ty->kind == TypeKind::Ref;
    if (!ds.is_auto && is_ref && is_ctad_placeholder(Types::unqual(decl_ty->base))) [[unlikely]]
        fatal(loc, "a class template placeholder declares no reference");
    if (!ds.is_auto && is_ctad_placeholder(Types::unqual(decl_ty))) {
        Vec<Expr*> a{el};
        Type* t = ctad_deduce(Types::unqual(decl_ty), a, loc, false, true);
        decl_ty = decl_ty->cv ? Types::qual(t, decl_ty->cv) : t;
    }
    u8 elem_cv = ds.const_kw ? Var::obj_const : 0;
    Type* vt = ds.is_auto ? (is_ref ? el->ty : Types::unqual(el->ty)) : (is_ref ? decl_ty->base : decl_ty);
    if (ds.is_auto && !is_ref && vt->kind == TypeKind::Array
        && none_of(range_bindings_, [&](const auto& b) { return b.first == s; })) {
        el = decay(el);
        vt = el->ty;
    }
    if (ds.is_auto && cxx() && (is_ref ? decl_ty->base : decl_ty)->kind == TypeKind::Ptr && !vt->is_ptr()
        && !is_dependent(vt) && !in_runtime())
        fatal(loc, "unable to deduce 'auto*' from '{}'", Types::display(vt));
    if (ds.is_auto && !is_ref && cxx() && decl_ty->kind == TypeKind::Ptr && vt->kind == TypeKind::Ptr && !vt->mem_of
        && !vt->nullp && vt->base->kind != TypeKind::Func) {
        u8 add = (decl_ty->base->cv | decl_ty->pcv) & (Type::cv_const | Type::cv_volatile) & ~(vt->base->cv | vt->pcv);
        if (add) vt = ptr(Types::qual(vt->base, vt->base->cv | vt->pcv | add));
    }
    push_scope();
    Stmt* d = mk_stmt(StmtKind::Decl, loc);
    if (is_ref) {
        Type* rty = Types::ref(vt);
        bool ref_to_ptr = decl_ty->base && decl_ty->base->is_ptr() && !((decl_ty->base->cv | decl_ty->pcv) & Type::cv_const);
        bool to_const = ds.is_auto && !decl_ty->is_ptr() && (elem_const || (ds.const_kw && !ref_to_ptr)) && cxx();
        if (to_const) rty->pcv |= Type::cv_const;
        if (!ds.is_auto) rty->pcv |= decl_ty->pcv;
        if (ds.is_auto && decl_ty->rref && cxx() && !(el->is_lvalue() && !el->xvalue)) rty->rref = true;
        Var* x = add_local(name, rty, loc);
        x->cv = (decl_ty->base && decl_ty->base->is_ptr()) ? 0 : elem_cv;
        if (ds.is_auto && !(decl_ty->base && decl_ty->base->is_ptr()) && elem_const) x->cv |= Var::obj_const;
        Expr* ve = var_node(x, x->ty, loc);
        d->var = x;
        Expr* rc = ref_conversion(el, vt);
        if (rc) el = rc;
        else if (w_rconv_ && !ds.is_auto) check_range_conv(decl_ty, el);
        Type* et = Types::unqual(el->ty);
        if (!rc && !ds.is_auto && cxx() && !decl_ty->rref && !(rty->pcv & Type::cv_const) && !(vt->cv & Type::cv_const) && !in_runtime()
            && same_type(et, Types::unqual(vt)) && el->is_lvalue() && !el->xvalue && (elem_const || obj_const(el)))
            fatal(loc, "binding reference of type '{}' to 'const {}' discards qualifiers",
                  Types::display(rty), Types::display(et));
        Expr* p;
        if (!ds.is_auto && cxx() && ref_binds_converted(vt, el)) {
            p = bind_reference(rty, el);
            Expr* t = comma_last(p);
            extend_temp(t->kind == ExprKind::AddrOf ? t->a : t, 0);
        } else if (!ds.is_auto && cxx() && vt->is_scalar() && !same_type(et, Types::unqual(vt))
                   && !(similar_ptr(et, vt) && qual_converts(et, vt))) {
            Var* t = new_temp(Types::unqual(vt), loc);
            p = comma(assign(var_ref(t, loc), el), addr_of(var_ref(t, loc)));
        } else {
            if (!rc && cxx() && !decl_ty->rref && !(rty->pcv & Type::cv_const) && (!el->is_lvalue() || el->xvalue)
                && !in_runtime() && !in_template_code()
                && none_of(range_bindings_, [&](const auto& b) { return b.first == s; }))
                [[unlikely]]
                fatal(loc, "cannot bind non-const lvalue reference of type '{}' to an rvalue of type '{}'",
                      Types::display(rty), Types::display(et));
            Expr* bound = el->is_lvalue() ? el : materialize(el);
            extend_temp(bound, 0);
            p = upcast(addr_of(bound), Types::unqual(vt), true);
        }
        d->expr = bin(ExprKind::Assign, x->ty, ve, p);
    } else {
        Var* x = add_local(name, vt, loc);
        x->cv = decl_ty->is_ptr() ? 0 : elem_cv;
        if (ds.align) x->align = u16(max<u32>(x->align, ds.align));
        d->var = x;
        d->expr = vt->is_class() && cxx() ? init_object(x, el, loc)
            : vt->kind == TypeKind::Array ? bin(ExprKind::Assign, vt, var_ref(x, loc), el)
                                          : assign(var_ref(x, loc), el);
        register_live(x);
    }
    break_depth_.push_back(depth() - 1);
    cont_depth_.push_back(depth() - 1);
    Stmt* body = mk_stmt(StmtKind::Block, loc);
    body->list() = {d};
    for (usize i = range_bindings_.size(); i-- > 0;)
        if (range_bindings_[i].first == s) {
            Vec<u32> names = std::move(range_bindings_[i].second);
            range_bindings_.erase(range_bindings_.begin() + i);
            bind_names(d->var, names, body->list(), loc);
            break;
        }
    body->list().push_back(cond_body());
    break_depth_.pop_back();
    cont_depth_.pop_back();
    emit_destroys(depth() - 1, true, body->list());
    pop_scope();
    s->body = body;
    return s;
}

void Parser::skip_discarded() {
    if (is(Tok::LBrace)) return skip_braces();
    usize b = pos_;
    if (auto it = discarded_end_.find(b); it != discarded_end_.end()) {
        if (it->second > b) skip_to(it->second - 1);
        return;
    }
    skip_statement();
    discarded_end_[b] = pos_;
}

void Parser::discarded_statement(bool in_init) {
    bool plain = fn_ && !fn_->inst_depth && lambdas_.empty() && pos_ >= user_start_ && pos_ < prog_end_
        && !in_template_code();
    for (Type* k = fn_ ? (fn_->cls ? fn_->cls : fn_->friend_of()) : nullptr; plain && k && k->sd; k = k->sd->outer)
        plain = !k->sd->tmpl && !k->sd->is_closure && !k->sd->local_id;
    usize b = pos_;
    skip_discarded();
    if (!plain || discard_unchecked(b, pos_)) return;
    pos_ = b;
    Override no_odr_use(no_odr_use_fn_, fn_);
    Func saved = *fn_;
    usize q = lazy_queue_.size(), kept = q, nl = body_labels_.size(), nu = body_label_uses_.size();
    usize no = object_classes_.size(), ns = static_objs_.size(), nt = tls_objs_.size();
    Stmt* sw = switches_.empty() ? nullptr : switches_.back();
    usize nc = sw ? sw->list().size() : 0;
    in_init ? cond_body() : scoped_statement();
    if (sw && sw->list().size() > nc)
        fatal(sw->list()[nc]->loc, "jump to case label enters a discarded 'if constexpr' statement");
    *fn_ = saved;
    body_labels_.resize(nl), body_label_uses_.resize(nu);
    static_objs_.resize(ns), tls_objs_.resize(nt);
    for (usize i = max(no, objects_listed_); i < object_classes_.size(); ++i) object_classes_[i]->has_objects = false;
    object_classes_.resize(max(no, objects_listed_));
    for (usize i = q; i < lazy_queue_.size(); ++i)
        if (lazy_queue_[i]->body_use) lazy_queue_[kept++] = lazy_queue_[i];
        else lazy_queue_[i]->queued = false;
    lazy_queue_.resize(kept);
}

bool Parser::discard_unchecked(usize from, usize to) {
    for (usize k = from; k < to; ++k) {
        if (toks_[k].kind != Tok::Ident) continue;
        u32 s = toks_[k].sym;
        if (s == S_asm || s == S___asm__ || s == S___asm) return true;
        if (toks_[k + 1].kind != Tok::Lt) continue;
        const Entry* e = nullptr;
        if (toks_[k - 1].kind == Tok::ColonColon) {
            usize j = k - 1, qe = 0;
            while (toks_[j - 1].kind == Tok::Ident && toks_[j - 2].kind == Tok::ColonColon) j -= 2;
            j -= toks_[j - 1].kind == Tok::Ident;
            Override at(pos_, j);
            int qn = qual_chain(0, &qe);
            if (j + qe == k) e = lookup_q(qn, s);
            if (!e && member_vtmpls_.contains(s)) return true;
        } else
            e = lookup(s);
        auto* td = e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr;
        if (td && td->is_var && !vtmpl_constexpr(td, k)) return true;
    }
    return false;
}

bool Parser::vtmpl_constexpr(const TemplateDef* td, usize limit) const {
    usize j = td->pos;
    while (j < limit && toks_[j].kind != Tok::KwConstexpr && !(toks_[j].kind == Tok::Ident && toks_[j].sym == td->name)) ++j;
    return toks_[j].kind == Tok::KwConstexpr;
}

void Parser::note_member_vtmpl(const TemplateDef* td) {
    if (td->is_var && !vtmpl_constexpr(td, min(toks_.size() - 1, td->pos + 64))) member_vtmpls_.insert(td->name);
}

void Parser::skip_statement() {
    if (is(Tok::Ident) && (peek().sym == sym_likely_mark_ || peek().sym == sym_unlikely_mark_)) next();
    if (is(Tok::LBrace)) {
        skip_braces();
        return;
    }
    if (is(Tok::KwIf)) {
        next();
        accept(Tok::KwConstexpr);
        if (is_ident(S_consteval) || (is(Tok::Bang) && is_ident(S_consteval, 1))) {
            accept(Tok::Bang);
            next();
        } else
            skip_parens();
        skip_statement();
        if (accept(Tok::KwElse)) skip_statement();
        return;
    }
    if (is_ident(S_try) && peek(1).kind == Tok::LBrace) {
        next();
        skip_braces();
        while (is_ident(S_catch)) {
            next();
            skip_parens();
            skip_braces();
        }
        return;
    }
    if (lex_options.cxx26 && is(Tok::KwTemplate) && peek(1).kind == Tok::KwFor) next();
    if (is(Tok::KwFor) || is(Tok::KwWhile) || is(Tok::KwSwitch)) {
        next();
        skip_parens();
        skip_statement();
        return;
    }
    if (accept(Tok::KwDo)) {
        skip_statement();
        expect(Tok::KwWhile);
        skip_parens();
        expect(Tok::Semi);
        return;
    }
    if (is(Tok::Ident) && peek(1).kind == Tok::Colon) {
        next();
        next();
        skip_statement();
        return;
    }
    int d = 0;
    for (;;) {
        if (is(Tok::Eof) || (d == 0 && is(Tok::RBrace))) return;
        if (is(Tok::LParen) || is(Tok::LBrace) || is(Tok::LBrack))
            ++d;
        else if (is(Tok::RParen) || is(Tok::RBrace) || is(Tok::RBrack))
            --d;
        else if (is(Tok::Semi) && d == 0) {
            next();
            return;
        }
        next();
    }
}

Stmt* Parser::cond_body() {
    u32 save = cond_body_depth_, save_decl = cond_decl_depth_;
    cond_body_depth_ = cxx() && is(Tok::LBrace) ? depth() + 2 : 0;
    cond_decl_depth_ = depth();
    Stmt* s = scoped_statement();
    cond_body_depth_ = save, cond_decl_depth_ = save_decl;
    return s;
}

Stmt* Parser::body_block() {
    u32 save = cond_body_depth_, save_decl = cond_decl_depth_;
    cond_body_depth_ = depth() + 1, cond_decl_depth_ = depth();
    Stmt* b = block();
    cond_body_depth_ = save, cond_decl_depth_ = save_decl;
    return b;
}

void Parser::redeclared_in_body(u32 sym, SrcLoc loc) {
    if (foreign_outer_auto(table_[sym].back())) return;
    StringView n = interner().name(sym);
    error(loc.line ? loc : peek().loc(), "redeclaration of '{}': the outermost block of a body is the scope of "
          "its function's parameters, its handler's exception or its statement's condition", n);
}

Stmt* Parser::scoped_statement() {
    push_scope();
    usize at = pos_;
    Stmt* s = statement();
    if (s->kind == StmtKind::Label && !is(Tok::RBrace)) {
        Stmt* b = block_of({s}, s->loc);
        do b->list().push_back(statement());
        while (b->list().back()->kind == StmtKind::Label && !is(Tok::RBrace));
        s = b;
    }
    if (w_costly_stmt_ && at < toks_.size() && toks_[at].kind != Tok::LBrace) check_costly_statement(at);
    return close_scope_after(s, s->loc);
}

}
}
