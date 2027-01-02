// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "new.h"

namespace thrust {
using host_memory_resource = mr::new_delete_resource;
}
