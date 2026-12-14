# 下载、部署与使用

从 [GitHub Releases](https://github.com/nbbk/lottery-4d-quant/releases) 下载同一版本的压缩包和 `SHA256SUMS.txt`。

| 我想做什么 | 下载 | 需要准备 |
| --- | --- | --- |
| 在自己的 Windows 电脑研究历史数据 | `Lottery4D-Windows-x64.zip` | Windows 10/11 x64 和可写的数据目录 |
| 在已有服务器长期开启采集和回测 | `install-linux.sh`，或架构对应的 `Lottery4D-Linux-x64.tar.gz` / `Lottery4D-Linux-arm64.tar.gz` | Linux x64 或 ARM64 |
| 在 Cloudflare 免费展示一份报告 | `Lottery4D-Cloudflare.zip` | 免费 Cloudflare 账户 |

Windows 上运行 `Get-FileHash .\Lottery4D-Windows-x64.zip -Algorithm SHA256`。Linux 上把校验文件放在下载目录，运行 `sha256sum --ignore-missing -c SHA256SUMS.txt`。

## 1. Windows 便携版

1. 完整解压，保留 `START.cmd` 和同目录的 `runtime`。建议解压到 E 盘可写目录，如 `E:\Apps\Lottery4D`。
2. 双击 `START.cmd`。浏览器自动打开研究后台，启动窗口在使用期间保持开启。
3. 数据默认保存在程序目录的 `data`。可以在 PowerShell 指定独立的数据目录。

双击 `DEMO.cmd` 可使用离线合成数据先体验回放和回测。示例库保存在 `data/demo`，正式版启动后使用独立的真实数据库。

```powershell
.\START.cmd --data-dir 'E:\CodexProjectData\lottery-4d-quant\personal'
```

启动器选择可用的本机端口。只有启动器打开的浏览器地址会建立写入会话。关闭程序前，在控制台按 Ctrl+C。重启后，被中断的任务会显示为失败，可在页面重试。

升级时先关闭旧程序，然后解压新版到另一目录，并让新版继续使用原 `--data-dir`。默认数据目录用户可把整个 `data` 目录复制到新版目录。安装升级前先备份。

```powershell
.\START.cmd --backup --data-dir 'E:\CodexProjectData\lottery-4d-quant\personal'
```

备份位于数据目录的 `backups`。恢复时先退出程序，创建一个空目录，将选定备份复制为该目录的 `research.sqlite3`，再用 `--data-dir` 指向该目录运行。回滚时使用旧程序和升级前的备份目录。

## 2. Linux 容器版

在 64 位 Linux 上执行以下命令。脚本按 CPU 架构下载 x64 或 ARM64 包，校验 SHA-256，并根据发行版安装缺失的 Docker Engine、Compose 和 OpenSSL。需要管理员权限和网络。

```bash
curl -fL https://github.com/nbbk/lottery-4d-quant/releases/latest/download/install-linux.sh -o install-linux.sh && sudo bash install-linux.sh
```

默认部署到当前目录下的 `lottery4d`。可以用 `sudo bash install-linux.sh /opt/lottery4d` 指定一个尚未创建的目录。仓库与本地源码都可以直接运行同一份 [install-linux.sh](../deploy/release/install-linux.sh)。已有部署请按升级步骤操作。

手动下载部署包时，仍然可以由包内脚本自动检查和安装依赖。

```bash
mkdir lottery4d
tar -xzf Lottery4D-Linux-x64.tar.gz -C lottery4d
cd lottery4d
sudo bash install.sh
```

安装脚本加载包内镜像、生成随机凭据、迁移数据库并等待健康检查。默认端口只绑定服务器本机。在自己电脑通过 SSH 访问远端服务器示例如下，将地址和登录用户换成实际值。

Ubuntu、Debian 和 64 位 Raspberry Pi OS 使用 APT。Fedora、RHEL、CentOS Stream、Rocky Linux、AlmaLinux 和 Oracle Linux 使用 DNF。请使用 Docker 软件源仍提供软件包的发行版版本。其他 Linux 发行版可先按 [Docker 官方安装文档](https://docs.docker.com/engine/install/) 安装依赖，再运行安装脚本。脚本保留已有 Docker 安装，出现包冲突时会提示处理方法。

ARM 设备需要运行 64 位操作系统。如果 `uname -m` 返回 `armv7l`，请更换 64 位系统再部署。可运行 `bash install-linux.sh --print-asset` 查看当前机器会下载的文件。

```bash
ssh -N -L 8080:127.0.0.1:8080 admin@server.example.com
```

浏览器访问 [http://localhost:8080](http://localhost:8080)。需要同步或计算时，从服务器的 `.env` 读取 `ADMIN_API_KEY`，填到网页右上角。密钥等同于管理权限，关闭标签页后需要重新输入。

用 `sudo LOTTERY_SETUP_ADMIN=1 bash install.sh` 可在安装结束时设置自定义用户名和密码。也可以安装后运行 `sudo bash maintain.sh account`，或在网页「管理设置」用原有 API 密钥创建账号。配置账号后，页面改用独立登录页，右上角提供退出按钮。修改账号或密码会注销旧会话。

管理设置可以修改来源顺序、请求超时、尝试次数、定时同步、接口路径和第三方来源密钥。后台只显示密钥是否已配置。已有任务继续使用开始时的配置，新任务使用更新后的设置。

在有 systemd 的 Linux 服务器上，可在设置登录账号后执行 `sudo bash maintain.sh enable-host-admin` 开启域名和更新功能。它只允许两类操作，绑定域名 HTTPS，以及将安装包更新到本仓库最新正式版。更新会先验证 SHA-256 并备份数据库，当前运行的版本与配置目录会保留供回滚。

绑定域名前，DNS 的 A 记录应指向服务器，并允许公网访问 TCP 443。由本项目维护的 IP HTTPS 代理可继续在后台追加域名。已有第三方反向代理占用 443 时，在该代理里追加域名，反代到服务器的 `127.0.0.1:8080`。操作详情可用 `journalctl -u lottery4d-host.service` 查看。

自定义端口和调度，复制 `settings.example` 为 `settings.env`，例如：

```dotenv
WEB_PORT=9080
COLLECTOR_SOURCES=sporttery,17500,500com,qxtool
SCHEDULER_HOUR=10
SCHEDULER_MINUTE=0
LOG_MAX_SIZE=10m
LOG_MAX_FILES=3
```

调度使用北京时间。需要长期公网访问时，配置 Cloudflare Tunnel 和 Access 登录策略，源站填 `http://127.0.0.1:9080`（端口以你的配置为准）。隧道进程需运行在 Docker 宿主机。先完成身份策略再分享地址。使用已有域名和服务器，避免额外开通付费服务。[Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/) · [Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/access-controls/)

### 备份、升级与回滚

```bash
sudo bash maintain.sh status
sudo bash maintain.sh backup
sudo bash maintain.sh logs
sudo bash maintain.sh disk
sudo bash maintain.sh check-disk
```

### 磁盘和日志

所有容器默认使用 Docker `local` 日志驱动。每个容器轮转保留三个约 10 MiB 的文件，旧日志会压缩。可在 `settings.env` 修改 `LOG_MAX_SIZE` 和 `LOG_MAX_FILES`，然后再次运行安装脚本，让 Compose 按新配置重建容器。

`disk` 显示部署目录、Docker 存储、数据库和备份用量。`check-disk` 默认以 1 GiB 可用空间为阈值，可用 `sudo LOTTERY_MIN_RUNTIME_FREE_MIB=2048 bash maintain.sh check-disk` 改成 2 GiB，低于阈值会返回失败，可接入已有的监控。镜像导入前默认要求 Docker 数据目录至少有 3 GiB 可用空间。备份前按数据库当前大小加 256 MiB 预检，并在失败时清理本次临时文件。

日志轮转只限制容器输出。PostgreSQL 数据卷、手工备份、下载包和旧镜像仍会占用空间。定期查看用量，把需要长期保留的备份转移到独立磁盘。脚本保留已有数据。

### 升级步骤

升级前保留旧目录、镜像包和备份。先执行 `bash maintain.sh stop` 停止服务，再把新版解压到另一目录。复制旧目录的 `.env`、可选的 `settings.env` 及 `.installed-version` 到新版目录，执行 `bash install.sh --after-backup`。同一个 Docker 实例使用名为 `lottery4d_postgres_data` 的数据卷，所有版本共用它。

备份恢复先验证到独立数据库。以下从当前部署目录运行，选择实际生成的备份文件。

```bash
export LOTTERY_VERSION="$(cat .installed-version)"
docker compose exec -T db createdb -U lottery lottery_restore_check
docker compose exec -T db pg_restore -U lottery --exit-on-error \
  -d lottery_restore_check < backups/实际备份文件.dump
docker compose exec -T db psql -U lottery -d lottery_restore_check \
  -c 'select version_num from alembic_version; select count(*) from draws;'
```

需要回滚且新版迁移已执行时，先对当前库另做备份，再停机，从升级前备份恢复。恢复先用于独立的 Docker 实例或新数据卷，由管理员验证后再切换。

## 3. Cloudflare 报告展示

1. 打开 [Cloudflare 控制台](https://dash.cloudflare.com/) 的 **Workers & Pages**。
2. 选择创建 Pages 项目并直接上传 `Lottery4D-Cloudflare.zip`。该包默认展示明确标识的合成示例。
3. 部署后打开控制台分配的 `*.pages.dev` 地址。需要更新时，向同一项目上传新的压缩包。这里提供只读报告与浏览器本地组码排除，在线查询、采集和回测使用上面的服务器部署方式。

[Cloudflare Pages 直接上传](https://developers.cloudflare.com/pages/get-started/direct-upload/) · [Pages 限额](https://developers.cloudflare.com/pages/platform/limits/)

自行发布某次回测的汇总时，可在回测详情里导出 JSON。在仓库根目录运行下方命令，再将 `report-dist` 的内容压成 ZIP 上传。

```bash
python deploy/cloudflare/build.py --output report-dist --summary summary.json \
  --data-date 2026-12-09 --version v0.2.0
```

## 4. 常用研究流程

1. **数据中心**。先同步所选彩种的历史数据。增量用于日常更新，全量用于首次建库。查看最近任务状态和失败原因。[中国体彩网](https://www.lottery.gov.cn/) · [数据源和备用接口](https://github.com/nbbk/lottery-4d-quant/blob/main/docs/DATA_SOURCES.md)
2. **历史回放**。选择已有开奖的期号，查看训练区间、真实排名和 Top-K 覆盖。
3. **滚动回测**。先选 500 期作为最小训练期数，运行 100 个目标期。比较实际覆盖、同覆盖量随机基准、样本量和多重检验结果。出现候选信号时，用独立样本复验。[回测方法](https://github.com/nbbk/lottery-4d-quant/blob/main/docs/METHODOLOGY.md)
4. **查看任务**。采集和回测在后台执行。页面可关闭，程序窗口或服务器保持运行。失败任务可重试。
5. **下一期概率**。先选择彩种、定位方式和组数，查看该档的模型建议，再选择模型并计算。建议按默认参数逐期回测最近最多 500 期，以实际命中率排序，并显示统计日期；至少需要 200 期历史数据。头尾、四种三字定位和四位定位均可切换 Top 1、3、6、9、18、36、72。三字定位还支持 [128、256、512 组](#三字定位大档位)，四字完全定位还支持 [128、256、512、1024 组](#四字定位大档位)。点「复制当前组码」可只复制当前档位，按排名一行一组，保留前导零和 X。也可以一次性导出所有档位，或下载 `0000–9999` 全部组合的概率 CSV。

逐期回测明细默认先显示最新目标期。先选候选空间和 Top-K，再看历史覆盖率、同覆盖量随机基准、95% 区间和多重检验结果。实际排名小于或等于 K 表示覆盖。概率估计以已开奖数据和所选模型为条件，出现历史显著结果时仍应使用独立样本复验。

数据中心可导出当前彩种的全部记录，也可导入 UTF-8 CSV。期号应保留前导零，号码用空格分隔，导入上限 2 MiB。重复彩种与期号会跳过，导入记录以未核验状态保存。下面是格式示例，实际使用请换成已核实的历史记录。

```csv
game,issue,draw_date,full_result
p5,26306,2026-11-16,0 3 2 4 3
qxc,26131,2026-11-15,4 5 6 1 9 7 3
```

### 滚动回测导出

从 [v0.2.14](https://github.com/nbbk/lottery-4d-quant/releases/tag/v0.2.14) 起，Windows 便携版和 Linux 容器版已包含 Excel 导出依赖。按本教程对应方式升级前后端即可，已有完整的成功任务可直接导出。源码部署请在后端虚拟环境中进入 `backend` 运行 `python -m pip install .`，重新构建前端并重启服务。纯静态页面没有回测数据库，无法导出服务器任务。

1. 打开「滚动回测」，点击已成功的任务，进入「回测审计结果」。
2. 在上方选汇总定位，在「逐期结果」下方选明细定位和 Top-K。两个定位可以不同。例如两处都选 HT，档位选 Top 72。
3. 点击「逐期结果」右侧的「导出 Excel」，用 Excel 或 WPS 打开下载的 `.xlsx` 文件。即使页面只显示 50 条，也会导出该任务在所选定位与档位的全部期次。原有「导出汇总 JSON」仍可使用。

**回测结果** 工作表上方按任务实际档位列出汇总，标准档位为 1、3、6、9、18、36、72，三字定位另有 128、256、512 组，四字定位另有 128、256、512、1024 组。下方按日期从新到旧列出逐期结果，可筛选「命中」或「未中」。例如 HT Top 72 中，实际排名 7 算命中，78 算未中。期号和组合按文本保留前导零及大写 X。

**命中率排名** 工作表在同一任务、同一档位内比较六种定位，同率并列。可筛选 Top-K 为 9 查看该档排名。头尾、三字和四字的组合总数不同，请同时比较随机基准和相对 Lift。历史命中率不能直接当作下一期概率。

### 生成回测图片

**使用步骤**

1. 在「滚动回测」点击已成功的任务。打开「逐期结果」，选择定位和 Top-K，再点击「导出 Excel」旁的「生成图片」。旧的成功任务可以直接使用，无需重新计算。
2. 选择下表中的模板。弹窗默认带入逐期结果的定位与组数，修改弹窗不会改变原回测。可选择 HT、T123、T124、T134、T234 或 EXACT4。档位跟随任务，头尾 7 档，三字定位各 10 档，四字定位 11 档。
3. 前两种模板可展示最近 5、10、20、30、50、100 期，或自定义 1 到本次评估期数之间的整数。只显示不超过任务总期数的选项。超过 100 期时，每页最多 100 条，用「上一页」「下一页」分别复制或下载当前页。无需在原表中加载更多。
4. 点击「放大查看」检查细节，点击「复制图片」粘贴到聊天窗口，或点击「下载 PNG」保存。使用 HTTPS 或本机地址打开，浏览器才可能允许复制图片。若浏览器不支持或拒绝授权，请下载 PNG，在手机上也可以尝试长按预览图保存。

| 模板 | 图片内容 |
| --- | --- |
| 手机分享版 | 纵向展示命中率、随机基准、与基准的差距及四列明细。首张图的方格展示最近最多 100 期，每格一期，亮色为命中，按从左到右、从上到下由旧到新排列。其余页显示该页方格。 |
| 完整数据版 | 上方对比各档命中率与基准，深色标记所选档位。下方按最新期优先展示全部八列，可核对实际排名和选中概率质量。 |
| 独立命中率版 | 单独汇总所选定位的全部档位，显示命中期数、命中率、基准和绝对提升。浅绿底标记正提升最大的所有并列档位。 |

**读图示例**　若整次头尾 Top 72 回测在 100 期中命中 77 期，标题显示 77%。选最近 10 期时，若这 10 期命中 8 期，明细显示「命中 8 期」。展示期数只控制明细。要比较不同统计窗口，请分别创建对应评估期数的回测。绿色对勾表示命中，红色叉号表示未中，蓝底为实际组合，紫色数字为实际排名。历史命中率不代表下一期概率。

**部署与更新**　[从 v0.2.15 起](https://github.com/nbbk/lottery-4d-quant/releases/tag/v0.2.15)，Linux 完整版按本文的升级步骤更新后刷新网页，Windows 便携版按第 1 节启动新版。源码部署在 `frontend` 下执行 `npm ci` 与 `npm run build`，部署新构建的 `dist`。图片由浏览器生成，无需额外服务器依赖、端口或密钥。纯静态 Cloudflare 页面不包含滚动回测。若看不到按钮，确认任务已成功，再强制刷新或清理页面缓存。

### 综合四种模型

「合并复制」把仅有一个位置不同的候选写在同一行。例如 `8XX2`、`8XX5` 会写成 `8XX25`。占位符统一使用大写 `X`。三字和四字定位用方括号标出可选数字，如 `12[35]X`。每行独立展开即可还原当前候选。「复制当前组码」按排名一行输出一组。

在「下一期概率」选择「综合四种模型」，点「计算概率」。程序使用四个模型的默认参数分别计算 10,000 个四位组合，每个模型权重为 25%，再按综合概率生成各定位的候选榜。可以切换到任一单模型的榜单，逐行比较同一码的四个估计及其平均值，也可以复制当前档位。

「历史实测命中率」按各模型当时选出的组码独立核分，显示完整的 5、10、50、100、500 和 1,000 期窗口。前 100 期用于起始训练。候选表中的单码概率是对下一期的估计，实测表中的百分比是历史整组的覆盖率。

### 综合四种模型滚动回测

1. 进入「滚动回测」，选择排列5或 7星彩，再选「综合四种模型」。也可以在「下一期概率」计算综合榜后，点击「用本彩种和综合四种模型做滚动回测」。链接会带入彩种和综合模型，由你点击「开始回测」后创建任务。
2. 建议最小训练期数填 100，最多评估期数填 100。完整评估最近 100 期至少需要 200 期数据。最小训练期数决定最早可以评估哪期，每个目标期仍使用此前全部历史。若要对比两处的历史命中率，请核对截止期、实际评估期数、定位和 Top-K。
3. 四个基础模型各用默认参数生成 10,000 个四位组合的概率，对同一组合按 25% 等权求平均，再汇总到对应定位并排序。综合模式不读取单模型任务自定义的窗口和权重，也不对单模型排名求平均。界面会隐藏单模型参数。
4. 点开成功任务，选择 HT、T123、T124、T134、T234 或 EXACT4，查看该定位各档汇总与逐期结果。可[导出 Excel](#滚动回测导出)、JSON 或[生成图片](#生成回测图片)。在「下一期概率」重新计算同一彩种的综合模型，可看到最近一次成功综合回测的日期和实测结果，优先展示 Top 9。历史命中率不代表未来表现。

**升级**　[从 v0.2.16 起](https://github.com/nbbk/lottery-4d-quant/releases/tag/v0.2.16)，Windows 便携版和 Linux 完整版会自动升级回测任务表，保留历史任务和明细。按本文对应平台的步骤更新完整程序。源码部署请先备份数据库，暂停旧的回测进程，在新版后端环境的 `backend` 目录运行 `alembic upgrade head`，更新 API、回测进程及前端。需要回退到旧版时请使用升级前的数据库备份。

**接口示例**　登录后向 `POST /api/v1/backtests` 提交以下数据。综合模型的 `parameters` 需为空，训练期数不得低于 100。

```json
{"game":"p5","model_name":"ensemble","parameters":{},"min_train_size":100,"max_targets":100,"k_values":[1,3,6,9,18,36,72,128,256,512,1024]}
```

### 三字定位大档位

[从 v0.2.19 起](https://github.com/nbbk/lottery-4d-quant/releases/tag/v0.2.19)，排列5和 7星彩均支持以下四种三字定位。以开奖前四位 0123 为例，T123 为 `012X`，T124 为 `01X3`，T134 为 `0X23`，T234 为 `X123`。每种定位独立排名，各有 1000 个候选组合。

| 新增档位 | 单一三字定位随机基准 |
| ---: | ---: |
| 128 | 12.8% |
| 256 | 25.6% |
| 512 | 51.2% |

1. 在「下一期概率」中选择彩种、单模型或综合四种模型，选一个三字定位和 Top 512。榜单每页最多 100 组，逐组复制和合并复制均包含所选全部 512 组。点「按排名排除」带入前 512 组，排除前 256 组后保留第 257 至 512 名。
2. 在「滚动回测」新建任务。点开成功任务，在汇总和逐期结果两处分别选择三字定位，在逐期结果选择 Top 128、256 或 512。实际排名 ≤ 所选组数算命中。模型建议、综合榜历史命中率、单期回放、图片与表格导出均支持这三档。
3. 对比时请选相同定位、档位和评估区间。Top 512 的随机基准为 51.2%，历史命中率超过一半并不等于超过基准。旧任务保留原始档位，请新建任务计算新增档位。
4. Windows 和 Linux 完整版按本文对应平台步骤升级，刷新页面即可，无需新增配置。离线排除页和 Cloudflare 静态版请下载[最新发布文件](https://github.com/nbbk/lottery-4d-quant/releases/latest)更新。静态版只支持手动排除，在线回测需完整版。

### 四字定位大档位

[从 v0.2.18 起](https://github.com/nbbk/lottery-4d-quant/releases/tag/v0.2.18)，排列5和 7星彩的四字完全定位（EXACT4）均按前四位计算。原有七档不变，增加四个嵌套档位。随机基准按档位组数除以 10,000 计算。

| 组数 | 随机基准 |
| ---: | ---: |
| 128 | 1.28% |
| 256 | 2.56% |
| 512 | 5.12% |
| 1024 | 10.24% |

- **下一期概率**。选择「四字完全定位」，切换组数即可对比同一榜单。单模型、综合榜及其四个分榜均可查看。每页最多显示 100 组，普通复制和合并复制包含所选档位的全部组码。点「按排名排除」可从 1024 组中去掉前 512 组，保留第 513 至 1024 名。
- **滚动回测**。新建任务后，在上方汇总和下方逐期结果分别选 EXACT4，在下方选 Top 128、256、512 或 1024。命中率按实际排名不超过档位的期数计算。切换至头尾或三字时，不适用的大档位会自动切回 Top 9。旧任务仍显示原档位，需新建任务计算扩展档位。
- **历史命中率和导出**。模型建议、综合榜各观察窗口实测、单期回放、Excel、PNG、JSON 及候选榜 CSV 均使用对应定位的档位。v0.2.19 起完整新回测有 58 项统计（头尾 7 项、四种三字定位各 10 项、四字定位 11 项），显著性随实际检验数校正。大档位覆盖更多组合，比较时请使用同档随机基准。
- **升级**。Windows 和 Linux 完整版按前文更新即可。若从 v0.2.15 或更早版本升级，可以直接安装最新版本，程序自动执行综合模型所需的数据库迁移。Cloudflare 静态版与离线排除页支持四字组码批量排除，回测仍需要完整版。

### 组码排除

1. **按排名排除**。在「下一期概率」计算一次，点「按排名排除」。四字定位带入前 1024 组，三字定位带入前 512 组，头尾带入前 72 组。以头尾为例，点 18 可保留第 19 至 72 名，共 54 组。可切换 1、3、6、9、18、36、72 或填写自定义整数，无须重新计算。「不排除」只取消排名条件。
2. **多份名单排除**。可直接进入「组码排除」。同一标签页连续复制相同彩种、数据截止期和定位的两份候选后，会自动用较大的名单减去较小的名单。也可手动粘贴原组码，点「添加排除名单」逐份粘贴，支持普通、合并两种格式。按排名排除时请用逐组原码，合并码展开后可能改变顺序。
3. **查看结果**。不同条件重复排除的码只扣一次。若 72 组中只有 15 组与排除名单重合，剩余 57 组。点击「逐组复制」或「合并复制剩余组码」，浏览器限制剪贴板时直接复制选中的文字。输入仅在当前页面处理，刷新或退出后需重新带入。
4. **离线使用**。下载 [独立排除页](https://github.com/nbbk/lottery-4d-quant/releases/latest/download/Lottery4D-Exclude.html)，用浏览器打开并粘贴名单即可。Cloudflare 静态版地址为自己站点下的 `/exclude.html`，服务器和 Windows 完整版使用 `/exclude`。

**合并码示例**。原组码和排除名单都能粘贴以下内容。每行末尾可带反斜杠，也可以直接换行。

```text
0123456789XX4
2XX0125678
9XX0125678
1XX02678
045XX6
5XX05
03XX7
```

这七行展开后为 36 组。作为原组码时，排除 `0123456789XX4` 后剩 26 组。作为排除名单时，若原有 72 组且全部包含这 36 组，则剩 36 组。输出保留前导零和大写 X，每行末尾不加反斜杠。若两栏定位不同，请先核对 X 所在的位置。

**部署与更新**。本功能不需配置数据库或新端口。Linux 完整版升级到 [v0.2.13 或更新版本](https://github.com/nbbk/lottery-4d-quant/releases/latest) 后刷新网页。Windows 便携版关闭旧程序并解压新版，按第 1 节启动。Cloudflare 重新上传新版 [静态包](https://github.com/nbbk/lottery-4d-quant/releases/latest/download/Lottery4D-Cloudflare.zip)，从首页点「打开组码排除」。静态版和独立离线版都使用手动输入，完整榜单一键带入需要 Windows 或 Linux 完整版。

## 5. 维护者发布

日常提交或 PR 运行 [CI](https://github.com/nbbk/lottery-4d-quant/actions/workflows/ci.yml)。正式发版在通过 CI 的提交创建 `vX.Y.Z` 标签并推送。 [发布工作流](https://github.com/nbbk/lottery-4d-quant/actions/workflows/release.yml) 使用标准 GitHub Runner，构建 Windows、Linux x64、Linux ARM64、Cloudflare 和独立排除页并执行启动检查。全部成功后自动建立 Release。手动运行同一工作流可以预验，产物保留一天。

如果曾经单独创建同名 Release，先检查旧版本和已有资产。升级版本号后重新发布可以保留原有下载。 [GitHub Actions 费用说明](https://docs.github.com/en/actions/concepts/billing-and-usage)

## 6. 排错

| 表现 | 检查方式 |
| --- | --- |
| Windows 提示数据目录正在被使用 | 关闭上一次启动的控制台，或通过 `--data-dir` 选择另一个目录 |
| 浏览器提示缺少管理密钥 | Windows 从启动脚本重新打开会话。服务器从本机 `.env` 读取密钥并填入当前标签页 |
| 采集失败 | 在数据中心查看任务错误。可先导入已校验的历史 CSV，再排查数据源配置和网络 |
| 服务器未就绪 | 运行 `bash maintain.sh status`，首次安装尚未成功时可在部署目录设置 `LOTTERY_VERSION="$(cat VERSION)"` 后运行 `docker compose ps -a` 和 `docker compose logs` |
| Cloudflare 站点只有报告和排除工具 | 使用服务器版运行完整平台，需要公网入口时按第 2 节设置 Tunnel 和 Access |
