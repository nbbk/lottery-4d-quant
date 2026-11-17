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

**第 4 项起采集是多源兜底**：官方被 WAF 拦时自动切 17500 → 500.com →
qxtool → owlcloud → juhe → liuliu1，单个源失败不等于任务失败。
先看健康接口（`GET /collectors/sources`）确认是哪个源在失败、
是不是在冷却期，再决定要不要从 `COLLECTOR_SOURCES` 里摘掉它。
详见 `docs/DATA_SOURCES.md` §4。只剩一个源可用且它也失败时，
任务才会 FAILED，run-now 可重跑。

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

### Worker 僵尸任务（RUNNING 卡住）与串行饿死

Worker 被 kill -9 或机器重启后，正在跑的任务会卡在 RUNNING。系统有两层
回收，都只看 `started_at` 超时、不靠心跳：

- Worker 每轮 claim 之前顺带回收一次：RUNNING 超过阈值即翻为 FAILED，
  界面上点重跑按钮即可恢复；阈值按任务类型配，默认采集 3600 秒、回测
  14400 秒（`COLLECTOR_STALE_RUNNING_TIMEOUT_SECONDS` /
  `BACKTEST_STALE_RUNNING_TIMEOUT_SECONDS`，.env 可改）。
- 即使 Worker 全停了，在界面上对僵尸任务点一次 run-now 也会先回收再重跑，
  不用等 Worker。

run-now 各状态语义（采集与回测两边一致）：QUEUED 正常执行；FAILED 重新
执行（回测会先删旧结果）；SUCCEEDED 原样返回；RUNNING 原样返回不抢跑，
只有超时僵尸会被回收后重跑。

串行问题：Worker 是单线程，一个采集任务因官方接口拖延（重试可达数分钟、
全量同步可达十几分钟）会饿死后面排队的回测任务。刻意不改成进程内多线程
（线程间 session/信号与优雅停机的复杂度，收益与多起一个容器相同）。
要分流就再起一个 Worker 容器、两个进程各认领一种类型，例如本地加一个
override 文件（服务器版把 `build.context` 改成 `../../backend`、
`env_file` 改成 `../../.env`、compose 文件改成服务器版）：

```yaml
# docker-compose.worker-split.yml
services:
  worker:
    environment:
      WORKER_JOB_TYPES: collector
  worker-backtest:
    build:
      context: ./backend
    restart: unless-stopped
    env_file: .env
    environment:
      DATABASE_URL: ${DATABASE_URL:-postgresql+psycopg://lottery:change-this-password@db:5432/lottery_quant}
      WORKER_JOB_TYPES: backtest
    command: ["/app/entrypoint.sh", "worker"]
    depends_on:
      migrate:
        condition: service_completed_successfully
    networks: [appnet]
```

```bash
docker compose -f docker-compose.yml -f docker-compose.worker-split.yml up -d
```

认领与回收都用 `FOR UPDATE SKIP LOCKED`，两个 Worker 不会抢同一个任务、
不会重复回收同一行。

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

### 采集源健康、历史补核对与 draws 导出

```bash
# 各源健康（顺序、开关、冷却、最近成功/失败时间）
curl -s http://127.0.0.1:8000/api/v1/collectors/sources
# 手动跑一次历史补核对（最近 30 天内 verified=False 的期）
docker compose exec api python -m app.cli verify --game all
# 每月把 draws 全量导出 CSV，和数据库备份放一起
docker compose exec api python -m app.cli export-draws --out /tmp/draws_$(date +%Y%m).csv
```

源挂了只改 `.env` 的 `COLLECTOR_SOURCES` 摘掉它，重启 worker /
scheduler / api。完整教程见 `docs/DATA_SOURCES.md`。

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
