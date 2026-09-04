# 运维手册

## Windows 一键操作

项目根目录提供：

```text
START.bat
UPDATE_AND_START.bat
STOP.bat
LOGS.bat
```

### START.bat

自动检查 Docker、启动 Docker Desktop、生成 `.env`、构建服务、执行迁移、等待健康检查并打开浏览器。

### UPDATE_AND_START.bat

在工作区干净的前提下执行：

```text
git pull --ff-only origin main
docker compose up -d --build --remove-orphans
```

检测到本地未提交修改时会停止，避免覆盖用户文件。

### STOP.bat

执行 `docker compose down`，只停止容器，不删除 PostgreSQL 卷。

### LOGS.bat

显示容器状态并持续输出最近200行日志，按 `Ctrl+C` 退出。

## 本地自动授权

桌面默认配置：

```dotenv
WEB_BIND_ADDRESS=127.0.0.1
LOCAL_AUTO_AUTH=true
```

Web 容器在启动时生成仅容器内部可见的 Nginx 配置片段，为 `/api/` 请求附加 `X-Admin-Key`。启动脚本和容器都会拒绝“自动授权 + 非回环地址”的组合。

服务器部署必须设置：

```dotenv
WEB_BIND_ADDRESS=0.0.0.0
LOCAL_AUTO_AUTH=false
```

修改后需要重新构建 Web 镜像：

```bash
docker compose up -d --build web
```

## 查看状态

```bash
docker compose ps
docker compose logs --tail=200 api worker scheduler
docker compose exec db pg_isready -U lottery -d lottery_quant
```

## 常见故障

### Docker Desktop 没有启动

双击 `START.bat` 会自动尝试启动 Docker Desktop并等待最多5分钟。超时后手工打开 Docker Desktop，确认左下角引擎状态正常，再重新双击。

### 8080端口已被占用

编辑 `.env`：

```dotenv
WEB_PORT=8081
```

然后重新运行 `START.bat`，访问地址会自动变为 `http://localhost:8081`。

### 一键启动超时

执行：

```text
LOGS.bat
```

重点查看 `migrate`、`api` 和 `web`。也可以手工执行：

```bash
docker compose ps
docker compose logs --tail=200 migrate api web
```

### 采集任务失败

```bash
docker compose logs --tail=300 worker
```

常见原因：

- 当前网络无法访问中国体彩网；
- 官方接口调整；
- WAF或访问频率限制；
- DNS/TLS异常；
- 返回字段变化。

降低访问频率：

```dotenv
COLLECTOR_PAGE_DELAY_SECONDS=1.5
COLLECTOR_MAX_RETRIES=6
```

修改后：

```bash
docker compose up -d --build worker api
```

### Worker长时间无进度

```bash
docker compose restart worker
docker compose logs -f worker
```

任务是持久化的，Worker重启不会删除排队任务。

### 回测很慢

`EXACT4` 每个目标期需要对10000个候选评分。先把“最多评估期数”设为100或500验证流程，再扩大。

可以启动多个Worker：

```bash
docker compose up -d --scale worker=2
```

每个任务只会被一个Worker抢占；单个任务内部当前不并行。

## 备份

Linux/macOS：

```bash
mkdir -p backups
docker compose exec -T db pg_dump -U lottery -d lottery_quant -Fc \
  > backups/lottery_quant_$(date +%Y%m%d_%H%M%S).dump
```

Windows PowerShell：

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
docker compose exec -T db pg_dump -U lottery -d lottery_quant -Fc |
  Set-Content -Encoding Byte .\backups\lottery_quant.dump
```

备份文件包含开奖记录、官方原始行、模型排名和回测结果，应按敏感运营数据保护。

## 更新

Windows优先双击：

```text
UPDATE_AND_START.bat
```

手工方式：

```bash
git pull --ff-only origin main
docker compose build --pull
docker compose up -d
docker image prune -f
```

`migrate` 服务会在新应用容器启动前升级数据库。

## 生产部署

- 设置 `LOCAL_AUTO_AUTH=false`；
- 使用 Caddy、Traefik或云负载均衡启用 HTTPS；
- 通过防火墙、VPN或身份代理限制管理后台；
- 将密码放入 Secret Manager，不要长期保存在明文 `.env`；
- PostgreSQL使用独立磁盘和每日自动备份；
- 配置容器日志轮转；
- 为 API、Worker和数据库设置CPU、内存限制；
- 对官方采集设置合理间隔，不进行高频抓取。
