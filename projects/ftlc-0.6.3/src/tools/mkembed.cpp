// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <algorithm>
#include <cstdio>
#include <cstdlib>

#include "../support/sha256.h"
#if FTLC_CUDA
#include "../cuda/tools/embed.h"
#else
#include "embed.h"
#endif

namespace {

namespace fs = std::filesystem;
using std::string, std::string_view;

[[noreturn]] void die(const string& message) {
    std::fprintf(stderr, "mkembed: %s\n", message.c_str());
    std::exit(1);
}

void write_if_changed(const fs::path& path, const string& text) {
    std::error_code error;
    if (fs::is_regular_file(path, error) && Embed::read(path) == text) return;
    fs::path tmp = path.string() + ".tmp";
    std::ofstream(tmp, std::ios::binary) << text;
    fs::rename(tmp, path, error);
    if (error) die("cannot write " + path.string());
}

}

int main(int argc, char** argv) {
    try {
        if (argc == 4 && string_view(argv[1]) == "--rtmemo") {
            fs::create_directories(argv[3]);
            string summary;
            write_if_changed(fs::path(argv[3]) / "rtmemo.inc", Embed::rtmemo(argv[2], &summary));
            std::printf("rtmemo: %s\n", summary.c_str());
            return 0;
        }
#if FTLC_CUDA
        if (argc == 5 && string_view(argv[1]) == "--cuda") return Embed::cuda_image_files(argv, write_if_changed);
        if (argc < 3 || argc > 4)
            die("usage: mkembed SRC GEN [ARCH-OS] | mkembed --rtmemo RECORDS GEN | mkembed --cuda LOW HIGH GEN");
#else
        if (argc < 3 || argc > 4) die("usage: mkembed SRC GEN [ARCH-OS] | mkembed --rtmemo RECORDS GEN");
#endif
        fs::path src = argv[1], gen = argv[2];
        fs::create_directories(gen);
#if FTLC_CUDA
        const fs::path rt = Embed::cuda_rt(src, gen);
        write_if_changed(gen / "runtime_embed.cpp", Embed::runtime_embed(rt, "x64-linux"));
        write_if_changed(gen / "own_files_embed.cpp", Embed::own_files(rt, {"openmp"}));
        Embed::cuda_files(src, gen, write_if_changed);
#else
        write_if_changed(gen / "runtime_embed.cpp", Embed::runtime_embed(src / "rt", argc == 4 ? argv[3] : "x64-linux"));
#endif
        std::vector<fs::path> files;
        for (const auto& entry : fs::recursive_directory_iterator(src))
            if (entry.is_regular_file() && !entry.path().filename().string().contains(".extracted"))
                files.push_back(entry.path().lexically_relative(src));
        std::sort(files.begin(), files.end());
        string lines;
        for (const fs::path& file : files) lines += file.string() + '\0' + Ftl::sha256_hex(Embed::read(src / file)) + '\n';
#if FTLC_CUDA
        lines += "FTLC_CUDA\n";
#endif
        write_if_changed(gen / "ftlc_src_digest.h", "#define FTLC_SRC_DIGEST \"" + Ftl::sha256_hex(lines) + "\"\n");
    } catch (const std::exception& e) {
        die(e.what());
    }
}
