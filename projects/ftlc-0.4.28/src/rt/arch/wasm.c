// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

int fegetround(void) { return 0; }
int fesetround(int r) { return r ? 1 : 0; }
int fetestexcept(int e) { return 0; }
int feclearexcept(int e) { return 0; }
int feraiseexcept(int e) { return e & __FTL_FE_ALL_EXCEPT ? 1 : 0; }
int fegetenv(fenv_t* e) {
  memset(e, 0, sizeof *e);
  return 0;
}
int fesetenv(const fenv_t* e) { return 0; }
int feholdexcept(fenv_t* e) { return fegetenv(e); }
int fegetexcept(void) { return 0; }
int feenableexcept(int e) { return e & __FTL_FE_ALL_EXCEPT ? -1 : 0; }
int fedisableexcept(int e) { return 0; }
static int __ftl_fma_check(void) { return __ftl_fma_hw = 1; }
int __builtin_cpu_supports(const char* f) { return 0; }
int __builtin_cpu_is(const char* name) { return 0; }
