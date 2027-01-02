# CUDA benchmarks

Clean builds and kernel speed on one GPU, from the same unchanged source with nvcc and ftlc-cuda. Speed is nvcc's time divided by ftlc-cuda's: above 1.00x, ftlc-cuda is faster. Over these rows, builds are 27x faster and speed is 1.07x (geometric means). [CUDA support](cuda.md) is experimental: other programs gain less, can be slower, or fail.

| | GPU | commit | what runs | build, nvcc | build, ftlc-cuda | build | speed |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| [WarpCore](https://github.com/sleeepyjack/warpcore) | B300 | `1a2fe03` | hash table, insert and look up | 11.9 s | 0.19 s | **62x** | 1.01x |
| [Gaussian splatting](https://github.com/graphdeco-inria/diff-gaussian-rasterization) | H100 | `59f5f77` | 1 million points, 1600 x 1060 | 14.1 s | 0.31 s | **45x** | 1.01x |
| [llm.c](https://github.com/karpathy/llm.c) | B200 | `f1e2ace` | GPT-2 124M, training | 4.8 s | 0.11 s | **43x** | 1.00x |
| [cuda-hashing-algos](https://github.com/mochimodev/cuda-hashing-algos) | B300 | `5f80d58` | SHA-256 | 4.8 s | 0.12 s | **41x** | 1.14x |
| [su3_bench](https://gitlab.com/NERSC/nersc-proxies/su3_bench) | B200 | `856c33c` | lattice of 32 | 2.4 s | 0.06 s | **38x** | 1.00x |
| [CUTLASS, attention](https://github.com/NVIDIA/cutlass) | H100 | `59b61c6` | example 41, FlashAttention | 18.5 s | 0.71 s | **26x** | 1.04x |
| [CloverLeaf](https://github.com/UoB-HPC/CloverLeaf) | H100 | `e9afc2b` | its bm16 input, short form | 9.0 s | 0.36 s | **25x** | 1.04x |
| [CloverLeaf](https://github.com/UoB-HPC/CloverLeaf) | B200 | `e9afc2b` | its bm16 input, short form | 7.7 s | 0.32 s | **24x** | 1.08x |
| [Gaussian splatting](https://github.com/graphdeco-inria/diff-gaussian-rasterization) | B300 | `59f5f77` | 1 million points, 1600 x 1060 | 14.1 s | 0.74 s | **19x** | 1.00x |
| [CUTLASS, attention](https://github.com/NVIDIA/cutlass) | B300 | `59b61c6` | example 41, FlashAttention | 21.4 s | 1.2 s | **18x** | 1.06x |
| [CUTLASS, matrix product](https://github.com/NVIDIA/cutlass) | B300 | `59b61c6` | example 47, Stream-K | 15.3 s | 0.89 s | **17x** | 1.04x |
| [Quicksilver](https://github.com/LLNL/Quicksilver) | B200 | `eb68bb8` | CORAL-2, problem 1 | 5.8 s | 0.57 s | **10x** | 1.58x |

All results agree with the nvcc builds or pass the project's own checks. Some rows use a small main program of our own, which starts the project's kernels. The first start of a program built with ftlc-cuda takes longer, because the driver compiles its GPU code then.

Large models on eight GPUs, with llama.cpp `4ce0974`. Perplexity scores how well the model predicts a real text of about 33,000 tokens; lower is better, and nearly equal values are a good sign for the results. On one machine, all models run with the same build.

| | GPUs | | nvcc | ftlc-cuda | |
| --- | --- | --- | ---: | ---: | ---: |
| DeepSeek V4.1 Flash 1214, UD-Q4_K_XL | 8 x B300 | clean build of llama.cpp | 176 s | 30.2 s | **6x** |
| DeepSeek V4.1 Flash 1214, UD-Q4_K_XL | 8 x B300 | prompt, 512 tokens | 1,302 tokens/s | 1,640 tokens/s | 1.26x |
| DeepSeek V4.1 Flash 1214, UD-Q4_K_XL | 8 x B300 | prompt, 2,048 tokens | 2,107 tokens/s | 2,195 tokens/s | 1.04x |
| DeepSeek V4.1 Flash 1214, UD-Q4_K_XL | 8 x B300 | generation | 69.5 tokens/s | 68.9 tokens/s | 0.99x |
| DeepSeek V4.1 Flash 1214, UD-Q4_K_XL | 8 x B300 | perplexity | 1.8415 | 1.8397 | -0.1 % |
| DeepSeek V4.1 Flash 1214, 4-bit experts, rest 16-bit | 8 x B200 | clean build of llama.cpp | 124 s | 22.2 s | **6x** |
| DeepSeek V4.1 Flash 1214, 4-bit experts, rest 16-bit | 8 x B200 | prompt, 512 tokens | 1,597 tokens/s | 2,014 tokens/s | 1.26x |
| DeepSeek V4.1 Flash 1214, 4-bit experts, rest 16-bit | 8 x B200 | prompt, 2,048 tokens | 2,934 tokens/s | 3,327 tokens/s | 1.13x |
| DeepSeek V4.1 Flash 1214, 4-bit experts, rest 16-bit | 8 x B200 | generation | 67.5 tokens/s | 66.9 tokens/s | 0.99x |
| DeepSeek V4.1 Flash 1214, 4-bit experts, rest 16-bit | 8 x B200 | perplexity | 1.8400 | 1.8402 | 0.0 % |
| Kimi K3.1 Pro, MXFP4 | 8 x B300 | clean build of llama.cpp | 176 s | 30.2 s | **6x** |
| Kimi K3.1 Pro, MXFP4 | 8 x B300 | prompt, 512 tokens | 202 tokens/s | 193 tokens/s | 0.95x |
| Kimi K3.1 Pro, MXFP4 | 8 x B300 | prompt, 2,048 tokens | 287 tokens/s | 278 tokens/s | 0.97x |
| Kimi K3.1 Pro, MXFP4 | 8 x B300 | generation | 18.7 tokens/s | 18.6 tokens/s | 1.00x |
| Kimi K3.1 Pro, MXFP4 | 8 x B300 | perplexity | 1.9724 | 1.9717 | 0.0 % |
