// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "plugin/plugin.h"

namespace Ftl::Plugin {

struct Emitted {
    const Plugin* plugin;
    String path;
    String bytes;
    Pos at;
};

void run_emitters(const Vec<const Plugin*>& emitters, const Program& p, Vec<Emitted>& out);
void write_outputs(const String& dir, const Vec<Emitted>& files, bool trace, Vec<String>& written);

}
