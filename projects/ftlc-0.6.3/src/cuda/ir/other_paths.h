// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static void take_other_paths(const auto& phi_blocks, const auto& phi_at, i32 from, i32 to, auto& rep, auto&& kill) {
    for (bool more = true; more;) {
        more = false;
        for (Block* b : phi_blocks)
            for (Inst* phi : phi_at[b->id]) {
                if (phi->dead) continue;
                Inst* only = nullptr;
                bool open = false, one = true;
                for (Inst* o : phi->ops) {
                    o = rep.resolve(o);
                    if (o == phi) continue;
                    if (o->id >= from && o->id <= to) open = true;
                    else one &= !only || only == o, only = o;
                }
                if (!open || !one || !only || only->block == b || !dominates(only->block, b)) continue;
                rep.set(phi, only);
                kill(phi);
                more = true;
            }
    }
}
