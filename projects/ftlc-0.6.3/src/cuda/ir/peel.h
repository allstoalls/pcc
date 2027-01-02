// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

bool peel_first_rounds(Function& f) {
    Unswitcher u(f);
    bool changed = false;
    for (int n = 0; n < 4 && u.peel(); ++n) {
        changed = true;
        fold_constant_branches(f);
        remove_trivial_phis(f);
        for (int k = 0; k < 3 && simplify_cfg(f); ++k) {
        }
    }
    if (changed) compute_rpo(f);
    return changed;
}
