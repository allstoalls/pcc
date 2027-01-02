// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/front/cuda.h"
#include "front/parser_impl.h"

namespace Ftl {

static void mark_integers(const Type* t, u32 at, bool (&integer)[2]) {
    if (t->kind == TypeKind::Array)
        for (i64 i = 0; i < t->count; ++i) mark_integers(t->base, at + u32(i) * t->base->size, integer);
    else if (t->is_struct())
        for (const Field& f : t->sd->fields) mark_integers(f.ty, at + f.offset, integer);
    else if (!t->is_float()) integer[at / 8] = true;
}
static String with_class_bytes(const Type* fn) {
    static constexpr const char* ints[] = {"rdi", "rsi", "rdx", "rcx", "r8", "r9"};
    String saved, moved;
    for (int i = 0; i < 6; ++i) saved += std::format(" mov %{}, {}(%rbp)\n", ints[i], -8 * (i + 1));
    for (int i = 0; i < 8; ++i) saved += std::format(" movsd %xmm{}, {}(%rbp)\n", i, -8 * (i + 7));
    usize ints_in = 0, floats_in = 0, stack_in = 0, ints_out = 0, floats_out = 0, stack_out = 0;
    for (const Type* p : fn->params) {
        const bool by_value = p->kind == TypeKind::Ref && p->copy_in;
        const bool in_float = p->is_float();
        const bool in_register = in_float ? floats_in < 8 : ints_in < 6;
        const i64 from = !in_register ? 16 + 8 * i64(stack_in++)
            : in_float                ? -8 * i64(floats_in++ + 7)
                                      : -8 * i64(ints_in++ + 1);
        const usize parts = by_value ? (p->base->size + 7) / 8 : 1;
        bool integer[2] = {!in_float, false};
        if (by_value && parts <= 2) integer[0] = false, mark_integers(p->base, 0, integer);
        const usize need_ints = parts > 2 ? 0 : usize(integer[0]) + integer[1];
        const usize need_floats = parts > 2 ? 0 : parts - need_ints;
        const bool on_stack = parts > 2 || ints_out + need_ints > 6 || floats_out + need_floats > 8;
        if (on_stack && by_value && p->base->align > 8) stack_out += stack_out % 2;
        if (by_value) moved += std::format(" mov {}(%rbp), %r11\n", from);
        for (usize k = 0; k < parts; ++k) {
            const String at = by_value ? std::format("{}(%r11)", 8 * k) : std::format("{}(%rbp)", from);
            if (on_stack) moved += std::format(" mov {}, %rax\n mov %rax, {}(%rsp)\n", at, 8 * stack_out++);
            else if (integer[k]) moved += std::format(" mov {}, %{}\n", at, ints[ints_out++]);
            else moved += std::format(" movsd {}, %xmm{}\n", at, floats_out++);
        }
    }
    return std::format(" push %rbp\n mov %rsp, %rbp\n sub ${}, %rsp\n", 112 + (stack_out + 1) / 2 * 16) + saved + moved;
}
static u32 function_registers(const Type* fn) {
    auto code = [](const Type* t) { return t->kind == TypeKind::Ptr && t->base->kind == TypeKind::Func; };
    u32 found = 0, at = 0;
    for (const Type* p : fn->params) {
        if (p->is_float()) continue;
        if (p->kind == TypeKind::Ref && p->copy_in) return 0;
        const bool code_in_class = p->kind == TypeKind::Ptr && p->base->is_struct() && p->base->sd
            && std::ranges::any_of(p->base->sd->fields, code, &Field::ty);
        if (at < 6 && (code(p) || code_in_class)) found |= 1u << at;
        ++at;
    }
    return found;
}
void Parser::place_library_stubs() {
    String text, slots;
    for (const auto& [n, f] : missing_c_functions()) {
        const bool cufftw = Cuda::in_toolkit_header(f->loc, "cufftw") && Cuda::from_nvidia("cufft");
        if (!cufftw && !Cuda::from_nvidia(n)) continue;
        if (Cuda::library_functions.empty()) Cuda::read_libraries();
        auto it = Cuda::library_functions.find(String(n));
        if (it == Cuda::library_functions.end()) continue;
        const String slot = "__ftl_slot_" + String(n);
        const bool classes = std::ranges::any_of(f->ty->params, [](const Type* p) {
            return p->kind == TypeKind::Ref && p->copy_in;
        });
        text += std::format(".globl {0}\n{0}:\n{1} lea {2}(%rip), %r10\n {3}", n,
                            classes ? with_class_bytes(f->ty) : String(), slot,
                            classes ? "call __ftl_library_gate\n leave\n ret\n" : "jmp __ftl_library_gate\n");
        slots += std::format("{}: .quad 0, {}\n .asciz \"{}\"\n .asciz \"{}\"\n", slot, function_registers(f->ty),
                             it->second, n);
    }
    if (text.empty()) return;
    const usize from = asm_files_.size();
    assemble_file_scope(".text\n" + text + ".data\n" + slots, {}, false);
    converts_classes_ = true;
    define_asm_functions(from);
    converts_classes_ = false;
}

void Parser::place_cuda_stubs() {
    cuda_stubs_ = false;
    const UnorderedMap<StringView, const Func*> used = missing_c_functions();
    const Cuda::EmbeddedFile* names = Cuda::embedded_file(String(Cuda::embedded_root) + "stubs.names");
    if (!names) fatal("internal: no list of the CUDA runtime's functions");
    String text;
    u32 number = 0;
    for (const char *p = names->text, *end = p + names->size; p < end; ++number) {
        const char* e = static_cast<const char*>(std::memchr(p, '\n', static_cast<usize>(end - p)));
        if (StringView n(p, static_cast<usize>(e - p)); used.contains(n))
            text += std::format(".globl {0}\n{0}: mov ${1}, %eax\n jmp __ftl_cuda_gate\n", n, number);
        p = e + 1;
    }
    if (text.empty()) return;
    text.insert(0, ".text\n");
    const SrcLoc loc = cuda_stubs_loc_;
    const usize from = asm_files_.size();
    assemble_file_scope(std::move(text), loc, false);
    define_asm_functions(from);
}

Func* Parser::device_library_target(Func* f) {
    StringView n = interner().name(f->name);
    if (usize q = n.rfind(':'); q != StringView::npos) n.remove_prefix(q + 1);
    const bool nvvm = n.starts_with("__nvvm_");
    if (!nvvm && !n.starts_with("__nv_")) return nullptr;
    auto alike = [](const Type* a, const Type* b) {
        return a->size == b->size && a->is_float() == b->is_float() && a->is_ptr() == b->is_ptr();
    };
    for (const String& name : {String(n.substr(nvvm ? 0 : 5)), "__" + String(n.substr(5))}) {
        const Entry* e = lookup_in(0, interner().intern(name));
        Func* g = nullptr;
        if (e && e->kind == EntryKind::Func) g = static_cast<Func*>(e->p);
        if (e && e->kind == EntryKind::Template) g = static_cast<TemplateDef*>(e->p)->plain;
        for (; g; g = g->next_overload) {
            if (g == f || (!g->runtime && !diag_line_in_system_header(g->loc.line))) continue;
            if (std::ranges::equal(g->ty->params, f->ty->params, alike) && alike(g->ty->base, f->ty->base)) return g;
        }
    }
    return nullptr;
}

}
