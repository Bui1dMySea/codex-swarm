"""One-command OpenAI API quickstart. Bootstrap before reading the key."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import warnings

ROOT = Path(__file__).resolve().parents[1]


def bootstrap():
    if sys.version_info[:2] != (3, 12) or os.name != "posix":
        sys.exit("请在 Linux 或 macOS 使用 Python 3.12，Windows 请使用 WSL。")
    env = ROOT / ".local" / "quickstart"
    python = env / "bin" / "python"
    files = [ROOT / name for name in ("requirements.txt", "requirements-sdk.txt")]
    stamp = env / ".requirements"
    digest = hashlib.sha256(b"\0".join(f.read_bytes() for f in files)).hexdigest()
    if not python.exists() or not stamp.exists() or stamp.read_text() != digest:
        import fcntl
        env.parent.mkdir(mode=0o700, exist_ok=True)
        child = os.environ.copy()
        child.pop("OPENAI_API_KEY", None)
        with (env.parent / "setup.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not python.exists():
                subprocess.run([sys.executable, "-m", "venv", env], check=True, env=child)
            if not stamp.exists() or stamp.read_text() != digest:
                print("正在安装项目依赖…", flush=True)
                subprocess.run([python, "-m", "pip", "install", "-q", "-r", files[0],
                                "-r", files[1]], check=True, env=child)
                stamp.write_text(digest)
    if Path(sys.prefix).resolve() != env.resolve():
        os.execv(python, [str(python), "-B", str(Path(__file__).resolve()), *sys.argv[1:]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", type=Path, help="运行指定的 OpenAI API 计划")
    mode.add_argument("--resume", help="在原工作目录续接指定任务")
    parser.add_argument("--dry-run", action="store_true", help="只预览计划，不发请求")
    args = parser.parse_args()
    if args.resume and args.dry_run:
        parser.error("--dry-run 只能预览新计划")
    bootstrap()
    secret = os.environ.pop("OPENAI_API_KEY", None)
    import board
    import flow
    import pool
    import public_api

    cwd = Path.cwd().resolve()
    if not cwd.is_relative_to(flow.ROOT):
        sys.exit("请从仓库根目录或配置的工作区内运行。")
    if args.resume:
        if not re.fullmatch("[0-9a-f]{32}", args.resume):
            parser.error("运行 ID 无效")
        payload = flow.payload_for(flow.RUNS / args.resume)
        if payload["cwd"] != str(cwd):
            parser.error("请回到原任务目录续接")
        plan = payload["plan"]
    else:
        plan = json.loads((args.plan or ROOT / "examples/openai.json").read_text())
        pool.validate(plan)
    if not plan.get("leads") or not public_api.enabled(plan):
        parser.error("此入口只运行 OpenAI API 团队。桌面双通道请用 flow.py。")
    if args.dry_run:
        print(json.dumps(pool.command(cwd, plan, action="dry"), ensure_ascii=False, indent=2))
        return
    print(f"{plan['title']} · {len(plan['leads'])} 位负责人 · "
          f"整项任务最多 {plan['max_calls']} 次模型请求，{plan['seconds']} 秒。使用 OpenAI API 额度。")
    if not secret:
        if not sys.stdin.isatty():
            sys.exit("请在交互终端运行或提供 OPENAI_API_KEY。")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            secret = getpass.getpass("OpenAI API Key（隐藏输入，仅本次使用） ")
    public_api.configure(secret)
    public_api.preflight(plan)
    board.ensure()
    print(f"协作看板 {board.URL}", flush=True)
    result = (pool.command(cwd, key=args.resume, action="resume") if args.resume
              else pool.command(cwd, plan))
    print(f"{board.URL}#run={result['id']} · 已用 {result['calls']} 次请求")
    for actor in result["agents"].values():
        if not actor["owner"]:
            print(actor["name"], actor["result"] or actor["state"])
    if not result["handoff"]:
        sys.exit("尚未交付，请检查预算、权限或待核实的请求，勿重复启动。")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (ValueError, RuntimeError, OSError, getpass.GetPassWarning) as exc:
        sys.exit(str(exc))
