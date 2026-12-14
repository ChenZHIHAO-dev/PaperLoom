# 开发与协作

[中文](../zh-CN/development.md) | [English](../en/development.md)

团队默认采用：**主机上的VS Code/Codex编辑Git工作区，Docker Compose运行前后端依赖，挂载源码实时更新**。不需要进入容器手改文件。原生Node/Python保留为个人调试方式；合并前用容器和生产构建验证。

先读 [交接说明](handoff.md)、[开发进度](progress.md) 和目标模块的`AGENTS.md`。模块设计见 [架构](architecture.md)，近期技术工作见 [技术计划](technical-plan.md)。

## 源码、镜像与容器

Dockerfile记录如何安装Node、Python及项目依赖，并复制应用文件来构建镜像。容器是从镜像启动的运行实例。开发配置还把本机源码目录挂载到容器内：程序读取挂载后的本机文件，保存修改后由Vite/Uvicorn重载。

开发与生产共用这份Dockerfile和依赖文件，选择不同target：开发选择`web-dev`/`api-dev`，提供热更新及测试工具；生产选择`app`，包含后端运行环境和编译好的前端。服务器已采用生产镜像运行，应用环境由镜像提供；GitHub Actions已构建并验证生产镜像，发布到公开GHCR；服务器通过匿名pull/up更新。实际状态见进度。

| 内容 | 当前保存位置 | 修改后怎样生效 |
| --- | --- | --- |
| 页面与后端业务源码 | 主机Git工作区，挂载到开发容器 | 保存已挂载源码，开发服务自动更新 |
| Node、Python与安装好的依赖 | 开发镜像中 | 修改依赖清单或Dockerfile后重新构建镜像 |
| 管理员、端口等运行参数 | 本机`.env.local`及Compose环境设置 | 修改后重新执行Compose up应用配置 |
| 开发数据库 | Docker的`dev-data`命名卷 | 写入后保留；普通`down`保留该卷 |

例如只修改一个后端函数，容器会直接读取更新后的`backend/app/`。新增Python依赖时，先更新`backend/requirements.txt`，再构建镜像安装该包。主机Python版本不决定容器内Python版本。`down`停止并移除容器与项目网络，不负责保存源码、更新镜像、提交Git或上线。

## 初次启动

需要Git、运行中的Linux容器Docker引擎和Docker Compose。Windows先打开Docker Desktop，确认`docker version`同时出现Client和Server；只有Client时先完成引擎启动。以下命令在主机终端、仓库目录执行：

```sh
git clone https://github.com/ChenZHIHAO-dev/PaperLoom.git
cd PaperLoom
```

PowerShell复制配置：

```powershell
Copy-Item .env.example .env.local
```

POSIX shell使用`cp .env.example .env.local`。只在配置缺少时复制，已有文件继续沿用。编辑`.env.local`，填写自己的管理员账户和密码，再启动：

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build -d --wait
docker compose -f compose.dev.yaml ps
```

打开 **http://127.0.0.1:5173**；后端与OpenAPI为 **http://127.0.0.1:8091/docs**。注册关闭，使用自己配置的管理员登录。每位开发者使用自己的`.env.local`和本机数据卷，真实配置不进入Git。

`config --quiet`只解析并校验配置，成功时无输出，即使引擎未启动也可能通过。`--build`在启动前构建镜像，复用可用的缓存；`-d`让容器留在后台运行，终端可以继续使用；`--wait`等待后端健康和前端运行，不代替完整功能验证。不带`-d`的`up --build`在前台显示日志，Ctrl+C会停止服务。

团队日常可以统一使用完整版`up --build -d --wait`。只有已挂载源码变化时，省略`--build`是可选的启动优化；依赖变化或不确定时继续用完整版。运行期间保存已挂载源码，无需为每次编辑重新执行up。

## 环境构建与版本一致性

1. 拉取同一分支/提交，保留仓库中的Dockerfile、`compose.dev.yaml`、`frontend/package-lock.json`及后端requirements文件；按任务约定同步版本。
2. 在本机启动Linux容器引擎，设置本地`.env.local`，执行上述完整版命令。Dockerfile负责Node 22、Python 3.12与依赖安装，Compose负责两个服务、端口、挂载和数据库卷。
3. 检查`ps`、健康接口与实际页面；改功能后运行对应测试。不同开发者的账号、数据与机器端口可分别配置。

当前npm依赖通过lockfile和`npm ci`安装，后端直接依赖固定版本。基础镜像仍使用`node:22-alpine`、`python:3.12-slim`标签，Python传递依赖未完整锁定，因此同一构建规则尚不保证每次构建产物逐字节一致。后续需要严格一致时，固定基础镜像digest及完整依赖锁，或分发同平台、同digest的已验证镜像。当前GitHub提供构建规则，未发布PaperLoom开发镜像到镜像仓库。

## 编辑、热更新与依赖

| 操作 | 做法 |
| --- | --- |
| 修改页面、样式或后端业务 | 直接编辑主机Git工作区，已挂载源码由Vite/Uvicorn自动更新 |
| 修改Python/npm依赖、lockfile、Dockerfile或镜像内未挂载文件 | 更新文件后重新`docker compose -f compose.dev.yaml up --build -d --wait` |
| 查看服务 | `docker compose -f compose.dev.yaml ps` |
| 看日志 | `docker compose -f compose.dev.yaml logs --tail=60 backend frontend` |
| 停止开发环境 | `docker compose -f compose.dev.yaml down`，数据卷保留 |

开发配置有两个服务：Node 22的Vite和Python 3.12的API。Vite通过`http://backend:8091`访问后端。源码只读挂载进容器，主机仍可编辑；容器内依赖不会被主机`node_modules`或`.venv`覆盖。`API_PROXY_TARGET`仅是Vite服务器配置。

前端数据请求位于`frontend/src/features/*/api.ts`；接口契约在后端route/Pydantic类型与`frontend/src/shared/types.ts`之间同步。先约定字段、空值、权限和失败结果，再分头实现。

Git共享源码、构建规则和文档。当前线上通过Compose运行生产镜像；本地提交与服务器发布是独立步骤，GHCR发布和服务器更新见[部署说明](deployment.md)。开发容器挂载主机源码，生产`app`镜像则复制确定版本的后端和前端`dist/`，生产配置不挂载开发源码。

依据：[Compose up参数](https://docs.docker.com/reference/cli/docker/compose/up/)、[源码挂载](https://docs.docker.com/engine/storage/bind-mounts/)、[构建缓存与版本固定](https://docs.docker.com/build/building/best-practices/)。

## 模块边界

```text
frontend/src/features/   auth / discover / search / paper / library / settings / deadlines
frontend/src/shared/     传输、类型、图标、弹窗与稳定控件
backend/app/             auth / papers / feed / search / library / topics / deadlines / sources / export
docs/zh-CN, docs/en/      配对的共享文档
docs/progress.json       唯一进度、任务和里程碑来源
tools/render_progress.py 进度视图生成器
```

各功能维护自己的表单、验证、业务状态、请求与CSS。共享层只放稳定基础能力。入口组合路由和布局；相似外观不要求共享业务代码。后端阅读顺序和文件地图见 [交接说明](handoff.md)。

## 检查与联调

```sh
docker compose -f compose.dev.yaml exec backend python -m pytest -q -p no:cacheprovider
docker compose -f compose.dev.yaml exec frontend npm run build
```

按变更验证真实流程：登录/退出、搜索、详情、收藏、笔记刷新、导出，来源成功/失败/重复与版本保护。UI变更检查桌面/手机、语言/主题、长题名、空结果、键盘与滚动导航。当前有178项后端测试；新增功能追加能区分错误行为的测试。

生产验证使用一个镜像，不能用Vite开发服务器代替。开发API默认占8091；同时验证生产时另设`APP_PORT`，并使用生产配置的独立数据卷：

```powershell
$env:APP_PORT='18091'
$env:APP_VERSION='local'
docker compose build app
docker compose up -d --no-build --wait
```

POSIX shell分别使用`export APP_PORT=18091`、`export APP_VERSION=local`。验证健康与主流程后执行`docker compose down`。开发使用`compose.dev.yaml`，生产使用`compose.yaml`，两个文件分别启动。

## 多人开发与代码同步

源码通过Git协作，运行环境按仓库配置在本机构建。每个工作区使用独立的`.env.local`和开发数据卷，数据库与运行中的容器不通过Git同步。

| 对象 | 保存或同步方式 |
| --- | --- |
| 应用源码、依赖文件、Dockerfile、Compose、共享文档 | Git提交和PR |
| 已构建的生产镜像 | 镜像仓库push/pull，或save/load传输 |
| 开发容器 | 本机根据开发配置启动 |
| 生产容器 | 服务器根据生产配置启动并更新 |
| 配置、密码、数据库、日志 | 所属运行环境独立管理 |

### 分支数量与PR

保留main及正在开发的工作分支，不额外设置develop、staging或release长期分支。每个并行任务使用一条工作分支；同一任务的多次修改继续提交到原分支，已创建的PR会随push更新，不为每次提交创建新分支。

二人并行时通常是main加两条工作分支。任务通过PR合入main后，可清理已合并分支；新任务再从最新main创建分支。保留工作分支继续使用时，先同步origin/main，并确认新PR只包含本轮改动。代码合并与生产发布分别执行。

### 双人开发示例

以下以开发者A改进搜索、开发者B接入论文源为例，两项任务并行开发，互相审阅。示例不代表对应功能已经实现。

| 阶段 | 开发者A | 开发者B | GitHub / 服务器 |
| --- | --- | --- | --- |
| 准备 | 从最新main创建`feat/paper-search` | 从最新main创建`feat/source-sync` | main保存当前已合并代码 |
| 开发 | 在本机Docker环境修改搜索、验证接口与页面 | 在本机Docker环境实现来源、验证失败及重复导入 | 各自配置和数据卷留在本机 |
| 提交 | push搜索分支，创建指向main的PR | 继续来源开发，审阅搜索PR | 相关PR自动构建验证，不发布GHCR |
| 修订 | 按意见向原分支继续提交 | 核对差异、测试和实际行为，符合约定后Approve | 同一PR随push更新；Approve只记录审阅 |
| 合并 | PR通过审阅和相关检查后执行Merge | 在来源分支同步最新main，处理冲突并复测 | main相关改动触发生产镜像构建与发布 |
| 交叉审阅 | 审阅来源PR | 验证来源功能后push并创建PR | 来源PR按同样步骤验证、审阅、合并 |
| 上线 | 协调本轮发布版本与验证 | 核对已合并功能和接口 | 维护者在Actions成功后选择镜像，备份并pull/up |

`Approve`和`Merge`是两个操作：前者表达审核结果，后者更新main。自动发布由main的相关push事件触发，正常协作通过PR合并产生该事件。关闭未合并的PR不发布生产镜像。PR阶段会构建临时验证镜像，只有main发布阶段上传GHCR；两阶段都不会自动更新网站。

审阅页面使用Files changed查看差异、Checks查看自动结果；Review changes可提交Approve或Request changes。需要本地联调时，在工作区干净后拉取该PR的对应分支，使用独立本地数据验证。工作中的分支在其他PR合入后执行下文的`git fetch origin`和`git merge origin/main`，不以覆盖远端分支处理冲突。

审阅内容包括接口兼容、权限与失败处理、依赖变更、前端行为、数据迁移及文档。约定见[贡献指南](../../CONTRIBUTING.md)。[GitHub审阅说明](https://docs.github.com/en/pull-requests/reference/pull-request-reviews)解释Approve等状态，[工作流触发说明](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)说明事件与路径过滤；本项目的具体触发条件见[ci.yml](../../.github/workflows/ci.yml)。

### 开始功能开发

先确认工作区状态，再从最新main创建功能分支。以下以论文搜索为例，分支名按实际功能命名：

```sh
git status
git switch main
git pull --ff-only
git switch -c feat/paper-search
docker compose -f compose.dev.yaml up --build -d --wait
```

编辑主机源码并在本地网页验证。公共API字段、类型或数据库结构变化时，先确认接口和兼容方式，再修改对应前后端模块。进展只维护在`docs/progress.json`，不另外建立分工表或状态副本。

### 提交与合并

执行本页的测试和构建检查。按实际修改选择暂存路径；普通功能改动可使用以下示例：

```sh
git diff
git add frontend backend docs
git diff --cached
git commit -m "Improve paper search"
git push -u origin feat/paper-search
```

Dockerfile、Compose、README、`.env.example`或工具脚本有改动时，将对应文件一同暂存。Git忽略的依赖目录、真实配置、数据库和日志继续留在本地。创建PR后检查接口、测试结果和数据变更，再合并main。

功能开发期间同步其他已合并改动：

```sh
git fetch origin
git merge origin/main
```

冲突在编辑器中逐项处理，保留所需行为并重跑受影响检查。合并完成后，其他工作区拉取main，再执行完整启动命令，使新依赖和配置生效。Git更新源码，`up --build`应用更新后的环境规则；这两个动作不自动更新生产网站。

### 进度记录

更新`docs/progress.json`中的实际状态、结果与验证，然后生成双语视图：

```sh
python tools/render_progress.py
python tools/render_progress.py --check
```

本机没有Python时，PowerShell可使用工具容器：

```powershell
docker run --rm --mount "type=bind,source=$PWD,target=/workspace" -w /workspace python:3.12-slim python tools/render_progress.py
```

Linux/macOS可保留本机UID/GID：

```sh
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/workspace" -w /workspace python:3.12-slim python tools/render_progress.py
```

代码、依赖、两语言说明和生成后的进度视图同一提交更新。新增里程碑前，将上一条可变分支引用固定为对应的已发布提交。只勾选已经实现并验证的范围。

## 生产发布与开发的衔接

相关源码合并到main后，GitHub Actions自动构建、测试并上传`app`生产镜像到公开GHCR，完整提交ID作为tag。等待publish成功，再按部署说明在服务器选定版本并pull/up。开发用`web-dev`/`api-dev`，生产用`app`；两者共用Dockerfile和依赖文件，源码挂载与启动命令按运行场景区分。

服务器日常发布更新应用镜像，不重新安装Docker引擎，也不在运行中的容器里手改代码。首次安装、GHCR发布、版本配置、pull/up与回退统一见[部署与发布](deployment.md)。

## 多人本机环境与Git

不同电脑的卷自然隔离。同机多工作区可用不同Compose项目名，例如`docker compose -p paperloom-alice -f compose.dev.yaml up --build`，同时在当前shell设置不同的`DEV_WEB_PORT`和`DEV_API_PORT`。不要让两个应用写同一个SQLite数据库。

仓库使用SHA-256。使用支持该格式的Git与VS Code；部分Explorer图标扩展不能识别此格式。核对状态使用：

```sh
git rev-parse --show-object-format
git status --short --branch
git log --oneline --decorate -5
```

## 可选原生调试

需要本机Node 22+与Python 3.12+。后端从`backend/`创建虚拟环境、安装`requirements-dev.txt`，执行`uvicorn app.main:app --host 127.0.0.1 --port 8091 --reload`；前端从`frontend/`执行`npm ci`和`npm run dev`。Windows虚拟环境使用`.venv\Scripts\python.exe`，POSIX使用`.venv/bin/python`。原生Vite代理到`127.0.0.1:8091`，与容器开发API共用默认端口，启动时选一个环境或改端口。

## Skills与开发循环

从已安装的skill目录按名称查找并读取`SKILL.md`及必读资源。缺少skill时说明实际采用的流程和检查，不声明已执行未使用的工具。Skills用于开发/阅读流程，网站运行功能需要单独实现。

| 任务 | 可用Skills | 产物与检查 |
| --- | --- | --- |
| 需求与项目文档 | `codegen-doc` | 按代码梳理、同步两语言、区分目标和状态 |
| 界面与交互 | `frontend-design`、`ui-ux-pro-max` | 设计规范、实际截图与跨端/主题检查 |
| 来源获取 | `nature-literature-pipeline`、`nature-academic-search` | 官方通道、ID/时间语义、限流/失败/版本样例 |
| 元数据与引用 | `nature-ref-verifier` | 逐字段核验、作者节略与未知信息保留 |
| 论文分析 | `nature-paper-card`、`nature-paper-xray` | 材料清单、方法/实验与证据定位；执行skill要求的准备与审计 |
| 双语、PDF与图表 | `nature-reader`、`pdf:pdf` | 原文映射、页/节/图定位及排版检查 |
| 浏览器验证 | `playwright`、按需`web-design-guidelines` | 实际主流程、焦点、空状态、响应式与错误恢复 |
| 图与后续Zotero | `codegen-diagram`/`drawio-skill`、`zotero:Zotero` | 更新图与代码一致，连接与同步要有真实验证 |

每轮先确定FR/任务、输入输出、文件负责人和验收；实现后运行定向测试并看实际页面/数据，修复观察到的问题后复查。独立任务可并行，同一文件由一个负责人修改。

## 提交前

确认构建/测试与改动流程通过，进度及两语言文档同步；共享源码、`AGENTS.md`和公开设计进入Git。`.env.local`、密钥、数据库、日志、个人运行记录和`.local/`保持忽略。服务器实际操作说明只通过本地私有文档交接。

## 有界目录验收

缩减开发库前先关闭定时采集及自动发表核验、等待活动任务完成，并制作一致SQLite恢复备份。预览：`python tools/catalog_sample.py --database data/dev.sqlite3 --target 300`；执行还需`--apply --backup .local/catalog-before.sqlite3`。工具在写锁内核对将删除的书目及来源依赖行与备份一致；同ID但内容已变化的过期备份会被拒绝。备份路径支持URI保留字符。工具保护全部私人关联、保持来源依赖一致，并归档旧可续跑范围。重新开启采集后，目录数量可能再次增长。

运行`python tools/catalog_quality.py --database data/dev.sqlite3 --target 300`，检查完整性、别名、去重幂等、方向／来源覆盖及固定公开书目对照集。这是指定样本的验收，不是全量检索／关联召回率评估。长时CLI容器应关闭镜像的Web健康检查，避免autoheal把它当成失效网页服务重启。

## ANA-01模型配置

在已有私有`.env.local`追加配置，保留管理员和数据库设置，不提交或输出密钥。`ANALYSIS_API_BASE_URL`填写Chat Completions基础地址，程序追加`/chat/completions`；非本机接口要求HTTPS。

```dotenv
ANALYSIS_ENABLED=false
ANALYSIS_WORKFLOW=narrative
ANALYSIS_BILINGUAL=true
ANALYSIS_API_BASE_URL=https://your-provider.example/v1
ANALYSIS_MODEL=your-model-name
ANALYSIS_API_KEY=your-private-key
ANALYSIS_JSON_MODE=prompt
ANALYSIS_THINKING=true
ANALYSIS_STREAM=true
ANALYSIS_TIMEOUT_SECONDS=900
ANALYSIS_MAX_CHARS=
ANALYSIS_MAX_OUTPUT_TOKENS=
ANALYSIS_DAILY_REQUESTS=30
```

默认选择`narrative`，即使旧环境仍有`ANALYSIS_AUTO_REVIEW=true`也一样。新的公开流程以一份完整材料、一次请求生成两种语言，由提示词约束内容，后端只做JSON／非空字段等基本检查。旧自动审阅开关仅在显式选择`ANALYSIS_WORKFLOW=legacy_review`后适用；不能通过切回旧模式忽视历史失败的已用调用次数和账本。

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up -d --no-deps --force-recreate backend
```

仅安装独立Compose时改用`docker-compose`。环境修改需重建后端容器运行环境，源码热更新本身不会刷新环境变量；保留数据卷，单纯提示词或应用源码修改无需重建依赖镜像。`ANALYSIS_ENABLED=false`保持全库分析关闭，确实需要入库后分析及有限批量补齐时再开启；采集与发表核验开关独立。

输入上限留空／0发送全部取得的文字，输出上限留空／0省略`max_tokens`和`max_completion_tokens`。连贯解读要求单份完整输入，显式输入上限若会导致分段，则收费前失败，不静默截文或增加请求。服务商上下文／输出限制和提取边界仍生效；正数输出上限仍作为显式服务商参数。超时接受5～3600秒，900秒是选定的长请求示例。SSE收到完整`stop`和`[DONE]`才保存展示；可见的中途返回仅作私有审计，思考字段丢弃，超时／不完整输出不自动重发。`ANALYSIS_JSON_MODE=prompt`省略接口格式参数，仍保留JSON提示；支持时可用`json_object`。可选`ANALYSIS_PROXY_URL`只用于模型调用，不继承系统代理或自动跟随重定向。

`ANALYSIS_DAILY_REQUESTS`按UTC日累计公私共享实际模型请求，不是每篇额外额度或金额上限。正常一篇连贯解读一次调用，同时包含中英；已开始、失败或不确定中断的请求继续计数。提高日额不会自动重试失败，改日期、提示词或重新打开页面不能抹除旧账本。

## 单篇API运行与费用控制

受控测试保持全库分析关闭，替换实际论文ID与已有授权的共享日上限：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --single-part --allow-abstract --run
```

首条只读预览不下载、不排队、不调用模型；第二条仅在本轮已授权的真实测试范围内执行，为指定公共论文准备材料并运行对应流程。全文专项验收省略`--allow-abstract`；该选项仅允许正文取得／解析失败后的完整摘要回退。已有同材料成功结果会复用，历史失败请求不静默重发。普通连贯解读没有第二次审阅或自动修正请求。本轮实施不调用真实API，离线样例不代表真实模型内容验收。

运行时规则在`backend/app/analysis/policies/narrative.md`，由`narrative.py`写进实际system消息；生成行为应修改这些文件，模型不会自行读取仓库skill。论文文本继续作为不可信user数据。付费试验前，以离线提供商验证实际提示词和完整材料、单次额度、基本失败处理、无效引用容错、双语缓存与旧结果兼容。

普通GET、刷新、切语言和重开只读且零调用。页面显示四项连贯正文和每项统一折叠的相关原文，旧分段引用保留对应关系。新结果标记AI生成，不标成严格核验通过；原响应／用量私有保存，公开失败使用固定安全错误码，不输出提供商正文或密钥。

## 历史严格审阅维护

原逐论断facts／checks／issues契约、强制生成加审阅流程及显式digest恢复工具，保留给历史任务和`legacy_review`模式，不再是默认连贯解读流程。不能用它们把旧失败响应改称新成功；原请求、原文校正、无人干预失败试验和费用记录保留。合格旧缓存仍可零调用读取。维护细节集中在仓库[分析运行步骤](../../.agents/skills/paperloom-fulltext-analysis/references/runbook.md#legacy-two-phase-maintenance)，维护意见不发送给模型充当系统指令。
