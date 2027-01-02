// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

static const char* external_name(StringView name) {
    static const UnorderedMap<StringView, const char*> names = {
        {"__ftl_vprintf", "vprintf"}, {"vprintf", "vprintf"},
        {"__ftl_assertfail", "__assertfail"}, {"__assertfail", "__assertfail"},
        {"__ftl_dev_malloc", "malloc"}, {"__ftl_operator_new", "malloc"}, {"__ftl_alloc_raw", "malloc"},
        {"malloc", "malloc"}, {"__ftl_alloc", "__ftl_zalloc"}, {"calloc", "__ftl_calloc"},
        {"__ftl_dev_free", "free"}, {"__ftl_free_slow", "free"}, {"free", "free"},
        {"memcpy", "__ftl_memcpy"}, {"memmove", "__ftl_memmove"}, {"memset", "__ftl_memset"}};
    const auto it = names.find(name);
    return it == names.end() ? nullptr : it->second;
}

String Emitter::pass(usize k, const char* bits, const String& value) {
    const String name = "param" + std::to_string(k);
    line(String(".param .b") + bits + " " + name);
    line(String("st.param.b") + bits + " [" + name + "+0], " + value);
    return name;
}

void Emitter::emit_call(const Inst* i) {
    const Function* g = i->callee;
    if (from_shared(i)) return instruction(i, "mov.b64", {use(i->ops[0])});
    if (g->ptx) return expand_text(i, g->ptx);
    const bool external = g->blocks.empty();
    if (external && g->name == "__ftl_assert_fail") return assert_fail(i);
    const KernelInfo* linked = external ? link_of(m_, g) : nullptr;
    const char* known = external ? external_name(g->name) : nullptr;
    if (external && !known && !linked)
        unsupported(i, ("'" + g->name + "' is called in device code but is not defined for the device").c_str());
    Vec<Pair<String, Ty>> args;
    for (const Inst* a : i->ops) args.push_back({as_register(a), a->ty});
    out_ += "\t{\n";
    if (linked) return linked_call(*linked, args, i->ty != Ty::None ? reg(i) : String(), i->ty);
    String list;
    for (usize k = 0; k < args.size(); ++k)
        list += (k ? ", " : "") + pass(k, bits_suffix(args[k].second), args[k].first);
    const String name = known ? known : external ? String() : names_.funcs.at(g);
    Ty result = external ? i->ty : g->ret_ty;
    if (known && result == Ty::None && name != "free" && name != "__assertfail")
        result = name == "vprintf" ? Ty::I32 : Ty::I64;
    const bool value = result != Ty::None;
    if (value) line(String(".param .b") + bits_suffix(result) + " retval0");
    line("call.uni " + String(value ? "(retval0), " : "") + name + ", (" + list + ")");
    if (value && i->ty != Ty::None) line(String("ld.param.b") + bits_suffix(result) + " " + reg(i) + ", [retval0+0]");
    out_ += "\t}\n";
}

void Emitter::linked_call(const KernelInfo& callee, const Vec<Pair<String, Ty>>& args, const String& result, Ty t) {
    const bool to_memory = callee.result_size;
    String list;
    for (usize k = 0; k < callee.params.size(); ++k) {
        const auto& [value, ty] = args[k + to_memory];
        const KernelParam& p = callee.params[k];
        list += (k ? ", param" : "param") + std::to_string(k);
        if (p.by_ref) {
            const String name = "param" + std::to_string(k);
            line(class_parameter(p.size, p.align, name));
            copy_class(p.size, p.align, "ld.b", value, "st.param.b", name);
        } else (void)pass(k, bits_suffix(ty), value);
    }
    if (to_memory) line(class_parameter(callee.result_size, callee.result_align, "retval0"));
    else if (t != Ty::None) line(String(".param .b") + bits_suffix(t) + " retval0");
    line("call.uni " + String(to_memory || t != Ty::None ? "(retval0), " : "") + callee.name + ", (" + list + ")");
    if (to_memory) copy_class(callee.result_size, callee.result_align, "ld.param.b", "retval0", "st.b", args[0].first);
    else if (t != Ty::None) line(String("ld.param.b") + bits_suffix(t) + " " + result + ", [retval0+0]");
    out_ += "\t}\n";
}

void Emitter::assert_fail(const Inst* i) {
    const String message = as_register(i->ops[0]), file = as_register(i->ops[1]), at = as_register(i->ops[2]);
    String function = file;
    if (i->ops[1]->op == Op::StrAddr)
        if (const usize end = m_.strings[usize(i->ops[1]->imm)].find('\0'); end != String::npos) {
            function = fresh(Ty::I64);
            line("add.s64 " + function + ", " + file + ", " + std::to_string(end + 1));
        }
    out_ += "\t{\n";
    const String size = fresh(Ty::I64);
    line("mov.u64 " + size + ", 1");
    (void)pass(0, "64", message);
    (void)pass(1, "64", file);
    (void)pass(2, "32", at);
    (void)pass(3, "64", function);
    (void)pass(4, "64", size);
    line("call.uni __assertfail, (param0, param1, param2, param3, param4)");
    out_ += "\t}\n";
}

void Emitter::expand_text(const Inst* i, StringView text) {
    if (text.starts_with(limit_label)) return;
    if (text.starts_with(call_label)) return runtime_call(i, text.substr(call_label.size()));
    if (text.starts_with(config_label)) return configure_launch(i);
    if (text.starts_with(launch_label)) return launch(i);
    if (text.starts_with(error_label)) unsupported(i, text.substr(error_label.size()).data());
    if (text.starts_with(result_label)) return read_extra_result(i, text.substr(result_label.size()));
    if (text.starts_with(pick_label)) {
        if (!i->ops[2]->is_const()) unsupported(i, "internal: ptx: a selection of bytes is not a constant");
        return pick_bytes(reg(i), use(i->ops[0]), use(i->ops[1]), u32(i->ops[2]->imm));
    }
    const StringView kinds = text.substr(3, text.find(':') - 3);
    text.remove_prefix(text.find(':') + 1);
    check_needs(i, text);
    if (const Inst* v = i->ops.empty() ? nullptr : i->ops[0]; v && known_space(v) > Space::Generic
        && text == "cvta.to" + String(space_name(space_[id(v)])) + ".u64 %0, %1;")
        return instruction(i, "mov.b64", {raw(v)});
    fill_in(i, kinds, text);
}

void Emitter::read_extra_result(const Inst* i, StringView number) {
    usize n = 0;
    std::from_chars(number.data(), number.data() + number.size(), n);
    const auto it = extra_results_.find(i->ops[0]);
    if (it == extra_results_.end() || n == 0 || n > it->second.size())
        unsupported(i, "internal: ptx: an extra result is not read from the call that made it");
    line(String(move_opcode(i->ty)) + " " + reg(i) + ", " + it->second[n - 1]);
}

void Emitter::fill_in(const Inst* i, StringView kinds, StringView text) {
    auto near_or_global = [&](const Inst* v) {
        return known_space(v) == Space::Global || known_space(v) == Space::Shared;
    };
    String with_space;
    const usize atomic = text.find("atom.");
    const bool in_known_space = atomic != StringView::npos && text.contains("[%1]")
        && text.find("%1") == text.rfind("%1") && !i->ops.empty() && near_or_global(i->ops[0]);
    if (in_known_space) {
        const usize after = atomic + StringView("atom").size();
        with_space = String(text.substr(0, after)) + space_name(space_[id(i->ops[0])]) + String(text.substr(after));
        text = with_space;
    }
    auto argument = [&](usize k) {
        const Inst* v = i->ops[k];
        auto asked_as = [&](char kind) { return text.contains(std::format("%{{{}{}}}", kind, k + 1)); };
        if (k == 0 && in_known_space) return raw(short_base(v));
        if (asked_as('R') && near_or_global(v)) return raw(v);
        if (k == 0 && is_atomic_text(i) && !is_literal(v)) return generic(v);
        return asked_as('G') ? as_register(v) : use(v);
    };
    Vec<String> args;
    for (usize k = 0; k < i->ops.size(); ++k) args.push_back(argument(k));
    auto extra_result = [&](usize n) -> const String& {
        Vec<String>& known = extra_results_[i];
        while (known.size() < n) {
            const char kind = known.size() + 1 < kinds.size() ? kinds[known.size() + 1] : 0;
            known.push_back(fresh(kind == 'i' ? Ty::I32 : kind == 'l' ? Ty::I64 : kind == 'f' ? Ty::F32
                : kind == 'd' ? Ty::F64 : i->ty));
        }
        return known[n - 1];
    };
    String s = "\t", unique;
    auto put = [&](char kind, usize n) {
        if (kind == 'z') s += ftz_suffix(Ty::F32);
        else if (kind == 'r') s += extra_result(n);
        else if (n == 0) s += reg(i);
        else if (n > args.size()) unsupported(i, "a ptx label names an argument that the function does not have");
        else if (kind == 'W')
            for (u64 w = u64(i->ops[n - 1]->imm); w; w >>= 8) s += static_cast<char>(w & 255);
        else if (kind != 'S') s += args[n - 1];
        else if (near_or_global(i->ops[n - 1])) s += space_name(space_[id(i->ops[n - 1])]);
    };
    auto digit = [&](usize at) { return at < text.size() && text[at] >= '0' && text[at] <= '9'; };
    auto word_ends = [&](usize at) { return at >= text.size() || !is_ident_char(text[at]); };
    for (usize k = 0; k < text.size(); ++k) {
        const StringView rest = text.substr(k);
        if (rest.starts_with("$$")) {
            if (unique.empty()) unique = std::to_string(++label_count_);
            s += unique, ++k;
        } else if (rest.starts_with("%{")) {
            const char kind = text[k += 2];
            usize n = 0;
            for (k += digit(k) ? 0 : 1; text[k] != '}'; ++k) n = n * 10 + usize(text[k] - '0');
            put(kind, n);
        } else if (rest[0] == '%' && digit(k + 1) && word_ends(k + 2)) {
            put('0', usize(text[++k] - '0'));
        } else if (rest.starts_with("%r") && k + 2 < text.size() && text[k + 2] >= '1' && text[k + 2] <= '3'
            && word_ends(k + 3)) {
            k += 2, put('r', usize(text[k] - '0'));
        } else {
            s += text[k];
        }
    }
    while (!s.empty() && (s.back() == ' ' || s.back() == '\n' || s.back() == '\t')) s.pop_back();
    if (!s.ends_with(';') && !s.ends_with('}') && s.size() > 1) s += ';';
    out_ += s + "\n";
}

void Emitter::check_needs(const Inst* i, StringView text) {
    struct Need {
        const char *op, *word;
        u32 sm, version;
    };
    static constexpr Need needs[] = {
        {"", ".b128", 70, 83}, {"atom", ".b128", 90, 84}, {"atom", ".bf16", 90, 78}, {"cvt", "4m3x2", 89, 81},
        {"cvt", "5m2x2", 89, 81}, {"cvt", "2m3x2", 100, 86}, {"cvt", "3m2x2", 100, 86},
        {"cvt.f16x2.f32", "", 80, 70}, {"cvt.rn.f16x2.f32", "", 80, 70}, {"min.relu", "", 90, 80},
        {"max.relu", "", 90, 80}, {"min.", ".s16x2", 90, 80}, {"max.", ".s16x2", 90, 80},
        {"min.", ".u16x2", 90, 80}, {"max.", ".u16x2", 90, 80}, {"min.", "f16", 80, 70}, {"max.", "f16", 80, 70},
        {"fma", ".relu", 80, 70}, {"fma", ".bf16", 80, 70}, {"abs.bf16", "", 80, 70}, {"neg.bf16", "", 80, 70},
        {"add", ".bf16", 90, 78}, {"sub", ".bf16", 90, 78}, {"mul", ".bf16", 90, 78}, {"set", ".bf16", 90, 78},
        {"cvt", ".tf32", 80, 78}, {"cvt", ".bf16", 80, 78}, {"", ".cluster", 90, 78},
        {"barrier.cluster", "", 90, 78}, {"mapa", "", 90, 78}, {"getctarank", "", 90, 78},
        {"", "%is_explicit_cluster", 90, 78}, {"", "%cluster_", 90, 78}, {"", "%clusterid", 90, 78},
        {"", "%nclusterid", 90, 78}, {"isspacep", "::cluster", 90, 78}, {"", ".f32x2", 100, 86},
        {"atom", ".v2.f32", 90, 81}, {"atom", ".v4.f32", 90, 81}, {"cp.async.bulk", "", 90, 80},
        {"cp.reduce.async.bulk", "", 90, 80}, {"tensormap", "", 90, 80}, {"st.async", "", 90, 81},
        {"red.async", "", 90, 81}, {"st.async", ".global", 90, 87}, {"red.async", ".global", 90, 87},
        {"ld", ".v8", 100, 88}, {"st", ".v8", 100, 88}, {"ld", ".v4.b64", 100, 88}, {"st", ".v4.b64", 100, 88},
        {"multimem", "", 90, 81}, {"stmatrix", "", 90, 78}, {"szext", "", 70, 76}, {"bmsk", "", 70, 76},
        {"alloca", "", 70, 73}, {"stacksave", "", 70, 73}, {"stackrestore", "", 70, 73},
        {"tanh.approx.f16", "", 75, 70}, {"ex2.approx.atom.bf16", "", 90, 78}, {"mbarrier.expect_tx", "", 90, 80},
        {"mbarrier.complete_tx", "", 90, 80}, {"mbarrier.arrive", ".expect_tx", 90, 80}, {"cp.async.", "", 80, 70},
        {"mbarrier", "", 80, 70}, {"redux", "", 80, 70}, {"ldmatrix", "", 75, 65}, {"mma", ".bf16", 80, 70},
        {"mma", ".f64", 80, 70}, {"mma", ".tf32", 80, 70}, {"mma", ".e4m3", 89, 84}, {"mma", ".e5m2", 89, 84},
        {"elect", "", 90, 80}, {"griddepcontrol", "", 90, 78}, {"clusterlaunchcontrol", "", 100, 86},
        {"fence.proxy.async", "", 80, 75}, {"fence.proxy.alias", "", 70, 75}, {"fence.proxy.tensormap", "", 90, 83},
        {"", ".unified", 90, 80}, {"atom", ".e8m0", 100, 86}, {"wgmma", "", 90, 80}, {"wgmma", ".sp.", 90, 82},
        {"setmaxnreg", "", 90, 80}, {"tcgen05", "", 100, 86}, {"tcgen05.mma", "::mxf4nvf4", 100, 87},
        {"tcbar", "", 100, 86}, {"movmatrix", "", 75, 78}, {"", "::cta", 70, 78}, {"membar.proxy", "", 70, 75},
    };
    while (!text.empty()) {
        usize e = text.find(';');
        StringView s = text.substr(0, e);
        text.remove_prefix(e == StringView::npos ? text.size() : e + 1);
        auto skip = [&](const char* characters) { s.remove_prefix(min(s.find_first_not_of(characters), s.size())); };
        skip(" \n\t{");
        if (s.starts_with("@")) {
            s.remove_prefix(min(s.find_first_of(" \t"), s.size()));
            skip(" \t");
        }
        if (s.contains("enable_smem_spilling")) need_version(87);
        if (s.empty() || s[0] == '.' || s[0] == '/') continue;
        const StringView op = s.substr(0, s.find_first_of(" \t"));
        if (op.starts_with("tcgen05.mma") && op.contains(".block_scale") && !op.contains(".scale_vec"))
            need_version(88);
        for (const Need& n : needs) {
            const bool of_operand = n.word[0] == '%';
            if (!op.starts_with(n.op) || !(of_operand ? s : op).contains(n.word)) continue;
            if (Cuda::arch.sm < n.sm)
                unsupported(i, std::format("'{}' needs -arch=sm_{} or a later GPU; this program is compiled for sm_{}",
                    op, n.sm, Cuda::arch.sm).c_str());
            need_version(n.version);
        }
    }
}

String Emitter::kernel_address(const KernelInfo* k) {
    String r = fresh(Ty::I64);
    for (const auto& [info, name] : names_.kernels)
        if (info == k) line("mov.u64 " + r + ", " + name);
    return r;
}

String Emitter::kernel_address(const Inst* p) {
    if (p->is_const())
        for (const auto& [info, name] : names_.kernels)
            if (info->id && info->id == p->imm) return kernel_address(info);
    const String number = as_register(p);
    if (p->is_const()) return number;
    String known = number;
    for (const auto& [info, name] : names_.kernels) {
        if (!info->id) continue;
        const String same = fresh_predicate(), address = kernel_address(info), chosen = fresh(Ty::I64);
        line("setp.eq.b64 " + same + ", " + number + ", " + std::to_string(info->id));
        line("selp.b64 " + chosen + ", " + address + ", " + known + ", " + same);
        known = chosen;
    }
    return known;
}

void Emitter::pass_structure(const String& name, const String& at, u32 size, u32 align) {
    const String type = align == 8 ? "b64 " : "b32 ";
    line(".param .align " + std::to_string(align) + " .b8 " + name + "[" + std::to_string(size) + "]");
    for (u32 k = 0; k < size; k += align) {
        const String r = fresh(align == 8 ? Ty::I64 : Ty::I32);
        line("ld." + type + r + ", [" + at + plus_offset(k) + "]");
        line("st.param." + type + "[" + name + plus_offset(k) + "], " + r);
    }
}

void Emitter::runtime_call(const Inst* i, StringView text) {
    const StringView kinds = text.substr(0, text.find(':')), name = text.substr(text.find(':') + 1);
    Vec<String> args;
    for (usize k = 0; k < i->ops.size(); ++k)
        args.push_back(kinds[k] == 'k' ? kernel_address(i->ops[k]) : as_register(i->ops[k]));
    out_ += "\t{\n";
    String list;
    for (usize k = 0; k < args.size(); ++k) {
        const String n = "param" + std::to_string(k);
        if (const auto [size, align] = runtime_structure(kinds[k]); size) pass_structure(n, args[k], size, align);
        else (void)pass(k, bits_suffix(i->ops[k]->ty), args[k]);
        list += (k ? ", " : "") + n;
    }
    const String bits = bits_suffix(i->callee->ret_ty);
    line(".param .b" + bits + " retval0");
    line("call.uni (retval0), " + String(name) + ", (" + list + ")");
    if (i->ty != Ty::None) line("ld.param.b" + bits + " " + reg(i) + ", [retval0+0]");
    out_ += "\t}\n";
}

void Emitter::configure_launch(const Inst* i) {
    launch_registers();
    for (usize k = 0; k < launch_config_.size(); ++k)
        line(String(k == launch_stream ? "mov.b64 " : "mov.b32 ") + launch_config_[k] + ", " + as_register(i->ops[k]));
}

void Emitter::launch_registers() {
    for (usize k = launch_config_.size(); k <= launch_stream; ++k)
        launch_config_.push_back(fresh(k == launch_stream ? Ty::I64 : Ty::I32));
}

void Emitter::launch(const Inst* i) {
    const KernelInfo* kernel = i->callee->kernel;
    const char* configured = nullptr;
    for (const Block* b : order_)
        for (const Inst* c : b->insts)
            if (c->op == Op::Call && c->callee->ptx && StringView(c->callee->ptx).starts_with(config_label))
                configured = c->callee->ptx;
    if (!configured) return line("trap");
    const String prefix = configured + config_label.size();
    launch_registers();
    Vec<String> args;
    for (const Inst* a : i->ops) args.push_back(as_register(a));
    const String address = kernel_address(kernel), buffer = fresh(Ty::I64), none = fresh_predicate();
    const String done = "$L_launch" + std::to_string(++label_count_);
    out_ += "\t{\n";
    (void)pass(0, "64", address);
    for (usize k = 0; k < 2; ++k) {
        const String n = "param" + std::to_string(k + 1);
        line(".param .align 4 .b8 " + n + "[12]");
        for (usize c = 0; c < 3; ++c)
            line("st.param.b32 [" + n + "+" + std::to_string(c * 4) + "], " + launch_config_[k * 3 + c]);
    }
    (void)pass(3, "32", launch_config_[launch_shared_memory]);
    line(".param .b64 retval0");
    line("call.uni (retval0), " + prefix + "GetParameterBufferV2, (param0, param1, param2, param3)");
    line("ld.param.b64 " + buffer + ", [retval0+0]");
    out_ += "\t}\n";
    line("setp.eq.b64 " + none + ", " + buffer + ", 0");
    line("@" + none + " bra " + done);
    fill_parameter_buffer(*kernel, args, buffer);
    out_ += "\t{\n";
    (void)pass(0, "64", buffer);
    (void)pass(1, "64", launch_config_[launch_stream]);
    line(".param .b32 retval0");
    line("call.uni (retval0), " + prefix + "LaunchDeviceV2, (param0, param1)");
    out_ += "\t}\n" + done + ":\n";
}

void Emitter::fill_parameter_buffer(const KernelInfo& kernel, const Vec<String>& args, const String& buffer) {
    u32 at = 0;
    for (usize k = 0; k < args.size(); ++k) {
        const KernelParam& p = kernel.params[k];
        const u32 align = max(p.align, 1u);
        at = (at + align - 1) & ~(align - 1);
        if (p.mem != Ty::None)
            line("st." + String(memory_type(p.mem, false)) + " [" + buffer + plus_offset(at) + "], " + args[k]);
        else
            for (u32 c = 0, w; c < p.size; c += w) {
                for (w = min(align, 8u); w > p.size - c;) w >>= 1;
                const String r = fresh(w == 8 ? Ty::I64 : Ty::I32), type = ".u" + std::to_string(w * 8) + " ";
                line("ld" + type + r + ", [" + args[k] + plus_offset(c) + "]");
                line("st" + type + "[" + buffer + plus_offset(at + c) + "], " + r);
            }
        at += p.size;
    }
}

}
