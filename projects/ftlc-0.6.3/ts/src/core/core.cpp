// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Core {
int work_group_concurrency(bool single_threaded) {
    if (single_threaded) return 1;
    return 0;
}

template <class T> Stored<T>* Arena<T>::create() { return ::create<Stored<T>>(); }
template <class T> Slice<T> Arena<T>::new_slice(int size) { return size ? make_slice<T>(size) : nullptr; }
template <class T> Slice<T> Arena<T>::new_slice1(T t) { return slice_of<T>(t); }
template <class T> Slice<T> Arena<T>::clone(Slice<T> t) { return len(t) ? Slices::clone(t) : nullptr; }
RootedFilePath resolve_project_reference_path(ProjectReference* ref) {
    return resolve_config_file_name_of_project_reference(ref->path);
}

RootedFilePath resolve_config_file_name_of_project_reference(RootedPath path) {
    if (RootedFilePath file_name = path; file_name.extension_is(extension_json)) return file_name;
    return RootedDirectoryPath(path).resolve_file("tsconfig.json");
}

template <class K, class V> auto LinkStore<K, V>::get(K key) -> R {
    auto& value = this->entries.ref(key);
    if (!value) value = create<Stored<V>>();
    return value;
}

template <class K, class V> bool LinkStore<K, V>::has(K key) { return this->entries.has(key); }
template <class K, class V> auto LinkStore<K, V>::try_get(K key) -> R { return this->entries[key]; }
template <class V> INLINE auto PagedLinkStore<V>::get(u64 key) -> R {
    if (auto n = int(key >> shift); LIKELY(n < len(pages) && pages[n])) {
        if constexpr (in) {
            pages[n]->used |= u64(1) << (key & 63);
            return &pages[n]->v[key & 63];
        } else if (auto link = (*pages[n])[int(key & 255)]) {
            return link;
        }
    }
    return create(key);
}

template <class V> auto PagedLinkStore<V>::create(u64 key) -> R {
    auto n = int(key >> shift);
    if (n >= len(pages)) {
        if (n >= cap(pages)) pages = Slices::grow(pages, max(n + 1, 256) - len(pages));
        pages = pages.to(n + 1);
    }
    auto& page = pages[n];
    if (!page) page = alloc_n<Pg>(1);
    if constexpr (in) {
        page->used |= u64(1) << (key & 63);
        return &page->v[key & 63];
    } else {
        auto& link = (*page)[int(key & 255)];
        if (!link) link = create<Stored<V>>();
        return link;
    }
}

template <class V> auto PagedLinkStore<V>::try_get(u64 key) -> R {
    auto n = int(key >> shift);
    if (n >= len(pages) || !pages[n]) return nullptr;
    if constexpr (in) return pages[n]->used >> (key & 63) & 1 ? &pages[n]->v[key & 63] : nullptr;
    else return (*pages[n])[int(key & 255)];
}

Str module_kind_string(ModuleKind kind) {
    switch (kind) {
        case ModuleKindNone: return "None"; case ModuleKindCommonJS: return "CommonJS";
        case ModuleKindAMD: return "AMD"; case ModuleKindUMD: return "UMD"; case ModuleKindSystem: return "System";
        case ModuleKindES2015: return "ES2015"; case ModuleKindES2020: return "ES2020";
        case ModuleKindES2022: return "ES2022"; case ModuleKindESNext: return "ESNext";
        case ModuleKindNode16: return "Node16"; case ModuleKindNode18: return "Node18";
        case ModuleKindNode20: return "Node20"; case ModuleKindNodeNext: return "NodeNext";
        case ModuleKindPreserve: return "Preserve";
    }
    return Str("ModuleKind(") + Strconv::itoa(int(kind)) + ")";
}

Str script_target_string(ScriptTarget target) {
    if (target == ScriptTargetNone) return "None";
    if (target == ScriptTargetES5) return "ES5";
    if (target == ScriptTargetESNext) return "ESNext";
    if (target == ScriptTargetJSON) return "JSON";
    return Str("ES") + Strconv::itoa(2015 + int(target) - int(ScriptTargetES2015));
}

Str module_resolution_kind_string(ModuleResolutionKind value) {
    switch (value) {
        case ModuleResolutionKind(0): panic(Str("should not use zero value of ModuleResolutionKind"));
        case ModuleResolutionKindClassic: return "Classic"; case ModuleResolutionKindNode10: return "Node10";
        case ModuleResolutionKindNode16: return "Node16"; case ModuleResolutionKindNodeNext: return "NodeNext";
        case ModuleResolutionKindBundler: return "Bundler";
        default: panic(Str("unhandled case in ModuleResolutionKind.String"));
    }
}

Str jsx_emit_string(JsxEmit value) {
    switch (value) {
        case JsxEmit(0): panic(Str("should not use zero value of JsxEmit"));
        case JsxEmitPreserve: return "preserve"; case JsxEmitReact: return "react";
        case JsxEmitReactNative: return "react-native"; case JsxEmitReactJSX: return "react-jsx";
        case JsxEmitReactJSXDev: return "react-jsxdev";
        default: panic(Str("unhandled case in JsxEmit.String"));
    }
}

Pattern try_parse_pattern(Str pattern) {
    auto star_index = Strings::index(pattern, "*");
    if (star_index == -1 || !Strings::contains(pattern.from(star_index + 1), "*"))
        return Pattern{.text = pattern, .star_index = star_index};
    return Pattern{};
}

bool Pattern::matches(Str candidate) {
    if (star_index == -1) return text == candidate;
    return len(candidate) >= len(text) - 1 && Strings::has_prefix(candidate, text.to(star_index))
        && Strings::has_suffix(candidate, text.from(star_index + 1));
}

Str Pattern::matched_text(Str candidate) {
    if (!matches(candidate)) panic(Str("candidate does not match pattern"));
    if (star_index == -1) return "";
    return candidate.sub(star_index, len(candidate) - len(text) + star_index + 1);
}

template <class T, class F1> T find_best_pattern_match(Slice<T> values, const F1& get_pattern, Str candidate) {
    T best_pattern{};
    int longest_match_prefix_length = -1;
    for (auto value : values) {
        auto pattern = get_pattern(value);
        if ((pattern.star_index == -1 || pattern.star_index > longest_match_prefix_length)
            && pattern.matches(candidate)) {
            best_pattern = value;
            longest_match_prefix_length = pattern.star_index;
        }
    }
    return best_pattern;
}

TextRange new_text_range(int pos, int end) { return TextRange{.pos_ = TextPos(pos), .end_ = TextPos(end)}; }
TextRange undefined_text_range() { return TextRange{.pos_ = TextPos(-1), .end_ = TextPos(-1)}; }
int compare_text_ranges(TextRange r1, TextRange r2) {
    if (auto c = int(r1.pos_) - int(r2.pos_); c != 0) return c;
    return int(r1.end_) - int(r2.end_);
}

template <class T> int Stack<T>::len() { return len(this->data); }
Tristate tristate_default_if_unknown(Tristate t, Tristate value) {
    if (t == TSUnknown) return value;
    return t;
}

Tristate bool_to_tristate(bool b) {
    if (b) return TSTrue;
    return TSFalse;
}

Str version() { return version_text; }
Str version_major_minor() { return major_minor_text; }
template <class T, class F1> Slice<T> filter(Slice<T> slice, const F1& f) {
    for (auto [i, value] : enumerate(slice)) {
        if (!f(value)) {
            auto j = i + 1;
            while (j < len(slice) && !f(slice[j])) j++;
            auto result = make_slice<T>(i, i + len(slice) - j);
            copy(result, slice.to(i));
            if (j < len(slice)) {
                result.push(slice[j]);
                for (j++; j < len(slice); ++j) {
                    value = slice[j];
                    if (f(value)) result.push(value);
                }
            }
            return result;
        }
    }
    return slice;
}

template <class T> Iter::Seq<T> filter_seq(Slice<T> slice, Func<bool(T)> f) {
    return own([=](Func<bool(T)> yield) mutable {
        for (auto value : slice) {
            if (f(value)) {
                if (!yield(value)) return;
            }
        }
    });
}

template <class T, class U, class F1> Slice<U> map(Slice<T> slice, const F1& f) {
    if (slice == nullptr) return nullptr;
    auto result = raw_slice<U>(len(slice));
    for (auto [i, value] : enumerate(slice)) result[i] = f(value);
    return result;
}

template <class T, class U, class F1> Slice<U> map_index(Slice<T> slice, const F1& f) {
    if (slice == nullptr) return nullptr;
    auto result = raw_slice<U>(len(slice));
    for (auto [i, value] : enumerate(slice)) result[i] = f(value, i);
    return result;
}

template <class T, class U, class F1> Slice<U> map_non_nil(Slice<T> slice, const F1& f) {
    Slice<U> result{};
    for (auto value : slice)
        if (auto mapped = f(value); mapped != U{}) result.push(mapped);
    return result;
}

template <class T, class U, class F1> Slice<U> map_filtered(Slice<T> slice, const F1& f) {
    Slice<U> result{};
    for (auto value : slice) {
        auto [mapped, ok] = f(value);
        if (!ok) continue;
        result.push(mapped);
    }
    return result;
}

template <class T, class F1> Slice<T> same_map(Slice<T> slice, const F1& f) {
    for (auto [i, value] : enumerate(slice)) {
        if (auto mapped = f(value); mapped != value) {
            auto result = raw_slice<T>(len(slice));
            copy(result, slice.to(i));
            result[i] = mapped;
            for (auto j = i + 1; j < len(slice); ++j) result[j] = f(slice[j]);
            return result;
        }
    }
    return slice;
}

template <class T, class F1> Slice<T> same_map_index(Slice<T> slice, const F1& f) {
    for (auto [i, value] : enumerate(slice)) {
        if (auto mapped = f(value, i); mapped != value) {
            auto result = raw_slice<T>(len(slice));
            copy(result, slice.to(i));
            result[i] = mapped;
            for (auto j = i + 1; j < len(slice); ++j) result[j] = f(slice[j], j);
            return result;
        }
    }
    return slice;
}

template <class T> bool same(Slice<T> s1, Slice<T> s2) {
    if (len(s1) == len(s2)) return len(s1) == 0 || &s1[0] == &s2[0];
    return false;
}

template <class T, class F1> T find(Slice<T> slice, const F1& f) {
    for (auto value : slice)
        if (f(value)) return value;
    return T{};
}

template <class T, class F1> T find_last(Slice<T> slice, const F1& f) {
    auto i = find_last_index(slice, f);
    return i >= 0 ? T(slice[i]) : T{};
}

template <class T, class F1> int find_index(Slice<T> slice, const F1& f) {
    for (auto [i, value] : enumerate(slice))
        if (f(value)) return i;
    return -1;
}

template <class T, class F1> int find_last_index(Slice<T> slice, const F1& f) {
    for (int i = len(slice) - 1; i >= 0; --i)
        if (f(slice[i])) return i;
    return -1;
}

template <class T> T first_or_nil(Slice<T> slice) {
    if (len(slice) != 0) return slice[0];
    return T{};
}

template <class T> T last_or_nil(Slice<T> slice) {
    if (len(slice) != 0) return slice[len(slice) - 1];
    return T{};
}

template <class T> T element_or_nil(Slice<T> slice, int index) {
    if (index < len(slice)) return slice[index];
    return T{};
}

template <class T, class U, class F1> U first_non_nil(Slice<T> slice, const F1& f) {
    for (auto value : slice)
        if (auto mapped = f(value); mapped != U{}) return mapped;
    return U{};
}

template <class T> Slice<T> concatenate(Slice<T> s1, Slice<T> s2) {
    if (len(s2) == 0) return s1;
    if (len(s1) == 0) return s2;
    return Slices::concat(slice_of<Slice<T>>(s1, s2));
}

template <class T, class F1> int count_where(Slice<T> slice, const F1& f) {
    int count = 0;
    for (auto value : slice)
        if (f(value)) count++;
    return count;
}

template <class T> Slice<T> replace_element(Slice<T> slice, int i, T t) {
    auto result = Slices::clone(slice);
    result[i] = t;
    return result;
}

template <class T, class F2> Slice<T> insert_sorted(Slice<T> slice, T element, const F2& cmp) {
    auto [i, _1] = Slices::binary_search_func(slice, element, cmp);
    return Slices::insert(slice, i, slice_of<T>(element));
}

template <class T> Slice<T> append_if_unique(Slice<T> slice, T element) {
    if (Slices::contains(slice, element)) return slice;
    return append(slice, element);
}

template <class T> Func<T()> memoize(Func<T()> create0) {
    Func<T()>& create = *alloc<Func<T()>>(create0);
    T& value = *::create<T>();
    return own([=, &create, &value]() mutable -> T {
        if (create != nullptr) {
            value = create();
            create = nullptr;
        }
        return value;
    });
}

template <class T> T or_else(T value, std::type_identity_t<T> default_value) {
    if (value != T{}) return value;
    return default_value;
}

template <class T, class U> T coalesce(T a, T b) {
    if (a == nullptr) return b;
    else return a;
}

ECMALineStarts compute_ecma_line_starts(Str text) {
    return Slices::append_seq((make_slice<TextPos>(0, Strings::count(text, "\n") + 1)),
                              compute_ecma_line_starts_seq(text));
}

Iter::Seq<TextPos> compute_ecma_line_starts_seq(Str text) {
    return own([=](Func<bool(TextPos)> yield) mutable {
        auto text_len = TextPos(len(text));
        TextPos pos{};
        TextPos line_start{};
        while (pos < text_len) {
            if (auto b = text[pos]; b > '\r' && b < Utf8::rune_self) pos++;
            else if (b < Utf8::rune_self) {
                ++pos;
                switch (b) {
                    case '\r':
                        if (pos < text_len && text[pos] == '\n') pos++;
                        [[fallthrough]];
                    case '\n':
                        if (!yield(line_start)) return;
                        line_start = pos;
                        break;
                }
            } else {
                auto [ch, size] = Utf8::decode_rune_in_string(text.from(pos));
                pos += TextPos(size);
                if (StringUtil::is_line_break(ch)) {
                    if (!yield(line_start)) return;
                    line_start = pos;
                }
            }
        }
        yield(line_start);
    });
}

UTF16Offset utf16_len(Str s) {
    for (int i = 0; i < len(s); ++i) {
        if (s[i] >= Utf8::rune_self) {
            auto n = UTF16Offset(i);
            for (auto [_, r] : Runes(s.from(i))) n += UTF16Offset(Utf16::rune_len(r));
            return n;
        }
    }
    return UTF16Offset(len(s));
}

template <class T> Slice<T> flatten(Slice<Slice<T>> array) {
    Slice<T> result{};
    for (auto sub_array : array) result.push_all(sub_array);
    return result;
}

ScriptKind get_script_kind_from_file_name(RootedFilePath file_name) {
    if (auto extension = file_name.any_extension(nullptr); extension != "") {
        auto lower_case = Strings::to_lower(extension);
        if (lower_case == extension_js || lower_case == extension_cjs || lower_case == extension_mjs)
            return ScriptKindJS;
        else if (lower_case == extension_jsx) return ScriptKindJSX;
        else if (lower_case == extension_ts || lower_case == extension_cts || lower_case == extension_mts)
            return ScriptKindTS;
        else if (lower_case == extension_tsx) return ScriptKindTSX;
        else if (lower_case == extension_json) return ScriptKindJSON;
    }
    return ScriptKindUnknown;
}

ScriptKind ensure_script_kind_from_file_name(RootedFilePath file_name) {
    if (auto kind = get_script_kind_from_file_name(file_name); kind != ScriptKindUnknown) return kind;
    return ScriptKindTS;
}

template <class T, class F2, class F3>
T get_spelling_suggestion(Str name, Iter::Seq<T> candidates, const F2& get_name, const F3& compare) {
    return get_spelling_suggestion<T>(name, candidates, get_name, compare, 0);
}

template <class T, class F2, class F3>
T get_spelling_suggestion_with_max_candidate_count(Str name, Iter::Seq<T> candidates, const F2& get_name,
                                                   const F3& compare, int max_candidates) {
    return get_spelling_suggestion<T>(name, candidates, get_name, compare, max_candidates);
}

static u64 letters_of(Str s) {
    u64 letters = 0;
    for (int i = 0; i < s.n; ++i) {
        u8 c = u8(s.p[i]);
        if (c >= 0x80) return 0;
        letters |= u64(1) << ((c >= 'A' && c <= 'Z' ? c + 32 : c) & 63);
    }
    return letters;
}

template <class T, class F2, class F3>
T get_spelling_suggestion(Str name, Iter::Seq<T> candidates, const F2& get_name, const F3& compare,
                          int max_candidates) {
    auto rune_name = to_runes(name);
    u64 letters = letters_of(name);
    auto maximum_length_difference = max<int>(2, int(double(len(rune_name)) * 0.34));
    auto best_distance = Math::floor(double(len(rune_name)) * 0.4) + 0.9;
    auto buffers = as<LevenshteinBuffers*>(levenshtein_buffers_pool.get());
    auto taken = buffers;
    Defer give_back([&] { levenshtein_buffers_pool.put(Any(taken)); });
    T best_candidate{};
    bool has_best = false;
    int checked_candidates = 0;
    bool too_many = false;
    candidates([&](T candidate) -> bool {
        ++checked_candidates;
        too_many = max_candidates > 0 && checked_candidates > max_candidates;
        if (too_many) return false;
        auto candidate_name = get_name(candidate);
        auto max_len = max<int>(len(candidate_name), len(rune_name));
        auto min_len = min<int>(len(candidate_name), len(rune_name));
        if (candidate_name != "" && max_len - min_len <= maximum_length_difference) {
            if (candidate_name == name) return true;
            u64 others = letters ? letters_of(candidate_name) : 0;
            if (others && __builtin_popcountll(letters ^ others) > best_distance) return true;
            if (len(candidate_name) < 3 && !Strings::equal_fold(candidate_name, name)) return true;
            auto distance = levenshtein_with_max(buffers, rune_name, to_runes(candidate_name), best_distance);
            if (distance < 0) return true;
            Debug::assert(distance <= best_distance);
            if (distance < best_distance) {
                best_distance = distance;
                best_candidate = candidate;
                has_best = true;
            } else if (!has_best || compare(candidate, best_candidate) < 0) {
                best_candidate = candidate;
                has_best = true;
            }
        }
        return true;
    });
    return too_many ? T{} : best_candidate;
}

Str get_spelling_suggestion_for_strings(Str name, Iter::Seq<Str> candidates) {
    return get_spelling_suggestion<Str>(name, candidates, identity<Str>, Strings::compare);
}

double levenshtein_with_max(LevenshteinBuffers* buffers, Slice<rune> s1, Slice<rune> s2, double max_value) {
    auto buffer_size = len(s2) + 1;
    buffers->previous = Slices::grow(buffers->previous.to(0), buffer_size).to(buffer_size);
    buffers->current = Slices::grow(buffers->current.to(0), buffer_size).to(buffer_size);
    auto previous = buffers->previous;
    auto current = buffers->current;
    auto big = max_value + 0.01;
    for (int i = 0; i < len(previous); ++i) previous[i] = double(i);
    for (int i = 1; i <= len(s1); ++i) {
        auto c1 = s1[i - 1];
        auto min_j = max<int>(int(Math::ceil(double(i) - max_value)), 1);
        auto max_j = min<int>(int(Math::floor(max_value + double(i))), len(s2));
        auto col_min = double(i);
        current[0] = col_min;
        for (int j = 1; j < min_j; ++j) current[j] = big;
        for (auto j = min_j; j <= max_j; ++j) {
            double substitution_distance{};
            double dist{};
            if (Unicode::to_lower(s1[i - 1]) == Unicode::to_lower(s2[j - 1]))
                substitution_distance = previous[j - 1] + 0.1;
            else substitution_distance = previous[j - 1] + 2;
            if (c1 == s2[j - 1]) dist = previous[j - 1];
            else dist = Math::min(previous[j] + 1, Math::min(current[j - 1] + 1, substitution_distance));
            current[j] = dist;
            col_min = Math::min(col_min, dist);
        }
        for (auto j = max_j + 1; j <= len(s2); ++j) current[j] = big;
        if (col_min > max_value) return -1;
        std::swap(previous, current);
    }
    auto res = previous[len(s2)];
    if (res > max_value) return -1;
    return res;
}

template <class T> T identity(T t) { return t; }
int index_after(Str s, Str pattern, int start_index) {
    if (auto matched = Strings::index(s.from(start_index), pattern); matched == -1) return -1;
    else return matched + start_index;
}

template <class T> Iter::Seq<T> concatenate_seq(Slice<Iter::Seq<T>> seqs) {
    return own([=](Func<bool(T)> yield) mutable {
        for (auto seq : seqs) {
            if (seq == nullptr) continue;
            bool wanted = true;
            seq([&](T e) -> bool { return wanted = yield(e); });
            if (!wanted) return;
        }
    });
}

template <class T> Slice<T> deduplicate(Slice<T> slice) {
    if (len(slice) > 1) {
        for (auto [i, value] : enumerate(slice)) {
            if (Slices::contains(slice.to(i), value)) {
                auto result = make_slice<T>(i, len(slice) - 1);
                copy(result, slice.to(i));
                for (i++; i < len(slice); ++i) {
                    value = slice[i];
                    if (!Slices::contains(result, value)) result.push(value);
                }
                return result;
            }
        }
    }
    return slice;
}

int compare_booleans(bool a, bool b) {
    if (a && !b) return 1;
    else if (!a && b) return -1;
    return 0;
}

}
