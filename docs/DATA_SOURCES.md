# 数据源配置教程（多源兜底采集）

> 适用版本：第 4 项（多源兜底）之后。官方源被 WAF 拦截时，系统自动
> 轮询第三方源拿数；所有源都可配置，换源不用改代码。

## 1. 现在用的源与兜底顺序

| 顺序 | 源 | 拿什么 | 要不要 Key | 备注 |
| --- | --- | --- | --- | --- |
| 0 | `sporttery`（官方） | 体彩官方接口，分页 | 否 | 2026-11-17 起被 WAF 拦（HTTP 567 / 连接被重置），WAF 通了自动恢复 |
| 1 | `17500`（主兜底） | 17500 纯文本全量历史 | 否 | 免费免 Key；P5 约 7780 期、QXC 约 3410 期；开奖后约 2–3 小时才更新 |
| 2 | `500com` | 500.com 历史表格 | 否 | 只作近期数据＋交叉核对；**间歇性被拦**（同一天内 567 与 200 都出现过） |
| 3 | `qxtool` | qxtool JSON | 否 | 最干净的 JSON；它是官方接口中转，与官方算同一上游，只作补充 |
| 4 | `owlcloud` | owlcloud API | **要** | 未实测（无 Key）；站点只有 13 天历史，绝不能当主力 |
| 5 | `juhe` | 聚合数据彩票 API | **要** | 未实测（无 Key）；单期查询、无批量历史，不适合回填 |
| 6 | `liuliu1` | liuliu1 API | **要** | 未实测（无 Key）；彩种映射与价格文档自相矛盾，最后备选 |

规则：官方优先；一个源失败立刻切下一个；每个源最多 2 次尝试
（429 / 5xx / 网络错误才重试，解析错误不重试）；全部失败时
任务优雅失败并记录错误，不会无限轮询。

**独立性分组**（决定 `verified` 能不能置 True，见 §5）：

- `official` 组：`sporttery`、`qxtool`（同一上游，互相不算第二源）；
- `17500`、`500com`、`owlcloud`、`juhe`、`liuliu1` 各自一组。

## 2. 配置项（全部在 `.env`，改完重启 worker / scheduler 生效）

```dotenv
# 一行决定顺序与开关：删名字 = 停用该源，调位置 = 调优先级。
COLLECTOR_SOURCES=sporttery,17500,500com,qxtool,owlcloud,juhe,liuliu1

# 各源地址默认内置，只在源搬家时才需要改。
SOURCE_17500_PL5_URL=https://data.17500.cn/pl5_asc.txt
SOURCE_17500_QXC_URL=https://data.17500.cn/7xc_asc.txt
SOURCE_500COM_BASE_URL=https://datachart.500.com/plw/qxc/history/inc/history.php
SOURCE_QXTOOL_URL=https://www.qxtool.com/tools/frontend/lottery-results/lottery-api.php
SOURCE_OWLCLOUD_BASE_URL=https://caipiao.owlcloud.cn
SOURCE_JUHE_URL=https://apis.juhe.cn/lottery/query
SOURCE_LIULIU1_URL=https://api.liuliu1.com/apis/gateway

# 需要注册拿 Key 的源：Key 只放 .env，绝不进仓库。没填 Key 的源自动
# 跳过、不报错、不算失败（健康接口里显示“未填 Key，已跳过”）。
OWLCLOUD_API_KEY=
JUHE_API_KEY=
LIULIU1_API_KEY=

# 未验证的映射默认值（见 §6）：拿到 Key 后先实测，确认了再改。
SOURCE_OWLCLOUD_PL5_SLUG=pl5
SOURCE_OWLCLOUD_QXC_SLUG=qxc
SOURCE_JUHE_PL5_ID=pl5
SOURCE_JUHE_QXC_ID=qxc
SOURCE_LIULIU1_PL5_ID=17
SOURCE_LIULIU1_QXC_ID=15

# 交叉核对与 verified（见 §5）。
COLLECTOR_VERIFY_CROSSCHECK=true
COLLECTOR_CROSSCHECK_SAMPLE=3
COLLECTOR_CROSSCHECK_MAX_SINGLE_QUERIES=10

# 源健康与退役（见 §4）。
COLLECTOR_SOURCE_MAX_FAILURES=5
COLLECTOR_SOURCE_COOLDOWN_HOURS=24

# 历史补核对：每天同步后把最近 30 天内 verified=False 的期（每彩种
# 最多 200 期）重新拿第二源比对，追认为 True。
COLLECTOR_VERIFY_HISTORY_DAYS=30
COLLECTOR_VERIFY_HISTORY_LIMIT=200
```

完整带注释的清单见仓库根目录 `.env.example`（与本文档交叉引用）。

## 3. 官方源还通不通？先探测

官方接口（本机 2026-11-17 实测：全部 567 或连接被重置）：

```bash
# 七星彩（gameNo=04）
curl -s -o /dev/null -w "%{http_code}\n" \
  "https://webapi.sporttery.cn/gateway/lottery/getHistoryPageListV1.qry?gameNo=04&pageNo=1&pageSize=100&isVerify=1&termLimits=100"
# 排列五（gameNo=350133；注意不是 37）
curl -s -o /dev/null -w "%{http_code}\n" \
  "https://webapi.sporttery.cn/gateway/lottery/getHistoryPageListV1.qry?gameNo=350133&pageNo=1&pageSize=100&isVerify=1&termLimits=100"
```

- 返回 `200`：官方通了，下次同步自动走官方（不用改配置）。
- 返回 `567` / 连接失败：WAF 还在拦，系统会自动走 17500 等源，
  不用人工干预；隔几天再探测一次即可。

免费三源的快速探活：

```bash
curl -s -o /dev/null -w "17500 pl5: %{http_code}\n" \
  -A "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36" \
  https://data.17500.cn/pl5_asc.txt
curl -s -o /dev/null -w "500com: %{http_code}\n" \
  -A "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36" \
  "https://datachart.500.com/plw/history/inc/history.php"
curl -s -o /dev/null -w "qxtool: %{http_code}\n" \
  "https://www.qxtool.com/tools/frontend/lottery-results/lottery-api.php?type=pl5&size=3"
```

注意：17500 不带浏览器 UA 会直接 429（限流），请求时必须带 UA；
它对高频请求限流，接入代码里已做退避重试，不要手工高频刷。

## 4. 健康、冷却与换源

### 看健康

```bash
curl -s http://127.0.0.1:8000/api/v1/collectors/sources
```

每源返回：是否启用、是否需要 Key、有没有配 Key、独立性分组、
连续失败次数、是否在冷却期、最近成功/失败时间与错误、最近耗时。
Key 只返回“有没有配”，永远不返回 Key 本身。

### 冷却降级（自动）

连续失败满 `COLLECTOR_SOURCE_MAX_FAILURES` 次（默认 5 次）自动进
冷却 `COLLECTOR_SOURCE_COOLDOWN_HOURS` 小时（默认 24 小时）：冷却
期内链里跳过它，冷却过了自动再试；成功一次即清零。取页失败与
交叉核对失败都计入。

实测例子：官方源被 WAF 拦，每天同步都记 1 次失败，攒满 5 次后进
冷却——冷却期内每日同步直接跳过官方，不用再等 40 秒重试；24 小时
后自动再试一次，WAF 通了就恢复。

### 源彻底挂了怎么换

只改 `.env` 里的 `COLLECTOR_SOURCES`，把挂掉的源名删掉，重启
worker / scheduler：

```dotenv
# 例如 500.com 长期 567，摘掉它：
COLLECTOR_SOURCES=sporttery,17500,qxtool,owlcloud,juhe,liuliu1
```

```bash
docker compose up -d --build worker scheduler api
```

再加新源 = 1 个解析函数 + 注册表 1 行 + 顺序里加名字（见
`backend/app/services/sources.py` 的 `THIRD_PARTY_ADAPTER_CLASSES`
与 `backend/app/services/collector.py` 的 `SOURCE_REGISTRY`），
主流程不用动。

## 5. `verified` 是什么意思

`draws.verified` 为 True 当且仅当**两个及以上相互独立的源**对
同一期（期号、日期、号码）完全一致。qxtool 与官方算同一上游，
互相不算第二源。

- 写入时：每次采集成功后，拿最新 `COLLECTOR_CROSSCHECK_SAMPLE`
  期（默认 3 期）去第二源比对，一致的置 True。
- 每天同步后：把最近 `COLLECTOR_VERIFY_HISTORY_DAYS` 天内
  `verified=False` 的期（每彩种最多 `COLLECTOR_VERIFY_HISTORY_LIMIT`
  期）重新拿第二源比对，追认为 True；手动跑一次：
  `python -m app.cli verify --game all`（backend 目录下）。
- 单源入库照常存、`verified=False`；不一致不覆盖、不静默取后者，
  只记告警日志（`crosscheck mismatch ... kept ours`），留待人工看。
- 只升级 False→True，永不降级。

实测（2026-11-17 本地全量回填）：P5 7781 期、QXC 3415 期全部
来自 17500；其中最近 30 天的 30 期 P5、13 期 QXC 被第二源核对
一致、`verified=True`；更早的历史期只有 17500 一个源能覆盖
（500.com 只给近期、qxtool 只给最新 50 期），所以保持 False——
这是设计使然，不是故障。想把老期也核对上，需要 owlcloud
（全量导出）或 juhe 的 Key（见 §6）。

## 6. 需要注册拿 Key 的源（待验证清单）

这三个源只接好了开关与解析框架，**没有 Key、没有实测过**。
注册步骤与验证点如下，拿到 Key 后按顺序做，实测结果记到本节。

### owlcloud（`https://caipiao.owlcloud.cn/`）

1. 打开网站注册，免费体验版 ¥0/月、1,000 次/月、30 天。
2. 在后台取 API Key，填 `.env` 的 `OWLCLOUD_API_KEY`（`Authorization: Bearer <key>` 或 `X-API-Key` 均可，代码用 Bearer）。
3. 重启 worker / scheduler，看健康接口里 owlcloud 变为启用。
4. 验证点（未验证，须实测）：
   - 彩种 slug 是不是 `pl5` / `qxc`（代码默认值，未验证）；
   - `/draws/export` 全量导出怎么计费、一次能拉多少期；
   - 返回的期号、日期、号码字段名与解析器是否对得上。
5. 注意：该站只有 13 天历史、个人项目、联系邮箱是占位符，
   **绝不能当主力**，只作全量回填的补充核对源。

### juhe（`https://www.juhe.cn/`，文档 id 300）

1. 注册账号，申请彩票 API 的免费 Key。
2. 填 `.env` 的 `JUHE_API_KEY`（`key` 参数）。
3. 重启，看健康接口变为启用。
4. 验证点（未验证，须实测）：`lottery_id` 在排列五 / 七星彩下
   的取值（代码默认值 `pl5` / `qxc`，未验证）；返回字段名。
5. 注意：juhe 是单期查询、无批量历史，**不适合回填**，只作
   单期核对源（一次核对最多查 `COLLECTOR_CROSSCHECK_MAX_SINGLE_QUERIES` 期）。

### liuliu1（`https://api.liuliu1.com/`，最后备选）

1. 注册，取 `SK-` 开头的 Key，填 `.env` 的 `LIULIU1_API_KEY`。
2. 重启，看健康接口变为启用。
3. 验证点（未验证，须实测）：
   - `caipiaoid` 映射：最新接口文档说 17=排列五 / 15=七星彩，
     历史接口文档说 15=排列五 / 16=七星彩，**两份文档打架**，
     以实测为准（代码默认按“最新”接口：P5=17、QXC=15）；
   - 价格：最新接口 FAQ 写 0.6 积分/次、功能特性写 0.1、
     历史接口 1 积分/次，问清再启用。
4. 注意：平台 2026-09-24 才上线、彩票接口总调用仅 12 次，
   垫底备选；是否启用由你定。

## 7. 每月导出备份

每月跑一次，把 `draws` 全量导出 CSV，和数据库备份放一起——即使
所有第三方源同一天全挂，历史数据也不会丢：

```bash
cd backend
python -m app.cli export-draws --out /path/to/backups/draws_202611.csv
```

实测：2026-11-17 导出 11,196 行（含表头 11,197 行），列为
`game,issue,draw_date,full_result,verified,source_url`。

## 8. 常见问题

**采集成功但 `verified` 全是 False？**
正常：写入时只核对最新 3 期；历史补核对只覆盖最近 30 天。
老期只有一个源能覆盖，核对不上。见 §5。

**健康接口里某源 `consecutive_failures` 一直涨？**
它在连续失败，满 5 次自动进冷却 24 小时，冷却后自动再试。
如果是 17500，检查是不是请求太频被 429 限流（看 `last_error`）；
如果是 500.com，它间歇性 567，等它恢复或从 `COLLECTOR_SOURCES`
里暂时摘掉。

**改了 `.env` 没生效？**
改配置必须重启 worker / scheduler（API 只读健康接口时也读
同一份配置，重启 API 才生效）。`docker compose up -d --build worker scheduler api`。

**`GET /collectors/sources` 里某源 `enabled: false`？**
看 `status_detail`：未填 Key（填 Key 后重启）或正在冷却期
（等冷却过，或把阈值调大——不建议调大，冷却是在保护源不被 hammer）。
