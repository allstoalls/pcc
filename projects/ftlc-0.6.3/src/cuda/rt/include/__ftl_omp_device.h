// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#define __FTL_OMP static inline __host__ __device__
struct __ftl_omp_member { int id; };
inline constexpr __ftl_omp_member __ftl_omp_me = {0};
__FTL_OMP void __ftl_omp_loop_schedule(__ftl_omp_loop* l, int, long, int) { *l = {}; }
__FTL_OMP void __ftl_omp_loop_start(__ftl_omp_loop* l, long count) { l->count = count; }
__FTL_OMP int __ftl_omp_loop_next(__ftl_omp_loop* l) { return !l->last && (l->last = 1, l->end = l->count) > 0; }
__FTL_OMP void __ftl_omp_loop_end(__ftl_omp_loop*) {}
__FTL_OMP void __ftl_omp_iteration(__ftl_omp_loop*, long) {}
__FTL_OMP void __ftl_omp_iteration_end(__ftl_omp_loop*) {}
__FTL_OMP void __ftl_omp_ordered() {}
__FTL_OMP void __ftl_omp_barrier() {}
__FTL_OMP int __ftl_omp_single() { return 1; }
__FTL_OMP void* __ftl_omp_broadcast(void* p) { return p; }
__FTL_OMP int* __ftl_omp_critical(const char*) { return nullptr; }
__FTL_OMP void __ftl_omp_lock(int*) {}
__FTL_OMP void __ftl_omp_unlock(int*) {}
__FTL_OMP void __ftl_omp_team_lock() {}
__FTL_OMP void __ftl_omp_team_unlock() {}
#define __FTL_OMP_MEMBER __host__ __device__
#define __FTL_OMP_ONE_THREAD 1
