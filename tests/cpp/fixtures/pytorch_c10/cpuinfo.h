// Stands in for cpuinfo, a package that c10 links. It reports that it cannot
// tell, and c10 then asks the C++ library for the number of threads.
#pragma once
#include <cstdint>
static inline bool cpuinfo_initialize() { return false; }
static inline std::uint32_t cpuinfo_get_cores_count() { return 0; }
static inline std::uint32_t cpuinfo_get_processors_count() { return 0; }
