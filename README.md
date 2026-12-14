# 排列5 / 7星彩前四位量化研究平台

下载 [Releases](https://github.com/nbbk/lottery-4d-quant/releases) 中的 Windows 便携包、Linux 容器部署包或 Cloudflare 报告包。安装、配置示例、备份和使用步骤见 [部署与使用指南](docs/DEPLOYMENT.md)。

**[组码排除使用教程](docs/DEPLOYMENT.md#组码排除)** · [下载独立离线版](https://github.com/nbbk/lottery-4d-quant/releases/latest/download/Lottery4D-Exclude.html)。在「下一期概率」计算一次即可按排名排除前 N 组，还能叠加粘贴多份普通或合并名单，去重后逐组复制或合并复制剩余结果。

Linux 一键部署会自动选择 x64 或 ARM64 包，并为支持的发行版安装缺失的依赖：

```bash
curl -fL https://github.com/nbbk/lottery-4d-quant/releases/latest/download/install-linux.sh -o install-linux.sh && sudo bash install-linux.sh
```

一个面向**官方历史开奖数据、随机性研究和滚动样本外回测**的完整 Web 项目。系统统一抽取排列5与7星彩开奖号码从左到右的 `P1–P4`，先生成 `0000–9999` 的四位概率分布，再聚合为头尾、四种三字定位和四位完全定位。

> 本项目不生成未来期投注号码，不包含下注、赔率、收单、输赢结算或自动投注功能。历史回放只接受数据库中已经开奖的期号。

## Windows 一键启动

电脑只需要预先安装一次 **Docker Desktop**。之后不需要手工创建配置、不需要输入 Docker 命令，也不需要再复制 API 密钥。

### 第一次使用

1. 确认 Docker Desktop 已安装。没有运行也没关系，启动器会自动打开它。
2. 双击项目根目录中的：

```text
START.bat
```

启动器会自动完成：

```text
启动 Docker Desktop
生成随机 PostgreSQL 密码
生成随机管理密钥
构建并启动 PostgreSQL、API、Worker、Scheduler、Web
执行数据库迁移
等待健康检查
打开 http://localhost:8080
```

第一次构建需要下载镜像和依赖，通常会比后续启动慢。以后仍然只需双击 `START.bat`。

### 四个快捷文件

| 文件 | 功能 |
|---|---|
| `START.bat` | 一键启动、等待服务正常并打开浏览器 |
| `UPDATE_AND_START.bat` | 从 GitHub 拉取最新代码、重新构建并启动 |
| `STOP.bat` | 停止服务，但保留 PostgreSQL 数据 |
| `LOGS.bat` | 查看实时运行日志，按 `Ctrl+C` 退出 |

本地模式默认仅监听 `127.0.0.1`。Nginx 会在容器内部自动附加管理密钥，因此网页可直接执行数据同步、回测和历史回放，不再需要手工填写 `ADMIN_API_KEY`。

## 已实现

- 中国体彩网历史数据采集任务，带分页、重试、WAF 友好请求头和排列5接口回退。
- PostgreSQL 16、Alembic 初始迁移、唯一约束、校验约束和查询索引。
- PostgreSQL 持久化任务队列，Worker 使用 `FOR UPDATE SKIP LOCKED` 安全抢占。
- 四种基础研究模型，另支持[综合四种模型的下一期概率与滚动回测](docs/DEPLOYMENT.md#综合四种模型滚动回测)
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
- 通用档位为 `Top 1 / 3 / 6 / 9 / 18 / 36 / 72`，三字定位另有 [128、256、512 组](docs/DEPLOYMENT.md#三字定位大档位)，四字完全定位另有 [128、256、512、1024 组](docs/DEPLOYMENT.md#四字定位大档位)。
- 严格滚动样本外回测：预测目标期时只读取该期之前的数据。
- 命中率、随机基准、绝对/相对 Lift、Wilson 95% 区间、单侧二项检验、最大连续未中、平均真实排名。
- Bonferroni 多重检验校正。
- Vue 3 + TypeScript + Element Plus + ECharts 管理后台。
- Docker Compose 编排 API、Worker、Scheduler、PostgreSQL 和 Nginx。
- GitHub Actions 验证后端、PostgreSQL迁移、前端和一键启动容器。

## 启动后的使用顺序

### 1. 同步官方历史数据

进入“数据中心”：

1. 选择“排列5”或“7星彩”；
2. 首次同步选择“全量”，上限可先设为500页；
3. 点击“同步官方数据”；
4. Worker 会在后台执行，页面可查看任务进度。

每页默认100期。采集器会读取官方返回的总页数并提前停止，所以500页只是安全上限。

### 2. 历史回放

进入“历史回放”，选择数据库中已经存在的期号。系统会：

1. 只使用目标期之前的数据训练；
2. 生成六个候选空间的完整概率排名；
3. 保存训练范围、参数、数据哈希和排名；
4. 揭示目标期真实前四位；
5. 计算真实排名与各 Top-K 覆盖情况。

### 3. 滚动回测

要检验综合榜，在「滚动回测」的模型中选「综合四种模型」，或从「下一期概率」的综合计算结果进入。四个模型按默认参数各占 25%，每期只用此前数据。建议先设最小训练 100 期、最多评估 100 期，查看头尾 Top 9 和其他定位的结果。[使用与升级说明](docs/DEPLOYMENT.md#综合四种模型滚动回测)

点击成功任务，在「逐期结果」旁选择「生成图片」。可生成手机分享版、完整数据版或独立命中率版，在浏览器中预览、复制或下载 PNG。命中率按整次回测计算，展示期数可单独调整。[图片模板与使用方法](docs/DEPLOYMENT.md#生成回测图片)

在已完成的任务中打开回测结果，选择定位与 Top-K，点击「逐期结果」右侧的「导出 Excel」。工作簿包含各档命中率汇总、当前筛选的完整逐期明细和各定位的档内排名。[导出示例与升级说明](docs/DEPLOYMENT.md#滚动回测导出)

建议第一次先使用：

```text
模型：位置贝叶斯
最小训练期数：500
最多评估期数：100
K：1 / 3 / 6 / 9 / 18 / 36 / 72（三字另有 128 / 256 / 512，四字另有 128 / 256 / 512 / 1024）
```

确认流程正常后，再把最多评估期数提高到500、1000或全部历史。

## 手工启动方式

Linux、macOS或需要手工控制时：

```bash
# 生成 .env
chmod +x scripts/bootstrap.sh
./scripts/bootstrap.sh

# 启动
docker compose up -d --build
```

Windows PowerShell 也可以手工执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1
docker compose up -d --build
```

访问地址：

```text
管理后台：http://localhost:8080
Swagger：http://localhost:8080/docs
健康检查：http://localhost:8080/api/v1/health
```

## 本地自动授权与服务器部署

默认配置：

```dotenv
WEB_BIND_ADDRESS=127.0.0.1
LOCAL_AUTO_AUTH=true
```

这表示：

- 网页只允许当前电脑访问；
- 管理密钥只存在于 `.env` 和容器环境中；
- Nginx 自动为 `/api/` 请求附加密钥；
- 浏览器无需保存管理密钥。

需要部署到服务器或局域网时，必须改为：

```dotenv
WEB_BIND_ADDRESS=0.0.0.0
LOCAL_AUTO_AUTH=false
```

然后重新构建：

```bash
docker compose up -d --build
```

外部部署模式下，网页右上角会重新显示“API密钥”按钮。还应在 Nginx 前方配置 HTTPS、身份认证和访问控制，不能把自动授权模式直接暴露到公网。

## 随机基准

同覆盖组数下的理论基准：

| Top-K | 头尾 HT | 单一三字定位 | EXACT4 |
|---:|---:|---:|---:|
| 1024 | — | — | 10.24% |
| 512 | — | 51.2% | 5.12% |
| 256 | — | 25.6% | 2.56% |
| 128 | — | 12.8% | 1.28% |
| 72 | 72% | 7.2% | 0.72% |
| 36 | 36% | 3.6% | 0.36% |
| 18 | 18% | 1.8% | 0.18% |
| 9 | 9% | 0.9% | 0.09% |
| 6 | 6% | 0.6% | 0.06% |
| 3 | 3% | 0.3% | 0.03% |
| 1 | 1% | 0.1% | 0.01% |

所以“72组经常覆盖头尾”本身不代表模型有效。系统只有在样本外命中率超过同覆盖量随机基准，并且经多重检验校正后仍显著，才会标记为“需独立复验”。

## 常用命令

```bash
# 启动或重建
docker compose up -d --build

# 查看状态
docker compose ps

# 查看日志
docker compose logs -f --tail=200

# 停止但保留数据库
docker compose down

# 数据库迁移
docker compose run --rm migrate

# 后端测试
docker compose run --rm api pytest -q

# PostgreSQL命令行
docker compose exec db psql -U lottery -d lottery_quant
```

不要随意执行下面的命令，它会删除 PostgreSQL 数据卷：

```bash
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

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12、FastAPI、SQLAlchemy 2、Pydantic |
| 数据分析 | NumPy、SciPy |
| 数据库 | PostgreSQL 16、Alembic |
| 任务 | PostgreSQL持久化队列、Worker、APScheduler |
| 前端 | Vue 3、TypeScript、Vite、Element Plus、ECharts |
| 部署 | Docker Compose、Nginx |

## 项目结构

```text
lottery-4d-quant/
├─ START.bat
├─ UPDATE_AND_START.bat
├─ STOP.bat
├─ LOGS.bat
├─ backend/
├─ frontend/
├─ docs/
├─ scripts/
├─ docker-compose.yml
└─ .github/workflows/ci.yml
```

## 官方数据来源

- 中国体彩网：`https://www.lottery.gov.cn/`
- 历史开奖页面：`https://www.lottery.gov.cn/kj/kjlb.html`
- 官方历史数据接口：`https://webapi.sporttery.cn/`

官方接口可能调整字段、编号、WAF策略或访问频率限制。采集器不会伪造数据；当官方响应无法解析时，任务会明确失败并记录错误。

## 安全与研究边界

- PostgreSQL 不映射宿主机端口，只在 Docker 内部网络可见。
- `.env` 已被 Git 忽略，禁止提交真实密码。
- 本地自动授权只允许绑定 `127.0.0.1`；启动器和容器都会检查这一点。
- 生产环境必须关闭 `LOCAL_AUTO_AUTH`，并配置 HTTPS和身份认证。
- 本项目不是彩票软件，不承诺预测准确率或收益。
- 不应将回测结果用于借款、追损、倍投或私彩经营。

详见：

- [架构说明](docs/ARCHITECTURE.md)
- [数据模型](docs/DATA_MODEL.md)
- [数据源配置教程（多源兜底采集）](docs/DATA_SOURCES.md)
- [回测方法](docs/METHODOLOGY.md)
- [运维手册](docs/OPERATIONS.md)
- [安全策略](SECURITY.md)
- [研究免责声明](DISCLAIMER.md)

## License

MIT，见 [LICENSE](LICENSE)。研究免责声明不因开源许可证而失效。
