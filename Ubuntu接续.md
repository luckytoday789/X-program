# 在 Ubuntu 接续 X-program

本机目标是 Ubuntu 24.04、Python 3.11、Isaac Sim 5.0.0。先验证能否加载泳池。学长的完整避障实验使用 Ubuntu 22.04、Isaac Sim Full 5.0.0、ROS 2 Humble。此次用 NVIDIA pip 包，目录和部分依赖会与 Full 版有差异。16 GB 内存、8 GB 显存运行大场景有风险，保留远程环境。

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

## 4　加载泳池

```bash
python3 ~/X-program/xpro.py pool
```

1. 在 Window → Extensions 清除默认筛选，搜索并启用 OceanSim-Highbay。只启用当前包的版本。若找不到，添加 ~/xpro/Highbay_Live_EGO_MPC_2026-11-25 的实际绝对路径到扩展搜索路径。若导入 osqp 等模块失败，保留完整报错，先核对随包 README 的依赖版本。
2. 在 OceanSim → Examples → Sensor Example 选择终端打印的 Platform.final.usd。只开 Barometer，关闭声呐和水下相机，降低视口分辨率。先点 LOAD 看泳池，暂不启动 EGO + MPC。也可直接用 File → Open 查看该 USD，单独打开只验证资产和贴图。
3. 继续项目时，从远程 4.5 环境取回实际引用的黄黑 ROV USD、关联贴图、改过的加载代码和运行参数，另存备份。不要用旧版扩展覆盖 5.0 工程。核对 /World/rob、出生高度、受力刚体和 OceanSim Dynamics 日志。同一起点关闭推进，记录运动方向。先前观察到的沉底现象不能证明浮力已经生效。
4. 需要完整单柱避障时，再参照解压工程 README.md，在单独的 Ubuntu 22.04 环境准备 Humble 和 EGO 桥。不要在 24.04 主机混入 Jammy 软件源。若使用容器，要核对回环网络及端口 14670、14671。此脚本不安装 ROS、不启动桥，也不更改系统驱动。
