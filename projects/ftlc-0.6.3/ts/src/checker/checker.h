// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
struct RecursionId {
    P<const void> value{};
    bool operator==(const RecursionId&) const = default;
    u32 bit() const { return u32(1) << (value.v * 0x9e3779b1u >> 27); }
};

struct StackedType {
    P<Type> t{};
    RecursionId identity{};
    u32 parts = ~u32(0);
    StackedType() = default;
    StackedType(Type* t);
};

struct PropertyFilter {
    SymbolMap* members{};
    bool usable = false;
};

using MatchedProperties = List<Tup2<const char*, Symbol*>, 16>;
template <class T> struct OrderedSet {
    HashMap<T, Unit> values_by_key{};
    Slice<T> values{};
    bool contains(T value);
    void add(T value);
    bool replace(T old_value, T new_value);
};

struct TemporaryTypeSet : OrderedSet<Type*> {
    Array<Type*, 16> inline_{};
    P<TemporaryTypeSet> next{};
};

struct PropertyCount {
    Str name{};
    i32 count{};
    P<Symbol> property{};
};

struct FeatureMapEntry {
    Str lib{};
    Slice<Str> props{};
};

struct DiagnosticDetails {
    Message* message{};
    Slice<Any> args{};
};

struct TypeResolution {
    Any target{};
    TypeSystemPropertyName property_name{};
    bool result{};
};

struct ContextualInfo {
    P<Node> node{};
    P<Type> t{};
    bool is_cache{};
    bool is_final{};
    bool has_apparent_type{};
    Tristate is_const_context{};
    P<Type> apparent_type{};
    u64 open_work{};
};

struct InferenceContextInfo {
    P<Node> node{};
    P<InferenceContext> context{};
};

struct EnumLiteralKey {
    P<Symbol> enum_symbol{};
    Any value{};
    bool operator==(const EnumLiteralKey&) const = default;
    u64 hash() const { return hash_all(enum_symbol, value); }
};

struct EnumRelationKey {
    SymbolId source_id{};
    SymbolId target_id{};
    bool operator==(const EnumRelationKey&) const = default;
    u64 hash() const { return hash_all(source_id, target_id); }
};

struct SuggestionKey {
    SymbolMap* symbols{};
    Str name{};
    SymbolFlags meaning{};
    bool operator==(const SuggestionKey&) const = default;
    u64 hash() const { return mix_hash(mix_hash(hash_of(symbols), hash_of(name)), u64(meaning)); }
};

struct CachedTypeKey {
    CachedTypeKind kind{};
    TypeId type_id{};
    bool operator==(const CachedTypeKey&) const = default;
    u64 hash() const { return hash_all(kind, type_id); }
};

struct NarrowedTypeKey {
    P<Type> t{};
    P<Type> candidate{};
    bool assume_true{};
    bool check_derived{};
    bool operator==(const NarrowedTypeKey&) const = default;
    u64 hash() const { return hash_all(t, candidate, assume_true, check_derived); }
};

struct CacheHashKey {
    u32 a = 0, b = 0, c = 0;
    CacheHashKey() = default;
    CacheHashKey(const Xxh3::Uint128& k) : a(u32(k.lo)), b(u32(k.lo >> 32)), c(u32(k.hi)) {}
    bool operator==(const CacheHashKey&) const = default;
    u64 hash() const { return u64(b) << 32 | a; }
    bool is_zero();
};

}
template <class V> struct HashMap<Checker::CacheHashKey, V> : FlatMap<Checker::CacheHashKey, V> {
    using FlatMap<Checker::CacheHashKey, V>::FlatMap;
};

template <class V> struct HashMap<Checker::CachedTypeKey, V> : FlatMap<Checker::CachedTypeKey, V> {
    using FlatMap<Checker::CachedTypeKey, V>::FlatMap;
};

namespace Checker {
struct UnionOfUnionKey {
    TypeId id1{};
    TypeId id2{};
    UnionReduction r{};
    CacheHashKey a{};
    bool operator==(const UnionOfUnionKey&) const = default;
    u64 hash() const { return hash_all(id1, id2, r, a); }
};

struct CachedSignatureKey {
    P<Signature> sig{};
    CacheHashKey key{};
    bool operator==(const CachedSignatureKey&) const = default;
    u64 hash() const { return hash_all(sig, key); }
};

struct StringMappingKey {
    P<Symbol> s{};
    P<Type> t{};
    bool operator==(const StringMappingKey&) const = default;
    u64 hash() const { return hash_all(s, t); }
};

struct AssignmentReducedKey {
    TypeId id1{};
    TypeId id2{};
    bool operator==(const AssignmentReducedKey&) const = default;
    u64 hash() const { return hash_all(id1, id2); }
};

struct DiscriminatedContextualTypeKey {
    NodeId node_id{};
    TypeId type_id{};
    bool operator==(const DiscriminatedContextualTypeKey&) const = default;
    u64 hash() const { return hash_all(node_id, type_id); }
};

struct InstantiationExpressionKey {
    NodeId node_id{};
    TypeId type_id{};
    bool operator==(const InstantiationExpressionKey&) const = default;
    u64 hash() const { return hash_all(node_id, type_id); }
};

struct SubstitutionTypeKey {
    TypeId base_id{};
    TypeId constraint_id{};
    bool operator==(const SubstitutionTypeKey&) const = default;
    u64 hash() const { return hash_all(base_id, constraint_id); }
};

struct ReverseMappedTypeKey {
    TypeId source_id{};
    TypeId target_id{};
    TypeId constraint_id{};
    bool operator==(const ReverseMappedTypeKey&) const = default;
    u64 hash() const { return hash_all(source_id, target_id, constraint_id); }
};

struct IterationTypesKey {
    TypeId type_id{};
    IterationUse use{};
    bool operator==(const IterationTypesKey&) const = default;
    u64 hash() const { return hash_all(type_id, use); }
};

struct PropertiesTypesKey {
    TypeId type_id{};
    TypeFlags include{};
    bool include_origin{};
    bool operator==(const PropertiesTypesKey&) const = default;
    u64 hash() const { return hash_all(type_id, include, include_origin); }
};

struct NonExistentPropertyKey {
    P<Node> prop_node{};
    P<Type> containing_type{};
    bool is_unchecked_js{};
    bool operator==(const NonExistentPropertyKey&) const = default;
    u64 hash() const { return hash_all(prop_node, containing_type, is_unchecked_js); }
};

struct FlowLoopKey {
    P<FlowNode> flow_node{};
    CacheHashKey ref_key{};
    bool operator==(const FlowLoopKey&) const = default;
    u64 hash() const { return hash_all(flow_node, ref_key); }
};

struct FlowStateKey {
    P<FlowNode> flow_node{};
    u64 state{};
    bool operator==(const FlowStateKey&) const = default;
    u64 hash() const { return hash_all(flow_node, state); }
};

struct KnownFlowType {
    P<Type> t{};
    int depth{};
};

struct FlowLoopInfo {
    FlowLoopKey key{};
    Slice<Type*> types{};
};

struct TypeMapper {
    TypeMapperKind kind_{};
    Type* map(Type* t);
    SLOW Type* map_with_parts(Type* t);
    SLOW Type* map_other(Type* t);
    TypeMapperKind kind() { return kind_; }
    bool maps_this_only();
};

struct TypeMapperBase : TypeMapper {};
struct CheckerRef {
    static inline Checker* all[256];
    u8 i = 0;
    operator Checker*() const { return all[i]; }
    Checker* operator->() const { return all[i]; }
};

struct alignas(8) InferenceTypeMapper : TypeMapperBase {
    bool fixing{};
    CheckerRef c{};
    P<InferenceContext> n{};
    Type* map(Type* t);
};

struct InferenceContext {
    Arr<InferenceInfo*> inferences{};
    P<Signature> signature{};
    InferenceFlags flags{};
    TypeComparer compare_types{};
    P<TypeMapper> mapper{};
    P<TypeMapper> non_fixing_mapper{};
    P<TypeMapper> return_mapper{};
    P<TypeMapper> outer_return_mapper{};
    Arr<Type*> inferred_type_parameters{};
    P<Slice<IntraExpressionInferenceSite>> intra_expression_inference_sites{};
    Array<InferenceTypeMapper, 2> mapper_storage{};
};

struct InferenceInfo {
    P<Type> type_parameter{};
    Arr<Type*> candidates{};
    Arr<Type*> contra_candidates{};
    P<Type> inferred_type{};
    InferencePriority priority{};
    bool top_level{};
    bool is_fixed{};
    int implied_arity{};
};

struct IntraExpressionInferenceSite {
    P<Node> node{};
    P<Type> t{};
};

struct IterationTypes {
    P<Type> yield_type{};
    P<Type> return_type{};
    P<Type> next_type{};
    bool has_types() { return yield_type || return_type || next_type; }
    Type* get_type(IterationTypeKind type_kind);
};

struct IterationTypesResolver {
    Str iterator_symbol_name{};
    Func<Type*()> get_global_iterator_type{};
    Func<Type*()> get_global_iterable_type{};
    Func<Type*()> get_global_iterable_type_checked{};
    Func<Type*()> get_global_iterable_iterator_type{};
    Func<Type*()> get_global_iterable_iterator_type_checked{};
    Func<Type*()> get_global_iterator_object_type{};
    Func<Type*()> get_global_generator_type{};
    Func<Slice<Type*>()> get_global_builtin_iterator_types{};
    Func<Type*(Type*, Node*)> resolve_iteration_type{};
    Message* must_have_a_next_method_diagnostic{};
    Message* must_be_a_method_diagnostic{};
    Message* must_have_a_value_diagnostic{};
    IterationTypes get_resolved_iteration_types(Type* yield_type, Type* return_type, Type* next_type);
};

struct WideningContext {
    P<WideningContext> parent{};
    Str property_name{};
    Slice<Type*> siblings{};
    Slice<Symbol*> resolved_properties{};
    bool has_properties{};
    HashMap<Str, WideningContext*> child_contexts{};
    HashMap<Type*, Type*> widened_types{};
    WideningContext* get_child_context(Str property_name);
};

struct VarianceStackEntry {
    P<Symbol> symbol{};
    Slice<Type*> type_parameters{};
};

struct ResolvingObjectType {
    P<Type> t{};
    P<TypeMapper> mapper{};
    Slice<Type*> base_types{};
    P<SymbolMap> resolved_members{};
};

struct Signature {
    SignatureId id{};
    SignatureFlags flags{};
    i32 min_argument_count{};
    i32 resolved_min_argument_count{};
    P<Node> declaration_{};
    Arr<Symbol*> parameters{};
    P<Type> resolved_return_type{};
    P<Signature> target{};
    P<TypeMapper> mapper{};
    P<SignatureExtra> extra{};
    SignatureExtra* ensure_extra(Checker* c);
    void set_type_parameters(Checker* c, Slice<Type*> types);
    void set_this_parameter(Checker* c, Symbol* parameter);
    TypePredicate* get_resolved_type_predicate(Checker* c);
    void set_resolved_type_predicate(Checker* c, TypePredicate* predicate);
    CompositeSignature* get_composite() { return extra ? +extra->composite : nullptr; }
    void set_composite(Checker* c, CompositeSignature* composite);
    Type* get_isolated_signature_type() { return extra ? +extra->isolated_signature_type : nullptr; }
    Slice<Type*> type_parameters() { return extra ? Slice<Type*>(extra->type_parameters) : nullptr; }
    Node* declaration() { return declaration_; }
    Symbol* this_parameter() { return extra ? +extra->this_parameter : nullptr; }
};

struct SignatureExtra {
    Arr<Type*> type_parameters{};
    P<Symbol> this_parameter{};
    P<TypePredicate> resolved_type_predicate{};
    P<Type> isolated_signature_type{};
    P<CompositeSignature> composite{};
};

struct IndexInfo {
    P<Type> key_type{};
    P<Type> value_type{};
    bool is_readonly{};
    P<Node> declaration{};
    P<Symbol> index_symbol{};
    Slice<Node*> components{};
};

struct Type {
    TypeFlags flags_{};
    ObjectFlags object_flags_{};
    TypeId id{};
    TypeKind kind{};
    bool long_inference{};
    bool kept_inference{};
    CheckerRef checker{};
    P<Symbol> symbol_{};
    P<TypeAlias> alias{};
    TypeFlags flags() { return flags_; }
    ObjectFlags object_flags() { return object_flags_; }
    IntrinsicType* as_intrinsic_type() { return cast_type<IntrinsicType>(this, TypeKindIntrinsic); }
    LiteralType* as_literal_type() { return cast_type<LiteralType>(this, TypeKindLiteral); }
    UniqueESSymbolType* as_unique_es_symbol_type();
    TupleType* as_tuple_type() { return cast_type<TupleType>(this, TypeKindTuple); }
    InstantiationExpressionType* as_instantiation_expression_type();
    MappedType* as_mapped_type() { return cast_type<MappedType>(this, TypeKindMapped); }
    ReverseMappedType* as_reverse_mapped_type() { return cast_type<ReverseMappedType>(this, TypeKindReverseMapped); }
    EvolvingArrayType* as_evolving_array_type() { return cast_type<EvolvingArrayType>(this, TypeKindEvolvingArray); }
    TypeParameter* as_type_parameter() { return cast_type<TypeParameter>(this, TypeKindTypeParameter); }
    UnionType* as_union_type() { return cast_type<UnionType>(this, TypeKindUnion); }
    IntersectionType* as_intersection_type() { return cast_type<IntersectionType>(this, TypeKindIntersection); }
    IndexType* as_index_type() { return cast_type<IndexType>(this, TypeKindIndex); }
    IndexedAccessType* as_indexed_access_type() { return cast_type<IndexedAccessType>(this, TypeKindIndexedAccess); }
    TemplateLiteralType* as_template_literal_type();
    StringMappingType* as_string_mapping_type() { return cast_type<StringMappingType>(this, TypeKindStringMapping); }
    SubstitutionType* as_substitution_type() { return cast_type<SubstitutionType>(this, TypeKindSubstitution); }
    ConditionalType* as_conditional_type() { return cast_type<ConditionalType>(this, TypeKindConditional); }
    ConstrainedType* as_constrained_type();
    StructuredType* as_structured_type();
    ObjectType* as_object_type();
    TypeReference* as_type_reference();
    InterfaceType* as_interface_type();
    UnionOrIntersectionType* as_union_or_intersection_type();
    Slice<Type*> distributed();
    INLINE Type* target() { return flags_ & TypeFlagsObject ? as_object_type()->target_.get() : other_target(); }
    SLOW Type* other_target();
    TypeMapper* mapper();
    SLOW TypeMapper* other_mapper();
    Slice<Type*> types();
    InterfaceType* target_interface_type() { return as_type_reference()->target_->as_interface_type(); }
    TupleType* target_tuple_type() { return as_type_reference()->target_->as_tuple_type(); }
    Symbol* symbol() { return symbol_; }
};

struct TypeBase : Type {
    Type* as_type() { return &static_cast<Type&>(*this); }
};

struct LiteralType : TypeBase {
    Any value{};
    P<Type> fresh_type{};
    P<Type> regular_type{};
};

struct ConstrainedType : TypeBase {
    P<Type> resolved_base_constraint{};
};

struct StructuredType : ConstrainedType {
    P<SymbolMap> members{};
    Arr<Symbol*> properties{};
    P<StructuredTypeExtra> extra{};
    StructuredType* as_structured_type() { return this; }
    Slice<Signature*> call_signatures();
    Slice<Signature*> construct_signatures();
    SymbolMap* member_names();
    Symbol* get_member(Str name);
    Symbol* get_member_at(int index);
    bool has_member(Str name);
    SymbolMap* get_members();
    Symbol* get_property_at(int index);
    Slice<Symbol*> get_properties();
    bool has_properties();
    LazyState* get_lazy_state();
    Slice<Signature*> get_signatures() { return extra ? Slice<Signature*>(extra->signatures) : nullptr; }
    Slice<IndexInfo*> get_index_infos() { return extra ? Slice<IndexInfo*>(extra->index_infos) : nullptr; }
    StructuredTypeExtra* ensure_extra();
};

struct ObjectType : StructuredType {
    P<Type> target_{};
    P<TypeMapper> mapper_{};
    HashMap<CacheHashKey, Type*> instantiations{};
};

struct TypeReference : ObjectType {
    P<Node> node{};
    Arr<Type*> resolved_type_arguments{};
    P<LazyState> lazy{};
};

struct InterfaceType : TypeReference {
    Arr<Type*> all_type_parameters{};
    int outer_type_parameter_count{};
    P<Type> this_type{};
    bool base_types_resolved{};
    bool declared_members_resolved{};
    P<Type> resolved_base_constructor_type{};
    Arr<Type*> resolved_base_types{};
    P<SymbolMap> declared_members{};
    Arr<Signature*> declared_call_signatures{};
    Arr<Signature*> declared_construct_signatures{};
    Arr<IndexInfo*> declared_index_infos{};
    Slice<Type*> outer_type_parameters();
    Slice<Type*> local_type_parameters();
    Slice<Type*> type_parameters();
};

struct MappedType : ObjectType {
    P<MappedTypeNode> declaration{};
    P<Type> type_parameter{};
    P<Type> constraint_type{};
    P<Type> name_type{};
    P<Type> template_type{};
    P<Type> modifiers_type{};
    P<Type> resolved_apparent_type{};
    bool contains_error{};
};

struct UnionOrIntersectionType : StructuredType {
    Arr<Type*> types_{};
    TypeFlags flags_within{};
    P<SymbolMap> property_cache{};
    P<SymbolMap> property_cache_without_function_property_augment{};
    Arr<Symbol*> resolved_properties{};
};

struct UnionType : UnionOrIntersectionType {
    P<Type> resolved_reduced_type{};
    P<Type> regular_type{};
    P<Type> origin{};
    Str key_property_name{};
    bool no_subtypes{};
    HashMap<Type*, Type*> constituent_map{};
};

struct IntersectionType : UnionOrIntersectionType {
    P<Type> resolved_apparent_type{};
    P<Type> unique_literal_filled_instantiation{};
};

struct TypeParameter : ConstrainedType {
    P<Type> constraint{};
    P<Type> target_{};
    P<TypeMapper> mapper_{};
    bool is_this_type{};
    bool is_distributed{};
    P<Type> resolved_default_type{};
    P<Type> distributed_type{};
};

struct IndexedAccessType : ConstrainedType {
    P<Type> object_type{};
    P<Type> index_type{};
    AccessFlags access_flags{};
    P<Type> resolved_constraint{};
};

struct ConditionalType : ConstrainedType {
    P<ConditionalRoot> root{};
    P<Type> check_type{};
    P<Type> extends_type{};
    P<Type> resolved_true_type{};
    P<Type> resolved_false_type{};
    P<Type> resolved_inferred_true_type{};
    P<Type> resolved_default_constraint{};
    P<Type> resolved_constraint_of_distributive{};
    P<TypeMapper> mapper_{};
    P<TypeMapper> combined_mapper{};
};

struct MappedSymbolLinks;

struct ValueSymbolExtra {
    P<MappedSymbolLinks> mapped{};
    P<Type> write_type{};
    P<Type> name_type{};
    P<Type> containing_type{};
};

struct StructuredTypeExtra {
    Arr<Signature*> signatures{};
    int call_signature_count{};
    Arr<IndexInfo*> index_infos{};
    P<Type> object_type_without_abstract_construct_signatures{};
};

struct LazyState {
    P<MemberLayout> layout{};
    P<TypeMapper> mapper{};
    Arr<Type*> base_types{};
    bool properties_resolved{};
};

struct BaseMember {
    i32 base{};
    i32 index{};
};

struct MemberLayout {
    u32 id{};
    P<SymbolMap> members{};
    Arr<BaseMember> bases{};
    Arr<Symbol*> layout_properties{};
};

struct MappedSymbolLinkStore {
    MappedSymbolLinks* get(Checker* c, Symbol* symbol);
    bool has(Checker* c, Symbol* symbol);
};

template <class V> struct SymbolLinkStore {
    using R = Stored<V>*;
    SymbolIdGenerator gen{};
    LinkStore<u64, V> links{};
    PagedLinkStore<V> pages{};
    R get(Symbol* symbol);
    COLD R first(Symbol* symbol);
    R known(Symbol* symbol);
    bool has(Symbol* symbol);
    R try_get(Symbol* symbol);
};

struct NodeLinks {
    NodeCheckFlags flags{};
    Tristate declaration_requires_scope_change{};
    bool has_reported_statement_in_ambient_context{};
};

template <class V> struct NodeLinkStore {
    using R = Stored<V>*;
    NodeIdGenerator gen{};
    LinkStore<u64, V> links{};
    PagedLinkStore<V> pages{};
    R get(Node* node);
    COLD R first(Node* node);
    bool has(Node* node);
    R try_get(Node* node);
};

struct SignatureLinks {
    P<Signature> resolved_signature{};
    P<Signature> effects_signature{};
    P<Signature> decorator_signature{};
};

struct SymbolNodeLinks {
    P<Symbol> resolved_symbol{};
};

struct TypeNodeLinks {
    P<Type> resolved_type{};
    Slice<Type*>* outer_type_parameters{};
    Slice<Type*> get_outer_type_parameters();
    void set_outer_type_parameters(Checker* c, Slice<Type*> types);
};

struct EnumMemberLinks {
    Evaluator::Result value{};
};

struct AssertionLinks {
    P<Type> expr_type{};
};

struct ArrayLiteralLinks {
    bool indices_computed{};
    int first_spread_index{};
    int last_spread_index{};
};

struct SwitchStatementLinks {
    ExhaustiveState exhaustive_state{};
    bool switch_types_computed{};
    bool witnesses_computed{};
    Slice<Type*> switch_types{};
    Slice<Str> witnesses{};
};

struct JsxElementLinks {
    JsxFlags jsx_flags{};
    P<Type> resolved_jsx_element_attributes_type{};
    P<Symbol> jsx_namespace{};
    P<Symbol> jsx_implicit_import_container{};
    P<Node> first_jsx_tag_in_file{};
};

struct ComputedNameNodeLinks {
    Tristate has_name{};
    Str name{};
};

struct ValueSymbolLinks {
    P<Type> resolved_type{};
    P<Symbol> target{};
    P<TypeMapper> mapper{};
    P<ValueSymbolExtra> extra{};
    ValueSymbolExtra* ensure_extra(Checker* c);
    Type* get_write_type() { return extra ? +extra->write_type : nullptr; }
    Type* get_name_type() { return extra ? +extra->name_type : nullptr; }
    Type* get_containing_type() { return extra ? +extra->containing_type : nullptr; }
    void set_write_type(Checker* c, Type* typ);
    void set_name_type(Checker* c, Type* typ);
    void set_containing_type(Checker* c, Type* typ);
};

struct OwnSymbol : Symbol {
    ValueSymbolLinks links{};
};

struct OwnSymbolWithData : OwnSymbol {
    SymbolData own{};
};

struct MappedSymbolLinks {
    P<Type> key_type{};
    P<Symbol> synthetic_origin{};
};

struct DeferredSymbolLinks {
    P<Type> parent{};
    Arr<Type*> constituents{};
    Arr<Type*> write_constituents{};
};

struct AliasSymbolLinks {
    P<Symbol> immediate_target{};
    P<Symbol> alias_target{};
    bool referenced{};
    P<Node> type_only_declaration{};
};

struct ModuleSymbolLinks {
    P<SymbolMap> resolved_exports{};
    HashMap<Str, Node*> type_only_export_star_map{};
    bool exports_checked{};
};

struct LateBoundLinks {
    P<Symbol> late_symbol{};
};

struct ExportTypeLinks {
    P<Symbol> target{};
    P<Node> originating_import{};
};

struct TypeAliasLinks {
    P<Type> declared_type{};
    Slice<Type*> type_parameters{};
    HashMap<CacheHashKey, Type*> instantiations{};
};

struct DeclaredTypeLinks {
    P<Type> declared_type{};
    bool interface_checked{};
    bool index_signatures_checked{};
    bool type_parameters_checked{};
    bool enum_checked{};
};

struct VarianceLinks {
    Slice<VarianceFlags> variances{};
};

struct ReverseMappedSymbolLinks {
    P<Type> property_type{};
    P<Type> mapped_type{};
    P<Type> constraint_type{};
};

struct MarkedAssignmentSymbolLinks {
    i32 last_assignment_pos{};
    bool has_definite_assignment{};
};

struct ContainingSymbolLinks {
    HashMap<NodeId, Slice<Symbol*>> extended_containers_by_file{};
    Slice<Symbol*>* extended_containers{};
    HashMap<AccessibleChainCacheKey, Slice<Symbol*>> accessible_chain_cache{};
};

struct SourceFileLinks {
    bool type_checked{};
    bool unused_checked{};
    P<Symbol> external_helpers_module{};
    ExternalEmitHelpers requested_external_emit_helpers{};
    Collections::OrderedSet<Node*> deferred_nodes{};
    Slice<Node*> identifier_check_nodes{};
    Str local_jsx_namespace{};
    Str local_jsx_fragment_namespace{};
    P<Node> local_jsx_factory{};
    P<Node> local_jsx_fragment_factory{};
    P<Type> jsx_fragment_type{};
};

struct DeclarationLinks {
    Tristate is_visible{};
};

struct DeclarationFileLinks {
    bool aliases_marked{};
};

struct EmitResolverLinks {
    LinkStore<Node*, DeclarationLinks> declaration_links{};
    LinkStore<Node*, DeclarationFileLinks> declaration_file_links{};
};

using EvaluationWork =
    Array<u32, 10>;
struct Evaluation {
    P<Type> result{};
    EvaluationWork work{};
    u32 replacements{};
    bool repeats{};
};

enum InferenceAction : u8 {
    InferenceActionAliasArguments, InferenceActionReferenceArguments, InferenceActionConditionalType,
    InferenceActionMappedTypes, InferenceActionObjectTypes,
};

struct InferenceCall {
    P<Type> source{}, target{};
    InferencePriority priority{};
    InferenceAction action{};
    bool contravariant{}, bivariant{};
};

enum class Reduces { No, Maybe, Yes };
struct Unfinished {
    Checker* c;
    Unfinished(Checker* c);
    ~Unfinished();
};

struct SharedFile {
    struct Task {
        Node* node;
        bool is_deferred;
    };
    static inline std::atomic<int> idle{0};
    SourceFile* file{};
    std::atomic<bool> is_done{false}, had_help{false};
    std::atomic<int> task_count{0};
    Sync_::Mutex mu{};
    Slice<Task> tasks{}, taken{};
    Slice<Diagnostic*> found{}, found_globally{};
    Slice<Diagnostic*> sure{};
    bool left_out{};
    Slice<Node*> identifier_check_nodes{}, renamed_binding_elements{};
    void offer(Slice<Task> more);
    Task take(bool is_helper);
};

struct InheritanceInfo {
    P<Symbol> prop{};
    P<Type> containing_type{};
};

struct ConstructorAccessibilityError {
    ModifierFlags kind{};
    P<Type> declaring_class{};
};

struct CallState {
    P<Node> node{};
    Slice<Node*> type_arguments{};
    Slice<Node*> args{};
    Slice<Signature*> candidates{};
    CheckMode arg_check_mode{};
    bool is_single_non_generic_candidate{};
    bool signature_help_trailing_comma{};
    bool recursive_resolution{};
    Slice<Signature*> candidates_for_argument_error{};
    P<Signature> candidate_for_argument_arity_error{};
    P<Signature> candidate_for_type_argument_error{};
};

struct ExportCollision {
    Str specifier_text{};
    Slice<Node*> exports_with_duplicate{};
};

struct KeyBuilder {
    u64 a = 0x2d358dccaa6c78a5ull, b = 0x8bb84b93962eacc9ull;
    INLINE void write(u64 v) {
        a = mix64(a ^ v, 0xa0761d6478bd642full);
        b = mix64(b ^ (v << 32 | v >> 32), 0xe7037ed1a0b428dbull);
    }
    INLINE CacheHashKey hash() {
        return CacheHashKey(
            Xxh3::Uint128{.hi = mix64(a, b ^ 0x589965cc75374cc3ull) | 1, .lo = mix64(b, a ^ 0x1d8e4e27c47d124full)});
    }
    INLINE void write_byte(u8 c) {
        write(u64(1) << 63 | c);
    }
    void write_string(Str s) {
        write(u64(s.n) << 32);
        int i = 0;
        for (; i + 8 <= s.n; i += 8) write(load64(s.p + i));
        if (i < s.n) {
            u64 v = 0;
            memcpy(&v, s.p + i, usize(s.n - i));
            write(v);
        }
    }
    INLINE void write_uint32(u32 v) { write(v); }
    INLINE void write_int(int v) { write(u64(v)); }
    void write_symbol(Symbol* s) { write(u64(get_symbol_id(s))); }
    INLINE void write_type(Type* t) { write(u64(t->id)); }
    void write_types(Slice<Type*> types) {
        write(u64(types.n) << 32 | (types.n ? types[0]->id : 0));
        int i = 1;
        for (; i + 1 < types.n; i += 2) write(u64(types[i]->id) << 32 | u64(types[i + 1]->id));
        if (i < types.n) write(u64(types[i]->id));
    }
    void write_alias(TypeAlias* alias);
    void write_generic_type_references(Type* source, Type* target);
    void write_node_id(NodeId id) { write(u64(id)); }
    void write_node(Node* node) {
        if (node) write_node_id(get_node_id(node));
    }
};

struct BaseConstraintFrame {
    RecursionId identity{};
    TypeId id{};
};

struct FlowType {
    P<Type> t{};
    bool incomplete{};
    bool is_nil() { return t == nullptr; }
};

struct SharedFlow {
    P<FlowNode> flow{};
    FlowType flow_type{};
};

struct FlowState {
    P<Node> reference{};
    u64 root = ~u64(0), names = ~u64(0);
    P<Type> declared_type{};
    P<Type> initial_type{};
    P<Node> flow_container{};
    CacheHashKey ref_key{};
    int depth{}, deepest{};
    u32 start_doubts{};
    int shared_flow_start{};
    u32 walk{};
    Slice<FlowReduceLabelData*> reduce_labels{};
    u64 labels{};
    P<FlowState> next{};
};

template <class V> struct ClearableMap {
    Slice<ClearableMapEntry<V>> entries{};
    u32 generation{};
    int count{};
    u8 shift{};
    int slot(CacheHashKey key);
    Tup2<V, bool> get(CacheHashKey key);
    void set(CacheHashKey key, V value);
    COLD void grow();
    void clear_();
};

struct InferenceState {
    Slice<InferenceInfo*> inferences{};
    P<Type> original_source{};
    P<Type> original_target{};
    InferencePriority priority{};
    InferencePriority inference_priority{};
    bool contravariant{};
    bool bivariant{};
    ExpandingFlags expanding_flags{};
    P<Type> propagation_type{};
    ClearableMap<InferencePriority> visited{};
    Slice<StackedType> source_stack{};
    Slice<StackedType> target_stack{};
    Slice<InferenceCall> calls{};
    u64 work_of_calls{};
    P<InferenceState> next{};
};

struct CompositeSymbolIdentity {
    bool is_constructor_node{};
    SymbolId symbol_id{};
    NodeId node_id{};
    bool operator==(const CompositeSymbolIdentity&) const = default;
    u64 hash() const { return hash_all(is_constructor_node, symbol_id, node_id); }
};

struct TrackedSymbolArgs {
    P<Symbol> symbol{};
    P<Node> enclosing_declaration{};
    SymbolFlags meaning{};
};

struct SerializedTypeEntry {
    P<Node> node{};
    bool truncating{};
    int added_length{};
    Slice<TrackedSymbolArgs*> tracked_symbols{};
};

struct CompositeTypeCacheIdentity {
    TypeId type_id{};
    Nodebuilder::Flags flags{};
    Nodebuilder::InternalFlags internal_flags{};
    CacheHashKey infer_type_parameters{};
    bool operator==(const CompositeTypeCacheIdentity&) const = default;
    u64 hash() const { return hash_all(type_id, flags, internal_flags, infer_type_parameters); }
};

struct NodeBuilderLinks {
    HashMap<CompositeTypeCacheIdentity, SerializedTypeEntry*> serialized_types{};
    P<Str> fake_scope_for_signature_declaration{};
};

struct ModuleSpecifierResult {
    ModuleSpecifier specifier{};
    P<Type> import_attributes_type{};
};

struct NodeBuilderSymbolLinks {
    Module::ModeAwareCache<ModuleSpecifierResult> specifier_cache{};
};

struct NodeBuilderContext {
    P<Compiler::Program> host{};
    P<Nodebuilder::SymbolTracker> tracker{};
    int approximate_length{};
    bool encountered_error{};
    bool truncating{};
    bool reported_diagnostic{};
    Nodebuilder::Flags flags{};
    Nodebuilder::InternalFlags internal_flags{};
    P<Node> enclosing_declaration{};
    P<SourceFile> enclosing_file{};
    Slice<Type*> infer_type_parameters{};
    Collections::Set<TypeId> visited_types{};
    HashMap<CompositeSymbolIdentity, int> symbol_depth{};
    Slice<TrackedSymbolArgs*> tracked_symbols{};
    P<TypeMapper> mapper{};
    Slice<Symbol*> reverse_mapped_stack{};
    HashMap<SymbolId, Type*> enclosing_symbol_types{};
    bool suppress_report_inference_fallback{};
    HashMap<SymbolId, Symbol*> remapped_symbol_references{};
    Collections::CopyOnWriteMap<TypeId, Identifier*> type_parameter_names{};
    Collections::CopyOnWriteSet<Str> type_parameter_names_by_text{};
    Collections::CopyOnWriteMap<Str, int> type_parameter_names_by_text_next_name_count{};
    Collections::CopyOnWriteSet<SymbolId> type_parameter_symbol_list{};
};

struct SortedSymbolNamePair {
    P<Symbol> sym{};
    Str name{};
};

struct SignatureToSignatureDeclarationOptions {
    Slice<Node*> modifiers{};
    P<Node> name{};
    P<Node> question_token{};
};

struct JsxElaborationElement {
    P<Node> error_node{};
    P<Node> inner_expression{};
    P<Type> name_type{};
    Func<Diagnostic*(Node*)> create_diagnostic{};
};

struct NodeBuilder {
    Slice<NodeBuilderContext*> ctx_stack{};
    P<NodeBuilderImpl> impl{};
    void enter_context(Node* enclosing_declaration, Nodebuilder::Flags flags, Nodebuilder::InternalFlags internal_flags,
                       Nodebuilder::SymbolTracker* tracker);
    bool exit_context();
    template <class F>
    auto build(Node* enclosing_declaration, Nodebuilder::Flags flags, Nodebuilder::InternalFlags internal_flags,
               Nodebuilder::SymbolTracker* tracker, const F& write) {
        enter_context(enclosing_declaration, flags, internal_flags, tracker);
        auto result = write(+impl);
        return exit_context() ? result : nullptr;
    }
    Str text(Node* node, Node* enclosing_declaration);
};

template <class V> struct ClearableMapEntry {
    CacheHashKey key{};
    V value{};
    u32 generation{};
};

struct LocalsRecord {
    Str name{};
    P<Symbol> old_symbol{};
};

struct OriginalRecoveryScopeState {
    int tracked_symbols_top{};
    int unreported_errors_top{};
    bool had_error{};
};

struct SimpleTypeMapper : TypeMapperBase {
    P<Type> source{};
    P<Type> target{};
    Type* map(Type* t);
    bool maps_this_only() { return is_this_type_parameter(source); }
};

struct ArrayTypeMapper : TypeMapperBase {
    Arr<Type*> sources{};
    Arr<Type*> targets{};
    Type* map(Type* t);
    bool maps_this_only() { return len(sources) == 1 && is_this_type_parameter(sources[0]); }
};

struct ArrayToSingleTypeMapper : TypeMapperBase {
    Arr<Type*> sources{};
    P<Type> target{};
    Type* map(Type* t);
    bool maps_this_only() { return len(sources) == 1 && is_this_type_parameter(sources[0]); }
};

struct DeferredTypeMapper : TypeMapperBase {
    Arr<Type*> sources{};
    Arr<Func<Type*()>> targets{};
    Type* map(Type* t);
    bool maps_this_only() { return len(sources) == 1 && is_this_type_parameter(sources[0]); }
};

struct FunctionTypeMapper : TypeMapperBase {
    Func<Type*(Type*)> fn{};
    Type* map(Type* t) { return fn(t); }
};

struct MergedTypeMapper : TypeMapperBase {
    P<TypeMapper> m1{};
    P<TypeMapper> m2{};
    Type* map(Type* t) { return m2->map(m1->map(t)); }
};

struct CompositeTypeMapper : TypeMapperBase {
    P<Checker> c{};
    P<TypeMapper> m1{};
    P<TypeMapper> m2{};
    Type* map(Type* t);
};

struct Relation {
    u64* slots{};
    u32 mask = 0, live = 0;
    u32 skipped = 0;
    u64* find(u64 key);
    RelationComparisonResult get(CacheHashKey key);
    void set(CacheHashKey key, RelationComparisonResult result);
    COLD void grow();
    int size();
};

struct ErrorState {
    P<ErrorChain> error_chain{};
    Slice<Diagnostic*> related_info{};
};

struct ErrorChain {
    P<ErrorChain> next{};
    Message* message{};
    Slice<Any> args{};
};

struct ExternalModuleContainerIndex {
    bool complete{};
    HashMap<Symbol*, Slice<Symbol*>> containers_by_target{};
    HashMap<Symbol*, int> module_order{};
    void add(Symbol* target, Symbol* container);
};

struct AccessibleSymbolChainContext {
    P<Symbol> symbol{};
    P<Node> enclosing_declaration{};
    SymbolFlags meaning{};
    HashMap<SymbolId, HashMap<SymbolTableID, Unit>> visited_symbol_tables_map{};
};

struct SymbolTrackerImpl : Nodebuilder::SymbolTracker {
    P<NodeBuilderContext> context{};
    P<Nodebuilder::SymbolTracker> inner{};
    bool disable_track_symbol{};
    bool track_symbol(Symbol* symbol, Node* enclosing_declaration, SymbolFlags meaning);
    void report(Nodebuilder::Problem problem, Str name, Str symbol_name);
    void report_inference_fallback(Node* node);
};

struct AccessibleChainCacheKey {
    P<Node> location{};
    SymbolFlags meaning{};
    bool operator==(const AccessibleChainCacheKey&) const = default;
    u64 hash() const { return hash_all(location, meaning); }
};

struct TypeAlias {
    P<Symbol> symbol_{};
    Arr<Type*> type_arguments_{};
    Node* to_type_reference_node(NodeBuilderImpl* b);
    static Symbol* symbol(TypeAlias* a) { return a ? +a->symbol_ : nullptr; }
    static Slice<Type*> type_arguments(TypeAlias*);
};

inline void KeyBuilder::write_alias(TypeAlias* alias) {
    write(alias != nullptr);
    if (alias) {
        write_symbol(alias->symbol_);
        write_types(alias->type_arguments_);
    }
}

struct IntrinsicType : TypeBase {
    Str intrinsic_name{};
};

struct UniqueESSymbolType : TypeBase {
    Str name{};
};

struct TupleElementInfo {
    ElementFlags flags{};
    P<Node> labeled_declaration{};
    bool operator==(const TupleElementInfo&) const = default;
    u64 hash() const { return hash_all(flags, labeled_declaration); }
};

struct TupleType : InterfaceType {
    Arr<TupleElementInfo> element_infos{};
    int min_length{};
    int fixed_length{};
    ElementFlags combined_flags{};
    bool readonly{};
};

struct InstantiationExpressionType : ObjectType {
    P<Node> node{};
};

struct ReverseMappedType : ObjectType {
    P<Type> source{};
    P<Type> mapped_type{};
    P<Type> constraint_type{};
};

struct EvolvingArrayType : ObjectType {
    P<Type> element_type{};
    P<Type> final_array_type{};
};

struct IndexType : ConstrainedType {
    P<Type> target_{};
    IndexFlags index_flags{};
};

struct TemplateLiteralType : ConstrainedType {
    Arr<Str> texts{};
    Arr<Type*> types_{};
};

struct StringMappingType : ConstrainedType {
    P<Type> target_{};
};

struct SubstitutionType : ConstrainedType {
    P<Type> base_type{};
    P<Type> constraint{};
};

struct ConditionalRoot {
    P<ConditionalTypeNode> node{};
    P<Type> check_type{};
    P<Type> extends_type{};
    bool is_distributive{};
    Arr<Type*> infer_type_parameters{};
    Arr<Type*> outer_type_parameters{};
    HashMap<CacheHashKey, Type*> instantiations{};
    P<TypeAlias> alias{};
};

struct CompositeSignature {
    bool is_union{};
    Slice<Signature*> signatures{};
};

struct TypePredicate {
    TypePredicateKind kind{};
    i32 parameter_index{};
    Str parameter_name{};
    P<Type> t{};
};

struct LanguageFeatureMinimumTargetMap {
    ScriptTarget async_functions{};
    ScriptTarget for_await_of{};
    ScriptTarget async_generators{};
    ScriptTarget object_spread_rest{};
    ScriptTarget private_names_and_class_static_blocks{};
    ScriptTarget using_and_await_using{};
    ScriptTarget class_and_class_element_decorators{};
};

struct Anon3 {
    Str jsx{};
    Str intrinsic_elements{};
    Str element_class{};
    Str element_attributes_property_name_container{};
    Str element_children_attribute_name_container{};
    Str element{};
    Str element_type{};
    Str intrinsic_attributes{};
    Str intrinsic_class_attributes{};
    Str library_managed_attributes{};
};

struct Anon4 {
    Str fragment{};
};

constexpr int ordered_set_map_threshold = 16;
constexpr int max_serialization_level = 2;
constexpr int max_template_literal_type_length = 50000000;
constexpr int max_template_literal_type_spans = 100000;
constexpr int max_page_link_count = 16777216;
constexpr int default_maximum_truncation_length = 160;
constexpr int no_truncation_maximum_truncation_length = 1000000;
constexpr int MAX_REVERSE_MAPPED_NESTING_INSPECTION_DEPTH = 3;
constexpr Str external_helpers_module_name_text = "tslib";
extern Func<HashMap<Str, Slice<FeatureMapEntry>>()> get_feature_map;
extern Func<HashMap<Str, Symbol*>()> primitive_type_alias_suggestions;
SLOW bool is_static_private_identifier(Symbol* s);
bool is_compound_like_assignment(Node* assignment);
bool is_shorthand_ambient_module(Node* node);
bool is_private_within_ambient(Node* node);
SLOW int compare_types_with_equal_flags(Type* t1, Type* t2);
int get_sort_order_flags(Type* t);
int compare_type_names(Type* t1, Type* t2);
int compare_element_labels(Node* n1, Node* n2);
TypeMapperKind comparable_mapper_kind(TypeMapperKind kind);
ModifierFlags get_declaration_modifier_flags_from_symbol_ex(Symbol* s, bool is_write);
SLOW ModifierFlags other_modifier_flags_from_symbol(Symbol* s, bool is_write);
ModifierFlags modifier_flags_of_member(Symbol* s, Node* declaration);
bool is_shift_operator_or_higher(Ast::Kind kind);
bool is_variable_declaration_in_variable_statement(Node* node);
bool is_late_bound_name(Str name);
Str pseudo_big_int_to_string(JsNum::PseudoBigInt value);
bool is_same_scope_descendent_of(Node* initial, Node* parent, Node* stop_at);
bool signature_has_rest_parameter(Signature* sig);
bool is_type_reference_with_generic_arguments(Type* t, int max_depth, bool ignore_constraints, bool* constrained);
bool is_thisless_variable_like_declaration(Node* node);
bool is_thisless_type(Node* node);
bool is_thisless_function_like_declaration(Node* node);
bool is_thisless_type_parameter(Node* node);
bool is_unit_type(Type* t);
int get_constituent_count_of_types(Slice<Type*> types);
template <class F> INLINE bool some_type(Type* t, const F& f) {
    return t->flags_ & TypeFlagsUnion ? Core::some(t->types(), f) : f(t);
}

template <class F> INLINE bool every_type(Type* t, const F& f) {
    return t->flags_ & TypeFlagsUnion ? every(t->types(), f) : f(t);
}

template <class F> INLINE bool some_contained_type(Type* t, const F& f) {
    return t->flags_ & TypeFlagsUnionOrIntersection ? Core::some(t->types(), f) : f(t);
}

template <class F> INLINE bool every_contained_type(Type* t, const F& f) {
    return t->flags_ & TypeFlagsUnionOrIntersection ? every(t->types(), f) : f(t);
}

bool is_const_enum_symbol(Symbol* symbol);
bool is_rest_parameter(Node* param);
int get_type_depth(Type* t, int max_depth);
InferenceInfo* get_inference_info_for_type(InferenceState* n, Type* t);
bool has_type_parameter_default(Type* tp);
Node* try_get_module_specifier_from_declaration(Node* node);
Node* try_get_module_specifier_from_declaration_worker(Node* node);
Func<void()> clone_node_builder_context(NodeBuilderContext* context);
template <class T> T* cast_type_mapper(TypeMapper* m, TypeMapperKind kind);
TypeMapper* new_simple_type_mapper(Type* source, Type* target);
TypeMapper* new_array_type_mapper(Slice<Type*> sources, Slice<Type*> targets);
TypeMapper* new_merged_type_mapper(TypeMapper* m1, TypeMapper* m2);
Type* get_recursion_identity_target(Type* t);
RecursionId get_recursion_identity_from_target(Type* t);

}
