// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/containers.h"

namespace Ftl::Backend {

template <class M, class Emit, class Cycle>
void sequence_moves(Vec<M>& moves, Emit&& emit, Cycle&& cycle) {
    usize k = 0;
    while (!moves.empty()) {
        for (; k < moves.size(); ++k) {
            bool blocked = false;
            for (usize j = 0; j < moves.size() && !blocked; ++j)
                if (j != k && moves[j].reads(moves[k].dst)) blocked = true;
            if (!blocked) break;
        }
        if (k == moves.size()) {
            cycle(moves);
            k = 0;
            continue;
        }
        M done = moves[k];
        emit(done);
        moves.erase(moves.begin() + k);
        k = min(k, usize(find_if(moves, [&](const M& m) { return done.reads(m.dst); }) - moves.begin()));
    }
}

template <class M, class L>
void redirect(Vec<M>& moves, L from, L to) {
    for (M& m : moves)
        if (m.src == from) m.src = to;
}

template <class M, class L>
void swap_sources(Vec<M>& moves, L x, L y) {
    for (M& m : moves)
        if (m.src == x) m.src = y;
        else if (m.src == y) m.src = x;
}

}
