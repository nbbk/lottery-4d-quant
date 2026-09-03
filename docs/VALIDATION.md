# 验收记录

验收日期：2026-09-03

## 已在当前构建环境完成

- `python -m compileall -q app alembic tests`：通过。
- `python -m pytest -q`：25项测试全部通过。
- 后端 PEP 517 wheel 构建：通过；wheel 只包含 `app` 包，不误打包 Alembic 目录。
- Alembic PostgreSQL 离线 DDL 生成：通过，共182行事务型迁移SQL。
- FastAPI 应用导入与路由清单检查：通过；没有未来期预测、投注、赔率或结算路由。
- 四种概率模型输出形状、非负性、有限值与总概率归一化测试：通过。
- HT、T123、T124、T134、T234、EXACT4候选映射和自然覆盖率测试：通过。
- 管理密钥关闭默认值、错误密钥和正确密钥测试：通过。
- Docker Compose、GitHub Actions与Dependabot YAML语法解析：通过。
- Shell脚本语法检查：通过。

## 需要在有网络与Docker的环境继续执行

当前构建环境没有 Docker/PostgreSQL 服务，也无法从 npm 下载前端依赖，因此以下项目已写入CI但未在本地实际运行：

- 在真实 PostgreSQL 16 实例上执行 `alembic upgrade head`；
- 构建并启动全部 Docker Compose 服务；
- `npm install`、`vue-tsc -b` 与 Vite生产构建；
- 访问中国体彩网官方接口进行在线全量同步。

推送到 GitHub 后，CI 会自动执行 PostgreSQL迁移、后端测试、关键静态检查和前端严格类型构建。官方接口仍可能因WAF、字段或编号调整而失败；采集器会重试、切换请求头和排列5候选接口，但不会用模拟数据冒充官方数据。
