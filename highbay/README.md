# Highbay · Ubuntu 版本管理

用普通用户在 X-program 目录执行。目标是 Ubuntu 24.04、NVIDIA Vulkan、Isaac Sim 5.0.0 和对应版本的 OceanSim-Highbay。仓库提供源码，不含授权交付包、模型和贴图。安装前先按 [Ubuntu 指南](../Ubuntu接续.md) 确认磁盘、显卡与来源。已有部署不需要再次安装驱动或挂载 Windows。

## 一条命令部署

```bash
python3 highbay/manage.py deploy --bootstrap
```

缺少交付包时调用 xpro.py sync。首次使用需提供已挂载的项目源或指定 XPRO_SOURCE。缺少 Isaac Sim 时调用 xpro.py install。需要联网下载依赖，许可由用户确认。已有运行环境可直接执行 `python3 highbay/manage.py deploy`。首次生成增强版还需独立的 USD 与 Pillow 工具，自动安装到用户数据目录，避免混入 Isaac Sim。可用 HIGHBAY_TOOLS 指向预装了 usd-core 26.11、Pillow 13.0.0 的 Python 3.11 模块目录。

安装器会保留已有工作副本和桌面快捷方式，首次创建工作副本时优先使用设计版，否则从交付包复制运行资产。桌面图标若未获信任，右键选择「允许启动」。双击后保持空场景，或执行 `~/xpro/pool.sh manual`。在 Sensor Example 选择泳池后点 LOAD，看到 ready to RUN 后点 RUN，换池先 STOP。直接 File → Open 仅打开资产。

## 更新与回退

关闭项目窗口后执行。每次更新前请先确认 Git 工作区干净，并保护自己编辑的 USD 文件。

```bash
git pull --ff-only
python3 highbay/manage.py deploy
python3 highbay/manage.py doctor
```

- `history` 列出本机快照。执行 `python3 highbay/manage.py rollback` 切换到上次部署前的版本。指定快照时，在 rollback 后加 history 列出的名称。
- 快照在仓库外的 `~/xpro/.highbay-versions`，包含两份启动脚本、增强版入口、叠加层及两张材质贴图。回退前会保存当前版本，再执行一次 rollback 可切回。Git 源码保持原样，之后 deploy 会重新应用当前源码。
- 同一时间仅允许一个部署或运行实例。部署失败会尝试还原备份。首次部署无此前版本时没有可回退快照。回退不涉及工作副本、桌面图标、驱动、Python 环境、交付包和偏好设置。
- `python3 highbay/manage.py verify` 检查增强版依赖、图像解码、面索引、参与绘制的顶点、碰撞和水域元数据。需要完整重建时用 `deploy --rebuild`，先生成并校验，再替换增强版。请将自行编辑的内容保存在 work 或独立目录。
- `python3 -B highbay/test_manage.py` 在临时目录测试回退、重复部署、损坏保护、失败恢复及占用锁。

## 文件分工

- `pool.sh` 固定 PXR 启动参数并防止重复启动。无参数自动载入交付版，manual 留空，work 加载副本，edit 打开副本供编辑，choose 选择兼容场景。
- `pool_pxr.py` 在 Kit 内启用扩展、校验入口和依赖、封装手动加载、处理视口画质和增强版水纹。旧版适配使用扩展内部接口，升级扩展前先验证。
- `build_plus.py` 根据匹配的交付版生成独立叠加层。请通过管理脚本调用。增强版不跟随 work 修改。
- `verify_plus.py` 为离线几何检查，不能替代 PhysX 接触、传感器或水动力验收。

## 1.1.0 环境实验

使用 `~/xpro/pool.sh plus`，或从桌面手动选 Highbay+ 并点 LOAD。仅在 Highbay+ 加载后显示环境控制。默认基础光照、无浑浊、静水，水纹随 RUN 播放。

- **Light** 在 Base 与 Aqua 之间切换，改变灯色与补光。**Haze** 在 Off、Low、High 之间循环。点 LOCATE ROV 回到水下视角。浑浊度只在当前视口相机处于水域内显示，使用透明显示层近似远处对比度损失，可能降低帧率。不要把画面当作实测浑浊度、标定过的光学模型或相机传感器输出。
- **Flow (physics)** 影响真实仿真受力。Manual control、EGO Off、STOP 后选择 Still、+0.10 X 或 -0.10 X，再点 RUN。单位 m/s，参照世界 X 轴。当前选项带星号。每次 LOAD 恢复基准设置。切回静水后原有速度不会因水流设置而瞬间消失，重新 RUN 会应用出生位置。
- **回归测试** 关闭仿真窗口，在图形会话执行 `python3 highbay/manage.py smoke`。会自动启动、切换光照和浑浊度、检查正反水流的位移方向及静水恢复、加载 Original 后退出。测试截图、通过标志和日志只存在仓库外。自动断言不能替代观察截图及性能测量。
- **科研笔记** 阅读 [知识库](knowledge.md)，按 [实验模板](template.md) 记录，运行 `python3 highbay/notebook.py` 在本机生成可检索的离线网页。加入自己的笔记时在仓库外保存，避免上传实验原始数据。
