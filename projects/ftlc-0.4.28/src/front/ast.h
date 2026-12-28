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

struct Type {
    u32 size = 0, align = 1;
    TypeKind kind;
    bool variadic = false;
    bool copy_in = false;
    bool is_enum = false;
    bool enum_uns = false;
    bool param_named = false;
    bool nullp = false;
    bool rref = false;
    bool ntv = false;
    u8 vph = 0;
    u8 nt_ref = 0;
    bool const_pointee = false;
    bool atomic = false;
    bool std_vector = false;
    bool std_string = false;
    bool nx = false;
    bool fn_const = false;
    bool fn_vol = false;
    bool noproto = false;
    u8 mref = 0;
    bool vol = false;
    bool pack = false;
    u8 chr = 0;
    u8 alt = 0;
    u8 cv = 0, pcv = 0;
    u16 bitw = 0;
    Type* base = nullptr;
    Type* bf_of = nullptr;
    i64 count = 0;
    static constexpr i64 unknown_count = -1;
    static constexpr i64 ctad_count = -2;
    Vec<Type*> params;
    Type* mem_of = nullptr;
    StructDef* sd = nullptr;
    TemplateDef* tmpl = nullptr;
    Type* ptr_cache = nullptr;
    Type* unq = nullptr;
    Type* quals = nullptr;
    static constexpr u8 cv_const = 1, cv_volatile = 2;
    union {
        Expr* vla = nullptr;
        const struct DepNode* dep;
    };
    struct Var* nt_obj = nullptr;
    struct Func* nt_fn = nullptr;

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

struct Field {
    u32 name = 0;
    u32 offset = 0;
    u32 init_pos = 0;
    u32 align = 0;
    u8 bit_width = 0;
    u8 bit_offset = 0;
    u8 bit_group = 0;
    u16 packed_align = 0;
    bool variant = false;
    bool in_union = false;
    bool uses_this = false;
    bool is_mutable = false;
    bool is_volatile = false;
    bool is_const = false;
    bool zero_size = false;
    bool no_unique = false;
    bool init_throws = false;
    Type* ty = nullptr;
    Expr* init = nullptr;
    struct StructDef* anon_of = nullptr;
    Type* top_anon = nullptr;

    Field() = default;
    Field(u32 n, Type* t, u32 off, Expr* in = nullptr) : name(n), offset(off), ty(t), init(in) {}
};

struct Var;
struct TArg {
    Type* ty = nullptr;
    i64 value = 0;
    Var* obj = nullptr;
    struct Func* fn = nullptr;
    TemplateDef* tt = nullptr;
    bool ref = false;
    u8 ref_param = 0;
    bool fn_throws = false;
    u8 vph = 0;
    Type* vty = nullptr;
};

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
    Vec<Func*> vec;
    struct End {};
    struct Iter {
        using value_type = Func*;
        using difference_type = isize;
        const Vec<Func*>* v = nullptr;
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
    u32 field_index_n = 0;
    u32 dsize = 0;
    u32 nvsize = 0;
    i32 class_id = -1;
    u32 cid_offset = 0;
    SrcLoc pos_init{};
    u8 default_cmp = 0;
    bool has_volatile = false;
    bool mem_inits = false;
    bool desig_init = false;
    bool pod_layout = true;
    bool polymorphic = false;
    bool has_pure_virtual = false;
    bool poly_repeat = false;
    bool str_view = false;
    bool deprecated = false, nodiscard = false;
    bool std_vector = false;
    bool std_string = false;
    bool vec_members = false;
    bool dtor_observable = false;
    bool dtor_hidden = false;
    bool dtor_checked = false;
    bool complete = false;
    bool lazy = false;
    bool settled = false;
    bool is_closure = false;
    bool is_union = false;
    bool is_final = false;
    bool declared_as_class = false;
    bool hidden_fields = false;
    bool user_class = false, friends_unknown = false;
    u8 acc_paths = 0;
    u8 nzi_memo = 0, zp_memo = 0, dmt_memo = 0, mi_memo = 0, tc_memo = 0;
    u32 ob_memo = UINT32_MAX;
    Type* lib_base_memo = nullptr;
    u64 lib_base_at = UINT64_MAX;
    u64 base_bits = 0;
    bool base_bits_known = false;
    bool local_class = false;
    bool shadows_lib = false;
    bool coro_closure = false;
    bool default_eq = false;
    bool deleted_members = false;
    bool no_implicit_eq = false;
    u8 default_cmp_by_value = 0;
    bool constrained_default = false;
    u8 nc_memo = 0;
    u32 body_begin = 0, body_end = 0;
    u32 def_pos = 0, def_unit = 0;
    u32 field_pack = 0, field_pack_n = 0;
    bool packed_layout = false;
    u8 pragma_pack = 0;
    bool unpacked_member = false;
    bool const_fields = false;
    bool virtual_fns = false;
    bool has_objects = false;
    bool fn_wrapper = false;
    i8 default_cmp_cat = -1;
    bool in_synth_cat = false;
    struct SpecialMembers {
        u8 deleted = 0, constraint = 0;
        bool declared = false;
        bool del(u8 bits) const { return deleted & bits; }
    } sm;
    Type* inherit_ctors = nullptr;
    Vec<Type*> inherit_more;
    Vec<u32> using_members;
    Vec<u32> unsat_names;
    Vec<Pair<u32, Type*>> using_from;
    Vec<Pair<u32, struct Var*>> local_statics;
    struct LocalName {
        u32 sym;
        u8 kind;
        void* p;
        i64 value;
    };
    Vec<LocalName> local_names;
    Vec<u32> local_usings, local_lib_usings;
    Vec<Field> fields;
    Vec<Pair<u32, u32>> unnamed_bits;
    Vec<u32> field_index;
    MethodList methods;
    struct MethodIndex* method_index = nullptr;
    struct LazyMembers* lazy_members = nullptr;
    u32 nx_defer = 0;
    Vec<BaseSpec> bases;
    Type* lib_base = nullptr;
    bool lib_derived(int depth = 0) const {
        if (depth > 16) return false;
        if (lib_base) return true;
        for (const BaseSpec& b : bases)
            if (b.ty && b.ty->sd && b.ty->sd->lib_derived(depth + 1)) return true;
        return false;
    }
    Vec<VBase> vbases;
    Vec<Pair<u32, Var*>> statics;
    Vec<Pair<u32, Type*>> nested;
    void add_nested(u32 sym, Type* t);
    Type* nested_named(u32 sym) const {
        for (usize i = nested.size(); i-- > 0;)
            if (nested[i].first == sym) return nested[i].second;
        return nullptr;
    }
    Vec<Pair<u32, u8>> nonpub;
    Vec<Pair<u32, TemplateDef*>> nested_templates;
    struct Enumerator {
        u32 sym;
        i64 v;
        Type* ty;
    };
    Vec<Enumerator> enumerators;
    TemplateDef* tmpl = nullptr;
    Vec<Pair<u32, TArg>> bindings;
    Vec<Pair<u32, TArg>> primary_args;
    TemplateDef* partial = nullptr;
    Vec<TemplateDef*> member_templates;
    TemplateDef* spec_of = nullptr;
    Type* outer = nullptr;
    Type* local_in = nullptr;
    struct Func* local_fn = nullptr;
    Func* dtor = nullptr;
    Func* full_dtor = nullptr;
    Func* closure_of = nullptr;
    Vec<Func*> vtable;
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
Type* func(Type* ret, Vec<Type*> params, bool variadic);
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
    bool header_code_use = false;
    bool spec_def = false;
    bool unused_cand = false;
    SrcLoc loc;
    Type* ty;
    struct Func* cleanup = nullptr;
    i64 const_value = 0;
    Var* alias = nullptr;
    Var* at_ptr = nullptr;
    Var* bf_obj = nullptr;
    const struct Field* bf = nullptr;
    Type* sb_decl_ty = nullptr;
    Var* dtor_flag = nullptr;
    Vec<u8> data;
    struct Reloc {
        u32 offset;
        i32 string_index;
        Var* target = nullptr;
        i64 addend = 0;
    };
    Vec<Reloc> relocs;
};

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
    };
    bool moved = false;
    bool vec_elem = false;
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
    bool is_vph() const { return vph() == 1; }
    bool direct_list() const { return kind == ExprKind::InitList && bit_offset == 1; }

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
    Expr* expr = nullptr;
    Stmt* init = nullptr;
    Stmt* body = nullptr;
    union {
        Stmt* els = nullptr;
        Expr* step;
        Var* var;
        i64 case_value;
        i64 label;
    };
    Vec<Stmt*>* items = nullptr;

    Stmt() = default;
    Stmt(const Stmt&) = delete;
    Stmt& operator=(const Stmt&) = delete;
    i64 case_hi() const;
    static bool has_list(StmtKind k) { return k == StmtKind::Block || k == StmtKind::Switch || k == StmtKind::Try; }
    Vec<Stmt*>& list() { return has_list(kind) && items ? *items : list_slow(); }
    const Vec<Stmt*>& list() const { return items ? *items : no_stmts; }
    const Vec<Stmt*>& clist() const { return list(); }
    Stmt* else_stmt() const { return kind == StmtKind::If ? els : nullptr; }
    Expr* step_expr() const { return kind == StmtKind::For || kind == StmtKind::Try ? step : nullptr; }

  private:
    Vec<Stmt*>& list_slow();
    static Vec<Stmt*>& no_list() {
        static thread_local Vec<Stmt*> none;
        none.clear();
        return none;
    }
};
inline i64 Stmt::case_hi() const { return kind == StmtKind::Case && expr ? expr->ival : case_value; }
static_assert(sizeof(Stmt) == (sizeof(void*) == 8 ? 56 : 40));

struct LazyBody;

using ParamCv = SmallVec<u8, 8>;
struct Func {
    u32 name;
    u32 ns = 0;
    u32 method = 0;
    u32 inst_depth = 0;
    u32 req_pos = 0;
    u32 use_pos = 0;
    u32 exc_first = 0;
    i32 id = -1;
    i32 vslot = -1;
    u32 drop_mask = 0;
    u32 seq = 0;
    u8 hidden = 0;
    u8 fp_id = 0;
    u8 ret_cv = 0;
    u8 ref_qual = 0;
    u8 constexpr_kind = 0;
    u8 access = 0;
    bool runtime = false;
    bool user_def = false;
    bool c_runtime = false;
    bool hides_rt = false;
    u8 c_linkage = 0;
    bool referenced = false;
    bool extern_c : 1 = false;
    bool body_errors : 1 = false;
    bool own_entry : 1 = false;
    bool view_kept : 1 = false;
    bool view_exact : 1 = false;
    bool exact_older : 1 = false;
    bool probe_from : 1 = false;
    bool gated : 1 = false;
    bool is_static = false, is_virtual = false, is_pure = false, is_ctor = false, is_explicit = false;
    bool is_override = false;
    bool is_final = false;
    bool xobj = false;
    bool ret_by_auto = false;
    u8 written_auto = 0;
    bool const_method = false;
    bool vol_method = false;
    bool mutable_lambda = false;
    bool static_lambda = false;
    bool default_assign = false;
    u8 default_cmp_fn = 0;
    u8 default_cmp_ok = 0;
    bool defaulted = false;
    bool req_unsat = false;
    bool ineligible = false;
    bool implicit = false;
    bool tmpl_inst = false;
    bool on_placeholders = false;
    bool spec_declared = false;
    bool may_throw = false;
    bool ce_plain = false;
    bool exc_checks = false;
    bool is_noexcept = false;
    bool strict_noexcept = false;
    bool noexcept_false = false;
    u32 nx_defer = 0;
    bool queued = false;
    bool body_use = false;
    bool declared_inline = false;
    u32 inline_unit = 0;
    u32 c_ext_unit = 0;
    bool inline_out_of_class = false;
    bool in_class = false;
    bool dispatcher = false;
    bool fp_thunk = false;
    bool vol_locals = false;
    bool rt_vol = false;
    bool uses_alloca = false;
    bool always_inline = false;
    bool conv_by_name = false;
    u8 lib_nodiscard = 0;
    u16 attrs = 0;
    SrcLoc loc;
    SrcLoc def_loc{};
    Type* ty;
    Stmt* body = nullptr;
    Vec<Pair<i64, Func*>> fp_table;
    LazyBody* lazy = nullptr;
    Func* used_from = nullptr;
    Func* queued_by = nullptr;
    Func* sole_user = nullptr;
    Type* first_class = nullptr;
    Func* link = nullptr;
    Func* next_overload = nullptr;
    TemplateDef* inst_of = nullptr;
    Type* cls = nullptr;
    Type* friend_of = nullptr;
    Type* hidden_in = nullptr;
    Func* dispatch_of = nullptr;
    Var* va = nullptr;
    Vec<Var*> params;
    Vec<Var*> locals;
    Vec<u32> pack_syms;
    ParamCv param_cv;
    Vec<u32> defaults;
    Vec<u32> label_addrs;
    void* lower_node = nullptr;

    bool defaults_from(usize first) const {
        for (usize i = first; i + hidden < ty->params.size(); ++i)
            if (i >= defaults.size() || !defaults[i]) return false;
        return true;
    }
};

inline MethodList::AllIter& MethodList::AllIter::operator++() {
    for (m = m ? m->next_overload : nullptr; !m && !(++it == End{});) m = *it;
    return *this;
}
inline MethodList::AllIter MethodList::All::begin() const {
    AllIter a{l->begin(), l->empty() ? nullptr : l->vec[0]};
    return a.m || a.it == End{} ? a : ++a;
}

inline bool const_lref_obj(const Func* f) { return f->const_method && !f->vol_method; }

struct Program {
    Vec<Func*> funcs;
    Vec<Var*> globals;
    Vec<Var*> global_aliases;
    Vec<Pair<Func*, Var*>> weak_addrs;
    Vec<Pair<Var*, u32>> section_vars;
    i64 fn_ids = 0;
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
};

String ubsan_type_name(const Type* t, bool cxx);
bool obj_vol(const Expr* e);
bool points_to_vol(const Expr* p);
bool trivially_copyable(Type* t);

}
