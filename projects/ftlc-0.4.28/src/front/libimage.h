// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "front/lexer.h"

namespace Ftl {

String build_library_image();
struct LibraryLoad {
    struct Seg {
        const u8* filter = nullptr;
        const u8* filter_end = nullptr;
        u32 str_base = 0, lazy_base = 0, nstr = 0, nlazy = 0;
        u8 kind = 0;
        bool c_shared = false;
    };
    Vec<Seg> segs;
    struct Rec {
        const u8* trig = nullptr;
        const u8* uses = nullptr;
        u32 key = 0, next = 0;
        u32 ntrig = 0, nuse = 0, chunk = 0;
        bool loaded = false;
        u16 part = 0;
        u32 count() const { return nuse & 0x3fffffff; }
        bool ns() const { return nuse >> 31; }
        bool rt() const { return nuse >> 30 & 1; }
    };
    struct Gate {
        u32 nword = 0, nkey = 0;
        const u8* words = nullptr;
        const u8* keys = nullptr;
        bool open = false;
    };
    struct Part {
        usize first = 0;
        const u8* chunks = nullptr;
        const u8* hooks = nullptr;
        const u8* ent = nullptr;
        const u8* pay = nullptr;
        const u8* always = nullptr;
        u32 nrec = 0, nhook = 0, npay = 0, nalways = 0;
    };
    Vec<u8> need;
    Vec<u8> is_demand;
    Vec<u32> demand;
    Vec<u32> in_place;
    Vec<u32> in_place_marked;
    Vec<u32> work, head, conds;
    Vec<Rec> recs;
    Vec<Gate> gates;
    Vec<Part> parts;
    usize nloaded = 0, user_start = 0, strings_seen = 0;
    u32 syms_seen = 0;
    u32 nsym = 0;
};
bool load_library_image(
    const void* data, usize size, bool cxx, bool strict, const Vec<StringView>& headers, bool all_sections,
    LexResult& lx, LibraryLoad& load, bool trusted = false
);
bool library_image_may_name(const void* data, usize size, StringView name);
bool library_image_current(const void* data, usize size);
void place_library_tokens(void* load, const Token* unit, usize n, LexResult& lx);
usize demand_library(void* load, u32 sym, LexResult& lx, Vec<Pair<usize, u32>>& recs);
bool library_left_out(const void* load, u32 sym);
void library_demand_keys(void* load, Vec<u32>& out);
usize reload_library_for_pasted_names(LibraryLoad& load, LexResult& lx);
struct PluginSupportText {
    const char* name;
    const char* text;
    const PluginSupportText* next;
    static inline const PluginSupportText* first = nullptr;
    PluginSupportText(const char* n, const char* t) noexcept : name(n), text(t), next(first) { first = this; }
};
bool image_plugin_support(StringView name, StringView text, Vec<Token>& toks, Vec<String>& strs);
Vec<Pair<StringView, StringView>> prelude_sections();
bool prelude_section_wanted(StringView names, const Vec<StringView>& headers, bool all);

}
