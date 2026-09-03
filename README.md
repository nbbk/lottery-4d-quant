# 排列5 / 7星彩前四位量化研究平台

一个面向 **官方历史开奖数据、随机性研究和滚动样本外回测** 的完整 Web 项目。系统统一抽取排列5与7星彩开奖号码从左到右的 `P1–P4`，先生成 `0000–9999` 的四位概率分布，再聚合为头尾、四种三字定位和四位完全定位。

> 本项目不生成未来期投注号码，不包含下注、赔率、收单、输赢结算或自动投注功能。历史回放只接受数据库中已经开奖的期号。

## 已实现

- 中国体彩网历史数据采集任务，带分页、重试、WAF友好请求头和排列5接口回退。
- PostgreSQL 16 数据库、Alembic 初始迁移、唯一约束、校验约束和查询索引。
- 数据采集与回测持久化任务队列，Worker 使用 PostgreSQL `FOR UPDATE SKIP LOCKED` 安全抢占。
- 四种研究模型：
  - `uniform`：均匀随机基准；
  - `bayesian_position`：位置贝叶斯平滑；
  - `decay_position`：指数衰减位置模型；
  - `pairwise_bayesian`：六组两位联合关系的平滑修正。
- 六个候选空间：
  - 头尾 `HT`：`P1XXP4`，100组；
  - 三字 `T123`：`P1P2P3X`，1000组；
  - 三字 `T124`：`P1P2XP4`，1000组；
  - 三字 `T134`：`P1XP3P4`，1000组；
  - 三字 `T234`：`XP2P3P4`，1000组；
  - 四位 `EXACT4`：`P1P2P3P4`，10000组。
- 固定嵌套层级：`Top 1 / 3 / 6 / 9 / 18 / 36 / 72`。
- 严格滚动样本外回测：预测目标期时只读取该期之前的数据。
- 命中率、随机基准、绝对/相对 Lift、Wilson 95% 区间、单侧二项检验、最大连续未中、平均真实排名。
- Bonferroni 多重检验校正，防止在大量模型/层级中“挑中一个看起来有效的结果”。
- Vue 3 + TypeScript + Element Plus + ECharts 管理后台。
- Docker Compose 一键运行 API、Worker、Scheduler、PostgreSQL 和 Nginx。
- GitHub Actions：后端迁移/测试/静态检查、前端构建。

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12、FastAPI、SQLAlchemy 2、Pydantic |
| 数据分析 | NumPy、SciPy |
| 数据库 | PostgreSQL 16、Alembic |
| 任务 | PostgreSQL 持久化队列、独立 Worker、APScheduler |
| 前端 | Vue 3、TypeScript、Vite、Element Plus、ECharts |
| 部署 | Docker Compose、Nginx |

## 快速启动

### 1. 准备环境

安装：

- Docker Desktop 4.x 或 Docker Engine + Compose v2；
- 至少 2GB 可用内存；
- 可访问中国体彩网官方接口的网络。

### 2. 初始化配置

Windows PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1
```

Linux / macOS：

```bash
chmod +x scripts/bootstrap.sh
./scripts/bootstrap.sh
```

脚本会复制 `.env.example` 为 `.env`，并自动生成数据库密码和管理 API 密钥。也可以手工执行：

```bash
cp .env.example .env
```

然后至少修改：

```dotenv
POSTGRES_PASSWORD=一个足够长的随机密码
DATABASE_URL=postgresql+psycopg://lottery:同一个密码@db:5432/lottery_quant
ADMIN_API_KEY=另一个足够长的随机密钥
```

### 3. 启动

```bash
docker compose up -d --build
```

访问：

- 管理后台：`http://localhost:8080`
- Swagger API：`http://localhost:8080/docs`
- 健康检查：`http://localhost:8080/api/v1/health`

第一次进入后台，点击右上角“API密钥”，填入 `.env` 中的 `ADMIN_API_KEY`。

### 4. 同步官方历史数据

进入“数据中心”：

1. 选择“排列5”或“7星彩”；
2. 首次同步选择“全量上限500页”；
3. 点击“同步官方数据”；
4. Worker 在后台执行，任务进度显示在采集任务表中。

每页默认100期；采集器会读取官方返回的总页数并提前停止，因此设置500页只是安全上限，不代表一定请求500页。

命令行方式：

```bash
docker compose exec api python -m app.cli collect --game all --mode full --pages 500
```

### 5. 运行历史回放

进入“历史回放”，选择一个数据库中已存在的期号。系统会：

1. 截断该期及其之后的全部数据；
2. 使用更早的历史训练模型；
3. 生成六个候选空间的完整概率排名；
4. 保存排名、训练范围、参数和数据哈希；
5. 揭示该期真实前四位并计算真实排名与 Top-K 覆盖情况。

历史回放接口明确拒绝不存在于数据库中的未来期号。

### 6. 运行滚动回测

进入“滚动回测”，建议先使用：

```text
模型：位置贝叶斯
最小训练期数：500
最多评估期数：1000
K：1 / 3 / 6 / 9 / 18 / 36 / 72
```

回测任务进入 PostgreSQL 队列，由 Worker 执行。每个目标期 `t` 的训练集严格为 `[0, t)`，不包含目标期或未来数据。

## 随机基准

同覆盖组数下的理论基准为：

| Top-K | 头尾 HT | 单一三字定位 | EXACT4 |
|---:|---:|---:|---:|
| 72 | 72% | 7.2% | 0.72% |
| 36 | 36% | 3.6% | 0.36% |
| 18 | 18% | 1.8% | 0.18% |
| 9 | 9% | 0.9% | 0.09% |
| 6 | 6% | 0.6% | 0.06% |
| 3 | 3% | 0.3% | 0.03% |
| 1 | 1% | 0.1% | 0.01% |

所以“72组经常覆盖头尾”本身不代表模型有效。系统只有在样本外命中率超过相同覆盖量的随机基准，并且经多重检验校正后仍显著，才会标记为“需独立复验”。

## 项目结构

```text
lottery-4d-quant/
├─ backend/
│  ├─ app/
│  │  ├─ api/           # FastAPI 路由与依赖
│  │  ├─ core/          # 配置、枚举、日志
│  │  ├─ db/            # SQLAlchemy 会话
│  │  ├─ models/        # PostgreSQL ORM 模型
│  │  ├─ quant/         # 概率模型、市场聚合、统计指标
│  │  ├─ services/      # 采集、回放、回测业务逻辑
│  │  ├─ worker.py      # 持久化任务 Worker
│  │  └─ scheduler.py   # 每日增量同步调度
│  ├─ alembic/          # 数据库迁移
│  └─ tests/            # 单元测试
├─ frontend/            # Vue 3 管理后台
├─ docs/                # 架构、数据模型、方法与运维文档
├─ scripts/             # 初始化与运维脚本
├─ docker-compose.yml
└─ .github/workflows/ci.yml
```

## 发布到 GitHub

项目附带一键发布脚本，默认创建 `nbbk/lottery-4d-quant` 私有仓库。先在本机完成 GitHub CLI 登录：

```powershell
gh auth login
```

然后在 Windows PowerShell 执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\publish-github.ps1
```

Linux / macOS：

```bash
./scripts/publish-github.sh
```

脚本会初始化 Git、提交全部受控文件、创建私有仓库并推送 `main`；仓库已存在时只推送更新。

## 常用命令

```bash
# 启动/重建
docker compose up -d --build

# 查看所有日志
docker compose logs -f --tail=200

# 只看 Worker
docker compose logs -f worker

# 数据库迁移
docker compose run --rm migrate

# 后端测试
docker compose run --rm api pytest -q

# PostgreSQL 命令行
docker compose exec db psql -U lottery -d lottery_quant

# 停止但保留数据库
docker compose down

# 停止并删除数据库卷（不可恢复）
docker compose down -v
```

## 数据库备份

```bash
docker compose exec -T db pg_dump -U lottery -d lottery_quant -Fc > lottery_quant.dump
```

恢复到空数据库：

```bash
docker compose exec -T db pg_restore -U lottery -d lottery_quant --clean --if-exists < lottery_quant.dump
```

## 官方数据来源

主要数据入口：

- 中国体彩网：`https://www.lottery.gov.cn/`
- 中国体彩网历史开奖页面：`https://www.lottery.gov.cn/kj/kjlb.html`
- 官方历史数据接口域名：`https://webapi.sporttery.cn/`

官方接口可能调整字段、编号、WAF策略或访问频率限制。采集器不会伪造数据；当官方响应无法解析时，任务会明确失败并记录错误。排列5配置了多个候选接口/编号回退，7星彩使用官方历史接口的 `gameNo=04`。

当前版本只写入一个官方主来源，`verified=false` 表示尚未经过第二个独立官方来源逐期核验，不代表数据错误。后续增加第二来源核验器后才会将该字段置为 `true`。

## 安全与研究边界

- PostgreSQL 不映射到宿主机端口，只在 Docker 内部网络可见。
- 写操作由 `X-Admin-Key` 请求头保护；未配置 `ADMIN_API_KEY` 时所有写操作会被关闭；生产环境必须设置随机密钥。
- `.env` 已被 Git 忽略，禁止提交真实密码。
- Nginx 是唯一对外入口；生产环境应在其前方启用 HTTPS。
- 本项目不是彩票软件，不承诺预测准确率或收益。
- 不应将回测结果用于借款、追损、倍投或私彩经营。

详见：

- [架构说明](docs/ARCHITECTURE.md)
- [数据模型](docs/DATA_MODEL.md)
- [回测方法](docs/METHODOLOGY.md)
- [运维手册](docs/OPERATIONS.md)
- [安全策略](SECURITY.md)
- [研究免责声明](DISCLAIMER.md)
- [验收记录](docs/VALIDATION.md)

## 本地验证状态

当前版本已完成：

- Python 编译检查；
- FastAPI 路由导入检查；
- 四种模型归一化检查；
- 25项后端单元测试；
- OpenAPI 中未来预测/投注路由边界检查。

Alembic 已完成 PostgreSQL 离线 DDL 编译；真实 PostgreSQL迁移、Docker镜像和前端构建由 GitHub Actions 在联网环境中继续验证，详见验收记录。

## License

MIT，见 [LICENSE](LICENSE)。研究免责声明不因开源许可证而失效。
