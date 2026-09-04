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
RECONFIGURE=1 bash deploy/server/install.sh
```

## Quick Tunnel

模式 3 会创建临时的：

```text
https://随机名称.trycloudflare.com
```

它不需要 Cloudflare token，适合测试，但地址可能变化，不适合作为正式入口。

## 更新

从 Windows 再次双击 `DEPLOY_TO_SERVER.bat`，会上传当前版本并重建服务。服务器内是 Git 工作副本时也可以执行：

```bash
cd /opt/lottery-4d-quant
bash deploy/server/update.sh
```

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
