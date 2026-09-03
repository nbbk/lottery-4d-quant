# Security Policy

## Supported version

当前仅维护 `main` 分支最新版本。

## 报告安全问题

请通过仓库的私密安全报告功能提交，不要在公开 Issue 中粘贴数据库密码、`.env`、API密钥或服务器地址。

## 部署基线

- 必须修改默认 PostgreSQL 密码并设置随机 `ADMIN_API_KEY`；密钥留空时写接口会主动关闭。
- 不要把 `.env`、数据库备份或采集原始响应提交到 Git。
- 不要把 PostgreSQL `5432` 暴露到公网。
- 生产环境必须使用 HTTPS，并限制后台访问来源。
- 定期备份 PostgreSQL，定期更新基础镜像和Python/npm依赖。
- 管理密钥只保存在受控设备浏览器；共享电脑使用后清除 localStorage。
