// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl {

bool att_register(StringView name, int& num, int& cls);
String att_register_name(int num, int size);
struct AsmSymRef {
    String name;
    i64 addend;
    u32 at;
    u32 line;
    char kind;
};
String assemble_att(StringView text, String& out, Vec<AsmSymRef>* ext = nullptr,
                    Vec<Pair<String, usize>>* labels = nullptr, usize* align = nullptr, usize* failed_line = nullptr);
Vec<StringView> asm_split(StringView s, char c);
bool asm_number(StringView s, i64& v);
String asm_expand(StringView text, String& out, usize* err_line = nullptr);
int asm_data_width(StringView directive);
StringView asm_trim(StringView s);

}
