// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "plugin/plugin.h"

namespace Ftl::Plugin {

static void check_registry() {
    static Atomic<bool> done = false;
    if (done.exchange(true)) return;
    List v = all();
    for (const Plugin* p : v)
        if (StringView(p->name) == "std" || StringView(p->name) == "ftlc")
            fatal("plugin name '{}' is reserved", p->name);
    for (const Plugin* p : v)
        for (const char* t : p->literals)
            if (t && !*t) fatal("plugin '{}' claims the untagged literal kind (template strings are the language's)", p->name);
    for (const Plugin* p : v)
        for (const char* d : p->uses)
            if (d && !find(d)) fatal("plugin '{}' uses an unknown plugin '{}'", p->name, d);
    for (usize i = 0; i < v.size(); ++i)
        for (usize j = i + 1; j < v.size(); ++j) {
            if (StringView(v[i]->name) == v[j]->name) fatal("plugin '{}' is registered twice", v[i]->name);
            for (const char* a : v[i]->literals)
                for (const char* b : v[j]->literals)
                    if (a && b && StringView(a) == b)
                        fatal("plugins '{}' and '{}' both provide the literal kind '{}'", v[i]->name, v[j]->name, a);
            for (const char* a : v[i]->loaders)
                for (const char* b : v[j]->loaders)
                    if (a && b && iequal(a, b))
                        fatal("plugins '{}' and '{}' both load '{}'", v[i]->name, v[j]->name, a);
            for (const char* a : v[i]->providers)
                for (const char* b : v[j]->providers)
                    if (a && b && iequal(a, b))
                        fatal("plugins '{}' and '{}' both provide '{}'", v[i]->name, v[j]->name, a);
        }
}

usize utf8_invalid(const u8* b, const u8* e) {
    const u8* p = b;
    while (p < e) {
#if defined(__x86_64__)
        while (e - p >= 8) {
            u64 w;
            std::memcpy(&w, p, 8);
            if (w & 0x8080808080808080ULL) break;
            p += 8;
        }
        if (p >= e) break;
#endif
        u8 c = *p;
        if (c < 0x80) {
            ++p;
            continue;
        }
        int n;
        u32 cp;
        if (c >= 0xC2 && c <= 0xDF) n = 1, cp = c & 0x1F;
        else if (c >= 0xE0 && c <= 0xEF) n = 2, cp = c & 0x0F;
        else if (c >= 0xF0 && c <= 0xF4) n = 3, cp = c & 0x07;
        else return usize(p - b);
        if (e - p <= n) return usize(p - b);
        for (int k = 1; k <= n; ++k) {
            if ((p[k] & 0xC0) != 0x80) return usize(p - b);
            cp = (cp << 6) | (p[k] & 0x3F);
        }
        if ((n == 2 && (cp < 0x800 || (cp >= 0xD800 && cp <= 0xDFFF))) || (n == 3 && (cp < 0x10000 || cp > 0x10FFFF)))
            return usize(p - b);
        p += n + 1;
    }
    return usize(e - b);
}

String cxx_string(StringView s) {
    const u8* ub = reinterpret_cast<const u8*>(s.data());
    bool utf8 = utf8_invalid(ub, ub + s.size()) == s.size();
    String r;
    r.reserve(s.size() + 2);
    r += '"';
    for (usize i = 0; i < s.size(); ++i) {
        u8 c = u8(s[i]);
        if (c == '"' || c == '\\') r += '\\', r += char(c);
        else if (c == '\n') r += "\\n";
        else if (c == '\t') r += "\\t";
        else if (c == '\r') r += "\\r";
        else if (c == '?' && i + 1 < s.size() && s[i + 1] == '?') r += "?\\";
        else if (c < 0x20 || c == 0x7F || (c >= 0x80 && !utf8)) {
            r += '\\';
            r += char('0' + (c >> 6));
            r += char('0' + ((c >> 3) & 7));
            r += char('0' + (c & 7));
        } else r += char(c);
    }
    r += '"';
    return r;
}

String json_string(StringView s) {
    String r;
    json_str(r, s);
    return r;
}

const Plugin* find(StringView name) {
    check_registry();
    for (const Plugin* p : all())
        if (name == p->name) return p;
    return nullptr;
}

void add_uses(Vec<const Plugin*>& used) {
    bool any = false;
    for (const Plugin* p : used) any |= p->uses[0] != nullptr;
    if (!any) return;
    Vec<const Plugin*> out, open;
    auto add = [&](auto& self, const Plugin* p) -> void {
        if (!p || contains(out, p) || contains(open, p))
            return;
        open.push_back(p);
        for (const char* d : p->uses)
            if (d) self(self, find(d));
        open.pop_back();
        out.push_back(p);
    };
    for (const Plugin* p : used) add(add, p);
    used = std::move(out);
}

const Plugin* find_literal(StringView tag) {
    check_registry();
    for (const Plugin* p : all())
        for (const char* t : p->literals)
            if (t && tag == t) return p;
    return nullptr;
}

bool iequal(StringView a, StringView b) {
    auto lower = [](char c) { return c >= 'A' && c <= 'Z' ? char(c | 0x20) : c; };
    if (a.size() != b.size()) return false;
    for (usize i = 0; i < a.size(); ++i)
        if (lower(a[i]) != lower(b[i])) return false;
    return true;
}

const Plugin* find_loader(StringView ext) {
    check_registry();
    for (const Plugin* p : all())
        for (const char* e : p->loaders)
            if (e && iequal(e, ext)) return p;
    return nullptr;
}

const Plugin* find_provider(StringView path, const char** ext) {
    check_registry();
    const Plugin* best = nullptr;
    usize best_len = 0;
    for (const Plugin* p : all())
        for (const char* e : p->providers) {
            if (!e) continue;
            StringView s = e;
            if (s.size() <= best_len || s.size() >= path.size()) continue;
            if (iequal(s, path.substr(path.size() - s.size())))
                best = p, best_len = s.size(), ext ? void(*ext = e) : void();
        }
    return best;
}

namespace {
struct WarnState {
    Vec<String> flags;
    Vec<u8> off;
};
WarnState& warn_state() {
    static WarnState w = [] {
        WarnState s;
        for (const Plugin* p : all()) s.flags.push_back("plugin-" + String(p->name));
        s.off.assign(s.flags.size(), 0);
        return s;
    }();
    return w;
}
usize index_of(const Plugin* p) {
    List v = all();
    return usize(std::find(v.begin(), v.end(), p) - v.begin());
}
}

bool set_warnings(StringView name, bool on) {
    const Plugin* p = find(name);
    if (!p) return false;
    warn_state().off[index_of(p)] = on ? 0 : 1;
    return true;
}

bool warnings_on(const Plugin* p) {
    if (p == &template_strings()) return warn_on(Warn::TemplateString);
    usize i = index_of(p);
    return i < warn_state().off.size() && !warn_state().off[i];
}

const char* warning_flag(const Plugin* p) {
    if (p == &template_strings()) return "template-string";
    usize i = index_of(p);
    return i < warn_state().flags.size() ? warn_state().flags[i].c_str() : nullptr;
}

const Plugin* find_collect(StringView plugin, StringView attr, const char** entry) {
    const Plugin* p = find(plugin);
    if (!p || !p->collect) return nullptr;
    for (usize i = 0; i < std::size(p->collects) && p->collects[i]; ++i)
        if (attr == p->collects[i]) {
            if (entry) *entry = p->entries[i];
            return p;
        }
    return nullptr;
}

}
