// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
Slice<ProjectReferenceParseTask*> create_project_reference_parse_tasks(Slice<RootedFilePath> project_references) {
    return Core::map<RootedFilePath, ProjectReferenceParseTask*>(
        project_references, [&](RootedFilePath config_name) -> ProjectReferenceParseTask* {
            return create(ProjectReferenceParseTask{.config_name = config_name});
        });
}

PathKey ProjectReferenceFileMapper::root_config_path() {
    if (!config->config_file) return "";
    return config->config_file->source_file->path_key();
}

Tup2<RootedFilePath, PathKey> ProjectReferenceFileMapper::get_parse_file_redirect(HasFileName* file) {
    auto output = get_project_reference_from_source(file->path_key());
    if (output && output->output_dts != "") return {output->output_dts, output->output_dts_path};
    return {"", ""};
}

TsOptions::SourceOutputAndProjectReference* ProjectReferenceFileMapper::get_project_reference_from_source(
    PathKey path) {
    return source_to_project_reference[path];
}

TsOptions::SourceOutputAndProjectReference* ProjectReferenceFileMapper::get_project_reference_from_output_dts(
    PathKey path) {
    return output_dts_to_project_reference[path];
}

CompilerOptions* ProjectReferenceFileMapper::get_compiler_options_for_file(HasFileName* file) {
    return Module::get_compiler_options_with_redirect(TsOptions::ParsedCommandLine::compiler_options(config),
                                                      get_redirect_parsed_command_line_for_resolution(file));
}

TsOptions::ParsedCommandLine* ProjectReferenceFileMapper::get_redirect_parsed_command_line_for_resolution(
    HasFileName* file) {
    return get_redirect_for_resolution(file).a;
}

Tup2<TsOptions::ParsedCommandLine*, RootedFilePath> ProjectReferenceFileMapper::get_redirect_for_resolution(
    HasFileName* file) {
    if (len(config->project_references()) == 0) return {nullptr, file->file_name()};
    auto path = file->path_key();
    auto output = get_project_reference_from_source(path);
    if (!output) output = get_project_reference_from_output_dts(path);
    if (!output) {
        if (loading_from) resolve_symlink(file);
        output = realpath_dts_to_source.load(path).a;
    }
    if (output) return {output->resolved, output->source};
    return {nullptr, file->file_name()};
}

void ProjectReferenceFileMapper::resolve_symlink(HasFileName* file) {
    auto path = file->path_key();
    if (TsOptions::ParsedCommandLine::compiler_options(config)->preserve_symlinks != TSTrue
        || realpath_dts_to_source.load(path).b)
        return;
    TsOptions::SourceOutputAndProjectReference* source{};
    if (file->file_name().contains_lowercase_directory_sequence("/node_modules/"))
        if (auto real_path = to_path_key(loading_from->realpath(file->file_name())); real_path != path)
            source = get_project_reference_from_output_dts(real_path);
    realpath_dts_to_source.store(path, source);
}

bool ProjectReferenceFileMapper::range_resolved_project_reference(
    Func<bool(PathKey, TsOptions::ParsedCommandLine*, TsOptions::ParsedCommandLine*, int)> f) {
    if (len(this->config->project_references()) == 0) return false;
    auto seen_ref = Collections::new_set_with_size_hint<PathKey>(len(references_in_config_file));
    auto root_config_path2 = this->root_config_path();
    seen_ref->add(root_config_path2);
    return range_resolved_reference_worker(references_in_config_file[root_config_path2], f, this->config, seen_ref);
}

bool ProjectReferenceFileMapper::range_resolved_reference_worker(
    Slice<PathKey> references, Func<bool(PathKey, TsOptions::ParsedCommandLine*, TsOptions::ParsedCommandLine*, int)> f,
    TsOptions::ParsedCommandLine* parent, Collections::Set<PathKey>* seen_ref) {
    for (auto [index, path] : enumerate(references)) {
        if (!seen_ref->add_if_absent(path)) continue;
        auto [config, _2] = config_to_project_reference.find(path);
        if (!f(path, config, parent, index)) return false;
        if (!range_resolved_reference_worker(references_in_config_file[path], f, config, seen_ref)) return false;
    }
    return true;
}

struct ProjectReferenceParser {
    FileLoader* loader{};
    WorkGroup* wg{};
    Collections::SyncMap<PathKey, ProjectReferenceParseTask*> tasks_by_file_name{};
    void parse(Slice<ProjectReferenceParseTask*> tasks) {
        start(tasks);
        wg->run_and_wait();
        init_mapper(tasks);
    }

    void start(Slice<ProjectReferenceParseTask*> tasks) {
        for (auto [i, task] : enumerate(tasks)) {
            auto path = to_path_key(task->config_name);
            if (auto [loaded_task, loaded] = tasks_by_file_name.load_or_store(path, task); loaded) {
                tasks[i] = loaded_task;
            } else {
                wg->queue(own([=, this]() mutable {
                    task->parse(this);
                    start(task->sub_tasks);
                }));
            }
        }
    }

    void init_mapper(Slice<ProjectReferenceParseTask*> tasks) {
        auto total_references = tasks_by_file_name.size() + 1;
        auto mapper = loader->project_references;
        mapper->config_to_project_reference = make_map<PathKey, TsOptions::ParsedCommandLine*>(total_references);
        mapper->references_in_config_file = make_map<PathKey, Slice<PathKey>>(total_references);
        mapper->source_to_project_reference = make_map<PathKey, TsOptions::SourceOutputAndProjectReference*>();
        mapper->output_dts_to_project_reference = make_map<PathKey, TsOptions::SourceOutputAndProjectReference*>();
        auto references = init_mapper_worker(tasks, create<Collections::Set<ProjectReferenceParseTask*>>());
        mapper->references_in_config_file.set(mapper->root_config_path(), references);
    }

    Slice<PathKey> init_mapper_worker(Slice<ProjectReferenceParseTask*> tasks,
                                      Collections::Set<ProjectReferenceParseTask*>* seen) {
        if (len(tasks) == 0) return nullptr;
        auto mapper = loader->project_references;
        auto results = make_slice<PathKey>(0, len(tasks));
        for (auto task : tasks) {
            auto path = to_path_key(task->config_name);
            results.push(path);
            if (!seen->add_if_absent(task)) continue;
            mapper->config_to_project_reference.set(path, task->resolved);
            if (task->resolved && mapper->config->config_file != task->resolved->config_file) {
                Maps::copy(mapper->source_to_project_reference, task->resolved->source_to_project_reference);
                Maps::copy(mapper->output_dts_to_project_reference, task->resolved->output_dts_to_project_reference);
            }
            mapper->references_in_config_file.set(path, init_mapper_worker(task->sub_tasks, seen));
        }
        return results;
    }
};

void ProjectReferenceParseTask::parse(ProjectReferenceParser* project_reference_parser) {
    auto loader = project_reference_parser->loader;
    resolved = loader->host->get_resolved_project_reference(config_name, to_path_key(config_name));
    if (!resolved) return;
    resolved->parse_input_output_names();
    if (auto sub_references = resolved->resolved_project_reference_paths(); len(sub_references) > 0)
        sub_tasks = create_project_reference_parse_tasks(sub_references);
}

}
