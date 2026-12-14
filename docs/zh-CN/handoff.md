# 新成员交接说明

[中文](../zh-CN/handoff.md) | [English](../en/handoff.md)

先读本页，再按 [开发指南](development.md) 启动。项目的目标是论文获取、推荐和分析；当前完成的是应用基础与小范围来源接入。核心功能的进展以 [统一进度](progress.md) 为准。

## 先了解现状

| 范围 | 已有内容 | 下一步 |
| --- | --- | --- |
| 应用 | 双语/主题网页、管理员、搜索、收藏、笔记、引用导出、会期快照 | 用真实数据与服务继续联调 |
| 来源 | 持久方向计划、平台分页／固定目录、发表核验与保守跨源归并 | 当前300篇样本验收；更多届次与全量覆盖另行扩展 |
| 推荐 | 主题筛选、精选顺序、时间排序 | REC-01：用户输入/反馈、召回/排序基线与评测 |
| 分析 | 全文优先的单次双语连贯解读、明确摘要回退、缓存与可选相关原文，私人数据隔离 | ANA-01：连贯阅读与机制检查；新流程真实质量仍待采样 |
| 工程 | Docker开发/生产配置、共享AGENTS、基础测试 | 保持可复现，按任务补检查 |

论文集合的数量会随刷新变化；界面可用和核心数据/算法完成分别验收。详细技术拆解与上游参考见 [技术计划](technical-plan.md)。

## 第一次接手的步骤

1. 克隆仓库，确认支持SHA-256的Git，先读根目录`AGENTS.md`。
   协作和审阅约定见[贡献指南](../../CONTRIBUTING.md)，双人并行示例见[开发指南](development.md#双人开发示例)。
2. 读 [进度](progress.md)、[需求](requirements.md) 与 [架构](architecture.md)。FR编号描述需求，DATA-01/REC-01/ANA-01描述近期协作任务。
3. 从`.env.example`创建本地`.env.local`，设置本机管理员账户/密码。
4. 在主机编辑代码，用`docker compose -f compose.dev.yaml up --build -d --wait`启动依赖；网页为`127.0.0.1:5173`，OpenAPI为`127.0.0.1:8091/docs`。
5. 走一遍浏览/搜索→登录→收藏→笔记→刷新→导出→退出，再看来源状态与会期。原摘要和人工样例的范围要核对。
6. 按下一节阅读代码；选择一个任务，先约定接口、文件范围和验收，再认领。
7. 记录到`docs/progress.json`，实现后运行检查、生成两版进度，提交代码和文档。

Docker负责可重复的运行环境。日常代码在主机Git目录编辑，不进容器手改；依赖改变才重建。详见 [开发指南](development.md)。

## 后端阅读顺序

| 顺序 | 文件 | 看什么 |
| --- | --- | --- |
| 1 | `backend/app/main.py` | 生命周期、来源执行器、API组装、写请求来源检查与静态页面 |
| 2 | `settings.py`、`db.py` | 环境配置、数据库路径、表、seed初始化与已有用户记录保护 |
| 3 | `auth/dependencies.py`、`auth/routes.py`、`security.py` | 会话、密码哈希、权限和退出 |
| 4 | `papers/repository.py` | 书目读取、用户状态、材料范围与版本化人工卡 |
| 5 | `sources/routes.py`→`service.py`→`adapters.py` | 触发任务、节流/缓存/入库、来源字段解析与失败保留 |
| 6 | `feed/routes.py`、`search/routes.py` | 当前仅基础排序与关键词匹配，未来推荐的接入边界 |
| 7 | `library`、`export` | 私有记录与引用输出，保留作者/字段的完整性说明 |
| 8 | `deadlines`、`topics` | 日期精度/时区，主题与账户偏好API |

除第一行外，路径均相对`backend/app/`。后端已补充中文职责与关键约束注释；新增或修改逻辑时继续解释输入输出、限制及设计原因，保持注释与代码一致。`topics`虽有偏好API，前端兴趣目前仍在浏览器存储，接入时需明确同步行为。

## 前端阅读顺序

先看`frontend/src/App.tsx`的导航和组合，再看`shared/api.ts`、`shared/types.ts`和目标`features/*`。功能目录维护页面、请求与CSS；`shared`保留稳定控件、Logo、弹窗和全局滚动策略。界面规范见 [设计](design.md)。

前端开始某项工作前，先与后端确认字段、材料范围、空值、任务状态和错误；用可回放样例联调。不要把静态样例当成真实推荐结果或模型分析结果。

任务状态统一见[开发进度](progress.md)，分支、联调与提交过程见[开发与协作](development.md)。

## 交给AI时可以这样开始

```text
先读AGENTS.md、docs/zh-CN/handoff.md、docs/progress.json、
docs/zh-CN/technical-plan.md，
再读目标模块的AGENTS.md与代码。
先说明当前任务的已有实现、缺口、输入输出和文件范围，
从进度源中选择一项未认领的任务，
提出接口和文件范围，默认使用Docker开发后再实现。
不要把界面样例、有限导入或人工卡标为完整推荐/自动分析。
保留现有功能，不自行认领全部任务或把全部checkbox勾选。
完成后更新进度源、生成两语言视图、执行--check，
并报告实际运行的检查。
```

## 每次交接留下什么

在同一进度源里记录里程碑、贡献者、任务状态、改动与验证；未完成任务保持可继续的输入输出和下一步。两版文档同一提交更新，不另建多个“最终版”副本。

生产站目前由Docker Compose运行app镜像，Caddy提供HTTPS；公开GHCR是日常发布通道，Actions验证后上传镜像，服务器匿名pull/up；归档用于离线交付与恢复，旧原生部署已集中归档并清理原路径。真实服务器地址、SSH方式、其他项目边界与发布步骤由维护者另给本地私有使用说明，本仓库不存放这些配置。

## ANA-01交接

默认`ANALYSIS_WORKFLOW=narrative`表示一份完整材料、一次API生成四项连贯中英解读。`narrative.py`将`policies/narrative.md`载入实际system消息，只做基本JSON／非空检查；有效可选来源解析为冻结原文，未知引用不阻止正文。结果标记AI生成，不表示严格核验。旧AUTO_REVIEW开关仅作用于显式legacy_review模式。

按`materials.py`→`automatic.py`→`narrative.py`／policy→`provider.py`阅读，再看`ReadingAnalysis.tsx`。保留正文优先、明确的完整摘要回退、单次额度、语言缓存零调用、私人隔离及旧成功／失败记录。页面使用自然段和每项统一折叠来源，兼容旧fragment展示。

受控开发保持全库分析关闭。本次不发付费请求，实施验收前将实际离线／浏览器检查写入统一进度源。旧严格审阅与原文校对历史不能充当新流程质量证明。程序契约见[架构](architecture.md#ana-01后台分析与公开解读)，配置和单篇操作见[开发指南](development.md#ana-01模型配置)。
