# 服务器与 Cloudflare 部署

本项目的推荐线上架构是：

```text
浏览器
  ↓ HTTPS / Cloudflare Access
Cloudflare Tunnel
  ↓ Docker 内网 http://web:80
Nginx + Vue
  ↓ /api
FastAPI
  ↓
PostgreSQL 16
  ↑
Worker / Scheduler
```

数据库、API、Worker 和定时任务运行在一台 Ubuntu/Debian 服务器；Cloudflare 只负责域名、HTTPS、Tunnel 和访问控制。服务器不公开 PostgreSQL 端口。

## 最省事：Windows 一键上传到服务器

在 Windows 项目根目录双击：

```text
DEPLOY_TO_SERVER.bat
```

脚本会询问服务器 IP、SSH 用户、SSH 端口和域名，然后：

1. 打包当前项目，但排除 `.env`、数据库数据和本地依赖；
2. 通过 SCP 上传到服务器；
3. 在服务器安装 Docker Engine 与 Compose v2；
4. 低内存服务器自动创建 3 GB swap；
5. 自动生成 PostgreSQL 密码和管理 API 密钥；
6. 启动数据库、API、Worker、Scheduler 和 Web；
7. 根据选择启用 Cloudflare Tunnel、临时 Quick Tunnel，或直接端口模式。

SSH 密码只由系统 `ssh/scp` 交互输入，脚本不保存密码。

## Cloudflare named Tunnel（推荐）

先在 Cloudflare Zero Trust 创建一个 Tunnel，然后配置 Public Hostname：

```text
Hostname: quant.930327.xyz
Service type: HTTP
Service URL: http://web:80
```

复制 Docker/Cloudflared 连接器提供的 Tunnel token。运行服务器安装器时选择模式 1，并粘贴 token。

线上模式默认：

```dotenv
WEB_BIND_ADDRESS=127.0.0.1
LOCAL_AUTO_AUTH=false
```

因此公网无法直接访问服务器的 8080 端口，浏览器通过 Cloudflare Tunnel 访问。网页右上角需要填写一次 `.env` 中的 `ADMIN_API_KEY`。建议再用 Cloudflare Access 限制只有指定邮箱可以打开站点。

## 直接端口模式

选择模式 2 后，系统监听：

```text
0.0.0.0:8080
```

可通过下面的地址测试：

```text
http://服务器IP:8080
```

这种模式没有内置 HTTPS，只适合短时间测试。确认系统可用后应切换为 Cloudflare Tunnel：

```bash
cd /opt/lottery-4d-quant
bash deploy/server/install.sh --reconfigure
```

也可以用环境变量（效果相同）：`RECONFIGURE=1 bash deploy/server/install.sh`。
重配时会重新询问模式/域名/端口；`.env` 里手工加的变量（如
`SPORTTERY_HISTORY_URL`）会被保留，只更新脚本管理的键；数据库密码、
管理密钥与僵尸回收阈值等已调过的自定义值同样保留。Windows 上重新双击
`DEPLOY_TO_SERVER.bat` 时会先问是否重配，选 `y` 才会走这条路。

## Quick Tunnel

模式 3 会创建临时的：

```text
https://随机名称.trycloudflare.com
```

它不需要 Cloudflare token，适合测试，但地址可能变化，不适合作为正式入口。

## 更新

更新分两条真实可用的路（以实际部署方式为准）：

1. **包更新（标准部署走这条）**：从 Windows 再次双击 `DEPLOY_TO_SERVER.bat`，
   会上传当前版本并重建服务；也可以手动把部署包传到服务器后跑：

   ```bash
   cd /opt/lottery-4d-quant
   bash deploy/server/update.sh --package /tmp/lottery-4d-quant-deploy.tar.gz
   ```

   解压覆盖代码时 `.env` 绝不覆盖（解压前还会自动备份一份
   `.env.update-bak-时间戳`），然后校验 compose 并重建服务。
2. **Git 更新（仅服务器是 git clone 的工作副本时）**：

   ```bash
   cd /opt/lottery-4d-quant
   bash deploy/server/update.sh
   ```

   要求工作区干净，否则拒绝 pull。标准打包部署的服务器上没有 `.git`
   （打包时排除了它），这条路走不通时脚本会直接报错并告诉你改用包更新，
   而不是静默“更新完成”。

安装器在装前会做前置检查（`WEB_PORT` 是否被占、域名 DNS 是否解析、
`docker compose config` 是否通过），失败在构建之前就报出来；跳过检查
只在确认检查误报时用：`SKIP_PREFLIGHT=1 bash deploy/server/install.sh`。

## 全量同步（服务器）

首次部署后的一次性全量同步（500 页，约 5 万期），不要用本地版
`scripts/full-sync.sh`（它会去找本地项目的 `api` 容器）：

```bash
cd /opt/lottery-4d-quant
bash scripts/full-sync.sh --server
```

Windows 上对应：`.\scripts\full-sync.ps1 -Server`。

## 备份

```bash
cd /opt/lottery-4d-quant
bash deploy/server/backup.sh
```

备份文件保存在：

```text
/opt/lottery-4d-quant/backups/
```

默认保留 14 天，可临时指定：

```bash
RETENTION_DAYS=30 bash deploy/server/backup.sh
```

文件名跟 `POSTGRES_DB` 走（默认 `lottery_quant_时间戳.dump`）。db 容器
没运行时脚本直接报错，不留空备份文件。

每日自动备份（默认不启用，由用户显式安装一次）：

```bash
sudo cp deploy/server/lottery4d-backup.service deploy/server/lottery4d-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now lottery4d-backup.timer
systemctl list-timers lottery4d-backup.timer   # 确认下次触发时间
```

定时任务每天 03:00 跑一次；服务器当时关机则开机后补跑。

## 2 GB 内存服务器

安装器在内存不足时会创建 3 GB swap，并为各容器设置内存上限。1 核 2 GB 可以运行 V1，但首次镜像构建、全量数据同步和大规模 EXACT4 回测会比较慢。建议先把回测目标数设为 100 或 500，再逐步增加。

## 完全运行在 Cloudflare 上

Cloudflare Containers 已能运行任意容器，Python Workers 也支持 FastAPI；但当前项目包含独立 PostgreSQL、持续运行的 Worker、APScheduler 和较重的 NumPy/SciPy 计算，所以不是把现有 `docker-compose.yml` 直接上传即可。

Cloudflare-only 版本需要改成：

```text
Workers / Containers：API 与计算任务
Hyperdrive：连接外部 PostgreSQL
PlanetScale / Neon / Supabase：持久化 PostgreSQL
Cron Triggers / Workflows：定时采集与任务调度
Workers Static Assets：Vue 前端
```

这属于下一阶段架构迁移。当前版本使用“服务器运行核心服务 + Cloudflare Tunnel 做入口”更稳定，也能保留现有 PostgreSQL 和回测队列实现。

## 常用命令

```bash
cd /opt/lottery-4d-quant

# 状态
docker compose --env-file .env -f deploy/server/docker-compose.server.yml ps

# 日志
docker compose --env-file .env -f deploy/server/docker-compose.server.yml logs -f --tail=200

# 停止但保留数据库
docker compose --env-file .env -f deploy/server/docker-compose.server.yml down

# 严禁随意添加 -v；它会删除 PostgreSQL 数据卷
```
