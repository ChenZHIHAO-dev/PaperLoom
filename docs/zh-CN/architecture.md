# 系统架构

[中文](../zh-CN/architecture.md) | [English](../en/architecture.md)

本文对应当前 Demo 的实现。需求目标见 [需求表](requirements.md)，实现状态见 [开发进度](progress.md)，数据/推荐/分析的后续拆解见 [技术计划](technical-plan.md)，运行配置见 [部署说明](deployment.md)。

## 运行结构

前端采用 React、TypeScript 和 Vite，后端采用 FastAPI 与 SQLite。生产构建由同一个应用提供页面、静态资源和 `/api/v1`，通过 HTTPS 反向代理对外服务。开发时 Vite 将 API 请求代理到本地后端。

```mermaid
flowchart LR
    B[桌面 / 手机浏览器] --> P[HTTPS 反向代理]
    P --> A[FastAPI：页面与 API]
    A --> D[(SQLite：论文与用户数据)]
    A --> J[来源任务：单工作线程]
    J --> S[官方 arXiv / USENIX]
    S --> J
    J --> D
    C[内置论文与阅读示例] --> A
```

日常浏览读取本地数据库。管理员主动更新时才请求已登记的外部来源。当前应用不在网页服务器上加载模型；生成模型、Embedding 和 Reranker 的接入按后续任务独立实现。

## 功能边界

| 功能 | 前端目录 | 后端目录 / 职责 |
| --- | --- | --- |
| 登录与会话 | `features/auth` | `auth`：登录、退出、会话与注册关闭 |
| 发现与来源状态 | `features/discover` | `feed`：列表筛选与排序；`sources`：来源适配、更新任务和缓存 |
| 搜索 | `features/search` | `search`：查询与筛选 |
| 论文详情 | `features/paper` | `papers`：书目、材料范围、阅读示例与原文定位 |
| 收藏与笔记 | `features/library`、详情中的笔记 | `library`：按用户存取记录 |
| 我的与偏好 | `features/settings` | 前端保存语言、主题和兴趣；`topics` 另提供主题及偏好 API |
| 会期 | `features/deadlines` | `deadlines`：已核验的官方日期快照 |
| 引用导出 | 收藏 / 详情入口 | `export`：BibTeX、RIS |

前端目录均相对于 `frontend/src/`，后端目录均相对于 `backend/app/`。入口只组合路由和布局。业务表单、验证、请求状态和功能样式留在各功能内；共享层提供传输、类型、安全原语、数据库连接和稳定的视觉基础组件。

## 论文获取与阅读结果

```mermaid
flowchart TD
    U[管理员更新来源] --> Q[创建或复用任务]
    Q --> F[固定来源请求：节流 / 超时 / 缓存]
    F --> V[解析并校验 ID、URL、日期与字段]
    V --> I[按稳定 ID 写入论文]
    I --> M[记录实际来源通道与材料范围]
    M --> R[发现 / 搜索 / 详情]
    F -->|来源不可用| E[记录失败并保留已有论文]
    E --> R
```

- arXiv 优先查询官方 Atom API；查询服务不可用时使用已登记的官方 `cs.DC` Atom feed。每轮最多接收 12 条。Feed 日期记录为公告日期，首投年份按论文 ID 确定。
- USENIX 从 OSDI 2025 官方 technical-sessions 页面取得首批 12 个论文入口。当前解析只提供书目信息，不从标题补写摘要或实验。
- 请求共用至少 3.2 秒的间隔，并限制等待时间、响应大小和重定向域名。缓存校验绑定实际请求 URL。
- 写入使用稳定论文 ID，保留用户收藏与笔记；较低的 arXiv 版本不能覆盖较高版本。
- 单线程执行器运行后台来源任务，SQLite 保存任务状态。应用重启后，未完成任务标为中断，由管理员重新触发。

以上是当前小范围来源接入的基础。持续时间窗获取、广覆盖、论文筛选和多源关联仍需开发。

阅读内容分为 `metadata_only`、`editorial_demo` 和 `source_grounded_excerpt`。新导入记录首先展示实际取得的元数据及摘要；人工示例显式标注范围。带原文依据的卡片可以包含逐字段页码链接与实验条件，并绑定所核对的来源版本。来源版本不匹配时不套用该版本的精读卡。

## 数据与状态

| 数据 | 保存位置 | 使用方式 |
| --- | --- | --- |
| 论文 | SQLite `papers` | 稳定 ID 与 JSON 书目记录，保留来源和版本字段 |
| 用户、会话 | SQLite `users`、`sessions` | 密码哈希、会话 token 哈希和有效期 |
| 收藏、笔记 | SQLite `library` | 按用户与论文关联，读取时过滤所有者 |
| 来源状态、缓存、任务 | SQLite 的 `source_*` 表 | 最近结果、响应校验字段、任务进度与失败状态 |
| 主题偏好 API | SQLite `preferences` | 后端接口已提供；当前页面兴趣仍保存在设备端 |
| 语言、主题、页面兴趣 | 浏览器 localStorage | 设备级界面设置 |
| 会期 | `deadlines/catalog.json` | 官方核验快照；事件保留 track、时区、精度和来源 |
| 人工阅读示例 | `papers/reading_cards.json` | 经过核对的字段与原文定位，按需覆盖对应阅读字段 |

会期按摘要、全文、通知、补充材料与终稿分别记录，常规轨与行业轨分开展示。只公布日期的事件保留日期精度；没有核验日期的会议显示未知状态。会期更新目前需要维护目录文件。

## 访问与部署

公开论文、搜索与会期允许访客浏览；收藏、笔记与导出需要登录；来源更新限管理员。注册暂未开放。会话使用 HttpOnly、SameSite cookie，HTTPS 环境配置 Secure。写请求校验来源，私有笔记按用户隔离。

当前线上由 Docker Compose 运行生产 app 容器，Caddy 转发到主机回环 8091。镜像包含后端运行环境、源码和前端 dist，SQLite 保存在独立生产数据卷；旧原生部署和服务单元已集中归档，散落路径已清理。开发时 Vite/API 分服务并挂载本机源码，开发数据卷与生产分开。操作见 [开发指南](development.md) 和 [部署指南](deployment.md)。

服务器的项目入口为`/opt/paperloom/README.md`，当前配置在`docker/`、旧部署归档在`legacy/`。Docker引擎属于系统服务，镜像/容器由`/var/lib/docker/`和当前containerd存储`/var/lib/containerd/`管理；生产卷挂载到容器`/data/`。当前生产运行1个app容器，开发配置运行Vite/API两个容器。完整路径与检查命令见[部署目录说明](deployment.md#架构与目录)。

网页入口、数据库和可选计算服务按部署条件配置。初始部署可使用一台小型服务器提供页面、API 与数据库；后续模型服务可以通过 API 部署在其他机器。扩展前先测数据规模、并发写入、任务等待时间与模型费用，再决定数据库或任务系统的替换。

凭据由运行环境注入。个人运行记录、数据库、缓存和截图保存在被 Git 忽略的目录；共享的 `AGENTS.md`、源码和公开设计文档进入版本控制。
