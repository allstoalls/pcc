// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "plugin/plugin.h"
#include "support/common.h"
#include "targets.h"

namespace Ftl {

enum class TypeKind : u8 {
    Void, Bool, Char, UChar, Short, UShort, Int, UInt, Long, ULong, Float, Double,
    Ptr, Array, Func, Struct, Ref,
    String,
    TParam, Dep,
};

struct Func;
struct StructDef;
struct Expr;
struct TemplateDef;

template <class T>
class RareBox {
    T* p_ = nullptr;

   public:
    RareBox() = default;
    RareBox(const RareBox& o) : p_(o.p_ ? arena().make<T>(*o.p_) : nullptr) {}
    RareBox& operator=(const RareBox& o) {
        if (this != &o) p_ = o.p_ ? arena().make<T>(*o.p_) : nullptr;
        return *this;
    }
    [[gnu::always_inline]] const T& get() const {
        static const T none;
        return p_ ? *p_ : none;
    }
    T& own() { return p_ ? *p_ : *(p_ = arena().make<T>()); }
};
struct TypeFlags {
    TypeKind kind;
    u8 cv : 2 = 0, pcv : 2 = 0, mref : 2 = 0, alt : 2 = 0;
    u8 vph : 4 = 0, chr : 3 = 0;
    bool rref : 1 = false;
    u8 aux_kind : 3 = 0, nt_ref : 2 = 0;
    bool pack : 1 = false, ntv : 1 = false, vol : 1 = false;
    bool variadic : 1 = false, copy_in : 1 = false, is_enum : 1 = false, enum_uns : 1 = false;
    bool param_named : 1 = false, nullp : 1 = false, const_pointee : 1 = false, atomic : 1 = false;
    bool std_vector : 1 = false, std_string : 1 = false, nx : 1 = false, noproto : 1 = false;
    bool fn_const : 1 = false, fn_vol : 1 = false, fn_packs : 1 = false;
    u8 spare : 1 = 0;
    u16 bitw = 0;

    u64 word() const { return std::bit_cast<u64>(*this); }
};
static_assert(sizeof(TypeFlags) == sizeof(u64) && std::is_trivially_copyable_v<TypeFlags>);

struct Type : TypeFlags {
    enum Aux : u8 { AuxNone, AuxVla, AuxBitfield, AuxObj, AuxFn };
    static constexpr u8 cv_const = 1, cv_volatile = 2;
    static constexpr i64 unknown_count = -1;
    static constexpr i64 ctad_count = -2;

    u32 size = 0, align = 1;
    Type* base = nullptr;
    i64 count = 0;
    ThinVec<Type*> params;
    StructDef* sd = nullptr;
    Type* unq = nullptr;
    Type* ptr_cache = nullptr;
    Type* quals = nullptr;
    Type* mem_of = nullptr;
    TemplateDef* tmpl = nullptr;
    union {
        Expr* aux_vla = nullptr;
        const struct DepNode* aux_dep;
        Type* aux_bf_of;
        struct Var* aux_obj;
        struct Func* aux_fn;
    };

    Expr* vla() const { return aux_kind == AuxVla ? aux_vla : nullptr; }
    const DepNode* dep() const { return aux_kind == AuxVla ? aux_dep : nullptr; }
    Type* bf_of() const { return aux_kind == AuxBitfield ? aux_bf_of : nullptr; }
    Var* nt_obj() const { return aux_kind == AuxObj ? aux_obj : nullptr; }
    Func* nt_fn() const { return aux_kind == AuxFn ? aux_fn : nullptr; }
    void set_vla(Expr* e) { aux_vla = e, aux_kind = AuxVla; }
    void set_dep(const DepNode* n) { aux_dep = n, aux_kind = AuxVla; }
    void set_bf_of(Type* t) { aux_bf_of = t, aux_kind = AuxBitfield; }
    void set_nt(Var* obj, Func* fn, u8 ref) {
        if (fn) aux_fn = fn, aux_kind = AuxFn;
        else if (obj) aux_obj = obj, aux_kind = AuxObj;
        nt_ref = ref;
    }

    bool is_integer() const { return kind >= TypeKind::Bool && kind <= TypeKind::ULong; }
    bool is_float() const { return kind == TypeKind::Double || kind == TypeKind::Float; }
    bool is_arith() const { return kind >= TypeKind::Bool && kind <= TypeKind::Double; }
    bool is_ptr() const { return kind == TypeKind::Ptr; }
    [[gnu::always_inline]] bool is_scalar() const { return is_arith() || is_ptr(); }
    template <class Self> Self* elem(this Self& self) {
        Self* t = &self;
        while (t->kind == TypeKind::Array) t = t->base;
        return t;
    }
    inline bool is_vector() const;
    bool is_struct() const { return kind == TypeKind::Struct; }
    [[gnu::always_inline]] inline bool is_class() const;
    bool has_own_nested() const { return is_class(); }
    bool has_declared_members() const { return is_class(); }
    bool fields_are_members() const { return is_class(); }
    bool copies_by_ctor() const { return is_class(); }
    bool is_string() const { return std_string; }
    TypeKind vkind() const { return is_string() ? TypeKind::String : kind; }
    bool is_unsigned() const {
        return kind == TypeKind::Bool || kind == TypeKind::UChar || kind == TypeKind::UShort || kind == TypeKind::UInt
            || kind == TypeKind::ULong || kind == TypeKind::Ptr
            || (!plain_char_signed && kind == TypeKind::Char && alt == 0);
    }
    bool bit_unsigned() const { return is_unsigned() || enum_uns; }
    bool is_aggregate() const {
        return kind == TypeKind::Struct || kind == TypeKind::Array;
    }
    bool is_owning() const { return is_string() || is_vector(); }
    bool empty_class() const;
    bool needs_zero_init() const;
    bool zero_parts() const;
    bool compare_unrolls_within(i64 budget) const;
};

static_assert(sizeof(void*) != 8 || sizeof(Type) == 96);

struct Field {
    u32 name = 0;
    u32 offset = 0;
    u32 init_pos = 0;
    u32 align = 0;
    u8 bit_width = 0;
    u8 bit_offset = 0;
    u8 bit_group = 0;
    bool variant : 1 = false, in_union : 1 = false, uses_this : 1 = false, is_mutable : 1 = false;
    bool is_volatile : 1 = false, is_const : 1 = false, zero_size : 1 = false, no_unique : 1 = false;
    bool init_throws : 1 = false, intrinsic_base : 1 = false;
    u16 packed_align = 0;
    Type* ty = nullptr;
    Expr* init = nullptr;
    struct StructDef* anon_of = nullptr;
    Type* top_anon = nullptr;

    Field() = default;
    Field(u32 n, Type* t, u32 off, Expr* in = nullptr) : name(n), offset(off), ty(t), init(in) {}
};

static_assert(sizeof(void*) != 8 || sizeof(Field) == 56);

struct Var;
struct TArg {
    enum Which : u8 { None, Obj, Fn, Tt };
    Type* ty = nullptr;
    i64 value = 0;
    union {
        Var* u_obj = nullptr;
        struct Func* u_fn;
        TemplateDef* u_tt;
    };
    Type* vty = nullptr;
    Which which = None;
    bool ref = false;
    u8 ref_param = 0;
    bool fn_throws = false;
    u8 vph = 0;

    TArg() = default;
    TArg(Type* t, i64 v = 0, Var* o = nullptr) : ty(t), value(v) { set_obj(o); }
    Var* obj() const { return which == Obj ? u_obj : nullptr; }
    Func* fn() const { return which == Fn ? u_fn : nullptr; }
    TemplateDef* tt() const { return which == Tt ? u_tt : nullptr; }
    void set_obj(Var* o) { u_obj = o, which = o ? Obj : None; }
    void set_fn(Func* f) { u_fn = f, which = f ? Fn : None; }
    void set_tt(TemplateDef* t) { u_tt = t, which = t ? Tt : None; }
};
static_assert(sizeof(void*) != 8 || sizeof(TArg) == 40);

enum class DepOp : u8 { TemplateId, Member };
struct DepNode {
    DepOp op;
    u32 sym = 0;
    u32 pos = 0;
    Type* qual = nullptr;
    TemplateDef* tmpl = nullptr;
    Vec<TArg> targs;
};

struct BaseSpec {
    Type* ty;
    u32 offset;
    bool is_virtual = false;
    bool is_public = true;
    bool dependent = false;
    u8 access = 0;
};
struct VBase {
    Type* ty;
    u32 offset;
    u32 ptr_offset;
};

struct MethodList {
    ThinVec<Func*> vec;
    struct End {};
    struct Iter {
        using value_type = Func*;
        using difference_type = isize;
        const ThinVec<Func*>* v = nullptr;
        usize i = 0, n = 0;
        Func* operator*() const { return (*v)[i]; }
        Iter& operator++() {
            ++i;
            return *this;
        }
        Iter operator++(int) {
            Iter old = *this;
            ++i;
            return old;
        }
        [[gnu::always_inline]] bool operator==(End) const { return i >= n || i >= v->size(); }
    };
    Iter begin() const { return {&vec, 0, vec.size()}; }
    End end() const { return {}; }
    usize size() const { return vec.size(); }
    bool empty() const { return vec.empty(); }
    Func* operator[](usize i) const { return vec[i]; }
    void push_back(Func* f) { vec.push_back(f); }
    void pop_back() { vec.pop_back(); }
    struct AllIter {
        Iter it;
        Func* m;
        Func* operator*() const { return m; }
        AllIter& operator++();
        bool operator==(End) const { return !m; }
    };
    struct All { const MethodList* l; AllIter begin() const; End end() const { return {}; } };
    All all() const { return {this}; }
};

enum SpecialMemberBit : u8 { SmCopyCtor = 1, SmCopyAssign = 2, SmMoveCtor = 4, SmCtor = 8, SmMoveAssign = 16 };

struct StructDef {
    u32 local_id = 0;
    u32 name;
    u32 ctor_name = 0;
    u32 linkage_name = 0;
    u32 ns = 0;
    bool has_volatile : 1 = false, mem_inits : 1 = false, desig_init : 1 = false, pod_layout : 1 = true;
    bool polymorphic : 1 = false, has_pure_virtual : 1 = false, poly_repeat : 1 = false, str_view : 1 = false;
    bool deprecated : 1 = false, nodiscard : 1 = false, std_vector : 1 = false, std_string : 1 = false;
    bool vec_members : 1 = false, dtor_observable : 1 = false, dtor_hidden : 1 = false, dtor_checked : 1 = false;
    bool complete : 1 = false, lazy : 1 = false, settled : 1 = false, is_closure : 1 = false;
    bool is_union : 1 = false, is_final : 1 = false, declared_as_class : 1 = false, hidden_fields : 1 = false;
    bool user_class : 1 = false, friends_unknown : 1 = false, base_bits_known : 1 = false, local_class : 1 = false;
    bool shadows_lib : 1 = false, coro_closure : 1 = false, default_eq : 1 = false, deleted_members : 1 = false;
    bool no_implicit_eq : 1 = false, constrained_default : 1 = false, packed_layout : 1 = false, unpacked_member : 1 = false;
    bool const_fields : 1 = false, virtual_fns : 1 = false, has_objects : 1 = false, fn_wrapper : 1 = false;
    bool in_synth_cat = false;
    u8 default_cmp = 0, default_cmp_by_value = 0;
    i8 default_cmp_cat = -1;
    u8 pragma_pack = 0;
    u8 acc_paths = 0;
    u8 nzi_memo = 0, zp_memo = 0, dmt_memo = 0, mi_memo = 0, tc_memo = 0, nc_memo = 0;
    u32 field_index_n = 0;
    u32 dsize = 0;
    u32 nvsize = 0;
    i32 class_id = -1;
    u32 cid_offset = 0;
    SrcLoc pos_init{};
    u32 ob_memo = UINT32_MAX;
    Type* lib_base_memo = nullptr;
    u64 lib_base_at = UINT64_MAX;
    u64 base_bits = 0;
    u32 body_begin = 0, body_end = 0;
    u32 def_pos = 0, def_unit = 0;
    u32 field_pack = 0, field_pack_n = 0;
    struct SpecialMembers {
        u8 deleted = 0, constraint = 0;
        bool declared = false;
        bool del(u8 bits) const { return deleted & bits; }
    } sm;
    Type* inherit_ctors = nullptr;
    ThinVec<Type*> inherit_more;
    ThinVec<u32> using_members;
    ThinVec<u32> unsat_names;
    ThinVec<PlainPair<u32, Type*>> using_from;
    ThinVec<PlainPair<u32, struct Var*>> local_statics;
    struct LocalName {
        u32 sym;
        u8 kind;
        void* p;
        i64 value;
    };
    ThinVec<LocalName> local_names;
    ThinVec<u32> local_usings, local_lib_usings;
    ThinVec<Field> fields;
    ThinVec<PlainPair<u32, u32>> unnamed_bits;
    ThinVec<u32> field_index;
    MethodList methods;
    struct MethodNames {
        u64 bits = 0;
        usize count = 0;
        Func* last = nullptr;
    };
    MethodNames method_names;
    struct MethodIndex* method_index = nullptr;
    struct LazyMembers* lazy_members = nullptr;
    u32 nx_defer = 0;
    ThinVec<BaseSpec> bases;
    Type* lib_base = nullptr;
    bool lib_derived(int depth = 0) const {
        if (depth > 16) return false;
        if (lib_base) return true;
        for (const BaseSpec& b : bases)
            if (b.ty && b.ty->sd && b.ty->sd->lib_derived(depth + 1)) return true;
        return false;
    }
    ThinVec<VBase> vbases;
    ThinVec<PlainPair<u32, Var*>> statics;
    ThinVec<PlainPair<u32, Type*>> nested;
    void add_nested(u32 sym, Type* t);
    Type* nested_named(u32 sym) const {
        for (usize i = nested.size(); i-- > 0;)
            if (nested[i].first == sym) return nested[i].second;
        return nullptr;
    }
    ThinVec<PlainPair<u32, u8>> nonpub;
    ThinVec<PlainPair<u32, TemplateDef*>> nested_templates;
    struct Enumerator {
        u32 sym;
        i64 v;
        Type* ty;
    };
    ThinVec<Enumerator> enumerators;
    TemplateDef* tmpl = nullptr;
    ThinVec<PlainPair<u32, TArg>> bindings;
    ThinVec<PlainPair<u32, TArg>> primary_args;
    TemplateDef* partial = nullptr;
    ThinVec<TemplateDef*> member_templates;
    TemplateDef* spec_of = nullptr;
    Type* outer = nullptr;
    Type* local_in = nullptr;
    struct Func* local_fn = nullptr;
    Func* dtor = nullptr;
    Func* full_dtor = nullptr;
    Func* closure_of = nullptr;
    ThinVec<Func*> vtable;
    String key_text;
    u32 key_name = 0, key_ns = 0;
};
inline void sym_bit_set(Vec<u64>& v, u32 sym) {
    if ((sym >> 6) >= v.size()) v.resize((sym >> 6) + 1 + (sym >> 7), 0);
    v[sym >> 6] |= u64{1} << (sym & 63);
}
inline bool sym_bit(const Vec<u64>& v, u32 sym) { return (sym >> 6) < v.size() && v[sym >> 6] >> (sym & 63) & 1; }
inline Vec<u64> nested_type_names;
inline Vec<u64> nested_template_names;
inline Vec<u64> member_names;
inline void mark_member_name(u32 sym) { sym_bit_set(member_names, sym); }
inline bool member_name(u32 sym) { return sym_bit(member_names, sym); }
inline void StructDef::add_nested(u32 sym, Type* t) {
    nested.push_back({sym, t});
    sym_bit_set(nested_type_names, sym);
    mark_member_name(sym);
}
inline bool may_name_nested_type(u32 sym) { return sym_bit(nested_type_names, sym); }
inline bool Type::is_vector() const { return std_vector; }
inline bool Type::is_class() const { return kind == TypeKind::Struct && !std_vector && !std_string; }

namespace Types {
extern Type *void_type, *bool_type, *char_type, *uchar_type, *short_type, *ushort_type, *int_type, *uint_type,
    *long_type, *ulong_type, *float_type, *double_type;
extern Type *string_type, *char_ptr_type, *nullptr_type;
extern Type *char8_type, *char16_type, *char32_type, *wchar_type;
extern Type *schar_type, *llong_type, *ullong_type;
extern Type *float32_type, *float64_type, *float32x_type;
extern Type* ldouble_type;
void init();
Type* ptr(Type* base);
Type* qual(Type* t, u8 cv);
inline Type* unqual(Type* t) { return t->cv ? t->unq : t; }
inline Type* pointee(Type* t) { return t->pcv ? qual(t->base, t->pcv) : t->base; }
inline u8 pointee_cv(const Type* p) {
    const Type* e = p->base->elem();
    return u8(p->pcv | (e != p->base ? e->cv : 0));
}
inline u8 obj_cv(const Type* t) {
    u8 cv = t->kind == TypeKind::Ref ? t->pcv : 0;
    if (t->kind == TypeKind::Ref) t = t->base;
    while (t->kind == TypeKind::Array) t = t->base;
    return u8(cv | t->cv);
}
void sync_quals(Type* u);
Type* complete_arrays();
Type* ref(Type* base);
Type* unqual_elems(Type* a);
Type* array(Type* base, i64 count);
inline Type* loop_compared_array(Type* t) {
    if (t->kind != TypeKind::Array || t->count <= 0 || !t->base->size || t->compare_unrolls_within(64)) return nullptr;
    i64 n = 1;
    for (; t->kind == TypeKind::Array; t = t->base) n *= t->count;
    return t->size ? array(t, n) : nullptr;
}
Type* func(Type* ret, ThinVec<Type*> params, bool variadic);
Type* vector(Type* elem);
bool has_vector(Type* elem);
void adopt_container_layouts(const Type* str, const Type* vec);
String str(const Type* t);
const char* scalar_str(const Type* t);
String display(const Type* t);
extern String (*struct_display)(const Type* t);
extern String (*enum_display)(const Type* t);
String signature(const struct Func* f, bool shown = false);
String pretty_function(
    const struct Func* f, const struct Func* outer, const String& decl = String(), const String& decl_ret = String()
);
String gxx_display(const Type* t);
void gxx_anon(String& s, const char* as = "{anonymous}");
}

struct Var {
    u32 name;
    i32 id = -1;
    u32 dflt_pos = 0;
    u32 ce_slot = ~0u;
    u16 align = 0;
    u8 cv = 0;
    static constexpr u8 obj_const = 1;
    static constexpr u8 pointee_const = 2;
    static constexpr u8 obj_vol = 4;
    static constexpr u8 closure_const = 8;
#if FTLC_CUDA
    static constexpr u8 grid_constant = 16;
#endif
    bool global = false;
    bool tls = false;
    bool tls_dyn = false;
    bool tls_undef = false;
    bool weak_undef = false;
    bool undefined = false;
    bool lazy_guard = false;
    bool addr_taken = false;
    bool written = false;
    bool referenced = false;
    bool is_const = false;
    bool restrict_ptr = false;
    bool has_init = false;
    bool const_init = false;
    bool outer_auto = false;
    bool const_image = false;
    bool const_agg = false;
    bool ro_image = false;
    u8 is_temp = 0;
    static constexpr u8 call_copy = 2;
    bool cap_ref = false;
    bool fold_only = false;
    bool nttp = false;
    bool prvalue = false;
    u8 no_dtor = 0;
    static constexpr u8 stolen = 2;
    bool in_return_slot = false;
    u8 header_static = 0;
    bool header_code_use : 1 = false;
    bool own_name : 1 = false;
    bool spec_def = false;
    bool unused_cand = false;
    SrcLoc loc;
    Type* ty;
    i64 const_value = 0;
    Var* alias = nullptr;
    Var* at_ptr = nullptr;
    struct Reloc {
        u32 offset;
        i32 string_index;
        Var* target = nullptr;
        i64 addend = 0;
    };
    struct Rare {
        struct Func* cleanup = nullptr;
        Var* bf_obj = nullptr;
        const struct Field* bf = nullptr;
        Type* sb_decl_ty = nullptr;
        Var* dtor_flag = nullptr;
        Vec<u8> data;
        Vec<Reloc> relocs;
        u32 reloc_count = 0;
        u8 reloc_order = 0;
    };
    RareBox<Rare> rare;

    struct Func* cleanup() const { return rare.get().cleanup; }
    Var* bf_obj() const { return rare.get().bf_obj; }
    const struct Field* bf() const { return rare.get().bf; }
    Type* sb_decl_ty() const { return rare.get().sb_decl_ty; }
    Var* dtor_flag() const { return rare.get().dtor_flag; }
    const Vec<u8>& cdata() const { return rare.get().data; }
    const Vec<Reloc>& crelocs() const { return rare.get().relocs; }
    const Vec<u8>& data() const { return cdata(); }
    const Vec<Reloc>& relocs() const { return crelocs(); }
    Vec<u8>& data() { return rare.own().data; }
    Vec<Reloc>& relocs() { return rare.own().relocs; }
};
static_assert(sizeof(void*) != 8 || sizeof(Var) == 96);

enum class ExprKind : u8 {
    Int, Float, Str, Var, FuncRef,
    Neg, BitNot, LogNot, Deref, AddrOf,
    Add, Sub, Mul, Div, Rem, Shl, Shr, BitAnd, BitOr, BitXor,
    Eq, Ne, Lt, Le, Gt, Ge, LogAnd, LogOr,
    Assign, Cond, Call, Cast, Comma, Member,
    PreInc, PostInc,
    Syscall, Sqrt,
    Fma,
    FRound,
    InitList,
    Desig,
    StmtExpr,
    Ovf,
};
struct Stmt;
inline const Vec<Expr*> no_exprs;
inline const Vec<Stmt*> no_stmts;

struct AstArena {
    usize cur = 0, end = 0;
    Vec<Pair<void*, usize>> chunks;
    void* refill(usize size, usize align);
};
inline AstArena ast_arena;
inline void* ast_alloc(usize size, usize align) {
    usize p = (ast_arena.cur + align - 1) & ~(align - 1);
    if (p + size > ast_arena.end) return ast_arena.refill(size, align);
    ast_arena.cur = p + size;
    return reinterpret_cast<void*>(p);
}
void release_ast();

struct Expr {
    ExprKind kind;
    bool xvalue = false;
    bool lv_comma = false;
    u8 bit_width = 0, bit_offset = 0;
    union {
        bool in_union = false;
        bool op_by_name;
#if FTLC_CUDA
        bool braced;
#endif
    };
    bool moved = false;
    bool vec_elem : 1 = false;
#if FTLC_CUDA
    bool eager_select : 1 = false;
    bool own_stream : 1 = false;
#else
    bool eager_select : 1 = false;
#endif
    SrcLoc loc;
    Type* ty;
    union {
        i64 ival = 0;
        f64 fval;
    };
    Expr* a = nullptr;
    Expr* b = nullptr;
    union {
        Expr* c = nullptr;
        Stmt* stmt;
        Vec<Expr*>* list;
    };
    union {
        Var* var = nullptr;
        Func* fn;
    };

    Expr() = default;
    Expr(const Expr& o) { *this = o; }
    Expr& operator=(const Expr& o) {
        if (this == &o) return *this;
        std::memcpy(static_cast<void*>(this), static_cast<const void*>(&o), sizeof(Expr));
        if (has_args(kind) && list) list = copy_list(*list);
        return *this;
    }
    static bool has_args(ExprKind k) {
        return k == ExprKind::Call || k == ExprKind::InitList || k == ExprKind::Syscall || k == ExprKind::Fma;
    }
    Vec<Expr*>& args() { return has_args(kind) && list ? *list : args_slow(); }
    const Vec<Expr*>& args() const { return has_args(kind) && list ? *list : no_exprs; }
    const Vec<Expr*>& cargs() const { return args(); }
    void set_args(Vec<Expr*>&& v) {
        list = new (ast_alloc(sizeof(Vec<Expr*>), alignof(Vec<Expr*>))) Vec<Expr*>(std::move(v));
    }
    Expr* third() const { return kind == ExprKind::Cond ? c : nullptr; }
    Stmt* body_stmt() const { return kind == ExprKind::StmtExpr ? stmt : nullptr; }
    bool is_lvalue() const {
        return ((kind == ExprKind::Var || kind == ExprKind::Deref) && !lv_comma) || kind == ExprKind::Member;
    }
    u8 vph() const { return kind == ExprKind::Int && (bit_offset & 0xF0) == 0xF0 ? bit_offset & 0xF : 0; }
#if !FTLC_CUDA
    bool is_vph() const { return vph() == 1; }
#endif
    bool direct_list() const { return kind == ExprKind::InitList && bit_offset == 1; }
    static constexpr u8 reinterpreting = 2;
    static constexpr u8 musttail_call = 1;

  private:
    static Vec<Expr*>* copy_list(const Vec<Expr*>& v);
    Vec<Expr*>& args_slow();
    static Vec<Expr*>& no_args() {
        static thread_local Vec<Expr*> none;
        none.clear();
        return none;
    }
};
static_assert(sizeof(Expr) == (sizeof(void*) == 8 ? 64 : 48));
[[nodiscard]] inline bool is_field_desig(const Expr* d) { return d->ty == Types::void_type; }
[[nodiscard]] inline AsmOp asm_kind(const Expr* e) { return asm_imm_kind(e->ival); }
[[nodiscard]] inline i64 asm_arg(const Expr* e) { return asm_imm_arg(e->ival); }

enum class StmtKind : u8 {
    Block, Expr, Decl, If, While, DoWhile, For, Return, Break, Continue, Switch, Case, Empty, Try, Goto, Label
};

struct Stmt {
    StmtKind kind;
    bool is_default = false;
    i8 likely = 0;
    u8 unroll = 0;
    SrcLoc loc;
    u8 ce_scope = 0;
#if FTLC_CUDA
    u16 tries_left = 0;
#endif
    Expr* expr = nullptr;
    Stmt* init = nullptr;
    Stmt* body = nullptr;
    union {
        Stmt* els = nullptr;
        Expr* step;
        Var* var;
        i64 case_value;
        i64 label;
        Vec<Stmt*>* items;
    };

    Stmt() = default;
    Stmt(const Stmt&) = delete;
    Stmt& operator=(const Stmt&) = delete;
    i64 case_hi() const;
    static bool has_list(StmtKind k) { return k == StmtKind::Block || k == StmtKind::Switch || k == StmtKind::Try; }
    Vec<Stmt*>& list() { return has_list(kind) && items ? *items : list_slow(); }
    const Vec<Stmt*>& list() const { return has_list(kind) && items ? *items : no_stmts; }
    const Vec<Stmt*>& clist() const { return list(); }
    Stmt* else_stmt() const { return kind == StmtKind::If ? els : nullptr; }
    Expr* step_expr() const { return kind == StmtKind::For ? step : nullptr; }
    Expr* try_cleanup() const { return kind == StmtKind::Try ? expr : nullptr; }

  private:
    Vec<Stmt*>& list_slow();
    static Vec<Stmt*>& no_list() {
        static thread_local Vec<Stmt*> none;
        none.clear();
        return none;
    }
};
inline i64 Stmt::case_hi() const { return kind == StmtKind::Case && expr ? expr->ival : case_value; }
static_assert(sizeof(void*) != 8 || sizeof(Stmt) == 48);

struct LazyBody;

using ParamCv = SmallVec<u8, 8>;
struct Func {
    u32 name;
    u32 ns = 0;
    u32 method = 0;
    i32 id = -1;
#if !FTLC_CUDA
    u8 hidden = 0;
#endif
#if FTLC_CUDA
    u32 ptx_label = 0;
    u8 cuda_side = 0;
    u8 hidden = 0;
#endif
    u8 access : 4 = 0, ref_qual : 2 = 0, constexpr_kind : 2 = 0;
    u8 ret_cv = 0;
    u8 c_linkage = 0;
    u8 fp_id = 0;
    u8 written_auto = 0;
    u8 default_cmp_fn = 0;
    u8 default_cmp_ok : 4 = 0, lib_nodiscard : 4 = 0;
    bool address_used : 1 = false, fp_wide : 1 = false, intrinsic_member : 1 = false;
    bool may_throw = false, exc_checks = false;
    bool runtime : 1 = false, user_def : 1 = false, c_runtime : 1 = false, hides_rt : 1 = false;
    bool referenced : 1 = false, extern_c : 1 = false, body_errors : 1 = false, own_entry : 1 = false;
#if !FTLC_CUDA
    bool view_kept : 1 = false, view_exact : 1 = false, exact_older : 1 = false, probe_from : 1 = false;
#endif
#if FTLC_CUDA
    bool view_kept : 1 = false, probe_from : 1 = false;
#endif
    bool gated : 1 = false, is_static : 1 = false, is_virtual : 1 = false, is_pure : 1 = false;
    bool is_ctor : 1 = false, is_explicit : 1 = false, is_override : 1 = false, is_final : 1 = false;
    bool xobj : 1 = false, ret_by_auto : 1 = false, const_method : 1 = false, vol_method : 1 = false;
    bool mutable_lambda : 1 = false, static_lambda : 1 = false, default_assign : 1 = false, defaulted : 1 = false;
    bool req_unsat : 1 = false, ineligible : 1 = false, implicit : 1 = false, tmpl_inst : 1 = false;
    bool on_placeholders : 1 = false, spec_declared : 1 = false, ce_plain : 1 = false;
    bool is_noexcept : 1 = false, strict_noexcept : 1 = false, noexcept_false : 1 = false;
#if FTLC_CUDA
    bool elsewhere : 1 = false;
#endif
    bool queued : 1 = false, body_use : 1 = false, declared_inline : 1 = false, inline_out_of_class : 1 = false;
    bool inline_friend : 1 = false;
    bool in_class : 1 = false, dispatcher : 1 = false, fp_thunk : 1 = false, vol_locals : 1 = false;
    bool uses_alloca : 1 = false, always_inline : 1 = false, conv_by_name : 1 = false, is_friend : 1 = false;
    bool has_packs : 1 = false, rt_vol : 1 = false, wrapper_dispatch : 1 = false, ce_memo_yes : 1 = false, ce_memo_no : 1 = false;
    u16 attrs = 0;
    u32 req_pos = 0;
    Type* ty;
    Type* cls = nullptr;
    Func* next_overload = nullptr;
    ThinVec<Var*> params;
    ThinVec<u32> defaults;
    Type* arg_class[2] = {};
    LazyBody* lazy = nullptr;
    Stmt* body = nullptr;
    Func* link = nullptr;
    TemplateDef* inst_of = nullptr;
    Type* hidden_in = nullptr;
    u32 inst_depth = 0;
    u32 use_pos = 0;
    u32 drop_mask = 0;
    u32 nx_defer = 0;
    ParamCv param_cv;
    u32 seq = 0;
    u32 exc_first = 0;
    i32 vslot = -1;
    u32 inline_unit = 0;
    SrcLoc loc;
    SrcLoc def_loc{};
    ThinVec<Var*> locals;
    Func* used_from = nullptr;
    Func* queued_by = nullptr;
    Func* sole_user = nullptr;
    Var* va = nullptr;
    void* lower_node = nullptr;
    struct Rare {
        u32 c_ext_unit = 0;
        u8 ce_native = 0, ce_backoff = 0;
        i32 ce_credit = 0;
        u32 ce_skip = 0;
        Type* friend_of = nullptr;
        Func* dispatch_of = nullptr;
        ThinVec<u32> pack_syms;
        ThinVec<u32> label_addrs;
        ThinVec<PlainPair<i64, Func*>> fp_table;
    };
    RareBox<Rare> rare;

    u32 c_ext_unit() const { return rare.get().c_ext_unit; }
    Type* friend_of() const { return is_friend ? rare.get().friend_of : nullptr; }
    void set_friend_of(Type* t) { rare.own().friend_of = t, is_friend = true; }
    Func* dispatch_of() const { return rare.get().dispatch_of; }
    const ThinVec<u32>& pack_syms() const {
        static const ThinVec<u32> none;
        return has_packs ? rare.get().pack_syms : none;
    }
    void set_pack_syms(ThinVec<u32>&& v) {
        if (!v.empty() || has_packs) has_packs = !v.empty(), rare.own().pack_syms = std::move(v);
    }

    bool defaults_from(usize first) const {
        for (usize i = first; i + hidden < ty->params.size(); ++i)
            if (i >= defaults.size() || !defaults[i]) return false;
        return true;
    }
};

#if FTLC_CUDA
static_assert(sizeof(void*) != 8 || sizeof(Func) == 272);
#else
static_assert(sizeof(void*) != 8 || sizeof(Func) == 264);
#endif

inline MethodList::AllIter& MethodList::AllIter::operator++() {
    for (m = m ? m->next_overload : nullptr; !m && !(++it == End{});) m = *it;
    return *this;
}
inline MethodList::AllIter MethodList::All::begin() const {
    AllIter a{l->begin(), l->empty() ? nullptr : l->vec[0]};
    return a.m || a.it == End{} ? a : ++a;
}

inline bool const_lref_obj(const Func* f) { return f->const_method && !f->vol_method; }

#if FTLC_CUDA
#include "cuda/front/program.h"
struct Program : CudaProgram {
#else
struct Program {
#endif
    Vec<Func*> funcs;
    Vec<Var*> globals;
    Vec<Var*> global_aliases;
    Vec<Pair<Func*, Var*>> weak_addrs;
    Vec<Pair<Var*, u32>> section_vars;
    i64 fn_ids = 0, first_fn_id = 0;
    Vec<Func*> fn_by_id;
    UnorderedMap<const Func*, Vec<const Func*>> fn_takers;
    struct WeakInit {
        Var* obj;
        u32 off;
        Func* fn;
    };
    Vec<WeakInit> weak_inits;
    Vec<String>* strings = nullptr;
    UnorderedMap<const Func*, u32> fn_align;
    UnorderedMap<const Func*, u64> fn_isa;
    UnorderedMap<const Func*, u64> fn_low_isa;
    bool gnu_vectors = false;
    static constexpr usize large_string = 65536;
    bool large_strings = false;
    UnorderedMap<const Var*, u32> param_extents;
    struct AsmRef {
        Func* fn;
        Var* var;
        i64 addend;
        u32 at;
        char kind;
    };
    UnorderedMap<i64, Vec<AsmRef>> asm_refs;
    UnorderedMap<const Func*, u64> fn_nonnull;
    struct EnumRange {
        i64 lo, hi;
        u32 name;
    };
    UnorderedMap<const Type*, EnumRange> enum_ranges;
    UnorderedMap<u32, u16> rt_fn_attrs;
    Func* main = nullptr;
    Vec<Func*> roots;
    UnorderedMap<const Func*, Array<u32, 3>> host_names;
    Vec<Pair<Func*, Func*>> callbacks;

    Var* exc_active = nullptr;
    Var* exc_parked = nullptr;
    Var* exc_obj = nullptr;
    Var* exc_type = nullptr;
    bool has_handlers = false;
    bool has_coroutines = false;
    bool has_volatile = false;
    bool volatile_seen = false;
    bool rt_vol_global = false;
    bool cxx = false;
    u32 vec_layout = 0;
    u32 str_layout = 0;
    u32 vec_grow[2] = {};
    Func* throw_point = nullptr;
    Func *alloca_mark = nullptr, *alloca_release = nullptr;
    Func* uncaught = nullptr;
    Func* memset = nullptr;
    Func* ubsan = nullptr;
    Unique<Plugin::Program> view;
    Vec<u32> asm_defs, asm_undefs;
};

String ubsan_type_name(const Type* t, bool cxx);
bool obj_vol(const Expr* e);
bool points_to_vol(const Expr* p);
bool trivially_copyable(Type* t);
bool scalar_temporaries_only(const Expr* e);

}
