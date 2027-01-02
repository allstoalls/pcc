// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

bool match(Str prefix, Str suffix, bool prefix_only) {
    bool same = start_len > 0 && Strings::has_prefix(prefix, start);
    return match_path_parts(prefix, suffix, same ? len(start) : 0, same ? start_len : 0, prefix_only);
}

bool match_path_parts(Str prefix, Str suffix, int path_offset, int comp_idx, bool prefix_only) {
    while (true) {
        auto [path_part, next_offset, ok] = next_path_part_parts(prefix, suffix, path_offset);
        if (!ok) {
            if (prefix_only) return true;
            return pattern_satisfied(comp_idx);
        }
        if (comp_idx >= len(components)) return is_exclude && !prefix_only;
        auto comp = components[comp_idx];
        switch (comp.kind) {
            case KindDoubleAsterisk:
                if (match_path_parts(prefix, suffix, path_offset, comp_idx + 1, prefix_only)) return true;
                if (!is_exclude && (is_hidden_path(path_part) || is_package_folder(path_part))) return false;
                path_offset = next_offset;
                continue;
            case KindLiteral:
                if (comp.literal != path_part) return false;
                break;
            case KindWildcard:
                if (comp.skip_package_folders && is_package_folder(path_part)
                    || !match_wildcard(comp.segments, path_part))
                    return false;
                break;
        }
        path_offset = next_offset;
        ++comp_idx;
    }
}

bool pattern_satisfied(int comp_idx) {
    for (auto c : components.from(comp_idx))
        if (c.kind != KindDoubleAsterisk) return false;
    return true;
}

bool match_wildcard(Slice<Segment> segs, Str s) {
    if (!is_exclude && len(segs) > 0 && is_hidden_path(s) && (segs[0].kind == SegStar || segs[0].kind == SegQuestion))
        return false;
    bool matched = len(segs) == 2 && segs[0].kind == SegStar && segs[1].kind == SegLiteral
        ? Strings::has_suffix(s, segs[1].literal)
        : match_segments(segs, s);
    return matched && should_include_min_js(s, segs);
}

bool match_segments(Slice<Segment> segs, Str s) {
    int seg_idx = 0;
    int s_idx = 0;
    int star_seg_idx = -1;
    int star_s_idx = 0;
    while (s_idx < len(s)) {
        if (seg_idx < len(segs)) {
            auto seg = segs[seg_idx];
            switch (seg.kind) {
                case SegLiteral: {
                    if (auto end = s_idx + len(seg.literal); end <= len(s) && seg.literal == s.sub(s_idx, end)) {
                        s_idx = end;
                        ++seg_idx;
                        continue;
                    }
                    break;
                }
                case SegQuestion: {
                    if (s[s_idx] != '/') {
                        auto [_1, size] = Utf8::decode_rune_in_string(s.from(s_idx));
                        s_idx += size;
                        ++seg_idx;
                        continue;
                    }
                    break;
                }
                case SegStar:
                    star_seg_idx = seg_idx;
                    star_s_idx = s_idx;
                    ++seg_idx;
                    continue;
            }
        }
        if (star_seg_idx >= 0 && star_s_idx < len(s) && s[star_s_idx] != '/') {
            auto [_2, size] = Utf8::decode_rune_in_string(s.from(star_s_idx));
            star_s_idx += size;
            s_idx = star_s_idx;
            seg_idx = star_seg_idx + 1;
            continue;
        }
        return false;
    }
    while (seg_idx < len(segs) && segs[seg_idx].kind == SegStar) seg_idx++;
    return seg_idx >= len(segs);
}

bool should_include_min_js(Str filename, Slice<Segment> segs) {
    return !exclude_min_js || !Strings::has_suffix(filename, ".min.js")
        || Core::some(segs, [](Segment seg) { return Strings::contains(seg.literal, ".min."); });
}
