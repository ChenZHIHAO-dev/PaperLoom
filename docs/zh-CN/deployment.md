# 部署与版本发布

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

本页规定首次服务器配置、日常发布、镜像同步和回退。开发操作见[开发与协作](development.md)，实际服务器地址、SSH及其他项目边界保存在本地私有操作说明中。

## 当前状态与目标

截至2026-12-05，线上仍由systemd启动主机虚拟环境中的Uvicorn，直接读取后端源码和前端`dist/`，Caddy转发到`127.0.0.1:8091`。服务器尚未安装Docker，首次迁移未执行。生产镜像已在本地验证；镜像仓库尚未建立发布流程，当前不能直接pull项目镜像。

统一目标是：开发使用`compose.dev.yaml`，生产使用`compose.yaml`；日常发布通过GHCR分发固定版本镜像。镜像仓库建立前，可用save/load传递同一产物。Git推送不会自动发布镜像或更新网站，当前也没有自动发布工作流。

```text
GitHub源码 → 构建并验证app镜像 → 镜像仓库 → 服务器pull → Compose更新容器
浏览器 → Caddy/HTTPS → 主机回环8091 → 应用容器 → 生产数据卷
```

## 同步对象与工具

| 对象 | 同步或维护方式 | 日常发布是否更新 |
| --- | --- | --- |
| 源码、依赖清单、Dockerfile、Compose | Git提交、PR与合并 | 源码更新在Git完成 |
| 应用镜像 | registry的push/pull，或归档save/load | 每个发布版本更新 |
| 生产容器 | Compose读取镜像与配置后创建/替换 | 新版本发布时更新 |
| Docker Engine及Compose程序 | 服务器软件包维护 | 独立维护，不随每次代码发布重装 |
| 数据库和私有配置 | 生产数据卷、环境文件及备份 | 保留；按数据迁移或配置变更单独处理 |

`docker compose pull app`只下载配置中指定的镜像，不替换已经运行的容器。随后执行`up -d --no-build --wait app`，Compose才按镜像和配置启动或替换应用。`restart`仅重启已有容器，不用于发布新镜像。

## 生产文件与配置

生产镜像的`app` target包含Python、已安装的后端依赖、后端源码和编译后的前端`dist/`。Node只用于镜像构建阶段，生产不运行5173的开发服务。生产不挂载本机开发源码。

服务器运行目录的约定结构如下；这是待实施的生产目录，不代表已完成迁移：

```text
/opt/paperloom/docker/
  compose.yaml       与所发布源码对应的生产Compose文件
  .env               镜像名称、版本和主机端口
  .env.local         管理员、Cookie、允许来源和可信代理配置

Docker命名卷：paperloom_paperloom-data
容器内数据库：/data/paperloom.sqlite3
```

`.env`供Compose插值读取。启用GHCR后的示例：

```dotenv
PAPERLOOM_IMAGE=ghcr.io/chenzhihao-dev/paperloom
APP_VERSION=0123456789ab
APP_PORT=8091
```

示例版本需替换为实际已发布的提交标签。`.env.local`通过`env_file`注入应用，设置管理员凭据、`COOKIE_SECURE=true`及实际HTTPS域名的`ALLOWED_ORIGINS`。Compose将数据库路径设为`/data/paperloom.sqlite3`。真实配置和数据库不进入Git或镜像。

主机Caddy经bridge网络访问容器时，可信代理来源通常是网络gateway。创建生产网络后读取实际gateway，把核对后的地址填入私有配置的`FORWARDED_ALLOW_IPS`，再启动或更新容器。生产命令已启用`--proxy-headers`，应用端口仅发布在主机回环地址。

## 首次服务器配置与迁移

首次迁移只执行一次，具体操作需在共享服务器维护安排中完成：

1. 核对发行版、内存、磁盘、端口、其他服务与代理配置；记录当前应用版本和数据状态。
2. 安装兼容的Docker Engine与Compose。当前Ubuntu服务器的安装预演仅新增Docker、Compose、containerd和runc四个包，未升级或删除已有软件；安装尚未执行。
3. 准备上述运行目录、生产Compose和私有配置；应用镜像通过pull或load取得，不在服务器重新安装项目Python依赖。
4. 使用独立回环端口18091验证容器。通过SQLite backup API取得一致备份，恢复到独立生产卷，文件归容器UID/GID 10001管理。原应用与验证容器分别使用各自数据库。
5. 核对HTTPS代理头、账号、论文、收藏笔记、导出及来源记录。实际数据数量以迁移前快照为准。
6. 验证后短暂停写，停止原PaperLoom服务，再取得最终一致备份。停止验证容器，恢复最终数据，将应用发布端口改为8091并启动生产容器。
7. Caddy沿用原`127.0.0.1:8091`，核对公网和既有项目。成功后停用原PaperLoom单元的开机启动，保留原单元、源码、虚拟环境及一份迁移前备份用于回退。

Docker服务负责容器运行，`restart: unless-stopped`负责应用重启。其他项目、共享Caddy及其证书沿用原配置。只有实际改变upstream时才需要校验并reload代理。

## 构建与发布镜像

以下是镜像仓库建立后的标准手动流程，尚未配置为自动CI。GHCR名称为规划值；首次发布前需完成包权限和可见性设置。私有包需要服务器读取权限，公开包可匿名拉取。登录凭据通过Docker登录流程管理，不写入脚本或Git。

### 1. 从确定提交构建

先合并并拉取main，确认发布源码已提交，执行相关测试。PowerShell示例：

```powershell
git status --short
$paperloomVersion = (git rev-parse --short=12 HEAD).Trim()
$paperloomImage = 'ghcr.io/chenzhihao-dev/paperloom'
docker build --platform linux/amd64 --target app -t "${paperloomImage}:${paperloomVersion}" .
```

使用提交ID作为发布标签，记录完整提交、镜像ID、平台和验证结果；已发布标签不覆盖。`linux/amd64`对应当前服务器平台。

### 2. 验证同一镜像

在本机独立端口和独立Compose项目中验证，避免与开发API的8091冲突：

```powershell
$env:PAPERLOOM_IMAGE = $paperloomImage
$env:APP_VERSION = $paperloomVersion
$env:APP_PORT = '18091'
docker compose -p paperloom-release-check up -d --no-build --pull never --wait
docker compose -p paperloom-release-check ps
```

验证`http://127.0.0.1:18091`的页面、健康接口、登录、搜索、收藏、笔记及导出。测试使用本机配置和独立卷，不连接生产库。结束测试后：

```powershell
docker compose -p paperloom-release-check down
Remove-Item Env:PAPERLOOM_IMAGE,Env:APP_VERSION,Env:APP_PORT
```

### 3. 推送已验证产物

```powershell
docker login ghcr.io
docker push "${paperloomImage}:${paperloomVersion}"
```

首次登录使用具备包发布权限的凭据。记录仓库返回的镜像digest，服务器使用同一版本；后续可把测试、构建和推送接入CI，当前按手动流程执行。

## 服务器日常更新

以下步骤以首次迁移已完成、镜像已发布为前提。

1. 核对发布记录，取得新版本tag及镜像digest；有数据结构变更时先验证迁移与回退。
2. 取得一致数据备份，记录当前版本。编辑运行目录`.env`中的`APP_VERSION`；镜像仓库地址不变时不修改`PAPERLOOM_IMAGE`。
3. 在服务器运行目录执行：

```sh
sudo docker compose config --quiet
sudo docker compose pull app
sudo docker compose up -d --no-build --wait app
sudo docker compose ps
sudo docker compose logs --tail=80 app
```

4. 核对公网、健康、登录、搜索、收藏/笔记和导出，记录实际部署版本。容器更新继续使用原生产数据卷。

普通应用发布不在服务器执行`git pull`来替换运行源码，不重新构建镜像，也不重装Docker。只有生产Compose规则变化时才同步新版`compose.yaml`；私有配置独立维护。常规更新直接使用up替换应用，无需先down整个项目。

## 无镜像仓库时：save/load

镜像仓库尚未就绪时，归档传输可替代push/pull，传递的仍是同一个已验证镜像。PowerShell中沿用构建步骤得到的镜像名称和版本；先确保已忽略的`.local/delivery/`目录存在：

```powershell
docker image save --output .local/delivery/paperloom-production-linux-amd64.tar "${paperloomImage}:${paperloomVersion}"
Get-FileHash .local/delivery/paperloom-production-linux-amd64.tar -Algorithm SHA256
```

通过已认证通道传输归档，接收端核对校验值后加载：

```sh
sudo docker image load --input paperloom-production-linux-amd64.tar
sudo docker compose up -d --no-build --pull never --wait app
```

运行目录`.env`的镜像名和版本必须与归档内tag一致，此路径不执行pull。已有本地候选镜像的实际tag以交付清单为准；不能把尚未推送的镜像当作仓库中已存在的版本。源码Git提交、镜像传输、容器更新是三个独立步骤。

## 回退与维护

应用回退时恢复上一版本`APP_VERSION`，取得对应镜像并再次up。涉及数据库结构变化时，先停写并恢复兼容的一致备份；换回镜像不会自动回退数据库。首次迁移失败时停止生产容器并恢复原systemd服务，沿用原8091入口。

运行中的SQLite使用backup API取得备份，避免只复制WAL模式下的主文件。保留当前与上一个可用版本及一份可恢复备份，其他镜像按明确保留策略清理。Docker Engine和Compose升级安排独立维护窗口；镜像更新、数据备份和引擎升级分别记录。

参考：[Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/)、[Compose up](https://docs.docker.com/reference/cli/docker/compose/up/)、[GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)、[image save](https://docs.docker.com/reference/cli/docker/image/save/)、[image load](https://docs.docker.com/reference/cli/docker/image/load/)。
