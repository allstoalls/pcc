// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/plugin.h"

//@names-reported (the library image's name filter: names it reports or compares, never looks up)
namespace Ftl::ExplainStd {
using Ftl::Plugin::Diag;
using Ftl::Plugin::Explain;
using Entity = Diag::Entity;

String owner(StringView name) {
    usize k = name.rfind("::");
    return String(k == StringView::npos || k == 0 ? name : name.substr(0, k));
}
bool one_of(StringView s, InitList<StringView> v) {
    for (StringView x : v)
        if (s == x) return true;
    return false;
}
String q(StringView s) { return "'" + String(s) + "'"; }
String spelled(const Entity* t) {
    StringView s = t->shown;
    while (s.starts_with("const ") || s.starts_with("volatile ")) s.remove_prefix(s.find(' ') + 1);
    return String(s);
}

bool comparison(const Diag& d, Explain& e) {
    const Entity* entry = d.get(DiagEntity::Entry);
    const Entity* t = d.get(DiagEntity::Type);
    const Entity* u = d.get(DiagEntity::Type, 1);
    const Entity* op = d.get(DiagEntity::Name);
    if (!entry || !t || !op || t->library) return false;
    if (u && u->name != t->name) return false;
    bool lt = one_of(op->name, {"operator<", "operator>", "operator<=", "operator>="});
    bool eq = one_of(op->name, {"operator==", "operator!="});
    if (!lt && !eq) return false;
    String type = t->name, who = owner(entry->name), full = spelled(t);
    String def = lt ? "auto operator<=>(const " + type + "&) const = default;"
                    : "bool operator==(const " + type + "&) const = default;";
    bool ordered = one_of(who, {"std::map", "std::set", "std::multimap", "std::multiset"});
    if (ordered && lt) {
        e.message(d.at, who + " orders its keys with '<', and no 'operator<' compares two " + q(full) + " keys");
        e.note(t->decl, "add " + q(def) + " to " + q(type));
        e.note("or give the container a comparator: " + who + "<" + full + (who.ends_with("map") ? ", V" : "")
               + ", Compare>");
        return true;
    }
    bool is_class = entry->name.find("::", 5) != StringView::npos && !entry->name.starts_with("std::ranges::");
    String what = is_class ? who : entry->name;
    e.message(d.at, what + " compares " + q(full) + " values with " + q(op->name.substr(8)) + ", and no "
                        + q(op->name) + " compares two " + q(full) + " values");
    e.note(t->decl, "add " + q(def) + " to " + q(type));
    if (lt && !is_class) e.note("or pass a comparison function: " + what + "(..., [](const " + full + "& a, const "
                                + full + "& b) { return ...; })");
    return true;
}

bool hash(const Diag& d, Explain& e) {
    const Entity* entry = d.get(DiagEntity::Entry);
    const Entity* c = d.get(DiagEntity::Candidate);
    const Entity* t = d.get(DiagEntity::Type);
    const Entity* m = d.get(DiagEntity::Name);
    if (!t) return false;
    String type, base;
    bool nomember = t->name == "std::hash"
                    && (d.kind == DiagKind::DeletedFunction
                        || (d.kind == DiagKind::NoSuchMember && m && m->name == "operator()"));
    if (nomember) {
        StringView s = t->shown;
        usize lt = s.find('<'), gt = s.rfind('>');
        if (lt == StringView::npos || gt == StringView::npos || gt <= lt + 1) return false;
        type = String(s.substr(lt + 1, gt - lt - 1));
        base = type.substr(0, type.find('<'));
    } else {
        if (d.kind != DiagKind::NoMatchingCall || !entry || !c || c->name.find("__ftl_hash") == String::npos)
            return false;
        type = spelled(t);
        base = t->name;
    }
    String who = entry ? owner(entry->name) : String("std::hash");
    if (!who.starts_with("std::unordered_")) who = "std::hash";
    e.message(d.at, (who == "std::hash" ? String("std::hash") : who + " hashes its keys with std::hash, which")
                        + " has no specialization for " + q(type));
    String spec = "specialize it: 'template <> struct std::hash<" + type + "> { std::size_t operator()(const " + type
        + "& k) const noexcept { ... } };'";
    if (nomember ? type.starts_with("std::") : t->library) {
    } else if (nomember) e.note(spec);
    else e.note(t->decl, spec);
    if (who != "std::hash") {
        usize colon = base.rfind(':');
        String hasher = base.substr(colon == String::npos ? 0 : colon + 1) + "Hash";
        e.note("or pass a hash function object: " + who + "<" + type + (who.ends_with("map") ? ", V" : "") + ", "
               + hasher + ">");
    }
    return true;
}

bool print(const Diag& d, Explain& e) {
    const Entity* os = d.get(DiagEntity::Type, 0);
    const Entity* t = d.get(DiagEntity::Type, 1);
    const Entity* op = d.get(DiagEntity::Name);
    if (d.kind != DiagKind::InvalidOperands || !os || !t || (op && !op->name.ends_with("<<"))) return false;
    if (os->name.find("ostream") == String::npos) return false;
    if (one_of(t->name, {"std::vector", "std::list", "std::deque", "std::array", "std::set", "std::map",
                         "std::unordered_map", "std::unordered_set", "std::multiset", "std::multimap",
                         "std::unordered_multimap", "std::unordered_multiset", "std::forward_list", "std::span"})) {
        e.message(d.at, q(t->shown) + " cannot be printed with '<<': the standard library has no operator<< for "
                            "containers");
        e.note("print the elements in a loop, or format the whole range: 'std::println(\"{}\", x)' (<print>)");
        return true;
    }
    if (t->library) return false;
    e.message(d.at, q(t->shown) + " cannot be printed with '<<': it has no operator<<");
    e.note(t->decl, "declare one: 'std::ostream& operator<<(std::ostream& os, const " + spelled(t)
                        + "& x) { return os << ...; }'");
    return true;
}

bool move_only(const Diag& d, Explain& e) {
    const Entity* t = d.get(DiagEntity::Type);
    if (d.kind != DiagKind::DeletedFunction || !t || d.message.find("copy") == StringView::npos) return false;
    if (!one_of(t->name, {"std::unique_ptr", "std::thread", "std::jthread", "std::unique_lock", "std::promise",
                          "std::future", "std::packaged_task", "std::ifstream", "std::ofstream", "std::fstream",
                          "std::stringstream", "std::ostringstream", "std::istringstream", "std::move_only_function"}))
        return false;
    String why = t->name == "std::unique_ptr" ? "it owns its object alone" : "it owns a resource alone";
    const Entity* v = d.get(DiagEntity::Var);
    e.message(d.at, q(t->shown) + " cannot be copied, only moved: " + why);
    StringView ln;
    if (v && v->at.line && v->at.col && diag_source_line(v->at.line, &ln) && v->at.col <= ln.size()
        && ln.substr(v->at.col - 1, v->name.size()) == v->name) {
        String moved = "std::move(" + v->name + ")";
        e.note(v->decl, q(v->name) + " is declared here; after the move it is empty");
        e.suggest(v->at, u32(v->name.size()), moved, "move it: " + q(moved));
    } else {
        e.note("move it with std::move(...), or share it (std::shared_ptr) if several owners need it");
    }
    return true;
}

bool member(const Diag& d, Explain& e) {
    const Entity* t = d.get(DiagEntity::Type);
    const Entity* m = d.get(DiagEntity::Name);
    if (d.kind != DiagKind::NoSuchMember || !t || !m || !m->at.line) return false;
    struct Alias {
        const char *name, *std, *why;
    };
    bool seq = one_of(t->name, {"std::vector", "std::deque", "std::list", "std::basic_string", "std::string"});
    bool assoc = one_of(t->name, {"std::set", "std::map", "std::unordered_map", "std::unordered_set",
                                  "std::multiset", "std::multimap", "std::unordered_multimap",
                                  "std::unordered_multiset"});
    if (!seq && !assoc) return false;
    static const Alias seq_aliases[] = {
        {"push", "push_back", "appends one element"},
        {"append", "push_back", "appends one element"},
        {"add", "push_back", "appends one element"},
        {"length", "size", "is the element count"},
        {"len", "size", "is the element count"},
        {"count", "size", "is the element count"},
        {"pop", "pop_back", "removes the last element (it returns nothing: read back() first)"},
        {"remove", "erase", "removes elements by position"},
        {"isEmpty", "empty", "tells whether it has no elements"},
        {"is_empty", "empty", "tells whether it has no elements"},
        {"last", "back", "is the last element"},
        {"first", "front", "is the first element"},
        {"get", "at", "is the bounds-checked element access"},
    };
    static const Alias assoc_aliases[] = {
        {"add", "emplace", "adds an element unless its key is already there"},
        {"put", "insert_or_assign", "sets a key's value"},
        {"push", "emplace", "adds an element unless its key is already there"},
        {"has", "contains", "tests for a key"},
        {"containsKey", "contains", "tests for a key"},
        {"remove", "erase", "removes by key"},
        {"length", "size", "is the element count"},
        {"len", "size", "is the element count"},
        {"get", "find", "looks up a key (at() throws when it is missing)"},
        {"isEmpty", "empty", "tells whether it has no elements"},
    };
    StringView string_like = t->name == "std::string" || t->name == "std::basic_string" ? "std::string" : "";
    const Alias* list = seq ? seq_aliases : assoc_aliases;
    usize n = seq ? std::size(seq_aliases) : std::size(assoc_aliases);
    for (usize i = 0; i < n; ++i) {
        const Alias& a = list[i];
        if (m->name != a.name) continue;
        if (!string_like.empty() && StringView(a.name) == "append") return false;
        if (t->name == "std::list" && StringView(a.std) == "at") return false;
        StringView ln;
        if (StringView(a.std) == "size" && m->at.col && diag_source_line(m->at.line, &ln)
            && m->at.col + m->name.size() < ln.size() && !ln.substr(m->at.col - 1 + m->name.size()).starts_with("()"))
            return false;
        String who = string_like.empty() ? t->name : String(string_like);
        bool put = StringView(a.name) == "put", set_put = put && !who.ends_with("map"), multi_put = put && who.ends_with("multimap");
        StringView fix = set_put ? "insert" : multi_put ? "emplace" : a.std, why = set_put || multi_put ? "adds an element" : a.why;
        e.message(m->at, "no member named " + q(m->name) + " in " + q(t->shown) + "; did you mean " + q(fix) + "?");
        bool count = why == "is the element count";
        e.note(who + "::" + String(fix) + " " + String(count && !string_like.empty() ? "is the length in chars" : why));
        bool same_meaning = fix != "pop_back" && fix != "erase" && fix != "find";
        if (same_meaning) e.fixit(m->at, u32(m->name.size()), fix, "use " + q(fix));
        else e.suggest(m->at, u32(m->name.size()), fix, "use " + q(fix));
        return true;
    }
    return false;
}

bool const_element(const Diag& d, Explain& e) {
    const Entity* fn = d.get(DiagEntity::Func);
    const Entity* entry = d.get(DiagEntity::Entry);
    const Entity* src = d.get(DiagEntity::Source);
    const Entity* elem = d.get(DiagEntity::Type);
    if (d.kind != DiagKind::FailedConversion || !fn || (!entry && !src) || !elem) return false;
    if (d.message.find("on a const '") == StringView::npos) return false;
    String from = entry ? owner(entry->name) : src->name;
    if (!from.starts_with("std::")) return false;
    usize scope = fn->name.rfind("::");
    String method = fn->name.substr(scope == String::npos ? 0 : scope + 2);
    String type = elem->name;
    e.message(d.at, "the element is const (it is read through a const " + from + "), and " + q(method)
                        + " is not a const member function of " + q(type));
    e.note(fn->decl, "declare " + q(method) + " const if it does not modify the " + type);
    e.note("or take the " + from + " by non-const reference to modify its elements");
    return true;
}

void explain(const Diag& d, Explain& e) {
    if (const_element(d, e)) return;
    if (comparison(d, e) || hash(d, e) || print(d, e) || move_only(d, e) || member(d, e)) return;
}

}
//@end
