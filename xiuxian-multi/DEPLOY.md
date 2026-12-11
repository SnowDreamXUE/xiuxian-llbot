# 多账户控制台部署

以下命令从 `xiuxian-multi/` 执行，Shell 示例使用 Linux。后端使用 Python 3.11 或更新版本，由一个 Web 进程管理全部挂机档案，数据库使用独立 MySQL 5.7 schema。前端用项目锁定的 Node.js 22.17 系列构建，构建产物写入 `webui/`。

## 空库安装

1. 为本项目配置 MySQL 用户，权限限定到计划使用的库，例如 `xiuxian_multi`。当该库尚不存在时，`migrate` 需要创建库的权限。也可由数据库管理员预建空库，此时应用只需要该库内的权限。初始化会建表、索引和身份保护触发器，启用了 MySQL binlog 时请由数据库管理员按服务器策略处理触发器创建权限。
2. 复制 `.env.example` 为 `.env`，配置 `DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USER` 和 `DB_PASSWORD`。分别为两个项目保管独立的数据库凭据和 `APP_SECRET_KEY`。本项目的密钥至少 32 字符，可用 `openssl rand -hex 32` 生成。
3. 安装依赖，使用同一个命令完成建库和 schema 初始化，再创建第一个管理员。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m app.cli migrate
.venv/bin/python -m app.cli check-db
.venv/bin/python -m app.cli bootstrap
npm --prefix frontend ci
npm --prefix frontend run build
```

`bootstrap` 会交互读取管理员用户名和临时密码。首次登录必须改密。Windows 上将 `.venv/bin/python` 换成 `.venv\Scripts\python.exe`。已存在的开发库可再次运行同一个 `migrate` 来补齐身份保护触发器。命令遇到已有表但没有本项目标记的库会退出，部署前应确认 `DB_NAME` 的归属。

## 启动与 HTTPS

进程管理器的工作目录设为 `xiuxian-multi/`，使用服务账号启动，确保它能写入日志目录。启动命令为 `.venv/bin/python run.py`。默认监听 `127.0.0.1:8810`，需要保持单 worker。可用 `curl -fsS http://127.0.0.1:8810/api/health` 检查进程，然后从浏览器打开 HTTPS 站点登录。

生产环境保留 `ENVIRONMENT=production`，登录及 CSRF cookie 带 `Secure` 属性。将站点所有路径反向代理到 `http://127.0.0.1:8810`，包括 `/api/`、`/assets/` 和 `/accounts/...`。Web 端口和 MySQL 端口仅对部署所需的网络开放。仅本机 HTTP 调试时可临时用 `ENVIRONMENT=development`，并保持回环监听。

| 并存配置 | 旧版 `xiuxian-web` | 多账户 `xiuxian-multi` |
| --- | --- | --- |
| Web 监听 | `127.0.0.1:8800` | `127.0.0.1:8810` |
| 站点示例 | `xiuxian.example.com` | `xiuxian-multi.example.com` |
| 数据库与账户 | 沿用旧配置 | 独立库 `xiuxian_multi` 和专用 MySQL 用户 |
| 加密密钥 | 原环境密钥 | 单独生成的 `APP_SECRET_KEY` |

## 建用户和挂机档案

1. 管理员登录后进入「用户与挂机号」。创建管理员只需填写 Web 用户名与临时密码。创建 Owner 时还须填写档案名称、挂机 QQ、对应 LLBot 正向 WebSocket 地址、目标群号，以及端点配置所需的 access token。一个 Owner 绑定一个档案，挂机 QQ 创建后只读。
2. Owner 登录后先改临时密码，随后进入自己的挂机档案，在连接、任务、名单、高级设置和验证码页面填写该档案的配置。
3. 在对应 QQ 的 LLBot 实例启用 OneBot 11 正向 WebSocket，消息格式选「数组」。访问令牌填写在专用字段中。使用秘域、赠送确认或验证码按钮时，在同一个 LLBot 实例安装并启用仓库的 OneBotButtonBridge。插件说明见 [OneBotButtonBridge](../OneBotButtonBridge/README.md)。
4. 从总览手动启动档案，核对 Web 记录中 `get_login_info` 校验出的 QQ、目标群和按钮操作回执。完成核验后可由管理员在用户管理中打开自动启动。连接显示实际 QQ 不匹配时，核对 LLBot 登录身份和端点路由。确需换挂机 QQ 时重新建档。

同一个 QQ 从旧版交接时，先关闭旧版的自动启动并停止该 Bot，确认旧版连接及调度已停止。再在多账户控制台建档、填写业务配置并手动启动。回退前先停用新版对应档案的自动启动并停止它，再恢复旧版。两个 Web 站点可并存，同一个挂机 QQ 只交由一个实例运行。

## 验证码 AI

管理员在「系统设置」保存允许的 HTTPS 服务域名，再按需维护系统默认 provider。域名名单填写主机名，每行一个。Owner 在「验证码与 AI」选择系统默认或账号自有来源，并可设置超时、置信度和按钮 action。新档案的 AI 初始关闭，开启前要有可用 provider。若清空系统默认列表，使用该来源的档案会转人工处理。修改 provider 名称或 endpoint 时需重新输入 key。网页读取时仅展示凭据是否已设置。

部署网络还应限制 AI 请求的实际目的地。通过出口策略只放行批准的 HTTPS 服务，并拦截回环、私网和云 metadata 目标。MySQL 和实际使用的 LLBot 端点单独按部署拓扑放行。

## 日志和运行排查

- 每个档案默认写入 `logs/xiuxian-multi/bots/{account_id}.log`，系统日志为 `logs/xiuxian-multi/system/system.log`。管理员在日志页可看全体 Bot 日志、按挂机 QQ 筛选、进入单档案日志及切换到系统日志。Owner 只能读取本档案。
- 管理员在「系统设置」查看磁盘占用、待写入、丢弃和失败计数，调整日志根路径、轮转上限、份数、保留天数和总空间上限。路径及轮转保留规则随 Web 重启生效，轮转归档使用 gzip。Bot 日志文件在所填 Bot 根目录的 `bots/` 子目录中。Owner 的 debug 设置对自身档案热生效。
- 站点返回 502 时，从部署主机检查 `/api/health` 和反向代理目标。登录循环时检查浏览器是否通过 HTTPS 访问生产站点。启动报产品标记或 schema 错误时，核对库名并在停服状态运行 `migrate` 和 `check-db`。出现进程锁冲突时检查是否已有同库 Web 进程。
- 账号离线时检查 WebSocket 地址、令牌、绑定 QQ 和该档案日志。验证码来源不可用时检查 provider 是否启用，域名是否已批准，并按页面状态转人工处理。日志写入失败或丢弃计数持续上升时检查目录权限、剩余磁盘空间和 MySQL。

## 备份和恢复

在升级前安排维护窗口并停止本项目 Web 服务。将数据库转储与部署配置分开保管。恢复时需要原来的 `APP_SECRET_KEY` 才能解密 Bot token 和 AI key。备份运行账户需具备导出表及触发器的权限，恢复账户需具备创建 schema 对象和恢复触发器的权限。

```sh
mysqldump -h 127.0.0.1 -u backup_user -p --single-transaction --triggers --set-gtid-purged=OFF xiuxian_multi > xiuxian_multi.sql
mysql -h 127.0.0.1 -u restore_user -p xiuxian_multi_restore < xiuxian_multi.sql
```

先创建独立的空恢复库和对应权限，再执行导入。恢复副本把 `DB_NAME` 临时指向恢复库并使用原密钥，运行 `python -m app.cli check-db` 验证产品标记、档案数、schema 和加密字段。核对后再决定切换反向代理后的服务所用数据库。恢复演练时先保持 Web 停止，以免副本的自动启动档案同时接管已有 QQ。备份仅包含数据库，历史磁盘日志可按保留要求另行归档。

真实 LLBot、按钮回执和目标主机的检查项见 [待验证清单](PENDING_VALIDATION.md)。
