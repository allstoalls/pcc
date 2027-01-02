// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace {

const String openmp_enabled = "#define " + String(Ftl::OpenMP::enabled_macro) + " 1\n";

void enable_openmp(Options& o) {
    if (o.predefs.contains(openmp_enabled)) return;
    o.predefs.insert(0, "#define _OPENMP 201511\n" + openmp_enabled + "#include \"" + String(Ftl::OpenMP::headers) + "__ftl_omp.h\"\n");
}

bool uses_openmp(const Options& opt, const Vec<Unit>& units) {
    return opt.predefs.contains(openmp_enabled)
        || std::ranges::any_of(opt.libs, [](const auto& l) { return l.second == "gomp"; })
        || std::ranges::any_of(units, [](const Unit& u) {
               return u.predefs.contains(openmp_enabled) || u.src.contains(openmp_enabled);
           });
}

void declare_openmp_library(Vec<Unit>& units) {
    for (Unit& u : units) u.predefs += "#define __FTL_OPENMP_LIBRARY__ 1\n";
}
void add_openmp_library(const Options& opt, Vec<Unit>& units) {
    const bool unsigned_char = units.empty() ? opt.link.unsigned_char : units[0].link.unsigned_char;
    Unit& u = units.emplace_back(unit_from_source(opt, Ftl::OpenMP::library));
    u.predefs.clear();
    u.no_warnings = true;
    u.quote_count = 0;
    u.link.unsigned_char = unsigned_char;
}

}
