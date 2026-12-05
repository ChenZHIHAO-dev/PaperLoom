# 生产部署与版本更新

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

本页说明已经运行的生产架构、正常发布流程及维护操作。开发与PR流程见[开发与协作](development.md)，实际地址和SSH配置保存在本地私有服务器说明中。

## 当前部署

2026-12-05已完成Docker迁移。服务器使用Docker Engine 29.1.3、Compose 2.40.3运行一个`app`生产容器，Caddy沿用`127.0.0.1:8091`提供HTTPS。生产镜像包含Python、依赖、后端源码和编译后的前端`dist/`，运行用户为UID10001，默认限制512 MiB内存、1 CPU和128进程。旧systemd服务已停止并取消开机启动，保留作迁移回退。

SQLite位于独立命名卷，真实配置在镜像外。迁移中核对了38篇论文、24条来源记录及原账号/会话，完成公网登录、导出和容器重启持久化验证；Caddy与其他项目的配置和进程保持不变。

首次迁移使用了本地已验证镜像的save/load归档，便于先验证容器与数据，避免同时引入仓库认证和分发链路。正常发布通道确定为**公开GHCR镜像和GitHub Actions**；首次发布及公开访问的完成状态以[进度](progress.md)为准，不能把配置文件存在视为已经发布成功。

## 架构与目录

```text
源码PR合入main → Actions构建与验证镜像 → GHCR保存版本
服务器pull镜像 → Compose更新app → Caddy转发域名请求

/opt/paperloom/docker/
  compose.yaml       生产服务、端口、资源限制及数据卷
  .env               镜像名、发布版本、主机端口和资源参数
  .env.local         管理员、Cookie、允许来源及可信代理配置
  release.json       当前版本与部署记录

命名卷：paperloom_paperloom-data
容器内数据库：/data/paperloom.sqlite3
一致备份：/var/backups/paperloom/paperloom.sqlite3.before
```

`.env`用于Compose插值，`.env.local`由`env_file`注入容器。后者保留服务器凭据，不从开发电脑覆盖。Caddy经bridge网络访问容器，`FORWARDED_ALLOW_IPS`设置为实际核验的主机代理gateway。生产端口只绑定回环地址。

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

工作流使用固定版本的checkout v7以支持本仓库SHA-256格式。PR job仅有源码读取权限；只有main发布job拥有包写入权限。镜像不包含`.env.local`、数据库、日志或Git凭据。

## 本地开发完成后

1. 在工作分支完成代码、依赖与必要配置的修改，运行本地测试。
2. 提交并push该分支，通过PR合入main。同一任务继续使用同一分支和PR。
3. 查看GitHub Actions的`Verify and publish`。PR验证不发布镜像；相关改动合入main后构建、验证并推送镜像。
4. 使用成功发布job的摘要取得完整镜像tag和digest，再执行服务器更新。

镜像名称为`ghcr.io/chenzhihao-dev/paperloom`，tag使用完整源码提交ID。工作流构建一次生产镜像，对同一镜像执行健康/前端检查后推送，不重新构建另一个产物。已存在的提交tag保留原产物。仅文档变更不自动构建镜像；需要重新发布时，可在main手动触发`workflow_dispatch`。

**push源码、发布镜像、更新服务器是三个独立动作。** 当前工作流只发布镜像，不自动SSH修改生产机。

## 服务器日常更新

以下步骤要求镜像发布成功且包已经公开。在服务器生产运行目录操作；实际SSH命令见私有说明。

### 1. 核对版本并备份

从Actions摘要取得镜像tag及digest，记录当前版本。确认数据库结构兼容，在维护窗口通过SQLite backup API取得一致备份；生产卷中的数据库不能只复制WAL主文件。数据库结构变更需单独验证迁移和回退。

### 2. 更新版本配置

首次从归档模式切换GHCR时，设置`.env`的镜像名；之后通常只修改`APP_VERSION`：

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
sudo docker compose up -d --no-build --wait app
sudo docker compose ps
sudo docker compose logs --tail=80 app
```

`pull`下载镜像，`up`应用新镜像和配置并保留挂载卷；只pull不会改变正在运行的网站。`restart`仅重启已有容器，不用于切换镜像。日常发布不在服务器重新编译前端、安装项目依赖或重装Docker，也不需要先down整个项目。

### 4. 验证与记录

检查公网首页、健康接口、登录、搜索、收藏/笔记和引用导出；核对实际镜像tag、digest和运行状态，再更新进度记录。生产Compose有变动时另外同步`compose.yaml`；只有代理upstream变化时才校验并reload Caddy。

## 首次配置与迁移记录

首次安装和数据迁移已完成，不属于每次发布步骤。实际过程是安装Docker/Compose，在18091验证数据库副本，再停止旧PaperLoom、恢复最终一致数据到生产卷并切回8091。Caddy入口保持不变。旧单元、源码、虚拟环境和原数据库暂留用于经确认的回退；当前运行实例使用生产卷，而非旧数据库路径。

## 归档作为应急交付

仓库或网络不可用时，可在构建机器对同一已验证镜像执行`docker image save`，通过已认证通道传输并核对SHA-256，再在服务器`docker image load`。镜像名和版本需与归档清单一致，使用`up -d --no-build --pull never --wait app`启动。此路径不执行pull，不要求把tar上传到GitHub源码仓库。

## 回退与维护

保留上一个工作镜像版本与当前发布前的一致数据备份。回退时恢复上一个版本配置并up；若数据库结构不兼容，先停写并恢复匹配备份。换回镜像不会自动还原数据库。旧systemd服务仅作迁移回退，启用前须停止占用8091的容器，并确认数据来源。

Docker Engine与Compose升级安排独立维护窗口，和应用镜像更新分别记录。资源限制通过生产`.env`调整并重新up；修改前核对共享服务器资源。实际账号、地址与备份命令仅保存在本地私有操作说明。

依据：[Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/)、[Compose up](https://docs.docker.com/reference/cli/docker/compose/up/)、[GHCR认证](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)、[包可见性](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)。
