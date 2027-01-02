// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cuda_runtime.h>
#include <stdio.h>
#include <stdlib.h>
__global__ void add(int* a, int n) {
    if (blockIdx.x * blockDim.x + threadIdx.x < n) a[blockIdx.x * blockDim.x + threadIdx.x] += 1;
}
int main() {
    int n = 1000, *d, *h = (int*)calloc(n, sizeof(int));
    cudaMalloc(&d, n * sizeof(int));
    cudaMemcpy(d, h, n * sizeof(int), cudaMemcpyHostToDevice);
    add<<<4, 256>>>(d, n);
    cudaMemcpy(h, d, n * sizeof(int), cudaMemcpyDeviceToHost);
    printf("%d\n", h[n - 1]);
    cudaFree(d), free(h);
    return cudaGetLastError();
}
