// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <algorithm>
#include <string_view>

namespace Ftl::Semver {

inline std::string_view next(std::string_view& s) {
    std::size_t e = std::min(s.find('.'), s.size());
    std::string_view id = s.substr(0, e);
    s = e < s.size() ? s.substr(e + 1) : std::string_view();
    return id;
}

inline bool numeric(std::string_view s) { return s.find_first_not_of("0123456789") == std::string_view::npos; }

inline bool identifiers(std::string_view s, bool numbers, bool core) {
    int count = 0;
    for (bool more = true; more; ++count) {
        more = s.contains('.');
        std::string_view id = next(s);
        if (id.empty() || id.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-")
                              != std::string_view::npos)
            return false;
        if ((numbers && numeric(id) && id.size() > 1 && id[0] == '0') || (core && !numeric(id))) return false;
    }
    return !core || count == 3;
}

inline bool valid(std::string_view v) {
    std::size_t plus = std::min(v.find('+'), v.size()), dash = std::min(v.substr(0, plus).find('-'), plus);
    return v.size() <= 40 && identifiers(v.substr(0, dash), true, true)
           && (dash == plus || identifiers(v.substr(dash + 1, plus - dash - 1), true, false))
           && (plus == v.size() || identifiers(v.substr(plus + 1), false, false));
}

inline int order(std::string_view x, std::string_view y) {
    bool nx = numeric(x), ny = numeric(y);
    if (nx != ny) return nx ? -1 : 1;
    if (nx && x.size() != y.size()) return x.size() < y.size() ? -1 : 1;
    int c = x.compare(y);
    return c < 0 ? -1 : c > 0;
}

inline int compare(std::string_view a, std::string_view b) {
    a = a.substr(0, a.find('+')), b = b.substr(0, b.find('+'));
    std::size_t da = std::min(a.find('-'), a.size()), db = std::min(b.find('-'), b.size());
    std::string_view ca = a.substr(0, da), cb = b.substr(0, db);
    for (int i = 0; i < 3; ++i)
        if (int c = order(next(ca), next(cb))) return c;
    if ((da < a.size()) != (db < b.size())) return da < a.size() ? -1 : 1;
    std::string_view ra = da < a.size() ? a.substr(da + 1) : "", rb = db < b.size() ? b.substr(db + 1) : "";
    while (!ra.empty() && !rb.empty())
        if (int c = order(next(ra), next(rb))) return c;
    return ra.empty() == rb.empty() ? 0 : ra.empty() ? -1 : 1;
}

}
