// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cassert>
#include <cstdio>
#include <iostream>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
struct Shape {
    virtual ~Shape() = default;
    virtual double area() const = 0;
    virtual std::string name() const { return "shape"; }
};
struct Square : Shape {
    double side;
    explicit Square(double s) : side(s) {}
    double area() const override { return side * side; }
    std::string name() const override { return "square " + std::to_string(side); }
};
struct Circle : Shape {
    double r;
    explicit Circle(double x) : r(x) {}
    double area() const override { return 3.14159 * r * r; }
};
int main(int argc, char** argv) {
    assert(argc > 0);
    if (argc > 9) throw std::invalid_argument("too many arguments");
    std::vector<std::unique_ptr<Shape>> shapes;
    for (int i = 0; i < 10; i++) {
        if (i % 2) shapes.push_back(std::make_unique<Square>(i));
        else shapes.push_back(std::make_unique<Circle>(i));
    }
    std::map<std::string, int> counts;
    double total = 0;
    for (auto& s : shapes) {
        total += s->area();
        counts[s->name()]++;
    }
    std::vector<std::string> args(argv, argv + argc);
    for (auto& a : args) std::cout << a.size() << ' ' << a << '\n';
    std::cout << "total " << total << ' ' << counts.size() << ' ' << static_cast<long>(total) << ' ' << -argc << ' '
              << static_cast<unsigned long long>(total) << ' ' << true << std::endl;
    std::printf("%d\n", argc);
    if (total < 0) std::exit(2);
    return 0;
}
