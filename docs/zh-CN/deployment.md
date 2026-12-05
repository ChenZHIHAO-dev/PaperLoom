# 部署与镜像交付

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

PaperLoom将编译后的React页面和FastAPI由同一应用提供，SQLite保存用户、会话和阅读记录，HTTPS由反向代理终止。当前Demo不需要GPU或模型权重。

当前线上演示使用**方案A：本地编译前端并上传源码/产物，服务器venv+systemd/Uvicorn，入口为Caddy**。现有线上并非由Docker镜像运行。团队默认使用 [Docker开发环境](development.md)，方案B用于生产镜像验证及后续镜像式发布。

团队确定的目标发布流程为**方案B：Docker生产镜像**。方案A保留作当前基线及首次迁移回退。安装、数据切换和公网验证完成后，才能把进度中的OPS-01标为完成；目前处于准备完成、服务器操作待授权阶段。

本页提供通用步骤；实际共享服务器的地址、SSH方式和其他项目边界由维护者私发本地操作说明。

## 当前服务器与Docker部署的区别

| 部分 | 当前方案A：直接部署 | 后续方案B：生产容器 |
| --- | --- | --- |
| 后端文件 | 主机应用目录中的Python源码 | 镜像内的Python源码 |
| Python与依赖 | 主机应用目录中的`.venv` | 镜像内已安装的Python与依赖 |
| 前端页面 | 主机应用目录中的`frontend/dist/` | 镜像内的`/app/frontend/dist/` |
| 启动者 | systemd启动主机Uvicorn | Compose启动容器，容器启动Uvicorn |
| 数据与真实配置 | 主机数据库目录和私有环境文件 | 生产数据卷和单独注入的环境配置 |
| 对外入口 | Caddy转发到主机回环8091 | Caddy转发到容器映射的主机回环端口 |

两种方案的应用内容都包含后端源码和前端编译产物，区别在于文件由主机目录提供还是封装在镜像内。生产镜像构建阶段用Node编译前端，最终运行镜像使用Python并提供`dist/`，不启动5173的开发服务。

当前服务器尚未安装Docker。本地开发镜像、生产镜像及GitHub源码都不会自动改变线上文件。采用方案A时继续上传经过验证的源码/编译产物；采用方案B时，传递已验证镜像（registry或save/load），准备服务器Docker运行环境及配置/数据卷，再按本页迁移步骤切换。首次迁移是一次独立部署，本轮文档更新未执行迁移。

## 运行配置

将`.env.example`复制为`.env.local`，设置自己的值。此文件被Git忽略，也不进入镜像。HTTPS部署示例：

```dotenv
ADMIN_USERNAME=your-admin-name
ADMIN_PASSWORD=your-local-password
DB_PATH=/var/lib/paperloom/paperloom.sqlite3
COOKIE_SECURE=true
ALLOWED_ORIGINS=https://papers.example.com
```

配置用于首次创建管理员，重启不会自动重置已有密码。注册关闭。会话cookie使用HttpOnly；本地HTTP开发/验证使用`COOKIE_SECURE=false`。Docker Compose会将`DB_PATH`覆盖到容器持久卷路径。

## 方案A：已有Linux主机、Caddy与systemd

需要Python 3.12+、venv/pip、systemd、Caddy、指向主机的域名和添加服务的权限。Node只需要安装在构建前端的机器。

发布前从仓库构建并运行相关检查：

```sh
cd frontend
npm ci
npm run build
cd ..
```

上传源码与`frontend/dist/`到`/opt/paperloom`。运行包排除`.git/`、`.env*`、`AGENTS.md`、`.local/`、依赖/虚拟环境、数据库与日志。生产配置通过已认证通道单独传递，放在网页不可访问的位置。共享AGENTS仍保留在源码仓库中。

以下命令假定`/opt/paperloom`已有应用。建立独立运行用户、配置和服务：

```sh
id paperloom >/dev/null 2>&1 || sudo useradd --system --home-dir /opt/paperloom --shell /usr/sbin/nologin paperloom
python3 -m venv /opt/paperloom/.venv
/opt/paperloom/.venv/bin/python -m pip install -r /opt/paperloom/backend/requirements.txt
sudo chown root:paperloom /opt/paperloom/.env.local
sudo chmod 640 /opt/paperloom/.env.local
sudo install -m 644 /opt/paperloom/deploy/paperloom.service /etc/systemd/system/paperloom.service
sudo systemctl daemon-reload
sudo systemctl enable --now paperloom
curl --fail http://127.0.0.1:8091/api/v1/health
```

服务为持久状态创建`/var/lib/paperloom`，写入权限限制在该目录。应用代码须可被`paperloom`读取。修改路径或端口时同步服务与代理。

将`deploy/Caddyfile.example`中的独立站点块加入已有Caddy配置，替换示例域名，保留其他项目站点。DNS与80/443可达时由Caddy管理TLS：

```sh
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy
curl --fail https://papers.example.com/api/v1/health
```

应用端口只绑定回环，不必额外开放公网端口。代理reload后同时回归已有站点。使用Nginx时采用独立`server_name`代理到同一回环地址，沿用已有证书与reload流程。

## 方案B：Docker Compose

多阶段Dockerfile用Node 22编译前端，最终`app`镜像使用Python 3.12并只复制生产产物。运行用户非root，带应用健康检查。`compose.dev.yaml`选择开发target，生产`compose.yaml`不挂载源码。

生产配置设置实际域名与安全cookie。数据库路径为`/data/paperloom.sqlite3`，保存在`paperloom-data`持久卷；开发项目使用独立卷。

```sh
docker compose config --quiet
docker compose build app
docker compose up -d --no-build --wait
docker compose ps
curl --fail http://127.0.0.1:8091/api/v1/health
```

默认镜像为`paperloom:local`。在当前shell设置`APP_VERSION`为版本名或提交ID；`PAPERLOOM_IMAGE`可指定registry/repository。例如PowerShell执行`$env:APP_VERSION='course-demo'`，POSIX执行`export APP_VERSION=course-demo`，得到`paperloom:course-demo`。

Caddy指向应用的回环地址。`APP_PORT`改变主机端口，容器内部仍是8091。镜像更新沿用原HTTPS入口，不替换其他项目站点。

### 主机Caddy与容器的代理头

生产命令启用Uvicorn的`--proxy-headers`。主机Caddy经Docker bridge连接容器时，来源通常是该网络的gateway；Uvicorn默认只信任回环地址，需要按实际网络设置可信代理。

准备好生产镜像和版本后，可以先创建服务而不启动，读取默认生产项目的网络gateway：

```sh
docker compose create --no-build app
docker network inspect paperloom_default --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}'
```

把核对后的代理地址写入服务器私有`.env.local`的`FORWARDED_ALLOW_IPS`，再执行`up -d --no-build --wait`应用设置。自定义项目名时使用对应网络名。保持应用端口只发布到回环，并仅信任实际代理地址；检查HTTPS来源登录与客户端地址传递。该变量由`env_file`注入容器，不需要写入镜像。

### 提交和复用镜像

按接收机器的平台构建。以下为Linux amd64；先创建已忽略的`.local/delivery/`：

```sh
docker build --platform linux/amd64 --target app -t paperloom:course-demo .
docker image save --output .local/delivery/paperloom-course-demo.tar paperloom:course-demo
```

接收端准备自己的`.env.local`，加载镜像，设置当前shell的`APP_VERSION=course-demo`，然后启动同一个镜像：

```sh
docker image load --input paperloom-course-demo.tar
docker compose up -d --no-build --wait
```

交付镜像tar、`compose.yaml`、`.env.example`和使用说明，并记录源码提交、镜像tag/ID、平台与已执行检查。数据库卷与真实凭据另行管理。使用`save/load`传递测试过的镜像，避免接收端重新构建另一个产物。

### 从systemd切换

先在空闲回环端口验证容器，例如设置`APP_PORT=18091`。原服务保持可用；导入一致的SQLite备份到独立测试卷，不让两个应用写同一生产数据库。

正式切换时停止PaperLoom写入、做最终一致备份、恢复到UID 10001可访问的数据卷并核对。只修改PaperLoom代理upstream，验证配置后reload并回归公网。保留已停的systemd服务与一份可恢复备份作为回退，其他站点和TLS不变。

## 验证与运维

检查公开浏览、登录、注册关闭、搜索、收藏、笔记、导出和退出；检查手机、两语言与主题；刷新详情URL确认SPA路由。新导入元数据、人工样例和有来源的节选分别检查材料范围。当前没有隐式付费模型调用。管理员触发一次来源更新，核对结束状态、实际通道及fallback/失败信息。

systemd状态与日志：

```sh
sudo systemctl status paperloom --no-pager
sudo journalctl -u paperloom -n 60 --no-pager
```

Compose使用`docker compose logs --tail=60 app`。问题记录中不复制私有请求、凭据或配置。

使用SQLite在线backup API取得一致备份；运行中的WAL数据库不能只复制主数据库文件。备份放在源码树外并验证恢复。更新前保留一份可回退代码和一份当前数据备份，保留配置/数据，替换测试产物，只重启PaperLoom，再回归健康和阅读流程。

代理修改失败时恢复PaperLoom原配置、validate后reload；停用时只停对应服务、移除对应站点块，保留其他项目。

参考：[Caddy反向代理](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)、[自动HTTPS](https://caddyserver.com/docs/automatic-https)、[systemd环境](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html)、[Docker多阶段构建](https://docs.docker.com/build/building/multi-stage/)、[Compose多文件](https://docs.docker.com/compose/how-tos/multiple-compose-files/)、[image save](https://docs.docker.com/reference/cli/docker/image/save/)、[image load](https://docs.docker.com/reference/cli/docker/image/load/)。
