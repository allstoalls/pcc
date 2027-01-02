// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/plugin.h"

namespace Ftl::ExplainStd {
void explain(const Plugin::Diag& d, Plugin::Explain& e);
}

namespace Ftl::Plugin {

const Diag::Entity* Diag::primary() const {
    if (const Entity* e = get(DiagEntity::Entry)) return e;
    if (const Entity* e = get(DiagEntity::Source)) return e;
    return entities.empty() ? nullptr : entities.data();
}

const Diag::Entity* Diag::get(DiagEntity::Kind k, usize nth) const {
    for (const Entity& e : entities)
        if (e.kind == k && nth-- == 0) return &e;
    return nullptr;
}

namespace {

bool belongs(StringView name, const Diag& d) {
    if (d.expansion == name) return true;
    const Diag::Entity* e = d.primary();
    if (name == "std" && (d.in_library || (e && e->library))) return true;
    if (!e) return false;
    StringView q = e->name;
    return q.size() > name.size() + 2 && q.starts_with(name) && q.substr(name.size(), 2) == "::";
}

void apply(Diagnostic& g, const char* by, Explain& e, SrcLoc head) {
    g.message = StringView(by) == "std" ? e.msg : e.msg + " (explained by plugin '" + by + "')";
    g.explained_by = by;
    if (e.where.line && (e.where.line != head.line || e.where.col != head.col)) {
        g.loc = e.where;
        g.has_span = false;
        g.insert_after = false;
    }
    g.label.clear();
    g.help.clear();
    g.help_at = 0;
    g.secondaries.clear();
    Vec<DiagNote> kept;
    for (auto& [at, text] : e.notes) kept.push_back({DiagNote::Plain, g.snippet ? at : SrcLoc{}, std::move(text), {}});
    for (DiagNote& n : g.notes)
        if (n.kind == DiagNote::PluginExpansion || (n.kind == DiagNote::Instantiation && !g.in_library))
            kept.push_back(std::move(n));
    g.notes = std::move(kept);
    g.fix.clear();
    g.fix_suggest_only = false;
    if (e.has_fix && g.snippet && !g.in_library) {
        g.fix.push_back({DiagFixEdit::At, e.fix_at, e.fix_len, std::move(e.fix_text)});
        g.fix_suggest_only = e.fix_suggest;
        g.help = std::move(e.fix_help);
    }
}

void run(Diagnostic& g) {
    if (g.severity != DiagSeverity::Error) return;
    SrcLoc head = g.has_span && !g.insert_after ? g.span_at : g.loc;
    Diag d{{}, g.message, head, g.kind, g.in_library, {}, g.label, {}};
    for (const DiagNote& n : g.notes)
        if (usize k = n.text.rfind(" from plugin "); n.kind == DiagNote::PluginExpansion && k != String::npos)
            d.expansion = StringView(n.text).substr(k + 13);
    for (const DiagNote& n : g.notes)
        d.notes.push_back((n.kind == DiagNote::Listing || n.kind == DiagNote::Labeled) && !n.text2.empty() ? n.text2
                                                                                                           : n.text);
    for (usize i = 0; i < g.entities.size(); ++i) {
        const DiagEntity& x = g.entities[i];
        SrcLoc at{};
        for (auto [k, a] : g.entity_at)
            if (k == i) at = a;
        DiagEntityInfo info;
        if (!diag_ctx.describe || !diag_ctx.describe(diag_ctx.self, x, at, &info)) continue;
        d.entities.push_back({std::move(info.shown), std::move(info.name), at, info.decl, x.kind, info.library});
    }
    auto try_one = [&](const Plugin* pl, const char* name, void (*explain)(const Diag&, Explain&)) {
        if (!explain || !belongs(name, d)) return false;
        Explain e;
        e.plugin = pl;
        explain(d, e);
        if (!e.has) return false;
        apply(g, name, e, head);
        return true;
    };
    for (const Plugin* p : all())
        if (try_one(p, p->name, p->explain)) return;
    try_one(nullptr, "std", ExplainStd::explain);
}

}

void install_explainers() { diag_add_explainer(run); }

}
