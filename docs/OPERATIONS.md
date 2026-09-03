# 运维手册

## 查看状态

```bash
docker compose ps
docker compose logs --tail=200 api worker scheduler
docker compose exec db pg_isready -U lottery -d lottery_quant
```

## 常见故障

### 采集任务失败

先查看：

```bash
docker compose logs --tail=300 worker
```

常见原因：

- 服务器无法访问中国体彩网；
- 官方接口调整；
- WAF或频率限制；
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

任务是持久化的，Worker重启不会删除排队任务。正在运行时异常终止的任务目前需要管理员将状态重置为 `queued`，或者新建任务。

### 回测很慢

`EXACT4` 每个目标期需要对10000个候选评分。先将“最多评估期数”设为100或500验证流程，再扩大到全部历史。

可以启动多个Worker：

```bash
docker compose up -d --scale worker=2
```

每个任务只会被一个Worker抢占；单个任务内部当前不并行。

## 备份

```bash
mkdir -p backups
docker compose exec -T db pg_dump -U lottery -d lottery_quant -Fc \
  > backups/lottery_quant_$(date +%Y%m%d_%H%M%S).dump
```

备份文件包含开奖记录、原始官方行、模型排名和回测结果，需按敏感运营数据保护。

## 更新

```bash
git pull
docker compose build --pull
docker compose up -d
docker image prune -f
```

`migrate` 服务会在新应用容器启动前升级数据库。

## 生产部署

- 在Nginx前使用Caddy、Traefik或云负载均衡启用HTTPS；
- 通过防火墙或身份代理限制管理后台；
- 将密码放入Secret Manager，不要长期保存在明文 `.env`；
- PostgreSQL使用独立磁盘与每日自动备份；
- 配置容器日志轮转；
- 为API、Worker、数据库设置CPU和内存限制；
- 对官方采集设置合理间隔，不进行高频抓取。
