# PaperLoom 中文文档

[中文](../zh-CN/README.md) | [English](../en/README.md)

新成员先读 [交接说明](handoff.md) 和 [开发进度](progress.md)，再启动Docker并选择一项未认领任务。

| 文档 | 内容 |
| --- | --- |
| [使用指南](usage.md) | 浏览、搜索、阅读、收藏、来源更新与常见情况 |
| [贡献指南](../../CONTRIBUTING.md) | 功能分支、PR审阅、开发约束与文档维护入口 |
| [新成员交接](handoff.md) | 首次接手的阅读顺序、启动与代码地图 |
| [开发进度与版本记录](progress.md) | 当前完成范围、打勾状态、任务认领和历次改动 |
| [产品需求](requirements.md) | FR-01～FR-36目标和验收范围 |
| [系统架构](architecture.md) | 当前服务、模块、数据和来源任务 |
| [技术计划](technical-plan.md) | 数据获取，以及推荐/论文分析两大难点的拆解与参考 |
| [开发与协作](development.md) | 默认Docker开发、分支、测试、Skills与进度更新 |
| [前端设计规范](design.md) | 配色、中英文排版、响应式卡片、弹窗与手机导航；AI入口见 [DESIGN.md](../../DESIGN.md) |
| [部署与镜像交付](deployment.md) | 服务器目录、Actions/GHCR操作、pull/up、备份与回退 |
| [开发路线](roadmap.md) | DATA-01→REC-01/ANA-01及后续验收 |

## 维护方式

功能状态和版本只改 [progress.json](../progress.json)，再生成两版进度。其他章节按相同文件名成对更新，代码/接口变化与文档同一提交。运行`python tools/render_progress.py --check`可检查进度视图是否同步。

阅读目标模块的英文`AGENTS.md`后再修改。个人配置、真实服务器信息、数据库和运行日志保留本地；公共文档使用可移植示例。
