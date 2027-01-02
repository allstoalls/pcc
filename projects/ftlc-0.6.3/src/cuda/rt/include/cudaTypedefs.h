// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "cuda.h"

#define __FTL_DRIVER_FUNCTION(NAME, VERSION) \
  typedef __typeof__(&NAME) PFN_##NAME##_v##VERSION; \
  typedef PFN_##NAME##_v##VERSION PFN_##NAME;
#define __FTL_DRIVER_FUNCTION_BEFORE(NAME, VERSION, FUNCTION) typedef __typeof__(&FUNCTION) PFN_##NAME##_v##VERSION;
#include "crt/driver_functions.h"
#undef __FTL_DRIVER_FUNCTION
#undef __FTL_DRIVER_FUNCTION_BEFORE
