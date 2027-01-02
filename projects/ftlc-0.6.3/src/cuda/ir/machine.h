// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "cuda/cuda.h"
#include "ir/machine.h"

namespace Ftl::Cuda {

inline void start_pass(Pass p) {
    pass = p;
    machine = {};
    if (p != Pass::Device) return;
    machine.tuned_for_cpus = machine.any_alignment = machine.divides_once = machine.has_exit = false;
    machine.shifts_all_out = machine.never_traps = machine.threads_in_step = machine.many_registers = true;
    machine.int_offsets = machine.calls_use_memory = machine.loads_convert = true;
    machine.fp_to_int_saturates = machine.slow_division = true;
}

}
