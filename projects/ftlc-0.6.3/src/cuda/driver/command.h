// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

struct CudaUnit {
    Ftl::Cuda::DeviceOptions device;
    Vec<Ftl::Cuda::BodyText> bodies;
    Vec<String> asked, absent;
    StringView ptx;
    String libraries;
    String ptx_made_with;
    String libraries_read;
    String no_kernels;
};
struct CudaCommand {
    String ptx_file;
    Ftl::Hash128 host_key;
    Vec<const char*> cuda_inputs;
    StringView ptx_extension = ".ptx";
    bool cuda = false;
    bool cuda_lang = false;
    bool cuda_device_only = false;
    bool default_arch = false;
    bool cuda_binary = false;
    bool archive = false;
    bool cuda_image = false;
};

String cuda_dir() {
    const char* d = std::getenv("FTLC_CUDA_DIR");
    return d && *d ? String(d) + "/" : String(Ftl::Cuda::embedded_root);
}
bool own_cuda_file(StringView p) { return p.starts_with(cuda_dir()); }
bool is_cuda_path(StringView p) { return p.ends_with(".cu"); }

struct DevicePass {
    int child = 0;
    int ptx = -1, errors = -1, inputs = -1;
} device_pass;
bool in_device_pass = false;
bool device_object = false;

constexpr const char* cuda_help =
    "<file>.cu\ta CUDA program: device code becomes PTX inside\n"
    "\tthe executable\n"
    "--nvidia-libs=<dir>\tuse the cuBLAS, cuFFT, cuRAND, NPP, ... of the\n"
    "\tCUDA toolkit in <dir> (default: an installed one)\n"
    "--print-libs\tshow which ones a program gets\n"
    "-x cuda\ttreat all inputs as CUDA (.cpp files that\n"
    "\tinclude cuda_runtime.h)\n"
    "--cuda-device-only\twrite only the PTX (also -ptx, and -S)\n"
    "-arch=<gpu>\tthe GPU: sm_70 to sm_121 (default: sm_100)\n"
    "--cuda-version=12.8\tthe CUDA that sources and PTX are for: 12.0 to\n"
    "\t13.0 (default)\n"
    "-use_fast_math\tfaster, less exact float math on the device\n"
    "-fmad=false\tdo not join multiplications and additions\n"
    "-ftz=true\tflush float denormals to zero on the device\n";
