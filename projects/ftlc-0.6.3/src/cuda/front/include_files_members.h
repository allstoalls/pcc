// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

    [[nodiscard]] Vec<String> asked_paths(bool absent) const {
        Vec<String> paths;
        for (const auto& [path, id] : exists_cache)
            if (!path.starts_with(Ftl::Cuda::embedded_root) && id.empty() == absent) paths.push_back(path);
        for (const auto& [path, there] : subdirs)
            if (!absent) paths.push_back(path);
        std::ranges::sort(paths);
        return paths;
    }
    UnorderedMap<String, bool> behind_own{};
    bool installed(const String& dir) {
        auto [it, fresh] = behind_own.try_emplace(dir, false);
        if (fresh && !dir.starts_with(Ftl::Cuda::embedded_root)) {
            it->second = canonical(dir) == "/usr/include" || exists(dir + "/crt/host_config.h")
                || canonical(dir + "/cuda.h") == "/usr/include/cuda.h";
        }
        return it->second;
    }
    static bool chosen_elsewhere(const String& name) {
        return Ftl::builtin_header(name, true, true) || (FTLC_CUDA && Ftl::Cuda::library_name(name))
            || Ftl::Cuda::embedded_file(String(Ftl::Cuda::embedded_root) + "include/" + name);
    }
    static bool beside_own(const String& dir, const String& name) {
        return !Ftl::Cuda::toolkit.empty() && dir == Ftl::Cuda::toolkit + "/include/" && chosen_elsewhere(name);
    }
