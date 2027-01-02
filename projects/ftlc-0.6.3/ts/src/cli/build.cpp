// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Building {
struct Project {
    RootedFilePath config;
    Slice<int> needs;
    Slice<Str>
        outputs;
    enum { Waiting, Running, Done } state = Waiting;
    int code = 0;
    int process = 0;
    FILE* output = nullptr;
};

struct Build {
    Str cwd;
    Vfs::FS& disk;
    FdWriter& out;
    Func<int(Saved::FS&, Slice<Str>)> check;
    bool is_forced = false, is_dry = false, cleans = false, is_verbose = false, stops = false, pretty = false;
    int at_once = 4;
    Slice<Str> options;
    Slice<RootedFilePath> names;
    Slice<Project> projects;
    Slice<RootedFilePath> path;
    HashMap<Str, int> known = make_map<Str, int>();
    Str cycle;
    void report(Slice<Diagnostic*> errors) {
        DiagnosticWriter::write_format_diagnostics(&out, errors, RootedDirectoryPath(cwd));
    }
    void say(Message* message, Slice<Any> args) { out.write_string(message->localize(args) + "\n"); }
    int add(RootedFilePath config) {
        if (auto [i, ok] = known.find(config); ok) {
            if (i < 0 && cycle == "")
                cycle = Strings::join(Core::map<RootedFilePath, Str>(path, [](auto p) { return Str(p); }), "\n") + "\n"
                    + config;
            return i;
        }
        known.set(config, -1);
        path.push(config);
        ExtendedConfigs cache;
        Saved::FS fs(disk);
        auto parsed = TsOptions::get_parsed_command_line_of_config_file_path(
                          config, to_path_key(Str(config)), create<CompilerOptions>(), nullptr, &fs, &cache)
                          .a;
        Project project{config};
        if (parsed && is_dry && len(parsed->errors)) report(parsed->errors), project.code = 1;
        if (parsed && cleans)
            for (auto file : parsed->file_names()) add_outputs(project, parsed, file);
        if (parsed)
            for (auto needed : parsed->resolved_project_reference_paths())
                if (int i = add(needed); i >= 0) project.needs.push(i);
        path.pop();
        projects.push(project);
        known.set(config, len(projects) - 1);
        return len(projects) - 1;
    }
    void add_outputs(Project& project, TsOptions::ParsedCommandLine* parsed, RootedFilePath file) {
        auto options = TsOptions::ParsedCommandLine::compiler_options(parsed);
        if (is_declaration_file_name(file) || options->no_emit == TSTrue) return;
        auto add_output = [&](RootedFilePath output, bool has_map) {
            if (Slices::contains(parsed->file_names(), output)) return;
            project.outputs.push(output);
            if (has_map) project.outputs.push(output + ".map");
        };
        if (options->emit_declaration_only != TSTrue)
            add_output(OutputPaths::get_output_js_file_name_worker(file, options, parsed),
                       options->source_map == TSTrue);
        if (options->get_emit_declarations() && !file_extension_is(file, extension_json))
            add_output(OutputPaths::get_output_declaration_file_name_worker(file, options, parsed),
                       options->get_are_declaration_maps_enabled());
    }
    Slice<Str> args_of(Project& project) {
        auto args = slice_of<Str>("-p", Str(project.config), "--pretty", pretty ? Str("true") : Str("false"));
        args.push_all(options);
        return args;
    }
    bool is_ready(Project& project) {
        return project.state == Project::Waiting
            && every(project.needs, [&](int i) { return projects[i].state == Project::Done; });
    }
    int run(Project& project) {
        Saved::FS fs(disk);
        fs.is_build = true;
        fs.is_forced = is_forced;
        return check(fs, args_of(project));
    }
    void begin(Project& project) {
        Saved::FS fs(disk);
        fs.open(project.config, args_of(project), pretty);
        bool is_known = fs.load(disk.read_file(RootedFilePath(fs.file)).a);
        if (cleans) {
            for (auto path : project.outputs)
                if (OsFS::kind(path) == 1) is_dry ? out.write_string(path + "\n") : void(unlink(OsFS::z(path)));
            if (is_known && !is_dry) unlink(OsFS::z(fs.file));
            return void(project.state = Project::Done);
        }
        bool stopped = stops && Core::some(project.needs, [&](int i) { return projects[i].code != 0; });
        bool is_current = !is_forced && is_known && fs.old_key == fs.key && !fs.changed();
        if (stopped) project.code = 1;
        else if (is_dry)
            say(is_current ? Project_0_is_up_to_date : A_non_dry_build_would_build_project_0,
                Args(Str(project.config)));
        else if (is_current) {
            if (is_verbose) say(Project_0_is_up_to_date, Args(Str(project.config)));
            out.write_string(fs.output);
            project.code = fs.code;
        } else {
            if (is_verbose) say(Building_project_0, Args(Str(project.config)));
#if defined(__wasm__)
            project.code = run(project);
#else
            if (len(project.needs)) usleep(10000);
            project.output = tmpfile();
            if (!project.output) fail("--build: cannot write to the folder for temporary files");
            out.flush();
            project.process = Core::fork_alone();
            if (project.process < 0) fail("--build: cannot start another process");
            if (!project.process) {
                out.fd = fileno(project.output);
                int code = run(project);
                out.flush();
                _exit(code);
            }
            return void(project.state = Project::Running);
#endif
        }
        project.state = Project::Done;
    }
#if !defined(__wasm__)
    void wait() {
        int state = 0;
        pid_t process = waitpid(-1, &state, 0);
        for (auto& project : projects) {
            if (project.state != Project::Running || project.process != process) continue;
            project.state = Project::Done;
            project.code = WIFEXITED(state) ? WEXITSTATUS(state) : failed_exit_code;
            char bytes[1 << 14];
            lseek(fileno(project.output), 0, SEEK_SET);
            for (ssize_t n; (n = read(fileno(project.output), bytes, sizeof bytes)) > 0;)
                out.write_string({bytes, int(n)});
            fclose(project.output);
            out.flush();
        }
    }
#endif
    int all() {
        for (auto name : names) {
            if (OsFS::kind(name) != 1) {
                report(slice_of<Diagnostic*>(new_compiler_diagnostic(File_0_not_found, Args(Str(name)))));
                return 1;
            }
            add(name);
        }
        if (cycle != "") {
            say(Project_references_may_not_form_a_circular_graph_Cycle_detected_Colon_0, Args(cycle));
            return 4;
        }
        if (is_verbose) {
            Str list;
            for (auto& project : projects) list = list + "\n    * " + Str(project.config);
            say(Projects_in_this_build_Colon_0, Args(list));
        }
        int code = 0;
        for (int left = len(projects); left;) {
            int running = 0;
            for (auto& project : projects) running += project.state == Project::Running;
            for (auto& project : projects)
                if (running < at_once && is_ready(project))
                    begin(project), running += project.state == Project::Running;
#if !defined(__wasm__)
            if (running) wait();
#endif
            left = 0;
            for (auto& project : projects) left += project.state != Project::Done, code = max(code, project.code);
        }
        return code;
    }
};

static Slice<Diagnostic*> errors_of(TsOptions::ParsedCommandLine* command) {
    auto errors = command->errors;
    auto values = as<TsOptions::JsonMap*>(command->raw);
    auto exclude = [&](Str one, Str other) {
        if (Any(true) == values->get_or_zero(one) && Any(true) == values->get_or_zero(other))
            errors.push(new_compiler_diagnostic(Options_0_and_1_cannot_be_combined, Args(one, other)));
    };
    for (auto other : {Str("force"), Str("verbose"), Str("watch")}) exclude("clean", other);
    exclude("watch", "dry");
    return errors;
}

static int run(TsOptions::ParsedCommandLine* command, Str cwd, bool pretty, Vfs::FS& disk, FdWriter& out,
               Func<int(Saved::FS&, Slice<Str>)> check) {
    Build build{cwd, disk, out, check};
    build.pretty = pretty;
    for (auto [name, value] : each(as<TsOptions::JsonMap*>(command->raw))) {
        if (bool is_on = value == Any(true); name == "force") build.is_forced = is_on;
        else if (name == "dry") build.is_dry = is_on;
        else if (name == "clean") build.cleans = is_on;
        else if (name == "verbose") build.is_verbose = is_on;
        else if (name == "stopBuildOnErrors") build.stops = is_on;
        else if (name == "builders") build.at_once = as<int>(value);
        else if (name != "pretty" && name != "watch") {
            Str text = is_on          ? Str("true")
                : value == Any(false) ? Str("false")
                                      : Fmt::sprintf("%v", slice_of<Any>(value));
            build.options.push_all(slice_of<Str>("--" + name, text));
        }
    }
    auto config_in = [](Str folder) {
        return RootedFilePath(folder.n > 1 ? folder + "/tsconfig.json" : folder + "tsconfig.json");
    };
    for (auto name : command->root_file_names_for_diagnostics) {
        Str path = get_normalized_absolute_path(name, cwd);
        bool is_file = OsFS::kind(path) == 1 || file_extension_is(path, extension_json);
        build.names.push(is_file ? RootedFilePath(path) : config_in(path));
    }
    if (!len(build.names)) build.names.push(config_in(cwd));
    return build.all();
}

}
