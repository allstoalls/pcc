// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

UnorderedMap<String, String> headers_at_first;
void note_header(const String& path) {
    if (Ftl::Cuda::on() && !path.starts_with(Ftl::Cuda::embedded_root))
        headers_at_first.try_emplace(path, Ftl::Track::stat_sig(path.c_str(), false));
}
