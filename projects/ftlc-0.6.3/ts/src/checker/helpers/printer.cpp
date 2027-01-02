// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
bool is_distributed_type_parameter(Type* t) {
    return (t->flags_ & TypeFlagsTypeParameter) && t->as_type_parameter()->is_distributed;
}

}
