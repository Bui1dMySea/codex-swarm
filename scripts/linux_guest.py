"""Trusted bootstrap. Never load project files or import project code before isolate()."""

import ctypes as ct
import errno
import json
import os
import resource
import sys

# Load standard extension modules while the trusted interpreter can access its own
# shared libraries. There is no dynamic loader or system directory inside the jail.
import bz2, csv, decimal, hashlib, lzma, math, random, select, socket, ssl, sqlite3  # noqa: E401, F401
import array, binascii, datetime, fcntl, mmap, pyexpat, signal, subprocess, unicodedata, zlib  # noqa: E401, F401
import _asyncio, _contextvars, _queue, _uuid, _opcode, _heapq, _pickle, _struct, _socket, _posixsubprocess  # noqa: E401, F401
import _elementtree, _multibytecodec, _csv, _statistics, _zoneinfo, _bisect, _blake2  # noqa: E401, F401


def checked(code, label):
    if code < 0:
        raise RuntimeError(f"{label} refused ({code}, errno={ct.get_errno()})")
    return code


def isolate(root, *, research=False):
    if (
        os.getpid() != 1
        or os.geteuid() != 0
        or any(n != "lo" for _, n in socket.if_nameindex())
    ):
        raise RuntimeError("missing private namespaces or bootstrap privileges")
    lib = ct.CDLL(None, use_errno=True)
    sec = ct.CDLL("libseccomp.so.2", use_errno=True)
    sec.seccomp_init.restype = ct.c_void_p
    sec.seccomp_rule_add.argtypes = (ct.c_void_p, ct.c_uint32, ct.c_int, ct.c_uint)
    sec.seccomp_load.argtypes = (ct.c_void_p,)
    sec.seccomp_release.argtypes = (ct.c_void_p,)
    ctx = sec.seccomp_init(0x00050000 | errno.EPERM)
    if not ctx:
        raise RuntimeError("seccomp_init failed")
    allowed = """read write readv writev close fstat stat lstat newfstatat statx
    openat access faccessat faccessat2 readlink readlinkat lseek getdents64 pread64
    getcwd chdir dup dup2 dup3 fcntl close_range
    brk mmap mremap munmap madvise mprotect arch_prctl
    clock_gettime clock_nanosleep gettimeofday nanosleep time
    getpid getppid gettid getuid geteuid getgid getegid getgroups
    getrusage getrlimit prlimit64 sched_getaffinity sched_yield getrandom
    futex rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack
    poll ppoll select pselect6 restart_syscall sysinfo uname exit exit_group""".split()
    for name in allowed:
        nr = checked(sec.seccomp_syscall_resolve_name(name.encode()), name)
        checked(sec.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0), name)
    checked(lib.close_range(3, ct.c_uint(-1), 0), "close_range")
    for kind, limit in [
        (resource.RLIMIT_CPU, 600 if research else 12),
        (resource.RLIMIT_AS, (16384 if research else 768) * 1024**2),
        (resource.RLIMIT_NPROC, 0),
        (resource.RLIMIT_FSIZE, (65536 if research else 128) * 1024),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_NOFILE, 64),
    ]:
        resource.setrlimit(kind, (limit, limit))
    checked(lib.prctl(38, 1, 0, 0, 0), "no_new_privs")
    with open("/proc/sys/kernel/cap_last_cap") as cap_limit:
        last = int(cap_limit.read())
    for cap in range(last + 1):
        checked(lib.prctl(24, cap, 0, 0, 0), "drop bounding capability")
    os.chdir(root)
    os.chroot(".")
    os.chdir("/work")
    os.setgroups([])
    os.setresgid(65534, 65534, 65534)
    os.setresuid(65534, 65534, 65534)
    checked(lib.prctl(4, 0, 0, 0, 0), "non-dumpable")
    if (
        os.getresuid() != (65534,) * 3
        or os.getresgid() != (65534,) * 3
        or os.getgroups()
    ):
        raise RuntimeError("privilege drop failed")
    checked(sec.seccomp_load(ctx), "seccomp")
    sec.seccomp_release(ctx)
    sys.path[:] = ["/runtime.zip"]
    sys.path_importer_cache.clear()
    for name, module in list(sys.modules.items()):
        if hasattr(module, "__path__"):
            module.__path__ = ["/runtime.zip/" + name.replace(".", "/")]
    os.environ.clear()
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    sys.executable = "/python"
    sys.prefix = sys.base_prefix = sys.exec_prefix = sys.base_exec_prefix = "/"


class Results:
    def __init__(self):
        self.tests = {}

    def pytest_collection_finish(self, session):
        for item in session.items:
            self.tests[item.nodeid] = "missing"

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or not report.passed:
            self.tests[report.nodeid] = report.outcome


def main():
    root, *tests = sys.argv[1:]
    sys.argv[:] = ["pytest"]
    isolate(root)
    import pytest

    sys.path.append("/work")
    results = Results()
    code = pytest.main(
        [
            "-q",
            "--color=no",
            "--tb=short",
            "--capture=sys",
            "--noconftest",
            "-p",
            "no:logging",
            "-p",
            "no:cacheprovider",
            "-c",
            "/work/pytest.ini",
            *tests,
        ],
        plugins=[results],
    )
    print(
        "\nTAL_PYTEST_RESULT=" + json.dumps(results.tests, ensure_ascii=True),
        flush=True,
    )
    return int(code)


if __name__ == "__main__":
    sys.exit(main())
