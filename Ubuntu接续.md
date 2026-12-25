# 在 Ubuntu 接续 X-program

本机目标是 Ubuntu 24.04、Python 3.11、Isaac Sim 5.0.0。先验证能否加载泳池。学长的完整避障实验使用 Ubuntu 22.04、Isaac Sim Full 5.0.0、ROS 2 Humble。此次用 NVIDIA pip 包，目录和部分依赖会与 Full 版有差异。16 GB 内存、8 GB 显存运行大场景有风险，保留远程环境。

## 一键部署与日常维护

在 Ubuntu 普通用户终端进入仓库。已有可用环境执行 `python3 highbay/manage.py deploy`。新机先确认第 1、2 节的授权交付包、磁盘与 GPU 条件，执行 `python3 highbay/manage.py deploy --bootstrap`。命令会在缺失时调用同步或安装步骤、生成增强版并配置快捷方式。首次安装依赖网络，NVIDIA 许可仍由用户确认。

关窗后运行 `python3 highbay/manage.py doctor` 检查部署，使用 `python3 highbay/manage.py rollback` 回退。快照不含工作副本。详见 [版本管理](highbay/README.md) 及 [知识库](highbay/knowledge.md)。后面的第 3、4 节保留原生启动排查步骤，本机日常请使用 PXR 入口。

## 已部署机器的日常入口（PXR）

已配置本地启动器的 Ubuntu 桌面双击「Isaac Sim · OceanSim」，或运行 `~/xpro/pool.sh manual`。本机默认 RTX 初始化曾崩溃，日常优先用这个 PXR 入口。启动器源码在 highbay 目录，克隆后用上述部署命令安装。

1. 看到启动提示后等待窗口最大化。同一时间只开一个项目窗口。关闭面板后可从 OceanSim → Examples → Sensor Example 重新打开。
2. 在 Sensor Example 顶部点 Work copy 选择工作副本 `~/xpro/pools/work/Platform.final.usd`，或点 Original 选择交付原版。其他版本通过 World Controls → Path to USD 旁的文件夹选择。首次定位工作目录，下次预填上次手动加载成功的路径，仍需点 LOAD。
3. 保持 Manual control、EGO obstacles 为 Off，默认只启用 Barometer。点 LOAD，看到 ready to RUN 后点 RUN，换池先点 STOP。LOAD 会先检查泳池入口、依赖路径及水域数据，若预检失败，当前场景保留。File → Open 仅打开资产。
   - 面板顶部可随时切换 Smooth（540p）、Daily（720p，初始默认）和 Detail（1080p）。界面更新目标依次为 30、30、20 FPS。选择会保留到下次启动。
   - 选 Highbay+ 后点击 LOAD 可预览增强版水面、池壁和灯光。入口在 `~/xpro/pools/highbay-plus/Platform.final.usd`。该版本直接引用交付包，不跟随 Work copy 的编辑。使用本机启动器时，点 RUN 播放动态水纹，STOP 定格。加载 Highbay+ 后可点 Water ripples 恢复静态，重新启动默认开启。仅改变会话层水面材质纹理坐标，水域和碰撞沿用原版。需要复现原始相机画面时，点 STOP → Original → LOAD。
   - Highbay+ 加载后可切换 Light 和 Haze，浑浊预览仅在水下视角可见。Flow (physics) 默认静水，会实际改变受力。要做稳流实验先 STOP，保持手动控制、关闭 EGO，再选世界 X 轴正向或反向的 0.10 m/s 水流。用 Still 恢复静水。
4. 不带参数的 `~/xpro/pool.sh` 仍自动加载原版，`~/xpro/pool.sh work` 自动加载工作副本，`~/xpro/pool.sh edit` 只编辑工作副本。不要把运行场景覆盖到泳池入口。

## 1　由 Ubuntu 上的 Codex 接续

在 Ubuntu 桌面会话中执行。将本仓库克隆到 ~/X-program，已有仓库先核对远端与工作区，干净时用 git pull --ff-only 更新。先读项目进度记录。GitHub 保存代码和进度，~/xpro 单独存放本地资产和环境。不要把这两个目录合并。所有步骤使用仓库里的脚本。

先检查第 2 节的显卡和磁盘，再导入资产。用 lsblk -f 和 findmnt 找到卷标 OS、含 Files/x_program 的 Windows 分区。优先使用已有挂载，未挂载可用 udisksctl mount -b 实际分区路径 -o ro 只读挂载。若因休眠或卷状态报错，不强制挂载。无需资产也能独立验证空场景。

```bash
cd ~/X-program
python3 xpro.py sync
```

脚本会在 /media、/run/media、/mnt 下查找工程。若未识别，设置 XPRO_SOURCE 为挂载盘内 Files/x_program 的实际绝对路径，再运行 sync。学长 ZIP、模型、贴图和本地研究材料只复制到 ~/xpro，不上传。首次解压验证 1222 个文件。重复同步只补缺失，冲突保留 Linux 文件，已解压工程保持原样。进度以 GitHub 为准，远程机器上的修改不会自动出现。

## 2　检查 Ubuntu 显卡

```bash
cd ~/X-program
cat /etc/os-release
free -h
sudo apt update
sudo apt install python3-venv vulkan-tools
python3 xpro.py check
```

确认 nvidia-smi 显示 RTX 5060 Laptop，vulkaninfo 的设备列表里也包含 NVIDIA。若只有 AMD、llvmpipe 或命令报错，先暂停。在 Ubuntu「软件和更新 → 附加驱动」中查看支持该显卡的推荐 NVIDIA 驱动，应用后重启，再检查。尚未实测 Linux 驱动和 Vulkan。接通电源，退出其他占显存的程序，预留几十 GB 供下载、解包和缓存。

## 3　安装 5.0.0 并测试空场景

在 Ubuntu 图形桌面打开普通终端，不要用 sudo 跑脚本。安装需要联网下载较大的依赖，若失败请保留最后一屏报错。

```bash
cd ~/X-program
python3 xpro.py install
```

安装器用独立的 .bootstrap 环境安装 uv，再由 uv 准备 Python 3.11 和 .isaac50 环境。按 [NVIDIA 5.0 pip 安装说明](https://docs.nvidia.com/isaaclab/2.2/isaac-lab/local-installation/pip-installation-recommended) 安装 CUDA 12.8 版 PyTorch 和 isaacsim[all,extscache]。包版本 5.0.0.0 对应 Isaac Sim 5.0.0。无需改系统 Python。安装成功后运行

```bash
python3 ~/X-program/xpro.py start
```

首次启动请自行阅读并决定是否接受 NVIDIA 许可，等待着色器缓存完成。新建空场景，按 Play 再 Stop，确认无崩溃后关闭。若失败，先排查终端的显卡、Vulkan、内存或依赖报错。

## 4　原生入口加载泳池（仅限默认渲染器可用的环境）

```bash
python3 ~/X-program/xpro.py pool
```

1. 在 Window → Extensions 清除默认筛选，搜索并启用 OceanSim-Highbay。只启用当前包的版本。若找不到，添加 ~/xpro/Highbay_Live_EGO_MPC_2026-11-25 的实际绝对路径到扩展搜索路径。若导入 osqp 等模块失败，保留完整报错，先核对随包 README 的依赖版本。
2. 在 OceanSim → Examples → Sensor Example 选择终端打印的 Platform.final.usd。只开 Barometer，关闭声呐和水下相机，降低视口分辨率。先点 LOAD 看泳池，暂不启动 EGO + MPC。也可直接用 File → Open 查看该 USD，单独打开只验证资产和贴图。
3. 继续项目时，从远程 4.5 环境取回实际引用的黄黑 ROV USD、关联贴图、改过的加载代码和运行参数，另存备份。不要用旧版扩展覆盖 5.0 工程。核对 /World/rob、出生高度、受力刚体和 OceanSim Dynamics 日志。同一起点关闭推进，记录运动方向。先前观察到的沉底现象不能证明浮力已经生效。
4. 需要完整单柱避障时，再参照解压工程 README.md，在单独的 Ubuntu 22.04 环境准备 Humble 和 EGO 桥。不要在 24.04 主机混入 Jammy 软件源。若使用容器，要核对回环网络及端口 14670、14671。此脚本不安装 ROS、不启动桥，也不更改系统驱动。
