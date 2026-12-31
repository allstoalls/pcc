"""The headers of the macOS kernel and its libraries that event loops use.

kqueue, mounted file systems, link-level addresses, Mach's clocks and counters,
and the program's own image. Every number is that of the macOS SDK on arm64.
"""
import re
import subprocess

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.owned_c_execution import compile_and_run_owned_c

DARWIN = "arm64-apple-darwin"
MACOS_ONLY = ("sys/event.h", "sys/filio.h", "sys/mount.h", "net/if_types.h", "net/if_dl.h", "crt_externs.h",
              "mach-o/dyld.h", "mach/mach_time.h", "sys/sysctl.h")
INCLUDES = "".join(f"#include <{name}>\n" for name in ("sys/types.h", "sys/socket.h", "stddef.h", "mach/mach.h",
                                                       *MACOS_ONLY))
FACTS = """
EVFILT_READ = -1; EVFILT_WRITE = -2; EVFILT_AIO = -3; EVFILT_VNODE = -4; EVFILT_PROC = -5; EVFILT_SIGNAL = -6;
EVFILT_TIMER = -7; EVFILT_MACHPORT = -8; EVFILT_FS = -9; EVFILT_USER = -10; EVFILT_VM = -12; EVFILT_EXCEPT = -15;
EV_ADD = 1; EV_DELETE = 2; EV_ENABLE = 4; EV_DISABLE = 8; EV_ONESHOT = 16; EV_CLEAR = 32; EV_RECEIPT = 64; EV_DISPATCH
= 128; EV_UDATA_SPECIFIC = 256; EV_DISPATCH2 = 384; EV_VANISHED = 512; EV_SYSFLAGS = 61440; EV_FLAG0 = 4096; EV_FLAG1
= 8192; EV_POLL = 4096; EV_OOBAND = 8192; EV_ERROR = 16384; EV_EOF = 32768; NOTE_TRIGGER = 16777216; NOTE_FFNOP = 0;
NOTE_FFAND = 1073741824; NOTE_FFOR = 2147483648; NOTE_FFCOPY = 3221225472; NOTE_FFCTRLMASK = 3221225472;
NOTE_FFLAGSMASK = 16777215; NOTE_LOWAT = 1; NOTE_OOB = 2; NOTE_DELETE = 1; NOTE_WRITE = 2; NOTE_EXTEND = 4;
NOTE_ATTRIB = 8; NOTE_LINK = 16; NOTE_RENAME = 32; NOTE_REVOKE = 64; NOTE_NONE = 128; NOTE_FUNLOCK = 256; NOTE_EXIT =
2147483648; NOTE_FORK = 1073741824; NOTE_EXEC = 536870912; NOTE_SIGNAL = 134217728; NOTE_EXITSTATUS = 67108864;
NOTE_EXIT_DETAIL = 33554432; NOTE_PDATAMASK = 1048575; NOTE_PCTRLMASK = -1048576; NOTE_SECONDS = 1; NOTE_USECONDS = 2;
NOTE_NSECONDS = 4; NOTE_ABSOLUTE = 8; NOTE_LEEWAY = 16; NOTE_CRITICAL = 32; NOTE_BACKGROUND = 64;
NOTE_MACH_CONTINUOUS_TIME = 128; NOTE_MACHTIME = 256; NOTE_TRACK = 1; NOTE_TRACKERR = 2; NOTE_CHILD = 4; FIOSETOWN =
2147772028; FIOGETOWN = 1074030203; FIODTYPE = 1074030202; MFSTYPENAMELEN = 16; MNAMELEN = 1024; MNT_RDONLY = 1;
MNT_SYNCHRONOUS = 2; MNT_NOEXEC = 4; MNT_NOSUID = 8; MNT_NODEV = 16; MNT_UNION = 32; MNT_ASYNC = 64; MNT_CPROTECT =
128; MNT_EXPORTED = 256; MNT_REMOVABLE = 512; MNT_QUARANTINE = 1024; MNT_LOCAL = 4096; MNT_QUOTA = 8192; MNT_ROOTFS =
16384; MNT_DOVOLFS = 32768; MNT_DONTBROWSE = 1048576; MNT_IGNORE_OWNERSHIP = 2097152; MNT_AUTOMOUNTED = 4194304;
MNT_JOURNALED = 8388608; MNT_NOUSERXATTR = 16777216; MNT_DEFWRITE = 33554432; MNT_MULTILABEL = 67108864; MNT_NOFOLLOW
= 134217728; MNT_NOATIME = 268435456; MNT_SNAPSHOT = 1073741824; MNT_WAIT = 1; MNT_NOWAIT = 2; MNT_DWAIT = 4;
IFT_OTHER = 1; IFT_ETHER = 6; IFT_PPP = 23; IFT_LOOP = 24; IFT_SLIP = 28; IFT_GIF = 55; IFT_CELLULAR = 255;
CPU_STATE_USER = 0; CPU_STATE_SYSTEM = 1; CPU_STATE_IDLE = 2; CPU_STATE_NICE = 3; CPU_STATE_MAX = 4; TASK_BASIC_INFO =
18; TASK_BASIC_INFO_COUNT = 10; HOST_VM_INFO = 2; HOST_VM_INFO_COUNT = 15; HOST_CPU_LOAD_INFO = 3;
HOST_CPU_LOAD_INFO_COUNT = 4; PROCESSOR_CPU_LOAD_INFO = 2; MACH_PORT_NULL = 0; MACH_TASK_BASIC_INFO = 20;
MACH_TASK_BASIC_INFO_COUNT = 12; KERN_SUCCESS = 0; KERN_INVALID_ARGUMENT = 4; KERN_RESOURCE_SHORTAGE = 6; KERN_ABORTED
= 14; KERN_OPERATION_TIMED_OUT = 49; CTL_KERN = 1; CTL_VM = 2; CTL_VFS = 3; CTL_NET = 4; CTL_HW = 6; CTL_MACHDEP = 7;
KERN_OSTYPE = 1; KERN_OSRELEASE = 2; KERN_VERSION = 4; KERN_MAXPROC = 6; KERN_MAXFILES = 7; KERN_ARGMAX = 8;
KERN_HOSTNAME = 10; KERN_PROC = 14; KERN_PROC_PID = 1; KERN_BOOTTIME = 21; KERN_MAXFILESPERPROC = 29; KERN_PROCARGS2 =
49; VM_LOADAVG = 2; HW_MACHINE = 1; HW_MODEL = 2; HW_NCPU = 3; HW_PAGESIZE = 7; HW_MEMSIZE = 24; sizeof(struct kevent)
= 32; offsetof(struct kevent, ident) = 0; offsetof(struct kevent, filter) = 8; offsetof(struct kevent, flags) = 10;
offsetof(struct kevent, fflags) = 12; offsetof(struct kevent, data) = 16; offsetof(struct kevent, udata) = 24;
sizeof(struct fsid) = 8; offsetof(struct fsid, val) = 0; sizeof(struct statfs) = 2168; offsetof(struct statfs,
f_bsize) = 0; offsetof(struct statfs, f_iosize) = 4; offsetof(struct statfs, f_blocks) = 8; offsetof(struct statfs,
f_bfree) = 16; offsetof(struct statfs, f_bavail) = 24; offsetof(struct statfs, f_files) = 32; offsetof(struct statfs,
f_ffree) = 40; offsetof(struct statfs, f_fsid) = 48; offsetof(struct statfs, f_owner) = 56; offsetof(struct statfs,
f_type) = 60; offsetof(struct statfs, f_flags) = 64; offsetof(struct statfs, f_fssubtype) = 68; offsetof(struct
statfs, f_fstypename) = 72; offsetof(struct statfs, f_mntonname) = 88; offsetof(struct statfs, f_mntfromname) = 1112;
offsetof(struct statfs, f_flags_ext) = 2136; offsetof(struct statfs, f_reserved) = 2140; sizeof(struct sockaddr_dl) =
20; offsetof(struct sockaddr_dl, sdl_len) = 0; offsetof(struct sockaddr_dl, sdl_family) = 1; offsetof(struct
sockaddr_dl, sdl_index) = 2; offsetof(struct sockaddr_dl, sdl_type) = 4; offsetof(struct sockaddr_dl, sdl_nlen) = 5;
offsetof(struct sockaddr_dl, sdl_alen) = 6; offsetof(struct sockaddr_dl, sdl_slen) = 7; offsetof(struct sockaddr_dl,
sdl_data) = 8; sizeof(struct mach_timebase_info) = 8; offsetof(struct mach_timebase_info, numer) = 0; offsetof(struct
mach_timebase_info, denom) = 4; sizeof(struct time_value) = 8; offsetof(struct time_value, seconds) = 0;
offsetof(struct time_value, microseconds) = 4; sizeof(struct mach_task_basic_info) = 48; offsetof(struct
mach_task_basic_info, virtual_size) = 0; offsetof(struct mach_task_basic_info, resident_size) = 8; offsetof(struct
mach_task_basic_info, resident_size_max) = 16; offsetof(struct mach_task_basic_info, user_time) = 24; offsetof(struct
mach_task_basic_info, system_time) = 32; offsetof(struct mach_task_basic_info, policy) = 40; offsetof(struct
mach_task_basic_info, suspend_count) = 44; sizeof(struct vm_statistics) = 60; offsetof(struct vm_statistics,
free_count) = 0; offsetof(struct vm_statistics, active_count) = 4; offsetof(struct vm_statistics, inactive_count) = 8;
offsetof(struct vm_statistics, wire_count) = 12; offsetof(struct vm_statistics, zero_fill_count) = 16; offsetof(struct
vm_statistics, reactivations) = 20; offsetof(struct vm_statistics, pageins) = 24; offsetof(struct vm_statistics,
pageouts) = 28; offsetof(struct vm_statistics, faults) = 32; offsetof(struct vm_statistics, cow_faults) = 36;
offsetof(struct vm_statistics, lookups) = 40; offsetof(struct vm_statistics, hits) = 44; offsetof(struct
vm_statistics, purgeable_count) = 48; offsetof(struct vm_statistics, purges) = 52; offsetof(struct vm_statistics,
speculative_count) = 56; sizeof(struct processor_cpu_load_info) = 16; offsetof(struct processor_cpu_load_info,
cpu_ticks) = 0; sizeof(struct task_basic_info) = 40; offsetof(struct task_basic_info, suspend_count) = 0;
offsetof(struct task_basic_info, virtual_size) = 4; offsetof(struct task_basic_info, resident_size) = 12;
offsetof(struct task_basic_info, user_time) = 20; offsetof(struct task_basic_info, system_time) = 28; offsetof(struct
task_basic_info, policy) = 36; sizeof(struct loadavg) = 24; offsetof(struct loadavg, ldavg) = 0; offsetof(struct
loadavg, fscale) = 16
"""
ASSERTIONS = INCLUDES + "".join(
    '_Static_assert(({0}) == ({1}), "{0}");\n'.format(*" ".join(fact.split()).split(" = "))
    for fact in FACTS.split(";"))
PROGRAM = INCLUDES + r"""
#include <errno.h>
#include <ifaddrs.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/param.h>
#include <time.h>
#include <unistd.h>

static void queue(void) {
    int ends[2], queue = kqueue();
    struct kevent change[2], event;
    struct timespec now = {0, 0};
    if (pipe(ends) != 0) exit(1);
    EV_SET(&change[0], ends[0], EVFILT_READ, EV_ADD | EV_CLEAR, 0, 0, (void *)77);
    EV_SET(&change[1], 5, EVFILT_USER, EV_ADD, 0, 0, NULL);
    printf("%d", kevent(queue, change, 2, NULL, 0, NULL));
    printf(" %d", kevent(queue, NULL, 0, &event, 1, &now));
    write(ends[1], "abc", 3);
    printf(" %d", kevent(queue, NULL, 0, &event, 1, &now));
    printf(" %d %d %ld %ld\n", event.ident == (uintptr_t)ends[0], event.filter, (long)event.data, (long)event.udata);
    EV_SET(&change[0], 5, EVFILT_USER, 0, NOTE_TRIGGER, 0, NULL);
    printf("%d %lu\n", kevent(queue, change, 1, &event, 1, &now), (unsigned long)event.ident);
    EV_SET(&change[0], 999, EVFILT_READ, EV_ADD, 0, 0, NULL);
    printf("%d", kevent(queue, change, 1, NULL, 0, NULL));
    printf(" %d\n", errno == EBADF);
}

int main(int argc, char **argv) {
    struct statfs root, *mounts;
    struct loadavg load;
    struct timeval boot;
    size_t size = sizeof load;
    int names[2] = {CTL_VM, VM_LOADAVG};
    mach_timebase_info_data_t base;
    struct ifaddrs *interfaces, *one;
    char path[4 * MAXPATHLEN];
    uint32_t length = sizeof path;
    queue();
    int count = getmntinfo(&mounts, MNT_NOWAIT), found = 0;
    for (int i = 0; i < count; i++) found += strcmp(mounts[i].f_mntonname, "/") == 0;
    printf("%d %s %s %d %d\n", statfs("/", &root), root.f_mntonname, root.f_fstypename, root.f_blocks > root.f_bfree, found);
    printf("%d %d", sysctl(names, 2, &load, &size, NULL, 0), load.fscale > 0);
    names[0] = CTL_KERN; names[1] = KERN_BOOTTIME; size = sizeof boot;
    printf(" %d %d\n", sysctl(names, 2, &boot, &size, NULL, 0), boot.tv_sec > 1000000000);
    uint64_t start = mach_absolute_time();
    printf("%d %d %d\n", mach_timebase_info(&base), base.numer > 0 && base.denom > 0, mach_absolute_time() >= start);
    int links = 0, loopback = 0;
    getifaddrs(&interfaces);
    for (one = interfaces; one != NULL; one = one->ifa_next)
        if (one->ifa_addr->sa_family == AF_LINK) {
            struct sockaddr_dl *link = (struct sockaddr_dl *)one->ifa_addr;
            links += link->sdl_index > 0;
            loopback += link->sdl_type == IFT_LOOP && link->sdl_alen == 0 && strncmp(link->sdl_data, "lo0", link->sdl_nlen) == 0;
        }
    freeifaddrs(interfaces);
    printf("%d %d\n", links > 0, loopback);
    vm_statistics_data_t memory;
    mach_msg_type_number_t words = HOST_VM_INFO_COUNT;
    printf("%d %d", host_statistics(mach_host_self(), HOST_VM_INFO, (host_info_t)&memory, &words), memory.wire_count > 0);
    struct task_basic_info task;
    words = TASK_BASIC_INFO_COUNT;
    printf(" %d %d\n", task_info(mach_task_self(), TASK_BASIC_INFO, (task_info_t)&task, &words), task.resident_size > 100000);
    printf("%d %d %d\n", _NSGetExecutablePath(path, &length), strrchr(path, '/') != NULL,
           strcmp(getenv("PATH"), "") != 0 && *_NSGetEnviron() != NULL && _dyld_image_count() > 0);
    return 0;
}
"""
OUTPUT = """0 0 1 1 -1 3 77
1 5
-1 1
0 / apfs 1 1
0 1 0 1
0 1 1
1 1
0 1 0 1
0 1 1
"""


def _compile(source, target):
    return CEvaluator(backend="self", target_triple=target).compile_translation_units(
        [TranslationUnit("unit.c", None, source)], use_compile_cache=False, use_system_cpp=False)


def test_numbers_and_layouts():
    assert ASSERTIONS.count("_Static_assert") == 230
    _compile(ASSERTIONS + "int main(void) { return 0; }\n", DARWIN)


@pytest.mark.pcc_gate(platforms=("darwin",), architectures=("arm64",))
def test_the_platform_has_the_same_numbers_and_layouts(tmp_path):
    (tmp_path / "unit.c").write_text(ASSERTIONS)
    subprocess.run(["cc", "-w", "-fsyntax-only", str(tmp_path / "unit.c")], check=True, timeout=60)


@pytest.mark.parametrize("name", MACOS_ONLY)
def test_linux_has_no_such_header(name):
    with pytest.raises(Exception, match=re.escape(name)):
        _compile(f"#include <{name}>\nint main(void) {{ return 0; }}\n", "aarch64-unknown-linux-gnu")


@pytest.mark.pcc_gate(platforms=("darwin",), architectures=("arm64",))
def test_program_reference(tmp_path):
    (tmp_path / "program.c").write_text(PROGRAM)
    subprocess.run(["cc", "-w", str(tmp_path / "program.c"), "-o", str(tmp_path / "program")], check=True, timeout=60)
    run = subprocess.run([str(tmp_path / "program")], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, OUTPUT, "")


@pytest.mark.pcc_gate(platforms=("darwin",), architectures=("arm64",))
def test_program_pcc():
    run = compile_and_run_owned_c(PROGRAM)
    assert (run.returncode, run.stdout, run.stderr) == (0, OUTPUT, "")
