// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <immintrin.h>
#include <iostream>
#include <string>
#include <vector>
typedef float v4f __attribute__((vector_size(16)));
int main(int argc, char** argv) {
    std::vector<float> xs(64);
    for (size_t i = 0; i < xs.size(); i++) xs[i] = static_cast<float>(i) * 0.25f;
    __m128 acc = _mm_setzero_ps();
    for (size_t i = 0; i + 4 <= xs.size(); i += 4) acc = _mm_add_ps(acc, _mm_loadu_ps(&xs[i]));
    v4f v = {1, 2, 3, 4};
    v = v * v + 1;
    float lanes[4];
    _mm_storeu_ps(lanes, acc);
    std::string name = argv[0];
    std::cout << lanes[0] + lanes[1] + lanes[2] + lanes[3] << ' ' << v[3] << ' ' << name.size() << '\n';
}
