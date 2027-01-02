// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
struct Checker {
    u32 id{};
    P<Compiler::Program> program{};
    P<CompilerOptions> compiler_options{};
    Slice<SourceFile*> files{};
    P<SharedFile> sharing{};
    Func<int(Symbol*, Symbol*)> compare_symbols{};
    Func<int(Slice<Symbol*>, Slice<Symbol*>)> compare_symbol_chains{};
    u32 type_count{};
    u32 symbol_count{};
    u32 signature_count{};
    u32 total_instantiation_count{};
    u32 instantiation_count{};
    u32 member_layout_count{};
    Slice<Type*> instantiation_stack{};
    u32 conditional_constraint_depth{};
    int inline_level{};
    HashMap<Str, Str> names_from_paths = make_map<Str, Str>();
    int serialization_level{};
    P<Node> current_node{};
    P<Type> variance_type_parameter{};
    ScriptTarget language_version{};
    ModuleKind module_kind{};
    ModuleResolutionKind module_resolution_kind{};
    bool is_inference_partially_blocked{};
    bool legacy_decorators{};
    bool emit_standard_class_fields{};
    bool strict_null_checks{};
    bool strict_function_types{};
    bool strict_bind_call_apply{};
    bool strict_property_initialization{};
    bool strict_builtin_iterator_return{};
    bool no_implicit_any{};
    bool no_implicit_this{};
    bool use_unknown_in_catch_variables{};
    bool exact_optional_property_types{};
    bool can_collect_symbol_alias_accessibility_data{};
    Slice<VarianceFlags> array_variances{};
    P<SymbolMap> globals{};
    Evaluator::Evaluator evaluate{};
    HashMap<Str, Type*> string_literal_types = make_map<Str, Type*>();
    HashMap<JsNum::Number, Type*> number_literal_types = make_map<JsNum::Number, Type*>();
    P<Type> nan_type{};
    HashMap<JsNum::PseudoBigInt, Type*> bigint_literal_types = make_map<JsNum::PseudoBigInt, Type*>();
    HashMap<EnumLiteralKey, Type*> enum_literal_types = make_map<EnumLiteralKey, Type*>();
    HashMap<Symbol*, Type*> enum_na_n_literal_types = make_map<Symbol*, Type*>();
    HashMap<CacheHashKey, Type*> indexed_access_types = make_map<CacheHashKey, Type*>();
    HashMap<CacheHashKey, Type*> template_literal_types = make_map<CacheHashKey, Type*>();
    HashMap<CacheHashKey, Type*> template_literal_unions{};
    HashMap<StringMappingKey, Type*> string_mapping_types = make_map<StringMappingKey, Type*>();
    HashMap<Symbol*, Type*> unique_es_symbol_types = make_map<Symbol*, Type*>();
    HashMap<Symbol*, ThisAssignmentDeclarationKind> this_expando_kinds =
        make_map<Symbol*, ThisAssignmentDeclarationKind>();
    HashMap<Symbol*, Node*> this_expando_locations = make_map<Symbol*, Node*>();
    HashMap<CacheHashKey, Slice<Type*>> subtype_reduction_cache = make_map<CacheHashKey, Slice<Type*>>();
    HashMap<CachedTypeKey, Type*> cached_types = make_map<CachedTypeKey, Type*>();
    HashMap<CachedSignatureKey, Signature*> cached_signatures = make_map<CachedSignatureKey, Signature*>();
    HashMap<Symbol*, Symbol*> undefined_properties = make_map<Symbol*, Symbol*>();
    HashMap<NarrowedTypeKey, Type*> narrowed_types = make_map<NarrowedTypeKey, Type*>();
    HashMap<AssignmentReducedKey, Type*> assignment_reduced_types = make_map<AssignmentReducedKey, Type*>();
    HashMap<DiscriminatedContextualTypeKey, Type*> discriminated_contextual_types =
        make_map<DiscriminatedContextualTypeKey, Type*>();
    HashMap<InstantiationExpressionKey, Type*> instantiation_expression_types =
        make_map<InstantiationExpressionKey, Type*>();
    HashMap<SubstitutionTypeKey, Type*> substitution_types = make_map<SubstitutionTypeKey, Type*>();
    HashMap<ReverseMappedTypeKey, Type*> reverse_mapped_cache = make_map<ReverseMappedTypeKey, Type*>();
    HashMap<ReverseMappedTypeKey, Type*> reverse_homomorphic_mapped_cache = make_map<ReverseMappedTypeKey, Type*>();
    HashMap<IterationTypesKey, IterationTypes> iteration_types_cache = make_map<IterationTypesKey, IterationTypes>();
    HashMap<CacheHashKey, MemberLayout*> member_layout_cache{};
    Collections::Set<Type*> marker_types{};
    Collections::Set<Symbol*> resolving_explicit_type_of_symbol{};
    Collections::Set<Symbol*> constructor_or_function_checked{};
    P<Symbol> undefined_symbol{};
    P<Symbol> arguments_symbol{};
    P<Symbol> require_symbol{};
    P<Symbol> unknown_symbol{};
    HashMap<Str, Symbol*> unresolved_symbols = make_map<Str, Symbol*>();
    HashMap<CacheHashKey, Type*> error_types = make_map<CacheHashKey, Type*>();
    P<Symbol> global_this_symbol{};
    HashMap<SymbolTableID, Slice<Symbol*>> symbol_table_alias_cache{};
    HashMap<NodeId, SymbolMap*> class_expression_name_tables{};
    Func<Symbol*(Node*, Str, SymbolFlags, Message*, bool, bool)> resolve_name{};
    Func<Symbol*(Node*, Str, SymbolFlags, Message*, bool, bool)> resolve_name_for_symbol_suggestion{};
    HashMap<CacheHashKey, Type*> tuple_types = make_map<CacheHashKey, Type*>();
    struct TupleElement {
        Type* parameter{};
        Symbol* properties[2][2]{};
    };
    Slice<TupleElement>
        tuple_elements{};
    HashMap<CacheHashKey, Type*> union_types = make_map<CacheHashKey, Type*>();
    HashMap<UnionOfUnionKey, Type*> union_of_union_types = make_map<UnionOfUnionKey, Type*>();
    HashMap<CacheHashKey, Type*> intersection_types = make_map<CacheHashKey, Type*>();
    HashMap<PropertiesTypesKey, Type*> properties_types = make_map<PropertiesTypesKey, Type*>();
    DiagnosticsCollection diagnostics{};
    SymbolExtraArena symbol_extra_arena{};
    Arena<Signature> signature_arena{};
    Arena<SignatureExtra> signature_extra_arena{};
    Arena<IndexInfo> index_info_arena{};
    Arena<LiteralType> literal_type_arena{};
    Arena<ObjectType> object_type_arena{};
    Arena<TypeReference> type_reference_arena{};
    Arena<InterfaceType> interface_type_arena{};
    Arena<MappedType> mapped_type_arena{};
    Arena<UnionType> union_type_arena{};
    Arena<IntersectionType> intersection_type_arena{};
    Arena<TypeParameter> type_parameter_arena{};
    Arena<IndexedAccessType> indexed_access_type_arena{};
    Arena<ConditionalType> conditional_type_arena{};
    Arena<Type*> type_list_arena{};
    Arena<Slice<Type*>> outer_type_parameter_list_arena{};
    Arena<ValueSymbolExtra> value_symbol_extra_arena{};
    Arena<StructuredTypeExtra> structured_type_extra_arena{};
    Arena<LazyState> lazy_state_arena{};
    Arena<MemberLayout> member_layout_arena{};
    P<TemporaryTypeSet> free_type_sets{};
    P<TemporaryPropertyCounts> free_property_counts{};
    SymbolLinkStore<Symbol*> merged_symbols{};
    FlatMap<Node*, Symbol*> imported_modules{};
    Collections::Set<Symbol*> merged_exports_checked{};
    NodeFactory factory{};
    LinkStore<Node*, NodeLinks> node_links{};
    NodeLinkStore<SignatureLinks> signature_links{};
    NodeLinkStore<SymbolNodeLinks> symbol_node_links{};
    NodeLinkStore<TypeNodeLinks> type_node_links{};
    LinkStore<Node*, EnumMemberLinks> enum_member_links{};
    LinkStore<Node*, AssertionLinks> assertion_links{};
    LinkStore<Node*, ArrayLiteralLinks> array_literal_links{};
    LinkStore<Node*, SwitchStatementLinks> switch_statement_links{};
    LinkStore<Node*, JsxElementLinks> jsx_element_links{};
    LinkStore<Node*, ComputedNameNodeLinks> computed_name_links{};
    SymbolLinkStore<ValueSymbolLinks> value_symbol_links{};
    MappedSymbolLinkStore mapped_symbol_links{};
    LinkStore<Symbol*, DeferredSymbolLinks> deferred_symbol_links{};
    SymbolLinkStore<AliasSymbolLinks> alias_symbol_links{};
    LinkStore<Symbol*, ModuleSymbolLinks> module_symbol_links{};
    LinkStore<Symbol*, LateBoundLinks> late_bound_links{};
    LinkStore<Symbol*, ExportTypeLinks> export_type_links{};
    LinkStore<Symbol*, MembersAndExportsLinks> members_and_exports_links{};
    LinkStore<Symbol*, TypeAliasLinks> type_alias_links{};
    LinkStore<Symbol*, DeclaredTypeLinks> declared_type_links{};
    LinkStore<Symbol*, VarianceLinks> variance_links{};
    LinkStore<Symbol*, ReverseMappedSymbolLinks> reverse_mapped_symbol_links{};
    LinkStore<Symbol*, MarkedAssignmentSymbolLinks> marked_assignment_symbol_links{};
    LinkStore<Symbol*, ContainingSymbolLinks> symbol_container_links{};
    P<ExternalModuleContainerIndex> external_module_containers{};
    LinkStore<SourceFile*, SourceFileLinks> source_file_links{};
    P<Scanner::Scanner> reg_exp_scanner{};
    HashMap<Type*, Node*> pattern_for_type = make_map<Type*, Node*>();
    HashMap<Node*, Type*> context_free_types = make_map<Node*, Type*>();
    P<Type> any_type{};
    P<Type> auto_type{};
    P<Type> wildcard_type{};
    P<Type> blocked_string_type{};
    P<Type> error_type{};
    P<Type> unresolved_type{};
    P<Type> non_inferrable_any_type{};
    P<Type> intrinsic_marker_type{};
    P<Type> unknown_type{};
    P<Type> undefined_type{};
    P<Type> undefined_widening_type{};
    P<Type> missing_type{};
    P<Type> undefined_or_missing_type{};
    P<Type> optional_type{};
    P<Type> null_type{};
    P<Type> null_widening_type{};
    P<Type> string_type{};
    P<Type> number_type{};
    P<Type> bigint_type{};
    P<Type> regular_false_type{};
    P<Type> false_type{};
    P<Type> regular_true_type{};
    P<Type> true_type{};
    P<Type> boolean_type{};
    P<Type> es_symbol_type{};
    P<Type> void_type{};
    P<Type> never_type{};
    P<Type> silent_never_type{};
    P<Type> implicit_never_type{};
    P<Type> unreachable_never_type{};
    P<Type> non_primitive_type{};
    P<Type> string_or_number_type{};
    P<Type> string_number_symbol_type{};
    P<Type> number_or_big_int_type{};
    P<Type> template_constraint_type{};
    P<Type> numeric_string_type{};
    P<Type> unique_literal_type{};
    P<TypeMapper> unique_literal_mapper{};
    RelationComparisonResult reliability_flags{};
    P<TypeMapper> report_unreliable_mapper{};
    P<TypeMapper> report_unmeasurable_mapper{};
    P<TypeMapper> restrictive_mapper{};
    P<TypeMapper> permissive_mapper{};
    P<Type> empty_object_type{};
    P<Type> empty_jsx_object_type{};
    P<Type> empty_fresh_jsx_object_type{};
    P<Type> empty_type_literal_type{};
    P<Type> unknown_empty_object_type{};
    P<Type> unknown_union_type{};
    P<Type> empty_generic_type{};
    P<Type> any_function_type{};
    P<Type> no_constraint_type{};
    P<Type> circular_constraint_type{};
    P<Type> resolving_default_type{};
    P<Type> marker_super_type{};
    P<Type> marker_sub_type{};
    P<Type> marker_other_type{};
    P<Type> marker_super_type_for_check{};
    P<Type> marker_sub_type_for_check{};
    P<TypePredicate> no_type_predicate{};
    P<Signature> any_signature{};
    P<Signature> unknown_signature{};
    P<Signature> resolving_signature{};
    P<Signature> silent_never_signature{};
    HashMap<Node*, bool> cached_arguments_referenced = make_map<Node*, bool>();
    P<IndexInfo> enum_number_index_info{};
    P<IndexInfo> any_base_type_index_info{};
    Slice<PatternAmbientModule*> pattern_ambient_modules{};
    P<SymbolMap> pattern_ambient_module_augmentations{};
    P<SymbolMap> pattern_ambient_module_augmentation_targets{};
    HashMap<Symbol*, Type*> module_import_attributes_types = make_map<Symbol*, Type*>();
    P<Type> global_object_type{};
    P<Type> global_function_type{};
    P<Type> global_callable_function_type{};
    P<Type> global_newable_function_type{};
    P<Type> global_array_type{};
    P<Type> global_readonly_array_type{};
    P<Type> global_string_type{};
    P<Type> global_number_type{};
    P<Type> global_boolean_type{};
    P<Type> global_reg_exp_type{};
    P<Type> global_this_type{};
    P<Type> any_array_type{};
    P<Type> auto_array_type{};
    P<Type> any_readonly_array_type{};
    Slice<Node*> contextual_binding_patterns{};
    P<Type> empty_string_type{};
    P<Type> zero_type{};
    P<Type> zero_big_int_type{};
    P<Type> typeof_type{};
    Slice<TypeResolution> type_resolutions{};
    int resolution_start{};
    int variance_claims{};
    Slice<VarianceStackEntry> variance_stack{};
    Slice<Node*> call_resolution_stack{};
    int* apparent_argument_count{};
    P<Node> last_get_combined_node_flags_node{};
    NodeFlags last_get_combined_node_flags_result{};
    P<Node> last_get_combined_modifier_flags_node{};
    ModifierFlags last_get_combined_modifier_flags_result{};
    P<InferenceState> freeinference_state{};
    HashMap<CacheHashKey, Slice<InferenceInfo>> inference_walks{};
    HashMap<CacheHashKey, Slice<InferenceCall>> inference_actions{};
    u32 seen_actions[1 << 14]{};
    u32 inference_questions{};
    u32 inference_steps{};
    u32 unfinished{};
    u32 other_work{}, lazy_work{};
    u32 replacements{};
    u64 work_done() {
        return u64(type_count) + symbol_count + signature_count + total_instantiation_count + flow_invocation_count
            + other_work + lazy_work;
    }
    u64 open_work() { return u64(replacements) << 32 | u64(unfinished) << 16 | u64(len(type_resolutions)); }
    bool can_narrow(FlowState* f, FlowNode* condition);
    HashMap<CacheHashKey, Evaluation> evaluations{};
    P<FlowState> free_flow_state{};
    HashMap<FlowLoopKey, Type*> flow_loop_cache = make_map<FlowLoopKey, Type*>();
    FlatMap<FlowLoopKey, KnownFlowType> known_flow_types{};
    FlatMap<Node*, Node*> far_files{}, far_containers{}, far_initializers[2]{};
    Tup2<Node*, SourceFile*> recent_files[256]{};
    int open_loops{};
    int open_flows{};
    u32 doubts{};
    Slice<FlowLoopInfo> flow_loop_stack{};
    Slice<SharedFlow> shared_flows{};
    FlatMap<FlowStateKey, int> far_shared_flows{};
    u32 last_flow_walk{};
    Slice<Type*> antecedent_types{};
    bool flow_analysis_disabled{};
    int flow_invocation_count{};
    Tup2<Node*, Type*> checked_operands[16]{};
    int effects_lookups{};
    u64 flow_bit{};
    HashMap<Node*, Type*> flow_type_cache{};
    P<FlowNode> last_flow_node{};
    bool last_flow_node_reachable{};
    HashMap<FlowNode*, bool> flow_node_reachable = make_map<FlowNode*, bool>();
    FlatMap<FlowStateKey, bool> reduced_flow_reachable{};
    u64 builtin_names[4]{};
    bool builtin_names_ready{};
    int builtin_name_misses{};
    HashMap<FlowNode*, bool> flow_node_post_super = make_map<FlowNode*, bool>();
    Slice<Node*> renamed_binding_elements_in_types{};
    Slice<ContextualInfo> contextual_infos{};
    ContextualInfo last_literal_context{};
    Slice<InferenceContextInfo> inference_context_infos{};
    Slice<Type*> awaited_type_stack{};
    Slice<StackedType> reverse_mapped_source_stack{};
    Slice<StackedType> reverse_mapped_target_stack{};
    Slice<ResolvingObjectType> resolving_object_type_stack{};
    ExpandingFlags reverse_expanding_flags{};
    P<Relater> free_relater{};
    P<Relation> subtype_relation = create<Relation>();
    P<Relation> strict_subtype_relation = create<Relation>();
    P<Relation> assignable_relation = create<Relation>();
    P<Relation> comparable_relation = create<Relation>();
    P<Relation> identity_relation = create<Relation>();
    HashMap<EnumRelationKey, RelationComparisonResult> enum_relation =
        make_map<EnumRelationKey, RelationComparisonResult>();
    HashMap<SuggestionKey, Symbol*> suggestions = make_map<SuggestionKey, Symbol*>();
    Func<Type*()> get_global_es_symbol_type = get_global_type_resolver("Symbol", 0, false);
    Func<Type*()> get_global_big_int_type = get_global_type_resolver("BigInt", 0, false);
    Func<Type*()> get_global_import_meta_type = get_global_type_resolver("ImportMeta", 0, true);
    Func<Type*()> get_global_import_attributes_type = get_global_type_resolver("ImportAttributes", 0, false);
    Func<Type*()> get_global_import_attributes_type_checked = get_global_type_resolver("ImportAttributes", 0, true);
    Func<Symbol*()> get_global_non_nullable_type_alias_or_nil = get_global_type_alias_resolver("NonNullable", 1, false);
    Func<Symbol*()> get_global_extract_symbol = get_global_type_alias_resolver("Extract", 2, true);
    Func<Type*()> get_global_disposable_type = get_global_type_resolver("Disposable", 0, true);
    Func<Type*()> get_global_async_disposable_type = get_global_type_resolver("AsyncDisposable", 0, true);
    Func<Symbol*()> get_global_awaited_symbol = get_global_type_alias_resolver("Awaited", 1, true);
    Func<Symbol*()> get_global_awaited_symbol_or_nil = get_global_type_alias_resolver("Awaited", 1, false);
    Func<Symbol*()> get_global_na_n_symbol_or_nil = get_global_value_symbol_resolver("NaN", false);
    Func<Symbol*()> get_global_record_symbol = get_global_type_alias_resolver("Record", 2, true);
    Func<Type*()> get_global_template_strings_array_type = get_global_type_resolver("TemplateStringsArray", 0, true);
    Func<Symbol*()> get_global_es_symbol_constructor_symbol_or_nil = get_global_value_symbol_resolver("Symbol", false);
    Func<Symbol*()> get_global_es_symbol_constructor_type_symbol_or_nil =
        get_global_type_symbol_resolver("SymbolConstructor", false);
    Func<Type*()> get_global_import_call_options_type = get_global_type_resolver("ImportCallOptions", 0, false);
    Func<Type*()> get_global_import_call_options_type_checked = get_global_type_resolver("ImportCallOptions", 0, true);
    Func<Type*()> get_global_promise_type = get_global_type_resolver("Promise", 1, false);
    Func<Type*()> get_global_promise_type_checked = get_global_type_resolver("Promise", 1, true);
    Func<Type*()> get_global_promise_like_type = get_global_type_resolver("PromiseLike", 1, true);
    Func<Type*()> get_global_abstract_module_source_type = get_global_type_resolver("AbstractModuleSource", 0, true);
    Func<Symbol*()> get_global_promise_constructor_symbol = get_global_value_symbol_resolver("Promise", true);
    Func<Symbol*()> get_global_promise_constructor_symbol_or_nil = get_global_value_symbol_resolver("Promise", false);
    Func<Symbol*()> get_global_omit_symbol = get_global_type_alias_resolver("Omit", 2, true);
    Func<Symbol*()> get_global_no_infer_symbol_or_nil = get_global_type_alias_resolver("NoInfer", 1, false);
    Func<Type*()> get_global_iterator_type = get_global_type_resolver("Iterator", 3, false);
    Func<Type*()> get_global_iterable_type = get_global_type_resolver("Iterable", 3, false);
    Func<Type*()> get_global_iterable_type_checked = get_global_type_resolver("Iterable", 3, true);
    Func<Type*()> get_global_iterable_iterator_type = get_global_type_resolver("IterableIterator", 3, false);
    Func<Type*()> get_global_iterable_iterator_type_checked = get_global_type_resolver("IterableIterator", 3, true);
    Func<Type*()> get_global_iterator_object_type = get_global_type_resolver("IteratorObject", 3, false);
    Func<Type*()> get_global_generator_type = get_global_type_resolver("Generator", 3, false);
    Func<Type*()> get_global_async_iterator_type = get_global_type_resolver("AsyncIterator", 3, false);
    Func<Type*()> get_global_async_iterable_type = get_global_type_resolver("AsyncIterable", 3, false);
    Func<Type*()> get_global_async_iterable_type_checked = get_global_type_resolver("AsyncIterable", 3, true);
    Func<Type*()> get_global_async_iterable_iterator_type = get_global_type_resolver("AsyncIterableIterator", 3, false);
    Func<Type*()> get_global_async_iterable_iterator_type_checked =
        get_global_type_resolver("AsyncIterableIterator", 3, true);
    Func<Type*()> get_global_async_iterator_object_type = get_global_type_resolver("AsyncIteratorObject", 3, false);
    Func<Type*()> get_global_async_generator_type = get_global_type_resolver("AsyncGenerator", 3, false);
    Func<Type*()> get_global_iterator_yield_result_type = get_global_type_resolver("IteratorYieldResult", 1, false);
    Func<Type*()> get_global_iterator_return_result_type = get_global_type_resolver("IteratorReturnResult", 1, false);
    Func<Type*()> get_global_typed_property_descriptor_type =
        get_global_type_resolver("TypedPropertyDescriptor", 1, true);
    Func<Type*()> get_global_class_decorator_context_type = get_global_type_resolver("ClassDecoratorContext", 1, true);
    Func<Type*()> get_global_class_method_decorator_context_type =
        get_global_type_resolver("ClassMethodDecoratorContext", 2, true);
    Func<Type*()> get_global_class_getter_decorator_context_type =
        get_global_type_resolver("ClassGetterDecoratorContext", 2, true);
    Func<Type*()> get_global_class_setter_decorator_context_type =
        get_global_type_resolver("ClassSetterDecoratorContext", 2, true);
    Func<Type*()> get_global_class_accessor_decorator_context_type =
        get_global_type_resolver("ClassAccessorDecoratorContext", 2, true);
    Func<Type*()> get_global_class_accessor_decorator_target_type =
        get_global_type_resolver("ClassAccessorDecoratorTarget", 2, true);
    Func<Type*()> get_global_class_accessor_decorator_result_type =
        get_global_type_resolver("ClassAccessorDecoratorResult", 2, true);
    Func<Type*()> get_global_class_field_decorator_context_type =
        get_global_type_resolver("ClassFieldDecoratorContext", 2, true);
    P<IterationTypesResolver> sync_iteration_types_resolver{};
    P<IterationTypesResolver> async_iteration_types_resolver{};
    Func<bool(Type*)> is_primitive_or_object_or_empty_type{};
    Func<bool(Type*)> is_string_index_signature_only_type{};
    Func<bool(Node*)> mark_node_assignments{};
    TypeComparer compare_types_assignable{};
    EmitResolverLinks emit_resolver_links{};
    Str _jsx_namespace{};
    P<Node> _jsx_factory_entity{};
    Collections::Set<Node*> skip_direct_inference_nodes{};
    HashMap<Str, bool> packages_map{};
    Slice<TypeMapper*> active_mappers{};
    Slice<ClearableMap<Type*>> active_type_mappers_caches{};
    bool within_unreachable_code{};
    Collections::Set<Node*> reported_unreachable_nodes{};
    Collections::Set<NonExistentPropertyKey> non_existent_properties{};
    Slice<Func<void()>> deferred_diagnostic_callbacks{};
    P<NodeBuilder> type_to_string_nodebuilder{};
    Func<Type*()> get_global_type_resolver(Str name, int arity, bool report_errors);
    Func<Symbol*()> get_global_type_alias_resolver(Str name, int arity, bool report_errors);
    Func<Symbol*()> get_global_value_symbol_resolver(Str name, bool report_errors);
    Func<Symbol*()> get_global_type_symbol_resolver(Str name, bool report_errors);
    Func<Slice<Type*>()> get_global_types_resolver(Slice<Str> names, int arity, bool report_errors);
    IterationTypes any_iteration_types() {
        return {.yield_type = any_type, .return_type = any_type, .next_type = any_type};
    }
    bool has_javascript = false;
    CheckerRef self{};
    Tristate libs_clean{};
    Collections::Set<Str> extended_lib_names{};
    Slice<Slice<Symbol*>> get_expanded_parameters(Signature* sig, bool skip_union_expanding);
    HashMap<CacheHashKey, Type*> union_of_list_types =
        make_map<CacheHashKey, Type*>();
    bool is_alone{};
    usize bytes_before{};
    bool entering{};
    bool repeating{};
    bool is_helper{};
    SourceFile* entered_file{};
    Collections::Set<Node*> entered{}, put_off{}, repeated{};
    struct RequiredProperties {
        Slice<Symbol*> of{}, required{};
    };
    Array<RequiredProperties, 128> required_properties{};
    FlatMap<P<Symbol>*, RequiredProperties> many_required_properties{};
#include "checker/members/utilities.cpp"
#include "checker/members/checker.cpp"
#include "checker/members/emit_support.cpp"
#include "checker/members/flow.cpp"
#include "checker/members/grammar_checks.cpp"
#include "checker/members/inference.cpp"
#include "checker/members/jsdoc.cpp"
#include "checker/members/lib_check.cpp"
#include "checker/members/jsx.cpp"
#include "checker/members/mapper.cpp"
#include "checker/members/printer.cpp"
#include "checker/members/relater.cpp"
#include "checker/members/sharing.cpp"
#include "checker/members/symbol_accessibility.cpp"
};

}
