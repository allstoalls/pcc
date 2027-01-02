// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

void check_regular_expression_flag_availability(RegularExpressionFlags flag, int pos, int size) {
    if (auto [available_from, ok] = reg_exp_flag_to_first_available_language_version.find(flag);
        ok && language_version() < available_from) {
        error_at(This_regular_expression_flag_is_only_available_when_targeting_0_or_later, pos, size,
                 Args(Strings::to_lower(script_target_string(available_from))));
    }
}
