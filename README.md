# 小小修仙挂机机器人（LLBot 版）

QQ 群聊游戏「小小修仙」的自动挂机机器人项目。

本项目由 [SnowLuma 系挂机项目](https://github.com/SnowDreamXUE/xiaoxiaoxiuxian_guaji)迁移到 **LLBot** 平台而来：机器人底层接入、消息收发与插件生态交由 LLBot 承担，本项目只保留自研的业务与工具部分。主维护版本为 **xiuxian-web**，由该仓库的子项目 **SnowLuma-web** 迁移而来，机器人业务代码与 SnowLuma-web 保持一致，数据库表结构兼容、原库数据可直接复用；此后脱离 SnowLuma-web 独立维护演进。

## 版本说明

| 版本 | 适用环境 | 连接方式 | 说明 |
|---|---|---|---|
| [xiuxian-web](xiuxian-web/README.md) | 宝塔面板 / 云服务器 / 本地 | LLBot OneBot v11 正向 WebSocket | **推荐**，主维护版本。业务代码由 SnowLuma-web 迁移而来、此后独立维护，网页控制台 + MySQL 配置管理 |
| [xiuxian-enhanced](xiuxian-enhanced/README.md) | 单用户独立部署 | LLBot OneBot v11 正向 WebSocket | 独立增强项目，联动辅助机器人进行悬赏令和秘域路线选择，数据库结构可复用 |
| [xiuxian-multi](xiuxian-multi/README.md) | 多 QQ 档案 / 独立部署 | 每档案使用对应的 LLBot OneBot v11 正向 WebSocket | 多账户控制台，使用独立 MySQL 库。部署及实机待验收项目见 [部署手册](xiuxian-multi/DEPLOY.md) 和 [待验证清单](xiuxian-multi/PENDING_VALIDATION.md) |
| [OneBotButtonBridge](OneBotButtonBridge/README.md) | 独立 LLBot 插件 | OneBot v11 | 补全 QQ 群消息的原生内联键盘上报，提供 `click_inline_keyboard_button` 扩展接口 |
| [LogCatch](LogCatch/README.md) | 开发 / 排查工具 | OneBot v11 正向 WebSocket | 采集并保存目标群原始事件（含 `keyboard` 段），按天切割、自动清理过期日志 |

SnowLuma-web 版本的功能在 xiuxian-web 中全部保留（签到、宗门丹药、宗门任务、悬赏令、秘境探索、双修、游历感悟、灵田收取、晚间查漏、验证码处理、坊市监控和药材自动上架，支持 `default_state` 重启恢复），并在此之上继承了带账号登录的网页控制台、MySQL 配置管理、敏感信息加密、配置版本冲突保护和审计日志。

`xiuxian-enhanced` 是独立的单用户变体，保留原有挂机功能，并增加辅助机器人联动选择。它使用独立项目目录和部署入口，云端数据库可以通过数据传输复用源库数据。

> **提示**：GitHub 的 Release 发布不一定对应最新代码，新功能可能尚未随 Release 打包。建议直接克隆或下载仓库主分支获取最新版本：
>
> ```bash
> git clone https://github.com/SnowDreamXUE/xiaoxiao-llbot.git
> ```

## 主要功能

机器人自动化（详见 [xiuxian-web README](xiuxian-web/README.md)）：

- **状态驱动的每日流程**：根据「日常」面板补做已启用且未完成的项目，在任务改变状态后按需复核。日常和冷却功能可分别开关。
- **冷却类任务**：游历感悟、灵田收取、被传功按冷却时间自动调度；灵田成熟、灵界离线储存接近上限等游戏推送即时响应。
- **自动闭关**：启动检查或悬赏、探索、宗门任务各自结束后，角色空闲时恢复 `default_state`（闭关 / 宗门闭关）。启动时发现进行中的悬赏或探索会继续等待结束通知，等待超时后尝试结算。
- **秘域按钮与自动赠送**：解析 LLBot 键盘段，通过 OneBotButtonBridge 完成秘域选区、备药和赠送确认。
- **验证码处理**：接入 AI 多 provider 交叉识别表情验证码，失败转管理员人工处理，验证期间暂停新指令。
- **坊市巡查与药材上架**：按游戏内收藏物品检查装备和技能，按轮次通知管理员；管理员发送 `/药材` 自动解析背包并按均价逐个上架坊市。
- **群聊管理员指令**：管理员可直接在 QQ 群里开关监控/双修/传功提醒、触发药材上架，无需打开网页。
- **Vue 控制台**：按功能域导航，可查看最近一次日常面板和受控操作结果。FastAPI 提供 JSON 接口并托管前端资源。

## 仓库结构

```text
xiaoxiao-llbot/
├── README.md                 # 项目总览和版本选择（本文件）
├── LICENSE                   # CC BY-NC-SA 4.0 许可证
├── xiuxian-web/              # 修仙机器人本体（推荐，主维护版本）
│   ├── README.md             # 功能说明
│   ├── DEPLOY_BAOTA.md       # 宝塔面板部署教程（本地部署命令通用）
│   ├── requirements.txt
│   ├── migrations/           # MySQL 结构迁移脚本
│   ├── run.py
│   ├── webui/                # 前端构建产物（npm run build 直出此处，git 不追踪，部署时随项目上传）
│   ├── frontend/             # Vue 控制台源码（仅本机开发需要，部署无需上传）
│   └── app/                  # FastAPI 接口与机器人业务
├── xiuxian-enhanced/         # 单用户增强挂机项目
├── xiuxian-multi/           # 多账户控制台，独立部署
├── OneBotButtonBridge/       # 独立 LLBot 插件，提供群消息原生键盘上报和回调按钮点击接口
└── LogCatch/                 # 事件采集工具：保存目标群原始事件
```

## 快速开始

```powershell
# 1. 部署 LLBot，OneBot WebSocket 连接设置中使用「数组」消息格式
# 2. 通过 LLBot WebUI「插件 → 本地安装」安装并启用 OneBotButtonBridge
# 3. 在部署环境用 frontend/.nvmrc 指定的 Node 版本构建 Vue
cd xiuxian-web/frontend
npm ci
npm run typecheck
npm run build        # 产物直接输出到项目根的 webui/，部署时随项目上传
cd ..
# 4. 初始化并运行 Python 服务
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
# 编辑 .env，填写 MySQL 连接和 APP_SECRET_KEY
.venv\Scripts\python -m app.cli migrate      # 建表（幂等）
.venv\Scripts\python -m app.cli bootstrap    # 创建初始管理员
.venv\Scripts\python run.py                  # 启动，浏览器访问 http://127.0.0.1:8800
```

登录网页后在「系统设置 → 连接配置」填写 LLBot 的 WebSocket 地址、群号等，再到「总览」启动机器人。云服务器/宝塔面板部署见 [DEPLOY_BAOTA.md](xiuxian-web/DEPLOY_BAOTA.md)，功能说明见 [xiuxian-web/README.md](xiuxian-web/README.md)。

## 从 SnowLuma-web 迁移

新数据库名为 `xiuxian_web`，与 SnowLuma-web 使用兼容的表结构，可备份后直接迁移原有数据；账号、名单、任务配置、加密令牌随库复用（沿用原 `APP_SECRET_KEY`）。详细步骤见 [xiuxian-web 部署说明](xiuxian-web/DEPLOY_BAOTA.md)。

## 运行与日志

机器人启动后会：加载并校验配置 → 连接 LLBot 的 OneBot 正向 WebSocket → 获取当前登录号并校正挂机号配置 → 立即执行一次每日流程 → 按配置执行每日流程、秘境探索、晚间查漏和坊市监控。

xiuxian-web 日志位于 `log/` 目录并按天切割：bot 本体日志走终端 + `log/`，Web 层日志只写 `log/web/` 子目录不进终端。出现连接或任务问题时，先查看对应日志，再按 [xiuxian-web README](xiuxian-web/README.md) 与 [DEPLOY_BAOTA.md](xiuxian-web/DEPLOY_BAOTA.md) 排查。

## 配置和安全

- 部署配置在 `xiuxian-web/.env`（数据库连接、`APP_SECRET_KEY` 等，已忽略不提交）；业务配置（WebSocket 地址、群号、任务开关、双修名单、验证码 AI 等）存入 MySQL，登录网页控制台修改，access_token 和 AI key 加密存储、页面只显示脱敏值。
- 配置文件和 `.env` 可能包含群号、QQ 号和访问令牌，不要提交到 Git；`.gitignore` 已忽略 `.env`、`.venv/`、日志和运行时缓存。
- `group_id` 和 `self_qq` 是启动机器人的必填项（缺省时网页会拒绝启动）；`admin_qq` 建议填写，以确保群聊指令和通知可达。
- LLBot 侧配置了 access_token 时，网页「连接配置」必须填写相同 token。

## 免责声明

- 本项目仅供个人学习与技术交流使用，禁止用于任何商业用途。
- 本项目基于第三方 OneBot v11 协议实现，与腾讯 QQ 及「小小修仙」游戏官方无关，未获得任何官方授权或支持。
- 使用本项目自动挂机可能违反 QQ 及游戏的相关协议与规则，由此引发的账号风控、封禁、虚拟财产损失或其他任何后果，均由使用者自行承担，作者不承担任何责任。
- 使用者应遵守当地法律法规，自行评估使用风险；若不同意以上条款，请勿使用本项目。

## 许可证

本项目采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh) 许可证发布，条款要点：

- **署名（BY）**：使用本项目时须注明来源。
- **非商业性使用（NC）**：禁止将本项目或其衍生作品用于商业目的。
- **相同方式共享（SA）**：基于本项目的二次开发必须以相同协议（CC BY-NC-SA 4.0）开源发布。

完整法律文本见仓库根目录的 [LICENSE](LICENSE) 文件。
