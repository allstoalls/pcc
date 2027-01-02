// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

struct CudaUnit {
    StringView ptx;
};
struct CudaCommand {
    static constexpr bool cuda_device_only = false, archive = false;
    bool cuda = false, cuda_lang = false;
    Vec<const char*> cuda_inputs;
};
struct CudaOptions {
    static constexpr bool print_libraries = false;
    static bool option(auto&&...) { return false; }
    static void finish(auto&&) {}
    static void finish_outputs(auto&&) {}
};
struct DevicePass {
    int child = 0;
};
constexpr DevicePass device_pass;
constexpr bool in_device_pass = false, device_object = false;
void print_cuda_version() {}
bool summarize_device_pass(auto&&...) { return false; }

bool is_cuda_path(StringView p) { return p.ends_with(".cu"); }
Vec<String> nvcc_words(const char*, Vec<String> words) { return words; }
StringView provided_library(StringView) { return {}; }
String cuda_dir() { return {}; }
String dependency_output(auto&&, const String& output) { return output; }
bool takes_nvcc_link_words(auto&&...) { return false; }
bool nvcc_link_word(auto&&) { return true; }
bool cuda_library(auto&&) { return false; }
bool cuda_input(auto&&...) { return false; }
bool cuda_file(auto&&) { return false; }
bool cuda_unit(const CudaUnit&) { return false; }
int print_libraries() { return 0; }
int finish_device_pass(auto&&...) { return 1; }
int write_cuda_dependencies(auto&&...) { return 1; }
int write_archive(auto&&...) { return 1; }
int compile_cuda(auto&&...) {
    Ftl::fatal("this ftlc was built without CUDA (docs/cuda.md)");
}
int compile_cuda_object(auto&&...) { return compile_cuda(0); }
void take_nvcc_words(auto&&...) {}
void explain_missing_library(Ftl::Diagnostic&) {}
void check_cuda_version(auto&&...) {}
void cuda_unit_from_source(auto&&...) {}
void put_cuda_fields(auto&&...) {}
void read_cuda_field(auto&&...) {}
void check_absent(auto&&...) {}
void need_cuda_for(auto&&...) {}
void add_file_key(auto&&...) {}
void join_device_pass(auto&&...) {}
void check_dependency_file(auto&&...) {}
void hand_over_inputs(auto&&...) {}
void note_for_link(auto&&...) {}
void finish_host_pass(auto&&...) {}
void add_libraries(auto&&...) {}
void record_gpus(auto&&...) {}
void define_cuda_in_text(auto&&...) {}
void start_over_with_cuda() {}
void note_header(auto&&...) {}
