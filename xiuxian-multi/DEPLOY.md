# 多账户控制台部署

以下命令从 `xiuxian-multi/` 执行，Shell 示例使用 Linux。后端使用 Python 3.11 或更新版本，由一个 Web 进程管理全部挂机档案，数据库使用独立 MySQL 5.7 schema。前端用项目锁定的 Node.js 22.17 系列构建，构建产物写入 `webui/`。

## 空库安装

1. 为本项目配置 MySQL 用户，权限限定到计划使用的库，例如 `xiuxian_multi`。当该库尚不存在时，`migrate` 需要创建库的权限。也可由数据库管理员预建空库，此时应用只需要该库内的权限。初始化会建表、索引和身份保护触发器，启用了 MySQL binlog 时触发器创建权限的处理方式见下文「宝塔面板部署问题排查」。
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

## 宝塔面板部署问题排查

以下问题在通过宝塔面板部署时较常出现，按部署顺序排列。

**依赖安装失败或版本约束符号丢失**：宝塔「安装依赖包」的批量安装功能无法正确处理 `>=`、`<` 等版本约束符号，应将该栏留空，改在虚拟环境中手动安装。虚拟环境路径可在面板的「环境管理」中查看（宝塔的历史目录名拼写为 `pyporject_evn`，以面板显示为准）：

```sh
source /www/server/python_project/btppyprojectenv.sh xiuxian-multi
pip install -r requirements.txt
```

**启动命令报 `import: command not found` 一类错误**：宝塔「命令行启动」会把启动命令交给 Shell 执行。启动命令建议直接填 `python run.py`；若只填文件名 `run.py`，则要求入口文件带 `#!/usr/bin/env python3` shebang 且为 LF 换行，否则 Shell 会把 Python 代码当作脚本逐行执行。Windows 编辑过的文件需确认换行符已转换为 LF。

**migrate 报 1419（You do not have the SUPER privilege）**：MySQL 开启 binlog 时，普通账号默认不能创建触发器。由数据库管理员用 root 执行：

```sql
SET GLOBAL log_bin_trust_function_creators = 1;
```

该设置在 MySQL 重启后失效；需要持久生效可写入 `/etc/my.cnf` 的 `[mysqld]` 段。不建议给应用账号授予 SUPER 权限。

**重跑 migrate 报 1050（Table already exists）**：迁移中断后，已执行的建表语句会残留——MySQL 的 DDL 不支持事务回滚，且迁移版本号在脚本末尾才写入，重跑会从第一条语句开始重复执行。库中无业务数据时，最干净的恢复方式是删库重建后重新 migrate：

```sql
DROP DATABASE xiuxian_multi;
CREATE DATABASE xiuxian_multi DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

宝塔创建的库级用户授权不受删库影响，无需重新授权。

**bootstrap 在脚本中执行报 EOFError**：未配置 `BOOTSTRAP_ADMIN_USERNAME` 和 `BOOTSTRAP_ADMIN_PASSWORD` 时，`bootstrap` 会交互式询问输入，非交互环境（脚本、面板任务）会因读到 EOF 失败。需要无人值守初始化时先在 `.env` 配置这两项（临时密码至少 8 位），初始化完成后建议将其从 `.env` 移除。

**登录报「CSRF 校验失败」**：`ENVIRONMENT=production` 下登录及 CSRF cookie 带 `Secure` 属性，浏览器只在 HTTPS 连接中保存这类 cookie。通过纯 HTTP 访问（包括 `http://IP:端口` 直连）时 cookie 无法落盘，登录必然失败。解决方式按优先级：

1. 配置 HTTPS 反向代理后通过 `https://域名` 访问；
2. 无备案域名时，用自签证书走 `https://IP:端口` 访问（浏览器提示证书不受信任，选择继续访问），可在 uvicorn 上直接挂载证书，或用宝塔站点反向代理到 `127.0.0.1:8810` 后在站点上部署证书；
3. 仅临时验证链路时改用 `ENVIRONMENT=development`，验证完成后改回 production。

**端口无法访问**：除宝塔系统防火墙外，阿里云等云主机的安全组需单独放行对应 TCP 端口，两处都要检查。

## 建用户和挂机档案

1. 唯一管理员登录后进入「用户与挂机号」创建 Owner，并填写档案名称、挂机 QQ、对应 LLBot 正向 WebSocket 地址、目标群号，以及端点配置所需的 access token。管理员只能通过首次 `bootstrap` 创建，不能在控制台创建第二个管理员。一个 Owner 绑定一个档案，挂机 QQ 创建后只读。
2. Owner 登录后先改临时密码，随后进入自己的挂机档案，在连接、任务、名单、高级设置和验证码页面填写该档案的配置。
3. 在对应 QQ 的 LLBot 实例启用 OneBot 11 正向 WebSocket，消息格式选「数组」。访问令牌填写在专用字段中。需要接收 QQ 群消息的原生键盘并调用回调按钮时，在同一实例安装并启用 OneBotButtonBridge。 [OneBotButtonBridge 安装说明](../OneBotButtonBridge/README.md)
4. 从总览手动启动档案，核对 Web 记录中 `get_login_info` 校验出的 QQ、目标群和按钮操作回执。完成核验后可由管理员在用户管理中打开自动启动。连接显示实际 QQ 不匹配时，核对 LLBot 登录身份和端点路由。确需换挂机 QQ 时重新建档。

同一个 QQ 从旧版交接时，先关闭旧版的自动启动并停止该 Bot，确认旧版连接及调度已停止。再在多账户控制台建档、填写业务配置并手动启动。回退前先停用新版对应档案的自动启动并停止它，再恢复旧版。两个 Web 站点可并存，同一个挂机 QQ 只交由一个实例运行。

## 验证码 AI

管理员可按需维护系统默认 provider。Owner 在「验证码与 AI」选择系统默认或账号自有来源，并可设置超时、置信度和按钮 action。新档案的 AI 初始关闭，开启前要有可用 provider。Owner 配置自有 provider 不需要管理员维护域名名单，服务地址仍须使用 HTTPS，且不能指向本地或私有网络。若清空系统默认列表，使用该来源的档案会转人工处理。修改 provider 名称或 endpoint 时需重新输入 key。网页读取时仅展示凭据是否已设置。

部署网络还应限制 AI 请求的实际目的地。通过出口策略只放行批准的 HTTPS 服务，并拦截回环、私网和云 metadata 目标。MySQL 和实际使用的 LLBot 端点单独按部署拓扑放行。

## 日志和运行排查

- 每个档案默认写入 `logs/xiuxian-multi/bots/{account_id}.log`，系统日志为 `logs/xiuxian-multi/system/system.log`。管理员在日志页可看全体 Bot 日志、按挂机 QQ 筛选、进入单档案日志及切换到系统日志。Owner 只能读取本档案。
- 管理员在「系统设置」查看磁盘占用、待写入、丢弃和失败计数，调整日志根路径、轮转上限、份数、保留天数和总空间上限。路径及轮转保留规则随 Web 重启生效，轮转归档使用 gzip。Bot 日志文件在所填 Bot 根目录的 `bots/` 子目录中。Owner 的 debug 设置对自身档案热生效。
- 站点返回 502 时，从部署主机检查 `/api/health` 和反向代理目标。登录循环时检查浏览器是否通过 HTTPS 访问生产站点。启动报产品标记或 schema 错误时，核对库名并在停服状态运行 `migrate` 和 `check-db`。出现进程锁冲突时检查是否已有同库 Web 进程。
- 账号离线时检查 WebSocket 地址、令牌、绑定 QQ 和该档案日志。验证码来源不可用时检查 provider 是否启用，并按页面状态转人工处理。日志写入失败或丢弃计数持续上升时检查目录权限、剩余磁盘空间和 MySQL。

## 备份和恢复

在升级前安排维护窗口并停止本项目 Web 服务。将数据库转储与部署配置分开保管。恢复时需要原来的 `APP_SECRET_KEY` 才能解密 Bot token 和 AI key。备份运行账户需具备导出表及触发器的权限，恢复账户需具备创建 schema 对象和恢复触发器的权限。

```sh
mysqldump -h 127.0.0.1 -u backup_user -p --single-transaction --triggers --set-gtid-purged=OFF xiuxian_multi > xiuxian_multi.sql
mysql -h 127.0.0.1 -u restore_user -p xiuxian_multi_restore < xiuxian_multi.sql
```

先创建独立的空恢复库和对应权限，再执行导入。恢复副本把 `DB_NAME` 临时指向恢复库并使用原密钥，运行 `python -m app.cli check-db` 验证产品标记、档案数、schema 和加密字段。核对后再决定切换反向代理后的服务所用数据库。恢复演练时先保持 Web 停止，以免副本的自动启动档案同时接管已有 QQ。备份仅包含数据库，历史磁盘日志可按保留要求另行归档。

真实 LLBot、按钮回执和目标主机的检查项见 [待验证清单](PENDING_VALIDATION.md)。
