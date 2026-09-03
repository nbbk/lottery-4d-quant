# Contributing

贡献必须遵守研究边界：不接受未来期号码推荐、投注、赔率、自动下注、资金管理、私彩接单或“必中”宣传功能。

提交前运行：

```bash
cd backend
pytest -q
ruff check app tests

cd ../frontend
npm install
npm run build
```

数据库结构变化必须新增 Alembic 迁移，不得直接修改已发布迁移。
