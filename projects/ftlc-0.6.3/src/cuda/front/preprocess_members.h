// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

    u32 judged_file = ~0u, parts_seen = 0;
    bool judged_cuda = false;
    bool in_cuda_header() {
        if (!Ftl::Cuda::on() || !program_files) return false;
        if (exchange(judged_file, cur_file) != cur_file)
            judged_cuda = StringView(map_file(in[0].line)).starts_with(Ftl::Cuda::embedded_root);
        return judged_cuda;
    }
    void cuda_names() {
        parts_seen = Cuda::parts_named;
        for (u32 k = 0; k < std::size(Cuda::named_parts); ++k)
            if (parts_seen >> k & 1) macros[interner().intern(Cuda::named_parts[k].macro)] = Macro{};
    }
    void late_cuda_names(SrcLoc loc) {
        const u32 late = Cuda::parts_named & ~parts_seen;
        if (late) [[unlikely]] {
            if (Cuda::left_out) Cuda::start_over();
            cuda_names();
            static const u32 s_runtime = interner().intern("__CUDA_RUNTIME_H__");
            if (macros.contains(s_runtime))
                for (u32 k = 0; k < std::size(Cuda::named_parts); ++k)
                    if (late >> k & 1 && StringView(Cuda::named_parts[k].macro) == "__FTL_NAMES_GLIBCXX__")
                        include_named(loc, "__ftl_host_std.h", true, false);
        }
    }
    String cuda_unroll() {
        if (at_line_end()) return Cuda::device() ? "unroll " + std::to_string(Cuda::unroll_fully) : String();
        Vec<Token> count;
        while (!at_line_end()) count.push_back(in[i++]);
        String text = "unroll";
        for (const Token& x : expand_tokens(count)) text += " " + String(spell(x));
        return text;
    }
    static void missing_cuda_header(const String& name) {
        const bool own = Cuda::embedded_file(String(Cuda::embedded_root) + "include/" + name);
        if (Cuda::needed && (own || Cuda::library_name(name))) Cuda::needed();
        if (own) diag_help("it is a CUDA header: name the file .cu, or compile with -x cuda");
    }
