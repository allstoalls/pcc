// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "cuda/ptx/device.h"
#include "version.h"

#include <numeric>

namespace Ftl::Ptx {

enum class Space : u8 { Unknown, Generic, Global, Shared, Const, Local, Param };

inline const char* space_name(Space s) {
    switch (s) {
        case Space::Global: return ".global";
        case Space::Shared: return ".shared";
        case Space::Const: return ".const";
        case Space::Local: return ".local";
        case Space::Param: return ".param";
        default: return "";
    }
}

inline Space global_space(const Global& g) {
    switch (g.space) {
        case Cuda::Space::Shared:
        case Cuda::Space::SharedDynamic: return Space::Shared;
        case Cuda::Space::Const: return Space::Const;
        default: return Space::Global;
    }
}

inline u32 global_align(const Global& g) {
    const u32 a = max(g.align, 1u);
    if (g.space == Cuda::Space::SharedDynamic) return max(a, 16u);
    if (g.space != Cuda::Space::Shared || !g.size) return a;
    return max(a, g.size % 16 == 0 ? 16u : g.size % 8 == 0 ? 8u : 1u);
}

inline StringView unnumbered(StringView name) {
    const usize dot = name.find_last_not_of("0123456789");
    return dot != StringView::npos && dot && dot + 1 < name.size() && name[dot] == '.' ? name.substr(0, dot) : name;
}

struct Names {
    const Module& m;
    Vec<String> globals, strings;
    UnorderedMap<const Function*, String> funcs;
    Vec<Pair<const KernelInfo*, String>> kernels;
    UnorderedSet<String> used;
    UnorderedMap<const Function*, Vec<u8>> own_args;
    UnorderedSet<const Function*> recursive, to_recursion;
    bool leads(const Function* f) const { return recursive.contains(f) || to_recursion.contains(f); }

    explicit Names(const Module& mod) : m(mod) {
        for (const char* w : {"vprintf", "malloc", "free", "__assertfail", "func_retval0"}) used.insert(w);
        globals.resize(m.globals.size()), strings.resize(m.strings.size());
    }
    String unique(String n) {
        String base = n;
        for (int k = 1; !used.insert(n).second; ++k) n = base + "$" + std::to_string(k);
        return n;
    }
    static String variable(StringView n) {
        const StringView plain = unnumbered(n);
        return clean(plain) + (plain.size() < n.size() ? "$" : "");
    }
    static String clean(StringView n) {
        String s;
        for (char c : n) s += is_ident_char(c) ? c : c == ':' ? '_' : c == ' ' ? '_' : '$';
        if (s.empty() || !(is_ident_char(s[0]) || s[0] == '$') || (s[0] >= '0' && s[0] <= '9')) s.insert(0, "_");
        if (s[0] == '_' && s.size() == 1) s += "_";
        if (s.size() > 200) s = s.substr(0, 160) + "$" + std::to_string(fnv1a(s));
        return s;
    }
};

inline const char* register_prefix(Ty t) {
    switch (t) {
        case Ty::I64: return "%rd";
        case Ty::F32: return "%f";
        case Ty::F64: return "%fd";
        default: return "%r";
    }
}

inline const KernelInfo* link_of(const Module& m, const Function* f) {
    auto it = m.device_links.find(f);
    return it == m.device_links.end() ? nullptr : it->second;
}

inline const char* bits_suffix(Ty t) { return t == Ty::I64 || t == Ty::F64 ? "64" : "32"; }
inline const char* move_opcode(Ty t) {
    switch (t) {
        case Ty::I64: return "mov.b64";
        case Ty::F32: return "mov.f32";
        case Ty::F64: return "mov.f64";
        default: return "mov.b32";
    }
}

inline std::atomic<u32> needed_version = 0;
inline void need_version(u32 v) {
    u32 have = needed_version.load(std::memory_order_relaxed);
    while (have < v && !needed_version.compare_exchange_weak(have, v)) {}
}

inline String pick_name(u32 pick) { return std::format("__ftl_pick${:04x}", pick); }
inline String pool_name(StringView function) { return String(function) + "$doubles"; }
inline bool own_constant(StringView text) { return text.contains("__ftl_pick$") || text.contains("$doubles"); }

constexpr StringView limit_label = "ptx-limit:";
constexpr StringView call_label = "ptx-call:";
constexpr StringView config_label = "ptx-config:";
constexpr StringView launch_label = "ptx-launch:";
constexpr StringView pick_label = "ptx-pick:";
constexpr StringView error_label = "ptx-error:";
constexpr StringView result_label = "ptx-res";

struct StructureSize {
    u32 size = 0, align = 0;
};
inline StructureSize runtime_structure(char kind) {
    switch (kind) {
        case 'd': return {12, 4};
        case 'p': return {32, 8};
        case 'e': return {24, 8};
        default: return {};
    }
}

constexpr i64 max_copied_in_line = 512;

class Emitter {
   public:
    Emitter(const Module& m, Names& n, Function& f) : m_(m), names_(n), f_(f) {}
    const Vec<u32>& byte_picks() const { return byte_picks_; }
    String run();
    String linked_signature() const;
    String export_text();
    static bool public_itself(const Module& m, const Function& f);
    String function_signature();
    String kernel_signature();

   private:
    const Module& m_;
    Names& names_;
    Function& f_;
    String out_;
    Vec<Block*> order_;
    Vec<i32> loop_of_, loop_parent_;
    u32 stack_size_ = 0, stack_align_ = 1;
    Vec<u32> stack_offset_;
    Vec<i32> param_stack_offset_;
    Vec<u8> param_read_in_place_;
    static constexpr int predicates = 4;
    u32 register_count_[5] = {};
    u32 label_count_ = 0;
    u32 hidden_test_bit_ = 0;
    bool sharers_known_ = false;
    bool may_take_pooled_ = true;
    bool copies_ = false;
    UseLists users_;
    static usize id(const Inst* i) { return usize(i->id); }
    bool shared(const Inst* i) const { return !shares_loop_register_.empty() && shares_loop_register_[id(i)]; }
    static int register_class(Ty t) { return t == Ty::I64 ? 1 : t == Ty::F32 ? 2 : t == Ty::F64 ? 3 : 0; }
    String param(usize k) const { return names_.funcs.at(&f_) + "_param_" + std::to_string(k); }
    [[noreturn]] void unsupported(const Inst* i, const char* why) const {
        SrcLoc l{};
        if (id(i) < f_.lines.size() && f_.lines[id(i)]) l.line = f_.lines[id(i)] & ~body_line_flag;
        if (l.line) fatal(l, "%s (in device code, '%s')", why, f_.name.c_str());
        fatal("%s (in device code, '%s')", why, f_.name.c_str());
    }
    void line(StringView s) { out_ += '\t', out_ += s, out_ += ";\n"; }
    String fresh(Ty t) { return String(register_prefix(t)) + std::to_string(++register_count_[register_class(t)]); }
    String fresh_predicate() { return "%p" + std::to_string(++register_count_[predicates]); }
    const UseLists& users() {
        if (users_.start.empty()) users_.build(f_);
        return users_;
    }
    void mark(Vec<u8>& marks, const Inst* v) const {
        if (marks.empty()) marks.assign(usize(f_.next_id), 0);
        marks[id(v)] = 1;
    }
    String kernel_limits() const;
    String doubles_pool() const;
    String needed_addresses();
    String registers() const;
    static String class_parameter(u32 size, u32 align, const String& name);
    static String parameter(const KernelParam& p, Ty ty, const String& name);
    void copy_class(u32 size, u32 align, StringView load, const String& from, StringView store, const String& to);
    String kernel_limit(const Inst* i, u32& registers) const;
    void prepare();
    u32 reserve_stack(u32 size, u32 align);
    void plan_stack();
    void plan_params();
    void copy_params_to_stack();
    bool in_loop(const Block* b, i32 loop) const;
    Vec<Block*> reverse_post_order() const;
    void find_loops(const Vec<Block*>& rpo);
    void order_blocks();
    bool keeps_its_rounds(const Block* b) const;
    void emit_block(usize at);

    Vec<u8> boolean_, wants_predicate_, wants_register_, needed_;
    Vec<u32> switch_tests_;
    Vec<u8> tested_as_signed_;
    struct ScaledIndex {
        const Inst *index, *shift;
        i64 scale;
        i32 variable;
        bool written;
        bool operator==(const ScaledIndex&) const = default;
    };
    Vec<u8> hidden_scale_;
    Vec<u8> spelled_negation_;
    Vec<u8> parted_;
    String parting_zero_;
    Vec<u8> fused_;
    Vec<u32> operand_uses_;
    UnorderedSet<const Block*> hidden_tests_;
    Vec<u8> bits_read_;
    static bool makes_boolean(const Inst* i, const Vec<u8>& known);
    static bool compares_booleans(const Inst* i, const Vec<u8>& known);
    static bool tests_boolean(const Inst* i, const Vec<u8>& known);
    void plan_booleans();
    void count_switch_tests();
    void flip_twins();
    void hide_shared_scales();
    bool has_hidden_scale(const Inst* i) const { return !hidden_scale_.empty() && hidden_scale_[id(i)]; }
    static const Inst* without_extension(const Inst* v);
    static i64 power_of_two(const Inst* i);
    static bool alike(const Inst* a, const Inst* b, int depth = 0);
    void spell_negations();
    static const Inst* original(const Inst* v);
    static bool extreme(const Inst* i);
    static bool may_be_negation(const Inst* v, int depth = 0, bool in_phi = false);
    void part_extremes();
    bool fuses_with_sum(const Inst* m, const Inst* i, usize k) const;
    void plan_fusion();
    u32 operand_uses(const Inst* v);
    bool fused(const Inst* i) const { return !fused_.empty() && fused_[id(i)]; }
    const Inst* fused_product(const Inst* i, usize* at = nullptr) const;
    bool repeat_index(const Inst* x, const Block* block) const;
    template <class Read>
    void each_read(const Inst* i, Read read) const {
        for (usize k = 0; k < i->ops.size(); ++k) {
            read(i->ops[k], k);
            if (!is_literal(i->ops[k]) && fused(i->ops[k]))
                for (const Inst* o : i->ops[k]->ops) read(o, k);
        }
    }
    static bool pure_text(const Inst* i) {
        return i->op == Op::Call && i->callee->ptx && (i->callee->attrs & (FnAttr::Const | FnAttr::Pure));
    }
    void mark_needed();
    static u32 divisor_of_high_product(const Inst* i);
    static const Inst* inverse_root(const Inst* i);
    void find_hidden_tests();
    bool bits_read(const Inst* number);
    bool read_by_negation(const Inst* i);
    bool only_added(const Inst* i);

    Vec<i32> register_, predicate_;
    Vec<u8> shares_loop_register_;
    UnorderedMap<i64, Vec<const Inst*>> sharers_;
    struct LoopPhi {
        const Inst *phi, *next;
        const Block* latch;
        i32 loop;
        usize at;
    };
    struct PhiValues;
    static bool writes_early(const Inst* i);
    Vec<LoopPhi> loop_phis(Vec<i32>& phi_of) const;
    void share_loop_registers();
    bool writes_last(const Inst* v) const;
    bool find_phi_values(PhiValues& values) const;
    void join_phi_registers();
    std::span<const Inst* const> sharers(const Inst* v);

    Vec<Space> space_;
    Vec<u8> widened_;
    struct Address {
        Space space;
        String text;
    };
    std::optional<AliasInfo> alias_;
    Space known_space(const Inst* v) const { return is_literal(v) ? Space::Generic : space_[id(v)]; }
    Space fixed_space(const Inst* i) const;
    bool global_pointer(const Inst* i) const;
    bool stores_near_addresses() const;
    static bool only_high_bits(const Inst* v);
    bool holds_address(const Inst* v) const;
    using AddressCounts = std::array<int, usize(Space::Param) + 1>;
    bool holds_address(const Inst* v, UnorderedSet<const Inst*>& joins) const;
    void count_addresses(const Inst* v, int sign, AddressCounts& n, int depth, UnorderedSet<const Inst*>& joins) const;
    Space sum_space(const Inst* i) const;
    Space joined_space(const Inst* i) const;
    Space space_of(const Inst* i, bool far_pointers) const;
    void infer_spaces();
    bool widened(const Inst* v) const { return !is_literal(v) && widened_[id(v)] && space_[id(v)] > Space::Generic; }
    bool widens(const Inst* i) const;
    const Inst* without_offset(const Inst* a, i64& offset) const;
    const Inst* address_base(const Inst* a) const;
    const Inst* short_base(const Inst* b) const;
    Address address(const Inst* a, i64 extra = 0, bool written = false);
    static String plus_offset(i64 off);
    static const char* space_suffix(Space s) { return s > Space::Generic ? space_name(s) : ""; }
    static const char* volatile_suffix(Space s);
    static const char* streaming_suffix(const Inst* i, Space s);
    const char* constant_suffix(const Inst* i, Space s);
    String load_suffixes(const Inst* i, Space s);
    static const char* scope_suffix(Space s) { return s == Space::Shared ? ".cta" : ".sys"; }
    static const char* memory_type(Ty m, bool sign);

    struct Vector {
        Vec<const Inst*> lane;
        const Inst *at = nullptr, *address = nullptr;
        usize pos = 0;
    };
    Vec<Vector> vectors_;
    Vec<i32> vector_of_;
    struct Place {
        const Inst* base;
        i64 off;
    };
    struct Access {
        const Inst* i;
        Place p;
        usize at;
        u64 align;
    };
    mutable Vec<const Inst*> phis_in_progress_;
    bool apart(const Access& a, const Access& b, const Residues& facts) const;
    i32 vector_index(const Inst* i) const { return vector_of_.empty() ? -1 : vector_of_[id(i)]; }
    Place place(const Inst* a) const;
    static const Inst* variable_of(const Inst* v);
    static bool vector_element(const Inst* i);
    static u32 slot_align(const Inst* a) { return max<u32>(u32(a->align()), a->imm >= 16 ? 16 : a->imm >= 8 ? 8 : 1); }
    u64 value_align(const Inst* v, int depth) const;
    u64 known_align(const Inst* i, const Place& p, const Residues& facts) const;
    void plan_vectors();
    void join_accesses(Vec<Access>& v, bool load);
    usize join_at(const Vec<Access>& v, usize k, u32 lanes, bool load);
    static StringView conversion_to_half(const Inst* v);
    void fuse_conversions(const Vector& g);
    static const Inst* whole_value(const Vector& g);
    static String braced_list(const Vec<String>& names);
    void store_halves(const Vector& g, Vec<String>& values, const Address& to);
    void load_halves(const Vector& g, const Vec<String>& results, const Address& from);
    void vector_access(const Vector& g);

    Vec<u32> byte_picks_;
    UnorderedMap<u32, String> byte_pick_registers_;
    Vec<u64> pooled_doubles_;
    UnorderedMap<u64, String> pooled_registers_;
    static String float_literal(f32 number);
    static String float_literal(f64 number);
    static String literal(const Inst* i);
    static bool is_literal(const Inst* i) { return i->op == Op::Const || i->op == Op::FConst; }
    String reg(const Inst* i);
    String predicate_register(const Inst* i);
    String use(const Inst* v) { return widened(v) ? raw(v) : generic(v); }
    String generic(const Inst* v);
    String raw(const Inst* v);
    String in_space(const Inst* v, Space want);
    String as_register(const Inst* v);
    String as_predicate(const Inst* c);
    void against_zero(const String& p, const Inst* v, bool zero);
    String pooled(const Inst* v);
    void pick_bytes(const String& to, const String& a, const String& b, u32 pick);
    void low_bits(const Inst* i, bool byte);
    bool read_as_unsigned_float(const Inst* i);
    bool widened_from_less(const Inst* v, i64 n);
    bool middle_byte(const Inst* i, bool sign);
    String shift_amount(const Inst* n);
    String stack_base();
    String hidden_zero();
    void make_own(const String& r, Ty ty);

    Vec<const Inst*> moved_early_;
    static bool has_phis(const Block* b) { return !b->insts.empty() && b->insts[0]->op == Op::Phi; }
    bool has_value(const Inst* phi, const Inst* v) const;
    bool needs_moves(const Block* from, const Block* to) const;
    void phi_moves(const Block* from, const Block* to);
    void counters_first(const Block* from, const Block* to, const Block* other);
    bool read_only_in(const Inst* v, i32 loop, const Block* from, const Block* other, int depth);
    bool moves_first(const Block* from, const Block* to, const Block* other);
    bool moves_shared(const Block* b) const;
    String label(const Block* b) const { return "$L" + std::to_string(b->id); }
    void jump(const Block* from, const Block* to, const Block* next);
    bool asks_for_registers() const;
    String hide_test(const String& p);
    void branch_if(const String& p, const Block* to);
    void conditional_branch(const Block* b, const Inst* i, const Block* next);
    void move_on_both_ways(const Block* b, const String& p, const Block* next);
    void emit_terminator(const Block* b, const Inst* i, const Block* next);

    void sum(const Inst* i);
    void multiply(const Inst* i);
    bool multiply_specially(const Inst* i);
    void high_product(const Inst* i);
    void negate(const Inst* i);
    void logic(const Inst* i);
    void shift_left(const Inst* i);
    void shift(const Inst* i, const char* op);
    void rotate_left(const Inst* i);
    void reverse_bytes(const Inst* i);
    void count_bits(const Inst* i);
    void float_extreme(const Inst* i);
    void divide(const Inst* i);
    void reciprocal(const Inst* i);
    void sum_of_product(const Inst* i, const Inst* m, usize k);
    void fused_multiply_add(const Inst* i, const Inst* m, usize k);
    static bool is_wide_multiply(const Inst* i, const Inst** second);
    bool wide_multiply(const Inst* i);
    static Inst constant_factor(const Inst* m);
    bool may_be_split(const Inst* x, const Inst* y) const;
    bool read_as_given(const Inst* i) const;
    bool step_in_halves(const Inst* m, const Inst* sum) const;
    bool multiply_halves(const Inst* i);
    void product_in_halves(const String& r, const Inst* x, const Inst* y, const Inst* added);
    void hidden_shift(const Inst* i);
    static bool parts_of_rotation(const Inst* a, const Inst* b);
    void spell_negation(const Inst* i, const Inst* x);
    void part_extreme(const Inst* i);
    bool divide_by_constant(const Inst* i);
    void overflow_test(const Inst* i);

    void define_number(const Inst* i, const String& p);
    bool compare_magnitude(const Inst* i, const String& p);
    bool compare_booleans(const Inst* i, const String& p);
    bool compare_with_constant(const Inst* i, const String& p);
    void compare_as_signed(const Inst* i, const String& p);
    static String comparison(Op op, Ty ty);
    static const char* unordered_opposite(Op op);
    void emit_compare(const Inst* i);

    void instruction(const Inst* destination, StringView opcode, std::initializer_list<StringView> operands);
    void binary(const Inst* i, StringView op) { instruction(i, op, {use(i->ops[0]), use(i->ops[1])}); }
    void unary(const Inst* i, StringView op) { instruction(i, op, {as_register(i->ops[0])}); }
    void float_binary(const Inst* i, const char* op, const char* round);
    const char* rounding_suffix() const { return Cuda::function_rules.contract ? "" : ".rn"; }
    static const char* ftz_suffix(Ty t) { return Cuda::function_rules.ftz && t == Ty::F32 ? ".ftz" : ""; }
    static String float_type(Ty t) { return String(ftz_suffix(t)) + (t == Ty::F32 ? ".f32" : ".f64"); }
    void copy_memory(const Inst* dst, const Inst* src, u64 bytes, u32 align);
    void copy_in_loop(const Inst* dst, const Inst* src, u64 bytes, u32 step);
    void read_argument(const Inst* i);
    void load(const Inst* i);
    void store(const Inst* i);
    void copy_value(const Inst* i);
    void select(const Inst* i);
    void widen(const Inst* i, bool sign);
    void widen_low_bits(const Inst* i, bool byte);
    void integer_to_float(const Inst* i, bool sign);
    void float_to_integer(const Inst* i);
    static const char* float_conversion(Ty from, Ty to);
    void emit(const Inst* i);

    void changed_value(AsmOp k, const String& bits, const String& to, const String& from, const String& v);
    void return_old(const Inst* i, const String& old, i64 w);
    void atomic_on_stack(const Inst* i, AsmOp k, i64 w);
    void atomic_loop(const Inst* i, AsmOp k, i64 w);
    static i64 memory_order(const Inst* i);
    static bool ordered(const Inst* i) { return memory_order(i) > 0; }
    void fence_before(const Inst* i);
    String narrow_value(const Inst* v, i64 w);
    void read_modify_write(const Inst* i, AsmOp k);
    static String access_opcode(const Inst* i, const char* op, const char* ordered_op, Space s, Ty value);
    void atomic_load(const Inst* i);
    void atomic_store(const Inst* i);
    void emit_atomic(const Inst* i);

    UnorderedMap<const Inst*, Vec<String>> extra_results_;
    static constexpr usize launch_shared_memory = 6, launch_stream = 7;
    Vec<String> launch_config_;
    String pass(usize k, const char* bits, const String& value);
    void emit_call(const Inst* i);
    void linked_call(const KernelInfo& callee, const Vec<Pair<String, Ty>>& args, const String& result, Ty t);
    void assert_fail(const Inst* i);
    void expand_text(const Inst* i, StringView text);
    void read_extra_result(const Inst* i, StringView number);
    void fill_in(const Inst* i, StringView kinds, StringView text);
    void check_needs(const Inst* i, StringView text);
    String kernel_address(const KernelInfo* k);
    String kernel_address(const Inst* p);
    void pass_structure(const String& name, const String& at, u32 size, u32 align);
    void runtime_call(const Inst* i, StringView text);
    void configure_launch(const Inst* i);
    void launch_registers();
    void launch(const Inst* i);
    void fill_parameter_buffer(const KernelInfo& kernel, const Vec<String>& args, const String& buffer);
};

}
