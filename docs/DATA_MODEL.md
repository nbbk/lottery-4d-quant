# PostgreSQL 数据模型

## `draws`

官方开奖记录主表。

- `game`：`p5` / `qxc`；
- `issue`：期号，字符串；
- `full_result`：完整开奖号，字符串；
- `p1..p4`：从左到右前四位；
- `rule_version`：规则时期；
- `source_url`：实际请求URL；
- `source_hash`：单行原始JSON哈希；
- `source_payload`：官方原始行JSON；
- `verified`：是否经过第二独立官方来源核验；
- `fetched_at`：最近抓取时间。

约束：

- `(game, issue)` 唯一；
- `p1..p4` 必须为 `0–9`；
- `game` 只允许 `p5`、`qxc`。

## `source_snapshots`

按采集页保存来源URL、响应SHA-256、页号、行数和抓取时间，用于数据审计。

## `collector_runs`

持久化采集任务：请求页数、已抓页数、接收/新增/更新行数、状态、错误和时间戳。

## `model_runs`

单期历史回放审计记录：目标期、模型、参数、训练起止期、训练样本数、训练数据哈希和锁定状态。

## `ranking_entries`

历史回放的候选排名。每个 `model_run + mask` 中，排名和候选值分别唯一。

## `backtest_jobs`

滚动回测任务：彩种、模型、参数、最小训练期数、K值、最大评估期数、进度、摘要和状态。

## `backtest_results`

逐目标期、逐市场、逐K的细粒度结果。唯一键：

```text
(job_id, target_issue, mask, k)
```

保存实际候选、实际排名、是否覆盖、随机基准概率和Top-K模型概率质量。

## 索引策略

重点查询均有复合索引：

- `draws(game, draw_date)`；
- `draws(game, issue)`；
- `collector_runs(status, created_at)`；
- `backtest_jobs(status, created_at)`；
- `backtest_results(job_id, mask, k)`；
- `ranking_entries(model_run_id, mask)`。
