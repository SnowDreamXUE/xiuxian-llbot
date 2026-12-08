# xiaoxiao-llbot

修仙群机器人的 LLBot 迁移项目：把原本服务于 SnowLuma-web 的机器人业务，整体迁移到 LLBot 平台，包含 Web 管理台、OneBot 11 原生按钮桥接插件和事件采集工具。

## 项目由来

机器人早期基于 **SnowLuma-web** 运行：自带 OneBot 对接、Web 管理台和全部挂机业务。迁移到 **LLBot** 后，机器人底层接入、消息收发与插件生态交由 LLBot 承担，本项目只保留两块自研部分：

1. **业务与 Web 层**（xiuxian-web）——原 SnowLuma-web 的机器人业务、任务调度与 Web 控制台，改为通过 LLBot 的 OneBot 11 正向 WebSocket 运行。数据库表结构保持兼容，原库数据可直接复用。
2. **原生按钮桥接**（OneBotButtonBridge）——LLBot 的数组消息格式会丢弃游戏内联键盘，本插件补回 `keyboard` 段并提供 `click_inline_keyboard_button` action，让机器人能识别和点击游戏按钮（秘域选区、备药、赠送确认等）。

迁移期间还配套了 **LogCatch**（事件采集工具），完整保存目标群原始事件，用于对照消息结构、验证按钮字段，之后也可作为排查消息问题的工具。

## 项目结构

| 目录 | 说明 |
| --- | --- |
| [xiuxian-web](xiuxian-web/README.md) | 修仙机器人本体：业务状态机、任务调度与 Web 管理台，通过 LLBot OneBot 11 正向 WebSocket 运行。 |
| [OneBotButtonBridge](OneBotButtonBridge/README.md) | LLBot 插件：补回原生键盘数据，提供按钮点击 action。 |
| [LogCatch](LogCatch/README.md) | 事件采集工具：保存目标群原始事件（含 keyboard 段），供迁移对照与问题排查。 |

## 核心功能

机器人自动化（详见 [xiuxian-web README](xiuxian-web/README.md)）：

- **日常与冷却任务**：状态驱动的每日流程，只补做未完成项；游历、灵田、传功等按冷却时间自动调度；晚间查漏、重启后自动恢复闭关。
- **长任务与推送**：悬赏令、秘境探索的超时结算与重启恢复；坊市监控按收藏物品轮次通知管理员；药材自动上架坊市。
- **验证码处理**：接入 AI 多 provider 交叉识别表情验证码，失败转管理员人工处理。
- **群聊指令**：管理员可在 QQ 群里直接开关监控/双修/传功提醒、触发药材上架，无需打开网页。
- **Web 控制台**：登录/CSRF/审计日志、admin 与 viewer 角色、配置版本化保存（乐观锁）、受控运行操作，敏感配置加密存储、页面脱敏展示。

## 快速开始

1. 部署 LLBot，在 OneBot WebSocket 连接设置中使用**数组**消息格式。
2. 通过 LLBot WebUI「插件 → 本地安装」安装并启用 OneBotButtonBridge。
3. 部署 xiuxian-web（`python run.py`），步骤见 [DEPLOY_BAOTA.md](xiuxian-web/DEPLOY_BAOTA.md)。
4. 从 SnowLuma-web 迁移旧数据时沿用原 `APP_SECRET_KEY`，详见 [部署说明](xiuxian-web/DEPLOY_BAOTA.md)。

## 数据库迁移

新数据库名为 `xiuxian_web`，与 SnowLuma-web 使用兼容的表结构，可备份后直接迁移原有数据；账号、名单、任务配置、加密令牌随库复用。详细步骤见 [xiuxian-web 部署说明](xiuxian-web/DEPLOY_BAOTA.md)。
