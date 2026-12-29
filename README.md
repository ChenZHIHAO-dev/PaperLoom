<p align="center"><img src="frontend/public/logo.svg" width="84" height="84" alt="PaperLoom logo" /></p>
<h1 align="center">PaperLoom</h1>
<p align="center">论文发现 · 原文核对 · 研究笔记</p>
<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>
<p align="center"><a href="#界面预览">界面预览</a> · <a href="#本地运行">本地运行</a> · <a href="#共同开发">共同开发</a> · <a href="#项目结构">项目结构</a> · <a href="#文档索引">文档索引</a></p>
<p align="center">
  <a href="https://github.com/ChenZHIHAO-dev/PaperLoom/actions/workflows/ci.yml"><img alt="main 构建与发布状态" src="https://github.com/ChenZHIHAO-dev/PaperLoom/actions/workflows/ci.yml/badge.svg?branch=main&amp;event=push" /></a>
  <a href="https://github.com/ChenZHIHAO-dev/PaperLoom/pkgs/container/paperloom"><img alt="公开 GHCR 镜像" src="https://img.shields.io/badge/GHCR-public-5364ce?style=flat-square&amp;logo=github" /></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-6d5dc5?style=flat-square" /></a>
</p>
<p align="center">
  <a href="Dockerfile"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-5364ce?style=flat-square&amp;logo=python&amp;logoColor=white" /></a>
  <a href="Dockerfile"><img alt="Node.js 22" src="https://img.shields.io/badge/Node.js-22-5364ce?style=flat-square&amp;logo=nodedotjs&amp;logoColor=white" /></a>
  <a href="frontend/package.json"><img alt="React 19" src="https://img.shields.io/badge/React-19-5364ce?style=flat-square&amp;logo=react&amp;logoColor=white" /></a>
  <a href="frontend/package.json"><img alt="TypeScript 5.8" src="https://img.shields.io/badge/TypeScript-5.8-5364ce?style=flat-square&amp;logo=typescript&amp;logoColor=white" /></a>
  <a href="backend/requirements.txt"><img alt="FastAPI 0.165" src="https://img.shields.io/badge/FastAPI-0.165-6d5dc5?style=flat-square&amp;logo=fastapi&amp;logoColor=white" /></a>
  <a href="compose.dev.yaml"><img alt="Docker Compose v2" src="https://img.shields.io/badge/Docker-Compose_v2-6d5dc5?style=flat-square&amp;logo=docker&amp;logoColor=white" /></a>
</p>

PaperLoom 是面向计算机领域的论文发现与阅读 Web 应用，支持桌面和手机浏览、中英文界面及浅色/深色主题。

## 界面预览

桌面端发现页：

<p align="center"><img src="docs/assets/preview-desktop.png" width="100%" alt="PaperLoom 桌面页面" /></p>
<details>
<summary>手机端预览</summary>
<p align="center"><img src="docs/assets/preview-mobile.png" width="320" alt="PaperLoom 手机页面" /></p>
</details>

## 本地运行

### 1. 准备环境

需要支持本仓库 SHA-256 格式的 Git、Docker 和 Docker Compose v2。Windows 使用 Docker Desktop 的 Linux 容器模式，先启动 Docker Desktop，再检查：

```sh
docker version
docker compose version
```

`docker version` 应同时显示 Client 和 Server。以下命令均在本机终端执行。默认 Docker 开发流程由镜像提供 Python 3.12 和 Node.js 22，本机无需另装项目的 Python/Node 环境。

### 2. 获取项目并配置账号

```sh
git clone https://github.com/ChenZHIHAO-dev/PaperLoom.git
cd PaperLoom
```

PowerShell：

```powershell
if (-not (Test-Path -LiteralPath .env.local)) {
    Copy-Item .env.example .env.local
}
```

Linux/macOS：

```sh
if [ ! -f .env.local ]; then cp .env.example .env.local; fi
```

编辑 `.env.local`，设置 `ADMIN_USERNAME` 和 `ADMIN_PASSWORD`。已有配置继续保留；这些值用于首次初始化管理员。访客可以从“登录”弹窗注册普通账户。设置 `REGISTRATION_OPEN=false` 可关闭新账户注册。

### 3. 构建并启动

在包含 `compose.dev.yaml` 的项目根目录执行：

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build -d --wait
docker compose -f compose.dev.yaml ps
```

首次启动会下载基础镜像和依赖。`--build` 使用构建缓存准备镜像，`-d` 后台运行，`--wait` 等待后端健康及前端运行。`config --quiet` 成功时无输出。

| 入口 | 地址 |
| --- | --- |
| 网页 | [http://127.0.0.1:5173](http://127.0.0.1:5173) |
| API 文档 | [http://127.0.0.1:8091/docs](http://127.0.0.1:8091/docs) |

### 4. 查看状态与停止

查看最近日志：

```sh
docker compose -f compose.dev.yaml logs --tail=80 backend frontend
```

停止本地实例：

```sh
docker compose -f compose.dev.yaml down
```

本地数据卷保留。再次运行使用第 3 步的启动命令。

### 5. 修改与验证

容器运行期间，直接在本机编辑 `frontend/src/` 或 `backend/app/`，保存后由 Vite/Uvicorn 自动更新。依赖清单、Dockerfile 或镜像内未挂载文件变化时，重新执行第 3 步。提交前运行：

```sh
docker compose -f compose.dev.yaml exec backend python -m pytest -q -p no:cacheprovider
docker compose -f compose.dev.yaml exec frontend npm run build
```

## 共同开发

项目采用 **功能分支 → PR → 交叉审阅 → 合入 main** 的协作流程。每个并行任务使用一条工作分支，同一任务持续提交到原分支。合并前核对自动检查、接口变化及实际功能；`Approve` 表示审核认可，`Merge` 才将改动合入 main。

```text
功能分支 → 本地验证 → PR 自动验证与人工审阅 → 合入 main
  → Actions 构建、验证并上传 GHCR → 维护者选定版本更新服务器
```

相关前后端、依赖或构建配置改动合入 main 后会发布镜像；仅文档改动通常不触发构建。GHCR 保存镜像，容器在本机或服务器上运行。网站更新是镜像发布后的独立步骤。

[贡献指南](CONTRIBUTING.md)说明开发约束与审阅要求；[开发与协作](docs/zh-CN/development.md#双人开发示例)提供双人开发示例、Git 命令和验证步骤；[部署与发布](docs/zh-CN/deployment.md)说明镜像和网站更新。

## 使用方式

| 页面 | 操作 |
| --- | --- |
| 发现 | 浏览公开作品，按方向筛选、搜索正文或切换发布时间顺序 |
| 论文库 | 检索原始书目，按方向和会议筛选、逐篇速览。登录后可收藏或点「写解读」带入书目信息 |
| [发布作品](docs/zh-CN/usage.md#发布与阅读论文卡片) | 登录后点「＋ 发布」。全屏 Markdown 编辑器支持分屏预览、导入笔记、配图和 AI 辅助。标题和正文即可发布 |
| 论文详情 | 查看摘要、来源和已有技术解读，打开原文及可用的证据定位 |
| 我的空间 | 管理收藏、个人 PDF、笔记、已发布作品、草稿与归档 |
| 会期 | 查看选定会议的已核验日期、track、时区及官方来源 |
| 设置与 AI 对话 | 在「我的空间」打开设置，配置主题、语言、重点方向和个人模型。AI 对话仅本人可见 |

当前版本包含有限来源导入与人工阅读示例；封面为应用自绘示意。完整操作与内容范围见 [使用指南](docs/zh-CN/usage.md)。

## 项目结构

```text
PaperLoom/
  frontend/
    src/features/       按功能划分的页面、请求与状态
    src/shared/         稳定控件、传输和公共类型
    public/             Logo 与静态资产
  backend/
    app/                按功能划分的 API 与业务逻辑
    tests/              后端测试
    requirements*.txt   运行与开发依赖
  .github/workflows/    PR 验证与 GHCR 发布
  deploy/              镜像验证、保留工具与部署示例
  docs/
    zh-CN/              中文使用、设计、开发和发布说明
    en/                 对应英文说明
    assets/             界面截图
    progress.json       唯一维护的功能进度源
  tools/                文档工具
  Dockerfile            开发与生产镜像构建阶段
  compose.dev.yaml      本地开发：Vite + API、源码挂载
  compose.yaml          生产运行：单个 app、独立数据卷
  .env.example          本地配置示例
  CONTRIBUTING.md       贡献与审阅入口
  DESIGN.md             前端设计规范入口
  AGENTS.md             共享开发约定；功能模块内也有对应说明
```

前后端按功能模块维护，稳定基础能力放入共享层。`.env.local`、数据库、运行日志及 `.local/` 工作资料留在所属环境，不进入 Git 或生产镜像。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [使用指南](docs/zh-CN/usage.md) | 页面操作、登录、阅读、收藏、笔记和导出 |
| [贡献指南](CONTRIBUTING.md) | 贡献流程、开发约束与 PR 审阅要求 |
| [开发与协作](docs/zh-CN/development.md) | Docker 开发、热更新、多人 Git 协作、测试和提交 |
| [部署与发布](docs/zh-CN/deployment.md) | GHCR发布、服务器目录、版本更新、备份与回退 |
| [开发进度](docs/zh-CN/progress.md) | 已完成范围、待办与版本记录 |
| [系统架构](docs/zh-CN/architecture.md) | 服务、模块、数据和接口边界 |
| [前端设计规范](docs/zh-CN/design.md) | 配色、中英文排版、响应式布局、弹窗与交互；AI入口见 [DESIGN.md](DESIGN.md) |
| [产品需求](docs/zh-CN/requirements.md) | 功能需求与验收范围 |
| [技术计划](docs/zh-CN/technical-plan.md) | 数据获取、推荐与论文分析方案 |
| [开发路线](docs/zh-CN/roadmap.md) | 迭代顺序与阶段验收 |
| [接手说明](docs/zh-CN/handoff.md) | 项目现状与代码阅读顺序 |

[全部文档与维护入口](docs/README.md) · [English documentation](docs/en/README.md)

## License

应用代码与原创界面资产采用 [MIT License](LICENSE)。论文元数据、PDF 和原图保留各自来源的授权条件。
