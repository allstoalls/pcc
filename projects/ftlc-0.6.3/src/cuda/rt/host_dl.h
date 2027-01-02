// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

namespace hostdl {

bool start();
const char* error();
void* open(const char* library);
void* symbol(void* library, const char* name);
long call(void* fn, const long* args, int n);
unsigned long thread_pointer();

template <class... A> long invoke(void* fn, A... a) {
    long args[] = {(long)a..., 0};
    return call(fn, args, (int)sizeof...(a));
}

}
