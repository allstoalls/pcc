// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>

// Written as a struct, stored as one array per field: a loop over x and vx reads only those two arrays.
struct [[soa::layout]] Boid {
    float x, y, vx, vy;
    int flock;
};

void step(soa::Vector<Boid>& boids, float dt) {
    auto x = boids.x(), y = boids.y(), vx = boids.vx(), vy = boids.vy();
    for (std::size_t i = 0; i < boids.size(); ++i) x[i] += vx[i] * dt, y[i] += vy[i] * dt;
}

int main() {
    soa::Vector<Boid> boids;
    for (int k = 0; k < 1000; ++k) boids.push_back({float(k), 0, 1, float(k % 3), k % 7});
    step(boids, 0.5f);
    boids[2].flock = 99;  // a row reads and writes like the struct
    Boid b = boids[2];
    int in_flock = 0;
    for (Boid each : std::as_const(boids)) in_flock += each.flock == 3;
    std::printf("boid 2 at (%.1f, %.1f) in flock %d; %d of %zu boids in flock 3\n", b.x, b.y, b.flock, in_flock,
                boids.size());
}
