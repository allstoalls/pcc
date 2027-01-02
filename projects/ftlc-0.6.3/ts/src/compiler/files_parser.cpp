// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
void ParseTask::load(FileLoader* loader) {
    loaded = true;
    if (!parse_task_result) parse_task_result = create<ParseTaskResult>();
    if (is_for_automatic_type_directive) return loader->resolve_automatic_type_directives(this);
    if (failed_lookup) return;
    auto [redirect, redirect_path] = loader->project_references->get_parse_file_redirect(this);
    if (redirect != "") {
        add_sub_task(ResolvedRef{.file_name = redirect, .path = redirect_path, .include_reason = include_reason},
                     lib_file);
        redirected_parse_task = sub_tasks[0];
        return;
    }
    auto compiler_options = TsOptions::ParsedCommandLine::compiler_options(loader->opts.config);
    if (normalized_file_path.has_extension() && compiler_options->allow_non_ts_extensions != TSTrue)
        if (auto wrong = loader->unsupported_extension(normalized_file_path, normalized_file_path)) {
            wrong->diagnostic_reason = include_reason;
            parse_task_result->processing_diagnostics.push(wrong);
            return;
        }
    loader->total_file_count.add(1);
    if (lib_file) {
        loader->lib_file_count.add(1);
        parse_task_result->metadata = SourceFileMetaData{.implied_node_format = ResolutionModeCommonJS};
    } else {
        parse_task_result->metadata = loader->load_source_file_meta_data(normalized_file_path);
    }
    file = loader->parse_source_file(this);
    if (!file) return;
    sub_tasks =
        make_slice<ParseTask*>(0, len(file->referenced_files) + len(file->imports()) + len(file->module_augmentations));
    if (compiler_options->no_resolve != TSTrue) {
        for (auto [index, ref] : enumerate(file->referenced_files)) {
            auto [resolved_ref_, processing_diagnostic_] =
                loader->resolve_tripleslash_path_reference(ref->file_name, file->file_name(), index);
            if (processing_diagnostic_) parse_task_result->processing_diagnostics.push(processing_diagnostic_);
            else add_sub_task(resolved_ref_);
        }
        loader->resolve_type_reference_directives(this);
    }
    if (compiler_options->no_lib != TSTrue) {
        for (auto [index, lib] : enumerate(file->lib_reference_directives)) {
            auto include_reason = new_referenced_file_include_reason(file_include_kind_lib_reference_directive, path,
                                                                     index, SyntheticImportNone);
            if (auto [name, ok] = TsOptions::get_lib_file_name(lib->file_name); ok) {
                auto lib_file = loader->path_for_lib_file(name);
                add_sub_task(
                    ResolvedRef{
                        .file_name = lib_file->path, .path = lib_file->path_key, .include_reason = include_reason},
                    lib_file);
            } else {
                parse_task_result->processing_diagnostics.push(
                    create(ProcessingDiagnostic{.diagnostic_reason = include_reason}));
            }
        }
    }
    loader->resolve_imports_and_module_augmentations(this);
}

Module::PackageId* package_id_ref(Module::PackageId* id) { return id->name == "" ? nullptr : id; }

void ParseTask::add_sub_task(ResolvedRef ref, LibFile* lib_file) {
    sub_tasks.push(build<ParseTask>([&](ParseTask& o_) {
        o_.normalized_file_path = ref.file_name;
        o_.path = ref.path;
        o_.lib_file = lib_file;
        o_.increase_depth = ref.increase_depth;
        o_.elide_on_depth = ref.elide_on_depth;
        o_.include_reason = ref.include_reason;
        o_.package_id = ref.package_id;
    }));
}

void FilesParser::parse(FileLoader* loader, Slice<ParseTask*> tasks) {
    constexpr int at_once = 100;
    for (int from = 0; from < len(tasks); from += at_once)
        wg->queue(own([=, this] { start(loader, tasks.sub(from, min<int>(from + at_once, len(tasks))), 0); }));
    wg->run_and_wait();
}

void FilesParser::start(FileLoader* loader, Slice<ParseTask*> tasks, int depth) {
    for (auto task : tasks) {
        if (task->path == "") panic(Str("parse task must have a path key: ") + task->normalized_file_path.as_string());
        auto [data, known] = task_data_by_path.load(task->path);
        if (!known) {
            auto lower_case = to_path_key(task->path.case_insensitive_key());
            tie(data, known) = task_data_by_path.load_or_store(
                task->path,
                create(ParseTaskData{.task = task, .path_lower_case = lower_case, .lowest_depth = Math::max_int}));
        }
        task->data = data;
        if (known) visit(loader, task, depth);
        else {
            if (!task->is_for_automatic_type_directive) loader->host->fs()->expect(task->normalized_file_path);
            wg->queue(own([=, this] { visit(loader, task, depth); }));
        }
    }
}

void FilesParser::visit(FileLoader* loader, ParseTask* task, int depth) {
    auto data = task->data;
    if (data->settled_depth.load() <= depth + task->increase_depth
        && (!task->package_id || data->has_package_id.load()))
        return;
    data->mu.lock();
    if (data->busy) data->waiting.push(own([=, this] { visit_alone(loader, task, depth); }));
    bool first = !data->busy;
    data->busy = true;
    data->mu.unlock();
    if (!first) return;
    visit_alone(loader, task, depth);
    for (;;) {
        data->mu.lock();
        auto next = data->waiting;
        data->waiting = nullptr;
        data->busy = len(next) > 0;
        data->mu.unlock();
        if (!len(next)) return;
        for (auto& f : next) f();
    }
}

void FilesParser::visit_alone(FileLoader* loader, ParseTask* task, int depth) {
    auto data = task->data;
    auto shared = data->task;
    if (!data->has_package_id.load() && task->package_id)
        data->package_id = *task->package_id, data->has_package_id.store(true);
    auto current_depth = task->increase_depth ? depth + 1 : depth;
    auto start_sub_tasks = current_depth < data->lowest_depth;
    if (start_sub_tasks) data->lowest_depth = current_depth;
    if (task->elide_on_depth && current_depth > max_depth) return;
    if (!shared->loaded) {
        shared->load(loader);
        if (shared->redirected_parse_task) start_sub_tasks = true;
    }
    if (start_sub_tasks) start(loader, shared->sub_tasks, data->lowest_depth);
    data->settled_depth.store(data->lowest_depth);
}

ProcessedFiles FilesParser::get_processed_files(FileLoader* loader) {
    auto options = TsOptions::ParsedCommandLine::compiler_options(loader->opts.config);
    auto total_file_count = int(loader->total_file_count.load());
    auto lib_file_count = int(loader->lib_file_count.load());
    auto lib_files = make_slice<SourceFile*>(0, lib_file_count);
    auto files = make_slice<SourceFile*>(0, total_file_count - lib_file_count);
    ProcessedFiles all{};
    all.files_parser = this;
    all.project_reference_file_mapper = loader->project_references;
    all.tasks_by_path = make_map<PathKey, ParseTask*>(total_file_count);
    all.results = make_slice<ParseTaskResult*>(0, total_file_count + 1);
    auto seen_by_lower_case = make_map<PathKey, ParseTaskData*>();
    auto seen_in_other_case = [&](ParseTaskData* data) -> ParseTaskData* {
        if (len(seen_by_lower_case))
            if (auto [seen, ok] = seen_by_lower_case.find(data->path_lower_case); ok) return seen;
        if (data->path_lower_case == data->task->path) return nullptr;
        if (auto lower = task_data_by_path.load(data->path_lower_case).a; lower && lower->collected) return lower;
        seen_by_lower_case.set(data->path_lower_case, data);
        return nullptr;
    };
    HashMap<Module::PackageId, SourceFile*> package_id_to_source_file{};
    auto differs_in_case = [&](ParseTaskData* existing, Str current, FileIncludeReason* reason) {
        bool explained = !FileIncludeReason::is_referenced_file(reason)
            && Slices::contains_func(existing->include_reasons, FileIncludeReason::is_referenced_file);
        Str name = existing->task->normalized_file_path;
        all.processing_diagnostics.push(create(ProcessingDiagnostic{
            .file = existing->task->path,
            .diagnostic_reason = reason,
            .message = explained ? Already_included_file_name_0_differs_from_file_name_1_only_in_casing
                                 : File_name_0_differs_from_already_included_file_name_1_only_in_casing,
            .args = explained ? slice_of<Str>(name, current) : slice_of<Str>(current, name)}));
    };
    auto collect_files = [&](this auto& collect_files, Slice<ParseTask*> tasks) -> void {
        for (auto task : tasks) {
            auto include_reason = task->include_reason;
            auto data = task->data;
            if (!task->redirected_parse_task && !task->is_for_automatic_type_directive && data) {
                task = data->task;
                auto file = task;
                while (file->redirected_parse_task) file = file->redirected_parse_task;
                if (file->loaded) file->data->include_reasons.push(include_reason);
            }
            if (!task->loaded || data->collected) continue;
            data->collected = true;
            if (auto existing = seen_in_other_case(data))
                differs_in_case(existing, task->normalized_file_path, include_reason);
            auto result = task->parse_task_result;
            for (auto trace : result->type_resolutions_trace) loader->host->trace(trace.message, trace.args);
            for (auto trace : result->resolutions_trace) loader->host->trace(trace.message, trace.args);
            auto file = task->file;
            auto path = task->path;
            if (options->deduplicate_packages != TSFalse && data->package_id.name != "") {
                if (auto [package_id_file, exists] = package_id_to_source_file.find(data->package_id); exists) {
                    all.redirect_targets_map.ref(package_id_file->path_key()).push(task->normalized_file_path);
                    auto redirect = build<RedirectsFile>([&](RedirectsFile& o_) {
                        o_.index = len(files) + len(all.redirect_files_by_path);
                        o_.file_name_ = task->normalized_file_path;
                        o_.path = path;
                        o_.target = package_id_file->path_key();
                    });
                    all.redirect_files_by_path.ref(path) = redirect;
                    continue;
                } else if (file) {
                    package_id_to_source_file.ref(data->package_id) = file;
                }
            }
            collect_files(task->sub_tasks);
            if (task->redirected_parse_task) {
                all.output_file_to_project_reference_source.ref(task->redirected_parse_task->path) = task->file_name();
                continue;
            }
            all.processing_diagnostics.push_all(result->processing_diagnostics);
            if (file || task->is_for_automatic_type_directive) all.results.push(result);
            if (!file) continue;
            if (task->lib_file) {
                lib_files.push(file);
                all.lib_files.ref(path) = task->lib_file;
            } else {
                files.push(file);
            }
            all.tasks_by_path.set(path, task);
        }
    };
    collect_files(loader->root_tasks);
    loader->sort_libs(lib_files);
    all.files = concat(lib_files, files);
    for (auto [i, file] : enumerate(all.files)) file->index_in_program = i;
    for (auto [_, redirect_file] : all.redirect_files_by_path) redirect_file->index += len(lib_files);
    for (auto key : Slices::sorted(loader->path_for_lib_file_resolutions.keys())) {
        auto value = loader->path_for_lib_file_resolutions.load(key).a;
        all.results.push(create(
            ParseTaskResult{.resolutions_in_file = map_of<Module::ModeAwareCacheKey, Module::ResolvedModule*>(
                                {{Module::ModeAwareCacheKey{.name = value->library_name, .mode = ModuleKindCommonJS},
                                  value->resolution}}),
                            .has_diagnostics = true}));
        for (auto trace : value->trace) loader->host->trace(trace.message, trace.args);
    }
    return all;
}

ParseTaskResult& ProcessedFiles::result_of(PathKey path) {
    static ParseTaskResult none{};
    auto task = tasks_by_path[path];
    return task ? *task->parse_task_result : none;
}

Slice<FileIncludeReason*> ProcessedFiles::include_reasons(PathKey path) {
    auto data = files_parser->task_data_by_path.load(path).a;
    return data ? data->include_reasons : nullptr;
}

}
