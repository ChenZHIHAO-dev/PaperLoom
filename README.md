<p align="center"><img src="frontend/public/logo.svg" width="84" height="84" alt="PaperLoom logo" /></p>
<h1 align="center">PaperLoom</h1>
<p align="center">论文发现 · 原文核对 · 研究笔记</p>
<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>
<p align="center"><a href="#本地运行">本地运行</a> · <a href="#使用方式">使用方式</a> · <a href="#文档索引">文档索引</a></p>
<p align="center">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-5364ce?style=flat-square" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-strict-5364ce?style=flat-square" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Python-6d5dc5?style=flat-square" />
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-6d5dc5?style=flat-square" /></a>
</p>

PaperLoom 是面向计算机领域的论文发现与阅读 Web 应用，支持桌面和手机浏览、中英文界面及浅色/深色主题。

<p align="center"><img src="docs/assets/preview-desktop.png" width="100%" alt="PaperLoom 桌面页面" /></p>
<details>
<summary>手机端预览</summary>
<p align="center"><img src="docs/assets/preview-mobile.png" width="320" alt="PaperLoom 手机页面" /></p>
</details>

## 本地运行

### 1. 准备环境

需要支持本仓库 SHA-256 格式的 Git、Docker 和 Docker Compose。Windows 使用 Docker Desktop 的 Linux 容器模式，先启动 Docker Desktop，再检查：

```sh
docker version
docker compose version
```

`docker version` 应同时显示 Client 和 Server。以下命令均在本机终端执行。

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

编辑 `.env.local`，设置 `ADMIN_USERNAME` 和 `ADMIN_PASSWORD`。已有配置继续保留；这些值用于首次初始化管理员，注册暂未开放。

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

## 使用方式

| 页面 | 操作 |
| --- | --- |
| 发现 | 浏览论文卡，按研究方向筛选，切换精选或时间排序 |
| 搜索 | 查询已入库论文的题名、作者、ID 或关键词 |
| 论文详情 | 查看摘要、来源和已有技术解读，打开原文及可用的证据定位 |
| 收藏与笔记 | 登录后收藏论文、保存笔记、导出 BibTeX |
| 会期 | 查看选定会议的已核验日期、track、时区及官方来源 |
| 我的 | 登录/退出，设置界面语言、主题和兴趣方向 |

当前版本包含有限来源导入与人工阅读示例；封面为应用自绘示意。完整操作与内容范围见 [使用指南](docs/zh-CN/usage.md)。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [使用指南](docs/zh-CN/usage.md) | 页面操作、登录、阅读、收藏、笔记和导出 |
| [开发与协作](docs/zh-CN/development.md) | Docker 开发、热更新、多人 Git 协作、测试和提交 |
| [部署与发布](docs/zh-CN/deployment.md) | GHCR发布、服务器目录、版本更新、备份与回退 |
| [开发进度](docs/zh-CN/progress.md) | 已完成范围、待办与版本记录 |
| [系统架构](docs/zh-CN/architecture.md) | 服务、模块、数据和接口边界 |
| [界面设计](docs/zh-CN/design.md) | 视觉规范、布局、主题和交互 |
| [产品需求](docs/zh-CN/requirements.md) | 功能需求与验收范围 |
| [技术计划](docs/zh-CN/technical-plan.md) | 数据获取、推荐与论文分析方案 |
| [开发路线](docs/zh-CN/roadmap.md) | 迭代顺序与阶段验收 |
| [接手说明](docs/zh-CN/handoff.md) | 项目现状与代码阅读顺序 |

[全部文档与维护入口](docs/README.md) · [English documentation](docs/en/README.md)

## License

应用代码与原创界面资产采用 [MIT License](LICENSE)。论文元数据、PDF 和原图保留各自来源的授权条件。
