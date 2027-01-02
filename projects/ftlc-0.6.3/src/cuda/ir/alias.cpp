// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/util.h"

namespace Ftl::IR {

static bool reads_as_number(StringView text, usize k) {
    const String n = std::to_string(k + 1);
    for (usize p = text.find('%'); p != StringView::npos; p = text.find('%', p + 1)) {
        StringView name = text.substr(p + 1);
        const bool braces = name.starts_with('{');
        const bool letter = name.starts_with("{G") || name.starts_with("{R") || name.starts_with("{C");
        if (braces) name.remove_prefix(letter ? 2 : 1);
        if (!name.starts_with(n) || name.size() == n.size()) continue;
        const char behind = name[n.size()];
        if (braces ? behind != '}' : behind >= '0' && behind <= '9') continue;
        if (!p || text[p - 1] != '[') return true;
    }
    return false;
}

[[gnu::noinline]] void AliasInfo::hide_shared(const Module& m) {
    const Function& f = *f_;
    Vec<u8> own;
    for (const Inst* i : insts_of(f)) {
        if (i->op == Op::Call && !(i->callee && i->callee->ptx)) return;
        if (i->op != Op::GlobalAddr || i->imm < 0) continue;
        if (m.globals[static_cast<usize>(i->imm)].space != Cuda::Space::Shared) continue;
        if (own.empty()) own.assign(escapes_.size(), 0);
        if (i32 c = class_of(i); c != unknown_class) own[static_cast<usize>(c)] = 1;
    }
    if (own.empty()) return;
    for (const Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k) {
            const i32 c = class_of(i->ops[k]);
            if (!own[static_cast<usize>(c)] || is_int_compare(i->op)) continue;
            if ((i->op == Op::Load || i->op == Op::Store) && k == 0) continue;
            if (i->op == Op::Call && i->ty != Ty::I64 && !reads_as_number(i->callee->ptx, k)) continue;
            if (class_of(i) != c || i->op == Op::Load || i->op == Op::Store) own[static_cast<usize>(c)] = 0;
        }
    for (usize c = 1; c < own.size(); ++c)
        if (own[c] && escapes_[c] == 1) escapes_[c] = 2;
}

[[gnu::noinline]] void AliasInfo::find_frozen() {
    const Function& f = *f_;
    for (const Inst* i : f.blocks[0]->insts) {
        if (i->op != Op::Arg) continue;
        const usize k = static_cast<usize>(i->imm);
        const bool restricted = k < f.restrict_params.size() && f.restrict_params[k] >= (f.kernel ? 1 : 2);
        if (!restricted && !(f.kernel && f.kernel->params[k].by_ref)) continue;
        if (frozen_.empty()) frozen_.assign(escapes_.size(), 0);
        if (i32 c = class_of(i); c != unknown_class) frozen_[static_cast<usize>(c)] = 1;
    }
    if (frozen_.empty()) return;
    for (const Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k) {
            const i32 c = class_of(i->ops[k]);
            if (!frozen(c) || (i->op == Op::Load && k == 0) || is_int_compare(i->op)) continue;
            if (class_of(i) != c || i->op == Op::Load || i->op == Op::Store) frozen_[static_cast<usize>(c)] = 0;
        }
}

void AliasInfo::find_unchanged(const Module& m) {
    const Function& f = *f_;
    const bool by_ref = f.kernel && std::ranges::any_of(f.kernel->params, &KernelParam::by_ref);
    if (!f.restrict_params.empty() || by_ref) find_frozen();
    if (f.kernel) hide_shared(m);
}

}
