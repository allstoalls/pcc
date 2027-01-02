// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Diagnostics {
static const char translations[] = {
#embed "../lib/locales.txt"
};

static Str language_of(Str locale) {
    return Strings::to_lower(locale.to(max(Strings::index_byte(locale + "-", '-'), 0)));
}

bool set_locale(Str locale) {
    auto language = language_of(locale);
    bool is_language = language.n == 2 || language.n == 3;
    for (int i = 0; i < language.n; ++i) is_language &= language[i] >= 'a' && language[i] <= 'z';
    if (!is_language) return false;
    auto has = [&](Str part) { return Strings::contains(Strings::to_lower(locale), part); };
    if (has("zh-hant") || has("zh-hk") || has("zh-mo")) locale = "zh-TW";
    Str texts;
    for (Str rest(translations, sizeof translations); rest.n;) {
        auto next = Strings::index(rest, "\n@");
        auto section = next < 0 ? rest : rest.to(next + 1);
        rest = rest.from(section.n);
        auto name = section.from(1).to(5);
        if (language_of(name) == language && (!texts.n || Strings::equal_fold(name, locale))) texts = section.from(7);
    }
#define M(CODE, CAT, NAME, ...) \
    if (auto start = Str(#CODE "\t"); Strings::has_prefix(texts, start)) { \
        auto end = Strings::index_byte(texts, '\n'); \
        NAME->text = texts.to(end).from(start.n); \
        texts = texts.from(end + 1); \
    }
#include "diagnostics/messages.inc"
#undef M
    return true;
}

}
