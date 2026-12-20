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

打开 **http://127.0.0.1:5173**；后端与OpenAPI为 **http://127.0.0.1:8091/docs**。采集维护使用部署配置的管理员账户。个人功能可从登录弹窗注册普通账户。每位开发者使用自己的`.env.local`和本机数据卷，真实配置不进入Git。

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

按变更验证真实流程：登录/退出、搜索、详情、收藏、笔记刷新、导出，来源成功/失败/重复与版本保护。UI变更检查桌面/手机、语言/主题、长题名、空结果、键盘与滚动导航。最新已验证后端测试结果见[进度](progress.md)，新增功能追加能区分错误行为的测试。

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

## 来源候选预算契约

新采集请求使用`max_candidates`：1～2000的严格整数，默认150。它限制每次运行／继续时所有选中来源合计的原始候选，重复、过滤及无效记录均计入。来源按原生页轮转；Crossref等已冻结的游标页不可拆分，余额不足时可少采，不跳过页尾。`max_new_papers`独立统计同一采集轮次及其续跑真正新增的规范论文。

不能静默改写旧`page_size`／`max_pages`请求。读取冻结任务或已保存计划时保留旧键与断点，明确开始／保存新配置才转为全局预算。公开请求的`max_candidates: null`无效；内部旧模式序列化时省略该字段。新全局任务键不包含废弃分页参数，候选额度不进入水位范围键。`tests/test_source_candidate_limit.py`覆盖这些边界，并与适配器及统一范围回归一起检查。

## ANA-01模型配置

在“我的→论文分析与任务”保存自己的API基础地址、模型、密钥与日请求额度。持久数据库是模型配置唯一运行时来源；保存立即生效，保留自动开关，不调用模型，无需修改环境文件或重建容器。每个账户包括管理员只查看本人配置、任务与用量。配置GET只返回`has_api_key`；密钥输入留空保留原值，明确清除才移除。

| 新账户设置 | 默认值 |
| --- | --- |
| API基础地址／模型／密钥 | 空，在“我的”配置 |
| 自动分析 | 关闭 |
| 日请求额度 | 20，按UTC日 |
| 请求超时／流式 | 900秒／开启 |
| 深度分析 | 未指定，沿用提供商默认 |
| JSON模式 | `json_object` |
| 输出Token上限 | 空，省略应用上限字段 |
| 自动读取论文图表 | 默认开启，`read_paper_figures=true`；新任务捕获，对话与四项共用 |
| 输出上限参数名／模型代理 | `max_completion_tokens`／空，在个人高级设置配置 |

适配器在基础地址后追加`/chat/completions`。深度分析、JSON模式、流式、超时及可选输出上限均在个人UI保存；高级设置的输出参数名可选`max_completion_tokens`或`max_tokens`，未设上限时两者均不发送。模型专用代理不继承系统代理。输入使用全部已取得文字，不提供用户截断选项；服务商上下文／输出限制和提取／传输安全边界仍有效。

个人自动分析独立于采集和发表核验。开启后后台分批处理本人的论文；关闭后不再创建新的自动任务，已确认手动任务仍可执行。保存的API配置影响后续派发；提供商／材料改变须重新预览授权，额度／开关调整不使已确认手动任务失效。

日额按本人UTC日实际请求与未发预留计算，北京时间08:00换日，不是金额上限或每篇额外额度。正常一次连贯解读仅请求一次，同时生成两种语言。已经开始、失败及不确定是否发出的请求继续计数；提高额度或重新打开页面不清除账本，也不自动重试失败。

## 单篇API运行与费用控制

受控试验保持个人自动关闭，通过UI选择论文。生成／重生成先预览，此时不下载材料、不预留额度、不调用模型，再于十分钟内确认；确认绑定本人且幂等。后台优先取得完整正文，只有取得／解析失败才回退完整已取得摘要，并保存实际原因；模型失败不能把可用正文降级成摘要。

一次请求生成研究动机、问题依据、方法设计、实验验证四项连贯中英说明。实际system规则在`backend/app/analysis/policies/narrative.md`，由`narrative.py`载入，模型不会自行读取仓库skill。后端检查完整JSON及必要正文非空，解析有效可选来源编号并舍弃未知编号；这些检查不代表科学正确性核验。

在任务列表查看进度、固定失败原因与持久结果。只有尚未发出模型请求的排队、等待额度或准备任务可取消；运行中请求不可取消。重生成保留旧任务／费用，新结果成功前保留上次成功解读。失败或未知中断只能通过新的受控操作重试，并遵守实际授权范围。

阅读GET、刷新、重开及切语言只读取已存双语结果，不追加模型请求或材料准备。原题、原摘要与引文保持原语言。页面展示连贯正文，每项末尾统一折叠相关原文，保留旧段落引用对应；材料来源仍持久保存，阅读UI按要求省略范围／生成声明及重复摘要按钮。

## 从模型环境配置升级

新部署无需迁移，直接在“我的”配置。已有部署先准备包含升级工具的新源码／镜像，保留旧环境值，并继续挂载原有已初始化数据库。先只读预览：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.config_migration
```

检查仅含数量的报告，再明确应用并指定一个尚不存在的私有备份文件：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.config_migration --apply --backup /data/analysis-config-before.sqlite3
```

工具为现有账户冻结原有效默认，已有个人字段、明确清除的密钥与自动开关优先；只有原管理员在这一次迁移中继承本人的旧连接／密钥／代理。不打开已关闭开关、不创建任务、不联网；实际变更才递增配置版本，无变化不重写。非法配置使用固定错误码，不回显原值。备份含私人凭据，应保持私有。

应用成功后，从私有`.env.local`删除所有`ANALYSIS_*`项，保留管理员、数据库、部署、来源与会期设置，再重建后端运行环境，保留数据卷：

```sh
docker compose -f compose.dev.yaml up -d --no-deps --force-recreate backend
```

仅安装独立Compose时改用`docker-compose`。生产`app`服务及镜像准备见[部署指南](deployment.md#分析运行配置)。应用启动不自动执行升级工具；残留旧模型环境项不会配置当前运行时。

## 个人管理与筛选回归检查

管理API见[架构](architecture.md#个人模型与任务管理)。以离线提供商覆盖账户切换、密钥保留／清除、配置版本、个人高级设置、独立自动开关、预览过期／陈旧、重复确认、待执行取消与派发竞态、运行中拒绝取消、个人日额预留及安全失败。验证额度／开关修改保留已确认任务，降低日额后派发前重新检查，替换任务不抹除已有成功；管理员与普通账户遵守相同所有权边界。

用量测试覆盖实际attempt优先、失败／部分／未知usage、无网络seed、历史回退、UTC区间／模型／每日汇总与账户隔离。流式累计usage不能逐片相加，缓存不能再计一次请求。密钥、原始材料／提供商响应及思考内容不进入普通响应或浏览器存储。个人准备／取消状态与反复中英阅读GET不能写队列或账本。

发现页在分页前组合方向任一／全部、会议／期刊名称与类型、正式发表年份及有记录的引用／荣誉条件。验证未知与0、明确获奖依据、越界页、清空／应用／重置、兴趣保留和来源弹窗草稿。`/feed/filters`只读返回全库选项及覆盖率，不为填充空结果伪造元数据或调用外部服务。

执行受影响后端测试、前端生产构建及桌面／手机的语言／主题流程。离线测试不授予付费试验权限；集成后只把实际结果写入共享进度源，机制检查不代表广泛论文质量已验收。

## AI对话与视觉回归边界

对话复用本人已保存的模型配置与UTC日请求额度，不新增模型环境项或另一套对话凭据。自由文字规则独立于四项JSON契约。覆盖直接对话、首次发送的完整正文准备／完整摘要回退、冻结论文／版本复用、完整历史传输及明确长度错误；创建、论文查找、历史读取、刷新、事件重连与切语言不能产生模型／材料请求或新预留。

用离线提供商验证流式正文不含思考、部分／最终状态持久化、安全失败、包含管理员的账户／会话隔离及切换账户清理。验证网络未知后重复提交ID／内容、改内容冲突、服务商失败／重启不自动重试、只在派发前取消、活动会话删除冲突、无活动删除清除正文并保留记账。对话与分析必须原子共用日额；`scope=chat`按实际请求只计一次，未知Token保持未知，对话不增加分析篇数。覆盖12,000字符问题、100轮及1,000,000字符历史／请求边界，不能静默截断或追加摘要调用。

上传回归使用raw File、MIME和编码文件名，覆盖PNG/JPEG/WebP、原8MiB／轮4张、规范化2MiB／2048像素、真实类型及动画拒绝、私有预览／放大、未绑定移除与已绑定409、413／415保留草稿、图片单独提问、完整历史图像，以及换owner终止上传并清文件／URL。请求总计24图／16MiB二进制，JSON另限32MiB，超限不得静默删历史或追加模型总结。

`read_paper_figures`默认true，新任务冻结设置；关闭不阻止直接上传，不重生旧结果，也不移除已用于会话的页图像。对话和四项均可加入最多8张实际PDF整页；以合成清单覆盖candidate／selected／omitted／failed一基页码、禁用／部分／不可用和渲染失败。逐轮／结果核对自己的清单，不从当前开关或新材料缓存推断旧结果看过图。注册来源不限arXiv；KPerfIR真实材料检查已从USENIX官方取得17页PDF、84,393字符正文和8张实际页图像，模型调用0次。不能以来源元数据或合成数据冒充该成功；模型图片兼容与回答质量仍需另行获授权实测。

未知网络结果的显式重试保留原`request_id`、文字、`image_ids`、语言与修订；更改图片视为新内容。`provider_image_not_supported`不得纯文字重发。重命名覆盖`title_revision`／`expected_title_revision`、1–120字符、冲突草稿、生成中修改及确定性短默认名；上传与命名均零模型调用。

检查1440／390、中英明暗、桌面记录栏等高／长题名不横滚、五项导航、复制、输入及嵌套图片弹窗焦点、owner清理和实际覆盖。联网工具、多论文检索及更广科学问答未完成，程序支持图片不证明当前模型／代理兼容。本轮0付费模型调用，真实视觉兼容与内容质量尚未实测；实际检查统一写进度。

## 对话回复排版

修改对话排版时构建前端，并检查中英文、深浅主题及桌面／手机。覆盖已有回复、流式未完成Markdown／公式、无效公式、宽表格／代码／行内公式、底部跟随与上翻阅读、原文复制、每条回复独立脚注及加载失败。确认不执行来源HTML、不请求远程Markdown图片、不写API或调用模型。

本轮回退／UI验收核对依据端点、模块及客户端入口已移除，原对话上下文恢复且不删记录。检查原文普通文字、独立裸TeX公式、明确公式定界符、异常公式、HTML安全、短公式上下标及长式局部容纳；覆盖桌面／手机、中英／深浅、输入信息位置、回答高度、上传／历史保留、左栏焦点／记忆及草稿保持，业务／模型写入为0。不得为显示验证重新生成解读。

侧栏／标题布局变更须检查桌面各断点的展开头部及56px恢复窄栏、收起后的导航焦点排除、设备偏好与原手机底栏。对话标题／模型／额度／操作合为可换行工具栏，剩余高度交给等高记录／对话区域。检查长模型名、窄平板、低高度视口及双语主题；切换／调整尺寸保留草稿、上翻阅读位置和原有流连接，不触发额外读取或模型提交。


## 内嵌输入区与文档

验证Enter只发送一次、Shift+Enter保留换行、输入法组合／keyCode229及重复／修饰按键不提交；未知发送须明确点击重试箭头，图片／文档ID保持原值。检查内嵌44px“＋”和箭头、有界自动增高、无计数／说明、回答空间及手机可达性。文档检查使用合成PDF/TXT/Markdown/DOCX、离线提供商及临时数据库，覆盖完整提取／历史、MIME不符、异常／加密／空／超限、ZIP/XML／页数／流限制、解析日志私密性、owner隔离、有序幂等／额度竞态、预览／删除和费用保留。关闭共享预览不得提交其外层表单。部署检查仅上传／预览／移除一次性合成草稿，不发送/turns；不能为布局验证重生已有解读或调用真实模型。

会期纯函数回归使用`docker compose -f compose.dev.yaml exec frontend npm run test:deadlines`；也可在`frontend/`运行`npm run test:deadlines`。`npm run build`的prebuild会自动运行同一组测试，生产镜像和Actions构建沿用该检查。覆盖URL解析与往返、非法参数、精确时区及PT夏令时、多届资格、日期轴与会期区间；真实浏览器负责详情历史导航和响应式交互。
