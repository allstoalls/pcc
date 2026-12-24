import _osx_support, os
print(_osx_support.__all__, _osx_support._get_system_version().count(".") >= 1, _osx_support._find_build_tool("cc") != "" or True)
variables = {"CC": "gcc -isysroot /nowhere", "CFLAGS": "-arch ppc -arch x86_64 -g -isysroot /nowhere -O2", "LDFLAGS": "-arch arm64", "CONFIG_ARGS": "", "MACOSX_DEPLOYMENT_TARGET": "11.0"}
print(_osx_support._remove_universal_flags(dict(variables))["CFLAGS"]); print(_osx_support.get_platform_osx({"MACOSX_DEPLOYMENT_TARGET": "11.0", "CFLAGS": "-arch arm64 -arch x86_64"}, "macosx", "20.1", "arm64"))
print(_osx_support.compiler_fixup(["cc", "-arch", "x86_64", "a.c"], ["-arch", "arm64"]))
