// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "targets.h"

namespace Ftl {

struct Machine {
    bool tuned_for_cpus = true;
    bool any_alignment = true;
    bool shifts_all_out = false;
    bool never_traps = false;
    bool threads_in_step = false;
    bool many_registers = false;
    bool int_offsets = false;
    bool calls_use_memory = false;
    bool loads_convert = false;
    bool fp_to_int_saturates = false;
    bool divides_once = target_is_x64;
    bool slow_division = false;
    bool has_exit = true;
};
#if FTLC_CUDA
inline Machine machine;
#else
inline constexpr Machine machine;
#endif

}
