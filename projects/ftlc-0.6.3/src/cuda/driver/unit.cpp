// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

void put_field(String& out, const char* key, StringView v);

bool cuda_input(const Options& opt, const char* path) {
    return is_cuda_path(path)
        || std::ranges::any_of(opt.cuda_inputs, [&](const char* in) { return !std::strcmp(in, path); });
}

bool cuda_file(const Unit& u) { return u.predefs.contains("#define __CUDACC__ 1"); }

void begin_with_cuda_runtime(Unit& u) {
    String early;
    for (const char* macro : {"#define CUDA_FORCE_CDP1_IF_SUPPORTED", "#define CUDA_API_PER_THREAD_DEFAULT_STREAM"})
        if (usize at = u.predefs.find(macro); at != String::npos)
            early += u.predefs.substr(at, u.predefs.find('\n', at) + 1 - at);
    u.src = early + "#include <cuda_runtime.h>\n" + u.predefs + "#line 1\n" + u.src;
    u.predefs.clear();
}

void put_cuda_fields(String& out, const Unit& u, bool host) {
    if (const Ftl::Cuda::DeviceOptions& d = u.device; Ftl::Cuda::on())
        put_field(out, "device",
                  std::format("{} {:d} {:d} {:d} {:d} {:d} {} {:d}", d.sm, d.only, d.rules.fast_math, d.rules.ftz,
                              d.rules.contract, d.restrict_kernels, d.max_registers,
                              d.one_of_several && !u.no_warnings));
    if (!u.libraries.empty()) put_field(out, "libraries", u.libraries);
    if (host) return;
    if (!u.libraries_read.empty()) put_field(out, "librariesread", u.libraries_read);
    String bodies;
    for (const Ftl::Cuda::BodyText& b : u.bodies)
        bodies += std::format("{} {} {} {}\n", b.from, b.to, b.tokens, b.name);
    if (!bodies.empty()) put_field(out, "bodies", bodies);
    for (const String& path : u.asked) put_field(out, "asked", absolute_spelling(path));
    for (const String& path : u.absent) put_field(out, "absent", absolute_spelling(path));
    if (!u.no_kernels.empty()) put_field(out, "nokernels", u.no_kernels);
    if (!u.ptx.empty()) put_field(out, "ptxwith", u.ptx_made_with), put_field(out, "ptx", u.ptx);
}

void read_cuda_field(Unit& u, StringView key, String& v) {
    if (key == "device") {
        unsigned long n[8] = {};
        char* at = v.data();
        for (unsigned long& field : n) field = std::strtoul(at, &at, 10);
        u.device = {.sm = static_cast<u32>(n[0]), .max_registers = static_cast<u32>(n[6]), .only = static_cast<char>(n[1]),
                    .rules = {n[2] != 0, n[3] != 0, n[4] != 0}, .restrict_kernels = n[5] != 0, .one_of_several = n[7] != 0};
    }
    else if (key == "libraries") u.libraries = std::move(v);
    else if (key == "librariesread") u.libraries_read = std::move(v);
    else if (key == "asked") u.asked.push_back(std::move(v));
    else if (key == "absent") u.absent.push_back(std::move(v));
    else if (key == "bodies") {
        for (char* at = v.data(); *at;) {
            Ftl::Cuda::BodyText b;
            b.from = std::strtoull(at, &at, 10);
            b.to = std::strtoull(at, &at, 10);
            b.tokens = std::strtoull(at, &at, 10);
            const char* end = std::strchr(at, '\n');
            if (!end || b.from > b.to) return u.bodies.clear();
            b.name.assign(static_cast<const char*>(at + 1), end), at += end + 1 - at;
            u.bodies.push_back(std::move(b));
        }
    }
    else if (key == "ptxwith") u.ptx_made_with = std::move(v);
    else if (key == "nokernels") u.no_kernels = std::move(v);
}

void check_absent(const Unit& u) {
    static UnorderedMap<String, u64> appeared;
    for (const String& path : u.absent) {
        auto [it, fresh] = appeared.try_emplace(path, 0);
        if (fresh && file_exists(path)) it->second = Ftl::fnv1a(read_file(path.c_str()));
        auto same_text = [&](const String& h) { return std::strtoull(h.c_str(), nullptr, 16) == it->second; };
        if (it->second && std::ranges::none_of(u.headers, same_text))
            Ftl::fatal("'%s' was not there when '%s' was compiled: compile it again", path.c_str(), u.object.c_str());
    }
}

void cuda_unit_from_source(const Options& opt, const char* path, Unit& u) {
    u.device = Ftl::Cuda::device_options();
    u.libraries = Ftl::Cuda::asked_libraries;
    if (opt.cuda && cuda_input(opt, path)) begin_with_cuda_runtime(u);
}

void need_cuda_for(const String& header) {
    using namespace Ftl;
    if (Cuda::needed
        && (Cuda::library_name(header) || Cuda::embedded_file(String(Cuda::embedded_root) + "include/" + header)))
        Cuda::needed();
}
