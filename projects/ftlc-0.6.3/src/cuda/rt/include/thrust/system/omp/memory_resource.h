// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../../mr/host_memory_resource.h"

namespace thrust {
namespace system {
namespace omp {
using memory_resource = mr::new_delete_resource;
using universal_memory_resource = mr::new_delete_resource;
}
}
}
