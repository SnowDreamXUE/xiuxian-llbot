# 前端 Mock

在 `frontend` 目录运行 `npm run dev:mock`，打开 Vite 输出的本地地址。Mock API 由 Vite 开发服务器直接提供，不需要启动 Python 后端或连接数据库。

创建用户、修改密码或更改档案后，Mock 会在当前开发服务器进程内保留变更。重启服务器会恢复种子数据。

`data.ts` 存放配置 schema 与通用文案，`handlers.ts` 在 Node 开发服务内存中维护多会话、用户、档案配置、操作、日志和 provider，并实现与服务端一致的权限、CSRF 和版本检查。管理员和两个 Owner 可分别使用 `admin`、`owner`、`second-owner` 登录，密码均为 `mockpass123`。另有停用用户 `disabled-owner` 用于拒绝登录验证。所有 OneBot 地址均为合成占位地址，不建立 WebSocket 连接。
