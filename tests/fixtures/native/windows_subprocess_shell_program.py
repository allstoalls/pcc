"""Windows-only suffix for the existing machine-provider native CI probe."""

import locale
import os
import platform
import subprocess
import sys

print(locale.getencoding())
print(platform.machine())
print(bool(subprocess.check_output("ver", stdin=subprocess.DEVNULL,
      stderr=subprocess.DEVNULL, text=True, encoding="locale", shell=True).strip()))
print(repr(b"\xc3\xa9\r\n".decode("cp65001")))
print(repr(subprocess.check_output('type "' + sys.argv[3] + '"', shell=True,
      stderr=subprocess.DEVNULL, encoding="locale")))
result = subprocess.run('echo "a b" & echo c^|d', shell=True, capture_output=True,
                        encoding="locale")
print(result.returncode, repr(result.stdout), repr(result.stderr), result.args)
environment = dict(os.environ, ComSpec=r"X:\invalid\cmd.exe", PCC_SHELL_PROBE="kept")
result = subprocess.run("echo %PCC_SHELL_PROBE%", shell=True, env=environment, cwd=sys.argv[1],
                        stderr=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="locale")
print(result.returncode, repr(result.stdout))
result = subprocess.run("cd", shell=True, cwd=sys.argv[1], stdout=subprocess.PIPE, encoding="locale")
print(result.stdout.strip().lower() == sys.argv[1].lower())
print(repr(subprocess.check_output("set /p PCC_STDIN= & if errorlevel 1 (echo EOF) else (echo DATA)",
      stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, encoding="locale", shell=True)))
with open(sys.argv[2], "rb") as input_file:
    print(repr(subprocess.check_output("set /p PCC_STDIN= & if errorlevel 1 (echo EOF) else (echo DATA)",
          stdin=input_file, stderr=subprocess.DEVNULL, encoding="locale", shell=True)))
    print(not input_file.closed)
try:
    subprocess.run("exit /b 7", shell=True, check=True)
except subprocess.CalledProcessError as error:
    print(error.returncode, error.cmd)
try:
    subprocess.run('"' + os.environ["SystemRoot"] + r'\System32\ping.exe" -n 6 127.0.0.1 >nul',
                   shell=True, capture_output=True, timeout=0.125)
except subprocess.TimeoutExpired as error:
    print("timeout", error.timeout)
