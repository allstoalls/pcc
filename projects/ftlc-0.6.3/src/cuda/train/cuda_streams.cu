// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cuda_runtime.h>

#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
__global__ void add(float* a, int n) {
    if (blockIdx.x * blockDim.x + threadIdx.x < n) a[blockIdx.x * blockDim.x + threadIdx.x] += 1;
}
int main(int argc, char** argv) try {
    const auto start = std::chrono::steady_clock::now();
    int n = argc > 1 ? std::stoi(argv[1]) : 1000;
    float* d = nullptr;
    if (cudaError_t e = cudaMalloc(&d, n * sizeof(float))) throw std::runtime_error(cudaGetErrorString(e));
    std::vector<float> h(n, 1);
    cudaMemcpy(d, h.data(), n * sizeof(float), cudaMemcpyHostToDevice);
    add<<<4, 256>>>(d, n);
    cudaMemcpy(h.data(), d, n * sizeof(float), cudaMemcpyDeviceToHost);
    cudaFree(d);
    std::map<std::string, double> sums;
    for (float v : h) sums["sum"] += v;
    std::ostringstream text;
    for (const auto& [name, sum] : sums) text << name << ' ' << std::setw(9) << std::fixed << std::setprecision(3) << sum << '\n';
    if (argc > 2) {
        std::ifstream in(argv[2]);
        for (std::string line; std::getline(in, line);) text << line << '\n';
        std::ofstream(argv[2]) << text.str();
    }
    const std::chrono::duration<double, std::milli> ms = std::chrono::steady_clock::now() - start;
    std::cout << text.str() << n << ' ' << size_t(n) << ' ' << 1.5f << ' ' << ms.count() << " ms" << std::endl;
} catch (const std::exception& e) {
    std::cerr << "error: " << e.what() << std::endl;
    return 1;
}
