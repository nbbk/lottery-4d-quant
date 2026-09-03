# 架构说明

## 组件

```text
Browser
  │
  ▼
Nginx :80
  ├── /              → Vue SPA
  ├── /api/*         → FastAPI
  ├── /docs          → FastAPI Swagger
  └── /openapi.json  → FastAPI OpenAPI

FastAPI ────────┐
Worker ─────────┼── PostgreSQL 16
Scheduler ──────┘

Worker ─────────── 中国体彩网官方历史接口
```

### API

API只做短事务：读取列表、创建采集任务、创建回测任务、运行单次历史回放。耗时的全量采集与滚动回测交给Worker。

### Worker

采集任务和回测任务都存储在PostgreSQL。Worker使用：

```sql
SELECT ...
FOR UPDATE SKIP LOCKED
LIMIT 1;
```

抢占一个排队任务，再将其状态改为 `running`。这允许将来水平扩展多个Worker，同时避免同一任务被重复执行。

### Scheduler

APScheduler按中国时区每日创建最近若干页的增量同步任务。如果同彩种已有 `queued` 或 `running` 任务，则跳过，避免堆积。

### Migration

Docker Compose中的 `migrate` 一次性服务先运行 `alembic upgrade head`。API、Worker和Scheduler都依赖迁移成功后启动，避免多个容器并发执行迁移。

## 数据流

### 官方数据采集

1. 前端或Scheduler创建 `collector_runs` 记录；
2. Worker抢占任务；
3. 采集器访问官方接口，逐页解析期号、日期和完整开奖号；
4. 按字符串保留前导零；
5. 抽取从左到右 `P1–P4`；
6. 使用 `(game, issue)` 唯一键幂等写入；
7. 保存响应哈希和数据行哈希；
8. 更新任务进度与状态。

### 历史回放

1. 目标期必须已经存在于 `draws`；
2. 按日期和期号升序找到目标位置 `t`；
3. 训练数据严格使用 `[0, t)`；
4. 模型输出 `10×10×10×10` 概率张量；
5. 聚合为HT、T123、T124、T134、T234、EXACT4；
6. 按概率降序和候选索引升序稳定排序；
7. 保存训练范围、参数、数据哈希和Top-72排名；
8. 展示当期实际组合的模型排名。

### 滚动回测

对每个目标位置 `t`：

```text
train = draws[0:t]
target = draws[t]
```

每期生成六个市场的排名，并计算Top-K命中、随机基准、模型概率质量和实际排名。所有期次结束后执行统计汇总与多重检验校正。

## 扩展原则

- 新模型必须实现统一的四位概率分布接口，不能直接输出一组号码。
- 新模型必须保证概率非负、有限且总和为1。
- 新特征只能读取目标期以前的数据。
- 新彩种必须独立建模，不与排列5或7星彩直接混合训练。
- 所有对外新增接口必须通过“无未来预测/无投注路由”测试。
