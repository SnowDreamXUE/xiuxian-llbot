# 前端 Mock

在 `frontend` 目录运行 `npm run dev:mock`，打开 Vite 输出的本地地址。Mock API 由 Vite 开发服务器直接提供，不需要启动 Python 后端或连接数据库。

初始管理员账号为 `admin`，密码为 `mockpass123`。Owner 种子账号为 `owner`，停用账号为 `disabled-owner`，也使用此演示密码。创建或重置用户密码后，Mock 会在当前开发服务器进程内保留变更。重启服务器会恢复种子数据。

`data.ts` 存放配置 schema 与通用文案，`state.ts` 存放页面种子数据和可变内存状态，`handlers.ts` 实现 `/api` 路由、校验、版本冲突和操作状态变化。新增前端接口时，在 `handlers.ts` 中补齐相同响应信封和状态更新。
