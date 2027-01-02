// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/plugin.h"

namespace Ftl::Plugins::Soa {
using Ftl::Plugin::DeriveIn;
using Ftl::Plugin::Field;
using Ftl::Plugin::Out;
using Ftl::Plugin::Type;

// soa::Vector<T> is what the derive declares for T, found by argument-dependent lookup; a T without
// [[soa::layout]] gets the template below instead, whose static_assert says so.
inline constexpr const char* support = R"(namespace soa {
inline constexpr std::size_t line = 64;  // each array starts a cache line of its own
constexpr std::size_t round_up(std::size_t n) { return (n + line - 1) / line * line; }
template <class T> struct not_marked {
    static_assert(sizeof(T) == 0, "soa::Vector<T> needs a struct marked [[soa::layout]]");
};
template <class T> not_marked<T> soa_vector(T*);
template <class T> using Vector = decltype(soa_vector(static_cast<T*>(nullptr)));
}
)";

// The members of soa::Vector<T>: a field of one of these names would hide one.
constexpr StringView members[] = {"size", "capacity", "empty", "clear", "reserve", "resize", "push_back",
                                  "pop_back", "swap_remove", "swap", "begin", "end", "Ref", "Iter"};

// A message about a field that cannot have an array of its own, or "".
String unfit(const Field& f) {
    using K = Type::Kind;
    String name(f.name);
    for (StringView m : members)
        if (f.name == m) return "a field cannot be named '" + name + "': soa::Vector has a member of that name";
    if (f.name.starts_with("soa_")) return "a field name cannot start with 'soa_': the plugin's own members do";
    if (f.bit_width) return "bit-field '" + name + "' cannot have an array of its own";
    if (f.in_union) return "field '" + name + "' is in a union: its bytes are shared with others";
    if (f.type->is(K::Reference)) return "field '" + name + "' is a reference: store a pointer or an index";
    if (f.type->is(K::Array)) return "field '" + name + "' is a C array: use std::array<" + f.type->base->name + ", " +
                                     std::to_string(f.type->count) + "> (it can be assigned)";
    if (f.type->is_const) return "field '" + name + "' is const: soa::Vector assigns to its fields";
    if (f.type->align > 64) return "field '" + name + "' is aligned to more than the cache line its array starts on";
    return "";
}

// For each field: text with `@` for the field's name and `#` for its type, joined.
String each(const Vec<Field>& fields, StringView type, StringView text) {
    String s;
    for (const Field& f : fields)
        for (char c : text)
            s += c == '@'   ? String(f.name)
                 : c == '#' ? "decltype(" + String(type) + "::" + String(f.name) + ")"
                            : String(1, c);
    return s;
}

void derive(const DeriveIn& in, Out& out) {
    const Ftl::Plugin::Decl& d = in.decl;
    if (!d.is(Ftl::Plugin::Decl::Kind::Class) || d.is_union)
        return out.error(in.attr.pos, "[[soa::layout]] goes on a struct");
    if (!d.bases.empty()) return out.error(d.pos, "[[soa::layout]] needs a struct without base classes");
    if (d.fields.empty()) return out.error(d.pos, "'" + d.qualified + "' has no fields to store");
    for (const Field& f : d.fields)
        if (String why = unfit(f); !why.empty()) return out.error(f.pos, why);
    // Each field is copied as bytes into arrays that the vector allocates: say so at the field that cannot be.
    for (const Field& f : d.fields)
        out.code_at(each({f}, d.qualified, "static_assert(std::is_trivially_copyable_v<#>, \"field '@' is not "
                                           "trivially copyable: soa::Vector copies its fields as bytes\");"),
                    f.pos);
    const String& T = d.qualified;
    String V = "soa_vector_";
    for (char c : T) V += c == ':' ? '_' : c;
    const Vec<Field>& fs = d.fields;
    String c = "class " + V + " {\n"
               "    std::size_t soa_n = 0, soa_cap = 0;\n"
               "    void* soa_mem = nullptr;\n"
               "    struct {\n" + each(fs, T, "        # *@ = nullptr;\n") + "    } soa_p;\n" +
               "    void soa_free() { if (soa_mem) ::operator delete(soa_mem, std::align_val_t(::soa::line)); }\n"
               "public:\n"
               // A row: a reference to each field, read and written as a T.
               "    struct Ref {\n" +
               each(fs, T, "        #& @;\n") +
               "        operator " + T + "() const {\n"
               "            " + T + " soa_v{};\n" +
               each(fs, T, "            soa_v.@ = @;\n") +
               "            return soa_v;\n"
               "        }\n"
               "        Ref& operator=(const " + T + "& soa_v) { " + each(fs, T, "@ = soa_v.@; ") + "return *this; }\n"
               "        Ref& operator=(const Ref& o) { return *this = static_cast<" + T + ">(o); }\n"
               "    };\n"
               "    template <class S, class R> struct Iter {\n"
               "        S* soa_s;\n"
               "        std::size_t soa_i;\n"
               "        R operator*() const { return (*soa_s)[soa_i]; }\n"
               "        Iter& operator++() { return ++soa_i, *this; }\n"
               "        bool operator==(const Iter& o) const { return soa_i == o.soa_i; }\n"
               "    };\n"
               "    " + V + "() = default;\n"
               "    " + V + "(const " + V + "& o) { *this = o; }\n"
               "    " + V + "(" + V + "&& o) noexcept { swap(o); }\n"
               "    ~" + V + "() { soa_free(); }\n"
               "    " + V + "& operator=(const " + V + "& o) {\n"
               "        if (this == &o) return *this;\n"
               "        soa_n = 0;\n"
               "        reserve(o.soa_n);\n"
               "        soa_n = o.soa_n;\n"
               "        if (soa_n) {\n" +
               each(fs, T, "            std::memcpy(static_cast<void*>(soa_p.@), o.soa_p.@, soa_n * sizeof(#));\n") +
               "        }\n"
               "        return *this;\n"
               "    }\n"
               "    " + V + "& operator=(" + V + "&& o) noexcept { return swap(o), *this; }\n"
               "    void swap(" + V + "& o) noexcept {\n"
               "        std::swap(soa_n, o.soa_n), std::swap(soa_cap, o.soa_cap);\n"
               "        std::swap(soa_mem, o.soa_mem), std::swap(soa_p, o.soa_p);\n"
               "    }\n"
               // One allocation, each array on cache lines of its own.
               "    void reserve(std::size_t cap) {\n"
               "        if (cap <= soa_cap) return;\n"
               "        std::size_t bytes = 0;\n" +
               each(fs, T, "        bytes += ::soa::round_up(cap * sizeof(#));\n") +
               "        void* mem = ::operator new(bytes, std::align_val_t(::soa::line));\n"
               "        auto* p = static_cast<unsigned char*>(mem);\n" +
               each(fs, T, "        if (soa_n) std::memcpy(static_cast<void*>(p), soa_p.@, soa_n * sizeof(#));\n"
                           "        soa_p.@ = reinterpret_cast<#*>(p), p += ::soa::round_up(cap * sizeof(#));\n") +
               "        soa_free();\n"
               "        soa_mem = mem, soa_cap = cap;\n"
               "    }\n"
               "    std::size_t size() const { return soa_n; }\n"
               "    std::size_t capacity() const { return soa_cap; }\n"
               "    bool empty() const { return soa_n == 0; }\n"
               "    void clear() { soa_n = 0; }\n" +
               each(fs, T, "    std::span<#> @() { return {soa_p.@, soa_n}; }\n"
                           "    std::span<const #> @() const { return {soa_p.@, soa_n}; }\n") +
               "    Ref operator[](std::size_t i) { return {" + each(fs, T, "soa_p.@[i], ") + "}; }\n"
               "    " + T + " operator[](std::size_t i) const {\n"
               "        " + T + " soa_v{};\n" +
               each(fs, T, "        soa_v.@ = soa_p.@[i];\n") +
               "        return soa_v;\n"
               "    }\n"
               "    void push_back(const " + T + "& soa_v) {\n"
               "        if (soa_n == soa_cap) reserve(soa_cap ? soa_cap * 2 : 16);\n" +
               each(fs, T, "        soa_p.@[soa_n] = soa_v.@;\n") +
               "        ++soa_n;\n"
               "    }\n"
               "    void pop_back() { --soa_n; }\n"
               "    void resize(std::size_t n) {\n"
               "        reserve(n);\n"
               "        for (const " + T + " soa_v{}; soa_n < n; ++soa_n) {\n" +
               each(fs, T, "            soa_p.@[soa_n] = soa_v.@;\n") +
               "        }\n"
               "        soa_n = n;\n"
               "    }\n"
               // Removes row i in constant time: the last row takes its place.
               "    void swap_remove(std::size_t i) {\n"
               "        --soa_n;\n" +
               each(fs, T, "        soa_p.@[i] = soa_p.@[soa_n];\n") +
               "    }\n"
               "    Iter<" + V + ", Ref> begin() { return {this, 0}; }\n"
               "    Iter<" + V + ", Ref> end() { return {this, soa_n}; }\n"
               "    Iter<const " + V + ", " + T + "> begin() const { return {this, 0}; }\n"
               "    Iter<const " + V + ", " + T + "> end() const { return {this, soa_n}; }\n"
               "};\n" +
               V + " soa_vector(" + T + "*);\n";
    out.code(c, 0);
}

}

FTLC_PLUGIN({.name = "soa", .support = Ftl::Plugins::Soa::support, .named_use = true, .derives = {"layout"},
             .derive = Ftl::Plugins::Soa::derive,
             .support_headers = {"cstring", "new", "span", "type_traits", "utility"}});
