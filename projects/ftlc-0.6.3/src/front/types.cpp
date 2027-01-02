// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/ast.h"
#include "front/lexer.h"

namespace Ftl {

void* AstArena::refill(usize size, usize align) {
    usize chunk = size + align > arena_chunk_size ? size + align : arena_chunk_size;
    void* m = new_arena_chunk(chunk);
    chunks.push_back({m, chunk});
    cur = reinterpret_cast<usize>(m);
    end = cur + chunk;
    usize p = (cur + align - 1) & ~(align - 1);
    cur = p + size;
    return reinterpret_cast<void*>(p);
}
void release_ast() {
    for (auto [m, n] : ast_arena.chunks) release_arena_chunk(m, n);
    ast_arena = AstArena{};
}
Vec<Expr*>* Expr::copy_list(const Vec<Expr*>& v) { return new (ast_alloc(sizeof(Vec<Expr*>), alignof(Vec<Expr*>))) Vec<Expr*>(v); }
Vec<Expr*>& Expr::args_slow() {
    if (!has_args(kind)) return no_args();
    return *(list = new (ast_alloc(sizeof(Vec<Expr*>), alignof(Vec<Expr*>))) Vec<Expr*>());
}
Vec<Stmt*>& Stmt::list_slow() {
    if (!has_list(kind)) return no_list();
    items = new (ast_alloc(sizeof(Vec<Stmt*>), alignof(Vec<Stmt*>))) Vec<Stmt*>();
    items->reserve(4);
    return *items;
}
bool Type::empty_class() const {
    if (!is_struct() || sd->polymorphic || sd->is_union || !sd->vbases.empty() || sd->lib_base || sd->is_closure)
        return false;
    for (const auto& [i, w] : sd->unnamed_bits)
        if (w) return false;
    for (const Field& f : sd->fields)
        if (!f.zero_size) return false;
    return std::ranges::all_of(sd->bases, [](const BaseSpec& b) { return b.ty->empty_class(); });
}
static thread_local bool walk_saw_incomplete_class = false;

bool Type::needs_zero_init() const {
    if (is_owning()) return true;
    if (kind == TypeKind::Array) return base->needs_zero_init();
    if (is_struct()) {
        if (u8 m = __atomic_load_n(&sd->nzi_memo, __ATOMIC_RELAXED)) return m == 2;
        static thread_local Vec<const StructDef*> walking;
        if (walking.size() > 1000 || contains(walking, sd))
            return walk_saw_incomplete_class = true, false;
        walking.push_back(sd);
        bool outer_unsure = walk_saw_incomplete_class;
        walk_saw_incomplete_class = !sd->complete;
        bool needs = any_of(sd->fields, [](const Field& f) { return f.ty->needs_zero_init(); })
            || any_of(sd->bases, [](const BaseSpec& b) { return b.ty->needs_zero_init(); });
        if (!walk_saw_incomplete_class) __atomic_store_n(&sd->nzi_memo, u8(needs ? 2 : 1), __ATOMIC_RELAXED);
        walk_saw_incomplete_class |= outer_unsure;
        walking.pop_back();
        return needs;
    }
    return false;
}

static i64 compare_scalars(const Type* t, i64 budget) {
    if (budget < 0) return budget;
    if (t->kind == TypeKind::Array) {
        if (t->count <= 0 || !t->base->size) return budget - 1;
        i64 one = budget / t->count + 1;
        return budget - (one - compare_scalars(t->base, one)) * t->count;
    }
    if (!t->is_struct() || !t->sd->default_cmp) return budget - 1;
    budget -= 1;
    for (const BaseSpec& b : t->sd->bases) budget = compare_scalars(b.ty, budget);
    for (const Field& f : t->sd->fields)
        if (f.name) budget = compare_scalars(f.ty, budget);
    return budget;
}
bool Type::compare_unrolls_within(i64 budget) const { return compare_scalars(this, budget) >= 0; }

static u64 owning_bytes(const Type* t, u32 depth) {
    if (depth > 64) return walk_saw_incomplete_class = true, t->size;
    if (u32 m = __atomic_load_n(&t->sd->ob_memo, __ATOMIC_RELAXED); m != UINT32_MAX) return m;
    bool outer_unsure = walk_saw_incomplete_class;
    walk_saw_incomplete_class = !t->sd->complete;
    u64 n = 0;
    for (const BaseSpec& b : t->sd->bases)
        if (b.ty->needs_zero_init()) n += b.ty->zero_parts() ? owning_bytes(b.ty, depth + 1) : b.ty->size;
    for (const Field& f : t->sd->fields)
        if (f.ty->needs_zero_init())
            n += !f.variant && f.ty->zero_parts() ? owning_bytes(f.ty, depth + 1) : f.ty->size;
    if (!walk_saw_incomplete_class && n < UINT32_MAX)
        __atomic_store_n(&t->sd->ob_memo, u32(n), __ATOMIC_RELAXED);
    walk_saw_incomplete_class |= outer_unsure;
    return n;
}

bool Type::zero_parts() const {
    if (!is_struct() || sd->is_union || !sd->vbases.empty() || size <= 128 || !needs_zero_init()) return false;
    if (u8 m = __atomic_load_n(&sd->zp_memo, __ATOMIC_RELAXED)) return m == 2;
    static thread_local u32 nesting = 0;
    if (nesting > 64) return walk_saw_incomplete_class = true, false;
    ++nesting;
    bool outer_unsure = walk_saw_incomplete_class;
    walk_saw_incomplete_class = !sd->complete;
    bool parts = owning_bytes(this, 0) * 2 < size;
    if (!walk_saw_incomplete_class) __atomic_store_n(&sd->zp_memo, u8(parts ? 2 : 1), __ATOMIC_RELAXED);
    walk_saw_incomplete_class |= outer_unsure;
    --nesting;
    return parts;
}

bool obj_vol(const Expr* e) {
    switch (e->kind) {
        case ExprKind::Var: return e->var->ty->kind != TypeKind::Ref && (e->var->cv & Var::obj_vol);
        case ExprKind::Deref: {
            if (e->a->kind == ExprKind::AddrOf && obj_vol(e->a->a)) return true;
            const Expr* q = e->a->kind == ExprKind::Add || e->a->kind == ExprKind::Sub ? e->a->a : e->a;
            if (q->kind == ExprKind::AddrOf && q->a->ty->kind == TypeKind::Array && obj_vol(q->a)) return true;
            return points_to_vol(e->a);
        }
        case ExprKind::Member: {
#if FTLC_CUDA
            if ((e->ty->cv & Type::cv_volatile) || obj_vol(e->a)) return true;
#else
            if (obj_vol(e->a)) return true;
#endif
            if (!e->a->ty->is_class() || !e->a->ty->sd->has_volatile) return false;
#if FTLC_CUDA
            bool vol = false, plain = false;
#endif
            for (const Field& f : e->a->ty->sd->fields)
#if FTLC_CUDA
                if (f.offset == e->ival && Types::unqual(f.ty) == Types::unqual(e->ty)) (f.is_volatile ? vol : plain) = true;
            return vol && (!plain || e->ty->vol);
#else
                if (f.is_volatile && f.offset == e->ival) return true;
            return false;
#endif
        }
        case ExprKind::Comma: return obj_vol(e->b);
        default: return false;
    }
}
bool points_to_vol(const Expr* p) {
    if (p->kind == ExprKind::Var && p->var->ty->kind == TypeKind::Ref)
        return ((p->var->ty->pcv | p->var->ty->base->cv) & Type::cv_volatile) || (p->var->cv & Var::obj_vol);
    if (p->ty->kind == TypeKind::Ref) return (p->ty->pcv | p->ty->base->cv) & Type::cv_volatile;
    if (p->ty->kind == TypeKind::Ptr) return !p->ty->mem_of && !p->ty->nullp && (Types::pointee_cv(p->ty) & Type::cv_volatile);
    switch (p->kind) {
        case ExprKind::Var: return p->var->ty->kind == TypeKind::Array && (p->var->cv & Var::obj_vol);
        case ExprKind::Comma: return points_to_vol(p->b);
        default: return false;
    }
}

String ubsan_type_name(const Type* t, bool cxx) {
    switch (t->kind) {
        case TypeKind::Bool: return cxx ? "bool" : "_Bool";
        case TypeKind::Char: return t->alt == 1 ? "signed char" : "char";
        case TypeKind::UChar: return "unsigned char";
        case TypeKind::Short: return "short int";
        case TypeKind::UShort: return "short unsigned int";
        case TypeKind::Int: return "int";
        case TypeKind::UInt: return "unsigned int";
        case TypeKind::Long: return t->alt == 2 ? "long long int" : "long int";
        case TypeKind::ULong: return t->alt == 2 ? "long long unsigned int" : "long unsigned int";
        case TypeKind::Float: return "float";
        case TypeKind::Double: return "double";
        case TypeKind::Ptr: return ubsan_type_name(t->base, cxx) + " *";
        case TypeKind::Array: {
            String dims;
            for (; t->kind == TypeKind::Array; t = t->base) dims += "[" + std::to_string(t->count) + "]";
            return ubsan_type_name(t, cxx) + " " + dims;
        }
        case TypeKind::Struct:
            if (t->sd) {
                String n = t->sd->is_union ? "union " : "struct ";
                append_shown_name(n, interner().name(t->sd->name));
                return n;
            }
            return "struct";
        default: return "void";
    }
}

namespace Types {

Type *void_type, *bool_type, *char_type, *uchar_type, *short_type, *ushort_type, *int_type, *uint_type, *long_type,
    *ulong_type, *float_type, *double_type;
Type *string_type, *char_ptr_type, *nullptr_type;
Type *char8_type, *char16_type, *char32_type, *wchar_type;
Type *schar_type, *llong_type, *ullong_type, *ldouble_type, *float32_type, *float64_type, *float32x_type;

static Type* basic(TypeKind k, u32 size) {
    Type* t = arena().make<Type>();
    t->kind = k;
    t->size = size;
    t->align = size ? size : 1;
    return t;
}

void init() {
    if (void_type) return;
    void_type = basic(TypeKind::Void, 0);
    bool_type = basic(TypeKind::Bool, 1);
    char_type = basic(TypeKind::Char, 1);
    uchar_type = basic(TypeKind::UChar, 1);
    short_type = basic(TypeKind::Short, 2);
    ushort_type = basic(TypeKind::UShort, 2);
    int_type = basic(TypeKind::Int, 4);
    uint_type = basic(TypeKind::UInt, 4);
    static_assert(target_long_size == 8, "long_type is the 64-bit kind on every target (wasm32: 4-byte pointers only)");
    long_type = basic(TypeKind::Long, target_long_size);
    ulong_type = basic(TypeKind::ULong, target_long_size);
    float_type = basic(TypeKind::Float, 4);
    double_type = basic(TypeKind::Double, 8);
    string_type = basic(TypeKind::Struct, 0);
    string_type->std_string = true;
    string_type->sd = arena().make<StructDef>();
    string_type->sd->name = interner().intern("basic_string");
    string_type->sd->std_string = true;
    string_type->sd->complete = true;
    string_type->sd->pod_layout = false;
    string_type->sd->hidden_fields = true;
    char_ptr_type = ptr(char_type);
    nullptr_type = basic(TypeKind::Ptr, target_ptr_size);
    nullptr_type->base = void_type;
    nullptr_type->nullp = true;
    char8_type = basic(TypeKind::UChar, 1);
    char8_type->chr = 1;
    char16_type = basic(TypeKind::UShort, 2);
    char16_type->chr = 2;
    char32_type = basic(TypeKind::UInt, 4);
    char32_type->chr = 3;
    wchar_type = basic(arch_info.wchar_signed ? TypeKind::Int : TypeKind::UInt, 4);
    wchar_type->chr = 4;
    schar_type = basic(TypeKind::Char, 1);
    schar_type->alt = 1;
    llong_type = basic(TypeKind::Long, 8);
    llong_type->alt = 2;
    ullong_type = basic(TypeKind::ULong, 8);
    ullong_type->alt = 2;
    ldouble_type = basic(TypeKind::Double, target_long_double_size);
    ldouble_type->align = target_long_double_size;
    ldouble_type->alt = 1;
    float32_type = basic(TypeKind::Float, 4);
    float64_type = basic(TypeKind::Double, 8);
    float32x_type = basic(TypeKind::Double, 8);
    float32_type->alt = float64_type->alt = 2;
    float32x_type->alt = 3;
}

Type* ptr(Type* base) {
    if (base->ptr_cache) return base->ptr_cache;
    Type* t = basic(TypeKind::Ptr, target_ptr_size);
    t->base = unqual(base);
    t->pcv = base->cv;
    base->ptr_cache = t;
    return t;
}

Type* ref(Type* base) {
    Type* t = basic(TypeKind::Ref, target_ptr_size);
    t->base = unqual(base);
    t->pcv = base->cv;
    const Type* e = base->elem();
    if (base->kind == TypeKind::Array && e->cv) {
        t->pcv = e->cv;
        t->base = unqual_elems(base);
    }
    return t;
}

Type* unqual_elems(Type* a) {
    return a->kind == TypeKind::Array ? array(unqual_elems(a->base), a->count) : unqual(a);
}

static Vec<Type*>& open_arrays() {
    static Vec<Type*> open;
    return open;
}
static void note_if_open(Type* a) {
    if (!a->base->size && a->count > 0 && (a->base->is_struct() || a->base->kind == TypeKind::Array))
        open_arrays().push_back(a);
}
Type* qual(Type* t, u8 cv) {
    if (!cv || (t->cv & cv) == cv || t->kind == TypeKind::Ref || t->kind == TypeKind::Func) return t;
    if (t->kind == TypeKind::Array && !t->cv) {
        Type* b = qual(t->base, cv);
        if (b == t->base) return t;
        Type* a = arena().make<Type>();
        *a = *t;
        a->ptr_cache = nullptr;
        a->quals = nullptr;
        a->base = b;
        note_if_open(a);
        return a;
    }
    Type* u = unqual(t);
    cv |= t->cv;
    for (Type* q = u->quals; q; q = q->quals)
        if (q->cv == cv) return q;
    Type* q = arena().make<Type>();
    *q = *u;
    q->ptr_cache = nullptr;
    q->cv = cv;
    q->unq = u;
    q->quals = u->quals;
    u->quals = q;
    return q;
}

void sync_quals(Type* u) {
    for (Type* q = u->quals; q;) {
        Type* next = q->quals;
        Type* pc = q->ptr_cache;
        u8 cv = q->cv;
        *q = *u;
        q->ptr_cache = pc;
        q->cv = cv;
        q->unq = u;
        q->quals = next;
        q = next;
    }
}

Type* array(Type* base, i64 count) {
    Type* t = basic(TypeKind::Array, u32(base->size * (count < 0 ? 0 : count)));
    t->align = base->align;
    t->base = base;
    t->count = count;
    note_if_open(t);
    return t;
}
Type* complete_arrays() {
    Type* big = nullptr;
    erase_if(open_arrays(), [&](Type* a) {
        if (!a->base->size) return false;
        u64 sz = u64{a->base->size} * u64(a->count);
        if (sz > 0xFFFFFFFF && !big) big = a;
        a->size = u32(sz);
        a->align = a->base->align;
        if (a->quals) sync_quals(a);
        return true;
    });
    return big;
}

static u32 vector_size = 0, vector_align = 1;
void adopt_container_layouts(const Type* str, const Type* vec) {
    string_type->size = str->size;
    string_type->align = str->align;
    string_type->sd->fields = str->sd->fields;
    string_type->sd->field_index_n = 0;
    for (const Field& f : str->sd->fields) mark_member_name(f.name);
    string_type->sd->dsize = string_type->sd->nvsize = str->size;
    sync_quals(string_type);
    vector_size = vec->size;
    vector_align = vec->align;
}

static UnorderedMap<Type*, Type*>& vector_made() {
    static UnorderedMap<Type*, Type*> made;
    return made;
}
bool has_vector(Type* elem) { return vector_made().contains(unqual(elem)); }
Type* vector(Type* elem) {
    UnorderedMap<Type*, Type*>& made = vector_made();
    elem = unqual(elem);
    Type*& t = made[elem];
    if (t) return t;
    t = basic(TypeKind::Struct, vector_size);
    t->align = vector_align;
    t->base = elem;
    t->std_vector = true;
    auto* sd = arena().make<StructDef>();
    sd->name = interner().intern("vector");
    sd->std_vector = true;
    sd->complete = true;
    sd->pod_layout = false;
    sd->hidden_fields = true;
    sd->dsize = sd->nvsize = vector_size;
    sd->fields.push_back(Field(interner().intern("__data"), ptr(elem), 0));
    sd->fields.push_back(Field(interner().intern("__size"), long_type, 8));
    sd->fields.push_back(Field(interner().intern("__cap"), long_type, 16));
    for (const Field& f : sd->fields) mark_member_name(f.name);
    t->sd = sd;
    return t;
}

Type* func(Type* ret, ThinVec<Type*> params, bool variadic) {
    Type* t = basic(TypeKind::Func, 0);
    t->base = ret;
    t->params = std::move(params);
    for (Type*& p : t->params) {
        p = unqual(p);
        if (Type* e = p->kind == TypeKind::Ref ? unqual(p->base) : p; e->is_enum) e->param_named = true;
    }
    t->variadic = variadic;
    return t;
}

String signature(const Func* f, bool shown) {
    String s(interner().name(f->name));
    s += '(';
    for (usize i = f->hidden; i < f->ty->params.size(); ++i) {
        if (i > f->hidden) s += ", ";
        Type* pt = f->ty->params[i];
        if (shown && pt->kind == TypeKind::Ref && pt->copy_in) pt = pt->base;
        String t = str(pt);
        if (pt->kind == TypeKind::Ref && pt->rref && !pt->copy_in) t += "&";
        for (usize k; (k = t.find("struct ")) != String::npos;) t.erase(k, 7);
        u8 cv = f->param_cv.size() == f->ty->params.size() ? f->param_cv[i] : 0;
        if (!pt->pcv
            && ((pt->kind == TypeKind::Ptr && (cv & Var::pointee_const)) || (pt->kind == TypeKind::Ref && (cv & Var::obj_const))))
            t = "const " + t;
        s += t;
    }
    if (f->ty->variadic) s += f->ty->params.size() > f->hidden ? ", ..." : "...";
    return s + ")";
}

static String cv_suffix(u8 cv) { return String(cv & 1 ? " const" : "") + (cv & 2 ? " volatile" : ""); }

static String take_dims(const Type*& t) {
    String dims;
    for (; t->kind == TypeKind::Array; t = t->base)
        dims += "[" + (t->count >= 0 ? std::to_string(t->count) : String()) + "]";
    return dims;
}

static String gxx_type(const Type* t, u8 cv = 0) {
    cv |= t->cv;
    if (t->cv) t = t->unq;
    const char* q = cv == 3 ? "const volatile " : cv == 1 ? "const " : cv ? "volatile " : "";
    if (t->mem_of && t->mem_of->is_struct() && t->base) {
        String cls = display(t->mem_of) + "::*";
        if (t->kind != TypeKind::Ptr) return gxx_type(t->base) + " " + cls + cv_suffix(cv);
        const Type* fn = t->base;
        if (fn->kind != TypeKind::Func || fn->params.empty()) return display(t);
        String r = gxx_type(fn->base) + " (" + cls + ")(";
        for (usize i = 1; i < fn->params.size(); ++i) r += (i > 1 ? ", " : "") + gxx_type(fn->params[i]);
        if (fn->variadic) r += fn->params.size() > 1 ? ", ..." : "...";
        return r + ")" + cv_suffix(t->pcv) + (fn->nx ? " noexcept" : "") + cv_suffix(cv);
    }
    switch (t->chr ? TypeKind::Void : t->vkind()) {
        case TypeKind::Array: {
            String d = take_dims(t);
            return gxx_type(t, cv) + " " + d;
        }
        case TypeKind::Short: return String(q) + "short int";
        case TypeKind::UShort: return String(q) + "short unsigned int";
        case TypeKind::Long: return String(q) + (t->alt ? "long long int" : "long int");
        case TypeKind::ULong: return String(q) + (t->alt ? "long long unsigned int" : "long unsigned int");
        case TypeKind::Ptr:
        case TypeKind::Ref:
            if (t->nullp || t->base->kind == TypeKind::Func) break;
            if (t->copy_in) return gxx_type(t->base);
            {
                String decl;
                const Type* p = t;
                u8 pc = cv;
                for (; (p->kind == TypeKind::Ptr || p->kind == TypeKind::Ref) && !p->nullp && !p->copy_in;
                     pc = p->pcv | p->base->cv, p = p->base->cv ? p->base->unq : p->base)
                    decl = (p->kind == TypeKind::Ptr ? "*" : p->rref ? "&&" : "&") + cv_suffix(pc) + decl;
                if (p->kind == TypeKind::Array) {
                    String d = take_dims(p);
                    return gxx_type(p, pc) + " (" + decl + ")" + d;
                }
            }
            return gxx_type(t->base, t->pcv) + (t->kind == TypeKind::Ptr ? "*" : t->rref ? "&&" : "&") + cv_suffix(cv);
        case TypeKind::Struct:
            if (t->is_vector()) break;
            if (StringView n = interner().name(t->sd->name);
                n == "__ftl_ld" || ((n == "__ftl_i128" || n == "__ftl_u128") && !t->bitw))
                return String(q) + (n[6] == 'l' ? "long double" : n[6] == 'i' ? "__int128" : "__int128 unsigned");
            return String(q) + (struct_display ? struct_display(t) : String(interner().name(t->sd->name)));
        default: break;
    }
    return String(q) + display(t);
}

String gxx_display(const Type* t) { return gxx_type(t); }

usize unnamed_ns(const String& s, usize from, usize& e) {
    for (usize a = s.find('(', from); a != String::npos; a = s.find('(', a + 1)) {
        usize q = a + 1;
        auto digits = [&] {
            usize b = q;
            while (q < s.size() && s[q] >= '0' && s[q] <= '9') ++q;
            return q > b;
        };
        if (s.compare(q, 2, "tu") == 0 && (q += 2, digits()) && s.compare(q, 1, "-") == 0) ++q;
        else q = a + 1;
        if (s.compare(q, 9, "anonymous") == 0 && (q += 9, digits()) && q < s.size() && s[q] == ')') return e = q + 1, a;
    }
    return String::npos;
}

void gxx_anon(String& s, const char* as) {
    for (usize a = 0, e; (a = unnamed_ns(s, a, e)) != String::npos; a += std::strlen(as)) s.replace(a, e - a, as);
}

String pretty_function(const Func* f, const Func* outer, const String& decl, const String& decl_ret) {
    if (!f) return String();
    StringView n = interner().name(f->name);
    if (n.starts_with("__ftl_")) return String();
    auto params = [](const Func* g) {
        String s = "(";
        for (usize i = g->hidden; i < g->ty->params.size(); ++i) {
            const Type* pt = g->ty->params[i];
            u8 cv = g->param_cv.size() == g->ty->params.size() ? g->param_cv[i] : 0;
            bool c = pt->is_ptr() && !Types::pointee_cv(pt)
                && (cv & (pt->kind == TypeKind::Ptr ? Var::pointee_const : Var::obj_const));
            s += String(i > g->hidden ? ", " : "") + (c ? "const " : "") + gxx_type(pt);
        }
        if (g->ty->variadic) s += g->ty->params.size() > g->hidden ? ", ..." : "...";
        return s + ")";
    };
    if (f->cls && f->cls->sd->is_closure)
        return (outer ? String(interner().name(outer->name)) + params(outer) + "::" : String()) + "<lambda" + params(f)
            + ">" + (f->mutable_lambda ? " mutable" : "");
    String s = f->is_static && f->cls ? "static " : f->is_virtual ? "virtual " : "";
    if (f->constexpr_kind == 2) s += "constexpr ";
    const Type* ret = f->ty->base;
    if (f->hidden && !f->params.empty() && f->ty->params[0]->kind == TypeKind::Ptr && ret->kind == TypeKind::Void
        && !(f->cls && !f->is_static && f->hidden == 1))
        ret = f->ty->params[0]->base;
    usize last = n.rfind("::");
    StringView un = last == StringView::npos ? n : n.substr(last + 2);
    bool conv = un.starts_with("operator ") && un != "operator new" && un != "operator delete";
    if (!f->is_ctor && !un.starts_with("~") && !conv) s += (decl.empty() && decl_ret.empty() ? gxx_type(ret) : decl_ret) + " ";
    s += decl.empty() ? String(n) + params(f) : decl;
    gxx_anon(s);
    if (f->const_method) s += " const";
    if (f->ref_qual) s += f->ref_qual == 1 ? " &" : " &&";
    return s;
}

static String with_cv(const Type* t, u8 cv, String s) {
    if (!cv) return s;
    const char* q = cv == 3 ? "const volatile" : cv == 1 ? "const" : "volatile";
    if (t->kind == TypeKind::Ptr && !t->nullp && !(t->base->kind == TypeKind::Func)) return s + " " + q;
    return String(q) + " " + s;
}

const char* scalar_str(const Type* t) {
    if (t->cv) return nullptr;
    if (t->chr) return t->chr == 1 ? "char8_t" : t->chr == 2 ? "char16_t" : t->chr == 3 ? "char32_t" : "wchar_t";
    switch (t->vkind()) {
        case TypeKind::Void: return "void";
        case TypeKind::Bool: return "bool";
        case TypeKind::Char: return t->alt ? "signed char" : "char";
        case TypeKind::UChar: return "unsigned char";
        case TypeKind::Short: return "short";
        case TypeKind::UShort: return "unsigned short";
        case TypeKind::Int: return "int";
        case TypeKind::UInt: return "unsigned int";
        case TypeKind::Long: return t->alt ? "long long" : "long";
        case TypeKind::ULong: return t->alt ? "unsigned long long" : "unsigned long";
        case TypeKind::Float: return t->alt ? "_Float32" : "float";
        case TypeKind::Double:
            return t->alt == 1 ? "long double" : t->alt == 2 ? "_Float64" : t->alt ? "_Float32x" : "double";
        default: return nullptr;
    }
}

String str(const Type* t) {
    if (t->cv) return with_cv(t->unq, t->cv, str(t->unq));
    if (t->chr) return scalar_str(t);
    if (t->is_enum && enum_display)
        if (String n = enum_display(t); !n.empty()) return n;
    if (const char* s = scalar_str(t)) return s;
    switch (t->vkind()) {
        case TypeKind::Ptr: return t->nullp ? "std::nullptr_t" : with_cv(t->base, t->pcv, str(t->base)) + "*";
        case TypeKind::Ref: return with_cv(t->base, t->pcv, str(t->base)) + "&";
        case TypeKind::Array: return str(t->base) + "[" + std::to_string(t->count) + "]";
        case TypeKind::Func: return str(t->base) + "(...)";
        case TypeKind::Struct:
            if (t->is_vector()) return "std::vector<" + str(t->base) + ">";
            return "struct " + String(interner().name(t->sd->name));
        case TypeKind::String: return "std::string";
        case TypeKind::TParam: return "<template parameter>";
        case TypeKind::Dep: return "<dependent template>";
        default: break;
    }
    return "?";
}

String (*struct_display)(const Type* t) = nullptr;
String (*enum_display)(const Type* t) = nullptr;

static String display_params(const Type* f) {
    String r;
    for (usize i = 0; i < f->params.size(); ++i) {
        const Type* p = f->params[i];
        r += (i ? ", " : "") + display(p->copy_in ? p->base : p);
    }
    if (f->variadic) r += f->params.empty() ? "..." : ", ...";
    return r;
}

String display(const Type* t) {
    if (!t) return "?";
    if (t->cv) return with_cv(t->unq, t->cv, display(t->unq));
    if (t->is_enum && enum_display)
        if (String n = enum_display(t); !n.empty()) return n;
    if (t->chr) return str(t);
    if (t->bitw && t->is_integer())
        return String(t->is_unsigned() ? "unsigned " : "") + "_BitInt(" + std::to_string(t->bitw) + ")";
    if (t->mem_of && t->kind != TypeKind::Ptr && t->base && t->mem_of->is_struct())
        return display(t->base) + " " + display(t->mem_of) + "::*";
    if (t->mem_of && t->kind == TypeKind::Ptr && t->base && t->base->kind == TypeKind::Func && !t->base->params.empty()
        && t->mem_of->is_struct())
        return gxx_type(t);
    switch (t->vkind()) {
        case TypeKind::Ptr:
            if (t->nullp) return "std::nullptr_t";
            if (t->base->kind == TypeKind::Func)
                return display(t->base->base) + " (*)(" + display_params(t->base) + (t->base->nx ? ") noexcept" : ")");
        {
            u8 cv = t->pcv | (t->const_pointee ? Type::cv_const : 0) | (t->base->vol ? Type::cv_volatile : 0);
            const Type* b = t->base;
            if (b->kind == TypeKind::Array) {
                String s = display(b);
                if (cv) s = (cv == 3 ? "const volatile " : cv == 1 ? "const " : "volatile ") + s;
                usize at = s.find('[');
                return at == String::npos ? s + "*" : s.substr(0, at) + " (*)" + s.substr(at);
            }
            String s = display(b);
            if (usize at = s.find("(*"); b->kind == TypeKind::Ptr && !b->mem_of && at != String::npos
                && (b->base->kind == TypeKind::Array || b->base->kind == TypeKind::Func))
                return s.insert(at + 2, cv_suffix(cv) + "*");
            return with_cv(b, cv, s) + "*";
        }
        case TypeKind::Ref:
            if (t->base->kind == TypeKind::Func)
                return display(t->base->base) + (t->rref ? " (&&)(" : " (&)(") + display_params(t->base)
                       + (t->base->nx ? ") noexcept" : ")");
            if (t->base->kind == TypeKind::Ptr && !t->base->nullp && t->base->base->kind == TypeKind::Func) {
                String r = with_cv(t->base, t->pcv, display(t->base));
                if (usize at = r.find("(*)"); at != String::npos && !t->base->cv && !t->pcv)
                    return r.insert(at + 2, t->rref ? "&&" : "&");
                return r + (t->rref ? "&&" : "&");
            }
            return with_cv(t->base, t->pcv, display(t->base)) + (t->rref ? "&&" : "&");
        case TypeKind::Array: {
            String dims = take_dims(t);
            return display(t) + dims;
        }
        case TypeKind::Func: {
            String r = display(t->base) + "(" + display_params(t);
            r += ')';
            if (t->fn_const) r += " const";
            if (t->fn_vol) r += " volatile";
            if (t->mref) r += t->mref == 1 ? " &" : " &&";
            return r + (t->nx ? " noexcept" : "");
        }
        case TypeKind::Struct:
            if (t->is_vector()) return "std::vector<" + display(t->base) + ">";
            if (struct_display) return struct_display(t);
            return "struct " + String(interner().name(t->sd->name));
        case TypeKind::TParam: return "<template parameter>";
        case TypeKind::Dep: return "<dependent template>";
        default: return str(t);
    }
}

}
}
