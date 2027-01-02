// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static i64 a64_system_word(StringView t) {
    using Name = Pair<StringView, u32>;
    static constexpr Name hints[] = {{"wfe", 2}, {"wfi", 3}, {"sev", 4}, {"sevl", 5}, {"csdb", 20}};
    static constexpr Name domains[] = {{"oshld", 1}, {"oshst", 2}, {"osh", 3}, {"nshld", 5}, {"nshst", 6}, {"nsh", 7},
        {"ishld", 9}, {"ishst", 10}, {"ish", 11}, {"ld", 13}, {"st", 14}, {"sy", 15}};
    for (auto [name, n] : hints)
        if (t == name) return 0xD503201F | n << 5;
    if (t.starts_with("dmb ") || t.starts_with("dsb "))
        for (auto [name, n] : domains)
            if (t.substr(4) == name) return (t[1] == 'm' ? 0xD50330BF : 0xD503309F) | n << 8;
    return -1;
}
static i64 a64_system_register(StringView t) {
    static constexpr Pair<StringView, u32> regs[] = {
        {"cntvct_el0", 0x1BE040}, {"cntvctss_el0", 0x1BE0C0}, {"cntpct_el0", 0x1BE020}, {"cntfrq_el0", 0x1BE000},
        {"tpidr_el0", 0x1BD040}, {"ctr_el0", 0x1B0020}, {"dczid_el0", 0x1B00E0}, {"midr_el1", 0x180000},
        {"fpcr", 0x1B4400}, {"fpsr", 0x1B4420}};
    for (auto [name, bits] : regs)
        if (t == name) return bits;
    return -1;
}
Stmt* Parser::a64_system_asm(StringView t, const Vec<AsmOperand>& outs, const Vec<AsmOperand>& ins, SrcLoc loc) {
    if (i64 w = a64_system_word(t); w >= 0 && outs.empty() && ins.empty())
        return expr_stmt(cast(asm_expr(AsmOp::A64Word, w, {}, loc), void_type), loc);
    bool sync = t.starts_with("isb mrs ");
    if (sync) t.remove_prefix(4);
    bool move = t.starts_with("mov ");
    bool read = move || t.starts_with("mrs "), write = t.starts_with("msr fp");
    const Vec<AsmOperand>& one = read ? outs : ins;
    if ((!read && !write) || one.size() != 1 || outs.size() + ins.size() != 1) return nullptr;
    const AsmOperand& o = one[0];
    usize comma_at = t.find(',');
    if (comma_at == StringView::npos || o.con != (read ? "=r" : "r") || !(o.e->ty->is_integer() || o.e->ty->is_ptr()) || is_i128(o.e->ty))
        return nullptr;
    StringView left = t.substr(4, comma_at - 4), right = t.substr(comma_at + 1), arg = read ? left : right;
    i64 reg = a64_system_register(read ? right : left);
    if (move ? right != "sp" : reg < 0) return nullptr;
    String name = "%[" + o.name + "]";
    ascii_lower(name);
    bool named = !o.name.empty() && (arg == name || (arg.starts_with("%x") && arg.substr(2) == name.substr(1)));
    if (arg != "%0" && arg != "%x0" && !named) return nullptr;
    if (write) return expr_stmt(cast(asm_expr(AsmOp::A64Word, 0xD5000000 | reg, {o.e}, loc), void_type), loc);
    if (!o.e->is_lvalue()) return nullptr;
    i64 word = move ? 0x910003E0 : 0xD5200000 | reg;
    Expr* get = assign(o.e, cast(asm_expr(AsmOp::A64Word, word, {}, loc), o.e->ty));
    return expr_stmt(cast(sync ? comma(asm_expr(AsmOp::Isb, 0, {}, loc), get) : get, void_type), loc);
}
