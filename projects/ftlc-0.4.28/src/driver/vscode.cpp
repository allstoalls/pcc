// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <cerrno>
#include <sys/stat.h>

#include "plugin/plugin.h"
#include "support/common.h"

namespace Ftl::Vscode {

[[gnu::noinline]] inline String cat(InitList<StringView> parts) {
    String s;
    for (StringView p : parts) s += p;
    return s;
}

struct Writer {
    String out;
    usize indent;
    usize depth = 0;
    bool first = true;
    bool keyed = false;
    explicit Writer(usize n) : indent(n) {}
    void quote(StringView s) { out += Plugin::json_string(s); }
    [[gnu::noinline]] void next() {
        if (keyed) return void(keyed = false);
        if (depth) out += first ? "\n" : ",\n", out.append(indent * depth, ' ');
        first = false;
    }
    [[gnu::noinline]] Writer& key(StringView k) { return next(), quote(k), out += ": ", keyed = true, *this; }
    [[gnu::noinline]] Writer& str(StringView s) { return next(), quote(s), *this; }
    [[gnu::noinline]] Writer& open(char c) { return next(), out += c, ++depth, first = true, *this; }
    [[gnu::noinline]] Writer& close(char c) {
        --depth;
        if (!first) out += '\n', out.append(indent * depth, ' ');
        return out += c, first = false, *this;
    }
    [[gnu::noinline]] Writer& kv(StringView k, StringView v) { return key(k).str(v); }
    [[gnu::noinline]] Writer& named(StringView k, StringView scope) {
        return key(k).open('{').kv("name", scope).close('}');
    }
    [[gnu::noinline]] Writer& include(StringView what) { return open('{').kv("include", what).close('}'); }
    String done() const { return out + "\n"; }
};

constexpr int fences[4] = {1, 4, 3, 2};

[[gnu::noinline]] inline void literal_rule(
    Writer& w, StringView prefix, bool tagged, int n, StringView style, const char* grammar, StringView name
) {
    char digit[2] = {char('0' + n), 0};
    String ticks = n == 1 ? String("`") : cat({"`{", digit, "}"});
    w.open('{').kv("begin", cat({prefix, "(", ticks, ")(?!`)"}));
    w.key("beginCaptures").open('{');
    if (tagged) w.named("1", "entity.name.function.macro.ftlc.tag");
    w.named(tagged ? "2" : "1", "punctuation.definition.string.begin.ftlc").close('}');
    w.kv("end", n == 1 ? String("(?:^[ \\t]*)?`") : cat({"(?:^[ \\t]*)?(?<!`)", ticks, "(?!`)"}));
    w.key("endCaptures").open('{').named("0", "punctuation.definition.string.end.ftlc").close('}');
    String holes = n == 1 ? cat({"meta.ftlc.", style, "-holes"}) : cat({"meta.ftlc.fence", digit, "-holes"});
    if (grammar) w.kv("contentName", cat({"meta.embedded.block.ftlc.", name, " meta.ftlc.foreign ", holes}));
    else w.kv("name", "string.quoted.other.template.ftlc").kv("contentName", holes);
    if (n == 1 || grammar) {
        w.key("patterns").open('[');
        if (n == 1) w.include("#escape");
        if (grammar) w.include(grammar);
        w.close(']');
    }
    w.close('}');
}

inline bool emitted(const Plugin::Plugin& p) {
    bool tagged = false;
    for (const char* t : p.literals) tagged |= t != nullptr;
    return tagged && (p.grammar || p.holes == Plugin::Holes::Brace);
}

[[gnu::noinline]] inline String literals_grammar() {
    Writer w(1);
    w.open('{').kv("scopeName", "ftlc.literals.injection");
    w.kv("injectionSelector", "L:source.cpp -comment -string -meta.ftlc.foreign");
    w.key("patterns").open('[').include("#literals").close(']');
    w.key("repository").open('{').key("literals").open('{').key("patterns").open('[');
    w.open('{').kv("match", "(\\s*)\\b(__load_lax|__load|__import_type|__import|__collect|__has_ftlc_plugin)\\b");
    w.key("captures").open('{').named("2", "support.function.builtin.ftlc").close('}').close('}');
    for (const Plugin::Plugin* p : Plugin::all()) {
        if (!emitted(*p)) continue;
        String tags;
        for (const char* t : p->literals)
            if (t) tags += cat({tags.empty() ? "" : "|", t});
        StringView style = p->holes == Plugin::Holes::Brace ? "brace" : "dollar";
        for (int n : fences) literal_rule(w, cat({"\\b(", tags, ")"}), true, n, style, p->grammar, p->name);
    }
    for (int n : fences) literal_rule(w, "\\b([A-Za-z_]\\w*)", true, n, "dollar", nullptr, "");
    for (int n : fences) literal_rule(w, "(?<![\\w$])", false, n, "dollar", nullptr, "");
    w.close(']').close('}');
    w.key("escape").open('{').kv("match", "\\\\[\\\\`]").kv("name", "constant.character.escape.ftlc").close('}');
    return w.close('}').close('}').done();
}

[[gnu::noinline]] inline String holes_grammar(StringView style, StringView opener) {
    Writer w(1);
    w.open('{').kv("scopeName", cat({"ftlc.holes.", style, ".injection"}));
    w.kv("injectionSelector", cat({"L:meta.ftlc.", style, "-holes"}));
    w.key("patterns").open('[').include("#hole").close(']');
    w.key("repository").open('{').key("hole").open('{').kv("begin", opener).kv("end", "\\}");
    w.key("beginCaptures").open('{').named("0", "punctuation.definition.template-expression.begin.ftlc").close('}');
    w.key("endCaptures").open('{').named("0", "punctuation.definition.template-expression.end.ftlc").close('}');
    w.kv("name", "meta.template.expression.ftlc meta.embedded.line.ftlc.hole").kv("contentName", "source.cpp");
    w.key("patterns").open('[').include("ftlc.literals.injection#literals").include("#braces").include("source.cpp");
    w.close(']').close('}');
    w.key("braces").open('{').kv("begin", "\\{").kv("end", "\\}");
    w.key("patterns").open('[').include("#braces").include("source.cpp").close(']').close('}');
    return w.close('}').close('}').done();
}

[[gnu::noinline]] inline String escapes_grammar() {
    Writer w(1);
    w.open('{').kv("scopeName", "ftlc.escapes.brace.injection");
    w.kv("injectionSelector", "L:meta.ftlc.brace-holes -meta.embedded.line.ftlc.hole");
    w.key("patterns").open('[').open('{').kv("match", "\\{\\{|\\}\\}").kv("name", "constant.character.escape.ftlc");
    return w.close('}').close(']').close('}').done();
}

[[gnu::noinline]] inline String package_json() {
    Writer w(2);
    w.open('{').kv("name", "ftlc-plugins-syntax").kv("displayName", "FTLC tagged literals").kv("version", "0.1.0");
    w.kv("publisher", "ftlc");
    w.kv(
        "description",
        "Highlights FTLC template strings and tagged literals (sql`...`, re`...`) "
        "in C++ using VS Code's own grammars."
    );
    w.key("engines").open('{').kv("vscode", "^1.80.0").close('}');
    w.key("categories").open('[').str("Programming Languages").close(']');
    w.key("contributes").open('{').key("grammars").open('[');
    for (StringView s :
         {"literals", "holes.dollar", "holes.brace", "escapes.brace", "holes.fence4", "holes.fence3",
          "holes.fence2"}) {
        String file(s);
        for (char& c : file) c = c == '.' ? '-' : c;
        w.open('{').kv("scopeName", cat({"ftlc.", s, ".injection"}));
        w.kv("path", cat({"./syntaxes/ftlc-", file, ".tmLanguage.json"}));
        w.key("injectTo").open('[').str("source.cpp").close(']');
        if (s == "literals") {
            w.key("embeddedLanguages").open('{');
            for (const Plugin::Plugin* p : Plugin::all())
                if (emitted(*p) && p->language) w.kv(cat({"meta.embedded.block.ftlc.", p->name}), p->language);
            w.kv("meta.embedded.line.ftlc.hole", "cpp").close('}');
        }
        w.close('}');
    }
    return w.close(']').close('}').close('}').done();
}

inline void make_dir(const String& d) {
    for (usize i = 1; i <= d.size(); ++i) {
        if (i < d.size() && d[i] != '/') continue;
        String part = d.substr(0, i);
        if (::mkdir(part.c_str(), 0777) != 0 && errno != EEXIST)
            fatal("cannot create directory '{}': {}", part, std::strerror(errno));
    }
}

[[noreturn]] inline void emit(String dir) {
    while (dir.size() > 1 && dir.back() == '/') dir.pop_back();
    if (dir.empty()) fatal("--emit-vscode=: no directory");
    if (String old; read_regular_file(dir + "/package.json", old) && !old.contains("\"name\": \"ftlc-plugins-syntax\""))
        fatal("--emit-vscode=: '{}/package.json' belongs to another project; name a new directory", dir);
    make_dir(dir + "/syntaxes");
    auto put = [&](const String& file, const String& bytes) {
        write_output_file(cat({dir, "/", file}).c_str(), {StringView(bytes)}, false);
    };
    put("package.json", package_json());
    put("syntaxes/ftlc-literals.tmLanguage.json", literals_grammar());
    put("syntaxes/ftlc-holes-dollar.tmLanguage.json", holes_grammar("dollar", "\\$\\{"));
    put("syntaxes/ftlc-holes-brace.tmLanguage.json", holes_grammar("brace", "\\{(?!\\{)"));
    for (int n = 2; n <= 4; ++n) {
        char digit[2] = {char('0' + n), 0};
        String style = cat({"fence", digit}), opener;
        for (int i = 0; i < n; ++i) opener += "\\$";
        opener += "\\{";
        put(cat({"syntaxes/ftlc-holes-", style, ".tmLanguage.json"}), holes_grammar(style, opener));
    }
    put("syntaxes/ftlc-escapes-brace.tmLanguage.json", escapes_grammar());
    std::exit(0);
}

}
