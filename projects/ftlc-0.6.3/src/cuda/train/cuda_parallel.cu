// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cub/cub.cuh>
#include <thrust/device_vector.h>
#include <thrust/reduce.h>
#include <thrust/scan.h>
#include <thrust/sort.h>
template <class T> void parallel(T* p, T* q) {
    thrust::device_vector<T> v(9), w(9);
    thrust::device_vector<int> n(9);
    thrust::sort(v.begin(), v.end());
    thrust::sort_by_key(v.begin(), v.end(), n.begin());
    thrust::reduce(v.begin(), v.end());
    thrust::exclusive_scan(v.begin(), v.end(), w.begin()), thrust::inclusive_scan(v.begin(), v.end(), w.begin());
    size_t bytes = 0;
    cub::DeviceReduce::Sum(nullptr, bytes, p, q, 9);
    cub::DeviceReduce::Max(nullptr, bytes, p, q, 9), cub::DeviceReduce::Min(nullptr, bytes, p, q, 9);
    cub::DeviceScan::ExclusiveSum(nullptr, bytes, p, q, 9), cub::DeviceScan::InclusiveSum(nullptr, bytes, p, q, 9);
    cub::DeviceRadixSort::SortKeys(nullptr, bytes, p, q, 9);
}
int main() {
    int* i = nullptr;
    unsigned* u = nullptr;
    float* f = nullptr;
    double* d = nullptr;
    parallel(i, i), parallel(u, u), parallel(f, f), parallel(d, d);
}
