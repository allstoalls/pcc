// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "backend/backend.h"

namespace Ftl::Backend {

namespace {

void cstr(String& o, StringView s) {
    o.append(s);
    o += '\0';
}
void name(String& o, StringView s) {
    append_shown_name(o, s);
    o += '\0';
}
template <class T>
void patch_le(String& o, usize at, T v) {
    std::memcpy(o.data() + at, &v, sizeof v);
}

struct Files {
    Vec<StringView> names;
    UnorderedMap<String, u32> index;
    const char* last = nullptr;
    u32 last_index = 0;
    u32 of(const char* path) {
        if (path == last) return last_index;
        auto [it, fresh] = index.try_emplace(String(path), u32(names.size() + 1));
        if (fresh) names.push_back(it->first);
        last = path, last_index = it->second;
        return it->second;
    }
};

Pair<u32, u32> source_of(Files& files, u32 expanded) {
    const char* file = nullptr;
    u32 line = 0;
    expanded &= ~IR::body_line_flag;
    if (!diag_line_file(expanded, &file, &line, true) || !file || !*file || file[0] == '<') return {0, 0};
    return {files.of(file), line};
}

String line_program(const LinkImage& img, u64 text, Files& files) {
    String prog;
    for (const FuncDebug& d : img.funcs) {
        if (d.lines.empty()) continue;
        bool open = false;
        u32 file = 1, line = 1, at = 0;
        for (auto [pos, expanded] : d.lines) {
            if (pos >= d.end) break;
            auto [fi, li] = source_of(files, expanded);
            if (!fi) continue;
            if (!open) {
                prog += '\0', put_uleb(prog, 9), prog += '\x02';
                put_le<u64>(prog, text + pos);
                open = true, at = pos;
            }
            if (fi != file) prog += '\x04', put_uleb(prog, fi), file = fi;
            if (li != line) prog += '\x03', put_sleb(prog, i64{li} - i64{line}), line = li;
            if (pos != at) prog += '\x02', put_uleb(prog, pos - at), at = pos;
            prog += '\x01';
        }
        if (!open) continue;
        if (d.end != at) prog += '\x02', put_uleb(prog, d.end - at);
        prog += '\0', put_uleb(prog, 1), prog += '\x01';
    }
    String out;
    put_le<u32>(out, 0);
    put_le<u16>(out, 4);
    put_le<u32>(out, 0);
    usize header_start = out.size();
    out += '\x01', out += '\x01', out += '\x01';
    out += char(-5), out += '\x0e', out += '\x0d';
    for (u8 n : {0, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0, 1}) out += char(n);
    out += '\0';
    for (StringView f : files.names) cstr(out, f), put_uleb(out, 0), put_uleb(out, 0), put_uleb(out, 0);
    out += '\0';
    patch_le<u32>(out, 6, u32(out.size() - header_start));
    out += prog;
    patch_le<u32>(out, 0, u32(out.size() - 4));
    return out;
}

String frame_section(const LinkImage& img, u64 text) {
    String out;
    constexpr u8 dw_rsp = 7, dw_ra = 16;
    put_le<u32>(out, 0);
    put_le<u32>(out, 0xffffffff);
    out += '\x01';
    out += '\0';
    put_uleb(out, 1);
    put_sleb(out, -8);
    out += char(dw_ra);
    out += '\x0c', put_uleb(out, dw_rsp), put_uleb(out, 8);
    out += char(0x80 | dw_ra), put_uleb(out, 1);
    while (out.size() % 8) out += '\0';
    patch_le<u32>(out, 0, u32(out.size() - 4));
    for (const FuncDebug& d : img.funcs) {
        if (!d.has_cfi || d.end <= d.start) continue;
        usize start = out.size();
        put_le<u32>(out, 0);
        put_le<u32>(out, 0);
        put_le<u64>(out, text + d.start);
        put_le<u64>(out, d.end - d.start);
        if (d.outermost) out += '\x07', put_uleb(out, dw_ra);
        CfiRow cur{d.start, 8, dw_rsp, 0};
        for (const CfiRow& r : d.cfi) {
            if (r.at >= d.end) break;
            if (r.at != cur.at) {
                u32 delta = r.at - cur.at;
                if (delta < 64) out += char(0x40 | delta);
                else if (delta < 256) out += '\x02', out += char(delta);
                else if (delta < 65536) out += '\x03', put_le<u16>(out, u16(delta));
                else out += '\x04', put_le<u32>(out, delta);
            }
            if (r.cfa_reg != cur.cfa_reg) {
                out += '\x0c', put_uleb(out, r.cfa_reg), put_uleb(out, u64(r.cfa_off));
            } else if (r.cfa_off != cur.cfa_off) {
                out += '\x0e', put_uleb(out, u64(r.cfa_off));
            }
            for (u8 k = cur.saved; k < r.saved && k < d.saves.size(); ++k)
                out += char(0x80 | d.saves[k].first), put_uleb(out, u64(-d.saves[k].second / 8));
            for (u8 k = r.saved; k < cur.saved && k < d.saves.size(); ++k)
                out += char(0xc0 | d.saves[k].first);
            cur = r;
        }
        while ((out.size() - start) % 8) out += '\0';
        patch_le<u32>(out, start, u32(out.size() - start - 4));
    }
    return out;
}

enum : u8 {
    TagCompileUnit = 0x11, TagSubprogram = 0x2e, TagBaseType = 0x24, TagPointerType = 0x0f, TagReferenceType = 0x10,
    TagStructureType = 0x13, TagUnionType = 0x17, TagMember = 0x0d, TagInheritance = 0x1c, TagArrayType = 0x01,
    TagSubrangeType = 0x21, TagFormalParameter = 0x05, TagVariable = 0x34,
    AtLocation = 0x02, AtByteSize = 0x0b, AtBitSize = 0x0d, AtType = 0x49, AtDataMemberLocation = 0x38,
    AtEncoding = 0x3e, AtCount = 0x37, AtDeclaration = 0x3c, AtDataBitOffset = 0x6b, AtUpperBound = 0x2f,
    FormData1 = 0x0b, FormData4 = 0x06, FormRef4 = 0x13,
    AtName = 0x03, AtStmtList = 0x10, AtLowPc = 0x11, AtHighPc = 0x12, AtLanguage = 0x13, AtCompDir = 0x1b,
    AtProducer = 0x25, AtDeclFile = 0x3a, AtDeclLine = 0x3b, AtExternal = 0x3f, AtFrameBase = 0x40,
    FormAddr = 0x01, FormData2 = 0x05, FormData8 = 0x07, FormString = 0x08, FormUdata = 0x0f, FormSecOffset = 0x17,
    FormExprloc = 0x18, FormFlagPresent = 0x19, FormFlag = 0x0c,
};
enum : u8 {
    AbbrevCu = 1, AbbrevSub, AbbrevSubVars, AbbrevBase, AbbrevPointer, AbbrevVoidPointer, AbbrevReference,
    AbbrevStruct, AbbrevUnion, AbbrevOpaque, AbbrevMember, AbbrevBitMember, AbbrevInheritance, AbbrevArray,
    AbbrevSubrange, AbbrevSubrangeUnknown, AbbrevParam, AbbrevVar, AbbrevGlobal, AbbrevSubTyped, AbbrevSubVarsTyped,
    AbbrevVariantPart, AbbrevVariantRange, AbbrevVariantDefault,
};

String abbrev_section() {
    String o;
    auto abbrev = [&](u8 code, u8 tag, bool children, InitList<Pair<u8, u8>> attrs) {
        put_uleb(o, code), put_uleb(o, tag), o += char(children);
        for (auto [a, f] : attrs) put_uleb(o, a), put_uleb(o, f);
        o += '\0', o += '\0';
    };
    abbrev(AbbrevCu, TagCompileUnit, true,
           {{AtProducer, FormString}, {AtLanguage, FormData2}, {AtName, FormString}, {AtCompDir, FormString},
            {AtLowPc, FormAddr}, {AtHighPc, FormData8}, {AtStmtList, FormSecOffset}});
    for (bool vars : {false, true}) {
        abbrev(vars ? AbbrevSubVars : AbbrevSub, TagSubprogram, vars,
               {{AtName, FormString}, {AtLowPc, FormAddr}, {AtHighPc, FormData8}, {AtDeclFile, FormUdata},
                {AtDeclLine, FormUdata}, {AtExternal, FormFlag}, {AtFrameBase, FormExprloc}});
        abbrev(vars ? AbbrevSubVarsTyped : AbbrevSubTyped, TagSubprogram, vars,
               {{AtName, FormString}, {AtLowPc, FormAddr}, {AtHighPc, FormData8}, {AtDeclFile, FormUdata},
                {AtDeclLine, FormUdata}, {AtExternal, FormFlag}, {AtFrameBase, FormExprloc}, {AtType, FormRef4}});
    }
    abbrev(AbbrevBase, TagBaseType, false, {{AtName, FormString}, {AtEncoding, FormData1}, {AtByteSize, FormData4}});
    abbrev(AbbrevPointer, TagPointerType, false, {{AtByteSize, FormData1}, {AtType, FormRef4}});
    abbrev(AbbrevVoidPointer, TagPointerType, false, {{AtByteSize, FormData1}});
    abbrev(AbbrevReference, TagReferenceType, false, {{AtByteSize, FormData1}, {AtType, FormRef4}});
    abbrev(AbbrevStruct, TagStructureType, true, {{AtName, FormString}, {AtByteSize, FormData4}});
    abbrev(AbbrevUnion, TagUnionType, true, {{AtName, FormString}, {AtByteSize, FormData4}});
    abbrev(AbbrevOpaque, TagStructureType, false, {{AtName, FormString}, {AtDeclaration, FormFlagPresent}});
    abbrev(AbbrevMember, TagMember, false, {{AtName, FormString}, {AtType, FormRef4}, {AtDataMemberLocation, FormData4}});
    abbrev(AbbrevBitMember, TagMember, false,
           {{AtName, FormString}, {AtType, FormRef4}, {AtDataBitOffset, FormData4}, {AtBitSize, FormData1}});
    abbrev(AbbrevInheritance, TagInheritance, false, {{AtType, FormRef4}, {AtDataMemberLocation, FormData4}});
    abbrev(AbbrevArray, TagArrayType, true, {{AtType, FormRef4}});
    abbrev(AbbrevSubrange, TagSubrangeType, false, {{AtCount, FormData8}});
    abbrev(AbbrevSubrangeUnknown, TagSubrangeType, false, {});
    abbrev(AbbrevParam, TagFormalParameter, false, {{AtName, FormString}, {AtType, FormRef4}, {AtLocation, FormExprloc}});
    abbrev(AbbrevVar, TagVariable, false, {{AtName, FormString}, {AtType, FormRef4}, {AtLocation, FormExprloc}});
    abbrev(AbbrevGlobal, TagVariable, false,
           {{AtName, FormString}, {AtType, FormRef4}, {AtExternal, FormFlagPresent}, {AtLocation, FormExprloc}});
    abbrev(AbbrevVariantPart, 0x33, true, {{0x15, FormRef4}});
    abbrev(AbbrevVariantRange, 0x19, true, {{0x3d, 0x0a}});
    abbrev(AbbrevVariantDefault, 0x19, true, {});
    o += '\0';
    return o;
}

String info_section(const LinkImage& img, u64 text, Files& files, const IR::Module& m, const Vec<u64>& glob_addr) {
    const Vec<IR::DebugType>& types = m.debug_types;
    String o;
    put_le<u32>(o, 0);
    put_le<u16>(o, 4);
    put_le<u32>(o, 0);
    o += '\x08';
    put_uleb(o, AbbrevCu);
    cstr(o, "FTLC");
    put_le<u16>(o, img.cxx ? 0x0004 : 0x000c);
    cstr(o, img.input ? img.input : "");
    String cwd = current_dir();
    cstr(o, cwd.empty() ? "." : StringView(cwd));
    put_le<u64>(o, text);
    put_le<u64>(o, img.code_size);
    put_le<u32>(o, 0);
    Vec<u32> type_at(types.size(), 0);
    Vec<Pair<usize, i32>> refs;
    auto ref = [&](i32 t) {
        refs.push_back({o.size(), t});
        put_le<u32>(o, 0);
    };
    auto string_variants = [&](const IR::DebugType& t, i32 ch) {
        put_uleb(o, AbbrevStruct), name(o, t.name), put_le<u32>(o, t.size);
        usize len_die = o.size(), len_ty = 0, arr_ty = 0;
        put_uleb(o, AbbrevMember), cstr(o, "__short_len"), len_ty = o.size(), put_le<u32>(o, 0), put_le<u32>(o, 23);
        put_uleb(o, AbbrevVariantPart), put_le<u32>(o, u32(len_die));
        put_uleb(o, AbbrevVariantRange), o += StringView("\x04\x01\x00\xff\x00", 5);
        put_uleb(o, AbbrevMember), cstr(o, "__short"), arr_ty = o.size(), put_le<u32>(o, 0), put_le<u32>(o, 0);
        o += '\0';
        put_uleb(o, AbbrevVariantDefault);
        for (const IR::DebugType::Member& mb : t.members)
            put_uleb(o, AbbrevMember), cstr(o, mb.name), ref(mb.type), put_le<u32>(o, mb.offset);
        o += StringView("\0\0\0", 3);
        patch_le<u32>(o, len_ty, u32(o.size()));
        put_uleb(o, AbbrevBase), cstr(o, "unsigned char"), o += '\x08', put_le<u32>(o, 1);
        patch_le<u32>(o, arr_ty, u32(o.size()));
        put_uleb(o, AbbrevArray), ref(ch), put_uleb(o, AbbrevSubrange), put_le<u64>(o, 23), o += '\0';
    };
    for (usize k = 0; k < types.size(); ++k) {
        const IR::DebugType& t = types[k];
        type_at[k] = u32(o.size());
        using K = IR::DebugType;
        switch (t.kind) {
            case K::Base:
                put_uleb(o, AbbrevBase), name(o, t.name), o += char(t.encoding), put_le<u32>(o, t.size);
                break;
            case K::Pointer:
            case K::Reference:
                if (t.elem < 0 && t.kind == K::Pointer) {
                    put_uleb(o, AbbrevVoidPointer), o += '\x08';
                    break;
                }
                put_uleb(o, t.kind == K::Pointer ? AbbrevPointer : AbbrevReference), o += '\x08';
                ref(t.elem);
                break;
            case K::Opaque: put_uleb(o, AbbrevOpaque), name(o, t.name); break;
            case K::Struct:
                if (t.lib_string && t.size == 24 && t.members.size() == 3 && t.members[0].type >= 0
                    && types[t.members[0].type].elem >= 0) {
                    string_variants(t, types[t.members[0].type].elem);
                    break;
                }
                [[fallthrough]];
            case K::Union:
                put_uleb(o, t.kind == K::Struct ? AbbrevStruct : AbbrevUnion), name(o, t.name), put_le<u32>(o, t.size);
                for (const K::Member& mb : t.members) {
                    if (mb.type < 0) continue;
                    if (mb.base) {
                        put_uleb(o, AbbrevInheritance), ref(mb.type), put_le<u32>(o, mb.offset);
                    } else if (mb.bit_width) {
                        put_uleb(o, AbbrevBitMember), cstr(o, mb.name), ref(mb.type);
                        put_le<u32>(o, mb.offset * 8 + mb.bit_offset), o += char(mb.bit_width);
                    } else {
                        put_uleb(o, AbbrevMember), cstr(o, mb.name), ref(mb.type), put_le<u32>(o, mb.offset);
                    }
                }
                o += '\0';
                break;
            case K::Array:
                if (t.elem < 0) {
                    put_uleb(o, AbbrevVoidPointer), o += '\x08';
                    break;
                }
                put_uleb(o, AbbrevArray), ref(t.elem);
                if (t.count >= 0) put_uleb(o, AbbrevSubrange), put_le<u64>(o, u64(t.count));
                else put_uleb(o, AbbrevSubrangeUnknown);
                o += '\0';
                break;
        }
    }
    for (const FuncDebug& d : img.funcs) {
        if (d.lines.empty() || !d.func->decl_line || d.end <= d.entry) continue;
        auto [fi, li] = source_of(files, d.func->decl_line);
        if (!fi) continue;
        const Vec<IR::DebugVar>& vars = d.func->debug_vars;
        bool any = false;
        i32 ret = -1;
        for (usize k = 0; k < vars.size(); ++k) {
            if (vars[k].name.empty() && !vars[k].slot) ret = vars[k].type;
            else any |= k < d.var_off.size() && d.var_off[k] != no_var_off && vars[k].type >= 0;
        }
        put_uleb(o, ret >= 0 ? (any ? AbbrevSubVarsTyped : AbbrevSubTyped) : any ? AbbrevSubVars : AbbrevSub);
        name(o, d.func->name);
        put_le<u64>(o, text + d.entry);
        put_le<u64>(o, d.end - d.entry);
        put_uleb(o, fi), put_uleb(o, li);
        o += char(!(d.func->attrs & FnAttr::Internal));
        put_uleb(o, 1), o += '\x9c';
        if (ret >= 0) ref(ret);
        if (!any) continue;
        for (usize k = 0; k < vars.size() && k < d.var_off.size(); ++k) {
            if (d.var_off[k] == no_var_off || vars[k].type < 0 || vars[k].name.empty()) continue;
            put_uleb(o, vars[k].param ? AbbrevParam : AbbrevVar);
            cstr(o, vars[k].name);
            ref(vars[k].type);
            usize len_at = o.size();
            i32 r = vars[k].round;
            o += '\0', o += '\x91', put_sleb(o, d.var_off[k] + (r ? r - 1 : 0));
            if (vars[k].indirect) o += '\x06';
            if (r) {
                o += '\x11', put_sleb(o, -r);
                o += "\x1a\x23", put_uleb(o, u64(vars[k].at));
            }
            o[len_at] = char(o.size() - len_at - 1);
        }
        o += '\0';
    }
    for (auto [g, t] : m.debug_globals) {
        u64 addr = usize(g) < glob_addr.size() ? glob_addr[g] : 0;
        if (!addr) continue;
        put_uleb(o, AbbrevGlobal);
        name(o, m.globals[g].name);
        ref(t);
        put_uleb(o, 9), o += '\x03', put_le<u64>(o, addr);
    }
    o += '\0';
    for (auto [at, t] : refs) patch_le<u32>(o, at, t >= 0 ? type_at[t] : 0);
    patch_le<u32>(o, 0, u32(o.size() - 4));
    return o;
}

}

Vec<Pair<const char*, String>> dwarf_sections(
    const LinkImage& img, u64 text, const IR::Module& m, const Vec<u64>& glob_addr
) {
    Files files;
    if (img.input) files.of(img.input);
    String info = info_section(img, text, files, m, glob_addr);
    String line = line_program(img, text, files);
    Vec<Pair<const char*, String>> out;
    out.push_back({".debug_info", std::move(info)});
    out.push_back({".debug_abbrev", abbrev_section()});
    out.push_back({".debug_line", std::move(line)});
    if (any_of(img.funcs, [](const FuncDebug& d) { return d.has_cfi; }))
        out.push_back({".debug_frame", frame_section(img, text)});
    return out;
}

}
