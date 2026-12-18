# 生产部署与版本更新

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

本页说明已经运行的生产架构、正常发布流程及维护操作。开发与PR流程见[开发与协作](development.md)，实际地址和SSH配置保存在本地私有服务器说明中。


## 账户注册

默认开启自助注册，仅创建普通账户。如需暂停新用户注册，在后端环境设置 `REGISTRATION_OPEN=false` 后重新创建后端容器。已有账户与会话可继续使用。部署配置的管理员负责采集与目录维护。普通账户可配置 HTTPS 模型服务，实际连接仅使用公网地址。

## 当前部署

2026-12-05已完成Docker迁移。服务器使用Docker Engine 29.1.3、Compose 2.40.3运行一个`app`生产容器，Caddy沿用`127.0.0.1:8091`提供HTTPS。生产镜像包含Python、依赖、后端源码和编译后的前端`dist/`，运行用户为UID10001，默认限制512 MiB内存、1 CPU和128进程。旧原生服务已停用；源码、虚拟环境、配置、旧数据库和服务单元已归档，散落的旧路径已清理。

SQLite位于独立命名卷，真实配置在镜像外。迁移中核对了38篇论文、24条来源记录及原账号/会话，完成公网登录、导出和容器重启持久化验证；Caddy与其他项目的配置和进程保持不变。

正常发布采用**GitHub Actions构建与验证 → 公开GHCR保存镜像 → 服务器匿名pull并更新容器**。该流程已完成首次端到端验证。首次Docker迁移使用save/load归档；归档现在用于离线交付和恢复，日常更新使用GHCR。

| 已验证发布 | 值 |
| --- | --- |
| 镜像仓库 | `ghcr.io/chenzhihao-dev/paperloom` |
| 运行版本tag | `c623a98b1f2d7c9cda7561751470b4eae2c77b80691584d76de543af5a2757a6` |
| 镜像digest | `sha256:3fbac17d703f641f32b44cd119368e743a2ff1351ed1a8d4b1357bdbeaced918` |
| 发布证据 | [Actions成功记录](https://github.com/ChenZHIHAO-dev/PaperLoom/actions/runs/47519305701) · [公开镜像页面](https://github.com/ChenZHIHAO-dev/PaperLoom/pkgs/container/paperloom) |

这是2026-12-05核验的发布快照；后续以成功Actions摘要和服务器`release.json`为准。只有文档发生变化时，main提交可以比运行镜像更新。

## 架构与目录

```text
源码PR合入main → Actions构建与验证镜像 → GHCR保存版本
服务器pull镜像 → Compose更新app → Caddy转发域名请求

/opt/paperloom/
  README.md          服务器运行入口及目录说明
  docker/            当前生产运行目录
    compose.yaml     生产服务、端口、资源限制及数据卷
    .env             镜像名、发布版本、主机端口和资源参数
    .env.local       管理员、Cookie、允许来源及可信代理配置
    .env.previous    上一次工作版本的非秘密发布参数
    release.json     当前版本与部署记录
    retain_images.py 发布验证后的本地镜像保留工具
    manage.sh        交互式维护入口（sudo执行）
    manage_release.py 更新、回退、单份备份及事务恢复
  legacy/            root专用归档，不参与运行
    native-deployment.tar.gz  旧源码、环境、配置、数据库及服务单元

命名卷：paperloom_paperloom-data
容器内数据库：/data/paperloom.sqlite3
一致备份：/var/backups/paperloom/paperloom.sqlite3.before
更新前备份：/var/backups/paperloom/paperloom.sqlite3.pre-release
```

`.env`用于Compose插值，`.env.local`由`env_file`注入容器。后者保留服务器凭据，不从开发电脑覆盖。Caddy经bridge网络访问容器，`FORWARDED_ALLOW_IPS`设置为实际核验的主机代理gateway。生产端口只绑定回环地址。

镜像层由Docker管理，不以源码目录的形式解压到`/opt/paperloom/backend/`。容器内后端是`/app/backend/`，前端是`/app/frontend/dist/`；只挂载数据卷到`/data/`。主机卷位置可用`sudo docker volume inspect paperloom_paperloom-data`核对，不直接编辑Docker内部目录。

日常功能开发在本机Git工作区完成。服务器只管理`docker/`下的发布配置、生产卷和备份；不在运行容器或`/opt/containerd/`中开发。`/opt/containerd/`属于容器运行时，其他应用目录由各自项目管理。旧文件已在完整归档比对后从原路径移除；归档含旧私有配置，目录权限700、归档权限600，不上传GitHub或镜像仓库。

### Docker本身、镜像与容器的位置

Docker Engine作为主机系统服务安装，由`docker.service`运行。`/opt/paperloom/docker/`是项目配置目录。拉取的镜像和容器状态由引擎管理，不能通过在项目目录查找一个同名文件夹来判断是否运行。

| 位置 / 对象 | 用途 |
| --- | --- |
| `/opt/paperloom/docker/` | Compose及应用运行配置 |
| `/var/lib/docker/` | 当前Docker数据根目录，包含容器元数据、日志和命名卷 |
| `/var/lib/containerd/` | 当前containerd存储方式使用的镜像层和快照 |
| `paperloom-app-1` | 生产运行实例，同时提供前端静态文件和API |
| `paperloom_paperloom-data` | 独立生产数据卷，挂载到容器`/data/` |

2026-12-05核验时，服务器有1个运行容器、2个镜像（当前版本与上一工作版本）、1个数据卷。开发电脑的配置使用Vite/API两个容器；服务器生产配置使用单个app。镜像是启动材料，容器是运行实例，数量无需相同。

服务器维护命令使用`sudo`。普通账号未加入Docker组，直接访问Docker socket可能出现permission denied；若使用sudo后仍提示cannot connect，再检查系统服务。目录中的配置文件存在不代表引擎已启动。

```sh
sudo docker ps
sudo docker images
sudo docker system df
sudo docker info --format '{{.DockerRootDir}}'
sudo systemctl status docker --no-pager
```

镜像层、容器和卷通过Docker命令管理，不直接移动或删除内部存储目录。依据：[Docker存储说明](https://docs.docker.com/engine/daemon/)、[Linux运行权限](https://docs.docker.com/engine/install/linux-postinstall/)。

## 为什么采用GHCR

Docker Hub和GHCR都能保存镜像，运行Docker不要求使用Docker Hub。GHCR与现有GitHub源码仓库和Actions集成，可用工作流的短期令牌发布，公开包可由服务器匿名拉取。这样减少独立账号和生产机凭据管理，并把源码提交、镜像tag和digest对应起来。

归档传输适合首次迁移、离线交付和故障恢复；多人日常发布以仓库中的版本镜像为标准。当前不会通过Git同步容器、数据库或密码，也不把镜像tar提交到源码仓库。

## 认证要求

| 操作 | 认证方式 |
| --- | --- |
| Git提交与PR | 现有GitHub登录 |
| Actions发布GHCR | 自动提供的`GITHUB_TOKEN`，发布job授予`packages: write` |
| 服务器拉取公开镜像 | 匿名拉取，不保存GitHub令牌 |
| 首次将包设为Public | 具有包管理权限的GitHub登录；公开仓库不自动意味着包公开 |
| 手动在本机push GHCR | 属于可选路径，需单独配置包写入认证；不作为当前标准流程 |

当前流程不需要手动创建PAT、不需要添加名为`GITHUB_TOKEN`的仓库Secret，也不需要在服务器执行`docker login`。Actions在每次job运行时自动提供短期令牌，发布job通过`packages: write`获得上传权限；它不是开发机上Git登录凭据的复制。GitHub文档中的`CR_PAT`示例适用于手动命令行认证，不必照搬到本项目。

工作流使用固定版本的checkout v7以支持本仓库SHA-256格式。PR job仅有源码读取权限；只有main发布job拥有包写入权限。镜像不包含`.env.local`、数据库、日志或Git凭据。

首次设置只做一次：确认仓库Actions可运行；发布成功后，在仓库右侧Packages进入`paperloom`，检查包页面显示Public。新建包若仍为Private，由包管理员进入Package settings → Change visibility → Public完成设置，再验证匿名pull。本项目已显示Public且匿名pull通过，后续普通版本沿用该包。

## 本地开发完成后

1. 在工作分支完成代码、依赖与必要配置的修改，运行本地测试。
2. 提交并push该分支，通过PR合入main。同一任务继续使用同一分支和PR。
3. 查看GitHub Actions的`Verify and publish`。PR验证不发布镜像；相关改动合入main后构建、验证并推送镜像。
4. 使用成功发布job的摘要取得完整镜像tag和digest，再执行服务器更新。

镜像名称为`ghcr.io/chenzhihao-dev/paperloom`，tag使用完整源码提交ID。工作流构建一次生产镜像，对同一镜像执行健康/前端检查后推送，不重新构建另一个产物。已存在的提交tag保留原产物。仅文档变更不自动构建镜像；需要重新发布时，可在main手动触发`workflow_dispatch`。

**push源码、发布镜像、更新服务器是三个独立动作。** 当前工作流只发布镜像，不自动SSH修改生产机。

### 在GitHub界面完成发布

1. push工作分支后，在仓库Pull requests中创建指向main的PR；检查代码和PR自动验证，通过后合并。分支操作见[开发与协作](development.md#多人开发与代码同步)。
2. 打开仓库 **Actions → Verify and publish**，选择对应main提交的运行。等待`publish`成功；PR运行中的`publish`显示skipped是正常的。
3. 打开成功运行的 **Summary**，复制`Published PaperLoom image`下的完整Tag和Digest。tag是该次main提交的完整ID，不使用PR分支提交ID或随意填写`latest`。
4. 在仓库Packages → paperloom可查看已发布版本；服务器按下一节选定版本更新。Actions失败时先修复失败步骤，服务器继续使用原版本。

仅文档改动需要额外构建时，在Actions → Verify and publish → **Run workflow**中选择main并运行。重新运行已经发布的同一提交时，工作流保留已有tag；不能用重跑覆盖其产物。

通常无需在本机手动`docker push`：合入main后的Actions已经负责构建、测试和上传。开发电脑执行`up --build`生成的是本机镜像；该操作既不上传GHCR，也不更新服务器。

## 服务器日常更新

### 推荐：交互式维护脚本

服务器维护入口可以在任意目录执行：

```sh
sudo /opt/paperloom/docker/manage.sh
```

菜单提供更新、回退、状态、旧镜像清理和未完成操作恢复。选择更新后，粘贴 **Actions 已发布成功的完整 main 提交 tag**，也可粘贴完整 GHCR 镜像名称，然后输入 `yes`。脚本自动拉取并核对镜像来源及 revision，再短暂停止 app 写入、备份数据库、轮换 `.env.previous`、切换容器，检查健康和首页后清理本项目旧镜像。无需手动编辑配置或先执行 pull；已手动拉取时可用 `--no-pull` 跳过下载。

直接命令（将 `<完整提交tag>` 替换为实际版本）：

```sh
sudo /opt/paperloom/docker/manage.sh status
sudo /opt/paperloom/docker/manage.sh update <完整提交tag>
sudo /opt/paperloom/docker/manage.sh rollback
sudo /opt/paperloom/docker/manage.sh cleanup
```

更新成功后保留当前镜像和上一工作镜像，`.env.previous` 只有一份；回退后两者交换。重复选择正在运行的版本会直接退出，不覆盖回退配置和备份。被其他容器引用、具有未核验共享标签的镜像会保留并提示，不为凑足“两份”强删。GHCR 历史镜像、生产数据卷、其他项目和 Caddy 均不在清理范围。

日常数据库备份固定为 `/var/backups/paperloom/paperloom.sqlite3.pre-release`，使用 SQLite backup API 和完整性检查后原子替换，每次覆盖上一份更新前快照，不复制 Docker 环境。历史迁移基线和旧原生归档不参与日常轮换。

**回退保留当前数据库**，不覆盖新增收藏、笔记和论文。数据库结构不兼容时，需要另行核对迁移并决定是否恢复快照；恢复旧快照会丢弃快照后的新写入。切换失败会尝试恢复原应用配置，不清理镜像。中断留下 `.release-transaction.json` 时，先选择“恢复未完成操作”或执行 `manage.sh recover`；事务完成后文件删除。`.release.lock` 用于阻止并发发布，不是备份。备份替换被中断时会标记快照归属待核对。

脚本依赖主机 Python 3、Compose 和同目录 `retain_images.py`，使用 root 所有权和 sudo 执行。安装维护源码时不覆盖私有运行配置。修改后运行 `python -m unittest discover -s deploy/tests -v`。以下手动步骤保留为排查和恢复参考。

以下步骤要求镜像发布成功且包已经公开。在服务器生产运行目录操作；实际SSH命令见私有说明。

### 1. 核对版本并备份

从Actions摘要取得镜像tag及digest，记录当前版本。确认数据库结构兼容，在维护窗口通过SQLite backup API取得一致备份；生产卷中的数据库不能只复制WAL主文件。数据库结构变更需单独验证迁移和回退。

现有服务器可执行以下命令；使用主机Python 3自带的SQLite模块，不向应用环境安装依赖：

```sh
cd /opt/paperloom/docker
sudo cp .env .env.previous
db_dir=$(sudo docker volume inspect paperloom_paperloom-data --format '{{.Mountpoint}}')
sudo install -d -m 700 /var/backups/paperloom
sudo python3 - "$db_dir/paperloom.sqlite3" /var/backups/paperloom/paperloom.sqlite3.pre-release <<'PY'
import os, pathlib, sqlite3, sys
from contextlib import closing
source, target = map(pathlib.Path, sys.argv[1:])
temporary = target.with_suffix('.tmp')
try:
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(temporary)) as dst:
            src.backup(dst)
            assert dst.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
            assert dst.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
    if target.exists():
        with closing(sqlite3.connect(target)) as previous:
            assert previous.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
    temporary.chmod(0o600)
    os.replace(temporary, target)
finally:
    temporary.unlink(missing_ok=True)
PY
```

备份保存的是执行时的数据快照。若回退需要恢复数据库，维护窗口中先停止写入，再执行经核对的恢复步骤；恢复快照会丢弃快照后的新增记录。只有镜像回退且数据库兼容时继续使用现有生产卷。

备份对象是SQLite业务数据：账号、会话、收藏、笔记、论文及来源记录。`.before`保留首次迁移快照，`.pre-release`保存最近一次发布前快照并覆盖更新；`.env.previous`只保存上一版本的非秘密参数。此步骤不备份整个Docker引擎、镜像或代码，也不按发布次数累计一套环境。

2026-12-05核验时，两份数据库快照各约536 KiB；旧原生部署归档约11 MiB，单独保留在`legacy/`。这些是当前数据量下的快照大小，后续随业务数据增长。备份代码关闭连接并将快照保存为单文件，活动数据库仍由生产卷管理。

### 2. 更新版本配置

在`/opt/paperloom/docker/`执行`sudoedit .env`，将`APP_VERSION`替换为Actions摘要中的完整tag。当前镜像名已经设置为GHCR，后续通常只改版本：

```dotenv
PAPERLOOM_IMAGE=ghcr.io/chenzhihao-dev/paperloom
APP_VERSION=实际成功发布的完整提交ID
APP_PORT=8091
APP_MEMORY_LIMIT=512m
APP_CPUS=1.0
```

示例中的版本必须替换为Actions实际发布的tag。保留`.env.local`和现有生产数据卷。

### 3. 下载并更新容器

```sh
cd /opt/paperloom/docker
sudo docker compose config --quiet
sudo docker compose pull app
sudo docker compose up -d --no-build --pull never --wait --wait-timeout 90 app
sudo docker compose ps
sudo docker compose logs --tail=80 app
```

`pull`下载镜像，`up`应用新镜像和配置并保留挂载卷；只pull不会改变正在运行的网站。`--no-build`禁止服务器构建，`--pull never`保证启动刚才明确拉取的本机产物；`--wait`等待健康，90秒超时报错后需检查日志并决定回退。`restart`仅重启已有容器，不用于切换镜像。日常发布不在服务器重新编译前端、安装项目依赖或重装Docker，也不需要先down整个项目。

### 4. 验证与记录

检查公网首页、健康接口、登录、搜索、收藏/笔记和引用导出；核对实际镜像tag、digest和运行状态，再更新进度记录。生产Compose有变动时另外同步`compose.yaml`；只有代理upstream变化时才校验并reload Caddy。

```sh
cid=$(sudo docker compose ps -q app)
sudo docker inspect "$cid" --format '{{.Config.Image}} {{.State.Health.Status}}'
image=$(sudo docker inspect "$cid" --format '{{.Config.Image}}')
sudo docker image inspect "$image" --format '{{json .RepoDigests}}'
curl --fail http://127.0.0.1:8091/api/v1/health
```

把`RepoDigests`与Actions摘要的Digest对照，再记录源码提交、镜像tag/digest、检查时间和回退版本。`release.json`是人工/维护工具更新的记录，Compose不会自动写它；不能只改记录而不检查实际容器。

### 哪些内容需要同步

| 本次改动 | GitHub | 服务器 |
| --- | --- | --- |
| 前端、后端或应用依赖 | 提交源码和依赖文件；Actions发布app镜像 | 更新版本，pull/up；无需另传dist |
| Dockerfile或构建规则 | 提交构建文件，验证后发布镜像 | pull/up新版本 |
| 生产Compose运行规则 | 提交compose.yaml并检查 | 审查后同步到docker/，保留私有配置和卷，再up |
| 部署账号、来源API key、允许来源等 | 不提交真实值 | 在docker/.env.local维护；`up -d --no-build --force-recreate --wait app`重新注入 |
| 用户数据 | 不进入Git或镜像 | 保留生产卷并做一致备份 |
| 使用文档 | 提交docs | 通常不需要更新网站镜像 |

## 首次配置与迁移记录

首次安装和数据迁移已完成，不属于每次发布步骤。实际过程是安装Docker/Compose，在18091验证数据库副本，再停止旧PaperLoom、恢复最终一致数据到生产卷并切回8091。Caddy入口保持不变。GHCR更新核验后，旧单元、源码、虚拟环境和原数据库统一归档到`legacy/native-deployment.tar.gz`，随后移除原路径及停用服务单元。当前运行实例只使用生产卷。

## 归档作为应急交付

仓库或网络不可用时，可在构建机器对同一已验证镜像执行`docker image save`，通过已认证通道传输并核对SHA-256，再在服务器`docker image load`。镜像名和版本需与归档清单一致，使用`up -d --no-build --pull never --wait app`启动。此路径不执行pull，不要求把tar上传到GitHub源码仓库。

## 回退与维护

保留上一个工作镜像版本与当前发布前的一致数据备份。回退时恢复`.env.previous`到`.env`，再执行`sudo docker compose up -d --no-build --pull never --wait app`；若数据库结构不兼容，先停写并恢复匹配备份。换回镜像不会自动还原数据库。日常回退使用容器镜像；旧原生归档只用于另行安排的恢复，需要恢复原路径并核对当前生产数据，不能直接启动已归档的systemd单元。

Docker Engine与Compose升级安排独立维护窗口，和应用镜像更新分别记录。资源限制通过生产`.env`调整并重新up；修改前核对共享服务器资源。实际账号、地址与服务器专用配置保存在本地私有操作说明。

空间维护保留当前及上一工作镜像、首次迁移和最近发布前的数据快照。旧镜像不会因pull自动删除；核对运行实例、回退版本和其他项目后再定向清理不再使用的镜像。`sudo docker system df`用于查看占用，不执行全局数据卷清理。

## 本地镜像保留

| 位置 | 策略 |
| --- | --- |
| 服务器 | 当前运行版本＋上一稳定版本 |
| GHCR | 保留历史发布镜像，需要时重新拉取 |
| GitHub源码 | 提交记录保留代码历史 |

例如V1、V2、V3依次发布，V3完成健康和功能验证后，保留V3与V2，再清理本地V1。按实际运行及回退记录选版本，不按镜像创建时间挑最新两个。清理仅处理PaperLoom已核验的旧版本；被任何容器引用或带有未核验标签的镜像会保留并报告。

维护工具[retain_images.py](../../deploy/retain_images.py)使用主机Python 3和Docker CLI。初次同步该文件到生产运行目录；后续工具变化时同步审核后的版本。应用代码仍通过GHCR分发。工具默认只预览：

```sh
cd /opt/paperloom/docker
sudo docker compose images
sudo python3 retain_images.py
```

`docker compose images`列出已创建项目容器使用的镜像；空闲的回退镜像通常不在此列表。工具输出中的`current`和`previous`给出保留版本，`remove`是可清理标签，`skipped`说明额外保留原因。[命令说明](https://docs.docker.com/reference/cli/docker/compose/images/)。

完成前述发布验证并更新`release.json`后，在同一维护窗口执行：

```sh
sudo python3 retain_images.py --apply
sudo docker compose images
sudo docker system df
```

工具核对容器健康、实际镜像、当前`.env`、回退`.env.previous`与`release.json`的`image`/`previous_image`；不一致或缺少回退镜像时停止。每次清理前重新检查容器引用，按明确标签执行无force的本地删除，不删除容器、数据卷、共享父镜像或GHCR版本。来源标签和完整提交tag用于识别发布镜像；最初未带标签的归档镜像通过已记录的镜像ID核验。

`--apply`在现有`release.json`内维护`image_retention`，记录已核验镜像ID和本次清理结果，不新建一批状态文件。后续修改发布记录时保留该字段。工具不在pull或定时任务中隐式运行；它作为成功发布的最后一步执行，不与另一场发布并行。

依据：[Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/)、[Compose up](https://docs.docker.com/reference/cli/docker/compose/up/)、[GHCR认证](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)、[包可见性](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)。

## 会期更新的运行条件

会期来源检查默认每24小时执行一次，普通列表刷新不会强制联网。`DEADLINES_AUTO_REFRESH=false` 可暂停自动校准，已有快照仍可浏览。管理员可调用 `POST /api/v1/deadlines/refresh` 请求校准，接口保留并发锁和一分钟冷却。派生缓存 `deadlines-cache.json` 位于SQLite数据库同一数据目录，随命名数据卷保留；不包含用户收藏或笔记，可从注册来源重建。升级镜像不需要另建cron服务，也不改反向代理配置。

## 分析运行配置

每位用户通过“我的→论文分析与任务”设置模型连接、密钥、日额及个人自动开关。持久数据库是这些配置唯一运行时来源；保存立即生效，不改环境、不重建容器，也不启用自动。单次连贯引擎以完整正文生成双语，正文取得失败才回退完整已取得摘要，不再选择已退役的严格执行流程。

新账户地址／模型／密钥为空，自动关闭，日额20，超时900秒，流式开启，深度分析未指定，JSON模式`json_object`，输出上限为空。可选输出上限参数名默认`max_completion_tokens`，模型代理为空；两者都在个人高级UI设置，模型请求不继承系统代理。使用及受控单篇检查见[开发指南](development.md#ana-01模型配置)。

新部署无需模型迁移。已有安装仍含旧模型环境配置时，按以下步骤显式升级一次：

1. 准备含`config_migration`的新源码／镜像，保留旧环境值和原持久卷，并以该版本运行服务。工具要求数据库已经初始化；应用启动不自动迁移模型设置或开始付费分析。
2. 在生产Compose目录只读预览数量计划：

   ```sh
   sudo docker compose exec -T app python -m app.analysis.config_migration
   ```

3. 明确应用，指定尚不存在的私有恢复文件；工具不会覆盖原文件：

   ```sh
   sudo docker compose exec -T app python -m app.analysis.config_migration --apply --backup /data/analysis-config-before.sqlite3
   ```

4. 成功后从私有`.env.local`删除全部`ANALYSIS_*`项，保留管理员、数据库、部署、来源提供商和会期配置，重建应用运行环境并保留卷：

   ```sh
   sudo docker compose up -d --no-deps --no-build --force-recreate --wait app
   ```

迁移保留已有个人值、明确清除的密钥、开关、现有结果和实际调用账本。仅原管理员在这一次操作中继承本人的旧连接／密钥／代理，其他账户不会取得这些凭据；已关闭的个人开关不会开启。只有实际变更才递增配置版本，重复无变化迁移不重写。非法设置返回固定错误，不回显原值；工具不创建用户／任务、不联网。成功后删除旧变量，当前运行时已不读取它们。

挂载源码的开发环境使用[开发指南](development.md#从模型环境配置升级)中对应的`backend`命令；独立Compose使用`docker-compose`。平时个人UI修改热生效，无需重复以上部署步骤。

## 个人模型设置

每个账户包括管理员只管理本人的配置、任务与用量。个人自动与采集／发表核验计划独立；关闭时已确认手动任务仍能执行，保存API设置保留原开关。额度修改不抹除已用请求，历史成功／失败无需恢复旧执行器便可读取。

数据库、SQLite旁文件与备份均应保持私有，其中包含个人模型凭据、笔记与会话。不把模型密钥或私人代理凭据写进源码、镜像、浏览器存储或部署样例。配置GET只暴露密钥是否存在。部署源码或提高日额本身不代表授权付费API试验。
