# X-program

**Physics-Driven Underwater Simulation: A Digital Twin Approach for ROVs in Isaac Sim**

本仓库记录项目进展、周报整理方法和关键验证数据。

**Ubuntu 部署**　双系统已装好。请从 [Ubuntu 接续指南](Ubuntu接续.md) 开始，使用 [xpro.py](xpro.py) 准备 Isaac Sim 5.0.0。本地 PXR 入口已通过交付版泳池短测。

- [Highbay 1.1 部署和回退](highbay/README.md) 提供一条命令部署、快照、校验和环境回归。首次部署需自备交付包。
- [科研知识库](highbay/knowledge.md) 收录场景、受力、视觉和控制专题。可使用 [实验模板](highbay/template.md) 记录可复现的实验。

- [项目进度记录](项目进度记录.md)：当前状态、历次进展、验证范围与待办。
- [ROV 前期研究](research/ROV早期研究_202606-07.md) 记录 2026 年 6–7 月的摄影测量练习、水下成像学习与待验证的对照方案。
- [周报编写指南](周报编写指南.md)：项目名称、汇报栏目与整理规则。
- [2026-11-04正式资产验证](data/2026-11-04/asset_validation.json)：14块Tile、532张贴图、五个长孔、11组碰撞及资产摘要。
- [2026-11-04备份清理记录](data/2026-11-04/backup_cleanup.json)：删除7组旧备份及保留范围。

**2026-11-04 资产验证**　用户已确认局部池沿与五个横向圆角排气孔，正式Blender、USD、泳池碰撞和本地交付ZIP已更新并通过检查。原池沿、鼓风机段、斜坡和水体保留，整圈池沿替换方案已撤销。最新版本的远程部署与实际仿真运行仍待验证；VLM方向已确定，尚无新增推理实验成果。

仓库收录记录和小型验证数据；大型模型、贴图、原始扫描和交付ZIP保留本地。
