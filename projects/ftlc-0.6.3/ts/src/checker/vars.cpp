// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
Atomic::Uint32 next_checker_id{};
CacheHashKey signature_key_erased = CacheHashKey(Xxh3::hash_string128("-"));
CacheHashKey signature_key_base = CacheHashKey(Xxh3::hash_string128("#"));
CacheHashKey signature_key_inner = CacheHashKey(Xxh3::hash_string128("<"));
CacheHashKey signature_key_outer = CacheHashKey(Xxh3::hash_string128(">"));
HashMap<Str, IntrinsicTypeKind> intrinsic_type_kinds = map_of<Str, IntrinsicTypeKind>({
    {"Uppercase", IntrinsicTypeKindUppercase}, {"Lowercase", IntrinsicTypeKindLowercase},
    {"Capitalize", IntrinsicTypeKindCapitalize}, {"Uncapitalize", IntrinsicTypeKindUncapitalize},
    {"NoInfer", IntrinsicTypeKindNoInfer}});
Func<HashMap<Str, Symbol*>()> primitive_type_alias_suggestions =
    Sync_::once_value<HashMap<Str, Symbol*>>(own([]() mutable -> HashMap<Str, Symbol*> {
        auto result = make_map<Str, Symbol*>(6);
        for (auto [primitive, builtin] : {Tup2<Str, Str>{"string", "String"},
                                          {"number", "Number"}, {"boolean", "Boolean"}, {"object", "Object"},
                                          {"bigint", "BigInt"},
                                          {"symbol", "Symbol"}}) {
            auto sym = Ast::new_symbol();
            sym->set_flags(SymbolFlagsTypeAlias | SymbolFlagsTransient);
            sym->set_name(primitive);
            result.set(builtin, sym);
        }
        return result;
    }));
HashMap<Str, TypeFacts> typeof_ne_facts = map_of<Str, TypeFacts>({
    {"string", TypeFactsTypeofNEString}, {"number", TypeFactsTypeofNENumber}, {"bigint", TypeFactsTypeofNEBigInt},
    {"boolean", TypeFactsTypeofNEBoolean}, {"symbol", TypeFactsTypeofNESymbol}, {"undefined", TypeFactsNEUndefined},
    {"object", TypeFactsTypeofNEObject}, {"function", TypeFactsTypeofNEFunction}});
CacheHashKey non_dotted_name_cache_key = CacheHashKey(Xxh3::hash_string128("?"));
Anon3 jsx_names = Anon3{
    .jsx = "JSX", .intrinsic_elements = "IntrinsicElements", .element_class = "ElementClass",
    .element_attributes_property_name_container = "ElementAttributesProperty",
    .element_children_attribute_name_container = "ElementChildrenAttribute", .element = "Element",
    .element_type = "ElementType", .intrinsic_attributes = "IntrinsicAttributes",
    .intrinsic_class_attributes = "IntrinsicClassAttributes", .library_managed_attributes = "LibraryManagedAttributes"};
Anon4 react_names = Anon4{.fragment = "Fragment"};
LanguageFeatureMinimumTargetMap language_feature_minimum_target = LanguageFeatureMinimumTargetMap{
    .async_functions = ScriptTargetES2017, .for_await_of = ScriptTargetES2018, .async_generators = ScriptTargetES2018,
    .object_spread_rest = ScriptTargetES2018, .private_names_and_class_static_blocks = ScriptTargetES2022,
    .using_and_await_using = ScriptTargetESNext, .class_and_class_element_decorators = ScriptTargetESNext};
static constexpr Tup2<Str, Str> features[] = {
    {"Array",
     "es2015 find findIndex fill copyWithin entries keys values; es2016 includes; es2019 flat flatMap; "
     "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"ArrayBuffer", "es2024 maxByteLength resizable resize detached transfer transferToFixedLength"},
    {"ArrayConstructor", "es2015 from of; es2026 fromAsync"}, {"AsyncDisposableStack", "esnext"},
    {"AsyncGenerator", "es2018"}, {"AsyncGeneratorFunction", "es2018"}, {"AsyncIterable", "es2018"},
    {"AsyncIterableIterator", "es2018"}, {"AsyncIterator", "es2015"},
    {"Atomics",
     "es2017 add and compareExchange exchange isLockFree load or store sub wait notify xor; es2024 "
     "waitAsync"},
    {"BigInt", "es2020"},
    {"BigInt64Array", "es2020; es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"BigUint64Array", "es2020; es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"DataView", "es2020 setBigInt64 setBigUint64 getBigInt64 getBigUint64; es2025 setFloat16 getFloat16"},
    {"Date", "esnext toTemporalInstant"}, {"DateTimeFormat", "es2017 formatToParts"}, {"DisposableStack", "esnext"},
    {"Error", "es2022 cause"}, {"ErrorConstructor", "es2026 isError"}, {"Float16Array", "es2025"},
    {"Float32Array", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"Float64Array", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"Int16Array", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"Int32Array", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"Int8Array", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"Intl",
     "es2018 PluralRules; es2020 RelativeTimeFormat Locale DisplayNames; es2021 ListFormat "
     "DateTimeFormat; es2022 Segmenter; es2025 DurationFormat"},
    {"Iterator", "es2015"}, {"IteratorConstructor", "es2026 concat"}, {"JSON", "es2026 isRawJSON rawJSON"},
    {"Map", "es2015 entries keys values; es2026 getOrInsert getOrInsertComputed"}, {"MapConstructor", "es2024 groupBy"},
    {"Math",
     "es2015 clz32 imul sign log10 log2 log1p expm1 cosh sinh tanh acosh asinh atanh hypot trunc "
     "fround cbrt; es2025 f16round; es2026 sumPrecise"},
    {"NumberConstructor", "es2015 isFinite isInteger isNaN isSafeInteger parseFloat parseInt"},
    {"NumberFormat", "es2018 formatToParts"},
    {"ObjectConstructor",
     "es2015 assign getOwnPropertySymbols keys is setPrototypeOf; es2017 values entries "
     "getOwnPropertyDescriptors; es2019 fromEntries; es2022 hasOwn; es2024 groupBy"},
    {"Promise", "es2015; es2018 finally"},
    {"PromiseConstructor",
     "es2015 all race reject resolve; es2020 allSettled; es2021 any; es2024 withResolvers; es2025 try"},
    {"RawJSON", "es2026"},
    {"Reflect",
     "es2015 apply construct defineProperty deleteProperty get getOwnPropertyDescriptor getPrototypeOf "
     "has isExtensible ownKeys preventExtensions set setPrototypeOf"},
    {"RegExp", "es2015 flags sticky unicode; es2018 dotAll; es2024 unicodeSets"},
    {"RegExpConstructor", "es2025 escape"}, {"RegExpExecArray", "es2018 groups"}, {"RegExpMatchArray", "es2018 groups"},
    {"RelativeTimeFormat", "es2020 format formatToParts resolvedOptions"},
    {"Set",
     "es2015 entries keys values; es2025 union intersection difference symmetricDifference isSubsetOf "
     "isSupersetOf isDisjointFrom"},
    {"SharedArrayBuffer", "es2017 byteLength slice; es2024 growable maxByteLength grow"},
    {"String",
     "es2015 codePointAt includes endsWith normalize repeat startsWith anchor big blink bold fixed "
     "fontcolor fontsize italics link small strike sub sup; es2017 padStart padEnd; es2019 trimStart "
     "trimEnd trimLeft trimRight; es2020 matchAll; es2021 replaceAll; es2022 at; es2024 isWellFormed "
     "toWellFormed"},
    {"StringConstructor", "es2015 fromCodePoint raw"}, {"Symbol", "es2015 for keyFor; es2019 description"},
    {"SymbolConstructor", "es2020 matchAll; esnext metadata dispose asyncDispose"},
    {"Uint16Array", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"Uint32Array", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"Uint8Array",
     "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with; es2026 toBase64 "
     "setFromBase64 toHex setFromHex"},
    {"Uint8ArrayConstructor", "es2026 fromBase64 fromHex"},
    {"Uint8ClampedArray", "es2022 at; es2023 findLastIndex findLast toReversed toSorted toSpliced with"},
    {"WeakMap", "es2015; es2026 getOrInsert getOrInsertComputed"}, {"WeakSet", "es2015"},
};

static HashMap<Str, Slice<FeatureMapEntry>> make_feature_map() {
    auto result = make_map<Str, Slice<FeatureMapEntry>>();
    for (auto& [type, libraries] : features) {
        Slice<FeatureMapEntry> entries{};
        for (auto library : Strings::split(libraries, "; ")) {
            auto words = Strings::split(library, " ");
            entries.push(FeatureMapEntry{.lib = words[0], .props = words.from(1)});
        }
        result.set(type, entries);
    }
    return result;
}

Func<HashMap<Str, Slice<FeatureMapEntry>>()> get_feature_map =
    Sync_::once_value<HashMap<Str, Slice<FeatureMapEntry>>>(make_feature_map);

}
