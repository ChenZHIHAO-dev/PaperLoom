<p align="center"><img src="frontend/public/logo.svg" width="84" height="84" alt="PaperLoom logo" /></p>
<h1 align="center">PaperLoom</h1>
<p align="center">论文发现 · 原文核对 · 研究笔记</p>
<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>
<p align="center"><a href="#快速开始">快速开始</a> · <a href="docs/zh-CN/usage.md">使用指南</a> · <a href="docs/zh-CN/development.md">开发指南</a> · <a href="docs/zh-CN/handoff.md">新成员交接</a> · <a href="docs/zh-CN/progress.md">开发进度</a> · <a href="docs/README.md">文档</a></p>
<p align="center">
  <img alt="React" src="https://img.shields.io/badge/React-19-5364ce?style=flat-square" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-strict-5364ce?style=flat-square" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Python-6d5dc5?style=flat-square" />
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-6d5dc5?style=flat-square" /></a>
</p>

---

PaperLoom面向计算机领域的论文发现与阅读，支持手机浏览与桌面核对。当前已完成应用基础、账号/收藏/笔记/引用导出，以及两个官方来源的小范围接入。**持续获取与筛选、个性化推荐、自动论文分析是接下来的主要工作。**

当前范围、认领和每个版本的改动统一见 [开发进度](docs/zh-CN/progress.md)。进度的唯一维护源是`docs/progress.json`，两语言视图由脚本生成。

## 界面预览

<p align="center"><img src="docs/assets/preview-desktop.png" width="100%" alt="PaperLoom桌面页面" /></p>
<details>
<summary>手机端预览</summary>
<p align="center"><img src="docs/assets/preview-mobile.png" width="320" alt="PaperLoom手机页面" /></p>
</details>

## 快速开始

**团队默认：在主机VS Code/Codex编辑代码，Docker Compose运行环境并热更新。** 源码属于Git工作区，不进入容器手改。每人使用自己的配置和本机数据。

需要Git、运行中的Linux容器Docker引擎与Docker Compose。Windows先打开Docker Desktop，确认`docker version`同时显示Client和Server，再执行：

```sh
git clone https://github.com/ChenZHIHAO-dev/PaperLoom.git
cd PaperLoom
```

PowerShell：

```powershell
Copy-Item .env.example .env.local
```

POSIX shell用`cp .env.example .env.local`。只在首次缺少配置时复制，已有`.env.local`继续沿用。先编辑管理员账户/密码，再检查配置并在后台启动：

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build -d --wait
docker compose -f compose.dev.yaml ps
```

`config --quiet`只检查配置，成功时无输出；`--build`按Dockerfile构建镜像并利用缓存；`-d`让服务在后台运行；`--wait`等待服务运行或通过已配置的健康检查。本项目后端有健康检查，前端检查运行状态。首次构建需要下载基础镜像和依赖。

- 网页：**http://127.0.0.1:5173**
- 后端/OpenAPI：**http://127.0.0.1:8091/docs**
- 前端与后端代码改动自动更新；改依赖或Dockerfile后重新构建。
- `docker compose -f compose.dev.yaml down`停止环境，开发数据卷保留。

日常统一使用上面的完整版命令即可。已挂载的`frontend/src/`、`backend/app/`修改后，保存文件便可热更新；若只改这些源码，下次启动也可省略`--build`：`docker compose -f compose.dev.yaml up -d --wait`。依赖清单、lockfile、Dockerfile或镜像内未挂载文件有变化时保留`--build`。`down`不会构建镜像、提交Git或发布服务器。

朋友从同一源码版本取得Dockerfile、依赖文件和Compose配置后，在自己电脑执行完整版命令，Docker会安装项目指定的运行环境。每人保留自己的配置和数据。构建规则、源码挂载及环境版本的说明见开发指南；当前未发布可直接pull的PaperLoom预构建镜像。

详细命令、端口、测试和可选原生调试见 [开发指南](docs/zh-CN/development.md)。

## 目前有什么

| 已有基础 | 当前范围 |
| --- | --- |
| 论文浏览与搜索 | 主题/时间等基础列表，本地集合的题名、作者、ID与关键词检索 |
| 阅读与来源 | 原题、原摘要、材料范围、人工四问示例和选定v1证据定位 |
| 个人记录 | 管理员登录、收藏、私有笔记、BibTeX/RIS；注册关闭 |
| 论文源 | 官方arXiv查询/Atom fallback与OSDI列表，每轮各至多12条 |
| 会期 | 带来源、track与原时区的选定会议日期快照 |
| 界面 | 中英文、主题、手机/桌面和全局滚动导航 |

新导入条目显示实际取得的材料，人工示例与模型输出分开标识；当前没有自动LLM分析服务。卡片封面是应用自绘示意。

## 接下来怎么分工

近期任务是 **DATA-01：持续获取与核验**、**REC-01：推荐基线与评测**、**ANA-01：带证据的论文分析**。当前任务未预先认领，子问题和上游参考见 [技术计划](docs/zh-CN/technical-plan.md)，两人接口/文件分工见 [交接说明](docs/zh-CN/handoff.md)。

本次交接允许在`main`整理；之后新功能用`feat/...`分支和PR。先读根目录及目标模块的`AGENTS.md`，确定接口、文件范围和验收。完成后更新进度源并生成视图：

```sh
python tools/render_progress.py
python tools/render_progress.py --check
```

无本机Python时的工具容器命令见开发指南。增加下一里程碑时，将上一条`main`固定为其已发布提交。

## Docker镜像与生产

开发配置有Vite/API两个服务；生产配置将编译后的前端和API放入一个镜像，数据与秘密值在镜像外。构建/运行：

```sh
docker compose build app
docker compose up -d --no-build --wait
```

生产默认端口8091与开发API冲突，同时验证时另设`APP_PORT`。源码提交、镜像tag/ID和已运行检查一并记录。课程交付使用测试过的镜像`save/load`，详见 [部署与交付](docs/zh-CN/deployment.md)。

**团队目标流程统一为Docker开发和Docker生产发布；当前线上仍使用venv/systemd/Uvicorn/Caddy，OPS-01迁移尚未完成。** 生产镜像已在本地验证，服务器安装与首次切换待明确授权，旧服务作为迁移回退保留。真实服务器使用说明由维护者本地私发。

当前服务器的应用目录直接保存后端源码、Python虚拟环境和前端`dist/`。未来切换Docker后，这些应用文件由生产镜像提供，服务器运行容器，另行注入配置并挂载生产数据卷。两种方式都由Caddy转发到应用；GitHub推送与本地`up/down`不会自动触发线上发布。

## 目录与文档

```text
frontend/src/features/   前端功能模块
backend/app/             后端API、来源与数据服务
docs/zh-CN/              中文文档
docs/en/                 English documentation
docs/progress.json       统一进度、任务和里程碑
tools/                   进度视图生成器
deploy/                  通用部署示例
```

[需求](docs/zh-CN/requirements.md) · [架构](docs/zh-CN/architecture.md) · [路线](docs/zh-CN/roadmap.md) · [设计](docs/zh-CN/design.md) · [开发](docs/zh-CN/development.md)

共享代码、两语言文档和英文`AGENTS.md`进入Git；个人配置、数据库、日志及`.local/`保持本地。仓库保留SHA-256，使用兼容的Git或VS Code。

## License

应用代码和原创界面资产采用 [MIT License](LICENSE)。论文元数据、PDF和原图保留各自来源的授权条件。
