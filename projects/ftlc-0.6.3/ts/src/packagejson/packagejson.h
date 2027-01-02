// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace PackageJson {
struct JSONValue {
    JSONValueType type{};
    bool is_true{};
    double number{};
    Str text{};
    Slice<JSONValue> items{};
    Collections::OrderedMap<Str, JSONValue>* members{};
    bool is_falsy();
    bool is_subpaths();
    bool is_conditions();
    bool has_only_text();
};

struct Fields {
    JSONValue name{}, version{}, type{}, ts_config{}, main{}, types{}, typings{}, types_versions{}, imports{},
        exports{};
    JSONValue dependencies{}, peer_dependencies{}, optional_dependencies{};
    Collections::Set<Str>* get_runtime_dependency_names();
};

struct VersionPaths {
    Str version{};
    Collections::OrderedMap<Str, JSONValue>* paths_json{};
    Collections::OrderedMap<Str, Slice<Str>>* paths{};
    static bool exists(VersionPaths* v) { return v && v->version != "" && v->paths_json; }
    Collections::OrderedMap<Str, Slice<Str>>* get_paths();
};

struct PackageJson : Fields {
    VersionPaths version_paths{};
    Slice<DiagnosticAndArgs> version_traces{};
    Sync_::Once once{};
    std::atomic<Str*> peer_dependencies_text{};
    VersionPaths get_version_paths(Func<void(Message*, Slice<Any>)> trace);
};

struct DiagnosticAndArgs {
    Message* message{};
    Slice<Any> args{};
};

Str json_value_type_string(JSONValueType);

}
