// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

int compile_main(Options& opt);

int in_a_child(auto&& fn) {
    const pid_t child = Ftl::Run::fork_child();
    if (child == 0) std::exit(fn());
    int status = 0;
    return Ftl::Run::exit_status(waitpid(child, &status, 0) < 0 ? -1 : status);
}

int write_archive(const Options& opt) {
    using namespace Ftl;
    auto compile_member = [&](usize k, const String& path) {
        Options one = opt;
        one.archive = false, one.compile_only = one.output_set = true, one.output = path;
        one.inputs = {opt.inputs[k]}, one.input = opt.inputs[k], one.input_langs = {opt.input_langs[k]};
        return compile_main(one);
    };
    String long_names, members;
    for (usize k = 0; k < opt.inputs.size(); ++k) {
        const char* in = opt.inputs[k];
        String object, name = String(StringView(in).substr(StringView(in).rfind('/') + 1)) + String("/");
        if (is_object_path(in)) {
            if (StringView(in).ends_with(".a")) fatal("'%s': -lib takes sources and objects, not archives", in);
            object = read_file(in);
        } else {
            name = source_stem(in).substr(output_directory.size()) + ".o/";
            String path;
            close(open_temporary(path, "ftlc-member"));
            const int status = in_a_child([&] { return compile_member(k, path); });
            object = status ? String() : read_file(path.c_str());
            unlink(path.c_str());
            if (status) return status;
        }
        if (name.size() > 16) {
            long_names += name + "\n";
            name = "/" + std::to_string(long_names.size() - name.size() - 1);
        }
        members += std::format("{:<16}{:<12}{:<6}{:<6}{:<8}{:<10}`\n", name, 0, 0, 0, "100644", object.size()) + object;
        if (object.size() % 2) members += '\n';
    }
    if (long_names.size() % 2) long_names += '\n';
    if (!long_names.empty()) long_names.insert(0, std::format("{:<48}{:<10}`\n", "//", long_names.size()));
    write_whole(opt.output_set ? opt.output : output_directory + "a.a", "!<arch>\n" + long_names + members);
    return 0;
}

int write_cmake(const char* dir) {
    using namespace Ftl;
    const String to = dir ? dir : "ftlc-cmake";
    if (mkdir(to.c_str(), 0777) != 0 && errno != EEXIST)
        fatal("cannot create '%s': %s", to.c_str(), std::strerror(errno));
    (void)mkdir((to + "/include").c_str(), 0777);
    for (const char* name : {"ftlc.cmake", "rules.cmake", "FindCUDAToolkit.cmake", "FindCUDA.cmake"}) {
        const Cuda::EmbeddedFile* f = Cuda::embedded_file(String(Cuda::embedded_root) + "cmake/" + name);
        if (!f) fatal("internal: no %s", name);
        String text(f->text, f->size);
        if (usize at = text.find("@FTLC@"); at != String::npos) text.replace(at, 6, compiler_path());
        write_whole(to + "/" + name, text);
    }
    std::printf("cmake -B build -DCMAKE_TOOLCHAIN_FILE=\"%s/ftlc.cmake\"\n", canonical_path(to).c_str());
    return 0;
}
