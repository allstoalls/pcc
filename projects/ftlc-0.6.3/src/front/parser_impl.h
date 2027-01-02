// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "arch/x64/att_asm.h"
#include "front/hooks.h"
#include "front/conversion_sequence.h"
#include "front/parser.h"
#include "front/intarith.h"
#include "front/ldouble.h"
#include "front/unsupported.h"
#include "front/libimage.h"
#if FTLC_CUDA
#include "front/openmp.h"
#endif

namespace Ftl {

using TBound = SmallVec<bool, 16>;
using CtadFixed = Vec<Pair<usize, TArg>>;

constexpr i64 ref_nttp_mark = 1;
constexpr i64 ref_nttp_const = 2;
constexpr i64 fn_nttp_ptr = 2;
constexpr i64 fn_nttp_ref = 3;
constexpr i64 fn_nttp_throws = 4;
constexpr i64 value_param_base = -0x7A3C96E1;
constexpr i64 dependent_value_mark = value_param_base - 0x10000;
#if FTLC_CUDA
constexpr i64 nondeduced_bound = dependent_value_mark - 1;
#endif
constexpr i64 value_param(usize i) { return value_param_base - i64(i); }
constexpr bool is_value_param(i64 v) { return v <= value_param_base && v > dependent_value_mark; }
constexpr usize value_param_index(i64 v) { return usize(value_param_base - v); }
inline String contig_iter_name(StringView elem, bool cst) {
    static constexpr Pair<StringView, StringView> strs[] = {
        {"char", "string"}, {"wchar_t", "wstring"}, {"char8_t", "u8string"}, {"char16_t", "u16string"}, {"char32_t", "u32string"}};
    String owner;
    for (auto [c, s] : strs)
        if (elem == c) owner = "std::" + String(s);
    if (owner.empty()) owner = "std::vector<" + String(elem) + ">";
    return owner + (cst ? "::const_iterator" : "::iterator");
}
inline bool is_pack_param(const Type* t) { return t && t->kind == TypeKind::TParam && t->pack && t->count >= 0; }
[[gnu::always_inline]] inline bool is_arg_pack(const Type* t) {
    return t && t->kind == TypeKind::TParam && t->pack && t->count == Type::unknown_count;
}
inline StringView last_name(StringView n) {
    usize start = 0;
    for (usize i = 0, d = 0; i < n.size(); ++i) {
        if (i == start && n.substr(i).starts_with("operator") && n.size() > i + 8 && std::ispunct(u8(n[i + 8]))) break;
        if (n[i] == '<') ++d;
        else if (n[i] == '>' && d) --d;
        else if (!d && n[i] == ':' && i + 1 < n.size() && n[i + 1] == ':') start = ++i + 1;
    }
    return n.substr(start);
}
constexpr int qual_none = -1, qual_std = -2;

template <class T>
struct [[nodiscard]] Override {
    static_assert(sizeof(T) <= sizeof(u64) && std::is_trivially_copyable_v<T>);
    T& slot;
    T old;
    Override(T& s, std::type_identity_t<T> value) : slot(s), old(s) {
        if (undo_log.n == undo_log.cap) undo_log.grow();
        UndoLog::Entry& e = undo_log.at[undo_log.n++];
        e.slot = &s, e.old = 0, e.size = sizeof(T);
        std::memcpy(&e.old, &old, sizeof(T));
        s = value;
    }
    ~Override() {
        slot = old;
        --undo_log.n;
    }
    Override(const Override&) = delete;
    Override& operator=(const Override&) = delete;
};

struct TParamDef {
    mutable Type* int_ty = nullptr;
    u32 sym;
    bool is_type;
    bool is_pack = false;
    bool is_template = false;
    mutable bool int_ty_known = false;
    mutable Type* class_ty = nullptr;
    const Vec<u32>* dflt_names = nullptr;
    u32 dflt_pos = 0;
    u32 type_pos = 0;
    u32 constraint_pos = 0;
    u32 ttp_pos = 0;
    u32 ttp_values = 0;
    mutable bool class_ty_known = false;
    mutable u8 type_names_earlier = 0;
    bool ttp_lone_pack = false;
    u8 ttp_n = 0;
    u8 ttp_arity = 0;
    u8 dflt_simple = 0, type_simple = 0;
#if FTLC_CUDA
    mutable bool is_int = false;
#endif
};

inline bool arg_kind_fits(const TParamDef& p, const TArg& a) {
    return p.is_pack || p.is_template || a.tt() || p.is_type == (a.ty != nullptr);
}
static_assert(sizeof(void*) != 8 || sizeof(TParamDef) == 64);

struct LazyMembers {
    struct Decl {
        u32 name;
        bool tmpl;
        bool declared;
        usize pos, end;
    };
    Vec<Decl> decls;
    struct Type* cls = nullptr;
    usize undeclared = 0;
    bool has_tmpl = false;
};

struct PartialPattern {
    const TemplateDef* primary = nullptr;
    u32 seq = 0;
#if FTLC_CUDA
    bool rt = false, verify = false;
#else
    bool rt = false, written_decltype = false;
#endif
    Vec<TArg> pat;
    u64 fixed = 0;
};

template <class T>
class LazyVec {
    Vec<T>* v_ = nullptr;

   public:
    LazyVec() = default;
    LazyVec(const LazyVec& o) : v_(o.v_ ? new Vec<T>(*o.v_) : nullptr) {}
    LazyVec& operator=(const LazyVec& o) {
        if (this != &o) delete v_, v_ = o.v_ ? new Vec<T>(*o.v_) : nullptr;
        return *this;
    }
    ~LazyVec() { delete v_; }
    void push_back(const T& x) { (v_ ? *v_ : *(v_ = new Vec<T>)).push_back(x); }
    void erase_value(const T& x) {
        if (v_) std::erase(*v_, x);
    }
    bool empty() const { return !v_ || v_->empty(); }
    usize size() const { return v_ ? v_->size() : 0; }
    T* begin() { return v_ ? v_->data() : nullptr; }
    T* end() { return v_ ? v_->data() + v_->size() : nullptr; }
    const T* begin() const { return v_ ? v_->data() : nullptr; }
    const T* end() const { return v_ ? v_->data() + v_->size() : nullptr; }
};

struct TemplateDecl {
    u32 name;
    u32 ns = 0;
    u32 func_epoch = 0;
    u32 cand_mark = 0;
    i32 ttp_index = -1;
    u32 never_memo = 0;
    u32 probe_scalar = 0;
    u32 probe_ref = 0;
    u32 probe_void = 0;
#if FTLC_CUDA
    u32 probe_ret = 0;
#endif
    u32 fixed_params = 0;
    u32 loose_params = 0;
    u32 seq = 0;
    u16 probe_arr = 0;
    u16 probe_bound = 0;
    i8 probe = -1;
    i8 lazy_marked = -1;
    i8 sig_const = -1;
    i8 obj_quals = -1;
    bool deduce_tables = false;
    bool is_class = false;
    bool runtime = false;
    bool has_explicit = false;
    bool always_explicit = false;
    bool static_data = false;
    bool is_ctor = false, is_static = false;
    bool xobj = false;
    bool lambda_sig = false;
    bool fwd_decl = false;
    bool own_member_defs = false;
    bool sig_exact = false;
    bool deleted = false;
    bool is_alias = false;
    u8 alias_simple = 0;
    u8 alias_self = 0;
    u8 access = 0;
    bool is_var = false;
    bool class_fwd = false;
#if FTLC_CUDA
    bool file_own = false;
    u16 sig_required = 0;
    bool view_kept = false;
#endif
    bool ttp_exact = false;
    bool ttp_pack = false;
#if !FTLC_CUDA
    u16 sig_required = 0;
#endif
    usize pos = 0;
#if FTLC_CUDA
    TemplateDef* guide_of = nullptr;
    usize params_pos = 0;
#endif
    u32 guide_ret = 0;
    u32 sig_params = 0;
    u32 args_pos = 0;
    u32 body_pos = 0;
    u32 var_init = 0;
#if FTLC_CUDA
    u32 replaced_in = 0;
#endif
    u32 head_req_pos = 0, trailing_req_pos = 0;
    ThinVec<TParamDef> params;
    Type* pattern = nullptr;
    TemplateDef* next = nullptr;
    Func* plain = nullptr;
    Type* owner = nullptr;
    TemplateDef* def = nullptr;
    TemplateDef* outer = nullptr;
    LazyVec<TemplateDef*> members;
    LazyVec<TemplateDef*> guides;
    LazyVec<Pair<String, usize>> member_specs;
    String sig_shape;
    ThinVec<bool> pattern_defaults;
    LazyVec<TemplateDef*> partials;
    LazyVec<TemplateDef*> nested_defs;
    PartialPattern* pattern_memo = nullptr;
    Type* shape_of = nullptr;
    ThinVec<Type*> param_ids;
    ThinVec<i32> value_type_of;
    ThinVec<bool> value_packs;
    LazyVec<TemplateDef*> member_partials;
    ThinVec<Type*> pending;
    int constraints() const {
        int n = (head_req_pos != 0) + (trailing_req_pos != 0);
        for (const TParamDef& p : params) n += p.constraint_pos != 0;
        return n;
    }
    bool ttp_kinds_fit(const TemplateDecl* to) const {
        if (!ttp_exact) return true;
        usize n = params.back().is_pack ? to->params.size() : min(to->params.size(), params.size());
        for (usize j = 0; j < n; ++j) {
            const TParamDef& p = params[min(j, params.size() - 1)];
            if (!p.is_type != (!to->params[j].is_type && !to->params[j].is_template)) return false;
            if (p.is_pack && p.is_type && p.is_template != to->params[j].is_template) return false;
        }
#if FTLC_CUDA
        for (usize j = n; j < params.size() && to->params.back().is_pack; ++j)
            if (params[j].is_type != to->params.back().is_type) return false;
#endif
        return true;
    }
};
template <class V>
class LazyStringMap {
    using Map = StringMap<V>;
    Map* m_ = nullptr;
    inline static Map empty_table;
    Map& map() { return m_ ? *m_ : *(m_ = new Map); }
    Map& view() const { return m_ ? *m_ : empty_table; }

   public:
    LazyStringMap() = default;
    LazyStringMap(const LazyStringMap& o) : m_(o.m_ ? new Map(*o.m_) : nullptr) {}
    LazyStringMap& operator=(const LazyStringMap& o) {
        if (this != &o) delete m_, m_ = o.m_ ? new Map(*o.m_) : nullptr;
        return *this;
    }
    ~LazyStringMap() { delete m_; }
    auto begin() const { return view().begin(); }
    auto end() const { return view().end(); }
    usize size() const { return m_ ? m_->size() : 0; }
    auto find(StringView k) const { return m_ ? m_->find(k) : empty_table.end(); }
    V& operator[](const String& k) { return map()[k]; }
    template <class... A>
    auto emplace(A&&... a) {
        return map().emplace(std::forward<A>(a)...);
    }
    void erase(typename Map::iterator it) { m_->erase(it); }
#if FTLC_CUDA
    void erase_key(StringView k) {
        if (auto it = find(k); it != end()) m_->erase(it);
    }
#endif
    void clear() {
        if (m_) m_->clear();
    }
};
struct TemplateDef : TemplateDecl {
    Vec<u32> also_at;
#if !FTLC_CUDA
    usize view_unit = 0;
    bool view_ok = false;
#endif
    TemplateDef() = default;
    explicit TemplateDef(const TemplateDecl& d) : TemplateDecl(d) {}
    LazyStringMap<Type*> class_inst;
    bool program_spec = false;
    mutable u8 may_fail = 0;
    LazyStringMap<Type*> alias_inst;
    Type* tree = nullptr;
    u8 tree_state = 0;
    struct SubstMemo {
        bool ok;
        TArg arg;
    };
    LazyStringMap<SubstMemo> subst_memo;
    LazyStringMap<Vec<TArg>> dflt_memo;
    struct SatMemo {
        bool ok;
        u8 why_kind;
        usize why_param, why_pos;
        Type* why_a;
    };
    LazyStringMap<SatMemo> sat_memo;
    LazyStringMap<Func*> func_inst;
    struct ConvertsMemo {
        Type* arg;
        u64 shape;
        bool ok;
    };
    ThinVec<ConvertsMemo> converts_memo;
};
struct ConceptDef {
    TemplateDef* td;
    usize expr_pos, expr_end;
    u32 ns = 0;
    u32 unit = 0;
    mutable u8 shape = 255;
    ConceptDef* other = nullptr;
};

struct NameSlots {
    UnorderedMap<u32, u32>* at = nullptr;
    u32 n = 0;
};
template <class L, class Name>
i64 first_named(NameSlots& ix, const L& list, u32 sym, Name name) {
    if (list.size() <= 16) {
        for (usize i = 0; i < list.size(); ++i)
            if (name(list[i]) == sym) return i64(i);
        return -1;
    }
    if (!ix.at) ix.at = arena().make<UnorderedMap<u32, u32>>();
    for (; ix.n < list.size(); ++ix.n) ix.at->try_emplace(name(list[ix.n]), ix.n);
    auto it = ix.at->find(sym);
    return it == ix.at->end() ? -1 : i64(it->second);
}

struct MethodIndex {
    UnorderedMap<u32, Vec<Func*>> by_name;
    usize n = 0;
    Func* last = nullptr;
    bool covers(const ThinVec<Func*>& ms) const { return n == ms.size() && (!n || ms[n - 1] == last); }
    Vec<Func*> conversions;
    Vec<Func*> deleted_conversions;
    UnorderedMap<u32, Vec<TemplateDef*>> tmpl_by_name;
    usize nt = 0;
    TemplateDef* last_t = nullptr;
    usize bits_n = 0, bits_nt = 0;
    Func* bits_last = nullptr;
    TemplateDef* bits_last_t = nullptr;
    bool closed = false, own_conversions = false;
    bool ctor_defaults_changed = false;
    bool all_known = false, all_conversions = false;
    NameSlots statics, enumerators;
};

inline bool has_method_named(const StructDef* sd, u32 sym) {
    auto scan = [&] {
        return any_of(sd->methods.vec, [sym](const Func* m) { return m->method == sym && !m->is_ctor; });
    };
    const MethodIndex* ix = sd->method_index;
    if (!ix || !ix->covers(sd->methods.vec)) return scan();
    auto it = ix->by_name.find(sym);
    bool r = it != ix->by_name.end() && any_of(it->second, [](const Func* m) { return !m->is_ctor; });
#ifdef FTL_CHECKED
    if (r != scan()) Ftl::fatal("internal: the method index differs on '%s'", String(interner().name(sym)).c_str());
#endif
    return r;
}

struct LazyBody {
    usize pos;
    ThinVec<Var*> params;
    ThinVec<PlainPair<u32, TArg>> bindings;
    LazyBody(usize p, ListRef<Var*> ps) : pos(p), params(ps) {}
    LazyBody(usize p, ListRef<Var*> ps, ThinVec<PlainPair<u32, TArg>>&& b)
        : pos(p), params(ps), bindings(std::move(b)) {}
};

namespace {
struct Deduction;

using namespace Types;

enum class EntryKind : u8 { Var, Func, Type, EnumConst, Template, Namespace };
enum class InitKind : u8 { Direct, Copy, List, CopyList };
struct CopyPart {
    bool subobject = false, member = false, src_const = false;
};

struct Entry {
    EntryKind kind;
    bool rt = false;
    bool member = false;
    bool in_std = false;
    u32 depth;
    void* p;
    i64 value;
    u32 ns = 0;
    u32 seq = 0;

    static constexpr i64 c_const_typedef = 2;
    Entry() = default;
    Entry(EntryKind k, u32 d, void* ptr, i64 v, bool in_rt = false, u32 n = 0, bool mem = false, bool std = false)
        : kind(k), rt(in_rt), member(mem), in_std(std), depth(d), p(ptr), value(v), ns(n) {}
};
inline bool names_type(const Entry* e) {
    return e
        && (e->kind == EntryKind::Type || (e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class));
}

struct NsInfo {
    u32 sym;
    u32 parent;
    bool inl;
    bool header;
#if FTLC_CUDA
    u32 at = 0;
#endif
    Vec<u32> usings;
    Vec<usize> using_pos{};
    SrcLoc loc{};
    usize using_std_pos = 0;
    Vec<u32> reads{};
    usize unit = 0;
};

struct DeclSpec {
    Type* ty = nullptr;
    u32 align = 0;
    u32 spec_align = ~0u;
    bool is_static = false, is_typedef = false, is_extern = false, is_const = false, is_auto = false;
    bool decltype_auto = false;
    bool atomic_auto = false;
    bool memptr_cleared = false, memptr_const = false, memptr_const_kw = false;
#if FTLC_CUDA
    bool is_tls = false, threadprivate = false;
#else
    bool is_tls = false;
#endif
    bool static_kw = false;
    bool is_virtual = false, is_friend = false, is_explicit = false;
    bool is_constexpr = false;
    bool is_consteval = false;
    bool is_constinit = false;
    bool is_inline = false;
    bool const_kw = false, is_mutable = false;
    u8 cv = 0;
    bool packed = false;
    bool own_cleanup = false;
    Func* cleanup = nullptr;
    Func* spec_cleanup = nullptr;
    Type* auto_first = nullptr;
    u32 constraint_at = 0;
    u32 from = 0;
};

struct FmtSpec {
    int flags = 0, width = 0, prec = -1;
    char length = 0;
    char conv = 0;
    bool prec_arg = false;
};

enum : int { FmtLeft = 1, FmtZero = 2, FmtPlus = 4, FmtSpace = 8, FmtUnsigned = 16, FmtHex = 32, FmtUpper = 64,
    FmtOctal = 128, FmtAlt = 256 };

enum FmtLen : u8 { LenNone, LenHH, LenH, LenL, LenLL, LenBigL, LenJ, LenZ, LenT };
struct FmtDirective {
    i64 width = 0, prec = -1;
    usize width_star = SIZE_MAX, prec_star = SIZE_MAX, len_at = 0;
    const char* len_name = nullptr;
    u32 width_digits = 0, prec_digits = 0;
    int flags = 0;
    FmtLen len = LenNone;
    bool extended = false;
};
void parse_fmt_length(StringView f, usize& i, FmtDirective& d);
void parse_fmt_directive(StringView f, usize& i, FmtDirective& d);

struct ConstEval;
struct GenericLambda {
    struct Cap {
        u32 name, field;
        bool by_ref;
        Var* var;
    };
    usize param_pos = 0, body_pos = 0;
    Vec<Cap> caps;
    Vec<Pair<Var*, u32>> renames;
    UnorderedMap<String, Func*> inst;
    Type* outer_cls = nullptr;
    TemplateDef* tmpl = nullptr;
    u32 ns = 0;
    bool is_static = false;
    bool is_mutable = false;
    bool sig_done = false;
    ThinVec<PlainPair<u32, TArg>> outer_bindings;
    Vec<Pair<u32, Entry>> outer_names;
    Vec<u32> outer_usings, outer_lib_usings;
    TemplateDef* sig = nullptr;
    TemplateDef* cons = nullptr;
    const Func* outer_fn = nullptr;
#if FTLC_CUDA
    const Func* member_fn = nullptr;
#endif
};
struct ContractScope {
    usize from, to;
    const Func* fn;
    u32 depth;
    bool post;
    bool no_object;
    bool const_object;
};
struct PostExit {
    Func* fn;
    Var* result;
    u32 label, jumps;
};

class TokenStream {
    Vec<Token>& v_;
    Token* p_;

   public:
    explicit TokenStream(Vec<Token>& v) : v_(v), p_(v.data()) {}
    operator Vec<Token>&() const { return v_; }
    [[gnu::always_inline]] Token& operator[](usize i) const { return p_[i]; }
    Token* data() const { return p_; }
    Token* begin() const { return p_; }
    Token* end() const { return p_ + v_.size(); }
    Token& back() const { return end()[-1]; }
    usize size() const { return v_.size(); }
    bool empty() const { return v_.empty(); }
    usize capacity() const { return v_.capacity(); }
    void reserve(usize n) { v_.reserve(n), p_ = v_.data(); }
    void resize(usize n) { v_.resize(n), p_ = v_.data(); }
    void push_back(const Token& t) { v_.push_back(t), p_ = v_.data(); }
    template <class It> void append(It from, It to) { v_.insert(v_.end(), from, to), p_ = v_.data(); }
    void erase(usize i) { v_.erase(v_.begin() + i); }
};

struct TokenCursor {
    TokenStream toks_;
    mutable usize peek_lim_ = 0;
};

struct ParseState {
    usize pos_ = 0;
    Func* fn_ = nullptr;
    usize exc_boundary_ = 0, live_floor_ = 0;
    Type* cur_class_ = nullptr;
    Type* body_class_ = nullptr;
    Var* this_var_ = nullptr;
    u32 floor_ = 0;
    u32 cur_ns_ = 0;
    int class_body_depth_ = 0;
    u32 class_inst_depth_ = 0;
    u32 nest_depth_ = 0;
    u32 decltype_depth_ = 0;
    int decl_ns_ = -1;
    bool no_gt_ = false;
    bool decl_types_lazy_ = false;
    bool decl_ptr_lazy_ = false;
    bool in_type_arg_ = false;
    bool ref_return_ctx_ = false;
#if FTLC_CUDA
    bool template_text_ = false;
#endif
    Func* no_odr_use_fn_ = nullptr;
    Func* no_capture_fn_ = nullptr;
    Var* ret_slot_ = nullptr;
    usize split_pos_ = SIZE_MAX;
    usize rename_pos_ = SIZE_MAX;
    Token rename_tok_{};
    const ContractScope* contract_ = nullptr;
    PostExit* post_exit_ = nullptr;
    usize last_contracts_ = 0;
    Type* qual_class_ = nullptr;
};

struct SoftState {
    Vec<Type*>* lambda_auto_types_ = nullptr;
    Vec<u8>* lambda_auto_lvalues_ = nullptr;
    Vec<Type*>* lambda_auto_arrays_ = nullptr;
    GenericLambda* pattern_lambda_ = nullptr;
    Func* default_arg_fn_ = nullptr;
    Type* init_class_ = nullptr;
    usize temps_floor_ = 0;
    u32 cond_body_depth_ = 0, cond_decl_depth_ = 0;
    int conv_ctor_depth_ = 0;
    bool in_pattern_ = false;
    bool sfinae_ = false, sfinae_fail_ = false;
    bool spec_pending_ = false;
    bool no_exc_check_ = false;
    bool trait_in_context_ = false;
};
static_assert(std::is_trivially_copyable_v<ParseState> && std::is_trivially_copyable_v<SoftState>);

class Parser : TokenCursor, ParseState, SoftState {
    friend struct ConstEval;
    friend struct Loader;
    friend struct ViewMaker;

   public:
    Parser(LexResult& lx, usize user_start, bool cxx)
        : TokenCursor{TokenStream(lx.tokens)}, lx_(lx), user_start_(user_start) {
        prog_.cxx = cxx;
        param_rare_ = lx.restrict_forms ? param_restrict_forms : 0;
        for (auto [h, sym] : lx.lib_hooks) hook_sym_[h] = sym;
        if (lx.lib_load) {
            decl_open_ += library_mark_demand_keys(lx.lib_load, decl_pending_, interner().size() + 64);
            for (auto [h, sym] : lx.lib_hooks)
                if (sym < decl_pending_.size() && (decl_pending_[sym] & 2)
                    && (usize(h) < hook_names_begin || usize(h) >= hook_entry_begin))
                    decl_pending_[sym] |= 4;
        }
        for (int w = int(Warn::ReturnLocalAddr); w < int(Warn::Count); ++w)
            wall_ |= warn_on(static_cast<Warn>(w));
        prog_.strings = &lx.strings;
#if FTLC_CUDA
        table_.resize(interner().size() + 4096);
#else
        table_.resize(interner().size() + 64);
#endif
        mark_member_name(S_npos);
        scopes_.emplace_back();
        lazy_decl_end_ = min(lx.runtime_end, user_start);
        if (!lx.plugin_attrs.empty()) sym_derive_mark_ = interner().intern("__ftl_derive");
        if (!lx.plugins_used.empty() || sym_derive_mark_) sym_support_mark_ = interner().intern("__ftl_support");
        if (Plugin::whole_program)
            for (const Plugin::Plugin* pl : lx.plugins_used) view_on_ |= pl->collect || pl->check || pl->emit;
        usize coro_room = 0;
        if (cxx) {
            u32 sym_aw = interner().intern("co_await"), sym_y = interner().intern("co_yield"),
                sym_r = interner().intern("co_return");
            usize co_words = 0;
            Vec<usize> co_drop;
            bool lib_words = lx.exc_coro_words != 3;
            const u8 words = lx.exc_coro_words == 1 ? 0 : lx.marks.words;
            const bool exc_words = words & (LexResult::WordThrow | (lib_words ? LexResult::WordExcLib : 0));
            const bool every_word = (words & LexResult::WordCoro)
                || ((words & LexResult::WordContract) && (lex_options.contracts || lex_options.cxx26));
            auto settled = [&] {
                return !every_word && (has_exc_ || !exc_words)
                    && (contract_words_ || !(words & LexResult::WordContract));
            };
#if FTLC_CUDA
            const bool coro_words = words & LexResult::WordCoro;
#endif
            for (usize i = settled() ? toks_.size() : user_start; i < toks_.size(); ++i) {
                if (toks_[i].kind != Tok::Ident) continue;
                if (toks_[i].sym == S_throw || toks_[i].sym == S_try
                    || (lib_words && !has_exc_ && exc_library_word(toks_[i].sym)))
                    has_exc_ = true;
                if (toks_[i].sym - S_contract_assert <= S_pre - S_contract_assert) [[unlikely]]
                    contract_word(i, user_start);
                if ((has_exc_ || contract_words_) && settled()) break;
#if FTLC_CUDA
                if (!coro_words) [[likely]]
                    continue;
#endif
                if (toks_[i].sym == sym_aw || toks_[i].sym == sym_y || toks_[i].sym == sym_r) {
                    has_coro_ = true, ++co_words;
                    if (toks_[i].sym == sym_aw && i > user_start && toks_[i - 1].kind == Tok::Ident
                        && toks_[i - 1].sym == S_operator) {
                        toks_[i - 1].sym = interner().intern("__ftl_op_co_await");
                        has_op_co_await_ = true;
                        co_drop.push_back(i);
                    }
                }
            }
            if (!co_drop.empty()) {
                usize to = co_drop[0], k = 0;
                for (usize i = to; i < toks_.size(); ++i) {
                    if (k < co_drop.size() && co_drop[k] == i) { ++k; continue; }
                    toks_[to++] = toks_[i];
                }
                toks_.resize(to);
                for (usize j = co_drop.size(); j-- > 0;) shift_token_tables(co_drop[j], -1);
                peek_lim_ = 0;
            }
            if (has_coro_) has_exc_ = true, prog_.has_handlers = true;
            if (has_coro_) coro_room = 2 * (toks_.size() - user_start) + 512 * co_words;
            sym_co_await_ = sym_aw;
            sym_co_yield_ = sym_y;
            sym_co_return_ = sym_r;
            sym_co_await_kw_ = interner().intern("__ftl_co_await_kw");
            sym_co_ret_kw_ = interner().intern("__ftl_co_ret_kw");
            sym_co_yield_kw_ = interner().intern("__ftl_co_yield_kw");
            sym_co_ret_val_ = interner().intern("__ftl_co_ret_val");
        }
        token_room_ = 65536 + lx.lazy_bytes / 2 + lx.lib_demand_room + coro_room;
        usize room = toks_.size() + token_room_ + min<usize>(lx.plugin_attrs.size() * 16384, usize{1} << 22);
        if (cxx && template_token_room) {
            if (toks_.capacity() >= room + template_token_room / 64) room = toks_.capacity();
            else room += template_room_beside(room);
        }
        if (room > UINT32_MAX) fatal("too many tokens: a compile holds at most 4G (token positions are 32-bit)");
        toks_.reserve(room);
        prog_end_ = toks_.size();
        if (unit_langs_) {
            lib_cxx_ = cxx;
            user_end_ = toks_.size();
            c_lib_begin_ = parse_setup.c_lib_begin;
            c_lib_end_ = parse_setup.c_lib_end;
#if FTLC_CUDA
        }
        if (unit_langs_ || view_filter_) {
#endif
            unit_starts_.push_back(user_start_);
            for (usize i = user_start_; i < toks_.size(); ++i)
                if (toks_[i].kind == Tok::Ident && toks_[i].sym == sym_tu_end_) unit_starts_.push_back(i + 1);
        }
        if (!toks_.empty()) {
            Token past_end = toks_.back();
            if (exchange(past_end.kind, Tok::Eof) != Tok::Eof) toks_.push_back(past_end);
            toks_.push_back(past_end);
        }
        if (!cxx || unit_langs_) c_names();
        for (i32& o : hook_off_) o = -1;
        auto_ret_ = arena().make<Type>();
        auto_ret_->kind = TypeKind::Void;
        auto_ref_ret_ = arena().make<Type>();
        auto_ref_ret_->kind = TypeKind::Void;
        decltype_auto_ret_ = arena().make<Type>();
        decltype_auto_ret_->kind = TypeKind::Void;
    }

    Program run();

   private:
    LexResult& lx_;
    usize user_start_;
    usize user_pos_ = 0;
    Program prog_;
    Vec<Vec<Entry>> table_;
    struct ScopeStack {
        Vec<Vec<u32>> v;
        usize n = 0;
        usize size() const { return n; }
        Vec<u32>& back() { return v[n - 1]; }
        Vec<u32>& operator[](usize i) { return v[i]; }
        void emplace_back() {
            if (n == v.size()) v.emplace_back();
            ++n;
        }
        void pop_back() { v[--n].clear(); }
    };
    ScopeStack scopes_;
    UnorderedMap<u32, Type*> tags_;
    Vec<Pair<Func*, LazyBody*>> decl_only_insts_;
#if FTLC_CUDA
    UnorderedMap<u32, Vec<usize>> specializations_;
#endif
    Vec<Pair<Func*, usize>> decl_only_members_;
    bool program_end_ = false;
#if !FTLC_CUDA
#endif
    bool ref_images_ = false;
    bool unit_sees(usize at) const {
        return !tu_main_lines_ || program_end_ || !cxx() || at < user_start_ || in_runtime() || copied_from(at) >= tu_start_
            || unit_has_read_of(toks_[at].line);
    }
    Vec<Pair<usize, usize>> copies_;
    usize copied_from(usize at) const {
        if (at < prog_end_ || copies_.empty()) [[likely]]
            return at;
        auto it = std::ranges::upper_bound(copies_, at, {}, &Pair<usize, usize>::first);
        return it == copies_.begin() ? at : std::prev(it)->second;
    }
    bool foreign_pos() const { return copied_from(pos_) < tu_start_; }
    void define_decl_only_instances();
#if FTLC_CUDA
    bool specialized_later(const Func* f, const LazyBody* lazy);
#endif
    u32 last_function_named(u32 name);
    bool link_earlier_unit_instance(Func* f);
    bool link_member_specialization(Func* f);
    Vec<u32> last_named_, earlier_named_;
#if FTLC_CUDA
    Vec<NsInfo> nss_{NsInfo{0, 0, false, false, 0, {}}};
#else
    Vec<NsInfo> nss_{NsInfo{0, 0, false, false, {}}};
#endif
    Vec<Pair<u32, u32>> block_usings_;
    struct BlockDefaults {
        int depth;
        Func* f;
        ThinVec<u32> outer;
    };
    Vec<BlockDefaults> block_defaults_;
    bool block_defaults_out_ = false;
    Vec<Pair<u32, const char*>> range_usings_;
    struct RangeName {
        u32 depth, sym, mapped, ns, call;
    };
    u32 ranges_callee(u32 sym, u32 mapped);
    Vec<RangeName> range_names_;
    UnorderedMap<StringView, Func*> runtime_;
    bool static_init_ = false;
    bool fold_wide() const { return !fn_ || static_init_ || c_constexpr_init_; }
    bool no_lean_ = false;
    i8 tgmath_ = -1;
    bool using_call_ = false;
    bool adl_lib_soft_ = false;
    bool prefer_user_ = false;
#if FTLC_CUDA
    bool std_only_ = false;
    bool global_only_ = false;
    u32 including_unit() const {
        return !in_runtime() && parse_setup.unit_includes && !parse_setup.unit_includes->empty() ? reading_unit() : ~0u;
    }
    const Vec<String>& library_headers() const {
        const u32 unit = including_unit();
        const auto* includes = parse_setup.unit_includes;
        return unit != ~0u && unit < includes->size() ? (*includes)[unit] : lx_.includes;
    }
    bool library_header(StringView name) const { return contains(library_headers(), name); }
    bool math_included() const;
    bool math_header() const;
    bool c_math_only(u32 sym, bool global) const;
    mutable Vec<u8> std_math_syms_;
    bool c_math_at(u32 sym, usize at) const;
    Expr* c_math_ref(Func* first, SrcLoc loc);
    bool lone_math(const Func* f, bool templates = false) const;
#endif
    bool site_used_ = false;
    bool explicit_inst_ = false;
    bool cstyle_cast_ = false;
    bool view_on_ = false;
    bool collecting_ = false;
    bool header_type_ = false;
    bool shown_scoped_ = false;
    bool alias_ok_ = true;
    bool wall_ = false;
    bool skip_decl_t_args_ = false;
    bool has_exc_ = false;
    bool decl_inline_ = false;
    bool block_fn_decl_ = false;
    bool c_fnptr_params_ = false;
    Type* volatile_void_ = nullptr;
    bool sure_fail_ = false;
    bool tu_unit_defs_built_ = false;
    bool catch_all_ = false;
    bool fn_try_rethrow_ = false;
    bool nothrow_new_ = false;
    bool dtor_members_in_try_ = false;
    bool ce_no_ptr_int_ = false;
    bool last_noexcept_ = false;
    bool last_const_qual_ = false;
    u8 last_ref_qual_ = 0;
    bool deleted_templates_ = false;
    bool temp_probed_ = false;
    bool ld_used_seen_ = false;
    bool builtin_std_ = false;
    bool range_init_list_ = false;
    u8 cmp_param_operands_ = 0;
    bool in_base_clause_ = false;
    bool dup_elif_ = false;
    bool final_pending_ = false;
    bool memptr_cv_taken_ = false;
    bool ref_cond_decl_ = false;
    bool sb_inner_ = false;
    bool pick_only_ = false;
    bool in_support_ = false;
    bool fn_try_pending_ = false;
    bool last_vol_qual_ = false;
    bool in_deleted_check_ = false;
    bool temp_probe_ = false;
    bool cond_dt_prv_ = false;
    bool declarator_packed_ = false;
    Func* label_fn_ = nullptr;
    Vec<Stmt*> switches_;
    Vec<Type*> switch_types_;
    Vec<u32> switch_depth_;
    UnorderedSet<Func*> c_static_fns_;
    UnorderedSet<u64> header_statics_parsed_;
    Func* bcp_fn_ = nullptr;
    bool asm_impossible_now(Expr* e) const;
    UnorderedMap<u32, void*> c_enum_tags_;
    UnorderedMap<Stmt*, Type*> bigint_switch_ty_;
    UnorderedMap<Stmt*, Expr*> wide_case_;
    int static_counter_ = 0;
    int hidden_counter_ = 0;
    struct FnStatic {
        Func* fn;
        u32 name;
        Var* var;
    };
    Vec<FnStatic> fn_statics_;
#if FTLC_CUDA
    void note_static(u32 name, Var* v);
#endif
    Vec<Func*> lazy_queue_;
    UnorderedMap<Func*, Vec<Func*>> probe_callees_;
    int body_soft_ = -1;
    int nttp_counter_ = 0;
    u32 tparam_types_parsed_ = 0;
    int lambda_counter_ = 0;
    int class_qual_ns_ = -1;
    int global_serial_ = 0;
    u32 try_depth_ = 0;
    u32 coro_self_name_ = 0;
    u32 fn_depth_ = 0;
    u32 local_label_count_ = 0;
    u32 lookup_gen_depth_ = 0;
    u32 pattern_pack_sym_ = 0;
    u32 lk_epoch_ = 0;
    u32 pending_marks_ = 0;
    u32 lazy_decl_sym_ = 0;
    u32 not_noexcept_ = 0;
    u32 ce_hit_gen_ = 0;
    u32 bounds_quiet_ = 0;
    u32 local_classes_ = 0;
    struct PtrPairHash {
        template <class A, class B> usize operator()(const Pair<A, B>& k) const {
            return uptr(k.first) * 0x9E3779B97F4A7C15ULL ^ uptr(k.second);
        }
    };
    UnorderedMap<Pair<const Func*, u32>, u32, PtrPairHash> local_names_;
    UnorderedMap<const StructDef*, u32> local_disc_;
    u32 int_div_next_ = 0;
    int stmt_expr_level_ = -1;
    usize stmt_expr_outer_mark_ = 0;
    Func* stmt_expr_fn_ = nullptr;
    u32 stmt_expr_depth_ = 0;
    UnorderedMap<Func*, Function<void()>> late_lambdas_;
    UnorderedMap<Func*, ThinVec<PlainPair<u32, TArg>>> lambda_dflt_bindings_;
    Vec<Type*> poly_classes_;
    usize poly_unit_start_ = 0;
    bool unit_member_defs_ = false;
    UnorderedSet<const Func*> unit_end_made_;
    struct SubId {
        Type* cls;
        u32 word;
        i32 id;
    };
    Vec<SubId> sub_ids_;

    bool fixed_param(TemplateDef* td, usize i);
    bool ruled_out(TemplateDef* td, const Vec<Expr*>& args);
    bool converts_memoized(TemplateDef* td, usize i, Expr* a, Type* p);
    u8 arg_obj_cv(const Expr* a) const;
    ConvSeq conv_seq(Func* f, Type* p, Expr* a, bool is_this, bool std_only = false, bool strict = true);
    ConvSeq conv_seq_full(Func* f, Type* p, Expr* a, bool is_this, bool std_only, bool strict);
    bool list_converts(Type* b, Expr* a);
    ConvSeq implicit_seq(Expr* a, Type* p) { return conv_seq(nullptr, p, a, false); }
    bool converts(Expr* a, Type* p) { return implicit_seq(a, p).viable(); }
    static int seq_rank(const ConvSeq& s) {
        return !s.viable() ? -1 : s.kind == ConvSeq::Standard ? s.rank : s.kind == ConvSeq::Ellipsis ? 4 : 3;
    }
    bool object_cv_dropped(const Func* f, const Expr* a) const;
    int compare_ics(const ConvSeq& x, const ConvSeq& y);
    int comparison_pick(ExprKind op, Expr* l, Expr* r, SrcLoc loc, Expr** built);
    int builtin_vs(Func* f, u32 sym, const Vec<Expr*>& ops);
    bool has_matching_ne(Func* f, Expr* a, Expr* b, SrcLoc loc);
    Func* last_op_fn_ = nullptr;
    Func* deleted_op_fn_ = nullptr;
    Func* amb_op_fns_[2] = {};
    struct IcsCand {
        Func* f;
        usize skip;
        SmallVec<ConvSeq, 4> seqs;
    };
    template <class T> struct Scratch {
        Vec<Vec<T>>& pool;
        Vec<T> v;
        explicit Scratch(Vec<Vec<T>>& p) : pool(p) {
            if (!pool.empty()) v = std::move(pool.back()), pool.pop_back();
        }
        Scratch(const Scratch&) = delete;
        Scratch& operator=(const Scratch&) = delete;
        ~Scratch() {
            if (!v.capacity()) return;
            v.clear();
            pool.push_back(std::move(v));
        }
    };
    Vec<Vec<Func*>> func_scratch_;
    Vec<Vec<Type*>> type_scratch_;
    Vec<Vec<IcsCand>> ics_scratch_;
    int better_candidate(const IcsCand& x, const IcsCand& y);
    bool unordered_templates(const IcsCand& x, const IcsCand& y);
    int tie_break(Func* f, usize fskip, Func* g, usize gskip, usize fargs = SIZE_MAX, usize gargs = SIZE_MAX);
    Func* pick_overload(const Vec<Func*>& cands, Vec<Expr*>& args, SrcLoc loc, const char* what, u32 name,
                        bool obj_first = false, bool copy_init = false);
    [[noreturn, gnu::noinline, gnu::cold]] void no_match_error(const Vec<Func*>& cands, Vec<Expr*>& args, SrcLoc loc,
                                                               const char* what, u32 name, Func* dropped,
                                                               usize dropped_skip, usize dropped_arg);
    [[noreturn, gnu::noinline, gnu::cold]] void ambiguous_conversion(Func* best, const Vec<Expr*>& args, usize i,
                                                                     usize skip, SrcLoc loc);
    bool sole_viable(Func* f, const Vec<Expr*>& args, const char* what, bool obj_first);
    Func* pick_ranked(const Vec<Func*>& cands, Vec<Func*>* narrowed, Vec<Expr*>& args, SrcLoc loc, const char* what, u32 name,
                      bool obj_first, bool copy_init);
    bool pick_memo_key(const Vec<Func*>& cands, const Vec<Expr*>& args, const char* what, bool obj_first,
                       bool copy_init, String& key);
    bool narrow_by_class(const Vec<Func*>& cands, const Vec<Expr*>& args, Vec<Func*>& out);
    struct PickMemo { Func* best; u64 revision; bool scalar; };
    UnorderedMap<Pair<const Type*, const Func*>, Func*, PtrPairHash> owning_decls_;
    UnorderedMap<String, Func*> owning_picks_;
    UnorderedMap<String, PickMemo> pick_memo_;
    u64 overload_revision_ = 0, defaults_changed_ = 0;
    bool ctor_defaults_changed_ = false;
    static constexpr char op_what[] = "operator";
    Func* x87_math_target(Func* f, const Vec<Expr*>& args);
    Expr* call_func(Func* f, Vec<Expr*> args, SrcLoc loc, bool obj_first = false);
    bool cmath_bool_fn(const Func* f);
    bool implicit_move_suppressed(StructDef* sd);
    Vec<Expr*> noproto_calls_;
    Vec<Func*> noproto_fns_;
    void finish_noproto_calls(bool last);
    void link_alloc_ops();
    UnorderedSet<usize> lambda_lists_;
    bool naming_alias_ = false;
    const Entry* class_entry(u32 sym) const;
    const Entry* declared_before(u32 sym, const Entry* e, u32 at) const;
    bool tgmath();
    Func* tgmath_target(Func* f, const Vec<Expr*>& args);
    Expr* typeid_object(Type* t, SrcLoc loc);
    Expr* typeid_dynamic(Expr* v, SrcLoc loc);
    Func* dyn_typeid_ = nullptr;
    Var* dyn_typeid_tab_ = nullptr;
    String mangle(Type* t);
    String mangle_plain(Type* t);
#if FTLC_CUDA
    String mangle_targ(const TArg& a);
    String mangle_dependent(Type* t);
    template <class F> Type* open_type(F make);
    String mangle_scope(u32 ns);
    String mangle_scope(const TemplateDef* td);
#endif
    UnorderedMap<String, Var*> typeids_;
    UnorderedMap<String, u32> typeid_names_;
    UnorderedMap<StructDef*, Var*> class_typeids_;
    Expr* call_func_args(Func* f, Vec<Expr*>& args, usize sret, SrcLoc loc);
    Expr* call_overload_set(const Entry* e, Vec<Expr*>& args, Vec<TArg>* explicit_args, SrcLoc loc);
    Expr* call_overload_set_noted(const Entry* e, Vec<Expr*>& args, Vec<TArg>* explicit_args, SrcLoc loc);
    Expr* call_overload_set_impl(const Entry* e, Vec<Expr*>& args, Vec<TArg>* explicit_args, SrcLoc loc);
#if FTLC_CUDA
    const Entry* earlier_outer_entry(const Entry& e, u32 ns, u32 sym);
    void drop_undeclared_cands(Vec<Func*>& cands) const;
    void prefer_program_cands(Vec<Func*>& cands, Vec<Expr*>& args, u32 name, bool unqualified, SrcLoc loc);
#endif
    bool scalar_elem_mismatch(Expr* x, Type* t) {
        if (!x->ty || !x->ty->is_scalar() || x->kind == ExprKind::InitList || x->kind == ExprKind::Desig) return false;
        return t->is_ptr() ? !converts(x, t) : t->is_enum && !same_type(Types::unqual(x->ty), Types::unqual(t));
    }
#if FTLC_CUDA
    void add_own_cands(u32 sym, Vec<Expr*>& args, const Vec<TArg>* explicit_args, Vec<Func*>& cands);
    bool library_chosen(u32 sym, const Entry* lib, Vec<Expr*>& args, const Vec<TArg>* explicit_args);
    bool program_first(u32 sym, const Vec<Expr*>& args);
    bool find_program_first(u32 sym, bool list) const;
    UnorderedMap<u64, bool> program_first_;
#endif
    void add_used_lib_cands(u32 f, Vec<Expr*>& args, const Vec<TArg>* explicit_args, Vec<Func*>& cands);
#if FTLC_CUDA
    void using_overloads(const Entry* e, Func* head, bool unqualified, Vec<Expr*>& args, Vec<Func*>& cands);
#else
    bool using_overloads(const Entry* e, Func* head, Vec<Expr*>& args, Vec<Func*>& cands);
#endif
    void add_template_cands(TemplateDef* first, Vec<Expr*>& args, const Vec<TArg>* explicit_args, Vec<Func*>& cands);
    void adl_cands(u32 sym, Vec<Expr*>& args, const Entry* seen, Vec<TArg>* explicit_args, Vec<Func*>& cands);
    struct AdlSet {
        Vec<Type*> tys;
        Vec<u32> nss;
        Vec<u32> own;
        Vec<Type*> classes;
        bool lib_class = false;
        bool global_user = false;
        bool unnamed = false;
        u32 epoch = UINT32_MAX;
    };
    UnorderedMap<u64, AdlSet*> adl_sets_;
    const AdlSet& adl_set(const Vec<Expr*>& args);
    bool adl_ = false;
    u32 adl_sym_ = 0;
    Expr* adl_ref_ = nullptr;
    Expr* block_ref_ = nullptr;
    void collect_methods(Type* cls, u32 name, Vec<Func*>& out);
    [[gnu::noinline]] bool declares_deleted(Type* cls, u32 name);
    Expr* user_operator(StringView op, Vec<Expr*> operands, SrcLoc loc, bool exact = false);
    Expr* user_operator_noted(StringView op, Vec<Expr*> operands, SrcLoc loc, bool exact);
    Expr* user_operator_impl(StringView op, Vec<Expr*> operands, SrcLoc loc, bool exact);
    Vec<Entry> directive_mates(u32 sym, const Entry* e);
    Expr* user_operator_found(u32 sym, Vec<Expr*> operands, SrcLoc loc, bool exact);
    bool operands_better(Func* x, Func* y, Expr* l, Expr* r);
    struct NoUserOp;
    u64 no_user_op_key(u32 sym, const Vec<Expr*>& operands, NoUserOp& k, bool exact, bool any = false);
    static bool verify_memos() { return verify_memo_on; }
    Expr* method_call(Expr* obj, u32 name, Vec<Expr*>& args, SrcLoc loc, bool user_site = false);
    Func* surrogate_pick(Expr* obj, const Vec<Expr*>& args, Type** fty_out, SmallVec<ConvSeq, 4>* best_seqs, bool* amb);
    Expr* surrogate_call(Func* m, Type* fty, Expr* obj, Vec<Expr*>& args, bool amb, SrcLoc loc);
    Expr* method_call_noted(Expr* obj, u32 name, Vec<Expr*>& args, SrcLoc loc, bool user_site);
    Expr* method_call_impl(Expr* obj, u32 name, Vec<Expr*>& args, SrcLoc loc, bool user_site = false, Func** resolved = nullptr);
    void use(Func* f);
    void named_fn(Func* f);
    bool is_base_of(Type* base, Type* derived, u32* offset);
    bool base_or_lib_base(Type* base, Type* derived) {
        return is_base_of(base, derived, nullptr) || lib_base_of(base, derived);
    }
    bool nv_base_offset(Type* base, Type* derived, u32* offset);
    const VBase* vbase_path(Type* base, Type* derived, u32* off);
    Expr* vbase_lvalue(Expr* obj, const VBase& v);
    Expr* fill_vbptrs(Type* sub, Expr* sub_obj, Expr* complete_obj, Type* complete);
#if FTLC_CUDA
    Expr* tag_this(Expr* self, Expr* sub);
    Var* untag_this(Vec<Stmt*>& out, SrcLoc loc);
#else
    Var* vb_skip_flag_var();
#endif
    Expr* zero_owning(Type* cls, Expr* obj, SrcLoc loc);
    Expr* ctor_into(Func* c, Vec<Expr*> full, SrcLoc loc);
    Expr* raw_storage(Expr*& obj, SrcLoc loc);
#if FTLC_CUDA
    Expr* as_subobject(Type* base, Expr* call, Expr* sub = nullptr);
#else
    Expr* as_subobject(Type* base, Expr* call);
#endif
    Expr* vbase_init(Type* cls, Expr* self, const Vec<Pair<Type*, Vec<Expr*>>>* inits, SrcLoc loc,
                     bool as_sub = false, const Function<void(const VBase&)>& built = {});
    Type* vb_sub_cls_ = nullptr;
    Type* implicit_base_ = nullptr;
    Expr* construct_subobject(Type* t, Expr* obj, Vec<Expr*>& args, SrcLoc loc);
#if !FTLC_CUDA
    Var* vb_skip_flag_var_ = nullptr;
#endif
    Vec<Pair<StructDef*, Vec<Var*>>> vbase_temps_;
    Var* dtor_sub_ = nullptr;
    Var* vb_entry_ = nullptr;
#if FTLC_CUDA
    Var* ctor_sub_ = nullptr;
#endif
    bool implicit_copy_takes_const(Type* cls, bool assign = false);
#if FTLC_CUDA
    bool copy_takes_const(Type* t, bool assign = false);
#endif
    UnorderedMap<uptr, bool> copy_takes_const_;
    Expr* upcast(Expr* p, Type* to_base, bool glvalue = false);
    usize base_subobjects(Type* base, Type* d);
    Type* lib_base_type(Type* t);
    bool lib_base_of(Type* base, Type* cls, u32* off = nullptr) {
        Type* lb = base->is_owning() && cls->is_class() ? lib_base_type(cls) : nullptr;
        if (!lb || !same_type(lb, Types::unqual(base))) return false;
        const VBase* via = nullptr;
        return !off || (find_field(cls, S___base, off, &via) && !via);
    }
    Expr* lib_subobject(Expr* e);
    bool class_declares(Type* cls, u32 name);
    bool lib_base_method(Type* cls, u32 name);
    Func* declare_func(u32 name, Type* ty, SrcLoc loc, Vec<Var*>& params);
    Func* declare_func_impl(u32 name, Type* ty, SrcLoc loc, Vec<Var*>& params);
    int inline_ns_redeclared(const Func* f, u32 sym, u32 ns, SrcLoc loc);
    Var* new_var(u32 name, Type* ty);
    Func* internal_func(u32 name, Type* ret, ListRef<Type*> ps, InitList<const char*> names = {});
    struct InFunc {
        Override<Func*> fn;
        Override<usize> boundary;
        Override<bool> check;
        Override<u32> uneval;
        InFunc(Parser& p, Func* f)
            : fn(p.fn_, f), boundary(p.exc_boundary_, p.live_.size()), check(p.no_exc_check_, false),
              uneval(p.decltype_depth_, 0) {}
    };
    void add_sret_param(Type*& fty, Vec<Var*>& params, const Type* shared = nullptr);
    void add_hidden_params(Vec<Var*>& params, Type* self_cls, Type* ret);
    static bool same_signature(Type* a, Type* b) { return same_signature_from(a, 0, b, 0); }
    static bool same_signature_from(Type* a, usize ai, Type* b, usize bi);
    void set_defaults(Func* f, Vec<Var*>& params);
    ParamCv param_cv(Type* fty, ListRef<Var*> params);
    Expr* default_arg(Func* f, u32 pos, SrcLoc use);
    UnorderedMap<u32, Vec<Var*>> dflt_params_;
    Func* assert_fn_ = nullptr;
    String assert_fn_name_;
    const String& assert_func_name();
    String func_name() const;
    String pretty_name(const Func* f) const;
    String member_ptr_text(const TArg& a) const;
    String targ_value_text(const TArg& a, Type* vt, usize tp, String* type) const;
    String class_value_text(const Var* o, Type* t, u64 off) const;
    String object_shown_name(const Var* v) const;
    UnorderedMap<const Var*, String> vtmpl_names_;
    u8 written_auto(const Func* f) const {
        const Type* b = f->ty->base;
        return b == auto_ret_ ? 1 : b == decltype_auto_ret_ ? 2 : b == auto_ref_ret_ ? 3 + f->ty->rref : f->written_auto;
    }
    enum class Site : u8 { Call, Ctor, Member };
    u32 site_pos_ = 0;
    Site site_kind_ = Site::Call;
    SrcLoc site_loc_{};
    Func* site_fn_ = nullptr;
    struct SavedSite {
        u32 pos;
        Site kind;
        SrcLoc loc;
        Func* fn;
    };
    SavedSite enter_site(Site kind, usize pos, SrcLoc loc);
    void leave_site(const SavedSite& sv) {
        site_pos_ = sv.pos, site_kind_ = sv.kind, site_loc_ = sv.loc, site_fn_ = sv.fn;
    }
    SrcLoc use_site(SrcLoc loc) const;
    Expr* user_conversion(Expr* e, Type* to, bool direct = false);
    Func* best_conversion(Expr* e, Type* to, bool direct, bool* ambiguous, bool templates = true, bool* lvalue_rref = nullptr);
    bool has_conversions(Type* cls);
    bool converts_to_number_only(Type* cls);
    const MethodIndex* conversion_bits(StructDef* sd);
    bool unrelated_classes(Type* p, Expr* a, bool std_only);
    Expr* list_ref_elem(Type* p, Expr* a);
    bool has_member_templates_in(Type* cls);
    Type* conversion_type_id(DeclSpec* out = nullptr);
    Type* ptr_operators(Type* t, u8* cv);
    bool auto_trailing_return(usize k) const;
    Expr* ref_user_conversion(Expr* e, Type* rt, bool direct);
#if FTLC_CUDA
    Vec<TemplateDef*> conv_hiders_;
#endif
    void conversion_functions(Type* cls, Vec<Func*>& out, Vec<Func*>& hiders);
    Expr* class_conversion(Expr* e, Type* to, bool direct = true);
    Expr* ref_conversion(Expr* e, Type* to, const Type* rt = nullptr, bool direct = false);
    void template_decl(TemplateDef* pre = nullptr);
    bool after_typename(usize k);
    TemplateDef* abbreviated_template(usize paren = 0);
    Vec<u64*> no_abbrev_;
    void note_no_abbrev();
    usize append_abbreviated(TemplateDef* td);
    void partial_owner_scope(TemplateDef* ps);
    void member_partial_of(TemplateDef* ct, TemplateDef* ps, usize args_at);
    void add_member_partial(TemplateDef* m, TemplateDef* ps, Type* owner);
#if FTLC_CUDA
    TArg class_value_arg(TemplateDef* td, const TParamDef* tp, Expr* e);
#endif
    Vec<TArg> template_args(TemplateDef* td, Vec<TArg> given, usize upto = ~usize(0));
    Vec<TArg> parse_template_arg_list(TemplateDef* td, const Vec<TemplateDef*>* overloads = nullptr,
                                     const TArg* first = nullptr);
    bool skip_dependent_tparam_type(TemplateDef* td);
    Type* nttp_class_type(TemplateDef* td, usize i);
    Type* nttp_class_type_uncached(TemplateDef* td, usize i);
    Type* nttp_int_type(TemplateDef* td, const TParamDef* tp);
    Type* nttp_declared_int(TemplateDef* td, const TParamDef* tp);
#if FTLC_CUDA
    Type* nttp_given_int(TemplateDef* td, const TParamDef* tp, const Vec<TArg>& args);
#endif
    Type* nttp_int_type_of(TemplateDef* td, const TParamDef* tp);
    Type* nttp_type_parsed(TemplateDef* td, const TParamDef* tp);
    bool nttp_types_agree(TemplateDef* td, const Vec<TemplateDef*>* overloads, usize i);
    void type_value_arg(TemplateDef* td, const TParamDef* tp, TArg& a);
    static void nttp_convert(TArg& a, Type* dt);
    Var* nttp_object(Type* ty, Expr* init, SrcLoc loc);
    Type* instantiate_class(TemplateDef* td, Vec<TArg> args);
    Type* char_string_alias(TemplateDef* td, const Vec<TArg>& args);
    Type* string_instance(const Vec<TArg>& args);
    bool char_traits_of_char(const Type* tr);
    Type* char_string_instance(TemplateDef* td, const Vec<TArg>& args);
    Type* instantiate_class_new(TemplateDef* td, Vec<TArg>& args, String& key);
    bool grows_instance(TemplateDef* td, const Vec<TArg>& args);
    static bool contains_type(Type* t, Type* sub, int depth);
    Type* instantiate_alias(TemplateDef* td, Vec<TArg> args);
#if FTLC_CUDA
    Type* expand_alias(TemplateDef* td, Vec<TArg> args);
#endif
    usize names_itself(const TemplateDef* td) const;
    Type* alias_type();
    bool simple_tokens(usize from, bool in_targs, bool groups = false) const;
    static bool has_bases(const Type* c);
    bool default_targ_memoized(TemplateDef* td, const Vec<TArg>& given, usize i, TArg& got, char tag = 'd');
    bool nttp_type_ok(TemplateDef* td, const Vec<TArg>& given, usize i) {
#if FTLC_CUDA
        const TParamDef& p = td->params[i];
#endif
        TArg unused;
#if FTLC_CUDA
        return p.is_type || p.is_template || !p.type_pos || default_targ_memoized(td, given, i, unused, 'n');
#else
        return default_targ_memoized(td, given, i, unused, 'n');
#endif
    }
    StringView subst_memo_key(TemplateDef* td, const Vec<TArg>& given, usize i, char what);
    String class_dflt_key(TemplateDef* td, const Vec<TArg>& given);
    struct DropTemps {
        Func*& fn;
        Func* f;
        usize n;
        explicit DropTemps(Func*& cur) : fn(cur), f(cur), n(cur ? cur->locals.size() : 0) {}
        ~DropTemps() {
            if (!f || fn != f || f->locals.size() <= n) return;
            auto tail = std::remove_if(f->locals.begin() + n, f->locals.end(),
                                       [](const Var* v) { return v->is_temp; });
            f->locals.erase(tail, f->locals.end());
        }
    };
    Type* rebind_alias(TemplateDef* td, const Vec<TArg>& args);
    Type* trait_alias(TemplateDef* td, Vec<TArg>& args);
    Type* shape_alias(StringView n, Type* t);
    static bool shape_object(const Type* t);
    static bool shape_scalar(const Type* t);
    static bool shape_iterator(const Type* t);
    static Type* shape_range_item(Type* t);
    Type* iter_traits_arg(TemplateDef* td, Vec<TArg>& args);
    void note_program_spec(TemplateDef* td, Type* arg = nullptr, usize pattern = 0);
    Type* program_traits(Type* i);
    ConceptDef* concept_redirect(TemplateDef* td, ConceptDef*& cd, Vec<TArg>& args, Type*& tag);
    Type* closure_call_result(const Vec<TArg>& args);
    Type* vector_instance(const TemplateDef* td, const Vec<TArg>& args);
    void vector_bindings(Type* t);
    bool program_allocator(Type* a);
    const TemplateDef* instance_template(Type* t) const;
    TemplateDef* named_template(StringView name);
    Func* instantiate_func(TemplateDef* td, const Vec<TArg>& args);
    void skip_template_arg(const TemplateDef* td);
    bool direct_init_parens(usize k, const TemplateDef* td);
    bool lt_compares(usize k, const TemplateDef* td);
    bool attach_out_of_line(Func* f);
    bool attach_nested_out_of_line(Func* f, Type* inst, const Vec<u32>& path);
    Type* out_of_line_return(usize start, bool& is_inline);
    u32 out_of_line_name(Type*& conv_to, bool* deduced = nullptr);
    void attach_lazy_body(Func* f, Vec<Var*>& params, ThinVec<PlainPair<u32, TArg>>& b, bool is_inline);
    bool same_object_param(const Func* f) const {
        return last_const_qual_ == f->const_method && last_vol_qual_ == f->vol_method && last_ref_qual_ == f->ref_qual;
    }
    void attach_member_template_def(TemplateDef* td);
    static bool own_member_defs_of(const TemplateDef* td);
    bool written_for_instance(const TemplateDef* m, const TemplateDef* outer, Type* inst, Type* owner = nullptr);
    int def_params_match(TemplateDef* td, const TemplateDef* m, Type* inst, u32 name);
    bool same_param_tokens(usize a, usize b, u32 name, const TemplateDef* ta = nullptr,
                           const TemplateDef* tb = nullptr) const;
    int cv_after_params(usize k, u32 name) const;
    usize decl_lparen(usize k, u32 name) const;
    usize fn_params_at(usize k, u32 name);
    void define_static_members(Type* inst, const TemplateDef* only = nullptr, const Type* in_member = nullptr);
    TemplateDef* parse_template_header();
    UnorderedMap<usize, TemplateDef*> ttp_heads_;
    bool tt_arg_fits(const TParamDef& p, TemplateDef* a);
    TemplateDef* ttp_placeholder(const TParamDef& p, usize index) const;
    TemplateDef* template_name_arg();
#if FTLC_CUDA
    TemplateDef* named_template_arg();
#endif
    TemplateDef* member_template_arg();
    bool bind_ttp(Type* pat, Type* at, Vec<TArg>& out, TBound& bound);
    TemplateDef* alias_of_template(TemplateDef* a);
    Type* member_fn_type(Type* at);
    bool builtin_ttp_view(Type* at, TemplateDef** tt, Vec<Type*>& as);
    void class_instance_body(TemplateDef* td, Type* st);
#if FTLC_CUDA
    struct MemberText {
        enum Kind : u8 { Layout, Function, Name, Check };
        usize from, to;
        u64 key;
        u32 name;
        Kind kind;
        u8 access;
        bool body = false;
        enum Part : u8 { All, Body, Enumerators } part = All;
    };
    void instance_body(TemplateDef* td, TemplateDef* ps, Type* st, const Vec<MemberText>* more = nullptr);
    bool other_text_of_template(TemplateDef* td, TemplateDef* ps, usize again);
#else
    void instance_body(TemplateDef* td, TemplateDef* ps, Type* st);
#endif
    void define_nested_class(Type* inst, TemplateDef* def);
    [[gnu::noinline]] bool member_enum_def(TemplateDef* td);
    [[gnu::noinline]] void class_arg_narrowing(Expr* c, i64 x, Type* it);
    Type* nested_def_owner(Type* inst, const TemplateDef* def) const;
    bool complete_nested(const Type* t);
    bool waits_for_outer(const Type* t) const;
    bool same_args_types(TemplateDef* primary, TemplateDef* a, TemplateDef* b);
    bool same_args_tokens(const TemplateDef* a, const TemplateDef* b) const;
    bool same_args_tokens_at(usize i, const TemplateDef* a, usize j, const TemplateDef* b) const;
#if FTLC_CUDA
    bool same_default(usize i, TemplateDef* a, TemplateDef* b);
#endif
    TemplateDef* instance_partial(Type* inst);
    static bool in_class_instance(const Type* c);
    static Type* enclosing_instance(Type* c, Vec<u32>* path);
    static const ThinVec<PlainPair<u32, TArg>>& instance_bindings(Type* c);
    usize decl_qual_at(usize k, u32 cname, usize* start = nullptr) const;
    bool member_path_written(usize k, u32 cname, const Vec<u32>& path, u32 name);
    bool member_class_member_def(usize k, u32 cname, u32 name);
    bool static_def_for(const TemplateDef* m, Type* inst);
    bool names_own_params(const TemplateDef* m, usize lt, usize end) const;
    bool heads_another_spec(const TemplateDef* m, usize q, const TemplateDef* own, const TemplateDef* ct);
    bool primary_args_written(const TemplateDef* def) const;
    UnorderedMap<Type*, Pair<Type*, TemplateDef*>> nested_pending_;
    bool lazy_member_skip(StructDef* sd);
    struct LazySkip {
        u32 name = 0;
        bool tmpl = false;
        usize end = 0;
    };
    LazySkip lazy_member_scan(usize k, u32 cls);
    UnorderedMap<usize, LazySkip> lazy_skips_;
    UnorderedMap<u64, Vec<u32>> lazy_closure_;
    void declare_lazy_members(Type* st, u32 sym);
    void declare_all_lazy_members(StructDef* sd);
    void declare_lazy_decls(Type* st, const Vec<usize>& todo);
    int lazy_mark(TemplateDef* td);
    bool lazy_members_marked(TemplateDef* td) { return lazy_mark(td) != 0; }
    void lazy_named(StructDef* sd, u32 sym);
    void lazy_named_slow(StructDef* sd, u32 sym);
    void member_template(Type* cls, TemplateDef* pre = nullptr);
    struct MemberTmplMemo {
        const TemplateDecl* proto;
        usize end;
        u32 ns, ctor_name;
    };
    UnorderedMap<usize, MemberTmplMemo> member_tmpl_memo_;
    bool same_member_template(const TemplateDecl* a, const TemplateDecl* b) const;
    void member_class_template(Type* cls, TemplateDef* td);
    void inherit_template_defaults(ThinVec<TParamDef>& to, const ThinVec<TParamDef>& from);
    void define_forward_template(TemplateDef* old, ThinVec<TParamDef> params, usize pos);
    void add_member_templates(Type* cls, u32 name, Vec<Expr*>& args, Vec<Func*>& out, bool with_obj);
#if FTLC_CUDA
    bool given_args_fit(TemplateDef* td, const Vec<TArg>& given);
    bool void_arg(const Expr* a) const { return a->ty == void_type && a->kind == ExprKind::Call && !in_pattern_; }
#endif
    bool pointer_args_fit(TemplateDef* td, const Vec<TArg>& given);
    bool deduce(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out);
    void build_pattern(TemplateDef* td);
#if FTLC_CUDA
    void add_definition_defaults(TemplateDef* td);
#endif
    void signature_pattern(TemplateDef* td);
    Vec<TArg> bind_placeholders(const TemplateDef* td);
    void guide_member_aliases(TemplateDef* cls);
    int param_count_at(usize k);
    String targ_key(const Vec<TArg>& args);
    StringView targ_key_view(const Vec<TArg>& args);
    String key_buf_;
    void append_key_id(String& k, const void* entity);
    UnorderedMap<const void*, u32> key_ids_;
    struct InstHit {
        const TemplateDef* td = nullptr;
        Vec<TArg> args;
        union {
            Type* t = nullptr;
            Func* f;
            bool b;
        };
    };
    Vec<InstHit> inst_hits_, func_hits_, concept_hits_;
    static InstHit& inst_hit(Vec<InstHit>& c, u64 h);
    void forget_func_hits() {
        for (InstHit& h : func_hits_) h.td = nullptr;
    }
    static u64 inst_hash(const TemplateDef* td, const Vec<TArg>& args);
    static bool same_inst_type(const Type* a, const Type* b);
    static bool same_inst_args(const Vec<TArg>& a, const Vec<TArg>& b);
    static bool same_targs(const Vec<TArg>& a, const Vec<TArg>& b);
    bool same_value_targ(const TArg& a, const TArg& b);
    void targ_key_rare(const TArg& a, String& k);
    u32 operator_name();
    usize amp_pos_ = 0;
    bool comma_op_ = false, amp_op_ = false;
    Expr* operator_by_name(int qns, SrcLoc loc);
    String type_key(Type* t);
    void type_key_to(Type* t, String& k);
    bool c_enum_keys_ = false;
    static bool is_dependent(Type* t);
    static bool any_dependent(const Vec<TArg>& args) {
        return any_of(args, [](const TArg& a) { return is_dependent(a.ty); });
    }
    void bind_template_param(u32 sym, const TArg& a);
    void bind_template_params(const ThinVec<PlainPair<u32, TArg>>& b);
    static const TArg& arg_at(const Vec<TArg>& args, usize i) { return args[i]; }
    static const TArg& arg_at(const ThinVec<PlainPair<u32, TArg>>& args, usize i) { return args[i].second; }
    template <class Args> static void pair_params(const ThinVec<TParamDef>& ps, const Args& args, ThinVec<PlainPair<u32, TArg>>& out) {
        for (usize i = 0; i < ps.size() && i < args.size(); ++i) out.push_back({ps[i].sym, arg_at(args, i)});
    }
    template <class Args> void bind_params(const ThinVec<TParamDef>& ps, const Args& args) {
        for (usize i = 0; i < ps.size() && i < args.size(); ++i) bind_template_param(ps[i].sym, arg_at(args, i));
    }
    void drain_lazy();
    void attach_late_template_definition(Func* f, bool same_params = false);
    bool same_requires_tokens(usize a, usize b, const TemplateDef* ta, const TemplateDef* tb);
#if FTLC_CUDA
    bool less_than(const TemplateDef* td, usize at) const;
#endif
    void head_tokens(const TemplateDef* td, u32 name, Vec<const Token*>& out, Vec<const Token*>& ret);
    int same_head(const TemplateDef* a, const TemplateDef* b, u32 name);
    static int ref_cv_fit(ListRef<Type*> ps, ListRef<Type*> pts);
    bool constraint_value(usize at, usize end);
    bool same_spelling(const Vec<const Token*>& x, const Vec<const Token*>& y, const TemplateDef* ta,
                       const TemplateDef* tb) const;
    void parse_lazy(Func* f);
    void parse_lazy_body(Func* f);
    void deduce_ret_now(Func* f);
    bool scan_for_virtual();
    UnorderedMap<usize, bool> virtual_scans_;
    Func* make_method(Type* cls, u32 name, Type* fty, Vec<Var*>& params, bool is_static);
    void enter_class_scope(Type* cls, bool as_base = false);
    void enter_class_scope_cached(Type* cls, TemplateDef* td);
    void class_scope_complete(Type* cls);
    void class_scope_sig(Type* cls, Vec<uptr>& sig) const;
    bool class_scope_names(Type* cls, Vec<Pair<u32, Entry>>& out, bool as_base = false) const;
    struct ClassSnap {
        Vec<uptr> sig;
        Vec<Pair<u32, Entry>> names;
        u32 ns = 0;
        u32 users = 0;
        u32 unpending_at = UINT32_MAX;
        bool ok = false;
        bool rt = false;
        bool in_std = false;
        bool seen = false;
        u64 bloom[4] = {};
    };
    struct ClassFrame {
        u32 depth;
        ClassSnap* snap;
    };
    UnorderedMap<const StructDef*, ClassSnap> class_snaps_;
    Vec<ClassFrame> class_frames_;
    Vec<uptr> sig_scratch_;
    static const Entry* frame_entry_in(const ClassSnap& cs, u32 sym);
    Vec<u8> snap_syms_;
    const Entry* frame_entry(u32 sym, bool visible_only) const;
    MethodIndex* method_index(StructDef* sd) {
        MethodIndex* ix = sd->method_index;
        return ix && ix->covers(sd->methods.vec) ? ix : index_methods(sd);
    }
    MethodIndex* index_methods(StructDef* sd);
    const Vec<Func*>& methods_named(StructDef* sd, u32 name);
    void drop_base_copy_assigns(Type* cls, Vec<Func*>& cands) const;
    const Vec<TemplateDef*>& member_templates_named(StructDef* sd, u32 name);
    Vec<TemplateDef*> no_templates_;
    Vec<Func*> no_methods_;
    const Field* find_field(Type* cls, u32 name, u32* offset, const VBase** via = nullptr);
    static int hide_path(const StructDef* sd, const StructDef* to, u32 name);
    static bool hides_base_fields(const StructDef* sd, u32 name);
    static const Field* own_field(StructDef* sd, u32 name);
    static bool has_field(StructDef* sd, u32 name);
    static bool own_member_named(StructDef* sd, u32 sym);
    const Field* find_field_nv(Type* cls, u32 name, u32* offset);
    bool find_field_any(Type* cls, u32 name);
    Pair<Type*, Type*> ambiguous_field(Type* cls, u32 name);
    enum class LibLookup : u8 { Plain, Joined, Hidden, Ambiguous };
    LibLookup lib_lookup(Type* cls, u32 name);
    bool declares_deleted(StructDef* sd, u32 name);
    Type* member_class(Type* cls, u32 name, Pair<Type*, Type*>* amb, int depth = 0, bool unqual = false);
    bool lookup_hides_fields(Type* cls, u32 name, SrcLoc loc, bool* failed, bool unqual);
    Expr* static_member_branched(Type* cls, u32 name, SrcLoc loc);
    int type_hidden_branched(Type* c, u32 sym, const Type* t);
    bool field_needs_lookup(Type* s, const Field* fd, u32 name);
    bool ambiguous_member(Type* cls, u32 name, Pair<Type*, Type*> amb, SrcLoc loc);
    static bool branches(StructDef* sd) { return sd->mi_memo ? sd->mi_memo == 2 : branches_now(sd); }
    static bool branches_now(StructDef* sd);
    bool enum_hidden(const Entry* e, u32 sym) {
        return e && e->kind == EntryKind::EnumConst && e->depth != 0 && enum_hidden_slow(e, sym);
    }
    bool enum_hidden_slow(const Entry* e, u32 sym);
    bool declares_member(StructDef* sd, u32 name);
    struct LookupMemo {
        StructDef* sd;
        u32 name;
        bool unqual;
        Type* d;
        Pair<Type*, Type*> amb;
    };
    LookupMemo lookup_memo_[2048] = {};
    Pair<Type*, Type*> ambiguous_method(Type* cls, u32 name, const Vec<Func*>& cands);
    bool binds_rvalue_to_nonconst_ref(Func* f, Type* p, Expr* a, bool exact);
    static bool plain_inst_param(const Func* f, usize i, usize first);
    usize rvalue_for_lvalue_ref(Func* f, const Vec<Expr*>& args, usize skip);
    bool plain_rvalue(Expr* a, const Func* f = nullptr);
    i64 static_slot(StructDef* sd, u32 name, bool enumerators);
    Expr* static_member(Type* cls, u32 name, SrcLoc loc);
    Expr* static_callable(Type* cls, u32 name, SrcLoc loc);
    Expr* member_of_this(u32 name, SrcLoc loc);
    UnorderedMap<u32, Vec<StructDef*>> befrienders_;
#if FTLC_CUDA
    Type* dropped_class_ = nullptr;
    void drop_friends(Type* st);
#endif
    Func* last_ctor_ = nullptr;
    void add_friend(StructDef* sd, u32 name);
    void add_friend_class(Type* cls, usize from, usize to);
    struct FriendSpecs {
        Vec<usize> at;
        u32 name;
        bool any;
        Type* cls;
    };
    UnorderedMap<StructDef*, Vec<FriendSpecs>> friend_specs_;
    bool friend_spec_ok(StructDef* sd, Type* c);
    u32 plain_name(u32 sym);
    u32 plain_name_of(u32 sym);
    Vec<u32> plain_names_;
    bool ns_scope_access();
    Vec<Pair<const StructDef*, const Type*>> copy_conversions_;
    Func* access_context();
    u32 access_asked_ = 0;
    struct AccessQuery {
        u32 name;
        const Func* f;
        const StructDef* target;
    };
    using AccessClasses = SmallVec<StructDef*, 8>;
    u8 hierarchy_access(StructDef* sd);
    struct AccessMemo {
        const StructDef* sd;
        u32 name;
        u8 a;
    };
    AccessMemo access_memo_[1024] = {};
    u8 own_access(const StructDef* sd, const AccessQuery& q);
    static u8 own_access_scan(const StructDef* sd, const AccessQuery& q);
    u8 member_access(const StructDef* sd, const AccessQuery& q);
    const StructDef* access_decl_class(const StructDef* n, const AccessQuery& q);
    static bool derives_from(const StructDef* d, const StructDef* b);
    void access_classes(Func* ctx, AccessClasses& out);
    bool in_access_scope(const StructDef* x, const AccessClasses& cl);
    bool accessible_in(StructDef* n, const AccessQuery& q, const StructDef* obj, bool nonstatic, const AccessClasses& cl);
    bool base_accessible(StructDef* n, const StructDef* b, const AccessClasses& cl, const StructDef* obj = nullptr);
    bool access_denied(StructDef* n, const AccessQuery& q, const StructDef* obj, bool nonstatic);
    void check_member_access(Type* naming, u32 name, SrcLoc loc, Type* obj = nullptr);
    void check_func_access(Type* naming, Func* f, SrcLoc loc, Type* obj = nullptr);
    void check_default_cmp_access(Type* cls, u32 op_sym, SrcLoc loc);
    bool check_base_access(Type* base, Type* derived, SrcLoc loc);
    void check_using_access(Type* base, u32 name, SrcLoc loc);
    Type* qual_obj_ = nullptr;
    using QualSelf = Pair<Expr*, Expr*>;
    QualSelf qual_self_{};
    UnorderedSet<const Expr*> qual_prvalue_;
    Expr* this_object(SrcLoc loc);
    void keep_operand_matches(const Vec<Func*>& cands, usize from, const Vec<Expr*>& operands, Vec<Func*>& out);
    Expr* field_init(const Field& f, Type* cls = nullptr);
    Expr* field_init_on(const Field& f, Type* cls, Expr* obj, Expr*& seq, SrcLoc loc);
    Func* synthesized_ctor(Type* cls, Type* fty, Vec<Var*>& params);
    Type* guide_type(TemplateDef* g, const Vec<TArg>& bound, bool params = false);
    Func* enter_body(Func* f, Vec<Var*>& params);
    void declare_params(Func* f, ListRef<Var*> params, const Var* lambda_self = nullptr);
    void add_va_param(Func* f, Vec<Var*>& params);
    bool import_decl();
    struct LoadState* load_ = nullptr;
    bool at_load() {
        return is(Tok::Assign) && peek(1).kind == Tok::Ident && (peek(1).sym == sym_load_ || peek(1).sym == sym_load_lax_);
    }
    Var* load_variable(u32 name, Type* ty, bool is_auto, bool is_const, SrcLoc dloc, Var* into = nullptr);
    u32 sym_derive_mark_ = 0;
    u32 sym_support_mark_ = 0;
    void run_derive();
    struct ViewDecl {
        EntryKind kind;
        bool internal;
        u32 sym;
        u32 ns;
        void* p;
        SrcLoc loc;
    };
    Vec<ViewDecl> view_decls_;
    struct ViewCall {
        Func* in;
        Func* callee;
        String name;
        Type* object;
        Vec<Type*> args;
        SrcLoc loc;
        u32 ns = 0;
        bool dropped = false;
    };
    Vec<ViewCall> view_calls_;
    struct ViewAttr {
        void* entity;
        u32 member;
        Plugin::Attr attr;
        Vec<const Type*> arg_types;
    };
    Vec<ViewAttr> view_attrs_;
    UnorderedMap<const void*, UnorderedMap<u32, Vec<u32>>> field_attrs_;
    struct DeriveAccess {
        usize begin, end;
        const StructDef* cls;
    };
    Vec<DeriveAccess> derive_access_;
    usize note_call(Func* callee, StringView name, Type* object, const Vec<Expr*>& args, SrcLoc loc);
    Expr* noted_call(usize rec, Expr* call);
    void note_decl(u32 sym, EntryKind kind, void* p, SrcLoc loc);
    void note_operator(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    usize note_operator_call(StringView op, const Vec<Expr*>& operands, SrcLoc loc);
    Unique<Plugin::Program> build_view();
    void run_collectors();
    void collect_in_constant(usize from, usize to);
    struct CollectInit {
        Var* g;
        Expr* init;
        Func* fn;
    };
    Vec<CollectInit> collect_inits_;
    usize first_collect(usize from, usize to) const;
    void collect_inits();
    Expr* defaulted_compare(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    bool sole_defaulted_eq(Type* t, int depth = 0);
    bool user_function_named(u32 sym, i64 ns = -1);
    bool defaulted_cmp_deleted(Func* f, SrcLoc loc);
    bool defaulted_cmp(Type* ft, Func* f, StructDef* sd, StringView name);
    Stmt* defaulted_cmp_return(u8 cmp, Expr* l, Expr* r, Type* ret, SrcLoc loc);
    bool is_variant(Type* t);
    Type* variant_base(Type* t);
    bool dtor_unusable(Type* x);
    Expr* type_trait(StringView name, SrcLoc loc, bool known_only = false);
    static bool type_trait_name(StringView base);
    bool trait_value(StringView base, ListRef<Type*> ts);
    Expr* gnu_type_trait(StringView name, SrcLoc loc);
#if FTLC_CUDA
    const TemplateDef* pattern_of_ = nullptr;
    Type* value_param_type(u32 sym);
#endif
    Expr* member_pointer_trait(StringView name, SrcLoc loc);
#if FTLC_CUDA
    Func* function_of_id(i64 id) const;
    Func* constant_function(Expr* e, Expr** designator = nullptr);
#endif
    bool expand_pattern_arg(Vec<TArg>& v, bool value = false, const TParamDef* tp = nullptr, bool in_parens = false, TemplateDef* td = nullptr);
    struct PatternPacks {
        Vec<Pair<u32, Type*>> packs;
        Vec<Pair<usize, u32>> fpacks;
        Vec<Pair<usize, u32>> whole;
    };
    int pattern_packs(usize from, usize to, PatternPacks& p, bool whole = false);
    void bind_pattern_elem(const PatternPacks& p, usize i);
    struct ParamExtent {
        usize ell = 0, end = 0, scan_end = 0;
    };
    ParamExtent param_ellipsis();
    usize targs_end(usize k) const;
    Func* deleted_assign_chosen(Type* t, Type* u);
    Expr* lvalue_of(Type* b) { return pointee_obj(b, int_lit(0, ptr(b))); }
    Expr* declval_of(Type* a, u8 cv = 0) {
        Expr* e = lvalue_of(Types::qual(unref(a), cv));
        e->xvalue = a->kind != TypeKind::Ref || a->rref;
        return e->xvalue ? as_xvalue(e) : e;
    }
    static bool class_named(const Type* t, StringView n) {
        return t->is_struct() && t->sd && interner().name(t->sd->name) == n;
    }
    static bool lib_tmpl(const Type* t, StringView n) {
        return t->is_struct() && t->sd->tmpl && t->sd->tmpl->runtime && interner().name(t->sd->tmpl->name) == n;
    }
    static u8 ref_cv(const Type* a) { return a->kind == TypeKind::Ref ? a->pcv : 0; }
    static u8 ref_const(const Type* a) { return ref_cv(a) & Type::cv_const; }
    bool public_base(Type* base, Type* derived);
    bool trivially_default_constructible(Type* t, bool deleted_ok = false, bool with_dtor = true);
    bool implicit_assign_deleted(Type* t, bool move, bool raw = false);
    bool implicit_assign_chosen(const Vec<Func*>& cands, Expr* dst, Expr* src);
    Func* trait_fn_ = nullptr;
    struct ProbeContext {
        bool own = false;
        Func* fn = nullptr;
        Type *cur = nullptr, *body = nullptr, *fr = nullptr;
    } probe_ctx_;
    Type* inheriting_cls_ = nullptr;
    UnorderedMap<const Type*, Type*> typedef_aligned_;
    void check_implicit_assign(Expr* l, Expr* r, SrcLoc loc);
    Expr* assign_expr(Expr* l, Expr* r, SrcLoc loc);
    bool cond_no_common(const Expr* a, const Expr* b);
    bool default_init_ill_formed(Type* t, bool c = false);
    bool nothrow_special(Type* t, int which, bool base = false);
    bool nothrow_assign(Type* t, bool move);
    bool trait_probe(char kind, ListRef<Type*> ts, const Function<Expr*()>& build, bool* nx);
    Vec<String> probing_;
    UnorderedMap<String, u8> probe_memo_;
    Expr* declval_expr(Type* a);
    Expr* probe_copy_init(Type* to, Expr* e, bool direct = false);
    Expr* probe_direct_init(Type* t, Vec<Expr*>& es);
    bool probe_constructible(Type* t, ListRef<Type*> args, bool* nx = nullptr);
    bool fp_down(const Type* from, const Type* to) const {
        auto extended = [](const Type* t) { return is_sf(t) ? !is_ld(t) : t->is_float() && t->alt >= 2; };
        auto rank = [](const Type* t) {
            return is_sf(t) || !t->is_float() ? float_rank(t) : t->kind == TypeKind::Float ? 2 : t->alt == 1 ? 8 : 5;
        };
        return (extended(from) || extended(to)) && rank(to) && (rank(to) < rank(from) || sf_unordered(from, to));
    }
    bool probe_convertible(Type* from, Type* to, bool* nx = nullptr);
    bool probe_assignable(Type* t, Type* u, bool* nx = nullptr);
    int probe_trait(StringView base, ListRef<Type*> ts);
    static Type* array_minus_cv(Type* a, u8 cv);
    void collapse_pack(TemplateDef* td, Vec<TArg>& given);
    void collapse_pack_at(TemplateDef* td, Vec<TArg>& given, usize k);
    Type* unexpanded_pack_at(usize j);
    void deduce_spec_rest(TemplateDef* td, Vec<TArg>& given, Type* fty);
    bool spec_sig_matches(TemplateDef* td, const Vec<TArg>& args, Type* fty);
#if FTLC_CUDA
    void enter_params_class(TemplateDef* td, const Vec<TArg>& given);
#endif
    Type* nttp_param_type(TemplateDef* td, const Vec<TArg>& given, usize i, bool declared = false);
    bool nttp_type_names_earlier_param(const TemplateDef* td, usize i) const;
    TemplateDef* alias_ctad_target(TemplateDef* td, Type** pattern);
    Type* instantiate_partial(TemplateDef* td, const Vec<TArg>& args, const String& key, Type* t = nullptr);
    bool lib_instance_waits(const TemplateDef* td, const Vec<TArg>& args) const;
#if FTLC_CUDA
    bool waits_for_argument(const Type* t) const;
    Vec<Type*> waiting_insts_;
    void make_waiting(bool all);
#endif
    usize defining_base(const TemplateDef* td) const;
    void instance_now(TemplateDef* td, const Vec<TArg>& args, const String& key, Type* st);
    void partial_body(TemplateDef* td, TemplateDef* ps, const Vec<TArg>& out, const Vec<TArg>& args, Type* t);
    template <class F>
    void build_instance(TemplateDef* td, const Vec<TArg>& args, const String& key, Type* st, F build) {
        if (soft_depth == 0) return build();
        Type before = *st;
        jmp_buf here, *saved = soft_jmp;
        soft_jmp = &here;
        if (setjmp(here) == 0) {
            build();
            soft_jmp = saved;
            return;
        }
        soft_jmp = saved;
        unbuild_instance(td, args, key, st, before);
        longjmp(*soft_jmp, 1);
    }
    void unbuild_instance(TemplateDef* td, const Vec<TArg>& args, const String& key, Type* st, const Type& before);
    usize defining_index(const Type* t, int depth = 0) const;
    void complete_lazy(const Type* t) {
        if (t && t->cv) t = t->unq;
        if (t && t->is_struct() && t->sd && t->sd->lazy) [[unlikely]] complete_lazy_slow(t);
    }
    void complete_grown(const Type* t) {
        if (t && t->kind == TypeKind::Ref) t = t->base;
        if (t && t->cv) t = t->unq;
        if (t && t->is_struct() && t->sd && t->sd->lazy) [[unlikely]] complete_grown_slow(t);
    }
    void complete_lazy_slow(const Type* t);
    void complete_grown_slow(const Type* t);
    void flush_lazy(StructDef* owner);
    TemplateDef* var_template_spec(TemplateDef* td);
    void define_var_template_spec(TemplateDef* primary, const TemplateDef* spec);
    [[gnu::noinline]] TemplateDef* member_var_template_of_instance(usize k);
    bool member_var_partial(TemplateDef* td);
    void note_tmpl_friends();
    bool var_template_decl(TemplateDef* td);
    bool member_var_template_def(TemplateDef* td);
    TemplateDef* extern_var_template(const TemplateDef* td) const;
#if FTLC_CUDA
    bool earlier_unit_template(const TemplateDef* td, SrcLoc loc);
#else
    bool earlier_unit_template(const TemplateDef* td) const;
#endif
    bool base_pack_pattern(Vec<Type*>& bases);
    Expr* var_template_ref(TemplateDef* td, SrcLoc loc);
    TemplateDef* member_var_template_ooc(TemplateDef* td, usize* init);
    Expr* vtmpl_const_expr_ = nullptr;
#if FTLC_CUDA
#else
    Pair<const Expr*, Type*> vtmpl_ref_{};
#endif
    String vtmpl_const_key_;
#if FTLC_CUDA
    UnorderedSet<String> vtmpl_values_;
#endif
    Expr* vtmpl_object(Expr* e, SrcLoc loc);
    static bool c_const_result(const Func* f);
    static bool conversion_fn(const Func* f);
    bool has_member_templates(Type* cls);
    bool has_member_template_named(Type* cls, u32 name, int depth = 0);
    bool names_type_param(const TemplateDef* ps, usize pos) const;
    void define_member_class_template(Type* cls, TemplateDef* def);
    void define_member_template_statics(Type* inst);
    Type* member_class_at(Type* inst, usize* j);
    bool match_partial(TemplateDef* td, TemplateDef* ps, const Vec<TArg>& args, Vec<TArg>& result);
    bool deduces_from(Type* p, Type* a);
    bool alias_constraints_hold(TemplateDef* alias, Type* p, Type* a);
    UnorderedMap<const Type*, TemplateDef*> ctad_alias_;
    Type* ctad_inherited(TemplateDef* td, Vec<Expr*>& args, bool copy_init, Vec<ConvSeq>& ranks, int depth0 = 0);
    UnorderedMap<TemplateDef*, usize> no_inherit_;
    void deduce_tables(TemplateDef* td);
    Type* value_type_pattern(TemplateDef* td, usize pos);
    [[gnu::noinline]] Type* value_type_pat(TemplateDef* td, usize at);
    [[gnu::noinline]] bool type_names_tparam(const TemplateDef* td, usize pos) const;
    UnorderedMap<const TemplateDef*, Vec<Pair<usize, Type*>>> value_type_pats_;
    bool deduce_instance_args(TemplateDef* td, Type* fty, Vec<TArg>& out);
    bool deduce_funcaddr(TemplateDef* td, Type* fty, Vec<TArg>& out);
    bool deduce_conv(TemplateDef* td, Type* to, Vec<TArg>& out, TBound& bound);
    Expr* variant_field(Expr* v, int k);
    int variant_index_of(Type* vt, Type* t, SrcLoc loc);
    Expr* variant_visit(Expr* f, Expr* v, SrcLoc loc);
#if FTLC_CUDA
    Type* class_body(Type* st, u32 name, const MemberText* added = nullptr);
#else
    Type* class_body(Type* st, u32 name);
#endif
    Type* lib_member_type(Type* base, u32 n);
    bool defer_nested_class(Type* st);
    Type* out_of_class_nested();
    void member_tail(Func* f, Vec<Var*>& params, bool listed = false);
    void mark_ineligible(Func* f);
    bool trailing_constraint_holds(usize rp, ListRef<Var*> params, ListRef<u32> packs);
    struct DeferredConstraint {
        usize rp = 0;
        Vec<Var*> params;
        i8 state = 0;
        Type* cls = nullptr;
    };
    UnorderedMap<Func*, DeferredConstraint> deferred_constraints_;
    UnorderedMap<usize, bool> encloser_clauses_;
    Vec<Pair<StructDef*, u32>> unsat_ops_;
    bool deferred_constraint_holds(Func* f);
    void member_tail_rest(Func* f, Vec<Var*>& params, bool listed);
    void finish_class(Type* st);
    Expr* store_class_id(Type* cls, Expr* obj);
    void collect_cid_offsets(Type* cls, u32 base, Vec<u32>& out);
    static bool may_declare_method(StructDef* sd, u32 name);
    Func* final_overrider(Type* c, Func* f);
    static bool overrides(Func* m, Func* v);
    void assign_sub_ids(Type* c);
    i32 word_class_id(Type* cls, u32 word);
    void class_views(Type* c, Type* t, Vec<Pair<i32, u32>>& out);
    Func* subobject_overrider(Type* c, u32 s, Func* f, u32* at);
    bool subobject_downcast(Type* c, Type* from, u32 s, Type* target, u32* at);
    Expr* rebase(Type* c, Type* from, Var* p, u32 at, u32 io, SrcLoc loc);
    Expr* base_subobject(Expr* obj, const BaseSpec& b);
    Expr* implicit_init(Type* cls, Expr* obj, SrcLoc loc);
    bool init_fields(Type* cls, Expr* obj, Expr*& seq, SrcLoc loc, Vec<Expr*>* lib_args);
    bool has_user_ctor(Type* cls);
    bool value_init_zeroes(Type* cls);
    bool default_inits_all(Type* cls, int depth);
    bool zero_default_ctor(Type* cls, int depth = 0);
    bool padding_free(Type* t, int depth = 0);
    bool writes_whole(Type* t, u64 count, const Vec<Expr*>& args);
    bool outranked_ctor(Func* m);
    Expr* zero_bytes(Expr* obj, SrcLoc loc);
    Expr* value_construct(Type* cls, Expr* obj, SrcLoc loc);
    Expr* value_construct_elems(Type* cls, Expr* first, i64 n, SrcLoc loc);
    Expr* init_member(Expr* m, Expr* init, SrcLoc loc);
    bool needs_construction(Type* cls);
    Expr* construct(Type* cls, Expr* obj, Vec<Expr*>& args, SrcLoc loc, InitKind k = InitKind::Direct);
    Expr* construct_impl(Type* cls, Expr* obj, Vec<Expr*>& args, SrcLoc loc, InitKind k);
    Expr* assign_through_refs(Expr* l, Expr* r);
    Expr* construct_noted(Type* cls, Expr* obj, Vec<Expr*>& args, SrcLoc loc, InitKind k);
    Type* abbrev_trailing_ = nullptr;
    bool is_move_source(const Expr* e);
    Expr* copy_into(Expr* dst, Expr* src, SrcLoc loc, bool construct = false, InitKind k = InitKind::Direct, CopyPart part = {});
    Func* member_template_takes(Type* cls, bool construct, Expr* dst, Expr* src, bool rref, bool cnst);
    Expr* copy_array(Expr* dst, Expr* src, SrcLoc loc, bool construct = false, bool nested = false, CopyPart part = {});
    static bool declares_copy_assign(const Vec<Func*>& ops, Type* cls);
    Func* full_dtor(Type* cls) {
        return cls->is_struct() && cls->sd->dtor_checked ? cls->sd->full_dtor : full_dtor_slow(cls);
    }
    Func* full_dtor_slow(Type* cls);
    Expr* destroy_members(Type* cls, Expr* obj, SrcLoc loc);
    void destroy_member_parts(Type* cls, Expr* obj, SrcLoc loc, Vec<Pair<Expr*, bool>>& parts);
    Expr* destroy(Expr* obj, bool is_virtual_call);
    bool elem_needs_dtor(Type* t);
    bool destroy_runs_code(Type* t);
    bool brings_program_code(Type* t, u32 depth);
    Expr* destroy_any(Expr* obj);
    void method_body(Func* f, Vec<Var*>& params, Type* cls);
    void out_of_class_body(Type* cls, u32 name, Type* fty, Vec<Var*>& params, usize decl_from = 0, bool is_inline = false);
    LexResult::AttrRec attrs_in(usize from, usize to) const;
    u16 declaration_attrs(Func* f, usize from, usize to);
    void lambda_isa(Func* f, const Func* outer, usize from, usize to);
    u16 declaration_attrs(Func* f, usize from) { return declaration_attrs(f, from, pos_); }
    UnorderedMap<const Func*, const String*> attr_msg_;
    UnorderedMap<const Func*, u32> format_attr_;
    UnorderedMap<const StructDef*, const String*> class_msg_;
    struct InitFn {
        Func* f;
        bool dtor;
        u32 prio;
    };
    Vec<InitFn> init_fns_;
    Vec<Pair<Func*, u32>> alias_of_;
    Func* mangled_func(StringView s);
    Vec<Pair<Func*, Func*>> alias_to_;
    u32 decl_alias_ = 0;
    void warn_deprecated_call(Func* f, SrcLoc loc);
    String fn_display_name(const Func* f);
    Expr* virtual_call(Func* f, Vec<Expr*>& args, SrcLoc loc);
    Type* aligned_type(Type* base, u32 align);
    void flex_storage(Var* g, Type* ty, Expr* init);
    static Type* base_named(Type* b, u32 name);
    Expr* conversion_call(Func* f, Expr* obj, SrcLoc loc);
    void build_dispatcher(Func* f, Func* d);
    void finish_polymorphism();
    Expr* dynamic_cast_to(Expr* v, Type* to, SrcLoc loc);
    struct DynamicCastOffset {
        Type* from;
        Type* target;
        Func* f;
    };
    Vec<DynamicCastOffset> dynamic_cast_offsets_;
    Vec<Pair<Type*, Func*>> dsize_funcs_;
    Func* class_id_func(const String& name, Type* ret, ListRef<Type*> ps = {int_type});
    Func* dynamic_cast_offset_func(Type* from, Type* target);
    Expr* dynamic_cast_offset(const DynamicCastOffset& d, Type* c, u32 at, u32 ot);
    Vec<Pair<Type*, Func*>> ddel_funcs_;
    Vec<Pair<Type*, Func*>> mdel_funcs_;
    Func* id_dispatch_func(Vec<Pair<Type*, Func*>>& tab, Type* t, const char* suffix, Type* ret, ListRef<Type*> ps);
    Func* destroying_delete_of(Type* cls, Type** tag);
    Expr* destroying_call(Func* dd, Type* tag, Type* cls, Expr* obj, SrcLoc loc);
    Expr* ref_cast_check(Expr* r, Type* target, SrcLoc loc);
    UnorderedMap<Func*, Func*> dispatchers_;
    struct VirtualArm { Func* impl; Stmt *cs, *run; };
    struct VirtualArms { Stmt *sw = nullptr, *body = nullptr; UnorderedMap<StructDef*, VirtualArm> of; };
    UnorderedMap<Func*, VirtualArms> virtual_arms_;
    Vec<Func*> dispatch_order_;
    UnorderedMap<Func*, u32> dispatch_version_;
    bool in_user_std_ = false;
    bool force_global_ = false;
    bool qualified_call_ = false;
    u8 conv_ref_ = 0;
    Type* conv_alias_ = nullptr;
    struct LambdaCtx {
        struct Cap {
            Var* var;
            u32 field;
            bool by_ref;
            Expr* init;
            SrcLoc contract;
        };
        Type* cls = nullptr;
        Func* fn = nullptr;
        Var* self = nullptr;
        bool default_ref = false, default_val = false;
        bool star_this = false;
        bool coro_body = false;
#if FTLC_CUDA
        bool team = false, task = false;
#endif
        Vec<Pair<Var*, bool>> explicit_caps;
        Vec<Pair<Var*, Expr*>> init_exprs;
        Vec<Cap> caps;
        u32 off = 0, align = 1;
    };
    Vec<LambdaCtx*> lambdas_;
    struct CaptureMark {
        usize caps, fields;
        u32 off, align;
    };
    SmallVec<CaptureMark, 2> capture_marks() const {
        SmallVec<CaptureMark, 2> m;
        for (const LambdaCtx* L : lambdas_) m.push_back({L->caps.size(), L->cls->sd->fields.size(), L->off, L->align});
        return m;
    }
    void undo_captures(const SmallVec<CaptureMark, 2>& m) {
        for (usize k = 0; k < m.size(); ++k) {
            LambdaCtx* L = lambdas_[k];
            if (L->cls->sd->field_index_n > m[k].fields) L->cls->sd->field_index_n = 0;
            L->caps.resize(m[k].caps), L->cls->sd->fields.resize(m[k].fields), L->off = m[k].off, L->align = m[k].align;
        }
    }
    bool captured_const(const Var* v, const Type* vt) const;
    Type* ref_capture_elems(const Var* v, Type* vt, Expr* e);
    usize coro_lambda_pos_ = SIZE_MAX;
    Type* auto_ret_ = nullptr;
    Type* auto_ref_ret_ = nullptr;
    Type* decltype_auto_ret_ = nullptr;
    bool trailing_auto_rref_ = false;
    bool trailing_ret_ = false;
    [[gnu::always_inline]] void deduced_return(const DeclSpec& ds, Type* ft) {
        if (!ds.is_auto || trailing_ret_) return;
        if (ft->base == void_type) ft->base = ds.decltype_auto ? decltype_auto_ret_ : auto_ret_;
        else if (ft->base->kind == TypeKind::Ref && ft->base->base == void_type)
            ft->rref = ft->base->rref, ft->base = auto_ref_ret_;
        else if (ft->base->kind == TypeKind::Ptr && ft->base->base == void_type) ft->base = auto_ret_;
    }
    u8 conv_cv_ = 0;
    u32 conversion_name(Type* to, const DeclSpec& ds = {}) const {
        if (ds.is_auto && (to == void_type || (to->kind == TypeKind::Ptr && Types::unqual(to->base) == void_type)))
            return interner().intern("operator auto");
#if FTLC_CUDA
        if (to->kind == TypeKind::Ref)
            return interner().intern("operator " + Types::str(Types::unqual(to->base)));
#endif
        return interner().intern("operator " + Types::str(conv_cv_ ? Types::qual(to, conv_cv_) : to));
    }
    bool param_declarator_ = false;
    bool param_spec_ = false;
    bool primary_parens_ = false;
    u32 field_init_depth_ = 0;
    struct FieldInitAt {
        const Field* f = nullptr;
        usize lo = 0, hi = 0;
    } field_init_at_;
    UnorderedMap<Pair<const Field*, usize>, Pair<Var*, Var*>, PtrPairHash> field_statics_;
    Pair<Var*, Var*>* field_static();
    UnorderedMap<StructDef*, Vec<Type*>> laid_out_with_;
    struct LazyInst {
        Type* st;
        TemplateDef* td;
        Vec<TArg> args;
        String key;
        StructDef* owner;
        bool on_demand = false;
        bool quiet = false;
    };
    UnorderedMap<const Type*, LazyInst> lazy_insts_;
    u32 quiet_lazy_ = 0;
    bool lazy_unquiet() const { return lazy_insts_.size() > quiet_lazy_; }
    UnorderedMap<StructDef*, Vec<const Type*>> lazy_owned_;
    struct DeferredStaticInit {
        Var* g;
        Type* cls;
        usize pos;
        StructDef* owner;
        SrcLoc loc;
        const TemplateDef* def = nullptr;
    };
    Vec<DeferredStaticInit> deferred_static_inits_;
    Vec<StructDef*> basing_;
    StructDef* defining_argument(const StructDef* sd) const;
    void flush_static_inits(StructDef* owner);
    bool run_static_inits();
    bool use_crtp_members();
    Vec<StructDef*> defining_;
    Vec<StructDef*> instantiating_;
    Vec<TemplateDef*> patterns_building_;
    bool unevaluated() const { return decltype_depth_ || (no_odr_use_fn_ && no_odr_use_fn_ == fn_); }
    UnorderedSet<StructDef*> provisional_;
    void relayout_users(StructDef* done);
    bool laid_out_early(const StructDef* sd, const Type* t);
    u32 cand_mark_ = 0;
    int more_specialized(const Func* a, const Func* b, usize drop_a = 0, usize drop_b = 0, usize args_a = SIZE_MAX,
                         usize args_b = SIZE_MAX);
    int more_specialized(TemplateDef* ta, TemplateDef* tb, usize na, usize nb, usize drop_a = 0, usize drop_b = 0);
    int conversion_more_specialized(TemplateDef* ta, TemplateDef* tb);
    friend struct PartialOrder;
    friend struct Deduction;
    bool same_pattern(const TemplateDef* x, const TemplateDef* y, bool params_only = false);
    bool hides_template(TemplateDef* x, TemplateDef* y);
#if FTLC_CUDA
    bool hides_conversion(TemplateDef* x, TemplateDef* y);
#endif
    int partial_spec_order(TemplateDef* td, TemplateDef* x, TemplateDef* y);
    TemplateDef* pick_partial(TemplateDef* td, const Vec<TArg>& args, Vec<TArg>& out);
    u64 fixed_partial_args(const TemplateDef* td, const TemplateDef* ps, const Vec<TArg>& pat) const;
    const Vec<TArg>* partial_pattern(TemplateDef* td, TemplateDef* ps, usize nargs);
    Type* partial_nttp_type(TemplateDef* ps, usize j);
    bool saw_ellipsis_ = false;
    Type* tparam_type(usize i, bool pack = false);
    Type* make_pack(ThinVec<Type*> elems);
    Type* ntv_type(i64 v, Type* vty = nullptr, u8 vph = 0);
    Type* pack_elem(const TArg& a);
    Type* tt_marker(TemplateDef* t);
    void declare_pack_elem(u32 sym, Type* el);
    bool signature_may_fail(TemplateDef* td, const Vec<TArg>* args = nullptr);
#if FTLC_CUDA
    bool template_of_class_at(usize k) const;
    static bool names_template_param(const TemplateDef* td, u32 sym);
    static const TemplateDef* member_template_of(const Type* owner, u32 sym);
#endif
    bool alias_may_fail(u32 sym, u32 ns, int depth, const Type* owner = nullptr);
#if FTLC_CUDA
    bool drops_param(const TemplateDef* a) const;
#endif
    bool alias_body_may_fail(const TemplateDef* a, u32 sym, int depth);
#if FTLC_CUDA
    bool member_type_may_fail(const TemplateDef* a, usize at);
#endif
    u32 qualifier_ns(usize k, u32 ns) const;
    const Type* qualifier_class(usize k, u32 ns, const Type* owner) const;
    Func* dispatcher_of(Func* f);
    Type* member_ptr_type(Type* cls, Type* member, bool const_fn = false);
    Expr* member_pointer(SrcLoc loc);
    Expr* member_pointer_at(SrcLoc loc);
    Expr* member_fn_pointer(Func* f, Type* cls, SrcLoc loc);
    Type* member_fn_type(Func* f, Type* cls);
    Func* member_fn_overload_for(Expr* e, Type* to);
    Expr* resolve_member_fn_pointer(Expr* e, Type* to);
    struct MfpSet {
        Type* cls;
        Vec<Func*> all;
        u32 name = 0;
    };
    UnorderedMap<const Expr*, MfpSet> mfp_overloads_;
    void instantiate_conversion(Type* cls, Type* to, bool by_name = false, Vec<Func*>* made_out = nullptr);
    bool conversion_template_head(TemplateDef* td, bool* is_explicit);
    Type* conversion_declarator(u32* name, Vec<Var*>* params);
    Expr* builtin_member_pointer();
    [[gnu::noinline]] Expr* builtin_member_pointer_of(usize k, const Entry* ent, bool vtpl);
    Expr* apply_member_ptr(Expr* obj, bool via_ptr, Expr* pm, SrcLoc loc);
    Expr* member_ptr_conversion(Expr* e, Type* to);
    Expr* covariant_return(Expr* c, Type* rt, SrcLoc loc);
    Expr* call_callable(Expr* e, Vec<Expr*>& args, SrcLoc loc);
    bool is_captureless(Type* t) const;
    Expr* closure_to_fn_ptr(Type* cls, Type* fty, SrcLoc loc);
    Type* closure_base_to(Type* t, Type* fty);
    Expr* closure_as_fn_ptr(Expr* e, SrcLoc loc);
    bool alias_retyped(Type* a, Type* t);
#if FTLC_CUDA
    static bool same_registers(const Type* a, const Type* b);
#endif
    bool scalar_signature(const Type* f);
    bool alias_thunk(Func* af, Func* tf, bool any_type = false);
    Expr* abi_value(Expr* e, Type* to);
    Vec<Expr*> abi_args(ListRef<Type*> ps, usize from, const Vec<Expr*>& args, SrcLoc loc);
    Expr* abi_result(Expr* c, Type* want, SrcLoc loc);
    static constexpr usize fp_wide_ints = 6, fp_wide_sses = 8;
    static bool fp_words(const Type* t);
    Expr* fp_wide_call(Expr* id, const Vec<Expr*>& args, bool sse, SrcLoc loc);
    Expr* fp_raw_call(Func* raw, Func* in, Type* rt, SrcLoc loc, const Var* skip = nullptr);
    Func* foreign_call(const Type* fty);
    bool loads_libraries() const;
    struct Callbacks {
        Func* fn = nullptr;
        Type* fty = nullptr;
        usize built = SIZE_MAX;
    };
    Func* callback_converter(Type* fty);
    Expr* call_variadic_pointer(Expr* fp, Type* fty, const Vec<Expr*>& args, SrcLoc loc);
    Expr* callback_address(Expr* fp, SrcLoc loc);
    Func* callback_entry(Func* f);
    bool build_callbacks();
    OrderedMap<String, Callbacks> callbacks_;
    UnorderedMap<Func*, Func*> callback_entries_;
    Stmt* fp_raw_test(Func* raw, Func* in, Type* rt, SrcLoc loc, const Var* skip = nullptr);
    bool build_fp_wide();
    Func* fp_wide_[2] = {nullptr, nullptr};
    Vec<Func*> fp_wide_fns_, fp_data_fns_;
    usize fp_wide_built_ = 0;
    u64 fp_wide_inputs_ = 0;
    UnorderedMap<Func*, Type*> fp_wide_reach_;
    struct FpCastSite {
        SrcLoc loc;
        Func* fn;
        Type* to;
        i64 id;
        Type* from = nullptr;
    };
    Vec<FpCastSite> fp_cast_sites_;
    bool fp_served(Type* from, Type* to);
    static bool same_result_kind(const Type* from, const Type* to);
    void warn_fp_casts();
    UnorderedMap<String, Func*> thunks_;
    UnorderedMap<u32, ConceptDef*> concept_defs_;
    Vec<u8> concept_sym_;
    bool is_concept_sym(u32 s) const { return s < concept_sym_.size() && concept_sym_[s]; }
    UnorderedMap<String, u8> concept_cache_;
    void add_concept(u32 sym, ConceptDef* cd);
    ConceptDef* concept_named(u32 sym, usize k) const;
    int closure_concept(const TemplateDef* td, const Vec<TArg>& args);
    static u8 cv_through(Type* t) { return u8(ref_cv(t) | unref(t)->cv); }
    int closure_accepts(Type* callee, ListRef<Type*> args, bool pred);
    int shape_concept(const ConceptDef* cd, const Vec<TArg>& args);
    bool eval_concept(ConceptDef* cd, Vec<TArg> args);
    bool concept_id_at(usize k);
    bool type_constraint(TArg first);
    Expr* requires_expr(SrcLoc loc);
    Expr* concept_id_expr(SrcLoc loc);
    i64 template_int_arg();
    Type* name_angle_type();
    Expr* var_value(Var* v, SrcLoc loc, i64 entry_value = 0);
    [[gnu::noinline]] Var* var_value_rare(Var* v, SrcLoc loc);
    Expr* named_fn_ref(Func* f, u32 adl_sym, SrcLoc loc);
    Expr* adl_call(u32 name, Vec<Expr*>& args, Vec<TArg>* targs, SrcLoc loc);
    Expr* static_member_call(Type* c, u32 name, Vec<Func*>& cands, bool tmpl, Vec<Expr*>& args, SrcLoc loc);
#if FTLC_CUDA
    Expr* fn_template_value(TemplateDef* td, Vec<TArg>& targs, bool has_explicit, SrcLoc loc,
                            const Vec<Entry>& beside = {});
#else
    Expr* fn_template_value(TemplateDef* td, Vec<TArg>& targs, bool has_explicit, SrcLoc loc);
#endif
    Expr* finish_class_cast(Type* ty, Vec<Expr*>& args, Expr* list, bool is_const, SrcLoc loc);
    Expr* scalar_functional_cast(Type* ty, const Vec<Expr*>& args, SrcLoc loc);
    Expr* finish_decay_copy(Expr* e, SrcLoc loc);
    Expr* finish_alignof(Expr* x, Type* t, SrcLoc loc);
    Expr* reinterpreted(Expr* e, const Expr* from);
    Expr* exception_ptr_call(StringView name, Type* pt, Type* et, Vec<Expr*>& a, SrcLoc loc);
    Expr* finish_named_cast(StringView name, Type* ty, Expr* v, SrcLoc loc);
    Expr* limits_member(Type* t, StringView m, bool call, SrcLoc loc);
    Expr* fn_ref(Func* f, SrcLoc loc) {
#if FTLC_CUDA
        if (f->next_overload && fn_views_) [[unlikely]] return fn_ref_in_view(f, loc);
#endif
        Expr* r = mk(ExprKind::FuncRef, f->ty, loc);
        r->fn = f;
        return r;
    }
#if FTLC_CUDA
    Expr* fn_ref_in_view(Func* f, SrcLoc loc);
    bool names_several(const Expr* e) const {
        auto it = overload_refs_.find(e);
        return it == overload_refs_.end() ? e->fn->next_overload != nullptr : it->second.size() > 1;
    }
#endif
    bool check_constraints(TemplateDef* td, const Vec<TArg>& args);
    struct DeduceWhy;
    bool check_constraints_impl(TemplateDef* td, const Vec<TArg>& args, DeduceWhy* why);
    bool check_constraints_uncached(TemplateDef* td, const Vec<TArg>& args, DeduceWhy* why);
    bool sat_memo_key(const Vec<TArg>& args, String& key);
    static bool incomplete_class_in(const Type* t, int depth);
    bool deduce_impl(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out, DeduceWhy* why, const CtadFixed* fixed = nullptr);
    bool never_deduces(Type* pat, const Vec<Expr*>& args, bool pack_param);
    bool class_arg_mismatch(TemplateDef* td, const Vec<Expr*>& args);
    int instance_in_hierarchy(Type* t, TemplateDef* x);
    UnorderedMap<Pair<const Type*, const Type*>, bool, PtrPairHash> literal_mismatch_memo_;
    UnorderedMap<Pair<const TemplateDef*, const TemplateDef*>, bool, PtrPairHash> same_head_memo_;
    Vec<usize> recover_starts_;
    struct Poison {
        u32 sym;
        int error;
        const Func* inst;
    };
    Vec<Poison> poison_;
    const Func* poison_inst() const;
    struct UnusedCand {
        Var* v;
        Func* owner;
        usize pos;
        usize from;
    };
    Vec<UnusedCand> unused_cands_;
    static constexpr usize name_unseen = SIZE_MAX - 1;
    Vec<Pair<usize, usize>> name_seen_;
    void seen_names(const Vec<u32>& names, usize from, usize end);
    bool recoverable() const { return soft_depth == 0 && !in_runtime(); }
    void guarded_statement(Vec<Stmt*>& out, bool contract = false);
    void guarded_top_level();
    usize skip_erroneous(usize from, bool top) const;
    void poison_decls(usize from, usize to);
    int is_cascade(const char* msg);
    void comparison_help(ExprKind op, Type* lt, Type* rt);
    void explain_operator(ExprKind op, Expr* l, Expr* r);
    [[noreturn]] void bad_operands(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* soft_bad_operands(ExprKind op, Expr* l, Expr* r, SrcLoc loc, Type* t = int_type);
    [[noreturn]] void deleted_call(Func* f, SrcLoc loc, const char* what = nullptr);
    Func* deleted_repick(const Vec<Func*>& fs, const Vec<Expr*>& args, SrcLoc loc, const char* what, u32 name,
                         bool obj_first, bool* ok);
    void deleted_member_check(Type* cls, u32 name, const Vec<Expr*>* operands, SrcLoc loc);
    Type* own_fn_type(Func* f);
    [[noreturn]] void invalid_conversion(SrcLoc loc, const Type* from, const Type* to);
    Expr* soft_error(SrcLoc loc, const char* msg);
    bool diag_backtrace(bool in_library, const char* msg);
    bool explain_candidates(const Vec<Func*>& cands, Vec<Expr*>& args, const char* what, u32 name);
    String arg_type_name(const Expr* a);
    String candidate_sig(Func* f);
    String first_false_atom(usize pos, const ThinVec<PlainPair<u32, TArg>>& bindings, usize* at = nullptr);
    void explain_tie(const IcsCand& x, const IcsCand& y, Vec<Expr*>& args);
    String template_sig(TemplateDef* td);
    void install_diag_context();
    String display_struct(const Type* t);
    String display_struct_text(const Type* t);
    bool alias_shown_here() const;
    struct ShownStruct {
        String text;
        u32 name, ns;
    };
    UnorderedMap<const StructDef*, ShownStruct> shown_structs_;
    bool describe_entity(const DiagEntity& e, SrcLoc at, DiagEntityInfo* out);
    void member_entities(Type* obj, StringView name, SrcLoc dot);
    void copied_var_entity(const Expr* src);
    String display_canonical(const Type* t);
    struct SpelledAlias {
        const Type* ty = nullptr;
        usize from = 0, to = 0;
    } spelled_alias_;
    void note_spelled_alias(usize spec_from, const Type* ty);
    String spelled_alias() const;
    String missing_member_type();
    String not_a_type_name() const;
    static String fn_call_address(const Type* t);
    [[noreturn]] void cannot_convert(SrcLoc loc, const Type* from, const Type* to);
    struct ConvCtx {
        enum Kind : u8 { None, Return, Init } kind = None;
        const Expr* e = nullptr;
        usize from = 0, last = 0;
        StringView name;
    };
    ConvCtx conv_ctx_;
    [[noreturn]] void conversion_error(const Expr* e, const Type* to);
    String frame_desc(const Func* f, String* with);
    bool w_unreach_ = false, w_perf_ = false, w_sign_ = false, w_unused_fn_ = false;
    bool w_tlim_ = false, w_intdiv_ = false, w_reorder_ = false, w_uninit_ = false, w_thread_ = false;
    bool w_costly_stmt_ = false, w_pmove_ = false, w_rconv_ = false;
    void suggest_identifier(StringView name);
    bool suggest_include(StringView name);
    void check_std_prefix(usize at);
    u8 scan_std_usings();
    void member_access_hint(Expr* e, SrcLoc loc, bool arrow);
    void maybe_check_std_prefix();
    u8 std_prefix_state_ = 0;
    Vec<usize> std_prefix_reported_;
    Vec<u8> std_names_;
    void suggest_member(Type* t, StringView name, bool qualified = false);
    void suggest_from(StringView name, const char* const* cands);
    void note_unused_candidate(Var* v, usize from);
    void finish_function_warnings(Func* f, Stmt* body, usize body_start, int errors_before);
    void check_return_lifetime(Expr* e, Type* rt, usize from);
    Var* local_object(const Expr* e) const;
    struct MoveCand {
        Func* owner;
        usize at;
        Expr* expr = nullptr;
        Func* callee = nullptr;
        u32 param = 0;
    };
    Vec<MoveCand> move_cands_;
    UnorderedMap<const Func*, usize> body_at_;
    void note_move(Expr* x);
    struct ViewCand {
        u32 ref;
        u32 vec;
        usize vec_at;
        usize from;
        Func* owner;
        bool loop = false;
        bool is_ref = false;
    };
    Vec<ViewCand> view_cands_;
    void note_vector_view(Expr* vec, u32 ref, usize vec_at, usize from, bool loop = false, bool is_ref = false);
    void note_iterator_decl(Type* ty, u32 name, usize from);
    void check_views(Func* f, usize body_start);
    void check_view_init(Type* ty, Expr* init, u32 name, usize from);
    struct ResClass {
        StructDef* sd;
        const char* verb;
        SrcLoc at;
        u32 field;
        bool reported;
    };
    Vec<ResClass> res_classes_;
    void note_resource_class(Type* st);
    void check_resource_copy(Type* cls, Expr* dst, Expr* src, SrcLoc loc, bool construct);
    void report_resource_classes();
    void check_delete_dtor(Type* t, SrcLoc loc);
    void check_moves(Func* f);
    bool keeps_param(Func* f, u32 i);
    bool body_moves(usize from, u32 sym);
    bool lambda_visitor_keeps(usize lbrack);
    bool tok_named(usize k, const char* name) const {
        return k < toks_.size() && toks_[k].kind == Tok::Ident && interner().name(toks_[k].sym) == name;
    }
    void span_tokens(usize from, usize to);
    [[nodiscard]] u32 tokens_len(usize from, usize to) const;
    [[nodiscard]] usize expr_last_token(usize k) const;
    void span_name(StringView name);
    void check_assign_in_condition();
    __attribute__((noinline)) void check_unreachable_after(usize at);
    __attribute__((noinline)) void note_user_of(Func* f);
    void check_template_names();
    Vec<Pair<usize, Type*>> tmpl_at_;
    usize prog_end_ = 0;
    void shift_token_tables(usize after, isize by) {
        for (LexResult::AttrRec& r : lx_.attrs) r.at = u32(r.at + (r.at > after ? by : 0));
        for (LexResult::HostAttr& h : lx_.host_attrs) h.at = u32(h.at + (h.at > after ? by : 0));
        if (prog_end_ > after) prog_end_ = usize(isize(prog_end_) + by);
    }
    [[gnu::always_inline]] void note_template_at(Type* cls = nullptr) {
        if (pos_ >= user_start_ && pos_ < prog_end_ && (tmpl_at_.empty() || tmpl_at_.back().first < pos_))
            tmpl_at_.push_back({pos_, cls});
    }
    bool class_names(Type* cls, u32 sym, int depth = 0);
    struct PadClass {
        Type* st;
        u32 begin, end;
    };
    Vec<PadClass> pad_classes_;
    void check_padding();
    __attribute__((noinline)) void check_sign_compare(Expr* l, Expr* r, usize l_start, usize op_at);
    __attribute__((noinline)) void check_type_limits(ExprKind op, Expr* l, Expr* r, usize l_start, usize op_at);
    bool nonneg_loop_counter(const Var* v) const;
    usize decl_token(const Var* v) const;
    bool costly_copy(Type* t);
    bool only_read(u32 sym, usize from, usize to) const;
    bool call_arg_read(usize k, bool strict = false) const;
    __attribute__((noinline)) void check_range_copy(u32 name, usize name_at);
    __attribute__((noinline)) void check_return_move();
    __attribute__((noinline)) void check_endl_in_loop(usize from);
    void check_value_params(Func* f, usize name_at);
    __attribute__((noinline)) void check_costly_statement(usize at);
    __attribute__((noinline)) void check_pointless_move(usize move_at);
    __attribute__((noinline)) void check_range_conv(Type* decl_ty, Expr* el);
    __attribute__((noinline)) void check_trivial_dtor(Type* st, usize from, usize to);
    void check_noexcept_moves();
    bool nothrow_move_type(Type* t);
    usize range_decl_at_ = 0;
    Vec<Pair<Type*, Pair<u32, u32>>> nx_classes_;
    bool user_signed(const Expr* e, int depth) const;
    usize stmt_span_len(usize from) const;
    bool falls_through(const Stmt* s) const;
    bool jumps_out(const Stmt* s, bool brk, bool cont) const;
    bool may_not_return(const Expr* e) const;
    bool verifying_unrelated_ = false;
    template <class F>
    bool softly(F f, bool keep = false) {
        SoftMark mark;
        soft_enter(mark);
        bool ok = false;
        if (setjmp(mark.jmp) == 0) ok = f() && !sfinae_fail_;
        return soft_leave(mark, ok, keep);
    }
    struct Elided {
        Var* v;
        Var* at_ptr;
        u8 no_dtor;
    };
    static void list_prvalues(Expr* x, Vec<Elided>& out) {
        if (x->kind == ExprKind::InitList)
            for (Expr* a : x->args()) list_prvalues(a, out);
        else if (x->kind == ExprKind::Comma && x->b->kind == ExprKind::Var && x->b->var->prvalue)
            out.push_back({x->b->var, x->b->var->at_ptr, x->b->var->no_dtor});
    }
    template <class F>
    bool probe_list(Expr* list, F f) {
        Vec<Elided> was;
        list_prvalues(list, was);
        Vec<Expr*> calls;
        calls_in(list, calls);
        Vec<Expr*> cleanups;
        for (Expr* c : calls) cleanups.push_back(c->b);
        bool ok = softly(f);
        for (Elided& e : was) e.v->at_ptr = e.at_ptr, e.v->no_dtor = e.no_dtor;
        for (usize i = 0; i < calls.size(); ++i) calls[i]->b = cleanups[i];
        return ok;
    }
    Vec<Pair<usize, u32>> renamed_toks_;
    void undo_renames(usize mark) {
        while (renamed_toks_.size() > mark) {
            toks_[renamed_toks_.back().first].sym = renamed_toks_.back().second;
            renamed_toks_.pop_back();
        }
    }
    struct HiddenEntry {
        u32 sym;
        usize at;
        Entry e;
    };
    Vec<HiddenEntry> hidden_entries_;
    void hide_entry(u32 sym, const void* p);
    void unhide_entries(usize mark) {
        while (hidden_entries_.size() > mark) {
            HiddenEntry& h = hidden_entries_.back();
            Vec<Entry>& st = table_[h.sym];
            st.insert(st.begin() + (min(h.at, st.size())), h.e);
            forget_lookup(h.sym);
            hidden_entries_.pop_back();
        }
    }
    void skip_class_qualifier();
    TemplateDef* class_qual_tmpl_ = nullptr;
    bool tuple_like(Type* t, u8 cv = 0);
    bool lib_tuple_like(Type* t) const;
    Type* value_pack(u32 sym);
    static Type* find_pack(Type* t);
    Type* subst_pack(Type* t, Type* pack, Type* elem);
    UnorderedSet<u32> pack_names_;
    UnorderedMap<u64, u32> pack_elem_syms_;
    Type* friend_class_ = nullptr;
    bool ctor_guide_ = false;
    bool using_std_ = false;
    Vec<usize> using_std_at_;
#if FTLC_CUDA
    Vec<usize> using_std_top_;
#endif
    bool inline_nss_ = false;
    bool req_plain_ = false;
    bool in_concept_ = false;
    bool ics_list_probe_ = false;
    bool in_vtmpl_ = false;
#if FTLC_CUDA
    u32 vtmpl_open_n_ = 0;
    Vec<Pair<TemplateDef*, Vec<TArg>>> vtmpl_open_;
#endif
    bool sfinae_fails(bool sure = false) { return sfinae_ && (sfinae_fail_ = true, sure_fail_ |= sure, true); }
    bool pack_types_ = false;
    bool base_scope_ = false;
    Var* explicit_this_ = nullptr;
    UnorderedMap<Func*, Type*> lambda_self_tys_;
    int pack_size(usize from, usize to);
    void inner_expansions(usize from, usize to, Vec<Pair<usize, usize>>& out);
    int param_pack_size(u32 sym);
    int pack_index(usize size);
    bool is_param_pack(u32 sym);
    u32 pack_elem_sym(u32 sym, int i);
    UnorderedMap<Type*, Vec<u32>> fn_packs_;
    Vec<u32> packs_of(Type* fty) {
        auto it = fty->fn_packs ? fn_packs_.find(fty) : fn_packs_.end();
        return it == fn_packs_.end() ? Vec<u32>{} : it->second;
    }
    void declare_pack(u32 sym, bool here = true);
    void declare_packs(ListRef<u32> packs);
    using PackSlots = Vec<Pair<usize, Type*>>;
    void pack_slots(usize from, usize to, PackSlots& out);
    void pack_tokens(usize from, usize to, int i, Vec<Token>& out, const PackSlots& slots);
    const Vec<Pair<u32, Type*>>* pattern_packs_ = nullptr;
    usize push_synthetic(const Vec<Token>& tk);
    void grow_tokens(usize n);
    usize token_room_ = 0;
    usize append_tokens(const Vec<Token>& tk, Token end);
    usize past_injected_name(usize j, u32 cls) const {
        while (toks_[j].kind == Tok::Ident && toks_[j].sym == cls && toks_[j + 1].kind == Tok::ColonColon) j += 2;
        return j;
    }
    Pair<const Vec<Token>*, Vec<LexResult::AttrRec>> copied_attrs_;
    void drop_synthetic(usize start, usize n);
    Pair<usize, usize> synth_{SIZE_MAX, 0};
    usize user_tok_pos() const { return pos_ < synth_.first ? pos_ : pattern_pos(); }
    usize pattern_pos() const;
    Expr* parse_synthetic(Vec<Token>& tk, bool comma_expr);
    bool expand_pack(Vec<Expr*>& out);
    usize expr_end(usize from, bool* ellipsis);
    Expr* fold_expr(SrcLoc loc);
    bool plain_value_fold(usize from, usize to, const Vec<usize>& ops);
    [[gnu::noinline]] Expr* plain_operand();
    Expr* plain_binary(int min_prec, int fold);
    bool fold_ahead();
#if FTLC_CUDA
    bool names_template(u32 sym) {
        const Entry* e = lookup(sym);
        return e ? entry_names_template(e, sym) : is_concept_sym(sym);
    }
#else
    bool names_template(u32 sym) { return entry_names_template(lookup(sym), sym); }
#endif
    static bool entry_names_template(const Entry* e, u32 sym) {
        return e
            && (e->kind == EntryKind::Template
                || (e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_struct() && static_cast<Type*>(e->p)->sd
                    && static_cast<Type*>(e->p)->sd->tmpl && static_cast<Type*>(e->p)->sd->tmpl->name == sym));
    }
    void std_bind_rename(int qns);
    bool std_bind_renamed(u32 a, u32 b) const {
        u32 lib = interner().intern("__ftl_std_bind");
        return (a == lib && b == S_bind) || (a == S_bind && b == lib);
    }
    bool adl_finds_own(u32 name);
    bool bind_placeholder_ahead() const {
        int d = 0;
        for (usize k = 1;; ++k) {
            Tok t = peek(k).kind;
            if (t == Tok::Eof) return false;
            if (t == Tok::LParen) ++d;
            if (t == Tok::RParen && --d == 0) return false;
            if (t == Tok::Ident) {
                StringView n = interner().name(peek(k).sym);
                if (n.size() >= 2 && n[0] == '_' && n[1] >= '1' && n[1] <= '9') return true;
            }
        }
    }
    bool std_bind_ahead() {
        if (!lookup(interner().intern("__ftl_std_bind"))) return false;
        int d = 0, commas = 0;
        usize first_end = 0;
        for (usize k = 1;; ++k) {
            Tok t = peek(k).kind;
            if (t == Tok::Eof) return false;
            if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace) ++d;
            if ((t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) && --d == 0) break;
            if (t == Tok::Comma && d == 1 && ++commas == 1) first_end = k;
        }
        if (commas != 2) return true;
        Tok t2 = peek(2).kind;
        if (t2 == Tok::Amp || t2 == Tok::LBrack) return true;
        if (t2 != Tok::Ident) return false;
        usize q = 2;
        while (peek(q + 1).kind == Tok::ColonColon && peek(q + 2).kind == Tok::Ident) q += 2;
        if (q > 2) return peek(q + 1).kind == Tok::LBrace;
        const Entry* v = lookup(peek(2).sym);
        if (!v) return false;
        if (v->kind == EntryKind::Template || v->kind == EntryKind::Type) return true;
        if (v->kind == EntryKind::Func) return peek(3).kind != Tok::LParen;
        if (v->kind == EntryKind::Var && first_end == 3) return !static_cast<Var*>(v->p)->ty->is_integer();
        return false;
    }
    Type* nested_outer_ = nullptr;
    usize unnamed_class_body() const {
        for (usize k = 1;; ++k)
            if (Tok t = toks_[pos_ + k].kind; t == Tok::LBrace) return k;
            else if (t == Tok::Semi || t == Tok::Eof || t == Tok::RBrace) return 0;
    }
    UnorderedMap<u32, Type*> bitint_types_;
    struct DeduceWhy {
        enum Kind : u8 { None, Arity, Conflict, Mismatch, Constraint, Requires, Substitution, Undeduced, Explicit };
        Kind kind = None;
        usize arg = 0, param = 0, pos = 0;
        Type* a = nullptr;
        Type* b = nullptr;
        Vec<usize> from;
    };
    DeduceWhy* why_ = nullptr;
    bool deduce_call_args(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out, TBound& bound, u64 given_bits,
                          DeduceWhy* why);
    int deduce_call_arg(Deduction& d, TemplateDef* td, Type* p, Expr* e, DeduceWhy* why);
    [[gnu::noinline]] int deduce_call_list(Deduction& d, TemplateDef* td, Type* bp, Expr* e, DeduceWhy* why);
    [[gnu::noinline]] Type* overload_set_arg(Deduction& d, Type* pp, Expr* e);
    Type* qual_conv_arg(Type* pt, Type* t);
    bool deduce_call_pa(Deduction& d, Type* p, Type* a);
    TemplateDef* overload_tmpls_ = nullptr;
    const Vec<TArg>* overload_explicit_ = nullptr;
    Vec<Expr*> c_constexpr_overflows_;
    bool tree_mode_ = false, tree_lossy_ = false;
    bool tree_ok(Type* t, const TemplateDef* td) const;
    bool alias_tree(TemplateDef* td);
    Type* tree_template_id(TemplateDef* td, Vec<TArg> args);
    Type* subst(Type* t, const TemplateDef* td, const Vec<TArg>& args, bool& fallback, bool* stop);
    int consteval_depth_ = 0;
    bool ce_hard_ = false;
    bool ce_off_end_ = false;
    bool ce_unread_ = false;
    bool ce_strict_ = false;
    void c_constexpr_overflow_check(Expr* init);
    void c_constexpr_exact_check(Type* ty, Expr* init);
    bool ce_identity_ = false;
    bool in_requires_ = false;
    Func* requires_fn_ = nullptr;
    Func* requires_ctx_ = nullptr;
    bool temp_fn_on_demand_ = false;
    bool c_constexpr_init_ = false;
    bool ce_wrap_ = false;
    bool ice_ = false;
    bool ice_ub_ = false;
    struct CeLast {
        u8 kind = 0;
        Expr* e = nullptr;
        Type* t = nullptr;
        Var* v = nullptr;
    };
    CeLast ce_last_{};
    void explain_const_failure();
    void constexpr_failed(u32 name, SrcLoc loc) {
        if (ce_hard_ && !in_pattern_) explain_const_failure();
        if (ce_hard_ && !in_pattern_)
            fatal(loc, "constexpr variable '{}' must be initialized by a constant expression",
                  String(interner().name(name)));
        constexpr_off_end(loc);
    }
    void constexpr_off_end(SrcLoc loc) {
        if (ce_off_end_ && !in_pattern_ && !in_runtime())
            warning(Warn::ConstexprOffEnd, loc, "'constexpr' call flows off the end of the function");
    }
    static constexpr i64 dependent_value = dependent_value_mark;
    Var* dependent_var_ = nullptr;
    bool reads_dependent(const Expr* e, int depth = 0) const {
        if (!e || depth > 32 || !dependent_var_) return false;
        if (e->kind == ExprKind::Var) return e->var == dependent_var_;
        if (e->kind == ExprKind::Int || e->kind == ExprKind::Call) return false;
        if (e->kind == ExprKind::Cond && reads_dependent(e->c, depth + 1)) return true;
        return reads_dependent(e->a, depth + 1) || reads_dependent(e->b, depth + 1);
    }
    static bool names_value_param(const Expr* e, int depth = 0) {
        if (!e || depth > 32) return false;
        if (e->kind == ExprKind::Int) return e->vph() && depth > 0;
#if FTLC_CUDA
        if (e->kind == ExprKind::Call)
            return any_of(e->args(), [&](const Expr* x) { return names_value_param(x, depth + 1); });
#else
        if (e->kind == ExprKind::Call) return false;
#endif
        if (e->kind == ExprKind::Cast) return names_value_param(e->a, depth);
        if (e->kind == ExprKind::Cond && names_value_param(e->c, depth + 1)) return true;
        return names_value_param(e->a, depth + 1) || names_value_param(e->b, depth + 1);
    }
    static const Expr* vph_expr(const Expr* e) {
        while (e && e->kind == ExprKind::Cast) e = e->a;
        return e && e->vph() ? e : nullptr;
    }
    Expr* dependent_value_ref(SrcLoc loc) {
        tree_lossy_ = true;
        if (!dependent_var_) dependent_var_ = new_var(interner().intern("__ftl_dependent_value"), long_type);
        return var_ref(dependent_var_, loc);
    }
    UnorderedMap<u32, Vec<usize>> ttp_lists_;
    usize targ_name_at_ = 0, targ_end_ = 0;
    void ttp_defaults(TemplateDef* td, usize at, Vec<TArg>& given);
    bool member_specialization(Type* own = nullptr);
    TemplateDef* spec_td_ = nullptr;
#if FTLC_CUDA
    bool static_template(const TemplateDef* td) const;
    bool internal_template(const TemplateDef* td) const { return (td->ns && !nss_[td->ns].sym) || static_template(td); }
#endif
    Vec<TemplateDef*> spec_tds_;
    Vec<TArg> spec_args_;
    struct SpecAside {
        bool pending = false;
        TemplateDef* td = nullptr;
        Vec<TemplateDef*> tds;
        Vec<TArg> args;
    };
    [[gnu::noinline]] void spec_aside(SpecAside& s) {
        s = {exchange(spec_pending_, false), exchange(spec_td_, nullptr), std::move(spec_tds_),
             std::move(spec_args_)};
        spec_tds_.clear(), spec_args_.clear();
    }
    [[gnu::noinline]] void spec_back(SpecAside& s) {
        spec_pending_ = true, spec_td_ = s.td, spec_tds_ = std::move(s.tds), spec_args_ = std::move(s.args);
    }
    void specialization();
    void skip_statement();
    void skip_discarded();
    void discarded_statement(bool in_init);
    bool discard_unchecked(usize from, usize to);
    UnorderedSet<u32> member_vtmpls_;
    void note_member_vtmpl(const TemplateDef* td);
    bool vtmpl_constexpr(const TemplateDef* td, usize limit) const;
    UnorderedMap<usize, usize> discarded_end_;
    struct StaticObj {
        Var* obj;
        Var* seq;
    };
    Vec<StaticObj> static_objs_;
    usize statics_unit_start_ = 0;
    Func* statics_main_ = nullptr;
    Vec<StaticObj> tls_objs_;
    Var* static_seq_ = nullptr;
    bool static_needs_runtime_init(Type* ty) {
        if (ty->is_struct() || ty->needs_zero_init() || is_ctad_placeholder(ty)) return true;
        if (ty->kind == TypeKind::Array && ty->elem()->is_struct()) return true;
        usize k = pos_;
        if (toks_[k].kind != Tok::Assign) return toks_[k].kind == Tok::LParen || toks_[k].kind == Tok::LBrace;
        for (int d = 0;
             toks_[++k].kind != Tok::Semi && toks_[k].kind != Tok::Eof && !(d == 0 && toks_[k].kind == Tok::Comma);) {
            Tok t = toks_[k].kind;
            if (t == Tok::Ident || t == Tok::LParen) return true;
            d += (t == Tok::LBrace || t == Tok::LBrack) - (t == Tok::RBrace || t == Tok::RBrack);
        }
        return false;
    }
    UnorderedMap<String, i64> var_tmpl_values_;
    UnorderedMap<String, Pair<Type*, i64>> var_tmpl_autos_;
    UnorderedMap<String, Var*> var_tmpl_objects_;
#if FTLC_CUDA
    UnorderedMap<String, Func*> var_tmpl_funcs_;
    Vec<String> vtmpl_busy_;
    u32 circular_ = 0;
#endif
    struct PendingVarTmpl {
        TemplateDef* td;
        Vec<TArg> args;
        Var* g;
        SrcLoc loc;
    };
    Vec<PendingVarTmpl> vtmpl_pending_;
    bool vtmpl_any_pending_ = false;
    UnorderedSet<const Var*> vtmpl_used_;
    bool vtmpl_any_extern_ = false;
    void define_pending_var_templates();
    Vec<Var*> explicit_vtmpls_;
    u32 constexpr_images_ = 0;
    UnorderedMap<const Var*, Var*> constexpr_image_of_;
    u32 presumed_line_file(SrcLoc at, String* shown) const {
        const char* file = "";
        u32 line = at.line;
        diag_line_file(at.line, &file, &line);
        *shown = file;
        const auto& marks = lx_.line_marks;
        for (; marks_filed_ < marks.size(); ++marks_filed_) {
            const char* mf = "";
            u32 ml = 0;
            diag_line_file(marks[marks_filed_].from, &mf, &ml);
            marks_by_file_[mf].push_back(u32(marks_filed_));
        }
        auto it = marks_by_file_.find(file);
        if (it == marks_by_file_.end()) return line;
        const Vec<u32>& ks = it->second;
        auto k = std::upper_bound(ks.begin(), ks.end(), at.line, [&](u32 l, u32 i) { return l < marks[i].from; });
        if (k == ks.begin()) return line;
        const LexResult::LineMark& m = marks[*(k - 1)];
        if (!m.file.empty()) *shown = m.file;
        return u32(line + m.delta);
    }
    mutable UnorderedMap<const char*, Vec<u32>> marks_by_file_;
    mutable usize marks_filed_ = 0;
    Expr* source_location_builtin(SrcLoc loc) {
        next(), next(), next();
        site_used_ = true;
        SrcLoc at = use_site(loc);
        const Entry* e = lookup_q(qual_std, interner().intern("source_location"));
        Type* impl = nullptr;
        if (e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_struct() && static_cast<Type*>(e->p)->sd)
            for (auto& [n, t] : static_cast<Type*>(e->p)->sd->nested)
                if (interner().name(n) == "__impl") impl = t;
        if (!impl || !impl->is_struct() || !impl->sd || impl->size == 0)
            fatal(loc, "'std::source_location::__impl' was not declared");
        String file;
        u32 line = presumed_line_file(at, &file);
        Var* g = new_global("__ftl_srcloc" + std::to_string(global_serial_++), impl);
        for (const Field& f : impl->sd->fields) {
            StringView fn = interner().name(f.name);
            Expr* v = fn == "_M_file_name"   ? str_literal(file, loc)
                : fn == "_M_function_name" ? str_literal(fn_ ? pretty_name(fn_) : String(), loc)
                : fn == "_M_line"          ? int_lit(line, f.ty, loc)
                : fn == "_M_column"        ? int_lit(at.col, f.ty, loc)
                                           : nullptr;
            if (!v) fatal(loc, "'std::source_location::__impl' has a member other than _M_file_name, _M_function_name, _M_line, _M_column");
            write_const(g, f.ty, check_init(f.ty, v), f.offset);
        }
        g->has_init = true;
        g->is_const = true;
        return explicit_cast(un(ExprKind::AddrOf, ptr(impl), var_ref(g, loc)), ptr(qual(void_type, Type::cv_const)));
    }
    Var* new_global(const String& n, Type* ty) {
        Var* g = new_var(interner().intern(n), ty);
        g->global = true;
        g->data().assign(ty->size, 0);
        prog_.globals.push_back(g);
        return g;
    }
    Stmt* static_local(u32 name, Type* ty, SrcLoc loc, const DeclSpec& ds, u8& dcv, Type*& auto_first);
    Expr* static_ref_init(Var* g, Expr* init, SrcLoc loc);
    Expr* elementwise_init(Expr* dst, Expr* src, SrcLoc loc);
    void to_static(Var* v, Func* f, const String& prefix);
    Expr* static_ref_temps(usize rb, usize tm, Func* f, SrcLoc loc);
    void wrap_main_for_statics();
    static bool is_ctad_placeholder(Type* t) { return t->kind == TypeKind::Dep && t->count == Type::ctad_count; }
    Type* dep_type() {
        Type* t = arena().make<Type>();
        t->kind = TypeKind::Dep;
        return t;
    }
    Type* ctad_type(TemplateDef* td) {
        Type* t = dep_type();
        t->tmpl = td;
        t->count = Type::ctad_count;
        return t;
    }
    void placeholder_declarator(Type* t, SrcLoc loc) {
        if ((t->kind == TypeKind::Ref || t->kind == TypeKind::Ptr) && is_ctad_placeholder(Types::unqual(t->base)) && !in_runtime() && !in_pattern_) [[unlikely]]
            fatal(loc, "a class template placeholder declares no {}", t->kind == TypeKind::Ptr ? "pointer" : "reference");
    }
    bool ctad_ranks(Type* pat, Vec<Expr*>& args, Vec<ConvSeq>& out, const Vec<TArg>* bound = nullptr) {
        out.clear();
        if (!pat || pat->kind != TypeKind::Func) return false;
        usize np = pat->params.size();
        for (usize j = 0; j < args.size(); ++j) {
            Type* p = j < np ? pat->params[j] : nullptr;
            if (p && bound && args[j]->kind == ExprKind::InitList && args[j]->args().size() > 1) {
                const Type* t = unref(p);
                if (t->kind == TypeKind::TParam && !t->pack && usize(t->count) < bound->size())
                    t = (*bound)[t->count].ty;
                if (t && t->is_scalar()) return false;
            }
            ConvSeq s;
            s.kind = ConvSeq::Standard;
            if (p && !is_dependent(p) && args[j]->kind != ExprKind::InitList && !(s = implicit_seq(args[j], p)).viable())
                return false;
            out.push_back(s);
        }
        return true;
    }
    int guide_order(TemplateDef* x, TemplateDef* y, usize n) {
        if (x->params.empty() != y->params.empty()) return x->params.empty() ? 1 : -1;
        if (x->params.empty()) return 0;
        if (int o = more_specialized(x, y, n, n)) return o;
        int s = x->constraints() || y->constraints() ? subsumption_order(x, y) : 0;
        return s == 2 ? 0 : s;
    }
    int ctad_better(const Vec<ConvSeq>& x, const Vec<ConvSeq>& y) {
        bool better = false, worse = false;
        for (usize j = 0; j < x.size() && j < y.size(); ++j) {
            int o = compare_ics(x[j], y[j]);
            better |= o > 0, worse |= o < 0;
        }
        return better == worse ? 0 : better ? 1 : -1;
    }
    struct CtorGuide {
        TemplateDef* g;
        bool expl, il;
    };
    struct CtorGuides {
        usize pos;
        Vec<CtorGuide> list;
    };
    UnorderedMap<TemplateDef*, CtorGuides> ctor_guides_;
    const Vec<CtorGuide>* ctor_guides(TemplateDef* td, Vec<CtorGuide>& fresh) {
        if (auto it = ctor_guides_.find(td); it != ctor_guides_.end() && it->second.pos == td->pos) return &it->second.list;
        usize k = td->pos;
        while (k < toks_.size() && toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi) ++k;
        if (k >= toks_.size() || toks_[k].kind != Tok::LBrace) return nullptr;
        fresh.clear();
        usize end = toks_.size();
        for (int pass = 0; pass < 2; ++pass) {
            int depth = 0;
            usize tmpl_at = 0;
            for (usize i = k; i < toks_.size(); ++i) {
                Tok kind = toks_[i].kind;
                if (kind == Tok::LBrace) ++depth;
                else if (kind == Tok::RBrace && --depth == 0) {
                    end = i;
                    break;
                }
                if (depth == 1 && (kind == Tok::Semi || kind == Tok::RBrace || kind == Tok::LBrace)) tmpl_at = 0;
                if (depth == 1 && kind == Tok::KwTemplate && i + 1 < toks_.size() && toks_[i + 1].kind == Tok::Lt
                    && !tmpl_at)
                    tmpl_at = i;
                if (depth != 1 || kind != Tok::Ident || toks_[i].sym != td->name || i + 1 >= toks_.size()
                    || toks_[i + 1].kind != Tok::LParen)
                    continue;
                usize b = i - 1;
                bool expl = false;
                for (;; --b) {
                    Tok t = toks_[b].kind;
                    if (t == Tok::RParen) {
                        usize lp = b;
                        for (int d = 0; lp > 0; --lp) {
                            d += toks_[lp].kind == Tok::RParen ? 1 : toks_[lp].kind == Tok::LParen ? -1 : 0;
                            if (d == 0) break;
                        }
                        if (lp == 0 || toks_[lp - 1].kind != Tok::Ident || toks_[lp - 1].sym != S_explicit) break;
                        expl |= lp + 2 == b && toks_[lp + 1].kind == Tok::KwTrue;
                        b = lp - 1;
                        continue;
                    }
                    bool ex = t == Tok::Ident && toks_[b].sym == S_explicit;
                    if (!ex && t != Tok::KwConstexpr && t != Tok::KwInline && !(t == Tok::Ident && toks_[b].sym == S_consteval))
                        break;
                    expl |= ex;
                }
                Tok before = toks_[b].kind;
                bool at_decl = pass == 0 ? (before == Tok::Semi || before == Tok::LBrace || before == Tok::RBrace || before == Tok::Colon)
                                         : tmpl_at && (before == Tok::Gt || before == Tok::Shr);
                if (pass == 1 && tmpl_at && !at_decl) {
                    usize h = angle_end(tmpl_at + 1);
                    at_decl = h && toks_[h].kind == Tok::Ident && toks_[h].sym == S_requires
                        && requires_clause_end(h + 1) == b + 1;
                }
                if (!at_decl) continue;
                static const u32 il_sym = interner().intern("initializer_list");
                bool il = false;
                int d = 0;
                for (usize j = i + 2; j < toks_.size() && !il; ++j) {
                    Tok t = toks_[j].kind;
                    if (d == 0 && (t == Tok::Comma || t == Tok::RParen)) break;
                    d += t == Tok::Lt || t == Tok::LParen ? 1
                       : t == Tok::Shr                       ? -2
                       : t == Tok::Gt || t == Tok::RParen    ? -1
                                                             : 0;
                    if (d < 0)
                        break;
                    il = t == Tok::Ident && toks_[j].sym == il_sym;
                }
                TemplateDef* g = arena().make<TemplateDef>();
                g->name = td->name;
                g->params = td->params;
                g->pos = i;
                g->ns = td->ns;
                g->owner = td->owner;
#if FTLC_CUDA
                g->is_ctor = true, g->guide_of = td;
#else
                g->is_ctor = true;
#endif
                if (pass == 1) {
                    TemplateDef* h = nullptr;
                    SavedState st = save();
                    pos_ = tmpl_at;
                    bool ok = softly([&] { return (h = parse_template_header()) != nullptr; });
                    restore(st);
                    if (!ok || !h || h->params.empty()) continue;
                    for (const TParamDef& p : h->params) g->params.push_back(p);
                }
                fresh.push_back({g, expl, il});
            }
        }
        if (pos_ >= k && pos_ <= end) return &fresh;
        return &(ctor_guides_[td] = {td->pos, std::move(fresh)}).list;
    }
    bool ctad_from_ctors(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out, bool copy_init = false,
                         TemplateDef** guide = nullptr, bool il_only = false, bool lib_ctor_guides = false,
                         const CtadFixed* fixed = nullptr) {
        if (td->runtime && !lib_ctor_guides) return false;
        Vec<CtorGuide> fresh;
        const Vec<CtorGuide>* guides = ctor_guides(td, fresh);
        if (!guides) return false;
        TemplateDef* best = nullptr;
        Vec<ConvSeq> best_ranks;
        for (const CtorGuide& cg : *guides) {
            if ((copy_init && cg.expl) || (il_only && !cg.il)) continue;
            TemplateDef* g = cg.g;
            Vec<TArg> bound;
            if (!softly([&] { return fixed ? alias_deduce(g, args, bound, *fixed) : deduce(g, args, bound); })) continue;
            bool lv_rref = false;
            for (usize j = 0; j < args.size() && j < g->pattern->params.size(); ++j)
                if (Type* p = g->pattern->params[j]; p->kind == TypeKind::Ref && p->rref && !p->copy_in
                    && p->base->kind == TypeKind::TParam && !p->base->pack && p->base->count >= 0
                    && usize(p->base->count) < td->params.size() && !is_rvalue(args[j]))
                    lv_rref = true;
            if (lv_rref) continue;
            bool complete = bound.size() >= td->params.size();
            for (usize j = 0; complete && j < td->params.size(); ++j)
                if (td->params[j].is_type && !bound[j].ty && !td->params[j].dflt_pos) complete = false;
            if (!complete) continue;
            if (td->constraints()) {
                Vec<TArg> cb(bound.begin(), bound.begin() + min(bound.size(), td->params.size()));
                if (!softly([&] { return check_constraints(td, cb); })) continue;
            }
            Vec<ConvSeq> ranks;
            if (!ctad_ranks(g->pattern, args, ranks, &bound)) continue;
            if (bound.size() > td->params.size()) bound.resize(td->params.size());
            int o = !best ? 1 : ctad_better(ranks, best_ranks);
            if (o == 0) o = guide_order(g, best, args.size());
            if (o > 0) best = g, out = bound, best_ranks = std::move(ranks);
            if (td->runtime) {
                if (guide) *guide = best;
                return true;
            }
        }
        if (best && guide) *guide = best;
        return best != nullptr;
    }
    Vec<Pair<Type*, StringView>> fn_ctad_phs_;
    Type* fn_ctad_placeholder(StringView wrapper) {
        for (auto& [t, w] : fn_ctad_phs_)
            if (w == wrapper) return t;
        Type* t = dep_type();
        fn_ctad_phs_.push_back({t, wrapper});
        return t;
    }
    bool is_fn_ctad(const Type* t) const {
        if (t->kind != TypeKind::Dep) return false;
        for (auto& [p, w] : fn_ctad_phs_)
            if (p == t) return true;
        return false;
    }
    Type* fn_ctad(Expr* init, Vec<Expr*>& args, SrcLoc loc) {
        Expr* src = init;
        if (src && src->kind == ExprKind::InitList) src = src->args().size() == 1 ? src->args()[0] : nullptr;
        if (!src && args.size() == 1) src = args[0];
        if (!src) fatal(loc, "cannot deduce the signature of std::function without an initializer");
        Type* sig = nullptr;
        Type* t = unref(src->ty);
        if (is_function_wrapper(Types::unqual(t))) return function_wrapper(t->base);
        if (src->kind == ExprKind::FuncRef) sig = visible_func_type(src->fn);
        else if (t->kind == TypeKind::Ptr && !t->mem_of && t->base->kind == TypeKind::Func) sig = t->base;
        else if (t->kind == TypeKind::Func) sig = t;
        else if (t->is_struct() && t->sd) {
            Vec<Func*> ops;
            collect_methods(t, S_operator_call, ops);
            if (ops.size() == 1 && ops[0]->ty) {
                Func* m = ops[0];
                ThinVec<Type*> ps(m->ty->params.begin() + m->hidden + m->xobj, m->ty->params.end());
                sig = func(m->ty->base, std::move(ps), false);
            }
        }
        if (!sig || sig->kind != TypeKind::Func) fatal(loc, "cannot deduce the signature of std::function");
        if (sig->nx) sig = func(sig->base, sig->params, sig->variadic);
        return function_wrapper(sig);
    }
    Type* ctad_subst(Type* t, const Vec<TArg>& a);
    [[gnu::noinline]] bool alias_deduce(TemplateDef* g, Vec<Expr*>& args, Vec<TArg>& bound, const CtadFixed& fixed);
    [[gnu::noinline]] Type* ctad_deduce_alias(Type* ph, Vec<Expr*>& args, SrcLoc loc, bool paren, bool copy_init);
    Type* ctad_deduce(Type* ph, Vec<Expr*>& args, SrcLoc loc, bool paren = false, bool copy_init = false) {
        Type* r = ph->base ? ctad_deduce_alias(ph, args, loc, paren, copy_init) : ctad_deduce_class(ph, args, loc, paren, copy_init);
        complete_lazy(r);
        if (ph->base) {
            if (!deduces_from(ph->base, r))
                fatal(loc, "deduced '{}', which the alias template does not name", Types::display(r));
            if (auto it = ctad_alias_.find(ph); it != ctad_alias_.end() && !alias_constraints_hold(it->second, ph->base, r))
                fatal(loc, "deduced '{}', for which the alias template's constraints are not satisfied", Types::display(r));
        }
        return r;
    }
    Type* ctad_deduce_class(Type* ph, Vec<Expr*>& args, SrcLoc loc, bool paren, bool copy_init, const CtadFixed* fixed = nullptr) {
        Vec<Expr*>& args_in = args;
        TemplateDef* td = ph->tmpl;
        Vec<TArg> targs;
        StringView n = interner().name(td->name);
        auto decayed = [&](Expr* a) {
            Type* t = a->ty->kind == TypeKind::Array ? a->ty : Types::unqual(a->ty);
            if (a->kind == ExprKind::InitList) fatal(loc, "cannot deduce template arguments from a braced list");
            if (t->kind == TypeKind::Array)
                t = ptr(a->kind == ExprKind::Str || obj_const(a) ? Types::qual(t->base, Type::cv_const) : t->base);
            if (a->kind == ExprKind::FuncRef) t = ptr(visible_func_type(a->fn));
            else if (t->kind == TypeKind::Func) t = ptr(t);
            return t;
        };
        auto user_copy_guide = [&] {
            for (TemplateDef* g : td->guides) {
                Vec<TArg> b;
                if (!softly([&] { return deduce(g, args, b); }) || g->pattern->params.size() != 1) continue;
                if (Type* p0 = Types::unqual(unref(g->pattern->params[0])); p0->kind == TypeKind::Dep && p0->tmpl == td)
                    return true;
            }
            return false;
        };
        if (args.size() == 1 && ctad_copy_of(args[0], td) && (td->runtime || !user_copy_guide())
            && (!ph->base || deduces_from(ph->base, Types::unqual(args[0]->ty))))
            return Types::unqual(args[0]->ty);
        static const u32 sym_alloc = interner().intern("allocator_type");
        if (td->runtime && paren && args.size() == 2 && ctad_copy_of(args[0], td) && nested_or_base(Types::unqual(args[0]->ty)->sd, sym_alloc))
            return Types::unqual(args[0]->ty);
        Type* vec_n_value = nullptr;
        if (is_vector_template(td)
            && !(paren && (args.size() == 2 || args.size() == 3) && args[0]->ty->is_struct() && args[0]->ty->sd
                 && interner().name(args[0]->ty->sd->name) == "from_range_t")) {
            if (args.empty()) fatal(loc, "cannot deduce the element type of std::vector");
            bool il_obj = paren && args[0]->kind != ExprKind::InitList && is_init_list(Types::unqual(args[0]->ty));
            bool il = ((args[0]->kind == ExprKind::InitList && !args[0]->args().empty()) || il_obj)
                && (args.size() == 1 || (paren && args.size() == 2 && args[1]->kind != ExprKind::InitList));
            Type* a0 = il_obj ? Types::unqual(args[0]->ty)->sd->bindings.at(0).second.ty
                              : decayed(il ? args[0]->args()[0] : args[0]);
            if (il && args.size() == 2)
                return instantiate_class(td, {{a0, 0}, {decayed(args[1]), 0}});
            if (il || !paren || args.size() < 2 || args.size() > 3) return instantiate_class(td, {{a0, 0}});
            Type* a1 = decayed(args[1]);
            if (args.size() == 2 && a0->is_struct() && a0->sd && a0->sd->tmpl == td) return a0;
            if (args.size() == 3)
                vec_n_value = instantiate_class(td, {{a1, 0}, {decayed(args[2]), 0}});
            else if (!same_type(a0, a1) || !a0->is_class())
                return instantiate_class(td, {{a0 == a1 && a0->is_ptr() ? a0->base : a1, 0}});
            else vec_n_value = instantiate_class(td, {{a1, 0}});
        }
        bool empty_guide = false;
        for (TemplateDef* g : td->guides)
            empty_guide = empty_guide
                || (args.empty() && g->params.empty() && toks_[g->pos + 1].kind == Tok::LParen && toks_[g->pos + 2].kind == Tok::RParen);
        if (args.empty() && !empty_guide) {
            bool all_default = !td->params.empty();
            for (auto& tp : td->params) all_default = all_default && (tp.dflt_pos || tp.is_pack);
            if (all_default) return instantiate_class(td, template_args(td, {}));
            if (td->guides.empty()) fatal(loc, "cannot deduce template arguments for '{}'", interner().name(td->name));
        }
        TemplateDef* best = nullptr;
        Vec<TArg> best_bound;
        int best_added = INT32_MAX, best_phase = 0;
        Type* best_sig = nullptr;
        Vec<ConvSeq> best_ranks;
        Vec<Expr*> as_list;
        if (!paren && (!td->guides.empty() || !td->runtime)) {
            Expr* list = paren_list(args, loc);
            as_list.push_back(list);
        }
        Type* il_ctor = nullptr;
        if (!paren && !vec_n_value && !td->runtime) {
            Vec<TArg> guided;
            if (softly([&] { return ctad_from_ctors(td, as_list, guided, copy_init, nullptr, true, false, fixed); }))
                il_ctor = instantiate_class(td, guided);
        }
        bool constrained_out = false, ambiguous = false;
        for (int phase = as_list.empty() ? 1 : 0; phase < 2 && !best && !(phase == 1 && il_ctor); ++phase)
        for (TemplateDef* g : td->guides) {
            Vec<Expr*>& args = phase == 0 ? as_list : args_in;
            Vec<TArg> bound;
            if (phase == 0 && g->params.empty()) continue;
            if (copy_init && g->always_explicit) continue;
            if (phase == 0) {
                static const u32 il_sym = interner().intern("initializer_list");
                bool il = false;
                for (usize k = g->pos; k < g->guide_ret && !il; ++k)
                    il = toks_[k].kind == Tok::Ident && toks_[k].sym == il_sym;
                if (!il) continue;
            }
            if (!(fixed ? alias_deduce(g, args, bound, *fixed) : deduce(g, args, bound))) {
                if (td->runtime && phase == 1 && g->head_req_pos && !constrained_out) {
                    usize rp = exchange(g->head_req_pos, 0);
                    Vec<TArg> b2;
                    constrained_out = softly([&] { return deduce(g, args, b2); });
                    g->head_req_pos = rp;
                }
                continue;
            }
            if (g->params.empty()) {
                auto lv = [&](Expr* a) {
                    Expr* l = comma_last(a);
                    return folded_var(a) || a->kind == ExprKind::FuncRef || a->ty->kind == TypeKind::Func
                        || (a->is_lvalue() && !a->xvalue && !l->xvalue && !(l->kind == ExprKind::Var && l->var->prvalue));
                };
                auto cst = [&](Expr* a) { return obj_const(a) || (folded_var(a) && a->var->is_const); };
                bool ok = g->pattern && g->pattern->params.size() == args.size();
                for (usize j = 0; ok && j < args.size(); ++j)
                    if (Type* pt = g->pattern->params[j]; args[j]->kind != ExprKind::InitList) {
                        Type* at = cst(args[j]) ? Types::qual(args[j]->ty, Type::cv_const) : args[j]->ty;
                        ok = probe_convertible(lv(args[j]) ? Types::ref(at) : args[j]->ty,
                                               pt->kind == TypeKind::Ref && pt->copy_in ? pt->base : pt);
                    } else {
                        ok = false;
                    }
                if (!ok) continue;
                bool exact = true;
                for (usize j = 0; exact && j < args.size(); ++j) {
                    Type* at = args[j]->ty->kind == TypeKind::Array ? ptr(args[j]->ty->base) : args[j]->ty;
                    Type* p0 = g->pattern->params[j];
                    Type* pt = p0->kind == TypeKind::Ref ? p0->base : p0;
                    bool ref = p0->kind == TypeKind::Ref && !p0->copy_in;
                    exact = same_type(Types::unqual(at), Types::unqual(pt))
                        && !(ref && (p0->rref == lv(args[j])
                                     || ((Types::pointee_cv(p0) & Type::cv_const) && !cst(args[j]))));
                }
                if (exact) {
                    best = g, best_bound = std::move(bound), best_phase = phase, best_sig = nullptr, ambiguous = false;
                    break;
                }
            }
            bool complete = bound.size() >= g->params.size();
            for (usize j = 0; complete && j < g->params.size(); ++j)
                if (g->params[j].is_type && !bound[j].ty) complete = false;
            if (!complete) continue;
            Vec<ConvSeq> r;
            Type* sig = g->pattern;
            if (phase == 1 && !td->runtime && !g->params.empty())
                if (!softly([&] { return (sig = guide_type(g, bound, true)) != nullptr; })) continue;
            if (phase == 1 && !ctad_ranks(sig, args, r, &bound)) continue;
            int added = guide_added_const(g, args);
            int o = added == best_added && best ? ctad_better(r, best_ranks) : 1;
            if (o == 0) o = td->runtime ? -1 : guide_order(g, best, args.size());
            if (added < 0 || added > best_added || o < 0) continue;
            if (!softly([&] { return guide_type(g, bound) != nullptr; })) continue;
            if (o == 0) {
                ambiguous = true;
                continue;
            }
            ambiguous = false;
            best = g, best_bound = std::move(bound), best_added = added, best_phase = phase, best_ranks = std::move(r);
            best_sig = sig;
        }
        bool from_ctors = !is_hook(td->name, HookId::lib_array) && !(td->runtime && n == "pair");
        if (best && best_phase == 1 && from_ctors && !vec_n_value) {
            Vec<TArg> guided;
            TemplateDef* cg = nullptr;
            Vec<ConvSeq> ur, cr;
            if (ctad_ranks(best_sig ? best_sig : best->pattern, args_in, ur)
                && softly([&] { return ctad_from_ctors(td, args_in, guided, copy_init, &cg, false, false, fixed); })
                && ctad_ranks(cg->pattern, args_in, cr)) {
                int o = ctad_better(cr, ur);
                if (o > 0 || (o == 0 && !best->params.empty() && more_specialized(cg, best, args_in.size(), args_in.size()) > 0))
                    return instantiate_class(td, guided);
            }
        }
        if (best && ambiguous && !td->runtime)
            fatal(loc, "class template argument deduction failed: ambiguous deduction guides for '{}'", String(n));
        if (best) return guide_type(best, best_bound);
        if (il_ctor) return il_ctor;
        if (vec_n_value) return vec_n_value;
        if (from_ctors) {
            Vec<TArg> guided;
            TemplateDef* own = nullptr;
            bool owned = ctad_from_ctors(td, args, guided, copy_init, &own, false, true, fixed);
            Vec<ConvSeq> ir, owr;
            if (!td->runtime)
                if (Type* r = ctad_inherited(td, args, copy_init, ir))
                    if (!owned || (ctad_ranks(own->pattern, args, owr) && ctad_better(ir, owr) > 0)) return r;
            if (owned) return instantiate_class(td, guided);
            if (td->guides.empty() || td->runtime)
                if (Type* r = ctad_aggregate(td, args, fixed)) return r;
        }
        if (!td->runtime || constrained_out || n == "variant" || n == "duration" || n == "time_point")
            fatal(loc, "cannot deduce template arguments for '{}'", String(n));
        if (is_hook(td->name, HookId::lib_array)) {
            Type* a0 = decayed(args[0]);
            for (usize i = 1; i < args.size(); ++i)
                if (!same_type(decayed(args[i]), a0)) fatal(loc, "cannot deduce 'std::array' from different element types");
            targs.push_back({a0, 0});
            targs.push_back({nullptr, i64(args.size())});
        } else {
            for (usize i = 0; i < td->params.size() && i < args.size(); ++i)
                if (td->params[i].is_type) targs.push_back({decayed(args[i]), 0});
            if (!td->params.empty() && td->params.back().is_pack)
                for (usize i = td->params.size(); i < args.size(); ++i) targs.push_back({decayed(args[i]), 0});
        }
        return instantiate_class(td, targs);
    }
    UnorderedMap<StructDef*, Func*> implicit_ctors_;
    UnorderedMap<StructDef*, u32> ctor_weights_;
    UnorderedMap<uptr, Func*> implicit_copies_;
    Func* implicit_copy_fn(Type* cls, bool move, bool assign);
    void mark_value_bytes(Type* t, usize at, Vec<u8>& used);
    bool outlined_members(Type* cls, bool copy);
    u32 inline_ctor_weight(Type* cls);
    Func* implicit_default_ctor(Type* cls);
    const Vec<u8>* tu_main_lines_ = parse_setup.main_lines;
    const Vec<u8>* tu_foreign_lines_ = parse_setup.foreign_lines;
    const Vec<u8>* unit_langs_ = parse_setup.unit_langs;
    Vec<usize> unit_starts_;
    void c_names();
    usize user_end_ = 0;
    bool lib_cxx_ = false, units_started_ = false;
    bool no_static_pick_ = false;
    usize c_lib_begin_ = 0, c_lib_end_ = 0;
    bool in_c_lib() const { return pos_ >= c_lib_begin_ && pos_ < c_lib_end_; }
    Vec<Pair<u32, Entry>> c_lib_entries_;
    bool in_cxx_lib() const { return pos_ >= lx_.runtime_end && pos_ < c_lib_begin_; }
    bool runtime_c_pos(usize p) const {
        return p < lx_.runtime_end || (!lx_.runtime_demanded.empty() && in_ranges(lx_.runtime_demanded, p));
    }
    bool cxx_lib_pos(usize p) const {
        return (p >= lx_.runtime_end && p < user_start_ && !(p >= c_lib_begin_ && p < c_lib_end_))
            || (in_demand_range(p) && !in_ranges(lx_.runtime_demanded, p));
    }
#if FTLC_CUDA
    bool of_std(const StructDef* sd) const {
        return sd->tmpl ? sd->tmpl->runtime : !sd->user_class && sd->def_pos && cxx_lib_pos(sd->def_pos);
    }
#endif
    Vec<Pair<u32, Entry>> cxx_lib_entries_;
    Vec<Pair<u32, Type*>> cxx_lib_tags_;
    bool c_view_ = false;
    [[gnu::noinline]] void note_lib_entry(u32 sym, const Entry& e);
    [[gnu::noinline]] void mixed_step();
    void set_lang(bool cxx);
    bool extern_c_ = false;
    bool c_linkage() const { return !cxx() || extern_c_; }
    bool user_extern_c_ = false;
    bool user_malloc_ = false;
    void note_volatile() {
        if (!in_runtime()) prog_.volatile_seen = true;
        else if (fn_) fn_->rt_vol = true;
    }
    bool lang_at(usize pos) const;
    u32 hook_sym_[hook_count] = {};
    i32 hook_off_[hook_count];
    usize hook_next_ = 0;
    u32 hook(HookId h) const { return hook_sym_[usize(h)]; }
    const Entry* hook_entry(HookId h);
    bool is_hook(u32 name, HookId h) const { return hook(h) && name == hook(h); }
    bool is_vector_template(const TemplateDef* td) const {
        return td && td->runtime && is_hook(td->name, HookId::lib_vector);
    }
    bool ctad_copy_of(const Expr* init, const TemplateDef* td) const {
        if (!init || init->kind == ExprKind::InitList || !init->ty->is_struct() || !init->ty->sd) return false;
        return instance_of(init->ty, td);
    }
    bool instance_of(const Type* t, const TemplateDef* td) const {
        return t->sd->tmpl == td || (t->is_string() && td->runtime && interner().name(td->name) == "basic_string")
            || (t->is_vector() && is_vector_template(td));
    }
    Type* ctad_from_init(Type* ty, Expr* init, SrcLoc loc) {
        if (init->kind == ExprKind::InitList) return ctad_deduce(ty, init->args(), loc);
        Vec<Expr*> one{init};
        return ctad_deduce(ty, one, loc, true, true);
    }
    TemplateDef* hook_template(HookId h);
    u32 layout_off(HookId layout, HookId field);
    u32 member_off(Type* cls, HookId field);
    Type* layout_type(HookId layout);
    bool layouts_adopted_ = false;
    void adopt_layouts();
    u32 find_member_off(Type* cls, HookId field);
    bool decl_internal_ = false;
    Vec<Pair<u32, void*>> tu_local_;
    UnorderedSet<Func*> tu_funcs_;
    Vec<Pair<u32, Func*>> tu_main_funcs_;
    UnorderedSet<Func*> tu_hdr_redeclared_;
    UnorderedMap<u32, Vec<Func*>> unit_hidden_funcs_;
    UnorderedMap<u64, Var*> unit_hidden_vars_;
    bool bringing_ = false;
    Var* unhide_var(u32 name, u32 ns = UINT32_MAX) {
        auto it = unit_hidden_vars_.find(u64{ns != UINT32_MAX ? ns : cxx() ? cur_ns_ : 0} << 32 | name);
        if (it == unit_hidden_vars_.end()) return nullptr;
        Var* v = it->second;
        unit_hidden_vars_.erase(it);
        return v;
    }
    struct HdrExtern {
        u32 sym, ns;
        Type* ty;
        bool tls, is_const;
    };
    Vec<HdrExtern> tu_hdr_externs_;
    Var* outer_var(u32 sym, u32 ns, Type* ty, bool tls, bool is_const, SrcLoc loc, bool undef = false, bool hide = false);
    void unit_funcs_end();
    Func* unhide_func(u32 name, Type* ty, const ParamCv& pcv);
    Vec<Pair<u32, Type*>> tu_tags_;
    Vec<Pair<u32, void*>> group_local_;
#if FTLC_CUDA
    u32 group_first_ = 0;
#endif
    Vec<Pair<u32, Var*>> header_statics_;
    Vec<Pair<u32, Type*>> group_tags_;
    [[gnu::noinline]] void tu_local(u32 sym, void* p, SrcLoc loc) {
        (in_group_header(loc) ? group_local_ : tu_local_).push_back({sym, p});
    }
    enum class UnitEdit : u8 { Entry, Var, Chain, Deleted, Guide, NsLibFunc, NsUsedAt, NsUsed };
    struct UnitUndo {
        UnitEdit kind;
        u32 key;
        void* p;
        u64 bits;
    };
    Vec<UnitUndo> unit_undo_, group_undo_;
    [[gnu::noinline]] void unit_edit(UnitEdit k, u32 key, void* p, u64 bits, SrcLoc at) {
        if (in_tu_main(at) && lx_.collect_uses.empty()) (in_group_header(at) ? group_undo_ : unit_undo_).push_back({k, key, p, bits});
    }
    void undo_unit_edits(Vec<UnitUndo>& log);
    void unit_shared(const void* p, SrcLoc at) {
        if (!unit_undo_.empty() && !in_tu_main(at))
            erase_if(unit_undo_, [&](const UnitUndo& u) {
                return (u.kind == UnitEdit::Entry || u.kind == UnitEdit::Var) && u.p == p;
            });
    }
    [[gnu::noinline]] void tu_tag(u32 key, Type* t, SrcLoc loc) {
        (in_group_header(loc) ? group_tags_ : tu_tags_).push_back({key, t});
    }
    bool in_group_header(SrcLoc loc) const {
        return tu_main_lines_ && main_line(loc.line) == 2;
    }
    usize tu_count_ = 0;
    UnorderedMap<Func*, Func*> c_view_first_;
    usize tu_start_ = 0;
#if FTLC_CUDA
    u32 tu_start_seq_ = 0;
#endif
    bool program_specs_ = false;
    u8 lib_redirects_ = 0;
    UnorderedSet<uptr> iter_spec_keys_;
    bool iter_spec_any_ = false;
    Vec<Type*> iter_traits_busy_;
    bool no_trait_alias_ = false;
    struct TuDef {
        usize unit, pos;
        SrcLoc loc;
        bool tentative = false;
        bool weak = false;
    };
    UnorderedMap<void*, TuDef> tu_defs_;
    struct TuFacts {
        static constexpr u16 mask = FnAttr::Pure | FnAttr::Const | FnAttr::NoReturn;
        Func* f;
        usize unit;
        u32 read;
        u16 fn;
        u64 nonnull;
    };
    Vec<TuFacts> tu_facts_;
    struct GlobalDecl {
        usize unit;
        Type* ty;
        SrcLoc loc;
        bool init, defined, is_const, is_static;
        usize pos;
    };
    UnorderedMap<u64, GlobalDecl> global_decls_;
    void check_global_redecl(u32 name, Type* ty, DeclSpec& ds, SrcLoc loc);
    Func* last_user_alloc_ = nullptr;
    Expr* null_or(Expr* c, Expr* made, SrcLoc loc);
    Type* memptr_qualified_class();
    Type* scope_instance(TemplateDef* td);
    void tu_redefinition(Func* f, bool is_inline, SrcLoc loc);
    bool tu_var_definition(Var* g, SrcLoc loc, bool no_init);
    bool weak_definition() const;
    bool weak_attr_ahead() const;
    UnorderedMap<const void*, Pair<usize, u32>> weak_unit_;
    bool weak_in_unit(const void* e) const {
        auto it = weak_unit_.find(e);
        return it != weak_unit_.end() && (it->second.first == tu_count_ || unit_has_read_of(it->second.second));
    }
    UnorderedMap<u64, Vec<u32>> extern_reads_;
    bool extern_reads_elsewhere(u32 name) const {
        auto it = extern_reads_.empty() || !tu_main_lines_ || foreign_pos() || !parse_setup.exact_reads
                || tu_count_ >= parse_setup.exact_reads->size()
            ? extern_reads_.end() : extern_reads_.find(u64{cur_ns_} << 32 | name);
        return it != extern_reads_.end() && none_of(it->second, [&](u32 r) {
            return reads_have((*parse_setup.exact_reads)[tu_count_], r);
        });
    }
    bool unit_has_read_of(u32 line) const {
        u32 r = parse_setup.exact_reads && parse_setup.line_reads && tu_count_ < parse_setup.exact_reads->size()
            ? read_of_line(line) : 0;
        return r && reads_have((*parse_setup.exact_reads)[tu_count_], r);
    }
    bool pragma_weak(u32 name) const { return !lx_.weak_vars.empty() && lx_.weak_vars.contains(u64(tu_count_) << 32 | name); }
    void made_weak(const void* e);
    struct WeakLater { const void* e; SrcLoc loc; String name; };
    Vec<WeakLater> tu_weak_later_;
    void facts_of_defining_unit();
    void unit_weak_end();
    const LexResult::AttrRec* var_attrs_ = nullptr;
    bool new_type_ = false;
    void note_section(Var* g, usize from, usize to) {
        if (lx_.sections) [[unlikely]]
            add_section(g, in_runtime() ? 0 : attrs_in(from, to).section);
    }
    void add_section(Var* g, u32 s);
    struct TuTag {
        Type* t;
        usize pos;
    };
    UnorderedMap<Type*, usize> tu_tag_pos_;
#if FTLC_CUDA
    struct TagVersion : TuTag {
        Vec<u32> units;
    };
    UnorderedMap<u32, Vec<TagVersion>> tu_prev_tags_;
    struct EarlierName {
        u32 first, last;
        Entry entry;
    };
    UnorderedMap<u32, Vec<EarlierName>> tu_prev_names_;
    u32 names_tag(usize k) const;
    bool same_tags(const TagVersion& v, u32 name) const;
    const TagVersion* tu_prev_tag(u32 key, u32 name, bool def);
    bool names_distinct_type(u32 name) const;
    UnorderedMap<u32, Type*> c_tag_at_;
#else
    UnorderedMap<u32, TuTag> tu_prev_tags_;
    UnorderedMap<u32, Type*> c_tag_at_;
#endif
    UnorderedSet<u32> tu_distinct_tags_;
    UnorderedMap<u32, Type*> tu_prev_typedefs_;
    UnorderedSet<u32> tu_distinct_typedefs_;
    UnorderedMap<u32, i64> tu_prev_consts_;
#if FTLC_CUDA
    usize tu_first_difference(usize a, usize b, bool to_semi = false) const;
    bool one_place(usize a, usize b) const;
    bool tu_same_but_bodies(usize a, usize b) const;
    bool tu_means_other(usize then, usize here, u32 self, usize template_end = 0, bool bodies = true);
    String namespace_code(u32 ns) const;
    static bool same_in_c(Type* there, Type* now);
    bool tu_names_differ(usize then, usize here, u32 self, usize template_end, bool bodies);
    struct TextPair {
        usize then, here;
        u32 unit, here_unit;
        u32 last_seq;
        bool shared;
        bool bodies;
    };
    u32 unit_of_text(usize pos) const;
    bool ns_reaches_here(u32 ns) const;
    const Entry* known_there(const TextPair& texts, u32 sym, int ns);
    const Entry* known_here(u32 sym, int ns);
    usize declaration_place(SrcLoc loc, u32 sym, usize before);
    bool declarations_differ(const TextPair& texts, SrcLoc there, SrcLoc now, u32 sym);
    bool functions_differ(const TextPair& texts, const Func* there, const Func* now);
    bool templates_differ(const TextPair& texts, const TemplateDef* there, const TemplateDef* now);
    bool shared_types_differ(Type* there, Type* now, bool bodies) const;
    bool entries_differ(const TextPair& texts, const Entry& there, const Entry& now, u32 sym);
    bool name_differs(const TextPair& texts, usize k);
    bool named_here(const Type* cls) const {
        auto it = tu_view_decls_.find(cls);
        return it != tu_view_decls_.end() && std::ranges::contains(it->second, u32(tu_count_), &Pair<u32, u32>::first);
    }
    std::map<Pair<usize, usize>, bool> tu_meanings_;
    UnorderedMap<u64, Pair<usize, usize>> tu_places_;
    UnorderedMap<const TemplateDef*, TemplateDef*> tu_forwards_;
    bool used_between(u32 name, usize from, usize to) const;
    bool same_template_text(const TemplateDef* old, const TemplateDef* td, usize end);
    UnorderedMap<usize, Vec<MemberText>> added_members_;
    u64 text_key(u64 key, usize from, usize to) const;
    usize past_next(usize k, Tok what) const;
    bool type_member_text(MemberText& m, usize k) const;
    void data_member_text(MemberText& m, usize end, bool is_static) const;
    MemberText member_text(usize at, u32 cls) const;
    Vec<MemberText> member_texts(usize open, u32 cls) const;
    bool members_of_other_text(usize first, usize again, u32 cls, Vec<MemberText>& added);
    void add_members(Type* st, const Vec<MemberText>& added);
    void add_enumerators(StructDef* sd, const MemberText& m);
    bool enumerator_at(usize k) const;
    void give_body_to_declaration(StructDef* sd);
#else
    usize tu_first_difference(usize a, usize b, bool to_semi = false, usize* in_body = nullptr) const;
#endif
    void add_guide(TemplateDef* t, TemplateDef* g) {
        if (tu_main_lines_)
            for (TemplateDef* o : t->guides)
                if (o->pos < tu_start_ && tu_first_difference(o->pos, g->pos, true) == SIZE_MAX) {
#if FTLC_CUDA
                    o->also_at.push_back(u32(g->pos));
#else
                    o->also_at.push_back(u32(g->pos)), o->view_unit = 0;
#endif
                    return;
                }
        t->guides.push_back(g);
        if (tu_main_lines_) unit_edit(UnitEdit::Guide, 0, t, reinterpret_cast<u64>(g), toks_[g->pos].loc());
    }
#if FTLC_CUDA
    Type* tu_same_class(const TagVersion& prev, u32 name, SrcLoc loc);
#else
    Type* tu_same_class(u32 key, u32 name, SrcLoc loc);
#endif
    void c_nested_tags(Type* c, SrcLoc loc);
    void odr_differs(usize prev, usize k, u32 name, SrcLoc loc);
    bool class_redefined(Type* st, SrcLoc loc);
    void skip_class_body();
    bool unit_defines_tag(u32 name);
    bool tu_unit_defines_same(u32 name, usize pos);
    struct TuEnum {
        u32 key;
        Type* t;
        usize pos;
    };
    Vec<TuEnum> tu_enums_;
    UnorderedMap<u32, TuTag> tu_prev_enums_;
    struct UnitTagDef {
        u32 name;
        usize pos;
        String scope;
    };
    Vec<UnitTagDef> tu_unit_defs_;
#if FTLC_CUDA
    UnorderedMap<u32, Vec<usize>> c_declared_;
    void list_c_declarations();
    bool c_names_differ(usize then, usize here, usize end);
#endif
    struct PolyBase {
        Vec<Type*> derived;
        u32 version = 1;
    };
    UnorderedMap<StructDef*, PolyBase> poly_bases_;
    Vec<StructDef*> object_classes_;
    usize poly_listed_ = 0, objects_listed_ = 0;
    u32 poly_epoch_ = 1, polished_epoch_ = 0;
    usize dispatch_checked_ = 0;
    usize ids_classes_ = 0, ids_subs_ = 0;
    UnorderedMap<Func*, u32> ids_built_;
    void list_poly_bases();
    Vec<Type*> poly_family(Type* t);
    u8 main_line(u32 line) const;
    bool in_tu_main(SrcLoc loc) const { return tu_main_lines_ && !in_runtime() && main_line(loc.line); }
    bool header_unnamed(SrcLoc loc) const {
#if FTLC_CUDA
        u32 ns = cur_ns_;
        while (ns && nss_[ns].sym) ns = nss_[ns].parent;
        return ns && cxx() && tu_main_lines_ && !in_runtime() && main_line(loc.line) != 1;
#else
        return cur_ns_ && nss_[cur_ns_].sym == 0 && cxx() && tu_main_lines_ && !in_runtime() && main_line(loc.line) != 1;
#endif
    }
    void end_translation_unit();
    bool view_filter_ = parse_setup.unit_reads != nullptr;
#if FTLC_CUDA
    struct Places : Vec<Pair<u32, u32>> {
        Places() = default;
        explicit Places(Pair<u32, u32> one) { push_back(one); }
        mutable u32 known_size = 0, known_unit = 0, known_at = 0;
    };
    UnorderedMap<const void*, Places> tu_view_decls_;
    UnorderedMap<const void*, Places> tu_view_enums_;
#else
    UnorderedMap<const void*, Vec<Pair<u32, u32>>> tu_view_decls_;
    UnorderedMap<const void*, Vec<Pair<u32, u32>>> tu_view_enums_;
#endif
    u32 read_of_line(u32 line) const;
#if FTLC_CUDA
    mutable u32 read_from_ = 0, read_lines_ = 0, read_known_ = 0;
    mutable Vec<Vec<u64>> read_bits_;
#endif
    bool reads_have(const Vec<u32>& reads, u32 read) const;
#if !FTLC_CUDA
    bool unseen_exact(const void* p) const;
    bool view_hides(const void* p, bool enums = false, bool exact = false) const;
    bool fn_hidden(Func* f) { return f->view_kept && fn_view_hides(f); }
#endif
#if FTLC_CUDA
    u32 reading_unit() const;
    u32 unit_of(usize pos) const;
    bool places_seen(const Places& at, u32 unit) const;
    int nearer_version(const Func* x, const Func* y) const;
    bool unseen_here(const Places& at, bool instantiation = true) const;
    bool view_hides(const void* p, bool enums = false, bool instantiation = true) const;
    struct NameKey {
        u32 sym, ns;
        const void* p;
        i64 value;
        bool operator==(const NameKey&) const = default;
    };
    struct NameKeyHash {
        usize operator()(const NameKey& k) const {
            const u64 name = (u64{k.sym} << 32 | k.ns) ^ uptr(k.p);
            return name * 0x9E3779B97F4A7C15ULL ^ u64(k.value) * 0xBF58476D1CE4E5B9ULL;
        }
    };
    UnorderedMap<NameKey, Places, NameKeyHash> name_places_;
    bool many_places(u32 sym) const { return sym < fn_places_.size() && fn_places_[sym].unit == ~0u; }
    void note_name(u32 sym, u32 ns, const void* p, i64 value, SrcLoc loc);
    bool in_place_of_earlier(u32 sym, const Entry& e) const;
    bool entry_hidden(u32 sym, const Entry& e) const;
    const Entry* entry_of_scope(u32 sym, u32 ns, const Entry* found) const;
    const Entry* other_files_class_template(const TemplateDef* td, const Entry* e) const;
    TemplateDef* earlier_file_class_template(const TemplateDef* td, bool fwd, bool& versions);
    bool ends_unit(usize k) const;
    bool same_file_template(usize then, usize here, u32 name);
    bool specialization_differs(usize then, usize here, usize at, u32 name);
    bool uses_file_variable(usize from, usize end) const;
    UnorderedMap<const TemplateDef*, Vec<Pair<String, Type*>>> other_specs_;
    void forget_instances();
    void use_partial(TemplateDef* primary, TemplateDef* ps);
    enum class Reach : u8 { Text, Instantiation, All };
    mutable Reach view_reach_ = Reach::Text;
    template <class Decl> bool fn_hidden(const Decl* f, bool instantiation = true) const {
        if constexpr (requires { f->replaced_in; })
            if (f->replaced_in == tu_count_ + 1 && instantiation) return true;
        return f->view_kept && view_hides(f, false, instantiation);
    }
    bool partial_hidden(const TemplateDef* ps) const {
        return fn_hidden(ps)
            || (in_runtime() && ps->view_kept && !places_seen(tu_view_decls_.find(ps)->second, u32(tu_count_)));
    }
    template <class Decl> int version_seen(const Decl* f, u32 unit) const {
        auto it = tu_view_decls_.find(f);
        if (it == tu_view_decls_.end()) return 1;
        if constexpr (requires { f->file_own; })
            if (f->file_own && std::ranges::contains(it->second, unit, &Pair<u32, u32>::first)) return 2;
        return places_seen(it->second, unit);
#else
    bool template_hidden(TemplateDef* td) const {
        if (!view_filter_ || !tu_main_lines_ || program_end_ || td->runtime || td->owner || td->is_class || td->pos >= tu_start_
            || in_runtime() || (pattern_lambda_ && pattern_lambda_->tmpl == td)
            || (td->is_ctor && !td->guide_ret))
            return false;
        if (td->view_unit != tu_count_ + 1) {
            auto sees = [&](const TemplateDef* t) {
                return unit_sees(t->pos) || any_of(t->also_at, [&](u32 at) { return unit_sees(at); });
            };
            td->view_unit = tu_count_ + 1;
            td->view_ok = sees(td) || (td->def && sees(td->def));
        }
        return !td->view_ok && unit_sees(pos_);
#endif
    }
#if FTLC_CUDA
#else
    bool fn_name_hidden(u32 sym, const Entry& x) const;
    bool fn_view_hides(Func* f);
#endif
    UnorderedMap<const Func*, Vec<Pair<u32, u32>>> c_fn_views_;
    Vec<usize> tu_starts_;
    bool adl_unit_hides(const Func* f, const Vec<Type*>& classes) const;
    static const void* ns_view_key(u64 id) { return reinterpret_cast<const void*>(uptr(id) * 2 + 1); }
#if !FTLC_CUDA
    static bool class_template_entry(const Entry& e) {
        return e.kind == EntryKind::Template && static_cast<const TemplateDef*>(e.p)->is_class;
    }
#endif
#if !FTLC_CUDA
    const Entry* earlier_class_template(u32 name, const TemplateDef* td, const Entry* found, bool fwd = false);
    mutable Vec<u32> ns_view_seen_;
#endif
#if FTLC_CUDA
    mutable Vec<u32> ns_view_seen_;
#endif
    mutable UnorderedMap<u32, usize> read_line_at_;
    mutable usize read_line_unit_ = SIZE_MAX;
    mutable bool view_late_ = false;
    bool read_reached(u32 read, bool exact) const;
    Vec<bool> ns_dup_syms_;
    bool ns_view_hides(u64 id) const;
    bool anon_ns_unseen(u32 id) const;
    bool anon_ns_hides(u32 id) const {
        return id && nss_[id].header && nss_[id].sym == 0 && !foreign_pos() && !class_inst_depth_ && !(fn_ && fn_->inst_depth)
            && !in_runtime() && anon_ns_unseen(id);
    }
    void unit_usings_end();
#if FTLC_CUDA
    void unit_usings_begin();
#endif
    void unit_header_statics();
    [[gnu::noinline]] Var* header_static_use(Var* v, SrcLoc loc);
    bool header_static_again(const Entry* e, SrcLoc loc) const;
    bool header_static_unseen(const Entry* e) const;
    Var* header_static_pick(Var* v) const;
    bool has_coro_ = false;
    bool has_op_co_await_ = false;
    u32 sym_co_await_ = 0, sym_co_yield_ = 0, sym_co_return_ = 0, sym_co_await_kw_ = 0;
    bool coroutine_body(usize* resume);
    usize lambda_brace_at(usize k);
    Expr* co_await_expr(SrcLoc loc, bool yield = false);
    Expr* co_return_expr(SrcLoc loc);
    u32 sym_co_ret_kw_ = 0, sym_co_ret_val_ = 0, sym_co_yield_kw_ = 0;
    Expr* co_ret_val_ = nullptr;
    Var* exc_active_ = nullptr;
    Var* exc_parked_ = nullptr;
    Var* exc_hobj_ = nullptr;
    Var* exc_htype_ = nullptr;
    Var* exc_obj_ = nullptr;
    Var* exc_type_ = nullptr;
    Func* throw_point_ = nullptr;
    Func* exc_isa_ = nullptr;
    Func* exc_end_ = nullptr;
    Func* exc_free_ = nullptr;
    Vec<Type*> exc_types_;
    UnorderedMap<String, int> exc_type_ids_;
    Vec<int> caught_types_;
#if FTLC_CUDA
    struct OpenTry {
        usize live, temps, outer_boundary;
    };
    Vec<OpenTry> open_tries_;
    usize tries_opened_after(usize index, usize OpenTry::* count = &OpenTry::live) const {
        return usize(std::ranges::count_if(open_tries_, [&](const OpenTry& t) { return t.*count > index; }));
    }
    template <class Make>
    Stmt* outside_tries(usize n, Make&& make) {
        Override boundary(exc_boundary_, n ? open_tries_[open_tries_.size() - n].outer_boundary : exc_boundary_);
        Stmt* s = make();
        s->tries_left = u16(n);
        return s;
    }
#endif
    Func* try_fn_ = nullptr;
    bool new_may_throw() const { return try_fn_ && try_fn_ == fn_; }
    void init_exceptions();
    int exc_type_id(Type* t);
    bool class_ptr_catch(Type* thrown, Type* caught);
    bool catchable_base(Type* base, Type* derived);
    Expr* exc_cleanup() { return exc_destroys(exc_boundary_); }
    Expr* exc_destroys(usize from, usize to = SIZE_MAX, usize* pieces = nullptr);
    Expr* arm_cleanup(Expr* cleanup, usize mark, Expr* slot = nullptr);
    Expr* exc_alloc(Var* p, Type* t, SrcLoc loc);
    Expr* exc_count(Var* o, i64 by, SrcLoc loc);
    Expr* throw_handled(SrcLoc loc);
    Expr* exc_pin(Expr* obj, SrcLoc loc);
    Expr* exc_unref(Expr* obj, Expr* ty, SrcLoc loc);
    Expr* throw_expr(SrcLoc loc);
    struct TryParts {
        Stmt* body;
        Function<Stmt*()> handler;
    };
    Stmt* try_stmt(SrcLoc loc, Vec<Stmt*>* prefix = nullptr, bool rethrow = false, const TryParts* made = nullptr);
    struct AsmOperand {
        String con;
        Expr* e;
        String name;
    };
    Stmt* a64_system_asm(StringView t, const Vec<AsmOperand>& outs, const Vec<AsmOperand>& ins, SrcLoc loc);
    Stmt* asm_bit_idiom(const String& t, const Vec<AsmOperand>& outs, const Vec<AsmOperand>& ins,
                        const Vec<String>& clobbers, SrcLoc loc);
    struct AsmFile {
        SrcLoc loc;
        Func* host = nullptr;
        usize code = 0;
        Vec<AsmSymRef> ext;
        Vec<u32> lines;
        bool indirect = false;
        bool own_labels = false;
        UnorderedMap<String, Pair<Var*, usize>> data;
        struct DataRef {
            Var* in;
            usize at;
            String sym, minus;
            i64 addend;
            int width;
            u32 line;
        };
        Vec<DataRef> data_refs;
    };
    Vec<AsmFile> asm_files_;
    UnorderedMap<u32, Pair<usize, usize>> asm_funcs_;
    void resolve_asm_symbols(AsmFile& af);
    Vec<Func*> asm_calls_out_;
    bool asm_code_addrs_ = false;
    Vec<Var*> asm_end_labels_;
    UnorderedSet<u32> asm_weak_;
    UnorderedSet<const Var*> asm_weak_vars_;
    UnorderedSet<const Var*> asm_blobs_;
    void retype_asm_data(Var* g, Type* ty) {
        bool open = ty->kind == TypeKind::Array && ty->size == 0 && ty->base->size > 0;
        if ((ty->size == 0 && !open) || !asm_blobs_.erase(g)) return;
        g->align = u16(max<u32>(g->align, g->ty->base->align));
        g->ty = !open ? ty : Types::array(ty->base, i64(g->data().size() + ty->base->size - 1) / i64(ty->base->size));
        g->data().resize(max<usize>(g->data().size(), ty->size));
    }
#if FTLC_CUDA
#include "cuda/front/parser_members.h"
    void define_asm_functions(usize from = 0);
#else
    void define_asm_functions();
#endif
    u32 asm_label(u32 sym, SrcLoc loc) const {
        auto it = lx_.asm_labels.find(u64{sym} << 32 | loc.line);
        return it == lx_.asm_labels.end() || depth() != 0 || in_runtime() ? 0 : it->second;
    }
    const Entry* asm_label_target(u32 sym, SrcLoc loc) const {
        u32 label = lx_.asm_labels.empty() ? 0 : asm_label(sym, loc);
        const Entry* e = label ? lookup_in(0, label, false) : nullptr;
        return e && e->kind == EntryKind::Var && e->depth == 0 ? e : nullptr;
    }
    UnorderedMap<u32, Func*> asm_symbol_funcs_;
    Vec<Pair<Func*, Func*>> asm_same_func_;
#if FTLC_CUDA
    Vec<Pair<Func*, Func*>> c_retyped_;
#endif
    bool cand_filters_ = false, fn_views_ = false;
    void note_fn_view(Func* f, u32 sym, SrcLoc loc, bool first = false);
#if FTLC_CUDA
#endif
    struct FnPlace {
#if FTLC_CUDA
        u32 unit = 0, read = 0, pending = 0, templates = 0;
    };
#else
        u32 unit = 0, read = 0, pending = 0;
    };
#endif
    Vec<FnPlace> fn_places_;
    Vec<Pair<Func*, u32>> fn_pending_;
#if FTLC_CUDA
    Vec<Pair<TemplateDef*, u32>> tmpl_pending_;
    void note_template_view(TemplateDef* td, SrcLoc loc, bool first);
    void note_partial_view(TemplateDef* ps, usize at);
#endif
    void note_fn_place(u32 sym, SrcLoc loc);
    UnorderedMap<u32, u32> extern_c_vars_;
    Func* same_entity(Func* f) const {
        for (auto [g, first] : asm_same_func_)
            if (g == f) return first;
        return f;
    }
    Stmt* asm_defined_body(Func* f, usize code);
    Stmt* naked_body(Func* f);
#if FTLC_CUDA
    Func* c_function(u32 name);
#endif
    Stmt* asm_stmt(SrcLoc loc);
    Stmt* asm_impossible_stmt(SrcLoc loc);
    Stmt* not_constant(Stmt* s, SrcLoc loc);
    void asm_directives(String& text, SrcLoc loc);
    Stmt* asm_blob(
        const String& tmpl, Vec<AsmOperand>& outs, Vec<AsmOperand>& ins, const Vec<String>& clobbers,
        const Vec<u32>& labels, SrcLoc loc
    );
    Vec<Stmt*> fn_try_prefix_;
    void finish_exceptions();
    String exc_type_name(Type* t);
    Expr* throw_to_terminate(Expr* e, SrcLoc loc);
    void exc_current_body();
    UnorderedMap<StructDef*, GenericLambda*> generic_lambdas_;
    const GenericLambda* coro_self_copy_ = nullptr;
    usize lambda_auto_index_ = 0;
#if FTLC_CUDA
    Expr* capture_init(Expr* m, Expr* src, bool by_ref, SrcLoc loc, CopyPart part = {});
#else
    Expr* capture_init(Expr* m, Expr* src, bool by_ref, SrcLoc loc);
#endif
    void lambda_trailing_ret(Type* fty, u8* cv, ListRef<Var*> params);
    usize constrained_auto_at(usize k) const;
    void close_closure(LambdaCtx* L);
    const Field& closure_field(LambdaCtx* L, u32 name, Type* ft, bool is_const, bool vol);
    void lambda_param_scope(Type* fty, ListRef<Var*> params);
    void lambda_specifiers(bool* nx, bool* mut, u8* flags, bool* strict, Type* fty, ListRef<Var*> params);
    Expr* generic_lambda(LambdaCtx* L, Vec<Pair<u32, Var*>>& init_vars, SrcLoc loc, TemplateDef* td = nullptr);
    usize lambda_auto_params(usize open, Vec<usize>& autos);
    Func* instantiate_generic_lambda(
        Type* cls, Vec<Expr*>& args, SrcLoc loc, const Vec<TArg>* given = nullptr, Expr* obj = nullptr,
        const Vec<Type*>* exact = nullptr
    );
    UnorderedMap<Func*, Type*> lambda_refs_;
    TemplateDef* lambda_sig_of(GenericLambda* g);
    Type* lambda_sig_type(GenericLambda* g, TemplateDef* sig, Vec<Var*>& params);
    void bind_lambda_outer(GenericLambda* g, const ThinVec<PlainPair<u32, TArg>>& tb);
    TemplateDef* lambda_constraints(GenericLambda* g, usize req_at);
    void lambda_body(
        GenericLambda* g, Type* cls, Func* f, Vec<Var*>& params, u32 self_name, Type* self_ty, ThinVec<PlainPair<u32, TArg>>& tb,
        SrcLoc loc, Type* self_cls, u8 self_from
    );
    void skip_parens();
    void skip_var_init();
    bool var_template_body(TemplateDef* td, usize eq);
    u32 operator_name_at(usize k);
    Expr* use_var(Var* v, SrcLoc loc);
    Func* tls_lazy_ = nullptr;
    Var* tls_flag_ = nullptr;
    Func* tls_lazy_func(SrcLoc loc);
    Expr* captured_ref(Var* v, usize level, SrcLoc loc);
    bool can_capture(Var* v, usize level) const;
    bool captures_bitfield(Var* v);
    Expr* lambda(SrcLoc loc);
    Expr* lambda_expr(SrcLoc loc);
    struct DefaultLambda {
        const void* owner;
        usize pos, end;
        Type* cls;
    };
    Vec<DefaultLambda> default_lambdas_;
    void deduce_return(Expr* e, bool parens = false, Var* id_var = nullptr);
    struct FpInfo {
        Func* fn;
        Type* fty;
        usize built_fns, built_cls;
        usize built_wide = 0;
        UnorderedMap<Func*, Func*> thunks;
        String sk{}, c_key{};
        Vec<Func*> open_fns{};
        usize open_scanned = 0, open_epoch = 0;
        bool wrapper;
        bool noproto = false;
        bool built_raw = false;
        bool user_call = false;
        u8 null_arm_mode = 0;
    };
    struct FpCand {
        Func* f;
        Type* ty;
        Type* vt;
    };
    Vec<FpCand> fp_cands_;
    usize fp_cands_epoch_ = 0;
    UnorderedMap<Func*, i64> func_ids_;
#if !FTLC_CUDA
    Vec<Func*> func_by_id_;
#endif
#if FTLC_CUDA
    UnorderedMap<Func*, i64> unevaluated_func_ids_;
    Vec<Func*> func_by_id_;
#endif
    static constexpr i64 first_func_id = 16;
    Func* func_of_id(i64 id) const {
        u64 k = u64(id - first_func_id);
#if FTLC_CUDA
        if (k < func_by_id_.size()) return func_by_id_[k];
        auto it = func_of_number_.empty() ? func_of_number_.end() : func_of_number_.find(id);
        return it == func_of_number_.end() ? nullptr : it->second;
#else
        return k < func_by_id_.size() ? func_by_id_[k] : nullptr;
#endif
    }
    usize fid_unit_start_ = 0;
    UnorderedMap<String, Vec<Func*>> addr_taken_;
    StringSet fp_open_;
    StringSet fp_raw_;
    bool new_code_ = false;
    UnorderedMap<String, Func*> foreign_calls_;
    bool fp_to_data_ = false;
    StringSet fp_vals_to_data_;
    UnorderedMap<String, StringSet> fp_cast_from_;
    UnorderedMap<Func*, StringSet> fp_cast_fns_;
    struct MfpBase {
        String base_sig;
        Type* derived;
        Type* base;
    };
    UnorderedMap<String, Vec<MfpBase>> mfp_bases_;
    OrderedMap<String, FpInfo> fp_dispatchers_;
    UnorderedMap<String, Type*> fn_wrappers_, undefined_wrappers_;
    UnorderedSet<StructDef*> fn_wrapper_types_;
    UnorderedSet<StructDef*> move_only_wrappers_;
    bool wrapper_accepts(Type* w, Type* arg);
    bool generic_closure_converts(Type* cls, Type* fty);
    void check_wrapper_target(Type* wt, Expr* c, SrcLoc loc);
    UnorderedMap<StructDef*, i64> callable_ids_;
    Vec<Type*> callables_;
    usize built_callables_ = 0;
    Func* callable_mgr_ = nullptr;
    bool copyable_class(Type* t);
    bool inline_callable(Type* cls) {
        auto [it, fresh] = inline_callables_.try_emplace(cls->sd, false);
        return fresh ? it->second = inline_callable_now(cls) : it->second;
    }
    bool inline_callable_now(Type* cls);
    UnorderedMap<StructDef*, bool> inline_callables_;
    Expr* alloc_zeroed(Var* p, Type* t, SrcLoc loc);
    Expr* heap_copy(Type* cls, Expr* src, SrcLoc loc);
    bool build_callable_manager();
    UnorderedMap<String, Vec<Type*>> wrapper_users_;
    Type* visible_func_type(Func* f);
    Type* wide_func_type(const Func* f, Type* t) const;
    Type* decayed_type(const Expr* e);
    bool func_has_type(Func* f, Type* fty);
    String sig_key(Type* fty);
    String wrap_key(Type* fty);
    i64 func_id(Func* f, Type* sig);
    Expr* func_address(Func* f, SrcLoc loc);
    Func* nttp_default_func(Expr* e);
    Expr* nttp_default_overload(Expr* e, TemplateDef* td, const Vec<TArg>& given, usize i);
    Func* overload_for(Func* head, Type* fty);
    Expr* bind_fn_ref(Expr* e, Type* to);
    Func* fn_ref_conversion(Type* ct, Type* fty);
    UnorderedMap<Func*, Vec<TemplateDef*>> template_refs_;
    UnorderedMap<Func*, Vec<TArg>> template_ref_args_;
    UnorderedMap<const Expr*, Vec<Func*>> overload_refs_;
    UnorderedMap<const Expr*, Vec<TemplateDef*>> mixed_refs_;
    UnorderedMap<const Expr*, Vec<TArg>> partial_refs_;
    Func* specialization_of_type(const Vec<TemplateDef*>& tds, Type* fty, SrcLoc loc, const Vec<TArg>* given = nullptr);
    bool better_specialization(Func* x, Func* y);
    Func* target_overload(const Expr* e, Type* fty);
    Expr* template_ref(Vec<TemplateDef*> tds, SrcLoc loc);
    Func* template_ref_for(Func* ph, Type* fty, SrcLoc loc, bool must = true);
    Func* dispatcher_for(Type* fty, bool wrapper, bool noproto = false);
    Expr* call_dispatcher(Func* d, Expr* fp, Vec<Expr*> a, SrcLoc loc);
    Expr* call_through_pointer(Expr* fp, Type* fty, Vec<Expr*>& args, SrcLoc loc);
    Type* function_wrapper(Type* fty, bool move_only = false);
    Type* undefined_function_wrapper(Type* arg, StringView name);
    bool is_function_wrapper(Type* t) const { return t->is_struct() && t->sd->fn_wrapper; }
    static bool scalar_or_ref_to_scalar(const Type* t) {
        return t->is_scalar() || (t->kind == TypeKind::Ref && t->base->is_scalar());
    }
    static bool is_cmath_name(StringView n);
    static bool is_function_wrapper_name(StringView n) {
        return n == "function" || n == "move_only_function" || n == "copyable_function";
    }
    static bool is_int128_name(StringView n) { return n == "__int128" || n == "__int128_t" || n == "__uint128_t"; }
    Expr* assign_function(Expr* obj, Expr* c, SrcLoc loc, Expr* made = nullptr);
    Expr* init_function(Expr* obj, Expr* c, SrcLoc loc, Expr* made = nullptr);
    Expr* wrapper_copy_source(Type* cls, Expr* c, SrcLoc loc);
    Expr* call_function(Expr* w, Vec<Expr*>& args, SrcLoc loc);
    bool build_fn_dispatchers();
    struct LiveObj {
        Var* v;
        u32 depth;
        bool exc_only = false;
        bool cleanup = false;
        bool fwd = false;
        Var* count = nullptr;
        u32 release = 0;
        bool sub = false;
        Var* vb_cond = nullptr;
        Var* unless = nullptr;
        Var* after_temp = nullptr;
    };
    struct NewRelease {
        Type* t;
        Var* p;
        Func* del;
        Vec<Var*> args;
        const char* op;
        Var* raw = nullptr;
        Var* cnt = nullptr;
        SrcLoc loc;
        u32 elem = 0, header = 0;
        bool global;
        bool nothrow = false;
        Expr* rel = nullptr;
    };
    Vec<NewRelease> new_releases_;
    Expr* new_release(const NewRelease& r);
    void push_release(NewRelease r) {
        new_releases_.push_back(std::move(r));
        live_.push_back({new_releases_.back().p, depth(), true});
        live_.back().release = u32(new_releases_.size());
    }
    struct GotoSite {
        Func* fn;
        u32 label;
        Stmt* block;
        Vec<LiveObj> live;
        Vec<Var*> vars;
#if FTLC_CUDA
        Vec<OpenTry> tries;
        usize exc_boundary;
#endif
    };
    UnorderedMap<Func*, UnorderedMap<u32, Vec<GotoSite>>> pending_gotos_;
    UnorderedMap<Func*, UnorderedMap<u32, Vec<LiveObj>>> label_live_;
    Vec<u32> body_labels_;
    Vec<Pair<u32, SrcLoc>> body_label_uses_;
    UnorderedMap<Func*, UnorderedMap<u32, Vec<Var*>>> label_vars_;
    void forget_labels(Func* f) {
        pending_gotos_.erase(f), label_live_.erase(f), label_vars_.erase(f);
    }
    UnorderedMap<Var*, bool> bypass_scan_;
    void goto_destroys(GotoSite& g, const Vec<LiveObj>& at_label, ListRef<Var*> label_vars);
    Vec<Var*> scope_vars(usize from = 0);
    bool bypass_ill_formed(Var* v, bool dtor);
    void track_constructed(Expr*& seq, Expr* obj, Type* t, SrcLoc loc, bool sub = false);
    Vec<usize> elem_temp_starts(const Vec<Expr*>& args);
    void first_temp(Expr* e, const UnorderedMap<Var*, usize>& at, usize& m);
    Expr* build_before_later_temps(usize later, Vec<usize>& starts, const Function<Expr*()>& build);
    void calls_in(Expr* e, Vec<Expr*>& out);
    void add_elem_cleanup(Expr* calls_of, usize mark, Expr* elem = nullptr);
    usize ctor_live_mark_ = SIZE_MAX;
    Vec<LiveObj> live_;
    UnorderedMap<const Var*, Pair<Func*, Expr*>> exc_dtor_memo_;
    Expr* exc_destroy_of(const LiveObj& o) {
        if (o.cleanup || soft_depth || sfinae_ || in_pattern_ || unevaluated()) return destroy_live(o)->expr;
        if (auto it = exc_dtor_memo_.find(o.v); it != exc_dtor_memo_.end() && it->second.first == fn_)
            return it->second.second;
        Expr* d = destroy_live(o)->expr;
        exc_dtor_memo_[o.v] = {fn_, d};
        return d;
    }
    Vec<Var*> temps_;
    Var* last_il_array_ = nullptr;
    Vec<Pair<Var*, Var*>> il_nested_;
    Vec<Expr*> ref_bound_;
    Vec<Pair<Var*, Expr*>> ref_bound_prv_;
    void note_ref_bound(Expr* obj, Expr* t);
    void note_list_backing(Type* t, SrcLoc loc);
    Vec<Var*> with_nested_lists(Vec<Var*> arrays);
    void extend_il_arrays(Vec<Var*> arrays, usize tmark);
    void extend_prvalue_refs(Expr* x, usize from, usize tmark);
    struct ExcCall {
        Expr* call;
        Func* fn;
        usize temps;
        Expr* inner = nullptr;
        usize outer = 0;
        Expr* slot = nullptr;
    };
    Vec<ExcCall> exc_calls_;
    usize fn_exc_from(usize none) const { return fn_ && fn_->exc_first ? fn_->exc_first - 1 : none; }
    void note_exc_first() { u32 at = u32(exc_calls_.size()) + 1, &f = fn_->exc_first; if (!f || f > at) f = at; }
    struct IlElem {
        Var* arr;
        Var* temp;
        i64 k;
        usize calls_from = 0, calls_to = SIZE_MAX;
    };
    Vec<IlElem> il_elems_;
    Vec<Var*> il_extended_;
    Expr* temp_destroy(Var* t);
    Expr* if_flag(Var* flag, Expr* d, SrcLoc loc);
    Vec<u32> break_depth_, cont_depth_;
    Var* nrvo_var_ = nullptr;
    Var* nrvo_flag_ = nullptr;
    usize dtor_live_mark_ = SIZE_MAX;
    Func* dtor_fn_ = nullptr;
    Var* self_decl_ = nullptr;
    Func* self_decl_fn_ = nullptr;
    u32 self_decl_depth_ = 0;
    bool nrvo_ok_ = true;
    Vec<Stmt*> nrvo_stmts_;
    Func* global_init_ = nullptr;
    struct LazyStatic {
        Func* fn;
        usize index;
        Var* var;
    };
    Vec<LazyStatic> lazy_statics_;
    struct PrioCode {
        u32 prio;
        usize begin, end;
    };
    Vec<PrioCode> init_prio_code_;
    void push_static_init(Var* g, Expr* c, SrcLoc loc, bool lazy, bool was_referenced);
    static bool implicit_instance(const StructDef* sd) { return sd->tmpl && !sd->spec_of && !sd->ctor_name; }
    StructDef* enum_owner_ = nullptr;
    void declare_this(Type* cls, u8 cv = 0);
    static u8 method_cv(const Func* f) {
        return u8((f->const_method ? Type::cv_const : 0) | (f->vol_method ? Type::cv_volatile : 0));
    }
    bool noexcept_operand(Vec<Var*>* params, ListRef<u32> packs, bool& ne);
    usize nx_late_at_ = 0;
    bool nx_late_always_ = false;
    bool nx_late_methods_ = false;
    struct LateNx {
        Func* f;
        usize at;
        Vec<Var*> params;
        usize methods_at;
        u32 data_at[4];
        bool always;
        bool methods;
    };
    Vec<LateNx> late_nx_;
    bool nx_defer_ok_ = false;
    bool no_rewrite_ = false;
    usize nx_defer_at_ = 0;
    Type* nx_defer_ty_ = nullptr;
    struct NxDefer {
        Func* f;
        Type* cls;
        usize at;
        Vec<Var*> params;
        Vec<u32> packs;
        i8 eager;
    };
    Vec<NxDefer> nx_defer_;
    UnorderedMap<StructDef*, UnorderedMap<u32, Vec<Func*>>> nx_deferred_;
    bool nx_operand_at(Vec<Var*>* params, ListRef<u32> packs, bool& ne);
    u8 nx_names_member(usize at);
    bool nx_names_later_member(const LateNx& l, StructDef* sd, const UnorderedMap<u32, usize>* last);
    void defer_nx(Func* f, Type* cls, usize at, ListRef<Var*> params);
    usize settle_member_nx(Type* ft, Vec<Var*>& params);
    bool eval_nx(NxDefer& d, bool& ne);
    void verify_deferred_nx(Type* st, usize from);
    void resolve_nx(Func* f);
    void settle_nx(Func* f) {
        if (f->nx_defer) [[unlikely]] resolve_nx(f);
    }
    bool last_noexcept_strict_ = false;
    bool last_noexcept_spec_ = false;
    usize last_requires_ = 0;

    enum class ContractKind { Pre = 1, Post, Assert };
    struct FuncContracts {
        usize at;
        bool post, checked;
        Vec<Var*> params;
        ThinVec<PlainPair<u32, TArg>> bindings;
    };
    UnorderedMap<const Func*, FuncContracts> contracts_;
    const FuncContracts* contracts_of(const Func* f) const {
        if (contracts_.empty()) return nullptr;
        auto it = contracts_.find(f);
        return it == contracts_.end() ? nullptr : &it->second;
    }
    bool in_contract() const { return contract_ && pos_ >= contract_->from && pos_ <= contract_->to; }
    static PostExit post_exit_for(Func* f) {
        static const u32 label = interner().intern("__ftl_post");
        return {f, nullptr, label, 0};
    }
    struct ContractBody {
        PostExit exit;
        Vec<Stmt*> list;
        SrcLoc loc;
        PostExit* outer;
    };
    [[gnu::noinline]] ContractBody* contract_body_begin();
    [[gnu::noinline]] Stmt* contract_body_end(ContractBody* cb, Stmt* b);
    [[gnu::noinline]] ContractBody* post_exit_begin(Func* f);
    u8 contracts() const;
    [[gnu::always_inline]] bool contract_token(usize k) const {
        return toks_[k].kind == Tok::Ident && (toks_[k].sym == S_pre || toks_[k].sym == S_post) && toks_[k + 1].kind == Tok::LParen;
    }
    static_assert(S_pre == S_contract_assert + 3);
    bool contract_words_ = false;
    void contract_word(usize i, usize user_start);
    [[gnu::always_inline]] bool contract_at(usize k) const {
        return contract_words_ && contract_token(pos_ + k) && contracts();
    }
    void declarator_contracts(Type* t, const u32* name, bool not_function);
    void member_contracts(Func* f, ListRef<Var*> params);
    void contract_specs();
    Vec<Var*> written_params(ListRef<Var*> params) const;
    bool same_contracts(const FuncContracts& a, const FuncContracts& b) const;
    bool redeclares(const Func* f, SrcLoc at) const;
    void declare_contracts(Func* f, usize at, ListRef<Var*> params, bool redeclared, ThinVec<PlainPair<u32, TArg>> bindings = {});
    void member_template_contracts(Func* f, TemplateDef* td, const ThinVec<PlainPair<u32, TArg>>& def_bindings);
    String contract_text(usize from, usize to) const;
    void check_contract_this(SrcLoc loc) const {
        if (contract_->no_object && in_contract() && fn_ == contract_->fn)
            fatal(loc, "a {} must write 'this->' to name a member", contract_->post ? "destructor's postcondition" : "constructor's precondition");
    }
    void contract_const(Expr* e) const;
    Expr* contract_var(Var* v, SrcLoc loc);
    void contract_result();
    static bool has_exc_check(const Expr* e);
    Stmt* contract_check(ContractKind kind, usize at);
    void contract_checks(ContractKind kind, Vec<Stmt*>& out);
    void return_to_post(Stmt* s, Stmt*& value_stmt);
    static void drop_last_jump(Stmt* s, PostExit& x);
    void contract_exit(PostExit& x, Vec<Stmt*>& list, SrcLoc loc);
    void check_undefined_contracts();
    int ref_qual_at(usize k);
    Vec<Func*> ref_qual_viable(const Vec<Func*>& cands, const Expr* obj, bool* is_rv);
    UnorderedSet<Var*> inline_var_defined_;
    bool init_abandoned_ = false;
    UnorderedSet<Var*> concat_temps_;
    void skip_constraint_name();
    void skip_angles(const TemplateDef* td = nullptr);
#if FTLC_CUDA
#else
    usize angle_end(usize k, bool lambdas = false, bool half_shr = false, int d = 0) const;
#endif
#if FTLC_CUDA
    usize angle_end(usize k, bool braces = false, bool half_shr = false, int d = 0) const;
#endif
    usize past_name_qualifiers(usize m) const;
    usize past_qualifier_ids(usize k) const {
        while (toks_[k].kind == Tok::Ident && toks_[k + 1].kind == Tok::ColonColon) k += 2;
        return k;
    }
    bool elaborated_template_id(usize k) const;
    usize initializer_end(usize k);
    usize template_args_end(usize k);
    void skip_requires_clause();
    usize requires_clause_end(usize at);

    using SavedState = ParseState;
    void note_user_pos();
    SavedState save();
    SavedState enter_template(u32 ns);
    void restore(const SavedState& st);
    void leave_closure_body(const SavedState& st, Vec<LambdaCtx*>& outer) {
        pop_scope();
        lambdas_ = std::move(outer);
        restore(st);
    }

    [[gnu::always_inline]] bool in_runtime() const;
    [[gnu::noinline]] bool in_runtime_slow() const;
    bool runtime_at(usize pos) const { return in_ranges(runtime_ranges_, pos); }
    mutable usize rt_memo_lo_ = 0, rt_memo_len_ = 0;
    mutable bool rt_memo_ = false;
    usize materialize_lazy(usize at);
    Vec<Pair<usize, usize>> runtime_ranges_;
    bool cxx() const { return prog_.cxx; }

    void rename_here(Token t, u32 sym) {
        t.sym = sym;
        rename_tok_ = t;
        rename_pos_ = pos_;
        peek_lim_ = 0;
    }
#if !FTLC_CUDA
    UnorderedMap<u32, String> range_aliases_;
#endif
#if FTLC_CUDA
    UnorderedMap<u32, String> range_aliases_;
    bool std_alias_in(u32 ns, u32 sym) const;
#endif
    bool std_alias(u32 alias, bool block);
#if FTLC_CUDA
    void rename_std_alias(u32 alias, bool scoped);
    struct StdAlias { u32 ns, sym; int unit; };
    Vec<StdAlias> std_aliases_;
#endif
    bool ranges_alias(u32 alias);
    Vec<u32> std_ranges_ns_;
    bool std_child_ns(u32 ns) const;
    u32 ranges_name(usize k, usize* len) const;
    [[gnu::noinline]] void range_using_rename();
    [[gnu::noinline]] bool range_type_renamed() {
        if ((range_usings_.empty() && range_names_.empty()) || rename_pos_ == pos_) return false;
        range_using_rename();
        return rename_pos_ == pos_;
    }
    bool ranges_rename();
    Token gt_tok_{};
    Type* declared_array(Type* base, i64 n);
    Expr* arg_at(const Vec<Expr*>& args, usize i);
    [[gnu::always_inline]] const Token& peek(usize k = 0) const;
    usize peek_limit() const { return min({split_pos_, rename_pos_, toks_.size() - 1}); }
    void check_peek_lim() const;
    [[gnu::noinline]] const Token& peek_slow(usize p) const;
    [[gnu::always_inline]] const Token& next();
    [[gnu::noinline]] const Token& next_slow();
    [[gnu::always_inline]] bool is(Tok k) const { return peek().kind == k; }
    [[gnu::always_inline]] bool accept(Tok k);
    const Token& expect(Tok k);
    const Token& expect_failed(Tok k);
    [[gnu::always_inline]] bool is_ident(u32 sym, usize k = 0) const {
        const Token& t = peek(k);
        return t.kind == Tok::Ident && t.sym == sym;
    }
#if FTLC_CUDA
    bool word_at(usize k, u32 sym) const { return toks_[k].kind == Tok::Ident && toks_[k].sym == sym; }
#endif
    static bool named_cast(u32 sym) {
        return sym == S_static_cast || sym == S_const_cast || sym == S_reinterpret_cast || sym == S_dynamic_cast;
    }
    void using_directive();
    bool starts_with_functional_cast(usize k);
    bool vector_size_marker(usize k) const;
    int member_names_type(usize from, usize colon, u32 m);
    bool base_names_type(Type* cls, u32 name);
    bool list_is_parameter_decls(usize k);
    bool an_arg_is_member_value(usize k);
    bool later_arg_is_value(usize k) const;
    bool later_arg_is_cast(usize k);
    void using_declaration();
    bool using_enumerator(StructDef* cls);
    int qual_chain(usize k, usize* end, int ns = qual_none) const {
        if (peek(k).kind != Tok::ColonColon && peek(k + 1).kind != Tok::ColonColon) return *end = k, ns;
        return qual_chain_slow(k, end, ns);
    }
    int qual_chain_slow(usize k, usize* end, int ns) const;
    int skip_qualifiers(int start = qual_none);
    bool std_name_hidden(const Entry* e) const;
    const Entry* lookup_q(int q, u32 sym) const;
    const Entry* std_entry(u32 sym) const {
        const Entry* e = lookup(sym);
        return e && e->in_std && !e->rt ? e : lookup_q(qual_std, sym);
    }
    u32 ns_effective(u32 n) const;
    u32 adl_ns(u32 n) const {
        while (n && nss_[n].inl && nss_[n].sym) n = nss_[n].parent;
        return n;
    }
    u32 ns_depth(u32 n) const;
    bool using_visible(usize at) const;
    bool encloses(u32 outer, u32 n) const {
        while (n != outer && n) n = nss_[n].parent;
        return n == outer;
    }
#if FTLC_CUDA
    bool any_using_directive() const { return !user_using_pos_.empty() || !block_usings_.empty(); }
    u32 shown_in(u32 n) const;
#endif
    int ns_rank(u32 n) const { return pos_ >= demand_from_ ? ns_rank_late(n) : ns_rank_at<false>(n); }
    [[gnu::noinline]] int ns_rank_late(u32 n) const { return ns_rank_at<true>(n); }
    template <bool Late> int ns_rank_at(u32 n) const {
        u32 m = ns_effective(n);
        int r = 0;
        for (u32 a = cur_ns_;; a = nss_[a].parent, ++r) {
            if (ns_effective(a) == m || a == m) return r;
            if (!a) break;
        }
        auto common = [&](u32 a) {
            int k = 0;
            bool above = false;
            for (u32 c = cur_ns_;; c = nss_[c].parent, ++k) {
                above = above || c == a;
                if (above) {
                    u32 x = n;
                    while (x && x != c) x = nss_[x].parent;
                    if (x == c) return k;
                }
                if (!c) return k;
            }
        };
#if FTLC_CUDA
        if (!in_runtime())
            for (auto& [d, u] : block_usings_)
                if (using_shows(u, n) || usings_reach<Late>(u, n)) return common(cur_ns_);
#endif
        for (u32 a = cur_ns_;; a = nss_[a].parent) {
#if FTLC_CUDA
            if (usings_reach<Late>(a, n)) return common(a);
#else
            for (usize i = 0; i < nss_[a].usings.size(); ++i)
                if (using_visible(nss_[a].using_pos[i]) && using_reaches<Late>(nss_[a].usings[i], n))
                    if (!Late || !demand_hidden(nss_[a].using_pos[i])) return common(a);
#endif
            if (!a) break;
        }
#if !FTLC_CUDA
        if (!in_runtime())
            for (auto& [d, u] : block_usings_)
                if (using_reaches<Late>(u, n)) return common(cur_ns_);
#endif
        return -1;
    }
#if !FTLC_CUDA
    template <bool Late> bool using_reaches(u32 u, u32 n) const {
#endif
#if FTLC_CUDA
    bool using_shows(u32 u, u32 n) const {
        while (n != u && n && nss_[n].inl) n = nss_[n].parent;
        return n == u;
    }
    template <bool Late> bool usings_reach(u32 from, u32 n) const {
        if (nss_[from].usings.empty()) [[likely]]
#else
        auto shows = [&](u32 u) {
            u32 m = n;
            while (m != u && m && nss_[m].inl) m = nss_[m].parent;
            return m == u;
        };
        if (shows(u)) return true;
        if (nss_[u].usings.empty()) [[likely]]
#endif
            return false;
        NsSeen seen;
#if FTLC_CUDA
        seen.visit(from);
        SmallVec<u32, 8> todo{from};
#else
        seen.visit(u);
        SmallVec<u32, 8> todo{u};
#endif
        while (!todo.empty()) {
#if FTLC_CUDA
            const NsInfo& x = nss_[take_back(todo)];
            for (usize i = 0; i < x.usings.size(); ++i) {
                const u32 y = x.usings[i];
                const bool shows = using_shows(y, n);
                if (!shows && (nss_[y].usings.empty() || seen.has(y))) continue;
                if (!using_visible(x.using_pos[i]) || (Late && demand_hidden(x.using_pos[i]))) continue;
                if (shows) return true;
                seen.visit(y);
                todo.push_back(y);
#else
            u32 x = take_back(todo);
            for (usize i = 0; i < nss_[x].usings.size(); ++i) {
                u32 y = nss_[x].usings[i];
                if (!using_visible(nss_[x].using_pos[i]) || (Late && demand_hidden(nss_[x].using_pos[i]))) continue;
                if (shows(y)) return true;
                if (seen.visit(y)) todo.push_back(y);
#endif
            }
        }
        return false;
    }
    struct NsSeen {
        SmallVec<u64, 2> words;
#if FTLC_CUDA
        bool has(u32 ns) const { return ns >> 6 < words.size() && words[ns >> 6] >> (ns & 63) & 1; }
#endif
        bool visit(u32 ns) {
            usize i = ns >> 6;
            if (i >= words.size()) words.resize(i + 1);
            u64 mask = u64{1} << (ns & 63);
            if (words[i] & mask) return false;
            words[i] |= mask;
            return true;
        }
    };
#if FTLC_CUDA
    void function_templates_in(u32 ns, u32 sym, Vec<TemplateDef*>& out) const;
    bool c_library_function(const Entry& e) const;
#endif
    const Entry* lookup_in(u32 ns, u32 sym, bool via_using = true, NsSeen* seen = nullptr) const;
    const Entry* lookup_in_ns(u32 ns, u32 sym, bool via_using, NsSeen* seen) const;
    struct MethodPrefix {
        u32 name = 0, ns = 0;
        bool set = false;
        String text;
    };
    UnorderedMap<const StructDef*, MethodPrefix> method_prefixes_;
    String method_name_scratch_;
    String ns_prefix(u32 n) const;
    void ns_prefix_to(u32 n, String& s) const;
    mutable Vec<String> ns_prefixes_;
    u32 ns_mangle(u32 sym) {
        return cur_ns_ ? interner().intern(ns_prefix(cur_ns_).append(interner().name(sym))) : sym;
    }

    u32 depth() const { return u32(scopes_.size() - 1); }
    void push_scope() { scopes_.emplace_back(); }
    void push_floor_scope() { push_scope(), floor_ = depth(); }
    const Entry* lookup_ns(const Vec<Entry>& st, u32 sym, bool* local = nullptr, const Entry* skip = nullptr) const;
    int lib_rank(u32 sym) const;
    struct BlockTag {
        u32 depth, key;
        Type* outer;
    };
    Vec<BlockTag> block_tags_;
    struct LocalLabel {
        u32 depth, sym, own;
    };
    Vec<LocalLabel> local_labels_;
    u32 label_sym(u32 sym) const;
    void pop_scope();
    Vec<Pair<u32, u32>> lib_usings_;
#if FTLC_CUDA
#endif
    UnorderedSet<u64> ns_lib_funcs_;
    Vec<u8> ns_lib_syms_;
    UnorderedSet<u32> global_lib_usings_;
#if FTLC_CUDA
    Vec<Pair<u32, usize>> global_lib_usings_at_;
    void use_lib_name(u32 sym) { global_lib_usings_.insert(sym), global_lib_usings_at_.push_back({sym, pos_}); }
#else
#endif
    UnorderedMap<u32, u32> ns_used_lib_;
    UnorderedSet<const Func*> used_decl_funcs_;
    struct OverloadIndex {
        struct Row {
            Func* f;
            Type* enums[2];
        };
        Func* tail;
        u32 ns;
        UnorderedSet<u64> seen;
        Vec<Row> rows;
        void add(Func* f, u64 digest);
    };
    UnorderedMap<const Func*, OverloadIndex> overload_index_;
    void index_overloads(Func* head, Func* last);
    UnorderedSet<u64> ns_used_lib_at_;
#if FTLC_CUDA
    Vec<u32> over_lib_;
    void join_lib_templates(u32 sym);
#endif
    bool lib_using(u32 sym) const {
        return any_of(lib_usings_, [&](const auto& u) { return u.second == sym; });
    }
#if FTLC_CUDA
    bool std_visible(u32 sym) const {
        return using_std_ || lib_using(S_std) || lib_using(sym) || global_lib_usings_.contains(sym);
    }
#endif
    static constexpr u32 max_inst_depth = 1024;
    struct ClassInstAt { Type* t; usize at; Func* fn; };
    Vec<ClassInstAt> class_inst_at_;
    Func* trailing_fn_ = nullptr;
    u64 lookup_gen_ = 0;
    Vec<u8> op_sym_;
    void note_overload_decl(u32 sym);
    void note_lookup_change();
    struct NoUserOp {
        u32 sym, ns, floor, flags, vis;
        const Type* ty[2];
        const Type *cls, *body;
        u64 gen;
        bool same(const NoUserOp& o) const;
    };
    UnorderedMap<u64, NoUserOp> no_user_op_;
    UnorderedMap<u64, Pair<NoUserOp, i8>> cmp_memo_;
    Vec<usize> user_using_pos_;
    struct UsingSpan {
        usize from = 0, len = 0, of = 0;
        u32 n = 0;
    };
    mutable UsingSpan using_span_;
    u32 usings_before(usize pos) const;
    UnorderedMap<usize, Pair<u32, u32>> using_views_;
    static constexpr i64 pattern_pack_marker = -7;
    Type* pattern_pack(usize from, usize to);
    UnorderedSet<const StructDef*> deleted_ctor_classes_;
    UnorderedMap<const StructDef*, Vec<Pair<u32, Vec<Func*>>>> using_hidden_;
    UnorderedSet<const Type*> unsigned_enums_;
    UnorderedSet<const StructDef*> deleted_default_ctors_;
    UnorderedMap<const StructDef*, Vec<Func*>> deleted_dflt_;
    UnorderedMap<u32, Vec<Func*>> deleted_fns_;
    Vec<Func*> deleted_sms_;
    UnorderedSet<const Func*> deleted_specs_;
    UnorderedSet<const Func*> kept_specs_;
    UnorderedSet<const Func*> deleted_convs_;
    UnorderedMap<const TemplateDef*, Vec<Pair<String, u32>>> deleted_member_specs_;
    UnorderedMap<const void*, u32> delete_reasons_;
    Vec<Pair<Func*, u8>> deleted_special_reasons_;
    String deleted_special_reason(Type* t, u8 bit);
    u32 delete_reason();
    void note_deleted_template(TemplateDef* td, usize semi);
    void deleted_overload_check(const Vec<Func*>& cands, Func* best, const Vec<Expr*>& args, SrcLoc loc,
                                const char* what, bool obj_first, bool copy_init);
    void deleted_operator_check(u32 sym, const Vec<Expr*>& operands, SrcLoc loc);
    UnorderedSet<const TemplateDef*> friend_tmpls_;
    bool tmpl_friends_ = false;
    bool hidden_friend(Func* m) const;
#if FTLC_CUDA
    bool only_friends(const Entry& e) const;
#endif
    [[noreturn]] void inst_depth_exceeded(const char* what, StringView name);
    static constexpr u32 max_nest_depth = 4096;
    [[noreturn]] void nesting_exceeded();
    Vec<Pair<u32, void*>> member_shadows_;
    u32 decl_seq_ = 0;
    struct DeclRange {
        usize start, end;
        u32 seq;
    };
    Vec<DeclRange> decl_ranges_;
    usize alignas_tok_ = SIZE_MAX;
    mutable usize seq_hit_ = 0;
    usize first_pass_end_ = 0;
    u32 seq_at(usize pos) const {
        if (seq_hit_ && seq_hit_ <= decl_ranges_.size())
            if (const DeclRange& r = decl_ranges_[seq_hit_ - 1]; pos >= r.start && pos < r.end) return r.seq;
        return seq_at_search(pos);
    }
    [[gnu::noinline]] u32 seq_at_search(usize pos) const;
    u32 two_phase_at(const Entry* e, const Vec<Expr*>& args, Func* fs, TemplateDef* ts, usize found, SrcLoc loc);
#if FTLC_CUDA
    bool declared_later(u32 seq) const { return seq > seq_at(pos_) && !stands_for_later_file(seq); }
#endif
    bool late_overload(u32 seq, u32 ns, u32 at, const Vec<Expr*>& args);
#if FTLC_CUDA
    bool constants_in_call() const;
#endif
    void drop_unassociated_friends(Vec<Func*>& cands, const Vec<Expr*>& args);
#if FTLC_CUDA
    bool stands_for_later_file(u32 seq) const { return pos_ < tu_start_ && seq > tu_start_seq_; }
#endif
    bool declared_late(u32 sym, const Entry* e, bool probe = false);
    void check_declared(u32 sym, const Entry* e, SrcLoc loc) {
        if (pos_ < first_pass_end_ && soft_depth <= 0 && !e->depth && !e->rt && !e->member && e->seq) [[unlikely]]
            check_declared_slow(sym, e, loc);
    }
    void check_declared_slow(u32 sym, const Entry* e, SrcLoc loc);
    SrcLoc callee_loc_{};
    Expr* ns_fn_ref_ = nullptr;
    usize ret_at_ = SIZE_MAX;
    u32 anon_decl_name_ = 0;
    u32 anon_union_name(const DeclSpec& ds);
    void bind_anon_union(Var* v, SrcLoc loc);
    void declare(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc);
    bool declare_special(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc);
    bool class_head_name(const Type* t, u32 sym) const;
    bool class_scoped(u32 sym, EntryKind kind, void* p) const;
    void declare_checked(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc);
    [[gnu::noinline]] void type_below_function(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc);
    const Entry* class_before_colons(u32 sym, const Entry* e) const {
        if (!e || (e->kind != EntryKind::Func && e->kind != EntryKind::Var) || toks_[pos_ + 1].kind != Tok::ColonColon
            || tags_.empty() || !cxx()) [[likely]]
            return e;
        return class_before_colons_slow(sym, e);
    }
    [[gnu::noinline]] const Entry* class_before_colons_slow(u32 sym, const Entry* e) const;
    const Entry* lookup(u32 sym) const;
    [[gnu::noinline]] const Entry* lookup_program_name(u32 sym, const Entry* e) const;
    [[gnu::noinline]] const Entry* base_hides_class(u32 sym, const Entry* e) const;
    const Entry* base_class_name(u32 sym) const;
    [[gnu::noinline]] const Entry* wrapper_base_name(u32 sym) const;
    [[gnu::noinline]] const Entry* class_scope_first(u32 sym, const Entry* e) const;
    const Entry* base_member_entry(u32 sym, const void* found) const;
    [[gnu::noinline]] const Entry* base_member_template(u32 sym) const;
    const Entry* injected_entry(const void* p, EntryKind k = EntryKind::Type) const;
    static Type* base_member_type(Type* c, u32 sym, int depth, bool unqual = false);
    using BaseSeen = SmallVec<const StructDef*, 16>;
    static Type* base_member_type(Type* c, u32 sym, int depth, BaseSeen& seen, bool unqual = false);
    static Type* named_base(Type* c, u32 sym);
    static u64 base_name_bits(StructDef* sd);
    static u64 name_bit(u32 sym) { return u64{1} << ((sym * 0x9E3779B97F4A7C15ull) >> 58); }
    static u64 class_name_bit(const StructDef* sd) { return name_bit(sd->tmpl ? sd->tmpl->name : sd->name); }
    static bool unsearched_base(const StructDef* sd, const BaseSpec& b) {
        return b.dependent && !(sd->tmpl && sd->tmpl->runtime);
    }
    static Type* named_base(Type* c, u32 sym, BaseSeen& seen);
    mutable UnorderedMap<const void*, Entry*> injected_;
    const Entry* lookup_scopes(u32 sym) const;
    [[gnu::always_inline]] const Entry* lookup_table(u32 sym) const;
    bool hidden_locally(u32 sym) const;
    mutable bool type_lookup_ = false;
    bool type_lookup_hides(const Entry& e) const {
        return type_lookup_ && (e.kind == EntryKind::Var || e.kind == EntryKind::Func || e.kind == EntryKind::EnumConst);
    }
    [[gnu::noinline]] const Entry* lookup_global(const Vec<Entry>& st, u32 sym) const;
    struct LkMemo {
#if FTLC_CUDA
        u32 sym = 0, ns = UINT32_MAX, floor = 0, flags = 0, epoch = 0, vis = 0;
#else
        u32 ns = UINT32_MAX, floor = 0, flags = 0, epoch = 0, vis = 0;
#endif
        const Entry* e = nullptr;
    };
#if FTLC_CUDA
    static constexpr usize lk_memo_size = 2048;
    mutable Vec<LkMemo> lk_memo_;
#else
    mutable Vec<LkMemo> lk_memo_;
#endif
    void forget_lookup(u32 sym) {
#if FTLC_CUDA
        if (!lk_memo_.empty()) lk_memo_[sym % lk_memo_size].ns = UINT32_MAX;
#else
        if (sym < lk_memo_.size()) lk_memo_[sym].ns = UINT32_MAX;
#endif
        if (sym == tok_lookup_.sym) tok_lookup_.at = SIZE_MAX;
    }
    struct NamedEntry {
        u32 sym;
        EntryKind kind;
        void* p;
        i64 value;
    };
    template <class C, class Of> void declare_all(const C& names, Of of);
    void forget_all_lookups() { ++lk_epoch_, tok_lookup_.at = SIZE_MAX; }
    struct TokLookup {
        usize at = SIZE_MAX;
        u32 sym = 0, floor = 0;
        const Entry* e = nullptr;
    };
    mutable TokLookup tok_lookup_;
    const Entry* lookup_here(u32 sym) const;
    const Entry* lookup_ns_memo(const Vec<Entry>& st, u32 sym) const;
    const Entry* lookup_global_entry(const Vec<Entry>& st) const;
    Type* qualified_class_before(usize k) const;
#if FTLC_CUDA
    bool method_of_qualifier(usize k) const;
#endif
    Type* typedef_named(u32 sym) const;

    Func* rt(StringView name);
    Func* rt(HookId h);
    Func* runtime_func(HookId h) { return hook(h) ? runtime_func(interner().name(hook(h))) : nullptr; }
    Func* runtime_func(StringView name);
    usize lazy_decl_end_ = 0;
    Vec<u8> decl_pending_;
    Vec<u32> decl_at_;
    UnorderedMap<u32, Vec<usize>> decl_more_;
#if FTLC_CUDA
    Vec<u32> group_deferred_;
#endif
    usize decl_open_ = 0;
    bool big_zero_fill_ = false;
    bool pending(u32 sym) const { return sym < decl_pending_.size() && decl_pending_[sym]; }
    bool member_loads_pending(u32 sym) const { return sym < decl_pending_.size() && (decl_pending_[sym] & 9) == 1; }
    void need_decl(u32 sym) const {
        if (sym < decl_pending_.size() && decl_pending_[sym]) const_cast<Parser*>(this)->declare_pending(sym);
    }
    UnorderedMap<usize, usize> table_slot_;
    bool defer_runtime_decl();
    bool defer_runtime_table(u32 name, usize k);
    bool defer_prelude_alias();
#if FTLC_CUDA
    bool defer_prelude_function(bool header = false);
    void leave_out_other_files(Vec<TemplateDef*>& tds);
    void member_templates_named(StructDef* sd, u32 sym, Vec<TemplateDef*>& out);
    void link_functions_by_name();
    void link_statics_by_name();
#else
    bool defer_prelude_function();
#endif
    void defer_decl(u32 name, usize end);
#if FTLC_CUDA
    void drop_group_deferred();
#endif
    void declare_pending(u32 sym, int demand = 1);
    bool lib_prefix_ = false;
    bool demand_reading_ = false;
    void parse_library_at(const Vec<Pair<usize, u32>>& at, bool to_next, bool proper = false);
    u32 declared_operator(usize p) const;
    [[gnu::noinline]] bool demand_hook(HookId h);
    [[gnu::noinline]] bool demand_records(u32 sym);
    bool hook_demanded_[hook_count] = {};
    Vec<Pair<usize, usize>> demand_ranges_;
    usize demand_from_ = SIZE_MAX;
    bool demand_hidden(usize at) const { return pos_ >= demand_from_ && at >= user_start_ && demand_hidden_late(at); }
    [[gnu::noinline]] bool demand_hidden_late(usize at) const { return in_demand_range(pos_) && !in_demand_range(at); }
    bool in_demand_range(usize p) const;

    Expr* mk(ExprKind k, Type* ty, SrcLoc loc);
    Expr* paren_list(Vec<Expr*> args, SrcLoc loc);
    Expr* paren_args(Vec<Expr*> args, SrcLoc loc);
    Expr* select(Type* t, Expr* c, Expr* a, Expr* b, SrcLoc loc);
    struct CondParts {
        Type* t;
        Expr *c, *a, *b;
    };
    Expr* cond_of(CondParts p, SrcLoc loc) { return select(p.t, p.c, p.a, p.b, loc); }
    Expr* when(Expr* c, Expr* then, SrcLoc loc) {
        return select(void_type, c, cast(then, void_type), cast(int_lit(0, int_type, loc), void_type), loc);
    }
    Expr* scalar_zero(Type* t, SrcLoc loc) { return int_lit(0, t->is_enum ? Types::unqual(t) : int_type, loc); }
    Expr* int_lit(i64 v, Type* ty, SrcLoc loc = {});
    static inline Type vph_entry{}, vph_dep_entry{};
    Expr* enum_const_lit(const Entry& e, SrcLoc loc);
    Expr* vph_lit(i64 v, u8 vph, SrcLoc loc);
    static void* vph_entry_p(u8 vph, Type* vty) {
        return vph == 1 ? static_cast<void*>(&vph_entry) : vph == 2 ? static_cast<void*>(&vph_dep_entry) : vty;
    }

    Expr* folded_const(Var* v, SrcLoc loc);
    static Expr* at_operator(Expr* e, ExprKind op, SrcLoc loc);
    static void ub_at_store(Expr* v, SrcLoc loc);
    Expr* un(ExprKind k, Type* ty, Expr* a);
    Expr* bin(ExprKind k, Type* ty, Expr* a, Expr* b);
    Expr* var_node(Var* v, Type* ty, SrcLoc loc);
    Expr* var_ref(Var* v, SrcLoc loc);
    [[gnu::noinline]] Expr* ref_var_use(Var* v, SrcLoc loc) {
        Type* t = cxx() ? Types::qual(v->ty->base, v->ty->pcv | ((v->cv & Var::obj_const) ? Type::cv_const : 0)) : v->ty->base;
        return un(ExprKind::Deref, t, var_node(v, ptr(v->ty->base), loc));
    }
    Expr* overflow_same_type(int op, Expr* x, Expr* y, Type* rt, Expr* r, SrcLoc loc);
    Expr* overflow_i128(int op, Expr* x, Expr* y, Type* rt, Expr* r, SrcLoc loc);
    Expr* overflow_bigint(int op, Expr* x, Expr* y, Type* rt, Expr* r, SrcLoc loc);
    Expr* comma(Expr* a, Expr* b);
    Expr* call(Func* f, Vec<Expr*> args, SrcLoc loc);
    Expr* immediate_construct(Type* cls, Expr* obj, Expr* c, const Vec<Expr*>& args, SrcLoc loc);
    Expr* immediate_call(Expr* e);
    void escalate();
    UnorderedSet<const Func*> escalated_;
    Var* constant_object(Type* t, Vec<u8> img, Vec<Var::Reloc> relocs, SrcLoc loc);
    static bool packs_varargs(const Func* f) {
        return f->ty->variadic && (!f->cls || !f->runtime);
    }
#if FTLC_CUDA
    bool value_in_varargs(const Type* t);
#endif
    Vec<Expr*> pack_varargs(Vec<Expr*> args, usize fixed, SrcLoc loc);
    Expr* rt_call(StringView name, Vec<Expr*> args, SrcLoc loc) { return call(rt(name), std::move(args), loc); }
    Expr* rt_call(HookId h, Vec<Expr*> args, SrcLoc loc) { return call(rt(h), std::move(args), loc); }
    Expr* ref_bind_addr(Expr* e, Type* rt = nullptr);
    Expr* addr_of(Expr* e);
    Expr* partial_address(Expr* e);
    static bool c_const_obj(const Expr* e);
    bool designates_lvalue(Expr* e) const;
    bool is_lvalue_expr(Expr* e) const;
    Expr* lvalue_first(Expr*& l, SrcLoc loc);
    Expr* lvalue_node(Expr* e);
    bool scalar_assign_lvalue(Expr* e) const;
    bool decltype_in_parens() const;
    void mark_addr_taken(Expr* e);
    struct ScopeConstTemps {
        Parser& p;
        Func* fn;
        usize mark;
        bool od;
        explicit ScopeConstTemps(Parser& q) : p(q), fn(q.fn_), mark(q.temps_.size()), od(q.temp_fn_on_demand_) {
            p.temp_fn_on_demand_ = !p.fn_ && p.cxx();
        }
        ~ScopeConstTemps() {
            p.temp_fn_on_demand_ = od;
            if (!fn && p.temps_.size() > mark) p.temps_.resize(mark);
            p.fn_ = fn;
        }
    };
    Func* temp_probe_fn_ = nullptr;
    Expr* guarded_count(Expr* n, i64 esz, SrcLoc loc);
    Expr* str_len_checked(Expr* n, Expr* cur, const char* what, SrcLoc loc);
    Var* new_temp(Type* ty, SrcLoc loc);
    Var* prvalue_temp(Type* ty, SrcLoc loc) { Var* t = new_temp(ty, loc); t->prvalue = true; return t; }

    int narrows(Expr* x, const Type* to);
    void paren_array_elems(Type* ty, Expr* list);
    void ref_array_elems(Type* ty, Expr* init);
    Type* bound_array(Type* at, Expr* init);
    void brace_narrowing(Expr* x, const Type* to);
    __attribute__((noinline)) void brace_narrowing_check(Expr* x, const Type* to);
    static bool bit_field_fits(const Expr* x, const Type* to) {
        while (x->kind == ExprKind::Cast && x->a) x = x->a;
        u32 bits = to->size * 8;
        return x->bit_width && to->is_integer() && to->kind != TypeKind::Bool && x->ty->is_integer()
            && (x->ty->is_unsigned() || !to->is_unsigned())
            && (x->bit_width < bits || (x->bit_width == bits && x->ty->is_unsigned() == to->is_unsigned()));
    }
    Expr* decay(Expr* e) {
        bool slow = e->kind == ExprKind::FuncRef || e->ty->kind == TypeKind::Array || e->ty->kind == TypeKind::Func;
        return slow ? decay_slow(e) : e;
    }
    Expr* decay_slow(Expr* e);
    static bool same_type(Type* a, Type* b);
    static bool same_visible_params(const Func* f, Type* fty);
    bool iter_member(const Func* f);
    Expr* this_base_obj(Type* base, SrcLoc loc);
    bool default_body_at() const { return is(Tok::Assign) && peek(1).kind == Tok::KwDefault; }
    bool distinct_pointees(Type* a, Type* b);
    static bool same_type_cv(Type* a, Type* b) { return a->cv == b->cv && same_type(a, b); }
    static bool same_type_exact(Type* a, Type* b);
    static bool same_or_drops_nx(Type* from, Type* to);
    static bool same_but_pcv(Type* a, Type* b);
    static bool similar_ptr(Type* a, Type* b);
#if FTLC_CUDA
    static bool same_but_cv(Type* a, Type* b);
#endif
    bool x87_ld() const { return x87_long_double; }
#if FTLC_CUDA
    static bool std_hypot3(u32 name) { return chosen_standard() >= 2017 || interner().name(name) != "hypot"; }
#endif
    static Type* c_wchar_type() { return arch_info.wchar_signed ? int_type : uint_type; }
    static bool is_sf(const Type* t) { return t->is_struct() && t->sd && t->sd->name - S___ftl_ld < 4u; }
    static bool is_ld(const Type* t) { return t->is_struct() && t->sd && t->sd->name == S___ftl_ld; }
    static u32 sf_index(const Type* t) { return t->sd->name - S___ftl_ld; }
    static bool same_sf(const Type* a, const Type* b) { return a->is_struct() && b->is_struct() && a->sd == b->sd; }
    bool is_number(Type* t) const { return t->is_arith() || is_i128(t) || is_sf(t); }
    static const SfFormat& sf_format(const Type* t) { return sf_formats[sf_index(t)]; }
    const char* sf_name(const Type* t) const {
        static const char* const names[] = {"long double", "_Float128", "_Float16", "__bf16"};
        static const char* const cxx_names[] = {"long double", "_Float128", "_Float16", "std::bfloat16_t"};
        return (cxx() ? cxx_names : names)[sf_index(t)];
    }
    static const char* sf_prefix(const Type* t) {
        static const char* const prefix[] = {"__ftl_ld_", "__ftl_f128_", "__ftl_f16_", "__ftl_bf16_"};
        return prefix[sf_index(t)];
    }
    static bool is_floatn_sym(u32 s) {
        return s == S__Float16 || s == S__Float32 || s == S__Float64 || s == S__Float128 || s == S__Float32x
            || s == S__Float64x || s == S___float128 || s == S___bf16;
    }
    static bool sf_unordered(const Type* a, const Type* b) {
        return is_sf(a) && is_sf(b) && !same_sf(a, b) && float_rank(a) == float_rank(b);
    }
    Type* sf_type(u32 sym);
    Type* ld_type() { return sf_type(S___ftl_ld); }
    Type* floatn_type(u32 sym);
    Expr* sf_call(const Type* t, StringView op, Vec<Expr*> args, SrcLoc loc);
    Type* sf_types_[4] = {};
    bool sf_used_ = false;
    bool ld_used_ = false;
    Vec<Stmt*> ld_used_ifs_;
    int ld_gate_ = 0;
    int hard_off_gate_ = 0;
    Vec<Func*> ld_gated_;
    bool thr_used_seen_ = false;
    bool hard_off_seen_ = false;
    int thr_gate_ = 0;
    Vec<Stmt*> thr_used_ifs_;
    Vec<Func*> thr_gated_;
    Vec<Expr*> thr_printfs_;
    int thr_known_ = -1;
    Var* wr_seen_ = nullptr;
    Vec<Var*> wr_gate_;
    struct WrIf {
        Stmt* s;
        Var* v;
    };
    Vec<WrIf> wr_ifs_;
    struct WrGated {
        Func* f;
        Var* v;
    };
    Vec<WrGated> wr_gated_;
    bool wr_open(const Var* v) const { return unit_langs_ || v->written || v->addr_taken || v->has_init; }
    void empty_if(Stmt* s);
    void finish_gates();
    Expr* sf_const(Type* t, SfBits b, SrcLoc loc);
    Expr* inf_nan_const(StringView name, Type* t, const Vec<Expr*>& args, SrcLoc loc);
    bool sf_const_bits(Expr* e, SfBits* b);
    static bool is_inf_nan_name(StringView n) {
        if (n.ends_with('l') && !n.ends_with("val")) n.remove_suffix(1);
        else if (n.ends_with('f') && n != "inf") n.remove_suffix(1);
        return n == "inf" || n == "huge_val" || n == "nan" || n == "nans";
    }
    Expr* nan_const(Type* t, bool signaling, u64 payload, SrcLoc loc);
    Type* floatn_suffix(StringView& name);
    Expr* floatn_call(StringView name, SrcLoc loc);
    Expr* sf_math(Type* t, StringView base, const Vec<Expr*>& args, SrcLoc loc);
    static bool fp_class_name(StringView n) { return n.starts_with("is") || n == "signbit" || n == "fpclassify"; }
    Type* sf_math_type(StringView name, const Vec<Expr*>& args);
    Expr* rt_fold(Func* f, Vec<Expr*> args, SrcLoc loc);
    bool rt_const(Expr* e, i64* out);
    bool rt_folding_ = false;
    Expr* to_sf(Expr* e, Type* t);
    Expr* from_sf(Expr* e, Type* to);
    static Expr* sf_excess(const Expr* e);
    Expr* sf_from_f32(Type* t, Expr* x, SrcLoc loc);
    Expr* sf_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* rt128(StringView name, Vec<Expr*> args, SrcLoc loc) { return call_func(rt(name), std::move(args), loc); }
    Type* int128_type(bool uns);
    bool is_i128(Type* t) const { return t->is_struct() && (t->sd->name == S___ftl_u128 || t->sd->name == S___ftl_i128); }
    bool i128_unsigned(Type* t) const { return t->sd->name == S___ftl_u128; }
    Type* bitint_field_type(Type* decl, u32 w);
    Type* bitint_type(u32 n, bool uns);
    bool wide_constant(const Expr* e) { return e->kind == ExprKind::InitList && is_rt_scalar(e->ty); }
    bool is_rt_scalar(Type* t) { return is_i128(t) || is_cplx(t) || is_sf(t); }
    bool value_temp(Type* t) { return t->is_scalar() || is_rt_scalar(t); }
    bool int_unsigned(Type* t) { return is_i128(t) ? i128_unsigned(t) : t->is_unsigned(); }
    static u32 bi_limbs(const Type* t) { return t->size / 8; }
    Expr* bi_ptr(Expr* e) { return cast(addr_of(e->is_lvalue() ? e : materialize(e)), ptr(ulong_type)); }
    Expr* bigint_relit(Expr* e, Type* t, bool negate, SrcLoc loc);
    Expr* bigint_lit(i64 v, bool vsgn, Type* t, SrcLoc loc);
    Expr* limb_list(Vec<u64>& limbs, Type* t, SrcLoc loc);
    Expr* float_with_wide(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    static u32 int_width(const Type* t) { return t->bitw ? t->bitw : t->size * 8; }
    Type* bitint_common(Type* a, Type* b);
    Expr* reinterpret128(Expr* e, Type* t);
    Expr* to_i128(Expr* e, Type* t);
    Expr* wrap128(Expr* e);
    bool magnitude128(Type* t, Vec<u64>& l) const {
        if (i128_unsigned(t) || !(l[1] >> 63)) return false;
        l[0] = 0 - l[0], l[1] = ~l[1] + !l[0];
        return true;
    }
    bool bigint_const_limbs(Expr* e, Type* t, Vec<u64>* out);
    Expr* bigint_fold(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* i128_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* i128_to_scalar(Expr* e, Type* to);

    Type* cplx_type(Type* part);
    static Type* cplx_part(Type* t) { return t->sd->fields[0].ty; }
    Type* cplx_common(Type* a, Type* b);
    Expr* cplx_make(Type* t, Expr* re, Expr* im, SrcLoc loc);
    Expr* cplx_part(Expr* e, u32 i);
    Expr* cplx_unary(const char* op, Expr* a, SrcLoc loc);
    [[gnu::always_inline]] bool is_cplx(Type* t) const { return t->is_struct() && t->sd->name - S___ftl_cplx < 5u; }
    bool is_cplx_f(Type* t) const { return t->is_struct() && t->sd->name == S___ftl_cplxf; }
    Expr* cplx_lit(f64 re, f64 im, Type* t, SrcLoc loc);
    Expr* cplx_const(f64 re, f64 im, bool f, SrcLoc loc);
    bool cplx_const(Expr* e, f64* re, f64* im);
    Expr* to_cplx(Expr* e, Type* t);
    Expr* complex_builtin(StringView m, SrcLoc loc);
    Expr* cplx_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* scalar_prvalue(Expr* e) {
        if (!cxx()) return e;
        ExprKind k = e->kind;
        bool lv = lvalue_like(e)
            || ((k == ExprKind::Assign || k == ExprKind::PreInc || k == ExprKind::Comma || k == ExprKind::Cond)
                && designates_lvalue(e));
        return lv && e->ty->is_scalar() && e->ty->kind != TypeKind::Ref ? un(ExprKind::Cast, Types::unqual(e->ty), e) : e;
    }
    Expr* explicit_cast(Expr* e, Type* to);
    bool static_cast_classes_ok(Expr* v, Type* ty);
    bool mem_ptr_base(Type* base, Type* derived);
    bool aggregate_class(const StructDef* sd);
    Expr* class_ref_conversion(Expr* e, Type* rt, bool derived_only, bool direct = false);
    Func* unambiguous_conversion(Expr* e, Type* to, bool direct);
    Expr* downcast(Expr* v, Type* ty, SrcLoc loc);
    Expr* cast(Expr* e, Type* to, bool expl = false);
    Expr* cast_full(Expr* e, Type* to, bool expl = false);
    Expr* scalar_cast(Expr* e, Type* to);
    static i64 wrap_int(i64 v, Type* t);
    Type* promote(Type* t);
    Type* operand_type(Expr* e);
    static int float_rank(const Type* t) {
        return is_sf(t) ? (is_ld(t) ? 8 : t->sd->name == S___ftl_f128 ? 9 : 1) : !t->is_float() ? 0 : (t->kind == TypeKind::Double ? 5 : 2) + (t->alt == 2 ? 2 : !t->alt);
    }
    Type* arith_conv(Type* a, Type* b);
    Expr* rvalue(Expr* e);
    static bool lvalue_operand(const Expr* e);
    Expr* convert_arg(Expr* e, Type* to);
    Expr* promote_vararg(Expr* e);
    Var* folded_object(Expr* e);
    Expr* materialize(Expr* e);
    Expr* condition(Expr* e);
    Type* cmp_type() { return cxx() ? bool_type : int_type; }

    static const char* op_name(ExprKind op);
    static bool is_class_like(Type* t) { return t->is_class() || t->is_vector(); }
    bool trivial_temp_type(Type* t);
    Expr* elide_into(Expr* dst, Expr* src);
    Expr* construct_element(Type* et, Expr* el, Expr* a, SrcLoc loc);
    Expr* same_class_prvalue(Type* ty, const Vec<Expr*>& args, bool braced);
    Expr* steal_owning(Expr* x, SrcLoc loc);
    bool is_rvalue(Expr* e) const;
    bool scalar_prvalue_to_lref(Type* t, Expr* v);
    bool string_ref_from_value(Type* t, Expr* v);
    UnorderedSet<StructDef*> gnu_vectors_;
    UnorderedSet<const Expr*> vec_masks_;
    bool vec_mask_to(Type* to, const Expr* e) const;
    UnorderedMap<String, Type*> gnu_vector_types_;
    bool is_gnu_vector(Type* t) const { return t->is_struct() && gnu_vectors_.contains(t->sd); }
    static bool is_intrinsic(const Type* t) {
        return t->is_struct() && t->sd && t->sd->fields.size() == 1 && t->sd->fields[0].ty->kind == TypeKind::Array
            && interner().name(t->sd->fields[0].name).starts_with("__ftl_v");
    }
    Type* intrinsic_vector(Type* t, SrcLoc loc) {
        return is_intrinsic(t) ? gnu_vector(t->sd->fields[0].ty->base, t->size, loc) : nullptr;
    }
    bool is_cxx_gvec(Type* t) const;
    bool is_vec(Type* t) const { return is_gnu_vector(t) || is_cxx_gvec(t); }
    u64 vec_isa() const {
        const auto& low = prog_.fn_low_isa;
        if (auto lo = fn_ && !low.empty() ? low.find(fn_) : low.end(); lo != low.end()) return lo->second;
        if (in_runtime()) {
            u64 m = target_isa_bits;
            for (const LexResult::AttrRec& r : lx_.attrs)
                if (r.isa & isa_lowered) m &= r.isa & ~isa_lowered;
            return m;
        }
        auto it = fn_ ? prog_.fn_isa.find(fn_) : prog_.fn_isa.end();
        return target_isa_bits | (it == prog_.fn_isa.end() ? 0 : it->second);
    }
    Type* cxx_gvec(Type* elem, i64 bytes, SrcLoc loc);
    bool vec_shape(Type* t, Type*& elem, i64& n);
    Type* vec_like(Type* v, Type* elem, i64 bytes, SrcLoc loc) {
        return is_gnu_vector(unqual(v)) ? gnu_vector(elem, bytes, loc) : cxx_gvec(elem, bytes, loc);
    }
    Type* gnu_vector(Type* elem, i64 bytes, SrcLoc loc);
    bool vec_differs_in_sign(Type* a, Type* b) const;
    bool is_vector_like(Type* t) const;
    Expr* vec_neon(ExprKind op, Type* vt, Type* rt, Var* a, Var* b, Expr*& seq, SrcLoc loc);
    Expr* neon_shuffle(Var* x, Var* y, const Vec<i64>& idx, i64 lane_bytes, SrcLoc loc);
    Expr* neon_convert(Var* x, Var* out, Type* from, Type* to, SrcLoc loc);
    Expr* neon_part(Var* v, i64 at, SrcLoc loc);
    Expr* vec_shuffle(bool fixed, const Vec<Expr*>& a, SrcLoc loc);
    Expr* vec_convert(Expr* v, Type* to, SrcLoc loc);
    Expr* vec_lanes(Expr* v) { return member(v, 0, v->ty->sd->fields[0].ty); }
    Expr* vec_lane(Var* v, i64 i, SrcLoc loc) { return index(vec_lanes(var_ref(v, loc)), int_lit(i, long_type), loc); }
    Expr* vec_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* vec_sse(ExprKind op, Type* vt, Type* rt, Var* a, Var* b, Expr*& seq, SrcLoc loc);
    Expr* vec_convert_op(Var* x, Var* out, Type* fl, Type* tl, SrcLoc loc);
    Expr* vec_gvop(const Vec<Expr*>& a, SrcLoc loc);
    Expr* vec_shuffle_op(Var* x, Var* y, const Vec<i64>& idx, Type* elem, SrcLoc loc);
    Expr* partial_order_test(Expr* o, bool ge);
    static bool effect_free(const Expr* e);
    Expr* binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    [[gnu::noinline]] Expr* binary_class_operands(ExprKind op, Expr*& l, Expr*& r, SrcLoc loc);
    u32 packed_body_ = 0;
    static constexpr u32 packed_attr = 0x101;
    bool c_constexpr_ = false;
    bool type_name_const_ = false;
    u32 named_type_id_ = 0;
    u32 declarator_id(const u32* slot) {
        if (!is(Tok::Ident)) return 0;
        if (!slot) named_type_id_ = u32(pos_);
        return next().sym;
    }
    bool spec_const_ = false;
    bool spec_const_kw_ = false;
    u8 spec_cv_ = 0;
    void check_alignment(i64 al, SrcLoc loc);
    i64 alignas_operand();
    bool c_header_unseen(const Func* f) const;
    Expr* nothrow_via(Expr* call, Expr* size, SrcLoc loc);
    u8 paren_ptr_cv_ = 0;
    u8 top_cv_ = 0;
    u8 decl_cv_ = 0;
    u8 last_ret_cv_ = 0;
    bool obj_const(const Expr* e) const;
    bool points_to_const(const Expr* p) const;
    usize const_dropped(Func* f, const Vec<Expr*>& args, usize skip);
    int ref_init_kind(Type* rt, Expr* init, bool to_const);
    bool ref_binds_converted(Type* b, Expr* init);
    Expr* bind_reference(Type* rt, Expr* init, bool direct = false);
    void check_ref_init(Type* rt, Expr* init, bool to_const, SrcLoc loc);
    [[noreturn]] void const_drop_error(Func* f, const Vec<Expr*>& args, usize skip, usize n, SrcLoc loc);
    int guide_added_const(const TemplateDef* g, const Vec<Expr*>& args) const;
    bool simple_elem_mismatch(Expr* x, Type* t);
    Func* member_template_for(const Vec<TemplateDef*>& tds, Vec<Expr*>& args, const Vec<TArg>& bound, Expr* obj,
                              SrcLoc loc = {});
    bool deleted_instance(Func* f);
    Expr* call_member_template(const Vec<TemplateDef*>& tds, const Vec<TArg>& bound, Expr* obj, SrcLoc loc);
    Expr* static_member_template_ref(const Vec<TemplateDef*>& tds, const Vec<TArg>& bound, SrcLoc loc);
    bool list_fits_aggregate(Expr* a, Type* b);
    bool c_declares_const(usize k, bool spec_const) const;
    [[gnu::noinline]] bool restrict_param(const Type* pt, u32 name, u32 dflt) const;
    bool static_extent(usize end, u32 name) const;
    bool c_decl_const_ = false;
    static constexpr u32 param_restrict_forms = 1u << 31;
    u32 param_rare_ = 0;
    [[gnu::noinline]] void rare_param(Var* v, const Type* pt, u32 name, u32 dflt);
    struct DeletedCopyMove {
        Func* f = nullptr;
        StructDef::SpecialMembers sm;
    } deleted_cm_;
    UnorderedMap<Type*, Type*> const_ptrs_, pointee_const_ptrs_;
    Type* const_ptr_of(Type* base, bool pointee);
    Type* pointee_const_ptr(Type* base) { return const_ptr_of(base, true); }
    Type* const_ptr(Type* base) { return const_ptr_of(base, false); }
    UnorderedMap<Type*, Type*> atomic_types_, volatile_types_;
    Type* qualified_type(Type* base, bool atomic);
    Type* c_atomic_type(Type* base);
    Expr* atomic_struct_copy(Expr* l, Expr* r);
    bool atomic_copy_off_ = false;
    Type* unqualified_type(Type* t, bool atomic);
    Expr* asm_expr(AsmOp o, i64 width, const Vec<Expr*>& args, SrcLoc loc);
    Expr* atomic_rmw(ExprKind op, Expr* l, Expr* r, bool old, SrcLoc loc);
    Expr* atomic_cas_loop(ExprKind op, Expr* l, Expr* r, bool old, SrcLoc loc);
    UnorderedMap<Var*, Expr*> param_size_effects_;
    UnorderedMap<u32, Type*> runtime_tags_;
    UnorderedMap<Var*, Type*> vla_types_;
    UnorderedMap<Expr*, Type*> vla_exprs_;
    Type* vla_type_of(Expr* e);
#if FTLC_CUDA
    Expr* vla_bound(const Type* t);
    bool shared_by_team(Var* v, usize level) const;
#else
    Type* vla_in_lambda(Type* t, usize level, SrcLoc loc);
#endif
    Expr* ub_index_result_ = nullptr;
    Expr* ub_index_bound_ = nullptr;
    Expr* ub_check_expr(Expr* bad, u32 kind, u32 check, SrcLoc loc, const String& type, Expr* v, bool is_unsigned);
    Expr* fold_max0(Expr* v, SrcLoc loc);
    Expr* ub_index(Expr* base, Expr* idx, SrcLoc loc);
    static bool has_vla(Type* t) { return t->kind == TypeKind::Array && (t->vla() || has_vla(t->base)); }
    Expr* freeze_vla_bounds(Type* ty, SrcLoc loc);
    Expr* size_expr(Type* t);
    static Expr* unchecked(Expr* e);
    Expr* ptr_offset(ExprKind op, Expr* p, Expr* idx);
    Expr* fold(Expr* e);
    bool int_binop(Expr* e, i64* out);
    ConstEval* fold_ev_ = nullptr;
    struct CeHit { Var* v; u32 b, gen; };
    CeHit ce_hits_[64]{};
    void* ce_spare_ = nullptr;
    struct CeMemo {
        Func* f = nullptr;
        i64 args[4] = {};
        i64 value = 0;
        u32 gen = 0;
        u16 depth = 0;
        u8 mode = 0;
    };
    Vec<CeMemo> ce_memo_;
    usize ce_memo_lost_ = 0;
    u32 ce_memo_floor_ = 0;
    [[gnu::noinline]] Expr* assign_value_first(Expr* l, Expr* r);
    Expr* assign(Expr* l, Expr* r, bool user = false);
    Expr* compound_rhs_first(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* compound_assign(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    static bool has_effects(Expr* e);
    static bool is_simple_lvalue(Expr* e);
    static bool index_moves(const Expr* base, const Expr* idx);
    static bool is_pure(Expr* e);
    Expr* bind_once(Expr* e, Expr*& pre, SrcLoc loc);
    Expr* pin_address(Expr*& e, SrcLoc loc);
    Expr* pin_address(Expr*& e, Type* t, SrcLoc loc);
    Expr* incdec(Expr* l, bool inc, bool post, SrcLoc loc);
    Func* lvalue_scalar_conversion(Type* t, bool bool_ok);
    void check_ptr_arith(Type* p, SrcLoc loc);
    Expr* pointer_conversion(Expr* e, SrcLoc loc);
    template <class F> Func* operand_conversion(Expr* x, F accepts) {
        Vec<Func*> fs, hiders;
        conversion_functions(x->ty, fs, hiders);
        if (fs.empty()) return nullptr;
        bool rv = false;
        ref_qual_viable({}, x, &rv);
#if FTLC_CUDA
        bool oc = obj_const(x), ov = obj_vol(x);
        auto method_cv = [](const Func* m) { return u8(m->const_method | m->vol_method << 1); };
#else
        bool oc = obj_const(x);
#endif
        Func* best = nullptr;
        for (Func* m : fs) {
            if (m->is_explicit || !m->ty || !m->ty->base || !accepts(m->ty->base)) continue;
#if FTLC_CUDA
            if ((oc && !m->const_method) || (ov && !m->vol_method && !m->xobj)) continue;
#else
            if (oc && !m->const_method) continue;
#endif
            if (m->ref_qual == 2 ? !rv : m->ref_qual == 1 && rv && !m->const_method) continue;
            if (!best) best = m;
            else if (rv && m->ref_qual && best->ref_qual && (m->ref_qual == 2) != (best->ref_qual == 2))
                best = m->ref_qual == 2 ? m : best;
#if FTLC_CUDA
            else if (method_cv(m) != method_cv(best) && (method_cv(m) & method_cv(best)) == method_cv(m))
#else
            else if (!oc && m->const_method != best->const_method && !m->const_method)
#endif
                best = m;
        }
        return best;
    }
    Expr* deref(Expr* e, SrcLoc loc);
    Expr* pointee_obj(Type* t, Expr* p);
    Expr* index(Expr* base, Expr* idx, SrcLoc loc);
    Expr* member(Expr* base, const Field& f) { return member(base, f, f.offset); }
    Expr* member(Expr* base, const Field& f, u32 off);
    void union_fn_member(const Type* u, const Field& f);
    static Expr* pun(Expr* e);
    Expr* member(Expr* base, u32 offset, Type* ty);

    bool move_if_noexcept(Type* cls) {
        return nothrow_special(cls, 2) || !probe_constructible(cls, {Types::ref(Types::qual(cls, Type::cv_const))});
    }
    Expr* str_lit_expr(Expr* e, i64* len);

    Expr* as_string_operand(
        Expr* e, HookId raw_fn, HookId str_fn, HookId char_fn, HookId cstr_fn, Expr* dst,
        SrcLoc loc, bool copy_init = false
    );
    static bool sv_from_const(Func* m);
    Func* sv_like_conversion(Expr* e, bool member);
    Expr* view_template_arg(Expr* e);
    Expr* direct_string_arg(Type* ty, Expr* e) { return ty->is_string() && e->ty->is_class() ? view_template_arg(e) : e; }
    bool string_like_base(Type* t);
    Expr* string_conversion(Expr* e, bool copy_init, SrcLoc loc, bool member = false);
    Expr* string_arg(Expr* e, bool copy_init, SrcLoc loc);
    Expr* once_lvalue(Expr* l, Expr** pre);
    bool char_list(const Expr* list) const;
    Expr* string_from_list(Expr* list, SrcLoc loc, bool direct = false);
    Var* owned_temp(Type* ty, SrcLoc loc);
    Expr* steal_temp(Expr* l, Expr* r);
    Expr* as_xvalue(Expr* x);
    Expr* as_const_source(Expr* x);
    bool member_moves(const Expr* m) const { return m->ty->is_struct(); }
    Expr* moved_owning(Expr* r);
    Expr* string_assign(Expr* l, Expr* r, bool copy_init = false);
    Expr* string_append(Expr* l, Expr* r, SrcLoc loc);
    Vec<u8> string_funcs_;
    Expr* user_string_operator(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* string_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    Expr* lib_call(HookId h, Vec<Expr*> args, SrcLoc loc);
    Expr* lib_call(StringView fn, Vec<Expr*> args, SrcLoc loc);
    u32 str_off(HookId f) { return layout_off(HookId::str_layout, f); }
    u32 str_flag_off() { return layout_off(HookId::str_inline, HookId::str_inline_len); }
    Expr* str_flag(Expr* s) { return cast(member(s, str_flag_off(), schar_type), long_type); }
    Expr* str_data(Expr* s);
    Expr* str_size(Expr* s);
    Expr* evaluate_first(Expr* arg, Expr** pre, SrcLoc loc);
    Expr* class_array_init(Expr* arr, Expr* init, SrcLoc loc, bool dflt = false);
    bool is_ctor_class_array(Type* t, Expr* init);
    Expr* default_class_array_init(Type* t, SrcLoc loc);
    bool converts_to_vector(Type* cls, Type* vt);
    Expr* vector_conversion(Expr* x, Type* vt);
    Func* conv_op_to(Expr* e, Type* to, bool direct = false);
    bool has_conversion_to(Expr* e, Type* to);
    bool lacks_conversions(Type* cls);
    static bool is_str_view(Type* t) { return t->is_struct() && t->sd->str_view; }
    static bool sv_offset(Type* t, u32* off);
    bool str_piece(Expr* e, Expr** data, Expr** size, Expr** pre, SrcLoc loc);
    Expr* str_view_compare(ExprKind op, Expr* l, Expr* r, SrcLoc loc);
    static bool std_modifier(StringView name);
    [[noreturn]] void const_modifier_error(Type* obj, StringView name, SrcLoc loc);
    [[gnu::noinline]] void check_const_modifier(Expr* obj, StringView name, SrcLoc loc);
    [[gnu::noinline]] bool check_lib_const_call(Func* f, const Expr* x, SrcLoc loc, bool check = true);
    Expr* object_rhs_first(Expr* l, Expr*& r);
    Expr* str_select(Expr* s, Expr* heap, Expr* local);
    Expr* bind_owning(Expr* s, Expr** pre);
    Expr* vector_assign(Expr* l, Expr* r);
    bool owning_may_allocate(const Expr* n) const;
    static Type* owning_element(Type* t);
    Type* owning_common_host(Type* base);
    Expr* owning_data(Expr* obj);
    Expr* owning_size(Expr* obj);
    Expr* owning_index(Expr* base, Expr* idx, SrcLoc loc);
    Expr* owning_observer(Expr* obj, StringView name, Vec<Expr*>& args, SrcLoc loc);
    Type* owning_member_host(Type* base, u32 name);
    void suggest_owning_member(Type* t, StringView name);
    Type* owning_host(Type* base);
    void owning_candidates(Expr* obj, u32 name, Vec<Expr*>& args, Vec<Func*>& cands);
    Func* cached_owning(Type* base, u32 sym, Vec<Expr*>& full, String& key);
    void remember_owning(String key, Func* best, SrcLoc loc, u64 mark);
    u64 owning_mark() const { return u64(u32(diag_errors() + diag_warnings())) << 32 | access_asked_; }
    Func* pick_owning(Expr* obj, u32 sym, Vec<Expr*>& args, SrcLoc loc, u32 shown = 0);
    u32 owning_shown_ = 0;
    Expr* owning_library_member(Expr* v, StringView name, Vec<Expr*>& args, SrcLoc loc);
    void args_in_target_order(Vec<Expr*>& args, Expr** obj, Expr** pre, bool scalar, SrcLoc loc);
    Expr* require_owning_member(Expr* obj, StringView name, Vec<Expr*>& args, SrcLoc loc);
    Expr* owning_member_call(Expr* obj, u32 sym, Vec<Expr*>& args, SrcLoc loc, Func* selected);
    Expr* contig_iter_operator(StringView op, Vec<Expr*>& operands, SrcLoc loc);
    Expr* string_operand(Expr* obj, Expr* arg, SrcLoc loc, StringView op);
    void bind_string_args(Vec<Expr*>& args, Func* selected, SrcLoc loc);
    Expr* string_range_check(Expr* pos, Expr* str, StringView name, SrcLoc loc);
    Expr* assign_owning(Expr* l, Expr* r, bool user);
    Expr* string_method(Expr* obj, StringView name, Vec<Expr*>& args, SrcLoc loc);
    Expr* string_method_on(Expr* s, StringView name, Vec<Expr*>& args, SrcLoc loc);

    void close_angle();
    bool needs_elem_helper(Type* et);
    bool trivial_copy_type(Type* t);
    bool trivial_special_type(Type* t, int which);
    static bool pod_layout_type(Type* t);
    u32 base_extent(Type* b);
    bool packable(Type* t);
    Func* elem_copy_helper(Type* et, bool construct = false, Type* whole = nullptr, const Expr* use = nullptr);
    struct ElemCopyUse {
        Type* whole = nullptr;
        const Expr* src = nullptr;
        bool construct = false;
        Func* caller = nullptr;
    } elem_copy_use_;
    [[noreturn]] void elem_copy_error(Type* cls);
    Type* deleted_copy_in(Type* t, bool construct, bool* via, int depth = 0);
    UnorderedMap<const Type*, Type*> del_copy_memo_[2];
    [[gnu::noinline]] void check_elem_copy(const Expr* src, bool construct);
    int copy_kind(Type* elem);
    u32 vec_off(HookId f) { return layout_off(HookId::vec_layout, f); }
    Type* vector_element(Type* vt) {
        complete_lazy(vt->base);
        return vt->base;
    }
    Expr* vec_data(Expr* v) {
        Expr* d = member(v, vec_off(HookId::vec_data), ptr(Types::qual(vector_element(v->ty), v->ty->cv & Type::cv_const)));
        d->ty = Types::unqual(d->ty);
        return d;
    }
    static bool vector_bool_element(const Expr* e);
    Expr* vec_size(Expr* v) { return vec_word(v, HookId::vec_size); }
    Expr* vec_word(Expr* v, HookId f) {
        Expr* e = member(v, vec_off(f), ulong_type);
        e->ty = ulong_type;
        return e;
    }
    bool vec_reassign_ = false;
    Expr* vector_from_list(Expr* v, Expr* list);
    bool observable_copy(Type* et);
    bool observable_reloc(Type* et) { return cxx() && reloc_runs_user_code(et); }
    bool reloc_runs_user_code(Type* t);
    bool holds_virtual_base(Type* t);
    bool lib_relocatable(const Type* t);
    bool template_moves(Type* t);
    u32 sym_relocatable_ = 0, sym_member_swap_ = 0;
    struct HelperFn {
        Parser& p;
        Func* f;
        Func* saved_fn;
        usize saved_boundary;
        usize n_queue;
        int saved_body_soft;
        u32 saved_decltype;
        bool saved_no_check;
        bool made;
        HelperFn(Parser& p, const String& name, Type* ret, ListRef<Type*> ps,
                 InitList<const char*> names)
            : p(p), saved_fn(p.fn_), saved_boundary(p.exc_boundary_), saved_no_check(p.no_exc_check_) {
            u32 sym = interner().intern(name);
            Func*& slot = p.array_helpers_[sym];
            made = !slot;
            if (!made) {
                f = slot;
                return;
            }
            f = slot = p.internal_func(sym, ret, ps, names);
            p.fn_ = f;
            p.exc_boundary_ = p.live_.size();
            p.no_exc_check_ = false;
            saved_body_soft = p.body_soft_, p.body_soft_ = soft_depth;
            saved_decltype = exchange(p.decltype_depth_, 0u);
            n_queue = p.lazy_queue_.size();
        }
        ~HelperFn() {
            if (!made) return;
            p.fn_ = saved_fn, p.exc_boundary_ = saved_boundary, p.no_exc_check_ = saved_no_check;
            for (usize i = n_queue; i < p.lazy_queue_.size(); ++i) p.lazy_queue_[i]->body_use = true;
            p.body_soft_ = saved_body_soft, p.decltype_depth_ = saved_decltype;
        }
        HelperFn(const HelperFn&) = delete;
        HelperFn& operator=(const HelperFn&) = delete;
        Var* operator[](usize k) const { return f->params[k]; }
    };
    Stmt* count_loop(Var* i, Var* n, SrcLoc loc);
    int namespace_alias_target();
    Stmt* return_of(Expr* e, SrcLoc loc) { Stmt* s = mk_stmt(StmtKind::Return, loc); s->expr = e; return s; }
    Stmt* block_of(InitList<Stmt*> list, SrcLoc loc);
    Func* reloc_helper(Type* cls);
    Expr* vec_slot(Var* slot, SrcLoc loc);
    Expr* vec_append(Expr* v, const Function<Expr*(Expr*)>& make_elem, SrcLoc loc);
    static bool inert_push_arg(const Expr* e, const Var* self);
    Expr* vector_push(Expr* v, Expr* x, SrcLoc loc, bool ordered = false, InitKind k = InitKind::Direct);
    Expr* uninit_resize(Expr* r);
    bool emplacing_ = false;
    Expr* swap_bits(Expr* a, Expr* b, Type* ty, SrcLoc loc);
    Expr* vector_static_swap(Type* ty, SrcLoc loc);
    Expr* bool_elem_swap(Expr* a, Expr* b, Type* elem, SrcLoc loc);
    Expr* vector_method(Expr* v, StringView name, Vec<Expr*>& args, SrcLoc loc);
    Expr* vec_construct_from(Expr* ve, Expr* src, SrcLoc loc);
    bool unassignable(Type* t) {
        bool via = false;
        return t->is_vector() && deleted_copy_in(t, false, &via);
    }
    bool ctor_copied_vector(Type* t) {
        return cxx() && t->is_vector() && needs_elem_helper(t->base) && (t->base->is_class() || unassignable(t));
    }
    Expr* copy_owning(Expr* d, Expr* s, SrcLoc loc, bool construct) {
        return construct && cxx() && s->ty->is_vector() && s->kind != ExprKind::InitList && (!is_rvalue(s) || obj_const(s))
                && (unassignable(d->ty) || (same_type(s->ty, d->ty) && ctor_copied_vector(d->ty)))
            ? vec_construct_from(d, s, loc)
            : assign(d, s);
    }
    Expr* vector_init(Var* v, Vec<Expr*>& args, Expr* init, SrcLoc loc) {
        return vector_init_at([&] { return var_ref(v, loc); }, v->ty, args, init, loc);
    }
    template <class Ref> Expr* vector_init_at(Ref vref, Type* vt, Vec<Expr*>& args, Expr* init, SrcLoc loc) {
        Expr* ve = vref();
        Type* et = vt->base;
        if (cxx() && !args.empty() && args.back()->ty->is_struct() && args.back()->ty->sd->tmpl
            && interner().name(args.back()->ty->sd->tmpl->name) == "allocator")
            args.pop_back();
        if (Type* lb = args.size() == 1 && args[0]->ty->is_struct() ? lib_base_type(args[0]->ty) : nullptr; lb && same_type(lb, vt))
            if (Expr* b = lib_subobject(args[0])) args[0] = b->xvalue ? as_xvalue(b) : b;
        bool class_elems = ctor_copied_vector(vt);
        if (init && class_elems && init->ty->is_vector() && same_type(init->ty, vt))
            return vec_construct_from(ve, init, loc);
        if (init) return assign(ve, init);
        if (args.empty()) return nullptr;
#if FTLC_CUDA
        if (args.size() == 2 && args[0]->ty->is_arith() && same_type(Types::unqual(et), Types::unqual(args[1]->ty)))
            args[1] = as_const_source(args[1]);
#else
        if (args.size() == 2 && args[0]->ty->is_arith()) args[1] = as_const_source(args[1]);
#endif
        if (args.size() == 1 && args[0]->kind == ExprKind::InitList) return assign(ve, args[0]);
        if (args.size() == 2 && cxx() && args[0]->ty->is_struct() && args[1]->kind != ExprKind::InitList
            && (args[1]->ty->is_arith() || !same_type(Types::unqual(args[0]->ty), Types::unqual(args[1]->ty))
                || !nested_or_base(args[0]->ty->sd, interner().intern("iterator_category"))))
            if (Expr* c = user_conversion(args[0], ulong_type)) args[0] = c;
        for (int k = 0; k < 2 && args.size() == 2 && cxx(); ++k)
            if (Expr* o = args[1 - k]; args[k]->kind == ExprKind::InitList && o->kind != ExprKind::InitList
                && o->ty->is_class()) {
                Type* it = Types::unqual(o->ty);
                Var* t = new_temp(it, loc);
                t->prvalue = true;
                Expr* c = list_init(it, var_ref(t, loc), args[k], loc);
                temp_dtor(t);
                args[k] = comma(c, var_ref(t, loc));
            }
        if (args.size() == 2 && !args[0]->ty->is_arith()
            && args[0]->kind != ExprKind::InitList) {
            if (Type* it = args[0]->ty; cxx() && it->kind == TypeKind::Ptr && it->base->kind == TypeKind::Ptr
                && et->kind == TypeKind::Ptr && !in_runtime() && similar_ptr(it->base, et) && !same_type(it->base, et)
                && !qual_converts(it->base, et))
                diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, it->base}, {DiagEntity::Type, et}}), fatal(
                    args[0]->loc, "invalid conversion from '{}' to '{}'", Types::display(it->base),
                    Types::display(et));
            return lib_call(HookId::lib_range_assign, {ve, args[0], args[1]}, loc);
        }
        if (args.size() == 1 && args[0]->ty->is_vector() && class_elems && same_type(args[0]->ty, vt))
            return vec_construct_from(ve, args[0], loc);
        if (args.size() == 1 && args[0]->ty->is_vector()) {
            if (!same_type(Types::unqual(args[0]->ty->base), Types::unqual(et)))
                fatal(loc, "no matching constructor for initialization of '{}' from '{}'", Types::display(vt),
                      Types::display(args[0]->ty));
            return assign(ve, moved_owning(args[0]));
        }
        if (args.size() == 1 && args[0]->ty->is_struct() && !is_init_list(args[0]->ty))
            if (Expr* c = vector_conversion(args[0], vt)) return assign(ve, c);
        if (args.size() == 1 && args[0]->ty->is_class() && is_init_list(args[0]->ty)) {
            if (Type* u = args[0]->ty->sd->bindings.at(0).second.ty; !same_type(Types::unqual(u), Types::unqual(et)))
                fatal(loc, "no matching constructor for initialization of '{}' from '{}'", Types::display(vt),
                      Types::display(args[0]->ty));
            Var* il = new_temp(args[0]->ty, loc);
            Expr* set = bin(ExprKind::Assign, il->ty, var_ref(il, loc), args[0]);
            Type* pt = ptr(Types::qual(et, Type::cv_const));
            Expr* b = member(var_ref(il, loc), 0, pt);
            Expr* e = binary(ExprKind::Add, member(var_ref(il, loc), 0, pt), member(var_ref(il, loc), 8, long_type), loc);
            return comma(set, lib_call(HookId::lib_range_assign, {ve, b, e}, loc));
        }
        if (cxx() && args.size() == 1 && !args[0]->ty->is_class() && !rvalue(args[0])->ty->is_arith())
            fatal(loc, "no matching constructor for initialization of '{}' from '{}'", Types::display(vt),
                  Types::display(args[0]->ty));
        i64 esz = et->size ? et->size : 1;
        Expr* max_cur = int_lit(INT64_MAX - INT64_MAX / esz, long_type, loc);
        Expr* n = str_len_checked(cast(args[0], long_type), max_cur, "cannot create std::vector larger than max_size()", loc);
        Expr* count = guarded_count(n, esz, loc);
        Expr* r = rt_call(HookId::rt_vec_resize, {addr_of(ve), count, int_lit(et->size, long_type)}, loc);
        if (args.size() == 1) {
            if (cxx() && et->is_class() && needs_construction(et))
                r = comma(
                    r,
                    call(
                        array_helper(et, false, true),
                        {vec_data(vref()), cast(vec_size(vref()), long_type)}, loc
                    )
                );
            return r;
        }
        Expr* val = args[1];
        if (et->kind == TypeKind::Double || et->kind == TypeKind::Float) {
            Expr* cv = fold(cast(rvalue(val), et));
            if (cv->kind == ExprKind::Float && cv->fval == 0 && !std::signbit(cv->fval)) return r;
        }
        if (et->is_scalar() && et->kind != TypeKind::Double
            && et->kind != TypeKind::Float) {
            Expr* cv = fold(cast(rvalue(val), et));
            if (cv->kind == ExprKind::Int && cv->ival == 0) return r;
            if (et->size == 1)
                return comma(
                    uninit_resize(r),
                    rt_call(
                        "memset",
                        {cast(vec_data(vref()), ptr(void_type)), cast(cast(rvalue(val), et), int_type),
                         cast(vec_size(vref()), ulong_type)},
                        loc
                    )
                );
        }
        if (cxx() && val->kind != ExprKind::InitList
            && ((et->is_class() && val->ty->is_class() && val->ty->sd == et->sd)
                || (et->is_vector() && val->is_lvalue() && same_type(Types::unqual(val->ty), et)))) {
            Var* ps = new_temp(ptr(et), loc);
            Expr* setp = assign(var_ref(ps, loc), addr_of(materialize(val)));
            Expr* fill = call(
                elem_copy_helper(et, true),
                {vec_data(vref()), var_ref(ps, loc), cast(vec_size(vref()), long_type),
                 int_lit(0, long_type)},
                loc
            );
            return comma(comma(setp, r), fill);
        }
        if (needs_elem_helper(et) || (et->is_class() && cxx())) {
            if (cxx() && et->is_class() && val->kind != ExprKind::InitList && !converts(val, et))
                fatal(loc, "no matching constructor for initialization of '{}' from '{}'", Types::display(vt),
                      Types::display(val->ty));
            Var* tmp = cxx() ? owned_temp(et, loc) : new_temp(et, loc);
            Vec<Expr*> one{val};
            Expr* setv = et->is_class() && val->kind == ExprKind::InitList ? list_init(et, var_ref(tmp, loc), val, loc)
                : is_function_wrapper(et) ? construct(et, var_ref(tmp, loc), one, loc)
                : et->is_class() ? copy_into(var_ref(tmp, loc), val, loc, true, InitKind::Copy)
                                 : assign(var_ref(tmp, loc), val);
            Expr* fill = call(
                elem_copy_helper(et, et->is_class() || et->is_vector()),
                {vec_data(vref()), addr_of(var_ref(tmp, loc)), cast(vec_size(vref()), long_type),
                 int_lit(0, long_type)},
                loc
            );
            return comma(comma(r, setv), fill);
        }
        if (et->is_owning()) {
            if (val->kind == ExprKind::InitList || !val->ty->is_owning() || val->ty->is_vector() != et->is_vector()) {
                Var* t = cxx() ? owned_temp(et, loc) : new_temp(et, loc);
                val = comma(assign(var_ref(t, loc), val), var_ref(t, loc));
            }
            Expr* src = addr_of(materialize(val));
            return comma(
                r,
                rt_call(
                    HookId::rt_vec_fill_copy,
                    {addr_of(vref()), src, int_lit(et->size, long_type), int_lit(copy_kind(et), int_type)},
                    loc
                )
            );
        }
        Var* tmp = new_temp(et, loc);
        Expr* setv = assign(var_ref(tmp, loc), val);
        return comma(
            comma(uninit_resize(r), setv),
            rt_call(
                HookId::rt_vec_fill_copy,
                {addr_of(vref()), addr_of(var_ref(tmp, loc)), int_lit(et->size, long_type),
                 int_lit(0, int_type)},
                loc
            )
        );
    }
    bool own_swap(Type* t);
    Func* swap_specialization(Type* t);
    static bool special_templates(const Type* t) {
        return t->is_struct() && t->sd && t->sd->user_class && !t->sd->member_templates.empty();
    }
    Expr* algorithm_call(StringView name, Vec<Expr*>& args, SrcLoc loc);

    bool exec_policy_arg(const Vec<Expr*>& args, usize callee);
    Vec<Expr*> parse_args();
    std::nullptr_t rewound(usize at) { return pos_ = at, nullptr; }
    Vec<Expr*> call_args() {
        next();
        return parse_args();
    }
    Expr* back_out(usize at, usize n_temps) { return pos_ = at, temps_.resize(n_temps), nullptr; }
    Vec<Expr*> view_args_;
    usize view_args_end_ = 0;

    static bool parse_spec(const String& f, usize& i, FmtSpec& s);

    Expr* format_call(StringView name, Vec<Expr*>& args, SrcLoc loc, Expr* sink_open = nullptr,
                      Expr* sink_end = nullptr, const String* wide = nullptr);
    void check_wide_format(StringView name, Vec<Expr*>& args, SrcLoc loc);
    Expr* user_format(Expr* a, const String& spec, SrcLoc loc, Expr*& before);
    bool user_formatter(Type* t, Type* ch);
    Expr* str_literal(const String& s, SrcLoc loc);
    Expr* put_text(const String& s, SrcLoc loc);
    bool static_format(const String& fmt, usize nargs);
    Expr* printf_call(Vec<Expr*>& args, SrcLoc loc, usize fmt_at = 0, bool to_file = false);
    Expr* sprintf_call(Vec<Expr*>& args, SrcLoc loc, StringView name);

    Expr* scanf_call(Vec<Expr*>& args, SrcLoc loc);

    Expr* lib_functional_cast(Type* ty, SrcLoc loc);
    Expr* c_atomic(StringView name, SrcLoc loc);
    Expr* builtin_call(StringView name, SrcLoc loc);
    static bool builtin_call_name(StringView name);
    Expr* std_move_call(bool fwd, bool adl, SrcLoc loc);
    struct MoveSyntax {
        bool fwd;
        bool lvalue_fwd;
        u8 fwd_cv;
        Type* fwd_to;
        usize move_at;
    };
    Expr* finish_move(Expr* x, const MoveSyntax& syntax, SrcLoc loc);
#if FTLC_CUDA
    Expr* minmax_call(StringView name, bool std_named, bool adl, SrcLoc loc);
#else
    Expr* minmax_call(StringView name, bool adl, SrcLoc loc);
#endif
    Expr* finish_minmax(StringView name, Type* explicit_t, Vec<Expr*>& a, SrcLoc loc, bool addr = false);
    bool adl_adds_own(u32 sym, Vec<Expr*>& a);
    bool own_beats_hook(u32 sym, Vec<Expr*>& a, bool lib_viable);
    Expr* invoke_expand(Vec<Expr*>& a, SrcLoc loc);
    Expr* visit_call(bool adl, SrcLoc loc);
    Expr* finish_visit(Type* rt, Vec<Expr*>& args, bool adl, u32 sym, SrcLoc loc);
    Expr* variant_access_call(bool get_if, bool adl, SrcLoc loc);
    Expr* finish_variant_access(bool get_if, Type* t, i64 idx, Vec<Expr*>& args, bool adl, u32 sym, SrcLoc loc);
    Expr* get_call(bool adl, SrcLoc loc);
    Expr* finish_get(Type* by_type, i64 idx, Vec<Expr*>& args, bool adl, u32 sym, SrcLoc loc);
    Expr* lib_elem(Expr* x, i64 idx, SrcLoc loc);
    Expr* reflect_builtin(StringView name, SrcLoc loc);
    Expr* exports_builtin(Vec<Expr*> args, SrcLoc loc);
    Expr* swap_expand(Vec<Expr*>& a, bool own_only, bool std_named, SrcLoc loc);
    Expr* hooked_call(u32 sym, bool qualified, bool adl, SrcLoc loc);
    Expr* finish_hooked_call(u32 sym, Vec<Expr*>& a, bool qualified, bool adl, SrcLoc loc);

    Expr* expression();

    void c_check_read_only(const Expr* l, const char* what);
#if FTLC_CUDA
    void check_read_only(const Expr* l, const char* what = "assignment", Tok op = Tok::Assign);
#else
    void check_read_only(const Expr* l, const char* what = "assignment");
#endif
    Expr* assignment();
    Expr* assignment_op(Expr* l, usize l0, usize lt, usize le);

    static bool user_copy_deep(Type* t);
    static bool has_user_copy_ops(Type* t, bool instances = true);
    Type* ordering_types_[3] = {nullptr, nullptr, nullptr};
    Type* ordering_type(int k);
    int ordering_kind(const Type* t) const {
        if (!t || !t->is_enum) return -1;
        if (t->cv) t = t->unq;
        for (int k = 0; k < 3; ++k)
            if (t == ordering_types_[k]) return k;
        return -1;
    }
    Type* ordering_named(StringView n) {
        return ordering_type(n == "strong_ordering" ? 0 : n == "weak_ordering" ? 1 : 2);
    }
    bool is_ordering_name(const Token& t, int q = qual_none) const;
    static bool lvalue_like(const Expr* e) { return e->is_lvalue() || (e->kind == ExprKind::Comma && e->lv_comma); }
    static bool c_literal_comma(const Expr* e) {
        return e->kind == ExprKind::Comma && e->b->kind == ExprKind::Var && e->b->var->is_temp
               && !e->b->var->is_const;
    }
    bool folded_var(const Expr* x) const {
        return x->kind == ExprKind::Int && x->var && (x->var->global || reachable_local(x->var));
    }
    bool reachable_local(const Var* v) const;
    template <class E> static E* comma_last(E* e) {
        while (e->kind == ExprKind::Comma) e = e->b;
        return e;
    }
    static bool lvalue_behind_comma(const Expr* e);
    bool arm_converts_to_class(Expr* x, Type* ct);
    static bool both_xvalues(const Expr* a, const Expr* b) {
        return (a->xvalue || comma_last(a)->xvalue) && (b->xvalue || comma_last(b)->xvalue);
    }
    Expr* conditional();
    Expr* conditional_rest(Expr* c);
    Expr* conditional_parse(Expr* c);
    Expr* omitted_middle_arm(Expr*& c);
    struct CondSyntax {
        usize q0, a1, b_end;
        usize t0, t1;
        bool assign_after;
    };
    Expr* finish_cond(Expr* c, Expr* a, Expr* b, const CondSyntax& syntax);
    UnorderedMap<const Expr*, Type*> decltype_types_;
    usize range_tmark_ = ~usize(0);
    Type* cond_dt_ = nullptr;
    void cond_decltype(Expr* a, Expr* b);
    Type* qual_combined_ptr(Type* a, Type* b);

    Type* composite_ptr(Type* a, Type* b);
    static bool null_ptr_const(const Expr* e);
    bool zero_literal(const Expr* a) const {
        return a->kind == ExprKind::Int && a->ival == 0
            && !(cxx() && (a->var || a->ty->is_enum || ((a->in_union || a->ty->kind == TypeKind::Bool
                                                         || a->ty->kind == TypeKind::Char) && !in_runtime())));
    }
    Type* composite_member_ptr(Type* a, Type* b);
    Type* fn_ptr_type(const Expr* x);
    static int precedence(Tok k, ExprKind& op);

    Expr* three_way(Expr* l, Expr* r, SrcLoc loc, bool written = false);
    Expr* default_cmp_operand(Expr* e, u8 cmp, SrcLoc loc, Vec<Var*>& copies);
    Expr* default_cmp_end(Expr* res, ListRef<Var*> copies, SrcLoc loc);
    bool bad_three_way(Expr* l, Expr* r, SrcLoc loc);
    bool declares_operator(Type* t, StringView op);
    bool converted_to_defaulted_cmp(Expr*& l, Expr*& r, SrcLoc loc, u8 need);
    static Type* unref(Type* t) { return t->kind == TypeKind::Ref ? t->base : t; }
#if FTLC_CUDA
    Expr* sequence_three_way(Expr* l, Expr* r, SrcLoc loc);
#endif
    int synth_class_cat(Type* t, SrcLoc loc, int depth);
    int synth_cat(Type* e, SrcLoc loc, int depth);
    int synth_depth_ = 0;
    Expr* binary_expr(int min_prec, bool spaceship_rhs = false, int fold = 0);
#if FTLC_CUDA
    const Vec<usize>* fold_ops_ = nullptr;
#else
    Vec<usize> fold_ops_;
#endif
    usize fold_at_ = 0;
    Expr* pm_expr();
    Expr* pm_tail(Expr* e);
    struct BinarySyntax {
        SrcLoc loc;
        usize l_start, op_at;
        usize r0, r1;
    };
    Expr* finish_binary(ExprKind op, Expr* l, Expr* r, const BinarySyntax& syntax);
    void operand_warnings(ExprKind op, Expr* l, Expr* r, usize l_start, usize op_at);
    void redundant_warning(ExprKind op, Expr* l, Expr* r, usize l_start, usize op_at);
    UnorderedMap<usize, Pair<Func*, Vec<Expr*>>> trial_memo_;
    Pair<usize, usize> trial_span_{SIZE_MAX, 0};

    SrcLoc nesting_loc() { return fn_ && fn_->loc.line ? fn_->loc : peek().loc(); }
    Expr* unary();
    Expr* unary_operand();
    bool member_ptr_declarator_ahead(usize k);
    Expr* real_imag();
    Expr* builtin_operand(Expr* a, bool integral, SrcLoc loc);
    Func* arith_conversion(Expr* x, bool integral);
    [[noreturn]] void unary_operand_error(Expr* a, char op, SrcLoc loc) {
        fatal(loc, "invalid argument type '%s' to unary '%c'", Types::display(a->ty).c_str(), op);
    }
    bool scoped_enum_operand(const Expr* a) {
        return cxx() && scoped_enum(Types::unqual(a->ty)) && (sfinae_ || !in_runtime()) && !in_pattern_;
    }
    Expr* unary_full();
    struct UnarySyntax {
        SrcLoc loc;
        bool lambda_expr = false;
#if FTLC_CUDA
        bool own_operator = true;
#endif
    };
    Expr* finish_unary(Tok op, Expr* a, const UnarySyntax& syntax);
    struct NoexceptSyntax {
        SrcLoc loc;
        usize mark;
        u32 not_noexcept;
    };
    Expr* finish_noexcept(Expr* x, const NoexceptSyntax& syntax);
    Expr* dependent_size(SrcLoc loc);
    Expr* finish_sizeof(Type* t, SrcLoc loc);
    struct SizeofSyntax {
        SrcLoc loc;
        usize tmark;
        usize e_from;
    };
    Expr* finish_sizeof(Expr* e, const SizeofSyntax& syntax);
    struct CompoundLiteralSyntax {
        SrcLoc loc;
        bool is_const;
        bool is_static;
    };
    Expr* finish_compound_literal(Type* t, Expr* list, const CompoundLiteralSyntax& syntax);
    Expr* finish_cast(Type* t, Expr* v, SrcLoc loc);
    struct AllocCallSyntax {
        SrcLoc loc;
        bool is_new;
        bool arr_op;
        bool global_q;
    };
    Expr* finish_alloc_call(Vec<Expr*> args, const AllocCallSyntax& syntax);

    Expr* array_prvalue(Type* ty, Expr* list, SrcLoc loc);

    Expr* postfix(Expr* e);
    Expr* postfix_field(Expr* e, bool arrow);
    Expr* field_of(Expr* e, u32 off, const Field* fd, bool xv, const SrcLoc* at = nullptr);
    Expr* postfix_full(Expr* e);
    Expr* finish_subscript(Vec<Expr*>& ops, SrcLoc loc);
    Expr* finish_subscript(Expr* e, Expr* i, SrcLoc loc);
    Expr* finish_member_ptr(Expr* e, Expr* pm, bool via_ptr, SrcLoc loc);
    struct CallSyntax {
        SrcLoc loc;
        u32 adl_sym;
        bool adl;
#if FTLC_CUDA
        bool ns_ref;
        bool block_ref;
#else
        bool ns_ref = false;
        bool block_ref = false;
#endif
    };
    Expr* finish_call(Expr* e, Vec<Expr*> args, const CallSyntax& syntax);
    Expr* finish_arrow(Expr* e, SrcLoc loc);
    Expr* finish_pseudo_dtor(Expr* e, bool is_virtual);
    Expr* finish_incdec(Expr* e, bool inc, bool post, SrcLoc loc);
    struct MemberSyntax {
        SrcLoc loc;
        const Vec<Type*>* explicit_ts;
        bool of_prvalue;
        bool call;
    };
    enum class MemberNext : u8 { Value, Call, StaticFn, Ends };
    Expr* finish_member(Expr* e, u32 name, const MemberSyntax& syntax, MemberNext& then);
    Expr* finish_member_call(Expr* e, u32 name, Vec<Expr*> args, const MemberSyntax& syntax);
    Expr* finish_member_qualifier(Expr* e, Type* q);
    Expr* finish_lambda_template_call(Expr* e, const Vec<TArg>& given, Vec<Expr*> args, SrcLoc loc);
    TemplateDef* member_templates_of(Expr*& obj, u32 name, Vec<TemplateDef*>& tds, SrcLoc loc);
    Expr* finish_member_template_call(Expr* e, const Vec<TemplateDef*>& tds, const Vec<TArg>& bound, Vec<Expr*> args,
                                      SrcLoc loc);

    static bool rt_plain(const Entry* e);
    Expr* udl_suffix(Expr* lit, SrcLoc loc, i64 wide_len = -1) {
        return cxx() && is(Tok::Ident) ? udl_suffix_slow(lit, loc, wide_len) : lit;
    }
    [[gnu::noinline]] Expr* udl_suffix_slow(Expr* lit, SrcLoc loc, i64 wide_len);
    [[gnu::noinline]] const Entry* udl_set_entry(u32 sym, const Entry* e, Expr* lit, bool char_lit, i64 wide_len, Entry& mate);

    Expr* number_literal();
    //@names-reported (names only compared with: no library declaration is kept for them)
    int lib_noexcept(const Expr* n) const;
    //@end
    bool no_throw(Expr* n, bool nothrow_new = false);
    bool no_throw(const Stmt* s);

    void warn_deprecated_class(Type* ty, SrcLoc loc);

    Expr* primary();
#if FTLC_CUDA
    [[gnu::noinline]] Expr* indexed_pack();
#endif
    Expr* primary_cxx_local();
    Expr* primary_c_ident();
    Expr* primary_cxx_field(u32 sym);
#if FTLC_CUDA
    Expr* field_without_object(Type* cls, const Field& f, u32 off, SrcLoc loc);
#endif
    Expr* unevaluated_field(u32 sym, SrcLoc loc);
    Expr* primary_cxx_method_call(u32 sym);
    void keep_static_non_friends(Vec<Func*>& cands) const {
        erase_if(cands, [&](Func* m) { return !m->is_static || hidden_friend(m); });
    }
    static Type* enclosing_class(Type* c) { return c->sd->outer ? c->sd->outer : c->sd->local_in; }
    static bool members_settled(Type* c) {
        if (!c || !c->is_struct() || c->sd->settled) return true;
        StructDef* sd = c->sd;
        if (sd->lazy || !members_settled(sd->outer) || !members_settled(sd->local_in)) return false;
        for (const BaseSpec& b : sd->bases)
            if (!members_settled(b.ty)) return false;
        sd->settled = sd->complete;
        return true;
    }
    bool class_context_settled() const {
        return members_settled(cur_class_) && members_settled(friend_class_) && members_settled(init_class_)
            && members_settled(body_class_);
    }
    bool templated_member(const Func* f) const;
    void using_member_templates(Type* cls, u32 name, Vec<TemplateDef*>& tds);
    bool via_using(const StructDef* sd, u32 name, const Type* base) const;
    static void static_member_templates(Type* c, u32 name, Vec<TemplateDef*>& tds);
    Expr* static_fn_ref(Vec<Func*>& cands, Vec<TemplateDef*>& tds, SrcLoc loc);
#if FTLC_CUDA
    void member_templates_of(Type* c, u32 name, bool static_only, Vec<TemplateDef*>& tds, int depth = 0);
#endif
    Vec<TemplateDef*> first_base_member_templates(u32 name, bool static_only);
    Expr* primary_member_paths(const Token& id, const Entry* e, bool qualified, SrcLoc loc);
    Expr* nominated_call(u32 ns, u32 sym, SrcLoc loc);
    [[gnu::noinline]] bool foreign_outer_auto(const Entry& e) const;
    [[gnu::noinline]] void outer_auto_use(Var* v, SrcLoc loc);
    Expr* primary_full();
    Expr* string_literal(const Token& t, SrcLoc loc);
    Expr* paren_primary(SrcLoc loc);
    struct TokenMarks {
        Vec<u64> bits;
        bool has(usize k) const { return k / 64 < bits.size() && (bits[k / 64] >> (k & 63) & 1); }
        void mark(usize from, usize to) {
            if (to / 64 >= bits.size()) bits.resize(to / 64 + 1 + bits.size() / 2, 0);
            for (usize j = from, n; j < to; j += n) bits[j / 64] |= word(j, n = min(64 - (j & 63), to - j));
        }
        void forget(usize from, usize to) {
            to = min(to, bits.size() * 64);
            for (usize j = from, n; j < to; j += n) bits[j / 64] &= ~word(j, n = min(64 - (j & 63), to - j));
        }
        static u64 word(usize j, usize n) { return ~u64{0} >> (64 - n) << (j & 63); }
    };
    TokenMarks no_fold_at_, no_pattern_at_;

    Vec<Expr*> builtin_args(StringView name, usize n, SrcLoc loc);
    Expr* own_fp_class_builtin(StringView m, SrcLoc loc);
    Expr* gcc_builtin(StringView name, SrcLoc loc);
    Expr* bitg_ll_call(StringView name, Expr* x, Expr* fb, SrcLoc loc);

    Expr* c_stdbit(StringView name, SrcLoc loc);

    static f64 snan_bits();
    Expr* header_constant(StringView name, SrcLoc loc);

    Expr* wide_string_elements(Type* ty, Expr* init);
    Expr* as_wide_string_var(Expr* e) const;
    static bool is_byte_kind(const Type* t) { return t->kind == TypeKind::Char || t->kind == TypeKind::UChar; }
    void complete_static_array(Var* g, Expr*& init);
    void embed_elements(Type* ty, Expr*& init);
    Type* complete_array(Type* ty, Expr*& init);

    void drop_string_allocator(const Type* ty, Vec<Expr*>& args);
    Expr* string_ctor_n(Expr* target, Vec<Expr*> args, SrcLoc loc);
    Expr* owning_ctor(Var* v, Vec<Expr*>& args, SrcLoc loc);
    Expr* vector_into(Expr* target, Vec<Expr*>& args, SrcLoc loc);
    Expr* string_ctor2(Expr* target, Expr* a, Expr* b, SrcLoc loc);

    Expr* initializer();
    Expr* designated_element();

    static Type* slot_type(Type* ty, usize i) { return ty->kind == TypeKind::Array ? ty->base : ty->sd->fields[i].ty; }
    static bool is_c_aggregate(Type* t) {
        return t->kind == TypeKind::Array || (t->is_class() && !t->sd->polymorphic);
    }
    usize field_index(Type* ty, u32 sym, SrcLoc loc);
    void set_slot(Expr* r, usize i, Expr* v);
    static usize after_union_member(Type* ty, usize cur);
    static usize next_slot(const StructDef* sd, usize prev);
    void drop_overlapped(Type* ty, Expr* r, usize i);
    void fill_aggregate(Type* ty, Expr* r, Vec<Expr*>& L, usize& li, bool braced, usize start = 0, bool paren = false);
    usize desig_slot(Type* ty, const Expr* d);
    void desig_continue(Type* ty, Expr* r, Expr* d, Vec<Expr*>& L, usize& li);
    bool converts_by_function(Expr* e, Type* to);
    bool elides(Type* st, Expr* e);
    bool ctor_slot(Type* st);
    void apply_desig(Type* ty, Expr* r, Expr* d, Vec<Expr*>* L = nullptr, usize* li = nullptr);
    Expr* finish_slots(Type* ty, Expr* r);
    Expr* elem_init(Type* st, Expr* e, bool paren = false);
    i64 init_count(Type* ty, Expr* list);
    Pair<Expr*, Expr*> count_probe_{};
    bool count_probe_static_ = false;

    enum class OwnInit : u8 { Copy, Direct, Ref, Param };
    [[gnu::noinline]] void check_owning_init(Type* ty, Expr* e, OwnInit how, Type* ref = nullptr);
    [[gnu::noinline]] void check_minmax_deduction(StringView name, const Vec<Expr*>& a, SrcLoc loc);
    [[gnu::noinline]] void check_scalar_ref(Expr* e, Type* to);

    static bool comma_func_ref(const Expr* e) {
        return e->kind == ExprKind::Comma && e->b && e->b->kind == ExprKind::FuncRef;
    }
    Expr* check_init(Type* ty, Expr* init, InitKind k = InitKind::Copy);

    struct ConstVal {
        enum Kind : u8 { None, Int, Float, Sym } kind = None;
        i64 i = 0;
        f64 f = 0;
        Var* var = nullptr;
        i64 str = -1;
        enum Mode : u8 { Value, Address, Ice, Arm };
    };
    void write_const(Var* g, Type* ty, Expr* e, u32 off);
    bool write_scalar(Var* g, Type* ty, Expr* e, u32 off);
    void write_float_const(u8* at, Type* ty, f64 d);
    bool const_false(Expr* e);
    bool const_true(Expr* e);
    static bool has_label(const Stmt* s);

    bool is_type_start(usize k) const;
    bool owning_value_member(const Entry* e, usize k) const;
    bool class_member_named(Type* cls, u32 sym) const;
    bool member_hides_outer_name(const Entry* e, u32 sym) const;
    usize concept_args_end(usize k) const;
    bool member_hides_base_type(const Entry* e, u32 sym) const;
    bool only_in_dependent_base(Type* cls, u32 sym) const;
    DeclSpec decl_spec();
    Type* lone_type_id();
    void warn_deprecated_use(Type* ty, usize start);
    DeclSpec decl_spec_impl(Type* base = nullptr, bool is_const = false);
    static constexpr i64 dependent_vector_bytes = INT64_MIN;
    [[gnu::noinline]] i64 vector_size_bytes(Type* base);
    void warn_discarded(Expr* e, SrcLoc loc, usize from);
    void check_format_call(const Func* f, StringView name, const Vec<Expr*>& args, SrcLoc loc);
    void warn_format_security(const Vec<Expr*>& args, usize fmt, usize first, SrcLoc loc);
    void check_format(const Vec<Expr*>& args, usize fmt, usize first, bool scan);
    String gcc_type_name(const Type* t);
    void warn_switch(const Stmt* sw, Type* et, usize cfrom, usize cto);
    void warn_unused_raii(const Expr* e, usize from);
    void warn_raii_declaration(Type* t, usize from);
    String raii_guard_name();
    const Func* raii_fn_ = nullptr;
    u32 raii_used_ = 0;
    bool w_self_assign_ = false, w_redundant_ = false, w_dup_cond_ = false, w_dup_br_ = false;
    bool w_catch_value_ = false, w_virt_ctor_ = false;
    struct DupCond {
        const Expr* e;
        usize from, to;
        u64 hash = 0;
        i8 pure = -1;
    };
    Vec<DupCond> dup_chain_;
    usize dup_base_ = 0;
    u64 lint_toks_hash(usize a0, usize a1) const;
    struct VirtCtorCall {
        const Func* in;
        const Func* callee;
        usize at;
    };
    Vec<VirtCtorCall> virt_ctor_calls_;
    void lint_install();
    static bool lint_pure(const Expr* e);
    static bool lint_same(const Expr* a, const Expr* b);
    bool lint_toks_equal(usize a0, usize a1, usize b0, usize b1) const;
    bool lint_macro_free(usize a0, usize a1) const;
    void warn_self_assign(const Expr* l, const Expr* r, usize l0, usize op_at);
    void warn_redundant_expr(ExprKind op, const Expr* l, const Expr* r, usize l0, usize op_at);
    void dup_cond_add(const Expr* c, usize from, usize to);
    void warn_dup_branches(usize t0, usize t1, usize e0, usize e1, bool cond_op);
    void warn_catch_value(Type* base, bool is_const, usize from, usize name_at);
    void lint_overrides(Type* st);
    struct DeclToks {
        usize name = 0, rparen = 0, last = 0;
    };
    DeclToks decl_toks(const Func* f);
    void scan_virtual_in_ctor(Func* f, usize from, usize to);
    void lint_bad_comparators();
    void lint_end();
    bool w_fallthrough_ = false, w_array_bounds_ = false;
    struct FallLabel {
        const Stmt* s;
        usize at, colon;
    };
    Vec<FallLabel> fall_labels_;
    void lint_fallthrough(const Stmt* sw, usize labels_from);
    bool lint_fallthrough_marked(usize prev, usize label) const;
    bool fall_reaches(const Stmt* s) const;
    struct BoundsLoop {
        const Var* iv;
        i64 first, last;
        usize body_from;
    };
    struct BoundsHit {
        usize loop, from, lb, rb;
        i64 n;
        const Var* arr;
    };
    Vec<BoundsLoop> bounds_loops_;
    static int bounds_known(const Expr* c);
    int bounds_cond(const Expr* c) const { return w_array_bounds_ && fn_ && !fn_->runtime ? bounds_known(c) : -1; }
    Vec<BoundsHit> bounds_hits_;
    void warn_array_bounds(const Expr* base, const Expr* idx);
    void bounds_loop_begin(const Stmt* s);
    void bounds_loop_end();
    void bounds_report(usize from, usize lb, usize rb, i64 v, i64 n, const Var* arr, const char* label);
    bool w_container_call_ = false, w_ufield_ = false;
    struct ContainerCall {
        u32 dot;
        Type* recv;
        const Func* in;
    };
    Vec<ContainerCall> container_calls_;
    struct UfClass {
        Type* st;
        u32 from, to;
    };
    Vec<UfClass> uf_classes_;
    Vec<const StructDef*> uf_bytes_;
    Vec<const StructDef*> uf_all_read_;
    struct UfDecl {
        const StructDef* sd;
        u32 name, at;
    };
    Vec<UfDecl> uf_decls_;
    __attribute__((noinline)) void uf_note_decl(const StructDef* sd, u32 name, usize from, usize end);
    __attribute__((noinline)) void note_container_call(usize dot, Type* recv, u32 name);
    __attribute__((noinline)) void uf_note_cast(const Expr* e, const Type* to);
    void check_container_calls();
    void lint_unused_fields();
    SrcLoc format_char_loc(const Expr* lit, usize offset);
    static bool std_nodiscard(Func* fn, usize nargs);
    bool expanded_std_nodiscard(usize from);
    bool warn_unchecked(Func* f, usize from);
    u32 sym_closure_ = interner().intern("__closure"), sym_compat_ = interner().intern("compat");
    u32 sym_export_ = interner().intern("export"), sym_ftl_alignas_ = interner().intern("__ftl_alignas");
    u32 sym_likely_mark_ = interner().intern("__ftl_likely"), sym_tu_end_ = interner().intern("__ftl_tu_end");
    u32 sym_unlikely_mark_ = interner().intern("__ftl_unlikely"), sym_imported_ = interner().intern("__ftlimp");
    u32 sym_import_ = interner().intern("__import"), sym_import_kw_ = interner().intern("import");
    u32 sym_integer_pack_ = interner().intern("__integer_pack"), sym_local_label_ = interner().intern("__label__");
#if FTLC_CUDA
    u32 sym_unroll_ = interner().intern("__ftl_unroll");
    u8 unroll_next_ = 0;
#endif
    u32 sym_load_ = interner().intern("__load"), sym_load_lax_ = interner().intern("__load_lax");
#if FTLC_CUDA
    u32 sym_module_ = interner().intern("module");
    u32 sym_ret_ = interner().intern("__ret ");
#else
    u32 sym_module_ = interner().intern("module"), sym_ret_ = interner().intern("__ret");
#endif
    u32 sym_placeholder_ = interner().intern("_");
    mutable Vec<u8> builtin_class_;
    const Token* straight_tok_ = nullptr;
    static bool spec_name(u32 sym) { return name_class(sym) & (NameSpec | NameFixedInt); }
    bool builtin_name(u32 sym) const {
        if (sym >= builtin_class_.size()) builtin_class_.resize(usize(sym) + 1 + sym / 4, 0);
        u8& c = builtin_class_[sym];
        if (!c) c = NameBuiltinKnown | (builtin_call_name(interner().name(sym)) ? NameBuiltin : 0);
        return c & NameBuiltin;
    }
    bool expr_name_at0() const { return peek().kind == Tok::Ident && (name_class(peek().sym) & NameExpr); }
    bool constrained_placeholder_end(usize* end) const;
    void temp_ctor_access(Type* ty, SrcLoc loc) {
        if (last_ctor_ && last_ctor_->cls && last_ctor_->cls->sd == ty->sd) check_func_access(ty, last_ctor_, loc);
    }
    bool qualified_declarator_at(usize k, bool star = true) const {
        if (!cxx() || peek(k + 1).kind != Tok::ColonColon) return false;
        while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) k += 2;
        return (star && peek(k).kind == Tok::Star) || (peek(k).kind == Tok::Ident && (peek(k + 1).kind == Tok::LParen || peek(k).sym == S_operator));
    }
    [[gnu::always_inline]] bool decltype_auto_at(usize k) const {
        return is_ident(S_decltype, k) && peek(k + 1).kind == Tok::LParen && peek(k + 2).kind == Tok::KwAuto
            && peek(k + 3).kind == Tok::RParen;
    }
    static Type* nested_or_base(const StructDef* sd, u32 sym) {
        for (; sd; sd = sd->bases.empty() || !sd->bases[0].ty->is_struct() ? nullptr : sd->bases[0].ty->sd)
            for (const auto& [ns, nt] : sd->nested)
                if (ns == sym) return nt;
        return nullptr;
    }
    Type* nested_type(Type* base) { return is(Tok::ColonColon) ? nested_type_full(base) : base; }
    Type* nested_type_full(Type* base);
    Type* member_type(Type* base, u32 n, SrcLoc loc, TemplateDef*& tmpl);
    Type* struct_spec();
    bool type_word_after_body() const {
        Tok k = peek().kind;
        return (k >= Tok::KwInt && k <= Tok::KwFloat) || k == Tok::KwStruct || k == Tok::KwClass || k == Tok::KwEnum
            || k == Tok::KwTemplate || k == Tok::KwNamespace || is_ident(S_union);
    }
    void skip_braces();
    bool knr_definition(usize open);
    UnorderedSet<u32> knr_fns_;
    bool knr_float_ = false;
    Vec<Expr*> noproto_fit(Func* callee, ListRef<Type*> ps, const Vec<Expr*>& args, Func* in, SrcLoc loc,
                           Expr** side_out = nullptr);
    void skip_to_class_body(const TemplateDef* td = nullptr);
    Type* array_suffix(Type* base) { return is(Tok::LBrack) ? array_suffix_slow(base) : base; }
    [[gnu::noinline]] bool auto_paren_array() const;
    [[gnu::noinline]] Type* array_suffix_slow(Type* base);
    void skip_method_body();
    void skip_declaration();
    Type* enum_spec(StructDef* owner = nullptr);
    struct EnumOutOfClass {
        Type* t = nullptr;
        Type* cls = nullptr;
        usize name_at = 0;
    } enum_out_of_class_;
    struct EnumDef {
        Vec<Pair<u32, i64>> scope;
        mutable NameSlots slots;
        String key, c_name;
#if FTLC_CUDA
        String typedef_name;
#endif
        Pair<usize, usize> at{SIZE_MAX, 0};
        Type* cls = nullptr;
        u32 ns = 0;
        bool defined = false, scoped = false, user_scoped = false, fixed = false, anon = false, lib = false;
        bool c = false, c_fwd = false;
        bool c_fwd_packed = false;
    };
    UnorderedMap<const Type*, EnumDef> enums_;
    u32 enum_count_ = 0;
    const EnumDef* enum_def(const Type* t) const {
        auto it = enums_.find(t);
        return it == enums_.end() ? nullptr : &it->second;
    }
    const auto* enum_scope(const Type* t) const { auto d = enum_def(t); return d && d->defined ? &d->scope : nullptr; }
    const Vec<Pair<u32, i64>>* using_enum_scope(Type*& et);
    bool enum_is(const Type* t, bool EnumDef::* flag) const { auto d = enum_def(t); return d && d->*flag; }
    bool c_enum(const Type* t) const { return !cxx() && enum_is(t, &EnumDef::c); }
    bool scoped_enum(const Type* t) const { return t->is_enum && enum_is(t, &EnumDef::scoped); }
    NameSlots no_slots_;
    const i64* enumerator_value(const EnumDef& d, u32 name);
    const Type* enum_open_ = nullptr;
    Type* enum_fixed_ = nullptr;
    UnorderedSet<Func*> gnu_inline_only_;
    UnorderedMap<u32, Type*> anon_enum_defs_;
    StringSet enum_key_used_;
    i64 const_int(Expr* e);
    bool constant_int(Expr* e, i64* out);
    bool c_address_int(Expr* e, i64* out);
    UnorderedSet<Func*> c_lib_prototyped_;
    UnorderedSet<Func*> c_lib_checked_;
    UnorderedSet<Func*> c_lib_noproto_;
#if FTLC_CUDA
    static const char* c_function_headers(StringView function);
    static bool math_function(StringView name);
    static bool std_math_name(StringView name);
    static bool in_c_math(StringView name, const Func* f);
#endif
    void c_undeclared_library_function(Func* f, SrcLoc loc);
    void static_assertion();
    void unchecked_assertion(usize from, usize to, const CeLast& failed);
    String failed_comparison(Expr* e);
    bool explicit_spec();
    bool explicit_bad_ = false;
    bool empty_class(Type* t);
    bool dtor_may_throw(Type* t, bool own);
    static bool empty_subobject_at(Type* in, u32 at, Type* t, u32 o);
    bool empty_conflict(StructDef* sd, Type* t, u32 o);
    Type* packed_bit_unit(Type* t, u64 bit_pos, u32 w);
    bool overload_set_value(const Expr* e) const;
    bool program_overload_set(const Expr* e) const;
    struct NormNode {
        u8 kind;
        u32 atom;
        i32 a, b;
    };
    struct NormForm {
        Vec<NormNode> nodes;
        bool ok = true;
    };
    i32 norm_constraint(usize from, usize to, const Vec<u32>& names, const Vec<String>* map, NormForm& nf, int depth);
    String norm_text(usize from, usize to, const Vec<u32>& names, const Vec<String>* map);
    const NormForm& norm_form(TemplateDef* td);
    ConceptDef* constraint_concept_at(usize start, usize k);
    int subsumption_order(TemplateDef* a, TemplateDef* b, bool* equivalent = nullptr);
    int subsumption_order(const NormForm& na, const NormForm& nb, bool* equivalent);
    static bool norm_clauses(const NormForm& nf, i32 n, Vec<Vec<u32>>& out);
    static bool norm_implies(const NormForm& nf, i32 n, const Vec<u32>& clause);
    static bool norm_subsumes(const NormForm& p, const Vec<u32>& pa, const NormForm& q, i32 n, bool* ok);
    static bool norm_has(const NormForm& p, i32 m, const NormForm& q, i32 n);
    void norm_defaults(const TemplateDef* ctd, Vec<String>& args);
    usize norm_args(usize lt, usize to, const Vec<u32>& names, const Vec<String>* map, Vec<String>& args);
    String norm_arg(usize from, usize to, const Vec<u32>& names, const Vec<String>* map);
#if FTLC_CUDA
    usize short_alias(const Entry* e, TemplateDef** out, usize limit = 12);
#else
    usize short_alias(u32 sym, TemplateDef** out, usize limit = 12);
#endif
    usize alias_type_tokens(const TemplateDef* td, usize j, Vec<usize>& out);
    UnorderedMap<const TemplateDef*, String> alias_shapes_;
    String alias_shape_buf_;
    int norm_alias_depth_ = 0;
    usize norm_gt_at_ = SIZE_MAX;
    int constraint_cmp(Func* f, Func* g, bool* unordered = nullptr);
    TemplateDef* constraints_tmpl(Func* f);
    UnorderedMap<TemplateDef*, NormForm> norm_forms_;
    UnorderedMap<String, u32> norm_atoms_;
    UnorderedMap<String, Vec<NormNode>> norm_memo_;
    Type* ctad_aggregate(TemplateDef* td, Vec<Expr*>& args, const CtadFixed* fixed);
    UnorderedMap<String, TemplateDef*> agg_guides_;
    bool guide_decl(TemplateDef* td);
    Var* nttp_address_or_float_global(TemplateDef* td, usize i, Expr* e, usize arg_at = 0, u8* ref_param = nullptr);
    Var* nttp_global(Type* ty, Var* to, i64 off);
    bool skip_to_ctor_name(bool evaluate = false);
    void decl_defaults(TemplateDef* td, const Vec<TArg>& args, Vec<Var*>& params);
    Type* reparse_params(TemplateDef* td, Vec<Var*>& dp);
    static bool names_incomplete(const Vec<TArg>& args);
    Type alias_fails_, alias_fails_surely_;
    bool trailing_names_param(TemplateDef* td);
    bool names_param(const TemplateDef* td, usize from, usize to);
    UnorderedMap<TemplateDef*, bool> trailing_param_use_;
    bool trivially_destructible(Type* t);
    bool const_eval(Expr* e, i64* out, bool fp = false);
    enum class Doomed : u8 { No, Yes, Unsure };
    UnorderedSet<const Func*> parsed_bodies_;
    bool unknown_var(const Var* v) const;
    bool parsed_calls(const Expr* e, int& budget);
    bool parsed_calls(const Stmt* s, int& budget);
    bool parsed_body(Func* f, int& budget);
    Doomed doomed(const Expr* e, const Var* self, bool addr, int& budget);
    bool never_constant(const Expr* e, const Var* self);
    bool const_eval_float(Expr* e, f64* out) {
        i64 v;
        return const_eval(e, &v, true) && (std::memcpy(out, &v, 8), true);
    }
    ConstVal const_value(Expr* e, ConstVal::Mode mode = ConstVal::Value);
    static bool float_literal(const Expr* e, f64* v);
    bool const_eval_data(Expr* e, Type* t, Vec<u8>& out, Vec<Var::Reloc>* relocs_out = nullptr);
    bool image_relocs(ConstEval& ev, u32 b, Type* t, Var* self, const Vec<u32>& ptrs, Vec<u8>& out,
                      Vec<Var::Reloc>& relocs);
    bool const_eval_into(Var* v, Expr* init, Vec<u8>& out, Vec<Var::Reloc>* relocs_out = nullptr);
    bool const_copy_into(Var* g, Expr* init, Expr* c);
    struct ConstexprDyn {
        Expr* init;
        Var* g;
        SrcLoc loc;
        u32 name;
        bool instance;
    };
    Vec<ConstexprDyn> constexpr_dyn_;
    UnorderedMap<String, Vec<u8>> copy_values_;
    UnorderedMap<String, Var*> nttp_objects_;
    static constexpr u32 null_only_offset = 1u << 31;
    static constexpr u32 union_offset = 1u << 30;
    static constexpr u32 fn_offset = 1u << 29;
    bool pointer_offsets(Type* t, u32 base, Vec<u32>& out);
    bool plain_data(Type* t);
    void parse_lazy_for_eval(Func* f);
    Type* type_name();
    Type* type_name_before(usize stop) {
        if (rename_pos_ != SIZE_MAX) {
            Override semi(toks_[stop].kind, Tok::Semi);
            return type_name();
        }
        rename_tok_ = toks_[stop], rename_tok_.kind = Tok::Semi, rename_pos_ = stop, peek_lim_ = 0;
        Type* t = type_name();
        rename_pos_ = SIZE_MAX, peek_lim_ = 0;
        return t;
    }
    Type* declarator(Type* base, u32* name, Vec<Var*>* params, bool direct_init = false);
    bool qual_converts(Type* from, Type* to);
    bool wrapper_callable(Type* callee, Type* sig, Type* mfp = nullptr);
    struct DesigMiss {
        Expr* e = nullptr;
        Type* cls = nullptr;
    } desig_miss_;
    Type* typedef_type(Type* t) const;
    void spec_qualifiers(DeclSpec& ds, bool vol);
    bool in_template_code() const;
    bool soft_probe() const { return soft_depth > max(body_soft_, 0) && !in_pattern_; }
    String shown_type(Type* t) const { return Types::display(Types::unqual(t)); }
    String enum_name(const Type* t) const;
    void check_scoped_enum_compare(ExprKind op, Type* l, Type* r, SrcLoc loc);
    void check_enum_conv(Expr* e, Type* to);
    void enum_direct_list(Type* ty, Expr* init);
    Expr* scalar_list_cast(Type* ty, Expr* list, SrcLoc loc);
    void push_bit_field(StructDef* sd, Field& fl, bool is_const, bool is_vol, bool is_mutable);
    void incomplete_params(Func* f, SrcLoc loc);
    u32 incomplete_param_decls_ = 0;
    [[gnu::noinline]] void check_scoped_from(Expr* e, Type* to);
    void check_qual_drop(Expr* e, Type* to);
    [[noreturn]] void missing_brace(SrcLoc at);
    [[nodiscard]] bool string_to_mutable(const Expr* e, const Type* to) const;
    [[nodiscard]] const Type* string_literal_type(const Expr* e) const;
    void warn_write_strings(const Expr* e, const Type* to);
    static_assert(u8(TypeKind::Array) == u8(TypeKind::Ptr) + 1
                  && u8(TypeKind::Func) == u8(TypeKind::Ptr) + 2);
    [[gnu::always_inline]] void check_implicit_conv(Expr* e, Type* to);
    struct IntDiv {
        u32 from, op, last;
    };
    Vec<IntDiv> int_divs_;
    __attribute__((noinline)) void note_int_division(Expr* l, Expr* r, usize l_start, usize op_at);
    __attribute__((noinline)) void check_int_division(Expr* e, Type* to);
    __attribute__((noinline)) void check_sizeof_pointer(Var* v, usize sizeof_at);
    struct MemInitAt {
        u32 field, from, last;
    };
    struct UninitCand {
        Func* fn;
        Var* v;
        usize pos;
    };
    Vec<UninitCand> uninit_cands_;
    __attribute__((noinline)) void check_uninitialized(Func* f, Stmt* body);
    void uninit_block(Stmt* b, ListRef<Var*> vs);
    void uninit_after(Var* v, const Vec<Stmt*>& rest);
    __attribute__((noinline)) void check_joinable_threads(Func* f, usize body_start);
    Vec<Func*> self_called_;
    __attribute__((noinline)) void check_infinite_recursion(Func* f, Stmt* body);
    const Expr* self_call(const Func* f, const Expr* e) const;
    int recursion_paths(const Func* f, const Stmt* s, const Expr** call) const;
    __attribute__((noinline)) void check_reorder(Type* cls, ListRef<Var*> params, const Vec<MemInitAt>& inits);
    [[gnu::noinline]] void mem_ptr_conv_check(Expr* e, Type* to);
    [[gnu::always_inline]] static bool implicit_conv_candidate(const Expr* e, const Type* to);
    [[gnu::noinline]] void implicit_conv_test(Expr* e, Type* to);
    [[gnu::noinline]] void fn_ptr_conv_check(Expr* e, Type* to);
    [[gnu::noinline]] void open_punned_fields(const StructDef* a, const StructDef* b);
    bool c_types_compatible(Type* a, Type* b);
    static bool c_compatible_fn(const Type* a, const Type* b);
    static bool c_compatible(const Type* a, const Type* b, int depth);
    [[gnu::noinline]] void implicit_conv_check(Expr* e, Type* to);
    [[gnu::noinline]] void c_ptr_conv_check(Expr* e, Type* to);
    bool library_instance(const Func* f);
    Type* declarator(DeclSpec& ds, u32* name, Vec<Var*>* params, bool direct_init = false);
    Func* cleanup_marker();
    Vec<Expr*> unevaluated_args();
    static Type* ref_cv(Type* base, u8 cv);
    Type* paren_declarator(Type* base, Type* refd, u32* name, Vec<Var*>* params, bool direct_init);
    Type* collapse_ref(Type* base, bool rref);
    bool has_implicit_move_ctor(const StructDef* sd);
    bool deleted_copy_member(StructDef* sd, bool construct, bool move);
    bool template_assigns(Type* t);
    bool parts_template_assigned(StructDef* sd);
    bool implicit_special_deleted(StructDef* sd, bool construct, bool move);
    bool special_part_hidden(StructDef* sd, Type* t, bool construct, bool mv, u8 min_access);
    bool parts_hidden(StructDef* sd, bool construct, bool move);
    bool special_deleted(Type* t, bool construct, bool move);
    bool special_deleted_uncached(StructDef* m, bool construct, bool move);
    UnorderedMap<const StructDef*, u8> special_deleted_;
    UnorderedMap<const StructDef*, bool> default_ctor_parts_;
    bool default_ctor_deleted(Type* t);
    bool default_ctor_deleted_by_parts(Type* t);
    bool default_ctor_inaccessible(const StructDef* sd, StructDef* e, bool base);
    bool implicit_default_ctor_deleted(Type* t);
    Func* check_assign_choice(Type* cls, Func* f, Expr* dst, SrcLoc loc, Expr* src = nullptr);
    usize closer(usize k) const { return bracket_close(toks_.data(), toks_.size(), k); }
#if FTLC_CUDA
    usize past_group(usize k) const {
        const Tok t = toks_[k].kind;
        if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace) k = closer(k);
        return k + (toks_[k].kind != Tok::Eof);
    }
#endif
    usize lambda_tparams_end(usize k) const {
        if (toks_[k].kind != Tok::LBrack || (toks_[k - 1].kind != Tok::LParen && toks_[k - 1].kind != Tok::Comma)) return 0;
        usize e = closer(k);
        return toks_[e].kind != Tok::Eof && toks_[e + 1].kind == Tok::Lt ? angle_end(e + 1) : 0;
    }
    bool paren_init(bool decltype_auto) const {
        if (!decltype_auto || !is(Tok::LParen)) return false;
        usize k = closer(pos_);
        return toks_[k].kind != Tok::Eof && (toks_[k + 1].kind == Tok::Semi || toks_[k + 1].kind == Tok::Comma);
    }
    bool in_body_of(const Func* f) const;
    usize top_next(usize k) const {
        if (!opens(toks_[k].kind)) return k + 1;
        usize c = closer(k);
        return c + (toks_[c].kind != Tok::Eof);
    }
    usize opener(usize k, usize lo = 0) const { return bracket_open(toks_.data(), k, lo); }
    usize enclosing_open(usize k, usize lo) const {
        for (usize j = k; j-- > lo;)
            if (opens(toks_[j].kind)) return j;
            else if (closes(toks_[j].kind) && (j = opener(j, lo)) == SIZE_MAX) break;
        return SIZE_MAX;
    }
    void skip_to(usize e) {
        if ((split_pos_ < pos_ || split_pos_ > e) && (rename_pos_ < pos_ || rename_pos_ > e)) pos_ = e + 1;
        else
            while (pos_ <= e) next();
    }
    template <class F> Type* class_or_base(Type* cls, F f, bool* amb = nullptr) {
        for (;; cls = cls->sd->bases[0].ty) {
            if (!cls || !cls->is_struct() || !cls->sd) return nullptr;
            if (f(cls)) return cls;
            if (cls->sd->bases.empty()) return nullptr;
            if (cls->sd->bases.size() > 1) break;
        }
        SmallVec<Type*, 8> todo, hits;
        auto add = [&](const StructDef* sd) {
            for (const BaseSpec& b : sd->bases)
                if (b.ty && b.ty->is_struct() && b.ty->sd
                    && none_of(todo, [&](Type* t) { return t->sd == b.ty->sd; }))
                    todo.push_back(b.ty);
        };
        add(cls->sd);
        for (usize i = 0; i < todo.size(); ++i) {
            Type* c = todo[i];
            if (f(c)) {
                if (!amb) return c;
                hits.push_back(c);
                continue;
            }
            add(c->sd);
        }
        if (hits.empty()) return nullptr;
        Type* h = hits[0];
        for (Type* o : hits)
            if (o->sd != h->sd && !is_base_of(o, h, nullptr)) {
                if (!is_base_of(h, o, nullptr)) return *amb = true, nullptr;
                h = o;
            }
        f(h);
        return h;
    }
    u64 anon_td_ = 0;
    usize typedef_name_after(usize rbrace) const {
        if (toks_[rbrace].kind != Tok::RBrace) return 0;
        usize j = rbrace + 1;
        for (;;) {
            StringView n = toks_[j].kind == Tok::Ident ? interner().name(toks_[j].sym) : StringView{};
            if (n == "__ftl_packed") ++j;
            else if (n == "__ftl_alignas" && toks_[j + 1].kind == Tok::LParen) {
                usize e = closer(j + 1);
                if (toks_[e].kind != Tok::RParen) return 0;
                j = e + 1;
            } else break;
        }
        return toks_[j].kind == Tok::Ident && !interner().name(toks_[j].sym).starts_with("__ftl_") ? j : 0;
    }
    Expr* unparenthesized_call(usize name_end, usize a, usize e);
    usize paren_close(usize k) const { return closer(pos_ + k) - pos_; }
#if FTLC_CUDA
    usize member_pointer_star(usize k) const;
#endif
    bool nested_declarator() const;
    bool paren_array_declarator(usize k) const;
    void top_level();
    [[gnu::noinline]] Type* alias_named_ctor(usize k);
    [[gnu::noinline]] bool member_type_access();
    bool import_std();
    bool lib_fn_attributes();
    [[gnu::always_inline]] bool lib_attr_ahead() const;
    void file_scope_asm();
#if FTLC_CUDA
    void assemble_file_scope(String text, SrcLoc loc, bool by_line);
    [[nodiscard]] UnorderedMap<StringView, const Func*> missing_c_functions() const;
#endif
    void function_body(Func* f, Vec<Var*>& params);
    Stmt* function_block(u32 fn_depth);
    struct OuterBody {
        Var *nrvo_var, *nrvo_flag;
        Vec<Stmt*> nrvo_stmts;
        Vec<u32> break_depth, cont_depth;
        Vec<Stmt*> switches;
        Vec<u32> labels;
        Vec<Pair<u32, SrcLoc>> label_uses;
        Func* label_fn;
        usize exc_boundary;
        u32 fn_depth;
        bool nrvo_ok;
        u32 member_fn_depth;
        Type* member_fn_class;
#if FTLC_CUDA
        const Func* member_fn;
        Vec<OpenTry> open_tries;
#endif
    };
    Vec<OuterBody> outer_bodies_;
    u32 member_fn_depth_ = 0;
    Type* member_fn_class_ = nullptr;
#if FTLC_CUDA
    const Func* member_fn_ = nullptr;
#endif
    bool block_type_in_method(const Entry* e) const {
        return cur_class_ && cur_class_ == member_fn_class_ && e && e->depth > member_fn_depth_
            && e->kind == EntryKind::Type;
    }
#if FTLC_CUDA
    bool own_template_param(u32 sym) const {
        auto has = [sym](const Func* f) {
            return f && f->inst_of && any_of(f->inst_of->params, [sym](const TParamDef& p) { return p.sym == sym; });
        };
        return has(fn_) || (cur_class_ == member_fn_class_ && has(member_fn_));
    }
#endif
    bool outside_member_fn(const Entry* e, u32 sym) const {
        if (e->depth == 0) return true;
        if (!cur_class_ || (cur_class_ == member_fn_class_ && e->depth > member_fn_depth_)) return false;
        if (const Var* v = e->kind == EntryKind::Var ? static_cast<const Var*>(e->p) : nullptr;
            v && !v->const_init && !v->global && !(v->outer_auto && fn_ && !contains(fn_->locals, v)))
#if FTLC_CUDA
#endif
            return false;
#if FTLC_CUDA
        if (own_template_param(sym)) return false;
#else
        if (fn_ && fn_->inst_of)
            for (const TParamDef& p : fn_->inst_of->params)
                if (p.sym == sym) return false;
#endif
        if (cur_class_ == member_fn_class_ && e->depth < member_fn_depth_) return true;
        if (!member_name(sym) && class_context_settled()) return false;
        for (Type* c = cur_class_; c && c->is_struct(); c = enclosing_class(c)) {
            for (auto& [s, a] : c->sd->bindings)
                if (s == sym) return true;
            for (const StructDef::LocalName& n : c->sd->local_names)
                if (n.sym == sym && n.p == e->p) return true;
            for (auto& [s, v] : c->sd->local_statics)
                if (s == sym && v == e->p) return true;
        }
        return false;
    }
    void leave_bodies(usize n);
    Func* global_init_func();
    void static_member_definition(Var* g, SrcLoc dloc, bool lazy = false);
    void global_temps(usize mark, SrcLoc loc);
    void static_dtor_only(Var* g, usize n_objs, SrcLoc loc, bool lazy = false, bool was_ref = false);
    Var* global_named(u32 name) {
        const Entry* e = lookup(name);
        return e && e->kind == EntryKind::Var ? static_cast<Var*>(e->p) : nullptr;
    }
    Expr* register_static_dtor(Var* g, Expr* c, SrcLoc loc);
    bool derives_from_named(Type* t, StringView n, int depth = 0) {
        if (!t->is_struct() || !t->sd || depth > 16) return false;
        StringView m = interner().name(t->sd->tmpl ? t->sd->tmpl->name : t->sd->name);
        if (m.starts_with(n) && (m.size() == n.size() || m[n.size()] == '<')) return true;
        for (const BaseSpec& b : t->sd->bases)
            if (derives_from_named(b.ty, n, depth + 1)) return true;
        return false;
    }
    bool constant_initialization(Var* g, Expr*& c);
    Expr* constinit_dynamic(Var* g, Expr* c, SrcLoc loc);
    bool constinit_lazy_ = false;
    Vec<Pair<Var*, Expr*>> constinit_later_;
    UnorderedSet<const Var*> constinit_vars_;
    bool constant_init(Expr* e);
    void global_var(u32 name, Type* ty, DeclSpec& ds, SrcLoc loc);
    void global_var_init(u32 name, Type* ty, DeclSpec& ds, SrcLoc loc);
    Expr* qualified_member(Type* cls, SrcLoc loc);
    Expr* no_qualified_member(Type* cls, SrcLoc loc);
    bool names_member(Type* cls, u32 name);
    bool const_object(Type* ty, const DeclSpec& ds) const;
    static bool decl_const(const Type* ty, const DeclSpec& ds);
    Expr* array_rest(Expr* m, Type* at, i64 given, SrcLoc loc);
    bool lref_member_binds(Type* t, Expr* a);
    Expr* init_array(Expr* m, Type* at, Expr* a, SrcLoc loc, bool copy_init, bool lv_comma = false);
    Expr* aggregate_init(Expr* obj, Expr* list);
    void paren_subaggregate(Type* t, Expr* a, Expr* list);
    bool unique_object_reps(Type* t, int depth);
    static bool char_array_from_string(Type* t, Expr* e);
    Expr* elided_init(Type* t, Expr* list, usize& i);
    Expr* elide_elements(Type* at, Expr* list);
    bool elision_aggregate(Type* t);
    Expr* init_object(Var* v, Expr* init, SrcLoc loc, InitKind list_kind = InitKind::List);
    Func* array_helper(Type* cls, bool destroy, bool fwd = false);
    Expr* array_helper_call(Expr* arr, bool destroy_it, SrcLoc loc);
    Expr* default_construct_elements(Expr* arr, bool track, SrcLoc loc);
    Func* copy_array_helper(Type* cls, bool construct, bool move, bool src_const);
    Func* compare_array_helper(Type* et);
    Func* three_way_array_helper(Type* et, int* category);
    UnorderedMap<Func*, int> three_way_cats_;
    Expr* new_expr(SrcLoc loc);
    void collect_unoverridden_pures(Type* t, Vec<Func*>& out, int depth);
    bool overrides_pure(Type* t, Func* p, int depth);
    Func* first_pure(Type* t);
    bool abstract_check_on() { return pure_seen_ || !in_runtime(); }
    void check_abstract(Type* t, u32 name, SrcLoc loc, Type* owner = nullptr, bool cast = false) {
        if (abstract_check_on()) check_abstract_class(t, name, loc, owner, cast);
    }
    void check_abstract_class(Type* t, u32 name, SrcLoc loc, Type* owner, bool cast);
    bool pure_seen_ = false;
    Expr* user_alloc(Type* t, const char* op, Vec<Expr*> args, SrcLoc loc, bool global = false);
    Expr* user_alloc_aligned(Type* t, const char* op, Vec<Expr*> args, SrcLoc loc, bool global = false);
    bool global_alloc_ = false;
    bool alloc_ops_ = false;
    bool alloc_scan_done_ = false;
    void predeclare_alloc_ops();
    bool aligned_alloc_lookup_ = false;
    Expr* new_init(Type* t, Expr* obj, Vec<Expr*>& args, Expr* list, SrcLoc loc, bool* by_ctor = nullptr,
                   bool forwarded = false);
    void dealloc_cands(Type* t, bool global, const char* op, Vec<Func*>& cands);
    void global_cands(u32 sym, Vec<Func*>& cands);
    Func* placement_delete(Type* t, bool global, Func* alloc, const char* op, const Vec<Expr*>& pargs);
    Expr* new_unwind_release(Type* t, Expr* mem, Expr* size, const char* op, bool global, SrcLoc loc,
                             bool nothrow = false, bool sized_first = false);
    u32 array_cookie(Type* t);
    Expr* array_bytes(Expr* n, i64 size, i64 header, SrcLoc loc);
    Expr* array_new(Type* t, Expr* n, SrcLoc loc, Expr* list = nullptr, bool zero = true, bool global = false, Expr* align = nullptr);
    Expr* new_list_elem(Type* t, Expr* el, Expr* a, Expr* list, SrcLoc loc, bool list_ctor);
    Expr* delete_expr(SrcLoc loc);
    Expr* class_release(Type* t, Expr* mem, Expr* dyn_size, bool is_array, bool global, SrcLoc loc);
    Expr* destroy_releasing(Var* pv, Var* raw, bool global, SrcLoc loc, Expr* rel = nullptr);
    Stmt* mk_stmt(StmtKind k, SrcLoc loc);
    Stmt* expr_stmt(Expr* e, SrcLoc loc);
    Stmt* decl_stmt(Var* v, SrcLoc loc) { Stmt* s = mk_stmt(StmtKind::Decl, loc); s->var = v; return s; }
    void temp_dtor(Var* t);
    Expr* flush_temps(usize mark) {
        if (temps_.size() <= mark && mark && !(fn_ && fn_->exc_first)) return nullptr;
        return flush_temps_slow(mark);
    }
    Expr* flush_temps_slow(usize mark);
    Expr* flush_inner_temps(usize mark);
    Expr* element_full_expr(Expr* e, usize mark);
    Expr* cond_temps(usize mark, Expr* c);
    Expr* arm_flags(Expr* sel, usize a0, usize a1, usize b0, usize b1);
    Expr* with_temps(usize mark, Expr* e);
    void register_live(Var* v);
    Stmt* destroy_var(Var* v);
    Expr* flat_array_call(Var* v, bool destroy, SrcLoc loc);
    Stmt* destroy_live(const LiveObj& o);
#if FTLC_CUDA
    Expr* vla_elems_call(Var* v, bool destroy, SrcLoc loc, i64 from = 0);
    Expr* vla_storage(Type* ty, u32 align, SrcLoc loc);
    Expr* vla_copy(Var* v, Expr* from, SrcLoc loc);
#else
    Expr* vla_elems_call(Var* v, bool destroy, SrcLoc loc);
#endif
    void emit_destroys(u32 above, bool pop, Vec<Stmt*>& out);
    Stmt* local_decl();
    struct LocalDeclarator {
        const DeclSpec& ds;
        Type*& ty;
        u8& cv;
        Expr*& init;
        Vec<Expr*>& args;
        bool& paren;
        usize spec_from;
        usize init_from, init_last;
        usize tmark, prv_mark;
        usize& arr_rb;
        Var* early;
        Stmt* group;
        Type*& auto_first;
        u32 name;
        SrcLoc loc;
        bool init_parens;
        bool c_const;
    };
    void finish_local(const LocalDeclarator& ld);
    u8 check_ref_rvalue(Type* ty, Expr* init, u8 dcv, bool scalar_only, SrcLoc dloc);
    void declared_type(const DeclSpec& ds, Type*& ty, u8& dcv, Expr*& init, Vec<Expr*>& args, bool& paren,
                       Type*& auto_first, u32 name, SrcLoc dloc, bool init_last, bool init_parens);
    void same_deduced(Type*& first, Type* t, SrcLoc at, StringView what);
    void check_placeholder_constraint(const DeclSpec& ds, Type* t);
    Var* add_local(u32 name, Type* ty, SrcLoc loc);
    Stmt* block();
#if FTLC_CUDA
    usize declarator_end(usize k, bool nested) const;
    bool declares_in_parens(usize k) const;
#endif
    bool starts_decl();
    Stmt* statement();
    Stmt* statement_scoped();
    [[gnu::noinline]] void c_block_edge(bool enter);
    Stmt* statement_inner();
    Stmt* list_expansion();
    void discarded_volatile_call(Stmt* s, usize e_from);
    Stmt* cond_decl_loop(Stmt* s, Stmt* init, Expr* c, u32 d0, SrcLoc loc);
    struct MoveSource {
        enum Kind { None, Local, Param, RRef } kind = None;
        Var* v = nullptr;
    };
    MoveSource move_source(Expr* e);
    Stmt* return_stmt(SrcLoc loc);
    __attribute__((noinline)) void mark_musttail_return(Expr* e, SrcLoc loc);
    struct ReturnSyntax {
        SrcLoc loc;
        usize e_from;
        bool parens;
        Var* id_var;
    };
    Stmt* finish_return(Expr* e, const ReturnSyntax& syntax);
    Stmt* jump_stmt(StmtKind kind, SrcLoc loc);
    bool continues_to(Stmt* s, u32 label);
    u32 for_cont_labels_ = 0;
    Stmt* range_for(Stmt* s, DeclSpec& ds, Type* decl_ty, u32 name, SrcLoc loc);
    Stmt* close_scope_after(Stmt* r, SrcLoc loc);
    void extend_range_temps(usize tmark);
    Stmt* range_for_over(Stmt* s, DeclSpec& ds, Type* decl_ty, u32 name, SrcLoc loc, Expr* range);
    Stmt* range_for_body(Stmt* s, DeclSpec& ds, Type* decl_ty, u32 name, Expr* el, bool elem_const, SrcLoc loc);
    Stmt* scoped_statement();
    Stmt* cond_body();
    Stmt* body_block();
#if FTLC_CUDA
#define FTL_SOFT_FAIL_STATE(X) \
    X(bool, qualified_call_) X(u8, conv_ref_) X(u32, vtmpl_open_n_) X(Type*, conv_alias_) X(Type*, qual_obj_) \
    X(QualSelf, qual_self_)
#else
#define FTL_SOFT_FAIL_STATE(X) X(bool, qualified_call_) X(u8, conv_ref_) X(Type*, conv_alias_) X(Type*, qual_obj_) X(QualSelf, qual_self_)
#endif
    struct SoftMark {
        SavedState st;
        SoftState soft;
        usize n_scopes, n_temps, n_queue, n_def, n_live, n_inst, n_pat, n_renamed, n_hidden, n_bodies, n_lazy;
        Vec<LambdaCtx*> lambdas;
#if FTLC_CUDA
        usize n_undo;
#endif
        jmp_buf jmp, *prev;
#define X(type, member) type saved_##member;
        FTL_SOFT_FAIL_STATE(X)
#undef X
#if !FTLC_CUDA
        usize n_undo;
#endif
    };
    void soft_enter(SoftMark& m) {
        note_user_pos();
        m.st = *this;
        m.n_scopes = scopes_.size(), m.n_temps = temps_.size(), m.n_queue = lazy_queue_.size();
        m.n_def = defining_.size();
        m.n_lazy = lazy_busy_.size();
        m.n_live = live_.size();
        m.n_inst = instantiating_.size(), m.n_pat = patterns_building_.size();
        if (!lambdas_.empty()) m.lambdas = lambdas_;
        m.soft = *this;
#define X(type, member) m.saved_##member = member;
        FTL_SOFT_FAIL_STATE(X)
#undef X
        m.n_renamed = renamed_toks_.size(), m.n_hidden = hidden_entries_.size(), m.n_bodies = outer_bodies_.size();
        m.n_undo = undo_log.n;
        m.prev = soft_jmp, soft_jmp = &m.jmp;
        ++soft_depth;
        sfinae_ = true;
        sfinae_fail_ = false;
        temps_floor_ = temps_.size();
    }
    bool soft_leave(SoftMark& m, bool ok, bool keep) {
        --soft_depth;
        soft_jmp = m.prev;
        undo_log.replay(m.n_undo);
        if (hidden_entries_.size() > m.n_hidden) unhide_entries(m.n_hidden);
        if (outer_bodies_.size() > m.n_bodies) leave_bodies(m.n_bodies);
        while (scopes_.size() > m.n_scopes) pop_scope();
        if (temps_.size() > m.n_temps) temps_.resize(m.n_temps);
        if (live_.size() > m.n_live) live_.resize(m.n_live);
        if (defining_.size() > m.n_def) defining_.resize(m.n_def);
        for (; lazy_busy_.size() > m.n_lazy; lazy_busy_.pop_back()) {
            auto [f, ret, g] = lazy_busy_.back();
            if (g) erase_if(g->inst, [f](const auto& kv) { return kv.second == f; });
#if FTLC_CUDA
            else {
                if (f->ty->base->is_aggregate() && !ret->is_aggregate()) {
                    f->params.erase(f->params.begin());
                    f->ty->params.erase(f->ty->params.begin());
                    f->hidden--;
                }
                f->body = nullptr, f->ty->base = ret, in_lazy_.erase(f);
            }
#else
            else f->body = nullptr, f->ty->base = ret, in_lazy_.erase(f);
#endif
        }
        if (instantiating_.size() > m.n_inst) instantiating_.resize(m.n_inst);
        if (patterns_building_.size() > m.n_pat) patterns_building_.resize(m.n_pat);
        if (m.lambdas.empty()) lambdas_.clear();
        else lambdas_ = std::move(m.lambdas);
        if (!(ok && keep) && lazy_queue_.size() != m.n_queue) {
            usize kept = m.n_queue;
            for (usize i = m.n_queue; i < lazy_queue_.size(); ++i) {
                Func* from = lazy_queue_[i]->queued_by;
                if (lazy_queue_[i]->body_use) lazy_queue_[kept++] = lazy_queue_[i];
                else {
                    lazy_queue_[i]->queued = false;
                    if (from && from->body) probe_callees_[from].push_back(lazy_queue_[i]), from->probe_from = true;
                }
            }
            lazy_queue_.resize(kept);
        }
        restore(m.st);
        static_cast<SoftState&>(*this) = m.soft;
#define X(type, member) member = m.saved_##member;
        if (!ok) { FTL_SOFT_FAIL_STATE(X) }
#undef X
        undo_renames(m.n_renamed);
        return ok;
    }
    void redeclared_in_body(u32 sym, SrcLoc loc);
    usize stmt_temp_mark_ = 0;
    Expr* stmt_expr_value_ = nullptr;
    Stmt* stmt_expr_tail(Stmt* s, usize mark, Var** keep);
    UnorderedSet<Func*> in_lazy_;
    struct LazyBusy {
        Func* f;
        Type* ret;
        GenericLambda* g;
    };
    Vec<LazyBusy> lazy_busy_;
    Vec<u32> pending_bindings_;
    Vec<Pair<const Stmt*, Vec<u32>>> range_bindings_;
    void bind_names(Var* obj, const Vec<u32>& written, Vec<Stmt*>& out, SrcLoc loc, bool global = false);
    UnorderedMap<u32, Vec<u32>> sb_rewritten_;
    const Vec<u32>* static_binding(usize at);
    Expr* sb_array_copy(Var* hidden, Expr* init, bool copy_init, SrcLoc loc);
    void extend_temp(Expr* x, usize tmark);
    Expr* temp_root(Expr* x, usize tmark);
    Vec<u32> binding_names();
    void expand_binding_pack(Vec<u32>& names, i64 elems);
    bool is_init_list(Type* t);
    Expr* make_init_list(Type* il_ty, Expr* list, SrcLoc loc);
    Type* template_list_param(TemplateDef* td, Expr* list);
    Expr* list_init(Type* cls, Expr* obj, Expr* list, SrcLoc loc, InitKind k = InitKind::List);
    Expr* no_explicit_ctor(Expr* c, Type* cls, SrcLoc loc);
    void no_explicit_default(Type* cls, SrcLoc loc);
    Expr* condition_or_decl(Stmt* s, bool decl_only = false);
    bool declares_condition() const;
    UnorderedMap<u32, Func*> array_helpers_;
};

}
}
