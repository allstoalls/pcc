// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cuda_runtime.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>
__global__ void scale(float* a, float s, int n) {
    for (int i = blockIdx.x * blockDim.x + threadIdx.x; i < n; i += gridDim.x * blockDim.x) a[i] = sinf(a[i]) * s;
}
#define CHECK(X) if (cudaError_t e = (X)) fprintf(stderr, "%s: %s\n", #X, cudaGetErrorString(e)), exit(1)
int main(int argc, char** argv) {
    int n = argc > 1 ? atoi(argv[1]) : 1 << 16;
    std::vector<float> h(n);
    for (int i = 0; i < n; ++i) h[i] = float(rand()) / RAND_MAX;
    float* d;
    CHECK(cudaMalloc(&d, n * sizeof(float)));
    CHECK(cudaMemcpy(d, h.data(), n * sizeof(float), cudaMemcpyHostToDevice));
    scale<<<(n + 255) / 256, 256>>>(d, 2.f, n);
    CHECK(cudaDeviceSynchronize());
    CHECK(cudaMemcpy(h.data(), d, n * sizeof(float), cudaMemcpyDeviceToHost));
    std::sort(h.begin(), h.end());
    std::printf("%f %f\n", h[0], std::fabs(h[n - 1]));
    CHECK(cudaFree(d));
}
