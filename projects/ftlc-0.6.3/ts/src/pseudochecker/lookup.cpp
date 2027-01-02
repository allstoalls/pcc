// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace PseudoChecker {
PseudoChecker* new_pseudo_checker(bool strict_null_checks, bool exact_optional_property_types) {
    return create(PseudoChecker{.strict_null_checks = strict_null_checks,
                                .exact_optional_property_types = exact_optional_property_types});
}

}
