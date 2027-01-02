// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include <time.h>
#include <sched.h>
#include <pthread.h>
#include <unistd.h>

typedef enum { omp_sched_static = 1, omp_sched_dynamic = 2, omp_sched_guided = 3, omp_sched_auto = 4 } omp_sched_t;
typedef enum {
  omp_proc_bind_false = 0, omp_proc_bind_true = 1, omp_proc_bind_master = 2, omp_proc_bind_close = 3,
  omp_proc_bind_spread = 4
} omp_proc_bind_t;
typedef struct { int __lock; } omp_lock_t;
typedef struct { int __lock, __depth; const void* __owner; } omp_nest_lock_t;
typedef enum {
  omp_sync_hint_none = 0, omp_lock_hint_none = 0, omp_sync_hint_uncontended = 1, omp_lock_hint_uncontended = 1,
  omp_sync_hint_contended = 2, omp_lock_hint_contended = 2, omp_sync_hint_nonspeculative = 4,
  omp_lock_hint_nonspeculative = 4, omp_sync_hint_speculative = 8, omp_lock_hint_speculative = 8
} omp_sync_hint_t;
typedef omp_sync_hint_t omp_lock_hint_t;

#if defined __FTL_OPENMP__ || defined __FTL_OPENMP_LIBRARY__

#ifdef __cplusplus
extern "C" {
#endif
int omp_get_thread_num(void);
int omp_get_num_threads(void);
int omp_get_max_threads(void);
void omp_set_num_threads(int n);
int omp_get_num_procs(void);
int omp_get_thread_limit(void);
int omp_in_parallel(void);
int omp_get_dynamic(void);
void omp_set_dynamic(int on);
int omp_get_nested(void);
void omp_set_nested(int on);
int omp_get_max_active_levels(void);
void omp_set_max_active_levels(int n);
int omp_get_supported_active_levels(void);
int omp_get_level(void);
int omp_get_active_level(void);
int omp_get_ancestor_thread_num(int level);
int omp_get_team_size(int level);
void omp_set_schedule(omp_sched_t kind, int chunk);
void omp_get_schedule(omp_sched_t* kind, int* chunk);
int omp_get_cancellation(void);
int omp_in_final(void);
omp_proc_bind_t omp_get_proc_bind(void);
int omp_get_num_places(void);
int omp_get_num_teams(void);
int omp_get_team_num(void);
int omp_get_max_task_priority(void);
int omp_get_num_devices(void);
int omp_get_default_device(void);
void omp_set_default_device(int n);
int omp_get_initial_device(void);
int omp_is_initial_device(void);
double omp_get_wtime(void);
double omp_get_wtick(void);
void omp_init_lock(omp_lock_t* lock);
void omp_init_lock_with_hint(omp_lock_t* lock, omp_sync_hint_t hint);
void omp_destroy_lock(omp_lock_t* lock);
void omp_set_lock(omp_lock_t* lock);
void omp_unset_lock(omp_lock_t* lock);
int omp_test_lock(omp_lock_t* lock);
void omp_init_nest_lock(omp_nest_lock_t* lock);
void omp_init_nest_lock_with_hint(omp_nest_lock_t* lock, omp_sync_hint_t hint);
void omp_destroy_nest_lock(omp_nest_lock_t* lock);
void omp_set_nest_lock(omp_nest_lock_t* lock);
void omp_unset_nest_lock(omp_nest_lock_t* lock);
int omp_test_nest_lock(omp_nest_lock_t* lock);
#ifdef __cplusplus
}
#endif
#else
#ifdef __cplusplus
extern "C" {
#endif
static inline int omp_get_thread_num(void) { return 0; }
static inline int omp_get_num_threads(void) { return 1; }
static inline int omp_get_max_threads(void) { return 1; }
static inline void omp_set_num_threads(int n) { (void)n; }
static inline int omp_get_num_procs(void) { return (int)sysconf(_SC_NPROCESSORS_ONLN); }
static inline int omp_get_thread_limit(void) { return 1; }
static inline int omp_in_parallel(void) { return 0; }
static inline int omp_get_dynamic(void) { return 0; }
static inline void omp_set_dynamic(int n) { (void)n; }
static inline int omp_get_nested(void) { return 0; }
static inline void omp_set_nested(int n) { (void)n; }
static inline int omp_get_max_active_levels(void) { return 1; }
static inline void omp_set_max_active_levels(int n) { (void)n; }
static inline int omp_get_level(void) { return 0; }
static inline int omp_get_active_level(void) { return 0; }
static inline int omp_get_ancestor_thread_num(int level) { return level ? -1 : 0; }
static inline int omp_get_team_size(int level) { return level ? -1 : 1; }
static inline void omp_set_schedule(omp_sched_t k, int n) { (void)k, (void)n; }
static inline void omp_get_schedule(omp_sched_t* k, int* n) { *k = omp_sched_static, *n = 0; }
static inline omp_proc_bind_t omp_get_proc_bind(void) { return omp_proc_bind_false; }
static inline int omp_get_num_places(void) { return 0; }
static inline int omp_get_num_teams(void) { return 1; }
static inline int omp_get_team_num(void) { return 0; }
static inline int omp_get_num_devices(void) { return 0; }
static inline int omp_get_default_device(void) { return 0; }
static inline void omp_set_default_device(int n) { (void)n; }
static inline int omp_get_initial_device(void) { return 0; }
static inline int omp_is_initial_device(void) { return 1; }
static inline double omp_get_wtime(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}
static inline double omp_get_wtick(void) { return 1e-9; }
static inline void omp_init_lock(omp_lock_t* l) { l->__lock = 0; }
static inline void omp_destroy_lock(omp_lock_t* l) { (void)l; }
static inline void omp_set_lock(omp_lock_t* l) {
  while (__atomic_exchange_n(&l->__lock, 1, __ATOMIC_ACQUIRE)) sched_yield();
}
static inline void omp_unset_lock(omp_lock_t* l) { __atomic_store_n(&l->__lock, 0, __ATOMIC_RELEASE); }
static inline int omp_test_lock(omp_lock_t* l) { return !__atomic_exchange_n(&l->__lock, 1, __ATOMIC_ACQUIRE); }
static inline void omp_init_nest_lock(omp_nest_lock_t* l) { l->__depth = 0; }
static inline void omp_destroy_nest_lock(omp_nest_lock_t* l) { (void)l; }
static inline void omp_set_nest_lock(omp_nest_lock_t* l) { ++l->__depth; }
static inline void omp_unset_nest_lock(omp_nest_lock_t* l) { --l->__depth; }
static inline int omp_test_nest_lock(omp_nest_lock_t* l) { return ++l->__depth; }
#ifdef __cplusplus
}
#endif
#endif
