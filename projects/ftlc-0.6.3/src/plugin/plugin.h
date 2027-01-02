// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl::Plugin {

enum class Severity : u8 { Error, Warning, Note };
struct Pos {
    StringView file;
    u32 line = 0, col = 0;
    u32 loc_line = 0;
    explicit operator bool() const { return loc_line != 0; }
};
struct Message {
    Severity severity;
    u32 at;
    String text;
    u32 len = 0;
    Pos pos{};
    String fixit;
};
inline constexpr u32 at_call = ~0u;
struct Plugin;
struct Diags {
    const Plugin* plugin = nullptr;
    Vec<Message> messages;
    void error(u32 at, StringView text, u32 len = 0) { messages.push_back({Severity::Error, at, String(text), len}); }
    void warning(u32 at, StringView text) { messages.push_back({Severity::Warning, at, String(text)}); }
    void error(const Pos& p, StringView text, StringView fixit = {}, u32 fix_len = 0) {
        messages.push_back({Severity::Error, 0, String(text), fix_len, p, String(fixit)});
    }
    void warning(const Pos& p, StringView text, StringView fixit = {}) {
        messages.push_back({Severity::Warning, 0, String(text), 0, p, String(fixit)});
    }
    void note(const Pos& p, StringView text) { messages.push_back({Severity::Note, 0, String(text), 0, p, {}}); }
    bool failed() const {
        for (const Message& m : messages)
            if (m.severity == Severity::Error) return true;
        return false;
    }
};

struct Out : Diags {
    enum class Kind : u8 {
        Code,
        Source,
        String
    };
    struct Piece {
        Kind kind;
        u32 at, end;
        String text;
        Pos pos{};
    };
    Vec<Piece> pieces;
    void code(StringView text, u32 at) { pieces.push_back({Kind::Code, at, at, String(text)}); }
    void code_at(StringView text, const Pos& p) { pieces.push_back({Kind::Code, 0, 0, String(text), p}); }
    void source(u32 begin, u32 end) { pieces.push_back({Kind::Source, begin, end, {}}); }
    void string(StringView value, u32 at) { pieces.push_back({Kind::String, at, at, String(value)}); }
    String type;
    String decls;
    void declare(StringView text) { decls += text; }
};

enum class Holes : u8 { Dollar, Brace };
struct LiteralIn {
    struct Part {
        bool hole;
        u32 begin, end;
    };
    StringView tag;
    StringView text;
    StringView raw;
    [[maybe_unused]] u32 fence = 1;
    Vec<Part> parts;
    StringView part(const Part& p) const { return text.substr(p.begin, p.end - p.begin); }
};

struct Doc;
struct FileIn {
    StringView path;
    StringView bytes;
    bool lax = false;
    bool cxx = true;
    Diags* diags = nullptr;
    const Plugin* plugin = nullptr;
    void error(u32 at, StringView text, u32 len = 0) const { diags->error(at, text, len); }
    void warning(u32 at, StringView text) const { diags->warning(at, text); }
};

struct TargetType {
    enum class Kind : u8 {
        Other,
        String,
        CharArray,
        Array,
        StdArray,
        Span,
        Record
    };
    Kind kind = Kind::Other;
    i64 count = -1;
    String shown;
    Vec<StringView> fields;
    bool array_like() const { return kind == Kind::Array || kind == Kind::StdArray || kind == Kind::Span; }
    bool string_like() const { return kind == Kind::String || kind == Kind::CharArray; }
};
struct Target {
    TargetType type;
    TargetType elem;
};
struct InferOut {
    enum class Base : u8 { String, Long, ULong, Double, Bool };
    struct Field {
        String name;
        Base base;
        bool optional;
    };
    enum class Kind : u8 {
        Generic,
        String,
        Records
    };
    Kind kind = Kind::Generic;
    Vec<Field> fields;
    i64 count = 0;
};

struct Type;
struct Decl;
struct Value {
    enum class Kind : u8 { None, Int, Float, Bool, String };
    Kind kind = Kind::None;
    i64 i = 0;
    f64 f = 0;
    String s;
    const Type* type = nullptr;
    Pos pos;
};
struct Attr {
    StringView ns, name;
    Vec<Value> args;
    Pos pos;
};
struct TemplateArg {
    const Type* type = nullptr;
    Value value;
};
struct Type {
    enum class Kind : u8 {
        Void, Bool, Char, Int, Float, Enum, Pointer, Reference, Array, Function, Class, Nullptr, Other
    };
    String name;
    String qualified;
    u64 size = 0, align = 0;
    const Type* base = nullptr;
    i64 count = -1;
    Vec<const Type*> params;
    StringView template_name;
    Vec<TemplateArg> args;
    const Decl* decl = nullptr;
    Kind kind = Kind::Other;
    bool is_const = false, is_volatile = false;
    bool is_unsigned = false;
    bool is_rvalue = false;
    bool is(Kind k) const { return kind == k; }
};
struct Field {
    StringView name;
    const Type* type = nullptr;
    u64 offset = 0;
    String init;
    Pos pos;
    Vec<Attr> attrs;
    u8 bit_width = 0;
    u8 bit_offset = 0;
    bool in_union = false;
};
struct Param {
    StringView name;
    const Type* type = nullptr;
    String default_arg;
};
struct Enumerator {
    StringView name;
    i64 value = 0;
    Pos pos;
};
struct CallSite {
    const Decl* callee = nullptr;
    String name;
    Vec<const Type*> args;
    Pos pos;
};
struct Decl {
    enum class Kind : u8 { Namespace, Class, Enum, Function, Variable, Alias };
    StringView name;
    String qualified;
    Pos pos;
    Vec<Attr> attrs;
    const Decl* parent = nullptr;
    Vec<const Decl*> members;
    const Type* type = nullptr;
    Vec<Field> fields;
    Vec<const Type*> bases;
    Vec<Enumerator> enumerators;
    Vec<Param> params;
    Vec<CallSite> calls;
    Kind kind = Kind::Namespace;
    bool is_union = false, is_struct = false;
    bool is_scoped = false;
    bool is_constexpr = false, is_noexcept = false, is_static = false, is_inline = false;
    bool is_method = false, is_ctor = false, is_dtor = false, is_virtual = false, is_const_method = false;
    bool has_body = false;
    bool is_internal = false;
    const Attr* attr(StringView ns, StringView name) const {
        for (const Attr& a : attrs)
            if (a.ns == ns && a.name == name) return &a;
        return nullptr;
    }
    bool is(Kind k) const { return kind == k; }
};
struct Program {
    Vec<const Decl*> decls;
    const Decl* global = nullptr;
    Vec<const Decl*> marked(StringView ns, StringView name) const {
        Vec<const Decl*> v;
        for (const Decl* d : decls)
            if (d->attr(ns, name)) v.push_back(d);
        return v;
    }
    const Decl* find(StringView qualified) const {
        for (const Decl* d : decls)
            if (d->qualified == qualified) return d;
        return nullptr;
    }
    Vec<Unique<Decl>> decl_store;
    Vec<Unique<Type>> type_store;
};

String cxx_string(StringView s);
String json_string(StringView s);

const char* skip_cxx_token(const char* lo, const char* q, const char* e);
const char* skip_cxx_hole(const char* lo, const char* q, const char* e);
const char* skip_cxx_literal(const char* lo, const char* q, const char* e);

String source_line(const Pos& p, u32 next = 0);

struct DeriveIn {
    const Decl& decl;
    const Attr& attr;
};

inline String collect_table(StringView plugin, StringView attr) {
    return "__ftl_collect_" + String(plugin) + "_" + String(attr);
}
inline bool whole_program = true;
inline bool link_warnings = false;

struct Diag;
struct Explain;

struct Files : Diags {
    struct File {
        String path;
        String bytes;
        Pos at{};
    };
    Vec<File> files;
    void write(StringView path, StringView bytes, const Pos& at = {}) {
        files.push_back({String(path), String(bytes), at});
    }
};

struct Plugin {
    const char* name = nullptr;
    const char* support = nullptr;
    const char* literals[4] = {};
    const char* grammar = nullptr;
    const char* language = nullptr;
    Holes holes = Holes::Dollar;
    bool empty_holes = false;
    bool named_use = false;
    void (*literal)(const LiteralIn&, Out&) = nullptr;
    const char* loaders[8] = {};
    void (*load)(const FileIn&, Doc&) = nullptr;
    void (*infer)(const FileIn&, Doc&, InferOut&) = nullptr;
    void (*shape)(const FileIn&, const Target&, Doc&) = nullptr;
    const char* providers[8] = {};
    void (*provide)(const FileIn&, Out&) = nullptr;
    const char* derives[8] = {};
    void (*derive)(const DeriveIn&, Out&) = nullptr;
    void (*collect)(const Program&, StringView attr, Out&) = nullptr;
    void (*check)(const Program&, Diags&) = nullptr;
    void (*emit)(const Program&, Files&) = nullptr;
    void (*explain)(const Diag&, Explain&) = nullptr;
    const char* support_headers[8] = {};
    const char* attributes[8] = {};
    const char* collects[8] = {};
    const char* entries[8] = {};
    const char* uses[4] = {};
    const void* userdata = nullptr;
};

inline constexpr usize registry_max = 64;
inline const Plugin* registry[registry_max] = {};
inline usize registry_count = 0;
struct Registrar {
    explicit Registrar(const Plugin& p) noexcept { add(p); }
    static void add(const Plugin& p) noexcept {
        if (registry_count == registry_max) __builtin_trap();
        usize i = registry_count++;
        auto before = [](const char* a, const char* b) {
            while (*a && *a == *b) ++a, ++b;
            return u8(*a) < u8(*b);
        };
        for (; i > 0 && before(p.name, registry[i - 1]->name); --i) registry[i] = registry[i - 1];
        registry[i] = &p;
    }
};
struct List {
    const Plugin* const* b;
    usize n;
    const Plugin* const* begin() const { return b; }
    const Plugin* const* end() const { return b + n; }
    usize size() const { return n; }
    bool empty() const { return n == 0; }
    const Plugin* operator[](usize i) const { return b[i]; }
};

inline List all() { return {registry, registry_count}; }
const Plugin& template_strings();
const Plugin* find_literal(StringView tag);
bool iequal(StringView a, StringView b);
const Plugin* find_loader(StringView ext);
const Plugin* find_provider(StringView path, const char** ext = nullptr);
const Plugin* find(StringView name);
usize utf8_invalid(const u8* b, const u8* e);
void add_uses(Vec<const Plugin*>& used);
const Plugin* find_collect(StringView plugin, StringView attr, const char** entry = nullptr);
bool report(const Plugin* pl, const Vec<Message>& messages, SrcLoc fallback, const char* derive = nullptr);
Vec<const Plugin*> with_hook(const Vec<const Plugin*>& used, bool emit);
void run_checks(const Vec<const Plugin*>& checks, const Program& p);
bool set_warnings(StringView name, bool on);
bool warnings_on(const Plugin* p);
const char* warning_flag(const Plugin* p);

using DiagPos = SrcLoc;
struct Diag {
    struct Entity {
        String shown;
        String name;
        DiagPos at;
        DiagPos decl;
        DiagEntity::Kind kind;
        bool library;
    };
    Vec<Entity> entities;
    StringView message;
    DiagPos at;
    DiagKind kind;
    bool in_library;
    StringView expansion;
    StringView label;
    Vec<StringView> notes;
    const Entity* primary() const;
    const Entity* get(DiagEntity::Kind k, usize nth = 0) const;
};
struct Explain {
    const Plugin* plugin = nullptr;
    void message(DiagPos at, StringView text) { has = true, where = at, msg = String(text); }
    void note(DiagPos at, StringView text) {
        if (notes.size() < 2) notes.push_back({at, String(text)});
    }
    void note(StringView text) { note(DiagPos{}, text); }
    void fixit(DiagPos at, u32 len, StringView text, StringView help = {}) {
        has_fix = true, fix_at = at, fix_len = len, fix_text = String(text), fix_help = String(help);
        fix_suggest = false;
    }
    void suggest(DiagPos at, u32 len, StringView text, StringView help = {}) {
        fixit(at, len, text, help);
        fix_suggest = true;
    }
    bool has = false, has_fix = false, fix_suggest = false;
    DiagPos where{}, fix_at{};
    u32 fix_len = 0;
    String msg, fix_text, fix_help;
    Vec<Pair<DiagPos, String>> notes;
};
void install_explainers();

}

#define FTLC_PLUGIN_CAT2(a, b) a##b
#define FTLC_PLUGIN_CAT(a, b) FTLC_PLUGIN_CAT2(a, b)
#define FTLC_PLUGIN(...) FTLC_PLUGIN_AT(__COUNTER__, __VA_ARGS__)
#define FTLC_PLUGIN_AT(n, ...)                                                                                 \
    namespace {                                                                                                \
    const Ftl::Plugin::Plugin FTLC_PLUGIN_CAT(ftlc_plugin_, n) = Ftl::Plugin::Plugin __VA_ARGS__;              \
    const Ftl::Plugin::Registrar FTLC_PLUGIN_CAT(ftlc_registrar_, n){FTLC_PLUGIN_CAT(ftlc_plugin_, n)};        \
    }
