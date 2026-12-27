# 小小修仙多账户控制台

`xiuxian-multi` 通过一个 Web 控制台管理多个挂机 QQ，每个档案连接对应的 LLBot OneBot v11 正向 WebSocket。项目独立部署，使用自己的 MySQL 数据库、加密密钥、监听端口、会话 Cookie 和日志。已有 `xiuxian-web` 用户可按部署手册交接挂机 QQ，在新控制台重新填写配置。

## 主要功能

- 管理员通过首次 bootstrap 创建且全系统唯一，可创建和管理多份挂机档案。Owner 首次登录需要修改临时密码，之后只可管理自己绑定的挂机 QQ。
- 各档案独立保存连接、任务、调度、名单、验证码及日志配置。启动时校验 OneBot 实际登录 QQ，启停、重载和故障恢复按档案执行。
- 支持每日任务、晚间查漏、秘境与秘域、双修、坊市监控、药材上架、自动赠送及定时指令。
- 验证码 AI 初始关闭。Owner 可选择管理员提供的默认服务或配置账号自有的 HTTPS 服务。控制台只显示凭据是否已设置。

## 快速开始

1. 准备专用 MySQL 5.7 用户。首次由程序创建数据库时，该用户需要目标库的创建权限。
2. 将 `.env.example` 复制为 `.env`，填写数据库连接并设置独立的 `APP_SECRET_KEY`，至少 32 个字符。
3. 执行 `python -m pip install -r requirements.txt` 安装后端依赖。
4. 依次执行 `python -m app.cli migrate` 和 `python -m app.cli bootstrap`，初始化数据库并创建唯一管理员。已有开发库可使用同一个 `migrate` 应用待执行的 schema 更新并补齐身份保护触发器。使用 `python -m app.cli check-db` 检查数据库结构和加密值。
5. 在 `frontend` 目录执行 `npm ci` 和 `npm run build`，回到子项目根目录运行 `python run.py`。

Web 服务以单进程运行，默认监听端口 8810。挂机日志默认保存到 `logs/xiuxian-multi/bots/{account_id}.log`，系统日志保存到 `logs/xiuxian-multi/system/system.log`。HTTPS 配置、备份恢复及与旧版并存的步骤见 [部署手册](DEPLOY.md)。

每个账号可在「控制日常」和「秘境与秘域」设置各项的北京时间。到点任务串行执行，留空时沿用「日常检查小时」。管理员可在目标群 @对应挂机号 并发送 `/执行日常`，排队补做已启用且未完成的任务。22:00 晚间查漏复核全部完成后会在群内发送「今日任务全部完成」。被传功冷却剩余 12 小时以内时启动倒计时，到期 @师父。

## 验证状态

空库安装、备份恢复、控制台和双账号模拟 OneBot 链路均通过本地验收。真实双账号 LLBot、OneBotButtonBridge 回执与目标部署环境仍待验证。检查步骤和问题记录方式见 [待验证清单](PENDING_VALIDATION.md)。
