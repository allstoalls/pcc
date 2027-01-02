// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>

// How long can a drone with a payload hover before half its battery is gone?
constexpr si::Mass drone = si`1.2 kg`;
constexpr si::Energy battery = si`60 Wh`;
constexpr si::Velocity downwash = si`5 m/s`;

constexpr si::Power hover_power(si::Mass m) { return m * si`9.81 m/s^2` * downwash; }

static_assert(hover_power(drone).in(si`W`) > 58 && hover_power(drone).in(si`W`) < 59);

int main() {
    double payload = 300;  // grams, as a scale shows them
    si::Mass total = drone + si`${payload} g`;
    si::Time half = battery / 2 / hover_power(total);
    std::printf("%.1f kg needs %.1f W: half the battery lasts %.1f min\n", total.in(si`kg`),
                hover_power(total).in(si`W`), half.in(si`min`));
}
