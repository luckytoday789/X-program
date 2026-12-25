"""Ubuntu 本地接续工具。Windows 来源仅读取，使用普通用户运行。"""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path.home() / "xpro"
NAME = "Highbay_Live_EGO_MPC_2026-11-25"
PACK = ROOT / NAME
ENV = ROOT / ".isaac50" / "bin"
SHA = "a024a7a8f1ac004d1c9ca261bf36a215b3983cefdc7eb4f4dbf5b26eb1bc25e9"

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()

def sync():
    filename = NAME + "(1).zip"
    candidates = [Path(__file__).resolve().parent]
    for base in ("/media", "/run/media", "/mnt"):
        for pattern in ("*/Files/x_program", "*/*/Files/x_program"):
            candidates.extend(Path(base).glob(pattern))
    if os.environ.get("XPRO_SOURCE"):
        candidates = [Path(os.environ["XPRO_SOURCE"]).expanduser()]
    sources = {p.resolve() for p in candidates if (p / filename).is_file()}
    if len(sources) != 1:
        sys.exit("请挂载 Windows OS 卷，再用 XPRO_SOURCE 指定 Files/x_program 的绝对路径。")
    src = sources.pop()
    if src == ROOT.resolve():
        sys.exit("请在 Windows 的 Files/x_program 目录中运行同步。")
    archive = src / filename
    if digest(archive) != SHA:
        sys.exit("工程 ZIP 与已核验版本不同，已停止。")
    ROOT.mkdir(parents=True, exist_ok=True)
    if not PACK.exists():
        with tempfile.TemporaryDirectory(dir=ROOT) as stage:
            with zipfile.ZipFile(archive) as z:
                z.extractall(stage)
            base = Path(stage) / NAME
            for line in (base / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
                if digest(base / line[66:]) != line[:64]:
                    sys.exit("校验失败 " + line[66:])
            base.rename(PACK)
    else:
        print("保留已有解压工程，未覆盖。")
    items = [p for p in src.iterdir() if not p.is_symlink() and
             p.name in (filename, "Platform", "highbay model", "research", "浮力材外壳", "图片")]
    count = 0
    for item in items:
        for p in ([item] if item.is_file() else item.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            dst = ROOT / p.relative_to(src)
            if dst.exists():
                if digest(dst) != digest(p):
                    print("两端内容不同，保留 Ubuntu 文件，请手动合并", dst)
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dst.parent) as temp:
                t = Path(temp) / "copy"
                shutil.copyfile(p, t)
                if digest(t) != digest(p):
                    sys.exit("复制校验失败 " + str(p))
                t.rename(dst)
            count += 1
    print("新增文件", count, "目录", ROOT)

def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)

def check():
    ROOT.mkdir(parents=True, exist_ok=True)
    print(platform.platform(), "可用空间 GiB", shutil.disk_usage(ROOT).free // 2**30, flush=True)
    if platform.machine() != "x86_64" or not shutil.which("nvidia-smi"):
        sys.exit("请先检查架构及 Ubuntu 附加驱动，重启后重试。")
    run("nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.free", "--format=csv")
    if shutil.which("vulkaninfo"):
        run("vulkaninfo", "--summary")
    else:
        print("可安装 vulkan-tools 后再检查 Vulkan。")

def install():
    check()
    boot = ROOT / ".bootstrap" / "bin"
    if not (boot / "pip").exists():
        run("/usr/bin/python3", "-m", "venv", boot.parent)
    run(boot / "python", "-m", "pip", "install", "uv")
    if not (ENV / "python").exists():
        run(boot / "uv", "venv", "--python", "3.11", "--seed", ENV.parent)
    py = ENV / "python"
    run(py, "-m", "pip", "install", "torch==2.7.0", "torchvision==0.22.0",
        "--index-url", "https://download.pytorch.org/whl/cu128")
    run(py, "-m", "pip", "install", "isaacsim[all,extscache]==5.0.0.0",
        "--extra-index-url", "https://pypi.nvidia.com")
    run(py, "-m", "pip", "install", "wheel==0.45.1")
    run(py, "-m", "pip", "check")
    run(py, "-c", "from importlib.metadata import version; print('Isaac Sim',version('isaacsim'))")

def launch(pool=False):
    exe = ENV / "isaacsim"
    if not exe.exists():
        sys.exit("请先运行 install。")
    args = [str(exe)]
    if pool:
        ext = PACK / "OceanSim-Highbay"
        print("泳池路径", ext / "data/Platform_new/Platform.final.usd", flush=True)
        args.extend(["--ext-path", str(ext), "--/isaac/startup/ros_bridge_extension="])
    os.chdir(ROOT)
    os.environ["PATH"] = str(ENV) + os.pathsep + os.environ["PATH"]
    os.execv(exe, args)

if __name__ == "__main__":
    actions = {"sync": sync, "check": check, "install": install, "start": launch, "pool": lambda: launch(True)}
    if sys.platform != "linux" or os.getuid() == 0 or sys.argv[1:] not in [[k] for k in actions]:
        sys.exit("Ubuntu 普通用户运行 python3 xpro.py sync|check|install|start|pool")
    actions[sys.argv[1]]()
