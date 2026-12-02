<p align="center">
  <img src="frontend/public/logo.svg" width="84" height="84" alt="PaperLoom logo" />
</p>
<h1 align="center">PaperLoom</h1>
<p align="center">
  论文发现 · 原文核对 · 研究笔记<br />
  <sub>A workspace for discovering, reading, and collecting research papers.</sub>
</p>
<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="docs/README.md">项目文档</a> ·
  <a href="docs/roadmap.md">开发路线</a> ·
  <a href="AGENTS.md">协作规范</a>
</p>
<p align="center">
  <img alt="React" src="https://img.shields.io/badge/React-19-5364ce?style=flat-square" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-strict-5364ce?style=flat-square" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Python-6d5dc5?style=flat-square" />
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-6d5dc5?style=flat-square" /></a>
</p>

---

PaperLoom 面向计算机领域的论文阅读：在手机上发现工作，在桌面核对问题、方法与实验，再保存笔记和引用。界面支持中英文及浅色、深色、跟随系统外观。

## 界面预览

<p align="center">
  <img src="docs/assets/preview-desktop.png" width="100%" alt="PaperLoom 桌面论文发现页面" />
</p>

<details>
<summary>手机端预览</summary>
<p align="center"><img src="docs/assets/preview-mobile.png" width="320" alt="PaperLoom 手机端论文发现与底部导航" /></p>
</details>

## 可以做什么

| 发现与搜索 | 阅读与核对 |
| --- | --- |
| 按研究方向筛选，搜索题名、作者、arXiv ID 和关键词 | 保留原题、原摘要与论文入口，按材料范围展示解读 |
| 管理员更新官方 arXiv 和 OSDI 来源，查看实际通道与结果 | 选定阅读示例提供问题、依据、方法、实验及原文页定位 |

| 收藏与整理 | 会期与跨端 |
| --- | --- |
| 保存论文、编辑私有笔记，导出 BibTeX／RIS | 查看会议日期、投稿轨道、摘要／全文截止及原时区 |
| 账号记录持久保存；注册暂未开放 | 响应式桌面／手机界面，中英文与主题切换 |

当前列表采用主题与时间等基础规则。自动 LLM 全文分析和个性化模型推荐列在 [开发路线](docs/roadmap.md)。人工示例与新导入元数据分别标注，卡片封面为应用自绘示意。

## 快速开始

推荐团队使用 **Docker 开发环境**，统一 Node 22 与 Python 3.12。先复制 `.env.example` 为 `.env.local`，填写自己的管理员账户与密码：

```sh
docker compose -f compose.dev.yaml up --build
```

打开 **http://127.0.0.1:5173**。前后端源文件支持热更新，开发数据库使用独立数据卷。依赖变化后重新构建。

也可以使用本机 Node／Python 开发。安装、调试、独立端口和测试命令见 [开发指南](docs/development.md)。每位贡献者使用自己的环境文件与数据。

## 构建与交付

生产镜像同时提供编译后的网页和 API：

```sh
docker compose up -d --build
```

默认入口为 `127.0.0.1:8091`，公网部署通过 HTTPS 反向代理。持久数据和凭据在镜像外管理。

当前演示站使用 **本地前端构建 → 源码与产物上传 → 服务器 venv／systemd／Uvicorn → Caddy**。团队的容器验证、镜像版本、`save/load` 交付及后续迁移步骤见 [部署指南](docs/deployment.md)。

## 数据来源

| 来源 | 当前接入方式 |
| --- | --- |
| arXiv | 官方 Atom 查询；不可用时回退官方 `cs.DC` feed，每次最多 12 条 |
| USENIX OSDI 2025 | 官方 technical-sessions 页面，首批 12 个论文入口 |
| 会期 | 带官方来源与核验时间的日期快照，按投稿轨道分别维护 |

来源更新使用节流、条件缓存和失败保留。普通浏览读取已有结果。Feed 公告日期与论文首投年份分别保存；没有取得的摘要、作者或实验信息保持缺失。细节见 [架构与数据流程](docs/architecture.md)。

## 一起开发

```text
frontend/src/features/   各功能的页面、表单、状态与样式
backend/app/             各功能 API、来源适配与数据服务
docs/                    需求、架构、路线、设计、开发与部署
deploy/                  通用服务与 HTTPS 配置示例
```

从 [文档入口](docs/README.md) 选择任务，沿用 FR-01～FR-36；先读根目录和目标模块的 `AGENTS.md`。共享规范和设计文档进入 Git，个人配置、数据库、日志与实验文件保留在已忽略的本地目录。

- [需求与实现状态](docs/requirements.md)：确认当前能力和验收范围。
- [系统架构](docs/architecture.md)：接口、模块和数据边界。
- [开发与 Skills](docs/development.md)：分工、开发循环和实际检查。
- [后续路线](docs/roadmap.md)：模型阅读卡、推荐评估及扩展。

## License

应用代码和原创界面资产采用 [MIT License](LICENSE)。论文元数据、PDF 和原图保留各自来源的授权条件。
