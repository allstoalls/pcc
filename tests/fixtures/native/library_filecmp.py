import filecmp, os, tempfile
with tempfile.TemporaryDirectory() as root:
    a, b = os.path.join(root, "a"), os.path.join(root, "b")
    for d, files in ((a, {"same": "1", "diff": "abc", "left": "x", "sub/in": "q"}), (b, {"same": "1", "diff": "abd", "right": "y", "sub/in": "r"})):
        for n, t in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, n)), exist_ok=True)
            with open(os.path.join(d, n), "w") as f: f.write(t)
    print(filecmp.cmp(a + "/same", b + "/same"), filecmp.cmp(a + "/diff", b + "/diff", shallow=False), filecmp.cmpfiles(a, b, ["same", "diff", "left", "zz"], shallow=False))
    d = filecmp.dircmp(a, b, shallow=False)
    print(d.left_list, d.right_list, d.common, d.left_only, d.right_only, d.common_files, d.common_dirs, d.same_files, d.diff_files, d.funny_files, list(d.subdirs), d.subdirs["sub"].diff_files)
    d.left, d.right = "L", "R"
    d.report(); os.chdir(root); filecmp.dircmp("a", "b").report_full_closure()
    try: d.nothing
    except AttributeError as e: print(e)
    filecmp.clear_cache(); print(filecmp.DEFAULT_IGNORES)
