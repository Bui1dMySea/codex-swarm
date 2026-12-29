"""One fresh WASI instance per operation. Default to no workspace and no inherited I/O."""

import os
import sys
import time
from pathlib import Path

import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from swarm_paths import RUNTIME as ROOT
os.environ["RAYON_NUM_THREADS"] = "4"
sys.path.insert(0, str(ROOT / "py"))
import wasmtime as wasm  # noqa: E402

LIMIT = 192 * 1024 * 1024
FUEL = 3_000_000_000


class Runner:
    def __init__(self):
        cfg = wasm.Config()
        cfg.consume_fuel = True
        cfg.cranelift_opt_level = "none"
        self.engine = wasm.Engine(cfg)
        self.module = wasm.Module.from_file(
            self.engine, str(ROOT / "cpython/python.wasm")
        )
        self.linker = wasm.Linker(self.engine)
        self.linker.define_wasi()

    def run(self, script, dirs=(), fuel=FUEL):
        start = time.monotonic()
        out, err = bytearray(), bytearray()

        def capture(buf):
            def write(chunk):
                n = max(0, 65536 - len(buf))
                buf.extend(chunk[:n])
                return len(chunk)

            return write

        config = wasm.WasiConfig()
        config.argv = ["/python.wasm", "-S", "-B", "-P", "-c", script]
        config.env = [("PYTHONHOME", "/"), ("PYTHONUTF8", "1")]
        config.preopen_dir(str(ROOT / "cpython/lib"), "/lib", False)
        for path, name, mutable in dirs:
            config.preopen_dir(str(path), name, mutable)
        config.stdout_custom = capture(out)
        config.stderr_custom = capture(err)
        code = 0
        with wasm.Store(self.engine) as store:
            store.set_limits(memory_size=LIMIT, instances=1, memories=1)
            store.set_fuel(fuel)
            store.set_wasi(config)
            instance = self.linker.instantiate(store, self.module)
            try:
                instance.exports(store)["_start"](store)
            except wasm.ExitTrap as exc:
                code = exc.code
            except wasm.Trap as exc:
                if exc.trap_code != wasm.TrapCode.OUT_OF_FUEL:
                    raise
                code = "OUT_OF_FUEL"
            used = fuel - store.get_fuel()
        return dict(
            code=code,
            stdout=out.decode("utf8", "replace"),
            stderr=err.decode("utf8", "replace"),
            fuel=used,
            seconds=round(time.monotonic() - start, 3),
        )


# The code below runs entirely inside the guest. Never import or execute the supplied Python on the host.
TEST_SCRIPT = """
import json, sys, io, contextlib
cases=json.loads(ARGS_JSON)
results=[]
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    scope={'__name__':'candidate'}
    exec(compile(open(SOURCE_FILE).read(),SOURCE_FILE,'exec'),scope)
    fn=scope[FUNCTION_NAME]
    for args in cases:
        try:
            value=fn(*args)
            results.append({'value':json.loads(json.dumps(value,allow_nan=False))})
        except Exception as err:
            results.append({'error':type(err).__name__+' · '+str(err)[:250]})
print(json.dumps(results,allow_nan=False,ensure_ascii=False))
"""


def evaluate(runner, path, data):
    prelude = "ARGS_JSON=%r\nSOURCE_FILE=%r\nFUNCTION_NAME=%r\n" % (
        json.dumps(data["args"], ensure_ascii=False),
        "/work/" + data["file"],
        data["function"],
    )
    res = runner.run(prelude + TEST_SCRIPT, [(path, "/work", False)])
    if res["code"] != 0:
        return {"error": res["stderr"].strip()[-420:] or "WASI · " + str(res["code"])}
    try:
        results = json.loads(res["stdout"])
        if not isinstance(results, list) or len(results) != len(data["args"]):
            raise ValueError("missing results")
        return {"values": results}
    except (ValueError, RecursionError) as exc:
        return {"error": "结果不完整或超出输出限制 · " + type(exc).__name__}


def main():
    start = time.monotonic()
    data = json.load(sys.stdin)
    import re

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}\.py", data["file"]):
        raise ValueError("invalid file")
    orig = Path.cwd() / "original"
    work = Path.cwd() / "work"
    orig.mkdir(mode=0o700)
    work.mkdir(mode=0o700)
    (orig / data["file"]).write_text(data["source"])
    runner = Runner()
    # Only this trusted literal writer receives a writable directory.
    writer = "with open(%r,'x') as f:\n    f.write(%r)" % (
        "/work/" + data["file"],
        data["candidate"],
    )
    out = runner.run(writer, [(work, "/work", True)])
    if out["code"] != 0:
        raise RuntimeError("copy failed: " + str(out["code"]))
    before = evaluate(runner, orig, data)
    after = evaluate(runner, work, data)
    print(
        json.dumps(
            dict(
                before=before, after=after, seconds=round(time.monotonic() - start, 3)
            ),
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
