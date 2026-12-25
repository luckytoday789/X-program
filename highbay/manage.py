#!/usr/bin/env python3
"""Deploy the Highbay PXR launcher. Runtime assets and snapshots stay outside Git."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
HOME = Path.home()
BASE = HOME / "xpro"
PACK = BASE / "Highbay_Live_EGO_MPC_2026-11-25"
VENDOR = PACK / "OceanSim-Highbay/data/Platform_new"
ENV = BASE / ".isaac50/bin"
PLUS = BASE / "pools/highbay-plus"
WORK = BASE / "pools/work"
HISTORY = BASE / ".highbay-versions"
LAST = HISTORY / "installed.json"
LAUNCH = ("pool.sh", "pool_pxr.py")
OVERLAY = ("Platform.final.usd", "Highbay.usdc", "ripples.png", "liner.png")
MANAGED = LAUNCH + tuple("pools/highbay-plus/" + f for f in OVERLAY)
VERSION = "1.1.0"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
        return h.hexdigest()


def inventory(folder):
    return {f: digest(folder/f) for f in MANAGED if (folder/f).is_file()}


def atomic(path, data, mode=0o644):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        tmp = Path(d)/"new"
        tmp.write_bytes(data)
        tmp.chmod(mode)
        os.replace(tmp, path)


def record(data):
    atomic(LAST, json.dumps(data, indent=2).encode(), 0o600)


def syntax(folder):
    subprocess.run(["bash", "-n", folder/"pool.sh"], check=True)
    compile((folder/"pool_pxr.py").read_bytes(), "pool_pxr.py", "exec")


def snapshot():
    files = inventory(BASE)
    if not files:
        return
    if not any(f in files for f in LAUNCH) and len(files) == len(OVERLAY):
        return
    require(set(files) == set(MANAGED), "发现不完整的已有安装，请先检查文件。")
    syntax(BASE)
    name = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    with tempfile.TemporaryDirectory(dir=HISTORY) as temp:
        staged = Path(temp)/name
        for f in files:
            (staged/f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(BASE/f, staged/f)
        require(files == inventory(staged), "备份校验失败")
        (staged/"manifest.json").write_text(json.dumps(files, indent=2))
        staged.rename(HISTORY/name)
    print("已备份", name)
    return name


def restore_dir(name):
    require(name and Path(name).name == name and not name.startswith("."), "快照名无效")
    folder = HISTORY/name
    saved = json.loads((folder/"manifest.json").read_text())
    require(set(saved) == set(MANAGED) and inventory(folder) == saved, "快照完整性校验失败")
    syntax(folder)
    return folder


def activate(folder, label):
    syntax(folder)
    desired = inventory(folder)
    require(set(desired) == set(MANAGED), "待部署版本缺少文件")
    for f in MANAGED:
        target = BASE/f
        require(not target.is_symlink() and target.resolve().is_relative_to(BASE.resolve()), "拒绝外部链接")
    if desired == inventory(BASE) and os.access(BASE/"pool.sh", os.X_OK):
        print("文件与目标一致，跳过重复部署。")
        old = json.loads(LAST.read_text()) if LAST.exists() else {}
        record(dict(version=label,files=desired,previous=old.get("previous")))
        return
    before = inventory(BASE)
    previous = snapshot()
    try:
        for f in reversed(MANAGED):
            if f not in LAUNCH and before.get(f)==desired[f]:
                continue
            atomic(BASE/f, (folder/f).read_bytes(), 0o755 if f=="pool.sh" else 0o644)
        require(inventory(BASE) == desired, "安装后校验失败")
        record(dict(version=label, files=desired, previous=previous))
    except Exception:
        if previous:
            old = restore_dir(previous)
            for f in MANAGED:
                atomic(BASE/f, (old/f).read_bytes(), 0o755 if f=="pool.sh" else 0o644)
        else:
            for f in MANAGED:
                if f not in before and (BASE/f).is_file() and digest(BASE/f)==desired[f]:
                    (BASE/f).unlink()
        raise
    print("当前版本", label)


def tools_env():
    tools = Path(os.environ.get("HIGHBAY_TOOLS", BASE/".highbay-tools-v1")).expanduser().resolve()
    if not tools.exists():
        require("HIGHBAY_TOOLS" not in os.environ, "找不到指定的 USD 工具目录")
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            dst = Path(d)/"tools"
            subprocess.run([ENV/"python","-m","pip","install","--only-binary=:all:",
                            "--target",dst,"usd-core==26.11","pillow==13.0.0"],check=True)
            dst.rename(tools)
    require((tools/"pxr").is_dir() and (tools/"PIL").is_dir(), "USD 工具环境不完整")
    return dict(os.environ, PYTHONPATH=str(tools), PYTHONDONTWRITEBYTECODE="1",
                PYTHONOPTIMIZE="", USD_WRITE_NEW_USDC_FILES_AS_VERSION="0.8.0")


def verify(folder):
    subprocess.run([ENV/"python", HERE/"verify_plus.py", folder], env=tools_env(), check=True)


def rebuild():
    # Both staging and final directories are two levels below ~/xpro.
    PLUS.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=PLUS.parent) as d:
        subprocess.run([ENV/"python",HERE/"build_plus.py",d],env=tools_env(),check=True)
        verify(d)
        return {f:(Path(d)/f).read_bytes() for f in OVERLAY}


def shortcut():
    if not shutil.which("xdg-user-dir"):
        return
    desktop = Path(subprocess.check_output(["xdg-user-dir","DESKTOP"],text=True).strip())
    if not desktop.is_dir() or desktop == HOME or not desktop.is_absolute():
        return
    file = desktop/"IsaacSim-OceanSim.desktop"
    if file.exists():
        print("保留已有桌面入口。")
        return
    icon = BASE/".isaac50/lib/python3.11/site-packages/isaacsim/exts/isaacsim.app.setup/data/omni.isaac.sim.png"
    atomic(file, f'''[Desktop Entry]
Type=Application
Name=Isaac Sim · OceanSim
Exec="{BASE}/pool.sh" manual
Icon={icon}
Terminal=false
Categories=Science;Robotics;
'''.encode(),0o755)
    if shutil.which("gio"):
        subprocess.run(["gio","set",file,"metadata::trusted","true"],check=False)


def prerequisites():
    require((VENDOR/"Platform.final.usd").is_file(), "缺少已授权的交付包，先执行 xpro.py sync")
    require((ENV/"isaacsim").is_file(), "缺少 Isaac Sim，先执行 xpro.py install")
    version = subprocess.check_output([ENV/"python","-c",
        "import importlib.metadata as m; print(m.version('isaacsim'))"],text=True).strip()
    require(version == "5.0.0.0", "需要 isaacsim 5.0.0.0")
    require(shutil.which("flock"), "缺少 flock")
    require(Path("/usr/share/vulkan/icd.d/nvidia_icd.json").exists(), "未检测到 NVIDIA Vulkan ICD")


def deploy(args):
    if args.bootstrap:
        for required, action in ((VENDOR/"Platform.final.usd","sync"),(ENV/"isaacsim","install")):
            if not required.exists():
                subprocess.run([sys.executable,HERE.parent/"xpro.py",action],check=True)
    prerequisites()
    PLUS.parent.mkdir(exist_ok=True)
    if not WORK.exists():
        with tempfile.TemporaryDirectory(dir=PLUS.parent) as temp:
            design = BASE/"Platform/Platform（new）"
            source = design if (design/"Platform.final.usd").is_file() else VENDOR
            shutil.copytree(source, Path(temp)/"copy")
            (Path(temp)/"copy").rename(WORK)
    require((WORK/"Platform.final.usd").is_file(), "保留现有工作目录，请检查工作副本入口")
    exists = [(PLUS/f).is_file() for f in OVERLAY]
    require(not (all(exists) and args.rebuild and not all((BASE/f).exists() for f in LAUNCH)), "请先部署启动器，再重建增强版")
    require(all(exists) or not any(exists), "已有增强版不完整，未覆盖")
    assets = rebuild() if args.rebuild or not all(exists) else None
    with tempfile.TemporaryDirectory(dir=BASE) as temp:
        staged=Path(temp)
        for f in LAUNCH:
            shutil.copyfile(HERE/f,staged/f)
        for f in OVERLAY:
            path=staged/"pools/highbay-plus"/f
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(assets[f] if assets else (PLUS/f).read_bytes())
        activate(staged,VERSION)
    shortcut()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["deploy","doctor","history","rollback","verify","smoke"])
    parser.add_argument("snapshot",nargs="?")
    parser.add_argument("--rebuild",action="store_true",help="重新生成并校验增强版")
    parser.add_argument("--bootstrap",action="store_true",help="缺少交付包或环境时调用 xpro.py")
    args=parser.parse_args()
    require(sys.platform=="linux" and os.getuid()!=0, "请以 Ubuntu 普通用户运行")
    BASE.mkdir(exist_ok=True)
    HISTORY.mkdir(mode=0o700,exist_ok=True)
    if args.action=="smoke":
        prerequisites()
        out = Path(tempfile.mkdtemp(prefix="highbay-check-", dir=BASE))
        print("测试结果仅保留在本机", out, flush=True)
        env = dict(os.environ, XPRO_CAPTURE_DIR=str(out), XPRO_CHECK_ENV="1", PYTHONOPTIMIZE="")
        with (out/"kit.log").open("w") as log:
            subprocess.run([BASE/"pool.sh","plus"],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        require((out/"passed.txt").exists(), "测试未通过，请检查 kit.log 并确认没有其他实例")
        print((out/"passed.txt").read_text())
        return
    if args.action=="history":
        for path in sorted(HISTORY.glob("*/manifest.json"),reverse=True):
            print(path.parent.name)
        return
    with (BASE/".pool.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.action=="deploy":
            deploy(args)
        elif args.action=="rollback":
            name=args.snapshot or json.loads(LAST.read_text()).get("previous")
            activate(restore_dir(name), "snapshot-"+name)
        elif args.action=="verify":
            verify(PLUS)
        else:
            prerequisites()
            syntax(BASE)
            state=json.loads(LAST.read_text())
            require(state["files"]==inventory(BASE), "本机运行文件与部署记录不一致")
            require((WORK/"Platform.final.usd").is_file() and os.access(BASE/"pool.sh",os.X_OK),
                    "工作副本或启动脚本异常")
            print("校验通过",state["version"],"Isaac Sim 5.0.0 · PXR · Highbay+")


if __name__=="__main__":
    try:
        main()
    except BlockingIOError:
        sys.exit("项目正在运行或部署，请关闭后重试。")
    except (ValueError,OSError,subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
