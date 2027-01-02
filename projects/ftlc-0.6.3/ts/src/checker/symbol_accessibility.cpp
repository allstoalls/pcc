// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
void ExternalModuleContainerIndex::add(Symbol* target, Symbol* container) {
    if (auto existing = containers_by_target[target]; len(existing) == 0 || existing[len(existing) - 1] != container)
        containers_by_target.set(target, append(existing, container));
}

}
